"""Configuration constants for the Formula 1 Data Warehouse ETL."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SQL_DIR = PROJECT_ROOT / "sql"
SCHEMA_PATH = SQL_DIR / "schema.sql"

DATA_DIR = PROJECT_ROOT / "data"
DB_PATH = DATA_DIR / "f1_dw.duckdb"
API_CACHE_DIR = DATA_DIR / "api_cache"

DEFAULT_SEASONS = [2024, 2025, 2026]

OPENF1_BASE_URL = "https://api.openf1.org/v1"
JOLPICA_BASE_URL = "https://api.jolpi.ca/ergast/f1"
HTTP_USER_AGENT = "FEUP-MECD-F1-DataWarehouse/1.0"

# Canonical team lineage mapping so constructor rebrands share the same natural team_id
# and generate clean SCD Type 2 version history in dim_team.
TEAM_LINEAGE_MAP = {
    "red bull racing": "red_bull",
    "red bull": "red_bull",
    "ferrari": "ferrari",
    "scuderia ferrari": "ferrari",
    "mercedes": "mercedes",
    "mclaren": "mclaren",
    "aston martin": "aston_martin",
    "alpine": "alpine",
    "alpine f1 team": "alpine",
    "williams": "williams",
    "haas f1 team": "haas",
    "haas": "haas",
    "alphatauri": "racing_bulls",
    "rb": "racing_bulls",
    "rb f1 team": "racing_bulls",
    "visa cash app rb": "racing_bulls",
    "racing bulls": "racing_bulls",
    "alfa romeo": "sauber_audi",
    "kick sauber": "sauber_audi",
    "sauber": "sauber_audi",
    "stake f1 team kick sauber": "sauber_audi",
    "audi": "sauber_audi",
    "cadillac": "cadillac",
    "cadillac f1 team": "cadillac",
}

# Mapping from OpenF1 session_name values to standardized dim_session codes
SESSION_NAME_TO_CODE = {
    "Practice 1": "FP1",
    "Practice 2": "FP2",
    "Practice 3": "FP3",
    "Qualifying": "Q",
    "Sprint Shootout": "SS",
    "Sprint Qualifying": "SQ",
    "Sprint": "S",
    "Race": "R",
}
