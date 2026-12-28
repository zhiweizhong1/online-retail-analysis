import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import pandas as pd

base = Path(__file__).resolve().parent
xlsx_path = base / "Online Retail.xlsx"
raw_csv_path = base / "online_retail_raw.csv"
sales_path = base / "clean_sales.csv"
returns_path = base / "returns_cancel.csv"
excluded_path = base / "excluded_records.csv"
report_path = base / "cleaning_report.txt"

lines = []


def log(text=""):
    print(text)
    lines.append(str(text))


if raw_csv_path.exists():
    df = pd.read_csv(raw_csv_path, parse_dates=["InvoiceDate"])
    log(f"read cached csv: {raw_csv_path.name}")
else:
    df = pd.read_excel(xlsx_path)
    df.to_csv(raw_csv_path, index=False, encoding="utf-8")
    df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
    log(f"read xlsx and saved raw csv: {xlsx_path.name}")

log(f"raw shape: {df.shape}")
log(f"date range: {df['InvoiceDate'].min()} -> {df['InvoiceDate'].max()}")
log(f"missing CustomerID: {df['CustomerID'].isna().sum()}")
log(f"missing Description: {df['Description'].isna().sum()}")

before_rows = len(df)
df = df.drop_duplicates().copy()
removed_duplicates = before_rows - len(df)
log(f"duplicate rows removed: {removed_duplicates}")

df["InvoiceNo"] = df["InvoiceNo"].astype(str)
df["CustomerID"] = df["CustomerID"].astype("Int64")
df["Amount"] = df["Quantity"] * df["UnitPrice"]

is_cancel = df["InvoiceNo"].str.startswith("C")
valid_mask = (~is_cancel) & (df["Quantity"] > 0) & (df["UnitPrice"] > 0)
cancel_mask = is_cancel
excluded_mask = ~(valid_mask | cancel_mask)

sales = df[valid_mask].copy()
returns = df[cancel_mask].copy()
excluded = df[excluded_mask].copy()


def build_reason(row):
    parts = []
    if row["Quantity"] < 0:
        parts.append("negative_qty_non_cancel")
    elif row["Quantity"] == 0:
        parts.append("zero_qty")
    if row["UnitPrice"] <= 0:
        parts.append("non_positive_price")
    return ";".join(parts) if parts else "other"


excluded["exclude_reason"] = excluded.apply(build_reason, axis=1)

sales.to_csv(sales_path, index=False, encoding="utf-8")
returns.to_csv(returns_path, index=False, encoding="utf-8")
excluded.to_csv(excluded_path, index=False, encoding="utf-8")

raw_amount = df["Amount"].sum()
gmv = sales["Amount"].sum()
refund_amount = returns["Amount"].sum()
excluded_amount = excluded["Amount"].sum()
net_sales = gmv + refund_amount
classification_sum = gmv + refund_amount + excluded_amount

log("")
log("=== row counts after dedup ===")
log(f"total: {len(df)}")
log(f"valid_sales: {len(sales)}")
log(f"cancel_returns: {len(returns)}")
log(f"excluded_adjustments: {len(excluded)}")
log(f"classification row sum: {len(sales) + len(returns) + len(excluded)}")

log("")
log("=== amount (GBP) ===")
log(f"raw_total_amount: {raw_amount:.2f}")
log(f"valid_gmv: {gmv:.2f}")
log(f"cancel_return_amount: {refund_amount:.2f}")
log(f"net_sales_gmv_plus_cancel_returns: {net_sales:.2f}")
log(f"excluded_adjustment_amount: {excluded_amount:.2f}")
log(f"classification amount sum: {classification_sum:.2f}")
log(f"amount diff vs raw: {raw_amount - classification_sum:.6f}")

log("")
log("=== valid sales coverage ===")
log(f"orders: {sales['InvoiceNo'].nunique()}")
log(f"customers_non_null: {sales['CustomerID'].nunique()}")
log(f"countries: {sales['Country'].nunique()}")
log(f"uk_rows: {(sales['Country'] == 'United Kingdom').sum()}")

negative_qty = excluded[excluded["Quantity"] < 0]
zero_qty = excluded[excluded["Quantity"] == 0]
bad_price = excluded[excluded["UnitPrice"] <= 0]

log("")
log("=== excluded reason counts ===")
log(f"negative_qty_non_cancel: {len(negative_qty)}")
log(f"zero_qty: {len(zero_qty)}")
log(f"non_positive_unit_price: {len(bad_price)}")

log("")
log("top descriptions in negative-qty adjustments:")
for name, count in negative_qty["Description"].value_counts(dropna=False).head(5).items():
    log(f"  {name}: {count}")

log("top descriptions in non-positive-price records:")
for name, count in bad_price["Description"].value_counts(dropna=False).head(5).items():
    log(f"  {name}: {count}")

log("")
log("note: missing CustomerID rows remain in clean_sales for overall sales analysis; filter them only for repurchase/RFM.")
log("note: 2011-12 covers only Dec 1-9 and is incomplete for monthly comparison.")
log("note: large wholesale quantities are kept; do not remove extreme values without checking invoices.")

report_path.write_text("\n".join(lines), encoding="utf-8")
print(f"\nreport saved: {report_path}")
