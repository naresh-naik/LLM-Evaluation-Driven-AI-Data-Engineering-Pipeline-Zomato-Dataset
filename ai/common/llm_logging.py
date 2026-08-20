"""Shared Snowflake connection + ZOMATO.AI.LLM_EVENTS logging for the AI layer.

Every AI feature (live Streamlit apps and the nightly eval script) writes one
row per call here, so `mart_ai_quality` (dbt, tag:ai) can track pass rate,
latency and cost over time instead of the AI layer being a black box.
"""
import os
import time
import uuid

import snowflake.connector
from dotenv import load_dotenv

load_dotenv()

# gpt-4o-mini / text-embedding-3-small list prices, USD per 1K tokens.
# Update if OpenAI repricing — this is only used for a rough cost trend, not billing.
PRICE_PER_1K = {
    "gpt-4o-mini": {"prompt": 0.00015, "completion": 0.0006},
    "text-embedding-3-small": {"prompt": 0.00002, "completion": 0.0},
}

EVENT_COLUMNS = [
    "EVENT_ID", "FEATURE", "SOURCE", "QUESTION", "MODEL", "GENERATED_SQL",
    "ANSWER", "IS_SAFE", "SUCCEEDED", "JUDGE_SCORE", "PASSED", "LATENCY_MS",
    "PROMPT_TOKENS", "COMPLETION_TOKENS", "ESTIMATED_COST_USD", "ERROR_MESSAGE",
]


def estimate_cost(model, prompt_tokens=0, completion_tokens=0):
    price = PRICE_PER_1K.get(model)
    if not price:
        return 0.0
    return round(
        (prompt_tokens / 1000) * price["prompt"] + (completion_tokens / 1000) * price["completion"], 6
    )


def get_connection(schema=None, role=None):
    return snowflake.connector.connect(
        user=os.getenv("SNOWFLAKE_USER"),
        password=os.getenv("SNOWFLAKE_PASSWORD"),
        account=os.getenv("SNOWFLAKE_ACCOUNT"),
        warehouse=os.getenv("SNOWFLAKE_WAREHOUSE"),
        database=os.getenv("SNOWFLAKE_DATABASE"),
        schema=schema or os.getenv("SNOWFLAKE_SCHEMA"),
        role=role,
    )


def ensure_events_table(cursor):
    cursor.execute("CREATE SCHEMA IF NOT EXISTS ZOMATO.AI")
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ZOMATO.AI.LLM_EVENTS (
            EVENT_ID STRING,
            EVENT_TS TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP(),
            FEATURE STRING,              -- 'text_to_sql' | 'rag_chat'
            SOURCE STRING,               -- 'app' (real user) | 'eval' (golden-set run)
            QUESTION STRING,
            MODEL STRING,
            GENERATED_SQL STRING,
            ANSWER STRING,
            IS_SAFE BOOLEAN,
            SUCCEEDED BOOLEAN,
            JUDGE_SCORE FLOAT,           -- 1-5, LLM-as-judge; null for live app events
            PASSED BOOLEAN,
            LATENCY_MS FLOAT,
            PROMPT_TOKENS NUMBER,
            COMPLETION_TOKENS NUMBER,
            ESTIMATED_COST_USD FLOAT,
            ERROR_MESSAGE STRING
        )
    """)


def log_event(cursor, **fields):
    """Insert one row into ZOMATO.AI.LLM_EVENTS. Unset fields are logged as NULL."""
    fields.setdefault("event_id", str(uuid.uuid4()))
    row = [fields.get(col.lower()) for col in EVENT_COLUMNS]
    placeholders = ", ".join(["%s"] * len(EVENT_COLUMNS))
    cursor.execute(
        f"INSERT INTO ZOMATO.AI.LLM_EVENTS ({', '.join(EVENT_COLUMNS)}) VALUES ({placeholders})",
        row,
    )


class Timer:
    """`with Timer() as t: ...` then `t.ms` holds elapsed wall-clock milliseconds."""

    def __enter__(self):
        self._start = time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.ms = round((time.perf_counter() - self._start) * 1000, 1)
