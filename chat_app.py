"""
Fiori Artisanal — Conversational BI
Chat with your restaurant data using plain English.

Local dev:
    set OPENAI_API_KEY=sk-...
    streamlit run chat_app.py

Production (Streamlit Cloud):
    Set MOTHERDUCK_TOKEN and OPENAI_API_KEY in the Streamlit secrets UI.
    Falls back to local cafe.duckdb if no MotherDuck token is set.
"""
import os
import json
import duckdb
import openai
import streamlit as st
import pandas as pd

# ── Config ──────────────────────────────────────────────────────────────────
LOCAL_DB  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cafe.duckdb")
LOGO_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fiorilogo.jpeg")

st.set_page_config(
    page_title="Fiori Artisanal — Ask Your Data",
    page_icon=LOGO_PATH if os.path.exists(LOGO_PATH) else "☕",
    layout="wide",
)

# ── Password gate ─────────────────────────────────────────────────────────────
def check_password():
    correct = _get_secret("APP_PASSWORD")
    if not correct:
        return True  # no password set → open (local dev)

    if st.session_state.get("authenticated"):
        return True

    with st.container():
        col1, col2, col3 = st.columns([1, 1, 1])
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

def _get_secret(key: str):
    try:
        return st.secrets[key]
    except Exception:
        return os.environ.get(key)

if not check_password():
    st.stop()

# ── Brand CSS ─────────────────────────────────────────────────────────────────
# Palette from logo: golden yellow #F2C94C, leaf green #6B9E4E, cream #FFFBF0, black #1A1A1A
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

/* Sidebar buttons (example questions) */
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

/* Clear conversation button */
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

/* User bubble — golden tint */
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

/* Submit button inside chat input */
[data-testid="stChatInput"] button {
    background-color: #F2C94C !important;
    color: #1A1A1A !important;
    border-radius: 8px !important;
}

/* ── Expanders (SQL blocks) ── */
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

/* ── Metrics — sidebar: dark card ── */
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
/* Dropdown arrow */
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
</style>
""", unsafe_allow_html=True)


# ── Database connection ──────────────────────────────────────────────────────
@st.cache_resource
def get_connection():
    token = _get_secret("MOTHERDUCK_TOKEN")
    if token:
        # Use inline token in connection string — most compatible approach
        con = duckdb.connect(f"md:cafe?motherduck_token={token}")
        return con
    return duckdb.connect(LOCAL_DB, read_only=True)


def execute_query(sql: str) -> pd.DataFrame:
    con = get_connection()
    try:
        return con.execute(sql).df()
    except Exception as e:
        raise RuntimeError(f"Query failed: {e}\n\nSQL:\n{sql}") from e


# ── Schema context ───────────────────────────────────────────────────────────
@st.cache_resource
def build_schema_context() -> str:
    con = get_connection()
    df = con.execute("""
        SELECT table_name, column_name, data_type
        FROM information_schema.columns
        WHERE table_schema = 'main'
          AND table_name NOT LIKE '%raw%'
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


SYSTEM_PROMPT = """You are a data analyst assistant for Fiori Artisanal, an artisanal café in India.

RULES:
- Always query the database before answering. Never guess or make up numbers.
- Format all currency as Indian Rupees with the Rs symbol (e.g., Rs 4,73,511).
- Data covers Jun 2025 – Apr 2026. April 2026 is partial (ongoing month).
- The café is closed on Mondays.
- Prefer mart_* tables for aggregated/summary questions (faster).
- Use stg_* tables only for row-level detail or when mart tables lack the needed data.
- When showing comparisons, include % change.
- Keep answers concise — one paragraph + key numbers, unless the user asks for detail.

DATA MODEL:
- 1 invoice = 1 visit
- order_id / invoice_no = unique visit identifier
- table_no is extracted from order_type string e.g. "Dine In (3)" → table 3
- Items are in stg_items, joined to orders via order_id

AVAILABLE TABLES:
{schema}
""".format(schema=build_schema_context())

# ── OpenAI tool definition ───────────────────────────────────────────────────
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "query_database",
            "description": (
                "Execute a DuckDB SQL query against the Fiori Artisanal café database "
                "and return the results. Use this for every factual question."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "sql": {
                        "type": "string",
                        "description": "Valid DuckDB SQL. Use main.mart_* or main.stg_* tables.",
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


# ── Agentic loop ─────────────────────────────────────────────────────────────
def run_agent(user_message: str, history: list, model: str = "gpt-4o"):
    api_key = _get_secret("OPENAI_API_KEY")
    if not api_key:
        yield ("error", "OPENAI_API_KEY not set. Add it to .streamlit/secrets.toml.")
        return

    client = openai.OpenAI(api_key=api_key)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": user_message})

    for _ in range(10):
        response = client.chat.completions.create(
            model=model,
            tools=TOOLS,
            tool_choice="auto",
            messages=messages,
        )

        choice = response.choices[0]
        msg = choice.message

        if choice.finish_reason == "tool_calls":
            messages.append(msg)

            for tool_call in msg.tool_calls:
                args = json.loads(tool_call.function.arguments)
                sql = args["sql"]
                explanation = args["explanation"]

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
            text = msg.content or "(no response)"
            yield ("response", text)
            break
    else:
        yield ("error", "Agent exceeded maximum iterations.")


# ── Fetch available models live from OpenAI ───────────────────────────────────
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


# ── Session state ────────────────────────────────────────────────────────────
if "messages" not in st.session_state:
    st.session_state.messages = []
if "display" not in st.session_state:
    st.session_state.display = []


# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    if os.path.exists(LOGO_PATH):
        st.image(LOGO_PATH, width="stretch")
    else:
        st.title("☕ Fiori Artisanal")

    st.markdown("**ECO-CONSCIOUS · EXPERIMENTAL**")
    st.divider()

    st.markdown("**Model**")
    available_models = get_chat_models()
    default_idx = available_models.index("gpt-4o") if "gpt-4o" in available_models else 0
    selected_model = st.selectbox("Model", available_models, index=default_idx, label_visibility="hidden")

    st.divider()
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
    examples = [
        "What was our best month?",
        "Which table makes the most revenue?",
        "Top 5 selling items?",
        "How did March compare to February?",
        "Average bill by month?",
        "Which items sell most on weekends?",
        "How much did we make last week?",
    ]
    for q in examples:
        if st.button(q, width="stretch", key=f"ex_{q}"):
            st.session_state._example_q = q

    st.divider()
    if st.button("Clear conversation", width="stretch"):
        st.session_state.messages = []
        st.session_state.display = []
        st.rerun()


# ── Main area ─────────────────────────────────────────────────────────────────
st.title("Ask Your Data")
st.caption(f"Powered by {selected_model} · Eco-conscious answers, experimental insights.")

# Render conversation history
for item in st.session_state.display:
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

# Handle example button click
if hasattr(st.session_state, "_example_q"):
    prompt = st.session_state._example_q
    del st.session_state._example_q
else:
    prompt = st.chat_input("Ask anything about your café data...")

if prompt:
    with st.chat_message("user"):
        st.markdown(prompt)
    st.session_state.display.append({"role": "user", "type": "text", "content": prompt})

    with st.chat_message("assistant"):
        final_text = None
        for event in run_agent(prompt, st.session_state.messages, model=selected_model):
            event_type = event[0]

            if event_type == "sql_result":
                _, explanation, sql, df, is_error = event
                label = f"{'❌ ' if is_error else '🌿 '}Query: {explanation}"
                with st.expander(label, expanded=True):
                    st.code(sql, language="sql")
                    if not is_error and not df.empty:
                        st.dataframe(df, width="stretch")
                    elif is_error:
                        st.error(explanation)
                st.session_state.display.append({
                    "role": "assistant",
                    "type": "sql_result",
                    "explanation": explanation,
                    "sql": sql,
                    "df": df,
                    "is_error": is_error,
                })

            elif event_type == "response":
                final_text = event[1]
                st.markdown(final_text)
                st.session_state.display.append({
                    "role": "assistant",
                    "type": "text",
                    "content": final_text,
                })

            elif event_type == "error":
                st.error(event[1])

    st.session_state.messages.append({"role": "user", "content": prompt})
    if final_text:
        st.session_state.messages.append({"role": "assistant", "content": final_text})
