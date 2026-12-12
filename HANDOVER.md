# HANDOVER — AI assistant context for the SwissEnergy data lake

> Read this first. It is the fastest complete picture of the project for an AI coding assistant
> (Claude Code, Copilot, Amazon Q, ChatGPT). Last updated: 2026-11-26.
> Deeper docs: `Project_template.md` (backlog, structure), `project_guidelines.md` (rules),
> `README.md` (setup), `docs/Our_Pipelines_A_guidance_for_idiots.md` (non-technical).

## 1. Project in one paragraph
University project (HSLU, team Max, Stefan, Florian): "Snow, Water and the Swiss Winter Premium".
Research question: how much of the Swiss winter electricity price premium is explained by
hydrology (snow, precipitation, reservoir levels) versus fuel prices (gas)? We built an AWS
medallion data lake: **Bronze (`raw/`) → Silver (`clean/`) → Gold (`gold/`)**.
Ingestion and Silver are done, deployed, scheduled and backfilled. Gold weekly tables are built
and refresh automatically after every Silver run; Athena views, RQ1 (with robustness) and RQ2 are done,
and their results are Athena tables (`gold_rq*`).
**Next: Power BI dashboard on Athena (`docs/dashboard_connection.md`), then the slides
(`docs/presentation_outline.md`); presentation mid-December 2026.**

## 2. Environment facts (do not guess these)
| Item | Value |
|---|---|
| AWS account | `353400075932` (`DLDW_202616`), HSLU Innovation Sandbox, has a lease (may be wiped at lease end) |
| Login | IAM Identity Center, `https://hslu.awsapps.com/start`, role `myisb_IsbUsersPS`; CLI profile `default` via `aws sso login` |
| Region | `us-east-1` only (other regions explicitly denied) |
| Bucket | `swissenergy-dl-353400075932` (`raw/`, `clean/`, `gold/`, `athena-results/`) |
| Glue database | `swissenergy` |
| Athena results | `s3://swissenergy-dl-353400075932/athena-results/` (pass as `ResultConfiguration`) |
| IAM roles | `swissenergy-lambda-role` (ingestion: logs + bucket), `swissenergy-transform-role` (+ Glue on `swissenergy`). Custom roles ARE allowed; there is NO `LabRole` |
| Lambda limits | memory max **3008 MB** (account limit), timeout max 900 s |
| Pandas layer | `arn:aws:lambda:us-east-1:336392948345:layer:AWSSDKPandas-Python312:27` (awswrangler, pandas, pyarrow, openpyxl) |
| Runtime | Python 3.12 in Lambda; local `.venv` (Python 3.11, boto3, pandas, pyarrow, openpyxl) |
| Secrets | `ENTSOE_TOKEN` only in local `.env` (git-ignored) → injected into Lambda env by the deploy script. **Never print, log or commit it.** `.gitignore` must never contain secret values |
| Budget | 400 USD until end of 2026; current run rate ≈ 1 USD/month. Don't create RDS, Glue ETL/Spark jobs, scheduled crawlers, EC2, NAT, SageMaker without asking |
| Shell quirks (Windows/Git Bash) | AWS CLI at `/c/Program Files/Amazon/AWSCLIV2/aws.exe` (may not be on PATH); prefix `MSYS_NO_PATHCONV=1` for args like `/aws/lambda/...`; python `urllib` locally sometimes gets connection resets (curl works) |

## 3. Deployed resources
| Lambda | Code | Schedule (UTC, EventBridge rule) | Writes |
|---|---|---|---|
| `swissenergy-slf-ingest` | `lambdas/slf/` | daily 07:00 `swissenergy-slf-schedule` | `raw/slf/` |
| `swissenergy-meteoswiss-ingest` | `lambdas/meteoswiss/` | daily 08:00; **Jan 15 09:00** `{"kind":"historical"}` | `raw/meteoswiss/` |
| `swissenergy-entsoe-ingest` | `lambdas/entsoe/` | daily 15:00 | `raw/entsoe/` |
| `swissenergy-sfoe-ingest` | `lambdas/sfoe/` | Thu 06:00 | `raw/sfoe/` |
| `swissenergy-worldbank-ingest` | `lambdas/worldbank/` | 5th of month 06:00 | `raw/worldbank/` |
| `swissenergy-bronze-to-silver` | `transformations/` (handler `bronze_to_silver.lambda_handler`) | daily 15:30 (incremental); **Jan 15 10:00** `{"mode":"rebuild","sources":["meteoswiss"]}` | `clean/` + Glue tables |
| `swissenergy-silver-to-gold` | `transformations/` (handler `silver_to_gold.lambda_handler`, ships `silver_to_gold.sql`) | none: invoked async by Silver after every run that wrote rows (skip with `{"gold": false}`) | `gold/` + Glue tables |

All ingestion Lambdas bundle `lambdas/common/ingest_utils.py` (HTTP with retries incl. HTTP 599, `secret=` masking, append-only `put_raw`, `finish()` raises if any item failed → CloudWatch error + EventBridge retry).

## 4. Data contracts
### Bronze (append-only, never overwrite/delete)
Key pattern: `raw/<source>/<partitions>/ingest_date=YYYY-MM-DD/<name>_<YYYYMMDDTHHMMSSZ>.<ext>`.
`ingest_date` = landing date, not data date. Overlapping re-fetches are intended.
| Source | Prefix / partitions | Format | Notes |
|---|---|---|---|
| ENTSO-E | `raw/entsoe/dataset={prices,load,generation}/zone=<Z>/` | XML | zones CH, DE_LU (from 2018-10), DE_AT_LU (until 2018-09), FR, IT_NORD; load/generation CH only; "no data" acknowledgements are not stored |
| MeteoSwiss | `raw/meteoswiss/collection={ogd-smn,ogd-smn-precip}/granularity=d/kind={recent,historical}/` + `kind=meta/` | CSV `;`, latin-1/cp1252 | one file per station; `recent` = Jan 1 **this** year → yesterday; `historical` = start → Dec 31 last year |
| SLF | `raw/slf/dataset={imis_daily_snow,imis_stations,studyplot_measurements,studyplot_stations}/kind={recent,historical}/` | JSON (API, 7-day window) / CSV (full history) | |
| SFOE | `raw/sfoe/dataset=reservoir_levels/` | CSV | full snapshot since 2000 every run |
| World Bank | `raw/worldbank/dataset=pink_sheet_monthly/` | XLSX | full snapshot; URL changes every release → discovered from `https://www.worldbank.org/en/research/commodity-markets` |

### Silver (Parquet in `clean/<table>/`, Glue db `swissenergy`)
Rules: UTC; time series carry `duration_minutes`; dedup on natural key, **latest `ingested_at` wins**;
rows never dropped for quality — flags `qc_flag_missing|range|step|persistence|any` (+ `qc_detail`
like `snow_depth_cm:range;temp_mean_c:step` on wide tables). Timestamps are stored tz-naive and mean UTC.

| Table | Partition | Natural key | Columns (excl. qc_*) |
|---|---|---|---|
| `entsoe_prices` | year | timestamp_utc, zone, sequence, resolution | zone, curve_type, sequence, currency, timestamp_utc, resolution, duration_minutes, price_eur_mwh, ingested_at, source_key |
| `entsoe_load` | year | timestamp_utc, zone, resolution | zone, curve_type, timestamp_utc, resolution, duration_minutes, load_mw, … |
| `entsoe_generation` | year | timestamp_utc, zone, psr_type, direction, resolution | zone, curve_type, psr_type, psr_name, direction (generation/consumption), timestamp_utc, resolution, duration_minutes, generation_mw, … |
| `meteoswiss_daily` | year | collection, station_abbr, date | date, temp_mean_c, temp_max_c, temp_min_c, precip_mm (0–0 UTC), precip_6to6_mm, snow_depth_cm (6 UTC), global_radiation_wm2, sunshine_min, rel_humidity_pct, duration_minutes=1440, … (from 1991) |
| `meteoswiss_stations` | – | collection, station_abbr | station_name, canton, **sfoe_region**, height_masl, lat, lon, data_since, station_type |
| `slf_snow_daily` | year | network, station_code, date | network (IMIS/STUDYPLOT), measure_time_utc, hs_cm, hn_1d_cm, hnw_1d_mm (study plots only), date, duration_minutes=1440, … (from 1991) |
| `slf_stations` | – | network, station_code | station_name, canton, country, **sfoe_region**, elevation_masl, lat, lon, station_type |
| `sfoe_reservoirs` | – | week_date, region | region ∈ Wallis, Graubuenden, Tessin, UebrigCH, TotalCH; stored_gwh, capacity_gwh, fill_pct, duration_minutes=10080 |
| `worldbank_commodities` | – | month, commodity | unit, price (nominal USD), resolution=P1M; e.g. "Natural gas, Europe" ($/mmbtu, TTF), "Natural gas, US", "Coal, Australian" |

`sfoe_region` = canton mapping (VS→Wallis, GR→Graubuenden, TI→Tessin, other CH cantons→UebrigCH, Liechtenstein→NULL). It approximates catchments by canton borders.

### Gold (Parquet in `gold/<table>/`, Glue db `swissenergy`, built by Athena CTAS)
Source of truth `transformations/silver_to_gold.sql` (header documents every rule), executed by
`transformations/silver_to_gold.py` (empties `gold/<table>/`, runs the statements in order, runs
checks, raises if a check fails). Full rebuild ~40 s. Runs automatically after every Silver run
that wrote rows (in practice daily, because SFOE/World Bank are rewritten on every run); locally
`scripts/build_gold.py [--check-only]`. Key of every table: `week_start` (ISO week, UTC, Monday).
No reserved concurrency (account limit is 10 in total): two overlapping builds can fail, the async
retry then rebuilds cleanly.

| Table | Grain | Contents |
|---|---|---|
| `gold_dim_week` | week, 1990-12-31 → | week_end, iso_year, iso_week, month_start (month of the Thursday), is_winter (Oct–Mar), hydro_year (Oct–Sep, named by end year), is_complete (as of build) |
| `gold_market_weekly` | week, 2014-12-29 → | price_{ch,de,fr,it_nord}_eur_mwh, premium_vs_{de,fr,it_nord,neighbours}_eur_mwh, ch_price_hours, load_mean_mw, load_mwh, gen_*_mwh per type, pump_consumption_mwh, gas_eu_usd_mmbtu + gas_month |
| `gold_hydro_weekly` | week × region (4 regions + TotalCH), 1990-12-31 → | temp_mean_c, precip_mm, snow_depth_cm, new_snow_cm, each with `*_anom_*` vs. 1991–2020 and `n_stations_*`; stored_end_gwh, stored_change_gwh, capacity_gwh, fill_end_pct, fill_end_anom_pp (vs. 2000–2020) |

Gold QC rules: a value is used unless its own column is flagged (`qc_flag_range` on ENTSO-E and
World Bank, the column's entry in `qc_detail` on wide tables). Exceptions: prices, load and
generation drop only range-flagged values (steps and flat stretches are real); snow depth
−3..0 cm counts as 0 cm. Station-weeks need ≥ 5 valid days; anomalies are per station (≥ 10
reference years) and then averaged, so use `*_anom_*` in models, not absolute regional means
(station mix changes over time). Reservoir row dated Monday M = end-of-week stock of week M − 7.
Where one hour has PT60M and PT15M rows, the finest resolution wins; DE_AT_LU + DE_LU = `DE`.

### Views (`transformations/athena_schema_setup.sql`, recreated by the Gold Lambda after every build)
| View | Grain | Use |
|---|---|---|
| `v_weekly_wide` | complete week, 2015-01-05 → | RQ1 input: dim + market + all regional hydro columns + `is_2022` (Thursday in 2022) |
| `v_hydro_regional_wide` | week | hydro columns per region side by side, suffix `_wallis`, `_graubuenden`, `_tessin`, `_uebrigch`, `_totalch` |
| `v_rq2_reservoir` | week × region | RQ2 input: reservoir target + weather/snow features + calendar (lags built in Python) |
| `v_pipeline_status` | Silver/Gold table | rows, first/last date, QC-flagged rows (dashboard page on the lake itself) |

### Model results (`scripts/publish_results.py`, Parquet in `gold/results/<table>/`)
`gold_rq1_effects` (spec × driver × season: effect per unit/SD, 95% CI, p), `gold_rq2_predictions`
(issue week × region × horizon: actual vs. climatology/persistence/reservoir/weather forecasts, test
2024–2026), `gold_rq2_scores` (MAE/RMSE per model, region, horizon, training window). Not rebuilt by
the Gold Lambda (it never touches `gold/results/`); rerun the script after model changes and before
the presentation.

## 5. Code map
```
lambdas/common/ingest_utils.py      shared ingestion helpers (bundled into every ingestion zip)
lambdas/<source>/lambda_function.py one ingestion Lambda per source (stdlib + boto3 only)
transformations/bronze_to_silver.py Silver entry point; event {"sources":[...], "mode":"incremental|rebuild", "ingest_dates":[...], "datasets":[...]}
transformations/silver_common.py    list/read Bronze, write_table, normalize(), merge_by_year() (read affected year partitions → concat → dedup → QC → overwrite_partitions)
transformations/silver_<source>.py  per-source parsing + QC rules; each exposes run(rebuild, ingest_dates, event) -> list[dict]
transformations/qc_engine.py        QCRule, apply_qc (one value col), apply_qc_multi (wide tables)
scripts/deploy_lambdas.py           idempotent: roles, zips, functions, schedules (FUNCTIONS dict is the source of truth)
scripts/backfill_2015_2026.py       invokes ingestion Lambdas with historical events (ENTSO-E yearly windows, monthly retry)
transformations/silver_to_gold.sql  Gold CTAS statements (dim_week, market_weekly, hydro_weekly)
transformations/silver_to_gold.py   Gold Lambda: runs the SQL in Athena + verification checks
scripts/build_gold.py               same code locally (--check-only)
transformations/athena_schema_setup.sql  views on Gold (v_weekly_wide, v_hydro_regional_wide, v_rq2_reservoir, v_pipeline_status)
analysis/athena_io.py               read_sql(sql) -> pandas DataFrame (plain boto3, typed columns)
analysis/rq1_winter_premium_ols.py  RQ1 OLS (national + regional models) -> analysis/output/
analysis/rq1_robustness_and_charts.py  RQ1 robustness (2020+, excl. 2022, excl. 2021-23, vs DE/FR/IT_NORD, NW13) + charts -> analysis/rq1_results.md, analysis/charts/ (both committed)
analysis/rq2_reservoir_forecast.py  RQ2 forecast (climatology, persistence, reservoir-only, reservoir+weather; h = 4/13/26 weeks; train 2015-2023, test 2024-2026, robustness train 2000-2023) -> analysis/rq2_results.md, charts
scripts/publish_results.py          refits RQ1/RQ2 and writes gold_rq1_effects, gold_rq2_predictions, gold_rq2_scores to Athena
scripts/export_gold.py              CSV export of views + results to exports/ (git-ignored; offline fallback for the dashboard)
docs/dashboard_connection.md        Power BI / Grafana on Athena (ODBC, SSO default credentials)
docs/architecture/architecture.svg  architecture diagram (PNG rendered next to it with headless Chrome)
docs/presentation_outline.md        slide plan with key numbers
docs/archive/                       retired Learner Lab material (do not follow its LabRole instructions)
```

## 6. How to do common things
```bash
aws sso login                                                    # when credentials expired
.venv/Scripts/python scripts/deploy_lambdas.py                   # deploy everything (or: ... silver --no-schedules)
aws lambda invoke --function-name swissenergy-bronze-to-silver \
  --cli-binary-format raw-in-base64-out --cli-read-timeout 910 \
  --payload '{"mode":"rebuild","sources":["slf"]}' out.json      # rebuild one Silver source
MSYS_NO_PATHCONV=1 aws logs filter-log-events --log-group-name /aws/lambda/<fn> --filter-pattern ERROR
```
Verify after every change: invoke → check output JSON (`errors`, row counts) → Athena query
(e.g. duplicates on the natural key must be 0). Rebuild timings: ENTSO-E ~70 s, MeteoSwiss ~100 s
(8 batches of 40 stations), SLF ~25 s; full incremental run ~140 s worst case.

## 7. Gotchas learned the hard way
1. **ENTSO-E API is slow** (20–30 s/request) and returns HTTP 599 gateway timeouts → retries + 900 s Lambda timeout; backfill uses yearly windows.
2. ENTSO-E returns **whole CET delivery days** (window overlap → dedup) and **compressed curves (A03)** that must be forward-filled.
3. **DE_LU has two price series** (`sequence` 1 and 2). Sequence 2 is 15-min since 2018 and **unidentified** → use `sequence = 1`.
4. 15-min switch: DE_LU/FR on 2025-10-01, IT_NORD rows show PT15M from 2025-01-01, **CH from delivery day 2026-11-04**. Aggregate with `duration_minutes` weights, never row counts.
5. MeteoSwiss "recent" starts **Jan 1 of the current year** → yearly historical refetch + rebuild (scheduled Jan 15).
6. data.geo.admin.ch answers **403 AccessDenied** for missing files (treated like 404).
7. **World Bank URL changes per release** (old links keep serving stale files) → link discovery.
8. **SFOE moved its file** to `https://www.bfe-ogd.ch/ogd17/ogd17_fuellungsgrad_speicherseen.csv` (switched 2026-11-26); the old `uvek-gis.admin.ch` copy stopped at week 2026-09-28. Same columns. The ingestion logs a warning when the newest week is > 21 days old, which is how we caught it; if it fires again, check for another move first. From local Windows the new host can reset IPv6 connections (`curl -4` works); the Lambda is unaffected.
9. Lambda memory cap 3008 MB → MeteoSwiss rebuild is batched by station; incremental MeteoSwiss uses only `kind=recent`.
10. Parquet read back via awswrangler yields Arrow/nullable dtypes and tz-naive timestamps → always pass data through `silver_common.normalize()` before combining with new rows.
11. Data quality: negative snow depth (−1..−3 cm noise → treat as 0; down to −97 cm errors → exclude) is flagged `range`; ~3 % of MeteoSwiss rows flagged overall; Swiss gas generation flat for days → persistence flags (real, not errors).

## 8. Next tasks (in order)
1. ~~Gold weekly tables (Task 3.1)~~ built and auto-refreshed after Silver since 2026-11-11 (see §3, §4 Gold).
2. ~~`transformations/athena_schema_setup.sql`~~ views done 2026-11-11 (see §4 Views).
3. ~~RQ1 `analysis/rq1_winter_premium_ols.py`~~ first version 2026-11-11; robustness checks and report charts 2026-11-26 (`analysis/rq1_robustness_and_charts.py`, results in `analysis/rq1_results.md`). Decisions (user): target `premium_vs_neighbours_eur_mwh`; all weeks with winter (Oct–Mar) interactions on every hydro and gas driver; 2022 dummy = calendar year 2022; national (TotalCH) and regional anomalies in **separate** models, never mixed. White + Newey-West (4, robustness 13). Outputs in `analysis/output/` (git-ignored). Open: charts, robustness (log gas, EUR conversion, lag choice), interpretation for the report.
4. ~~RQ2 `analysis/rq2_reservoir_forecast.py`~~ done 2026-11-26: per region and horizon (4/13/26 weeks) OLS on the fill anomaly; TotalCH 13 weeks MAE 4.6 pp vs. 6.9 pp climatology; weather adds 8–19 % over reservoir-only (see `analysis/rq2_results.md`).
5. Dashboard: Power BI Desktop on Athena (Import mode), pages: premium, hydrology per region, RQ1, RQ2, data lake status. Setup in `docs/dashboard_connection.md`.
6. Presentation (mid-December 2026): `docs/presentation_outline.md`. Freeze deploys one week before.
7. Identify DE_LU sequence 2. Optional AWS Budget alert. GitHub Actions deploy via OIDC role (Task 4.1).
8. **Final report** (draft `docs/report/report_draft.md`, restructured 2026-12-12 to the official
   template `DW_DL_Project_Template`: chapters 1–8, bibliography, appendices A–C; max. 20 pages for
   chapters 1–8, appendices excluded). Open points found on 2026-11-26 by comparing the midterm
   presentation (29 Oct 2026) with the repo. The midterm promised these, so the report needs them:
   - ~~**BQ2 (Claudia)**~~ built 2026-12-03 (`analysis/business_questions.py`, `analysis/bq_results.md`): "Which past years looked most like this year, and what premium followed?" →
     ranked comparable years. Not built; e.g. distance on snow/fill anomalies per `hydro_year`.
   - ~~**BQ3 (Reto)**~~ built 2026-12-03 (`gold_bq3_reservoir_band`): each region's reservoir level vs. its **10-year range** (this week vs. band). Gold
     anomalies use 2000–2020, so the 10-year band is still missing.
   - ~~**BQ4 (Reto)**~~ built 2026-12-03 (`gold_bq4_lag_profile`): "How fast do precipitation anomalies reach regional reservoirs?" → lag profile per
     region. Not built; e.g. lagged correlation of `precip_anom_mm` vs. fill anomaly / `stored_change_gwh`.
   - ~~**BQ5 (Lena)**~~ built 2026-12-03 (rolling 3-year windows, `gold_bq5_rolling_effects`): stability of the snow/reservoir/premium relationship 2015–2026. RQ1 period
     robustness exists; rolling-window or per-winter estimates would answer it directly.
   - ~~**RQ1**~~ done 2026-12-03 (`analysis/rq1_validation.py`): out-of-sample error and adjusted incremental R²; check that the reported incremental R² is the
     **adjusted** R² the midterm promised (95 % CIs exist in `gold_rq1_effects`).
   - ~~**RQ3**~~ written 2026-12-03 (report §6.2): design comparison "one weekly fact table vs. grain-specific facts" not written up; list
     queries needing special handling (the 8 Gold checks are the consistency tests).
   - ~~**RQ4:**~~ done: 200 flags reviewed (`docs/qc_review/qc_review_sample.csv`), precision 78 % for the whole lake (range 100 %, persistence 60 %, step 44 %) in `docs/qc_review/qc_review_results.md`; rerun `python scripts/qc_review_sample.py score` (needs `aws sso login` for the weighting). Team rule: unchanged positive snow depth for 3+ weeks = error.
   - ~~**RQ5 (60 → 15 min)**~~ measured 2026-12-03 (`analysis/rq5_resolution_switch.py`, `analysis/rq5_results.md`): handled in code, but not measured: aggregate drift around the switches
     (DE_LU/FR 2025-10-01, CH delivery day 2026-11-04), failed runs, list of code changes.
   - ~~**Dashboard tool:**~~ report §7 explains the switch from Tableau to Power BI: the team had more expertise with Power BI.
   - ~~**RQ1 results stored twice**~~ resolved 2026-12-12: the `results/rq1_*` tables (PR #7) and their
     S3 prefix were dropped, and the RQ1 scripts no longer publish; `gold_rq1_effects` is the only RQ1 table.
   - **Glue catalog:** owner/layer/source/refresh table properties added in code 2026-12-03 (`silver_common.table_parameters`, `ALTER TABLE … SET TBLPROPERTIES` in `silver_to_gold.sql`); **live only after deploying the Silver and Gold Lambdas**.
   - **Evaluator access:** guideline wants URL/user/password; we only have SSO and no IAM users.
     Ask the lecturers how they want access (Identity Center group or read-only role).
   - **Sandbox lease:** confirm the account survives until grading.

## 9. Working agreements with the user (Florian)
- Prefers you act autonomously and report concisely; verify with real runs and Athena queries before claiming done.
- Deploy through `scripts/deploy_lambdas.py`, never console-only changes.
- Bronze stays append-only; Silver/Gold are rebuildable.
- Ask before anything that costs real money or deletes data.
