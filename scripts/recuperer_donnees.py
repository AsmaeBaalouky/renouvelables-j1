"""Télécharge les données du projet : production éolienne et solaire française + prévisions météo de la veille.

Usage :   python recuperer_donnees.py

Aucune installation nécessaire : uniquement la bibliothèque standard de Python (3.9+). Durée : 5 à 15 minutes.
Produit trois fichiers à envoyer :
  - eco2mix_def.csv.gz   : production réelle (RTE éCO2mix, données consolidées et définitives), depuis 2024
  - eco2mix_tr.csv.gz    : production réelle (RTE éCO2mix, temps réel) pour les mois les plus récents
  - meteo_veille.csv.gz  : météo prévue LA VEILLE (Open-Meteo, API « Previous Runs ») et météo du run le plus récent,
                           en 14 points de France (zones éoliennes et solaires)
"""

from __future__ import annotations

import csv
import gzip
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

START = date(2024, 1, 1)
ODRE = "https://odre.opendatasoft.com/api/explore/v2.1/catalog/datasets/{ds}"
DATASETS = {"eco2mix-national-cons-def": "eco2mix_def.csv.gz", "eco2mix-national-tr": "eco2mix_tr.csv.gz"}
ECO2MIX_WANTED = ["date_heure", "eolien", "eolien_terrestre", "eolien_offshore", "solaire",
                  "consommation", "prevision_j1", "nature"]
METEO_API = "https://previous-runs-api.open-meteo.com/v1/forecast"
METEO_VARS = ["wind_speed_100m", "wind_direction_100m", "wind_speed_10m", "wind_gusts_10m",
              "shortwave_radiation", "direct_normal_irradiance", "diffuse_radiation",
              "cloud_cover", "temperature_2m"]
MODELS_TO_TRY = [None, "ecmwf_ifs025", "meteofrance_seamless", "gfs_seamless"]  # None = choix automatique
POINTS = [  # (nom, latitude, longitude) : principales zones de production
    ("amiens", 49.89, 2.30), ("saint_quentin", 49.85, 3.29), ("chalons", 48.96, 4.36),
    ("beauce", 48.45, 1.49), ("poitiers", 46.58, 0.34), ("saint_brieuc", 48.51, -2.76),
    ("narbonne", 43.18, 3.00), ("offshore_saint_nazaire", 47.15, -2.60),
    ("offshore_fecamp", 49.86, 0.27), ("landes", 44.20, -0.75), ("toulouse", 43.60, 1.44),
    ("montpellier", 43.61, 3.88), ("aix", 43.53, 5.45), ("valence", 44.93, 4.89),
]
HEADERS = {"User-Agent": "projet-etudiant-prevision-enr/1.0"}


def http_get(url: str, retries: int = 6) -> bytes:
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=600) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                raise
            wait = 30 * (attempt + 1) if e.code == 429 else 5 * (attempt + 1)
            print(f"   HTTP {e.code}, nouvelle tentative dans {wait} s ...")
            time.sleep(wait)
        except urllib.error.URLError as e:
            print(f"   Réseau : {e.reason}, nouvelle tentative ...")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"Échec après {retries} tentatives : {url}")


# ------------------------------------------------------------------------------------------------ éCO2mix
def download_eco2mix() -> None:
    for ds, out in DATASETS.items():
        if Path(out).exists():
            print(f"{out} déjà présent, ignoré")
            continue
        meta = json.loads(http_get(ODRE.format(ds=ds)))
        fields = {f["name"] for f in meta.get("fields", [])}
        select = [f for f in ECO2MIX_WANTED if f in fields]
        if "date_heure" not in select or not ({"eolien", "solaire"} & set(select)):
            raise SystemExit(f"Le schéma de {ds} a changé : colonnes trouvées = {sorted(fields)}")
        base = {"select": ",".join(select), "timezone": "UTC", "delimiter": ";"}
        url = ODRE.format(ds=ds) + "/exports/csv?"
        print(f"{ds} : export de {', '.join(select)} (le serveur peut être lent, patience) ...")
        try:
            raw = http_get(url + urllib.parse.urlencode(dict(base, where=f"date_heure >= date'{START}'")))
        except urllib.error.HTTPError:
            print("   Filtre de date refusé : téléchargement complet (plus long) ...")
            raw = http_get(url + urllib.parse.urlencode(base))
        with gzip.open(out, "wb") as fh:
            fh.write(raw)
        n_lines = raw.count(b"\n") - 1
        print(f"-> {out} ({n_lines:,} lignes)\n".replace(",", " "))


# ------------------------------------------------------------------------------------------------ météo
def meteo_url(lat: float, lon: float, start: date, end: date, model: str | None, variables: list[str]) -> str:
    hourly = variables + [f"{v}_previous_day1" for v in variables]
    params = {"latitude": lat, "longitude": lon, "hourly": ",".join(hourly), "timezone": "UTC",
              "start_date": start.isoformat(), "end_date": end.isoformat()}
    if model:
        params["models"] = model
    return METEO_API + "?" + urllib.parse.urlencode(params)


def fill_rates(lat: float, lon: float, day: date, model: str | None) -> dict[str, float] | None:
    """Part des valeurs « prévues la veille » non vides, par variable, sur 3 jours."""
    try:
        data = json.loads(http_get(meteo_url(lat, lon, day, day + timedelta(days=2), model, METEO_VARS)))
    except urllib.error.HTTPError as e:
        print(f"      HTTP {e.code} ({e.read()[:150].decode(errors='ignore')})")
        return None
    hourly = data.get("hourly", {})
    rates = {}
    for v in METEO_VARS:
        vals = hourly.get(f"{v}_previous_day1") or []
        rates[v] = sum(x is not None for x in vals) / len(vals) if vals else 0.0
    return rates


def probe() -> tuple[str | None, date, list[str]]:
    """Cherche le modèle et la date de début où les prévisions de la veille sont réellement archivées."""
    today = date.today()
    days = [date(y, m, 15) for y in (2024, 2025, 2026) for m in (1, 4, 7, 10) if date(y, m, 15) < today - timedelta(days=10)]
    days.append(today - timedelta(days=7))
    _, lat, lon = POINTS[0]
    best = None
    for model in MODELS_TO_TRY:
        print(f"   modèle {model or 'auto'} :")
        ok_days, vars_ok = [], None
        for d in days:
            r = fill_rates(lat, lon, d, model)
            if r is None:
                break
            good = [v for v, x in r.items() if x >= 0.9]
            print(f"      {d} : {len(good)}/{len(METEO_VARS)} variables disponibles")
            if len(good) >= 3 and {"wind_speed_10m", "wind_speed_100m"} & set(good) and \
                    {"shortwave_radiation", "cloud_cover"} & set(good):
                ok_days.append(d)
                vars_ok = good if vars_ok is None else [v for v in vars_ok if v in good]
            time.sleep(0.5)
        if ok_days and (best is None or ok_days[0] < best[1]):
            best = (model, ok_days[0], vars_ok)
        if best and best[1] <= days[0]:
            break  # impossible de faire mieux que le tout début
    if best is None:
        raise SystemExit("Aucune prévision de la veille trouvée. Vérifie la connexion à l'API Open-Meteo, puis relance le script.")
    model, start, variables = best
    start = date(start.year, start.month, 1)
    print(f"   -> modèle retenu : {model or 'auto'}, à partir du {start}, variables : {', '.join(variables)}")
    return model, start, variables


def download_meteo() -> None:
    print("Météo : recherche des prévisions de la veille disponibles ...")
    model, start, variables = probe()
    end_all = date.today() - timedelta(days=2)
    chunks, s = [], start
    while s <= end_all:
        e = min(s + timedelta(days=91), end_all)
        chunks.append((s, e))
        s = e + timedelta(days=1)
    cols = ["point", "latitude", "longitude", "time"] + variables + [f"{v}_previous_day1" for v in variables]
    n = 0
    with gzip.open("meteo_veille.csv.gz", "wt", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for i, (name, lat, lon) in enumerate(POINTS, 1):
            for s, e in chunks:
                h = json.loads(http_get(meteo_url(lat, lon, s, e, model, variables)))["hourly"]
                for k, t in enumerate(h["time"]):
                    w.writerow([name, lat, lon, t] + [h.get(c, [None] * len(h["time"]))[k] for c in cols[4:]])
                    n += 1
                time.sleep(1)  # reste sous les limites de l'usage gratuit
            print(f"   point {i}/{len(POINTS)} ({name}) : ok")
    print(f"-> meteo_veille.csv.gz ({n:,} lignes)".replace(",", " ") + f" - modèle météo : {model or 'auto'}\n")


def main() -> None:
    download_eco2mix()
    download_meteo()
    print("Terminé. Les trois fichiers .csv.gz sont prêts dans le dossier courant.")


if __name__ == "__main__":
    main()
