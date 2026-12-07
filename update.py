import io
import json
import os
import re
import time
from datetime import datetime, timezone
from typing import Any
import pandas as pd
import requests

DATA_DIR = "data"

NBA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "x-nba-stats-origin": "stats",
    "x-nba-stats-token": "true",
}

EUROLEAGUE_URL = "https://www.euroleaguebasketball.net/el/euroleague/"
EUROLEAGUE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Referer": EUROLEAGUE_URL,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "el-GR,el;q=0.9,en;q=0.8",
}

STANDARD_COLUMNS = [
    "player_name",
    "team",
    "game_date",
    "minutes",
    "pts",
    "reb",
    "ast",
    "league",
    "source_url",
]


def _request_with_retry(
    url: str,
    headers: dict[str, str],
    params: dict[str, Any] | None = None,
    timeout: int = 25,
    retries: int = 2,
) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = requests.get(url, headers=headers, params=params, timeout=timeout)
            response.raise_for_status()
            return response
        except Exception as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Αποτυχία σύνδεσης στο {url}: {last_error}")


def _parse_minutes(val: Any) -> float:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return 0.0
    if isinstance(val, (int, float)):
        return float(val)
    text = str(val).strip()
    if not text:
        return 0.0
    if ":" in text:
        parts = text.split(":")
        try:
            mins = float(parts[0])
            secs = float(parts[1]) / 60.0
            return round(mins + secs, 2)
        except Exception:
            return 0.0
    try:
        return float(text)
    except Exception:
        return 0.0


def _finalize_dataframe(df: pd.DataFrame, league_label: str, source_url: str) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=STANDARD_COLUMNS)

    out = df.copy()
    alias_map = {
        "player_name": ["player_name", "PLAYER_NAME", "player", "Player", "name", "NAME"],
        "team": ["team", "TEAM_ABBREVIATION", "team_abbreviation", "team_name", "TEAM_NAME", "teamCode"],
        "game_date": ["game_date", "GAME_DATE", "date", "DATE"],
        "minutes": ["minutes", "MIN", "min", "mp", "MP", "time"],
        "pts": ["pts", "PTS", "points", "POINTS"],
        "reb": ["reb", "REB", "rebounds", "REBOUNDS", "trb"],
        "ast": ["ast", "AST", "assists", "ASSISTS"],
    }

    for target, candidates in alias_map.items():
        if target not in out.columns:
            for cand in candidates:
                if cand in out.columns:
                    out[target] = out[cand]
                    break
        if target not in out.columns:
            out[target] = "" if target in {"player_name", "team", "game_date"} else 0.0

    out["player_name"] = out["player_name"].astype(str).str.strip()
    out["team"] = out["team"].astype(str).str.strip()
    out["game_date"] = pd.to_datetime(out["game_date"], errors="coerce")
    out["minutes"] = out["minutes"].apply(_parse_minutes)

    for stat_col in ["pts", "reb", "ast"]:
        out[stat_col] = pd.to_numeric(out[stat_col], errors="coerce").fillna(0.0)

    out = out[out["player_name"] != ""].copy()
    out["league"] = league_label
    out["source_url"] = source_url
    return out[STANDARD_COLUMNS].reset_index(drop=True)


def fetch_nba_from_nbacom(season: str = "2026-27", season_type: str = "Regular Season") -> pd.DataFrame:
    source_url = "https://www.nba.com/"
    endpoint = "https://stats.nba.com/stats/leaguegamelog"
    params = {
        "Counter": "0",
        "Direction": "DESC",
        "LeagueID": "00",
        "PlayerOrTeam": "P",
        "Season": season,
        "SeasonType": season_type,
        "Sorter": "DATE",
    }

    response = _request_with_retry(endpoint, headers=NBA_HEADERS, params=params, timeout=25, retries=2)
    payload = response.json()
    result_sets = payload.get("resultSets", [])
    if not result_sets:
        return pd.DataFrame(columns=STANDARD_COLUMNS)

    headers = result_sets[0].get("headers", [])
    rows = result_sets[0].get("rowSet", [])
    if not rows:
        return pd.DataFrame(columns=STANDARD_COLUMNS)

    raw_df = pd.DataFrame(rows, columns=headers)
    return _finalize_dataframe(raw_df, league_label="NBA", source_url=source_url)


def _extract_records_from_json_obj(obj: Any, records: list[dict[str, Any]]) -> None:
    if isinstance(obj, dict):
        lower_keys = {str(k).lower(): v for k, v in obj.items()}
        player_val = (
            lower_keys.get("playername")
            or lower_keys.get("player_name")
            or lower_keys.get("fullname")
            or lower_keys.get("full_name")
        )
        has_stats = any(k in lower_keys for k in ["pts", "points", "reb", "rebounds", "ast", "assists"])
        if player_val and has_stats:
            team_val = (
                lower_keys.get("teamname")
                or lower_keys.get("team_name")
                or lower_keys.get("teamcode")
                or lower_keys.get("team")
                or ""
            )
            records.append(
                {
                    "player_name": player_val,
                    "team": team_val,
                    "game_date": lower_keys.get("gamedate") or lower_keys.get("game_date") or lower_keys.get("date") or "",
                    "minutes": lower_keys.get("minutes") or lower_keys.get("min") or lower_keys.get("time") or 0.0,
                    "pts": lower_keys.get("pts") or lower_keys.get("points") or 0.0,
                    "reb": lower_keys.get("reb") or lower_keys.get("rebounds") or 0.0,
                    "ast": lower_keys.get("ast") or lower_keys.get("assists") or 0.0,
                }
            )
        for v in obj.values():
            _extract_records_from_json_obj(v, records)
    elif isinstance(obj, list):
        for item in obj:
            _extract_records_from_json_obj(item, records)


def fetch_euroleague_from_site() -> pd.DataFrame:
    response = _request_with_retry(EUROLEAGUE_URL, headers=EUROLEAGUE_HEADERS, timeout=25, retries=2)
    html_text = response.text
    collected_frames: list[pd.DataFrame] = []

    next_data_match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html_text,
        flags=re.DOTALL,
    )
    if next_data_match:
        try:
            parsed_json = json.loads(next_data_match.group(1))
            json_records: list[dict[str, Any]] = []
            _extract_records_from_json_obj(parsed_json, json_records)
            if json_records:
                collected_frames.append(pd.DataFrame(json_records))
        except Exception:
            pass

    try:
        tables = pd.read_html(io.StringIO(html_text))
        for tbl in tables:
            if tbl is None or tbl.empty:
                continue
            cols_lower = [str(c).strip().lower() for c in tbl.columns]
            if any(k in " ".join(cols_lower) for k in ["pts", "reb", "ast", "player", "παίκτ"]):
                collected_frames.append(tbl)
    except Exception:
        pass

    if not collected_frames:
        return pd.DataFrame(columns=STANDARD_COLUMNS)

    combined = pd.concat(collected_frames, ignore_index=True)
    return _finalize_dataframe(combined, league_label="EuroLeague", source_url=EUROLEAGUE_URL)


def build_player_per_minute_stats(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []

    grouped = (
        df.groupby(["player_name", "team", "league"], as_index=False)[["minutes", "pts", "reb", "ast"]]
        .sum()
    )
    rows: list[dict[str, Any]] = []
    for _, r in grouped.iterrows():
        mins = float(r["minutes"] or 0.0)
        pts = float(r["pts"] or 0.0)
        reb = float(r["reb"] or 0.0)
        ast = float(r["ast"] or 0.0)
        pts_per_min = round(pts / mins, 3) if mins > 0 else 0.0
        reb_per_min = round(reb / mins, 3) if mins > 0 else 0.0
        ast_per_min = round(ast / mins, 3) if mins > 0 else 0.0
        rows.append(
            {
                "player_name": r["player_name"],
                "team": r["team"],
                "league": r["league"],
                "minutes": round(mins, 1),
                "pts": round(pts, 1),
                "reb": round(reb, 1),
                "ast": round(ast, 1),
                "pts_per_min": pts_per_min,
                "reb_per_min": reb_per_min,
                "ast_per_min": ast_per_min,
                "pts_per_36": round(pts_per_min * 36.0, 1),
                "reb_per_36": round(reb_per_min * 36.0, 1),
                "ast_per_36": round(ast_per_min * 36.0, 1),
            }
        )
    return rows


def save_json_if_non_empty(path: str, payload: list[dict[str, Any]]) -> bool:
    if not payload:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return True


def load_league_data(league: str, nba_season: str = "2026-27") -> pd.DataFrame:
    normalized = (league or "").strip().lower().replace(" ", "")
    if normalized == "nba":
        return fetch_nba_from_nbacom(season=nba_season)
    if normalized == "euroleague":
        return fetch_euroleague_from_site()
    raise ValueError(f"Μη υποστηριζόμενη διοργάνωση: {league}")


def main() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    now_iso = datetime.now(timezone.utc).isoformat()
    status_path = os.path.join(DATA_DIR, "status.json")
    status_data: dict[str, Any] = {}
    if os.path.exists(status_path):
        try:
            with open(status_path, "r", encoding="utf-8") as f:
                status_data = json.load(f)
        except Exception:
            status_data = {}

    for league_key, status_key, stats_file in [
        ("NBA", "nba_players", os.path.join(DATA_DIR, "nba_player_stats.json")),
        ("EuroLeague", "euro_players", os.path.join(DATA_DIR, "euro_player_stats.json")),
    ]:
        try:
            df = load_league_data(league_key)
            player_stats = build_player_per_minute_stats(df)
            saved = save_json_if_non_empty(stats_file, player_stats)
            status_data[status_key] = {
                "ok": True,
                "count": len(player_stats),
                "saved": saved,
                "time": now_iso,
            }
        except Exception as exc:
            status_data[status_key] = {
                "ok": False,
                "error": str(exc),
                "time": now_iso,
            }

    with open(status_path, "w", encoding="utf-8") as f:
        json.dump(status_data, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
