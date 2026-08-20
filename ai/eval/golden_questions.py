"""Golden set for the AI-quality eval (ai/eval_ai_quality.py).

Small and hand-curated on purpose — a portfolio-scale eval set (~10-15
questions per feature) is enough to catch a real regression (bad prompt
change, model swap, schema drift) without costing much to run nightly.
"""

# Each entry: a natural-language question + which mart/dim table(s) a correct
# SQL answer should reference. `expects_tables` is a cheap structural check
# that runs alongside the LLM-as-judge score.
TEXT2SQL_GOLDEN = [
    {"question": "Top 10 cities by GMV", "expects_tables": ["MART_DAILY_CITY_REVENUNE"]},
    {"question": "Which cuisine has the most orders?", "expects_tables": ["FCT_ORDERS"]},
    {"question": "Average delivery time by city, worst first", "expects_tables": ["MART_DELIVERY_SLA", "FCT_ORDERS"]},
    {"question": "Cancel rate by payment method", "expects_tables": ["FCT_ORDERS"]},
    {"question": "Top 10 restaurants by revenue in Bangalore", "expects_tables": ["MART_RESTAURANT_PERFORMANCE"]},
    {"question": "How many orders were delivered last month?", "expects_tables": ["FCT_ORDERS"]},
    {"question": "Which city has the highest average order value?", "expects_tables": ["MART_DAILY_CITY_REVENUNE", "FCT_ORDERS"]},
    {"question": "List the 5 restaurants with the lowest customer rating", "expects_tables": ["MART_RESTAURANT_PERFORMANCE", "DIM_RESTAURANT"]},
    {"question": "What's the p90 delivery time by city?", "expects_tables": ["MART_DELIVERY_SLA"]},
    {"question": "How many unique customers ordered from more than one city?", "expects_tables": ["FCT_ORDERS"]},
    {"question": "Show total discount given by payment method", "expects_tables": ["FCT_ORDERS"]},
    {"question": "What age segment places the most orders?", "expects_tables": ["DIM_CUSTOMER", "FCT_ORDERS"]},
]

# Groundedness/relevance questions for the RAG chat — graded purely by the
# LLM judge (no structural check, since the answer is free text).
RAG_GOLDEN = [
    "What are the most common complaints about delivery time?",
    "Do customers complain about food packaging?",
    "Are there recurring complaints about order accuracy or missing items?",
    "What do customers say about pricing and value for money?",
    "Do reviews mention anything about restaurant hygiene or food quality?",
    "What's a common theme in positive reviews?",
    "Do any reviews mention app or payment issues?",
    "What complaints come up most often about customer service?",
]
