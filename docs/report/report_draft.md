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
| Dashboard | Power BI Desktop project `Swissenergy_Visualization.pbip` in the repository root (9 pages, Athena via ODBC, Import mode); open it in Power BI Desktop and refresh after `aws sso login`. Setup in `docs/dashboard_connection.md`. Offline fallback: `python scripts/export_gold.py` → CSV |
| User / password for evaluators | **TODO — open issue:** we log in via SSO, there are no IAM users and project rules forbid long-lived keys. Clarify with the lecturers how evaluators get access (e.g. add them to the Identity Center group, or a read-only role). |

Quick check for evaluators: `SELECT * FROM swissenergy.v_pipeline_status` lists every Silver/Gold
table with row count, first/last date and QC-flagged rows.
One example per layer (run times and bytes scanned on 2026-12-09, `docs/report/report_numbers.md`):

| Layer | Example | Scanned |
|---|---|---:|
| Bronze | `aws s3 ls s3://swissenergy-dl-353400075932/raw/sfoe/dataset=reservoir_levels/ --recursive` (raw files, no table) | – |
| Silver | `SELECT zone, avg(price_eur_mwh) FROM swissenergy.entsoe_prices WHERE year = '2025' AND NOT qc_flag_range GROUP BY zone` | 0.29 MB |
| Gold | `SELECT w.hydro_year, avg(m.premium_vs_neighbours_eur_mwh) FROM swissenergy.gold_market_weekly m JOIN swissenergy.gold_dim_week w USING (week_start) WHERE w.is_winter GROUP BY w.hydro_year` | 0.02 MB |
| Gold view | `SELECT week_start, premium_vs_neighbours_eur_mwh, fill_end_anom_pp_totalch, gas_eu_usd_mmbtu FROM swissenergy.v_weekly_wide WHERE week_start >= DATE '2025-10-01'` | 0.05 MB |
| Results | `SELECT * FROM swissenergy.gold_rq1_effects WHERE season = 'winter'` | < 0.01 MB |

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
| RQ1 · analytical | To what extent do abundant hydrological resources reduce the Swiss winter premium, controlling for gas, load, and season? | Weekly OLS 2015–26, robust errors, 2022 dummy | Incremental adj. R², 95 % intervals, out-of-sample error | Done (§7.4). 95 % CI in `gold_rq1_effects`; incremental adjusted R² and out-of-sample error in `analysis/rq1_validation.md` |
| RQ2 · analytical | How accurately can early weather anomalies forecast mid-to-long-term reservoir deviations? | Lagged regression, train 2015–23, test 2024–26 | MAE per horizon; skill vs. seasonal baseline | Done (§7.4): MAE for h = 4/13/26 weeks, skill vs. climatology and reservoir-only |
| RQ3 · technical | Which warehouse architecture best handles hourly, daily, and weekly data streams without introducing aggregation errors? | One weekly fact table vs. grain-specific facts | Consistency tests passed; queries needing special handling | Built: Silver keeps native grain, Gold has one weekly dimension and two weekly facts (market, hydro × region); 8 consistency checks per build. Design comparison and queries needing special handling: §6.2 |
| RQ4 · technical | How reliably do automated plausibility checks flag errors in uncorrected station data? | Range, step and persistence checks | Share flagged; precision on 200 manual reviews | Done: 200 flags reviewed. Precision 78 % for the whole lake (range 100 %, persistence 60 %, step 44 %), §5.3 and §7.4 |
| RQ5 · technical | What pipeline adaptations are required to seamlessly transition from 60-minute to 15-minute data ingestion without aggregate drift? | Live Swiss switch (3 Nov 2026 auction, delivery day 4 Nov); replay neighbours' Oct 2025 switch | Aggregate drift, failed runs, code changes needed | Handled in code (`resolution`, `duration_minutes`, duration-weighted means, finest resolution wins). Drift, failed runs and code changes measured: §7.4, `analysis/rq5_results.md` |

### 1.5 Business questions (answered by the data warehouse)
Stakeholders (personas from the midterm), each served by one layer:

| Persona | Role | Need | Decides | Uses | Layer |
|---|---|---|---|---|---|
| Claudia, 41 | Procurement manager, manufacturer | "I fix next winter's price in spring. Right now, I'm guessing." | Fix the winter price early, or wait | Hydro outlook dashboard | Gold |
| Reto, 36 | Cantonal water manager | "Before every briefing I stitch SFOE, MeteoSwiss and SLF together." | How strongly, and when, to flag electricity supply risk | Regional reservoir and snow monitor | Gold |
| Dr. Lena, 34 | Postdoc, hydrology and energy | "My models project 2050. Checking them against today takes weeks of cleaning." | Which observed data to trust for calibration | Silver tables via Athena, with QC flags | Silver |

| # | Persona | Question | Answer form | Data / status (2026-11-26) |
|---|---|---|---|---|
| BQ1 | Claudia | Which winters had the highest premium, and did snow and reservoir deficits match? | Premium vs. anomalies | `v_weekly_wide` (premium, `*_anom_*` per region); chart `rq1_fill_vs_premium.png`; dashboard page 1 (§7.4) |
| BQ2 | Claudia | Which past years looked most like this year, and what premium followed? | Ranked comparable years | Built: `analysis/business_questions.py` → `gold_bq2_analog_years`, chart `bq2_analog_years.png` (§7.4) |
| BQ3 | Reto | How does each region's reservoir level compare with its 10-year range? | This week vs. 10-year band | Built: `gold_bq3_reservoir_band` (min/mean/max of the previous 10 years per region and ISO week), chart `bq3_reservoir_band.png` (§7.4) |
| BQ4 | Reto | How fast do precipitation anomalies reach regional reservoirs? | Lag profile per region | Built: `gold_bq4_lag_profile` (correlation of the precipitation anomaly with the storage-change anomaly 0–16 weeks later), chart `bq4_precip_lag_profile.png` (§7.4) |
| BQ5 | Lena | How consistent is the relationship between snow, reservoir levels, and the price premium from 2015 to 2026? | Versioned Silver dataset, stability check | Silver tables via Athena with QC flags; RQ1 robustness by period (2020+, excl. 2022, excl. 2021–23) and rolling 3-year windows: `gold_bq5_rolling_effects`, chart `bq5_rolling_effects.png` (§7.4) |

Layer served: Gold → BQ1–4 via the dashboard; Silver → BQ5 via direct Athena queries (its
stability result is also a dashboard page). The dashboard additionally shows the RQ1 effects, the
RQ2 forecasts and the data lake status (§7.3).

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
- **ENTSO-E Transparency Platform** (European network of transmission system operators). Day-ahead
  prices for CH, DE_LU (DE_AT_LU before Oct 2018), FR and IT_NORD, Swiss total load and Swiss
  generation per production type. Hourly until the 15-minute switch (DE_LU/FR Oct 2025, CH Nov
  2026), XML via a REST API with a personal security token. History from 2015; about 0.8 M price,
  0.1 M load and 0.6 M generation rows in Silver.
- **MeteoSwiss Open Data** (Federal Office of Meteorology and Climatology). Daily values of all
  ~158 SwissMetNet stations and ~142 precipitation stations: temperature, precipitation, snow
  depth, radiation, sunshine, humidity. One CSV per station on data.geo.admin.ch (STAC), open
  licence with attribution "Source: MeteoSwiss". Full station record, used from 1991 (WMO normal
  1991–2020); 3.5 M rows in Silver.
- **SLF** (WSL Institute for Snow and Avalanche Research). Daily snow depth (HS) and new snow (HN)
  of ~200 automatic IMIS stations plus manual study plots, JSON API for the last 7 days and CSV
  files for the history (EnviDat, DOI 10.16904/envidat.406). Used from 1991; 2.2 M rows.
- **SFOE / BFE** (Swiss Federal Office of Energy, open data set ogd17). Weekly stored energy and
  capacity of Swiss storage reservoirs for Valais, Graubünden, Ticino and the rest of
  Switzerland, one CSV with the full history since 2000 (7,020 rows).
- **World Bank Pink Sheet** (Commodity Markets). Monthly nominal USD prices of 71 commodities
  since 1960, among them European gas (TTF), US gas and coal; one XLSX per release (51 k rows).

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
- Missing variables: cross-border physical flows and net transfer capacities, French nuclear
  availability, forward/futures prices, and reservoir operation decisions (pumping, exports, the
  2022/23 winter reserve). They explain part of the premium the model leaves unexplained (§8.3).

#### Data catalog
AWS Glue Data Catalog, database `swissenergy` (Silver, Gold, views and model results in one
database, distinguished by name prefix). Every table carries a description and table properties
`owner`, `layer` (silver / gold), `source`, `refresh` and, for Gold, `grain`. Silver sets them on
every write (`silver_common.table_parameters`); Gold sets them right after each CTAS
(`ALTER TABLE … SET TBLPROPERTIES` in `silver_to_gold.sql`), because Gold tables are recreated on
every build. Model result tables carry a table comment (`scripts/publish_results.py`).
`CHECK` The properties are live only after the next deploy of the Silver and Gold Lambdas.
`SCREENSHOT` Glue catalog table list and one table detail page with its properties.

#### Schema / versioning strategy, schema evolution policy, lineage
- Bronze is append-only, byte-for-byte; every key carries `ingest_date` and ingestion timestamp
  → full history of every delivery (implicit versioning).
- Silver: fixed schema per table defined in code (`transformations/silver_<source>.py`); latest
  `ingested_at` wins per natural key; `source_key` column points back to the Bronze object (lineage).
- Gold: rebuilt from Silver by CTAS on every run (`transformations/silver_to_gold.sql`).
- Schema evolution policy: Bronze never changes, so a source change cannot lose data. A new or
  changed field is added in the source parser; the Silver table schema is written by awswrangler
  together with the data and registered in Glue; when old partitions must follow, Silver is
  rebuilt from Bronze with `{"mode": "rebuild"}`. Gold is rebuilt from Silver every day and the
  views are recreated after each build, so new Gold columns appear without manual steps. Example:
  the 15-minute switch needed no schema change because every row already carries `resolution`
  and `duration_minutes`; the SFOE host move needed only a new URL.
- Lineage: every Silver row carries `source_key` (the Bronze S3 object it came from) and
  `ingested_at`; Gold is a deterministic function of Silver defined in one SQL file; model results
  are written by versioned scripts. Code versions are the Git history (one pull request per
  change), and deployments are made from `main` with `scripts/deploy_lambdas.py`.

### 2.2 Architecture
*Figure: overall architecture — `docs/architecture/architecture.png` (source `architecture.svg`).*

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
Why each source: ENTSO-E is the only open source of all four day-ahead prices and Swiss load and
generation; MeteoSwiss and SLF together cover weather in the valleys and snow at altitude, which
no single network does; SFOE is the only public reservoir series for Switzerland; the World Bank
Pink Sheet is the longest free gas price series (§2.1).

### 3.2 Pipeline design
- Architecture: scheduled batch, one Lambda per source (`swissenergy-<source>-ingest`), triggered
  by EventBridge rules; one-off historical backfill via `scripts/backfill_2015_2026.py`.
- Schedules (UTC): SLF 07:00 daily, MeteoSwiss 08:00 daily (+ Jan 15 historical refetch),
  ENTSO-E 15:00 daily, SFOE Thu 06:00, World Bank 5th 06:00; Silver 15:30 daily → triggers Gold.
- Tools: AWS Lambda, Amazon EventBridge, Amazon S3, CloudWatch Logs; shared helper
  `lambdas/common/ingest_utils.py`.

*Figure: ingestion workflow — `docs/architecture/ingestion_timeline.png`.*
`SCREENSHOT` EventBridge rules, Lambda function list, S3 `raw/` prefix structure.

### 3.3 Data capture & handling
- **Schema evolution:** raw payloads stored unchanged, so a change in the source never loses data;
  parsers adapt in Silver and Silver is rebuilt from Bronze. Examples: the ENTSO-E 15-minute
  switch (resolution read per period, no code change needed on the day), the World Bank's new URL
  per release (link discovery on every run) and the SFOE host move in autumn 2026 (caught by the
  > 21-day staleness warning, fixed with a new URL, Silver rebuilt from the new Bronze files).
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
DB, by design: the data is small (1.38 GB in total on 2026-12-09, 97 % of it raw Bronze files), written in
daily batches and read by a few analysts and a dashboard in Import mode. Athena on Parquet costs
cents per month and needs no running server; RDS or Redshift would cost tens of dollars per month
for an always-on instance, add a load step, and keep a second copy of the data without any
benefit at this volume and concurrency. A vector database has no use case here (no text or
embeddings).

| Table | Layer | Grain | Rows (2026-12-09) | Range | QC-flagged rows |
|---|---|---|---:|---|---:|
| `entsoe_prices` | Silver | interval × zone × sequence | 821,986 | 2014-12-31 → 2026-12-10 | 65 |
| `entsoe_load` | Silver | interval (CH) | 104,644 | 2015-01-01 → 2026-12-09 | 64 |
| `entsoe_generation` | Silver | interval × type × direction | 614,001 | 2015-01-01 → 2026-12-09 | 6,879 |
| `meteoswiss_daily` | Silver | station × day | 3,534,837 | 1991-01-01 → 2026-12-08 | 109,066 |
| `meteoswiss_stations` | Silver | station | 300 | | |
| `slf_snow_daily` | Silver | station × day | 2,242,270 | 1991-01-01 → 2026-12-09 | 33,063 |
| `slf_stations` | Silver | station | 307 | | |
| `sfoe_reservoirs` | Silver | week × region | 7,025 | 2000-01-03 → 2026-11-30 | 6 |
| `worldbank_commodities` | Silver | month × commodity | 51,048 | 1960-01 → 2026-11 | 461 |
| `gold_market_weekly` | Gold | week | 624 | 2014-12-29 → 2026-12-07 | |
| `gold_hydro_weekly` | Gold | week × region | 9,380 | 1990-12-31 → 2026-12-07 | |

Source: `SELECT * FROM swissenergy.v_pipeline_status` (2026-12-09; `python scripts/report_numbers.py`
regenerates all numbers in this chapter). `CHECK` Rerun right before submission.

Model result tables (written by Python, not by the Gold Lambda): `gold_rq1_effects`,
`gold_rq2_predictions`, `gold_rq2_scores` (`gold/results/`, `scripts/publish_results.py`) and
`rq1_coefficients`, `rq1_effects`, `rq1_model_fit`, `rq1_weekly_fit`, `rq1_robustness`
(`results/`, written by the RQ1 scripts). The report and the dashboard use `gold_rq1_effects`;
the `results/rq1_*` tables are the raw output of the RQ1 scripts (all coefficients, fit per
week) and serve as an audit trail.

### 4.2 Data formats & optimization
- Bronze: native format for auditability and reprocessing.
- Silver / Gold: Parquet (columnar, compressed, typed, cheap Athena scans); partitioned by `year`
  for time series.

| Layer | Prefix | Objects | Size |
|---|---|---:|---:|
| Bronze | `raw/` | 11,667 | 1,341 MB |
| Silver | `clean/` | 358 | 39 MB |
| Gold | `gold/` (incl. `gold/results/`) | 11 | 1.1 MB |
| Results (RQ1 CSV) | `results/` | 5 | 0.1 MB |
| Total | | 12,041 | 1,381 MB |

Parquet with compression shrinks the data about 34× from Bronze to Silver, and the weekly Gold
grain another 35×. Typical queries scan well under 1 MB (§0): the dashboard query on
`v_weekly_wide` scans 0.05 MB. Partition pruning pays off even at this size: the same 2025
price average scans 0.29 MB with the `year` partition filter and 1.88 MB (6.5×) when the year is
taken from the timestamp instead. At Athena's 5 USD per TB scanned, query cost is negligible.

### 4.3 Database design
*Figure: data model with Silver natural keys and the Gold star schema — `docs/architecture/star_schema.png`.*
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

*Figure: transformation flow — `docs/architecture/transformation_flow.png`.*

### 5.2 Data cleaning & preparation
- Missing values / outliers: rows never dropped in Silver; flagged `qc_flag_missing|range|step|
  persistence|any` + `qc_detail` (`transformations/qc_engine.py`).
- Gold rules: value used unless its own column is flagged; prices/load/generation drop only
  range-flagged values; snow depth −3..0 cm counted as 0; station-week needs ≥ 5 valid days;
  anomalies require ≥ 10 reference years.
- Duplicates: natural-key dedup, latest ingestion wins.
- Standardization: UTC timestamps, EUR/MWh, MW / MWh, °C, mm, cm, GWh; where PT60M and PT15M
  overlap the finest resolution wins; DE_AT_LU + DE_LU combined as `DE`.
- Assumptions: (1) a station's canton stands for the catchment its water flows to (Valais,
  Graubünden, Ticino, rest of CH); (2) the SFOE value dated Monday M is the stock at the end of
  the previous week (Sunday 24:00), so Gold week W uses the row dated W + 7 days; (3) the monthly
  gas price applies to every week whose Thursday falls in that month, and the latest month is
  carried forward until the next release; (4) a station-week is valid with at least 5 valid days,
  and a station's normal needs at least 10 reference years; (5) snow depth between −3 and 0 cm is
  sensor noise for "no snow".

### 5.3 Data quality & validation
Measured on 2026-12-09 (`scripts/report_numbers.py`, output in `docs/report/report_numbers.md`):

| Dimension | Measure | Result |
|---|---|---|
| Accuracy | Share of Silver rows flagged by the QC checks | MeteoSwiss 3.09 % (109,066 of 3.53 M), SLF 1.47 % (33,063 of 2.24 M), ENTSO-E generation 1.12 % (6,879, mostly persistence on gas generation), World Bank 0.90 %, SFOE 0.09 %, load 0.06 %, prices 0.01 % |
| Accuracy | Precision of the flags (RQ4) | 78 % of all flags are real errors (95 % CI 74–83 %); range 100 %, persistence 60 %, step 44 % (details below) |
| Consistency | Duplicate natural keys in 7 Silver and 2 Gold tables | 0 in every table |
| Consistency | Gold build checks (8, fail the build if violated) | all passed in all 31 Gold builds logged in CloudWatch (2026-11-11 → 2026-12-09), 0 failures |
| Completeness | Complete weeks since 2015 without 168 CH price hours | 0 of 623 (only the running week has fewer hours) |
| Completeness | Weeks since 2015 with a missing premium or gas price | 0 of 623 |
| Completeness | Region-weeks since 2015 with a missing reservoir fill | 2 historical (2019-06-10, Graubünden and Ticino: gap in the SFOE source) plus the newest week, which SFOE has not published yet |
| Completeness | Region-weeks since 2015 with a missing snow / precipitation / temperature anomaly | only the running week |
| Timeliness | Days between the newest data and the run date | ENTSO-E prices −1 (day-ahead), load and generation 0, SLF 0, MeteoSwiss 1, SFOE 9 (weekly release with about one week delay), World Bank 38 (monthly release around the 5th) |

Every source is as fresh as its publisher allows; the gaps that remain sit in the sources, not in
the pipeline.
- Gold build runs 8 verification checks and raises if one fails (`transformations/silver_to_gold.py`).
- Precision of the checks (RQ4): a stratified random sample of 200 flagged values (MeteoSwiss 80,
  SLF 60, ENTSO-E 60; split evenly over range / step / persistence) was reviewed by hand with the
  three values before and after as context (`docs/qc_review/qc_review_sample.csv`). Each flag was
  judged `error` (the value is wrong) or `valid` (false alarm); no row needed `unsure`. Precision =
  errors / (errors + valid). Because the sample has fixed sizes per table × check, the precision
  for the whole lake weights each stratum by its real number of flags in Silver
  (`python scripts/qc_review_sample.py score` → `docs/qc_review/qc_review_results.md`):

  | Check | Reviewed | Precision in the sample | Flags in Silver | Precision, whole lake (95 % CI) |
  |---|---:|---:|---:|---|
  | Range | 52 | 100 % | 16,264 | 100 % (92–100 %) |
  | Step | 56 | 45 % | 451 | 44 % (29–59 %) |
  | Persistence | 92 | 57 % | 18,703 | 60 % (55–66 %) |
  | All | 200 | 64 % | 35,418 | **78 % (74–83 %)** |

  Review rule agreed by the team: a snow depth that stays exactly the same (and not 0) for three
  weeks or more counts as a stuck sensor (`error`), because real snow settles or melts; 36 rows
  were judged this way.
- Monitoring of drift / anomalies: (1) the SFOE staleness warning (> 21 days without a new
  week), which caught the SFOE host move in autumn 2026; (2) CloudWatch Lambda error metrics,
  which turn any failed item into a visible error and an automatic retry; (3) the 8 Gold checks,
  which stop a build that would publish duplicates or incomplete weeks; (4) `v_pipeline_status`,
  which shows row counts, last dates and flag rates on the dashboard, so a source that stops
  updating or suddenly gets flagged more often is visible at a glance; (5) the RQ5 analysis,
  which compared Gold before and after the ENTSO-E 15-minute switch and found no break.
  `SCREENSHOT` QC query result in Athena.

### 5.4 Scalability & reusability
- One module per source with a common interface `run(rebuild, ingest_dates, event)`; shared I/O in
  `silver_common.py`; QC rules declarative (`QCRule`).
- Incremental vs full rebuild by event parameter; MeteoSwiss rebuild batched to stay under 3008 MB.
- Idempotent deployment script.
- Limits: a Lambda run may last at most 15 minutes and use at most 3,008 MB in this account; the
  MeteoSwiss rebuild already needs batching by station. With 10× the data (hourly weather, more
  zones) the Silver step would move to Glue (Spark) or ECS tasks, while Gold could stay in Athena,
  which scales on its own.

---

## 6. Data Warehouse

### 6.1 Business goals and objectives
- Goals: (1) weekly reporting on the Swiss premium and the hydrological situation for
  procurement and water management (BQ1–BQ4); (2) a single, quality-checked weekly table set for
  the statistical models (RQ1, RQ2); (3) make the stitching of four institutions' data, which
  Reto and Lena do by hand today, unnecessary.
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
- Region is a degenerate dimension (a column in `gold_hydro_weekly`): it has five values and no
  attributes beyond its name, so a separate `dim_region` table in the lake would add a join
  without information. Station-to-region mapping lives in the Silver station tables. Only the BI
  model has a small `dim_region` (a calculated Power BI table with display name and sort order),
  so that one region slicer filters hydrology, forecasts and forecast errors together.
- Keys: the natural key `week_start` (a date) is used instead of a surrogate key. It is stable,
  unique, human-readable and directly usable as a date axis in the dashboard; there are no
  slowly changing dimension attributes that a surrogate key would have to version.

**RQ3: one weekly fact table vs. grain-specific facts.** The sources arrive at four grains
(15/60-minute prices and load, daily weather and snow, weekly reservoirs, monthly gas). We
compared two designs:

| | A: one wide weekly fact table | B (built): native grain in Silver, weekly facts per subject in Gold |
|---|---|---|
| Structure | All variables in one table, one row per week (and region) | Silver keeps each source's grain; Gold has `gold_dim_week` plus `gold_market_weekly` (week) and `gold_hydro_weekly` (week × region) |
| Aggregation errors | High risk: mixed resolutions averaged per row, region columns repeated per market row | Each fact is aggregated once from its native grain with its own rule (duration-weighted means, station-week minimum days, end-of-week stocks) |
| Re-aggregation | Impossible to go back to a finer grain | Silver keeps the native grain, so any other grain (daily, monthly) can be built later |
| Query simplicity | Simplest for one model | Needs a join on `week_start`; the views `v_weekly_wide` and `v_rq2_reservoir` provide the wide shape for models and dashboard |

We chose B. Consistency is tested on every build by 8 checks (no duplicate week or week × region,
168 CH price hours in every complete week since 2015, view row counts equal Gold row counts).
Queries that need special handling: (1) hours that exist both as PT60M and PT15M (finest
resolution wins); (2) DE_AT_LU before and DE_LU after October 2018 (combined as `DE`); (3) the
monthly gas price joined to weeks via the week's Thursday; (4) reservoir rows dated one week
late (shift by 7 days); (5) ISO week 53 compared with week 52 in all climatologies; (6) regional
averages of absolute values, which change when stations open or close (use the per-station
anomalies instead).

*Figure: star schema — `docs/architecture/star_schema.png` (right half; same figure as §4.3).*

### 6.3 Architecture
The warehouse is a lakehouse: Gold Parquet tables on S3, registered in Glue and queried with
Athena, without a separate DWH engine. The views form the semantic layer (wide weekly table for
the models, regional hydrology side by side, pipeline status). Model and business-question
results are extra Gold tables (`gold_rq*`, `gold_bq*`) written by Python. Power BI Desktop is the
front end (Athena ODBC driver, Import mode, refresh on demand with the SSO session). The BI
model imports 11 lake tables and views plus `dim_region`, with six many-to-one relationships:
`v_weekly_wide`, `gold_hydro_weekly` and `gold_rq2_predictions` (via `target_week`) to
`gold_dim_week.week_start`, and `gold_hydro_weekly`, `gold_rq2_predictions` and
`gold_rq2_scores` to `dim_region.region`. The result tables of RQ1 and BQ2–BQ5 are already
aggregated for one page each and stand alone.

### 6.4 Data preparation (ETL / ELT)
- Why the sources support the DWH: all four subjects (prices, weather, snow, reservoirs) can be
  brought to a common weekly grain and a common region key, and every source is public, updated
  automatically and long enough (2015+ for prices, 1991+ for weather) for the comparisons the
  personas ask for.
- Extraction: from Silver Parquet via Athena (ELT inside the lake).
- Transformation rules: see §5.2.
- Loading strategy: **full rebuild** of Gold (~40 s) after every Silver run that wrote rows;
  Silver itself is incremental. A full rebuild is simpler and safer than an incremental load
  here: it takes about 40 s and a few cents, it always reflects late corrections in Silver (SLF
  7-day window, ENTSO-E overlaps), and the anomaly baselines depend on the whole history anyway.
  An incremental Gold load would pay off only if the build took minutes or cost noticeably.

---

## 7. Data Visualization

### 7.1 Visualization purpose
- Problem solved: the link between pricing and hydrology is not reported in openly accessible tools;
  the data is public but split over four institutions with four different time steps.
- Target audience: Claudia (hydro outlook dashboard) and Reto (regional reservoir and snow
  monitor); Lena works on Silver directly.
- Decisions supported: fix the winter price early or wait (Claudia); how strongly and when to flag
  supply risk (Reto).
- Tool: the midterm planned Tableau; we switched to Power BI Desktop because it is free on the
  Windows machines we work on, connects to Athena through Amazon's ODBC driver with our SSO
  session (no stored keys), and can be versioned in Git as a `.pbip` project (text files instead
  of one binary file). `CHECK` reason with the dashboard owner.
- Pages and questions: 1 *Winter premium* → BQ1; 2 *Hydrology by region* → Reto's monitor;
  3 *RQ1 drivers*; 4 *RQ2 forecast*; 5 *Data lake* → pipeline status and RQ4; 6 *BQ2 Similar
  winters*; 7 *BQ3 Reservoir band*; 8 *BQ4 Rain to reservoir*; 9 *BQ5 Stability*.

### 7.2 Theoretical model
We follow Shneiderman's information-seeking mantra, "overview first, zoom and filter, then
details on demand", and Munzner's what–why–how framework. Overview: one landing page with the
premium by year, month and neighbour, with headline cards for the winter and summer premium. Zoom
and filter: year, season, region, horizon and model-specification slicers on the pages where the
data has that dimension. Details on demand: tooltips with the exact weekly values and the tables
with confidence intervals and forecast errors. Munzner's "why" fixes the task per page (compare this year
with past years, detect deviations, look up a value); the "how" follows from it: time on the
x-axis, one y-axis per chart, a band for normal ranges, position and length before colour.
Tufte's data-ink principle and Few's dashboard guidelines keep gridlines faint and colour
reserved for meaning (blue for the observed or current value, grey for the normal range).

### 7.3 Data warehouse visualizations
The Power BI dashboard (`Swissenergy_Visualization.pbip`) has nine pages, each built for one
question; every page has a short header that states the question and how to read it.

| Page | Main visuals | Source tables | Question / persona |
|---|---|---|---|
| 1 Winter premium | cards winter vs. summer premium and gas; weekly prices by country; premium by year and neighbour; average premium by month; slicers year, season | `v_weekly_wide`, `gold_dim_week` | BQ1, Claudia |
| 2 Hydrology by region | cards fill, fill anomaly, snow anomaly; reservoir fill; snow and precipitation vs. normal; seasonal cycle of fill; slicers region, year | `gold_hydro_weekly`, `dim_region` | Reto's monitor |
| 3 RQ1 drivers | effect per 1 SD, winter vs. summer; table of all specifications with 95 % CI; slicer specification | `gold_rq1_effects` | RQ1, robustness |
| 4 RQ2 forecast | forecast vs. actual fill; MAE by horizon and model; error table; slicers region, horizon, training period | `gold_rq2_predictions`, `gold_rq2_scores` | RQ2, Claudia and Reto |
| 5 Data lake | cards rows, flagged rows, flagged share; share flagged per table; table status | `v_pipeline_status` | RQ4, evaluators |
| 6 BQ2 Similar winters | cards this week's anomalies and the top 3 analogs; distance vs. following premium; ranking of all winters | `gold_bq2_analog_years` | BQ2, Claudia |
| 7 BQ3 Reservoir band | cards latest week, fill, position vs. band; last 52 weeks inside the 10-year min/mean/max band; all regions vs. the 10-year mean; slicer region | `gold_bq3_reservoir_band` | BQ3, Reto |
| 8 BQ4 Rain to reservoir | lag profile 0–16 weeks per region, winter and summer | `gold_bq4_lag_profile` | BQ4, Reto |
| 9 BQ5 Stability | rolling 3-year effects of reservoir fill, snow and gas with 95 % band | `gold_bq5_rolling_effects` | BQ5, Lena |

All data is imported from Athena in one refresh (a few thousand rows, a few seconds); the
dashboard therefore shows the state of the last refresh, not live data. Since Gold is rebuilt
once a day, a daily refresh is enough.
`SCREENSHOT` each dashboard page (in the PDF: pages 1, 2, 6 and 7 large, the others as a grid).

### 7.4 Answers to the business / research questions
**RQ1 (published table `gold_rq1_effects`, 2026-12-09):** national OLS model, weeks
2015-01-05 .. 2026-11-23, n = 621, R² = 0.42, Newey-West SE (4 lags). Winter effects per 1 SD on
the premium vs neighbours:

| Driver | per 1 SD (EUR/MWh) | 95 % CI | p |
|---|---:|---|---:|
| Snow depth anomaly | −2.14 | −3.24 … −1.04 | < 0.001 |
| Precipitation anomaly | +1.32 | −0.07 … +2.70 | 0.06 |
| Reservoir fill anomaly | −3.22 | −4.46 … −1.99 | < 0.001 |
| European gas price | +5.67 | +3.17 … +8.18 | < 0.001 |

Effects robust to 2020+, excl. 2022, excl. 2021–23, NW 13 lags; snow effect weaker vs IT_NORD. Associations, not causal effects.
Charts: `analysis/charts/rq1_premium_timeseries.png`, `rq1_premium_by_month.png`,
`rq1_fill_vs_premium.png`, `rq1_effects.png`, `rq1_robustness.png`.
`CHECK` `analysis/rq1_results.md` and the charts are still from 2026-11-26 (rerun
`python analysis/rq1_robustness_and_charts.py` in the final week so they match this table).

Reading: in winter, reservoirs fuller by 1 SD lower the premium by about 3.2 EUR/MWh and more snow
by about 2.1 EUR/MWh, while a gas price higher by 1 SD raises it by about 5.7 EUR/MWh. Hydrology
keeps its sign in every specification. Gas depends on the neighbour: it raises the premium over
DE (+10.6) and FR (+12.1) and lowers it over IT_NORD (−5.7), which itself prices off gas.

*Interpretation (draft, review).* The winter premium is not one story. Per standard deviation,
gas moves the premium more than any single hydrological variable, but hydrology as a block
explains more of the week-to-week variation (incremental adjusted R² 0.080 vs. 0.056 for gas).
This matches the physical picture: in a dry winter Switzerland has less stored water to cover
its winter deficit, imports more, and its price is set more often by the marginal plant abroad
plus the scarcity value of the remaining water. The opposite signs of the gas effect against
DE/FR and against northern Italy show that "the premium" depends on the reference market: where
the neighbour runs on gas itself, a higher gas price raises the neighbour's price more than the
Swiss one. Precipitation has the "wrong" sign but is not significant; its effect is already
contained in the reservoir and snow variables. Two cautions limit the causal reading. First,
reverse causality: high prices lead operators to release more water, which lowers the fill and
produces the same negative correlation. Second, the effects are not constant over time (BQ5): the
fill effect became stronger after 2022. The model is still useful as a description and a
benchmark: out of sample it beats a seasonal average by about 9 %.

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

**RQ1 validation (from `analysis/rq1_validation.md`).** Incremental *adjusted* R² (national
model): hydrology 0.080, gas 0.056 (plain R² differences 0.085 and 0.057). In the regional model the
24 hydrology terms add 0.107 R² but only 0.085 adjusted R², so the extra regional detail adds
little beyond the national anomalies. Out of sample (trained on 2015–2023, tested on 152 weeks
2024-01 → 2026-11) the national model has a mean absolute error of 11.2 EUR/MWh, 9 % lower than
a seasonal benchmark (mean premium per calendar month, 12.3); RMSE 14.5 vs. 16.0. Leaving out one
year at a time, the model beats the seasonal benchmark in 11 of 12 years (not in 2017); the error
is largest in 2022 (14.1 EUR/MWh) and in 2024–2026 (10–11), when the premium became much more
volatile.

**RQ4 (numbers in §5.3).** About four out of five flags point at a real error (78 %), so the
checks are reliable enough to keep flagged values out of Gold automatically. The **range check**
was always right: values outside the physical limits, mostly negative snow depths and impossible
temperatures, were real errors. The **step check** is right in under half of the cases, for a
structural reason: a one-day spike is flagged twice, once on the spike and
once on the correct value where the series returns to normal, so about half its flags fall on
good data. The **persistence check**'s false alarms (40 %) have one
cause: true zeros. All 30 sampled generation flags were 0 MW of Swiss gas or wind generation, and
all 7 price flags were zero prices during solar surpluses; the snow and precipitation rules
already exempt 0, the generation and price rules do not. Two simple changes would raise precision
without losing real errors: exempt 0 from the persistence check for generation and prices (this
alone removes 6,879 false alarms and raises the whole-lake precision above 95 %), and flag only
the spike, not the return, in the step check. Limitations: one reviewer judged all 200 rows, so
there is no inter-rater agreement; recall (errors the checks miss) was not measured, because
that would need a review of unflagged values.

**RQ5 (from `analysis/rq5_results.md`).** Silver shows the switches exactly where expected: IT_NORD
from 2025-01-01, DE_LU and FR from 2025-10-01, CH from delivery day 2026-11-04 (load and generation
are still hourly). No hour was ever published in both resolutions. A naive row average would have
drifted after each switch by 1.6 EUR/MWh on average (up to 14.7) for DE, 0.2 (up to 1.8) for FR
and 0.6 (up to 2.5) for CH, because a 15-minute row would count like an hour; the Gold values are
duration-weighted and show no drift, and every complete week since September 2026 has exactly
168 CH price hours. CloudWatch shows 8 Silver and 6 ENTSO-E errors between 2026-10-20 and
2026-12-03, none caused by the switch: the Silver errors on 2026-11-05 were library/type errors
during the Silver roll-out (fixed the same day), the ENTSO-E errors (2026-11-05, 2026-11-19) were
server-side failures of the ENTSO-E API, recovered by the automatic retries. The required code
changes were made before the switch (resolution and duration per row, resolution in the natural
key, QC series per resolution, duration-weighted Gold, 168-hour check); no change was needed on
the day itself.

**BQ1 (Claudia), highest-premium winters (`v_weekly_wide`, winter = Oct–Mar, 2026-12-10).** The
highest average winter premiums were 2025/26 (+23.7 EUR/MWh), 2021/22 (+22.9) and 2024/25
(+11.2); the running winter 2026/27 is at +23.9 after ten weeks. All three started from
below-normal reservoirs (−4 to −6 pp on average) and with less snow than normal (−11 to −19 cm).
Over the 11 complete winters since 2015/16, winters with below-normal reservoirs averaged a
premium of +11.1 EUR/MWh, those with above-normal reservoirs +3.4. A deficit alone was not
enough, though: 2015/16 and 2016/17 had the largest reservoir deficits (−8 and −9 pp) but only
+5 EUR/MWh, because gas was cheap, while 2022/23 had full reservoirs (+11 pp) and still +8.8
because gas was expensive. Across these winters the premium correlates with the gas price
(r = 0.64) more than with the fill (−0.37) or snow anomaly (−0.41). The deficits matched the
high-premium winters, and the gas price decided how high the premium went, in line with RQ1.

**BQ2 (Claudia), analog years.** In week 2026-11-23 Switzerland's reservoirs were 12.6 pp below
normal, snow depth 12.1 cm below and the last 13 weeks 36 mm drier. The most similar winters were
2015/16 (followed by a premium of +6.8 EUR/MWh for the rest of the winter), 2021/22 (+23.0) and
2024/25 (+15.8); the average over all 12 winters with price data is +8.1. A hydrologically dry
start therefore went with an average or higher premium, but the spread is wide, because gas
prices (not part of the similarity) drove 2021/22.

**BQ3 (Reto), 10-year range.** In the same week Switzerland's reservoirs were at 59 %, below the
lowest value of the previous 10 years (61 %; mean 72 %). Graubünden (54 %, range 65–86 %) was
also below its range; Valais (61 %), Ticino (49 %) and the rest of Switzerland (68 %) were inside
their ranges but 4–19 pp below the mean. Since 2015 each region spent 23–29 % of the weeks outside
its 10-year band.

**BQ4 (Reto), lag profile.** Precipitation anomalies show up in reservoir storage in the same week
(correlation 0.23–0.47 at lag 0, depending on region and season) and fade within one to two weeks;
no region shows a delayed peak. In winter the effect remains significant for 1–2 weeks. Valais in
summer is the exception (no significant correlation), consistent with its glacier- and
snowmelt-dominated inflow. The slightly negative correlations 4–10 weeks after winter rain are
consistent with operators releasing the extra water later.

**BQ5 (Lena), stability.** On 36 rolling 3-year windows the winter effect of reservoir fill on the
premium is negative in 35 and significant in 21; it ranged from about 0 to −0.5 EUR/MWh per pp in windows
centred before 2022 and reached about −1.0 in the latest windows. The snow effect is negative in 35 windows but
significant only in 10 (mostly windows centred on 2021–2024). The gas effect is the least
stable: positive in 28 windows, significant in 12, and negative in the latest windows.
Hydrology's direction is stable; its size, and especially the role of gas, changed after the
energy crisis.

*Synthesis (draft, review).* Read together, the answers give a consistent picture. Hydrology
matters for the winter premium (RQ1) and its direction is stable over time (BQ5), but its size
changed after the energy crisis. The current reservoir state carries most of the forecast signal
(RQ2): simply carrying today's anomaly forward is almost as good as the full model at 13 weeks
(MAE 4.9 vs. 4.6 pp), and weather adds a modest 6–11 % over that persistence benchmark, most at
26 weeks. Precipitation reaches the reservoirs within a week or two (BQ4), so there is little
hidden "water in the pipeline" beyond what snow depth already shows. For the coming winter this
means: reservoirs are below their 10-year range (BQ3), the closest analog winters were followed
by average to high premiums (BQ2), and, as in past winters (BQ1), the gas price will decide how
high. On the technical side,
the pipeline absorbed the ENTSO-E 15-minute switch without a break (RQ5).

---

## 8. Conclusions

### 8.1 Discussion of the solution
**Advantages.** Fully serverless and scheduled; about 1 USD per month; every layer is
reproducible from the append-only Bronze layer; all infrastructure and logic is code in one
repository, deployed by one script; quality is flagged, never silently removed.

**Disadvantages.** Lambda limits (15 minutes, 3 GB) already force batching in the MeteoSwiss
rebuild; no streaming (not needed for day-ahead prices, but it would be for intraday data); the
sandbox account has a lease and allows only SSO access, which complicates evaluator access and
CI/CD; the dashboard depends on a personal SSO session.

**Trade-offs.** Athena CTAS instead of Glue ETL (cheaper and simpler, but SQL-only and limited to
one statement per query); full Gold rebuild instead of incremental (simple and always
consistent, slightly more compute); all stations instead of a selection (more data and QC work,
but no early guess about which regions matter, and the regional analyses became possible).

### 8.2 Project outcomes
*(draft, review)*

- **A running data lake.** Five public sources are ingested automatically every day by five
  Lambdas; Silver and Gold are rebuilt daily. On 2026-12-09 the lake held 1.38 GB (12,041
  objects), about 7.4 M Silver rows and weekly Gold tables back to 1991 (weather, snow) and 2015
  (market data), at a running cost of about 1 USD per month.
- **Reliability shown in operation.** All 31 Gold builds logged since 2026-11-11 passed the 8
  checks; two unannounced source changes (the SFOE host move and the ENTSO-E 15-minute switch)
  were caught or absorbed without losing data, because Bronze keeps every raw file.
- **Answers to the research questions.** RQ1: hydrology and gas together explain 42 % of the
  weekly premium, with stable signs. RQ2: reservoir levels can be forecast three months ahead a
  third better than a normal-year assumption. RQ3: the medallion design and the weekly star
  schema served all models and the dashboard from one set of tables. RQ4: 78 % of all QC flags
  are real errors; the range check is always right, the persistence check needs one fix.
  RQ5: no drift from the resolution switch.
- **Answers for the personas.** BQ2–BQ5 are published as Gold result tables, BQ1 is answered
  from the Gold views; all five, plus RQ1, RQ2 and the pipeline status, are pages of the Power BI
  dashboard.
- **Reproducibility.** Every number in this report comes from code in the repository, every
  change went through a pull request, and the result tables can be rebuilt with two commands.

### 8.3 Future work
- Models: a longer RQ2 test period; reservoir operation as an economic decision (prices,
  exports, the winter reserve) instead of pure hydrology; cross-border flows and French nuclear
  availability as additional drivers of the premium.
- Data: identify the second DE_LU price series; map stations to real catchments instead of
  cantons; intraday or futures prices for Claudia's hedging decision.
- Data quality (from RQ4): exempt 0 from the persistence check for generation and prices; flag
  only the spike in the step check, not the return to normal; measure recall on a sample of
  unflagged values; a second reviewer for inter-rater agreement.
- Operations: GitHub Actions deployment with an OIDC role, AWS budget alerts, automated tests in CI.
- What we would do differently: agree on the dashboard tool and the result-table layout early
  (we ended up with two sets of RQ1 tables), and write the report chapters alongside the code.

### 8.4 GenAI declaration
We used generative AI as a coding and writing assistant. **Claude Code** (Anthropic) generated
and debugged large parts of the pipeline code (ingestion Lambdas, Silver parsers, Gold SQL,
analysis scripts), wrote the project documentation and drafted parts of this report, including
its skeleton. `CHECK` list the other tools each team member used (e.g. GitHub Copilot, ChatGPT,
Amazon Q) and for what. All AI output was reviewed by a team member, run against the real AWS
account, and checked with Athena queries and the automatic Gold checks before it was merged;
every change went through a pull request. Responsibility for the content stays with the team.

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

Methods and visualization:

- [20] W. K. Newey, K. D. West, "A simple, positive semi-definite, heteroskedasticity and
  autocorrelation consistent covariance matrix," *Econometrica* 55(3), 703–708, 1987
- [21] E. B. Wilson, "Probable inference, the law of succession, and statistical inference,"
  *J. American Statistical Association* 22(158), 209–212, 1927
- [22] B. Shneiderman, "The eyes have it: a task by data type taxonomy for information
  visualizations," *Proc. IEEE Symposium on Visual Languages*, 336–343, 1996
- [23] T. Munzner, *Visualization Analysis and Design*, CRC Press, 2014
- [24] E. R. Tufte, *The Visual Display of Quantitative Information*, 2nd ed., Graphics Press, 2001
- [25] S. Few, *Information Dashboard Design*, O'Reilly, 2006

AWS documentation (accessed December 2026):

- [26] Amazon Athena User Guide: "Partitioning data in Athena", "CREATE TABLE AS", "Amazon Athena
  pricing", docs.aws.amazon.com/athena
- [27] AWS Lambda Developer Guide: "Lambda quotas", "Asynchronous invocation (retries)",
  docs.aws.amazon.com/lambda
- [28] Amazon EventBridge User Guide: "Creating rules that run on a schedule",
  docs.aws.amazon.com/eventbridge
- [29] AWS Glue Developer Guide: "AWS Glue Data Catalog", docs.aws.amazon.com/glue
- [30] Amazon S3 User Guide, docs.aws.amazon.com/s3
- [31] AWS SDK for pandas (awswrangler) documentation, aws-sdk-pandas.readthedocs.io

`CHECK` [7] and [12]–[15] are missing from the midterm list (they're in the proposal; not in the
repo). Renumber all references in order of first citation for the final version.

## Appendix
- **A. Table schemas.** Column lists of every Gold and result table, generated from the Glue
  catalog: `docs/report/report_numbers.md` (section "Gold and result table schemas"). Silver
  columns and natural keys: `HANDOVER.md` §4 and the data model figure.
- **B. Example queries.** One per layer in §0; the QC, completeness and duplicate-key queries
  of §5.3 are in `scripts/report_numbers.py`.
- **C. Full RQ1 robustness table.** `analysis/rq1_results.md` (all specifications, effects per SD
  with 95 % CI) and the published table `swissenergy.gold_rq1_effects`; validation in
  `analysis/rq1_validation.md`.
- **D. Figures.** `docs/architecture/` (architecture, ingestion timeline, data model,
  transformation flow; regenerate with `python docs/architecture/make_diagrams.py`) and
  `analysis/charts/`.
`CHECK` For the PDF, paste A as a compact table (Gold tables only) to stay within the page limit.
