"""Dimension seeding, lookup, and SCD Type 2 upsert logic."""

from datetime import date, timedelta
from typing import Dict, Optional
import duckdb

from etl.transform import canonical_team_id, categorize_finish_status


STATIC_SESSIONS = [
    ("FP1", "Practice 1", "Practice", False),
    ("FP2", "Practice 2", "Practice", False),
    ("FP3", "Practice 3", "Practice", False),
    ("Q", "Qualifying", "Qualifying", False),
    ("SQ", "Sprint Qualifying", "Qualifying", False),
    ("SS", "Sprint Shootout", "Qualifying", False),
    ("S", "Sprint", "Sprint", True),
    ("R", "Race", "Race", True),
]

STATIC_COMPOUNDS = [
    ("SOFT", "Dry"),
    ("MEDIUM", "Dry"),
    ("HARD", "Dry"),
    ("INTERMEDIATE", "Wet"),
    ("WET", "Wet"),
    ("UNKNOWN", "Unknown"),
]

STATIC_TRACK_STATUSES = [
    ("1", "Green / All Clear", False),
    ("2", "Yellow Flag", False),
    ("4", "Safety Car", True),
    ("5", "Red Flag", True),
    ("6", "VSC Deployed", True),
    ("7", "VSC Ending", True),
    ("UNKNOWN", "Unknown", False),
]


class DimensionManager:
    """Manages dimension lookups, caching, and SCD Type 2 updates in DuckDB."""

    def __init__(self, con: duckdb.DuckDBPyConnection):
        self.con = con
        self._session_cache: Dict[str, int] = {}
        self._compound_cache: Dict[str, int] = {}
        self._track_status_cache: Dict[str, int] = {}
        self._date_cache: Dict[int, int] = {}
        self._circuit_cache: Dict[str, int] = {}
        self._weather_cache: Dict[str, int] = {}
        self._finish_status_cache: Dict[str, int] = {}

    def seed_static_dimensions(self) -> None:
        """Seed static conformed and reference dimensions idempotently."""
        for code, name, category, awards_points in STATIC_SESSIONS:
            self.con.execute(
                """
                INSERT INTO dim_session (session_key, session_code, session_name, session_category, awards_points)
                SELECT nextval('seq_session_key'), ?, ?, ?, ?
                WHERE NOT EXISTS (SELECT 1 FROM dim_session WHERE session_code = ?)
                """,
                [code, name, category, awards_points, code],
            )

        for code, category in STATIC_COMPOUNDS:
            self.con.execute(
                """
                INSERT INTO dim_compound (compound_key, compound_code, compound_category)
                SELECT nextval('seq_compound_key'), ?, ?
                WHERE NOT EXISTS (SELECT 1 FROM dim_compound WHERE compound_code = ?)
                """,
                [code, category, code],
            )

        for code, name, is_neutralized in STATIC_TRACK_STATUSES:
            self.con.execute(
                """
                INSERT INTO dim_track_status (track_status_key, status_code, status_name, is_neutralized)
                SELECT nextval('seq_track_status_key'), ?, ?, ?
                WHERE NOT EXISTS (SELECT 1 FROM dim_track_status WHERE status_code = ?)
                """,
                [code, name, is_neutralized, code],
            )

        self._refresh_static_caches()

    def _refresh_static_caches(self) -> None:
        self._session_cache = dict(
            self.con.execute("SELECT session_code, session_key FROM dim_session").fetchall()
        )
        self._compound_cache = dict(
            self.con.execute("SELECT compound_code, compound_key FROM dim_compound").fetchall()
        )
        self._track_status_cache = dict(
            self.con.execute("SELECT status_code, track_status_key FROM dim_track_status").fetchall()
        )
        self._date_cache = {
            r[0]: r[0] for r in self.con.execute("SELECT date_key FROM dim_date").fetchall()
        }
        self._circuit_cache = dict(
            self.con.execute("SELECT circuit_natural_key, circuit_key FROM dim_circuit").fetchall()
        )
        self._weather_cache = dict(
            self.con.execute("SELECT weather_natural_key, weather_key FROM dim_weather").fetchall()
        )
        self._finish_status_cache = dict(
            self.con.execute("SELECT status_text, finish_status_key FROM dim_finish_status").fetchall()
        )

    def get_session_key(self, session_code: str) -> int:
        return self._session_cache[session_code]

    def get_compound_key(self, compound_code: str) -> int:
        return self._compound_cache.get(compound_code, self._compound_cache["UNKNOWN"])

    def get_track_status_key(self, status_code: str) -> int:
        return self._track_status_cache.get(status_code, self._track_status_cache["UNKNOWN"])

    def get_or_create_date(self, dt: date) -> int:
        """Insert date into dim_date if missing and return date_key (YYYYMMDD)."""
        date_key = int(dt.strftime("%Y%m%d"))
        if date_key in self._date_cache:
            return date_key

        quarter = (dt.month - 1) // 3 + 1
        dow = dt.isoweekday()  # 1=Mon..7=Sun
        self.con.execute(
            """
            INSERT INTO dim_date (
                date_key, full_date, year, quarter, month, month_name,
                day, day_of_week, day_name, is_weekend
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (date_key) DO NOTHING
            """,
            [
                date_key,
                dt,
                dt.year,
                quarter,
                dt.month,
                dt.strftime("%B"),
                dt.day,
                dow,
                dt.strftime("%A"),
                dow >= 6,
            ],
        )
        self._date_cache[date_key] = date_key
        return date_key

    def get_or_create_circuit(
        self,
        event_name: str,
        official_event_name: Optional[str],
        location: str,
        country: str,
        event_format: Optional[str],
    ) -> int:
        """Insert circuit/event into dim_circuit if missing and return circuit_key."""
        nat_key = f"{location.strip().lower()}|{country.strip().lower()}"
        if nat_key in self._circuit_cache:
            return self._circuit_cache[nat_key]

        row = self.con.execute(
            "SELECT circuit_key FROM dim_circuit WHERE circuit_natural_key = ?",
            [nat_key],
        ).fetchone()
        if row:
            self._circuit_cache[nat_key] = row[0]
            return row[0]

        key = self.con.execute("SELECT nextval('seq_circuit_key')").fetchone()[0]
        self.con.execute(
            """
            INSERT INTO dim_circuit (
                circuit_key, circuit_natural_key, event_name,
                official_event_name, location, country, event_format
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [key, nat_key, event_name, official_event_name, location, country, event_format],
        )
        self._circuit_cache[nat_key] = key
        return key

    def get_or_create_weather(
        self,
        is_raining: bool,
        rain_label: str,
        track_temp_band: str,
        air_temp_band: str,
        wind_band: str,
    ) -> int:
        """Insert bucketed weather combination if missing and return weather_key."""
        nat_key = f"{rain_label}|{track_temp_band}|{air_temp_band}|{wind_band}"
        if nat_key in self._weather_cache:
            return self._weather_cache[nat_key]

        row = self.con.execute(
            "SELECT weather_key FROM dim_weather WHERE weather_natural_key = ?",
            [nat_key],
        ).fetchone()
        if row:
            self._weather_cache[nat_key] = row[0]
            return row[0]

        key = self.con.execute("SELECT nextval('seq_weather_key')").fetchone()[0]
        self.con.execute(
            """
            INSERT INTO dim_weather (
                weather_key, weather_natural_key, is_raining, rain_label,
                track_temp_band, air_temp_band, wind_band
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [key, nat_key, is_raining, rain_label, track_temp_band, air_temp_band, wind_band],
        )
        self._weather_cache[nat_key] = key
        return key

    def get_or_create_finish_status(self, status_text: str) -> int:
        """Insert finish status into dim_finish_status if missing and return finish_status_key."""
        cleaned = str(status_text).strip() if status_text else "Unknown"
        if cleaned in self._finish_status_cache:
            return self._finish_status_cache[cleaned]

        row = self.con.execute(
            "SELECT finish_status_key FROM dim_finish_status WHERE status_text = ?",
            [cleaned],
        ).fetchone()
        if row:
            self._finish_status_cache[cleaned] = row[0]
            return row[0]

        category, is_finished = categorize_finish_status(cleaned)
        key = self.con.execute("SELECT nextval('seq_finish_status_key')").fetchone()[0]
        self.con.execute(
            """
            INSERT INTO dim_finish_status (
                finish_status_key, status_text, status_category, is_finished
            )
            VALUES (?, ?, ?, ?)
            """,
            [key, cleaned, category, is_finished],
        )
        self._finish_status_cache[cleaned] = key
        return key

    def upsert_team_scd2(
        self,
        team_name: str,
        team_color: Optional[str],
        effective_date: date,
    ) -> int:
        """SCD Type 2 upsert for dim_team. Tracks constructor rebrands by canonical team_id."""
        cleaned_name = str(team_name).strip() if team_name else "Unknown"
        team_id = canonical_team_id(cleaned_name)
        cleaned_color = str(team_color).strip() if team_color else None

        current = self.con.execute(
            """
            SELECT team_key, team_name, team_color, valid_from
            FROM dim_team
            WHERE team_id = ? AND is_current = TRUE
            """,
            [team_id],
        ).fetchone()

        if current is None:
            new_key = self.con.execute("SELECT nextval('seq_team_key')").fetchone()[0]
            self.con.execute(
                """
                INSERT INTO dim_team (
                    team_key, team_id, team_name, team_color,
                    valid_from, valid_to, is_current
                )
                VALUES (?, ?, ?, ?, ?, DATE '9999-12-31', TRUE)
                """,
                [new_key, team_id, cleaned_name, cleaned_color, effective_date],
            )
            return new_key

        curr_key, curr_name, curr_color, curr_valid_from = current
        if curr_name.strip().lower() == cleaned_name.lower():
            # Fill missing color without creating a new SCD2 version
            if not curr_color and cleaned_color:
                self.con.execute(
                    "UPDATE dim_team SET team_color = ? WHERE team_key = ?",
                    [cleaned_color, curr_key],
                )
            return curr_key

        # Tracked attribute (team_name) changed -> expire old version and insert new version
        close_date = max(curr_valid_from, effective_date - timedelta(days=1))
        self.con.execute(
            """
            UPDATE dim_team
            SET valid_to = ?, is_current = FALSE
            WHERE team_key = ?
            """,
            [close_date, curr_key],
        )
        new_key = self.con.execute("SELECT nextval('seq_team_key')").fetchone()[0]
        self.con.execute(
            """
            INSERT INTO dim_team (
                team_key, team_id, team_name, team_color,
                valid_from, valid_to, is_current
            )
            VALUES (?, ?, ?, ?, ?, DATE '9999-12-31', TRUE)
            """,
            [new_key, team_id, cleaned_name, cleaned_color, effective_date],
        )
        return new_key

    def upsert_driver_scd2(
        self,
        driver_id: str,
        abbreviation: Optional[str],
        driver_number: Optional[str],
        first_name: Optional[str],
        last_name: Optional[str],
        full_name: str,
        nationality: Optional[str],
        team_name: str,
        effective_date: date,
    ) -> int:
        """SCD Type 2 upsert for dim_driver. Tracks team switches and racing number changes."""
        cleaned_id = str(driver_id).strip().lower()
        cleaned_abbr = str(abbreviation).strip().upper() if abbreviation else None
        cleaned_num = str(driver_number).strip() if driver_number else None
        cleaned_team = str(team_name).strip() if team_name else "Unknown"
        cleaned_full = str(full_name).strip() if full_name else (cleaned_abbr or cleaned_id)

        current = self.con.execute(
            """
            SELECT driver_key, team_name, driver_number, valid_from
            FROM dim_driver
            WHERE driver_id = ? AND is_current = TRUE
            """,
            [cleaned_id],
        ).fetchone()

        if current is None:
            new_key = self.con.execute("SELECT nextval('seq_driver_key')").fetchone()[0]
            self.con.execute(
                """
                INSERT INTO dim_driver (
                    driver_key, driver_id, abbreviation, driver_number,
                    first_name, last_name, full_name, nationality, team_name,
                    valid_from, valid_to, is_current
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, DATE '9999-12-31', TRUE)
                """,
                [
                    new_key,
                    cleaned_id,
                    cleaned_abbr,
                    cleaned_num,
                    first_name,
                    last_name,
                    cleaned_full,
                    nationality,
                    cleaned_team,
                    effective_date,
                ],
            )
            return new_key

        curr_key, curr_team, curr_num, curr_valid_from = current
        team_changed = curr_team.strip().lower() != cleaned_team.lower()
        num_changed = (cleaned_num is not None) and (curr_num is not None) and (curr_num != cleaned_num)

        if not team_changed and not num_changed:
            return curr_key

        # Tracked attribute changed -> expire old version and insert new version
        close_date = max(curr_valid_from, effective_date - timedelta(days=1))
        self.con.execute(
            """
            UPDATE dim_driver
            SET valid_to = ?, is_current = FALSE
            WHERE driver_key = ?
            """,
            [close_date, curr_key],
        )
        new_key = self.con.execute("SELECT nextval('seq_driver_key')").fetchone()[0]
        self.con.execute(
            """
            INSERT INTO dim_driver (
                driver_key, driver_id, abbreviation, driver_number,
                first_name, last_name, full_name, nationality, team_name,
                valid_from, valid_to, is_current
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, DATE '9999-12-31', TRUE)
            """,
            [
                new_key,
                cleaned_id,
                cleaned_abbr,
                cleaned_num,
                first_name,
                last_name,
                cleaned_full,
                nationality,
                cleaned_team,
                effective_date,
            ],
        )
        return new_key
