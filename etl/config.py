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
    "racing bulls f1 team": "racing_bulls",
    "alfa romeo": "sauber_audi",
    "kick sauber": "sauber_audi",
    "sauber": "sauber_audi",
    "stake f1 team kick sauber": "sauber_audi",
    "audi": "sauber_audi",
    "audi f1 team": "sauber_audi",
    "cadillac": "cadillac",
    "cadillac f1 team": "cadillac",
    "cadillac formula 1 team": "cadillac",
}

# Jolpica constructorId -> canonical team_id (Jolpica names such as "Red Bull"
# differ from OpenF1 names such as "Red Bull Racing", so the stable id is used).
JOLPICA_CONSTRUCTOR_MAP = {
    "red_bull": "red_bull",
    "ferrari": "ferrari",
    "mercedes": "mercedes",
    "mclaren": "mclaren",
    "aston_martin": "aston_martin",
    "alpine": "alpine",
    "williams": "williams",
    "haas": "haas",
    "rb": "racing_bulls",
    "alphatauri": "racing_bulls",
    "racing_bulls": "racing_bulls",
    "sauber": "sauber_audi",
    "kick_sauber": "sauber_audi",
    "alfa": "sauber_audi",
    "audi": "sauber_audi",
    "cadillac": "cadillac",
}

# Keyword fallback for team names that are not in TEAM_LINEAGE_MAP.
# Order matters: "racing bulls" must be tested before "red bull".
TEAM_KEYWORD_RULES = [
    (("racing bull", "visa cash app", "alphatauri", "rb f1"), "racing_bulls"),
    (("red bull",), "red_bull"),
    (("sauber", "audi", "alfa romeo"), "sauber_audi"),
    (("ferrari",), "ferrari"),
    (("mercedes",), "mercedes"),
    (("mclaren",), "mclaren"),
    (("aston martin",), "aston_martin"),
    (("alpine",), "alpine"),
    (("williams",), "williams"),
    (("haas",), "haas"),
    (("cadillac",), "cadillac"),
]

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
