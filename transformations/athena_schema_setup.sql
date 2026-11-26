-- ==========================================================================
-- Athena views on top of Gold (Task 3.1 follow-up, input for RQ1, RQ2, Tableau)
-- ==========================================================================
--
-- Views (Glue database swissenergy, no data of their own)
--     v_hydro_regional_wide  one row per week since 1990-12-31: the main
--                            gold_hydro_weekly columns side by side per
--                            region, suffix _wallis, _graubuenden, _tessin,
--                            _uebrigch, _totalch
--     v_weekly_wide          one row per complete week since 2015-01-05
--                            (the first full ENTSO-E week): gold_dim_week +
--                            gold_market_weekly + v_hydro_regional_wide,
--                            plus is_2022. Input of RQ1.
--     v_rq2_reservoir        one row per week and region: reservoir target,
--                            weather and snow features, calendar fields.
--                            Input of RQ2 (lags are built in Python).
--     v_pipeline_status      one row per Silver/Gold table: rows, first and
--                            last date, QC-flagged rows (dashboard page
--                            on the data lake itself)
--
-- Rules
-- * Views only reshape Gold, they add no new aggregation or QC rules
--   (see silver_to_gold.sql for those).
-- * is_2022 = the week's Thursday falls in calendar year 2022 (ISO
--   convention, same as gold_dim_week.month_start).
-- * Regional and national (TotalCH) anomalies are separate columns, so
--   models can use either set without mixing them.
--
-- How to run
-- Run by the Gold Lambda (transformations/silver_to_gold.py) after every
-- Gold rebuild. CREATE OR REPLACE keeps it idempotent, and recreating the
-- views keeps them in step when a Gold table gets new columns (Athena marks
-- such views stale). Comment lines never contain a semicolon (the runner
-- splits on it).


-- --------------------------------------------------------------------------
-- v_hydro_regional_wide
-- --------------------------------------------------------------------------
CREATE OR REPLACE VIEW swissenergy.v_hydro_regional_wide AS
SELECT week_start,
       -- temperature (°C)
       max(IF(region = 'Wallis',      temp_mean_c))         AS temp_mean_c_wallis,
       max(IF(region = 'Graubuenden', temp_mean_c))         AS temp_mean_c_graubuenden,
       max(IF(region = 'Tessin',      temp_mean_c))         AS temp_mean_c_tessin,
       max(IF(region = 'UebrigCH',    temp_mean_c))         AS temp_mean_c_uebrigch,
       max(IF(region = 'TotalCH',     temp_mean_c))         AS temp_mean_c_totalch,
       max(IF(region = 'Wallis',      temp_anom_c))         AS temp_anom_c_wallis,
       max(IF(region = 'Graubuenden', temp_anom_c))         AS temp_anom_c_graubuenden,
       max(IF(region = 'Tessin',      temp_anom_c))         AS temp_anom_c_tessin,
       max(IF(region = 'UebrigCH',    temp_anom_c))         AS temp_anom_c_uebrigch,
       max(IF(region = 'TotalCH',     temp_anom_c))         AS temp_anom_c_totalch,
       -- precipitation (mm per week)
       max(IF(region = 'Wallis',      precip_mm))           AS precip_mm_wallis,
       max(IF(region = 'Graubuenden', precip_mm))           AS precip_mm_graubuenden,
       max(IF(region = 'Tessin',      precip_mm))           AS precip_mm_tessin,
       max(IF(region = 'UebrigCH',    precip_mm))           AS precip_mm_uebrigch,
       max(IF(region = 'TotalCH',     precip_mm))           AS precip_mm_totalch,
       max(IF(region = 'Wallis',      precip_anom_mm))      AS precip_anom_mm_wallis,
       max(IF(region = 'Graubuenden', precip_anom_mm))      AS precip_anom_mm_graubuenden,
       max(IF(region = 'Tessin',      precip_anom_mm))      AS precip_anom_mm_tessin,
       max(IF(region = 'UebrigCH',    precip_anom_mm))      AS precip_anom_mm_uebrigch,
       max(IF(region = 'TotalCH',     precip_anom_mm))      AS precip_anom_mm_totalch,
       -- snow depth (cm, weekly mean)
       max(IF(region = 'Wallis',      snow_depth_cm))       AS snow_depth_cm_wallis,
       max(IF(region = 'Graubuenden', snow_depth_cm))       AS snow_depth_cm_graubuenden,
       max(IF(region = 'Tessin',      snow_depth_cm))       AS snow_depth_cm_tessin,
       max(IF(region = 'UebrigCH',    snow_depth_cm))       AS snow_depth_cm_uebrigch,
       max(IF(region = 'TotalCH',     snow_depth_cm))       AS snow_depth_cm_totalch,
       max(IF(region = 'Wallis',      snow_depth_anom_cm))  AS snow_depth_anom_cm_wallis,
       max(IF(region = 'Graubuenden', snow_depth_anom_cm))  AS snow_depth_anom_cm_graubuenden,
       max(IF(region = 'Tessin',      snow_depth_anom_cm))  AS snow_depth_anom_cm_tessin,
       max(IF(region = 'UebrigCH',    snow_depth_anom_cm))  AS snow_depth_anom_cm_uebrigch,
       max(IF(region = 'TotalCH',     snow_depth_anom_cm))  AS snow_depth_anom_cm_totalch,
       -- new snow (cm per week)
       max(IF(region = 'Wallis',      new_snow_cm))         AS new_snow_cm_wallis,
       max(IF(region = 'Graubuenden', new_snow_cm))         AS new_snow_cm_graubuenden,
       max(IF(region = 'Tessin',      new_snow_cm))         AS new_snow_cm_tessin,
       max(IF(region = 'UebrigCH',    new_snow_cm))         AS new_snow_cm_uebrigch,
       max(IF(region = 'TotalCH',     new_snow_cm))         AS new_snow_cm_totalch,
       max(IF(region = 'Wallis',      new_snow_anom_cm))    AS new_snow_anom_cm_wallis,
       max(IF(region = 'Graubuenden', new_snow_anom_cm))    AS new_snow_anom_cm_graubuenden,
       max(IF(region = 'Tessin',      new_snow_anom_cm))    AS new_snow_anom_cm_tessin,
       max(IF(region = 'UebrigCH',    new_snow_anom_cm))    AS new_snow_anom_cm_uebrigch,
       max(IF(region = 'TotalCH',     new_snow_anom_cm))    AS new_snow_anom_cm_totalch,
       -- reservoirs (end-of-week fill level, %, and anomaly vs. 2000-2020, pp)
       max(IF(region = 'Wallis',      fill_end_pct))        AS fill_end_pct_wallis,
       max(IF(region = 'Graubuenden', fill_end_pct))        AS fill_end_pct_graubuenden,
       max(IF(region = 'Tessin',      fill_end_pct))        AS fill_end_pct_tessin,
       max(IF(region = 'UebrigCH',    fill_end_pct))        AS fill_end_pct_uebrigch,
       max(IF(region = 'TotalCH',     fill_end_pct))        AS fill_end_pct_totalch,
       max(IF(region = 'Wallis',      fill_end_anom_pp))    AS fill_end_anom_pp_wallis,
       max(IF(region = 'Graubuenden', fill_end_anom_pp))    AS fill_end_anom_pp_graubuenden,
       max(IF(region = 'Tessin',      fill_end_anom_pp))    AS fill_end_anom_pp_tessin,
       max(IF(region = 'UebrigCH',    fill_end_anom_pp))    AS fill_end_anom_pp_uebrigch,
       max(IF(region = 'TotalCH',     fill_end_anom_pp))    AS fill_end_anom_pp_totalch,
       -- reservoirs (weekly change of stored energy, GWh)
       max(IF(region = 'Wallis',      stored_change_gwh))   AS stored_change_gwh_wallis,
       max(IF(region = 'Graubuenden', stored_change_gwh))   AS stored_change_gwh_graubuenden,
       max(IF(region = 'Tessin',      stored_change_gwh))   AS stored_change_gwh_tessin,
       max(IF(region = 'UebrigCH',    stored_change_gwh))   AS stored_change_gwh_uebrigch,
       max(IF(region = 'TotalCH',     stored_change_gwh))   AS stored_change_gwh_totalch
FROM swissenergy.gold_hydro_weekly
GROUP BY week_start;


-- --------------------------------------------------------------------------
-- v_weekly_wide
-- --------------------------------------------------------------------------
CREATE OR REPLACE VIEW swissenergy.v_weekly_wide AS
-- h.* brings week_start (first column) and all regional hydro columns. Trino
-- has no SELECT * EXCEPT, so week_start is not selected again from w.
-- gold_hydro_weekly is a full week x region grid, so the inner join loses no week.
SELECT h.*,
       w.iso_year,
       w.iso_week,
       w.month_start,
       w.hydro_year,
       w.is_winter,
       year(w.month_start) = 2022                          AS is_2022,
       m.price_ch_eur_mwh,
       m.price_de_eur_mwh,
       m.price_fr_eur_mwh,
       m.price_it_nord_eur_mwh,
       m.premium_vs_de_eur_mwh,
       m.premium_vs_fr_eur_mwh,
       m.premium_vs_it_nord_eur_mwh,
       m.premium_vs_neighbours_eur_mwh,
       m.ch_price_hours,
       m.load_mean_mw,
       m.load_mwh,
       m.gen_total_mwh,
       m.gen_hydro_reservoir_mwh,
       m.gen_hydro_ror_mwh,
       m.gen_hydro_pumped_mwh,
       m.gen_nuclear_mwh,
       m.gen_solar_mwh,
       m.gen_wind_mwh,
       m.gen_fossil_gas_mwh,
       m.gen_other_mwh,
       m.pump_consumption_mwh,
       m.gas_eu_usd_mmbtu,
       m.gas_month
FROM swissenergy.gold_dim_week w
JOIN swissenergy.gold_market_weekly m ON m.week_start = w.week_start
JOIN swissenergy.v_hydro_regional_wide h ON h.week_start = w.week_start
WHERE w.is_complete
  AND w.week_start >= DATE '2015-01-05';


-- --------------------------------------------------------------------------
-- v_rq2_reservoir
-- --------------------------------------------------------------------------
CREATE OR REPLACE VIEW swissenergy.v_rq2_reservoir AS
SELECT h.week_start,
       h.region,
       w.iso_year,
       w.iso_week,
       w.hydro_year,
       w.is_winter,
       w.is_complete,
       h.stored_end_gwh,
       h.stored_change_gwh,
       h.capacity_gwh,
       h.fill_end_pct,
       h.fill_end_anom_pp,
       h.temp_mean_c,
       h.temp_anom_c,
       h.precip_mm,
       h.precip_anom_mm,
       h.snow_depth_cm,
       h.snow_depth_anom_cm,
       h.new_snow_cm,
       h.new_snow_anom_cm,
       h.n_stations_temp,
       h.n_stations_precip,
       h.n_stations_snow
FROM swissenergy.gold_hydro_weekly h
JOIN swissenergy.gold_dim_week w ON w.week_start = h.week_start;


-- --------------------------------------------------------------------------
-- v_pipeline_status
-- --------------------------------------------------------------------------
CREATE OR REPLACE VIEW swissenergy.v_pipeline_status AS
SELECT 'entsoe_prices' AS table_name, 'silver' AS layer, count(*) AS row_count,
       CAST(min(timestamp_utc) AS varchar) AS first_date, CAST(max(timestamp_utc) AS varchar) AS last_date,
       count_if(qc_flag_any) AS qc_flagged_rows FROM swissenergy.entsoe_prices
UNION ALL
SELECT 'entsoe_load', 'silver', count(*), CAST(min(timestamp_utc) AS varchar),
       CAST(max(timestamp_utc) AS varchar), count_if(qc_flag_any) FROM swissenergy.entsoe_load
UNION ALL
SELECT 'entsoe_generation', 'silver', count(*), CAST(min(timestamp_utc) AS varchar),
       CAST(max(timestamp_utc) AS varchar), count_if(qc_flag_any) FROM swissenergy.entsoe_generation
UNION ALL
SELECT 'meteoswiss_daily', 'silver', count(*), CAST(min("date") AS varchar),
       CAST(max("date") AS varchar), count_if(qc_flag_any) FROM swissenergy.meteoswiss_daily
UNION ALL
SELECT 'slf_snow_daily', 'silver', count(*), CAST(min("date") AS varchar),
       CAST(max("date") AS varchar), count_if(qc_flag_any) FROM swissenergy.slf_snow_daily
UNION ALL
SELECT 'sfoe_reservoirs', 'silver', count(*), CAST(min(week_date) AS varchar),
       CAST(max(week_date) AS varchar), count_if(qc_flag_any) FROM swissenergy.sfoe_reservoirs
UNION ALL
SELECT 'worldbank_commodities', 'silver', count(*), CAST(min("month") AS varchar),
       CAST(max("month") AS varchar), count_if(qc_flag_any) FROM swissenergy.worldbank_commodities
UNION ALL
SELECT 'gold_market_weekly', 'gold', count(*), CAST(min(week_start) AS varchar),
       CAST(max(week_start) AS varchar), CAST(NULL AS bigint) FROM swissenergy.gold_market_weekly
UNION ALL
SELECT 'gold_hydro_weekly', 'gold', count(*), CAST(min(week_start) AS varchar),
       CAST(max(week_start) AS varchar), CAST(NULL AS bigint) FROM swissenergy.gold_hydro_weekly;
