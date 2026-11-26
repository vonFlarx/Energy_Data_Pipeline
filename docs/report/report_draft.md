# Snow, Water and the Swiss Winter Premium — Final Report (DRAFT)

> **Working draft.** Structure follows Table 4 "Expected Elements in the Final Report" of the
> project guidelines. The final version must be transferred into the **official report template**.
> Limit: **20 pages** excluding indexes and references.
>
> Legend: `TODO` = still to write · `FIG` = figure/diagram to create · `SCREENSHOT` = AWS console
> screenshot to take · `CHECK` = fact to verify before submission.
> Pre-filled text is taken from the repo (README, HANDOVER, Project_template, code) and is meant
> as raw material, not final prose.

**Team:** Max, Stefan, Florian · **Course:** HSLU Data Lake & Data Warehouse · **Date:** TODO

### Page budget (≈ 20 pages)

| § | Chapter | Pages |
|---|---|---:|
| 0 | Verifiable system (access, repo) | 0.5 |
| 1 | Project idea and use case | 2 |
| 2 | Data Lake (data + architecture) | 3 |
| 3 | Data Ingestion | 3 |
| 4 | Data Storage | 1.5 |
| 5 | Data Transformation | 3 |
| 6 | Data Warehouse | 3 |
| 7 | Data Visualization | 3 |
| 8 | Conclusions + GenAI declaration | 1 |

---

## 0. Verifiable Online System & Code

*Guideline: specify URL, user, password and other parameters so the implementation can be checked;
all results backed by executable code on GitHub; screenshots wherever possible.*

| Item | Value |
|---|---|
| GitHub repository | TODO (URL of `vonFlarx/Energy_Data_Pipeline`, check visibility / invite evaluators) |
| AWS access portal | `https://hslu.awsapps.com/start` (IAM Identity Center) |
| AWS account | `DLDW_202616` (`353400075932`), region `us-east-1` |
| S3 bucket | `swissenergy-dl-353400075932` (`raw/`, `clean/`, `gold/` incl. `gold/results/`, `results/`, `athena-results/`) |
| Glue / Athena database | `swissenergy`, catalog `AwsDataCatalog`, workgroup `primary`, results location `s3://swissenergy-dl-353400075932/athena-results/` |
| Dashboard | Power BI Desktop on Athena (ODBC, Import mode), setup in `docs/dashboard_connection.md`; `TODO` link / `.pbix` in repo once built. Offline fallback: `python scripts/export_gold.py` → CSV |
| User / password for evaluators | **TODO — open issue:** we log in via SSO, there are no IAM users and project rules forbid long-lived keys. Clarify with the lecturers how evaluators get access (e.g. add them to the Identity Center group, or a read-only role). |

Quick check for evaluators: `SELECT * FROM swissenergy.v_pipeline_status` lists every Silver/Gold
table with row count, first/last date and QC-flagged rows.
`TODO` One example query per layer (Bronze object listing, Silver, Gold, results).

`CHECK` The sandbox account has a lease and may be wiped at lease end: confirm it stays alive until grading.

---

## 1. Project Idea and Use Case

### 1.1 Topic introduction
`TODO` Switzerland's electricity system: ~60 % hydropower, storage reservoirs in the Alps
(Valais, Graubünden, Ticino), winter import dependence, coupling to DE/FR/IT price zones.
Swiss day-ahead prices typically carry a premium over the neighbours in winter.

### 1.2 Motivation
`TODO` Why this topic (energy crisis 2021–2023, winter supply security debate, availability of
high-quality open federal data: MeteoSwiss, SLF, SFOE). Personal motivation of the team.
Facts from the midterm ("Swiss winter power is stored summer water"):
- More than 50 % of Swiss electricity is hydropower, the largest single source [6].
- 8.7 TWh net imported in winter 2025/26 (Oct–Mar physical flows), importing in 83 % of hours [9];
  reservoirs are drawn down until spring [5].
- 2026: lowest reservoirs since 2000, 71.7 % full on 19 Oct, 12 pp below average, Ticino −27 pp [8].
- What is known: Swiss prices follow neighbouring markets, gas and load [1], [2]. What is open: how
  much domestic snow and water add, and how far in advance it is visible.
- State of the art (midterm slide 9): no open tool joins prices, snow/rain, reservoirs, a lead
  signal and QC checks; Huisman et al. [4] link reservoirs and prices for Nord Pool only.

### 1.3 Problem definition & goals
Problem: it is unclear how much of the Swiss winter price premium comes from **hydrology**
(snow, precipitation, reservoir levels) versus **fuel prices** (gas).

Goals:
1. Build an automated, reproducible AWS data lake (Bronze → Silver → Gold) that ingests five
   public sources daily/weekly/monthly.
2. Provide a weekly analytical model (star schema) for statistics and BI.
3. Quantify the hydrology and gas effects on the winter premium (RQ1) and test whether early-winter
   weather anomalies forecast reservoir levels (RQ2).

Key definition (midterm): **Swiss premium = CH day-ahead − avg(FR, DE, IT-North)**, weekly. It
removes the common European price level and keeps what is specific to Switzerland
(Gold column `premium_vs_neighbours_eur_mwh`).

### 1.4 Research questions (answered by the data lake)
Two analytical and three technical questions, as presented at the midterm (29 Oct 2026). The
"Status" column is for us and comes out of the final report.

| # | Question | Method (midterm) | Key results (midterm) | Status in repo (2026-11-26) |
|---|---|---|---|---|
| RQ1 · analytical | To what extent do abundant hydrological resources reduce the Swiss winter premium, controlling for gas, load, and season? | Weekly OLS 2015–26, robust errors, 2022 dummy | Incremental adj. R², 95 % intervals, out-of-sample error | Done (§7.4). Incremental R², 95 % CI in `gold_rq1_effects`. `TODO` out-of-sample error not computed yet; check incremental R² is *adjusted* R² |
| RQ2 · analytical | How accurately can early weather anomalies forecast mid-to-long-term reservoir deviations? | Lagged regression, train 2015–23, test 2024–26 | MAE per horizon; skill vs. seasonal baseline | Done (§7.4): MAE for h = 4/13/26 weeks, skill vs. climatology and reservoir-only |
| RQ3 · technical | Which warehouse architecture best handles hourly, daily, and weekly data streams without introducing aggregation errors? | One weekly fact table vs. grain-specific facts | Consistency tests passed; queries needing special handling | Built: Silver keeps native grain, Gold has one weekly dimension and two weekly facts (market, hydro × region); 8 consistency checks per build. `TODO` write up the comparison with the alternative design and list queries needing special handling |
| RQ4 · technical | How reliably do automated plausibility checks flag errors in uncorrected station data? | Range, step and persistence checks | Share flagged; precision on 200 manual reviews | Share flagged available (§5.3, `v_pipeline_status`). `TODO` 200 manual reviews for precision not done |
| RQ5 · technical | What pipeline adaptations are required to seamlessly transition from 60-minute to 15-minute data ingestion without aggregate drift? | Live Swiss switch (3 Nov 2026 auction, delivery day 4 Nov); replay neighbours' Oct 2025 switch | Aggregate drift, failed runs, code changes needed | Handled in code (`resolution`, `duration_minutes`, duration-weighted means, finest resolution wins). `TODO` measure drift around the switch dates, count failed runs, list code changes |

### 1.5 Business questions (answered by the data warehouse)
Stakeholders (personas from the midterm), each served by one layer:

| Persona | Role | Need | Decides | Uses | Layer |
|---|---|---|---|---|---|
| Claudia, 41 | Procurement manager, manufacturer | "I fix next winter's price in spring. Right now, I'm guessing." | Fix the winter price early, or wait | Hydro outlook dashboard | Gold |
| Reto, 36 | Cantonal water manager | "Before every briefing I stitch SFOE, MeteoSwiss and SLF together." | How strongly, and when, to flag electricity supply risk | Regional reservoir and snow monitor | Gold |
| Dr. Lena, 34 | Postdoc, hydrology and energy | "My models project 2050. Checking them against today takes weeks of cleaning." | Which observed data to trust for calibration | Silver tables via Athena, with QC flags | Silver |

| # | Persona | Question | Answer form | Data / status (2026-11-26) |
|---|---|---|---|---|
| BQ1 | Claudia | Which winters had the highest premium, and did snow and reservoir deficits match? | Premium vs. anomalies | `v_weekly_wide` (premium, `*_anom_*` per region); chart `rq1_fill_vs_premium.png`. `TODO` dashboard page |
| BQ2 | Claudia | Which past years looked most like this year, and what premium followed? | Ranked comparable years | `TODO` not built: needs a similarity ranking of hydro years (e.g. distance on snow/fill anomalies per `hydro_year`) |
| BQ3 | Reto | How does each region's reservoir level compare with its 10-year range? | This week vs. 10-year band | `gold_hydro_weekly` (`fill_end_pct` per region). `TODO` band over the last 10 years (Gold anomaly uses 2000–2020) |
| BQ4 | Reto | How fast do precipitation anomalies reach regional reservoirs? | Lag profile per region | `TODO` not built: lagged correlation of `precip_anom` vs. `stored_change_gwh` / fill anomaly per region; RQ2 coefficients give a first hint (precipitation significant only at 26 weeks) |
| BQ5 | Lena | How consistent is the relationship between snow, reservoir levels, and the price premium from 2015 to 2026? | Versioned Silver dataset, stability check | Silver tables via Athena with QC flags; RQ1 robustness by period (2020+, excl. 2022, excl. 2021–23) as stability check. `TODO` rolling-window or per-winter estimates |

Layer served: Gold → BQ1–4 via dashboards; Silver → BQ5 via direct Athena queries.
`CHECK` The midterm named Tableau as the dashboard tool; the repo now uses Power BI
(`docs/dashboard_connection.md`). Mention the switch and the reason in §7.

Additional dashboard candidates from the current build (optional, not from the midterm):
model effects (`gold_rq1_effects`), forecast vs. actual (`gold_rq2_predictions`), data lake
status (`v_pipeline_status`).

---

## 2. Data Lake

### 2.1 Data

#### Why the sources support the use case
| Source | Role in the use case |
|---|---|
| ENTSO-E Transparency Platform | Dependent variable: day-ahead prices CH, DE_LU (DE_AT_LU before 2018-10), FR, IT_NORD; CH load and generation per type as controls |
| MeteoSwiss Open Data | Temperature and precipitation (~300 stations) → demand and inflow |
| SLF (IMIS + study plots) | Snow depth / new snow at ~300 alpine stations → stored water released in spring |
| SFOE / BFE (ogd17) | Weekly reservoir storage per region → core hydrological state |
| World Bank Pink Sheet | Monthly gas (TTF, Henry Hub) and coal prices → fuel-price control |

#### Description of the data sources
`TODO` One paragraph per source: provider, licence/attribution ("Source: MeteoSwiss";
SLF IMIS DOI 10.16904/envidat.406), coverage, resolution, history (ENTSO-E 2015 →, MeteoSwiss
and SLF full record, SFOE 2000 →, World Bank 1960 →), volumes (Silver row counts, see §4).

#### Limitations
- ENTSO-E: slow API (20–30 s/request, HTTP 599 gateway timeouts); whole CET delivery days
  returned (overlaps); compressed curves (A03); DE_LU has two price series, sequence 2 unidentified
  → only sequence 1 used; switch to 15-min resolution (DE_LU/FR 2025-10-01, CH 2026-11-04).
- MeteoSwiss: "recent" files only start Jan 1 of the current year → yearly historical refetch;
  station network changes over time → anomalies per station instead of regional means.
- SLF: sensor noise (negative snow depth −1..−3 cm), gross errors down to −97 cm.
- SFOE: only 4 regions, canton-based mapping of stations is an approximation of catchments;
  weekly publication lag; file moved host in autumn 2026 (detected by staleness warning).
- World Bank: monthly only (coarser than weekly grain), nominal USD; URL changes every release.
- `TODO` Missing variables: cross-border flows, French nuclear availability, futures prices.

#### Data catalog
`TODO` AWS Glue Data Catalog, database `swissenergy`. Describe table descriptions, **tags and
owners** (`CHECK` are table parameters/tags actually set? If not, add them before submission).
`SCREENSHOT` Glue catalog table list and one table detail page.

#### Schema / versioning strategy, schema evolution policy, lineage
- Bronze is append-only, byte-for-byte; every key carries `ingest_date` and ingestion timestamp
  → full history of every delivery (implicit versioning).
- Silver: fixed schema per table defined in code (`transformations/silver_<source>.py`); latest
  `ingested_at` wins per natural key; `source_key` column points back to the Bronze object (lineage).
- Gold: rebuilt from Silver by CTAS on every run (`transformations/silver_to_gold.sql`).
- Schema evolution policy: `TODO` (new columns added in parser + Glue table update; Silver can be
  rebuilt from Bronze with `{"mode":"rebuild"}`; example: 15-min resolution switch handled via
  `resolution` / `duration_minutes`).
- Lineage: `TODO` describe Bronze key → `source_key` → Gold; Git history for code versions.

### 2.2 Architecture
`FIG` Overall architecture diagram: exists as `docs/architecture/architecture.png` (source
`architecture.svg`).

- **Cloud infrastructure:** AWS, HSLU Innovation Sandbox account, `us-east-1`; IAM roles
  `swissenergy-lambda-role` (least privilege) and `swissenergy-transform-role`; deployed as code
  via `scripts/deploy_lambdas.py`. Running cost ≈ 1 USD/month.
- **Storage layers & zones:** S3 medallion layout `raw/` (Bronze), `clean/` (Silver), `gold/`
  (Gold), `gold/results/` and `results/` (model outputs), `athena-results/`.
- **File formats:** native in Bronze (XML, CSV, JSON, XLSX); Parquet in Silver and Gold.
- **Catalog service:** AWS Glue Data Catalog.
- **Core compute engines:** AWS Lambda (Python 3.12, AWS SDK for pandas layer) for ingestion and
  Silver; Amazon Athena (Trino SQL, CTAS) for Gold and views; local Python (pandas, statsmodels)
  for modelling.
- **Streaming vs batch:** batch only (daily / weekly / monthly schedules); justification: sources
  publish at most daily, prices once per day (day-ahead auction).
- **Interoperability data lake ↔ data warehouse:** Gold tables and views are queried directly by
  Athena (lakehouse approach, no separate DWH engine); Power BI connects via the Athena ODBC
  driver with the SSO session (Grafana with the Athena plugin as alternative); model results are
  written back to the lake as Athena tables (`scripts/publish_results.py`).

---

## 3. Data Ingestion

### 3.1 Data source documentation
| Source | Type | Endpoint | Auth | Rate limit / pagination | Format |
|---|---|---|---|---|---|
| ENTSO-E | dynamic | `https://web-api.tp.entsoe.eu/api` | security token (env var, injected at deploy) | 400 req/min (we pause 1 s); max 1-year window per request → yearly windows in backfill | XML |
| MeteoSwiss | dynamic | `https://data.geo.admin.ch/ch.meteoschweiz.ogd-smn[-precip]/…` (STAC) | none | file per station, 8 parallel workers | CSV `;` |
| SLF | dynamic | `https://measurement-api.slf.ch/public/api/imis/daily-snow?period_in_days=7`; history from `measurement-data.slf.ch` | none | 7-day rolling window | JSON / CSV |
| SFOE / BFE | dynamic (weekly, full snapshot) | `https://www.bfe-ogd.ch/ogd17/ogd17_fuellungsgrad_speicherseen.csv` | none | single file | CSV |
| World Bank | dynamic (monthly, full snapshot) | link discovered on `worldbank.org/en/research/commodity-markets` | none | single file | XLSX |

`CHECK` Static sources: station metadata (MeteoSwiss, SLF) are quasi-static. Decide how to classify.
`TODO` Justification per source (short, refer to §2.1).

### 3.2 Pipeline design
- Architecture: scheduled batch, one Lambda per source (`swissenergy-<source>-ingest`), triggered
  by EventBridge rules; one-off historical backfill via `scripts/backfill_2015_2026.py`.
- Schedules (UTC): SLF 07:00 daily, MeteoSwiss 08:00 daily (+ Jan 15 historical refetch),
  ENTSO-E 15:00 daily, SFOE Thu 06:00, World Bank 5th 06:00; Silver 15:30 daily → triggers Gold.
- Tools: AWS Lambda, Amazon EventBridge, Amazon S3, CloudWatch Logs; shared helper
  `lambdas/common/ingest_utils.py`.

`FIG` Ingestion workflow diagram (daily timeline 07:00 → 15:30 → Gold).
`SCREENSHOT` EventBridge rules, Lambda function list, S3 `raw/` prefix structure.

### 3.3 Data capture & handling
- **Schema evolution:** raw payloads stored unchanged, so a change in the source never loses data;
  parsers adapt in Silver and Silver is rebuilt from Bronze. Example: ENTSO-E 15-min switch;
  SFOE host move. `TODO` expand.
- **Retries, error handling, logging:** HTTP retries with backoff on 429/5xx/599; each item in its
  own `try/except`; `finish()` raises at the end if any item failed → Lambda error metric in
  CloudWatch + EventBridge async retry (safe because Bronze is append-only); token masked in logs;
  staleness warning for SFOE (> 21 days). `SCREENSHOT` CloudWatch log excerpt.
- **Duplicates & late-arriving data:** overlapping windows on purpose (SLF 7 days, ENTSO-E
  yesterday → day after tomorrow); Silver deduplicates on the natural key, latest ingestion wins,
  so late corrections overwrite earlier values.

---

## 4. Data Storage

### 4.1 Storage layers & services
Amazon S3 (single bucket, medallion prefixes) + Glue Data Catalog + Athena. No relational DB / vector
DB, by design (cost, data volume < `TODO` GB). `TODO` justify vs. RDS/Redshift.

| Table | Layer | Grain | Rows (2026-11-26) | Range | QC-flagged rows |
|---|---|---|---:|---|---:|
| `entsoe_prices` | Silver | interval × zone × sequence | 815,266 | 2014-12-31 → 2026-11-26 | 65 |
| `entsoe_load` | Silver | interval (CH) | 104,318 | 2015-01-01 → 2026-11-25 | 51 |
| `entsoe_generation` | Silver | interval × type × direction | 612,045 | 2015-01-01 → 2026-11-25 | 6,879 |
| `meteoswiss_daily` | Silver | station × day | 3,530,662 | 1991-01-01 → 2026-11-24 | 108,920 |
| `meteoswiss_stations` | Silver | station | 300 | | |
| `slf_snow_daily` | Silver | station × day | 2,239,492 | 1991-01-01 → 2026-11-25 | 33,063 |
| `slf_stations` | Silver | station | 307 | | |
| `sfoe_reservoirs` | Silver | week × region | 7,020 | 2000-01-03 → 2026-11-23 | 6 |
| `worldbank_commodities` | Silver | month × commodity | 50,977 | 1960-01 → 2026-10 | 459 |
| `gold_market_weekly` | Gold | week | 622 | 2014-12-29 → 2026-11-23 | |
| `gold_hydro_weekly` | Gold | week × region | 9,370 | 1990-12-31 → 2026-11-23 | |

Source: `SELECT * FROM swissenergy.v_pipeline_status`. `CHECK` Rerun right before submission.

Model result tables (written by Python, not by the Gold Lambda): `gold_rq1_effects`,
`gold_rq2_predictions`, `gold_rq2_scores` (`gold/results/`, `scripts/publish_results.py`) and
`rq1_coefficients`, `rq1_effects`, `rq1_model_fit`, `rq1_weekly_fit`, `rq1_robustness`
(`results/`, written by the RQ1 scripts). `CHECK` The two RQ1 sets overlap (PR #7 vs PR #8):
decide which one the report and dashboard use, possibly drop the other.

### 4.2 Data formats & optimization
- Bronze: native format for auditability and reprocessing.
- Silver / Gold: Parquet (columnar, compressed, typed, cheap Athena scans); partitioned by `year`
  for time series. `TODO` numbers: storage size per layer, bytes scanned per typical query.

### 4.3 Database design
`FIG` ER diagram of the Gold star schema (see §6.2) and Silver tables with keys.
Natural keys: see `HANDOVER.md` §4 (e.g. `entsoe_prices`: timestamp_utc, zone, sequence, resolution).

---

## 5. Data Transformation

### 5.1 Transformation logic
Step by step:
1. **Bronze → Silver** (`transformations/bronze_to_silver.py`, one module per source): parse XML /
   CSV / JSON / XLSX, convert to UTC, add `resolution` and `duration_minutes`, forward-fill
   compressed ENTSO-E curves, map stations to SFOE regions via canton, merge per year partition,
   deduplicate, apply QC flags, write Parquet + Glue table.
2. **Silver → Gold** (`transformations/silver_to_gold.sql`, Athena CTAS): aggregate to ISO weeks
   (UTC, Monday) with duration-weighted means; compute premium vs DE / FR / IT_NORD / mean of
   neighbours; station anomalies vs. 1991–2020 normal, averaged per region; reservoir fill anomaly
   vs. 2000–2020; join monthly gas price to weeks.
3. **Views** (`transformations/athena_schema_setup.sql`): `v_weekly_wide`, `v_hydro_regional_wide`,
   `v_rq2_reservoir`, `v_pipeline_status`.
4. **Analysis** (`analysis/`): RQ1 OLS and RQ2 forecast (rolling features built in Python from
   `v_rq2_reservoir`) → results written back to S3 as Athena tables (`scripts/publish_results.py`).

`FIG` Transformation flow diagram.

### 5.2 Data cleaning & preparation
- Missing values / outliers: rows never dropped in Silver; flagged `qc_flag_missing|range|step|
  persistence|any` + `qc_detail` (`transformations/qc_engine.py`).
- Gold rules: value used unless its own column is flagged; prices/load/generation drop only
  range-flagged values; snow depth −3..0 cm counted as 0; station-week needs ≥ 5 valid days;
  anomalies require ≥ 10 reference years.
- Duplicates: natural-key dedup, latest ingestion wins.
- Standardization: UTC timestamps, EUR/MWh, MW / MWh, °C, mm, cm, GWh; where PT60M and PT15M
  overlap the finest resolution wins; DE_AT_LU + DE_LU combined as `DE`.
- `TODO` Assumptions (canton ≈ catchment, reservoir row dating, monthly gas applied to all weeks).

### 5.3 Data quality & validation
- `TODO` Accuracy / consistency / completeness / timeliness analysis with numbers. Starting points
  from `v_pipeline_status` (2026-11-26): MeteoSwiss 108,920 of 3.53 M rows flagged (3.1 %),
  SLF 33,063 of 2.24 M (1.5 %), ENTSO-E generation 6,879 of 612 k (1.1 %, mostly persistence on
  gas generation), prices 65 of 815 k; duplicates on natural keys = 0.
- Gold build runs 8 verification checks and raises if one fails (`transformations/silver_to_gold.py`).
- Monitoring of drift / anomalies: SFOE staleness warning, CloudWatch errors. `TODO` anything else?
  `SCREENSHOT` QC query result in Athena.

### 5.4 Scalability & reusability
- One module per source with a common interface `run(rebuild, ingest_dates, event)`; shared I/O in
  `silver_common.py`; QC rules declarative (`QCRule`).
- Incremental vs full rebuild by event parameter; MeteoSwiss rebuild batched to stay under 3008 MB.
- Idempotent deployment script. `TODO` limits (Lambda 15 min / 3 GB → Glue/Spark if volumes grow).

---

## 6. Data Warehouse

### 6.1 Business goals and objectives
- Goals: `TODO` (reporting on price premium and hydro situation; analytics for RQ1/RQ2).
- Stakeholders: the three personas of §1.5 (procurement manager Claudia, cantonal water manager
  Reto, researcher Lena); BQ1–4 drive the Gold model, BQ5 the Silver layer.
- KPIs / metrics: weekly premium vs neighbours (EUR/MWh), reservoir fill and fill anomaly (pp),
  snow depth anomaly (cm), precipitation anomaly (mm), gas price (USD/mmbtu), load, generation mix.
- Granularity: **weekly** (ISO week, UTC). Reason: reservoir data is weekly; daily prices averaged.

### 6.2 Data modeling approach
Star schema in Gold:
- Dimension `gold_dim_week` (key `week_start`; iso_year, iso_week, month_start, is_winter,
  hydro_year, is_complete) — hierarchy week → month → (hydro) year, winter/summer.
- Fact `gold_market_weekly` (week): prices, premiums, load, generation per type, gas.
- Fact `gold_hydro_weekly` (week × region): temperature, precipitation, snow, reservoirs, anomalies.
- `TODO` Region as dimension? (currently a column; consider `dim_region`). Surrogate keys: `TODO`
  (natural `week_start` used as key — justify or add surrogate).

`FIG` Star schema diagram.

### 6.3 Architecture
`TODO` Gold on S3 + Glue + Athena as the warehouse layer; views as semantic layer; Power BI
(Import mode, ODBC, refresh on demand) as front end; model results as extra tables
(`gold_rq*`). Relationships: `week_start` links `v_weekly_wide`, `gold_hydro_weekly`,
`gold_dim_week`; `gold_rq2_predictions.target_week` → `gold_dim_week.week_start`.

### 6.4 Data preparation (ETL / ELT)
- Why the sources support the DWH: `TODO`.
- Extraction: from Silver Parquet via Athena (ELT inside the lake).
- Transformation rules: see §5.2.
- Loading strategy: **full rebuild** of Gold (~40 s) after every Silver run that wrote rows;
  Silver itself is incremental. `TODO` justify full vs incremental load.

---

## 7. Data Visualization

### 7.1 Visualization purpose
- Problem solved: the link between pricing and hydrology is not reported in openly accessible tools;
  the data is public but split over four institutions with four different time steps.
- Target audience: Claudia (hydro outlook dashboard) and Reto (regional reservoir and snow
  monitor); Lena works on Silver directly.
- Decisions supported: fix the winter price early or wait (Claudia); how strongly and when to flag
  supply risk (Reto). `TODO` map each dashboard page to BQ1–BQ4.

### 7.2 Theoretical model
`TODO` Framework (e.g. Few / Tufte data-ink principles, Shneiderman "overview first, zoom and filter,
details on demand", Munzner what–why–how). Describe how it guides the dashboard design.

### 7.3 Data warehouse visualizations
`TODO` Power BI dashboard on Athena answering the BI questions (pages: premium, hydrology per
region, RQ1, RQ2, data lake status). `SCREENSHOT` each dashboard page.

### 7.4 Answers to the business / research questions
**RQ1 (from `analysis/rq1_results.md`):** national OLS model, weeks 2015-01-05 .. 2026-11-16,
n = 620, R² = 0.43, Newey-West SE (4 lags). Winter effects per 1 SD on the premium vs neighbours:

| Driver | per 1 SD (EUR/MWh) | p |
|---|---:|---:|
| Snow depth anomaly | −2.10 | 0.0002 |
| Precipitation anomaly | +1.32 | 0.06 |
| Reservoir fill anomaly | −3.28 | < 0.001 |
| European gas price | +5.87 | < 0.001 |

Incremental R²: hydro 0.085, gas 0.059. Effects robust to 2020+, excl. 2022, excl. 2021–23,
NW 13 lags; snow effect weaker vs IT_NORD. Associations, not causal effects.
Charts: `analysis/charts/rq1_premium_timeseries.png`, `rq1_premium_by_month.png`,
`rq1_fill_vs_premium.png`, `rq1_effects.png`, `rq1_robustness.png`.

Reading: in winter, reservoirs fuller by 1 SD lower the premium by about 3.3 EUR/MWh and more snow
by about 2.1 EUR/MWh, while a gas price higher by 1 SD raises it by about 5.9 EUR/MWh. Hydrology
keeps its sign in every specification. Gas depends on the neighbour: it raises the premium over
DE (+11.0) and FR (+12.4) and lowers it over IT_NORD (−5.8), which itself prices off gas.
`TODO` Interpretation in prose.

**RQ2 (from `analysis/rq2_results.md`):** target = reservoir fill anomaly h weeks ahead (pp vs.
the 2000–2020 mean of the same ISO week), OLS separately per region and horizon (h = 4, 13, 26),
HAC SE with h lags. Features known at week t: current fill anomaly, snow depth anomaly (mean of
4 weeks), precipitation anomaly (sum of 13 weeks), temperature anomaly (mean of 4 weeks), snow ×
season (sin/cos of ISO week). Compared with climatology ("normal year"), persistence and a
reservoir-only model. Train on target weeks 2015–2023, test 2024-01-01 .. 2026-11-16 (151 weeks);
robustness: train 2000–2023.

Test-period MAE (pp of fill), national level (TotalCH):

| h (weeks) | Climatology | Persistence | Reservoir only | Reservoir + weather | Skill vs. reservoir | Skill vs. climatology |
|---:|---:|---:|---:|---:|---:|---:|
| 4 | 6.9 | 3.1 | 3.1 | 2.8 | +10 % | +59 % |
| 13 | 6.9 | 4.9 | 5.0 | 4.6 | +8 % | +33 % |
| 26 | 6.9 | 5.4 | 5.9 | 4.8 | +19 % | +31 % |

Regional (skill of reservoir + weather vs. reservoir only, h = 4 / 13 / 26):
Wallis 0 / +9 / +17 %, Graubünden +8 / −2 / +7 %, Tessin +11 / +5 / −7 %,
UebrigCH +4 / +6 / +24 %. Against climatology the weather model wins everywhere except Tessin at
26 weeks (−1 %).

Robustness (train 2000–2023): same picture, gains over reservoir-only slightly smaller
(TotalCH +9 / +4 / +13 %).

Coefficients (TotalCH): the current fill anomaly carries most of the signal (0.83 at 4 weeks,
0.49 at 26 weeks, p < 0.001); the snow anomaly is significant at 4 weeks (+0.10 pp per cm,
p = 0.002) with a strong seasonal interaction; accumulated precipitation is significant only at
26 weeks (−0.043, p < 0.001); temperature is not significant.

Reading: yes, but modestly. Three months ahead the national forecast misses by about 4.6 pp, a
third better than assuming a normal year; weather and snow add 8–19 % over the reservoir state
alone. Caveats: short test period (three melt seasons 2024–2026, overlapping forecasts not
independent); reservoir operation is also an economic decision (prices, exports, 2022 winter
reserve) that the model ignores; regions approximate catchments by canton.
Charts: `analysis/charts/rq2_forecast_vs_actual.png` (TotalCH, 13 weeks, test period),
`analysis/charts/rq2_error_by_horizon.png` (MAE by horizon, model and region).

`TODO` Interpretation in prose. BI question answers.

---

## 8. Conclusions

### 8.1 Discussion of the solution
`TODO` Advantages (serverless, ≈ 1 USD/month, reproducible from Bronze, everything as code),
disadvantages (Lambda memory/time limits, no streaming, sandbox lease, SSO-only access),
trade-offs (Athena CTAS vs Glue ETL, full Gold rebuild vs incremental, all stations vs selection).

### 8.2 Project outcomes
`TODO`

### 8.3 Future work
`TODO` Longer RQ2 test period / models with reservoir operation (prices, exports), identify DE_LU sequence 2, GitHub Actions deploy via OIDC, budget alerts,
add cross-border flows / nuclear availability, catchment-based region mapping, what we would do
differently.

### 8.4 GenAI declaration
`TODO` Tools used (e.g. Claude Code, GitHub Copilot, ChatGPT, Amazon Q), where (code generation,
debugging, documentation, report drafting — including this skeleton), and how output was reviewed.

---

## References
From the midterm (numbering follows the proposal; renumber for the report):

- [1] Keles et al., "Cross-border effects in interconnected electricity markets: Swiss prices,"
  *Energy Economics* 90, 2020
- [2] Hellwig, Schober, Woll, "Measuring market integration … Swiss electricity market,"
  *Energy Economics* 86, 2020
- [3] S&P Global, "Swiss long-term hydro deficit widens to 2024 record," Dec. 2024
- [4] Huisman, Michels, Westgaard, "Hydro reservoir levels and power price dynamics,"
  *J. Energy and Development* 40, 2015
- [5] ETH Zurich ESC, *Energy security in a net zero emissions future for Switzerland*, 2023
- [6] International Energy Agency, *Switzerland 2023*, 2023
- [8] SFOE, weekly reservoir fill levels (ogd17), opendata.swiss, 2000–Oct 2026
- [9] ENTSO-E Transparency Platform; cross-border physical flows CH [12.1.G], 2025–2026
- [10] MeteoSwiss, open data documentation
- [11] WSL Institute for Snow and Avalanche Research SLF, data service (IMIS DOI 10.16904/envidat.406)
- [16] World Bank, Commodity Price Data ("Pink Sheet")
- [17] SFOE, "Large-scale hydropower," bfe.admin.ch
- [18] EPEX SPOT, "15-minute MTU in SDAC was implemented," Oct. 2025
- [19] A. Millet, "Switzerland moves to 15 minutes: what to expect?," Oct. 2026

`CHECK` [7] and [12]–[15] are missing from the midterm list (they're in the proposal).
`TODO` AWS documentation, visualization framework.

## Appendix
`TODO` Table schemas, example queries, full robustness table.
