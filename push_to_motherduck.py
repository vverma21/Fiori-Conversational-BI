"""
One-time migration: local cafe.duckdb → MotherDuck cloud.

Usage:
    set MOTHERDUCK_TOKEN=your_token_here
    python push_to_motherduck.py

Get your token at: https://app.motherduck.com → Settings → Tokens
After running, verify at: https://app.motherduck.com (should see 'cafe' database)
"""
import duckdb
import os
import sys

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cafe.duckdb")

# Tables to migrate, in dependency order
TABLES = [
    ("raw",  "orders"),
    ("raw",  "items"),
    ("main", "stg_orders"),
    ("main", "stg_items"),
    ("main", "mart_monthly_stats"),
    ("main", "mart_daily_stats"),
    ("main", "mart_table_stats"),
    ("main", "mart_top_items"),
]


def main():
    token = os.environ.get("MOTHERDUCK_TOKEN")
    if not token:
        print("ERROR: MOTHERDUCK_TOKEN environment variable not set.")
        sys.exit(1)

    if not os.path.exists(DB_PATH):
        print(f"ERROR: Local database not found at {DB_PATH}")
        print("  Run python run_pipeline.py first.")
        sys.exit(1)

    # Step 1: Read all tables from local DB into DataFrames
    print(f"Reading local DB: {DB_PATH}")
    local = duckdb.connect(DB_PATH, read_only=True)

    # Discover what actually exists
    existing = set(
        local.execute(
            "SELECT table_schema || '.' || table_name FROM information_schema.tables"
        ).fetchall()
    )
    existing = {r[0] for r in existing}

    frames = {}
    for schema, table in TABLES:
        key = f"{schema}.{table}"
        if key not in existing:
            print(f"  Skipping {key} (not found)")
            continue
        df = local.execute(f"SELECT * FROM {key}").df()
        frames[key] = df
        print(f"  Read {key}: {len(df):,} rows")

    local.close()

    # Step 2: Push to MotherDuck
    print(f"\nConnecting to MotherDuck ...")
    md = duckdb.connect(f"md:?motherduck_token={token}")

    print("Creating 'cafe' database ...")
    md.execute("CREATE DATABASE IF NOT EXISTS cafe")
    md.execute("USE cafe")

    schema_created = set()
    for schema, table in TABLES:
        key = f"{schema}.{table}"
        if key not in frames:
            continue

        if schema not in schema_created:
            md.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
            schema_created.add(schema)

        df = frames[key]
        md.execute(f"DROP TABLE IF EXISTS {schema}.{table}")
        md.execute(f"CREATE TABLE {schema}.{table} AS SELECT * FROM df")
        print(f"  Pushed {key}: {len(df):,} rows")

    # Verify
    tables = md.execute("""
        SELECT table_schema, table_name
        FROM information_schema.tables
        WHERE table_type = 'BASE TABLE'
        ORDER BY table_schema, table_name
    """).fetchall()

    print(f"\nMigration complete. Tables in MotherDuck cafe:")
    for s, t in tables:
        print(f"  {s}.{t}")

    md.close()
    print("\nDone. Verify at: https://app.motherduck.com")


if __name__ == "__main__":
    main()
