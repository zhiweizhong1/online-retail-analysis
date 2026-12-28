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
report_path = base / "sql_report.txt"

conn = sqlite3.connect(db_path)
cur = conn.cursor()

DDL = """
CREATE TABLE {table} (
    InvoiceNo TEXT,
    StockCode TEXT,
    Description TEXT,
    Quantity INTEGER,
    InvoiceDate TEXT,
    UnitPrice REAL,
    CustomerID INTEGER,
    Country TEXT,
    Amount REAL
)
"""

INSERT_SQL = """
INSERT INTO {table}
(InvoiceNo, StockCode, Description, Quantity, InvoiceDate, UnitPrice, CustomerID, Country, Amount)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def to_int(value):
    if value is None or value == "":
        return None
    return int(float(value))


def to_float(value):
    if value is None or value == "":
        return None
    return float(value)


def to_text(value):
    if value is None or value == "":
        return None
    return value


def import_csv(table, filename):
    path = base / filename
    cur.execute(f"DROP TABLE IF EXISTS {table}")
    cur.execute(DDL.format(table=table))

    rows = []
    total = 0
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for r in reader:
            rows.append((
                to_text(r["InvoiceNo"]),
                to_text(r["StockCode"]),
                to_text(r["Description"]),
                to_int(r["Quantity"]),
                to_text(r["InvoiceDate"]),
                to_float(r["UnitPrice"]),
                to_int(r["CustomerID"]),
                to_text(r["Country"]),
                to_float(r["Amount"]),
            ))
            if len(rows) >= 10000:
                cur.executemany(INSERT_SQL.format(table=table), rows)
                conn.commit()
                total += len(rows)
                rows.clear()

    if rows:
        cur.executemany(INSERT_SQL.format(table=table), rows)
        conn.commit()
        total += len(rows)

    print(f"{table}: {total} rows imported from {filename}")


import_csv("sales", "clean_sales.csv")
import_csv("returns", "returns_cancel.csv")

cur.execute("CREATE INDEX idx_sales_date ON sales(InvoiceDate)")
cur.execute("CREATE INDEX idx_sales_customer ON sales(CustomerID)")
cur.execute("CREATE INDEX idx_sales_invoice ON sales(InvoiceNo)")
cur.execute("CREATE INDEX idx_returns_date ON returns(InvoiceDate)")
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
    "sales row and amount check",
    """
    SELECT COUNT(*) AS rows,
           ROUND(SUM(Amount), 2) AS amount
    FROM sales
    """,
)

run_query(
    "monthly sales (2011-12 incomplete)",
    """
    SELECT strftime('%Y-%m', InvoiceDate) AS month,
           COUNT(DISTINCT InvoiceNo) AS orders,
           COUNT(DISTINCT CustomerID) AS customers,
           SUM(Quantity) AS items,
           ROUND(SUM(Amount), 2) AS gmv
    FROM sales
    GROUP BY month
    ORDER BY month
    """,
    "result_monthly_sales.csv",
)

run_query(
    "return overview",
    """
    SELECT COUNT(DISTINCT InvoiceNo) AS return_orders,
           ROUND(SUM(Amount), 2) AS return_amount,
           ROUND(
               ABS(SUM(Amount)) * 100.0 /
               (SELECT SUM(Amount) FROM sales),
               2
           ) AS amount_return_rate_pct
    FROM returns
    """,
)

run_query(
    "order value overview",
    """
    SELECT COUNT(DISTINCT InvoiceNo) AS orders,
           COUNT(DISTINCT CustomerID) AS customers,
           ROUND(SUM(Amount), 2) AS gmv,
           ROUND(SUM(Amount) / COUNT(DISTINCT InvoiceNo), 2) AS avg_order_value
    FROM sales
    """,
)

run_query(
    "top 10 countries by gmv",
    """
    SELECT Country,
           COUNT(DISTINCT InvoiceNo) AS orders,
           ROUND(SUM(Amount), 2) AS gmv
    FROM sales
    GROUP BY Country
    ORDER BY gmv DESC
    LIMIT 10
    """,
    "result_country_top10.csv",
)

run_query(
    "top 10 products by gmv",
    """
    SELECT StockCode,
           MAX(Description) AS description,
           SUM(Quantity) AS quantity,
           ROUND(SUM(Amount), 2) AS gmv
    FROM sales
    GROUP BY StockCode
    ORDER BY gmv DESC
    LIMIT 10
    """,
    "result_product_top10.csv",
)

report_path.write_text("\n\n".join(report_blocks), encoding="utf-8")
print(f"\nreport saved: {report_path}")

conn.close()
