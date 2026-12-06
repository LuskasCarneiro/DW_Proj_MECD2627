-- =============================================================================
-- Formula 1 Data Warehouse — DuckDB Star Schema DDL
-- MECD Data Warehouses (FEUP)
--
-- Architecture:
--   - 9 Dimensions (including Temporal Dim_Date & SCD Type 2 on Dim_Driver / Dim_Team)
--   - 2 Fact Tables:
--       1. fact_lap (Transaction Fact, atomic grain, additive measures)
--       2. fact_championship_snapshot (Periodic Snapshot, semi-additive measures)
-- =============================================================================

-- Sequences for surrogate keys
CREATE SEQUENCE IF NOT EXISTS seq_driver_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_team_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_circuit_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_session_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_compound_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_track_status_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_weather_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_finish_status_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_lap_fact_key START 1;
CREATE SEQUENCE IF NOT EXISTS seq_snapshot_fact_key START 1;

-- =============================================================================
-- DIMENSIONS
-- =============================================================================

-- 1. Temporal Dimension (Conformed)
CREATE TABLE IF NOT EXISTS dim_date (
    date_key      INTEGER PRIMARY KEY,         -- YYYYMMDD
    full_date     DATE NOT NULL UNIQUE,
    year          INTEGER NOT NULL,            -- Calendar / F1 Season year
    quarter       INTEGER NOT NULL,
    month         INTEGER NOT NULL,
    month_name    VARCHAR NOT NULL,
    day           INTEGER NOT NULL,
    day_of_week   INTEGER NOT NULL,            -- 1 = Monday .. 7 = Sunday
    day_name      VARCHAR NOT NULL,
    is_weekend    BOOLEAN NOT NULL
);

-- 2. Driver Dimension (Conformed, SCD Type 2)
-- Tracks historical changes in driver team affiliation and racing number.
CREATE TABLE IF NOT EXISTS dim_driver (
    driver_key    INTEGER PRIMARY KEY,
    driver_id     VARCHAR NOT NULL,            -- Natural key (e.g., 'hamilton', 'verstappen')
    abbreviation  VARCHAR,                     -- 3-letter FIA code (e.g., 'HAM', 'VER')
    driver_number VARCHAR,                     -- Tracked by SCD Type 2
    first_name    VARCHAR,
    last_name     VARCHAR,
    full_name     VARCHAR NOT NULL,
    nationality   VARCHAR,
    team_name     VARCHAR NOT NULL,            -- Tracked by SCD Type 2 (driver switches teams)
    valid_from    DATE NOT NULL,
    valid_to      DATE NOT NULL DEFAULT DATE '9999-12-31',
    is_current    BOOLEAN NOT NULL DEFAULT TRUE
);

-- 3. Team / Constructor Dimension (Conformed, SCD Type 2)
-- Tracks constructor rebrands (e.g., RB -> Racing Bulls, Kick Sauber -> Audi).
CREATE TABLE IF NOT EXISTS dim_team (
    team_key      INTEGER PRIMARY KEY,
    team_id       VARCHAR NOT NULL,            -- Canonical constructor lineage ID
    team_name     VARCHAR NOT NULL,            -- Tracked by SCD Type 2
    team_color    VARCHAR,                     -- Hex color code from FastF1
    valid_from    DATE NOT NULL,
    valid_to      DATE NOT NULL DEFAULT DATE '9999-12-31',
    is_current    BOOLEAN NOT NULL DEFAULT TRUE
);

-- 4. Circuit / Grand Prix Dimension (Conformed)
CREATE TABLE IF NOT EXISTS dim_circuit (
    circuit_key         INTEGER PRIMARY KEY,
    circuit_natural_key VARCHAR NOT NULL UNIQUE,
    event_name          VARCHAR NOT NULL,
    official_event_name VARCHAR,
    location            VARCHAR NOT NULL,
    country             VARCHAR NOT NULL,
    event_format        VARCHAR
);

-- 5. Session Dimension (Conformed)
CREATE TABLE IF NOT EXISTS dim_session (
    session_key      INTEGER PRIMARY KEY,
    session_code     VARCHAR NOT NULL UNIQUE,  -- FP1, FP2, FP3, Q, SQ, SS, S, R
    session_name     VARCHAR NOT NULL,
    session_category VARCHAR NOT NULL,         -- Practice, Qualifying, Sprint, Race
    awards_points    BOOLEAN NOT NULL
);

-- 6. Tire Compound Dimension
CREATE TABLE IF NOT EXISTS dim_compound (
    compound_key      INTEGER PRIMARY KEY,
    compound_code     VARCHAR NOT NULL UNIQUE, -- SOFT, MEDIUM, HARD, INTERMEDIATE, WET, UNKNOWN
    compound_category VARCHAR NOT NULL         -- Dry, Wet, Unknown
);

-- 7. Track Status Dimension
CREATE TABLE IF NOT EXISTS dim_track_status (
    track_status_key INTEGER PRIMARY KEY,
    status_code      VARCHAR NOT NULL UNIQUE,  -- 1, 2, 4, 5, 6, 7, MIXED, UNKNOWN
    status_name      VARCHAR NOT NULL,
    is_neutralized   BOOLEAN NOT NULL          -- TRUE for SC, VSC, Red Flag
);

-- 8. Weather Dimension (Bucketed environmental conditions)
CREATE TABLE IF NOT EXISTS dim_weather (
    weather_key         INTEGER PRIMARY KEY,
    weather_natural_key VARCHAR NOT NULL UNIQUE,
    is_raining          BOOLEAN NOT NULL,
    rain_label          VARCHAR NOT NULL,      -- Dry, Wet
    track_temp_band     VARCHAR NOT NULL,
    air_temp_band       VARCHAR NOT NULL,
    wind_band           VARCHAR NOT NULL
);

-- 9. Finish Status Dimension
CREATE TABLE IF NOT EXISTS dim_finish_status (
    finish_status_key INTEGER PRIMARY KEY,
    status_text       VARCHAR NOT NULL UNIQUE, -- Finished, +1 Lap, Collision, Engine, etc.
    status_category   VARCHAR NOT NULL,        -- Finished, Lapped, Accident/Collision, Mechanical, Disqualified/DNS, Other DNF
    is_finished       BOOLEAN NOT NULL
);

-- =============================================================================
-- FACT TABLES
-- =============================================================================

-- 1. Transaction Fact: Atomic Lap Grain
--    Grain: 1 row per driver, per lap, per session, per Grand Prix round.
--    Note: FK constraints on dim_driver and dim_team are enforced at ETL level
--          because DuckDB executes SCD Type 2 UPDATEs as DELETE+INSERT.
CREATE TABLE IF NOT EXISTS fact_lap (
    lap_fact_key     BIGINT PRIMARY KEY,

    -- Dimension Foreign Keys
    date_key         INTEGER NOT NULL REFERENCES dim_date(date_key),
    driver_key       INTEGER NOT NULL,
    team_key         INTEGER NOT NULL,
    circuit_key      INTEGER NOT NULL REFERENCES dim_circuit(circuit_key),
    session_key      INTEGER NOT NULL REFERENCES dim_session(session_key),
    compound_key     INTEGER NOT NULL REFERENCES dim_compound(compound_key),
    track_status_key INTEGER NOT NULL REFERENCES dim_track_status(track_status_key),
    weather_key      INTEGER NOT NULL REFERENCES dim_weather(weather_key),

    -- Degenerate Dimensions
    season           INTEGER NOT NULL,
    round_number     INTEGER NOT NULL,
    lap_number       INTEGER NOT NULL,
    stint_number     INTEGER,

    -- Additive Measures
    lap_time_sec     DOUBLE,
    sector1_time_sec DOUBLE,
    sector2_time_sec DOUBLE,
    sector3_time_sec DOUBLE,
    pit_duration_sec DOUBLE,
    lap_count        INTEGER NOT NULL DEFAULT 1,
    is_pit_lap       INTEGER NOT NULL DEFAULT 0,

    -- Non-Additive / Contextual Measures
    tyre_life        INTEGER,
    is_fresh_tyre    BOOLEAN,
    is_accurate      BOOLEAN,
    is_deleted       BOOLEAN,
    position         INTEGER,
    speed_i1         DOUBLE,
    speed_i2         DOUBLE,
    speed_fl         DOUBLE,
    speed_st         DOUBLE,
    air_temp_c       DOUBLE,
    track_temp_c     DOUBLE
);

-- 2. Periodic Snapshot Fact: Championship Standings After Each Grand Prix Round
--    Grain: 1 row per driver, per Grand Prix round, per season.
--    Semi-additive measures (cumulative_points, cumulative_wins, points_gap_to_leader)
--    can be summed across drivers/teams within a single round, but NOT across rounds.
CREATE TABLE IF NOT EXISTS fact_championship_snapshot (
    snapshot_fact_key      BIGINT PRIMARY KEY,

    -- Dimension Foreign Keys (Conformed with fact_lap + dim_finish_status)
    date_key               INTEGER NOT NULL REFERENCES dim_date(date_key),
    driver_key             INTEGER NOT NULL,
    team_key               INTEGER NOT NULL,
    circuit_key            INTEGER NOT NULL REFERENCES dim_circuit(circuit_key),
    session_key            INTEGER NOT NULL REFERENCES dim_session(session_key),
    finish_status_key      INTEGER NOT NULL REFERENCES dim_finish_status(finish_status_key),

    -- Degenerate Dimensions
    season                 INTEGER NOT NULL,
    round_number           INTEGER NOT NULL,

    -- Semi-Additive Measures (Do NOT SUM across time/rounds!)
    cumulative_points      DOUBLE NOT NULL,
    cumulative_wins        INTEGER NOT NULL,
    points_gap_to_leader   DOUBLE NOT NULL,

    -- Additive Measures
    race_points            DOUBLE NOT NULL DEFAULT 0,
    sprint_points          DOUBLE NOT NULL DEFAULT 0,
    points_scored_in_round DOUBLE NOT NULL DEFAULT 0,
    races_started          INTEGER NOT NULL DEFAULT 1,

    -- Non-Additive Measures
    grid_position          INTEGER,
    finish_position        INTEGER,
    championship_position  INTEGER NOT NULL,
    positions_gained       INTEGER
);
