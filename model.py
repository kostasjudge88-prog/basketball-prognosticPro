import numpy as np
import pandas as pd

def predict(games,now):
 df=pd.DataFrame(games); df['date']=pd.to_datetime(df.date,utc=True,format='mixed'); now=pd.Timestamp(now)
 hist=df[df.done & (df.date<now)].dropna(subset=['hs','as_']).sort_values('date'); elo={}; rng=np.random.default_rng(42); out=[]
 for g in hist.itertuples():
  h=elo.get(g.home,1500); a=elo.get(g.away,1500); p=1/(1+10**((a-h-60)/400)); delta=20*((g.hs>g.as_)-p); elo[g.home]=h+delta; elo[g.away]=a-delta
 def form(t):
  d=hist[(hist.home==t)|(hist.away==t)].tail(20); own=np.where(d.home==t,d.hs,d.as_).astype(float); opp=np.where(d.home==t,d.as_,d.hs).astype(float); return own,opp
 for g in df[(~df.done)&(df.date>=now)&(df.date<now+pd.Timedelta(days=14))].sort_values('date').itertuples():
  h,hd=form(g.home); a,ad=form(g.away)
  if min(len(h),len(a))<5: continue
  def avg(x): return float(np.average(x,weights=np.arange(1,len(x)+1)))
  mh=(avg(h)+avg(ad))/2+1.5; ma=(avg(a)+avg(hd))/2-1.5; adjust=np.clip((elo.get(g.home,1500)-elo.get(g.away,1500))/100,-4,4); mh+=adjust; ma-=adjust
  x=rng.normal(mh,max(7,np.std(h)),20000); y=rng.normal(ma,max(7,np.std(a)),20000); margin=x-y; total=x+y
  out.append(dict(id=g.id,date=str(g.date),home=g.home,away=g.away,home_score=round(mh,1),away_score=round(ma,1),home_win=float(np.mean(margin>0)),away_win=float(np.mean(margin<0)),handicap={str(k):float(np.mean(margin+k>0)) for k in [-12.5,-8.5,-4.5,4.5,8.5,12.5]},totals={str(k):float(np.mean(total>k)) for k in np.arange(round((mh+ma)/5)*5-15,round((mh+ma)/5)*5+16,5)+.5},h2h=int(len(hist[((hist.home==g.home)&(hist.away==g.away))|((hist.home==g.away)&(hist.away==g.home))])),sample=[len(h),len(a)],generated=str(now)))
 return out
