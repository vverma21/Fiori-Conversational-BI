"""
Orchestrates the full pipeline:
  1. Load Excel → cafe.duckdb (raw schema)
  2. Run dbt transformations
  3. Build Excel dashboard
"""
import os
import sys
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(HERE, "cafe.duckdb")
DBT_DIR = os.path.join(HERE, "dbt_project")


def run(cmd, cwd=None, env=None):
    print(f"\n>>> {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd, env=env)
    if result.returncode != 0:
        print(f"ERROR: command failed with code {result.returncode}")
        sys.exit(result.returncode)


if __name__ == "__main__":
    # Step 1: Load Excel files into DuckDB
    print("=" * 60)
    print("STEP 1: Loading Excel files into cafe.duckdb ...")
    print("=" * 60)
    run([sys.executable, os.path.join(HERE, "load_to_duckdb.py")])

    # Step 2: Run dbt
    print("\n" + "=" * 60)
    print("STEP 2: Running dbt transformations ...")
    print("=" * 60)
    dbt_env = os.environ.copy()
    dbt_env["CAFE_DB_PATH"] = DB_PATH
    dbt_exe = os.path.join(
        os.path.dirname(sys.executable), "dbt"
    )
    # fallback to python -m dbt if dbt not on PATH
    if not os.path.exists(dbt_exe) and not os.path.exists(dbt_exe + ".exe"):
        dbt_cmd = [sys.executable, "-m", "dbt"]
    else:
        dbt_cmd = [dbt_exe]

    run(dbt_cmd + ["run", "--profiles-dir", DBT_DIR], cwd=DBT_DIR, env=dbt_env)

    # Step 3: Build Excel dashboard
    print("\n" + "=" * 60)
    print("STEP 3: Building Excel dashboard ...")
    print("=" * 60)
    run([sys.executable, os.path.join(HERE, "build_dashboard.py")])

    print("\n" + "=" * 60)
    print("Pipeline complete!")
    print("Dashboard: " + os.path.join(HERE, "Fiori_Dashboard.xlsx"))
    print("=" * 60)
