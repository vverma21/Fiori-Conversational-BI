# Fiori Artisanal — Restaurant Analytics Pipeline
### End-to-End Data Engineering & Forecasting Project

---

## 1. Project Overview

Built a **production-grade analytics pipeline** for a restaurant (Fiori Artisanal) that transforms raw POS (Point of Sale) Excel exports into a structured data warehouse and an Excel dashboard — including revenue forecasting and inventory projection.

The pipeline covers:
- **10 months of trading data** (June 2025 – April 2026)
- **3,570 invoices** across multiple data sources
- **11,047 item-level transaction rows**
- Monthly trend analysis, statistical forecasting, and item-level inventory planning

---

## 2. Problem Statement

The restaurant's POS system exports data as raw Excel files with no standardisation. Key challenges:

### Data Quality Issues Identified
- **No column headers** in two of the three source files (headers were stored in cell formatting/styles, not as text values — had to detect them programmatically)
- **Mixed data types** in key columns — e.g. `Order No.` contained both integers (`2417`) and strings (`C1`, `C2`) representing complimentary orders
- **₹ (Rupee) symbol** in column names caused `UnicodeEncodeError` on Windows `cp1252` encoding — handled by replacing Unicode character `\u20b9` during column cleaning
- **Totals rows** embedded inside the data range of the Item Wise report (row 6 was a summary row, not data) — stripped programmatically
- **Inconsistent timestamp formats** between files (`"31 Dec 2025 22:41:56"` vs `"2026-04-03 21:29:48"`)
- **Split data sources**: 2025 data in one set of files, 2026 data in another — required merging and schema alignment
- **Python 3.14 incompatibility** with `dbt-core` (due to a `mashumaro` serialisation bug with `Optional[str]` fields) — resolved by installing Python 3.11.9 in an isolated virtual environment

### Business Logic Issue
The POS system assigns one **Invoice Number per ordering round**, not per customer visit. A table of 4 people ordering starters, then mains, then desserts generates **3 separate invoices**. This makes "average bill value" misleading if calculated naively — the figure represents a round of ordering, not a full dining experience. This was documented and surfaced in the analysis.

---

## 3. Technology Stack

| Layer | Tool | Version | Purpose |
|-------|------|---------|---------|
| Language | Python | 3.11.9 | Orchestration, ingestion, dashboard build |
| Data Warehouse | DuckDB | 1.5.1 | Local OLAP database (single `.duckdb` file) |
| Transformation | dbt-duckdb | 1.10.1 | SQL model orchestration, lineage, materialisation |
| Data Ingestion | pandas | 3.0.2 | Excel parsing, cleaning, schema normalisation |
| Statistics | numpy | 2.4.4 | Linear regression, weighted averages, DoW multipliers |
| Output | openpyxl | 3.1.5 | Excel dashboard generation with charts |
| Environment | pyenv-win + venv | — | Python version isolation |

**Why DuckDB?** DuckDB is an in-process analytical database — no server required, stores everything in a single file (`cafe.duckdb`), and runs full OLAP-style SQL (window functions, date_trunc, regexp_extract, etc.) at high speed. It's used in production at companies like Stripe, MotherDuck, and many modern data startups. It's the SQLite of analytics.

**Why dbt?** dbt (data build tool) is the industry standard for SQL-based data transformation. It provides: model dependency resolution, materialisation control (view vs table), documentation, and data lineage. Writing `{{ ref('stg_orders') }}` instead of a raw table name means dbt knows the dependency graph and runs models in the correct order.

---

## 4. Architecture

```
Raw Excel Files (POS Exports)
        │
        ▼
┌───────────────────┐
│  load_to_duckdb   │  ← pandas reads Excel, cleans schemas,
│       .py         │    writes to raw.orders + raw.items
└─────────┬─────────┘
          │
          ▼
┌─────────────────────────────────────────┐
│              cafe.duckdb                │
│                                         │
│  raw.orders   (3,570 rows)              │
│  raw.items    (11,047 rows)             │
│                                         │
│  ── dbt transformations ─────────────── │
│                                         │
│  staging/                               │
│    stg_orders  (VIEW)                   │
│    stg_items   (VIEW)                   │
│                                         │
│  marts/                                 │
│    mart_monthly_stats  (TABLE)          │
│    mart_daily_stats    (TABLE)          │
│    mart_table_stats    (TABLE)          │
│    mart_top_items      (TABLE)          │
└─────────┬───────────────────────────────┘
          │
          ▼
┌───────────────────┐
│  build_dashboard  │  ← reads mart tables, computes forecasts,
│       .py         │    writes Fiori_Dashboard.xlsx
└───────────────────┘
          │
          ▼
   Fiori_Dashboard.xlsx  (5 sheets)
```

**Data flow is strictly one-directional.** Source files are never modified. DuckDB is the single source of truth. dbt models are the only place where business logic lives.

---

## 5. Data Ingestion (`load_to_duckdb.py`)

### Source Files
| File | Rows | Content |
|------|------|---------|
| `Order_Listing_2026_04_03.xlsx` | 2,411 | One row per invoice, Jun–Dec 2025. Has timestamps, table number, payment type, grand total |
| `Item_Wise_Report_2025.xlsx` | 6,716 | One row per item, Jun–Dec 2025. Has item name, category, qty, unit price |
| `Item_Wise_Report_2026.xlsx` | 4,883 | One row per item, Jan–Apr 2026. Same schema |

### Key Engineering Decisions

**Column name normalisation:**
```python
def clean_col(c):
    return (str(c)
        .replace("\u20b9", "inr")   # ₹ symbol
        .replace(" ", "_")
        .replace("(", "").replace(")", "")
        .lower().strip("_"))
```

**Synthesising 2026 order rows:** The 2026 export only had item-level data (no order-level summary file). To get one row per invoice for 2026, the items were **grouped by Invoice No.** and aggregated — summing `final_total`, `discount`, `tax`, taking the earliest timestamp as `created_at`, and re-constructing `order_type` as `"Dine In (table_no)"` to match the 2025 schema:

```python
orders_2026 = df_2026.groupby("invoice_no").agg(
    created_at=("order_timestamp", "min"),
    table_no=("table_no", "first"),
    grand_total_inr=("final_total", "sum"),
    total_tax_inr=("tax", "sum"),
    ...
)
orders_2026["order_type"] = "Dine In (" + orders_2026["table_no"].astype(str) + ")"
```

This is a **schema harmonisation** pattern — making heterogeneous sources conform to a single schema before loading.

**Data quality filter:** Records before `2025-06-15` were excluded (identified as test/dummy data based on order volume anomalies).

---

## 6. dbt Transformation Layer

### Model Hierarchy

```
raw.orders ──► stg_orders (VIEW)
                    │
                    ├──► mart_monthly_stats (TABLE)
                    ├──► mart_daily_stats   (TABLE)
                    └──► mart_table_stats   (TABLE)

raw.items  ──► stg_items  (VIEW)
                    └──► mart_top_items     (TABLE)
                    └──► [inventory query in build_dashboard.py]
```

### Staging Models (Views)

**`stg_orders`** — cleans and standardises the orders table:
- Extracts table number from `"Dine In (3)"` using `regexp_extract(order_type, '\((\d+)\)', 1)`
- Casts timestamps to proper `TIMESTAMP` type
- Computes `order_date` and `order_month` using `date_trunc()`
- Filters out null amounts and zero-value orders
- Renames columns to business-friendly names

**`stg_items`** — cleans the item-level table:
- Casts numeric columns (`price`, `qty`, `sub_total`) using `try_cast()` to safely handle any remaining strings
- Normalises `table_no` (stored as object in pandas, cast to integer in SQL)
- Trims whitespace from `item_name` and `category`

### Mart Models (Tables)

Staging models are views (no storage cost, always fresh). Mart models are materialised as **tables** for query performance — the dashboard reads from these directly.

**`mart_monthly_stats`:** Aggregates by `order_month` — order count, total revenue, avg/min/max bill value, active table count, discount totals. The `strftime()` function formats dates as `"Jun 2025"` for display.

**`mart_daily_stats`:** Same but at day granularity. Used for: day-of-week analysis, current month actuals, and as the input for DoW multiplier calculation.

**`mart_table_stats`:** Revenue, orders, and average bill per table number. Includes `days_active` (distinct order dates) and `avg_daily_revenue` (total / days_active) — this normalises for tables that may have been out of service.

**`mart_top_items`:** Aggregated by `item_name` and `category` — times ordered, total quantity, total revenue, average price. Sorted by revenue.

---

## 7. Forecasting Methodology (`build_dashboard.py → compute_forecast()`)

### The Problem with Simple Averages
A flat daily average ignores growth. The cafe's revenue grew from **₹1.63L in June 2025 to ₹5.31L in March 2026** — an upward trend that a naive average would significantly underestimate.

### Method 1: Linear Regression (60% weight)

Using `numpy.polyfit` on complete monthly revenue data:

```python
x      = np.arange(1, len(rev) + 1)   # month index: 1, 2, 3, ..., 10
coeffs = np.polyfit(x, rev, 1)        # fits: revenue = slope × month + intercept
reg_april = np.polyval(coeffs, len(rev) + 1)   # extrapolate to month 11
```

**R² = 0.941** — meaning 94.1% of the variance in monthly revenue is explained by the linear time trend. This is an excellent fit, confirming the growth is consistent and predictable.

The **slope (₹37,000/month)** tells the story: the cafe has been adding ~₹37K in monthly revenue every month on average.

**Why only complete months?** April 2026 has only 3 days of data (₹40,419). Including it in the regression would make the trend appear to collapse, producing a misleading low R² and wrong slope. Incomplete months are excluded from the model inputs.

### Method 2: Weighted Moving Average (40% weight)

Uses the last 3 complete months (Jan, Feb, Mar 2026) with increasing weights:

```python
last3   = rev[-3:]               # Jan, Feb, Mar revenues
weights = [1.0, 2.0, 3.0]       # Mar counts 3×, Jan counts 1×
wa_april = np.average(last3, weights=weights)
```

This anchors the forecast to recent reality. If the cafe had a sudden operational change (new menu, expansion, closing days), the weighted average captures it faster than the regression line would.

### Blended Forecast

```python
blended = 0.6 * reg_april + 0.4 * wa_april
```

60% regression (respects long-term trend) + 40% weighted average (respects recent context). This is the figure displayed as the primary forecast: **₹5,63,384**.

### Day-of-Week Adjustment

From historical `mart_daily_stats`:

| Day | Avg Daily Revenue | Multiplier |
|-----|------------------|------------|
| Monday | ₹0 (closed) | 0.0 |
| Tuesday | ₹8,653 | 0.64 |
| Wednesday | ₹8,994 | 0.67 |
| Thursday | ₹8,487 | 0.63 |
| Friday | ₹10,610 | 0.79 |
| Saturday | ₹19,287 | 1.43 |
| Sunday | ₹21,443 | 1.59 |

These multipliers normalise each day relative to the mean open-day revenue. The remaining 27 days of April (Apr 4–30) include **4 Mondays (closed) = 23 active trading days**. The blended monthly forecast is distributed across these 23 days weighted by their DoW multiplier — so Saturday Apr 5 gets ~2.3× the projected revenue of Tuesday Apr 8.

---

## 8. Inventory Projection

### Baseline
Item-level baseline uses **Jan–Mar 2026 only** (the most recent complete quarter, 90 days). This avoids holiday-season distortion from Dec 2025 inflating projections.

```sql
SELECT item_name, category,
       round(sum(quantity) / count(distinct order_date), 3) as avg_daily_qty
FROM main.stg_items
WHERE order_date >= '2026-01-01' AND order_date < '2026-04-01'
GROUP BY item_name, category
```

### Projection Formula
For each item, for each remaining day in April:

```python
projected_qty_on_day = avg_daily_qty × dow_multiplier[day.weekday()]
total_projected_qty  = sum(projected_qty_on_day for day in REMAINING_DATES)
```

This means a café favourite like Cappuccino (avg 8.4/day) is projected higher on weekends (~13/day) and lower on weekdays (~6/day) — reflecting actual demand patterns rather than applying a flat daily figure.

### Output
The **Inventory Projection** sheet shows:
1. **Category summary** — total projected qty and revenue by food/drink category (useful for bulk supplier orders)
2. **Item detail** — every item with avg daily qty baseline, 23 active days remaining, projected total qty, and projected revenue

---

## 9. Excel Dashboard (`Fiori_Dashboard.xlsx`)

Built programmatically with `openpyxl`. No manual formatting — every cell, style, chart, and layout is code-generated. This means the dashboard can be **regenerated in seconds** whenever new POS data is exported.

### Sheets

| Sheet | Content |
|-------|---------|
| **Monthly Trends** | Bar chart (actual revenue by month) + line chart (regression line), data table with all metrics, April projected row in gold |
| **April Forecast** | KPI boxes showing blended/regression/weighted-avg forecasts, Apr 1-3 actuals, Apr 4-30 daily projections with DoW labels, methodology note |
| **Table Performance** | Revenue, orders, avg bill, days active per table. Bar chart. Identifies highest-value tables |
| **Top Items** | Top 30 items by revenue. Horizontal bar chart top 15. Times ordered, total qty, avg price |
| **Inventory Projection** | Category-level and item-level projected quantities for Apr 4-30, adjusted for day-of-week demand patterns |

### Styling approach
- Consistent dark navy (`#1A1A2E`) header palette with red accent (`#E94560`) and gold highlight (`#F5A623`)
- Alternating row fills for readability
- ₹ number format applied via `openpyxl` number format strings
- All charts embedded at fixed positions below their data tables
- Grid lines disabled on all sheets

---

## 10. Results

| Metric | Value |
|--------|-------|
| Data coverage | Jun 2025 – Apr 2026 (10 months) |
| Total invoices | 3,570 |
| Total item rows | 11,047 |
| Monthly revenue growth | ₹37,000/month (linear trend) |
| R² of regression model | **0.941** |
| April 2026 blended forecast | **₹5,63,384** |
| Active remaining trading days | 23 (4 Mondays excluded) |
| Pipeline runtime | ~15 seconds end-to-end |

---

## 11. How to Re-run

When new POS exports are available:

1. Drop the new Excel files into `c:\Projects\Basic fiori\`
2. Update the filenames in `load_to_duckdb.py` if needed
3. Run the full pipeline:

```bash
cd "c:/Projects/Basic fiori/restaurant_analytics"
.venv/Scripts/python load_to_duckdb.py
# Then run dbt:
.venv/Scripts/dbt run --profiles-dir dbt_project/ --project-dir dbt_project/
# Then build dashboard:
.venv/Scripts/python build_dashboard.py
```

Or use the single orchestrator:
```bash
.venv/Scripts/python run_pipeline.py
```

---

## 12. CV / LinkedIn Bullet Points

These are suggested bullet points you can use directly:

> **Built an end-to-end restaurant analytics pipeline** using Python, DuckDB, and dbt — ingesting raw POS Excel exports, transforming them through a layered data warehouse, and generating an automated Excel dashboard covering 3,570 invoices across 10 months of trading data.

> **Designed and implemented a revenue forecasting model** combining linear regression (R²=0.941) and weighted moving averages, with day-of-week demand adjustment — projecting monthly revenue and per-item inventory requirements for forward planning.

> **Identified and resolved a data model issue** in the POS system where invoice-per-round semantics were misrepresenting average bill values — documented the finding and surfaced it through the analytics layer.

> **Engineered a schema harmonisation pipeline** to merge two heterogeneous data sources (2025 order-level and 2026 item-level exports) into a unified DuckDB schema — handling encoding issues, mixed types, embedded totals rows, and synthetic order reconstruction from item-level data.

---

## 13. Interview Talking Points

**"Walk me through the tech stack and why you chose it."**
> "I used DuckDB as the analytical store because it's zero-infrastructure — everything lives in a single file. No Postgres, no server, no connection strings. It supports full analytical SQL including window functions and regex. dbt sits on top of it to handle the transformation layer — so I have proper model dependency management, and any junior analyst can read the SQL and understand what each model does. pandas does the heavy lifting for reading Excel since openpyxl doesn't handle complex layouts well. And everything outputs back to Excel because that's what the client actually uses."

**"What was the hardest engineering challenge?"**
> "Two things. First, the 2026 data export only had item-level granularity — no order summary. I had to reconstruct order rows by grouping on invoice number and aggregating, then align the derived schema to match the 2025 order file before loading both into DuckDB. Second, dbt wouldn't run on Python 3.14 due to a mashumaro serialisation bug in the dependency chain. I diagnosed it from the stack trace, determined it was a compatibility issue rather than a config error, installed Python 3.11 in an isolated venv, and kept the 3.14 install untouched. Both issues required understanding the full stack rather than just patching the symptom."

**"How does the forecasting work?"**
> "I use a blended model — 60% linear regression fitted on complete monthly revenue data, 40% weighted moving average of the last 3 months with recency weighting. Regression captures the long-term growth trend (R²=0.941, ₹37K/month growth) while the weighted average anchors it to recent reality. The monthly forecast is then distributed across remaining trading days weighted by day-of-week multipliers derived from historical daily data — so Saturdays get roughly 2.3× the revenue of a Tuesday, and Mondays are zero because the café is closed."

**"How would you scale this?"**
> "The architecture already mirrors a proper modern data stack — you'd swap DuckDB for BigQuery or Snowflake, replace the Python ingestion script with Airbyte or Fivetran, keep dbt as-is since it's cloud-agnostic, and swap openpyxl for Looker, Metabase, or a Streamlit app. The dbt SQL models wouldn't change at all. The biggest change would be moving from file-based exports to a live API connection with the POS system."

---

## 14. Conversational BI Layer — Streamlit + OpenAI (`chat_app.py`)

### Overview

After completing the pipeline and dashboard, the project was extended with a **natural language query interface** — allowing the café owner to ask plain English questions about their data and receive data-backed answers in real time, without writing SQL.

**Live URL:** `fiori-datachat.streamlit.app`
**Stack:** Streamlit · OpenAI GPT-4o · DuckDB · MotherDuck

---

### Architecture

```
Café Owner (Browser)
        │
        ▼
┌─────────────────────────┐
│   Streamlit Cloud       │  ← Hosts the web app (free tier)
│   chat_app.py           │
│                         │
│  Password gate          │  ← Simple shared-secret auth
│  Model selector         │  ← Live model list from OpenAI API
│  Chat UI                │  ← st.chat_input / st.chat_message
│                         │
│  Agentic loop ──────────┼──► OpenAI GPT-4o (tool use)
│                         │           │
│  execute_query() ◄──────┼───────────┘
│         │               │
└─────────┼───────────────┘
          │
          ▼
   MotherDuck (cloud DuckDB)
   md:cafe  ←  mirrored from local cafe.duckdb
```

**Data flow:**
1. User types a question in plain English
2. GPT-4o decides what SQL is needed and calls the `query_database` tool
3. The tool runs the SQL against MotherDuck (cloud-hosted DuckDB)
4. Results are returned to GPT-4o as a markdown table
5. GPT-4o formats a plain English response with the numbers
6. The SQL and result table are shown in a collapsible expander

---

### Key Technical Decisions

**Why OpenAI tool use (function calling) instead of a simple prompt?**

A naive approach would paste the user question + schema into a prompt and ask GPT to generate SQL, then run it. The problem: GPT might hallucinate table names, the SQL might fail, and there's no retry mechanism. Tool use (agentic loop) is more robust:

```
while stop_reason == "tool_calls":
    sql, explanation = extract tool call from response
    result = execute_query(sql)
    feed result back as tool_result message
    call GPT again with updated context
```

If the SQL fails, the error is fed back to GPT which can correct and retry — without any manual intervention. The loop continues until GPT returns `stop_reason == "end_turn"` with a natural language answer.

**Dynamic schema injection:**

Rather than hardcoding table definitions, the schema is read from `information_schema.columns` at startup:

```python
@st.cache_resource
def build_schema_context() -> str:
    df = con.execute("""
        SELECT table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'main'
          AND table_name NOT LIKE '%raw%'
        ORDER BY table_name, ordinal_position
    """).df()
```

This means: add a new dbt mart model → push to MotherDuck → it automatically appears in the LLM's context with zero code changes. The schema is self-documenting and self-updating.

**Live model selector:**

The model dropdown fetches available GPT models directly from the OpenAI API at startup (`client.models.list()`), filtered to chat-capable models only. The café owner can pick between GPT-4o (best quality), GPT-4o-mini (faster), or any newer model released since this was written — without any code changes.

**Conversation memory:**

Full conversation history is passed to the API on each turn, enabling follow-up questions:

```
"What was our best month?" → March 2026 (Rs 5,31,000)
"How does that compare to the same month last year?" → GPT queries again with context
```

The history is stored in `st.session_state.messages` — Streamlit's native state that persists across rerenders but resets on page refresh.

---

### Data Migration (`push_to_motherduck.py`)

The local `cafe.duckdb` was migrated to MotherDuck cloud in one script:

```python
local = duckdb.connect(DB_PATH, read_only=True)
for schema, table in TABLES:
    df = local.execute(f"SELECT * FROM {schema}.{table}").df()
    frames[key] = df

md = duckdb.connect(f"md:?motherduck_token={token}")
md.execute("CREATE DATABASE IF NOT EXISTS cafe")
for schema, table in TABLES:
    md.execute(f"CREATE TABLE {schema}.{table} AS SELECT * FROM df")
```

The script reads all tables into pandas DataFrames first (to avoid DuckDB file lock conflicts), then pushes them to MotherDuck. 8 tables, ~15,000 rows, completes in under 10 seconds.

---

### Authentication

A lightweight shared-secret password gate runs before any UI is rendered:

```python
def check_password():
    correct = _get_secret("APP_PASSWORD")
    if st.session_state.get("authenticated"):
        return True
    pwd = st.text_input("Password", type="password")
    if st.button("Enter"):
        if pwd == correct:
            st.session_state.authenticated = True
            st.rerun()
```

The password is stored in Streamlit Cloud's secrets manager (not in the repository). The app is a private link shared directly with the café owner — no public indexing.

---

### Brand Design

The UI is styled to match the Fiori Artisanal brand identity extracted from the café logo:

| Element | Value |
|---------|-------|
| Background | Warm cream `#FFFBF0` |
| Sidebar | Black `#1A1A1A` |
| Primary accent | Golden yellow `#F2C94C` |
| Secondary accent | Leaf green `#6B9E4E` |
| Heading font | Playfair Display (serif — matches logo aesthetic) |
| Body font | Inter |

Custom CSS is injected via `st.markdown(unsafe_allow_html=True)`. The `.streamlit/config.toml` forces light theme base to prevent Streamlit's dark mode from overriding the palette.

---

### CV Bullet Points (Streamlit / Chat Layer)

> **Built a conversational BI interface** on top of a restaurant analytics pipeline — allowing non-technical café owners to query 10 months of sales data in plain English, powered by OpenAI GPT-4o function calling and DuckDB, deployed on Streamlit Cloud.

> **Implemented an agentic SQL generation loop** using OpenAI tool use — GPT-4o generates DuckDB SQL, executes it against a cloud database, feeds results back into context, and retries on error, producing a natural language answer with zero manual SQL.

> **Designed a self-updating schema injection system** — the LLM's context is built from `information_schema` at runtime, so new data models automatically appear in the AI's knowledge without code changes.

> **Deployed a full-stack data product** — local DuckDB pipeline → MotherDuck cloud migration → Streamlit Cloud hosting → brand-styled UI with password auth — accessible via a shareable URL with no installation required.

---

### Interview Talking Points (Chat Layer)

**"How does the text-to-SQL work?"**
> "I use OpenAI's function calling (tool use) rather than a simple prompt-and-parse approach. The LLM is given a `query_database` tool with a JSON schema. When the user asks a question, GPT decides what SQL is needed, calls the tool, gets back the result as a markdown table, and then writes a natural language answer. If the SQL fails, the error is fed back into the conversation and GPT corrects itself — it's a self-healing loop. The key insight is that tool use is more reliable than asking the LLM to output SQL directly, because it keeps the response and the execution separate."

**"Why DuckDB and MotherDuck rather than Postgres or BigQuery?"**
> "DuckDB is an in-process OLAP engine — the same engine that runs locally runs in the cloud with MotherDuck. There's zero schema migration, no ORM, no connection pool — you attach to the same `.duckdb` file format and query it with identical SQL. For a small café dataset (15,000 rows), DuckDB returns results in milliseconds. MotherDuck's free tier was sufficient, and the architecture could scale to BigQuery by changing one connection string. It's the right tool at this data volume."

**"How did you handle the LLM knowing your schema?"**
> "Dynamically — at startup the app queries `information_schema.columns` and builds a description of every mart and staging table with their column names and types. This gets injected into the system prompt. The advantage is it's always in sync: add a new dbt model, push to MotherDuck, and the LLM automatically knows about it on next app load. No hardcoded schema strings, no manual maintenance."
