import os
import pandas as pd
import streamlit as st
import snowflake.connector
from openai import OpenAI
import json
from dotenv import load_dotenv

from common.llm_logging import get_connection as _get_logging_connection, ensure_events_table, log_event, estimate_cost, Timer

load_dotenv()

MODEL = "gpt-4o-mini"

FORBIDDEN_WORDS = ['drop', 'delete', 'truncate', 'alter', 'update', 'insert', 'create', 'replace', 'grant', 'revoke']

EXAMPLE_QUESTIONS = [
    "Top 10 cities by GMV",
    "Which cuisin has the most orders?",
    "Average delivery time by city, worst first",
    "Cancel rate by payment method"
]

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

SCHEMA = """
Tables available (Snowflake). Use bare table names, no database or schema prefix.

FCT_ORDERS(order_id, order_date, customer_id, restaurant_id, city, cuisine,
           payment_method, order_status, is_delivered, sales_amount, discount,
           delivery_fee, gst, customer_rating, delivery_time_min)
DIM_RESTAURANT(restaurant_id, restaurant_name, city, cuisine, rating, cost_for_two)
DIM_CUSTOMER(customer_id, customer_name, age, age_segment, gender, city)
MART_DAILY_CITY_REVENUNE(order_date, city, orders, cancel_rate, gmv, aov)
MART_RESTAURANT_PERFORMANCE(restaurant_id, restaurant_name, city, cuisine,
                            orders, revenue, avg_customer_rating, cancel_rate)
MART_DELIVERY_SLA(city, order_hour, delivered_orders, p50_delivery_min, late_rate)


Note: gmv means delivered revenue. Prefer the MART_ tables when they fit the question.
"""

SYSTEM_PROMPT = f"""
You are a Snowflake SQL expert. Write ONE SELECT query that answers the question.

Rules:
- SELECT queries only, never modify data.
- Use bare table names (FCT_ORDERS, not ZOMATO.MARTS.FCT_ORDERS).
- Add a LIMIT of 100 or less, unless the question asks for a single total.
- Reply as JSON in this exact format: {{"sql": "your query here"}}

{SCHEMA}
"""



@st.cache_resource
def get_connection():
    return snowflake.connector.connect(
        account=os.getenv("SNOWFLAKE_ACCOUNT"),
        user=os.getenv("SNOWFLAKE_USER"),
        password=os.getenv("SNOWFLAKE_PASSWORD"),
        warehouse=os.getenv("SNOWFLAKE_WAREHOUSE"),
        database=os.getenv("SNOWFLAKE_DATABASE"),
        schema="MARTS",
        role = "DBT_ROLE"
    )


def generate_sql(question):
    """Returns (sql, prompt_tokens, completion_tokens)."""
    response = client.chat.completions.create(
        model=MODEL,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": question}
        ]
    )
    answer = response.choices[0].message.content
    sql = json.loads(answer)["sql"]

    sql = sql.replace("ZOMATO.MARTS.", "").replace("ZOMATO.", "")
    return sql.strip().rstrip(";"), response.usage.prompt_tokens, response.usage.completion_tokens


def is_safe(sql):
    lowered = sql.lower()

    if not lowered.startswith("select") and not lowered.startswith("with"):
        return False

    for word in FORBIDDEN_WORDS:
        if word in lowered:
            return False

    return True

def run_query(sql):
    conn = get_connection()
    cursor = conn.cursor()
    return cursor.execute(sql).fetch_pandas_all()


def ask_and_log(question, log_cursor=None, source="app"):
    """Runs one question end-to-end (generate -> guard -> execute) and logs an
    LLM_EVENTS row. Shared by the Streamlit app (source='app') and the eval
    script (source='eval', which additionally scores the result with a judge)."""
    event = {"feature": "text_to_sql", "source": source, "question": question, "model": MODEL}
    df, error = None, None

    try:
        with Timer() as t:
            sql, prompt_tokens, completion_tokens = generate_sql(question)
        safe = is_safe(sql)
        event.update(
            generated_sql=sql, is_safe=safe, latency_ms=t.ms,
            prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
            estimated_cost_usd=estimate_cost(MODEL, prompt_tokens, completion_tokens),
        )
        if not safe:
            raise ValueError("generated SQL failed the safety guard")

        df = run_query(sql)
        event.update(succeeded=True, passed=True)
    except Exception as e:
        error = str(e)
        event.update(succeeded=False, passed=False, error_message=error)

    if log_cursor is not None:
        try:
            log_event(log_cursor, **event)
        except Exception as log_err:
            print(f"[text_to_sql] failed to log LLM_EVENTS row: {log_err}")

    return df, error, event


def main():
    st.title("Chat with your Zomato Data")
    st.caption(f"Ask in English, {MODEL} writes the SQL, Snowflake runs it")

    with st.sidebar:
        st.header("Example Questions")
        for q in EXAMPLE_QUESTIONS:
            st.markdown(f" - {q}")

    question = st.text_input("Enter your question here",
                             placeholder="e.g. Top 10 restaurants by revenue in Bangalore")

    if question:
        try:
            log_conn = _get_logging_connection(schema="AI", role="DBT_ROLE")
            log_cursor = log_conn.cursor()
            ensure_events_table(log_cursor)
        except Exception as e:
            print(f"[text_to_sql] LLM_EVENTS logging disabled: {e}")
            log_conn, log_cursor = None, None

        df, error, event = ask_and_log(question, log_cursor=log_cursor)

        if log_cursor is not None:
            log_conn.commit()
            log_cursor.close()

        if event.get("generated_sql"):
            st.code(event["generated_sql"], language="sql")

        if not event.get("is_safe", False) and event.get("generated_sql"):
            st.error("The generated SQL is not safe to run. Please modify your question.")
        elif error:
            st.error(f"Error running query: {error}")
        else:
            st.success(f"{len(df)} rows returned")
            st.dataframe(df, hide_index=True)

            if len(df.columns) == 2 and pd.api.types.is_numeric_dtype(df.iloc[:, 1]):
                st.bar_chart(df, x=df.columns[0], y=df.columns[1])


if __name__ == "__main__":
    main()
