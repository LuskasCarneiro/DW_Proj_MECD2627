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

CREATE TABLE IF NOT EXISTS dim_date (
    date_key      INTEGER PRIMARY KEY,
    full_date     DATE NOT NULL UNIQUE,
    year          INTEGER NOT NULL,
    quarter       INTEGER NOT NULL,
    month         INTEGER NOT NULL,
    month_name    VARCHAR NOT NULL,
    day           INTEGER NOT NULL,
    day_of_week   INTEGER NOT NULL,
    day_name      VARCHAR NOT NULL,
    is_weekend    BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_driver (
    driver_key    INTEGER PRIMARY KEY,
    driver_id     VARCHAR NOT NULL,
    abbreviation  VARCHAR,
    driver_number VARCHAR,
    first_name    VARCHAR,
    last_name     VARCHAR,
    full_name     VARCHAR NOT NULL,
    nationality   VARCHAR,
    team_id       VARCHAR NOT NULL,
    team_name     VARCHAR NOT NULL,
    valid_from    DATE NOT NULL,
    valid_to      DATE NOT NULL DEFAULT DATE '9999-12-31',
    is_current    BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS dim_team (
    team_key      INTEGER PRIMARY KEY,
    team_id       VARCHAR NOT NULL,
    team_name     VARCHAR NOT NULL,
    team_color    VARCHAR,
    valid_from    DATE NOT NULL,
    valid_to      DATE NOT NULL DEFAULT DATE '9999-12-31',
    is_current    BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS dim_circuit (
    circuit_key         INTEGER PRIMARY KEY,
    circuit_natural_key VARCHAR NOT NULL UNIQUE,
    event_name          VARCHAR NOT NULL,
    official_event_name VARCHAR,
    location            VARCHAR NOT NULL,
    country             VARCHAR NOT NULL,
    event_format        VARCHAR
);

CREATE TABLE IF NOT EXISTS dim_session (
    session_key      INTEGER PRIMARY KEY,
    session_code     VARCHAR NOT NULL UNIQUE,
    session_name     VARCHAR NOT NULL,
    session_category VARCHAR NOT NULL,
    awards_points    BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_compound (
    compound_key      INTEGER PRIMARY KEY,
    compound_code     VARCHAR NOT NULL UNIQUE,
    compound_category VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_track_status (
    track_status_key INTEGER PRIMARY KEY,
    status_code      VARCHAR NOT NULL UNIQUE,
    status_name      VARCHAR NOT NULL,
    is_neutralized   BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_weather (
    weather_key         INTEGER PRIMARY KEY,
    weather_natural_key VARCHAR NOT NULL UNIQUE,
    is_raining          BOOLEAN NOT NULL,
    rain_label          VARCHAR NOT NULL,
    track_temp_band     VARCHAR NOT NULL,
    air_temp_band       VARCHAR NOT NULL,
    wind_band           VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_finish_status (
    finish_status_key INTEGER PRIMARY KEY,
    status_text       VARCHAR NOT NULL UNIQUE,
    status_category   VARCHAR NOT NULL,
    is_finished       BOOLEAN NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_lap (
    lap_fact_key     BIGINT PRIMARY KEY,
    date_key         INTEGER NOT NULL REFERENCES dim_date(date_key),
    driver_key       INTEGER NOT NULL,
    team_key         INTEGER NOT NULL,
    circuit_key      INTEGER NOT NULL REFERENCES dim_circuit(circuit_key),
    session_key      INTEGER NOT NULL REFERENCES dim_session(session_key),
    compound_key     INTEGER NOT NULL REFERENCES dim_compound(compound_key),
    track_status_key INTEGER NOT NULL REFERENCES dim_track_status(track_status_key),
    weather_key      INTEGER NOT NULL REFERENCES dim_weather(weather_key),
    season           INTEGER NOT NULL,
    round_number     INTEGER NOT NULL,
    lap_number       INTEGER NOT NULL,
    stint_number     INTEGER,
    lap_time_sec     DOUBLE,
    sector1_time_sec DOUBLE,
    sector2_time_sec DOUBLE,
    sector3_time_sec DOUBLE,
    pit_duration_sec DOUBLE,
    lap_count        INTEGER NOT NULL DEFAULT 1,
    is_pit_lap       INTEGER NOT NULL DEFAULT 0,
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

CREATE TABLE IF NOT EXISTS fact_championship_snapshot (
    snapshot_fact_key      BIGINT PRIMARY KEY,
    date_key               INTEGER NOT NULL REFERENCES dim_date(date_key),
    driver_key             INTEGER NOT NULL,
    team_key               INTEGER NOT NULL,
    circuit_key            INTEGER NOT NULL REFERENCES dim_circuit(circuit_key),
    session_key            INTEGER NOT NULL REFERENCES dim_session(session_key),
    finish_status_key      INTEGER NOT NULL REFERENCES dim_finish_status(finish_status_key),
    season                 INTEGER NOT NULL,
    round_number           INTEGER NOT NULL,
    cumulative_points      DOUBLE NOT NULL,
    cumulative_wins        INTEGER NOT NULL,
    points_gap_to_leader   DOUBLE NOT NULL,
    race_points            DOUBLE NOT NULL DEFAULT 0,
    sprint_points          DOUBLE NOT NULL DEFAULT 0,
    points_scored_in_round DOUBLE NOT NULL DEFAULT 0,
    races_started          INTEGER NOT NULL DEFAULT 1,
    grid_position          INTEGER,
    finish_position        INTEGER,
    championship_position  INTEGER NOT NULL,
    positions_gained       INTEGER
);
