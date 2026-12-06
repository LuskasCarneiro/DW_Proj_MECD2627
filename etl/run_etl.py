"""Main CLI entrypoint for the Formula 1 Data Warehouse ETL pipeline (OpenF1 + Jolpica).

Usage examples:
    # Quick smoke test (Round 1 of 2024 & 2025, Qualifying + Race):
    .venv/bin/python -m etl.run_etl --seasons 2024 2025 --rounds 1 --sessions Q R --reset

    # Full 3-season build (2024, 2025, 2026 — all weekend sessions):
    .venv/bin/python -m etl.run_etl --seasons 2024 2025 2026 --reset
"""

import argparse
import logging
from datetime import date
from typing import Dict, List, Optional, Tuple
import pandas as pd

from etl.config import DEFAULT_SEASONS
from etl.db import get_connection, init_schema
from etl.dimensions import DimensionManager
from etl.extract import CachedAPIClient
from etl.transform import (
    bucket_weather,
    enrich_openf1_laps,
    normalize_driver_id,
    safe_float,
    safe_int,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("etl")


def _build_driver_meta_from_openf1(drivers_df: pd.DataFrame) -> Dict[int, dict]:
    """Build driver_number -> metadata dict from OpenF1 /drivers response."""
    meta: Dict[int, dict] = {}
    if drivers_df is None or drivers_df.empty:
        return meta

    for row in drivers_df.itertuples(index=False):
        drv_num = safe_int(getattr(row, "driver_number", None))
        if drv_num is None:
            continue
        abbr = str(getattr(row, "name_acronym", "") or "").strip().upper() or None
        first_name = str(getattr(row, "first_name", "") or "").strip() or None
        last_name = str(getattr(row, "last_name", "") or "").strip() or None
        full_name = str(getattr(row, "full_name", "") or "").strip()
        if not full_name:
            full_name = " ".join(p for p in (first_name, last_name) if p) or abbr or str(drv_num)
        # Normalize full_name to Title Case if ALL CAPS
        if full_name.isupper():
            full_name = full_name.title()
        # Use stable ASCII natural key so OpenF1 and Jolpica align even with accents/number changes
        driver_id = normalize_driver_id(full_name)
        team_name = str(getattr(row, "team_name", "") or "").strip() or "Unknown"
        team_color = str(getattr(row, "team_colour", "") or "").strip() or None
        country = str(getattr(row, "country_code", "") or "").strip() or None

        meta[drv_num] = {
            "driver_id": driver_id,
            "abbreviation": abbr,
            "driver_number": str(drv_num),
            "first_name": first_name.title() if first_name and first_name.isupper() else first_name,
            "last_name": last_name.title() if last_name and last_name.isupper() else last_name,
            "full_name": full_name,
            "nationality": country,
            "team_name": team_name,
            "team_color": team_color,
        }
    return meta


def load_laps_for_session(
    con,
    dims: DimensionManager,
    bundle: Dict[str, pd.DataFrame],
    season: int,
    round_number: int,
    session_code: str,
    session_date: date,
    circuit_key: int,
) -> int:
    """Transform and bulk-load OpenF1 laps for one session into fact_lap."""
    laps_df = bundle.get("laps")
    if laps_df is None or laps_df.empty:
        return 0

    enriched = enrich_openf1_laps(
        laps_df=laps_df,
        stints_df=bundle.get("stints"),
        pit_df=bundle.get("pit"),
        weather_df=bundle.get("weather"),
        race_control_df=bundle.get("race_control"),
    )
    if enriched.empty:
        return 0

    driver_meta = _build_driver_meta_from_openf1(bundle.get("drivers"))
    date_key = dims.get_or_create_date(session_date)
    session_key = dims.get_session_key(session_code)

    # Idempotency: delete previously loaded laps for this exact session
    con.execute(
        """
        DELETE FROM fact_lap
        WHERE season = ? AND round_number = ? AND session_key = ?
        """,
        [season, round_number, session_key],
    )

    driver_key_map: Dict[int, int] = {}
    team_key_map: Dict[int, int] = {}

    for drv_num in enriched["driver_number"].dropna().unique():
        drv_num_int = int(drv_num)
        info = driver_meta.get(drv_num_int)
        if info:
            team_key_map[drv_num_int] = dims.upsert_team_scd2(
                info["team_name"], info["team_color"], session_date
            )
            driver_key_map[drv_num_int] = dims.upsert_driver_scd2(
                driver_id=info["driver_id"],
                abbreviation=info["abbreviation"],
                driver_number=info["driver_number"],
                first_name=info["first_name"],
                last_name=info["last_name"],
                full_name=info["full_name"],
                nationality=info["nationality"],
                team_name=info["team_name"],
                effective_date=session_date,
            )
        else:
            team_key_map[drv_num_int] = dims.upsert_team_scd2("Unknown", None, session_date)
            driver_key_map[drv_num_int] = dims.upsert_driver_scd2(
                driver_id=f"driver_{drv_num_int}",
                abbreviation=None,
                driver_number=str(drv_num_int),
                first_name=None,
                last_name=None,
                full_name=f"Driver #{drv_num_int}",
                nationality=None,
                team_name="Unknown",
                effective_date=session_date,
            )

    rows = []
    for row in enriched.itertuples(index=False):
        drv_num_int = int(row.driver_number)
        lap_num = int(row.lap_number)

        lap_sec = safe_float(getattr(row, "lap_duration", None))
        s1_sec = safe_float(getattr(row, "duration_sector_1", None))
        s2_sec = safe_float(getattr(row, "duration_sector_2", None))
        s3_sec = safe_float(getattr(row, "duration_sector_3", None))

        comp_code = getattr(row, "compound", "UNKNOWN") or "UNKNOWN"
        compound_key = dims.get_compound_key(comp_code)

        ts_code = getattr(row, "track_status_code", "1") or "1"
        track_status_key = dims.get_track_status_key(ts_code)

        w_tuple = bucket_weather(
            getattr(row, "rainfall", None),
            getattr(row, "track_temperature", None),
            getattr(row, "air_temperature", None),
            getattr(row, "wind_speed", None),
        )
        weather_key = dims.get_or_create_weather(*w_tuple)

        is_pit_lap = int(getattr(row, "is_pit_lap", 0) or 0)
        is_accurate = bool(lap_sec is not None and lap_sec > 0 and is_pit_lap == 0)

        rows.append(
            {
                "date_key": date_key,
                "driver_key": driver_key_map[drv_num_int],
                "team_key": team_key_map[drv_num_int],
                "circuit_key": circuit_key,
                "session_key": session_key,
                "compound_key": compound_key,
                "track_status_key": track_status_key,
                "weather_key": weather_key,
                "season": season,
                "round_number": round_number,
                "lap_number": lap_num,
                "stint_number": safe_int(getattr(row, "stint_number", None)),
                "lap_time_sec": lap_sec,
                "sector1_time_sec": s1_sec,
                "sector2_time_sec": s2_sec,
                "sector3_time_sec": s3_sec,
                "pit_duration_sec": safe_float(getattr(row, "pit_duration_sec", None)),
                "lap_count": 1,
                "is_pit_lap": is_pit_lap,
                "tyre_life": safe_int(getattr(row, "tyre_life", None)),
                "is_fresh_tyre": getattr(row, "is_fresh_tyre", None),
                "is_accurate": is_accurate,
                "is_deleted": False,
                "position": None,
                "speed_i1": safe_float(getattr(row, "i1_speed", None)),
                "speed_i2": safe_float(getattr(row, "i2_speed", None)),
                "speed_fl": None,
                "speed_st": safe_float(getattr(row, "st_speed", None)),
                "air_temp_c": safe_float(getattr(row, "air_temperature", None)),
                "track_temp_c": safe_float(getattr(row, "track_temperature", None)),
            }
        )

    if not rows:
        return 0

    stage_df = pd.DataFrame(rows)
    con.execute(
        """
        INSERT INTO fact_lap (
            lap_fact_key, date_key, driver_key, team_key, circuit_key,
            session_key, compound_key, track_status_key, weather_key,
            season, round_number, lap_number, stint_number,
            lap_time_sec, sector1_time_sec, sector2_time_sec, sector3_time_sec,
            pit_duration_sec, lap_count, is_pit_lap,
            tyre_life, is_fresh_tyre, is_accurate, is_deleted, position,
            speed_i1, speed_i2, speed_fl, speed_st, air_temp_c, track_temp_c
        )
        SELECT
            nextval('seq_lap_fact_key'),
            date_key, driver_key, team_key, circuit_key,
            session_key, compound_key, track_status_key, weather_key,
            season, round_number, lap_number, stint_number,
            lap_time_sec, sector1_time_sec, sector2_time_sec, sector3_time_sec,
            pit_duration_sec, lap_count, is_pit_lap,
            tyre_life, is_fresh_tyre, is_accurate, is_deleted, position,
            speed_i1, speed_i2, speed_fl, speed_st, air_temp_c, track_temp_c
        FROM stage_df
        """
    ).fetchall()
    return len(rows)


def load_championship_snapshot_for_round(
    con,
    dims: DimensionManager,
    client: CachedAPIClient,
    season: int,
    round_number: int,
    race_date: date,
    circuit_key: int,
    openf1_driver_meta: Dict[int, dict],
    season_cum_points: Dict[str, float],
    season_cum_wins: Dict[str, int],
) -> int:
    """Fetch official Jolpica race & sprint results and load fact_championship_snapshot."""
    race_results = client.get_jolpica_race_results(season, round_number)
    if not race_results:
        return 0

    sprint_results = client.get_jolpica_sprint_results(season, round_number)
    sprint_pts_by_driver: Dict[str, float] = {}
    for sr in sprint_results:
        drv = sr.get("Driver", {})
        full = f"{drv.get('givenName', '')} {drv.get('familyName', '')}".strip()
        d_id = normalize_driver_id(full) if full else normalize_driver_id(str(drv.get("driverId", "")))
        sprint_pts_by_driver[d_id] = safe_float(sr.get("points", 0.0)) or 0.0

    date_key = dims.get_or_create_date(race_date)
    session_key = dims.get_session_key("R")

    con.execute(
        """
        DELETE FROM fact_championship_snapshot
        WHERE season = ? AND round_number = ?
        """,
        [season, round_number],
    )

    round_entries = []
    for res in race_results:
        drv = res.get("Driver", {})
        cons = res.get("Constructor", {})

        first_name = drv.get("givenName")
        last_name = drv.get("familyName")
        full_name = f"{first_name or ''} {last_name or ''}".strip() or drv.get("code") or "Unknown"
        driver_id = normalize_driver_id(full_name)
        abbr = drv.get("code")
        drv_num = str(res.get("number") or drv.get("permanentNumber") or "").strip() or None
        nationality = drv.get("nationality")

        # Prefer OpenF1 team_name/team_color when available so SCD2 matches fact_lap seamlessly
        of1_info = openf1_driver_meta.get(safe_int(drv_num)) if drv_num else None
        team_name = (of1_info["team_name"] if of1_info else None) or cons.get("name") or "Unknown"
        team_color = of1_info["team_color"] if of1_info else None

        race_pts = safe_float(res.get("points", 0.0)) or 0.0
        sprint_pts = sprint_pts_by_driver.get(driver_id, 0.0)
        round_pts = race_pts + sprint_pts

        finish_pos = safe_int(res.get("position"))
        grid_pos = safe_int(res.get("grid"))
        is_win = 1 if finish_pos == 1 else 0

        season_cum_points[driver_id] = season_cum_points.get(driver_id, 0.0) + round_pts
        season_cum_wins[driver_id] = season_cum_wins.get(driver_id, 0) + is_win

        team_key = dims.upsert_team_scd2(team_name, team_color, race_date)
        driver_key = dims.upsert_driver_scd2(
            driver_id=driver_id,
            abbreviation=abbr,
            driver_number=drv_num,
            first_name=first_name,
            last_name=last_name,
            full_name=full_name,
            nationality=nationality,
            team_name=team_name,
            effective_date=race_date,
        )

        status_text = str(res.get("status") or "Unknown").strip()
        finish_status_key = dims.get_or_create_finish_status(status_text)

        pos_gained = (
            (grid_pos - finish_pos)
            if (grid_pos is not None and grid_pos > 0 and finish_pos is not None)
            else None
        )

        round_entries.append(
            {
                "driver_id": driver_id,
                "date_key": date_key,
                "driver_key": driver_key,
                "team_key": team_key,
                "circuit_key": circuit_key,
                "session_key": session_key,
                "finish_status_key": finish_status_key,
                "season": season,
                "round_number": round_number,
                "cumulative_points": season_cum_points[driver_id],
                "cumulative_wins": season_cum_wins[driver_id],
                "race_points": race_pts,
                "sprint_points": sprint_pts,
                "points_scored_in_round": round_pts,
                "races_started": 1,
                "grid_position": grid_pos,
                "finish_position": finish_pos,
                "positions_gained": pos_gained,
            }
        )

    if not round_entries:
        return 0

    ranking: List[Tuple[str, float, int]] = sorted(
        [(d, season_cum_points[d], season_cum_wins.get(d, 0)) for d in season_cum_points],
        key=lambda x: (-x[1], -x[2], x[0]),
    )
    leader_points = ranking[0][1] if ranking else 0.0
    rank_map = {drv_id: idx + 1 for idx, (drv_id, _, _) in enumerate(ranking)}

    for entry in round_entries:
        d_id = entry.pop("driver_id")
        entry["championship_position"] = rank_map[d_id]
        entry["points_gap_to_leader"] = round(leader_points - entry["cumulative_points"], 2)

    stage_df = pd.DataFrame(round_entries)
    con.execute(
        """
        INSERT INTO fact_championship_snapshot (
            snapshot_fact_key, date_key, driver_key, team_key, circuit_key,
            session_key, finish_status_key, season, round_number,
            cumulative_points, cumulative_wins, points_gap_to_leader,
            race_points, sprint_points, points_scored_in_round, races_started,
            grid_position, finish_position, championship_position, positions_gained
        )
        SELECT
            nextval('seq_snapshot_fact_key'),
            date_key, driver_key, team_key, circuit_key,
            session_key, finish_status_key, season, round_number,
            cumulative_points, cumulative_wins, points_gap_to_leader,
            race_points, sprint_points, points_scored_in_round, races_started,
            grid_position, finish_position, championship_position, positions_gained
        FROM stage_df
        """
    ).fetchall()
    return len(round_entries)


def run_etl(
    seasons: List[int],
    rounds_filter: Optional[List[int]] = None,
    sessions_filter: Optional[List[str]] = None,
    reset: bool = False,
) -> None:
    """Execute the full OpenF1 + Jolpica ETL pipeline in strict chronological order."""
    client = CachedAPIClient()
    con = get_connection(reset=reset)
    init_schema(con)

    dims = DimensionManager(con)
    dims.seed_static_dimensions()

    total_laps = 0
    total_snapshots = 0

    for season in sorted(seasons):
        logger.info("=== Processing Season %d ===", season)
        sessions_df = client.get_openf1_sessions(season)
        meetings_df = client.get_openf1_meetings(season)
        if sessions_df.empty:
            logger.warning("No OpenF1 sessions found for season %d", season)
            continue

        # Build meeting_key -> meeting metadata lookup
        meeting_meta: Dict[int, dict] = {}
        if not meetings_df.empty:
            for m in meetings_df.itertuples(index=False):
                mk = safe_int(getattr(m, "meeting_key", None))
                if mk is not None:
                    meeting_meta[mk] = {
                        "meeting_name": getattr(m, "meeting_name", None),
                        "meeting_official_name": getattr(m, "meeting_official_name", None),
                        "location": getattr(m, "location", None),
                        "country_name": getattr(m, "country_name", None),
                    }

        # Assign chronological round_number (1..N) per unique GP meeting_key
        gp_meetings = (
            sessions_df.groupby("meeting_key", as_index=False)["date_start_dt"]
            .min()
            .sort_values("date_start_dt")
            .reset_index(drop=True)
        )
        meeting_to_round = {int(row.meeting_key): idx + 1 for idx, row in enumerate(gp_meetings.itertuples(index=False))}

        season_cum_points: Dict[str, float] = {}
        season_cum_wins: Dict[str, int] = {}

        for meeting_key, round_num in meeting_to_round.items():
            if rounds_filter and round_num not in rounds_filter:
                continue

            m_sessions = sessions_df[sessions_df["meeting_key"] == meeting_key].sort_values("date_start_dt")
            if m_sessions.empty:
                continue

            first_sess = m_sessions.iloc[0]
            m_info = meeting_meta.get(meeting_key, {})
            event_name = str(m_info.get("meeting_name") or f"{first_sess.get('country_name', 'GP')} Grand Prix").strip()
            official_name = m_info.get("meeting_official_name")
            location = str(m_info.get("location") or first_sess.get("location") or event_name).strip()
            country = str(m_info.get("country_name") or first_sess.get("country_name") or "Unknown").strip()
            has_sprint = "S" in set(m_sessions["session_code"])
            event_format = "sprint_qualifying" if has_sprint else "conventional"

            circuit_key = dims.get_or_create_circuit(
                event_name=event_name,
                official_event_name=official_name,
                location=location,
                country=country,
                event_format=event_format,
            )

            for sess in m_sessions.itertuples(index=False):
                session_code = sess.session_code
                if sessions_filter and session_code not in sessions_filter:
                    continue

                openf1_sk = int(sess.session_key)
                session_date = (
                    sess.date_start_dt.date()
                    if pd.notna(sess.date_start_dt)
                    else date(season, 1, 1)
                )

                logger.info(
                    "  [%d R%02d | %s] Loading %s (session_key=%d)...",
                    season,
                    round_num,
                    event_name,
                    session_code,
                    openf1_sk,
                )
                try:
                    bundle = client.get_openf1_session_bundle(openf1_sk)
                except Exception as exc:
                    logger.warning(
                        "  [%d R%02d | %s] Skipping %s (API error: %s)",
                        season,
                        round_num,
                        event_name,
                        session_code,
                        exc,
                    )
                    continue

                loaded_laps = load_laps_for_session(
                    con=con,
                    dims=dims,
                    bundle=bundle,
                    season=season,
                    round_number=round_num,
                    session_code=session_code,
                    session_date=session_date,
                    circuit_key=circuit_key,
                )
                total_laps += loaded_laps
                logger.info("    -> Loaded %d laps into fact_lap", loaded_laps)

                if session_code == "R":
                    openf1_driver_meta = _build_driver_meta_from_openf1(bundle.get("drivers"))
                    loaded_snaps = load_championship_snapshot_for_round(
                        con=con,
                        dims=dims,
                        client=client,
                        season=season,
                        round_number=round_num,
                        race_date=session_date,
                        circuit_key=circuit_key,
                        openf1_driver_meta=openf1_driver_meta,
                        season_cum_points=season_cum_points,
                        season_cum_wins=season_cum_wins,
                    )
                    total_snapshots += loaded_snaps
                    logger.info(
                        "    -> Loaded %d rows into fact_championship_snapshot",
                        loaded_snaps,
                    )

    logger.info(
        "=== ETL Complete: %d total laps, %d championship snapshot rows ===",
        total_laps,
        total_snapshots,
    )
    con.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build the Formula 1 DuckDB Data Warehouse.")
    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        default=DEFAULT_SEASONS,
        help="Seasons to load in chronological order (default: 2024 2025 2026).",
    )
    parser.add_argument(
        "--rounds",
        nargs="+",
        type=int,
        default=None,
        help="Optional list of round numbers to load (useful for smoke tests).",
    )
    parser.add_argument(
        "--sessions",
        nargs="+",
        type=str,
        default=None,
        help="Optional list of session codes to load (e.g. FP1 FP2 FP3 Q SQ S R).",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete and recreate the DuckDB database file before loading.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    run_etl(
        seasons=args.seasons,
        rounds_filter=args.rounds,
        sessions_filter=args.sessions,
        reset=args.reset,
    )
