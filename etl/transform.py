"""Data cleaning, normalization, and feature derivation helpers for OpenF1 & Jolpica."""

import unicodedata
from typing import Optional, Tuple
import pandas as pd

from etl.config import TEAM_LINEAGE_MAP


def normalize_driver_id(full_name: str) -> str:
    """Create an ASCII, accent-free natural driver_id so OpenF1 & Jolpica match 100%."""
    if not full_name or pd.isna(full_name):
        return "unknown"
    nfkd = unicodedata.normalize("NFKD", str(full_name).strip())
    ascii_str = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return "_".join(ascii_str.lower().split())


def safe_int(val) -> Optional[int]:
    """Convert value to int safely, returning None for NaN/null/non-numeric."""
    if pd.isna(val):
        return None
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return None


def safe_float(val) -> Optional[float]:
    """Convert value to float safely, returning None for NaN/null."""
    if pd.isna(val):
        return None
    try:
        return round(float(val), 4)
    except (TypeError, ValueError):
        return None


def canonical_team_id(team_name: str) -> str:
    """Map a constructor name to its canonical lineage team_id for SCD Type 2 tracking."""
    if not team_name or pd.isna(team_name):
        return "unknown"
    cleaned = str(team_name).strip().lower()
    if cleaned in TEAM_LINEAGE_MAP:
        return TEAM_LINEAGE_MAP[cleaned]
    return cleaned.replace(" ", "_")


def normalize_compound(compound_val) -> str:
    """Normalize tire compound string to a valid dim_compound code."""
    valid = {"SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"}
    if pd.isna(compound_val):
        return "UNKNOWN"
    code = str(compound_val).strip().upper()
    return code if code in valid else "UNKNOWN"


def bucket_weather(
    rainfall, track_temp, air_temp, wind_speed
) -> Tuple[bool, str, str, str, str]:
    """Bucket raw environmental measurements into dim_weather attributes.

    Returns: (is_raining, rain_label, track_temp_band, air_temp_band, wind_band)
    """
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
    """Categorize a race finish status string into (status_category, is_finished)."""
    if not status_text or pd.isna(status_text):
        return "Other DNF", False
    s = str(status_text).strip()
    sl = s.lower()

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
    """Convert OpenF1 race_control messages into a timestamped track_status timeline.

    Maps to standard FIA status codes in dim_track_status:
      '1' = Green / All Clear
      '2' = Yellow Flag
      '4' = Safety Car
      '5' = Red Flag
      '6' = VSC Deployed
      '7' = VSC Ending
    """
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
    """Enrich OpenF1 laps with stint/compound/tyre_life, pit duration, weather, and track status."""
    if laps_df is None or laps_df.empty:
        return pd.DataFrame()

    df = laps_df.copy()
    df["driver_number"] = pd.to_numeric(df["driver_number"], errors="coerce")
    df["lap_number"] = pd.to_numeric(df["lap_number"], errors="coerce")
    df = df.dropna(subset=["driver_number", "lap_number"]).copy()
    df["driver_number"] = df["driver_number"].astype(int)
    df["lap_number"] = df["lap_number"].astype(int)
    df["lap_dt"] = pd.to_datetime(df.get("date_start"), errors="coerce", utc=True)

    # 1. Attach Stint info (compound, stint_number, tyre_life, is_fresh_tyre)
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

    # 2. Attach Pit Stop info (pit_duration_sec, is_pit_in)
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

    # 3. Attach Weather via merge_asof on lap_dt <-> weather.date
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

    # 4. Attach Track Status via merge_asof on lap_dt <-> race_control timeline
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
