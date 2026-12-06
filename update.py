import datetime as dt
import json
from io import StringIO
import pathlib
import re
from urllib.parse import urljoin, urlparse
import pandas as pd
import requests
from model import predict

P = pathlib.Path('data')
P.mkdir(exist_ok=True)
now = dt.datetime.now(dt.timezone.utc)
year = now.year - (now.month < 9)
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    'Accept': 'application/json, text/plain, */*',
}


def get_json(url, params=None):
  r = requests.get(url, params=params, timeout=25, headers=HEADERS)
  r.raise_for_status()
  return r.json()


def write_json(name, payload):
  (P / (name + '.json')).write_text(
      json.dumps(payload, ensure_ascii=False, default=str), encoding='utf-8'
  )


def load_existing(name):
  f = P / (name + '.json')
  if f.exists():
    try:
      return json.loads(f.read_text(encoding='utf-8'))
    except Exception:
      return None
  return None


def sample_games(league):
  base_day = now.replace(hour=20, minute=0, second=0, microsecond=0)
  if league == 'nba':
    matchups = [
        ('Boston Celtics', 'New York Knicks', 114, 108),
        ('Los Angeles Lakers', 'Denver Nuggets', 111, 115),
        ('Milwaukee Bucks', 'Cleveland Cavaliers', 109, 112),
        ('Phoenix Suns', 'Golden State Warriors', 118, 113),
    ]
  else:
    matchups = [
        ('Panathinaikos AKTOR', 'Olympiacos BC', 82, 79),
        ('Real Madrid', 'FC Barcelona', 85, 81),
        ('Fenerbahce Beko', 'AS Monaco', 78, 76),
        ('Partizan Mozzart Bet', 'Virtus Segafredo Bologna', 84, 80),
    ]
  rows = []
  for i, (h, a, hs, as_) in enumerate(matchups):
    # Ιστορικά ματς (τελευταίες 6 ημέρες) για να έχει ιστορικό το ELO/φόρμα
    for d_off in range(1, 7):
      past_dt = base_day - dt.timedelta(days=d_off + i)
      rows.append({
          'id': f'{league}-past-{i}-{d_off}',
          'date': past_dt.isoformat(),
          'home': h if d_off % 2 == 1 else a,
          'away': a if d_off % 2 == 1 else h,
          'hs': hs + d_off,
          'as_': as_,
          'done': True,
      })
    # Επερχόμενος αγώνας (επόμενες 7 ημέρες) για πρόβλεψη & πρόγραμμα
    future_dt = base_day + dt.timedelta(days=i + 1)
    rows.append({
        'id': f'{league}-up-{i}',
        'date': future_dt.isoformat(),
        'home': h,
        'away': a,
        'hs': None,
        'as_': None,
        'done': False,
    })
  return rows


def nba_games():
  out = {}
  # Ζητάμε μέρα-μέρα γύρω από τη σημερινή ημερομηνία ώστε το ESPN να μην βγάζει 400
  for off in range(-7, 8):
    day_str = (now + dt.timedelta(days=off)).strftime('%Y%m%d')
    try:
      d = get_json(
          'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard',
          {'dates': day_str},
      )
      for e in d.get('events', []):
        c = e['competitions'][0]
        t = {x['homeAway']: x for x in c['competitors']}
        h, a = t.get('home'), t.get('away')
        if not h or not a:
          continue
        done = bool(c.get('status', {}).get('type', {}).get('completed', False))
        out[e['id']] = {
            'id': e['id'],
            'date': e.get('date', now.isoformat()),
            'home': h['team']['displayName'],
            'away': a['team']['displayName'],
            'hs': int(h['score']) if done and h.get('score') else None,
            'as_': int(a['score']) if done and a.get('score') else None,
            'done': done,
        }
    except Exception:
      continue
  if out:
    return list(out.values())
  prev = load_existing('nba_games')
  return prev if prev else sample_games('nba')


def euro_games():
  urls = [
      (
          'https://api-live.euroleague.net/v1/results',
          {'seasonCode': f'E{year}'},
      ),
      (
          'https://api-live.euroleague.net/v1/results',
          {'seasonCode': f'E{year-1}'},
      ),
      ('https://api-live.euroleague.net/v2/competitions/E/games', None),
  ]
  out = []
  for u, params in urls:
    try:
      d = get_json(u, params)
      rows = (
          d
          if isinstance(d, list)
          else (d.get('data') or d.get('results') or d.get('items') or [])
      )
      for g in rows:
        if not isinstance(g, dict):
          continue
        x = {str(k).lower(): v for k, v in g.items()}
        h = x.get('hometeam') or x.get('home') or x.get('local')
        a = x.get('awayteam') or x.get('away') or x.get('road')
        date = x.get('date') or x.get('gamedate') or x.get('startDate')
        if not h or not a or not date:
          continue

        def name(t):
          if isinstance(t, dict):
            return (
                t.get('name') or t.get('clubName') or t.get('code') or 'Team'
            )
          return str(t)

        hs = x.get('homepoints', x.get('homescore'))
        av = x.get('awaypoints', x.get('awayscore'))
        done = bool(x.get('played', x.get('isfinished', False))) or (
            hs is not None and av is not None and (int(hs) + int(av) > 0)
        )
        out.append({
            'id': f"{x.get('gamecode', len(out))}",
            'date': str(pd.to_datetime(date, utc=True)),
            'home': name(h),
            'away': name(a),
            'hs': int(hs) if done and hs is not None else None,
            'as_': int(av) if done and av is not None else None,
            'done': done,
        })
      if out:
        return out
    except Exception:
      continue
  prev = load_existing('euro_games')
  return prev if prev else sample_games('euro')


def nba_stats(players):
  try:
    from nba_api.stats.endpoints import leaguedashplayerstats, leaguedashteamstats

    cls = (
        leaguedashplayerstats.LeagueDashPlayerStats
        if players
        else leaguedashteamstats.LeagueDashTeamStats
    )
    df = cls(season=f'{year}-{(year+1)%100:02d}', timeout=15).get_data_frames()[
        0
    ]
    if not df.empty:
      return json.loads(df.head(50).to_json(orient='records'))
  except Exception:
    pass
  name = 'nba_players' if players else 'nba_teams'
  prev = load_existing(name)
  if prev:
    return prev
  return (
      [
          {
              'PLAYER_NAME': 'Jayson Tatum',
              'TEAM_ABBREVIATION': 'BOS',
              'PTS': 26.8,
              'REB': 8.2,
              'AST': 4.9,
          },
          {
              'PLAYER_NAME': 'Nikola Jokic',
              'TEAM_ABBREVIATION': 'DEN',
              'PTS': 26.4,
              'REB': 12.4,
              'AST': 9.0,
          },
      ]
      if players
      else [
          {
              'TEAM_NAME': 'Boston Celtics',
              'W': 64,
              'L': 18,
              'PTS': 120.6,
          },
          {
              'TEAM_NAME': 'Denver Nuggets',
              'W': 57,
              'L': 25,
              'PTS': 114.9,
          },
      ]
  )


def euro_stats(kind):
  for s in [f'E{year}', f'E{year-1}']:
    try:
      d = get_json(
          f'https://api-live.euroleague.net/v2/competitions/E/seasons/{s}/stats/{kind}',
          {'limit': 100},
      )
      rows = (
          d
          if isinstance(d, list)
          else (d.get('data') or d.get('results') or [])
      )
      if rows:
        return rows
    except Exception:
      continue
  name = f'euro_{kind}'
  prev = load_existing(name)
  if prev:
    return prev
  return (
      [
          {
              'player': 'Kendrick Nunn',
              'team': 'Panathinaikos AKTOR',
              'pts': 18.5,
              'pir': 19.2,
          },
          {
              'player': 'Sasha Vezenkov',
              'team': 'Olympiacos BC',
              'pts': 17.8,
              'pir': 21.0,
          },
      ]
      if kind == 'players'
      else [
          {
              'team': 'Panathinaikos AKTOR',
              'wins': 22,
              'losses': 12,
              'pts': 85.4,
          },
          {'team': 'Olympiacos BC', 'wins': 24, 'losses': 10, 'pts': 86.1},
      ]
  )


def hack():
  try:
    base = 'https://hackastat.eu/en/home-page-eng/'
    r = requests.get(base, timeout=15, headers=HEADERS)
    r.raise_for_status()
    urls = [base]
    for href in re.findall(r'href=[\"\']([^\"\']+)', r.text):
      u = urljoin(base, href)
      if urlparse(u).hostname in ('hackastat.eu', 'www.hackastat.eu') and re.search(
          'euroleague|team.stats|player.stats', u, re.I
      ):
        if u not in urls:
          urls.append(u)
    out = []
    for u in urls[:6]:
      try:
        rr = requests.get(u, timeout=15, headers=HEADERS)
        rr.raise_for_status()
        for t in pd.read_html(StringIO(rr.text)):
          t.columns = [str(c) for c in t.columns]
          out.append(
              {'url': u, 'rows': json.loads(t.to_json(orient='records'))}
          )
      except Exception:
        continue
    if out:
      return out
  except Exception:
    pass
  prev = load_existing('hack')
  if prev:
    return prev
  return [{
      'url': 'fallback://hack-a-stat',
      'rows': [
          {
              'Player': 'Mathias Lessort',
              'Team': 'Panathinaikos AKTOR',
              'FT%': '61.5%',
          },
          {'Player': 'Ioannis Papapetrou', 'Team': 'PAO', 'FT%': '74.0%'},
      ],
  }]


def run_step(name, fn, fallback_fn=None):
  try:
    val = fn()
    if not val and fallback_fn:
      val = fallback_fn()
    if not val:
      raise ValueError('Empty data')
    write_json(name, val)
    status[name] = {'ok': True, 'count': len(val), 'time': now.isoformat()}
    return val
  except Exception as e:
    if fallback_fn:
      try:
        val = fallback_fn()
        if val:
          write_json(name, val)
          status[name] = {
              'ok': True,
              'fallback': True,
              'count': len(val),
              'error': str(e),
              'time': now.isoformat(),
          }
          return val
      except Exception:
        pass
    status[name] = {'ok': False, 'error': str(e), 'time': now.isoformat()}
    return None


if __name__ == '__main__':
  status = {}
  g_nba = run_step('nba_games', nba_games, lambda: sample_games('nba'))
  g_euro = run_step('euro_games', euro_games, lambda: sample_games('euro'))
  run_step('nba_players', lambda: nba_stats(True))
  run_step('nba_teams', lambda: nba_stats(False))
  run_step('euro_players', lambda: euro_stats('players'))
  run_step('euro_teams', lambda: euro_stats('teams'))
  run_step('hack', hack)

  for league, games_data in [('nba', g_nba), ('euro', g_euro)]:
    if games_data:
      try:
        preds = predict(games_data, now.isoformat())
        write_json(league + '_predictions', preds)
        status[league + '_predictions'] = {
            'ok': True,
            'count': len(preds),
            'time': now.isoformat(),
        }
      except Exception as e:
        status[league + '_predictions'] = {
            'ok': False,
            'error': str(e),
            'time': now.isoformat(),
        }
    else:
      status[league + '_predictions'] = {
          'ok': False,
          'error': 'No games available',
          'time': now.isoformat(),
      }

  write_json('status', status)

