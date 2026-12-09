"""Run every query of sql/analysis_queries.sql and save the results to one text file.

Usage (from the repository root):
    .venv/bin/python sql/run_analysis.py

Output: results/analysis_results.txt (also printed on screen).
"""
import re
import sys
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "f1_dw.duckdb"
SQL_PATH = ROOT / "sql" / "analysis_queries.sql"
OUT_PATH = ROOT / "results" / "analysis_results.txt"

pd.set_option("display.max_rows", None)
pd.set_option("display.max_columns", None)
pd.set_option("display.width", 250)


def split_queries(sql_text):
    """Split the file on the '-- @query <id> | <title>' marker lines."""
    parts = re.split(r"^-- @query (.+)$", sql_text, flags=re.MULTILINE)
    # parts = [header, title1, body1, title2, body2, ...]
    return [(parts[i].strip(), parts[i + 1].strip().rstrip(";")) for i in range(1, len(parts), 2)]


def main():
    if not DB_PATH.exists():
        sys.exit(f"Database not found: {DB_PATH}. Run the ETL first.")
    # not read-only: the file creates a few helper views (CREATE VIEW)
    con = duckdb.connect(str(DB_PATH))
    OUT_PATH.parent.mkdir(exist_ok=True)

    lines = []
    for title, sql in split_queries(SQL_PATH.read_text(encoding="utf-8")):
        lines.append("=" * 100)
        lines.append(title)
        lines.append("=" * 100)
        try:
            if sql.lstrip().upper().startswith("CREATE"):
                con.execute(sql)
                lines.append("(view created)")
            else:
                df = con.execute(sql).df()
                lines.append(df.to_string(index=False) if len(df) else "(no rows)")
                lines.append(f"[{len(df)} rows]")
        except Exception as exc:  # keep going so one error does not hide the other results
            lines.append(f"ERROR: {exc}")
        lines.append("")

    text = "\n".join(lines)
    OUT_PATH.write_text(text, encoding="utf-8")
    print(text)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()