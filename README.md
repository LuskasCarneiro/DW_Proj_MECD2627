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
- **Complete FastF1 Coverage:** All three seasons have full high-resolution timing, sector, compound, track status, and weather feeds available through FastF1 and Jolpica-F1.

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

### Fact Tables
1. **`Fact_Lap`** *(Transaction Fact — Atomic Grain: 1 row per driver, per lap, per session)*
   - **Additive measures:** `lap_time_sec`, `sector1_time_sec`, `sector2_time_sec`, `sector3_time_sec`, `pit_duration_sec`, `lap_count`
   - **Non-additive / descriptive measures:** `speed_i1`, `speed_i2`, `speed_fl`, `speed_st`, `tyre_life`, `position`
2. **`Fact_Championship_Snapshot`** *(Periodic Snapshot Fact — Grain: 1 row per driver, per race round)*
   - **Semi-additive measures:** `cumulative_points`, `cumulative_wins`, `points_gap_to_leader`
   - **Additive measures:** `points_scored_in_round`
   - **Non-additive measures:** `grid_position`, `championship_position`, `classified_position`

### Dimensions
| Dimension | Description | Notes |
| :--- | :--- | :--- |
| **`Dim_Date`** | Calendar date, season (year), month, day, day of week, round number | Temporal, Conformed |
| **`Dim_Driver`** | Driver code, full name, nationality, DOB, permanent number, team affiliation | Conformed, **SCD Type 2** |
| **`Dim_Team`** | Constructor name, nationality, team color | Conformed, **SCD Type 2** |
| **`Dim_Circuit`** | Circuit name, Grand Prix event, location, country, track length | Conformed |
| **`Dim_Session`** | Session type (FP1, FP2, FP3, Qualifying, Sprint Shootout, Sprint, Race) | Conformed |
| **`Dim_Compound`** | Tire compound (Soft, Medium, Hard, Intermediate, Wet) & dry/wet category | Used by `Fact_Lap` |
| **`Dim_Track_Status`** | Flag/track condition (Green, Yellow, Safety Car, VSC, Red Flag) | Used by `Fact_Lap` |
| **`Dim_Weather`** | Bucketed weather state (dry/rain, track & air temperature bands, wind level) | Used by `Fact_Lap` |
| **`Dim_Finish_Status`** | Race classification status (Finished, +1 Lap, Mechanical DNF, Crash DNF, DSQ) | Used by `Fact_Championship_Snapshot` |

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
├── sql/
│   ├── schema.sql              # DuckDB Star Schema DDL (9 Dimensions + 2 Fact Tables)
│   └── sample_olap_queries.sql # Analytical OLAP queries (ROLLUP, CUBE, SCD2, snapshots)
├── etl/
│   ├── config.py               # Paths, seasons, API URLs, canonical team lineages
│   ├── db.py                   # DuckDB connection & schema initialization
│   ├── dimensions.py           # Dimension seeds, lookups & SCD Type 2 upserts
│   ├── extract.py              # Disk-cached OpenF1 & Jolpica-F1 HTTP client
│   ├── transform.py            # Weather/stint/pit/track-status enrichment & bucketing
│   └── run_etl.py              # Main ETL CLI entrypoint
├── requirements.txt
└── README.md
```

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
