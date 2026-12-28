import sys
import csv
import sqlite3
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

base = Path(__file__).resolve().parent
db_path = base / "retail.db"
report_path = base / "rfm_report.txt"

conn = sqlite3.connect(db_path)
cur = conn.cursor()

cur.executescript(
    """
    DROP VIEW IF EXISTS v_rfm;

    CREATE VIEW v_rfm AS
    WITH customer_base AS (
        SELECT CustomerID,
               COUNT(DISTINCT InvoiceNo) AS frequency,
               SUM(Amount) AS monetary,
               MAX(InvoiceDate) AS last_purchase
        FROM sales
        WHERE CustomerID IS NOT NULL
        GROUP BY CustomerID
    ),
    rfm_raw AS (
        SELECT CustomerID,
               frequency,
               monetary,
               CAST(
                   julianday(DATE((SELECT MAX(InvoiceDate) FROM sales), '+1 day'))
                   - julianday(DATE(last_purchase))
               AS INTEGER) AS recency_days
        FROM customer_base
    ),
    rfm_dist AS (
        SELECT *,
               CUME_DIST() OVER (ORDER BY recency_days ASC) AS r_cd,
               CUME_DIST() OVER (ORDER BY frequency ASC) AS f_cd,
               CUME_DIST() OVER (ORDER BY monetary ASC) AS m_cd
        FROM rfm_raw
    ),
    rfm_scored AS (
        SELECT CustomerID,
               recency_days,
               frequency,
               ROUND(monetary, 2) AS monetary,
               CASE
                   WHEN r_cd <= 0.2 THEN 5
                   WHEN r_cd <= 0.4 THEN 4
                   WHEN r_cd <= 0.6 THEN 3
                   WHEN r_cd <= 0.8 THEN 2
                   ELSE 1
               END AS r_score,
               CASE
                   WHEN f_cd <= 0.2 THEN 1
                   WHEN f_cd <= 0.4 THEN 2
                   WHEN f_cd <= 0.6 THEN 3
                   WHEN f_cd <= 0.8 THEN 4
                   ELSE 5
               END AS f_score,
               CASE
                   WHEN m_cd <= 0.2 THEN 1
                   WHEN m_cd <= 0.4 THEN 2
                   WHEN m_cd <= 0.6 THEN 3
                   WHEN m_cd <= 0.8 THEN 4
                   ELSE 5
               END AS m_score
        FROM rfm_dist
    )
    SELECT *,
           CASE
               WHEN m_score >= 4 AND r_score >= 4 AND f_score >= 4 THEN '重要价值客户'
               WHEN m_score >= 4 AND r_score >= 4 AND f_score < 4 THEN '重要发展客户'
               WHEN m_score >= 4 AND r_score < 4  AND f_score >= 4 THEN '重要保持客户'
               WHEN m_score >= 4 AND r_score < 4  AND f_score < 4 THEN '重要挽留客户'
               WHEN m_score < 4  AND r_score >= 4 AND f_score >= 4 THEN '一般价值客户'
               WHEN m_score < 4  AND r_score >= 4 AND f_score < 4 THEN '一般发展客户'
               WHEN m_score < 4  AND r_score < 4  AND f_score >= 4 THEN '一般保持客户'
               ELSE '一般挽留客户'
           END AS segment
    FROM rfm_scored;
    """
)
conn.commit()

report_blocks = []


def run_query(title, sql, csv_name=None):
    cur.execute(sql)
    columns = [item[0] for item in cur.description]
    rows = cur.fetchall()

    lines = [f"=== {title} ===", " | ".join(columns)]
    for row in rows:
        lines.append(" | ".join("" if value is None else str(value) for value in row))

    block = "\n".join(lines)
    print("\n" + block)
    report_blocks.append(block)

    if csv_name:
        with open(base / csv_name, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(columns)
            writer.writerows(rows)


run_query(
    "repurchase overview (valid orders, CustomerID not null)",
    """
    WITH customer_orders AS (
        SELECT CustomerID,
               COUNT(DISTINCT InvoiceNo) AS orders
        FROM sales
        WHERE CustomerID IS NOT NULL
        GROUP BY CustomerID
    )
    SELECT COUNT(*) AS total_customers,
           SUM(CASE WHEN orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
           ROUND(
               100.0 * SUM(CASE WHEN orders >= 2 THEN 1 ELSE 0 END) / COUNT(*),
               2
           ) AS repeat_rate_pct,
           SUM(CASE WHEN orders = 1 THEN 1 ELSE 0 END) AS one_time_customers
    FROM customer_orders
    """,
    "result_repurchase_summary.csv",
)

run_query(
    "order frequency distribution",
    """
    WITH customer_orders AS (
        SELECT CustomerID,
               COUNT(DISTINCT InvoiceNo) AS orders
        FROM sales
        WHERE CustomerID IS NOT NULL
        GROUP BY CustomerID
    ),
    bucketed AS (
        SELECT CASE
                   WHEN orders = 1 THEN '1'
                   WHEN orders = 2 THEN '2'
                   WHEN orders = 3 THEN '3'
                   WHEN orders = 4 THEN '4'
                   ELSE '5+'
               END AS frequency_bucket,
               CASE
                   WHEN orders >= 5 THEN 5
                   ELSE orders
               END AS sort_key
        FROM customer_orders
    )
    SELECT frequency_bucket,
           COUNT(*) AS customers
    FROM bucketed
    GROUP BY sort_key, frequency_bucket
    ORDER BY sort_key
    """,
    "result_frequency_distribution.csv",
)

run_query(
    "rfm segment summary",
    """
    WITH aggregated AS (
        SELECT segment,
               COUNT(*) AS customers,
               ROUND(SUM(monetary), 2) AS gmv,
               ROUND(AVG(monetary), 2) AS avg_monetary,
               ROUND(AVG(frequency), 2) AS avg_orders,
               ROUND(AVG(recency_days), 1) AS avg_recency_days
        FROM v_rfm
        GROUP BY segment
    ),
    totals AS (
        SELECT SUM(customers) AS total_customers,
               SUM(gmv) AS total_gmv
        FROM aggregated
    )
    SELECT a.segment,
           a.customers,
           ROUND(100.0 * a.customers / t.total_customers, 2) AS customer_pct,
           a.gmv,
           ROUND(100.0 * a.gmv / t.total_gmv, 2) AS gmv_pct,
           a.avg_monetary,
           a.avg_orders,
           a.avg_recency_days
    FROM aggregated a
    CROSS JOIN totals t
    ORDER BY a.gmv DESC
    """,
    "result_rfm_segments.csv",
)

run_query(
    "top 20 customers by monetary",
    """
    SELECT CustomerID,
           recency_days,
           frequency,
           monetary,
           r_score,
           f_score,
           m_score,
           segment
    FROM v_rfm
    ORDER BY monetary DESC
    LIMIT 20
    """,
    "result_top_customers.csv",
)

cur.execute("SELECT COUNT(*) FROM v_rfm")
rfm_count = cur.fetchone()[0]
print(f"\nrfm customer rows: {rfm_count}")

with open(base / "rfm_customers.csv", "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.writer(f)
    writer.writerow([
        "CustomerID", "recency_days", "frequency", "monetary",
        "r_score", "f_score", "m_score", "segment"
    ])
    for row in cur.execute(
        """
        SELECT CustomerID, recency_days, frequency, monetary,
               r_score, f_score, m_score, segment
        FROM v_rfm
        ORDER BY monetary DESC
        """
    ):
        writer.writerow(row)

report_path.write_text("\n\n".join(report_blocks), encoding="utf-8")
print(f"report saved: {report_path}")
print("customer detail saved: rfm_customers.csv")

conn.close()
