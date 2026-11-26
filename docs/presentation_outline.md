# Presentation outline: Snow, Water and the Swiss Winter Premium

Draft for the final presentation (mid-December 2026). It runs about 15 minutes and
has 12 slides. Numbers come from the state of 2026-11-26. Before the final
version, rerun `python analysis/rq1_robustness_and_charts.py`,
`python analysis/rq2_reservoir_forecast.py` and `python scripts/publish_results.py`,
then copy the numbers from `analysis/rq1_results.md` and `analysis/rq2_results.md`.

| # | Slide | Message (one sentence) | Visual |
|---|---|---|---|
| 1 | Title | Snow, Water and the Swiss Winter Premium: a data lake on AWS. Team: Max, Stefan, Florian. | none |
| 2 | Question | Why does Swiss power cost more than its neighbours' in winter, and how much of that is hydrology and how much is gas? | `analysis/charts/rq1_premium_by_month.png` |
| 3 | Research questions | RQ1: drivers of the winter premium. RQ2: can early weather and snow forecast reservoir levels? RQ3: a medallion data lake as the base. RQ4: automated data quality. | short list |
| 4 | Data sources | 5 public sources: ENTSO-E (prices, load, generation), MeteoSwiss (~300 weather stations), SLF (snow, ~300 stations), SFOE (reservoirs per region), World Bank (gas). History back to 2015 for ENTSO-E and 1991 for weather and snow. | table |
| 5 | Architecture | Bronze → Silver → Gold on S3, Lambda and Athena, fully automated and scheduled daily, about 1 USD per month. | `docs/architecture/architecture.png` |
| 6 | Data quality (RQ4) | Every value is checked (range, step, persistence), flagged and never deleted. The Gold layer decides what to use, and 8 automatic checks guard each build. Example: negative snow depths down to −97 cm caught as sensor errors. | dashboard page "data lake" or a table from `v_pipeline_status` |
| 7 | Gold model | One weekly table per topic (ISO week, UTC). Prices are time-weighted, anomalies are per station against 1991–2020, then averaged per region. | small star-schema sketch |
| 8 | RQ1 result | In winter, reservoirs fuller by 1 SD lower the premium by about 3.3 €/MWh, snow by about 2.1 €/MWh, and a gas price higher by 1 SD raises it by about 5.9 €/MWh. The model explains 43% of the weekly variation. | `analysis/charts/rq1_effects.png`, `rq1_fill_vs_premium.png` |
| 9 | RQ1 robustness | Hydrology keeps its sign in every specification (2020+, without 2022, without 2021–23, against each neighbour). Gas depends on the neighbour: it raises the premium over DE and FR and lowers it over Italy, which itself runs on gas. | `analysis/charts/rq1_robustness.png` |
| 10 | RQ2 result | 13 weeks ahead, the national forecast misses by about 4.6 percentage points, a third better than a "normal year" (6.9 pp). Weather adds 8–19% over the reservoir state alone. | `analysis/charts/rq2_forecast_vs_actual.png`, `rq2_error_by_horizon.png` |
| 11 | Live demo | The Power BI dashboard on Athena: premium, hydrology per region, forecast vs. actual. | dashboard |
| 12 | Limitations and lessons | Correlation, not causation. Reservoir operation is also an economic decision. The test period is short. Regions approximate catchments by canton borders. Sources change without notice (SFOE moved its file in autumn 2026, and our stale-data warning caught it). | bullet list |

## Speaker split (suggestion)

- Florian: slides 1–5, the data lake.
- Stefan: slides 6–7 and 11, Gold and dashboard.
- Max: slides 8–10 and 12, results and limitations.

## Checklist for the last week

- [ ] Pipeline frozen: no deploys during the last 7 days before the presentation
- [ ] `aws sso login`, then rerun the analyses and `scripts/publish_results.py`, then refresh the dashboard
- [ ] Offline fallback: `python scripts/export_gold.py`, plus screenshots of every dashboard page in the slides
- [ ] After the presentation: decide whether to disable the EventBridge schedules
