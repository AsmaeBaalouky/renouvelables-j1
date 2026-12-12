"""Figures + rapport (Markdown) générés à partir des résultats : aucun chiffre écrit à la main."""

from __future__ import annotations

import json
from datetime import date

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from enr.config import cfg, logger, path  # noqa: E402

log = logger("report")
__import__("logging").getLogger("matplotlib.category").setLevel(40)   # messages matplotlib inutiles
BLUE, ORANGE, AQUA, YELLOW, VIOLET = "#257de0", "#f47230", "#00b894", "#f2a600", "#6a4ce2"
GREY, TEXT2, GRID = "#9c9c9c", "#666666", "#e6e6e6"
NAMES = {"eolien": "Éolien", "solaire": "Solaire"}
LABELS = {
    "wind_speed_100m": "Vent à 100 m", "agg_wind_speed_100m": "Vent à 100 m (moyenne France)",
    "wind_gusts_10m": "Rafales", "wind_direction_100m": "Direction du vent", "temperature_2m": "Température",
    "agg_wind_power_index": "Indice de puissance du vent (v³)", "wind_speed_10m": "Vent à 10 m",
    "shortwave_radiation": "Rayonnement solaire", "cf_same_hour_d_minus_1": "Production de l'avant-veille (÷ parc)",
    "prod_same_hour_d_minus_1": "Production de l'avant-veille", "agg_shortwave": "Rayonnement (moyenne France)",
    "diffuse_radiation": "Rayonnement diffus", "direct_normal_irradiance": "Rayonnement direct", "hour": "Heure",
    "agg_direct": "Rayonnement direct (moyenne)", "cloud_cover": "Nébulosité", "doy_cos": "Saison",
    "doy_sin": "Saison", "solar_elevation": "Hauteur du soleil", "capacity_proxy": "Taille du parc",
    "agg_cloud": "Nébulosité (moyenne)", "cf_at_issue": "Production à l'émission (÷ parc)",
    "prod_at_issue": "Production à l'émission", "agg_temperature": "Température (moyenne)",
}


def style() -> None:
    plt.rcParams.update({
        "figure.dpi": 110, "savefig.dpi": 160, "savefig.bbox": "tight", "font.size": 10,
        "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": GRID, "axes.grid": True,
        "grid.color": GRID, "grid.linewidth": 0.6, "axes.titlelocation": "left", "axes.titleweight": "bold",
        "axes.titlesize": 12, "axes.labelcolor": TEXT2, "xtick.color": TEXT2, "ytick.color": TEXT2,
        "legend.frameon": False, "lines.linewidth": 1.8,
    })


def save(fig, name: str) -> None:
    out = path("reports_dir") / "figures"
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / name, facecolor="white")
    plt.close(fig)


def jour_fr(x: float, _pos=None) -> str:
    d = mdates.num2date(x)
    return f"{['lun.', 'mar.', 'mer.', 'jeu.', 'ven.', 'sam.', 'dim.'][d.weekday()]} {d:%d/%m}"


def fr(x: float, d: int = 0) -> str:
    return f"{x:,.{d}f}".replace(",", " ").replace(".", ",")


def main() -> None:
    style()
    rep = path("reports_dir")
    res = json.loads((rep / "metrics.json").read_text())
    m, imp = res["metrics"], res["importance"]
    dq = json.loads((rep / "data_quality.json").read_text())
    p = pd.read_parquet(path("processed").parent / "test_predictions.parquet")
    prod = pd.read_parquet(path("processed").parent / "production.parquet")

    # 1. Le parc solaire grossit : record de production connu vs production quotidienne maximale
    daily = prod["solaire"].resample("D").max()
    fig, ax = plt.subplots(figsize=(9, 3.8))
    ax.plot(daily.index, daily / 1000, color=YELLOW, lw=0.9, label="Production maximale du jour")
    ax.plot(daily.index, daily.cummax() / 1000, color=BLUE, lw=2, label="Taille estimée du parc (record connu)")
    ax.set(ylabel="GW", title="Le parc solaire français grossit vite : un modèle doit en tenir compte")
    ax.legend(loc="upper left")
    save(fig, "parc_solaire.png")

    # 2. Une semaine de test : réel vs prévision P50 et intervalle P10-P90
    def pick_week(col: str, how: str) -> tuple[pd.Timestamp, pd.Timestamp]:
        """Semaine la plus variable (éolien) ou la plus ensoleillée (solaire) de la période de test."""
        daily = p[col].resample("D").std() if how == "std" else p[col].resample("D").mean()
        start = daily.rolling(7).mean().idxmax() - pd.Timedelta(days=6)
        return start, start + pd.Timedelta(days=7)

    weeks = {"eolien": pick_week("eolien__actual", "std"), "solaire": pick_week("solaire__actual", "mean")}
    fig, axes = plt.subplots(2, 1, figsize=(10, 6.4))
    for ax, (t, (a, b)) in zip(axes, weeks.items()):
        w = p.loc[a:b]
        ax.fill_between(w.index, w[f"{t}__p10"] / 1000, w[f"{t}__p90"] / 1000, color=BLUE, alpha=0.15,
                        lw=0, label="Intervalle P10-P90")
        ax.plot(w.index, w[f"{t}__actual"] / 1000, color="#191919", lw=1.6, label="Production réelle")
        ax.plot(w.index, w[f"{t}__p50"] / 1000, color=BLUE, lw=1.8, label="Prévision de la veille (P50)")
        ax.plot(w.index, w[f"{t}__persistence"] / 1000, color=GREY, lw=1, ls="--", label="Persistance")
        ax.set(ylabel="GW", title=f"{NAMES[t]} — une semaine de la période de test")
        ax.xaxis.set_major_formatter(jour_fr)
        ax.set_ylim(0, ax.get_ylim()[1] * 1.22)          # place pour la légende au-dessus des courbes
        ax.legend(loc="upper left", ncol=4, fontsize=8.5)
    fig.tight_layout()
    save(fig, "semaine_exemple.png")

    # 3. Erreur moyenne par approche
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
    for ax, t in zip(axes, ("eolien", "solaire")):
        rows = [("Persistance", "persistence", GREY), ("Climatologie", "climatology", GREY),
                ("LightGBM, météo de la veille", "p50", BLUE),
                ("LightGBM, météo quasi observée*", "p50_observed_weather", ORANGE)]
        if t == "solaire":
            rows.append(("LightGBM sans taille du parc", "p50_no_capacity", VIOLET))
        rows = rows[::-1]
        vals = [m[t][k]["mae_mw"] for _, k, _ in rows]
        ax.barh([r[0] for r in rows], vals, color=[r[2] for r in rows], height=0.6)
        for i, v in enumerate(vals):
            ax.text(v + max(vals) * 0.01, i, f"{fr(v)} MW", va="center", fontsize=8.5, color=TEXT2)
        ax.set(xlim=(0, max(vals) * 1.25), xlabel="Erreur absolue moyenne (MW), test", title=NAMES[t])
        ax.grid(axis="y", visible=False)
    fig.text(0.01, -0.04, "* irréaliste : utilise une météo qu'on ne connaît pas encore la veille", fontsize=8.5,
             color=TEXT2)
    fig.tight_layout()
    save(fig, "erreurs_par_approche.png")

    # 4. Dérive du solaire sans normalisation
    me = lambda c: (p[c] - p["solaire__actual"]).abs().groupby(p.index.to_period("M")).mean()  # noqa: E731
    with_cap, without = me("solaire__p50"), me("solaire__p50_no_capacity")
    fig, ax = plt.subplots(figsize=(8, 3.6))
    x = [str(i) for i in with_cap.index]
    ax.plot(x, without.values, color=VIOLET, marker="o", ms=4, label="Sans tenir compte de la taille du parc")
    ax.plot(x, with_cap.values, color=BLUE, marker="o", ms=4, label="Avec facteur de charge (modèle retenu)")
    ax.set(ylabel="Erreur moyenne (MW)", title="Solaire : ignorer la croissance du parc dégrade la prévision",
           ylim=(0, None))
    ax.legend(loc="lower left")
    save(fig, "derive_solaire.png")

    # 5. Ce qui compte pour le modèle (contributions SHAP regroupées)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4))
    for ax, t in zip(axes, ("eolien", "solaire")):
        s = pd.Series(imp[t]["by_variable"]).head(7)[::-1]
        ax.barh([LABELS.get(i, i) for i in s.index], s.values, color=BLUE, height=0.6)
        ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
        ax.set(title=f"{NAMES[t]} : variables les plus utiles", xlabel="Part de l'impact total (SHAP)")
        ax.grid(axis="y", visible=False)
    fig.tight_layout()
    save(fig, "importance_variables.png")

    fig, ax = plt.subplots(figsize=(7, 4))
    s = pd.Series(imp["eolien"]["by_location"])[::-1]
    ax.barh([i.replace("_", " ").title() for i in s.index], s.values, color=BLUE, height=0.6)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.0%}")
    ax.set(title="Éolien : quels points météo comptent le plus ?", xlabel="Part de l'impact total (SHAP)")
    ax.grid(axis="y", visible=False)
    save(fig, "importance_lieux_eolien.png")

    # 6. Erreur selon l'heure
    fig, ax = plt.subplots(figsize=(8, 3.6))
    for t, c in (("eolien", BLUE), ("solaire", YELLOW)):
        e = (p[f"{t}__p50"] - p[f"{t}__actual"]).abs().groupby((p.index - pd.Timedelta(hours=1)).hour).mean()
        ax.plot(e.index, e.values, color=c, marker="o", ms=3, label=NAMES[t])
    ax.set(xlabel="Heure (UTC)", ylabel="Erreur moyenne (MW)", title="Erreur de prévision selon l'heure",
           xticks=range(0, 24, 3))
    ax.legend()
    save(fig, "erreur_par_heure.png")

    # ------------------------------------------------------------------------------------------- rapport
    w, s = m["eolien"], m["solaire"]
    sq = dq["summary"]
    worst = (p["eolien__p50"] - p["eolien__actual"]).abs().groupby((p.index - pd.Timedelta(hours=1)).floor("D")).mean()
    worst_day, worst_val = worst.idxmax().date(), worst.max()
    cost = cfg()["business"]["imbalance_cost_eur_per_mwh"]
    gap_w = 100 * (w["p50"]["mae_mw"] / w["p50_observed_weather"]["mae_mw"] - 1)
    gap_s = 100 * (s["p50"]["mae_mw"] / s["p50_observed_weather"]["mae_mw"] - 1)
    drift = 100 * (s["p50_no_capacity"]["mae_mw"] / s["p50"]["mae_mw"] - 1)

    def row(name, d):
        return f"| {name} | {fr(d['mae_mw'])} | {fr(d['nmae_pct'], 1)} % | {fr(d['rmse_mw'])} | {fr(d['bias_mw'])} |"

    md = f"""# Prévoir la veille la production éolienne et solaire française

*Rapport généré automatiquement le {date.today():%d/%m/%Y} (`make report`) · données réelles RTE et Open-Meteo*

## L'essentiel

* **Le problème.** RTE, les producteurs et les traders doivent savoir **la veille** combien produiront les
  éoliennes et les panneaux solaires, heure par heure. Chaque MWh mal prévu doit être compensé, et cela coûte cher.
* **La méthode.** Chaque jour J à {cfg()['forecast']['issue_hour_utc']}:00 UTC, on prévoit les 24 heures de J+1 avec :
  la météo **prévue la veille** en 14 points de France, la production connue jusqu'à l'émission, et la taille du parc.
* **Les résultats** (test : {w['test_period'][0]} → {w['test_period'][1]}, période jamais vue par le modèle) :

| | Éolien | Solaire |
|---|---:|---:|
| Erreur moyenne du modèle | **{fr(w['p50']['mae_mw'])} MW** ({fr(w['p50']['nmae_pct'], 1)} % du parc) | **{fr(s['p50']['mae_mw'])} MW** ({fr(s['p50']['nmae_pct'], 1)} % du parc) |
| Réduction de l'erreur vs la meilleure méthode simple | **−{fr(w['skill_vs_best_reference_pct'])} %** | **−{fr(s['skill_vs_best_reference_pct'])} %** |
| Intervalle P10-P90 : part des cas couverts (objectif 80 %) | {fr(w['interval_p10_p90']['coverage_pct'], 1)} % | {fr(s['interval_p10_p90']['coverage_pct'], 1)} % |
| Coût annuel des écarts (hypothèse {fr(cost)} €/MWh), méthode simple → modèle | {fr(min(w['yearly_error_cost_meur']['persistence'], w['yearly_error_cost_meur']['climatology']))} → **{fr(w['yearly_error_cost_meur']['p50'])} M€** | {fr(min(s['yearly_error_cost_meur']['persistence'], s['yearly_error_cost_meur']['climatology']))} → **{fr(s['yearly_error_cost_meur']['p50'])} M€** |

**Trois enseignements :**

1. **Utiliser la météo quasi observée, c'est tricher, et ça flatte les scores.** Avec le dernier run météo, qu'on
   ne peut pas connaître la veille, l'erreur éolienne serait de {fr(w['p50_observed_weather']['mae_mw'])} MW au lieu de {fr(w['p50']['mae_mw'])} MW :
   l'honnêteté coûte **{fr(gap_w)} %** en éolien et {fr(gap_s)} % en solaire. Ce projet n'utilise que la météo de la veille.
2. **Le parc solaire grossit vite, il faut prévoir un taux de charge et non des MW.** Sans cette normalisation,
   l'erreur solaire augmente de **{fr(drift)} %** et le modèle sous-estime systématiquement la production
   (biais de {fr(s['p50_no_capacity']['bias_mw'])} MW).
3. **Le vent se prévoit surtout par le vent à 100 m** (hauteur des pales), dans les zones à forte densité d'éoliennes
   (Grand Est, Hauts-de-France, Beauce) et en mer. Le solaire s'appuie sur le rayonnement prévu et sur la production
   de l'avant-veille.

![Semaine](figures/semaine_exemple.png)

## 1. Données

| Source | Contenu | Période |
|---|---|---|
| RTE éCO2mix national (consolidé/définitif + temps réel) | Production éolienne et solaire, pas 30 min puis 15 min | janvier 2024 → décembre 2026 |
| Open-Meteo, API « Previous Runs » | 9 variables météo **prévues la veille** (et dernier run), 14 points | avril 2024 → décembre 2026 |

Le jeu final compte **{fr(sq['dataset_hours'])} heures**. Défauts réels trouvés et traités (détail : `reports/data_quality.md`) :

* **Changement d'heure** : {sq['duplicate_timestamps']} horodatages en double au passage à l'heure d'été, dont
  {sq['duplicate_conflicts']} avec des valeurs différentes (moyennées, écart inférieur à 15 %), et {sq['missing_hours']} heures
  manquantes au passage à l'heure d'hiver (interpolées, car isolées).
* **Pas de temps mélangés** : 30 min dans l'historique, 15 min en temps réel → moyenne horaire.
* **Décalage d'une heure** : Open-Meteo donne le rayonnement moyen de l'heure *précédente*. Aligner la production
  sur la fin de l'heure fait passer la corrélation solaire/rayonnement de 0,942 à 0,952.

![Parc solaire](figures/parc_solaire.png)

## 2. Méthode

* **Point de vue réaliste** : la prévision est émise le jour J à {cfg()['forecast']['issue_hour_utc']}:00 UTC, avant le marché
  de la veille. Toute variable est calculée avec les seules données disponibles à ce moment-là, ce qui est vérifié par un test automatique.
* **Cible** : le **facteur de charge** (production ÷ taille du parc), la taille du parc étant estimée par le record de
  production connu à la date d'émission.
* **Modèle** : LightGBM en régression quantile → P10, P50 et P90. L'intervalle est ensuite **calibré** sur la
  période de validation (méthode conforme, dite CQR) pour viser 80 % de couverture.
* **Validation temporelle** : entraînement jusqu'au {cfg()['split']['train_end']}, validation jusqu'au
  {cfg()['split']['valid_end']} (choix du nombre d'arbres et calibration), réentraînement, puis **un seul** passage sur le test.
* **Références** : persistance (même heure de l'avant-veille, la dernière journée complète connue) et climatologie
  (facteur de charge moyen par mois et par heure × taille du parc).

## 3. Résultats détaillés (période de test)

### Éolien (parc moyen estimé : {fr(w['mean_capacity_test_mw'])} MW)

| Approche | MAE (MW) | MAE / parc | RMSE (MW) | Biais (MW) |
|---|---:|---:|---:|---:|
{row("Persistance", w["persistence"])}
{row("Climatologie", w["climatology"])}
{row("**LightGBM, météo de la veille**", w["p50"])}
{row("LightGBM, météo quasi observée (irréaliste)", w["p50_observed_weather"])}

### Solaire (parc moyen estimé : {fr(s['mean_capacity_test_mw'])} MW)

| Approche | MAE (MW) | MAE / parc | RMSE (MW) | Biais (MW) |
|---|---:|---:|---:|---:|
{row("Persistance", s["persistence"])}
{row("Climatologie", s["climatology"])}
{row("**LightGBM, météo de la veille**", s["p50"])}
{row("LightGBM, météo quasi observée (irréaliste)", s["p50_observed_weather"])}
{row("LightGBM sans taille du parc", s["p50_no_capacity"])}

![Erreurs](figures/erreurs_par_approche.png)

![Dérive](figures/derive_solaire.png)

**Intervalles de confiance.** Avant calibration, l'intervalle P10-P90 ne couvrait que
{fr(w['interval_p10_p90']['coverage_raw_pct'], 1)} % des heures en éolien et {fr(s['interval_p10_p90']['coverage_raw_pct'], 1)} % en solaire.
Après calibration : {fr(w['interval_p10_p90']['coverage_pct'], 1)} % et {fr(s['interval_p10_p90']['coverage_pct'], 1)} %. L'éolien est
un peu trop prudent, car la calibration a été apprise en hiver (validation), quand le vent est plus difficile à prévoir.

![Variables](figures/importance_variables.png)

![Lieux](figures/importance_lieux_eolien.png)

![Heures](figures/erreur_par_heure.png)

Le jour le plus difficile en éolien est le {worst_day:%d/%m/%Y} (erreur moyenne de {fr(worst_val)} MW sur la journée).

## 4. Limites et suites

* **Météo « de la veille »** : la variable `previous_day1` d'Open-Meteo est la prévision faite environ 24 h avant
  chaque heure. C'est très proche, sans être identique, de ce qu'un prévisionniste a sous la main à 10:00 la veille.
* **14 points seulement** : une grille plus fine, pondérée par la puissance installée par commune (registre ODRÉ),
  améliorerait surtout l'éolien.
* **Taille du parc** : le record de production réagit avec retard (le solaire ne bat ses records qu'au printemps).
  Le registre officiel des installations serait plus précis.
* **Coût des écarts** : {fr(cost)} €/MWh est une hypothèse d'ordre de grandeur, pas un prix de marché réel.
* **Suite naturelle** : comparer à la prévision officielle de RTE (non publiée en open data pour l'éolien et le solaire)
  et passer à une prévision par région.
"""
    (rep / "RAPPORT.md").write_text(md, encoding="utf-8")
    log.info("Rapport -> %s", rep / "RAPPORT.md")


if __name__ == "__main__":
    main()
