# Formula 1 Data Warehouse — Report Draft (Sections 1–4 + Partial Section 5)

**Course:** Data Warehouses — Master in Data Science and Engineering (MECD), FEUP  
**Team:** Alexandre Carneiro (`up202107858`), Marta Correia (`up202602767`), Catarina Aguiar (`up202205932`)

---

## 1. Subject Description and Goals to Be Achieved

### 1.1 Subject Description
Formula 1 (F1) is one of the most data-intensive sports in the world. Every Grand Prix weekend spans multiple track sessions—Free Practice (`FP1`, `FP2`, `FP3`), Qualifying (`Q`), Sprint Qualifying/Shootout (`SQ`/`SS`), Sprint (`S`), and the main Grand Prix Race (`R`)—generating high-frequency telemetry, timing, tire strategy, pit stop, weather, race control, and championship classification records.

While operational timing feeds and public REST APIs expose these records in fragmented, session-scoped JSON endpoints, answering cross-season analytical questions (such as how pace evolves across technical regulation changes, how tire compounds degrade under varying track temperatures, or how driver transfers affect constructor performance) requires consolidating and structuring the data for **Online Analytical Processing (OLAP)**.

This project designs and implements a **Formula 1 Data Warehouse** covering three full Formula 1 seasons: **2024, 2025, and 2026**. Selecting this 3-season window provides:
- **Cross-Regulation Analysis:** Spans the final two seasons of the ground-effect aerodynamic era (**2024–2025**) alongside the major **2026 technical regulation reset**, enabling direct multi-dimensional comparisons of lap pace, speed traps, tire behavior, and reliability across eras.
- **Real-World Historical Tracking (SCD Type 2):** Captures high-profile driver team transfers, racing number changes, and constructor rebrands/entries (e.g., *RB → Racing Bulls*, *Kick Sauber → Audi*, *Cadillac* entry) across 2024–2026.
- **Complete, Reproducible Open Data:** All three seasons are fully covered by free, zero-authentication APIs (**OpenF1** and **Jolpica-F1**), ensuring full reproducibility without paid licenses.

### 1.2 Goals to Be Achieved
The primary goal of the warehouse is to provide a clean, conformed, multi-dimensional analytical store capable of supporting flexible OLAP operations (`ROLLUP`, `CUBE`, slice-and-dice, drill-down, and drill-across) and downstream BI visualizations. Specifically, the warehouse is designed to answer analytical questions such as:

1. **Pace & Regulation Evolution:** How do clean lap times, sector splits, and speed-trap velocities compare across the 2024, 2025, and 2026 seasons, by circuit and session type?
2. **Tire & Pit Strategy:** How do tire compounds (`SOFT`, `MEDIUM`, `HARD`, `INTERMEDIATE`, `WET`) perform across different track temperature bands and weather states, and how do pit durations vary across constructors and seasons?
3. **Weather & Track Neutralization Impact:** How does rainfall, track temperature, or track neutralization (Safety Car, VSC, Red Flag) affect lap pace and session completion?
4. **Championship Progression:** How do driver and constructor championship battles evolve round-by-round across each season (cumulative points, wins, and gap to the leader)?
5. **Reliability & Finish Outcomes:** Which constructors and seasons exhibit the highest mechanical DNF vs. accident vs. classified finish rates?
6. **Historical Attribution (SCD Type 2):** How does a driver's race pace and points haul compare before and after switching teams, or a constructor's performance before and after a rebrand, without overwriting historical facts?

### 1.3 Technical & Academic Requirements Coverage
- **Large Transaction Fact Table (> 10,000 rows, additive measures):** `fact_lap` stores one row per driver, per lap, per session (~200,000+ rows across 2024–2026) with additive measures (`lap_time_sec`, sector times, `pit_duration_sec`, `lap_count`, `is_pit_lap`).
- **Periodic Snapshot Fact Table (semi-additive measures):** `fact_championship_snapshot` stores driver championship standings after every Grand Prix round with semi-additive measures (`cumulative_points`, `cumulative_wins`, `points_gap_to_leader`).
- **Conformed Dimensions (≥ 4, including Temporal):** 9 dimensions total, with 5 conformed dimensions (`dim_date`, `dim_driver`, `dim_team`, `dim_circuit`, `dim_session`) shared across both fact tables.
- **Slowly Changing Dimensions (SCD Type 2):** Implemented on both `dim_driver` and `dim_team` using `valid_from`, `valid_to`, and `is_current`.

---

## 2. Planning: Dimensional Bus Matrix, Dimensions & Facts Dictionary

### 2.1 Dimensional Bus Matrix
The Kimball Enterprise Bus Matrix below maps each business process (fact table) to its conformed and process-specific dimensions:

| Business Process (Fact Table) | Grain | `dim_date` | `dim_driver` *(SCD2)* | `dim_team` *(SCD2)* | `dim_circuit` | `dim_session` | `dim_compound` | `dim_track_status` | `dim_weather` | `dim_finish_status` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`fact_lap`** *(Transaction)* | 1 row per driver, per lap, per session, per round | **X** | **X** | **X** | **X** | **X** | **X** | **X** | **X** | |
| **`fact_championship_snapshot`** *(Periodic Snapshot)* | 1 row per driver, per Grand Prix round, per season | **X** | **X** | **X** | **X** | **X** | | | | **X** |

### 2.2 Dimensions Dictionary

#### 1. `dim_date` *(Temporal, Conformed)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `date_key` | `INTEGER` | **PK** | Smart integer surrogate key in `YYYYMMDD` format (e.g., `20240302`). |
| `full_date` | `DATE` | Natural Key (`UNIQUE`) | Calendar date of the session or race. |
| `year` | `INTEGER` | Attribute | Calendar year / Formula 1 championship season (`2024`, `2025`, `2026`). |
| `quarter` | `INTEGER` | Attribute | Calendar quarter (`1`–`4`). |
| `month` | `INTEGER` | Attribute | Calendar month number (`1`–`12`). |
| `month_name` | `VARCHAR` | Attribute | Full month name (e.g., `March`, `April`). |
| `day` | `INTEGER` | Attribute | Day of month (`1`–`31`). |
| `day_of_week` | `INTEGER` | Attribute | ISO day of week (`1` = Monday … `7` = Sunday). |
| `day_name` | `VARCHAR` | Attribute | Full weekday name (e.g., `Friday`, `Saturday`, `Sunday`). |
| `is_weekend` | `BOOLEAN` | Attribute | `TRUE` for Saturday/Sunday (`day_of_week >= 6`), else `FALSE`. |

#### 2. `dim_driver` *(Conformed, SCD Type 2)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `driver_key` | `INTEGER` | **PK** | Surrogate key generated via `seq_driver_key`. Unique per driver version. |
| `driver_id` | `VARCHAR` | Natural Key | Accent-free ASCII lowercase identifier (e.g., `lewis_hamilton`, `max_verstappen`). |
| `abbreviation` | `VARCHAR` | Attribute | 3-letter FIA driver code (e.g., `HAM`, `VER`, `NOR`). |
| `driver_number` | `VARCHAR` | **SCD2 Tracked** | Racing number (e.g., `1`, `44`, `33`). Changes trigger a new SCD2 version. |
| `first_name` | `VARCHAR` | Attribute | Driver's given name. |
| `last_name` | `VARCHAR` | Attribute | Driver's family name. |
| `full_name` | `VARCHAR` | Attribute | Normalized full name in Title Case. |
| `nationality` | `VARCHAR` | Attribute | Driver country code / nationality. |
| `team_name` | `VARCHAR` | **SCD2 Tracked** | Constructor affiliation at the time of the record. Team switches trigger a new SCD2 version. |
| `valid_from` | `DATE` | SCD2 Metadata | First effective date of this driver version. |
| `valid_to` | `DATE` | SCD2 Metadata | Last effective date (`9999-12-31` while active). |
| `is_current` | `BOOLEAN` | SCD2 Metadata | `TRUE` for the latest active version of `driver_id`, else `FALSE`. |

#### 3. `dim_team` *(Conformed, SCD Type 2)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `team_key` | `INTEGER` | **PK** | Surrogate key generated via `seq_team_key`. Unique per constructor version. |
| `team_id` | `VARCHAR` | Natural Key | Canonical constructor lineage ID (e.g., `sauber_audi`, `racing_bulls`, `ferrari`). |
| `team_name` | `VARCHAR` | **SCD2 Tracked** | Official constructor name during the validity period (e.g., `Kick Sauber` → `Audi`). |
| `team_color` | `VARCHAR` | Attribute | Hex color code from OpenF1 for consistent visualization styling. |
| `valid_from` | `DATE` | SCD2 Metadata | First effective date of this constructor name version. |
| `valid_to` | `DATE` | SCD2 Metadata | Last effective date (`9999-12-31` while active). |
| `is_current` | `BOOLEAN` | SCD2 Metadata | `TRUE` for the latest active version of `team_id`, else `FALSE`. |

#### 4. `dim_circuit` *(Conformed)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `circuit_key` | `INTEGER` | **PK** | Surrogate key generated via `seq_circuit_key`. |
| `circuit_natural_key` | `VARCHAR` | Natural Key (`UNIQUE`) | Lowercased `location|country` composite identifier. |
| `event_name` | `VARCHAR` | Attribute | Grand Prix name (e.g., `Bahrain Grand Prix`, `Japanese Grand Prix`). |
| `official_event_name` | `VARCHAR` | Attribute | Full sponsored FIA event title. |
| `location` | `VARCHAR` | Attribute | Host city or circuit locality (e.g., `Sakhir`, `Suzuka`). |
| `country` | `VARCHAR` | Attribute | Host country name. |
| `event_format` | `VARCHAR` | Attribute | Weekend format (`conventional` or `sprint_qualifying`). |

#### 5. `dim_session` *(Conformed, Static Reference)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `session_key` | `INTEGER` | **PK** | Surrogate key generated via `seq_session_key`. |
| `session_code` | `VARCHAR` | Natural Key (`UNIQUE`) | Standardized code: `FP1`, `FP2`, `FP3`, `Q`, `SQ`, `SS`, `S`, `R`. |
| `session_name` | `VARCHAR` | Attribute | Full name (`Practice 1`, `Qualifying`, `Sprint`, `Race`, etc.). |
| `session_category` | `VARCHAR` | Attribute | Rollup hierarchy level: `Practice`, `Qualifying`, `Sprint`, `Race`. |
| `awards_points` | `BOOLEAN` | Attribute | `TRUE` for `S` and `R`; `FALSE` for Practice and Qualifying. |

#### 6. `dim_compound` *(Used by `fact_lap`, Static Reference)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `compound_key` | `INTEGER` | **PK** | Surrogate key generated via `seq_compound_key`. |
| `compound_code` | `VARCHAR` | Natural Key (`UNIQUE`) | `SOFT`, `MEDIUM`, `HARD`, `INTERMEDIATE`, `WET`, `UNKNOWN`. |
| `compound_category` | `VARCHAR` | Attribute | `Dry`, `Wet`, or `Unknown`. |

#### 7. `dim_track_status` *(Used by `fact_lap`, Static Reference)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `track_status_key` | `INTEGER` | **PK** | Surrogate key generated via `seq_track_status_key`. |
| `status_code` | `VARCHAR` | Natural Key (`UNIQUE`) | FIA code: `1` (Green), `2` (Yellow), `4` (Safety Car), `5` (Red Flag), `6` (VSC Deployed), `7` (VSC Ending), `UNKNOWN`. |
| `status_name` | `VARCHAR` | Attribute | Human-readable status description. |
| `is_neutralized` | `BOOLEAN` | Attribute | `TRUE` for Safety Car, VSC, and Red Flag; `FALSE` for Green/Yellow. |

#### 8. `dim_weather` *(Used by `fact_lap`, Bucketed Mini-Dimension)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `weather_key` | `INTEGER` | **PK** | Surrogate key generated via `seq_weather_key`. |
| `weather_natural_key` | `VARCHAR` | Natural Key (`UNIQUE`) | Composite `rain_label|track_temp_band|air_temp_band|wind_band`. |
| `is_raining` | `BOOLEAN` | Attribute | `TRUE` if rainfall detected, else `FALSE`. |
| `rain_label` | `VARCHAR` | Attribute | `Dry` or `Wet`. |
| `track_temp_band` | `VARCHAR` | Attribute | `Cool (<25C)`, `Moderate (25-35C)`, `Warm (35-45C)`, `Hot (>=45C)`, `Unknown`. |
| `air_temp_band` | `VARCHAR` | Attribute | `Cool (<18C)`, `Mild (18-25C)`, `Warm (25-32C)`, `Hot (>=32C)`, `Unknown`. |
| `wind_band` | `VARCHAR` | Attribute | `Calm (<2 m/s)`, `Breezy (2-5 m/s)`, `Windy (>=5 m/s)`, `Unknown`. |

#### 9. `dim_finish_status` *(Used by `fact_championship_snapshot`)*
| Column | SQL Type | Key / Role | Description & Domain |
| :--- | :--- | :--- | :--- |
| `finish_status_key` | `INTEGER` | **PK** | Surrogate key generated via `seq_finish_status_key`. |
| `status_text` | `VARCHAR` | Natural Key (`UNIQUE`) | Official classification status (e.g., `Finished`, `+1 Lap`, `Collision`, `Engine`). |
| `status_category` | `VARCHAR` | Attribute | Grouped taxonomy: `Finished`, `Lapped`, `Accident/Collision`, `Mechanical`, `Disqualified/DNS`, `Other DNF`. |
| `is_finished` | `BOOLEAN` | Attribute | `TRUE` for `Finished` and `Lapped`; `FALSE` for all retirements/DSQ/DNS. |

---

### 2.3 Facts Dictionary

#### 1. `fact_lap` *(Transaction Fact Table)*
- **Grain:** One row per driver, per lap, per session, per Grand Prix round.

| Column | SQL Type | Role / Additivity | Description |
| :--- | :--- | :--- | :--- |
| `lap_fact_key` | `BIGINT` | **PK** | Surrogate primary key (`seq_lap_fact_key`). |
| `date_key`, `driver_key`, `team_key`, `circuit_key`, `session_key`, `compound_key`, `track_status_key`, `weather_key` | `INTEGER` | **FKs** | Foreign keys linking to the 8 dimensions of `fact_lap`. |
| `season`, `round_number`, `lap_number`, `stint_number` | `INTEGER` | **Degenerate Dims** | High-cardinality operational identifiers kept directly in the fact table for ordering and stint grouping. |
| `lap_time_sec` | `DOUBLE` | **Additive** | Total lap duration in seconds. |
| `sector1_time_sec`, `sector2_time_sec`, `sector3_time_sec` | `DOUBLE` | **Additive** | Sector 1, 2, and 3 split times in seconds. |
| `pit_duration_sec` | `DOUBLE` | **Additive** | Pit lane / stop duration in seconds (filtered to `0 < dur <= 180s`). |
| `lap_count` | `INTEGER` | **Additive** | Fact row counter (always `1`) for `SUM(lap_count)` aggregations. |
| `is_pit_lap` | `INTEGER` | **Additive** | Binary indicator (`1` if pit-in or pit-out lap, else `0`). |
| `tyre_life` | `INTEGER` | **Non-Additive** | Age of the tire set in laps at the given lap (`tyre_age_at_start + lap_offset`). |
| `is_fresh_tyre`, `is_accurate`, `is_deleted` | `BOOLEAN` | **Flags / Non-Additive** | Quality and tire-state flags (`is_accurate = TRUE` when `lap_time_sec > 0` and `is_pit_lap = 0`). |
| `position` | `INTEGER` | **Non-Additive** | Running track position (reserved / nullable). |
| `speed_i1`, `speed_i2`, `speed_fl`, `speed_st` | `DOUBLE` | **Non-Additive** | Speed trap readings (km/h) at Intermediate 1, Intermediate 2, Finish Line, and Speed Trap. |
| `air_temp_c`, `track_temp_c` | `DOUBLE` | **Non-Additive** | Exact ambient air and track surface temperatures (°C) at the lap timestamp. |

#### 2. `fact_championship_snapshot` *(Periodic Snapshot Fact Table)*
- **Grain:** One row per driver, per Grand Prix round, per season (snapshot taken immediately after each Round's Race).

| Column | SQL Type | Role / Additivity | Description |
| :--- | :--- | :--- | :--- |
| `snapshot_fact_key` | `BIGINT` | **PK** | Surrogate primary key (`seq_snapshot_fact_key`). |
| `date_key`, `driver_key`, `team_key`, `circuit_key`, `session_key`, `finish_status_key` | `INTEGER` | **FKs** | Foreign keys linking to the 5 conformed dimensions plus `dim_finish_status`. |
| `season`, `round_number` | `INTEGER` | **Degenerate Dims** | Season year and chronological round number (`1..N`). |
| `cumulative_points` | `DOUBLE` | **Semi-Additive** | Driver's season-to-date points after this round. Summable across drivers/teams within a single round, **never** across rounds. |
| `cumulative_wins` | `INTEGER` | **Semi-Additive** | Driver's season-to-date Grand Prix victories after this round. |
| `points_gap_to_leader` | `DOUBLE` | **Semi-Additive** | `leader_points - cumulative_points` at the end of the round (`0.0` for leader). |
| `race_points` | `DOUBLE` | **Additive** | Official points scored in Sunday's Grand Prix. |
| `sprint_points` | `DOUBLE` | **Additive** | Official points scored in Saturday's Sprint (if a Sprint weekend, else `0.0`). |
| `points_scored_in_round` | `DOUBLE` | **Additive** | Total points scored in the weekend (`race_points + sprint_points`). |
| `races_started` | `INTEGER` | **Additive** | Entry counter (`1`) for computing total starts and DNF rates. |
| `grid_position` | `INTEGER` | **Non-Additive** | Starting grid position. |
| `finish_position` | `INTEGER` | **Non-Additive** | Official classified finishing position. |
| `championship_position` | `INTEGER` | **Non-Additive** | Driver's Drivers' Championship rank after the round (tie-broken by wins). |
| `positions_gained` | `INTEGER` | **Non-Additive** | `grid_position - finish_position` (positive = positions gained; null for pit-lane starts where `grid = 0`). |

---

## 3. Dimensional Data Model (Explained)

![Formula 1 Data Warehouse Star / Constellation Schema](star_schema.png)

### 3.1 Constellation (Galaxy) Schema Architecture
Rather than forcing two incompatible granularities into a single wide table, the warehouse implements a **Constellation Schema** (two star schemas sharing conformed dimensions) defined in [`sql/schema.sql`](../sql/schema.sql):

1. **`fact_lap` (Transaction Fact):** Captures the finest atomic grain available—every individual lap driven by every driver in every official weekend session. Modeling at the atomic lap grain avoids premature aggregation and supports arbitrary rollups by stint, session, weekend, compound, weather, or season.
2. **`fact_championship_snapshot` (Periodic Snapshot Fact):** Captures the cumulative championship state at the end of every Grand Prix round. Separating this into a periodic snapshot cleanly models **semi-additive balances** (`cumulative_points`, `cumulative_wins`, `points_gap_to_leader`) while also preserving round-level additive scores (`race_points`, `sprint_points`, `points_scored_in_round`).

Both fact tables share **5 conformed dimensions** (`dim_date`, `dim_driver`, `dim_team`, `dim_circuit`, `dim_session`), enabling **drill-across queries** that combine lap-level race pace from `fact_lap` with championship points and reliability outcomes from `fact_championship_snapshot`.

### 3.2 Key Dimensional Design Decisions
- **Surrogate Keys Everywhere:** All dimensions use integer surrogate keys (`seq_*_key`, or `YYYYMMDD` for `dim_date`), insulating the warehouse from upstream API key discrepancies and enabling multiple historical rows per natural key for SCD Type 2.
- **Slowly Changing Dimensions (SCD Type 2) on `dim_driver` and `dim_team`:**
  - In `dim_driver`, changes in `team_name` (driver transfers) or `driver_number` expire the active row (`valid_to = effective_date - 1`, `is_current = FALSE`) and insert a new version with a new `driver_key`.
  - In `dim_team`, constructor rebrands are linked via a canonical `team_id` lineage map (`TEAM_LINEAGE_MAP` in `etl/config.py`, e.g., mapping `Kick Sauber` and `Audi` to `sauber_audi`, and `RB` and `Racing Bulls` to `racing_bulls`), allowing seamless cross-era team history while preserving the exact historical name on past facts.
  - *Implementation Note (DuckDB):* DuckDB executes `UPDATE` statements internally as `DELETE + INSERT`, which conflicts with active foreign-key constraints referencing updated dimension rows. Therefore, referential integrity for `driver_key` and `team_key` is strictly enforced in the ETL layer (`DimensionManager`), while static/insert-only dimensions carry explicit SQL `REFERENCES` constraints.
- **Bucketed Mini-Dimension (`dim_weather`) + Contextual Measures:** Continuous environmental readings (e.g., `track_temp_c = 37.4°C`) have too many distinct values to serve directly as a clean OLAP grouping dimension. We therefore discretize rainfall, track temperature, air temperature, and wind speed into meaningful analytical bands in `dim_weather` for `GROUP BY`/`CUBE` slicing, while keeping exact numeric `air_temp_c` and `track_temp_c` in `fact_lap` for correlation or regression analyses.
- **Degenerate Dimensions:** `season`, `round_number`, `lap_number`, and `stint_number` have no descriptive attributes of their own and are stored directly on the fact tables for efficient filtering and window/ordering operations without extra joins.
- **Semi-Additive Measure Discipline:** Queries against `fact_championship_snapshot` must filter to a single point in time (e.g., `MAX(round_number)` per season) before summing `cumulative_points` across drivers to compute constructor totals, and must never sum `cumulative_points` across rounds.

---

## 4. Data Sources Selection & ETL Process

### 4.1 Data Sources Selection
Two complementary, free, zero-authentication REST APIs were selected to cover both high-resolution timing data and official FIA championship classifications:

| Source | Base URL | Role in Warehouse | Endpoints Used |
| :--- | :--- | :--- | :--- |
| **[OpenF1 API](https://openf1.org/)** | `https://api.openf1.org/v1` | Primary high-resolution timing, stint, pit, weather, and race control feed for `fact_lap` and session/driver/team metadata. | `/meetings`, `/sessions`, `/drivers`, `/laps`, `/stints`, `/pit`, `/weather`, `/race_control` |
| **[Jolpica-F1 API](https://api.jolpi.ca/ergast/f1)** | `https://api.jolpi.ca/ergast/f1` | Official Ergast-compatible FIA Race & Sprint classifications, grid/finish positions, finish statuses, and championship points for `fact_championship_snapshot`. | `/{season}/races.json`, `/{season}/{round}/results.json`, `/{season}/{round}/sprint.json` |

**Why OpenF1 + Jolpica-F1 (instead of FastF1 alone or Kaggle CSVs):**
- Unlike static Kaggle exports, both APIs cover the full **2024–2026** range dynamically and reproducibly.
- OpenF1 provides clean, structured JSON endpoints for laps, stints, pit stops, weather, and race control without heavy live-timing binary decoding overhead, while Jolpica-F1 supplies authoritative championship points and mechanical/accident finish statuses not present in OpenF1 lap feeds.

### 4.2 End-to-End ETL Architecture

```mermaid
flowchart LR
    subgraph Sources["External REST APIs"]
        OF1["OpenF1 API\n(meetings, sessions, drivers,\nlaps, stints, pit, weather, race_control)"]
        JOL["Jolpica-F1 API\n(race & sprint results,\nfinish status, points)"]
    end

    subgraph Extract["1. Extract (etl/extract.py)"]
        CACHE["CachedAPIClient\nSHA-256 JSON Disk Cache\nRate-Limit 0.4s + 429 Backoff"]
    end

    subgraph Transform["2. Transform (etl/transform.py)"]
        NORM["Driver ID ASCII Normalization\nCanonical Team Lineage Map\nCompound & Finish Categorization"]
        ENRICH["Lap Enrichment\n• Stint lookup (compound, tyre_life)\n• Pit stop duration (0–180s)\n• Weather merge_asof (nearest)\n• Track Status merge_asof (backward)"]
    end

    subgraph Load["3. Load (etl/dimensions.py & etl/run_etl.py)"]
        DIMS["DimensionManager\nStatic Seeds + On-Demand Upserts\nSCD Type 2 (dim_driver, dim_team)"]
        DW[("DuckDB Warehouse\ndata/f1_dw.duckdb\n9 Dims + 2 Facts")]
    end

    OF1 --> CACHE
    JOL --> CACHE
    CACHE --> NORM
    CACHE --> ENRICH
    NORM --> DIMS
    ENRICH --> DIMS
    DIMS --> DW
```

### 4.3 Extraction (`etl/extract.py`)
- **Disk-Cached HTTP Client (`CachedAPIClient`):** Every API request `(url, sorted_params)` is hashed with SHA-256 and cached locally as JSON under `data/api_cache/`. Subsequent re-runs of the ETL read directly from disk in seconds with zero network calls.
- **Polite Rate Limiting & Resilience:** Enforces a minimum `0.4s` interval between HTTP requests, handles `404` responses by caching empty lists, and implements exponential backoff (honoring `Retry-After` headers) for `429` and `5xx` responses up to 5 retries.
- **Session Filtering:** Automatically excludes pre-season testing days (`Day 1/2/3`) and cancelled sessions, keeping only official Grand Prix weekend sessions sorted chronologically by `date_start`.

### 4.4 Transformation (`etl/transform.py`)
Key data quality and integration challenges resolved during transformation include:
1. **Cross-API Entity Reconciliation:** OpenF1 and Jolpica format driver names differently (accents, capitalization, racing numbers). `normalize_driver_id()` applies Unicode `NFKD` decomposition to strip diacritics and produce a uniform ASCII key (e.g., `nico_hulkenberg`), guaranteeing 100% driver alignment between both APIs. When loading `fact_championship_snapshot`, OpenF1 team names/colors are preferred when available so SCD2 keys match `fact_lap` seamlessly.
2. **Stint & Tire Enrichment:** Maps each `(driver_number, lap_number)` against OpenF1 `/stints` intervals (`lap_start..lap_end`) to derive `stint_number`, normalized `compound`, exact `tyre_life = tyre_age_at_start + (lap_number - lap_start)`, and `is_fresh_tyre = (tyre_age_at_start == 0)`.
3. **Pit Stop Cleaning:** Joins `/pit` records on `(driver_number, lap_number)`, falling back to `lane_duration` if `pit_duration` is null, filtering outlier values outside `(0, 180]` seconds, and flagging both pit-in and pit-out laps with `is_pit_lap = 1`.
4. **Temporal Alignment via `pandas.merge_asof`:**
   - **Weather:** Aligned using `merge_asof(..., direction="nearest")` on UTC lap start timestamp vs. weather sensor timestamps, then discretized into `dim_weather` bands via `bucket_weather()`.
   - **Track Status:** OpenF1 `/race_control` messages (Red Flag, Safety Car, VSC Deployed/Ending, Yellow, Green/Track Clear) are parsed into a chronological state timeline and joined to laps via `merge_asof(..., direction="backward")`, defaulting to Green (`'1'`) when no prior flag event occurred.
5. **Clean Lap Quality Flag:** Derives `is_accurate = (lap_time_sec IS NOT NULL AND lap_time_sec > 0 AND is_pit_lap = 0)` so OLAP pace queries can reliably exclude pit in/out and incomplete laps.
6. **Finish Status Taxonomy:** Categorizes free-text Jolpica statuses into 6 clean reliability groups (`Finished`, `Lapped`, `Accident/Collision`, `Mechanical`, `Disqualified/DNS`, `Other DNF`) plus `is_finished`.

### 4.5 Loading (`etl/dimensions.py`, `etl/db.py`, `etl/run_etl.py`)
- **Strict Chronological Execution:** Seasons (`2024 → 2025 → 2026`), rounds (`1..N`), and sessions (`FP1 → ... → R`) are processed strictly in chronological order so that SCD Type 2 effective dates (`valid_from` / `valid_to`) and running championship totals (`season_cum_points`, `season_cum_wins`) are computed accurately.
- **Idempotency:** Before inserting laps for a session or snapshots for a round, existing rows for that `(season, round_number[, session_key])` are deleted, allowing safe partial or incremental re-runs without duplicate facts.
- **Bulk DuckDB Ingestion:** Prepared rows are staged as a Pandas DataFrame (`stage_df`) and bulk-inserted into DuckDB via `INSERT INTO ... SELECT nextval(...), ... FROM stage_df` for high throughput.

### 4.6 Final Warehouse Load Summary (2024–2026 Full Build)
- **Database file:** `data/f1_dw.duckdb` (`24 MB`, cleanly checkpointed)
- **Coverage:** 3 complete seasons (`2024`: 24 rounds / 120 sessions, `2025`: 24 rounds / 120 sessions, `2026`: 23 rounds / 115 sessions — **355 official sessions total**)

| Table | Type | Row Count |
| :--- | :--- | ---: |
| `fact_lap` | Transaction Fact | **197,105** |
| `fact_championship_snapshot` | Periodic Snapshot Fact | **1,464** |
| `dim_date` | Dimension (Temporal, Conformed) | **213** |
| `dim_driver` | Dimension (Conformed, SCD Type 2) | **91** |
| `dim_team` | Dimension (Conformed, SCD Type 2) | **13** |
| `dim_circuit` | Dimension (Conformed) | **29** |
| `dim_session` | Dimension (Conformed, Static) | **8** |
| `dim_compound` | Dimension (Static) | **6** |
| `dim_track_status` | Dimension (Static) | **7** |
| `dim_weather` | Dimension (Bucketed Mini-Dim) | **53** |
| `dim_finish_status` | Dimension | **5** |

---

## 5. Querying and Data Analysis *(Starter Set — Partial)*

A starter suite of 8 OLAP SQL queries is implemented in [`sql/sample_olap_queries.sql`](../sql/sample_olap_queries.sql) to validate the dimensional model and demonstrate core OLAP constructs:
1. **Warehouse Row Counts:** Audit across all 2 fact tables and 9 dimensions.
2. **OLAP `ROLLUP`:** Total laps, average clean lap time, and track hours rolled up by `Season → Session Category`.
3. **OLAP `CUBE`:** Cross-tabulation of race pace and speed trap velocity by `Tire Compound × Weather (Dry/Wet)`.
4. **SCD Type 2 Driver History:** Lists drivers with multiple historical versions (team transfers / number changes) with `valid_from` and `valid_to`.
5. **SCD Type 2 Constructor Rebrands:** Lists constructors that changed names across 2024–2026 under the same `team_id`.
6. **Semi-Additive Snapshot Query:** Constructor cumulative points and wins at the final round of each season (summing across drivers within a single round only).
7. **Drill-Across Query:** Combines clean race pace (`fact_lap`) with championship points and starts (`fact_championship_snapshot`) via conformed dimensions (`dim_date`, `dim_driver`, `dim_team`).
8. **Reliability Analysis:** Finish status category breakdown by season and constructor.

---

## Project Checklist
- [x] **1. Subject description & goals to be achieved**
- [x] **2. Planning: dimensional bus matrix, dimensions & facts dictionary**
- [x] **3. Dimensional data model (explained)**
- [x] **4. Data sources selection, extraction, transformation & loading**
- [~] **5. Querying and data analysis** *(starter OLAP queries in `sql/sample_olap_queries.sql`)*
- [ ] **6. Visualization**
- [ ] **7. Conclusion & critical reflection (DW vs. operational databases)**
