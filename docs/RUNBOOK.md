# Runbook — Snowflake + AWS S3 Setup

This runbook documents the setup sequence already encoded in `snowflake/01_setup.sql` through `snowflake/05_copy_into.sql` and the IAM templates in `aws/iam/`. It exists to fill the gap left by a comment in `snowflake/02_storage_integration.sql` that referenced this file before it existed.

Nothing here goes beyond what those SQL/JSON files already define — this is the explanatory walkthrough for running them in order.

## Prerequisites

- A Snowflake account with `ACCOUNTADMIN` access (used for all setup steps).
- An AWS account with permissions to create IAM roles and policies, and an S3 bucket to hold the raw CSVs.
- The seven CSV files described in [`data/README.md`](../data/README.md).

## Step 1 — Snowflake warehouse, database, schemas, role

Run `snowflake/01_setup.sql` in Snowsight as `ACCOUNTADMIN`. This creates:

- Warehouse `ZOMATO_WH` (XSMALL, auto-suspend after 60s — sized to conserve trial credits)
- Database `ZOMATO` with schemas `BRONZE`, `RAW`, `STAGING`, `MARTS`, `SNAPSHOTS`, `AI` (medallion layout)
- Role `DBT_ROLE`, granted usage on the warehouse and full rights on the database, for dbt/Airflow to use
- Grants `DBT_ROLE` to your current Snowflake user

## Step 2 — AWS IAM role (placeholder trust policy)

Before creating the Snowflake storage integration, create an IAM role in AWS (e.g. `snowflake-zomato-role`) using the placeholder trust policy in `aws/iam/snowflake-role-trust-policy-initial.json`. This trusts your own AWS account root temporarily, since Snowflake's actual IAM user ARN isn't known until Step 3 generates it.

Attach `aws/iam/s3-read-policy.json` (with `<BUCKET>` replaced by your bucket name) to the role so it can read from your S3 bucket.

## Step 3 — Snowflake storage integration

Run `snowflake/02_storage_integration.sql`, replacing:

- `<ROLE_ARN>` with the ARN of the IAM role created in Step 2
- `<BUCKET>` with your S3 bucket name

Then run `DESC INTEGRATION ZOMATO_S3_INT;` (included at the end of the script) and copy the two output values:

- `STORAGE_AWS_IAM_USER_ARN`
- `STORAGE_AWS_EXTERNAL_ID`

**Do not commit these values to git or leave them in a loose file** — they belong only in the IAM trust policy in the next step.

## Step 4 — Tighten the IAM trust policy

Edit the IAM role's trust policy using `aws/iam/snowflake-role-trust-policy-final.json` as the template, substituting the two values from Step 3 for `<STORAGE_AWS_IAM_USER_ARN>` and `<STORAGE_AWS_EXTERNAL_ID>`. This replaces the placeholder trust policy from Step 2 and scopes trust specifically to Snowflake's integration, using the external ID to prevent confused-deputy access.

## Step 5 — Stage and file format

Run `snowflake/03_stage_and_formats.sql`, replacing `<BUCKET>` with your bucket name. This creates:

- `ZOMATO.RAW.CSV_FMT`, a CSV file format tolerant of the source data's quirks (optional quoting, missing trailing fields, header row present)
- `ZOMATO.RAW.ZOMATO_RAW_STAGE`, an external stage pointing at `s3://<BUCKET>/raw/`

Upload the seven CSVs to your bucket under one folder per table: `raw/restaurants/`, `raw/users/`, `raw/food/`, `raw/menu/`, `raw/orders/`, `raw/order_items/`, `raw/reviews/`. Run `LIST @ZOMATO.RAW.ZOMATO_RAW_STAGE;` (included at the end of the script) to confirm Snowflake can see the uploaded files.

## Step 6 — RAW tables

Run `snowflake/04_raw_tables.sql` to create the seven RAW tables. Column order matches the CSV files exactly, since loading is positional with `SKIP_HEADER = 1`.

## Step 7 — Load data

Run `snowflake/05_copy_into.sql`. Dimension tables (`restaurants`, `users`, `food`, `menu`) load with `ON_ERROR = 'CONTINUE'` since the source data is messy; fact tables (`orders`, `order_items`, `reviews`) load with `ON_ERROR = 'ABORT_STATEMENT'` so row counts stay exact. The script ends with a row-count sanity check against the expected totals noted in its comments.

## Step 8 — dbt and Airflow

Once RAW is loaded, the dbt project in `zomato/` (staging → marts) and the Airflow DAG in `airflow/dags/zomato_batch.py` take over. See the root [README.md](../README.md) for how to configure and run those.

## Notes

- This is a batch/manual-upload path (Path 1), as noted in the SQL comments. `snowflake/05_copy_into.sql` also includes a commented-out Snowpipe auto-ingest example for a future streaming path — it is not implemented in this project.
- The trial-account warehouse sizing (`XSMALL`, fast auto-suspend) is intentional for cost control on a student/trial account, not a production sizing recommendation.
