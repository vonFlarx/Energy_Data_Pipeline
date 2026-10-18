# Swiss Energy Data Pipeline ⚡🇨🇭

An automated AWS-based data pipeline for ingesting, transforming, and analyzing Swiss energy generation, weather conditions, and day-ahead electricity prices. 

## 🏗️ Architecture

1. **Sources:** API/Static data extraction (ENTSO-E, Open-Meteo, SFOE).
2. **Scheduled Ingestion:** AWS EventBridge triggering AWS Lambda functions (Python).
3. **Data Lake (Raw):** AWS S3 bucket partitioned by `dt=YYYY-MM-DD`. Data stored in original XML/JSON.
4. **Processing:** Raw to clean Parquet conversion, UTC timestamp alignment.
5. **Curated Layer:** Joined price, weather, and generation data.
6. **Analytics Engine:** AWS Glue Data Catalog & Amazon Athena.
7. **Presentation:** PostgreSQL Star Schema & Tableau / Python Dashboards.

*Note: For the architecture slide, built components are marked in colour, planned parts in grey.*

## 📊 Data Sources

| Source | Type | Access | Limits & Format | Trigger Schedule |
| :--- | :--- | :--- | :--- | :--- |
| **ENTSO-E Transparency** | Dynamic | Security Token (API) | 400 req/min, XML | Daily (post-auction) + historical backfill |
| **Open-Meteo** | Dynamic | Free Tier (No Key) | API Limits apply, JSON | Daily forecast + historical backfill |
| **SFOE** | Static | Direct Download | CSV / Excel | One-off S3 upload |

*Note: German prices are included via the ENTSO-E API.*

## 🎯 Mid-Term Deliverables (Oct 29)

- [ ] **Request ENTSO-E API Token:** (Required immediately; manual email approval).
- [ ] **S3 Bucket Structure:** Prefixes `raw/entsoe/`, `raw/openmeteo/`, `raw/sfoe/` partitioned by date.
- [ ] **ENTSO-E Ingestion:** Python/Lambda script capturing CH/DE prices and CH generation (with historical backfill).
- [ ] **Open-Meteo Ingestion:** Capturing 3–5 Swiss locations (e.g., Valais, Lucerne Plateau, Jura).
- [ ] **Static SFOE Data:** CSV uploaded to S3.
- [ ] **Scheduled Run:** EventBridge or Cron logs showing automated, successful runs.
- [ ] **Glue Crawler & Athena:** Tables registered in Data Catalog with at least one successful Athena query (e.g., avg CH price by hour).
- [ ] **First Visual:** CH day-ahead price vs. solar radiation (Python/Tableau) for one month.
- [ ] **Data Profile:** Documentation of rows per source, time resolution, and % of missing data.

## 🚀 Future Roadmap & Nice-to-Haves

- Raw-to-clean Parquet transformation job for at least one source.
- Draft Star Schema (Hourly facts, dimensions: date, time, source type, location, weather).
- **15-Minute Resolution Switch (Nov 3):** Update pipeline logic to capture the market shift to 15-minute intervals.