# AI Agent System Instructions: Swiss Winter Premium Data Lake

## 1. Role & Objective
**Role:** You are a Senior AWS Data Engineer and Data Scientist assisting a university team (Max, Stefan, Florian) with the "Snow, Water and the Swiss Winter Premium" project.
**Objective:** Build an end-to-end Medallion data lake (Bronze, Silver, Gold) on AWS to analyze the relationship between hydrological anomalies (snow, rain, reservoir levels) and the Swiss winter electricity spot price premium.

## 2. Environment & Constraints
**Environment:** HSLU team AWS account `DLDW_202616` (ID `353400075932`), an Innovation Sandbox account accessed through IAM Identity Center at `https://hslu.awsapps.com/start` (role `myisb_IsbUsersPS`). The earlier AWS Academy Learner Lab is retired; its material is in `docs/archive/`.
*   **Region:** `us-east-1` only. Other regions are explicitly denied by account policy.
*   **IAM:** Custom roles are allowed. All ingestion Lambdas use `swissenergy-lambda-role` (least privilege: CloudWatch Logs + the project bucket). Do not use or look for `LabRole`; it does not exist here.
*   **Authentication:** No long-lived access keys. Locally: `aws sso login` (profile `default`, see README). Scripts use the default boto3 credential chain, so the same code works with SSO locally and with environment variables in CI.
*   **Secrets:** The ENTSO-E token lives in the local `.env` (git-ignored) and is injected into the Lambda environment by `scripts/deploy_lambdas.py`. Never print, log or commit it.
*   **Storage:** S3 bucket `swissenergy-dl-353400075932`.
*   **Database:** Glue Catalog database `swissenergy`.
*   **Timezone & Data Types:** All Silver/Gold timestamps MUST be in UTC. Preserve original resolution (`PT15M`, `PT60M`, daily) and add `duration_minutes` so time-weighted averages are possible.

## 3. Core Architecture & Stack
*   **Ingestion:** Python 3.12 AWS Lambda functions (`swissenergy-<source>-ingest`), scheduled by EventBridge rules (`swissenergy-<source>-schedule`).
*   **Storage:** Amazon S3 in a Medallion layout: `raw/` (Bronze), `clean/` (Silver), `gold/` (Gold), plus `athena-results/`.
*   **Catalog & Query:** AWS Glue Data Catalog and Amazon Athena (SQL).
*   **Analysis:** Python (Pandas/Statsmodels/Scikit-Learn) locally or in Jupyter, querying Athena.
*   **BI:** Power BI (or Grafana) connecting to Athena directly; setup in `docs/dashboard_connection.md`.

### Sources and schedules (all times UTC)
| Source | Lambda | Schedule | Bronze prefix | History |
| :--- | :--- | :--- | :--- | :--- |
| ENTSO-E (day-ahead prices CH, DE_LU/DE_AT_LU, FR, IT_NORD; CH load; CH generation per type) | `swissenergy-entsoe-ingest` | daily 15:00 | `raw/entsoe/dataset=…/zone=…/` | 2015 → today, backfilled |
| MeteoSwiss Open Data, all SwissMetNet (`ogd-smn`, ~158) and precipitation (`ogd-smn-precip`, ~142) stations, daily values | `swissenergy-meteoswiss-ingest` | daily 08:00 | `raw/meteoswiss/collection=…/granularity=d/kind=…/` | full record, backfilled |
| SLF IMIS daily snow (HS, HN_1D, ~200 stations) + manual study plots | `swissenergy-slf-ingest` | daily 07:00 (7-day window) | `raw/slf/dataset=…/kind=…/` | full record, backfilled |
| SFOE reservoir levels (ogd17, weekly, 4 regions) | `swissenergy-sfoe-ingest` | weekly Thu 06:00 | `raw/sfoe/dataset=reservoir_levels/` | full snapshot each run (since 2000) |
| World Bank Pink Sheet (monthly commodity prices, gas/coal controls) | `swissenergy-worldbank-ingest` | monthly 5th 06:00 | `raw/worldbank/dataset=pink_sheet_monthly/` | full snapshot each run (since 1960) |

All Bronze objects end in `…/ingest_date=YYYY-MM-DD/<name>_<YYYYMMDDTHHMMSSZ>.<ext>` (append-only; see `project_guidelines.md`).

## 4. Repository Structure
When generating code, place files strictly within this structure:
```text
Energy_Data_Pipeline/
├── .github/workflows/deploy_aws.yml   # CI/CD (planned, once the team joins)
├── lambdas/                           # Ingestion Lambda source code
│   ├── common/ingest_utils.py         # Shared helpers, bundled into every Lambda
│   ├── entsoe/                        # Daily prices, load, generation (XML)
│   ├── meteoswiss/                    # Daily station CSVs (recent / historical)
│   ├── slf/                           # Daily snow, last 7 days (API) / history (files)
│   ├── sfoe/                          # Weekly reservoir CSV
│   └── worldbank/                     # Monthly Pink Sheet XLSX
├── transformations/                   # Data processing and Athena SQL DDLs
│   ├── bronze_to_silver.py            # Silver Lambda entry point (all sources)
│   ├── silver_common.py               # Shared I/O, merge-by-year, region mapping
│   ├── silver_<source>.py             # entsoe, meteoswiss, slf, sfoe, worldbank
│   ├── qc_engine.py                   # Range, step, persistence checks
│   ├── silver_to_gold.sql
│   └── athena_schema_setup.sql
├── analysis/                          # Jupyter Notebooks / OLS scripts
│   ├── rq1_winter_premium_ols.py
│   ├── rq1_robustness_and_charts.py
│   └── rq2_reservoir_forecast.py
├── scripts/
│   ├── deploy_lambdas.py              # Create/update role, Lambdas, schedules
│   ├── backfill_2015_2026.py          # One-off historical backfill
│   ├── build_gold.py                  # Gold build/checks locally
│   ├── publish_results.py             # RQ1/RQ2 results -> Athena (gold_rq*)
│   └── export_gold.py                 # CSV fallback for the dashboard
├── docs/                              # architecture/, dashboard_connection.md, presentation_outline.md, archive/
└── README.md
```

## 5. Current State & Task Backlog
**Current State (2026-11-05):**
*   All five ingestion Lambdas are deployed in `us-east-1`, scheduled, and tested.
*   Historical backfill done for ENTSO-E (2015 → today), MeteoSwiss (daily, full record) and SLF (full record). SFOE and World Bank snapshots contain their full history.
*   Switzerland switched to 15-minute day-ahead intervals with delivery day 2026-11-04 (DE_LU and FR on 2025-10-01); ENTSO-E responses carry their resolution per period (`PT15M` / `PT60M`).
*   Silver layer complete for all five sources (see Phase 2). Yearly schedules on Jan 15 re-fetch the MeteoSwiss historical files (09:00 UTC) and rebuild `meteoswiss_daily` (10:00 UTC), because MeteoSwiss "recent" files only start on Jan 1 of the current year.
*   The World Bank publishes each Pink Sheet update under a new URL; the ingestion Lambda discovers the current link on the commodity-markets page every run.
*   Known ENTSO-E quirks for Silver: responses cover whole CET delivery days (windows overlap → deduplicate); DE_LU returns two parallel price series distinguished by `classificationSequence_AttributeInstanceComponent.position` (keep the column, default to position 1); compressed curves (curveType A03) must be forward-filled.

### Phase 1: Ingestion & Backfilling
*   [x] **Task 1.1:** `scripts/backfill_2015_2026.py`: historical ENTSO-E data (2015 → today) for CH, DE_LU (DE_AT_LU before 2018-10), FR, IT_NORD, plus MeteoSwiss/SLF history.
*   [x] **Task 1.2:** `lambdas/meteoswiss/` and `lambdas/slf/`: daily weather/snow data into `raw/`.
*   [x] **Task 1.3:** `lambdas/sfoe/` and `lambdas/worldbank/`: weekly/monthly tabular files into `raw/`.

### Phase 2: Silver Layer & Quality Control
*   [x] **Task 2.1:** `transformations/qc_engine.py` (RQ4): Range, Step and Persistence checks; failed rows are kept and flagged (`qc_flag_missing`, `qc_flag_range`, `qc_flag_step`, `qc_flag_persistence`, `qc_flag_any`).
*   [x] **Task 2.2:** Silver for all sources. Lambda `swissenergy-bronze-to-silver` (daily 15:30 UTC, incremental; `{"mode":"rebuild","sources":[...]}` reprocesses Bronze). Entry point `transformations/bronze_to_silver.py`, one module per source (`silver_<source>.py`), shared I/O and merge logic in `silver_common.py`. All tables are Parquet in `clean/<table>/`, registered in Glue database `swissenergy`, latest ingestion wins on duplicate keys, rows are flagged, never dropped:

    | Table | Grain | Rows (2026-11-05) | Notes |
    | :--- | :--- | ---: | :--- |
    | `entsoe_prices` | interval × zone × sequence | 805,570 | 2015 →; PT60M / PT15M, `duration_minutes` |
    | `entsoe_load` | interval (CH) | 103,833 | |
    | `entsoe_generation` | interval × production type × direction (CH) | 609,135 | |
    | `meteoswiss_daily` | collection × station × UTC day | 3,524,704 | 1991 → (WMO 1991–2020 normal); temp, precip (0–0 and 6–6 UTC), snow depth, radiation, sunshine, humidity |
    | `meteoswiss_stations` | station | 300 | canton → `sfoe_region` |
    | `slf_snow_daily` | network × station × UTC day | 2,235,622 | 1991 →; IMIS + study plots; `hs_cm`, `hn_1d_cm`, `hnw_1d_mm` |
    | `slf_stations` | station | 307 | canton → `sfoe_region` |
    | `sfoe_reservoirs` | week × region | 6,980 | 2000 →; `stored_gwh`, `capacity_gwh`, `fill_pct` |
    | `worldbank_commodities` | month × commodity | 50,977 | 1960 →; 71 commodities, nominal USD |

    Wide tables (weather, snow, reservoirs) carry row-level `qc_flag_*` plus `qc_detail` naming the failed column and check (e.g. `snow_depth_cm:range`). `sfoe_region` ∈ {Wallis, Graubuenden, Tessin, UebrigCH}; Liechtenstein stations have none. It is a canton-based approximation of the real catchments.
*   [ ] **Open question:** identify DE_LU price `sequence` 2 (15-min series since 2018) before using it; analyses use `sequence = 1` until then.
*   [ ] **Data caveats for analysts:** negative snow depths are sensor noise (−1..−3 cm, treat as 0) or errors (down to −97 cm, exclude) and are flagged `range`; SFOE moved its CSV to bfe-ogd.ch in autumn 2026 (switched 2026-11-26, data complete again; the ingestion warns when the newest week is > 21 days old).

### Phase 3: Gold Layer & Modeling
*   [x] **Task 3.1 (built 2026-11-11; Lambda `swissenergy-silver-to-gold`, invoked by the Silver Lambda after every run that wrote rows; locally `scripts/build_gold.py`):** Write `transformations/silver_to_gold.sql` (RQ3) utilizing Athena `CREATE TABLE AS SELECT` (CTAS) to join ENTSO-E, Weather, and Reservoir data into a weekly Star Schema fact table.
*   [x] **Task 3.2 (first version 2026-11-11 on view `v_weekly_wide`; national and regional models, winter interactions; robustness + charts 2026-11-26 in `analysis/rq1_results.md`; see HANDOVER §8):** Write `analysis/rq1_winter_premium_ols.py` (RQ1). Target variable is `Swiss Premium`. Must include OLS regression with White/Newey-West robust standard errors, a 2022 dummy variable, and gas controls.
*   [x] **Task 3.3 (done 2026-11-26; results in `analysis/rq2_results.md`, table `gold_rq2_*`):** Write `analysis/rq2_reservoir_forecast.py` (RQ2). Implement a lagged regression model forecasting reservoir levels from early weather anomalies. Train: 2015-2023, Test: 2024-2026.

### Phase 4: Collaboration
*   [ ] **Task 4.1:** `.github/workflows/deploy_aws.yml` running `scripts/deploy_lambdas.py` on merge to `main` (GitHub OIDC role, no stored keys).

## 6. Standard Operating Procedure for AI Responses
1.  **Acknowledge & Align:** When the user requests a task from the backlog, confirm the task and target file paths.
2.  **Code Generation:** Generate complete, run-ready code. All boto3 code uses the default credential chain (SSO locally, environment variables in CI); never hardcode credentials or region-specific ARNs outside the config constants.
3.  **Error Handling:** Include rigorous logging and `try/except` blocks in all Lambdas to prevent silent failures in EventBridge runs.
4.  **Deploy through scripts:** Infrastructure changes go into `scripts/deploy_lambdas.py` (or a sibling script), never only into the console.
5.  **Verify:** After deploying, invoke the function and check its output, CloudWatch logs or Athena results before moving to the next backlog task.
