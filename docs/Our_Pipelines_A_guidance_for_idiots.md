# Our Pipelines – A Guidance for Idiots 🧑‍🍳⚡

*Status: 5 November 2026 (updated after the cleaning step) · For anyone in or around the "Snow, Water and the Swiss Winter Premium" project. No technical knowledge required.*

---

## 1. The 30-second version

We want to answer one question: **why is electricity in Switzerland more expensive in winter, and how much of that comes from snow, rain and full or empty reservoirs?**

To answer it we need data from five different organisations. Collecting it by hand every day would be boring and error-prone. So we built **robots in the cloud** that:

1. go and **fetch** the data every day (or week, or month) by themselves,
2. **store** an untouched copy of everything they fetch,
3. **clean** it up into neat, consistent tables we can analyse.

These robots are called **pipelines**. Since 5 November 2026 they all run automatically, and they've already collected **everything since 2015**.

---

## 2. A kitchen analogy

Think of our project as a restaurant kitchen:

| Kitchen | Our project | Technical name (for when someone asks) |
|---|---|---|
| Delivery drivers who bring ingredients every morning | The robots that fetch data | AWS Lambda functions |
| The alarm clock that wakes the drivers up | The timetable that starts each robot | Amazon EventBridge schedules |
| The **pantry**: ingredients exactly as delivered, still in the box | The raw data, never changed | Bronze layer (`raw/`) |
| The **prep station**: washed, chopped, labelled | Cleaned, consistent tables | Silver layer (`clean/`) |
| The **plated dish** | Weekly summary tables for the analysis | Gold layer (`gold/`), *coming next* |
| The recipe book listing what's in the pantry | The catalogue of our tables | AWS Glue Data Catalog |
| Asking the kitchen a question ("how many tomatoes?") | Asking the data a question in SQL | Amazon Athena |

The golden rule of our pantry: **we never throw anything away and never change what was delivered.** If we make a mistake in the prep station, we can always go back to the original boxes and start again.

---

## 3. Where do the ingredients come from? (our 5 data sources)

| # | Source | What it tells us | Why we need it | How often our robot fetches it | History we have |
|---|---|---|---|---|---|
| 1 | **ENTSO-E** (European grid operators) | Electricity **prices** for Switzerland, Germany, France and Northern Italy; Swiss **electricity use**; Swiss **power production** by type (hydro, nuclear, solar, …) | Prices are what we want to explain. The neighbours show whether Switzerland is "more expensive than usual". | Every day, 15:00 UTC* | 2015 → today |
| 2 | **MeteoSwiss** (federal weather office) | Daily temperature, rain, snow depth, sunshine from **~300 weather stations** all over Switzerland | Rain and snow fill the reservoirs; cold drives demand. | Every day, 08:00 UTC | Since each station started measuring (some 100+ years) |
| 3 | **SLF** (Swiss snow and avalanche institute) | Daily **snow depth** and fresh snow from **~300 mountain stations** | Snow in the Alps is "stored water" that melts into the reservoirs in spring. | Every day, 07:00 UTC | Since the 1990s |
| 4 | **SFOE / BFE** (federal energy office) | How full the Swiss **reservoirs** are, every week, for Valais, Graubünden, Ticino and the rest of Switzerland | Full reservoirs = cheap winter power, empty ones = expensive. This is the heart of our question. | Every Thursday | 2000 → today |
| 5 | **World Bank "Pink Sheet"** | Monthly world prices for **gas, coal** and other commodities | Gas prices drive European electricity prices. We must "subtract" that effect to see the effect of water. | 5th of every month | 1960 → today |

\*UTC is world time. Swiss winter time is UTC + 1 hour, summer time UTC + 2 hours. So 15:00 UTC is 16:00 in Swiss winter.

**Why we took *all* stations instead of a few regions:** it costs almost nothing extra (see section 7), the data providers can easily handle it, and we don't have to guess today which regions will matter. Later we'll group the stations into the same four regions the reservoir data uses.

---

## 4. What happens every day, by itself

```
07:00  🏔️  Snow robot       → fetches the last 7 days of snow data
08:00  🌦️  Weather robot    → fetches yesterday's weather from ~300 stations
15:00  ⚡  Electricity robot → fetches yesterday's production and tomorrow's prices
15:30  🧹  Cleaning robot   → turns all new deliveries into clean tables
Thu    💧  Reservoir robot  → fetches the weekly reservoir levels
5th    🛢️  Gas price robot  → fetches the monthly commodity prices
```

Nobody has to press a button. If a robot fails (for example because a website is down), it **tries again automatically**, and the failure is written to a log so we can see it.

**Why fetch the last 7 days of snow every day?** Measurements are sometimes corrected afterwards. Overlap means we always have the latest version. The cleaning step makes sure nothing gets counted twice.

---

## 5. What we did so far (5 November 2026)

✅ **Moved to the team AWS account.** The old Learner Lab setup is retired. Everything now lives in the HSLU team account (`DLDW_202616`) in the US East region (`us-east-1`), the only region the account allows.

✅ **Built 5 delivery robots**, one per data source, and tested each one.

✅ **Set the alarm clocks**: all robots run on their own schedules (section 4).

✅ **Filled the pantry with history** (the "backfill"):
- electricity data from **2015 until today**, year by year,
- the **complete** weather and snow history of all stations,
- reservoir and gas data come with their full history every time anyway.

✅ **Built the cleaning robot for all five sources.** Every day at 15:30 UTC it turns the new deliveries into these clean tables:

| Table | What's in it | Rows | Since |
|---|---|---|---|
| `entsoe_prices` | Electricity price per hour or quarter-hour for CH, DE, FR, IT-North | ~806,000 | 2015 |
| `entsoe_load` | Swiss electricity consumption | ~104,000 | 2015 |
| `entsoe_generation` | Swiss production per type (hydro, nuclear, solar, …) | ~609,000 | 2015 |
| `meteoswiss_daily` | Temperature, rain, snow depth, sunshine, … per weather station and day | ~3.5 million | 1991 |
| `slf_snow_daily` | Snow depth and fresh snow per mountain station and day | ~2.2 million | 1991 |
| `sfoe_reservoirs` | How full the reservoirs are, per week and region | ~7,000 | 2000 |
| `worldbank_commodities` | Monthly prices of gas, coal, oil and 68 other commodities | ~51,000 | 1960 |
| `meteoswiss_stations`, `slf_stations` | Where each station is, and which **reservoir region** it belongs to | 300 + 307 | |

We start the weather and snow tables in **1991** because climate scientists compare against the 1991–2020 "normal". That's how we'll say "this winter had 30% less snow than normal". Older data is still in the pantry if we ever need it.

The **reservoir region** is the trick that makes everything fit together. The energy office reports reservoirs for four regions (Valais, Graubünden, Ticino, rest of Switzerland), so we put every weather and snow station into one of these four groups by its canton. Then we can compare, say, *snow in Valais* with *reservoir level in Valais*. (Six stations in Liechtenstein belong to no Swiss region and are left out of that grouping.)

✅ **Built an automatic quality check.** Suspicious values are **flagged, not deleted**. Examples: a price outside the allowed market range, or a sensor showing exactly the same number for days. The researcher decides what to do with them.

✅ **Rewrote the project documentation** (README, project template, guidelines) to match the new setup.

### Things we learned along the way
- **Switzerland moved to 15-minute electricity prices.** Our data shows the switch on 4 November 2026 (Germany and France switched on 1 October 2025). Our tables record for every row whether it's an hourly or a 15-minute value, so averages don't get distorted.
- **Germany's price zone changed in October 2018.** Before, Germany and Austria shared one price zone; now Germany and Luxembourg do. We collected both, so the history has no gap.
- **The European electricity data website is slow.** It sometimes takes 30 seconds per request and occasionally times out. Our robots wait and retry by themselves.
- **One open question:** for Germany, the data source publishes *two* price series side by side. Until we know exactly what the second one is, the analysis should use series 1.
- **The World Bank hides its updates behind new links.** Our gas price robot was downloading an old file that stopped in December 2024. It now looks up the current link every month, and we have prices up to October 2026.
- **The reservoir statistics moved.** In autumn 2026 the energy office started publishing the file at a new web address, and the old address stopped updating after 28 September. We noticed because our robot raises a warning when the data is more than 3 weeks old. On 26 November we switched to the new address, and the missing weeks are back.
- **Sensors make mistakes.** About 3% of weather rows have a quality flag. Most of them are snow depth sensors reporting *negative* snow, usually −1 or −2 cm (meaning "no snow"), sometimes nonsense like −97 cm. We keep these values with the flag; the analysis decides whether to treat them as zero or skip them.

---

## 6. What's next

| Step | What it means | Status |
|---|---|---|
| Cleaning robots for weather, snow, reservoirs and gas prices | Same as for electricity: tidy tables with quality flags | ✅ done |
| Gold layer: one weekly table | Joins price, weather, snow, reservoir and gas data week by week, per reservoir region. This is the "plated dish" the analysis eats. | ✅ done (Stefan) |
| RQ1: winter premium model | Statistics: how much of the winter price premium is explained by water vs. gas prices? Answer: both matter. Fuller reservoirs and more snow lower the premium, while expensive gas raises it. | ✅ done |
| RQ2: reservoir forecast | Can snow and rain help predict reservoir levels weeks ahead? Answer: yes, a little. Three months ahead the forecast misses by about 5 percentage points, a third better than assuming a "normal year". | ✅ done |
| Dashboard | Charts you can click through, reading our data straight from AWS (Power BI) | ⏳ next |
| Presentation | Mid-December 2026 | ⏳ |
| Automatic deployment from GitHub | Code changes go live automatically when merged, for the whole team | 🔜 |

---

## 7. What does it cost?

Our budget is **400 USD until the end of the year**. The pipelines cost about **1 USD per month**:

| Item | Cost per month |
|---|---|
| Storage (all data, < 1 GB today, +3 GB per year) | < 0.10 USD |
| Running the robots (a few minutes per day) | ~0.20 USD |
| Asking questions with Athena | < 0.50 USD |
| **Total** | **≈ 1 USD** |

**What would actually burn money** (we don't use any of these, and please ask before switching one on): permanently running servers or databases (e.g. a PostgreSQL database), big data-processing jobs (Glue ETL/Spark), notebook servers that run all day.

⚠️ **Bigger risk than cost:** our AWS account is a so-called *sandbox* with a lease. When the lease ends, the platform may **wipe the account automatically**. Our code is safe on GitHub, and all data can be re-collected with one command, but we should find out the end date from the course admin.

---

## 8. "Where do I find…?"

| I want to… | Go to… |
|---|---|
| Log in to AWS | https://hslu.awsapps.com/start → account `DLDW_202616` → choose region **N. Virginia (us-east-1)** at the top right |
| See the stored files | AWS Console → **S3** → bucket `swissenergy-dl-353400075932` → `raw/` (pantry) or `clean/` (prep station) |
| See the robots | AWS Console → **Lambda** → functions starting with `swissenergy-` |
| Check if a robot ran / failed | Lambda → pick the function → **Monitor** → **View CloudWatch logs** |
| Look at the clean tables | AWS Console → **Athena** → database `swissenergy` → e.g. `SELECT * FROM entsoe_prices LIMIT 10` |
| Read the code | GitHub repo `Energy_Data_Pipeline`, folders `lambdas/` (robots) and `transformations/` (cleaning) |
| Read the technical details | `README.md`, `Project_template.md`, `project_guidelines.md` |

---

## 9. Mini dictionary

| Word | Meaning |
|---|---|
| **AWS** | Amazon Web Services: computers we rent in the cloud, paid by use. |
| **Pipeline** | A chain of automatic steps that moves data from A (a website) to B (our tables). |
| **Lambda** | A small program in the cloud that runs only when needed. Our "delivery robots". |
| **S3 / bucket** | Cloud storage, like a giant shared drive. Our bucket is the pantry and the prep station. |
| **Bronze / Silver / Gold** | Raw → cleaned → summarised. Also called the *medallion* architecture. |
| **Backfill** | Fetching the past once, so we don't start with an empty pantry. |
| **API** | The "service counter" of a website where programs (instead of people) can ask for data. |
| **API token** | A personal password for such a counter. Ours for ENTSO-E is kept secret and never put on GitHub. |
| **Athena / SQL** | A way to ask questions of our tables, e.g. "average Swiss price per winter". |
| **UTC** | World time without daylight saving. We store everything in UTC so the clock change in spring/autumn doesn't create missing or double hours. |
| **QC flag** | A "⚠️ check me" sticker on a suspicious value. The value is kept, just marked. |
| **Day-ahead price** | The electricity price set today for each hour (now each quarter-hour) of tomorrow. |
| **Winter premium** | How much more expensive Swiss electricity is in winter compared to summer or to neighbouring countries. |
