"""Préparation : production RTE (éCO2mix) + météo Open-Meteo -> un tableau horaire propre en UTC.

Défauts réels rencontrés dans les exports, et traitement appliqué :
* lignes en double au passage à l'heure d'été (fin mars)         -> dédoublonnage (valeurs identiques vérifiées)
* heure manquante au passage à l'heure d'hiver (fin octobre)     -> interpolation d'UNE heure isolée, signalée
* historique au pas 30 min (lignes :15/:45 vides), temps réel 15 min -> moyenne horaire
* lignes futures du fichier temps réel (prévision seule, production vide) -> supprimées
* décalage d'une heure avec la météo (rayonnement = moyenne de l'heure précédente) -> horodatage en fin d'heure
Chaque règle est vérifiée par un contrôle qualité ; un contrôle « erreur » arrête le pipeline.
"""

from __future__ import annotations

import json
import sys

import pandas as pd

from enr.config import logger, path

log = logger("prepare")
METEO_VARS = ["wind_speed_100m", "wind_direction_100m", "wind_speed_10m", "wind_gusts_10m", "shortwave_radiation",
              "direct_normal_irradiance", "diffuse_radiation", "cloud_cover", "temperature_2m"]


def load_eco2mix() -> tuple[pd.DataFrame, dict]:
    raw = path("raw_dir")
    parts, q = [], {}
    for name in ("eco2mix_def", "eco2mix_tr"):
        df = pd.read_csv(raw / f"{name}.csv.gz", sep=";")
        df["ts"] = pd.to_datetime(df["date_heure"], utc=True)
        df["source"] = name
        q[f"{name}_rows"] = len(df)
        q[f"{name}_empty_rows"] = int(df["eolien"].isna().sum())
        parts.append(df)
    df = pd.concat(parts, ignore_index=True)
    df = df.dropna(subset=["eolien", "solaire"])                      # lignes :15/:45 de l'historique, futur du TR

    # Doublons (changement d'heure) : on vérifie qu'ils portent les mêmes valeurs avant de les fusionner
    dup = df[df.duplicated("ts", keep=False)]
    q["duplicate_timestamps"] = int(dup["ts"].nunique())
    spread = dup.groupby("ts")[["eolien", "solaire"]].agg(lambda s: (s.max() - s.min()) / max(s.mean(), 1.0))
    q["duplicate_conflicts"] = int((spread > 0).any(axis=1).sum())
    q["duplicate_conflicts_over_15pct"] = int((spread > 0.15).any(axis=1).sum())
    # « def » prioritaire sur « tr » ; doublons d'un même fichier : moyenne des valeurs
    df = df.sort_values(["ts", "source"])
    df = df[df["source"] == df.groupby("ts")["source"].transform("first")]
    df = df.groupby("ts", as_index=False)[["eolien", "solaire"]].mean()
    q["negative_values"] = int((df[["eolien", "solaire"]] < 0).sum().sum())

    # Horodatage en FIN d'heure : la moyenne de 10:00-11:00 est notée 11:00, comme le rayonnement
    # Open-Meteo (moyenne de l'heure précédente). Vérifié : corrélation solaire/rayonnement 0,942 -> 0,952.
    hourly = df.set_index("ts")[["eolien", "solaire"]].resample("1h", label="right", closed="left").mean()
    missing = hourly["eolien"].isna()
    isolated = missing & ~missing.shift(1, fill_value=False) & ~missing.shift(-1, fill_value=False)
    q["missing_hours"] = int(missing.sum())
    q["interpolated_hours"] = int(isolated.sum())
    hourly = hourly.interpolate(limit=1, limit_area="inside")
    hourly["prod_interpolated"] = isolated
    q["first_hour"], q["last_hour"] = str(hourly.index.min()), str(hourly.index.max())
    return hourly, q


def load_meteo() -> tuple[pd.DataFrame, dict]:
    m = pd.read_csv(path("raw_dir") / "meteo_veille.csv.gz")
    m["ts"] = pd.to_datetime(m["time"], utc=True)
    q = {"meteo_rows": len(m), "meteo_points": int(m["point"].nunique()),
         "meteo_duplicates": int(m.duplicated(["point", "ts"]).sum()),
         "meteo_missing_values": int(m.drop(columns=["time"]).isna().sum().sum())}
    neg = [c for c in m.columns if c.startswith(("wind_speed", "wind_gusts", "shortwave", "direct", "diffuse"))]
    q["meteo_negative_values"] = int((m[neg] < 0).sum().sum())
    q["meteo_cloud_out_of_range"] = int((~m.filter(like="cloud_cover").stack().between(0, 100)).sum())
    m = m.drop_duplicates(["point", "ts"])
    wide = []
    for kind, suffix in (("fc", "_previous_day1"), ("an", "")):
        cols = {f"{v}{suffix}": v for v in METEO_VARS}
        w = m.pivot(index="ts", columns="point", values=list(cols))
        w.columns = [f"{kind}__{cols[v]}__{p}" for v, p in w.columns]
        wide.append(w)
    return pd.concat(wide, axis=1).sort_index(), q


def checks(q: dict, data: pd.DataFrame) -> list[dict]:
    hours = data.index
    rules = [
        ("Lignes en double (changement d'heure)", "warn", q["duplicate_timestamps"]),
        ("Doublons aux valeurs différentes (remplacés par leur moyenne)", "warn", q["duplicate_conflicts"]),
        ("Doublons dont l'écart dépasse 15 %", "error", q["duplicate_conflicts_over_15pct"]),
        ("Heures manquantes avant traitement", "warn", q["missing_hours"]),
        ("Heures encore manquantes après interpolation", "error", int(data[["eolien", "solaire"]].isna().any(axis=1).sum())),
        ("Valeurs de production négatives", "error", q["negative_values"]),
        ("Index horaire non unique", "error", int(hours.duplicated().sum())),
        ("Trous dans la série horaire", "error", int((hours.to_series().diff().dropna() != pd.Timedelta("1h")).sum())),
        ("Météo : doublons point × heure", "error", q["meteo_duplicates"]),
        ("Météo : valeurs manquantes", "warn", q["meteo_missing_values"]),
        ("Météo : vitesses ou rayonnements négatifs", "error", q["meteo_negative_values"]),
        ("Météo : couverture nuageuse hors [0, 100]", "error", q["meteo_cloud_out_of_range"]),
        ("Solaire > 0 en pleine nuit (rayonnement prévu nul partout)", "warn", int(
            ((data["solaire"] > 200) & (data.filter(like="an__shortwave_radiation").max(axis=1) == 0)).sum())),
    ]
    return [{"check": c, "severity": s, "rows": int(n), "passed": n == 0} for c, s, n in rules]


def main() -> None:
    prod, q1 = load_eco2mix()
    meteo, q2 = load_meteo()
    data = prod.join(meteo, how="inner")
    data = data.loc[data.filter(like="fc__").notna().all(axis=1)]
    q = q1 | q2 | {"dataset_hours": len(data), "dataset_start": str(data.index.min()), "dataset_end": str(data.index.max())}
    results = checks(q, data)

    reports = path("reports_dir")
    (reports / "data_quality.json").write_text(json.dumps({"summary": q, "checks": results}, indent=2))
    lines = ["# Contrôles qualité des données", "", "| Contrôle | Gravité | Lignes | Statut |", "|---|---|---:|---|"]
    for r in results:
        status = "✅" if r["passed"] else ("❌ BLOQUANT" if r["severity"] == "error" else "⚠️ traité")
        lines.append(f"| {r['check']} | {r['severity']} | {r['rows']:,} | {status} |".replace(",", " "))
    (reports / "data_quality.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for r in results:
        log.info("%-58s %7s  %s", r["check"], r["rows"], "OK" if r["passed"] else r["severity"].upper())
    if any(r["severity"] == "error" and not r["passed"] for r in results):
        log.error("Contrôle bloquant en échec : arrêt.")
        sys.exit(1)
    data.to_parquet(path("processed"))
    # série de production complète (depuis janvier 2024) : sert aux variables de retard et à la taille du parc
    prod[["eolien", "solaire"]].to_parquet(path("processed").parent / "production.parquet")
    log.info("Jeu horaire prêt : %s heures, du %s au %s, %d colonnes météo",
             f"{len(data):,}", data.index.min(), data.index.max(), meteo.shape[1])


if __name__ == "__main__":
    main()
