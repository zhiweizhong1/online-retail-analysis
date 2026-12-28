import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

import pandas as pd

path = r"C:\Users\22336\Doubao\chats\2026-12-24\new-chat\online-retail-analysis\Online Retail.xlsx"
df = pd.read_excel(path)

print("shape:", df.shape)
print("\ncolumns:", list(df.columns))
print("\ndtypes:\n", df.dtypes)
print("\nhead:\n", df.head().to_string())

print("\nmissing:\n", df.isna().sum())
print("\nduplicated rows:", df.duplicated().sum())

invoice = df["InvoiceNo"].astype(str)
is_cancel = invoice.str.startswith("C")

print("\nunique invoices:", df["InvoiceNo"].nunique())
print("C-start (cancel/return) rows:", is_cancel.sum())
print("unique customers:", df["CustomerID"].nunique(dropna=True))
print("unique stocks:", df["StockCode"].nunique())
print("unique countries:", df["Country"].nunique())
print("\ntop countries:\n", df["Country"].value_counts().head(10).to_string())

df["InvoiceDate"] = pd.to_datetime(df["InvoiceDate"])
print("\ndate range:", df["InvoiceDate"].min(), "->", df["InvoiceDate"].max())

print("\nQuantity describe:\n", df["Quantity"].describe())
print("\nUnitPrice describe:\n", df["UnitPrice"].describe())
print("\nQuantity <= 0 rows:", (df["Quantity"] <= 0).sum())
print("UnitPrice <= 0 rows:", (df["UnitPrice"] <= 0).sum())
print("negative Quantity but not C invoice:", ((df["Quantity"] < 0) & ~is_cancel).sum())
print("C invoice with positive Quantity:", (is_cancel & (df["Quantity"] > 0)).sum())

df["amount"] = df["Quantity"] * df["UnitPrice"]
print("\namount describe:\n", df["amount"].describe())
print("raw total amount (returns included):", round(df["amount"].sum(), 2))
