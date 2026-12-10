# Connecting a dashboard to the data lake (Power BI or Grafana)

The dashboard reads our **Gold layer** directly from AWS. Athena is the SQL
engine (like a Snowflake warehouse), and the Glue database `swissenergy` holds
the tables and views (like a Snowflake schema with data products). There is
nothing to copy by hand. A refresh in the dashboard runs SQL in Athena.

## What to connect to

| Setting | Value |
|---|---|
| Region | `us-east-1` |
| Catalog | `AwsDataCatalog` |
| Database | `swissenergy` |
| Workgroup | `primary` |
| Query result location | `s3://swissenergy-dl-353400075932/athena-results/` |

### Tables and views for the dashboard

| Object | Grain | Use |
|---|---|---|
| `v_weekly_wide` | 1 row per complete week since 2015 | Prices, Swiss premium, load, generation, gas, plus all hydro columns per region (`_wallis`, `_graubuenden`, `_tessin`, `_uebrigch`, `_totalch`) |
| `gold_hydro_weekly` | week × region since 1991 | Reservoirs, snow, precipitation and temperature with anomalies (long format, good for a region slicer) |
| `gold_dim_week` | week | Calendar: ISO week, month, winter flag, hydrological year |
| `gold_rq1_effects` | specification × driver × season | RQ1 effect sizes with 95% confidence intervals |
| `gold_rq2_predictions` | issue week × region × horizon | RQ2 forecasts vs. actual (test period 2024–2026) |
| `gold_rq2_scores` | model × region × horizon × training window | RQ2 forecast errors |
| `v_pipeline_status` | Silver/Gold table | Rows, first and last date, QC-flagged rows (page about the data lake itself) |
| `gold_bq2_analog_years` | past winter | BQ2: past winters ranked by similarity to this year, premium that followed |
| `gold_bq3_reservoir_band` | week × region since 2007 | BQ3: fill vs. min/mean/max of the same week in the previous 10 years |
| `gold_bq4_lag_profile` | region × season × lag | BQ4: correlation of precipitation anomaly with storage change L weeks later |
| `gold_bq5_rolling_effects` | 3-year window × driver | BQ5: RQ1 winter effects on rolling windows with 95% intervals |

Relationships: `gold_dim_week` (calendar) and `dim_region` (a small DAX table in the
dashboard model) are the hubs. `week_start` links `v_weekly_wide` and `gold_hydro_weekly`
to `gold_dim_week`, `gold_rq2_predictions.target_week` links to `gold_dim_week.week_start`,
and `region` links `gold_hydro_weekly`, `gold_rq2_predictions` and `gold_rq2_scores` to
`dim_region`. The `gold_bq*` tables stand alone.

The data and Gold refresh daily at about 15:31 UTC. The `gold_rq*` result tables
only change when someone runs `python scripts/publish_results.py`.

## Login

We have no AWS access keys, only the SSO login. Before you connect or refresh:

```
aws sso login
```

The session lasts several hours. When it expires, the refresh fails with a
credentials error: log in again and refresh.

## Option A: Power BI Desktop (recommended for the analysis story)

### Open the team dashboard

The finished dashboard is in the repo as a Power BI project:
`Swissenergy_Visualization.pbip` (report in `Swissenergy_Visualization.Report/`,
data model in `Swissenergy_Visualization.SemanticModel/`). Pages: 1 Winter premium,
2 Hydrology by region, 3 RQ1 drivers, 4 RQ1 robustness, 5 RQ2 forecast, 6 Data lake,
7 BQ2 Similar winters, 8 BQ3 Reservoir band, 9 BQ4 Rain to reservoir, 10 BQ5 Stability.

1. Install the **Amazon Athena ODBC driver 2.x (64-bit)** from the AWS documentation
   page "Athena ODBC 2.x" (Windows .msi). No data source (DSN) setup is needed: the
   connection string is stored in the project.
2. `aws sso login`
3. Open `Swissenergy_Visualization.pbip` in Power BI Desktop and click **Refresh**.
   The local data cache is not in git, so the first open shows empty visuals until
   the refresh has run (about a minute).

Edit the project in Power BI Desktop and save: it writes plain text files (TMDL for the
model, JSON for the pages), so changes show up in `git diff` and can be reviewed in a PR.
Do not commit `.pbi/cache.abf` or `.pbi/localSettings.json` (ignored in `.gitignore`).

### Connect a new report

Use the generic **ODBC** connector with a connection string. The built-in "Amazon Athena"
connector fails with driver 2.x ("We cannot convert the value null to type Record"),
and a DSN is not read reliably by Power BI ("Required connection parameter is missing:
AwsRegion").

1. Power BI Desktop → *Get data* → **ODBC** → Data source name (DSN): **(None)**.
2. *Advanced options* → *Connection string (non-credential properties)*:
   ```
   Driver={Amazon Athena ODBC (x64)};AwsRegion=us-east-1;Catalog=AwsDataCatalog;Schema=swissenergy;Workgroup=primary;S3OutputLocation=s3://swissenergy-dl-353400075932/athena-results/;AuthenticationType=Default Credentials
   ```
   *Default Credentials* uses the `aws sso login` session of your default profile.
   The output location is required: the `primary` workgroup has none set.
3. Credentials: *Default or Custom*, leave empty → *Connect*.
4. Navigator → `AwsDataCatalog` → `swissenergy` → tick the tables and views → *Load*.

Use **Import**, not DirectQuery: the data is tiny (a few thousand rows), visuals stay
fast, and Athena is queried only when you click *Refresh*.

## Option B: Grafana (good for a live time-series view)

Grafana has an official **Amazon Athena** data source plugin (`grafana-athena-datasource`).

1. Run Grafana locally, for example `docker run -p 3000:3000 -v %USERPROFILE%\.aws:/usr/share/grafana/.aws:ro grafana/grafana`,
   or with the Windows installer, then install the plugin
   (*Administration → Plugins → Amazon Athena*).
2. *Connections → Add data source → Amazon Athena*:
   - Authentication provider: **AWS SDK Default** (uses the `aws sso login` session)
   - Default region `us-east-1`, then Data source `AwsDataCatalog`, Database `swissenergy`,
     Workgroup `primary`, Output location as above.
3. Build panels with SQL, for example
   `SELECT week_start AS time, price_ch_eur_mwh, price_de_eur_mwh FROM v_weekly_wide ORDER BY 1`.

Grafana Cloud and Amazon Managed Grafana would need access keys or an extra AWS
setup that our sandbox account does not provide. Stay with local Grafana.

## Offline fallback

If the Wi-Fi or the login fails during the presentation:
`python scripts/export_gold.py` writes the same tables as CSV to `exports/`, and
Power BI can load them with *Get data → Text/CSV*.
