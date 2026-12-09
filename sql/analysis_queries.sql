-- =====================================================================================
-- Section 5: Querying and Data Analysis
-- Queries that answer the 6 business questions of section 1.2 of the report.
--
-- Run all of them (from the repository root) with:
--     .venv/bin/python sql/run_analysis.py
-- The results are written to results/analysis_results.txt
--
-- Every query starts with a line "-- @query <id> | <title>". run_analysis.py uses that
-- line to split the file
-- =====================================================================================


-- -------------------------------------------------------------------------------------
-- Helper views (created once, then used by the queries below)
-- -------------------------------------------------------------------------------------

-- @query V1 | View v_laps: every lap with the names from the dimensions
-- is_clean_lap  = valid lap time, not deleted, not under Safety Car / VSC / Red Flag, not lap 1
-- weather_condition = 'Wet' if it was raining OR the car was on intermediate / wet tyres
CREATE OR REPLACE VIEW v_laps AS
SELECT
    f.season,
    f.round_number,
    f.circuit_key,
    ci.event_name,
    s.session_code,
    s.session_category,
    dr.driver_id,
    dr.full_name,
    t.team_id,
    t.team_name,
    c.compound_code,
    ts.status_name,
    ts.is_neutralized,
    w.track_temp_band,
    CASE WHEN w.is_raining OR c.compound_category = 'Wet' THEN 'Wet' ELSE 'Dry' END AS weather_condition,
    (f.is_accurate AND NOT COALESCE(f.is_deleted, FALSE)
        AND NOT ts.is_neutralized AND f.lap_number > 1) AS is_clean_lap,
    f.lap_number,
    f.lap_time_sec,
    f.sector1_time_sec,
    f.sector2_time_sec,
    f.sector3_time_sec,
    f.speed_st,
    f.tyre_life,
    f.pit_duration_sec,
    f.is_accurate
FROM fact_lap f
JOIN dim_circuit      ci ON f.circuit_key      = ci.circuit_key
JOIN dim_session      s  ON f.session_key      = s.session_key
JOIN dim_driver       dr ON f.driver_key       = dr.driver_key
JOIN dim_team         t  ON f.team_key         = t.team_key
JOIN dim_compound     c  ON f.compound_key     = c.compound_key
JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
JOIN dim_weather      w  ON f.weather_key      = w.weather_key;


-- @query V2 | View v_race_reference: average clean dry lap of every race
-- Used to compare laps from different circuits: a lap is compared with the average
-- normal lap of the same race (lap / reference). 1.02 = 2% slower than normal.
CREATE OR REPLACE VIEW v_race_reference AS
SELECT season, round_number, AVG(lap_time_sec) AS ref_lap_sec
FROM v_laps
WHERE session_code = 'R'
  AND is_clean_lap
  AND weather_condition = 'Dry'
GROUP BY season, round_number;


-- -------------------------------------------------------------------------------------
-- Question 1: Pace & regulation evolution
-- -------------------------------------------------------------------------------------

-- @query Q1a | Average clean dry lap, sectors and speed trap by session type and season
-- Only circuits that are on the calendar in all 3 seasons, so every season has the same tracks.
SELECT
    session_category,
    season,
    COUNT(*)                         AS laps,
    ROUND(AVG(lap_time_sec), 3)      AS avg_lap_sec,
    ROUND(AVG(sector1_time_sec), 3)  AS avg_s1_sec,
    ROUND(AVG(sector2_time_sec), 3)  AS avg_s2_sec,
    ROUND(AVG(sector3_time_sec), 3)  AS avg_s3_sec,
    ROUND(AVG(speed_st), 1)          AS avg_speed_trap_kmh
FROM v_laps
WHERE is_clean_lap
  AND weather_condition = 'Dry'
  AND circuit_key IN (SELECT circuit_key FROM fact_lap
                      GROUP BY circuit_key
                      HAVING COUNT(DISTINCT season) = 3)
GROUP BY session_category, season
ORDER BY session_category, season;


-- @query Q1b | Fastest dry qualifying lap per circuit (one column per season)
SELECT
    event_name,
    ROUND(MIN(CASE WHEN season = 2024 THEN lap_time_sec END), 3) AS best_q_2024,
    ROUND(MIN(CASE WHEN season = 2025 THEN lap_time_sec END), 3) AS best_q_2025,
    ROUND(MIN(CASE WHEN season = 2026 THEN lap_time_sec END), 3) AS best_q_2026,
    ROUND(MIN(CASE WHEN season = 2026 THEN lap_time_sec END)
        - MIN(CASE WHEN season = 2025 THEN lap_time_sec END), 3)  AS diff_2026_vs_2025_sec
FROM v_laps
WHERE session_category = 'Qualifying'
  AND is_accurate
  AND weather_condition = 'Dry'
GROUP BY circuit_key, event_name
ORDER BY event_name;


-- -------------------------------------------------------------------------------------
-- Question 2: Tyre & pit strategy
-- -------------------------------------------------------------------------------------

-- @query Q2a | Tyre compounds by track temperature (race, clean laps)
-- pct_vs_race_avg: how much slower (+) or faster (-) the laps are than the race average.
SELECT
    l.compound_code,
    l.track_temp_band,
    COUNT(*)                                              AS laps,
    ROUND(AVG(l.tyre_life), 1)                            AS avg_tyre_age_laps,
    MAX(l.tyre_life)                                      AS max_tyre_age_laps,
    ROUND(100 * (AVG(l.lap_time_sec / r.ref_lap_sec) - 1), 2) AS pct_vs_race_avg
FROM v_laps l
JOIN v_race_reference r ON l.season = r.season AND l.round_number = r.round_number
WHERE l.session_code = 'R'
  AND l.is_clean_lap
  AND l.compound_code <> 'UNKNOWN'
GROUP BY l.compound_code, l.track_temp_band
HAVING COUNT(*) >= 100
ORDER BY l.compound_code, l.track_temp_band;


-- @query Q2b | Pit-lane time by constructor and season
-- Only times between 15 and 40 s are kept (drive-throughs and long repairs are removed).
SELECT
    season,
    team_name,
    COUNT(*)                          AS pit_stops,
    ROUND(AVG(pit_duration_sec), 2)   AS avg_pit_lane_sec,
    ROUND(MIN(pit_duration_sec), 2)   AS fastest_pit_lane_sec
FROM v_laps
WHERE session_code = 'R'
  AND pit_duration_sec BETWEEN 15 AND 40
GROUP BY season, team_name
ORDER BY season, avg_pit_lane_sec;


-- -------------------------------------------------------------------------------------
-- Question 3: Weather & track neutralisation
-- -------------------------------------------------------------------------------------

-- @query Q3a | Race lap pace by weather and track status
-- Compared with the average clean dry lap of the same race (v_race_reference).
SELECT
    l.weather_condition,
    l.status_name                                         AS track_status,
    COUNT(*)                                              AS laps,
    ROUND(100 * (AVG(l.lap_time_sec / r.ref_lap_sec) - 1), 1) AS pct_slower_than_normal
FROM v_laps l
JOIN v_race_reference r ON l.season = r.season AND l.round_number = r.round_number
WHERE l.session_code = 'R'
  AND l.is_accurate
  AND l.lap_number > 1
GROUP BY l.weather_condition, l.status_name
ORDER BY l.weather_condition, laps DESC;


-- @query Q3b | Race lap pace by track temperature (clean laps)
SELECT
    l.track_temp_band,
    COUNT(*)                                              AS laps,
    ROUND(100 * (AVG(l.lap_time_sec / r.ref_lap_sec) - 1), 2) AS pct_vs_race_avg
FROM v_laps l
JOIN v_race_reference r ON l.season = r.season AND l.round_number = r.round_number
WHERE l.session_code = 'R'
  AND l.is_clean_lap
GROUP BY l.track_temp_band
ORDER BY l.track_temp_band;


-- @query V3 | View v_race_conditions: one row per race with its conditions
CREATE OR REPLACE VIEW v_race_conditions AS
SELECT
    season,
    round_number,
    MAX(event_name)                                                    AS event_name,
    ROUND(AVG(CASE WHEN weather_condition = 'Wet' THEN 100 ELSE 0 END), 1) AS pct_wet_laps,
    MAX(CASE WHEN status_name = 'Red Flag' THEN 1 ELSE 0 END)          AS had_red_flag,
    MAX(CASE WHEN status_name IN ('Safety Car', 'VSC Deployed', 'VSC Ending') THEN 1 ELSE 0 END)
                                                                       AS had_safety_car
FROM v_laps
WHERE session_code = 'R'
GROUP BY season, round_number;


-- @query Q3c | Do wet or interrupted races finish with fewer cars? (laps + championship)
-- Joins the two fact tables through season + round (drill-across).
-- Each race gets one type, in this order: wet, red flag, safety car / VSC, normal.
SELECT
    CASE WHEN rc.pct_wet_laps >= 10 THEN '1. Wet race'
         WHEN rc.had_red_flag = 1   THEN '2. Red flag'
         WHEN rc.had_safety_car = 1 THEN '3. Safety Car / VSC'
         ELSE '4. Normal race' END                       AS race_type,
    COUNT(DISTINCT rc.season * 100 + rc.round_number)    AS races,
    COUNT(*)                                             AS starters,
    ROUND(100.0 * SUM(CASE WHEN fs.is_finished THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_classified,
    ROUND(1.0 * SUM(CASE WHEN fs.is_finished THEN 0 ELSE 1 END)
          / COUNT(DISTINCT rc.season * 100 + rc.round_number), 2)               AS dnfs_per_race
FROM fact_championship_snapshot snap
JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
JOIN v_race_conditions rc ON snap.season = rc.season AND snap.round_number = rc.round_number
WHERE snap.races_started = 1
GROUP BY race_type
ORDER BY race_type;


-- @query Q3d | List of wet or red-flagged races
SELECT *
FROM v_race_conditions
WHERE pct_wet_laps >= 10 OR had_red_flag = 1
ORDER BY season, round_number;


-- -------------------------------------------------------------------------------------
-- Question 4: Championship progression
-- -------------------------------------------------------------------------------------

-- @query Q4a | Drivers' championship leader and runner-up after every round
-- cumulative_points is semi-additive: we compare drivers of the SAME round, never sum rounds.
SELECT
    p1.season,
    p1.round_number,
    c.event_name,
    d1.full_name                                   AS leader,
    p1.cumulative_points                           AS leader_points,
    d2.full_name                                   AS second,
    p1.cumulative_points - p2.cumulative_points    AS gap_to_second
FROM fact_championship_snapshot p1
JOIN fact_championship_snapshot p2
  ON p1.season = p2.season AND p1.round_number = p2.round_number
JOIN dim_driver  d1 ON p1.driver_key  = d1.driver_key
JOIN dim_driver  d2 ON p2.driver_key  = d2.driver_key
JOIN dim_circuit c  ON p1.circuit_key = c.circuit_key
WHERE p1.championship_position = 1
  AND p2.championship_position = 2
ORDER BY p1.season, p1.round_number;


-- @query Q4b | How many rounds each driver led the championship
SELECT
    snap.season,
    dr.full_name,
    COUNT(*)                 AS rounds_as_leader,
    MIN(snap.round_number)   AS first_round_as_leader,
    MAX(snap.round_number)   AS last_round_as_leader
FROM fact_championship_snapshot snap
JOIN dim_driver dr ON snap.driver_key = dr.driver_key
WHERE snap.championship_position = 1
GROUP BY snap.season, dr.full_name
ORDER BY snap.season, first_round_as_leader;


-- @query Q4c | Final constructors' championship (sum of the points scored in each round)
-- points_scored_in_round is additive, so it can be summed over the rounds.
SELECT
    snap.season,
    MAX(t.team_name)                    AS team,
    SUM(snap.points_scored_in_round)    AS points,
    SUM(CASE WHEN snap.finish_position = 1 THEN 1 ELSE 0 END) AS wins
FROM fact_championship_snapshot snap
JOIN dim_team t ON snap.team_key = t.team_key
GROUP BY snap.season, t.team_id
ORDER BY snap.season, points DESC;


-- -------------------------------------------------------------------------------------
-- Question 5: Reliability & finish outcomes
-- -------------------------------------------------------------------------------------

-- @query Q5a | Finish outcomes by constructor and season
-- DNF = every retirement. The source records every retirement as just "Retired", so
-- mechanical failures and accidents cannot be separated (see Q5c).
SELECT
    snap.season,
    MAX(t.team_name)  AS team,
    COUNT(*)          AS race_entries,
    ROUND(100.0 * SUM(CASE WHEN fs.status_category = 'Finished' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_lead_lap,
    ROUND(100.0 * SUM(CASE WHEN fs.status_category = 'Lapped'   THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_lapped,
    ROUND(100.0 * SUM(CASE WHEN fs.is_finished = FALSE
                            AND fs.status_category <> 'Disqualified/DNS' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_dnf,
    ROUND(100.0 * SUM(CASE WHEN fs.status_category = 'Disqualified/DNS' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_dsq_dns
FROM fact_championship_snapshot snap
JOIN dim_team          t  ON snap.team_key          = t.team_key
JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
WHERE fs.status_category <> 'Did Not Participate'
GROUP BY snap.season, t.team_id
ORDER BY snap.season, pct_dnf DESC;


-- @query Q5b | Finish outcomes per season (all teams together)
SELECT
    snap.season,
    COUNT(*) AS race_entries,
    ROUND(100.0 * SUM(CASE WHEN fs.status_category = 'Finished' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_lead_lap,
    ROUND(100.0 * SUM(CASE WHEN fs.status_category = 'Lapped'   THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_lapped,
    ROUND(100.0 * SUM(CASE WHEN fs.is_finished = FALSE
                            AND fs.status_category <> 'Disqualified/DNS' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_dnf
FROM fact_championship_snapshot snap
JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
WHERE fs.status_category <> 'Did Not Participate'
GROUP BY snap.season
ORDER BY snap.season;


-- @query Q5c | Finish status categories per season (shows that the cause of a DNF is missing)
SELECT snap.season, fs.status_category, COUNT(*) AS race_entries
FROM fact_championship_snapshot snap
JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
WHERE fs.status_category <> 'Did Not Participate'
GROUP BY snap.season, fs.status_category
ORDER BY snap.season, race_entries DESC;


-- -------------------------------------------------------------------------------------
-- Question 6: Historical attribution (SCD Type 2)
-- Facts keep the driver_key / team_key that were valid when they happened, so each
-- result stays attributed to the team of that moment.
-- -------------------------------------------------------------------------------------

-- @query Q6a | Drivers who changed team: results with each team
SELECT
    MAX(dr.full_name)                      AS driver,
    MAX(t.team_name)                       AS team,
    MIN(d.full_date)                       AS first_race,
    MAX(d.full_date)                       AS last_race,
    SUM(snap.races_started)                AS starts,
    SUM(snap.points_scored_in_round)       AS points,
    ROUND(SUM(snap.points_scored_in_round) / SUM(snap.races_started), 2) AS points_per_start,
    ROUND(AVG(snap.finish_position), 1)    AS avg_finish
FROM fact_championship_snapshot snap
JOIN dim_driver        dr ON snap.driver_key        = dr.driver_key
JOIN dim_team          t  ON snap.team_key          = t.team_key
JOIN dim_date          d  ON snap.date_key          = d.date_key
JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
WHERE fs.status_category <> 'Did Not Participate'
  AND dr.driver_id IN (SELECT driver_id FROM dim_driver
                       WHERE team_id <> 'unknown'
                       GROUP BY driver_id
                       HAVING COUNT(DISTINCT team_id) > 1)
GROUP BY dr.driver_id, t.team_id
HAVING SUM(snap.races_started) > 0
ORDER BY driver, first_race;


-- @query Q6b | Drivers who changed team: race pace with each team
-- pct_vs_race_avg: negative = faster than the average car of the race.
SELECT
    MAX(l.full_name)                                      AS driver,
    MAX(l.team_name)                                      AS team,
    COUNT(*)                                              AS clean_race_laps,
    ROUND(100 * (AVG(l.lap_time_sec / r.ref_lap_sec) - 1), 2) AS pct_vs_race_avg
FROM v_laps l
JOIN v_race_reference r ON l.season = r.season AND l.round_number = r.round_number
WHERE l.session_code = 'R'
  AND l.is_clean_lap
  AND l.weather_condition = 'Dry'
  AND l.driver_id IN (SELECT driver_id FROM dim_driver
                      WHERE team_id <> 'unknown'
                      GROUP BY driver_id
                      HAVING COUNT(DISTINCT team_id) > 1)
GROUP BY l.driver_id, l.team_id
ORDER BY driver, team;


-- @query Q6c | Constructors before and after a rebrand (one row per version of the team)
SELECT
    t.team_id,
    t.team_name,
    t.valid_from,
    t.valid_to,
    COUNT(DISTINCT snap.season * 100 + snap.round_number)  AS rounds,
    SUM(snap.points_scored_in_round)                       AS points,
    ROUND(SUM(snap.points_scored_in_round)
          / COUNT(DISTINCT snap.season * 100 + snap.round_number), 2) AS points_per_round,
    ROUND(AVG(snap.finish_position), 1)                    AS avg_finish
FROM fact_championship_snapshot snap
JOIN dim_team t ON snap.team_key = t.team_key
WHERE t.team_id IN (SELECT team_id FROM dim_team GROUP BY team_id HAVING COUNT(*) > 1)
GROUP BY t.team_id, t.team_name, t.valid_from, t.valid_to
ORDER BY t.team_id, t.valid_from;