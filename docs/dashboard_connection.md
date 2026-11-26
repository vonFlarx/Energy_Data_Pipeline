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

Relationships: `week_start` links `v_weekly_wide`, `gold_hydro_weekly` and
`gold_dim_week`. `gold_rq2_predictions.target_week` links to `gold_dim_week.week_start`.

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

1. Install the **Amazon Athena ODBC driver 2.x (64-bit)** from the AWS documentation
   page "Athena ODBC 2.x" (Windows .msi).
2. Windows → *ODBC Data Sources (64-bit)* → *User DSN* → *Add* → *Amazon Athena ODBC (x64)*:
   - Data source name: `swissenergy`
   - Region, Catalog, Database, Workgroup, Output location: see the table above
   - *Authentication options*: **Default Credentials**. This uses the `aws sso login`
     session of your default profile. If your driver version offers
     **Browser SSO OIDC** (IAM Identity Center), that works too, with start URL
     `https://hslu.awsapps.com/start`, region `us-east-1`, and it opens the browser itself.
   - *Test* must say "Success".
3. Power BI Desktop → *Get data* → **Amazon Athena** → DSN `swissenergy`,
   mode **Import**, authentication "Use Data Source Configuration".
4. Tick the tables and views listed above → *Load*.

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
