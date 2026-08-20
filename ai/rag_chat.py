import os
import numpy as np
import pandas as pd
import streamlit as st
import snowflake.connector
from openai import OpenAI
from dotenv import load_dotenv

from common.llm_logging import get_connection as _get_logging_connection, ensure_events_table, log_event, estimate_cost, Timer

load_dotenv()

EMBEDDING_MODEL = "text-embedding-3-small"
CHAT_MODEL = "gpt-4o-mini"
NEW_REVIEWS = 500
TOP_K = 5
CACHE_FILE = "review_embeddings.parquet"

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
def read_reviews_from_snowflake():
    conn = snowflake.connector.connect(
        account=os.getenv("SNOWFLAKE_ACCOUNT"),
        user=os.getenv("SNOWFLAKE_USER"),
        password=os.getenv("SNOWFLAKE_PASSWORD"),
        warehouse=os.getenv("SNOWFLAKE_WAREHOUSE"),
        database=os.getenv("SNOWFLAKE_DATABASE"),
        schema=os.getenv("SNOWFLAKE_SCHEMA"),
    )

    query = f"""
        SELECT REVIEW_ID, CITY, RATING, COMMENT
        FROM ZOMATO.STAGING.STG_REVIEWS
        SAMPLE ({NEW_REVIEWS} ROWS)
    """
    df = conn.cursor().execute(query).fetch_pandas_all()
    conn.close()

    df.columns = [col.lower() for col in df.columns]
    return df

def embed(texts):
    response = client.embeddings.create(
        model=EMBEDDING_MODEL,
        input=texts)

    return [item.embedding for item in response.data]

@st.cache_data()
def load_reviews():
    if os.path.exists(CACHE_FILE):
        return pd.read_parquet(CACHE_FILE)

    df = read_reviews_from_snowflake()
    df['embedding'] = embed(df['comment'].tolist())
    df.to_parquet(CACHE_FILE)
    return df

def cosine_similarity(vec_a, vec_b):
    return np.dot(vec_a, vec_b) / (np.linalg.norm(vec_a) * np.linalg.norm(vec_b))

def find_similar_reviews(question, df):
    question_vector = embed([question])[0]

    scores = []
    for review_vector in df['embedding']:
        scores.append(cosine_similarity(question_vector, review_vector))

    df = df.copy()
    df['score'] = scores
    return df.nlargest(TOP_K, 'score')

def ask_llm(question, top_reviews):
    context = ""

    for _, row in top_reviews.iterrows():
        context += f" ({row['city']}, {row['rating']} stars) {row['comment']}\n"

    system_prompt = (
        "Answer ONLY using the customer reviews provided. "
        "Be concise. If the reviews don't cover it, say so"
    )

    user_prompt = f"Questions: {question}\n\nReviews:\n{context}"

    response = client.chat.completions.create(
        model=CHAT_MODEL,
        temperature=0.2,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
    )
    return response.choices[0].message.content, response.usage.prompt_tokens, response.usage.completion_tokens


def ask_and_log(question, review_df, log_cursor=None, source="app"):
    """Runs one question end-to-end (retrieve -> answer) and logs an
    LLM_EVENTS row. Shared by the Streamlit app (source='app') and the eval
    script (source='eval', which additionally scores groundedness with a judge)."""
    event = {"feature": "rag_chat", "source": source, "question": question, "model": CHAT_MODEL}
    top_reviews, answer, error = None, None, None

    try:
        with Timer() as t:
            top_reviews = find_similar_reviews(question, review_df)
            answer, prompt_tokens, completion_tokens = ask_llm(question, top_reviews)
        event.update(
            answer=answer, latency_ms=t.ms,
            prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
            estimated_cost_usd=estimate_cost(CHAT_MODEL, prompt_tokens, completion_tokens),
            succeeded=True, passed=True,
        )
    except Exception as e:
        error = str(e)
        event.update(succeeded=False, passed=False, error_message=error)

    if log_cursor is not None:
        try:
            log_event(log_cursor, **event)
        except Exception as log_err:
            print(f"[rag_chat] failed to log LLM_EVENTS row: {log_err}")

    return top_reviews, answer, error, event


def main():
    st.title("Chat with your Zomato Reviews")
    st.caption(f"Searching {NEW_REVIEWS} review, answering with {CHAT_MODEL} model")

    review_df = load_reviews()

    question = st.text_input("Ask a question about your reviews:",
                             placeholder="e.g. What are the most common complaints about delivery?")

    if question:
        try:
            log_conn = _get_logging_connection(schema="AI", role="DBT_ROLE")
            log_cursor = log_conn.cursor()
            ensure_events_table(log_cursor)
        except Exception as e:
            print(f"[rag_chat] LLM_EVENTS logging disabled: {e}")
            log_conn, log_cursor = None, None

        top_reviews, answer, error, event = ask_and_log(question, review_df, log_cursor=log_cursor)

        if log_cursor is not None:
            log_conn.commit()
            log_cursor.close()

        if error:
            st.error(f"Error answering question: {error}")
        else:
            st.markdown(f"**Answer:**")
            st.write(answer)

            with st.expander("Reviews used to build this answer"):
                st.dataframe(top_reviews[['city', 'rating', 'comment']], hide_index=True)


if __name__ == "__main__":
    main()
