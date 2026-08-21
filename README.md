# Zomato Data Platform — Batch Analytics + LLM Features on Snowflake

A student-built, end-to-end data engineering and AI analytics project: a batch pipeline that lands restaurant/order/review data in Snowflake, transforms it with dbt into a medallion warehouse, orchestrates the whole thing with Airflow, and layers three LLM-powered features (text-to-SQL, a RAG chatbot over reviews, and automated review enrichment) on top — complete with an LLM-as-judge evaluation harness and a cost/latency observability dashboard.

## Why this project was built

This project was built as a portfolio piece to demonstrate practical, end-to-end data engineering and applied-AI skills: cloud storage integration, warehouse modeling, orchestration, and — beyond the "classic" data stack — how to productionize LLM features with the same rigor (testing, evaluation, observability, cost tracking) applied to the rest of the pipeline.

## Problem statement / objective

Given raw restaurant, user, menu, order, and review data, build a pipeline that:
1. Loads it reliably into a cloud warehouse (Snowflake) from S3.
2. Transforms it into a clean, tested star schema (dbt) that supports GMV, delivery SLA, and restaurant-performance analysis.
3. Adds an AI layer on top — letting users ask questions in plain English (text-to-SQL) or about customer sentiment (RAG chat) — while treating that AI layer as something that needs its own quality gates, not a black box.
4. Runs on a schedule, unattended, with a real orchestrator (Airflow).

## Architecture overview

```
S3 (raw CSVs)
   │  COPY INTO (Snowflake external stage)
   ▼
Snowflake  RAW  (7 tables, positional load, header row skipped)
   │  dbt staging models (clean/typecast/parse)
   ▼
Snowflake  STAGING
   │  dbt marts (fact/dim, incremental, tested)
   ▼
Snowflake  MARTS  ──────────────► Streamlit: text_to_sql.py (NL → SQL over marts)
   │
   │  ai/enrich_reviews.py (OpenAI sentiment/topic classification)
   ▼
Snowflake  AI  (REVIEW_ENRICHED, LLM_EVENTS)  ──► Streamlit: rag_chat.py (RAG over reviews)
   │                                            ──► Streamlit: ai_quality_dashboard.py
   │  ai/eval_ai_quality.py (golden-set LLM-as-judge eval, nightly)
   ▼
dbt mart_ai_quality (pass rate / latency / cost, by feature)
```

Everything above `AI` is orchestrated by the Airflow DAG in [`airflow/dags/zomato_batch.py`](airflow/dags/zomato_batch.py):

```
reload_raw → dbt_build_core → enrich_reviews → eval_ai_quality → dbt_build_ai
```

## Data flow

1. **Ingest** — CSVs are uploaded to S3 and loaded into Snowflake `RAW` via `COPY INTO` (`snowflake/05_copy_into.sql`), using an external stage backed by a Snowflake storage integration (`snowflake/02_storage_integration.sql`) rather than embedded AWS keys.
2. **Staging** — dbt models under [`zomato/models/staging/`](zomato/models/staging/) clean and typecast the raw data: parsing messy fields (`₹ 200` → `200`, `50+ ratings` → `50`, `--` → `null`), deriving `city` from a trailing comma-separated segment, and dropping the raw `password` column from `users` entirely.
3. **Marts** — dbt models under [`zomato/models/marts/`](zomato/models/marts/) build a fact/dimension layer: `fct_orders` (incremental, merge strategy), `dim_customer`, `dim_restaurants`, `dim_food`, `dim_date`, plus purpose-built marts (`mart_daily_city_revenune`, `mart_restaurant_performance`, `mart_delivery_sla`, `mart_review_insights`).
4. **AI enrichment** — `ai/enrich_reviews.py` classifies new reviews (sentiment, topic, key issue) with `gpt-4o-mini` and writes them to `ZOMATO.AI.REVIEW_ENRICHED`.
5. **AI apps** — `ai/text_to_sql.py` and `ai/rag_chat.py` are Streamlit apps that query the marts and reviews respectively, and log every call (success/failure, latency, tokens, estimated cost) to `ZOMATO.AI.LLM_EVENTS`.
6. **AI evaluation** — `ai/eval_ai_quality.py` runs both AI features against a fixed golden question set ([`ai/eval/golden_questions.py`](ai/eval/golden_questions.py)), grades each answer with an LLM-as-judge, and fails the Airflow task if the pass rate drops below 80% for either feature.
7. **AI observability** — the dbt model `mart_ai_quality` rolls up `LLM_EVENTS` into daily pass rate / latency / cost by feature, visualized in `ai/ai_quality_dashboard.py`.

## Technology stack

| Layer | Technology |
|---|---|
| Storage | AWS S3 (raw CSV landing zone) |
| Cloud access | AWS IAM (storage-integration trust role, no embedded keys) |
| Warehouse | Snowflake (medallion schemas: BRONZE, RAW, STAGING, MARTS, SNAPSHOTS, AI) |
| Transformation | dbt (dbt-snowflake) |
| Orchestration | Apache Airflow 3.x (Docker, LocalExecutor) |
| AI / LLM | OpenAI API (`gpt-4o-mini`, `text-embedding-3-small`) |
| AI patterns | Text-to-SQL with a safety guard, RAG (embedding retrieval + cosine similarity), LLM-as-judge evaluation |
| App layer | Streamlit (3 apps: text-to-SQL, RAG chat, AI quality dashboard) |
| Language | Python 3, SQL |

## Repository structure

```
.
├── README.md                  — this file
├── .gitignore
├── requirements.txt            — Python deps for the ai/ Streamlit apps
├── docs/
│   └── RUNBOOK.md              — step-by-step Snowflake + AWS setup walkthrough
├── data/
│   └── README.md               — dataset description, sizes, why it isn't committed
├── snowflake/                  — 01–05 SQL: warehouse/db setup → storage integration → stage → RAW tables → COPY INTO
├── aws/iam/                    — IAM trust-policy and S3-read-policy JSON templates (placeholders only)
├── zomato/                     — dbt project (staging models, marts, tests, macros)
│   └── profiles.yml.example    — dbt connection template (placeholders only)
├── airflow/                    — Dockerfile, docker-compose.yaml, DAG
└── ai/                         — text-to-SQL, RAG chat, review enrichment, eval harness, observability dashboard
```

## Dataset

See [`data/README.md`](data/README.md) for full details. In short: 7 CSV files (~2.3 GB total — restaurants, users, food, menu, orders, order_items, reviews), **not committed to this repository** (two of the files individually exceed GitHub's 100 MB file-size limit, and the total size is unsuitable for a git repo regardless). You must supply your own copy of matching CSVs to run the pipeline end-to-end.

### Dataset Access

The raw dataset used in this project is approximately 2.3 GB and is intentionally excluded from GitHub. The dataset can be obtained from the following Google Drive folder:

**[Download Dataset — Google Drive](https://drive.google.com/drive/folders/1o-EDsZT6wJmxQMJhB5vhmzo4HuaORwu0?usp=drive_link)**

After downloading, place the CSV files in the local `zomato dataset/` directory as described in `data/README.md`.

## Data provenance clarification

This project consistently uses "Zomato" naming across its tables, dashboards, and DAG. However, the `link` field in the restaurant data points to `swiggy.com` URLs, not `zomato.com`. This project does not claim a verified original source for the dataset beyond what is observable in the files — the "Zomato" naming reflects the project's framing and is retained as-is rather than silently corrected, in the interest of provenance transparency. See `data/README.md` for the same note.

## Snowflake medallion architecture

Set up by `snowflake/01_setup.sql`:

- **RAW** — data loaded from S3 as-is, positionally: the four dimension tables (restaurants, users, food, menu) load every column as `STRING` for later parsing in staging; the three fact tables (orders, order_items, reviews) load pre-typed (`NUMBER`/`DATE`/`TIMESTAMP_NTZ`)
- **BRONZE** — reserved schema for an alternate Iceberg/Spark ingestion path (not exercised by the current batch path; see `docs/RUNBOOK.md`)
- **STAGING** — dbt views: cleaned and typecast (parsing messy source fields, dropping unparseable rows via `WHERE` filters); no explicit deduplication logic is implemented in the current staging models
- **MARTS** — dbt tables: fact/dimension model + purpose-built marts (standard Snowflake tables; a schema comment in `snowflake/01_setup.sql` describes an intended Iceberg-backed design, but no dbt model or config in this project actually configures Iceberg table format — see **Limitations**)
- **SNAPSHOTS** — reserved for dbt snapshots (SCD2); the `zomato/snapshots/` folder is currently scaffolding only (no snapshot models defined yet)
- **AI** — LLM-generated tables (`REVIEW_ENRICHED`, `LLM_EVENTS`), populated by the `ai/` scripts, not by dbt sources

## dbt transformation layer

- **Staging** (`zomato/models/staging/`) — one model per raw source, each with schema tests (`unique`, `not_null`) defined in `_staging.yml`.
- **Marts** (`zomato/models/marts/`) — `fct_orders` is incremental (`merge` strategy, keyed on `order_id`) with `relationships` and `accepted_values` tests in `_marts.yml`; dimension models (`dim_customer`, `dim_restaurants`, `dim_food`, `dim_date`) and downstream marts (daily city revenue, restaurant performance, delivery SLA, review insights, AI quality) are built as tables.
- **Macros** — a custom `generate_schema_name` macro so dbt schemas match the `+schema:` config in `dbt_project.yml` exactly, instead of Snowflake's default `<target_schema>_<custom_schema>` concatenation.
- **Seeds / snapshots / analyses / tests folders** exist as dbt project scaffolding (`.gitkeep` placeholders) but are not currently populated with content — noted here rather than left to look accidental.

## Airflow orchestration

`airflow/dags/zomato_batch.py` defines a daily DAG with five sequential tasks: reload RAW from Snowflake via `COPY INTO`, build the core dbt DAG (`--exclude tag:ai`), run review enrichment, run the AI-quality eval, then build the AI-tagged dbt models (`mart_ai_quality`). Airflow 3.x runs via Docker Compose (`airflow/docker-compose.yaml`) with LocalExecutor, Postgres as the metadata DB, and the FAB auth manager.

## AI features

- **Text-to-SQL** (`ai/text_to_sql.py`) — Streamlit app; `gpt-4o-mini` writes a single `SELECT` against a fixed schema description of the marts, gated by a safety check (`is_safe()`) that rejects anything not starting with `SELECT`/`WITH` or containing a forbidden keyword (`DROP`, `DELETE`, `ALTER`, etc.) before it ever reaches Snowflake.
- **RAG chatbot** (`ai/rag_chat.py`) — embeds a sample of reviews (`text-embedding-3-small`), retrieves the top-k most similar reviews by cosine similarity for a question, and answers grounded only in those reviews.
- **Review enrichment** (`ai/enrich_reviews.py`) — batch-classifies new reviews into sentiment label/score, topic, and key issue, written to `ZOMATO.AI.REVIEW_ENRICHED`.
- **LLM-as-judge evaluation** (`ai/eval_ai_quality.py`) — runs both AI features against a hand-curated golden set (12 text-to-SQL questions, 8 RAG questions), scores each answer 1–5 with an LLM judge, and fails the build if either feature's pass rate drops below 80%.
- **Logging / observability** (`ai/common/llm_logging.py`, `mart_ai_quality`, `ai/ai_quality_dashboard.py`) — every AI call (live app traffic and eval runs alike) logs latency, token counts, estimated cost, and pass/fail to `ZOMATO.AI.LLM_EVENTS`; the dbt mart rolls this up daily and the Streamlit dashboard visualizes pass rate, cost, and recent failures.

## How to configure environment variables

Copy the example env files and fill in your own values — **never commit the filled-in versions**:

```
cp ai/example.env ai/.env
cp airflow/example.env airflow/.env
```

Required variables (see `ai/example.env`):

```
SNOWFLAKE_ACCOUNT=
SNOWFLAKE_USER=
SNOWFLAKE_PASSWORD=
SNOWFLAKE_WAREHOUSE=
SNOWFLAKE_DATABASE=
SNOWFLAKE_SCHEMA=
OPENAI_API_KEY=
```

For dbt, copy `zomato/profiles.yml.example` to your dbt profiles location (typically `~/.dbt/profiles.yml`) and fill in the same Snowflake credentials via environment variables — see the comments in that file.

## How to run the major components

1. **Snowflake + AWS setup** — follow `docs/RUNBOOK.md` end to end (warehouse/db → storage integration → stage → RAW tables → load).
2. **dbt** — `dbt build --project-dir zomato --profiles-dir <wherever your profiles.yml lives>`
3. **Airflow** — from `airflow/`: `cp example.env .env` (fill in credentials), then `docker compose build && docker compose up -d`; UI at `http://localhost:8080` (see **Security notes** below for the default login).
4. **AI Streamlit apps** (run locally, outside Docker):
   ```
   pip install -r requirements.txt
   streamlit run ai/text_to_sql.py
   streamlit run ai/rag_chat.py
   streamlit run ai/ai_quality_dashboard.py
   ```
5. **AI eval harness** — `cd ai && python eval_ai_quality.py`

## Local development requirements

- Python 3 (a recent 3.x — no specific minimum is pinned anywhere in this project; for the `ai/` apps, see `requirements.txt`)
- Docker + Docker Compose (for Airflow)
- A Snowflake account (trial account is sufficient — see the XSMALL/auto-suspend warehouse sizing in `snowflake/01_setup.sql`)
- An AWS account with an S3 bucket and IAM permissions
- An OpenAI API key

## Limitations

- Built and sized for a Snowflake **trial account** (XSMALL warehouse, fast auto-suspend) — not tuned for production-scale concurrency or cost.
- The `BRONZE` schema and dbt `snapshots`/`seeds`/`analyses` folders are scaffolding, not exercised by the current pipeline.
- Schema comments in `snowflake/01_setup.sql` describe `BRONZE` and `MARTS` as intended Iceberg-table schemas (fed by a Spark job for `BRONZE`). No Spark job, external volume, or Iceberg table-format config exists anywhere in this project — the pipeline as built loads through the `RAW`→`STAGING`→`MARTS` COPY INTO/dbt path with standard Snowflake tables.
- Only the batch/manual-upload ingestion path is implemented; the Snowpipe auto-ingest path is sketched (commented out) in `snowflake/05_copy_into.sql` but not built.
- The Airflow `admin`/`admin` login and the JWT signing secret in `airflow/docker-compose.yaml` are **local-development defaults only** — a real deployment would need proper secrets management and authentication, neither of which this project implements.
- A few dataset-derived identifiers (e.g. the `MART_DAILY_CITY_REVENUNE` table/mart name) carry a spelling inconsistency that was propagated from the original design into dbt models, SQL, and Python. It is left unchanged intentionally, since renaming it would require a coordinated schema migration across multiple layers — documented here rather than fixed casually.
- No CI pipeline is set up; dbt tests and the AI eval harness are run manually / via the Airflow DAG, not on every commit.
- Data provenance is only partially verifiable (see **Data provenance clarification** above).

## Future improvements

- Wire up the Snowpipe auto-ingest path already sketched in `snowflake/05_copy_into.sql`.
- Populate dbt snapshots for slowly-changing dimensions (restaurant menu/pricing changes over time).
- Add a small (few-thousand-row) sample dataset so the pipeline can be tried without sourcing the full ~2.3 GB dataset.
- Expand the golden-set eval beyond 12 + 8 questions as more edge cases are found in production-style use.

## Security notes

- No credentials, API keys, or passwords are hardcoded anywhere in this repository — all are read from environment variables (`os.getenv`, Airflow env injection, dbt `env_var()`).
- `aws/iam/*.json` policy templates use placeholders (`<BUCKET>`, `<ROLE_ARN>`, `<ACCOUNT_ID>`, etc.) only.
- The `airflow/docker-compose.yaml` `admin`/`admin` login and JWT secret are local-development conveniences, not production credentials — replace both before running this anywhere reachable outside your own machine.
- `zomato dataset/users.csv` contains a `password` column with synthetic-looking values (email domains use the reserved `example.com`/`.net`/`.org` documentation domains, indicating generated test data). The dbt staging model `stg_users.sql` deliberately excludes this column from every downstream table.
- This repository does not include any real Snowflake, AWS, or OpenAI credentials, and none should ever be committed — see `.gitignore`.

## Student project note

This is a self-directed learning/portfolio project built to practice end-to-end data engineering and applied-AI patterns. It is not a production system, has not been load-tested, and several defaults (auth, warehouse sizing, error handling) reflect that. It's presented here as an honest example of the engineering practices involved — schema testing, incremental models, safety guards on LLM-generated SQL, and treating an AI feature's quality as something to measure rather than assume.
