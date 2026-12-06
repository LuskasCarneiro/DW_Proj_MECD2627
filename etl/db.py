"""DuckDB connection and schema initialization utilities."""

from pathlib import Path
import duckdb

from etl.config import DATA_DIR, DB_PATH, SCHEMA_PATH


def get_connection(db_path: Path = DB_PATH, reset: bool = False) -> duckdb.DuckDBPyConnection:
    """Open a DuckDB connection, optionally resetting the database file."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if reset and db_path.exists():
        db_path.unlink()
        wal_path = Path(f"{db_path}.wal")
        if wal_path.exists():
            wal_path.unlink()

    con = duckdb.connect(str(db_path))
    return con


def init_schema(con: duckdb.DuckDBPyConnection, schema_path: Path = SCHEMA_PATH) -> None:
    """Execute the Star Schema DDL script against the DuckDB connection."""
    ddl = schema_path.read_text(encoding="utf-8")
    con.execute(ddl)
