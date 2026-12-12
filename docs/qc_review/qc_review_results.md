# RQ4: precision of the QC checks on manually reviewed flags

200 of 200 sampled flags reviewed (`docs/qc_review/qc_review_sample.csv`). Precision = error / (error + valid); `unsure` excluded. 95 % Wilson interval.

| Group | Reviewed | Error | Valid | Unsure | Precision | 95 % interval |
|---|---:|---:|---:|---:|---:|---|
| All | 200 | 129 | 71 | 0 | 64% | 58%-71% |
| check: range | 52 | 52 | 0 | 0 | 100% | 93%-100% |
| check: step | 56 | 25 | 31 | 0 | 45% | 32%-58% |
| check: persistence | 92 | 52 | 40 | 0 | 57% | 46%-66% |
| table: meteoswiss_daily | 80 | 62 | 18 | 0 | 78% | 67%-85% |
| table: slf_snow_daily | 60 | 55 | 5 | 0 | 92% | 82%-96% |
| table: entsoe_prices | 15 | 0 | 15 | 0 | 0% | 0%-20% |
| table: entsoe_load | 15 | 12 | 3 | 0 | 80% | 55%-93% |
| table: entsoe_generation | 30 | 0 | 30 | 0 | 0% | 0%-11% |
| entsoe_generation / persistence | 30 | 0 | 30 | 0 | 0% | 0%-11% |
| entsoe_load / persistence | 5 | 5 | 0 | 0 | 100% | 57%-100% |
| entsoe_load / range | 5 | 5 | 0 | 0 | 100% | 57%-100% |
| entsoe_load / step | 5 | 2 | 3 | 0 | 40% | 12%-77% |
| entsoe_prices / persistence | 7 | 0 | 7 | 0 | 0% | 0%-35% |
| entsoe_prices / step | 8 | 0 | 8 | 0 | 0% | 0%-32% |
| meteoswiss_daily / persistence | 26 | 23 | 3 | 0 | 88% | 71%-96% |
| meteoswiss_daily / range | 27 | 27 | 0 | 0 | 100% | 88%-100% |
| meteoswiss_daily / step | 27 | 12 | 15 | 0 | 44% | 28%-63% |
| slf_snow_daily / persistence | 24 | 24 | 0 | 0 | 100% | 86%-100% |
| slf_snow_daily / range | 20 | 20 | 0 | 0 | 100% | 84%-100% |
| slf_snow_daily / step | 16 | 11 | 5 | 0 | 69% | 44%-86% |

## Precision for the whole lake (weighted by the number of flags per table x check)

| Group | Flags in Silver | Precision | 95 % interval |
|---|---:|---:|---|
| All | 35,418 | 78% | 74%-83% |
| check: range | 16,264 | 100% | 92%-100% |
| check: step | 451 | 44% | 29%-59% |
| check: persistence | 18,703 | 60% | 55%-66% |
