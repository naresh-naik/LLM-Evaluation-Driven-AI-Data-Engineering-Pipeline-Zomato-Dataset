"""Streamlit dashboard for ZOMATO.MARTS.MART_AI_QUALITY + raw LLM_EVENTS —
the observability layer for the text_to_sql / rag_chat AI features.

Run: streamlit run ai/ai_quality_dashboard.py
"""
import os
import streamlit as st
import snowflake.connector
from dotenv import load_dotenv

load_dotenv()

st.set_page_config(page_title="AI Quality", layout="wide")


@st.cache_resource
def get_connection():
    return snowflake.connector.connect(
        account=os.getenv("SNOWFLAKE_ACCOUNT"),
        user=os.getenv("SNOWFLAKE_USER"),
        password=os.getenv("SNOWFLAKE_PASSWORD"),
        warehouse=os.getenv("SNOWFLAKE_WAREHOUSE"),
        database=os.getenv("SNOWFLAKE_DATABASE"),
        role="DBT_ROLE",
    )


def query(sql):
    return get_connection().cursor().execute(sql).fetch_pandas_all()


st.title("AI Quality & Observability")
st.caption("Every text_to_sql / rag_chat call — live traffic and the nightly golden-set eval — logged to ZOMATO.AI.LLM_EVENTS")

quality = query("""
    SELECT EVENT_DATE, FEATURE, SOURCE, EVENTS, PASS_RATE, AVG_JUDGE_SCORE, AVG_LATENCY_MS, TOTAL_COST_USD
    FROM ZOMATO.MARTS.MART_AI_QUALITY
    ORDER BY EVENT_DATE DESC
""")

if quality.empty:
    st.info("No AI events yet — run the Streamlit AI apps or `python ai/eval_ai_quality.py` at least once.")
else:
    eval_rows = quality[quality["SOURCE"] == "eval"]

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Latest eval pass rate", f"{eval_rows['PASS_RATE'].iloc[0]:.0%}" if not eval_rows.empty else "—")
    col2.metric("Avg judge score", f"{quality['AVG_JUDGE_SCORE'].mean():.2f}/5")
    col3.metric("Avg latency", f"{quality['AVG_LATENCY_MS'].mean():.0f} ms")
    col4.metric("Total AI cost (est.)", f"${quality['TOTAL_COST_USD'].sum():.2f}")

    st.subheader("Pass rate over time, by feature")
    pivot = quality.pivot_table(index="EVENT_DATE", columns="FEATURE", values="PASS_RATE")
    st.line_chart(pivot)

    st.subheader("Daily cost, by feature")
    cost_pivot = quality.pivot_table(index="EVENT_DATE", columns="FEATURE", values="TOTAL_COST_USD", aggfunc="sum")
    st.bar_chart(cost_pivot)

    st.subheader("Recent failures")
    failures = query("""
        SELECT EVENT_TS, FEATURE, SOURCE, QUESTION, JUDGE_SCORE, ERROR_MESSAGE
        FROM ZOMATO.AI.LLM_EVENTS
        WHERE NOT PASSED
        ORDER BY EVENT_TS DESC
        LIMIT 25
    """)
    st.dataframe(failures, hide_index=True)

    with st.expander("Raw daily rollup (mart_ai_quality)"):
        st.dataframe(quality, hide_index=True)
