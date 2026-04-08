"""
Reads dbt mart tables from cafe.duckdb and builds an Excel dashboard.
Sheets:
  1. Monthly Trends      — bar + regression line chart
  2. April Forecast      — regression + weighted avg + day-of-week daily breakdown
  3. Table Performance   — revenue/orders per table
  4. Top Items           — best sellers by revenue
  5. Inventory Projection — projected item quantities for remaining April days
"""
import os
import datetime
import numpy as np
import pandas as pd
import duckdb
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.chart import BarChart, LineChart, Reference

HERE     = os.path.dirname(os.path.abspath(__file__))
DB_PATH  = os.path.join(HERE, "cafe.duckdb")
OUT_PATH = os.path.join(HERE, "Fiori_Dashboard.xlsx")

# ── Palette ──────────────────────────────────────────────────────────────
C_DARK   = "1A1A2E"
C_MID    = "16213E"
C_ACCENT = "E94560"
C_GOLD   = "F5A623"
C_LIGHT  = "F0F0F0"
C_WHITE  = "FFFFFF"
C_GREEN  = "27AE60"

thin   = Side(border_style="thin", color="CCCCCC")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

TODAY          = datetime.date(2026, 4, 4)   # export date
APRIL_DAYS     = 30
DAYS_ELAPSED   = 3   # Apr 1-3 have actuals
DAYS_REMAINING = APRIL_DAYS - DAYS_ELAPSED  # 27

# April days remaining: Apr 4-30. Mondays closed (Apr 7,14,21,28 = 4 days)
REMAINING_DATES = [
    datetime.date(2026, 4, d) for d in range(4, 31)
    if datetime.date(2026, 4, d).weekday() != 0   # 0 = Monday, closed
]
ACTIVE_REMAINING = len(REMAINING_DATES)  # 23 trading days


# ── Style helpers ─────────────────────────────────────────────────────────
def hdr_fill(hex_color):
    return PatternFill("solid", fgColor=hex_color)

def hdr_font(bold=True, color=C_WHITE, size=11):
    return Font(bold=bold, color=color, size=size, name="Calibri")

def cell_font(bold=False, color="000000", size=10):
    return Font(bold=bold, color=color, size=size, name="Calibri")

def write_header_row(ws, row, headers, fill_hex=C_DARK):
    for col, text in enumerate(headers, start=1):
        c = ws.cell(row=row, column=col, value=text)
        c.fill = hdr_fill(fill_hex)
        c.font = hdr_font()
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        c.border = BORDER

def alt_fill(row_idx):
    return hdr_fill(C_LIGHT) if row_idx % 2 == 0 else hdr_fill(C_WHITE)

def money(ws, row, col, value):
    c = ws.cell(row=row, column=col, value=round(float(value or 0), 2))
    c.number_format = u'\u20b9#,##0.00'
    c.alignment = Alignment(horizontal="right")
    c.border = BORDER; c.fill = alt_fill(row); c.font = cell_font()
    return c

def num(ws, row, col, value):
    c = ws.cell(row=row, column=col, value=value)
    c.alignment = Alignment(horizontal="center")
    c.border = BORDER; c.fill = alt_fill(row); c.font = cell_font()
    return c

def txt(ws, row, col, value, bold=False, color="000000", fill=None):
    c = ws.cell(row=row, column=col, value=value)
    c.alignment = Alignment(horizontal="left")
    c.border = BORDER
    c.fill = fill if fill else alt_fill(row)
    c.font = Font(bold=bold, color=color, size=10, name="Calibri")
    return c

def pct(ws, row, col, value):
    c = ws.cell(row=row, column=col, value=round(float(value or 0) / 100, 4))
    c.number_format = "0.0%"
    c.alignment = Alignment(horizontal="center")
    c.border = BORDER; c.fill = alt_fill(row); c.font = cell_font()
    return c

def sheet_title(ws, title, span_cols, color=C_DARK):
    ws.merge_cells(f"A1:{chr(64+span_cols)}1")
    t = ws["A1"]
    t.value = title
    t.fill = hdr_fill(color)
    t.font = Font(bold=True, color=C_WHITE, size=14, name="Calibri")
    t.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 30
    ws.sheet_view.showGridLines = False


# ── Forecasting helpers ───────────────────────────────────────────────────
def compute_forecast(monthly_df, daily_df):
    """
    Returns dict with all forecast components.

    Linear regression:  fit monthly revenue on month index → extend to April
    Weighted average:   last 3 full months (Jan/Feb/Mar 2026) with weights [1,2,3]
    Blended:            60% regression + 40% weighted avg
    DoW multipliers:    from historical daily data (Mon=0, closed)
    """
    # Exclude current partial month (April 2026) from regression inputs
    today_month = pd.Timestamp(TODAY).to_period("M")
    complete    = monthly_df[
        pd.to_datetime(monthly_df["order_month"]).dt.to_period("M") < today_month
    ].copy()

    rev = complete["total_revenue"].values.astype(float)
    x   = np.arange(1, len(rev) + 1, dtype=float)

    # Linear regression
    coeffs    = np.polyfit(x, rev, 1)
    slope, intercept = coeffs
    reg_april = float(slope * (len(rev) + 1) + intercept)
    y_hat     = np.polyval(coeffs, x)
    ss_res    = np.sum((rev - y_hat) ** 2)
    ss_tot    = np.sum((rev - rev.mean()) ** 2)
    r_squared = float(1 - ss_res / ss_tot) if ss_tot > 0 else 0.0
    # Regression line covers complete months + 1 projected point (April)
    x_all    = np.arange(1, len(rev) + 2, dtype=float)
    reg_line = [float(np.polyval(coeffs, xi)) for xi in x_all]

    # Weighted average — last 3 months
    last3   = rev[-3:]
    weights = np.array([1.0, 2.0, 3.0])
    wa_april = float(np.average(last3, weights=weights))

    # Blended
    blended = 0.6 * reg_april + 0.4 * wa_april

    # April actuals (days 1-3)
    apr_actual_df = daily_df[
        daily_df["order_month"].astype(str).str.startswith("2026-04")
    ].copy()
    actual_revenue = float(apr_actual_df["daily_revenue"].sum())
    actual_orders  = int(apr_actual_df["order_count"].sum())

    # Project remaining April from blended, adjusted for actuals already in
    remaining_projected_rev = blended - actual_revenue

    # Day-of-week multipliers (0=Sun … 6=Sat in DuckDB dayofweek)
    # DuckDB dayofweek: 0=Sun,1=Mon,...,6=Sat
    # Python weekday:   0=Mon,...,6=Sun
    # Map Python weekday → DuckDB dow for joining
    daily_df2 = daily_df.copy()
    daily_df2["py_dow"] = pd.to_datetime(daily_df2["order_date"]).dt.weekday
    dow_avg = daily_df2.groupby("py_dow")["daily_revenue"].mean()
    # Monday (0) = 0 (closed)
    dow_weights = {}
    for d in range(7):
        dow_weights[d] = float(dow_avg.get(d, 0))

    # Normalise non-Monday weights relative to their mean
    open_days   = [d for d in range(7) if d != 0]
    open_avgs   = [dow_weights[d] for d in open_days]
    mean_open   = np.mean(open_avgs) if open_avgs else 1.0
    dow_mult    = {d: (dow_weights[d] / mean_open if d != 0 else 0.0) for d in range(7)}

    # Distribute remaining projected revenue across remaining active days
    remaining_weights = [dow_mult[d.weekday()] for d in REMAINING_DATES]
    total_weight      = sum(remaining_weights)
    daily_projections = {}
    for date, w in zip(REMAINING_DATES, remaining_weights):
        daily_projections[date] = (
            (w / total_weight) * remaining_projected_rev if total_weight > 0 else 0
        )

    # Projected orders (scale from historical orders/revenue ratio)
    orders_per_rev = float(daily_df2["order_count"].sum()) / float(daily_df2["daily_revenue"].sum() or 1)
    projected_orders_remaining = {
        d: round(v * orders_per_rev) for d, v in daily_projections.items()
    }

    return {
        "reg_april": reg_april,
        "wa_april":  wa_april,
        "blended":   blended,
        "r_squared": r_squared,
        "slope":     slope,
        "reg_line":  reg_line,
        "actual_revenue": actual_revenue,
        "actual_orders":  actual_orders,
        "apr_actual_df":  apr_actual_df,
        "daily_projections": daily_projections,
        "projected_orders_remaining": projected_orders_remaining,
        "dow_mult":  dow_mult,
    }


# ── Main ─────────────────────────────────────────────────────────────────
def main():
    con = duckdb.connect(DB_PATH, read_only=True)
    monthly = con.execute(
        "SELECT * FROM main.mart_monthly_stats ORDER BY order_month"
    ).fetchdf()
    daily   = con.execute(
        "SELECT * FROM main.mart_daily_stats ORDER BY order_date"
    ).fetchdf()
    tables  = con.execute(
        "SELECT * FROM main.mart_table_stats ORDER BY total_revenue DESC"
    ).fetchdf()
    items   = con.execute(
        "SELECT * FROM main.mart_top_items ORDER BY total_revenue DESC LIMIT 30"
    ).fetchdf()

    # Inventory: avg daily qty per item from Jan-Mar 2026 (most recent full quarter)
    inv_df = con.execute("""
        SELECT
            item_name,
            category,
            round(sum(quantity), 0)                                        as total_qty,
            round(sum(quantity) / count(distinct order_date), 3)           as avg_daily_qty,
            round(avg(unit_price), 2)                                      as avg_price,
            round(sum(final_total), 2)                                     as total_revenue,
            round(sum(final_total) / count(distinct order_date), 2)        as avg_daily_rev
        FROM main.stg_items
        WHERE order_date >= '2026-01-01' AND order_date < '2026-04-01'
        GROUP BY item_name, category
        HAVING sum(quantity) > 0
        ORDER BY avg_daily_rev DESC
    """).fetchdf()
    con.close()

    fc = compute_forecast(monthly, daily)

    wb = Workbook()
    wb.remove(wb.active)

    _sheet_monthly(wb, monthly, fc)
    _sheet_forecast(wb, daily, fc)
    _sheet_tables(wb, tables)
    _sheet_items(wb, items)
    _sheet_inventory(wb, inv_df, fc)

    wb.save(OUT_PATH)
    print(f"Dashboard saved: {OUT_PATH}")
    print(f"  Regression forecast April : Rs {fc['reg_april']:,.0f}  (R2={fc['r_squared']:.3f})")
    print(f"  Weighted avg forecast April: Rs {fc['wa_april']:,.0f}")
    print(f"  Blended forecast April     : Rs {fc['blended']:,.0f}")
    print(f"  Active remaining trading days: {ACTIVE_REMAINING}")


# ── Sheet 1: Monthly Trends ───────────────────────────────────────────────
def _sheet_monthly(wb, df, fc):
    ws = wb.create_sheet("Monthly Trends")
    sheet_title(ws, "FIORI ARTISANAL — Monthly Performance", 8)
    ws.column_dimensions["A"].width = 14
    for col in ["B","C","D","E","F","G","H"]:
        ws.column_dimensions[col].width = 16

    headers = ["Month","Orders","Revenue (₹)","Avg Bill (₹)",
               "Min Bill (₹)","Max Bill (₹)","Active Tables","Regression Line (₹)"]
    write_header_row(ws, 3, headers, C_MID)

    reg_line = fc["reg_line"]
    for i, row in df.iterrows():
        r = i + 4
        txt(ws, r, 1, row["month_label"], bold=True)
        num(ws, r, 2, int(row["order_count"]))
        money(ws, r, 3, row["total_revenue"])
        money(ws, r, 4, row["avg_bill_value"])
        money(ws, r, 5, row["min_bill"])
        money(ws, r, 6, row["max_bill"])
        num(ws, r, 7, int(row["active_tables"]))
        money(ws, r, 8, reg_line[i] if i < len(reg_line) else None)

    # April forecast row
    r_apr = len(df) + 4
    for col in range(1, 9):
        c = ws.cell(row=r_apr, column=col)
        c.fill = hdr_fill("FFF3CD")
        c.border = BORDER
    ws.cell(row=r_apr, column=1, value="Apr 2026 (proj)").font = Font(italic=True, bold=True, size=10, name="Calibri")
    ws.cell(row=r_apr, column=3, value=round(fc["blended"], 2)).number_format = u'\u20b9#,##0.00'
    ws.cell(row=r_apr, column=8, value=round(fc["reg_april"], 2)).number_format = u'\u20b9#,##0.00'

    data_end = len(df) + 4

    # Bar chart — revenue
    bar = BarChart()
    bar.type = "col"; bar.title = "Monthly Revenue"; bar.style = 10
    bar.y_axis.title = "Revenue (₹)"; bar.x_axis.title = "Month"
    bar.width = 22; bar.height = 12
    rev_data = Reference(ws, min_col=3, min_row=3, max_row=data_end)
    cats     = Reference(ws, min_col=1, min_row=4, max_row=data_end)
    bar.add_data(rev_data, titles_from_data=True)
    bar.set_categories(cats)
    bar.series[0].graphicalProperties.solidFill = C_ACCENT
    ws.add_chart(bar, f"A{data_end+3}")

    # Line chart — regression
    line = LineChart()
    line.title = "Revenue Trend (Linear Regression)"; line.style = 10
    line.y_axis.title = "₹"; line.x_axis.title = "Month"
    line.width = 22; line.height = 12
    reg_data = Reference(ws, min_col=8, min_row=3, max_row=data_end)
    line.add_data(reg_data, titles_from_data=True)
    line.set_categories(cats)
    line.series[0].graphicalProperties.line.solidFill = C_GOLD
    line.series[0].graphicalProperties.line.width = 25000

    # R² annotation
    ws.cell(row=data_end + 2, column=1,
            value=f"R² = {fc['r_squared']:.3f}  |  Monthly growth: ₹{fc['slope']:,.0f}/month"
    ).font = Font(italic=True, size=9, name="Calibri", color="555555")
    ws.add_chart(line, f"E{data_end+3}")


# ── Sheet 2: April Forecast ───────────────────────────────────────────────
def _sheet_forecast(wb, daily, fc):
    import pandas as pd

    ws = wb.create_sheet("April Forecast")
    sheet_title(ws, "APRIL 2026 — Revenue Forecast", 6)
    for col in ["A","B","C","D","E","F"]:
        ws.column_dimensions[col].width = 18

    # ── KPI boxes ────────────────────────────────────────────────────────
    kpis = [
        (C_DARK,   "Apr Actuals (1-3)",       f"\u20b9{fc['actual_revenue']:,.0f}"),
        (C_MID,    "Regression Forecast",      f"\u20b9{fc['reg_april']:,.0f}"),
        (C_GOLD,   "Weighted Avg Forecast",    f"\u20b9{fc['wa_april']:,.0f}"),
        (C_GREEN,  "Blended Forecast (60/40)", f"\u20b9{fc['blended']:,.0f}"),
        (C_ACCENT, "Active Days Remaining",    str(ACTIVE_REMAINING)),
        ("555555",  f"R² = {fc['r_squared']:.3f}", f"₹{fc['slope']:,.0f}/mo growth"),
    ]
    ws.row_dimensions[3].height = 22
    ws.row_dimensions[4].height = 34
    for col, (color, label, value) in enumerate(kpis, start=1):
        lc = ws.cell(row=3, column=col, value=label)
        lc.fill = hdr_fill(color); lc.font = hdr_font(size=9)
        lc.alignment = Alignment(horizontal="center", vertical="center")
        vc = ws.cell(row=4, column=col, value=value)
        vc.fill = hdr_fill(C_WHITE)
        vc.font = Font(bold=True, size=13, name="Calibri", color=color)
        vc.alignment = Alignment(horizontal="center", vertical="center")

    # ── Methodology note ─────────────────────────────────────────────────
    ws.merge_cells("A5:F5")
    note = ws["A5"]
    note.value = (
        "Blended = 60% Linear Regression (all months Jun 2025–Mar 2026) + "
        "40% Weighted Avg (Jan×1, Feb×2, Mar×3).  "
        "Daily split uses day-of-week multipliers.  Monday = closed."
    )
    note.font = Font(italic=True, size=9, name="Calibri", color="666666")
    note.alignment = Alignment(horizontal="left", wrap_text=True)
    ws.row_dimensions[5].height = 28

    # ── Actuals (Apr 1-3) ────────────────────────────────────────────────
    write_header_row(ws, 7, ["Date", "Type", "Orders", "Revenue (₹)", "Avg Bill (₹)", "Active Tables"], C_MID)
    apr_df = fc["apr_actual_df"].reset_index(drop=True)
    for i, row in apr_df.iterrows():
        r = i + 8
        txt(ws, r, 1, row["date_label"], bold=True)
        txt(ws, r, 2, "Actual")
        num(ws, r, 3, int(row["order_count"]))
        money(ws, r, 4, row["daily_revenue"])
        money(ws, r, 5, row["avg_bill_value"])
        num(ws, r, 6, int(row["active_tables"]))

    # ── Forecast rows (Apr 4-30, excl. Mondays) ──────────────────────────
    sep_row = 8 + len(apr_df)
    ws.merge_cells(f"A{sep_row}:F{sep_row}")
    sh = ws[f"A{sep_row}"]
    sh.value = f"Projected — {ACTIVE_REMAINING} active trading days remaining (Mondays excluded)"
    sh.fill = hdr_fill(C_ACCENT); sh.font = hdr_font(size=10)
    sh.alignment = Alignment(horizontal="center")

    # DoW label map (Python weekday)
    dow_label = {0:"Mon(closed)",1:"Tue",2:"Wed",3:"Thu",4:"Fri",5:"Sat",6:"Sun"}

    proj_rev    = fc["daily_projections"]
    proj_orders = fc["projected_orders_remaining"]

    for idx, date in enumerate(REMAINING_DATES):
        r = sep_row + 1 + idx
        rev_val = proj_rev.get(date, 0)
        ord_val = proj_orders.get(date, 0)

        for col in range(1, 7):
            ws.cell(row=r, column=col).fill = hdr_fill("FFF3CD")
            ws.cell(row=r, column=col).border = BORDER

        ws.cell(row=r, column=1, value=date.strftime("%d %b %Y")).font = Font(italic=True, size=10, name="Calibri")
        ws.cell(row=r, column=2, value=dow_label[date.weekday()]).font  = Font(italic=True, size=10, name="Calibri", color="888888")
        ws.cell(row=r, column=3, value=ord_val).font = Font(italic=True, size=10, name="Calibri", color="888888")
        ws.cell(row=r, column=4, value=round(rev_val, 2)).number_format = u'\u20b9#,##0.00'
        ws.cell(row=r, column=4).font = Font(italic=True, size=10, name="Calibri", color="888888")

    # ── Summary totals ────────────────────────────────────────────────────
    total_row = sep_row + 1 + len(REMAINING_DATES)
    ws.merge_cells(f"A{total_row}:C{total_row}")
    ws.cell(row=total_row, column=1, value="PROJECTED APRIL TOTAL").font = hdr_font(color=C_DARK)
    ws.cell(row=total_row, column=1).fill = hdr_fill(C_LIGHT)
    ws.cell(row=total_row, column=4, value=round(fc["blended"], 2)).number_format = u'\u20b9#,##0.00'
    ws.cell(row=total_row, column=4).font = Font(bold=True, size=12, name="Calibri", color=C_GREEN)
    ws.cell(row=total_row, column=4).fill = hdr_fill(C_LIGHT)


# ── Sheet 3: Table Performance ────────────────────────────────────────────
def _sheet_tables(wb, df):
    ws = wb.create_sheet("Table Performance")
    sheet_title(ws, "FIORI ARTISANAL — Table Performance", 8)
    ws.column_dimensions["A"].width = 10
    for col in ["B","C","D","E","F","G","H"]:
        ws.column_dimensions[col].width = 18

    headers = ["Table","Total Orders","Total Revenue (₹)","Avg Bill (₹)",
               "Min Bill (₹)","Max Bill (₹)","Days Active","Daily Avg Rev (₹)"]
    write_header_row(ws, 3, headers, C_MID)

    for i, row in df.iterrows():
        r = i + 4
        num(ws, r, 1, int(row["table_no"]))
        num(ws, r, 2, int(row["total_orders"]))
        money(ws, r, 3, row["total_revenue"])
        money(ws, r, 4, row["avg_bill_value"])
        money(ws, r, 5, row["min_bill"])
        money(ws, r, 6, row["max_bill"])
        num(ws, r, 7, int(row["days_active"]))
        money(ws, r, 8, row["avg_daily_revenue"])

    data_end = len(df) + 3
    bar = BarChart()
    bar.type = "col"; bar.title = "Revenue by Table"; bar.style = 10
    bar.y_axis.title = "Total Revenue (₹)"; bar.width = 20; bar.height = 12
    rev_data = Reference(ws, min_col=3, min_row=3, max_row=data_end)
    cats     = Reference(ws, min_col=1, min_row=4, max_row=data_end)
    bar.add_data(rev_data, titles_from_data=True)
    bar.set_categories(cats)
    bar.series[0].graphicalProperties.solidFill = C_MID
    ws.add_chart(bar, f"A{data_end+3}")


# ── Sheet 4: Top Items ────────────────────────────────────────────────────
def _sheet_items(wb, df):
    ws = wb.create_sheet("Top Items")
    sheet_title(ws, "FIORI ARTISANAL — Top Items by Revenue", 6)
    ws.column_dimensions["A"].width = 35
    ws.column_dimensions["B"].width = 25
    for col in ["C","D","E","F"]:
        ws.column_dimensions[col].width = 16

    headers = ["Item Name","Category","Times Ordered","Total Qty","Revenue (₹)","Avg Price (₹)"]
    write_header_row(ws, 3, headers, C_MID)

    for i, row in df.iterrows():
        r = i + 4
        txt(ws, r, 1, row["item_name"], bold=(i < 5))
        txt(ws, r, 2, row["category"] or "")
        num(ws, r, 3, int(row["times_ordered"]))
        num(ws, r, 4, int(row["total_qty"]))
        money(ws, r, 5, row["total_revenue"])
        money(ws, r, 6, row["avg_price"])

    data_end = len(df) + 3
    bar = BarChart()
    bar.type = "bar"; bar.title = "Top 15 Items by Revenue"; bar.style = 10
    bar.y_axis.title = "Item"; bar.x_axis.title = "Revenue (₹)"
    bar.width = 24; bar.height = 14
    top15 = min(data_end, 18)
    rev_data = Reference(ws, min_col=5, min_row=3, max_row=top15)
    cats     = Reference(ws, min_col=1, min_row=4, max_row=top15)
    bar.add_data(rev_data, titles_from_data=True)
    bar.set_categories(cats)
    bar.series[0].graphicalProperties.solidFill = C_GOLD
    ws.add_chart(bar, f"A{data_end+3}")


# ── Sheet 5: Inventory Projection ────────────────────────────────────────
def _sheet_inventory(wb, inv_df, fc):
    """
    For each item: avg daily qty (Jan-Mar 2026) × day-of-week-weighted
    remaining April days (Apr 4-30, excl. Mondays = 23 active days).
    """
    ws = wb.create_sheet("Inventory Projection")
    sheet_title(ws, "FIORI ARTISANAL — Inventory Projection (Apr 4-30)", 7)
    ws.column_dimensions["A"].width = 35
    ws.column_dimensions["B"].width = 22
    for col in ["C","D","E","F","G"]:
        ws.column_dimensions[col].width = 16

    # Methodology note
    ws.merge_cells("A2:G2")
    note = ws["A2"]
    note.value = (
        f"Baseline: Jan–Mar 2026 actual avg daily qty per item.  "
        f"Projected over {ACTIVE_REMAINING} active trading days (Apr 4-30, Mondays excluded).  "
        f"Quantities adjusted by day-of-week multipliers (weekends ~2.3× weekdays)."
    )
    note.font = Font(italic=True, size=9, name="Calibri", color="666666")
    note.alignment = Alignment(horizontal="left", wrap_text=True)
    ws.row_dimensions[2].height = 24

    # ── DoW multipliers for remaining April days ──────────────────────────
    dow_mult = fc["dow_mult"]
    # Sum of DoW weights across remaining active days
    total_dow_weight = sum(dow_mult[d.weekday()] for d in REMAINING_DATES)
    # Effective multiplier: projected active days adjusted for day mix
    # effective_days = sum(dow_mult[d]) / mean(dow_mult for open days)
    open_mults = [v for k, v in dow_mult.items() if k != 0]
    mean_mult   = float(np.mean(open_mults)) if open_mults else 1.0
    # Each item's projected qty = avg_daily_qty × sum_of_daily_multipliers
    # where sum_of_daily_multipliers normalises the active days properly
    # We rescale so that the sum equals ACTIVE_REMAINING when all mults=1
    scale = total_dow_weight / (ACTIVE_REMAINING * mean_mult) if mean_mult > 0 else 1.0

    def projected_qty(avg_daily):
        """Project total qty over remaining April active days with DoW weighting."""
        return round(
            sum(avg_daily * dow_mult[d.weekday()] for d in REMAINING_DATES), 1
        )

    # ── Category summary ─────────────────────────────────────────────────
    inv_df = inv_df.copy()
    inv_df["proj_qty"] = inv_df["avg_daily_qty"].apply(projected_qty)
    inv_df["proj_rev"] = inv_df["proj_qty"] * inv_df["avg_price"]

    cat_summary = (
        inv_df.groupby("category")
        .agg(proj_qty=("proj_qty", "sum"), proj_rev=("proj_rev", "sum"))
        .reset_index()
        .sort_values("proj_rev", ascending=False)
    )

    ws.merge_cells("A4:G4")
    ws["A4"].value = "BY CATEGORY"
    ws["A4"].fill = hdr_fill(C_MID)
    ws["A4"].font = hdr_font(size=10)
    ws["A4"].alignment = Alignment(horizontal="center")

    write_header_row(ws, 5, ["Category", "Projected Qty", "Projected Revenue (₹)", "", "", "", ""], C_MID)
    for i, row in cat_summary.iterrows():
        r = i + 6
        txt(ws, r, 1, row["category"] or "Uncategorised", bold=True)
        num(ws, r, 2, round(row["proj_qty"]))
        money(ws, r, 3, row["proj_rev"])

    cat_end = 5 + len(cat_summary)

    # ── Item detail ───────────────────────────────────────────────────────
    ws.merge_cells(f"A{cat_end+2}:G{cat_end+2}")
    ws[f"A{cat_end+2}"].value = "BY ITEM"
    ws[f"A{cat_end+2}"].fill = hdr_fill(C_MID)
    ws[f"A{cat_end+2}"].font = hdr_font(size=10)
    ws[f"A{cat_end+2}"].alignment = Alignment(horizontal="center")

    headers = ["Item Name", "Category", "Avg Daily Qty\n(Jan-Mar 2026)",
               "Active Days\nRemaining", "Projected Qty", "Projected Rev (₹)", "Avg Unit Price (₹)"]
    write_header_row(ws, cat_end + 3, headers, C_MID)

    for i, row in inv_df.iterrows():
        r = cat_end + 4 + i
        txt(ws, r, 1, row["item_name"])
        txt(ws, r, 2, row["category"] or "")
        num(ws, r, 3, row["avg_daily_qty"])
        num(ws, r, 4, ACTIVE_REMAINING)
        num(ws, r, 5, round(row["proj_qty"]))
        money(ws, r, 6, row["proj_rev"])
        money(ws, r, 7, row["avg_price"])

    item_end = cat_end + 3 + len(inv_df)

    # Top 15 items chart
    bar = BarChart()
    bar.type = "bar"; bar.title = "Top 15 Items — Projected Qty Apr 4-30"; bar.style = 10
    bar.x_axis.title = "Projected Qty"; bar.width = 24; bar.height = 14
    top15_end = min(item_end, cat_end + 18)
    qty_data = Reference(ws, min_col=5, min_row=cat_end+3, max_row=top15_end)
    cats     = Reference(ws, min_col=1, min_row=cat_end+4, max_row=top15_end)
    bar.add_data(qty_data, titles_from_data=True)
    bar.set_categories(cats)
    bar.series[0].graphicalProperties.solidFill = C_GREEN
    ws.add_chart(bar, f"A{item_end+3}")


if __name__ == "__main__":
    main()
