-- =====================================================================================
-- Section 5: Querying and Data Analysis
-- One block of queries per business question of section 1.2 of the report.
--
-- Run all of them (from the repository root) with:
--     .venv/bin/python sql/run_analysis.py
-- The results are written to results/analysis_results.txt
--
-- Every query starts with a line "-- @query <id> | <title>". run_analysis.py uses that
-- line to split the file, so keep it when editing.
--
-- Shared definitions used below
--   * Clean lap: is_accurate (valid time, not an in/out lap), not deleted by race control,
--     not under Safety Car / VSC / Red Flag, and not lap 1 (standing start).
--   * Pace index: lap time divided by the median clean dry lap of the same session.
--     1.000 = the median car of that session, 1.020 = 2% slower. It removes the effect
--     of circuit length, so laps from different circuits can be compared and averaged.
-- =====================================================================================


-- @query Q1a | Pace evolution 2024-2026 by session type (ROLLUP session category -> season)
-- Only circuits that appear in all three seasons, so the comparison is like for like.
-- Deltas are % vs the 2024 value of the same circuit and session type (negative = faster).
WITH clean AS (
    SELECT f.season, c.circuit_natural_key, s.session_category,
           f.lap_time_sec, f.sector1_time_sec, f.sector2_time_sec, f.sector3_time_sec, f.speed_st
    FROM fact_lap f
    JOIN dim_session      s  ON f.session_key      = s.session_key
    JOIN dim_circuit      c  ON f.circuit_key      = c.circuit_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    JOIN dim_weather      w  ON f.weather_key      = w.weather_key
    WHERE f.is_accurate
      AND NOT COALESCE(f.is_deleted, FALSE)
      AND NOT ts.is_neutralized
      AND f.lap_number > 1
      AND w.rain_label = 'Dry'
),
per_event AS (
    SELECT season, circuit_natural_key, session_category,
           MIN(lap_time_sec)        AS best_lap,
           MEDIAN(lap_time_sec)     AS median_lap,
           MEDIAN(sector1_time_sec) AS median_s1,
           MEDIAN(sector2_time_sec) AS median_s2,
           MEDIAN(sector3_time_sec) AS median_s3,
           MEDIAN(speed_st)         AS median_speed_trap
    FROM clean
    GROUP BY season, circuit_natural_key, session_category
),
common AS (
    SELECT circuit_natural_key, session_category
    FROM per_event
    GROUP BY circuit_natural_key, session_category
    HAVING COUNT(DISTINCT season) = (SELECT COUNT(DISTINCT season) FROM fact_lap)
),
with_delta AS (
    SELECT p.*,
           100 * (best_lap   / FIRST_VALUE(best_lap)   OVER w - 1) AS best_lap_delta_pct,
           100 * (median_lap / FIRST_VALUE(median_lap) OVER w - 1) AS median_lap_delta_pct,
           100 * (median_s1  / FIRST_VALUE(median_s1)  OVER w - 1) AS s1_delta_pct,
           100 * (median_s2  / FIRST_VALUE(median_s2)  OVER w - 1) AS s2_delta_pct,
           100 * (median_s3  / FIRST_VALUE(median_s3)  OVER w - 1) AS s3_delta_pct
    FROM per_event p
    JOIN common USING (circuit_natural_key, session_category)
    WINDOW w AS (PARTITION BY circuit_natural_key, session_category ORDER BY season)
)
SELECT
    CASE WHEN GROUPING(session_category) = 1 THEN 'All sessions' ELSE session_category END AS session_category,
    CASE WHEN GROUPING(season) = 1 THEN 'All seasons' ELSE CAST(season AS VARCHAR) END    AS season,
    COUNT(*)                              AS circuit_sessions,
    ROUND(AVG(best_lap_delta_pct), 2)     AS best_lap_vs_2024_pct,
    ROUND(AVG(median_lap_delta_pct), 2)   AS median_lap_vs_2024_pct,
    ROUND(AVG(s1_delta_pct), 2)           AS s1_vs_2024_pct,
    ROUND(AVG(s2_delta_pct), 2)           AS s2_vs_2024_pct,
    ROUND(AVG(s3_delta_pct), 2)           AS s3_vs_2024_pct,
    ROUND(AVG(median_speed_trap), 1)      AS median_speed_trap_kmh
FROM with_delta
GROUP BY ROLLUP (session_category, season)
ORDER BY GROUPING(session_category), session_category, GROUPING(season), season;


-- @query Q1b | Drill-down: fastest qualifying lap per circuit and season
-- Pivot of the best dry qualifying lap (Q, SQ/SS) per circuit. Empty cell = circuit not on
-- the calendar that season (or no dry qualifying laps).
WITH best_q AS (
    SELECT f.season, f.circuit_key, MIN(f.lap_time_sec) AS best_lap
    FROM fact_lap f
    JOIN dim_session      s  ON f.session_key      = s.session_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    JOIN dim_weather      w  ON f.weather_key      = w.weather_key
    WHERE s.session_category = 'Qualifying'
      AND f.is_accurate
      AND NOT COALESCE(f.is_deleted, FALSE)
      AND NOT ts.is_neutralized
      AND w.rain_label = 'Dry'
    GROUP BY f.season, f.circuit_key
)
SELECT
    c.event_name,
    ROUND(MAX(best_lap) FILTER (WHERE season = 2024), 3) AS best_q_2024,
    ROUND(MAX(best_lap) FILTER (WHERE season = 2025), 3) AS best_q_2025,
    ROUND(MAX(best_lap) FILTER (WHERE season = 2026), 3) AS best_q_2026,
    ROUND(MAX(best_lap) FILTER (WHERE season = 2025) - MAX(best_lap) FILTER (WHERE season = 2024), 3) AS diff_25_vs_24_sec,
    ROUND(MAX(best_lap) FILTER (WHERE season = 2026) - MAX(best_lap) FILTER (WHERE season = 2025), 3) AS diff_26_vs_25_sec
FROM best_q b
JOIN dim_circuit c ON b.circuit_key = c.circuit_key
GROUP BY c.event_name
ORDER BY diff_26_vs_25_sec DESC NULLS LAST;


-- @query Q2a | Tyre compounds: pace and degradation by track temperature and weather (GROUPING SETS)
-- Grain of the analysis = one race stint (driver + race + stint) with at least 5 clean laps.
--   avg_pace_index : average pace of the stint vs the session median (lower = faster)
--   deg_sec_per_lap: slope of lap time vs tyre age inside the stint, in seconds per lap.
--                    Fuel burn makes cars faster during a stint, so this is "net" degradation.
WITH race_laps AS (
    SELECT f.season, f.round_number, f.driver_key, f.stint_number,
           c.compound_code, w.track_temp_band, w.rain_label,
           f.tyre_life, f.lap_time_sec,
           f.lap_time_sec / MEDIAN(f.lap_time_sec) OVER (PARTITION BY f.season, f.round_number) AS pace_index
    FROM fact_lap f
    JOIN dim_session      s  ON f.session_key      = s.session_key
    JOIN dim_compound     c  ON f.compound_key     = c.compound_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    JOIN dim_weather      w  ON f.weather_key      = w.weather_key
    WHERE s.session_code = 'R'
      AND f.is_accurate
      AND NOT COALESCE(f.is_deleted, FALSE)
      AND NOT ts.is_neutralized
      AND f.lap_number > 1
      AND c.compound_code <> 'UNKNOWN'
),
stints AS (
    SELECT season, round_number, driver_key, stint_number, compound_code,
           MODE(track_temp_band)                  AS track_temp_band,
           MODE(rain_label)                       AS rain_label,
           COUNT(*)                               AS laps,
           AVG(pace_index)                        AS avg_pace_index,
           REGR_SLOPE(lap_time_sec, tyre_life)    AS deg_sec_per_lap
    FROM race_laps
    WHERE pace_index < 1.07          -- drop traffic / damage / cool-down laps
    GROUP BY season, round_number, driver_key, stint_number, compound_code
    HAVING COUNT(*) >= 5
)
SELECT
    CASE WHEN GROUPING(compound_code)   = 1 THEN 'All compounds' ELSE compound_code   END AS compound,
    CASE WHEN GROUPING(track_temp_band) = 1 THEN 'All'           ELSE track_temp_band END AS track_temp_band,
    CASE WHEN GROUPING(rain_label)      = 1 THEN 'All'           ELSE rain_label      END AS weather,
    COUNT(*)                                  AS stints,
    ROUND(AVG(laps), 1)                       AS avg_stint_laps,
    ROUND(SUM(avg_pace_index * laps) / SUM(laps), 4) AS avg_pace_index,
    ROUND(MEDIAN(deg_sec_per_lap), 3)         AS median_deg_sec_per_lap
FROM stints
GROUP BY GROUPING SETS ((compound_code, track_temp_band), (compound_code, rain_label), (compound_code), ())
ORDER BY GROUPING(compound_code), compound_code,
         GROUPING(compound_code, track_temp_band, rain_label), track_temp_band, rain_label;


-- @query Q2b | Pit-lane time by constructor and season (ROLLUP season -> constructor, RANK)
-- pit_duration_sec is the time from pit entry to pit exit (OpenF1), not only the stationary
-- time. Median is used so that drive-throughs and long repairs do not distort the result.
SELECT
    CASE WHEN GROUPING(f.season) = 1 THEN 'All seasons' ELSE CAST(f.season AS VARCHAR) END AS season,
    CASE WHEN GROUPING(t.team_id) = 1 THEN '(all teams)' ELSE ARG_MAX(t.team_name, f.date_key) END AS team,
    COUNT(*)                              AS pit_stops,
    ROUND(MEDIAN(f.pit_duration_sec), 2)  AS median_pit_lane_sec,
    ROUND(MIN(f.pit_duration_sec), 2)     AS fastest_pit_lane_sec,
    CASE WHEN GROUPING(t.team_id) = 0 THEN
        RANK() OVER (PARTITION BY GROUPING(f.season), GROUPING(t.team_id), f.season
                     ORDER BY MEDIAN(f.pit_duration_sec)) END AS rank_in_season
FROM fact_lap f
JOIN dim_session s ON f.session_key = s.session_key
JOIN dim_team    t ON f.team_key    = t.team_key
WHERE s.session_code = 'R'
  AND f.pit_duration_sec IS NOT NULL
  AND t.team_id <> 'unknown'
GROUP BY ROLLUP (f.season, t.team_id)
ORDER BY GROUPING(f.season), f.season, GROUPING(t.team_id), median_pit_lane_sec;


-- @query Q3a | Lap pace under rain, track temperature and neutralisation (GROUPING SETS)
-- All valid race laps (neutralised and wet laps included on purpose).
-- Reference of each race = median clean, green-flag, dry lap of that race, so
-- pct_slower_than_dry_green = how much slower the laps in each group are. Races that were
-- wet from start to finish have no dry reference and are left out of this query.
WITH ref AS (
    SELECT f.season, f.round_number, MEDIAN(f.lap_time_sec) AS ref_lap
    FROM fact_lap f
    JOIN dim_session      s  ON f.session_key      = s.session_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    JOIN dim_weather      w  ON f.weather_key      = w.weather_key
    WHERE s.session_code = 'R' AND f.is_accurate AND NOT ts.is_neutralized
      AND f.lap_number > 1 AND w.rain_label = 'Dry'
    GROUP BY f.season, f.round_number
),
laps AS (
    SELECT w.rain_label, w.track_temp_band, ts.status_name,
           f.lap_time_sec / r.ref_lap AS pace_index
    FROM fact_lap f
    JOIN ref r USING (season, round_number)
    JOIN dim_session      s  ON f.session_key      = s.session_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    JOIN dim_weather      w  ON f.weather_key      = w.weather_key
    WHERE s.session_code = 'R' AND f.is_accurate AND f.lap_number > 1
)
SELECT
    CASE
        WHEN GROUPING(rain_label, track_temp_band, status_name) = 7 THEN 'All race laps'
        WHEN GROUPING(rain_label) = 0 AND GROUPING(status_name) = 0 THEN 'Weather x Track status'
        WHEN GROUPING(rain_label) = 0 THEN 'Weather'
        WHEN GROUPING(track_temp_band) = 0 THEN 'Track temperature'
        ELSE 'Track status'
    END                                              AS breakdown,
    COALESCE(rain_label, '')                         AS weather,
    COALESCE(track_temp_band, '')                    AS track_temp_band,
    COALESCE(status_name, '')                        AS track_status,
    COUNT(*)                                         AS laps,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY GROUPING(rain_label, track_temp_band, status_name)), 2)
                                                     AS pct_of_laps,
    ROUND(100 * (MEDIAN(pace_index) - 1), 2)         AS pct_slower_than_dry_green
FROM laps
GROUP BY GROUPING SETS ((rain_label), (track_temp_band), (status_name), (rain_label, status_name), ())
ORDER BY breakdown, weather, track_temp_band, track_status;


-- @query Q3b | Do wet or interrupted races finish with fewer cars? (drill-across fact_lap -> snapshot)
-- Race conditions come from fact_lap, race outcomes from fact_championship_snapshot,
-- joined on the conformed season + round (same race). A race counts as "wet" if at least
-- 10% of its laps were run with rain.
WITH race_conditions AS (
    SELECT f.season, f.round_number,
           100.0 * AVG(CASE WHEN w.is_raining THEN 1 ELSE 0 END)           AS pct_wet_laps,
           100.0 * AVG(CASE WHEN ts.is_neutralized THEN 1 ELSE 0 END)      AS pct_neutralised_laps,
           BOOL_OR(ts.status_name = 'Red Flag')                            AS had_red_flag,
           BOOL_OR(ts.status_name IN ('Safety Car', 'VSC Deployed', 'VSC Ending')) AS had_sc_or_vsc
    FROM fact_lap f
    JOIN dim_session      s  ON f.session_key      = s.session_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    JOIN dim_weather      w  ON f.weather_key      = w.weather_key
    WHERE s.session_code = 'R'
    GROUP BY f.season, f.round_number
),
race_outcomes AS (
    SELECT snap.season, snap.round_number,
           SUM(snap.races_started)                         AS starters,
           COUNT(*) FILTER (WHERE fs.is_finished)          AS classified,
           COUNT(*) FILTER (WHERE NOT fs.is_finished AND snap.races_started = 1) AS dnfs
    FROM fact_championship_snapshot snap
    JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
    WHERE fs.status_category <> 'Did Not Participate'
    GROUP BY snap.season, snap.round_number
),
races AS (
    SELECT rc.*, ro.starters, ro.classified, ro.dnfs,
           CASE WHEN pct_wet_laps >= 10 THEN 'Wet race' ELSE 'Dry race' END AS weather
    FROM race_conditions rc
    JOIN race_outcomes ro USING (season, round_number)
)
SELECT
    CASE
        WHEN GROUPING(weather) = 0 THEN 'Weather'
        WHEN GROUPING(had_sc_or_vsc) = 0 THEN 'Safety Car / VSC'
        WHEN GROUPING(had_red_flag) = 0 THEN 'Red flag'
        ELSE 'All races'
    END                                                AS breakdown,
    COALESCE(weather, CAST(had_sc_or_vsc AS VARCHAR), CAST(had_red_flag AS VARCHAR), '') AS value,
    COUNT(*)                                           AS races,
    ROUND(AVG(pct_neutralised_laps), 1)                AS avg_pct_neutralised_laps,
    ROUND(100.0 * SUM(classified) / SUM(starters), 1)  AS pct_starters_classified,
    ROUND(AVG(dnfs), 2)                                AS avg_dnfs_per_race
FROM races
GROUP BY GROUPING SETS ((weather), (had_sc_or_vsc), (had_red_flag), ())
ORDER BY breakdown, value;


-- @query Q3c | List of wet or red-flagged races (to support the interpretation of Q3a/Q3b)
SELECT f.season, f.round_number, ANY_VALUE(c.event_name) AS event_name,
       MAX(f.lap_number)                                                 AS laps_run,
       ROUND(100.0 * AVG(CASE WHEN w.is_raining THEN 1 ELSE 0 END), 1)    AS pct_wet_laps,
       ROUND(100.0 * AVG(CASE WHEN ts.is_neutralized THEN 1 ELSE 0 END), 1) AS pct_neutralised_laps,
       BOOL_OR(ts.status_name = 'Red Flag')                              AS had_red_flag
FROM fact_lap f
JOIN dim_session      s  ON f.session_key      = s.session_key
JOIN dim_circuit      c  ON f.circuit_key      = c.circuit_key
JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
JOIN dim_weather      w  ON f.weather_key      = w.weather_key
WHERE s.session_code = 'R'
GROUP BY f.season, f.round_number
HAVING AVG(CASE WHEN w.is_raining THEN 1 ELSE 0 END) >= 0.10 OR BOOL_OR(ts.status_name = 'Red Flag')
ORDER BY f.season, f.round_number;


-- @query Q4a | Drivers' championship round by round: leader, runner-up and gap (window functions)
-- cumulative_points is semi-additive: it is only compared between drivers of the SAME round,
-- never summed over rounds.
WITH ranked AS (
    SELECT snap.season, snap.round_number, c.event_name, dr.full_name,
           snap.cumulative_points, snap.cumulative_wins,
           ROW_NUMBER() OVER (PARTITION BY snap.season, snap.round_number
                              ORDER BY snap.cumulative_points DESC, snap.cumulative_wins DESC,
                                       snap.championship_position) AS pos
    FROM fact_championship_snapshot snap
    JOIN dim_driver  dr ON snap.driver_key  = dr.driver_key
    JOIN dim_circuit c  ON snap.circuit_key = c.circuit_key
),
per_round AS (
    SELECT season, round_number, ANY_VALUE(event_name) AS event_name,
           MAX(full_name)         FILTER (WHERE pos = 1) AS leader,
           MAX(cumulative_points) FILTER (WHERE pos = 1) AS leader_points,
           MAX(cumulative_wins)   FILTER (WHERE pos = 1) AS leader_wins,
           MAX(full_name)         FILTER (WHERE pos = 2) AS second,
           MAX(cumulative_points) FILTER (WHERE pos = 2) AS second_points
    FROM ranked
    WHERE pos <= 2
    GROUP BY season, round_number
)
SELECT season, round_number, event_name, leader, leader_points, leader_wins, second,
       leader_points - second_points AS gap_to_second,
       CASE WHEN leader <> LAG(leader) OVER (PARTITION BY season ORDER BY round_number)
            THEN 'LEAD CHANGE' ELSE '' END AS lead_change
FROM per_round
ORDER BY season, round_number;


-- @query Q4b | Constructors' championship round by round (additive points -> running SUM window)
-- Constructor points are rebuilt from the additive points_scored_in_round, attributed to the
-- team each driver raced for in that round and grouped by team_id (so a rebrand is one team).
WITH team_round AS (
    SELECT snap.season, snap.round_number, t.team_id,
           ARG_MAX(t.team_name, snap.round_number)  AS team_name,
           SUM(snap.points_scored_in_round)         AS round_points
    FROM fact_championship_snapshot snap
    JOIN dim_team t ON snap.team_key = t.team_key
    GROUP BY snap.season, snap.round_number, t.team_id
),
cumulative AS (
    SELECT *,
           SUM(round_points) OVER (PARTITION BY season, team_id ORDER BY round_number
                                   ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cum_points
    FROM team_round
),
ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY season, round_number ORDER BY cum_points DESC) AS pos
    FROM cumulative
),
per_round AS (
    SELECT season, round_number,
           MAX(team_name)  FILTER (WHERE pos = 1) AS leader,
           MAX(cum_points) FILTER (WHERE pos = 1) AS leader_points,
           MAX(team_name)  FILTER (WHERE pos = 2) AS second,
           MAX(cum_points) FILTER (WHERE pos = 2) AS second_points
    FROM ranked
    WHERE pos <= 2
    GROUP BY season, round_number
)
SELECT season, round_number, leader, leader_points, second,
       leader_points - second_points AS gap_to_second,
       CASE WHEN leader <> LAG(leader) OVER (PARTITION BY season ORDER BY round_number)
            THEN 'LEAD CHANGE' ELSE '' END AS lead_change
FROM per_round
ORDER BY season, round_number;


-- @query Q4c | Drivers' title fight summary per season
WITH ranked AS (
    SELECT snap.season, snap.round_number, dr.driver_id, dr.full_name, snap.cumulative_points,
           ROW_NUMBER() OVER (PARTITION BY snap.season, snap.round_number
                              ORDER BY snap.cumulative_points DESC, snap.cumulative_wins DESC,
                                       snap.championship_position) AS pos
    FROM fact_championship_snapshot snap
    JOIN dim_driver dr ON snap.driver_key = dr.driver_key
),
per_round AS (
    SELECT season, round_number,
           MAX(driver_id)         FILTER (WHERE pos = 1) AS leader_id,
           MAX(full_name)         FILTER (WHERE pos = 1) AS leader,
           MAX(cumulative_points) FILTER (WHERE pos = 1)
             - MAX(cumulative_points) FILTER (WHERE pos = 2) AS gap
    FROM ranked
    GROUP BY season, round_number
),
flagged AS (
    SELECT *,
           LAST_VALUE(leader_id) OVER (PARTITION BY season ORDER BY round_number
                                       ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS champion_id,
           LAST_VALUE(leader) OVER (PARTITION BY season ORDER BY round_number
                                    ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING) AS champion,
           CASE WHEN leader_id <> LAG(leader_id) OVER (PARTITION BY season ORDER BY round_number)
                THEN 1 ELSE 0 END AS is_lead_change
    FROM per_round
)
SELECT season,
       ANY_VALUE(champion)                                   AS champion,
       MAX(round_number)                                     AS rounds,
       COUNT(DISTINCT leader_id)                             AS different_leaders,
       CAST(SUM(is_lead_change) AS INTEGER)                  AS lead_changes,
       COUNT(*) FILTER (WHERE leader_id = champion_id)       AS rounds_led_by_champion,
       COALESCE(MAX(round_number) FILTER (WHERE leader_id <> champion_id), 0) + 1
                                                             AS champion_leads_for_good_from_round,
       ARG_MAX(gap, round_number)                            AS final_margin,
       MIN(gap) FILTER (WHERE round_number >= 5)             AS smallest_gap_after_round_5
FROM flagged
GROUP BY season
ORDER BY season;


-- @query Q5a | Reliability and finish outcomes by constructor and season (ROLLUP, RANK)
-- Race entries only (carried-forward 'Did Not Participate' rows are excluded).
-- IMPORTANT: since 2025 the source (Jolpica) reports every retirement as just 'Retired',
-- so pct_mechanical and pct_accident are only meaningful for 2024. pct_dnf is comparable
-- across all seasons.
SELECT
    CASE WHEN GROUPING(snap.season) = 1 THEN 'All seasons' ELSE CAST(snap.season AS VARCHAR) END AS season,
    CASE WHEN GROUPING(t.team_id) = 1 THEN '(all teams)' ELSE ARG_MAX(t.team_name, snap.date_key) END AS team,
    COUNT(*) AS race_entries,
    ROUND(100.0 * COUNT(*) FILTER (WHERE fs.status_category = 'Finished') / COUNT(*), 1) AS pct_finished_lead_lap,
    ROUND(100.0 * COUNT(*) FILTER (WHERE fs.status_category = 'Lapped')   / COUNT(*), 1) AS pct_lapped,
    ROUND(100.0 * COUNT(*) FILTER (WHERE fs.status_category IN
          ('Retired (unspecified)', 'Mechanical', 'Accident/Collision', 'Other DNF')) / COUNT(*), 1) AS pct_dnf,
    ROUND(100.0 * COUNT(*) FILTER (WHERE fs.status_category = 'Mechanical')          / COUNT(*), 1) AS pct_mechanical,
    ROUND(100.0 * COUNT(*) FILTER (WHERE fs.status_category = 'Accident/Collision')  / COUNT(*), 1) AS pct_accident,
    ROUND(100.0 * COUNT(*) FILTER (WHERE fs.status_category = 'Disqualified/DNS')    / COUNT(*), 1) AS pct_dsq_dns,
    CASE WHEN GROUPING(t.team_id) = 0 THEN
        RANK() OVER (PARTITION BY GROUPING(snap.season), GROUPING(t.team_id), snap.season
                     ORDER BY COUNT(*) FILTER (WHERE fs.status_category IN
                          ('Retired (unspecified)', 'Mechanical', 'Accident/Collision', 'Other DNF')) * 1.0 / COUNT(*) DESC)
    END AS dnf_rank_in_season
FROM fact_championship_snapshot snap
JOIN dim_team          t  ON snap.team_key          = t.team_key
JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
WHERE fs.status_category <> 'Did Not Participate'
  AND t.team_id <> 'unknown'
GROUP BY ROLLUP (snap.season, t.team_id)
ORDER BY GROUPING(snap.season), snap.season, GROUPING(t.team_id), pct_dnf DESC;


-- @query Q5b | Finish status categories per season (shows the 2025+ source limitation)
SELECT snap.season, fs.status_category,
       COUNT(*) AS race_entries,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY snap.season), 1) AS pct_of_season
FROM fact_championship_snapshot snap
JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
WHERE fs.status_category <> 'Did Not Participate'
GROUP BY snap.season, fs.status_category
ORDER BY snap.season, race_entries DESC;


-- @query Q6a | SCD Type 2: drivers before and after changing team
-- Drivers with more than one team_id in dim_driver (SCD2 history). Facts keep the surrogate
-- keys that were valid when they happened, so each lap and each result stays attributed to
-- the team the driver was in at that time.
--   race_pace_vs_field_pct: median clean race lap vs the race median (negative = faster).
WITH movers AS (
    SELECT driver_id FROM dim_driver
    WHERE team_id <> 'unknown'
    GROUP BY driver_id HAVING COUNT(DISTINCT team_id) > 1
),
results AS (
    SELECT dr.driver_id, t.team_id,
           ARG_MAX(dr.full_name, snap.date_key) AS driver,
           ARG_MAX(t.team_name, snap.date_key)  AS team,
           MIN(d.full_date)                     AS first_race,
           MAX(d.full_date)                     AS last_race,
           CAST(SUM(snap.races_started) AS INTEGER) AS starts,
           SUM(snap.points_scored_in_round)     AS points,
           AVG(snap.finish_position)            AS avg_finish,
           AVG(snap.positions_gained)           AS avg_positions_gained
    FROM fact_championship_snapshot snap
    JOIN dim_driver        dr ON snap.driver_key        = dr.driver_key
    JOIN dim_team          t  ON snap.team_key          = t.team_key
    JOIN dim_date          d  ON snap.date_key          = d.date_key
    JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
    WHERE dr.driver_id IN (SELECT driver_id FROM movers)
      AND fs.status_category <> 'Did Not Participate'
    GROUP BY dr.driver_id, t.team_id
),
race_laps AS (
    SELECT dr.driver_id, t.team_id,
           f.lap_time_sec / MEDIAN(f.lap_time_sec) OVER (PARTITION BY f.season, f.round_number) AS pace_index
    FROM fact_lap f
    JOIN dim_driver       dr ON f.driver_key       = dr.driver_key
    JOIN dim_team         t  ON f.team_key         = t.team_key
    JOIN dim_session      s  ON f.session_key      = s.session_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    JOIN dim_weather      w  ON f.weather_key      = w.weather_key
    WHERE s.session_code = 'R' AND f.is_accurate AND NOT COALESCE(f.is_deleted, FALSE)
      AND NOT ts.is_neutralized AND f.lap_number > 1 AND w.rain_label = 'Dry'
),
pace AS (
    SELECT driver_id, team_id, MEDIAN(pace_index) AS pace_index
    FROM race_laps
    WHERE driver_id IN (SELECT driver_id FROM movers)
    GROUP BY driver_id, team_id
)
SELECT r.driver, r.team, r.first_race, r.last_race, r.starts, r.points,
       ROUND(r.points / NULLIF(r.starts, 0), 2)             AS points_per_start,
       ROUND(r.avg_finish, 1)                                AS avg_finish,
       ROUND(r.avg_positions_gained, 1)                      AS avg_positions_gained,
       ROUND(100 * (p.pace_index - 1), 2)                    AS race_pace_vs_field_pct,
       ROUND(r.points / NULLIF(r.starts, 0)
             - LAG(r.points / NULLIF(r.starts, 0)) OVER (PARTITION BY r.driver_id ORDER BY r.first_race), 2)
                                                             AS change_pts_per_start_vs_prev_team
FROM results r
LEFT JOIN pace p USING (driver_id, team_id)
ORDER BY r.driver, r.first_race;


-- @query Q6b | SCD Type 2: constructors before and after a rebrand
-- Teams with more than one name version in dim_team. Grouping by the surrogate team_key
-- (= one version) splits the results into "before" and "after" the rebrand.
WITH rebranded AS (
    SELECT team_id FROM dim_team GROUP BY team_id HAVING COUNT(*) > 1
),
results AS (
    SELECT t.team_key, t.team_id, t.team_name, t.valid_from, t.valid_to,
           COUNT(DISTINCT snap.season * 100 + snap.round_number) AS rounds,
           SUM(snap.points_scored_in_round)                      AS points,
           AVG(snap.finish_position)                             AS avg_finish
    FROM fact_championship_snapshot snap
    JOIN dim_team          t  ON snap.team_key          = t.team_key
    JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
    WHERE t.team_id IN (SELECT team_id FROM rebranded)
      AND fs.status_category <> 'Did Not Participate'
    GROUP BY t.team_key, t.team_id, t.team_name, t.valid_from, t.valid_to
),
race_laps AS (
    SELECT f.team_key,
           f.lap_time_sec / MEDIAN(f.lap_time_sec) OVER (PARTITION BY f.season, f.round_number) AS pace_index
    FROM fact_lap f
    JOIN dim_session      s  ON f.session_key      = s.session_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    JOIN dim_weather      w  ON f.weather_key      = w.weather_key
    WHERE s.session_code = 'R' AND f.is_accurate AND NOT COALESCE(f.is_deleted, FALSE)
      AND NOT ts.is_neutralized AND f.lap_number > 1 AND w.rain_label = 'Dry'
),
pace AS (
    SELECT team_key, MEDIAN(pace_index) AS pace_index FROM race_laps GROUP BY team_key
)
SELECT r.team_id, r.team_name, r.valid_from, r.valid_to, r.rounds, r.points,
       ROUND(r.points / NULLIF(r.rounds, 0), 2)    AS points_per_round,
       ROUND(r.avg_finish, 1)                       AS avg_finish,
       ROUND(100 * (p.pace_index - 1), 2)           AS race_pace_vs_field_pct
FROM results r
LEFT JOIN pace p USING (team_key)
ORDER BY r.team_id, r.valid_from;
