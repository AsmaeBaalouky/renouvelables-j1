"""Tableau de bord : rejouer n'importe quel jour de la période de test.

    streamlit run dashboard/app.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from enr.config import path  # noqa: E402

BLUE, ORANGE, GREY = "#257de0", "#f47230", "#9c9c9c"
st.set_page_config(page_title="Éolien & solaire J+1", page_icon="⚡", layout="wide")


@st.cache_data
def load():
    preds = pd.read_parquet(path("processed").parent / "test_predictions.parquet")
    metrics = json.loads((path("reports_dir") / "metrics.json").read_text())["metrics"]
    return preds, metrics


preds, metrics = load()
st.title("⚡ Prévoir la veille l'éolien et le solaire français")
st.caption("Données réelles RTE éCO2mix et Open-Meteo · prévision émise la veille à 10:00 UTC "
           "avec la météo prévue la veille · période de test jamais vue par le modèle")

col1, col2 = st.columns([1, 3])
energy = col1.radio("Énergie", ["eolien", "solaire"], format_func={"eolien": "🌬️ Éolien", "solaire": "☀️ Solaire"}.get)
days = sorted({(t - pd.Timedelta(hours=1)).date() for t in preds.index})
day = col2.select_slider("Jour à rejouer", options=days, value=days[len(days) // 2],
                         format_func=lambda d: d.strftime("%a %d %b %Y"))

m = metrics[energy]
k = st.columns(4)
k[0].metric("Erreur moyenne sur le test", f"{m['p50']['mae_mw']:,.0f} MW".replace(",", " "),
            f"-{m['skill_vs_best_reference_pct']:.0f} % vs méthode simple", delta_color="off")
k[1].metric("Erreur / taille du parc", f"{m['p50']['nmae_pct']:.1f} %")
k[2].metric("Couverture P10-P90 (objectif 80 %)", f"{m['interval_p10_p90']['coverage_pct']:.0f} %")
k[3].metric("Si on trichait (météo quasi observée)", f"{m['p50_observed_weather']['mae_mw']:,.0f} MW".replace(",", " "))

start = pd.Timestamp(day, tz="UTC") + pd.Timedelta(hours=1)
w = preds.loc[start: start + pd.Timedelta(hours=23)]
c = lambda s: w[f"{energy}__{s}"] / 1000  # noqa: E731
fig = go.Figure()
fig.add_trace(go.Scatter(x=w.index, y=c("p90"), line=dict(width=0), showlegend=False, hoverinfo="skip"))
fig.add_trace(go.Scatter(x=w.index, y=c("p10"), fill="tonexty", fillcolor="rgba(37,125,224,0.15)",
                         line=dict(width=0), name="Intervalle P10-P90"))
fig.add_trace(go.Scatter(x=w.index, y=c("actual"), line=dict(color="#191919", width=2.5), name="Production réelle"))
fig.add_trace(go.Scatter(x=w.index, y=c("p50"), line=dict(color=BLUE, width=2.5), name="Prévision de la veille"))
fig.add_trace(go.Scatter(x=w.index, y=c("persistence"), line=dict(color=GREY, dash="dash"), name="Persistance"))
fig.update_layout(height=430, yaxis_title="GW", hovermode="x unified", plot_bgcolor="white",
                  legend=dict(orientation="h", y=1.1), margin=dict(l=10, r=10, t=30, b=10))
fig.update_yaxes(gridcolor="#eeeeee", rangemode="tozero")
st.plotly_chart(fig, width="stretch")

err_day = (w[f"{energy}__p50"] - w[f"{energy}__actual"]).abs().mean()
err_pers = (w[f"{energy}__persistence"] - w[f"{energy}__actual"]).abs().mean()
fmt = lambda x: f"{x:,.0f}".replace(",", " ")  # noqa: E731
st.write(f"Ce jour-là : erreur moyenne de **{fmt(err_day)} MW** pour le modèle, {fmt(err_pers)} MW pour la persistance.")

st.subheader("Erreur par mois")
e = preds.assign(m=preds.index.strftime("%Y-%m"))
monthly = pd.DataFrame({
    "Modèle (météo de la veille)": (e[f"{energy}__p50"] - e[f"{energy}__actual"]).abs().groupby(e.m).mean(),
    "Persistance": (e[f"{energy}__persistence"] - e[f"{energy}__actual"]).abs().groupby(e.m).mean(),
})
bars = go.Figure([go.Bar(x=monthly.index, y=monthly[col], name=col, marker_color=color)
                  for col, color in zip(monthly.columns, (BLUE, GREY))])
bars.update_layout(barmode="group", height=340, yaxis_title="MW", plot_bgcolor="white",
                   legend=dict(orientation="h", y=1.12), margin=dict(l=10, r=10, t=30, b=10))
bars.update_yaxes(gridcolor="#eeeeee")
st.plotly_chart(bars, width="stretch")
with st.expander("Les jours les plus difficiles"):
    daily = (e[f"{energy}__p50"] - e[f"{energy}__actual"]).abs().groupby((e.index - pd.Timedelta(hours=1)).date).mean()
    st.dataframe(daily.nlargest(10).rename("Erreur moyenne (MW)").round(0), width="stretch")
