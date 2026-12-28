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
report_path = base / "net_rfm_report.txt"

conn = sqlite3.connect(db_path)
cur = conn.cursor()


def segment_case(m_score_column):
    # R/F 规则与 04_rfm_analysis.py 完全一致，仅替换 M 分数字段
    return f"""
    CASE
        WHEN {m_score_column} >= 4 AND r_score >= 4 AND f_score >= 4 THEN '重要价值客户'
        WHEN {m_score_column} >= 4 AND r_score >= 4 AND f_score < 4 THEN '重要发展客户'
        WHEN {m_score_column} >= 4 AND r_score < 4  AND f_score >= 4 THEN '重要保持客户'
        WHEN {m_score_column} >= 4 AND r_score < 4  AND f_score < 4 THEN '重要挽留客户'
        WHEN {m_score_column} < 4  AND r_score >= 4 AND f_score >= 4 THEN '一般价值客户'
        WHEN {m_score_column} < 4  AND r_score >= 4 AND f_score < 4 THEN '一般发展客户'
        WHEN {m_score_column} < 4  AND r_score < 4  AND f_score >= 4 THEN '一般保持客户'
        ELSE '一般挽留客户'
    END
    """


cur.executescript(
    f"""
    DROP VIEW IF EXISTS v_rfm_net_compare;

    CREATE VIEW v_rfm_net_compare AS
    WITH base AS (
        SELECT s.CustomerID AS CustomerID,
               COUNT(DISTINCT s.InvoiceNo) AS frequency,
               MAX(s.InvoiceDate) AS last_purchase,
               SUM(s.Amount) AS gross_m,
               COALESCE(
                   (SELECT SUM(r.Amount)
                    FROM returns r
                    WHERE r.CustomerID = s.CustomerID),
                   0
               ) AS refund_m
        FROM sales s
        WHERE s.CustomerID IS NOT NULL
        GROUP BY s.CustomerID
    ),
    raw AS (
        SELECT CustomerID,
               frequency,
               last_purchase,
               gross_m,
               refund_m,
               gross_m + refund_m AS net_m,
               CAST(
                   julianday(DATE((SELECT MAX(InvoiceDate) FROM sales), '+1 day'))
                   - julianday(DATE(last_purchase))
               AS INTEGER) AS recency_days
        FROM base
    ),
    dist AS (
        SELECT *,
               CUME_DIST() OVER (ORDER BY recency_days ASC) AS r_cd,
               CUME_DIST() OVER (ORDER BY frequency ASC) AS f_cd,
               CUME_DIST() OVER (ORDER BY gross_m ASC) AS gross_cd,
               CUME_DIST() OVER (ORDER BY net_m ASC) AS net_cd
        FROM raw
    ),
    scored AS (
        SELECT CustomerID,
               recency_days,
               frequency,
               ROUND(gross_m, 2) AS gross_m,
               ROUND(refund_m, 2) AS refund_m,
               ROUND(net_m, 2) AS net_m,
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
                   WHEN gross_cd <= 0.2 THEN 1
                   WHEN gross_cd <= 0.4 THEN 2
                   WHEN gross_cd <= 0.6 THEN 3
                   WHEN gross_cd <= 0.8 THEN 4
                   ELSE 5
               END AS gross_m_score,
               CASE
                   WHEN net_cd <= 0.2 THEN 1
                   WHEN net_cd <= 0.4 THEN 2
                   WHEN net_cd <= 0.6 THEN 3
                   WHEN net_cd <= 0.8 THEN 4
                   ELSE 5
               END AS net_m_score
        FROM dist
    )
    SELECT *,
           {segment_case("gross_m_score")} AS gross_segment,
           {segment_case("net_m_score")} AS net_segment
    FROM scored;
    """
)
conn.commit()

notes = """净金额 RFM 口径说明
1. 净消费额 net_m = 有效销售额 gross_m + C 退货金额 refund_m（退货金额本身为负）。
2. refund_m 只冲减 C 开头的退货/取消发票；损坏、盘点调整、非正单价等记录在清洗阶段已排除，未计入 sales，因此不在此重复冲减。
3. R（最近购买间隔）与 F（有效订单数）规则、CUME_DIST 五档打分及八类分层规则均与 04_rfm_analysis.py 相同，本脚本仅把 M 从成交金额改为净金额，并保留成交口径用于对比。
4. 仅统计 CustomerID 非空客户；CustomerID 缺失的销售与退货无法归属到个人，在金额对账中单列。
5. net_m <= 0 的客户多与大额退货/异常交易有关，M 分会落在最低档；业务解读需结合退货原因，不能直接等同于低价值客户。
6. 金额单位为英镑，未扣除商品成本、物流与平台费用，因此不是利润口径。"""

report_blocks = [notes]
print(notes)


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
    "amount reconciliation (all records vs customer-identified)",
    """
    SELECT
        ROUND((SELECT SUM(Amount) FROM sales), 2) AS all_sales_gmv,
        ROUND((SELECT SUM(Amount) FROM returns), 2) AS all_c_returns,
        ROUND(
            (SELECT SUM(Amount) FROM sales)
            + (SELECT COALESCE(SUM(Amount), 0) FROM returns),
            2
        ) AS all_net_amount,
        ROUND((SELECT SUM(gross_m) FROM v_rfm_net_compare), 2) AS customer_gross,
        ROUND((SELECT SUM(refund_m) FROM v_rfm_net_compare), 2) AS customer_refund,
        ROUND((SELECT SUM(net_m) FROM v_rfm_net_compare), 2) AS customer_net,
        ROUND(
            (SELECT SUM(Amount) FROM sales WHERE CustomerID IS NULL),
            2
        ) AS missing_id_sales,
        ROUND(
            (SELECT COALESCE(SUM(Amount), 0) FROM returns WHERE CustomerID IS NULL),
            2
        ) AS missing_id_returns
    """,
    "result_net_amount_reconcile.csv",
)

run_query(
    "refund coverage and non-positive net customers",
    """
    SELECT
        COUNT(*) AS customers,
        SUM(CASE WHEN refund_m < 0 THEN 1 ELSE 0 END) AS customers_with_c_return,
        ROUND(
            100.0 * SUM(CASE WHEN refund_m < 0 THEN 1 ELSE 0 END) / COUNT(*),
            2
        ) AS has_return_pct,
        SUM(CASE WHEN net_m < 0 THEN 1 ELSE 0 END) AS net_negative_customers,
        SUM(CASE WHEN net_m = 0 THEN 1 ELSE 0 END) AS net_zero_customers,
        ROUND(SUM(-refund_m), 2) AS customer_refund_amount,
        ROUND(100.0 * SUM(-refund_m) / SUM(gross_m), 2) AS refund_to_gross_pct
    FROM v_rfm_net_compare
    """,
    "result_net_refund_coverage.csv",
)

run_query(
    "net rfm segment summary",
    """
    WITH aggregated AS (
        SELECT net_segment AS segment,
               COUNT(*) AS customers,
               ROUND(SUM(net_m), 2) AS net_amount,
               ROUND(AVG(net_m), 2) AS avg_net,
               ROUND(AVG(gross_m), 2) AS avg_gross,
               ROUND(AVG(-refund_m), 2) AS avg_refund,
               ROUND(AVG(frequency), 2) AS avg_orders,
               ROUND(AVG(recency_days), 1) AS avg_recency_days
        FROM v_rfm_net_compare
        GROUP BY net_segment
    ),
    totals AS (
        SELECT SUM(customers) AS total_customers,
               SUM(net_amount) AS total_net
        FROM aggregated
    )
    SELECT a.segment,
           a.customers,
           ROUND(100.0 * a.customers / t.total_customers, 2) AS customer_pct,
           a.net_amount,
           ROUND(100.0 * a.net_amount / t.total_net, 2) AS net_amount_pct,
           a.avg_net,
           a.avg_gross,
           a.avg_refund,
           a.avg_orders,
           a.avg_recency_days
    FROM aggregated a
    CROSS JOIN totals t
    ORDER BY a.net_amount DESC
    """,
    "result_net_rfm_segments.csv",
)

run_query(
    "m score and segment migration vs gross version",
    """
    SELECT
        SUM(CASE WHEN gross_segment = net_segment THEN 1 ELSE 0 END) AS unchanged_segment,
        SUM(CASE WHEN gross_segment <> net_segment THEN 1 ELSE 0 END) AS changed_segment,
        SUM(CASE WHEN net_m_score < gross_m_score THEN 1 ELSE 0 END) AS m_score_downgraded,
        SUM(CASE WHEN net_m_score > gross_m_score THEN 1 ELSE 0 END) AS m_score_upgraded
    FROM v_rfm_net_compare
    """,
    "result_net_migration_summary.csv",
)

run_query(
    "gross-to-net segment migration matrix (long format)",
    """
    SELECT gross_segment,
           net_segment,
           COUNT(*) AS customers
    FROM v_rfm_net_compare
    GROUP BY gross_segment, net_segment
    ORDER BY gross_segment, customers DESC
    """,
    "result_net_segment_migration.csv",
)

run_query(
    "top 15 customers by net amount",
    """
    SELECT CustomerID,
           recency_days,
           frequency,
           gross_m,
           refund_m,
           net_m,
           gross_segment,
           net_segment
    FROM v_rfm_net_compare
    ORDER BY net_m DESC
    LIMIT 15
    """,
    "result_net_top_customers.csv",
)

run_query(
    "bottom 15 customers by net amount (largest net returns)",
    """
    SELECT CustomerID,
           recency_days,
           frequency,
           gross_m,
           refund_m,
           net_m,
           gross_segment,
           net_segment
    FROM v_rfm_net_compare
    ORDER BY net_m ASC
    LIMIT 15
    """,
    "result_net_bottom_customers.csv",
)

run_query(
    "key large-return customers mentioned in analysis",
    """
    SELECT CustomerID,
           recency_days,
           frequency,
           gross_m,
           refund_m,
           net_m,
           gross_segment,
           net_segment
    FROM v_rfm_net_compare
    WHERE CustomerID IN (12346, 16446, 14646, 18102, 17450)
    ORDER BY net_m DESC
    """,
    "result_net_key_customers.csv",
)

with open(base / "net_rfm_customers.csv", "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.writer(f)
    writer.writerow([
        "CustomerID", "recency_days", "frequency",
        "gross_m", "refund_m", "net_m",
        "r_score", "f_score", "gross_m_score", "net_m_score",
        "gross_segment", "net_segment",
    ])
    for row in cur.execute(
        """
        SELECT CustomerID, recency_days, frequency,
               gross_m, refund_m, net_m,
               r_score, f_score, gross_m_score, net_m_score,
               gross_segment, net_segment
        FROM v_rfm_net_compare
        ORDER BY net_m DESC
        """
    ):
        writer.writerow(row)

report_path.write_text("\n\n".join(report_blocks), encoding="utf-8")
print(f"\nreport saved: {report_path}")
print("customer detail saved: net_rfm_customers.csv")

conn.close()
