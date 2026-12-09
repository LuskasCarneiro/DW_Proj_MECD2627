import re
import unicodedata
from typing import Dict, FrozenSet, List, Set, Optional, Tuple
import pandas as pd

from etl.config import TEAM_LINEAGE_MAP, JOLPICA_CONSTRUCTOR_MAP, TEAM_KEYWORD_RULES

DID_NOT_PARTICIPATE = "Did not participate"

def normalize_driver_id(full_name: str) -> str:
    if not full_name or pd.isna(full_name):
        return "unknown"
    nfkd = unicodedata.normalize("NFKD", str(full_name).strip())
    ascii_str = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return "_".join(ascii_str.lower().split())


def safe_int(val) -> Optional[int]:
    if pd.isna(val):
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def safe_float(val) -> Optional[float]:
    if pd.isna(val):
        return None
    try:
        return round(float(val), 4)
    except (TypeError, ValueError):
        return None


def canonical_team_id(team_name: str) -> str:
    if not team_name is None or (not isinstance(team_name, str) and pd.isna(team_name)):
        return "unknown"
    cleaned = " ".join(str(team_name).strip().lower().split())
    if cleaned in TEAM_LINEAGE_MAP:
        return TEAM_LINEAGE_MAP[cleaned]
    for keywords, team_id in TEAM_KEYWORD_RULES:
        if any(k in cleaned for k in keywords):
            return team_id
    return cleaned.replace(" ", "_")


def normalize_compound(compound_val) -> str:
    valid = {"SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"}
    if pd.isna(compound_val):
        return "UNKNOWN"
    code = str(compound_val).strip().upper()
    return code if code in valid else "UNKNOWN"

def canonical_team_id_from_jolpica(constructor: dict) -> str:
    """Canonical team_id from a Jolpica Constructor object (constructorId first, then name)."""
    if not constructor:
        return "unknown"
    cid = str(constructor.get("constructorId") or "").strip().lower()
    if cid in JOLPICA_CONSTRUCTOR_MAP:
        return JOLPICA_CONSTRUCTOR_MAP[cid]
    return canonical_team_id(constructor.get("name"))


def _ascii_lower(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", str(text).strip())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).lower()


def name_tokens(full_name) -> Set[str]:
    """Set of lower-case ASCII name tokens, independent of name order.

    'ZHOU Guanyu' (OpenF1) and 'Guanyu Zhou' (Jolpica) both give {'guanyu', 'zhou'}.
    """
    if full_name is None or (not isinstance(full_name, str) and pd.isna(full_name)):
        return set()
    cleaned = re.sub(r"[^a-z0-9 ]", " ", _ascii_lower(full_name).replace("-", " "))
    return {tok for tok in cleaned.split() if tok}


def name_token_key(full_name) -> str:
    """Order-independent fallback driver id (sorted name tokens)."""
    toks = name_tokens(full_name)
    return "_".join(sorted(toks)) if toks else "unknown"


def bucket_weather(
    rainfall, track_temp, air_temp, wind_speed
) -> Tuple[bool, str, str, str, str]:
    is_raining = bool(rainfall) if pd.notna(rainfall) else False
    rain_label = "Wet" if is_raining else "Dry"

    tt = safe_float(track_temp)
    if tt is None:
        track_temp_band = "Unknown"
    elif tt < 25:
        track_temp_band = "Cool (<25C)"
    elif tt < 35:
        track_temp_band = "Moderate (25-35C)"
    elif tt < 45:
        track_temp_band = "Warm (35-45C)"
    else:
        track_temp_band = "Hot (>=45C)"

    at = safe_float(air_temp)
    if at is None:
        air_temp_band = "Unknown"
    elif at < 18:
        air_temp_band = "Cool (<18C)"
    elif at < 25:
        air_temp_band = "Mild (18-25C)"
    elif at < 32:
        air_temp_band = "Warm (25-32C)"
    else:
        air_temp_band = "Hot (>=32C)"

    ws = safe_float(wind_speed)
    if ws is None:
        wind_band = "Unknown"
    elif ws < 2.0:
        wind_band = "Calm (<2 m/s)"
    elif ws < 5.0:
        wind_band = "Breezy (2-5 m/s)"
    else:
        wind_band = "Windy (>=5 m/s)"

    return is_raining, rain_label, track_temp_band, air_temp_band, wind_band


def categorize_finish_status(status_text: str) -> Tuple[str, bool]:
    if not status_text or pd.isna(status_text):
        return "Other DNF", False
    s = str(status_text).strip()
    sl = s.lower()
    
    if sl == DID_NOT_PARTICIPATE.lower():
        return "Did Not Participate", False
    if sl == "finished":
        return "Finished", True
    if sl.startswith("+") or "lap" in sl or sl == "lapped":
        return "Lapped", True
    if any(k in sl for k in ("disqualif", "dsq", "did not start", "dns", "withdrew", "excluded")):
        return "Disqualified/DNS", False
    if any(k in sl for k in ("accident", "collision", "crash", "spun", "damage", "puncture", "debris")):
        return "Accident/Collision", False
    if any(
        k in sl
        for k in (
            "engine",
            "power unit",
            "gearbox",
            "hydraulic",
            "brake",
            "suspension",
            "electrical",
            "water",
            "oil",
            "fuel",
            "overheat",
            "transmission",
            "turbo",
            "exhaust",
            "wheel",
            "mechanical",
            "steering",
            "throttle",
            "battery",
            "cooling",
        )
    ):
        return "Mechanical", False
    return "Other DNF", False


def _build_track_status_timeline(race_control_df: Optional[pd.DataFrame]) -> pd.DataFrame:
    if race_control_df is None or race_control_df.empty or "date" not in race_control_df.columns:
        return pd.DataFrame(columns=["rc_dt", "track_status_code"])

    events = []
    for row in race_control_df.itertuples(index=False):
        dt = getattr(row, "date", None)
        if pd.isna(dt):
            continue
        cat = str(getattr(row, "category", "") or "").strip().lower()
        flag = str(getattr(row, "flag", "") or "").strip().upper()
        msg = str(getattr(row, "message", "") or "").strip().upper()

        code = None
        if flag == "RED" or "RED FLAG" in msg:
            code = "5"
        elif "VIRTUAL SAFETY CAR ENDING" in msg:
            code = "7"
        elif "VIRTUAL SAFETY CAR DEPLOYED" in msg or (cat == "safetycar" and "VIRTUAL" in msg):
            code = "6"
        elif "SAFETY CAR DEPLOYED" in msg or (cat == "safetycar" and "IN THIS LAP" not in msg and "VIRTUAL" not in msg):
            code = "4"
        elif "SAFETY CAR IN THIS LAP" in msg or flag in ("GREEN", "CLEAR") or "TRACK CLEAR" in msg:
            code = "1"
        elif flag in ("YELLOW", "DOUBLE YELLOW"):
            code = "2"

        if code is not None:
            events.append({"rc_dt": pd.to_datetime(dt, errors="coerce", utc=True), "track_status_code": code})

    if not events:
        return pd.DataFrame(columns=["rc_dt", "track_status_code"])

    tl = pd.DataFrame(events).dropna(subset=["rc_dt"]).sort_values("rc_dt").reset_index(drop=True)
    return tl


def enrich_openf1_laps(
    laps_df: pd.DataFrame,
    stints_df: Optional[pd.DataFrame],
    pit_df: Optional[pd.DataFrame],
    weather_df: Optional[pd.DataFrame],
    race_control_df: Optional[pd.DataFrame],
) -> pd.DataFrame:
    if laps_df is None or laps_df.empty:
        return pd.DataFrame()

    df = laps_df.copy()
    df["driver_number"] = pd.to_numeric(df["driver_number"], errors="coerce")
    df["lap_number"] = pd.to_numeric(df["lap_number"], errors="coerce")
    df = df.dropna(subset=["driver_number", "lap_number"]).copy()
    df["driver_number"] = df["driver_number"].astype(int)
    df["lap_number"] = df["lap_number"].astype(int)
    df["lap_dt"] = pd.to_datetime(df.get("date_start"), errors="coerce", utc=True)

    stint_lookup = {}
    if stints_df is not None and not stints_df.empty:
        for s in stints_df.itertuples(index=False):
            drv = safe_int(getattr(s, "driver_number", None))
            ls = safe_int(getattr(s, "lap_start", None))
            le = safe_int(getattr(s, "lap_end", None))
            sn = safe_int(getattr(s, "stint_number", None))
            comp = normalize_compound(getattr(s, "compound", None))
            age0 = safe_int(getattr(s, "tyre_age_at_start", 0)) or 0
            if drv is None or ls is None or le is None:
                continue
            for lap_n in range(ls, le + 1):
                stint_lookup[(drv, lap_n)] = (
                    sn,
                    comp,
                    age0 + (lap_n - ls),
                    age0 == 0,
                )

    stint_nums, compounds, tyre_lives, fresh_flags = [], [], [], []
    for row in df.itertuples(index=False):
        hit = stint_lookup.get((row.driver_number, row.lap_number))
        if hit:
            stint_nums.append(hit[0])
            compounds.append(hit[1])
            tyre_lives.append(hit[2])
            fresh_flags.append(hit[3])
        else:
            stint_nums.append(None)
            compounds.append("UNKNOWN")
            tyre_lives.append(None)
            fresh_flags.append(None)

    df["stint_number"] = stint_nums
    df["compound"] = compounds
    df["tyre_life"] = tyre_lives
    df["is_fresh_tyre"] = fresh_flags

    pit_lookup = {}
    if pit_df is not None and not pit_df.empty:
        for p in pit_df.itertuples(index=False):
            drv = safe_int(getattr(p, "driver_number", None))
            lap_n = safe_int(getattr(p, "lap_number", None))
            dur = safe_float(getattr(p, "pit_duration", None))
            if dur is None:
                dur = safe_float(getattr(p, "lane_duration", None))
            if drv is not None and lap_n is not None:
                pit_lookup[(drv, lap_n)] = dur

    pit_durs, pit_flags = [], []
    for row in df.itertuples(index=False):
        key = (row.driver_number, row.lap_number)
        is_out = bool(getattr(row, "is_pit_out_lap", False)) if pd.notna(getattr(row, "is_pit_out_lap", None)) else False
        if key in pit_lookup:
            dur = pit_lookup[key]
            pit_durs.append(dur if (dur is not None and 0 < dur <= 180) else None)
            pit_flags.append(1)
        elif is_out:
            pit_durs.append(None)
            pit_flags.append(1)
        else:
            pit_durs.append(None)
            pit_flags.append(0)

    df["pit_duration_sec"] = pit_durs
    df["is_pit_lap"] = pit_flags

    if weather_df is not None and not weather_df.empty and "date" in weather_df.columns:
        w = weather_df[["date", "air_temperature", "track_temperature", "rainfall", "wind_speed"]].copy()
        w["w_dt"] = pd.to_datetime(w["date"], errors="coerce", utc=True)
        w = w.dropna(subset=["w_dt"]).sort_values("w_dt").drop(columns=["date"])

        valid_mask = df["lap_dt"].notna()
        df_valid = df.loc[valid_mask].sort_values("lap_dt").copy()
        df_nat = df.loc[~valid_mask].copy()

        if not df_valid.empty and not w.empty:
            df_valid = pd.merge_asof(
                df_valid,
                w,
                left_on="lap_dt",
                right_on="w_dt",
                direction="nearest",
            ).drop(columns=["w_dt"])
        else:
            for col in ("air_temperature", "track_temperature", "rainfall", "wind_speed"):
                df_valid[col] = None

        for col in ("air_temperature", "track_temperature", "rainfall", "wind_speed"):
            df_nat[col] = None

        df = pd.concat([df_valid, df_nat], ignore_index=True)
    else:
        for col in ("air_temperature", "track_temperature", "rainfall", "wind_speed"):
            df[col] = None

    rc_tl = _build_track_status_timeline(race_control_df)
    if not rc_tl.empty:
        valid_mask = df["lap_dt"].notna()
        df_valid = df.loc[valid_mask].sort_values("lap_dt").copy()
        df_nat = df.loc[~valid_mask].copy()

        if not df_valid.empty:
            df_valid = pd.merge_asof(
                df_valid,
                rc_tl,
                left_on="lap_dt",
                right_on="rc_dt",
                direction="backward",
            ).drop(columns=["rc_dt"])
            df_valid["track_status_code"] = df_valid["track_status_code"].fillna("1")
        else:
            df_valid["track_status_code"] = "1"

        df_nat["track_status_code"] = "1"
        df = pd.concat([df_valid, df_nat], ignore_index=True)
    else:
        df["track_status_code"] = "1"

    return df

# Cross-API driver identity (OpenF1 <-> Jolpica-F1)

def _title_if_upper(val: Optional[str]) -> Optional[str]:
    if val and val.isupper():
        return val.title()
    return val


def _jolpica_full_name(drv: dict) -> str:
    return f"{drv.get('givenName', '') or ''} {drv.get('familyName', '') or ''}".strip()


def driver_info_from_jolpica(drv: dict, number: Optional[str] = None) -> dict:
    full_name = _jolpica_full_name(drv) or drv.get("code") or drv.get("driverId") or "Unknown"
    return {
        "driver_id": str(drv.get("driverId") or name_token_key(full_name)).strip().lower(),
        "abbreviation": (drv.get("code") or None),
        "driver_number": number or (str(drv.get("permanentNumber")) if drv.get("permanentNumber") else None),
        "first_name": drv.get("givenName"),
        "last_name": drv.get("familyName"),
        "full_name": full_name,
        "nationality": drv.get("nationality"),
    }


class DriverResolver:
    def __init__(self, client):
        self.client = client
        self._loaded_seasons: set = set()
        self._season_by_tokens: Dict[int, Dict[FrozenSet[str], dict]] = {}
        self._season_by_code: Dict[int, Dict[str, List[dict]]] = {}
        self._all_by_tokens: Dict[FrozenSet[str], dict] = {}
        self._round_numbers: Dict[Tuple[int, int], Dict[int, Tuple[dict, str]]] = {}
        self._jolpica_team_names: Dict[str, str] = {}
        self._season_numbers: Dict[int, Dict[int, dict]] = {}

    # ------------------------------------------------------------------ loading
    def load_season(self, season: int) -> None:
        if season in self._loaded_seasons:
            return
        self._loaded_seasons.add(season)
        by_tokens: Dict[FrozenSet[str], dict] = {}
        by_code: Dict[str, List[dict]] = {}
        for drv in self.client.get_jolpica_season_drivers(season):
            toks = frozenset(name_tokens(_jolpica_full_name(drv)))
            if toks:
                by_tokens[toks] = drv
                self._all_by_tokens.setdefault(toks, drv)
            code = str(drv.get("code") or "").strip().upper()
            if code:
                by_code.setdefault(code, []).append(drv)
        self._season_by_tokens[season] = by_tokens
        self._season_by_code[season] = by_code

    def load_round(self, season: int, round_number: int, *result_lists: List[dict]) -> None:
        """Index car numbers from Jolpica race/sprint results of one round."""
        self.load_season(season)
        mapping = self._round_numbers.setdefault((season, round_number), {})
        season_map = self._season_numbers.setdefault(season, {})
        for results in result_lists:
            for res in results or []:
                drv = res.get("Driver", {})
                num = safe_int(res.get("number") or drv.get("permanentNumber"))
                if num is None or not drv.get("driverId"):
                    continue
                team_id = canonical_team_id_from_jolpica(res.get("Constructor", {}))
                if res.get("Constructor", {}).get("name"):
                    self._jolpica_team_names[team_id] = res["Constructor"]["name"]
                mapping[num] = (drv, team_id)
                season_map[num] = drv
                toks = frozenset(name_tokens(_jolpica_full_name(drv)))
                if toks:
                    self._season_by_tokens.setdefault(season, {})[toks] = drv
                    self._all_by_tokens.setdefault(toks, drv)

    def jolpica_team_name(self, team_id: str) -> str:
        return self._jolpica_team_names.get(team_id) or team_id.replace("_", " ").title()

    # ---------------------------------------------------------------- resolving
    def _match_by_name(self, season: int, full_name: str, last_name: Optional[str], code: Optional[str]) -> Optional[dict]:
        toks = frozenset(name_tokens(full_name))
        if not toks:
            return None
        season_tokens = self._season_by_tokens.get(season, {})
        if toks in season_tokens:
            return season_tokens[toks]
        if toks in self._all_by_tokens:
            return self._all_by_tokens[toks]

        last_toks = name_tokens(last_name) if last_name else set()
        for pool in (season_tokens, self._all_by_tokens):
            cands = [
                drv
                for cand_toks, drv in pool.items()
                if (toks <= cand_toks or cand_toks <= toks)
                and (not last_toks or last_toks <= cand_toks)
                and len(toks & cand_toks) >= 2
            ]
            ids = {c.get("driverId") for c in cands}
            if len(ids) == 1:
                return cands[0]

        if code and last_toks:
            for drv in self._season_by_code.get(season, {}).get(code.upper(), []):
                if last_toks <= name_tokens(drv.get("familyName")):
                    return drv
        return None

    def resolve_openf1(self, season: int, round_number: int, of1: dict) -> Tuple[dict, str]:
        """Return (canonical driver info, team_id hint from Jolpica or 'unknown')."""
        self.load_season(season)
        num = safe_int(of1.get("driver_number"))
        team_hint = "unknown"

        jdrv = None
        hit = self._round_numbers.get((season, round_number), {}).get(num) if num is not None else None
        if hit:
            jdrv, team_hint = hit
        if jdrv is None and num is not None:
            jdrv = self._season_numbers.get(season, {}).get(num)
        if jdrv is None:
            jdrv = self._match_by_name(season, of1.get("full_name"), of1.get("last_name"), of1.get("abbreviation"))

        if jdrv is not None:
            info = driver_info_from_jolpica(jdrv, number=str(num) if num is not None else None)
            # Keep OpenF1's acronym when Jolpica has no code.
            info["abbreviation"] = info["abbreviation"] or of1.get("abbreviation")
            return info, team_hint

        full_name = of1.get("full_name") or of1.get("abbreviation") or f"Driver #{num}"
        return (
            {
                "driver_id": name_token_key(full_name) if name_tokens(full_name) else f"driver_{num}",
                "abbreviation": of1.get("abbreviation"),
                "driver_number": str(num) if num is not None else None,
                "first_name": _title_if_upper(of1.get("first_name")),
                "last_name": _title_if_upper(of1.get("last_name")),
                "full_name": full_name,
                "nationality": of1.get("nationality"),
            },
            team_hint,
        )

    def resolve_jolpica_result(self, res: dict) -> Tuple[dict, str]:
        drv = res.get("Driver", {})
        num = res.get("number") or drv.get("permanentNumber")
        info = driver_info_from_jolpica(drv, number=str(num).strip() if num else None)
        return info, canonical_team_id_from_jolpica(res.get("Constructor", {}))
