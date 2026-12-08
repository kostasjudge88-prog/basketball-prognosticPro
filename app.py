import json
from pathlib import Path
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Basketball Analytics", page_icon="🏀")
st.title("🏀 Basketball Analytics")


def load(name: str):
    path = Path("data") / f"{name}.json"
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []


league = st.radio("Διοργάνωση", ["NBA", "EuroLeague"], horizontal=True)
prefix = "nba" if league == "NBA" else "euro"
section = st.selectbox(
    "Ενότητα",
    ["Προβλέψεις", "Πρόγραμμα", "Παίκτες", "Ομάδες", "Hack a Stat", "Κατάσταση πηγών"],
)

if section == "Προβλέψεις":
    st.caption("Πειραματικές πιθανότητες από ιστορικά σκορ, ELO και προσομοίωση. Δεν είναι βαθμονομημένες.")
    rows = load(f"{prefix}_predictions")
    if not rows:
        st.info("Δεν υπάρχουν διαθέσιμες προβλέψεις. Εκτέλεσε πρώτα το GitHub workflow.")
    for r in rows:
        if not isinstance(r, dict):
            continue
        home = r.get("home", "Home")
        away = r.get("away", "Away")
        game_date = str(r.get("date", ""))[:10]
        with st.expander(f"{home} – {away} | {game_date}"):
            st.write("Εκτιμώμενο σκορ", r.get("home_score", "-"), "–", r.get("away_score", "-"))
            home_win = float(r.get("home_win", 0.5) or 0.5)
            away_win = float(r.get("away_win", 1.0 - home_win) or 0.0)
            st.metric("Πιθανότητα νίκης γηπεδούχου", f"{home_win:.1%}")
            st.metric("Πιθανότητα νίκης φιλοξενούμενου", f"{away_win:.1%}")

            handicap = r.get("handicap") or {}
            if isinstance(handicap, dict) and handicap:
                st.write("Handicap γηπεδούχου")
                st.dataframe(
                    pd.DataFrame([{"Γραμμή": k, "Κάλυψη": f"{float(v):.1%}"} for k, v in handicap.items()])
                )

            totals = r.get("totals") or {}
            if isinstance(totals, dict) and totals:
                st.write("Συνολικοί πόντοι")
                st.dataframe(
                    pd.DataFrame(
                        [
                            {"Γραμμή": k, "Over": f"{float(v):.1%}", "Under": f"{1.0 - float(v):.1%}"}
                            for k, v in totals.items()
                        ]
                    )
                )

            if r.get("generated"):
                st.caption("Υπολογισμός: " + str(r["generated"]))

elif section == "Παίκτες":
    d = load(f"{prefix}_players")
    if not d:
        d = load(f"{prefix}_player_stats")
    if not d:
        st.info("Δεν υπάρχουν δεδομένα παικτών.")
    else:
        df_players = pd.json_normalize(d)
        for col, target in [
            ("pts", "pts_per_min"),
            ("reb", "reb_per_min"),
            ("ast", "ast_per_min"),
        ]:
            if target not in df_players.columns and col in df_players.columns and "minutes" in df_players.columns:
                mins = pd.to_numeric(df_players["minutes"], errors="coerce").fillna(0.0)
                vals = pd.to_numeric(df_players[col], errors="coerce").fillna(0.0)
                df_players[target] = (vals / mins.replace(0, pd.NA)).fillna(0.0).round(3)
        st.dataframe(df_players)

else:
    key_map = {
        "Πρόγραμμα": f"{prefix}_games",
        "Ομάδες": f"{prefix}_teams",
        "Hack a Stat": "hack",
        "Κατάσταση πηγών": "status",
    }
    key = key_map[section]
    d = load(key)
    if not d:
        st.info("Δεν υπάρχουν δεδομένα.")
    elif key == "status":
        st.json(d)
    elif key == "hack":
        for t in d:
            if isinstance(t, dict):
                st.caption(str(t.get("url", "")))
                st.dataframe(pd.DataFrame(t.get("rows", [])))
    else:
        st.dataframe(pd.json_normalize(d))
