"""Free, zero-auth API extraction client for OpenF1 and Jolpica-F1 with disk caching."""

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
import pandas as pd
import requests

from etl.config import (
    API_CACHE_DIR,
    HTTP_USER_AGENT,
    JOLPICA_BASE_URL,
    OPENF1_BASE_URL,
    SESSION_NAME_TO_CODE,
)

logger = logging.getLogger(__name__)


class CachedAPIClient:
    """HTTP client with local JSON disk caching, rate limiting, and 429 retry backoff."""

    def __init__(self, cache_dir: Path = API_CACHE_DIR, min_interval_sec: float = 0.4):
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.min_interval_sec = min_interval_sec
        self._last_req_ts = 0.0
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": HTTP_USER_AGENT})

    def _cache_path(self, url: str, params: Optional[Dict[str, Any]] = None) -> Path:
        key_str = url + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
        digest = hashlib.sha256(key_str.encode("utf-8")).hexdigest()[:24]
        safe_tag = url.rstrip("/").split("/")[-1].replace(".json", "")
        return self.cache_dir / f"{safe_tag}_{digest}.json"

    def get_json(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        max_retries: int = 5,
    ) -> Any:
        cache_file = self._cache_path(url, params)
        if cache_file.exists():
            with cache_file.open("r", encoding="utf-8") as fh:
                return json.load(fh)

        for attempt in range(1, max_retries + 1):
            elapsed = time.monotonic() - self._last_req_ts
            if elapsed < self.min_interval_sec:
                time.sleep(self.min_interval_sec - elapsed)

            self._last_req_ts = time.monotonic()
            try:
                resp = self.session.get(url, params=params, timeout=30)
            except requests.RequestException as exc:
                wait = min(2.0 * attempt, 10.0)
                logger.warning("Request error (%s) for %s — retrying in %.1fs", exc, url, wait)
                time.sleep(wait)
                continue

            if resp.status_code == 200:
                data = resp.json()
                with cache_file.open("w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                return data

            if resp.status_code == 404:
                with cache_file.open("w", encoding="utf-8") as fh:
                    json.dump([], fh)
                return []

            if resp.status_code == 429 or resp.status_code >= 500:
                retry_after = resp.headers.get("Retry-After")
                wait = float(retry_after) if retry_after and retry_after.isdigit() else (1.5 * (2 ** (attempt - 1)))
                logger.warning(
                    "HTTP %d for %s (attempt %d/%d) — waiting %.1fs",
                    resp.status_code,
                    url,
                    attempt,
                    max_retries,
                    wait,
                )
                time.sleep(wait)
                continue

            resp.raise_for_status()

        raise RuntimeError(f"Failed to fetch {url} after {max_retries} retries")

    # -------------------------------------------------------------------------
    # OpenF1 endpoints
    # -------------------------------------------------------------------------
    def get_openf1_meetings(self, season: int) -> pd.DataFrame:
        data = self.get_json(f"{OPENF1_BASE_URL}/meetings", {"year": season})
        return pd.DataFrame(data) if isinstance(data, list) else pd.DataFrame()

    def get_openf1_sessions(self, season: int) -> pd.DataFrame:
        data = self.get_json(f"{OPENF1_BASE_URL}/sessions", {"year": season})
        df = pd.DataFrame(data) if isinstance(data, list) else pd.DataFrame()
        if df.empty:
            return df
        # Keep only official GP weekend sessions (skip pre-season testing "Day 1/2/3")
        df["session_code"] = df["session_name"].map(SESSION_NAME_TO_CODE)
        df = df[df["session_code"].notna()].copy()
        if "is_cancelled" in df.columns:
            df = df[df["is_cancelled"] != True].copy()
        df["date_start_dt"] = pd.to_datetime(df["date_start"], errors="coerce", utc=True)
        df = df.sort_values("date_start_dt").reset_index(drop=True)
        return df

    def get_openf1_session_bundle(self, session_key: int) -> Dict[str, pd.DataFrame]:
        """Fetch drivers, laps, stints, pit, weather, and race_control for one OpenF1 session."""
        bundle: Dict[str, pd.DataFrame] = {}
        for ep in ("drivers", "laps", "stints", "pit", "weather", "race_control"):
            data = self.get_json(f"{OPENF1_BASE_URL}/{ep}", {"session_key": session_key})
            bundle[ep] = pd.DataFrame(data) if isinstance(data, list) else pd.DataFrame()
        return bundle

    # -------------------------------------------------------------------------
    # Jolpica-F1 (Ergast-compatible) endpoints
    # -------------------------------------------------------------------------
    def get_jolpica_races(self, season: int) -> List[dict]:
        data = self.get_json(f"{JOLPICA_BASE_URL}/{season}/races.json", {"limit": 100})
        return data.get("MRData", {}).get("RaceTable", {}).get("Races", []) if isinstance(data, dict) else []

    def get_jolpica_race_results(self, season: int, round_number: int) -> List[dict]:
        data = self.get_json(f"{JOLPICA_BASE_URL}/{season}/{round_number}/results.json", {"limit": 100})
        races = data.get("MRData", {}).get("RaceTable", {}).get("Races", []) if isinstance(data, dict) else []
        return races[0].get("Results", []) if races else []

    def get_jolpica_sprint_results(self, season: int, round_number: int) -> List[dict]:
        data = self.get_json(f"{JOLPICA_BASE_URL}/{season}/{round_number}/sprint.json", {"limit": 100})
        races = data.get("MRData", {}).get("RaceTable", {}).get("Races", []) if isinstance(data, dict) else []
        return races[0].get("SprintResults", []) if races else []
