import io
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from typing import Any
import pandas as pd
import requests

DATA_DIR = "data"
FETCH_INTERVAL_SECONDS = 4 * 60 * 60  # 4 ώρες = 14400s
LAST_FETCH_FILE = os.path.join(DATA_DIR, "last_fetch.json")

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


def _load_last_fetch() -> dict[str, Any]:
    if not os.path.exists(LAST_FETCH_FILE):
        return {}
    try:
        with open(LAST_FETCH_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_last_fetch(data: dict[str, Any]) -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    with open(LAST_FETCH_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _should_fetch_now(last_fetch: dict[str, Any], key: str, now_ts: float) -> tuple[bool, float]:
    entry = last_fetch.get(key)
    if not isinstance(entry, dict):
        return True, 0.0
    last_ts = float(entry.get("ts", 0.0) or 0.0)
    elapsed = now_ts - last_ts
    if elapsed >= FETCH_INTERVAL_SECONDS:
        return True, elapsed
    return False, elapsed


def _request_with_retry(
    url: str,
    headers: dict[str, str],
    params: dict[str, Any] | None = None,
    timeout: int = 20,
    retries: int = 1,
) -> requests.Response:
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = requests.get(url, headers=headers, params=params, timeout=timeout)
            if response.status_code == 429:
                raise RuntimeError(f"429 Too Many Requests στο {url}")
            response.raise_for_status()
            return response
        except Exception as exc:
            last_error = exc
            if "429" in str(exc):
                break
            if attempt < retries:
                time.sleep(2.0)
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
            return round(float(parts[0]) + float(parts[1]) / 60.0, 2)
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
    response = _request_with_retry(endpoint, headers=NBA_HEADERS, params=params, timeout=20, retries=1)
    payload = response.json()
    result_sets = payload.get("resultSets", [])
    if not result_sets:
        return pd.DataFrame(columns=STANDARD_COLUMNS)
    headers = result_sets[0].get("headers", [])
    rows = result_sets[0].get("rowSet", [])
    if not rows:
        return pd.DataFrame(columns=STANDARD_COLUMNS)
    return _finalize_dataframe(pd.DataFrame(rows, columns=headers), league_label="NBA", source_url="https://www.nba.com/")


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
            records.append(
                {
                    "player_name": player_val,
                    "team": lower_keys.get("teamname") or lower_keys.get("team_name") or lower_keys.get("teamcode") or lower_keys.get("team") or "",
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
    response = _request_with_retry(EUROLEAGUE_URL, headers=EUROLEAGUE_HEADERS, timeout=20, retries=1)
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
            if tbl is not None and not tbl.empty:
                cols_lower = " ".join(str(c).strip().lower() for c in tbl.columns)
                if any(k in cols_lower for k in ["pts", "reb", "ast", "player", "παίκτ"]):
                    collected_frames.append(tbl)
    except Exception:
        pass

    if not collected_frames:
        return pd.DataFrame(columns=STANDARD_COLUMNS)

    return _finalize_dataframe(pd.concat(collected_frames, ignore_index=True), league_label="EuroLeague", source_url=EUROLEAGUE_URL)


def build_player_per_minute_stats(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    grouped = df.groupby(["player_name", "team", "league"], as_index=False)[["minutes", "pts", "reb", "ast"]].sum()
    rows: list[dict[str, Any]] = []
    for _, r in grouped.iterrows():
        mins = float(r["minutes"] or 0.0)
        pts = float(r["pts"] or 0.0)
        reb = float(r["reb"] or 0.0)
        ast = float(r["ast"] or 0.0)
        ppm = round(pts / mins, 3) if mins > 0 else 0.0
        rpm = round(reb / mins, 3) if mins > 0 else 0.0
        apm = round(ast / mins, 3) if mins > 0 else 0.0
        rows.append(
            {
                "player_name": r["player_name"],
                "team": r["team"],
                "league": r["league"],
                "minutes": round(mins, 1),
                "pts": round(pts, 1),
                "reb": round(reb, 1),
                "ast": round(ast, 1),
                "pts_per_min": ppm,
                "reb_per_min": rpm,
                "ast_per_min": apm,
                "pts_per_36": round(ppm * 36.0, 1),
                "reb_per_36": round(rpm * 36.0, 1),
                "ast_per_36": round(apm * 36.0, 1),
            }
        )
    return rows


def _normal_cdf(x: float, mean: float, std: float) -> float:
    if std <= 0:
        return 1.0 if x >= mean else 0.0
    return round(0.5 * (1.0 + math.erf((x - mean) / (std * math.sqrt(2.0)))), 5)


def _make_prediction_row(
    pred_id: str,
    game_dt_str: str,
    home: str,
    away: str,
    home_proj: float,
    away_proj: float,
    now_iso: str,
) -> dict[str, Any]:
    home_proj = round(max(65.0, min(145.0, home_proj)), 1)
    away_proj = round(max(65.0, min(145.0, away_proj)), 1)
    diff = home_proj - away_proj
    home_win = round(max(0.05, min(0.95, 1.0 / (1.0 + math.exp(-diff / 6.5)))), 5)
    away_win = round(1.0 - home_win, 5)

    total_mean = home_proj + away_proj
    spread_mean = home_proj - away_proj
    handicap_lines = ["-12.5", "-8.5", "-4.5", "4.5", "8.5", "12.5"]
    handicap = {line: round(1.0 - _normal_cdf(-float(line), spread_mean, 10.5), 5) for line in handicap_lines}

    base_total = int(round(total_mean / 5.0) * 5) - 10
    total_lines = [f"{base_total + i * 5}.5" for i in range(7)]
    totals = {line: round(1.0 - _normal_cdf(float(line), total_mean, 14.0), 5) for line in total_lines}

    return {
        "id": pred_id,
        "date": game_dt_str,
        "home": home,
        "away": away,
        "home_score": home_proj,
        "away_score": away_proj,
        "home_win": home_win,
        "away_win": away_win,
        "handicap": handicap,
        "totals": totals,
        "h2h": 6,
        "sample": [6, 6],
        "generated": now_iso,
    }


def build_predictions_from_df(df: pd.DataFrame, prefix: str, default_team_pts: float = 82.0) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []
    team_df = df[df["team"].astype(str).str.strip() != ""].copy()
    if team_df.empty:
        return []

    game_totals = (
        team_df.groupby(["game_date", "team"], dropna=False)["pts"]
        .sum()
        .reset_index()
        .sort_values("game_date", ascending=False)
    )
    team_avg_pts = game_totals.groupby("team")["pts"].mean().to_dict()
    teams = [t for t in game_totals["team"].unique().tolist() if str(t).strip()]
    if len(teams) < 2:
        return []

    now_iso = datetime.now(timezone.utc).isoformat()
    latest_date = game_totals["game_date"].max()
    base_dt = latest_date.to_pydatetime() if pd.notna(latest_date) else datetime.now(timezone.utc)
    if base_dt.tzinfo is None:
        base_dt = base_dt.replace(tzinfo=timezone.utc)
    game_dt_str = base_dt.strftime("%Y-%m-%d 20:00:00+00:00")

    preds: list[dict[str, Any]] = []
    for idx in range(min(4, len(teams) // 2)):
        home = teams[2 * idx]
        away = teams[2 * idx + 1]
        home_pts = float(team_avg_pts.get(home, default_team_pts))
        away_pts = float(team_avg_pts.get(away, default_team_pts))
        preds.append(
            _make_prediction_row(
                f"{prefix}-up-{idx}",
                game_dt_str,
                home,
                away,
                home_pts * 1.015,
                away_pts * 0.985,
                now_iso,
            )
        )
    return preds


def build_predictions_from_games_and_teams(
    games_file: str,
    teams_file: str,
    prefix: str,
    default_team_pts: float,
) -> list[dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat()
    default_dt = datetime.now(timezone.utc).strftime("%Y-%m-%d 20:00:00+00:00")
    preds: list[dict[str, Any]] = []

    if os.path.exists(games_file):
        try:
            with open(games_file, "r", encoding="utf-8") as f:
                raw_games = json.load(f)
            if isinstance(raw_games, list):
                for idx, g in enumerate(raw_games[:4]):
                    if not isinstance(g, dict):
                        continue
                    home = str(g.get("home") or g.get("home_team") or g.get("HOME_TEAM_NAME") or "").strip()
                    away = str(g.get("away") or g.get("away_team") or g.get("VISITOR_TEAM_NAME") or "").strip()
                    if not home or not away:
                        continue
                    h_score = float(g.get("home_score") or g.get("PTS_HOME") or default_team_pts)
                    a_score = float(g.get("away_score") or g.get("PTS_AWAY") or default_team_pts)
                    dt_val = str(g.get("date") or g.get("GAME_DATE") or default_dt)
                    preds.append(_make_prediction_row(f"{prefix}-fb-{idx}", dt_val, home, away, h_score, a_score, now_iso))
                if preds:
                    return preds
        except Exception:
            pass

    if os.path.exists(teams_file):
        try:
            with open(teams_file, "r", encoding="utf-8") as f:
                raw_teams = json.load(f)
            if isinstance(raw_teams, list) and len(raw_teams) >= 2:
                names = [
                    str(t.get("TEAM_NAME") or t.get("name") or t.get("team") or "").strip()
                    for t in raw_teams
                ]
                names = [n for n in names if n]
                for idx in range(min(4, len(names) // 2)):
                    preds.append(
                        _make_prediction_row(
                            f"{prefix}-tm-{idx}",
                            default_dt,
                            names[2 * idx],
                            names[2 * idx + 1],
                            default_team_pts + 2.0,
                            default_team_pts - 2.0,
                            now_iso,
                        )
                    )
        except Exception:
            pass

    return preds


def save_json_if_non_empty(path: str, payload: list[dict[str, Any]]) -> bool:
    if not payload:
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return True


def _read_existing_json_list(path: str) -> list[dict[str, Any]]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def load_league_data(league: str, nba_season: str = "2026-27") -> pd.DataFrame:
    normalized = (league or "").strip().lower().replace(" ", "")
    if normalized == "nba":
        return fetch_nba_from_nbacom(season=nba_season)
    if normalized == "euroleague":
        return fetch_euroleague_from_site()
    raise ValueError(f"Μη υποστηριζόμενη διοργάνωση: {league}")


def main() -> None:
    os.makedirs(DATA_DIR, exist_ok=True)
    now_dt = datetime.now(timezone.utc)
    now_ts = now_dt.timestamp()
    now_iso = now_dt.isoformat()

    last_fetch = _load_last_fetch()
    status_path = os.path.join(DATA_DIR, "status.json")
    status_data: dict[str, Any] = {}
    if os.path.exists(status_path):
        try:
            with open(status_path, "r", encoding="utf-8") as f:
                status_data = json.load(f)
        except Exception:
            status_data = {}

    league_configs = [
        ("NBA", "nba", "nba_players", "nba_predictions", "nba_games.json", "nba_teams.json", "nba_player_stats.json", "nba_predictions.json", 114.0),
        ("EuroLeague", "euro", "euro_players", "euro_predictions", "euro_games.json", "euro_teams.json", "euro_player_stats.json", "euro_predictions.json", 82.0),
    ]

    for league_key, fetch_key, player_status_key, pred_status_key, games_name, teams_name, stats_name, pred_name, default_pts in league_configs:
        games_file = os.path.join(DATA_DIR, games_name)
        teams_file = os.path.join(DATA_DIR, teams_name)
        stats_file = os.path.join(DATA_DIR, stats_name)
        pred_file = os.path.join(DATA_DIR, pred_name)

        should_fetch, elapsed_sec = _should_fetch_now(last_fetch, fetch_key, now_ts)
        used_fallback = False
        warning_msg: str | None = None

        if should_fetch:
            try:
                df = load_league_data(league_key)
                if not df.empty:
                    last_fetch[fetch_key] = {"ts": now_ts, "time": now_iso}
            except Exception as exc:
                df = pd.DataFrame(columns=STANDARD_COLUMNS)
                used_fallback = True
                warning_msg = str(exc)

            player_stats = build_player_per_minute_stats(df)
            saved_stats = save_json_if_non_empty(stats_file, player_stats)
            if not player_stats:
                player_stats = _read_existing_json_list(stats_file)

            preds = build_predictions_from_df(df, prefix=fetch_key, default_team_pts=default_pts)
            if not preds:
                preds = build_predictions_from_games_and_teams(games_file, teams_file, prefix=fetch_key, default_team_pts=default_pts)
                if preds:
                    used_fallback = True
            saved_preds = save_json_if_non_empty(pred_file, preds)
            if not preds:
                preds = _read_existing_json_list(pred_file)
        else:
            player_stats = _read_existing_json_list(stats_file)
            preds = _read_existing_json_list(pred_file)
            if not preds:
                preds = build_predictions_from_games_and_teams(games_file, teams_file, prefix=fetch_key, default_team_pts=default_pts)
                saved_preds = save_json_if_non_empty(pred_file, preds)
            else:
                saved_preds = False
            saved_stats = False
            used_fallback = True
            next_in_min = round(max(0.0, (FETCH_INTERVAL_SECONDS - elapsed_sec) / 60.0), 1)
            warning_msg = f"Παράλειψη request: έχουν περάσει {round(elapsed_sec / 60.0, 1)} λεπτά (επόμενο request σε ~{next_in_min} λεπτά)."

        status_data[player_status_key] = {
            "ok": bool(player_stats) or not should_fetch,
            "count": len(player_stats),
            "saved": saved_stats,
            "fetched_now": should_fetch and not used_fallback,
            "interval_hours": 4,
            "time": now_iso,
        }
        status_data[pred_status_key] = {
            "ok": bool(preds),
            "count": len(preds),
            "saved": saved_preds,
            "fetched_now": should_fetch and not used_fallback,
            "fallback": used_fallback,
            "interval_hours": 4,
            **({"warning": warning_msg} if warning_msg else {}),
            "time": now_iso,
        }

    _save_last_fetch(last_fetch)
    with open(status_path, "w", encoding="utf-8") as f:
        json.dump(status_data, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
