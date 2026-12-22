# Snow, Water and the Swiss Winter Premium — Final Report

> Chapters, sections and appendices follow the HSLU project report structure.
> The 20-page limit applies to chapters 1–8; title page, contents, lists, bibliography and appendices do not count.

### Page budget (20 pages, figures included)

| § | Chapter | Pages | Figures |
|---|---|---:|---|
| 1 | Project Idea and Use Case | 2 | – |
| 2 | Data Lake | 2.5 | architecture, 1 screenshot |
| 3 | Data Ingestion | 2 | ingestion timeline, 1 screenshot |
| 4 | Data Storage | 1.5 | data model |
| 5 | Data Transformation | 3 | transformation flow |
| 6 | Data Warehouse | 2 | – (star schema shown in §4.3) |
| 7 | Data Visualization | 5 | 4 dashboard pages, 2 RQ charts |
| 8 | Conclusions | 2 | – |

Detailed tables, example queries and access data are in Appendix A (does not count).

---

## Title page

| Field | Value |
|---|---|
| Project title | Snow, Water and the Swiss Winter Premium |
| Group name | AWS Token Furnace |
| Students | Maximilian Scheider, 25-863-143, maximilian.scheider@stud.hslu.ch · Stefan Génevaux, 25-863-192, stefan.genevaux@stud.hslu.ch · Florian von Arx, 21-164-116, florian.vonarx@stud.hslu.ch |
| Examiners | Dr. José A. Mancera (jose.mancera@hslu.ch), Dr. Jhonny Pincay Nieves (jhonny.pincaynieves@hslu.ch), PD Dr. Luis Terán (luis.teran@hslu.ch) |
| GitHub | https://github.com/vonFlarx/Energy_Data_Pipeline |
| Visualization/Demo | Power BI project `Swissenergy_Visualization.pbip` in the repository root; access to the live system: Appendix A.1 |
| Place, date | Luzern, 22 December 2026 |

---

## 1 Project Idea and Use Case

### 1.1 Topic Introduction
Hydropower is the backbone of Swiss electricity: it supplies more than half of the country's
production and is its largest single source (IEA, 2023). Storage reservoirs in the Alps, above all
in Valais, Graubünden and Ticino, fill with snowmelt and rain in summer and are drawn down until
spring (ETH Zurich ESC, 2023). Winter power in Switzerland is therefore largely stored summer
water. Even so, the country imports in winter: 8.7 TWh net between October 2025 and March 2026,
with imports in 83 % of all hours (ENTSO-E, 2026).

The Swiss day-ahead market is coupled to its neighbours, and Swiss prices follow German, French
and Italian prices, gas prices and load (Keles et al., 2020; Hellwig et al., 2020). In winter the
Swiss price is usually higher than the neighbours'. We call this difference the **Swiss winter
premium** and define it weekly as

> Swiss premium = CH day-ahead price − mean(DE, FR, IT-North day-ahead price).

Subtracting the neighbours removes the common European price level and keeps what is specific to
Switzerland. This report describes an AWS data lake and a weekly data warehouse that join prices,
weather, snow, reservoir levels and gas prices from five public sources, and uses them to measure
how much of the premium hydrology explains.

### 1.2 Motivation
The energy crisis of 2021–2023 made winter supply security a public topic in Switzerland, and
2026 shows it is not over: on 19 October 2026 the reservoirs were 71.7 % full, the lowest value
since 2000, 12 percentage points (pp) below average and 27 pp below in Ticino (SFOE, 2026). What
is known is that Swiss prices follow neighbouring markets, gas and load (Keles et al., 2020;
Hellwig et al., 2020). What is open is how much domestic snow and water add, and how early this is
visible. Huisman et al. (2015) linked reservoir levels and prices for the Nordic market only, and
no open tool joins prices, snow, rain, reservoirs and quality checks for Switzerland. The data
exists, but it is split over four institutions with four different time steps (15 minutes to one
month). The topic also fits the course well: five sources with different formats and grains, and a
live change of the price resolution during the project.

### 1.3 Problem Definition and Goals
**Problem.** It is unclear how much of the Swiss winter premium comes from **hydrology** (snow,
precipitation, reservoir levels) and how much from **fuel prices** (gas).

**Goals.**
1. Build an automated, reproducible AWS data lake (Bronze → Silver → Gold) that ingests five public
   sources on daily, weekly and monthly schedules.
2. Provide a weekly analytical model (star schema) for statistics and business intelligence.
3. Quantify the effects of hydrology and gas on the winter premium, and test whether weather
   anomalies forecast reservoir levels.

#### 1.3.1 Business and Research Questions
The data lake answers two analytical and three technical research questions, as presented at the
midterm (29 October 2026):

*Table 1.1: Research questions.*

| # | Research question | Method | Answered in |
|---|---|---|---|
| RQ1 | To what extent do abundant hydrological resources reduce the Swiss winter premium, controlling for gas, load and season? | Weekly OLS 2015–2026, robust standard errors, 2022 dummy | §7.4 |
| RQ2 | How accurately can early weather anomalies forecast mid- to long-term reservoir deviations? | Lagged regression, training 2015–2023, test 2024–2026 | §7.4 |
| RQ3 | Which warehouse architecture best handles hourly, daily and weekly data without introducing aggregation errors? | One weekly fact table vs. grain-specific facts | §6.2 |
| RQ4 | How reliably do automated plausibility checks flag errors in uncorrected station data? | Range, step and persistence checks; manual review of 200 flags | §5.3 |
| RQ5 | Which pipeline adaptations are needed to move from 60-minute to 15-minute data without aggregate drift? | Live Swiss switch (delivery day 4 Nov 2026); neighbours' switch in Oct 2025 | §3.3 |

#### 1.3.2 Business Intelligence Questions
Three personas, defined at the midterm, use the warehouse:

*Table 1.2: Personas.*

| Persona | Role and need | Decision |
|---|---|---|
| Claudia | Procurement manager of a manufacturer: "I fix next winter's price in spring. Right now, I'm guessing." | Fix the winter price early, or wait |
| Reto | Cantonal water manager: "Before every briefing I stitch SFOE, MeteoSwiss and SLF together." | How strongly, and when, to flag supply risk |
| Dr. Lena | Postdoc in hydrology and energy: "Checking my 2050 models against today takes weeks of cleaning." | Which observed data to trust for calibration |

*Table 1.3: Business intelligence questions.*

| # | Persona | Business intelligence question | Answer form |
|---|---|---|---|
| BQ1 | Claudia | Which winters had the highest premium, and did snow and reservoir deficits match? | Premium vs. anomalies per winter |
| BQ2 | Claudia | Which past years looked most like this year, and what premium followed? | Ranked comparable years |
| BQ3 | Reto | How does each region's reservoir level compare with its 10-year range? | This week vs. 10-year band |
| BQ4 | Reto | How fast do precipitation anomalies reach regional reservoirs? | Lag profile per region |
| BQ5 | Lena | How consistent is the relationship between snow, reservoir levels and the premium from 2015 to 2026? | Stability over rolling windows |

BQ1–BQ4 are answered from Gold through the dashboard; Lena also queries the quality-flagged
Silver tables directly. All five are answered in §7.3.

---

## 2 Data Lake

### 2.1 Data Sources
**Why the sources support the use case.** Each source covers one side of the question, and
together they cover all of it:

*Table 2.1: Data sources and their role.*

| Source | Content | Role |
|---|---|---|
| ENTSO-E Transparency Platform | Day-ahead prices CH, DE_LU (DE_AT_LU before Oct 2018), FR, IT_NORD; Swiss load and generation per type; hourly, 15-minute since the switch; from 2015 | Target (premium) and controls |
| MeteoSwiss Open Data | Daily temperature, precipitation, snow depth, radiation, sunshine, humidity of ~158 SwissMetNet and ~142 precipitation stations; from 1991 | Demand (temperature) and inflow |
| SLF (WSL) | Daily snow depth and new snow of ~200 automatic IMIS stations and manual study plots; from 1991 | Water stored as snow |
| SFOE / BFE (ogd17) | Weekly stored energy and capacity of storage reservoirs for Valais, Graubünden, Ticino and the rest of Switzerland; from 2000 | Core hydrological state |
| World Bank Pink Sheet | Monthly nominal USD prices of 71 commodities, among them European gas (TTF); from 1960 | Fuel-price control |

All five are free and open (MeteoSwiss, n.d.; SLF, n.d.; SFOE, 2026; World Bank, n.d.; ENTSO-E,
2026). MeteoSwiss and SLF complement each other: MeteoSwiss measures weather mostly in the
valleys, SLF measures snow at altitude.

**Limitations.**
- *ENTSO-E:* slow API (20–30 s per request, HTTP 599 gateway timeouts); whole delivery days are
  returned, so requests overlap; DE_LU publishes a second, unidentified price series, so only
  series 1 is used; the switch to 15-minute resolution (IT_NORD Jan 2025, DE_LU and FR Oct 2025,
  CH Nov 2026) changes the grain during the project.
- *MeteoSwiss:* "recent" files start on 1 January of the current year, so the history must be
  refetched once a year; the station network changes over time, so regional means of absolute
  values drift and anomalies are computed per station instead.
- *SLF:* sensor noise (snow depth −1 to −3 cm) and gross errors (down to −97 cm). These limitations are caught and dealt with during the transformation from Bronze to Silver layer.
- *SFOE:* only four regions, so stations are mapped to regions by canton, which approximates
  catchments; published weekly with about one week delay; the file moved to a new host in autumn
  2026.
- *World Bank:* monthly only (coarser than our weekly grain), nominal USD, new URL with every
  release.
- *Missing variables:* cross-border flows and transfer capacities, French nuclear availability,
  futures prices and reservoir operation decisions are not in the lake; they explain part of the
  premium our models leave open (§8.3).

**Data catalog.** All tables are registered in the AWS Glue Data Catalog, database `swissenergy`
(Silver, Gold, views and model results, distinguished by name prefix). Every table and view
carries a description. The Silver tables and the three core Gold tables also carry the properties
`owner`, `layer`, `source`, `refresh` and, for Gold, `grain`. Silver sets them on every write; Gold
sets them after each rebuild with `ALTER TABLE … SET TBLPROPERTIES`.

![Figure 2.1: Glue Data Catalog](figures/cropped/aws_glue.png)

*Figure 2.1: Glue Data Catalog: all tables and views of the database `swissenergy` (left) and the table `gold_dim_week` with the first of its properties, here `owner` (right).*

**Schema, versioning and schema evolution.** Bronze is append-only and byte-for-byte: every object
key carries the landing date and an ingestion timestamp, so every delivery is kept (implicit
versioning). Silver has a fixed schema per table, defined in code; Gold is rebuilt from Silver
every day. Our evolution policy: Bronze never changes, so a source change cannot lose data; a new
or changed field is added in the Silver parser, and Silver is rebuilt from Bronze when old
partitions must follow (`{"mode": "rebuild"}`); Gold and the views are recreated after every build,
so new Gold columns need no manual step. Two examples from the project: the 15-minute switch needed
no schema change, because every row already carries `resolution` and `duration_minutes`, and the
SFOE host move needed only a new URL.

**Lineage.** Every Silver row carries `source_key` (the Bronze object it came from) and
`ingested_at`; Gold is a deterministic function of Silver, defined in one SQL file; result tables
are written by versioned scripts. Code versions are the Git history (one pull request per change),
and deployments are made from `main` with one script.

### 2.2 Architecture
![Figure 2.2: overall architecture](../architecture/architecture.png)

*Figure 2.2: Overall architecture.*

- **Cloud infrastructure:** AWS (HSLU Innovation Sandbox account, region `us-east-1`); two IAM
  roles with least privilege, one for ingestion and one for transformation; deployed as code with
  `scripts/deploy_lambdas.py`. Running cost about 1 USD per month.
- **Storage layers and zones:** one S3 bucket with the medallion prefixes `raw/` (Bronze),
  `clean/` (Silver), `gold/` (Gold, model results in `gold/results/`) and `athena-results/`.
- **File formats:** native formats in Bronze (XML, CSV, JSON, XLSX); Parquet in Silver and Gold
  (§4.2).
- **Catalog service:** AWS Glue Data Catalog (AWS, n.d.-d).
- **Core compute engines:** AWS Lambda (Python 3.12 with the AWS SDK for pandas layer) for
  ingestion and Silver; Amazon Athena (Trino SQL, CTAS) for Gold and the views; local Python
  (pandas, statsmodels) for the models.
- **Streaming vs. batch:** batch only, on daily, weekly and monthly schedules. No source publishes
  more often than daily, and day-ahead prices are set once a day in an auction.
- **Interoperability with the data warehouse:** the warehouse lives in the lake (lakehouse). Gold
  tables and views are queried with Athena; Power BI connects through the Athena ODBC driver; model
  results are written back to the lake as Athena tables.

---

## 3 Data Ingestion

### 3.1 Data Source Documentation

*Table 3.1: Source documentation.*

| Source | Type | Endpoint | Authentication | Rate limit, pagination | Format |
|---|---|---|---|---|---|
| ENTSO-E | dynamic, daily | `web-api.tp.entsoe.eu/api` | security token (Lambda environment variable, injected at deploy) | 400 requests/min (we pause 1 s); at most one year per request, so the backfill runs in yearly windows | XML |
| MeteoSwiss | dynamic, daily | `data.geo.admin.ch/ch.meteoschweiz.ogd-smn[-precip]/` (STAC) | none | one file per station, 8 parallel downloads | CSV (`;`) |
| SLF | dynamic, daily | `measurement-api.slf.ch/public/api/imis/daily-snow` (last 7 days); history from `measurement-data.slf.ch` | none | fixed 7-day window | JSON / CSV |
| SFOE / BFE | dynamic, weekly | `bfe-ogd.ch/ogd17/ogd17_fuellungsgrad_speicherseen.csv` | none | one file with the full history | CSV |
| World Bank | dynamic, monthly | link discovered on `worldbank.org/en/research/commodity-markets` | none | one file per release | XLSX |
| Station metadata (MeteoSwiss, SLF) | static reference data | as above | none | refetched with every run, so new or moved stations are picked up | CSV / JSON |

Each source is the only open source of its kind for Switzerland, or the longest one (§2.1).

### 3.2 Pipeline Design
- **Architecture:** scheduled batch ingestion, one Lambda per source
  (`swissenergy-<source>-ingest`), triggered by Amazon EventBridge rules (AWS, n.d.-c); a one-off
  historical backfill script loaded 2015–2026.
- **Schedules (UTC):** SLF 07:00 daily, MeteoSwiss 08:00 daily (plus a yearly historical refetch on
  15 January), ENTSO-E 15:00 daily, SFOE Thursday 06:00, World Bank on the 5th at 06:00. The Silver
  Lambda runs at 15:30 daily and starts the Gold build.
- **Tools:** AWS Lambda, Amazon EventBridge, Amazon S3, CloudWatch Logs; a shared helper module
  for HTTP, retries and S3 writes used by all ingestion Lambdas.

![Figure 3.1: ingestion workflow and daily timeline](../architecture/ingestion_timeline.png)

*Figure 3.1: Ingestion workflow and daily timeline.*

![Figure 3.2: EventBridge rules and Lambda functions](figures/cropped/aws_eventbridge_lambda.png)

*Figure 3.2: The eight scheduled EventBridge rules (top) and the seven Lambda functions (bottom) in the AWS console.*

### 3.3 Data Capture & Handling
- **Schema evolution:** raw payloads are stored unchanged, parsers adapt in Silver, and Silver is
  rebuilt from Bronze (§2.1). The World Bank URL is discovered on every run; the SFOE host move in
  autumn 2026 was caught by a staleness warning (no new week for more than 21 days) and fixed with
  a new URL.
- **15-minute switch (RQ5):** the switch from 60- to 15-minute prices is a change of grain, not of
  schema. Every row carries its `resolution` and `duration_minutes`, the resolution is part of the
  natural key, quality checks run per resolution, Gold averages are duration-weighted, and where an
  hour exists in both resolutions the finer one wins. These changes were made before the switch;
  nothing had to change on the day. Silver shows the switches exactly where expected (IT_NORD
  2025-01-01, DE_LU and FR 2025-10-01, CH 2026-11-04), and no hour was published twice. A naive row
  average would have drifted by 1.6 EUR/MWh on average for DE (up to 14.7), 0.2 for FR and 0.4 for
  CH; the duration-weighted Gold values show no drift, and every complete week since September 2026
  has exactly 168 Swiss price hours. None of the 19 Lambda errors logged between 20 Oct and 20 Dec
  2026 was caused by the switch (details in Appendix A.6).
- **Retries, error handling, logging:** HTTP retries with backoff on 429, 5xx and 599; each item
  (station, zone, file) in its own error handler; at the end the Lambda fails if any item failed,
  which raises a CloudWatch error and an automatic EventBridge retry (AWS, n.d.-b). Retries are
  safe because Bronze is append-only. The API token is masked in all logs.
- **Duplicates and late-arriving data:** time windows overlap on purpose (SLF 7 days, ENTSO-E
  yesterday to the day after tomorrow). Silver deduplicates on the natural key and the latest
  ingestion wins, so late corrections replace earlier values.

---

## 4 Data Storage

### 4.1 Storage Layers & Services
Amazon S3 with medallion prefixes (AWS, n.d.-e), the Glue Data Catalog and Athena. We use no
relational or vector database, by design. The data is small (1.52 GB on 22 Dec 2026, 97 % of it raw
Bronze files), written in daily batches and read by a few analysts and one dashboard. Athena on
Parquet costs cents per month and needs no running server; RDS or Redshift would cost tens of
dollars per month for an always-on instance, add a load step and keep a second copy of the data
without any benefit at this volume. A vector database has no use here (no text or embeddings).

*Table 4.1: Tables of the data lake.*

| Table | Layer | Grain | Rows | Range |
|---|---|---|---:|---|
| `entsoe_prices` | Silver | interval × zone × series | 828,130 | 2014-12-31 → 2026-12-23 |
| `entsoe_load` | Silver | interval | 104,965 | 2015-01-01 → 2026-12-22 |
| `entsoe_generation` | Silver | interval × type × direction | 615,933 | 2015-01-01 → 2026-12-22 |
| `meteoswiss_daily` | Silver | station × day | 3,538,689 | 1991-01-01 → 2026-12-21 |
| `slf_snow_daily` | Silver | station × day | 2,244,879 | 1991-01-01 → 2026-12-22 |
| `sfoe_reservoirs` | Silver | week × region | 7,035 | 2000-01-03 → 2026-12-14 |
| `worldbank_commodities` | Silver | month × commodity | 51,048 | 1960-01 → 2026-11 |
| `gold_market_weekly` | Gold | week | 626 | 2014-12-29 → 2026-12-21 |
| `gold_hydro_weekly` | Gold | week × region | 9,390 | 1990-12-31 → 2026-12-21 |

Source: view `v_pipeline_status` on 22 Dec 2026. Two station tables (300 and 307 rows) and the
result tables of §6.3 complete the lake. The numbers are
reproducible with `scripts/report_numbers.py`.

### 4.2 Data Formats & Optimization
- **Bronze:** the source's native format (XML, CSV, JSON, XLSX), so every delivery can be audited
  and reprocessed.
- **Silver and Gold:** Parquet, which is columnar, compressed and typed, so Athena reads only the
  columns a query needs. Time-series tables are partitioned by `year`.

*Table 4.2: Storage per layer.*

| Layer | Prefix | Objects | Size |
|---|---|---:|---:|
| Bronze | `raw/` | 15,788 | 1,483.4 MB |
| Silver | `clean/` | 358 | 39.3 MB |
| Gold | `gold/` | 11 | 1.1 MB |
| Total | | 16,157 | 1,523.8 MB |

Parquet shrinks the data about 38× from Bronze to Silver, and the weekly grain is much smaller still.
Typical queries scan well under 1 MB; the dashboard's main query scans 0.05 MB. Partition pruning
pays off even at this size: the same 2025 price average scans 0.29 MB with the `year` filter and
1.89 MB (6.5×) without it. At 5 USD per TB scanned (AWS, n.d.-a), query cost is negligible.

### 4.3 Database Design
![Figure 4.1: data model](../architecture/star_schema.png)

*Figure 4.1: Data model, Silver tables with natural keys and the Gold star schema.*

Every table has a natural key; Silver deduplicates on it, and Gold checks it on every build:

*Table 4.3: Natural keys and relationships.*

| Table | Key | Relationship |
|---|---|---|
| `entsoe_prices` | timestamp_utc, zone, sequence, resolution | aggregated into `gold_market_weekly` |
| `entsoe_load` | timestamp_utc, zone, resolution | aggregated into `gold_market_weekly` |
| `entsoe_generation` | timestamp_utc, zone, psr_type, direction, resolution | aggregated into `gold_market_weekly` |
| `meteoswiss_daily` / `slf_snow_daily` | collection / network, station, date | aggregated per region into `gold_hydro_weekly`; station → region via the station tables (canton) |
| `sfoe_reservoirs` | week_date, region | aggregated into `gold_hydro_weekly` |
| `worldbank_commodities` | month, commodity | gas price joined to `gold_market_weekly` by month |
| `gold_dim_week` | week_start | dimension, 1:n to both facts |
| `gold_market_weekly` | week_start | fact, n:1 to `gold_dim_week` |
| `gold_hydro_weekly` | week_start, region | fact, n:1 to `gold_dim_week` |

---

## 5 Data Transformation

### 5.1 Transformation Logic
1. **Bronze → Silver** (Python in Lambda, one module per source): parse XML, CSV, JSON or XLSX;
   convert all timestamps to UTC; add `resolution` and `duration_minutes`; expand ENTSO-E's
   compressed curves; map stations to SFOE regions by canton; merge per year partition;
   deduplicate; set quality flags; write Parquet and register the table in Glue.
2. **Silver → Gold** (one SQL file, Athena CTAS): aggregate to ISO weeks (Monday, UTC) with
   duration-weighted means; compute the premium against DE, FR, IT_NORD and their mean; compute
   station anomalies against the 1991–2020 normal and average them per region; compute the
   reservoir fill anomaly against 2000–2020; join the monthly gas price to the weeks.
3. **Views:** `v_weekly_wide` (one row per week with all variables, input for RQ1 and the
   dashboard), `v_hydro_regional_wide`, `v_rq2_reservoir` (input for RQ2) and `v_pipeline_status`.
4. **Analysis** (Python): RQ1, RQ2 and BQ2–BQ5; the results are written back to the lake as Gold
   result tables.

![Figure 5.1: transformation flow](../architecture/transformation_flow.png)

*Figure 5.1: Transformation flow.*

### 5.2 Data Cleaning & Preparation
- **Missing values and outliers:** Silver never drops a row. Each row carries the flags
  `qc_flag_missing`, `qc_flag_range`, `qc_flag_step`, `qc_flag_persistence` and `qc_flag_any`, and
  wide tables name the affected column in `qc_detail` (e.g. `snow_depth_cm:range`). The rules are
  declared once per table in a shared quality-check engine.
- **Filtering in Gold:** a value is used unless its own column is flagged. Prices, load and
  generation drop only out-of-range values, because steps and flat stretches are real in market
  data.
- **Duplicates:** deduplication on the natural key; the latest ingestion wins.
- **Standardization:** UTC timestamps; EUR/MWh, MW, MWh, °C, mm, cm, GWh; DE_AT_LU (until Sep 2018)
  and DE_LU are combined as `DE`.
- **Assumptions:**
  - (1) a station's canton stands for the catchment its water flows to
  - (2) the SFOE value dated Monday M is the stock at the end of the previous week, so Gold week W uses the row dated W + 7 days
  - (3) the monthly gas price applies to every week whose Thursday falls in that month, and the latest month is carried forward until the next release
  - (4) a station-week needs at least 5 valid days, and a station's normal at least 10 reference years
  - (5) snow depth between −3 and 0 cm is sensor noise for "no snow" and counts as 0.

### 5.3 Data Quality & Validation
Measured on 22 Dec 2026 with read-only Athena queries (full table in Appendix A.3):

*Table 5.1: Data quality by dimension.*

| Dimension | Result |
|---|---|
| Accuracy | 0.01 % (prices) to 3.08 % (MeteoSwiss) of Silver rows are flagged; 78 % of the flags are real errors (RQ4, below) |
| Consistency | 0 duplicate natural keys in all Silver and Gold tables; the 8 Gold build checks passed in all 43 builds logged from 11 Nov to 20 Dec 2026 |
| Completeness | Every complete week since 2015 has 168 Swiss price hours, a premium and a gas price; reservoir fill is missing in 2 region-weeks (a gap in the SFOE source); Swiss load and generation have no missing hours since 20 Oct 2026, after a 10-hour gap from an API outage was re-fetched (Appendix A.6) |
| Timeliness | Each source is as fresh as its publisher allows: prices one day ahead, load, generation and SLF the same day, MeteoSwiss 1 day, SFOE 8 days, World Bank 51 days (measured in the evening, after that day's Silver run) |

**How reliable are the automatic checks (RQ4)?** We drew a stratified random sample of 200 flagged
values (MeteoSwiss 80, SLF 60, ENTSO-E 60, split evenly over the three checks) and judged each by
hand, with the three values before and after as context, as a real error or a false alarm. We
then weighted each stratum by its real number of flags in Silver:

*Table 5.2: Precision of the automatic quality checks.*

| Check | Reviewed | Flags in Silver | Precision, whole lake (95 % Wilson CI) |
|---|---:|---:|---|
| Range | 52 | 16,311 | 100 % (92–100 %) |
| Step | 56 | 457 | 44 % (29–58 %) |
| Persistence | 92 | 18,724 | 60 % (55–66 %) |
| All | 200 | 35,492 | **78 % (74–83 %)** |

About four in five flags point at a real error, so the flags are reliable enough to keep flagged
values out of Gold automatically. The range check was always right. The step check flags a
one-day spike twice, once on the spike and once on the return to normal, so half its flags fall on
good data. All false alarms of the persistence check were true zeros (no gas or wind generation,
zero prices in solar surpluses). Exempting zero for generation and prices would remove 6,879 false
alarms and raise the whole-lake precision above 95 %. Confidence intervals follow Wilson (1927);
method and limits in Appendix A.5.

**Monitoring of drift and anomalies:** (1) the SFOE staleness warning, which caught the host move;
(2) CloudWatch error metrics, which turn any failed item into a visible error and a retry; (3) the
8 Gold checks, which stop a build that would publish duplicates or incomplete weeks;
(4) `v_pipeline_status` on the dashboard, which shows row counts, last dates and flag rates per
table; (5) the RQ5 comparison before and after the 15-minute switch (§3.3).

### 5.4 Scalability & Reusability
- **Reusable scripts:** one module per source with a common interface; shared I/O and the
  declarative quality rules are written once and used by every source.
- **Modular pipelines:** ingestion, Silver and Gold are separate Lambdas linked by schedules and
  one asynchronous call. Each step can be rerun alone, incrementally or as a full rebuild (event
  parameter), and the deploy script is idempotent.
- **Limits:** a Lambda run may last 15 minutes and use 3,008 MB in this account (AWS, n.d.-b); the
  MeteoSwiss rebuild already runs in batches of stations. With ten times the data (hourly weather,
  more zones) Silver would move to Glue (Spark) or container tasks, while Gold could stay in
  Athena, which scales on its own.

---

## 6 Data Warehouse

### 6.1 Business Goals and Objectives
- **Stakeholders and decision-makers:** the three personas of §1.3.2: Claudia (procurement),
  Reto (water management) and Lena (research).
- **Goals:**
  - (1) weekly reporting on the premium and the hydrological situation for procurement and water management (BQ1–BQ4)
  - (2) one quality-checked weekly table set for the statistical models (RQ1, RQ2)
  - (3) make the manual stitching of four institutions' data unnecessary.
- **KPIs and metrics:** weekly premium against the neighbours (EUR/MWh); reservoir fill (%) and
  fill anomaly (pp); snow depth anomaly (cm); precipitation anomaly (mm); gas price (USD/mmbtu);
  load and generation mix.
- **Granularity:** **weekly** (ISO week, UTC), because reservoir data, the slowest variable that
  matters, is weekly. Finer data is averaged; monthly gas is assigned to weeks.

### 6.2 Data Warehouse Modeling
We use a **star schema** in Gold (Figure 4.1):
- **Dimension** `gold_dim_week` (key `week_start`; ISO year and week, month, `is_winter`
  (Oct–Mar), hydrological year (Oct–Sep), `is_complete`), with the hierarchy week → month → year.
- **Fact** `gold_market_weekly` (week): prices, premiums, load, generation per type, gas price.
- **Fact** `gold_hydro_weekly` (week × region): temperature, precipitation, snow and reservoir
  values with their anomalies.
- **Region** is a degenerate dimension: it has five values and no attributes beyond its name, so a
  separate table would add a join without information. Only the BI model adds a small
  `dim_region`, so that one slicer filters several pages.
- **Keys:** the natural key `week_start` (a date) instead of a surrogate key. It is stable, unique,
  readable and usable directly as a date axis; there are no slowly changing attributes a surrogate
  key would have to version.

**Which architecture avoids aggregation errors (RQ3)?** The sources arrive at four grains (15/60
minutes, day, week, month). We compared two designs:

*Table 6.1: Comparison of warehouse designs.*

| | A: one wide weekly fact table | B (built): native grain in Silver, one weekly fact per subject in Gold |
|---|---|---|
| Aggregation errors | High risk: mixed resolutions averaged in one step, regional values repeated per market row | Each fact is aggregated once from its native grain with its own rule (duration-weighted means, minimum days per station-week, end-of-week stocks) |
| Other grains later | Impossible | Possible: Silver keeps the native grain |
| Query simplicity | Simplest | Needs a join on `week_start`; the views provide the wide shape |

We chose B. Eight checks on every build test its consistency: no duplicate week or week × region,
168 Swiss price hours in every complete week, and view row counts equal to Gold row counts. They
passed in all 43 logged builds. Six kinds of query need special handling: hours present in both
resolutions (the finer one wins); the German zone change in October 2018; the monthly gas price
(joined via the week's Thursday); reservoir rows dated one week late; ISO week 53 in the
climatologies; and regional averages of absolute values, which change when stations open or close
(per-station anomalies are used instead).

### 6.3 Architecture
The warehouse is a lakehouse: Gold Parquet tables on S3, registered in Glue and queried with
Athena, without a separate warehouse engine. The views form the semantic layer. Results of the
models and the BI questions are additional Gold tables (`gold_rq1_effects`, `gold_rq2_*`,
`gold_bq2_*` to `gold_bq5_*`), written by one Python script. Power BI Desktop is the front end
(Athena ODBC driver, Import mode, refresh with the user's SSO session). The BI model imports 11
lake tables and views plus `dim_region`, with six many-to-one relationships: `v_weekly_wide`,
`gold_hydro_weekly` and `gold_rq2_predictions` to `gold_dim_week`, and `gold_hydro_weekly`,
`gold_rq2_predictions` and `gold_rq2_scores` to `dim_region`. The result tables of RQ1 and BQ2–BQ5
are aggregated for their own pages and stand alone.

### 6.4 Data Preparation
- **Why the sources support the warehouse:** all subjects (prices, weather, snow, reservoirs, gas)
  can be brought to a common weekly grain and a common region key, and every source is public,
  updated automatically and long enough for the comparisons the personas ask for (prices from
  2015, weather and snow from 1991).
- **Extraction:** ELT inside the lake; Gold reads Silver Parquet through Athena.
- **Transformation rules:** cleansing, standardization and enrichment as in §5.2; enrichment adds
  the premiums, anomalies, region, season and hydrological year.
- **Loading strategy:** Silver loads incrementally; Gold is **fully rebuilt** (about 50 s) after
  every Silver run that wrote rows. A full rebuild is simpler and safer here: it costs a few cents,
  always includes late corrections in Silver, and the anomaly baselines depend on the whole
  history anyway. An incremental Gold load would pay off only if a build took minutes.

---

## 7 Data Visualization

### 7.1 Visualization Purpose
- **Problem:** the link between Swiss prices and hydrology is not shown in any open tool; the data
  is public but split over four institutions with four time steps.
- **Target audience:** Claudia and Reto; Lena works mostly on Silver directly.
- **Decisions supported:** whether to fix the winter price early or wait (Claudia); how strongly
  and when to flag supply risk (Reto).
- **Tool:** the midterm planned Tableau. We switched to Power BI Desktop because the team had more
  expertise with Power BI. It also suits our setup: it is free on our Windows machines, connects
  to Athena through Amazon's ODBC driver with our SSO session (no stored keys), and can be
  versioned in Git as a `.pbip` project (text files instead of one binary file).

### 7.2 Theoretical Model
We follow Shneiderman's (1996) information-seeking mantra, "overview first, zoom and filter, then
details on demand", and Munzner's (2014) what–why–how framework. *Overview:* a landing page with
the premium by year, month and neighbour and headline cards for the winter and summer premium.
*Zoom and filter:* slicers for year, season, region, forecast horizon and model specification,
only where the data has that dimension. *Details on demand:* tooltips with exact weekly values,
and tables with confidence intervals and forecast errors. Munzner's "why" fixes one task per page
(compare this year with past years, detect deviations, look up a value), and the "how" follows
from it: time on the x-axis, one y-axis per chart, a band for the normal range, position and length
before colour. Following Tufte (2001) and Few (2006), gridlines stay faint and colour is reserved
for meaning: blue for the observed or current value, grey for the normal range.

### 7.3 Data Warehouse Visualization
The Power BI dashboard has ten pages, each built for one question; a header on every page states
the question and how to read the page.

*Table 7.1: Dashboard pages.*

| Page | Main visuals | Source | Question |
|---|---|---|---|
| 1 Winter premium | cards for winter and summer premium and gas; weekly prices by country; premium by year, neighbour and month | `v_weekly_wide` | BQ1 |
| 2 Hydrology by region | reservoir fill; snow and precipitation vs. normal; seasonal cycle of fill | `gold_hydro_weekly` | Reto's monitor |
| 3 RQ1 drivers | effect per 1 SD, winter vs. summer; all specifications with 95 % CI | `gold_rq1_effects` | RQ1 |
| 4 RQ1 robustness | winter effect of fill, snow and gas in all eight model variants | `gold_rq1_effects` | RQ1 |
| 5 RQ2 forecast | forecast vs. actual fill; error by horizon and model | `gold_rq2_*` | RQ2 |
| 6 Data lake | rows, flagged rows and flag share per table; last dates | `v_pipeline_status` | RQ4 |
| 7 Similar winters | this week's anomalies; ranking of past winters and the premium that followed | `gold_bq2_analog_years` | BQ2 |
| 8 Reservoir band | last 52 weeks inside the 10-year min/mean/max band per region | `gold_bq3_reservoir_band` | BQ3 |
| 9 Rain to reservoir | lag profile 0–16 weeks per region, winter and summer | `gold_bq4_lag_profile` | BQ4 |
| 10 Stability | rolling 3-year effects of reservoir fill, snow and gas with 95 % band | `gold_bq5_rolling_effects` | BQ5 |

Data is imported from Athena in one refresh (a few thousand rows, a few seconds). Gold is rebuilt
once a day, so a daily refresh is enough. Figures 7.1–7.4 show the results for BQ1–BQ3 and BQ5.

![Figure 7.1: dashboard page 1, winter premium](figures/cropped/dashboard_p1.png)

*Figure 7.1: Dashboard page 1, filtered to winter (Oct–Mar): weekly prices, premium by month, and premium by year and neighbour.*

*Note. Years are calendar years, so each bar covers January–March and October–December; the price lines bridge the summers that are filtered out.*

**BQ1 – Which winters had the highest premium, and did deficits match?** (Figure 7.1) The highest
average winter premiums were 2025/26 (+23.7 EUR/MWh), 2021/22 (+22.9) and 2024/25 (+11.2); the
running winter 2026/27 is at +23.9 after eleven weeks. Averaged over the winter, the top
three all had below-normal reservoirs (−4 to −6 pp) and less snow than normal (−11 to −19 cm). Over the 11 complete winters since
2015/16, winters with below-normal reservoirs averaged +11.1 EUR/MWh, those with above-normal
reservoirs +3.4. A deficit alone was not enough, though: 2015/16 and 2016/17 had the largest
deficits (−8 and −9 pp) but only +5 EUR/MWh, because gas was cheap, while 2022/23 had full
reservoirs and still +8.8, because gas was expensive. The deficits matched the high-premium
winters, and the gas price decided how high the premium went.

**BQ2 – Which past years looked like this year?** (Figure 7.2) In the week of 7 Dec 2026 the
reservoirs were 15.6 pp below normal, snow depth 8.5 cm below and the last 13 weeks 23 mm drier.
The most similar winters were 2015/16 (followed by a premium of +6.3 EUR/MWh for the rest of the
winter), 2024/25 (+16.8) and 2017/18 (+5.8), against an average of +8.0 over all 12 winters. The
next two, 2025/26 (+23.5) and 2021/22 (+23.9), had the highest premiums of all. A similar
hydrological start was thus followed by anything from a slightly below-average to a very high
premium; gas, which is not part of the similarity, accounts for part of this spread.

![Figure 7.2: dashboard page 7, similar winters](figures/cropped/dashboard_p7.png)

*Figure 7.2: Dashboard page 7: similarity of past winters to this year and the premium that followed.*

**BQ3 – How do reservoirs compare with their 10-year range?** (Figure 7.3) In the same week the
Swiss reservoirs were 49 % full, below the lowest value of the previous ten years (53 %; mean
63 %). Valais (48 %, range 53–80 %) and Graubünden (45 %, range 56–79 %) were also below their
ranges; Ticino (40 %) and the rest of Switzerland (60 %) were inside their ranges but 19 and 4 pp
below the mean.

![Figure 7.3: dashboard page 8, reservoir band](figures/cropped/dashboard_p8.png)

*Figure 7.3: Dashboard page 8: Swiss reservoir fill vs. the 10-year range, and all regions vs. their 10-year mean.*

**BQ4 – How fast does precipitation reach the reservoirs?** (dashboard page 9) Precipitation
anomalies show up in reservoir storage in the same week (correlation 0.23–0.47, depending on
region and season) and fade within one to two weeks; no region shows a delayed peak. Valais in
summer is the exception (no significant correlation), consistent with its glacier- and
snowmelt-dominated inflow.

**BQ5 – Is the relationship stable from 2015 to 2026?** (Figure 7.4) On 37 rolling 3-year windows
the winter effect of reservoir fill on the premium is negative in 36 and significant in 22; it
ranged from about 0 to −1.08 EUR/MWh per pp. Snow is negative in 36 windows, but significant in
only 10 of them. Gas is positive in 29 windows, significant in 12, and close to zero or negative in
the latest windows. The
direction of the hydrology effect is stable; its size, and the role of gas, changed after the
energy crisis.

![Figure 7.4: dashboard page 10, stability](figures/cropped/dashboard_p10.png)

*Figure 7.4: Dashboard page 10: winter effects of reservoir fill, snow and gas on rolling 3-year windows, with 95 % band.*

*Note. Screenshot of 20 Dec 2026; it shows one window fewer than the text.*

### 7.4 Answer to Business and Research Questions
**RQ1 – How much does hydrology reduce the winter premium?** We estimate a weekly OLS model of the
premium on the national snow, precipitation and reservoir anomalies and the gas price, each
separately for summer and winter, with temperature, load, season and a 2022 dummy as controls, and
Newey–West standard errors with 4 lags (Newey & West, 1987). Weeks 2015-01-05 to 2026-12-07,
n = 623, R² = 0.42.

*Table 7.2: RQ1 winter effects on the premium.*

| Winter effect of 1 SD more … | on the premium (EUR/MWh) | 95 % CI | p |
|---|---:|---|---:|
| Snow depth anomaly | −2.17 | −3.27 to −1.06 | < 0.001 |
| Precipitation anomaly | +1.41 | −0.04 to +2.86 | 0.06 |
| Reservoir fill anomaly | −3.14 | −4.36 to −1.92 | < 0.001 |
| European gas price | +5.44 | +3.00 to +7.89 | < 0.001 |

![Figure 7.5: RQ1 winter and summer effects](../../analysis/charts/rq1_effects.png)

*Figure 7.5: RQ1 winter and summer effects.*

Reservoirs fuller by one standard deviation lower the winter premium by about 3.1 EUR/MWh and more
snow by about 2.2, while a gas price higher by one standard deviation raises it by about 5.4. Per
standard deviation gas moves the premium most, but hydrology as a block explains more of the
weekly variation (incremental adjusted R² 0.078 vs. 0.053 for gas). Out of sample (trained
2015–2023, tested on 154 weeks 2024–2026) the model's mean absolute error is 11.2 EUR/MWh, 9 %
lower than a seasonal benchmark. Hydrology keeps its sign in every robustness specification (2020
onward, without 2022, without 2021–2023, 13 lags). Gas depends on the neighbour: it raises the
premium over DE (+9.8) and FR (+11.7) and lowers it over IT-North (−5.2), which itself prices off
gas. The results are associations, not causal effects: high prices also lead operators to release
water, which lowers the fill (reverse causality), and the effects change over time (BQ5). Details
in Appendix A.4.

**RQ2 – Can weather anomalies forecast reservoir levels?** We forecast the national reservoir fill
anomaly 4, 13 and 26 weeks ahead with OLS on information known at the time: the current fill
anomaly and the snow, precipitation and temperature anomalies of the preceding weeks. Training
2015–2023, test 2024-01-01 to 2026-12-07 (154 weeks). Test error (MAE, pp of fill):

*Table 7.3: RQ2 forecast error on the test period.*

| Horizon | Normal year | Persistence | Reservoir only | Reservoir + weather | Gain vs. reservoir only | Gain vs. normal year |
|---:|---:|---:|---:|---:|---:|---:|
| 4 weeks | 7.0 | 3.0 | 3.1 | 2.8 | +10 % | +60 % |
| 13 weeks | 7.0 | 4.9 | 5.1 | 4.7 | +8 % | +33 % |
| 26 weeks | 7.0 | 5.4 | 6.0 | 4.9 | +18 % | +30 % |

![Figure 7.6: forecast vs. actual, 13 weeks ahead](../../analysis/charts/rq2_forecast_vs_actual.png)

*Figure 7.6: Reservoir fill, forecast vs. actual, 13 weeks ahead.*

Yes, but modestly. Three months ahead the forecast misses by about 4.7 pp, a third better than
assuming a normal year, and weather and snow add 8–18 % over the reservoir state alone. The
current fill carries most of the signal. Caveats: the test period covers only three melt seasons,
reservoir operation is also an economic decision the model ignores, and regions approximate
catchments. Regional results in Appendix A.4.

**RQ3–RQ5** are answered where the design decisions are described: RQ3 in §6.2 (grain-specific
facts, 8 consistency checks, all passed), RQ4 in §5.3 (78 % precision) and RQ5 in §3.3 (no drift
from the 15-minute switch).

**Synthesis.** Hydrology matters for the winter premium (RQ1), and its direction is stable over time
(BQ5). The current reservoir state carries most of the forecast signal (RQ2), and precipitation
reaches the reservoirs within one or two weeks (BQ4). For the coming winter this means: reservoirs
are below their 10-year range (BQ3), the most similar past winters were followed by anything from
slightly below-average to very high premiums (BQ2), and, as in past winters (BQ1), the gas price will decide how high.

---

## 8 Conclusions

### 8.1 Discussion of the Solution
**Advantages.** Fully serverless and scheduled, at about 1 USD per month. Every layer can be rebuilt
from the append-only Bronze layer. All infrastructure and logic is code in one repository (AWS Token Furnace, 2026), deployed
by one script. Quality problems are flagged, never silently removed.

**Disadvantages.** Lambda limits (15 minutes, 3 GB) already force batching in the MeteoSwiss
rebuild. There is no streaming, which day-ahead prices do not need but intraday data would. The
sandbox account has a lease and allows only SSO access, which complicates CI/CD, and the
dashboard refresh depends on a personal SSO session.

**Trade-offs.** Athena CTAS instead of Glue ETL: cheaper and simpler, but SQL only. Full Gold
rebuild instead of incremental loads: always consistent, slightly more compute. All stations
instead of a selection: more data and quality work, but no early guess about which regions matter,
and the regional analyses became possible.

### 8.2 Project Outcomes
- **A running data lake:** five public sources are ingested automatically by five Lambdas, and
  Silver and Gold are rebuilt daily. On 22 Dec 2026 the lake held 1.52 GB in 16,157 objects, about
  7.4 million Silver rows and weekly Gold tables back to 1991 (weather, snow) and 2015 (market).
- **Reliability in operation:** all 43 logged Gold builds passed the 8 checks, and two
  source changes (the SFOE host move and the 15-minute switch) were absorbed without losing data.
  One ENTSO-E outage on 8 Dec 2026 left a 10-hour gap in load and generation, which was closed
  with a manual re-fetch (Appendix A.6).
- **Research questions:** the model with hydrology, gas and controls explains 42 % of the
  weekly variation in the premium, and the hydrology effect keeps its direction (RQ1); reservoir levels can be forecast three months ahead a third better than a
  normal-year assumption (RQ2); grain-specific facts avoided aggregation errors (RQ3); 78 % of all
  quality flags are real errors (RQ4); the 15-minute switch caused no drift (RQ5).
- **BI questions:** all five are answered on dashboard pages backed by Gold tables and views.
- **Reproducibility:** every number in this report comes from code in the repository, and every
  change went through a pull request.

What we did not find: a causal effect (the models show associations), and a hidden lag between
precipitation and reservoirs (BQ4).

### 8.3 Future Work
- **Models:** a longer RQ2 test period; reservoir operation as an economic decision; cross-border
  flows and French nuclear availability as further drivers of the premium.
- **Data:** map stations to real catchments instead of cantons; add futures prices for Claudia's
  hedging decision.
- **Data quality (RQ4):** exempt zero from the persistence check for generation and prices; flag
  only the spike in the step check; measure recall; add a second reviewer.
- **Operations:** deployment with GitHub Actions and an OIDC role, budget alerts, automated tests.
- **What we would do differently:** agree on the dashboard tool and the layout of result tables
  early (we ended up with two sets of RQ1 tables), and write the report alongside the code.

### 8.4 GenAI Declaration
We used generative AI as a coding and writing assistant. **Claude Code** (Anthropic) generated and
debugged large parts of the pipeline code (ingestion Lambdas, Silver parsers, Gold SQL, analysis
scripts), wrote project documentation, and drafted parts of this report. **GitHub Copilot** was
used for code completion, documentation review, report cleanup, and rerunning verified analysis
scripts. All AI output was reviewed by a team member, run against the real AWS account, and checked
with Athena queries and the automatic Gold checks before it was merged; every change went through
a pull request. Responsibility for the content stays with the team.

---

## Bibliography
- AWS Token Furnace. (2026). *Energy_Data_Pipeline* [Source code]. GitHub. https://github.com/vonFlarx/Energy_Data_Pipeline
- AWS. (n.d.-a). *Amazon Athena user guide: Partitioning data; CREATE TABLE AS; pricing*. Retrieved December 2026, from https://docs.aws.amazon.com/athena/
- AWS. (n.d.-b). *AWS Lambda developer guide: Lambda quotas; asynchronous invocation*. Retrieved December 2026, from https://docs.aws.amazon.com/lambda/
- AWS. (n.d.-c). *Amazon EventBridge user guide: Creating rules that run on a schedule*. Retrieved December 2026, from https://docs.aws.amazon.com/eventbridge/
- AWS. (n.d.-d). *AWS Glue developer guide: AWS Glue Data Catalog*. Retrieved December 2026, from https://docs.aws.amazon.com/glue/
- AWS. (n.d.-e). *Amazon S3 user guide*. Retrieved December 2026, from https://docs.aws.amazon.com/s3/
- ENTSO-E. (2026). *Transparency Platform: day-ahead prices, actual load, generation per type, cross-border physical flows* [Data set]. https://transparency.entsoe.eu/
- ETH Zurich Energy Science Center. (2023). *Energy security in a net zero emissions future for Switzerland*. ETH Zurich.
- Few, S. (2006). *Information dashboard design*. O'Reilly.
- Hellwig, M., Schober, D., & Woll, O. (2020). Measuring market integration and estimating policy impacts on the Swiss electricity market. *Energy Economics, 86*, 104637. https://doi.org/10.1016/j.eneco.2019.104637
- Huisman, R., Michels, D., & Westgaard, S. (2015). Hydro reservoir levels and power price dynamics: Empirical insight on the nonlinear influence of fuel and emission cost on Nord Pool day-ahead electricity prices. *Journal of Energy and Development, 40*(1/2), 149–187.
- International Energy Agency. (2023). *Switzerland 2023*. IEA.
- Keles, D., Dehler-Holland, J., Densing, M., Panos, E., & Hack, F. (2020). Cross-border effects in interconnected electricity markets – an analysis of the Swiss electricity prices. *Energy Economics, 90*, 104802. https://doi.org/10.1016/j.eneco.2020.104802
- MeteoSwiss. (n.d.). *Open data documentation* [Data set]. https://opendata.swiss/
- Munzner, T. (2014). *Visualization analysis and design*. CRC Press.
- Newey, W. K., & West, K. D. (1987). A simple, positive semi-definite, heteroskedasticity and autocorrelation consistent covariance matrix. *Econometrica, 55*(3), 703–708.
- SFOE. (2026). *Weekly fill levels of Swiss storage reservoirs (ogd17)* [Data set]. https://www.bfe-ogd.ch/
- Shneiderman, B. (1996). The eyes have it: A task by data type taxonomy for information visualizations. *Proceedings of the IEEE Symposium on Visual Languages*, 336–343.
- SLF. (n.d.). *IMIS measurement data* [Data set]. EnviDat. https://doi.org/10.16904/envidat.406
- Tufte, E. R. (2001). *The visual display of quantitative information* (2nd ed.). Graphics Press.
- Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *Journal of the American Statistical Association, 22*(158), 209–212.
- World Bank. (n.d.). *Commodity price data ("Pink Sheet")* [Data set]. https://www.worldbank.org/en/research/commodity-markets

---

## Appendix A – Additional Material

### A.1 Access to the system
*Table A.1: Access data.*

| Item | Value |
|---|---|
| GitHub repository | https://github.com/vonFlarx/Energy_Data_Pipeline |
| AWS access portal | `https://hslu.awsapps.com/start` (IAM Identity Center) |
| AWS account, region | `DLDW_202616` (`353400075932`), `us-east-1` |
| S3 bucket | `swissenergy-dl-353400075932` (`raw/`, `clean/`, `gold/`, `athena-results/`) |
| Glue / Athena | database `swissenergy`, catalog `AwsDataCatalog`, workgroup `primary`, results location `s3://swissenergy-dl-353400075932/athena-results/` |
| Dashboard | `Swissenergy_Visualization.pbip` in the repository root; open in Power BI Desktop and refresh after `aws sso login` (setup: `docs/dashboard_connection.md`). Offline: `python scripts/export_gold.py` writes CSV files |
| User / password | The evaluator login is given in the report submitted via ILIAS. The team itself logs in via SSO; project rules forbid long-lived access keys. |

Quick check: `SELECT * FROM swissenergy.v_pipeline_status` lists every Silver and Gold table with
row count, first and last date and flagged rows.

### A.2 Example queries per layer
Run times and bytes scanned on 22 Dec 2026 (`docs/report/report_numbers.md`):

*Table A.2: Example queries per layer.*

| Layer | Query | Scanned |
|---|---|---:|
| Bronze | `aws s3 ls s3://swissenergy-dl-353400075932/raw/sfoe/dataset=reservoir_levels/ --recursive` | – |
| Silver | `SELECT zone, avg(price_eur_mwh) FROM swissenergy.entsoe_prices WHERE year = '2025' AND NOT qc_flag_range GROUP BY zone` | 0.29 MB |
| Gold | `SELECT w.hydro_year, avg(m.premium_vs_neighbours_eur_mwh) FROM swissenergy.gold_market_weekly m JOIN swissenergy.gold_dim_week w USING (week_start) WHERE w.is_winter GROUP BY w.hydro_year` | 0.02 MB |
| View | `SELECT week_start, premium_vs_neighbours_eur_mwh, fill_end_anom_pp_totalch, gas_eu_usd_mmbtu FROM swissenergy.v_weekly_wide WHERE week_start >= DATE '2025-10-01'` | 0.05 MB |
| Results | `SELECT * FROM swissenergy.gold_rq1_effects WHERE season = 'winter'` | < 0.01 MB |

The quality, completeness and duplicate-key queries of §5.3 are in `scripts/report_numbers.py`.

### A.3 Data quality measures (22 Dec 2026)
*Table A.3: Data quality measures.*

| Dimension | Measure | Result |
|---|---|---|
| Accuracy | Share of Silver rows flagged | MeteoSwiss 3.08 % (109,159 of 3.54 M), SLF 1.47 % (33,062 of 2.24 M), ENTSO-E generation 1.12 % (6,879, mostly flat gas generation), World Bank 0.90 %, SFOE 0.09 %, load 0.11 % (114, of which 65 are implausible values on 17 Nov and 5, 12 and 14 Dec 2026), prices 0.01 % |
| Accuracy | Precision of the flags (RQ4) | 78 % (95 % CI 74–83 %); range 100 %, persistence 60 %, step 44 % |
| Consistency | Duplicate natural keys in 7 Silver and 2 Gold tables | 0 in every table |
| Consistency | Gold build checks (8, fail the build if violated) | passed in all 43 builds logged 11 Nov – 20 Dec 2026 |
| Completeness | Complete weeks since 2015 without 168 Swiss price hours | 0; the latest partial week is 2026-12-21 |
| Completeness | Weeks since 2015 with missing premium or gas price | 0 of 625 |
| Completeness | Region-weeks since 2015 with missing reservoir fill | 2019-06-10 for Graubünden and Ticino, plus the two newest weeks (14 and 21 Dec 2026), not yet published, for all regions |
| Completeness | Region-weeks since 2015 with missing snow, precipitation or temperature anomaly | 0 of 624 complete weeks at the latest run |
| Timeliness | Days between newest data and run date | prices −1 (day-ahead), load and generation 0, SLF 0, MeteoSwiss 1, SFOE 8, World Bank 51 |

### A.4 RQ1 and RQ2 details
**RQ1 validation.** Incremental adjusted R² of the national model: hydrology 0.078, gas 0.053
(plain R² 0.083 and 0.054). In the regional model the 24 hydrology terms add 0.105 R² but only
0.083 adjusted R², so regional detail adds little beyond the national anomalies. Out of sample
(trained 2015–2023, tested 2024-01 → 2026-12, 154 weeks): MAE 11.2 EUR/MWh vs. 12.3 for the
seasonal benchmark (mean premium per calendar month), RMSE 14.5 vs. 16.0. Leaving out one year at a
time, the model beats the benchmark in 11 of 12 years (not in 2017); the error is largest in 2022
(14.0) and 2024–2026 (10–11). All robustness specifications with 95 % CI:
`analysis/rq1_results.md` and table `gold_rq1_effects`; validation: `analysis/rq1_validation.md`.
Charts: `analysis/charts/rq1_*.png`.

**RQ2 specification.** Target: reservoir fill anomaly h weeks ahead (pp vs. the 2000–2020 mean of
the same ISO week). OLS per region and horizon (h = 4, 13, 26), HAC standard errors with h lags.
Features at week t: current fill anomaly, snow depth anomaly (mean of 4 weeks), precipitation
anomaly (sum of 13 weeks), temperature anomaly (mean of 4 weeks), snow × season (sine and cosine
of the ISO week). Benchmarks: normal year (climatology), persistence, reservoir only.

**RQ2 by region** (gain of reservoir + weather over reservoir only, h = 4 / 13 / 26 weeks): Valais
0 / +8 / +16 %, Graubünden +9 / −2 / +7 %, Ticino +11 / +5 / −7 %, rest of Switzerland
+3 / +5 / +24 %. Against a normal year the weather model wins everywhere except Ticino at 26 weeks
(no gain). Training on 2000–2023 gives the same picture with slightly smaller gains (national
+9 / +4 / +13 %). Coefficients (national): the current fill anomaly carries most of the signal
(0.83 at 4 weeks, 0.49 at 26 weeks, p < 0.001); the snow anomaly is significant at 4 weeks
(+0.10 pp per cm, p = 0.002); accumulated precipitation only at 26 weeks (−0.043, p < 0.001);
temperature is not significant. Full results: `analysis/rq2_results.md`.

### A.5 RQ4 review method
Sample: 200 flagged values, stratified by table and check (MeteoSwiss 80, SLF 60, ENTSO-E 60),
each shown with the three values before and after. Each flag was judged `error` (the value is
wrong) or `valid` (false alarm); no row needed `unsure`. Precision = errors / (errors + valid),
weighted by the real number of flags per stratum in Silver; 95 % Wilson intervals. Team rule: a
snow depth that stays exactly the same (and not 0) for three weeks or more is a stuck sensor (36
rows). All 30 sampled generation flags were 0 MW of gas or wind generation, and all 7 sampled
price flags were zero prices in solar surpluses. Limitations: one reviewer, so no inter-rater
agreement; recall (errors the checks miss) was not measured. Data:
`docs/qc_review/qc_review_sample.csv`, results: `docs/qc_review/qc_review_results.md`.

### A.6 RQ5 failed runs and code changes
CloudWatch shows 8 Silver and 11 ENTSO-E errors between 20 Oct and 20 Dec 2026, none caused by the
switch: the Silver errors on 5 Nov were library and type errors during the Silver roll-out (fixed
the same day); the ENTSO-E errors (5 and 19 Nov, 8, 17 and 18 Dec) were server-side API failures.
On 17 and 18 Dec an automatic retry succeeded. On 8 Dec all three attempts failed (HTTP 599); the
next day's run recovered the prices, but its window starts one day back, so 10 hours of load and
generation (7 Dec, 14:00–23:00 UTC) stayed missing until we re-fetched that day by hand on 20 Dec
with the same ingestion Lambda and rebuilt Silver and Gold. Code changes, all made before the switch: resolution and duration per row,
resolution in the natural key, quality-check series per resolution, duration-weighted Gold means,
168-hour check. Full analysis: `analysis/rq5_results.md`.

### A.7 Table schemas and figures
Column lists of every Gold and result table: `docs/report/report_numbers.md`. Silver columns and
natural keys: `HANDOVER.md` §4. Figures: `docs/architecture/` (regenerate with
`python docs/architecture/make_diagrams.py`) and `analysis/charts/`. The
remaining dashboard pages:

| | |
|---|---|
| ![Dashboard page 2](figures/cropped/dashboard_p2.png) Page 2: Hydrology by region | ![Dashboard page 3](figures/cropped/dashboard_p3.png) Page 3: RQ1 drivers |
| ![Dashboard page 4](figures/cropped/dashboard_p4.png) Page 4: RQ1 robustness | ![Dashboard page 5](figures/cropped/dashboard_p5.png) Page 5: RQ2 forecast |
| ![Dashboard page 6](figures/cropped/dashboard_p6.png) Page 6: Data lake | ![Dashboard page 9](figures/cropped/dashboard_p9.png) Page 9: Rain to reservoir |

*Figure A.1: Dashboard pages 2–6 and 9.*

---

## Appendix B – Project Evaluation Grid
Primary chapter responsibility is balanced across the team. The introduction and conclusions are shared.

*Table B.1: Project evaluation grid.*

| Evaluation criteria | Max. points | Maximilian Scheider | Stefan Génevaux | Florian von Arx |
|---|---:|:---:|:---:|:---:|
| 1. Introduction | 5 | X | X | X |
| 2. Data Lake | 5 | | | X |
| 3. Data Ingestion | 5 | | | X |
| 4. Data Storage | 5 | X | | |
| 5. Data Transformation | 5 | | X | |
| 6. Data Warehouse | 5 | | X | |
| 7. Data Visualization | 5 | X | | |
| 8. Conclusions | 5 | X | X | X |

## Appendix C – Project Code Leads
*Table C.1: Code project leads.*

| Responsibility | Maximilian Scheider | Stefan Génevaux | Florian von Arx |
|---|:---:|:---:|:---:|
| Ingestion Lambdas, all five sources | | | X |
| Bronze → Silver transformation and quality checks | | | X |
| Gold layer and Athena views (SQL) | | X | |
| Deployment and backfill scripts | | | X |
| RQ1 model and robustness | X | X | X |
| RQ2 forecast and result tables | X | X | X |
| RQ4 quality review, RQ5 analysis, BQ2–BQ5 | X | X | |
| Power BI dashboard | | | X |
| Architecture diagrams | X | | X |
| Report | X | X | |
