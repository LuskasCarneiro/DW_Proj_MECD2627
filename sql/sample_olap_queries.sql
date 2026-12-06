-- =============================================================================
-- Sample OLAP Queries — Formula 1 Data Warehouse (DuckDB)
-- Demonstrates: ROLLUP, CUBE, SCD Type 2, Semi-Additive Snapshots, Drill-Across
-- =============================================================================

-- 1. Row counts across all tables
SELECT 'fact_lap' AS table_name, COUNT(*) AS row_count FROM fact_lap
UNION ALL SELECT 'fact_championship_snapshot', COUNT(*) FROM fact_championship_snapshot
UNION ALL SELECT 'dim_date', COUNT(*) FROM dim_date
UNION ALL SELECT 'dim_driver', COUNT(*) FROM dim_driver
UNION ALL SELECT 'dim_team', COUNT(*) FROM dim_team
UNION ALL SELECT 'dim_circuit', COUNT(*) FROM dim_circuit
UNION ALL SELECT 'dim_session', COUNT(*) FROM dim_session
UNION ALL SELECT 'dim_compound', COUNT(*) FROM dim_compound
UNION ALL SELECT 'dim_track_status', COUNT(*) FROM dim_track_status
UNION ALL SELECT 'dim_weather', COUNT(*) FROM dim_weather
UNION ALL SELECT 'dim_finish_status', COUNT(*) FROM dim_finish_status;

-- 2. OLAP ROLLUP: Total laps & average clean lap time by Season -> Session Category
SELECT
    d.year AS season,
    s.session_category,
    SUM(f.lap_count) AS total_laps,
    ROUND(AVG(f.lap_time_sec), 3) AS avg_lap_time_sec,
    ROUND(SUM(f.lap_time_sec) / 3600.0, 2) AS total_track_hours
FROM fact_lap f
JOIN dim_date d ON f.date_key = d.date_key
JOIN dim_session s ON f.session_key = s.session_key
JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
WHERE f.is_accurate = TRUE
  AND ts.is_neutralized = FALSE
GROUP BY ROLLUP (d.year, s.session_category)
ORDER BY d.year NULLS LAST, s.session_category NULLS LAST;

-- 3. OLAP CUBE: Tire Compound x Weather (Dry/Wet) Race Pace Analysis
SELECT
    c.compound_code,
    w.rain_label,
    SUM(f.lap_count) AS total_laps,
    ROUND(AVG(f.lap_time_sec), 3) AS avg_lap_time_sec,
    ROUND(AVG(f.speed_st), 1) AS avg_speed_trap_kmh
FROM fact_lap f
JOIN dim_session s ON f.session_key = s.session_key
JOIN dim_compound c ON f.compound_key = c.compound_key
JOIN dim_weather w ON f.weather_key = w.weather_key
WHERE s.session_code = 'R'
  AND f.is_accurate = TRUE
GROUP BY CUBE (c.compound_code, w.rain_label)
ORDER BY c.compound_code NULLS LAST, w.rain_label NULLS LAST;

-- 4. SCD Type 2 Showcase: Drivers with Multiple Historical Versions (Team / Number Changes)
SELECT
    driver_id,
    full_name,
    abbreviation,
    driver_number,
    team_name,
    valid_from,
    valid_to,
    is_current
FROM dim_driver
WHERE driver_id IN (
    SELECT driver_id FROM dim_driver GROUP BY driver_id HAVING COUNT(*) > 1
)
ORDER BY driver_id, valid_from;

-- 5. SCD Type 2 Showcase: Constructors that Rebranded Over Time
SELECT
    team_id,
    team_name,
    team_color,
    valid_from,
    valid_to,
    is_current
FROM dim_team
WHERE team_id IN (
    SELECT team_id FROM dim_team GROUP BY team_id HAVING COUNT(*) > 1
)
ORDER BY team_id, valid_from;

-- 6. Semi-Additive Snapshot Query: Constructor Cumulative Points at Final Loaded Round per Season
--    Correctly sums semi-additive `cumulative_points` across drivers within a SINGLE round,
--    and NEVER sums across multiple rounds.
WITH latest_rounds AS (
    SELECT season, MAX(round_number) AS max_round
    FROM fact_championship_snapshot
    GROUP BY season
)
SELECT
    snap.season,
    snap.round_number,
    t.team_name,
    SUM(snap.cumulative_points) AS team_cumulative_points,
    SUM(snap.cumulative_wins) AS team_cumulative_wins
FROM fact_championship_snapshot snap
JOIN latest_rounds lr
  ON snap.season = lr.season AND snap.round_number = lr.max_round
JOIN dim_team t ON snap.team_key = t.team_key
GROUP BY snap.season, snap.round_number, t.team_name
ORDER BY snap.season, team_cumulative_points DESC;

-- 7. Drill-Across Query: Combining Fact_Lap (Race Pace) + Fact_Championship_Snapshot (Points)
--    via Conformed Dimensions (Dim_Date, Dim_Driver, Dim_Team)
WITH race_pace AS (
    SELECT
        f.season,
        dr.driver_id,
        dr.full_name,
        t.team_name,
        SUM(f.lap_count) AS race_laps_completed,
        ROUND(AVG(CASE WHEN f.is_accurate AND NOT ts.is_neutralized THEN f.lap_time_sec END), 3) AS avg_clean_race_lap_sec
    FROM fact_lap f
    JOIN dim_driver dr ON f.driver_key = dr.driver_key
    JOIN dim_team t ON f.team_key = t.team_key
    JOIN dim_session s ON f.session_key = s.session_key
    JOIN dim_track_status ts ON f.track_status_key = ts.track_status_key
    WHERE s.session_code = 'R'
    GROUP BY f.season, dr.driver_id, dr.full_name, t.team_name
),
season_points AS (
    SELECT
        snap.season,
        dr.driver_id,
        t.team_name,
        SUM(snap.points_scored_in_round) AS total_points,
        SUM(snap.races_started) AS races_started
    FROM fact_championship_snapshot snap
    JOIN dim_driver dr ON snap.driver_key = dr.driver_key
    JOIN dim_team t ON snap.team_key = t.team_key
    GROUP BY snap.season, dr.driver_id, t.team_name
)
SELECT
    sp.season,
    rp.full_name,
    sp.team_name,
    sp.races_started,
    sp.total_points,
    rp.race_laps_completed,
    rp.avg_clean_race_lap_sec
FROM season_points sp
LEFT JOIN race_pace rp
  ON sp.season = rp.season
 AND sp.driver_id = rp.driver_id
 AND sp.team_name = rp.team_name
ORDER BY sp.season, sp.total_points DESC;

-- 8. Reliability Analysis: Finish Status Breakdown by Season & Constructor
SELECT
    snap.season,
    t.team_name,
    fs.status_category,
    COUNT(*) AS race_entries
FROM fact_championship_snapshot snap
JOIN dim_team t ON snap.team_key = t.team_key
JOIN dim_finish_status fs ON snap.finish_status_key = fs.finish_status_key
GROUP BY snap.season, t.team_name, fs.status_category
ORDER BY snap.season, t.team_name, race_entries DESC;
