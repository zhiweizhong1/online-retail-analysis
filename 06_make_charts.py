import sys
import sqlite3
from pathlib import Path

import pandas as pd

import matplotlib
matplotlib.use("Agg")  # 只保存图片，不弹窗，避免图形界面卡住
import matplotlib.pyplot as plt

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

base = Path(__file__).resolve().parent
chart_dir = base / "charts"
chart_dir.mkdir(exist_ok=True)

# Windows 中文字体
plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial Unicode MS"]
plt.rcParams["axes.unicode_minus"] = False

PRIMARY = "#2F5597"
HIGHLIGHT = "#ED7D31"
MUTED = "#BFBFBF"
GRID = "#E6E6E6"

conn = sqlite3.connect(base / "retail.db")


def read_sql(sql):
    return pd.read_sql_query(sql, conn)


def style_ax(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


# ---------- 1. 月度 GMV ----------
monthly = read_sql(
    """
    SELECT strftime('%Y-%m', InvoiceDate) AS month,
           COUNT(DISTINCT InvoiceNo) AS orders,
           ROUND(SUM(Amount), 2) AS gmv
    FROM sales
    GROUP BY month
    ORDER BY month
    """
)
max_date = read_sql("SELECT MAX(InvoiceDate) AS d FROM sales").iloc[0, 0]
last_month = str(max_date)[:7]
last_day = str(max_date)[:10]

fig, ax = plt.subplots(figsize=(10.5, 5.2))
colors = [MUTED if m == last_month else PRIMARY for m in monthly["month"]]
bars = ax.bar(monthly["month"], monthly["gmv"] / 1e6, color=colors, width=0.68)
ax.set_title("月度有效销售额（GMV）", fontsize=15, fontweight="bold", pad=12)
ax.set_ylabel("GMV（百万英镑）")
ax.tick_params(axis="x", rotation=45)
for label in ax.get_xticklabels():
    label.set_ha("right")
for bar, value in zip(bars, monthly["gmv"] / 1e6):
    ax.text(
        bar.get_x() + bar.get_width() / 2,
        bar.get_height() + 0.02,
        f"{value:.2f}",
        ha="center",
        va="bottom",
        fontsize=7.5,
    )
if (monthly["month"] == last_month).any():
    ax.annotate(
        f"{last_month} 仅统计至 {last_day}，不可与完整月份直接比较",
        xy=(len(monthly) - 1, monthly["gmv"].iloc[-1] / 1e6),
        xytext=(len(monthly) - 4.2, monthly["gmv"].max() / 1e6 * 0.92),
        fontsize=9,
        color="#7F6000",
        arrowprops=dict(arrowstyle="->", color="#7F6000", lw=1),
    )
style_ax(ax)
fig.tight_layout()
fig.savefig(chart_dir / "01_monthly_gmv.png", dpi=160, bbox_inches="tight")
plt.close(fig)

# ---------- 2. 国家 Top10 ----------
country = read_sql(
    """
    SELECT Country,
           ROUND(SUM(Amount), 2) AS gmv
    FROM sales
    GROUP BY Country
    ORDER BY gmv DESC
    LIMIT 10
    """
)
total_gmv = read_sql("SELECT SUM(Amount) AS gmv FROM sales").iloc[0, 0]
uk_gmv = country.loc[country["Country"] == "United Kingdom", "gmv"].iloc[0]
uk_pct = 100 * uk_gmv / total_gmv

fig, ax = plt.subplots(figsize=(9.5, 5.6))
plot_country = country.iloc[::-1]
colors = [HIGHLIGHT if c == "United Kingdom" else PRIMARY for c in plot_country["Country"]]
bars = ax.barh(plot_country["Country"], plot_country["gmv"] / 1e6, color=colors)
ax.set_title(
    f"GMV Top10 国家/地区（英国占 {uk_pct:.1f}%）",
    fontsize=15,
    fontweight="bold",
    pad=12,
)
ax.set_xlabel("GMV（百万英镑）")
for bar, value in zip(bars, plot_country["gmv"] / 1e6):
    ax.text(
        bar.get_width() + 0.05,
        bar.get_y() + bar.get_height() / 2,
        f"{value:.2f}",
        va="center",
        fontsize=8.5,
    )
ax.spines["top"].set_visible(False)
ax.spines["right"].set_visible(False)
ax.grid(axis="x", color=GRID, linewidth=0.8)
ax.set_axisbelow(True)
ax.set_xlim(0, plot_country["gmv"].max() / 1e6 * 1.12)
fig.tight_layout()
fig.savefig(chart_dir / "02_country_top10.png", dpi=160, bbox_inches="tight")
plt.close(fig)

# ---------- 3. 净 RFM 客群：人数占比 vs 净金额占比 ----------
try:
    rfm = read_sql(
        """
        SELECT net_segment AS segment,
               COUNT(*) AS customers,
               ROUND(SUM(net_m), 2) AS net_amount
        FROM v_rfm_net_compare
        GROUP BY net_segment
        ORDER BY net_amount DESC
        """
    )
except Exception as exc:
    print("未找到 v_rfm_net_compare，请先运行 05_net_rfm_analysis.py")
    raise

rfm["customer_pct"] = 100 * rfm["customers"] / rfm["customers"].sum()
rfm["amount_pct"] = 100 * rfm["net_amount"] / rfm["net_amount"].sum()

fig, axes = plt.subplots(1, 2, figsize=(12.5, 6.0))
segments = rfm["segment"].tolist()[::-1]
for ax, value_col, title, fmt in [
    (axes[0], "customer_pct", "客户人数占比", "{:.1f}%"),
    (axes[1], "amount_pct", "净消费金额占比", "{:.1f}%"),
]:
    data = rfm.iloc[::-1]
    colors = [HIGHLIGHT if s == "重要价值客户" else PRIMARY for s in data["segment"]]
    bars = ax.barh(data["segment"], data[value_col], color=colors)
    ax.set_title(title, fontsize=13, fontweight="bold")
    ax.set_xlabel("%")
    xmax = data[value_col].max()
    ax.set_xlim(0, xmax * 1.16)
    for bar, value in zip(bars, data[value_col]):
        ax.text(
            bar.get_width() + xmax * 0.015,
            bar.get_y() + bar.get_height() / 2,
            fmt.format(value),
            va="center",
            fontsize=8.5,
        )
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)

vip = rfm[rfm["segment"] == "重要价值客户"].iloc[0]
fig.suptitle(
    f"净金额口径 RFM 分层：重要价值客户 {vip['customer_pct']:.1f}% 贡献 "
    f"{vip['amount_pct']:.1f}% 净消费额",
    fontsize=15,
    fontweight="bold",
)
fig.tight_layout(rect=[0, 0, 1, 0.95])
fig.savefig(chart_dir / "03_net_rfm_segments.png", dpi=160, bbox_inches="tight")
plt.close(fig)

# ---------- 4. 订单频次分布 ----------
freq = read_sql(
    """
    WITH customer_orders AS (
        SELECT CustomerID,
               COUNT(DISTINCT InvoiceNo) AS orders
        FROM sales
        WHERE CustomerID IS NOT NULL
        GROUP BY CustomerID
    )
    SELECT CASE
               WHEN orders = 1 THEN '1'
               WHEN orders = 2 THEN '2'
               WHEN orders = 3 THEN '3'
               WHEN orders = 4 THEN '4'
               ELSE '5+'
           END AS frequency_bucket,
           COUNT(*) AS customers,
           CASE
               WHEN MIN(orders) >= 5 THEN 5
               ELSE MIN(orders)
           END AS sort_key
    FROM customer_orders
    GROUP BY frequency_bucket
    ORDER BY sort_key
    """
)
repurchase = read_sql(
    """
    WITH customer_orders AS (
        SELECT CustomerID, COUNT(DISTINCT InvoiceNo) AS orders
        FROM sales
        WHERE CustomerID IS NOT NULL
        GROUP BY CustomerID
    )
    SELECT ROUND(100.0 * SUM(CASE WHEN orders >= 2 THEN 1 ELSE 0 END)
                 / COUNT(*), 2) AS rate
    FROM customer_orders
    """
).iloc[0, 0]

fig, ax = plt.subplots(figsize=(8.6, 5.0))
bars = ax.bar(freq["frequency_bucket"], freq["customers"], color=PRIMARY, width=0.62)
ax.set_title(
    f"客户有效订单频次分布（复购率 {repurchase:.2f}%）",
    fontsize=14,
    fontweight="bold",
    pad=12,
)
ax.set_xlabel("有效订单数（单）")
ax.set_ylabel("客户数（人）")
for bar, value in zip(bars, freq["customers"]):
    ax.text(
        bar.get_x() + bar.get_width() / 2,
        bar.get_height() + 18,
        str(int(value)),
        ha="center",
        va="bottom",
        fontsize=9,
    )
ax.set_ylim(0, freq["customers"].max() * 1.12)
style_ax(ax)
fig.tight_layout()
fig.savefig(chart_dir / "04_frequency_distribution.png", dpi=160, bbox_inches="tight")
plt.close(fig)

conn.close()

print("charts saved:")
for path in sorted(chart_dir.glob("*.png")):
    print(f" - {path}")
