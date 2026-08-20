"""AI-quality eval — the 5th DAG task, after enrich_reviews and before dbt_build_ai.

Runs a fixed golden set of questions through text_to_sql and rag_chat, grades
every answer with an LLM-as-judge (plus a cheap structural check for SQL),
and logs every run to ZOMATO.AI.LLM_EVENTS so `mart_ai_quality` (dbt, tag:ai)
can chart pass rate / latency / cost over time instead of the AI layer being
a black box.

Exits non-zero if either feature's pass rate drops below PASS_THRESHOLD, so
Airflow fails the task loudly on a real regression (bad prompt edit, model
swap, schema drift) instead of silently shipping a worse mart.

Usage: python ai/eval_ai_quality.py   (run from the ai/ directory, or via
Airflow's BashOperator — see airflow/dags/zomato_batch.py)
"""
import json
import sys

from openai import OpenAI
from dotenv import load_dotenv
import os

from common.llm_logging import get_connection, ensure_events_table, log_event, estimate_cost, Timer
from eval.golden_questions import TEXT2SQL_GOLDEN, RAG_GOLDEN
import text_to_sql
import rag_chat

load_dotenv()

JUDGE_MODEL = "gpt-4o-mini"
PASS_THRESHOLD = 0.8   # >=80% of golden questions must pass, per feature, or the build fails
JUDGE_PASS_SCORE = 4   # judge score is 1-5; >=4 counts as a pass

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


def _judge(prompt):
    response = client.chat.completions.create(
        model=JUDGE_MODEL,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[{"role": "user", "content": prompt}],
    )
    data = json.loads(response.choices[0].message.content)
    return data["score"], data["reason"]


def judge_sql(question, sql):
    score, reason = _judge(f"""You are grading a text-to-SQL system for a Snowflake data warehouse.

Schema:
{text_to_sql.SCHEMA}

Question: {question}
Generated SQL: {sql}

Score how well this SQL answers the question, from 1 (wrong/irrelevant) to 5 (fully correct).
Reply as JSON: {{"score": <1-5>, "reason": "<one sentence>"}}""")
    return score, reason


def judge_rag(question, top_reviews, answer):
    context = "\n".join(
        f"- ({row['city']}, {row['rating']} stars) {row['comment']}"
        for _, row in top_reviews.iterrows()
    )
    score, reason = _judge(f"""You are grading a RAG chatbot that answers questions using only the
customer reviews retrieved for it. The answer must be grounded in the reviews below and
actually address the question — not invent facts the reviews don't support.

Question: {question}

Retrieved reviews:
{context}

Answer given: {answer}

Score groundedness + relevance from 1 (ungrounded or irrelevant) to 5 (fully grounded and on-point).
Reply as JSON: {{"score": <1-5>, "reason": "<one sentence>"}}""")
    return score, reason


def eval_text_to_sql(cursor):
    passed = 0
    for case in TEXT2SQL_GOLDEN:
        question = case["question"]
        df, error, event = text_to_sql.ask_and_log(question, log_cursor=None, source="eval")

        if event["succeeded"]:
            references_expected = any(tbl in event["generated_sql"].upper() for tbl in case["expects_tables"])
            score, reason = judge_sql(question, event["generated_sql"])
            event["judge_score"] = score
            event["passed"] = bool(references_expected and score >= JUDGE_PASS_SCORE)
            if not references_expected:
                reason += " (did not reference an expected table)"
            print(f"[text_to_sql] {'PASS' if event['passed'] else 'FAIL'} ({score}/5, {reason}): {question}")
        else:
            print(f"[text_to_sql] FAIL (error): {question} -> {error}")

        log_event(cursor, **event)
        passed += int(event["passed"])

    return passed, len(TEXT2SQL_GOLDEN)


def eval_rag_chat(cursor):
    review_df = rag_chat.load_reviews()

    passed = 0
    for question in RAG_GOLDEN:
        top_reviews, answer, error, event = rag_chat.ask_and_log(question, review_df, log_cursor=None, source="eval")

        if event["succeeded"]:
            score, reason = judge_rag(question, top_reviews, answer)
            event["judge_score"] = score
            event["passed"] = bool(score >= JUDGE_PASS_SCORE)
            print(f"[rag_chat] {'PASS' if event['passed'] else 'FAIL'} ({score}/5, {reason}): {question}")
        else:
            print(f"[rag_chat] FAIL (error): {question} -> {error}")

        log_event(cursor, **event)
        passed += int(event["passed"])

    return passed, len(RAG_GOLDEN)


def main():
    conn = get_connection(schema="AI", role="DBT_ROLE")
    cursor = conn.cursor()
    ensure_events_table(cursor)

    sql_passed, sql_total = eval_text_to_sql(cursor)
    rag_passed, rag_total = eval_rag_chat(cursor)

    conn.commit()
    cursor.close()
    conn.close()

    sql_rate = sql_passed / sql_total
    rag_rate = rag_passed / rag_total
    print(f"\ntext_to_sql: {sql_passed}/{sql_total} passed ({sql_rate:.0%})")
    print(f"rag_chat:    {rag_passed}/{rag_total} passed ({rag_rate:.0%})")

    if sql_rate < PASS_THRESHOLD or rag_rate < PASS_THRESHOLD:
        print(f"\nAI quality below the {PASS_THRESHOLD:.0%} threshold — failing the build.")
        sys.exit(1)

    print("\nAI quality within threshold.")


if __name__ == "__main__":
    main()
