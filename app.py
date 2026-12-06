import streamlit as st
import pandas as pd
import json
from pathlib import Path
st.set_page_config(page_title='Basketball Analytics',page_icon='🏀'); st.title('🏀 Basketball Analytics')
def load(n):
 p=Path('data')/(n+'.json'); return json.loads(p.read_text()) if p.exists() else []
league=st.radio('Διοργάνωση',['NBA','EuroLeague'],horizontal=True); prefix='nba' if league=='NBA' else 'euro'
section=st.selectbox('Ενότητα',['Προβλέψεις','Πρόγραμμα','Παίκτες','Ομάδες','Hack a Stat','Κατάσταση πηγών'])
if section=='Προβλέψεις':
 st.caption('Πειραματικές πιθανότητες από ιστορικά σκορ, ELO και προσομοίωση. Δεν είναι βαθμονομημένες.')
 rows=load(prefix+'_predictions')
 if not rows: st.info('Δεν υπάρχουν διαθέσιμες προβλέψεις. Εκτέλεσε πρώτα το GitHub workflow.')
 for r in rows:
  with st.expander(f"{r['home']} – {r['away']} | {r['date'][:10]}"):
   st.write('Εκτιμώμενο σκορ',r['home_score'], '–',r['away_score']); st.metric('Πιθανότητα νίκης γηπεδούχου',f"{r['home_win']:.1%}"); st.metric('Πιθανότητα νίκης φιλοξενούμενου',f"{r['away_win']:.1%}"); st.write('Handicap γηπεδούχου'); st.dataframe(pd.DataFrame([{'Γραμμή':k,'Κάλυψη':f'{v:.1%}'} for k,v in r['handicap'].items()])); st.write('Συνολικοί πόντοι'); st.dataframe(pd.DataFrame([{'Γραμμή':k,'Over':f'{v:.1%}','Under':f'{1-v:.1%}'} for k,v in r['totals'].items()])); st.caption('Υπολογισμός: '+r['generated'])
else:
 key={'Πρόγραμμα':prefix+'_games','Παίκτες':prefix+'_players','Ομάδες':prefix+'_teams','Hack a Stat':'hack','Κατάσταση πηγών':'status'}[section]; d=load(key)
 if not d: st.info('Δεν υπάρχουν δεδομένα.')
 elif key=='status': st.json(d)
 elif key=='hack':
  for t in d: st.caption(t['url']); st.dataframe(pd.DataFrame(t['rows']))
 else: st.dataframe(pd.json_normalize(d))
