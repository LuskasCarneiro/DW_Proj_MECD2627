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
    DID_NOT_PARTICIPATE,
    DriverResolver,
    bucket_weather,
    enrich_openf1_laps,
    normalize_driver_id,
    canonical_team_id,
    safe_float,
    safe_int,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("etl")

def _clean_str(val) -> Optional[str]:
    """Strip a value to a string, treating None/NaN/'' as missing (pandas turns null into NaN)."""
    if val is None or (not isinstance(val, str) and pd.isna(val)):
        return None
    out = str(val).strip()
    return out or None


def _build_driver_meta_from_openf1(drivers_df: pd.DataFrame) -> Dict[int, dict]:
    meta: Dict[int, dict] = {}
    if drivers_df is None or drivers_df.empty:
        return meta

    for row in drivers_df.itertuples(index=False):
        drv_num = safe_int(getattr(row, "driver_number", None))
        if drv_num is None:
            continue
        abbr = _clean_str(getattr(row, "name_acronym", None))
        abbr = abbr.upper() if abbr else None
        first_name = _clean_str(getattr(row, "first_name", None))
        last_name = _clean_str(getattr(row, "last_name", None))
        full_name = _clean_str(getattr(row, "full_name", None))
        if not full_name:
            full_name = " ".join(p for p in (first_name, last_name) if p) or abbr or str(drv_num)
        team_name = _clean_str(getattr(row, "team_name", None))
        team_color = _clean_str(getattr(row, "team_colour", None))
        country = _clean_str(getattr(row, "country_code", None))

        meta[drv_num] = {
            "abbreviation": abbr,
            "driver_number": str(drv_num),
            "first_name": first_name,
            "last_name": last_name,
            "full_name": full_name,
            "nationality": country,
            "team_name": team_name,
            "team_color": team_color,
        }
    return meta


def load_laps_for_session(
    con,
    dims: DimensionManager,
    resolver: DriverResolver,
    bundle: Dict[str, pd.DataFrame],
    season: int,
    round_number: int,
    session_code: str,
    session_date: date,
    circuit_key: int,
) -> int:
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
        of1 = driver_meta.get(drv_num_int) or {"driver_number": str(drv_num_int)}
        info, team_hint = resolver.resolve_openf1(season, round_number, of1)
        of1_team_name = of1.get("team_name")
        team_id = canonical_team_id(of1_team_name)
        if team_id != "unknown":
            team_key = dims.upsert_team_scd2(
                of1_team_name, of1.get("team_color"), session_date, team_id=team_id
            )
            team_name = of1_team_name
        elif team_hint != "unknown":
            team_id = team_hint
            team_key = dims.get_current_team_key(team_id) or dims.upsert_team_scd2(
                resolver.jolpica_team_name(team_id), None, session_date, team_id=team_id, authoritative=False
            )
            team_name = con.execute("SELECT team_name FROM dim_team WHERE team_key = ?", [team_key]).fetchone()[0]
        else:
            team_key = dims.upsert_team_scd2("Unknown", None, session_date, team_id="unknown")
            team_name = "Unknown"

        team_key_map[drv_num_int] = team_key
        driver_key_map[drv_num_int] = dims.upsert_driver_scd2(
            driver_id=info["driver_id"],
            abbreviation=info["abbreviation"],
            driver_number=info["driver_number"],
            first_name=info["first_name"],
            last_name=info["last_name"],
            full_name=info["full_name"],
            nationality=info["nationality"],
            team_id=team_id,
            team_name=team_name,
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

_NOT_STARTED_STATUSES = {"did not start", "withdrew", "did not qualify", "did not prequalify"}


def _resolve_snapshot_team(
    con,
    dims: DimensionManager,
    team_id: str,
    jolpica_name: Optional[str],
    of1_info: Optional[dict],
    race_date: date,
) -> Tuple[int, str]:
    if of1_info and canonical_team_id(of1_info.get("team_name")) == team_id:
        key = dims.upsert_team_scd2(
            of1_info["team_name"], of1_info.get("team_color"), race_date, team_id=team_id
        )
        return key, of1_info["team_name"]
    key = dims.get_current_team_key(team_id)
    if key is None:
        key = dims.upsert_team_scd2(
            jolpica_name or team_id, None, race_date, team_id=team_id, authoritative=False
        )
    name = con.execute("SELECT team_name FROM dim_team WHERE team_key = ?", [key]).fetchone()[0]
    return key, name


def load_championship_snapshot_for_round(
    con,
    dims: DimensionManager,
    client: CachedAPIClient,
    resolver: DriverResolver,
    season: int,
    round_number: int,
    race_date: date,
    circuit_key: int,
    openf1_driver_meta: Dict[int, dict],
    season_state: Dict[str, dict],
) -> int:
    """Periodic snapshot after the race of `round_number`.

    One row for every driver who has taken part in a race or sprint so far this
    season. Drivers absent from this round are carried forward with 0 points,
    races_started = 0, NULL grid/finish, status 'Did not participate' and the
    last team they drove for, so semi-additive totals stay complete.

    `season_state` (driver_id -> cumulative points/wins and last team) is updated
    in place and must be shared across the rounds of one season, in order.
    """
    race_results = client.get_jolpica_race_results(season, round_number)
    if not race_results:
        return 0
    sprint_results = client.get_jolpica_sprint_results(season, round_number)
    resolver.load_round(season, round_number, race_results, sprint_results)

    date_key = dims.get_or_create_date(race_date)
    session_key = dims.get_session_key("R")

    con.execute(
        """
        DELETE FROM fact_championship_snapshot
        WHERE season = ? AND round_number = ?
        """,
        [season, round_number],
    )

    participants: Dict[str, dict] = {}
    for sr in sprint_results:
        info, team_id = resolver.resolve_jolpica_result(sr)
        entry = participants.setdefault(
            info["driver_id"], {"info": info, "team_id": team_id, "constructor": sr.get("Constructor", {}), "race": None}
        )
        entry["sprint_pts"] = safe_float(sr.get("points", 0.0)) or 0.0
    for res in race_results:
        info, team_id = resolver.resolve_jolpica_result(res)
        entry = participants.setdefault(info["driver_id"], {"sprint_pts": 0.0})
        entry.update({"info": info, "team_id": team_id, "constructor": res.get("Constructor", {}), "race": res})

    round_entries = []
    for driver_id, entry in participants.items():
        info, team_id, res = entry["info"], entry["team_id"], entry["race"]
        num = safe_int(info.get("driver_number"))
        of1_info = openf1_driver_meta.get(num) if num is not None else None
        team_key, team_name = _resolve_snapshot_team(
            con, dims, team_id, entry["constructor"].get("name"), of1_info, race_date
        )
        driver_key = dims.upsert_driver_scd2(
            driver_id=driver_id,
            abbreviation=info["abbreviation"],
            driver_number=info["driver_number"],
            first_name=info["first_name"],
            last_name=info["last_name"],
            full_name=info["full_name"],
            nationality=info["nationality"],
            team_id=team_id,
            team_name=team_name,
            effective_date=race_date,
        )

        sprint_pts = entry.get("sprint_pts", 0.0) or 0.0
        if res is not None:
            race_pts = safe_float(res.get("points", 0.0)) or 0.0
            finish_pos = safe_int(res.get("position"))
            grid_pos = safe_int(res.get("grid"))
            status_text = str(res.get("status") or "Unknown").strip()
            races_started = 0 if status_text.lower() in _NOT_STARTED_STATUSES else 1
        else:  # took part in the sprint only
            race_pts, finish_pos, grid_pos = 0.0, None, None
            status_text, races_started = DID_NOT_PARTICIPATE, 0

        round_pts = race_pts + sprint_pts
        is_win = 1 if (res is not None and finish_pos == 1) else 0

        state = season_state.setdefault(driver_id, {"cum_points": 0.0, "cum_wins": 0})
        state["cum_points"] += round_pts
        state["cum_wins"] += is_win
        state["team_key"] = team_key

        pos_gained = (
            (grid_pos - finish_pos)
            if (grid_pos is not None and grid_pos > 0 and finish_pos is not None)
            else None
        )
        round_entries.append(
            {
                "driver_id": driver_id,
                "driver_key": driver_key,
                "team_key": team_key,
                "finish_status_key": dims.get_or_create_finish_status(status_text),
                "race_points": race_pts,
                "sprint_points": sprint_pts,
                "points_scored_in_round": round_pts,
                "races_started": races_started,
                "grid_position": grid_pos,
                "finish_position": finish_pos,
                "positions_gained": pos_gained,
            }
        )

    dnp_status_key = dims.get_or_create_finish_status(DID_NOT_PARTICIPATE)
    for driver_id, state in season_state.items():
        if driver_id in participants:
            continue
        driver_key = dims.get_current_driver_key(driver_id)
        if driver_key is None:
            continue
        round_entries.append(
            {
                "driver_id": driver_id,
                "driver_key": driver_key,
                "team_key": state["team_key"],
                "finish_status_key": dnp_status_key,
                "race_points": 0.0,
                "sprint_points": 0.0,
                "points_scored_in_round": 0.0,
                "races_started": 0,
                "grid_position": None,
                "finish_position": None,
                "positions_gained": None,
            }
        )

    if not round_entries:
        return 0

    ranking: List[Tuple[str, float, int]] = sorted(
        [(d, st["cum_points"], st["cum_wins"]) for d, st in season_state.items()],
        key=lambda x: (-x[1], -x[2], x[0]),
    )
    leader_points = ranking[0][1] if ranking else 0.0
    rank_map = {drv_id: idx + 1 for idx, (drv_id, _, _) in enumerate(ranking)}

    for entry in round_entries:
        d_id = entry.pop("driver_id")
        st = season_state[d_id]
        entry.update(
            {
                "date_key": date_key,
                "circuit_key": circuit_key,
                "session_key": session_key,
                "season": season,
                "round_number": round_number,
                "cumulative_points": st["cum_points"],
                "cumulative_wins": st["cum_wins"],
                "championship_position": rank_map[d_id],
                "points_gap_to_leader": round(leader_points - st["cum_points"], 2),
            }
        )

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
    client = CachedAPIClient()
    con = get_connection(reset=reset)
    init_schema(con)

    dims = DimensionManager(con)
    dims.seed_static_dimensions()

    resolver = DriverResolver(client)
    for season in seasons:
        resolver.load_season(season)

    total_laps = 0
    total_snapshots = 0

    for season in sorted(seasons):
        logger.info("=== Processing Season %d ===", season)
        sessions_df = client.get_openf1_sessions(season)
        meetings_df = client.get_openf1_meetings(season)
        if sessions_df.empty:
            logger.warning("No OpenF1 sessions found for season %d", season)
            continue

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

        gp_meetings = (
            sessions_df.groupby("meeting_key", as_index=False)["date_start_dt"]
            .min()
            .sort_values("date_start_dt")
            .reset_index(drop=True)
        )
        meeting_to_round = {int(row.meeting_key): idx + 1 for idx, row in enumerate(gp_meetings.itertuples(index=False))}
        season_state: Dict[str, dict] = {}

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

            resolver.load_round(
                season,
                round_num,
                client.get_jolpica_race_results(season, round_num),
                client.get_jolpica_sprint_results(season, round_num),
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
                    resolver=resolver,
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
                        resolver=resolver,
                        season=season,
                        round_number=round_num,
                        race_date=session_date,
                        circuit_key=circuit_key,
                        openf1_driver_meta=openf1_driver_meta,
                        season_state=season_state,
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
