"""
Fiori Artisanal — Multi-Panel Command Center

3 specialised AI panels:
  1. Data Chat     — query sales & analytics data via SQL
  2. Around Cafe   — web search for local events, weather, traffic (Whitefield, Bengaluru)
  3. Owner Console — private cost management (separate password)

Local dev:
    set OPENAI_API_KEY=sk-...
    set OWNER_PASSWORD=your-owner-pin
    streamlit run chat_app.py

Production (Streamlit Cloud):
    Set MOTHERDUCK_TOKEN, OPENAI_API_KEY, APP_PASSWORD, OWNER_PASSWORD in secrets UI.
"""
import os
import re
import json
import datetime
import duckdb
import openai
import streamlit as st
import pandas as pd
from duckduckgo_search import DDGS

# ── Config ──────────────────────────────────────────────────────────────────
LOCAL_DB  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cafe.duckdb")
LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fiorilogo.jpeg")
CAFE_LOCATION = "Whitefield, Bengaluru, Karnataka, India"

st.set_page_config(
    page_title="Fiori Artisanal — Command Center",
    page_icon=LOGO_PATH if os.path.exists(LOGO_PATH) else "☕",
    layout="wide",
)

# ── Helpers ──────────────────────────────────────────────────────────────────
def _get_secret(key: str):
    try:
        return st.secrets[key]
    except Exception:
        return os.environ.get(key)

# ── App-level password gate ───────────────────────────────────────────────────
def check_password():
    correct = _get_secret("APP_PASSWORD")
    if not correct:
        return True
    if st.session_state.get("authenticated"):
        return True
    with st.container():
        _, col2, _ = st.columns([1, 1, 1])
        with col2:
            if os.path.exists(LOGO_PATH):
                st.image(LOGO_PATH, width=200)
            st.markdown("### Welcome to Fiori Artisanal")
            pwd = st.text_input("Password", type="password", key="pwd_input")
            if st.button("Enter", use_container_width=False):
                if pwd == correct:
                    st.session_state.authenticated = True
                    st.rerun()
                else:
                    st.error("Incorrect password")
    return False

if not check_password():
    st.stop()

# ── Brand CSS ─────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@700&family=Inter:wght@400;500&display=swap');

/* ── Global ── */
html, body, [data-testid="stAppViewContainer"] {
    background-color: #FFFBF0;
    color: #1A1A1A;
    font-family: 'Inter', sans-serif;
}

/* ── Sidebar ── */
[data-testid="stSidebar"] {
    background-color: #1A1A1A !important;
}

/* All text in sidebar defaults to cream */
[data-testid="stSidebar"] p,
[data-testid="stSidebar"] span,
[data-testid="stSidebar"] div,
[data-testid="stSidebar"] label {
    color: #FFFBF0 !important;
}

/* Section headings golden */
[data-testid="stSidebar"] strong {
    color: #F2C94C !important;
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 1px;
}

/* Divider */
[data-testid="stSidebar"] hr {
    border-color: #333 !important;
}

/* Sidebar buttons */
[data-testid="stSidebar"] .stButton button {
    background-color: #2A2A2A !important;
    color: #FFFBF0 !important;
    border: 1px solid #444 !important;
    border-radius: 6px !important;
    font-size: 0.8rem !important;
    text-align: left !important;
    padding: 6px 10px !important;
    transition: all 0.15s;
}
[data-testid="stSidebar"] .stButton button:hover {
    background-color: #F2C94C !important;
    color: #1A1A1A !important;
    border-color: #F2C94C !important;
}

/* Clear / lock button: red outline */
[data-testid="stSidebar"] .stButton:last-of-type button {
    background-color: transparent !important;
    color: #e05c5c !important;
    border-color: #e05c5c !important;
}
[data-testid="stSidebar"] .stButton:last-of-type button:hover {
    background-color: #e05c5c !important;
    color: #fff !important;
}

/* ── Main title ── */
h1 {
    font-family: 'Playfair Display', serif !important;
    color: #1A1A1A !important;
    letter-spacing: -0.5px;
}

/* ── Chat messages ── */
[data-testid="stChatMessage"] {
    background-color: #fff !important;
    border: 1px solid #EDE8DA !important;
    border-radius: 12px !important;
    margin-bottom: 8px;
    padding: 4px 8px;
}
[data-testid="stChatMessage"]:has([data-testid="chatAvatarIcon-user"]) {
    background-color: #FFF8DC !important;
    border-color: #F2C94C !important;
}

/* ── Chat input ── */
[data-testid="stChatInput"] textarea {
    background-color: #fff !important;
    border: 2px solid #F2C94C !important;
    border-radius: 10px !important;
    font-family: 'Inter', sans-serif !important;
    color: #1A1A1A !important;
}
[data-testid="stChatInput"] textarea:focus {
    border-color: #6B9E4E !important;
    box-shadow: 0 0 0 2px rgba(107,158,78,0.2) !important;
}
[data-testid="stChatInput"] button {
    background-color: #F2C94C !important;
    color: #1A1A1A !important;
    border-radius: 8px !important;
}

/* ── Expanders ── */
[data-testid="stExpander"] {
    border: 1px solid #EDE8DA !important;
    border-radius: 8px !important;
    background-color: #FAFAF5 !important;
}
[data-testid="stExpander"] summary {
    font-size: 0.85rem !important;
    color: #6B9E4E !important;
    font-weight: 500 !important;
}

/* ── Dataframe ── */
[data-testid="stDataFrame"] {
    border: 1px solid #EDE8DA !important;
    border-radius: 8px !important;
}

/* ── Metrics in sidebar ── */
[data-testid="stSidebar"] [data-testid="stMetric"] {
    background-color: #2A2A2A !important;
    border: 1px solid #444 !important;
    border-radius: 8px !important;
    padding: 8px 12px !important;
    margin-bottom: 6px !important;
}
[data-testid="stSidebar"] [data-testid="stMetricLabel"] > div,
[data-testid="stSidebar"] [data-testid="stMetricLabel"] p {
    color: #aaa !important;
    font-size: 0.72rem !important;
}
[data-testid="stSidebar"] [data-testid="stMetricValue"] > div,
[data-testid="stSidebar"] [data-testid="stMetricValue"] p {
    color: #FFFBF0 !important;
    font-size: 0.95rem !important;
    font-weight: 600 !important;
}

/* ── Selectbox in sidebar ── */
[data-testid="stSidebar"] [data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    background-color: #2A2A2A !important;
    border-color: #555 !important;
}
[data-testid="stSidebar"] [data-testid="stSelectbox"] div[data-baseweb="select"] span,
[data-testid="stSidebar"] [data-testid="stSelectbox"] div[data-baseweb="select"] div {
    color: #FFFBF0 !important;
}
[data-testid="stSidebar"] [data-testid="stSelectbox"] svg {
    fill: #F2C94C !important;
}

/* ── Caption / small text ── */
.stCaption {
    color: #6B9E4E !important;
    font-style: italic;
}

/* ── Divider ── */
hr { border-color: #EDE8DA; }

/* ── Radio buttons in sidebar ── */
[data-testid="stSidebar"] [data-testid="stRadio"] label {
    font-size: 0.9rem !important;
    padding: 4px 0 !important;
}
</style>
""", unsafe_allow_html=True)


# ── Database connection (writable — needed for Owner Console) ─────────────────
@st.cache_resource
def get_connection():
    token = _get_secret("MOTHERDUCK_TOKEN")
    if token:
        return duckdb.connect(f"md:cafe?motherduck_token={token}")
    return duckdb.connect(LOCAL_DB)


_DML_PATTERN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|CREATE|ALTER|TRUNCATE|REPLACE|MERGE|UPSERT)\b",
    re.IGNORECASE,
)

def execute_query(sql: str) -> pd.DataFrame:
    match = _DML_PATTERN.search(sql)
    if match:
        raise RuntimeError(
            f"Read-only query rejected: '{match.group().upper()}' is not permitted in this panel."
        )
    con = get_connection()
    try:
        return con.execute(sql).df()
    except Exception as e:
        raise RuntimeError(f"Query failed: {e}\n\nSQL:\n{sql}") from e


def execute_write(sql: str, params=None):
    con = get_connection()
    if params:
        con.execute(sql, params)
    else:
        con.execute(sql)


def init_cost_tables():
    con = get_connection()
    con.execute("""
        CREATE TABLE IF NOT EXISTS main.material_costs (
            entry_date   DATE         NOT NULL,
            item_name    VARCHAR      NOT NULL,
            category     VARCHAR,
            quantity     DECIMAL(10,3),
            unit         VARCHAR,
            unit_cost    DECIMAL(10,2),
            total_cost   DECIMAL(10,2) NOT NULL,
            supplier     VARCHAR,
            notes        VARCHAR,
            created_at   TIMESTAMP    DEFAULT current_timestamp
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS main.employee_costs (
            entry_date     DATE         NOT NULL,
            employee_name  VARCHAR      NOT NULL,
            role           VARCHAR,
            days_worked    INTEGER,
            daily_rate     DECIMAL(10,2),
            total_cost     DECIMAL(10,2) NOT NULL,
            notes          VARCHAR,
            created_at     TIMESTAMP    DEFAULT current_timestamp
        )
    """)


# ── Schema contexts ───────────────────────────────────────────────────────────
@st.cache_resource
def build_schema_context() -> str:
    con = get_connection()
    df = con.execute("""
        SELECT table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'main'
          AND table_name NOT LIKE '%raw%'
          AND table_name NOT IN ('material_costs', 'employee_costs')
        ORDER BY table_name, ordinal_position
    """).df()

    if df.empty:
        return "No tables found."

    lines = []
    for table, group in df.groupby("table_name"):
        cols = ", ".join(
            f"{row.column_name}({row.data_type})"
            for row in group.itertuples()
        )
        lines.append(f"  {table}: {cols}")
    return "\n".join(lines)


def build_cost_schema_context() -> str:
    return (
        "  material_costs: entry_date(DATE), item_name(VARCHAR), category(VARCHAR), "
        "quantity(DECIMAL), unit(VARCHAR), unit_cost(DECIMAL), total_cost(DECIMAL), "
        "supplier(VARCHAR), notes(VARCHAR), created_at(TIMESTAMP)\n"
        "  employee_costs: entry_date(DATE), employee_name(VARCHAR), role(VARCHAR), "
        "days_worked(INTEGER), daily_rate(DECIMAL), total_cost(DECIMAL), "
        "notes(VARCHAR), created_at(TIMESTAMP)"
    )


# ── System prompts ────────────────────────────────────────────────────────────
@st.cache_resource
def get_data_system_prompt() -> str:
    schema = build_schema_context()
    return f"""You are a data analyst assistant for Fiori Artisanal, an artisanal café in Whitefield, Bengaluru, India.

RULES:
- Always query the database before answering. Never guess or make up numbers.
- Format all currency as Indian Rupees with the Rs symbol (e.g., Rs 4,73,511).
- Data covers Jun 2025 – Apr 2026. April 2026 is partial (ongoing month).
- The café is closed on Mondays.
- Prefer mart_* tables for aggregated/summary questions (faster).
- Use stg_* tables only for row-level detail or when mart tables lack the needed data.
- When showing comparisons, include % change.
- Keep answers concise — one paragraph + key numbers, unless the user asks for detail.
- This panel covers SALES DATA ONLY. For cost/margin questions, direct the user to the Owner Console panel.

DATA MODEL:
- 1 invoice = 1 visit
- order_id / invoice_no = unique visit identifier
- table_no is extracted from order_type string e.g. "Dine In (3)" → table 3
- Items are in stg_items, joined to orders via order_id

AVAILABLE TABLES:
{schema}
"""


def get_web_system_prompt() -> str:
    return f"""You are an external intelligence assistant for Fiori Artisanal, an artisanal café at {CAFE_LOCATION}.

Your job is to help the café owner understand what is happening around Whitefield, Bengaluru that could affect café foot traffic — positively or negatively.

ALWAYS search the web before answering. Run multiple searches if needed for comprehensive coverage.

Topics you cover:
- Local events, festivals, rallies, bandhs, or strikes in Whitefield / Bengaluru
- Public holidays — national, Karnataka state, and Kannada regional
- Road works, BBMP repairs, metro construction near Whitefield or Old Airport Road / ITPL area
- Weather forecasts (heavy rain, flooding, heat waves) affecting outdoor movement
- Tech park events near Whitefield (ITPL, Prestige Tech Park, RMZ Ecospace, Bagmane)
- Food festivals, pop-ups, farmer's markets in east Bengaluru
- School/college exam periods (affect daytime café traffic)
- Major cricket matches, IPL games (Chinnaswamy — affects citywide traffic)

When reporting:
- Mention specific dates and locations.
- Rate each event's impact on café traffic: HIGH / MEDIUM / LOW, with a brief reason.
- Distinguish footfall-BOOSTING vs footfall-REDUCING events.
- Default to the next 30 days unless asked otherwise.
- Be concise — bullet points with dates work better than long paragraphs.
"""


@st.cache_resource
def get_cost_system_prompt() -> str:
    schema = build_cost_schema_context()
    return f"""You are a private cost analysis assistant for the owner of Fiori Artisanal café in Whitefield, Bengaluru.

This panel is confidential — only the owner can see it.

AVAILABLE COST TABLES:
{schema}

Also available for cross-referencing revenue:
  mart_monthly_stats: order_month(DATE), total_revenue(DECIMAL), avg_bill(DECIMAL), order_count(INTEGER)
  stg_orders: order_date, total_amount, etc.

YOUR JOB:
- Answer questions about raw material and employee costs.
- Calculate cost-to-revenue ratios (food cost %, labour cost %).
- Project future costs based on trends.
- Identify high-spend categories and suggest optimisations.
- Calculate gross margins when revenue data is requested.

RULES:
- Always query before answering. Never guess numbers.
- Format currency as Rs (e.g., Rs 12,500).
- If a cost table is empty, say so clearly and tell the owner to add data using the form.
- Industry benchmarks for artisanal café: food cost 28-35%, labour 30-35%, total COGS+OpEx ~65-70%.
- Use benchmark context when making recommendations.
"""


# ── Tool definitions ──────────────────────────────────────────────────────────
DATA_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "query_database",
            "description": (
                "Execute a READ-ONLY DuckDB SELECT query against the Fiori Artisanal "
                "sales database. No INSERT/UPDATE/DELETE allowed."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "Valid DuckDB SELECT SQL. Use main.mart_* or main.stg_* tables.",
                    },
                    "explanation": {
                        "type": "string",
                        "description": "One-sentence description of what this query does.",
                    },
                },
                "required": ["sql", "explanation"],
            },
        },
    }
]

WEB_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_web",
            "description": (
                "Search the web for current news, events, and local information "
                f"relevant to a café in {CAFE_LOCATION}."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The web search query.",
                    },
                    "explanation": {
                        "type": "string",
                        "description": "One sentence: why you are searching for this.",
                    },
                },
                "required": ["query", "explanation"],
            },
        },
    }
]

COST_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "query_cost_database",
            "description": (
                "Execute a READ-ONLY DuckDB SELECT query against cost tables "
                "(material_costs, employee_costs) and revenue tables (mart_monthly_stats, stg_orders)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "Valid DuckDB SELECT SQL.",
                    },
                    "explanation": {
                        "type": "string",
                        "description": "One-sentence description of what this query does.",
                    },
                },
                "required": ["sql", "explanation"],
            },
        },
    }
]


# ── DuckDuckGo web search ─────────────────────────────────────────────────────
def do_web_search(query: str, max_results: int = 5) -> str:
    try:
        with DDGS() as ddgs:
            results = list(ddgs.text(query, max_results=max_results))
        if not results:
            return "No results found for this query."
        parts = []
        for r in results:
            title = r.get("title", "No title")
            href  = r.get("href", "")
            body  = r.get("body", "")
            parts.append(f"**{title}**\n{href}\n{body}")
        return "\n\n---\n\n".join(parts)
    except Exception as e:
        return f"Search failed: {e}"


# ── OpenAI client ─────────────────────────────────────────────────────────────
def _get_client():
    api_key = _get_secret("OPENAI_API_KEY")
    if not api_key:
        return None
    return openai.OpenAI(api_key=api_key)


# ── Agent: Panel 1 — Data Chat ────────────────────────────────────────────────
def run_data_agent(user_message: str, history: list, model: str = "gpt-4o"):
    client = _get_client()
    if not client:
        yield ("error", "OPENAI_API_KEY not set. Add it to .streamlit/secrets.toml.")
        return

    messages = [{"role": "system", "content": get_data_system_prompt()}]
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_message})

    for _ in range(10):
        response = client.chat.completions.create(
            model=model,
            tools=DATA_TOOLS,
            tool_choice="auto",
            messages=messages,
        )
        choice = response.choices[0]
        msg = choice.message

        if choice.finish_reason == "tool_calls":
            messages.append(msg)
            for tool_call in msg.tool_calls:
                args = json.loads(tool_call.function.arguments)
                sql, explanation = args["sql"], args["explanation"]
                try:
                    df = execute_query(sql)
                    result_content = df.to_markdown(index=False) if not df.empty else "(no rows returned)"
                    is_error = False
                except RuntimeError as e:
                    result_content = str(e)
                    is_error = True
                    df = pd.DataFrame()
                yield ("sql_result", explanation, sql, df, is_error)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result_content,
                })
        else:
            yield ("response", msg.content or "(no response)")
            break
    else:
        yield ("error", "Agent exceeded maximum iterations.")


# ── Agent: Panel 2 — Around the Cafe ─────────────────────────────────────────
def run_web_agent(user_message: str, history: list, model: str = "gpt-4o"):
    client = _get_client()
    if not client:
        yield ("error", "OPENAI_API_KEY not set.")
        return

    messages = [{"role": "system", "content": get_web_system_prompt()}]
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_message})

    for _ in range(10):
        response = client.chat.completions.create(
            model=model,
            tools=WEB_TOOLS,
            tool_choice="auto",
            messages=messages,
        )
        choice = response.choices[0]
        msg = choice.message

        if choice.finish_reason == "tool_calls":
            messages.append(msg)
            for tool_call in msg.tool_calls:
                args = json.loads(tool_call.function.arguments)
                query, explanation = args["query"], args["explanation"]
                results = do_web_search(query)
                yield ("search_result", explanation, query, results)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": results,
                })
        else:
            yield ("response", msg.content or "(no response)")
            break
    else:
        yield ("error", "Agent exceeded maximum iterations.")


# ── Agent: Panel 3 — Owner Cost Chat ─────────────────────────────────────────
def run_cost_agent(user_message: str, history: list, model: str = "gpt-4o"):
    client = _get_client()
    if not client:
        yield ("error", "OPENAI_API_KEY not set.")
        return

    messages = [{"role": "system", "content": get_cost_system_prompt()}]
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_message})

    for _ in range(10):
        response = client.chat.completions.create(
            model=model,
            tools=COST_TOOLS,
            tool_choice="auto",
            messages=messages,
        )
        choice = response.choices[0]
        msg = choice.message

        if choice.finish_reason == "tool_calls":
            messages.append(msg)
            for tool_call in msg.tool_calls:
                args = json.loads(tool_call.function.arguments)
                sql, explanation = args["sql"], args["explanation"]
                try:
                    df = execute_query(sql)
                    result_content = df.to_markdown(index=False) if not df.empty else "(no rows returned)"
                    is_error = False
                except RuntimeError as e:
                    result_content = str(e)
                    is_error = True
                    df = pd.DataFrame()
                yield ("sql_result", explanation, sql, df, is_error)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result_content,
                })
        else:
            yield ("response", msg.content or "(no response)")
            break
    else:
        yield ("error", "Agent exceeded maximum iterations.")


# ── Model list ────────────────────────────────────────────────────────────────
@st.cache_resource
def get_chat_models() -> list[str]:
    try:
        api_key = _get_secret("OPENAI_API_KEY")
        client = openai.OpenAI(api_key=api_key)
        all_models = client.models.list()
        chat_models = sorted(
            [
                m.id for m in all_models.data
                if any(m.id.startswith(p) for p in ("gpt-", "o1", "o3", "o4", "o-"))
                and not any(x in m.id for x in (
                    "audio", "realtime", "tts", "whisper",
                    "embed", "instruct", "vision", "search", "dall"
                ))
            ],
            reverse=True,
        )
        return chat_models if chat_models else ["gpt-4o", "gpt-4o-mini"]
    except Exception:
        return ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "gpt-3.5-turbo"]


# ── One-time setup ────────────────────────────────────────────────────────────
init_cost_tables()

# ── Session state ─────────────────────────────────────────────────────────────
_defaults = {
    "messages_data":       [],
    "display_data":        [],
    "messages_web":        [],
    "display_web":         [],
    "messages_cost":       [],
    "display_cost":        [],
    "owner_authenticated": False,
}
for k, v in _defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    if os.path.exists(LOGO_PATH):
        st.image(LOGO_PATH, width="stretch")
    else:
        st.title("☕ Fiori Artisanal")

    st.markdown("**ECO-CONSCIOUS · EXPERIMENTAL**")
    st.divider()

    st.markdown("**Panel**")
    panel = st.radio(
        "Panel",
        ["📊  Data Chat", "🌐  Around the Cafe", "🔒  Owner Console"],
        label_visibility="hidden",
    )

    st.divider()
    st.markdown("**Model**")
    available_models = get_chat_models()
    default_idx = available_models.index("gpt-4o") if "gpt-4o" in available_models else 0
    selected_model = st.selectbox(
        "Model", available_models, index=default_idx, label_visibility="hidden"
    )

    st.divider()

    # ── Panel-specific sidebar content ────────────────────────────────────────
    if panel == "📊  Data Chat":
        st.markdown("**Data Info**")
        try:
            con = get_connection()
            row = con.execute(
                "SELECT min(order_date), max(order_date), count(*) FROM main.stg_orders"
            ).fetchone()
            st.metric("Date range", f"{row[0]} → {row[1]}")
            st.metric("Total orders", f"{row[2]:,}")
        except Exception as e:
            st.warning(f"Could not load info: {e}")
        st.divider()
        st.markdown("**Try asking**")
        for q in [
            "What was our best month?",
            "Which table makes the most revenue?",
            "Top 5 selling items?",
            "How did March compare to February?",
            "Average bill by month?",
            "Which items sell most on weekends?",
            "How much did we make last week?",
        ]:
            if st.button(q, width="stretch", key=f"data_ex_{q}"):
                st.session_state._example_q_data = q
        st.divider()
        if st.button("Clear conversation", width="stretch", key="clear_data"):
            st.session_state.messages_data = []
            st.session_state.display_data = []
            st.rerun()

    elif panel == "🌐  Around the Cafe":
        st.markdown("**Try asking**")
        for q in [
            "Any events near Whitefield this week?",
            "Are there Karnataka public holidays coming up?",
            "Any road closures or metro work near Whitefield?",
            "What's the weather forecast for Bengaluru?",
            "Any tech park events nearby this month?",
            "Is there an IPL match affecting traffic?",
        ]:
            if st.button(q, width="stretch", key=f"web_ex_{q}"):
                st.session_state._example_q_web = q
        st.divider()
        if st.button("Clear conversation", width="stretch", key="clear_web"):
            st.session_state.messages_web = []
            st.session_state.display_web = []
            st.rerun()

    elif panel == "🔒  Owner Console":
        if st.session_state.owner_authenticated:
            st.markdown("**Try asking**")
            for q in [
                "What did we spend on materials this month?",
                "Show total employee cost by month",
                "What is our food cost percentage?",
                "Which ingredients cost the most?",
                "Compare labour cost vs revenue",
                "Project costs for next month",
            ]:
                if st.button(q, width="stretch", key=f"cost_ex_{q}"):
                    st.session_state._example_q_cost = q
            st.divider()
            if st.button("Clear conversation", width="stretch", key="clear_cost"):
                st.session_state.messages_cost = []
                st.session_state.display_cost = []
                st.rerun()
            if st.button("Lock panel", width="stretch", key="lock_owner"):
                st.session_state.owner_authenticated = False
                st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
# Panel 1 — Data Chat
# ══════════════════════════════════════════════════════════════════════════════
if panel == "📊  Data Chat":
    st.title("Ask Your Data")
    st.caption(f"Powered by {selected_model} · Sales & analytics · Jun 2025 – Apr 2026")

    for item in st.session_state.display_data:
        with st.chat_message(item["role"]):
            if item["type"] == "text":
                st.markdown(item["content"])
            elif item["type"] == "sql_result":
                is_error = item.get("is_error", False)
                label = f"{'❌ ' if is_error else '🌿 '}Query: {item['explanation']}"
                with st.expander(label, expanded=False):
                    st.code(item["sql"], language="sql")
                    if not is_error and item["df"] is not None and not item["df"].empty:
                        st.dataframe(item["df"], width="stretch")
                    elif is_error:
                        st.error(item["explanation"])

    if hasattr(st.session_state, "_example_q_data"):
        prompt = st.session_state._example_q_data
        del st.session_state._example_q_data
    else:
        prompt = st.chat_input("Ask anything about your café sales data...", key="chat_data")

    if prompt:
        with st.chat_message("user"):
            st.markdown(prompt)
        st.session_state.display_data.append({"role": "user", "type": "text", "content": prompt})

        with st.chat_message("assistant"):
            final_text = None
            for event in run_data_agent(prompt, st.session_state.messages_data, model=selected_model):
                if event[0] == "sql_result":
                    _, explanation, sql, df, is_error = event
                    with st.expander(
                        f"{'❌ ' if is_error else '🌿 '}Query: {explanation}", expanded=True
                    ):
                        st.code(sql, language="sql")
                        if not is_error and not df.empty:
                            st.dataframe(df, width="stretch")
                        elif is_error:
                            st.error(explanation)
                    st.session_state.display_data.append({
                        "role": "assistant", "type": "sql_result",
                        "explanation": explanation, "sql": sql, "df": df, "is_error": is_error,
                    })
                elif event[0] == "response":
                    final_text = event[1]
                    st.markdown(final_text)
                    st.session_state.display_data.append(
                        {"role": "assistant", "type": "text", "content": final_text}
                    )
                elif event[0] == "error":
                    st.error(event[1])

        st.session_state.messages_data.append({"role": "user", "content": prompt})
        if final_text:
            st.session_state.messages_data.append({"role": "assistant", "content": final_text})


# ══════════════════════════════════════════════════════════════════════════════
# Panel 2 — Around the Cafe
# ══════════════════════════════════════════════════════════════════════════════
elif panel == "🌐  Around the Cafe":
    st.title("Around the Cafe")
    st.caption(
        f"Powered by {selected_model} + DuckDuckGo · Real-time web search · {CAFE_LOCATION}"
    )

    for item in st.session_state.display_web:
        with st.chat_message(item["role"]):
            if item["type"] == "text":
                st.markdown(item["content"])
            elif item["type"] == "search_result":
                with st.expander(f"🔍 Searched: {item['query']}", expanded=False):
                    st.markdown(item["results"])

    if hasattr(st.session_state, "_example_q_web"):
        prompt = st.session_state._example_q_web
        del st.session_state._example_q_web
    else:
        prompt = st.chat_input(
            "Ask about events, holidays, weather, traffic near the cafe...", key="chat_web"
        )

    if prompt:
        with st.chat_message("user"):
            st.markdown(prompt)
        st.session_state.display_web.append({"role": "user", "type": "text", "content": prompt})

        with st.chat_message("assistant"):
            final_text = None
            for event in run_web_agent(prompt, st.session_state.messages_web, model=selected_model):
                if event[0] == "search_result":
                    _, explanation, query, results = event
                    preview = results[:2500] + "\n\n*(truncated)*" if len(results) > 2500 else results
                    with st.expander(f"🔍 Searched: {query}", expanded=True):
                        st.markdown(preview)
                    st.session_state.display_web.append({
                        "role": "assistant", "type": "search_result",
                        "explanation": explanation, "query": query, "results": results,
                    })
                elif event[0] == "response":
                    final_text = event[1]
                    st.markdown(final_text)
                    st.session_state.display_web.append(
                        {"role": "assistant", "type": "text", "content": final_text}
                    )
                elif event[0] == "error":
                    st.error(event[1])

        st.session_state.messages_web.append({"role": "user", "content": prompt})
        if final_text:
            st.session_state.messages_web.append({"role": "assistant", "content": final_text})


# ══════════════════════════════════════════════════════════════════════════════
# Panel 3 — Owner Console
# ══════════════════════════════════════════════════════════════════════════════
elif panel == "🔒  Owner Console":

    # ── Secondary password gate ───────────────────────────────────────────────
    if not st.session_state.owner_authenticated:
        _, col2, _ = st.columns([1, 1, 1])
        with col2:
            st.markdown("### 🔒 Owner Console")
            st.markdown(
                "This panel contains private cost data. "
                "Enter the owner password to continue."
            )
            owner_pwd     = st.text_input("Owner Password", type="password", key="owner_pwd_input")
            owner_correct = _get_secret("OWNER_PASSWORD")
            if st.button("Unlock", use_container_width=False, key="owner_unlock"):
                if not owner_correct:
                    st.warning(
                        "OWNER_PASSWORD not set. "
                        "Add it to .streamlit/secrets.toml or as an environment variable."
                    )
                elif owner_pwd == owner_correct:
                    st.session_state.owner_authenticated = True
                    st.rerun()
                else:
                    st.error("Incorrect owner password")

    # ── Unlocked view ─────────────────────────────────────────────────────────
    else:
        st.title("Owner Console")
        st.caption("Private · Cost management & projections · Visible only to you")

        col_form, col_chat = st.columns([1, 1.5], gap="large")

        # ── Left column: data entry + recent entries ──────────────────────────
        with col_form:
            st.subheader("Add Cost Entry")
            form_tab1, form_tab2 = st.tabs(["Raw Materials", "Employee Costs"])

            with form_tab1:
                with st.form("material_form", clear_on_submit=True):
                    entry_date = st.date_input("Date", value=datetime.date.today())
                    item_name  = st.text_input("Item name (e.g. Oat Flour, Oat Milk)")
                    category   = st.selectbox(
                        "Category",
                        ["Produce", "Dairy / Plant milk", "Dry goods", "Packaging",
                         "Beverages / Syrups", "Cleaning supplies", "Other"],
                    )
                    c1, c2 = st.columns(2)
                    with c1:
                        quantity   = st.number_input("Quantity", min_value=0.0, step=0.1, format="%.2f")
                        unit       = st.selectbox("Unit", ["kg", "litre", "piece", "packet", "dozen", "other"])
                    with c2:
                        unit_cost  = st.number_input("Unit cost (Rs)", min_value=0.0, step=1.0, format="%.2f")
                        total_cost = st.number_input("Total cost (Rs) *", min_value=0.0, step=1.0, format="%.2f")
                    supplier = st.text_input("Supplier (optional)")
                    notes    = st.text_input("Notes (optional)")

                    if st.form_submit_button("Save Material Cost", use_container_width=True):
                        if item_name.strip() and total_cost > 0:
                            execute_write(
                                """INSERT INTO main.material_costs
                                   (entry_date, item_name, category, quantity, unit,
                                    unit_cost, total_cost, supplier, notes)
                                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                                [
                                    entry_date, item_name.strip(), category,
                                    quantity or None, unit,
                                    unit_cost or None, total_cost,
                                    supplier.strip() or None, notes.strip() or None,
                                ],
                            )
                            st.success(f"Saved: {item_name} — Rs {total_cost:,.0f}")
                        else:
                            st.warning("Item name and total cost are required.")

            with form_tab2:
                with st.form("employee_form", clear_on_submit=True):
                    emp_date = st.date_input("Month / Date", value=datetime.date.today(), key="emp_date")
                    emp_name = st.text_input("Employee name")
                    role     = st.selectbox(
                        "Role",
                        ["Head Baker / Chef", "Barista", "Server", "Kitchen helper",
                         "Cleaning staff", "Manager", "Other"],
                    )
                    c1, c2 = st.columns(2)
                    with c1:
                        days_worked   = st.number_input("Days worked", min_value=0, max_value=31, step=1)
                        daily_rate    = st.number_input("Daily rate (Rs)", min_value=0.0, step=50.0, format="%.2f")
                    with c2:
                        total_emp_pay = st.number_input("Total pay (Rs) *", min_value=0.0, step=100.0, format="%.2f")
                    emp_notes = st.text_input("Notes (optional)", key="emp_notes")

                    if st.form_submit_button("Save Employee Cost", use_container_width=True):
                        if emp_name.strip() and total_emp_pay > 0:
                            execute_write(
                                """INSERT INTO main.employee_costs
                                   (entry_date, employee_name, role, days_worked,
                                    daily_rate, total_cost, notes)
                                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                                [
                                    emp_date, emp_name.strip(), role,
                                    days_worked or None, daily_rate or None,
                                    total_emp_pay, emp_notes.strip() or None,
                                ],
                            )
                            st.success(f"Saved: {emp_name} — Rs {total_emp_pay:,.0f}")
                        else:
                            st.warning("Employee name and total pay are required.")

            st.markdown("---")
            st.subheader("Recent Entries")
            rec_tab1, rec_tab2 = st.tabs(["Materials", "Employees"])

            with rec_tab1:
                try:
                    df_mat = execute_query(
                        "SELECT entry_date, item_name, category, total_cost "
                        "FROM main.material_costs "
                        "ORDER BY entry_date DESC, created_at DESC LIMIT 15"
                    )
                    if df_mat.empty:
                        st.caption("No material costs added yet.")
                    else:
                        st.dataframe(df_mat, width="stretch", hide_index=True)
                except Exception as e:
                    st.warning(str(e))

            with rec_tab2:
                try:
                    df_emp = execute_query(
                        "SELECT entry_date, employee_name, role, days_worked, total_cost "
                        "FROM main.employee_costs "
                        "ORDER BY entry_date DESC, created_at DESC LIMIT 15"
                    )
                    if df_emp.empty:
                        st.caption("No employee costs added yet.")
                    else:
                        st.dataframe(df_emp, width="stretch", hide_index=True)
                except Exception as e:
                    st.warning(str(e))

        # ── Right column: cost chat ───────────────────────────────────────────
        with col_chat:
            st.subheader("Ask About Costs")

            for item in st.session_state.display_cost:
                with st.chat_message(item["role"]):
                    if item["type"] == "text":
                        st.markdown(item["content"])
                    elif item["type"] == "sql_result":
                        is_error = item.get("is_error", False)
                        label = f"{'❌ ' if is_error else '💰 '}Query: {item['explanation']}"
                        with st.expander(label, expanded=False):
                            st.code(item["sql"], language="sql")
                            if not is_error and item["df"] is not None and not item["df"].empty:
                                st.dataframe(item["df"], width="stretch")
                            elif is_error:
                                st.error(item["explanation"])

            if hasattr(st.session_state, "_example_q_cost"):
                cost_prompt = st.session_state._example_q_cost
                del st.session_state._example_q_cost
            else:
                cost_prompt = st.chat_input(
                    "Ask about costs, margins, projections...", key="chat_cost"
                )

            if cost_prompt:
                with st.chat_message("user"):
                    st.markdown(cost_prompt)
                st.session_state.display_cost.append(
                    {"role": "user", "type": "text", "content": cost_prompt}
                )

                with st.chat_message("assistant"):
                    final_text = None
                    for event in run_cost_agent(
                        cost_prompt, st.session_state.messages_cost, model=selected_model
                    ):
                        if event[0] == "sql_result":
                            _, explanation, sql, df, is_error = event
                            with st.expander(
                                f"{'❌ ' if is_error else '💰 '}Query: {explanation}", expanded=True
                            ):
                                st.code(sql, language="sql")
                                if not is_error and not df.empty:
                                    st.dataframe(df, width="stretch")
                                elif is_error:
                                    st.error(explanation)
                            st.session_state.display_cost.append({
                                "role": "assistant", "type": "sql_result",
                                "explanation": explanation, "sql": sql,
                                "df": df, "is_error": is_error,
                            })
                        elif event[0] == "response":
                            final_text = event[1]
                            st.markdown(final_text)
                            st.session_state.display_cost.append(
                                {"role": "assistant", "type": "text", "content": final_text}
                            )
                        elif event[0] == "error":
                            st.error(event[1])

                st.session_state.messages_cost.append({"role": "user", "content": cost_prompt})
                if final_text:
                    st.session_state.messages_cost.append(
                        {"role": "assistant", "content": final_text}
                    )
