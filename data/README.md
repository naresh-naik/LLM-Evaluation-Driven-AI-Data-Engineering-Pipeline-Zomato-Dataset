# Dataset

This project expects a local `zomato dataset/` folder (kept out of version control) containing seven CSV files. This document describes what's expected, why the raw data isn't committed, and what can honestly be said about where it came from.

## Expected files

Based on `snowflake/04_raw_tables.sql` and the dbt staging models in `zomato/models/staging/`, the pipeline expects:

| File | Approx. size | Role | Notes |
|---|---|---|---|
| `restaurant.csv` | ~45 MB | Dimension | Messy source data — free-text rating/cost fields, trailing city in address |
| `users.csv` | ~11 MB | Dimension | Includes a `password` column (see **Data notes** below) |
| `food.csv` | ~17 MB | Dimension | `f_id, item, veg_or_non_veg` |
| `menu.csv` | ~63 MB | Dimension | Links restaurants to food items with price |
| `orders.csv` | ~1.2 GB | Fact | Referred to in SQL comments as "generated (clean, typed)" |
| `order_items.csv` | ~911 MB | Fact | Referred to in SQL comments as "generated (clean, typed)" |
| `reviews.csv` | ~24 MB | Fact | Free-text review comments, used by the AI/RAG layer |

Total: **~2.3 GB**, plain CSV, no compression.

Column-level layout for each file (including the leading unnamed index column present in the four dimension files) is documented directly in `snowflake/04_raw_tables.sql`.

## Why this data is not committed to GitHub

- `orders.csv` (~1.2 GB) and `order_items.csv` (~911 MB) each individually exceed GitHub's 100 MB per-file limit.
- The full dataset (~2.3 GB) is far past what's reasonable to version-control in a portfolio repository.
- The raw CSVs are treated as an external input to the pipeline (loaded into Snowflake via S3 + `COPY INTO`, per `snowflake/03_stage_and_formats.sql` and `snowflake/05_copy_into.sql`), not as project source code.

## How to obtain the data

This project does not bundle a data source or download link. To run the pipeline, provide your own copy of the seven CSV files listed above, matching the column layouts documented in `snowflake/04_raw_tables.sql`, and place them in a local `zomato dataset/` folder (the exact folder name is not required by any code — nothing in this repository hardcodes a path to it; it is only referenced in the manual S3-upload steps in the `snowflake/` SQL scripts).

If you already have a compatible restaurant/order/review dataset, you can adapt the column mapping in `snowflake/04_raw_tables.sql` and the dbt staging models under `zomato/models/staging/` to match it.

## Dataset Access

The raw dataset used in this project is approximately 2.3 GB and is intentionally excluded from this repository because of its size (see **Why this data is not committed to GitHub** above).

**Dataset Download:** [Google Drive — Zomato Dataset](https://drive.google.com/drive/folders/1o-EDsZT6wJmxQMJhB5vhmzo4HuaORwu0?usp=drive_link)

This Google Drive folder is provided purely as a convenient copy of the dataset for running this project — it is not being claimed as the original source of the data (see **Data provenance note** below).

After downloading, place the CSV files inside the local `zomato dataset/` directory at the project root.

## Data provenance note

The project's tables, dashboards, and DAG are consistently named "Zomato." However, the restaurant records in `restaurant.csv` contain `link` values pointing to `swiggy.com` (a different food-delivery platform), not `zomato.com`. This project does not make a claim about the original source of the data beyond what is observable in the files themselves — the "Zomato" naming reflects the project's framing, not a verified data source. See the **Data provenance clarification** section of the root [README.md](../README.md) for the same note.

## Data notes

- `users.csv` includes a `password` column with plaintext-looking values. The associated email addresses use the reserved documentation domains `example.com` / `example.net` / `example.org` (RFC 2606), which indicates this is synthetic/generated test data rather than real user credentials. The dbt staging model `zomato/models/staging/stg_users.sql` deliberately excludes this column from all downstream tables — it is never loaded past the RAW layer in practice.
- The two fact tables (`orders.csv`, `order_items.csv`) are described in `snowflake/04_raw_tables.sql` as "generated (clean, typed)," suggesting they were synthetically generated to accompany the dimension tables rather than scraped directly.
