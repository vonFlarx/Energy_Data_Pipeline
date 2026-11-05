# Project Guidelines: Snow, Water and the Swiss Winter Premium

This document outlines the coding standards, architectural rules, and operational workflows for the SwissEnergy-DLW project. All team members (Max, Stefan, Florian) and AI assistants should follow these guidelines to keep the code consistent and deployments reliable in the HSLU team AWS account.

## 1. AWS Account Rules (CRITICAL)
The project runs in the HSLU team account `DLDW_202616` (`353400075932`), accessed through IAM Identity Center (`https://hslu.awsapps.com/start`).
* **Region:** Use `us-east-1` for everything. Other regions are blocked by account policy.
* **Access:** Log in with `aws sso login`. There are no IAM users and no long-lived access keys; do not create any.
* **IAM roles:** Custom roles are allowed, but keep them least-privilege and create them only through scripts (`scripts/deploy_lambdas.py`). All ingestion Lambdas share `swissenergy-lambda-role`.
* **Credentials & secrets:** Never hardcode credentials. API tokens (e.g. `ENTSOE_TOKEN`) live in the local `.env` (git-ignored) and are injected into Lambda environment variables by the deploy script. Never print or log a token; `ingest_utils.http_get(..., secret=token)` masks it.
* **Naming:** Lambdas `swissenergy-<source>-ingest`, EventBridge rules `swissenergy-<source>-schedule`, bucket `swissenergy-dl-353400075932`, Glue database `swissenergy`.
* **Cost:** Keep Glue crawlers on demand (not scheduled). Prefer Athena CTAS or Lambda for transformations over Glue ETL jobs unless data volume requires Spark.

## 2. Medallion Data Architecture Rules
* **Bronze (Raw):**
  * Append-only. Never overwrite or delete historical data. Every key carries the ingestion timestamp.
  * Save data in its native format (XML, JSON, CSV, XLSX), byte-for-byte as received.
  * Key layout: `raw/<source>/<dataset partitions>/ingest_date=YYYY-MM-DD/<name>_<YYYYMMDDTHHMMSSZ>.<ext>`, e.g. `raw/entsoe/dataset=prices/zone=CH/ingest_date=2026-11-05/202611010000_202611030000_20261105T093111Z.xml`.
  * `ingest_date` is when the data landed, not the period it describes. Re-fetching overlapping windows is intended; Silver resolves duplicates (latest ingestion wins).
* **Silver (Clean):**
  * **Timezones:** Convert ALL timestamps to standard `UTC`. Do not use local timezones (CET/CEST) here to avoid daylight saving time gaps/overlaps.
  * **Resolution Tracking:** Always append `duration_minutes` and keep the source `resolution` (e.g. `PT15M` vs `PT60M`). Do not resample rows yet.
  * **Deduplication:** One row per natural key (e.g. timestamp + zone + series), keeping the most recent ingestion.
  * **Quality Control (QC):** Never drop anomalous or missing rows. Append boolean QC flags (e.g., `qc_flag_out_of_range = True`) so researchers can analyze the raw integrity.
  * **Format:** Parquet, partitioned by data date (e.g. `clean/<dataset>/year=YYYY/month=MM/`).
* **Gold (Aggregated):**
  * Join and aggregate data to a strict weekly grain.
  * Use time-duration weighted averages for energy data, not simple row-count averages.

## 3. GitHub & CI/CD Workflow
* **Single Source of Truth:** Do not write code directly in the AWS Lambda Console. Write locally, deploy with `python scripts/deploy_lambdas.py`, and commit to GitHub.
* **Branching Strategy:**
  * Use feature branches (e.g., `feature/meteo-ingestion`, `fix/entsoe-parser`).
  * Open a Pull Request (PR) to merge into `main`. Do not push directly to `main`.
* **Deployment:** Until the GitHub Actions pipeline exists, deploy from a local machine after `aws sso login`. The planned `.github/workflows/deploy_aws.yml` will run the same script on merge to `main`, authenticating through a GitHub OIDC role (no stored AWS keys).

## 4. Coding Standards (Python & AWS Lambda)
* **Language:** Python 3.12+.
* **Dependencies:** Keep Lambda deployment packages as small as possible. Every Lambda directory has its own `requirements.txt`; ingestion Lambdas use only the standard library + boto3. Shared code goes into `lambdas/common/`, which the deploy script bundles into every package.
* **Logging:** Use Python's built-in `logging` module (`logging.getLogger().setLevel(logging.INFO)`). Print statements are insufficient. Log starting parameters, records processed, and exact error traces so they appear cleanly in AWS CloudWatch.
* **Resiliency (Try/Except):** Wrap each API call and parse step in `try/except` so one failing item does not stop the others. At the end of a run, raise if any item failed (`ingest_utils.finish`): partial results stay in S3, the failure shows up in CloudWatch metrics, and EventBridge retries the run. Retries are safe because Bronze is append-only.

## 5. Working with AI Tools
* **Context is Key:** Always provide `Project_template.md` and this `project_guidelines.md` file as context when prompting AI tools (Claude Code, Amazon Q, GitHub Copilot, ChatGPT).
* **Ask for Infrastructure as Code / Scripts:** Do not ask "how" to do something in the console. Ask the AI to write the Python `boto3` script or SQL DDL to achieve the goal programmatically.
* **Error Debugging:** If an AWS deployment or Lambda fails, copy the exact CloudWatch logs and paste them to the AI to pinpoint the exact failure.
