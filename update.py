import requests, json, datetime as dt, pathlib, re
import pandas as pd
from io import StringIO
from urllib.parse import urljoin,urlparse
from model import predict
P=pathlib.Path('data'); P.mkdir(exist_ok=True)
now=dt.datetime.now(dt.timezone.utc); year=now.year-(now.month<9)
def get(url,params=None):
 r=requests.get(url,params=params,timeout=40,headers={'User-Agent':'Mozilla/5.0'}); r.raise_for_status(); return r.json()
def save(name,fn):
 try:
  data=fn()
  if not data: raise ValueError('Empty response')
  (P/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,default=str)); status[name]={'ok':True,'time':now.isoformat()}
 except Exception as e: status[name]={'ok':False,'error':str(e)}
def nba():
 out={}
 for m in pd.period_range(f'{year-1}-10',f'{year+1}-06',freq='M'):
  d=get('https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard',{'dates':f'{m.start_time:%Y%m%d}-{m.end_time:%Y%m%d}','limit':1000})
  for e in d.get('events',[]):
   c=e['competitions'][0]; t={x['homeAway']:x for x in c['competitors']}; h,a=t['home'],t['away']; done=c['status']['type'].get('completed',False)
   out[e['id']]=dict(id=e['id'],date=e['date'],home=h['team']['displayName'],away=a['team']['displayName'],hs=int(h['score']) if done else None,as_=int(a['score']) if done else None,done=done)
 return list(out.values())
def euro():
 out=[]
 for y in [year-1,year]:
  d=get('https://api-live.euroleague.net/v1/results',{'seasonCode':f'E{y}'})
  rows=d if isinstance(d,list) else d.get('data',d.get('results',[]))
  for g in rows:
   x={str(k).lower():v for k,v in g.items()}; h=x.get('hometeam') or x.get('home'); a=x.get('awayteam') or x.get('away'); date=x.get('date') or x.get('gamedate');
   if not h or not a or not date: continue
   def name(t): return t.get('name') or t.get('clubName') or t.get('code') if isinstance(t,dict) else str(t)
   hs=x.get('homepoints',x.get('homescore')); av=x.get('awaypoints',x.get('awayscore')); done=bool(x.get('played',x.get('isfinished',False))) or (hs is not None and av is not None and int(hs)+int(av)>0)
   out.append(dict(id=f'{y}-{x.get("gamecode",len(out))}',date=str(pd.to_datetime(date,utc=True)),home=name(h),away=name(a),hs=int(hs) if done else None,as_=int(av) if done else None,done=done))
 return out
def nba_stats(players):
 from nba_api.stats.endpoints import leaguedashplayerstats,leaguedashteamstats
 cls=leaguedashplayerstats.LeagueDashPlayerStats if players else leaguedashteamstats.LeagueDashTeamStats
 return json.loads(cls(season=f'{year}-{(year+1)%100:02d}',timeout=45).get_data_frames()[0].to_json(orient='records'))
def euro_stats(kind):
 d=get(f'https://api-live.euroleague.net/v2/competitions/E/seasons/E{year}/stats/{kind}',{'limit':500}); return d if isinstance(d,list) else d.get('data',d.get('results',[]))
def hack():
 base='https://hackastat.eu/en/home-page-eng/'; r=requests.get(base,timeout=30); r.raise_for_status(); urls=[base]
 for href in re.findall(r'href=[\"\']([^\"\']+)',r.text):
  u=urljoin(base,href)
  if urlparse(u).hostname in ('hackastat.eu','www.hackastat.eu') and re.search('euroleague|team.stats|player.stats',u,re.I) and u not in urls: urls.append(u)
 out=[]
 for u in urls[:12]:
  try:
   r=requests.get(u,timeout=25); r.raise_for_status()
   for t in pd.read_html(StringIO(r.text)):
    t.columns=[str(c) for c in t.columns]; out.append({'url':u,'rows':json.loads(t.to_json(orient='records'))})
  except Exception: continue
 return out
if __name__=='__main__':
 status={}
 for n,f in [('nba_games',nba),('euro_games',euro),('nba_players',lambda:nba_stats(True)),('nba_teams',lambda:nba_stats(False)),('euro_players',lambda:euro_stats('players')),('euro_teams',lambda:euro_stats('teams')),('hack',hack)]: save(n,f)
 for league in ['nba','euro']:
  def run():
   games=json.loads((P/f'{league}_games.json').read_text()); return predict(games,now.isoformat())
  if status[league+'_games']['ok']: save(league+'_predictions',run)
 (P/'status.json').write_text(json.dumps(status,ensure_ascii=False))
