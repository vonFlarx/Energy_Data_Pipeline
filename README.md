# Snow, Water and the Swiss Winter Premium ⚡🇨🇭

An automated AWS data lake that ingests Swiss and European electricity market data, weather, snow and reservoir data to analyze how hydrological anomalies drive the Swiss winter electricity price premium.

Project context and backlog: [Project_template.md](Project_template.md) · Rules: [project_guidelines.md](project_guidelines.md) · AI assistants start here: [HANDOVER.md](HANDOVER.md)

## 🏗️ Architecture

1. **Sources:** ENTSO-E, MeteoSwiss Open Data, SLF, SFOE (BFE), World Bank Pink Sheet.
2. **Scheduled Ingestion:** Amazon EventBridge rules trigger one Python Lambda per source.
3. **Bronze (`raw/`):** Append-only, original format, partitioned by source, dataset and `ingest_date`.
4. **Silver (`clean/`):** Parquet, UTC timestamps, `duration_minutes`, deduplicated, QC flags, registered in Glue.
5. **Gold (`gold/`):** Weekly star schema joining prices, weather, snow and reservoir levels (Athena CTAS, refreshed after every Silver run).
6. **Analytics Engine:** AWS Glue Data Catalog (`swissenergy`) & Amazon Athena.
7. **Presentation:** Python analysis (RQ1/RQ2) and a Power BI (or Grafana) dashboard reading Athena directly ([docs/dashboard_connection.md](docs/dashboard_connection.md)).

All resources live in account `353400075932`, region `us-east-1`, bucket `swissenergy-dl-353400075932`.

## 📊 Data Sources

| Source | Content | Access | Format | Schedule (UTC) | History |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **ENTSO-E Transparency** | Day-ahead prices CH, DE_LU (DE_AT_LU before Oct 2018), FR, IT_NORD; CH total load; CH generation per production type | Security token | XML | Daily 15:00 | 2015 → today |
| **MeteoSwiss Open Data** | Daily values of all ~158 SwissMetNet and ~142 precipitation stations (temperature, precipitation, snow depth, radiation, …) | Open, no key | CSV (`;`) | Daily 08:00 | Full station record |
| **SLF** | IMIS daily snow depth & new snow (~200 stations), manual study plots | Open, no key | JSON (API) / CSV (history) | Daily 07:00, 7-day window | Full record (1990s →) |
| **SFOE / BFE** | Reservoir storage per region (VS, GR, TI, rest of CH), weekly | Open, no key | CSV | Weekly, Thu 06:00 | 2000 → today |
| **World Bank Pink Sheet** | Monthly commodity prices (gas TTF / Henry Hub, coal) | Open, no key | XLSX | Monthly, 5th 06:00 | 1960 → today |

Attribution: "Source: MeteoSwiss"; SLF IMIS data DOI [10.16904/envidat.406](https://doi.org/10.16904/envidat.406).

## 🚀 Getting Started

**1. AWS login (once per session)**
```powershell
aws configure sso      # first time only: session "hslu", start URL https://hslu.awsapps.com/start,
                       # SSO region us-east-1, account DLDW_202616, profile name "default"
aws sso login          # every time the session has expired
aws sts get-caller-identity
```

**2. Local environment**
```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```
Create `.env` (git-ignored) with your ENTSO-E token:
```
ENTSOE_TOKEN=...
```

**3. Deploy / update all Lambdas and schedules**
```powershell
.venv\Scripts\python scripts\deploy_lambdas.py            # all
.venv\Scripts\python scripts\deploy_lambdas.py entsoe     # one function
```

**4. Historical backfill (one-off, safe to re-run)**
```powershell
.venv\Scripts\python scripts\backfill_2015_2026.py                # all sources
.venv\Scripts\python scripts\backfill_2015_2026.py entsoe --from 2024
```

**5. Run one ingestion manually**
```powershell
aws lambda invoke --function-name swissenergy-entsoe-ingest --cli-binary-format raw-in-base64-out --payload '{\"start\":\"2026-11-01\",\"end\":\"2026-11-03\"}' out.json
```

## 🗂️ Repository

```text
lambdas/           one folder per source + common/ingest_utils.py (shared helpers)
transformations/   Bronze → Silver (bronze_to_silver.py + silver_<source>.py, qc_engine.py) → Gold (silver_to_gold.sql/.py, athena_schema_setup.sql)
analysis/          RQ1 / RQ2 models and charts
scripts/           deploy_lambdas.py, backfill_2015_2026.py, build_gold.py, publish_results.py (model results → Athena), export_gold.py (CSV fallback)
docs/              architecture/ (diagram), dashboard_connection.md, presentation_outline.md; archive/ holds the retired Learner Lab setup
```

## 🎯 Status

- [x] Ingestion for all five sources, scheduled with EventBridge
- [x] Historical backfill (ENTSO-E 2015 →, MeteoSwiss, SLF; SFOE and World Bank are full snapshots)
- [x] Silver layer for all sources, daily at 15:30 UTC, queryable in Athena (database `swissenergy`): `entsoe_prices`, `entsoe_load`, `entsoe_generation`, `meteoswiss_daily`, `meteoswiss_stations`, `slf_snow_daily`, `slf_stations`, `sfoe_reservoirs`, `worldbank_commodities`; UTC, `duration_minutes`, deduplication, QC flags, stations mapped to SFOE reservoir regions
- [x] Gold weekly star schema: `gold_dim_week`, `gold_market_weekly`, `gold_hydro_weekly`, rebuilt by Lambda `swissenergy-silver-to-gold` after every Silver run (locally: `python scripts\build_gold.py`)
- [x] Athena views on Gold: `v_weekly_wide` (RQ1), `v_hydro_regional_wide`, `v_rq2_reservoir`, `v_pipeline_status`
- [x] RQ1 winter premium OLS, first version (`python analysis\rq1_winter_premium_ols.py`, results in `analysis/output/`); robustness checks and report charts (`python analysis/rq1_robustness_and_charts.py` -> [analysis/rq1_results.md](analysis/rq1_results.md), `analysis/charts/`)
- [x] RQ1 results as Athena tables for Tableau / BI (written by both RQ1 scripts to `s3://swissenergy-dl-353400075932/results/<table>/`): `rq1_coefficients`, `rq1_effects`, `rq1_model_fit`, `rq1_weekly_fit`, `rq1_robustness`
- [x] RQ2 reservoir forecast (`python analysis/rq2_reservoir_forecast.py` -> [analysis/rq2_results.md](analysis/rq2_results.md), `analysis/charts/`)
- [x] Model results in Athena: `gold_rq1_effects`, `gold_rq2_predictions`, `gold_rq2_scores` (`python scripts/publish_results.py`)
- [x] Architecture diagram ([docs/architecture/architecture.png](docs/architecture/architecture.png)) and presentation outline ([docs/presentation_outline.md](docs/presentation_outline.md))
- [x] Business questions BQ2-BQ5, RQ1 validation, RQ5 switch analysis (`analysis/business_questions.py`, `rq1_validation.py`, `rq5_resolution_switch.py` -> `analysis/bq_results.md`, `rq1_validation.md`, `rq5_results.md`; dashboard tables `gold_bq*` via `scripts/publish_results.py`)
- [ ] RQ4 precision: 200 manual reviews in `docs/qc_review/qc_review_sample.csv`, then `python scripts/qc_review_sample.py score`
- [x] Dashboard: Power BI project `Swissenergy_Visualization.pbip` on Athena, 10 pages (premium, hydrology, RQ1, RQ1 robustness, RQ2, data lake, BQ2-BQ5); setup in [docs/dashboard_connection.md](docs/dashboard_connection.md)
- [ ] GitHub Actions deployment (OIDC)
