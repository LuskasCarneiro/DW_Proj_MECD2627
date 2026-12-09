# Formula 1 Data Warehouse

**Master in Data Science and Engineering (MECD) — Data Warehouses**  
Faculty of Engineering, University of Porto (FEUP)

Repository: [https://github.com/LuskasCarneiro/DW_Proj_MECD2627.git](https://github.com/LuskasCarneiro/DW_Proj_MECD2627.git)

---

## Team Members

| Name | Student ID |
| :--- | :--- |
| Alexandre Carneiro | `up202107858` |
| Marta Correia | `up202602767` |
| Catarina Aguiar | `up202205932` |

---

## Project Overview

This project designs, implements, and demonstrates a **Formula 1 Data Warehouse** built for flexible, multi-dimensional analytical querying (OLAP) across three complete Formula 1 seasons: **2024, 2025, and 2026**.

### Scope & Motivation
Selecting the **2024, 2025, and 2026** full seasons provides a rich, modern, and historically compelling dataset:
- **Cross-Regulation Comparison:** Captures the final two years of the ground-effect era (**2024–2025**) alongside the major **2026 regulation reset**, enabling direct analytical comparisons of lap pace, tire behavior, reliability, and team competitiveness across eras.
- **Real-World Slowly Changing Dimensions (SCD Type 2):** Spans high-profile driver transfers and constructor rebrands/entries across the three seasons, allowing genuine historical tracking rather than static dimension tables.
- **Complete Open-Source API Coverage:** All three seasons have full high-resolution lap, sector, stint/compound, pit stop, track status, weather, and championship feeds available for free via OpenF1 and Jolpica-F1 (no paid subscription or API key required).

The warehouse is modeled at the **atomic lap grain** across full race weekends (Practice, Qualifying, Sprint, and Race sessions), paired with a **periodic championship standings snapshot**, enabling broad analyses of race pace, tire degradation, weather impact, reliability, pit strategies, and championship progression.

### Assignment Requirements Coverage
- **> 10,000 Facts with Additive Measures:** `Fact_Lap` stores one row per driver per lap across all sessions of the 2024–2026 seasons (~200,000+ rows total), with additive measures such as lap time, sector times, pit duration, and lap count.
- **Snapshots with Semi-Additive Measures:** `Fact_Championship_Snapshot` captures driver championship standings after every Grand Prix round, with semi-additive measures (`cumulative_points`, `cumulative_wins`, `points_gap_to_leader`) that can be summed across drivers/teams within a round, but not across time.
- **Conformed Dimensions (≥ 4, including Temporal):** 9 dimensions centered around a shared temporal dimension (`Dim_Date`) and conformed dimensions across both fact tables.
- **Slowly Changing Dimensions (SCD Type 2):** Historical tracking of driver-team affiliations and constructor rebrands over time (`valid_from`, `valid_to`, `is_current`).

---

## Data Sources

- **[OpenF1 API](https://openf1.org/):** Free, open-source, zero-authentication REST API providing high-resolution timing data (`/laps`, `/stints`, `/pit`, `/weather`, `/race_control`, `/sessions`, `/drivers`, `/meetings`) for the 2024–2026 seasons.
- **[Jolpica-F1 API](https://api.jolpi.ca/ergast/f1):** Free, open-source Ergast-compatible API providing official Race and Sprint classifications, grid positions, finish statuses, and championship points.

---

## Dimensional Model Overview

![Formula 1 Data Warehouse Star / Constellation Schema](docs/star_schema.png)

### Fact Tables
1. **`fact_lap`** *(Transaction Fact — Atomic Grain: 1 row per driver, per lap, per session)*
   - **Additive measures:** `lap_time_sec`, `sector1_time_sec`, `sector2_time_sec`, `sector3_time_sec`, `pit_duration_sec`, `lap_count`, `is_pit_lap`
   - **Non-additive / contextual measures:** `tyre_life`, `is_fresh_tyre`, `is_accurate`, `speed_i1`, `speed_i2`, `speed_st`, `air_temp_c`, `track_temp_c`
2. **`fact_championship_snapshot`** *(Periodic Snapshot Fact — Grain: 1 row per driver, per Grand Prix round)*
   - **Semi-additive measures:** `cumulative_points`, `cumulative_wins`, `points_gap_to_leader`
   - **Additive measures:** `race_points`, `sprint_points`, `points_scored_in_round`, `races_started`
   - **Non-additive measures:** `grid_position`, `finish_position`, `championship_position`, `positions_gained`

### Dimensions
| Dimension | Attributes | Notes |
| :--- | :--- | :--- |
| **`dim_date`** | `date_key`, `full_date`, `year`, `quarter`, `month`, `month_name`, `day`, `day_of_week`, `day_name`, `is_weekend` | Temporal, Conformed |
| **`dim_driver`** | `driver_id`, `abbreviation`, `driver_number`, `first_name`, `last_name`, `full_name`, `nationality`, `team_name`, `valid_from`, `valid_to`, `is_current` | Conformed, **SCD Type 2** |
| **`dim_team`** | `team_id`, `team_name`, `team_color`, `valid_from`, `valid_to`, `is_current` | Conformed, **SCD Type 2** |
| **`dim_circuit`** | `event_name`, `official_event_name`, `location`, `country`, `event_format` | Conformed |
| **`dim_session`** | `session_code` (`FP1`, `FP2`, `FP3`, `Q`, `SQ`, `SS`, `S`, `R`), `session_name`, `session_category`, `awards_points` | Conformed |
| **`dim_compound`** | `compound_code` (`SOFT`, `MEDIUM`, `HARD`, `INTERMEDIATE`, `WET`, `UNKNOWN`), `compound_category` | Used by `fact_lap` |
| **`dim_track_status`** | `status_code`, `status_name` (Green, Yellow, Safety Car, VSC, Red Flag), `is_neutralized` | Used by `fact_lap` |
| **`dim_weather`** | `is_raining`, `rain_label`, `track_temp_band`, `air_temp_band`, `wind_band` | Used by `fact_lap` |
| **`dim_finish_status`** | `status_text`, `status_category` (Finished, Lapped, Accident/Collision, Mechanical, Disqualified/DNS, Other DNF), `is_finished` | Used by `fact_championship_snapshot` |

### Dimensional Bus Matrix

| Fact Table | `Dim_Date` | `Dim_Driver` | `Dim_Team` | `Dim_Circuit` | `Dim_Session` | `Dim_Compound` | `Dim_Track_Status` | `Dim_Weather` | `Dim_Finish_Status` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`Fact_Lap`** | X | X | X | X | X | X | X | X | |
| **`Fact_Championship_Snapshot`** | X | X | X | X | X | | | | X |

---

## Tech Stack

- **ETL & Data Processing:** Python (`pandas`, `requests`) with local JSON disk caching (`data/api_cache/`)
- **Data Warehouse Engine:** **DuckDB** (open-source, embedded columnar OLAP engine — reproducible local setup)
- **Visualization / BI:** *TBD*

---

## Project Structure

```text
├── docs/
│   ├── report_sections_1_to_5.md
│   └── star_schema.png
├── sql/
│   ├── schema.sql
│   └── sample_olap_queries.sql
├── etl/
│   ├── __init__.py
│   ├── config.py
│   ├── db.py
│   ├── dimensions.py
│   ├── extract.py
│   ├── transform.py
│   └── run_etl.py
├── data/                         # Generated locally (gitignored)
│   ├── f1_dw.duckdb
│   └── api_cache/
├── requirements.txt
└── README.md
```

- **`docs/` — Documentation & Diagrams**
  - [`docs/star_schema.png`](docs/star_schema.png): Visual diagram of the Constellation Schema (2 fact tables + 9 dimensions).
  - [`docs/report_sections_1_to_5.md`](docs/report_sections_1_to_5.md): Report draft covering Sections 1–4 (subject & goals, bus matrix & data dictionary, dimensional model explanation, data sources & ETL) and the starter Section 5.
- **`sql/` — Schema & Analytical Queries**
  - [`sql/schema.sql`](sql/schema.sql): DuckDB DDL script defining all sequences, 9 dimension tables, and 2 fact tables (`fact_lap` and `fact_championship_snapshot`).
  - [`sql/sample_olap_queries.sql`](sql/sample_olap_queries.sql): Starter suite of 8 OLAP queries demonstrating row-count audits, `ROLLUP`, `CUBE`, SCD Type 2 history, semi-additive snapshots, drill-across, and reliability analysis.
- **`etl/` — Python ETL Pipeline**
  - [`etl/config.py`](etl/config.py): Central settings (paths, seasons `2024–2026`, OpenF1 & Jolpica-F1 URLs, session code mappings, and canonical team lineages for constructor rebrands).
  - [`etl/db.py`](etl/db.py): DuckDB connection helper (`--reset` support) and schema initialization from `sql/schema.sql`.
  - [`etl/extract.py`](etl/extract.py): HTTP client for OpenF1 and Jolpica-F1 with local JSON disk caching (`data/api_cache/`), rate-limiting, and automatic retry backoff.
  - [`etl/transform.py`](etl/transform.py): Data cleaning and enrichment (driver ID normalization, tire/stint mapping, pit-stop cleaning, weather bucketing, finish-status categorization, and timestamp alignment of weather & track status onto each lap).
  - [`etl/dimensions.py`](etl/dimensions.py): Static dimension seeding, in-memory key lookups, and SCD Type 2 upsert logic for `dim_driver` and `dim_team`.
  - [`etl/run_etl.py`](etl/run_etl.py): Main CLI entrypoint that orchestrates the chronological Extract → Transform → Load across seasons, rounds, and sessions.
- **`data/` — Local Generated Files *(gitignored)***
  - `data/f1_dw.duckdb`: The local DuckDB Data Warehouse database generated by running the ETL.
  - `data/api_cache/`: Cached raw JSON responses from OpenF1 and Jolpica-F1 so re-runs are fast and offline.
- **Root**
  - [`requirements.txt`](requirements.txt): Python dependencies (`duckdb`, `pandas`, `requests`, etc.).
  - [`README.md`](README.md): Project overview, setup instructions, and deliverables checklist.

---

## Getting Started

```bash
git clone https://github.com/LuskasCarneiro/DW_Proj_MECD2627.git
cd DW_Proj_MECD2627

# 1. Create virtual environment and install dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 2. Quick smoke test (Round 1 of 2024, 2025, 2026 — Qualifying & Race)
.venv/bin/python -m etl.run_etl --seasons 2024 2025 2026 --rounds 1 --sessions Q R --reset

# 3. Full 3-season build (2024, 2025, 2026 — all weekend sessions)
.venv/bin/python -m etl.run_etl --seasons 2024 2025 2026 --reset
```

The warehouse is generated locally at `data/f1_dw.duckdb` (gitignored so every team member reproduces it cleanly from the ETL pipeline).

### Querying the Warehouse

Sample OLAP queries (`ROLLUP`, `CUBE`, SCD Type 2 history, semi-additive snapshots, drill-across, and reliability analysis) are provided in [`sql/sample_olap_queries.sql`](sql/sample_olap_queries.sql):

```bash
.venv/bin/python -c "import duckdb; con = duckdb.connect('data/f1_dw.duckdb', read_only=True); print(con.execute('SELECT COUNT(*) FROM fact_lap').fetchone())"
```

---

## Deliverables Checklist

See [`docs/report_sections_1_to_5.md`](docs/report_sections_1_to_5.md) for the full report draft.

- [x] **1. Subject description & goals to be achieved**
- [x] **2. Planning: dimensional bus matrix, dimensions and facts dictionary**
- [x] **3. Dimensional data model (explained)**
- [x] **4. Data sources selection, extraction, transformation and loading**
- [x] **5. Querying and data analysis** *(starter OLAP queries in `sql/sample_olap_queries.sql`; additional analysis can be added)*
- [ ] **6. Visualization**
- [ ] **7. Conclusion & critical reflection (DW vs. operational databases)**
