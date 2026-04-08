"""
Load Excel files into DuckDB (raw schema).
Run this before dbt.

Sources:
  - Order_Listing (Jun-Dec 2025)         → raw.orders
  - Item_Wise 2025 (Jun-Dec 2025)        → raw.items
  - Item_Wise 2026 (Jan-Apr 2026)        → appended to raw.items
                                         → also synthesized into raw.orders
                                           (one derived order row per invoice)
"""
import duckdb
import pandas as pd
import os

DB_PATH  = os.path.join(os.path.dirname(__file__), "cafe.duckdb")
DATA_DIR = os.path.dirname(os.path.dirname(__file__))
DATA_START = "2025-06-15"

ITEMS_2025 = "Item_Wise_Report_With_Bill_No._2026_04_03_18_17_12.xlsx"
ITEMS_2026 = "Item_Wise_Report_With_Bill_No._2026_04_04_08_49_47.xlsx"
ORDERS_2025 = "Order_Listing_2026_04_03_05_17_28.xlsx"


def clean_col(c):
    return (
        str(c)
        .replace("\u20b9", "inr")
        .replace(" ", "_")
        .replace("(", "")
        .replace(")", "")
        .replace(".", "")
        .replace("/", "_")
        .lower()
        .strip("_")
    )


def _read_item_file(filename):
    path = os.path.join(DATA_DIR, filename)
    print(f"  Reading {filename} ...")
    df = pd.read_excel(path, header=5)
    df = df.iloc[1:].reset_index(drop=True)   # drop totals row
    df.columns = [clean_col(c) for c in df.columns]
    df = df.rename(columns={"timestamp": "order_timestamp"})
    df["order_timestamp"] = pd.to_datetime(df["order_timestamp"], errors="coerce")
    df = df[df["order_timestamp"].notna() & df["invoice_no"].notna()].copy()
    for col in ["table_no", "variation", "hsn"]:
        if col in df.columns:
            df[col] = df[col].astype(str).replace("nan", None)
    return df


def load_orders(con):
    path = os.path.join(DATA_DIR, ORDERS_2025)
    print(f"Reading orders from {ORDERS_2025} ...")
    df = pd.read_excel(path, header=4)
    df.columns = [clean_col(c) for c in df.columns]
    df["created_at"] = pd.to_datetime(
        df["created"], format="%d %b %Y %H:%M:%S", errors="coerce"
    )
    df = df[df["created_at"] >= DATA_START].copy()
    df = df[df["order_no"].notna()].copy()
    df = df[df["order_no"].apply(lambda x: str(x).replace(".0", "").isdigit())].copy()
    df["order_no"] = df["order_no"].apply(lambda x: int(str(x).replace(".0", "")))

    con.execute("CREATE SCHEMA IF NOT EXISTS raw")
    con.execute("DROP TABLE IF EXISTS raw.orders")
    con.execute("CREATE TABLE raw.orders AS SELECT * FROM df")
    print(f"  raw.orders: {len(df)} rows (Jun-Dec 2025)")


def load_items_and_synthesize_2026_orders(con):
    # ── Load both item files ──────────────────────────────────────────────
    df_2025 = _read_item_file(ITEMS_2025)
    df_2025 = df_2025[df_2025["order_timestamp"] >= DATA_START].copy()

    df_2026 = _read_item_file(ITEMS_2026)

    items = pd.concat([df_2025, df_2026], ignore_index=True)
    items = items[items["order_timestamp"].notna()].copy()

    con.execute("DROP TABLE IF EXISTS raw.items")
    con.execute("CREATE TABLE raw.items AS SELECT * FROM items")
    print(f"  raw.items: {len(items)} rows total "
          f"({len(df_2025)} from 2025, {len(df_2026)} from 2026)")

    # ── Synthesize 2026 order rows from item file ─────────────────────────
    # Group by invoice → one order row per invoice
    num_cols = ["price", "qty", "sub_total", "discount", "tax", "final_total"]
    for c in num_cols:
        df_2026[c] = pd.to_numeric(df_2026[c], errors="coerce").fillna(0)

    orders_2026 = (
        df_2026.groupby("invoice_no")
        .agg(
            created_at=("order_timestamp", "min"),
            table_no=("table_no", "first"),
            my_amount_inr=("sub_total", "sum"),
            total_discount_inr=("discount", "sum"),
            total_tax_inr=("tax", "sum"),
            grand_total_inr=("final_total", "sum"),
        )
        .reset_index()
        .rename(columns={"invoice_no": "order_no"})
    )

    orders_2026["order_no"] = pd.to_numeric(
        orders_2026["order_no"], errors="coerce"
    ).astype("Int64")
    orders_2026 = orders_2026[orders_2026["order_no"].notna()].copy()

    # Build order_type from table_no, then drop table_no (not a column in raw.orders)
    orders_2026["order_type"] = "Dine In (" + orders_2026["table_no"].astype(str) + ")"
    orders_2026 = orders_2026.drop(columns=["table_no"])

    orders_2026["sub_order_type"] = "Dine in"
    orders_2026["created"] = orders_2026["created_at"].dt.strftime("%d %b %Y %H:%M:%S")
    orders_2026["payment_type"] = None
    orders_2026["status"] = "Completed"
    orders_2026["delivery_charge_inr"] = 0.0
    orders_2026["container_charge_inr"] = 0.0
    orders_2026["round_off_inr"] = 0.0

    con.execute("INSERT INTO raw.orders BY NAME SELECT * FROM orders_2026")
    print(f"  raw.orders: +{len(orders_2026)} synthesized 2026 rows appended")
    total = con.execute("SELECT count(*) FROM raw.orders").fetchone()[0]
    print(f"  raw.orders total: {total} rows")


if __name__ == "__main__":
    con = duckdb.connect(DB_PATH)
    load_orders(con)
    load_items_and_synthesize_2026_orders(con)
    con.close()
    print("\nDone. DuckDB ready at:", DB_PATH)
