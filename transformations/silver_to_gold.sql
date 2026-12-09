-- ==========================================================================
-- Silver -> Gold: weekly tables for RQ1 (winter premium) and RQ2 (reservoirs)
-- Task 3.1, RQ3. Athena (engine v3) CTAS into s3://swissenergy-dl-353400075932/gold/
-- ==========================================================================
--
-- Tables (Glue database swissenergy, Parquet, no partitions: all are small)
--     gold_dim_week        one row per ISO week (UTC, Monday start) since 1990-12-31
--                          week_start, week_end, iso_year, iso_week, month_start,
--                          is_winter, hydro_year, is_complete
--     gold_market_weekly   one row per week since 2014-12-29 (first ENTSO-E week)
--                          day-ahead prices CH/DE/FR/IT_NORD, Swiss premium,
--                          CH load, CH generation per type, European gas price
--     gold_hydro_weekly    one row per week and sfoe_region since 1990-12-31
--                          (Wallis, Graubuenden, Tessin, UebrigCH, TotalCH)
--                          temperature, precipitation, snow depth, new snow
--                          (+ anomalies vs. 1991-2020), reservoir storage
--
-- Rules
-- * Week = ISO week in UTC, Monday 00:00 to Monday 00:00. week_start is the key
--   of every table. Join facts through gold_dim_week.
-- * Energy data: duration-weighted means sum(value * duration_minutes) /
--   sum(duration_minutes), never row counts. Energy MWh = MW * duration / 60.
-- * ENTSO-E overlaps: where one market hour has several resolutions (PT60M and
--   PT15M), the finest resolution wins. DE_AT_LU (until 2018-09) and DE_LU
--   (from 2018-10) form one continuous market "DE". Prices use sequence = 1
--   only (sequence 2 is unidentified, see HANDOVER.md).
-- * QC: Silver flags, Gold decides. A value is used unless its own column is
--   flagged (qc_flag_range on narrow tables, its entry in qc_detail on wide
--   tables). Exceptions, documented in HANDOVER.md:
--     - prices, load, generation: only range-flagged values are excluded,
--       because steps and flat stretches are real market behaviour
--     - snow depth -3..0 cm is sensor noise and counts as 0 cm, lower values
--       are excluded (they are range-flagged)
-- * Station data: a station-week needs at least 5 valid days per variable.
--   Weekly precipitation and new snow = mean daily value * 7 (gap-tolerant).
--   Regional values are plain means over the stations of the region. TotalCH
--   = all Swiss stations (Liechtenstein has no sfoe_region and is left out).
-- * Anomalies are computed per station first (station-week minus that
--   station's 1991-2020 mean for the same ISO week, week 53 uses week 52, at
--   least 10 reference years) and then averaged per region. The station mix
--   changes over the years (many IMIS stations start late 1990s), so models
--   should use the *_anom columns, not the absolute regional means.
-- * Reservoirs: SFOE week_date is the stock at Sunday 24:00 labelled with the
--   following Monday. Gold week W therefore takes the row dated week_start + 7
--   days as its end-of-week stock, and the row dated week_start as its start.
--   fill_pct anomalies use 2000-2020 (the SFOE series starts in 2000).
-- * Gas: World Bank "Natural gas, Europe" (TTF, nominal USD/mmbtu, monthly).
--   A week belongs to the month of its Thursday (ISO convention), and the
--   latest published month is carried forward (gas_month shows which month).
--
-- How to run
-- Athena runs one statement per query, so run the statements below in order
-- (DROP before each CTAS). CTAS refuses a non-empty location: before a
-- rebuild, empty the prefix, e.g. aws s3 rm --recursive
-- s3://swissenergy-dl-353400075932/gold/market_weekly/
-- Gold is fully rebuildable from Silver, deleting it loses nothing.
-- Pass s3://swissenergy-dl-353400075932/athena-results/ as output location.
--
-- Verify after a build
--   duplicates on the key must be 0, e.g.
--   SELECT week_start, region, count(*) FROM swissenergy.gold_hydro_weekly
--   GROUP BY 1, 2 HAVING count(*) > 1
--   ch_price_hours must be 168 on complete weeks since 2015


-- --------------------------------------------------------------------------
-- gold_dim_week
-- --------------------------------------------------------------------------
DROP TABLE IF EXISTS swissenergy.gold_dim_week;

CREATE TABLE swissenergy.gold_dim_week
WITH (format = 'PARQUET', write_compression = 'SNAPPY',
      external_location = 's3://swissenergy-dl-353400075932/gold/dim_week/')
AS
SELECT week_start,
       date_add('day', 6, week_start)                          AS week_end,
       year_of_week(week_start)                                AS iso_year,
       week_of_year(week_start)                                AS iso_week,
       -- the Thursday decides the month (and year) a week belongs to
       CAST(date_trunc('month', date_add('day', 3, week_start)) AS date) AS month_start,
       -- Swiss winter half-year (October to March), the season of the premium
       month(date_add('day', 3, week_start)) IN (10, 11, 12, 1, 2, 3) AS is_winter,
       -- hydrological year October to September, named by the year it ends
       year(date_add('day', 3, week_start))
         + IF(month(date_add('day', 3, week_start)) >= 10, 1, 0) AS hydro_year,
       -- as of the build: false for the running week
       date_add('day', 7, week_start) <= current_date          AS is_complete
-- sequence() yields timestamp(0) in Athena, which Parquet CTAS rejects: cast to date
FROM (SELECT CAST(d AS date) AS week_start
      FROM UNNEST(sequence(DATE '1990-12-31',
                           CAST(date_trunc('week', current_date) AS date),
                           INTERVAL '7' DAY)) AS t(d));

-- Glue catalog metadata (the table is recreated on every build, so set it here)
ALTER TABLE swissenergy.gold_dim_week SET TBLPROPERTIES (
    'comment' = 'Gold: week calendar dimension since 1990-12-31 (ISO week, UTC)',
    'owner' = 'SwissEnergy team HSLU DLDW (Max, Stefan, Florian)',
    'layer' = 'gold', 'grain' = 'one row per ISO week',
    'refresh' = 'full rebuild after every Silver run (swissenergy-silver-to-gold)',
    'source' = 'Silver tables in swissenergy, see transformations/silver_to_gold.sql');


-- --------------------------------------------------------------------------
-- gold_market_weekly
-- --------------------------------------------------------------------------
DROP TABLE IF EXISTS swissenergy.gold_market_weekly;

CREATE TABLE swissenergy.gold_market_weekly
WITH (format = 'PARQUET', write_compression = 'SNAPPY',
      external_location = 's3://swissenergy-dl-353400075932/gold/market_weekly/')
AS
WITH
-- prices: one value per market and hour, finest resolution wins
price_hour AS (
    SELECT IF(zone IN ('DE_LU', 'DE_AT_LU'), 'DE', zone)        AS market,
           date_trunc('hour', timestamp_utc)                    AS hour_utc,
           duration_minutes,
           sum(price_eur_mwh * duration_minutes)                AS value_x_min,
           sum(duration_minutes)                                AS minutes
    FROM swissenergy.entsoe_prices
    WHERE "sequence" = 1
      AND price_eur_mwh IS NOT NULL
      AND NOT qc_flag_range
    GROUP BY 1, 2, 3
),
price_week AS (
    SELECT CAST(date_trunc('week', hour_utc) AS date)           AS week_start,
           market,
           sum(value_x_min) / sum(minutes)                      AS price_eur_mwh,
           sum(minutes) / 60.0                                  AS hours
    FROM (SELECT *, row_number() OVER (PARTITION BY market, hour_utc
                                       ORDER BY duration_minutes) AS rn
          FROM price_hour)
    WHERE rn = 1
    GROUP BY 1, 2
),
prices AS (
    SELECT week_start,
           max(IF(market = 'CH', price_eur_mwh))                AS price_ch_eur_mwh,
           max(IF(market = 'DE', price_eur_mwh))                AS price_de_eur_mwh,
           max(IF(market = 'FR', price_eur_mwh))                AS price_fr_eur_mwh,
           max(IF(market = 'IT_NORD', price_eur_mwh))           AS price_it_nord_eur_mwh,
           max(IF(market = 'CH', hours))                        AS ch_price_hours
    FROM price_week
    GROUP BY 1
),
-- CH load: same overlap rule
load_hour AS (
    SELECT date_trunc('hour', timestamp_utc)                    AS hour_utc,
           duration_minutes,
           sum(load_mw * duration_minutes)                      AS value_x_min,
           sum(duration_minutes)                                AS minutes
    FROM swissenergy.entsoe_load
    WHERE zone = 'CH'
      AND load_mw IS NOT NULL
      AND NOT qc_flag_range
    GROUP BY 1, 2
),
load_week AS (
    SELECT CAST(date_trunc('week', hour_utc) AS date)           AS week_start,
           sum(value_x_min) / sum(minutes)                      AS load_mean_mw,
           sum(value_x_min) / 60.0                              AS load_mwh,
           sum(minutes) / 60.0                                  AS load_hours
    FROM (SELECT *, row_number() OVER (PARTITION BY hour_utc
                                       ORDER BY duration_minutes) AS rn
          FROM load_hour)
    WHERE rn = 1
    GROUP BY 1
),
-- CH generation per production type and direction: same overlap rule
gen_hour AS (
    SELECT psr_type,
           direction,
           date_trunc('hour', timestamp_utc)                    AS hour_utc,
           duration_minutes,
           sum(generation_mw * duration_minutes)                AS value_x_min
    FROM swissenergy.entsoe_generation
    WHERE zone = 'CH'
      AND generation_mw IS NOT NULL
      AND NOT qc_flag_range
    GROUP BY 1, 2, 3, 4
),
gen_typed AS (
    SELECT CAST(date_trunc('week', hour_utc) AS date)           AS week_start,
           psr_type,
           direction,
           sum(value_x_min) / 60.0                              AS mwh
    FROM (SELECT *, row_number() OVER (PARTITION BY psr_type, direction, hour_utc
                                       ORDER BY duration_minutes) AS rn
          FROM gen_hour)
    WHERE rn = 1
    GROUP BY 1, 2, 3
),
gen_week AS (
    SELECT week_start,
           sum(IF(direction = 'generation', mwh))                                  AS gen_total_mwh,
           sum(IF(direction = 'generation' AND psr_type = 'B12', mwh))             AS gen_hydro_reservoir_mwh,
           sum(IF(direction = 'generation' AND psr_type = 'B11', mwh))             AS gen_hydro_ror_mwh,
           sum(IF(direction = 'generation' AND psr_type = 'B10', mwh))             AS gen_hydro_pumped_mwh,
           sum(IF(direction = 'generation' AND psr_type = 'B14', mwh))             AS gen_nuclear_mwh,
           sum(IF(direction = 'generation' AND psr_type = 'B16', mwh))             AS gen_solar_mwh,
           sum(IF(direction = 'generation' AND psr_type IN ('B18', 'B19'), mwh))   AS gen_wind_mwh,
           sum(IF(direction = 'generation' AND psr_type = 'B04', mwh))             AS gen_fossil_gas_mwh,
           sum(IF(direction = 'generation' AND psr_type NOT IN
                  ('B04', 'B10', 'B11', 'B12', 'B14', 'B16', 'B18', 'B19'), mwh))  AS gen_other_mwh,
           sum(IF(direction = 'consumption', mwh))                                 AS pump_consumption_mwh
    FROM gen_typed
    GROUP BY 1
),
-- gas: latest published month up to the week's month, carried forward
gas_month AS (
    SELECT "month", price
    FROM swissenergy.worldbank_commodities
    WHERE commodity = 'Natural gas, Europe'
      AND price IS NOT NULL
      AND NOT qc_flag_range
),
gas_week AS (
    SELECT w.week_start,
           max_by(g.price, g."month")                           AS gas_eu_usd_mmbtu,
           max(g."month")                                       AS gas_month
    FROM swissenergy.gold_dim_week w
    JOIN gas_month g ON g."month" <= w.month_start
    GROUP BY 1
)
SELECT w.week_start,
       p.price_ch_eur_mwh,
       p.price_de_eur_mwh,
       p.price_fr_eur_mwh,
       p.price_it_nord_eur_mwh,
       p.price_ch_eur_mwh - p.price_de_eur_mwh                  AS premium_vs_de_eur_mwh,
       p.price_ch_eur_mwh - p.price_fr_eur_mwh                  AS premium_vs_fr_eur_mwh,
       p.price_ch_eur_mwh - p.price_it_nord_eur_mwh             AS premium_vs_it_nord_eur_mwh,
       -- CH minus the mean of the neighbours that have a price that week
       p.price_ch_eur_mwh
         - (coalesce(p.price_de_eur_mwh, 0) + coalesce(p.price_fr_eur_mwh, 0)
            + coalesce(p.price_it_nord_eur_mwh, 0))
           / nullif(IF(p.price_de_eur_mwh IS NULL, 0, 1) + IF(p.price_fr_eur_mwh IS NULL, 0, 1)
                    + IF(p.price_it_nord_eur_mwh IS NULL, 0, 1), 0)
                                                                AS premium_vs_neighbours_eur_mwh,
       p.ch_price_hours,
       l.load_mean_mw,
       l.load_mwh,
       l.load_hours,
       g.gen_total_mwh,
       g.gen_hydro_reservoir_mwh,
       g.gen_hydro_ror_mwh,
       g.gen_hydro_pumped_mwh,
       g.gen_nuclear_mwh,
       g.gen_solar_mwh,
       g.gen_wind_mwh,
       g.gen_fossil_gas_mwh,
       g.gen_other_mwh,
       g.pump_consumption_mwh,
       gw.gas_eu_usd_mmbtu,
       gw.gas_month
FROM swissenergy.gold_dim_week w
LEFT JOIN prices    p  ON p.week_start  = w.week_start
LEFT JOIN load_week l  ON l.week_start  = w.week_start
LEFT JOIN gen_week  g  ON g.week_start  = w.week_start
LEFT JOIN gas_week  gw ON gw.week_start = w.week_start
WHERE w.week_start >= DATE '2014-12-29';

-- Glue catalog metadata (the table is recreated on every build, so set it here)
ALTER TABLE swissenergy.gold_market_weekly SET TBLPROPERTIES (
    'comment' = 'Gold: weekly day-ahead prices CH/DE/FR/IT_NORD, Swiss premium, CH load and generation, gas',
    'owner' = 'SwissEnergy team HSLU DLDW (Max, Stefan, Florian)',
    'layer' = 'gold', 'grain' = 'one row per ISO week',
    'refresh' = 'full rebuild after every Silver run (swissenergy-silver-to-gold)',
    'source' = 'Silver tables in swissenergy, see transformations/silver_to_gold.sql');


-- --------------------------------------------------------------------------
-- gold_hydro_weekly
-- --------------------------------------------------------------------------
DROP TABLE IF EXISTS swissenergy.gold_hydro_weekly;

CREATE TABLE swissenergy.gold_hydro_weekly
WITH (format = 'PARQUET', write_compression = 'SNAPPY',
      external_location = 's3://swissenergy-dl-353400075932/gold/hydro_weekly/')
AS
WITH
-- one row per station and UTC day, flagged values removed (see Rules)
station_day AS (
    SELECT 'MCH:' || d.collection || ':' || d.station_abbr        AS station_id,
           s.sfoe_region,
           d."date",
           IF(strpos(coalesce(d.qc_detail, ''), 'temp_mean_c:') = 0, d.temp_mean_c) AS temp_mean_c,
           IF(strpos(coalesce(d.qc_detail, ''), 'precip_mm:') = 0, d.precip_mm)     AS precip_mm,
           CASE WHEN d.snow_depth_cm >= -3 AND d.snow_depth_cm < 0 THEN 0
                WHEN strpos(coalesce(d.qc_detail, ''), 'snow_depth_cm:') > 0 THEN NULL
                ELSE d.snow_depth_cm END                         AS snow_depth_cm,
           CAST(NULL AS double)                                  AS new_snow_cm
    FROM swissenergy.meteoswiss_daily d
    JOIN swissenergy.meteoswiss_stations s
      ON s.collection = d.collection AND s.station_abbr = d.station_abbr
    WHERE s.sfoe_region IS NOT NULL
    UNION ALL
    SELECT 'SLF:' || d.network || ':' || d.station_code          AS station_id,
           s.sfoe_region,
           d."date",
           CAST(NULL AS double)                                  AS temp_mean_c,
           CAST(NULL AS double)                                  AS precip_mm,
           CASE WHEN d.hs_cm >= -3 AND d.hs_cm < 0 THEN 0
                WHEN strpos(coalesce(d.qc_detail, ''), 'hs_cm:') > 0 THEN NULL
                ELSE d.hs_cm END                                 AS snow_depth_cm,
           IF(strpos(coalesce(d.qc_detail, ''), 'hn_1d_cm:') = 0, d.hn_1d_cm)       AS new_snow_cm
    FROM swissenergy.slf_snow_daily d
    JOIN swissenergy.slf_stations s
      ON s.network = d.network AND s.station_code = d.station_code
    WHERE s.sfoe_region IS NOT NULL
),
-- station-week: at least 5 valid days per variable
station_week AS (
    SELECT station_id,
           sfoe_region,
           CAST(date_trunc('week', "date") AS date)              AS week_start,
           IF(count(temp_mean_c) >= 5, avg(temp_mean_c))         AS temp_mean_c,
           IF(count(precip_mm) >= 5, avg(precip_mm) * 7)         AS precip_mm,
           IF(count(snow_depth_cm) >= 5, avg(snow_depth_cm))     AS snow_depth_cm,
           IF(count(new_snow_cm) >= 5, avg(new_snow_cm) * 7)     AS new_snow_cm
    FROM station_day
    GROUP BY 1, 2, 3
),
-- 1991-2020 climatology per station and ISO week (>= 10 reference years)
station_clim AS (
    SELECT station_id,
           least(week_of_year(week_start), 52)                   AS clim_week,
           IF(count(temp_mean_c) >= 10, avg(temp_mean_c))        AS temp_mean_c,
           IF(count(precip_mm) >= 10, avg(precip_mm))            AS precip_mm,
           IF(count(snow_depth_cm) >= 10, avg(snow_depth_cm))    AS snow_depth_cm,
           IF(count(new_snow_cm) >= 10, avg(new_snow_cm))        AS new_snow_cm
    FROM station_week
    WHERE year_of_week(week_start) BETWEEN 1991 AND 2020
    GROUP BY 1, 2
),
-- region-week: station values and station anomalies averaged, plus TotalCH
weather_week AS (
    SELECT r.region,
           sw.week_start,
           count(sw.temp_mean_c)                                 AS n_stations_temp,
           avg(sw.temp_mean_c)                                   AS temp_mean_c,
           avg(sw.temp_mean_c - c.temp_mean_c)                   AS temp_anom_c,
           count(sw.precip_mm)                                   AS n_stations_precip,
           avg(sw.precip_mm)                                     AS precip_mm,
           avg(sw.precip_mm - c.precip_mm)                       AS precip_anom_mm,
           count(sw.snow_depth_cm)                               AS n_stations_snow,
           avg(sw.snow_depth_cm)                                 AS snow_depth_cm,
           avg(sw.snow_depth_cm - c.snow_depth_cm)               AS snow_depth_anom_cm,
           count(sw.new_snow_cm)                                 AS n_stations_new_snow,
           avg(sw.new_snow_cm)                                   AS new_snow_cm,
           avg(sw.new_snow_cm - c.new_snow_cm)                   AS new_snow_anom_cm
    FROM station_week sw
    CROSS JOIN UNNEST(ARRAY[sw.sfoe_region, 'TotalCH']) AS r(region)
    LEFT JOIN station_clim c
      ON c.station_id = sw.station_id
     AND c.clim_week = least(week_of_year(sw.week_start), 52)
    GROUP BY 1, 2
),
-- reservoirs: the row dated Monday M is the end-of-week stock of week M - 7 days
reservoir AS (
    SELECT region,
           date_add('day', -7, CAST(date_trunc('week', week_date) AS date)) AS week_start,
           IF(strpos(coalesce(qc_detail, ''), 'stored_gwh:') = 0, stored_gwh) AS stored_gwh,
           capacity_gwh,
           IF(strpos(coalesce(qc_detail, ''), 'fill_pct:') = 0, fill_pct)     AS fill_pct
    FROM swissenergy.sfoe_reservoirs
),
reservoir_clim AS (
    SELECT region,
           least(week_of_year(week_start), 52)                   AS clim_week,
           avg(fill_pct)                                         AS fill_pct
    FROM reservoir
    WHERE year_of_week(week_start) BETWEEN 2000 AND 2020
    GROUP BY 1, 2
),
regions AS (
    SELECT region
    FROM UNNEST(ARRAY['Wallis', 'Graubuenden', 'Tessin', 'UebrigCH', 'TotalCH']) AS t(region)
)
SELECT w.week_start,
       rg.region,
       ww.n_stations_temp,
       ww.temp_mean_c,
       ww.temp_anom_c,
       ww.n_stations_precip,
       ww.precip_mm,
       ww.precip_anom_mm,
       ww.n_stations_snow,
       ww.snow_depth_cm,
       ww.snow_depth_anom_cm,
       ww.n_stations_new_snow,
       ww.new_snow_cm,
       ww.new_snow_anom_cm,
       re.stored_gwh                                             AS stored_end_gwh,
       re.stored_gwh - rs.stored_gwh                             AS stored_change_gwh,
       re.capacity_gwh,
       re.fill_pct                                               AS fill_end_pct,
       re.fill_pct - rc.fill_pct                                 AS fill_end_anom_pp
FROM swissenergy.gold_dim_week w
CROSS JOIN regions rg
LEFT JOIN weather_week ww
  ON ww.week_start = w.week_start AND ww.region = rg.region
LEFT JOIN reservoir re                      -- stock at the end of this week
  ON re.week_start = w.week_start AND re.region = rg.region
LEFT JOIN reservoir rs                      -- stock at the end of the previous week
  ON rs.week_start = date_add('day', -7, w.week_start) AND rs.region = rg.region
LEFT JOIN reservoir_clim rc
  ON rc.region = rg.region AND rc.clim_week = least(week_of_year(w.week_start), 52);

-- Glue catalog metadata (the table is recreated on every build, so set it here)
ALTER TABLE swissenergy.gold_hydro_weekly SET TBLPROPERTIES (
    'comment' = 'Gold: weekly temperature, precipitation, snow and reservoirs per SFOE region with anomalies',
    'owner' = 'SwissEnergy team HSLU DLDW (Max, Stefan, Florian)',
    'layer' = 'gold', 'grain' = 'one row per ISO week and region',
    'refresh' = 'full rebuild after every Silver run (swissenergy-silver-to-gold)',
    'source' = 'Silver tables in swissenergy, see transformations/silver_to_gold.sql');
