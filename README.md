# ⚡ Prévoir la veille l'éolien et le solaire français

**Prévision J+1, heure par heure, de la production éolienne et solaire de la France, sur données réelles (RTE + Open-Meteo), avec la météo *telle qu'elle était prévue la veille*.**

![Python](https://img.shields.io/badge/Python-3.11+-3776AB) ![LightGBM](https://img.shields.io/badge/LightGBM-régression_quantile-2c7a7b) ![Données réelles](https://img.shields.io/badge/données-RTE_%2B_Open--Meteo-blueviolet) ![Tests](https://img.shields.io/badge/tests-10_passing-brightgreen)

Chaque jour, RTE, les producteurs et les traders doivent annoncer **la veille** combien produiront les éoliennes et les panneaux solaires. Chaque MWh mal prévu doit être compensé sur le réseau, et ça coûte cher. Ce projet reproduit ce travail de prévisionniste : le jour J à 10:00 UTC, il prévoit les 24 heures de J+1, avec un intervalle de confiance.

## Résultats

Période de test **avril → décembre 2026**, jamais vue par le modèle :

| | 🌬️ Éolien | ☀️ Solaire |
|---|---:|---:|
| Erreur moyenne (MAE) | **770 MW** (3,8 % du parc) | **583 MW** (2,4 % du parc) |
| Réduction de l'erreur vs la meilleure méthode simple | **−72 %** | **−45 %** |
| Intervalle P10-P90 calibré : part des heures couvertes (objectif 80 %) | 86,9 % | 80,8 % |
| Coût annuel des écarts, méthode simple → modèle *(hypothèse 10 €/MWh)* | 244 → **68 M€** | 92 → **51 M€** |

![Semaine](reports/figures/semaine_exemple.png)

### Ce qui distingue ce projet

1. **Pas de triche sur la météo.** Beaucoup de projets utilisent la météo *observée*, inconnue au moment de prévoir. Ici, seule la prévision de la veille est utilisée (API *Previous Runs* d'Open-Meteo). L'expérience est mesurée : tricher ferait passer l'erreur éolienne de 770 à 683 MW, un score flatté de 11 %. C'est l'écart entre un score de démonstration et un score réel.
2. **Le parc solaire grossit vite** (record de production : 16 GW en 2024, 25 GW en 2026). Le modèle prévoit un *facteur de charge* (production ÷ taille du parc), et non des MW. Sans ça, l'erreur solaire augmente de **43 %** et le modèle sous-estime systématiquement.
3. **Des intervalles de confiance honnêtes.** Une régression quantile (P10 / P50 / P90), recalibrée par la méthode conforme (CQR) : l'intervalle brut ne couvrait que 67 % des cas en éolien.
4. **De vrais défauts de données, trouvés et traités** : doublons et trous aux changements d'heure, pas de temps mélangés (30 min / 15 min), décalage d'une heure entre production et rayonnement.

![Erreurs](reports/figures/erreurs_par_approche.png)

Rapport complet, généré automatiquement : **[reports/RAPPORT.md](reports/RAPPORT.md)**

## Méthode

```mermaid
flowchart LR
    A[RTE éCO2mix<br/>production 30/15 min] --> C[Préparation<br/>UTC, horaire,<br/>12 contrôles qualité]
    B[Open-Meteo<br/>météo prévue la veille<br/>14 points] --> C
    C --> D[Variables connues<br/>à J 10:00 UTC]
    D --> E[LightGBM<br/>P10 · P50 · P90<br/>facteur de charge]
    E --> F[Calibration<br/>conforme]
    F --> G[Rapport + tableau de bord]
```

* **Variables** : météo prévue la veille en 14 points (zones éoliennes, parcs en mer, zones solaires), agrégats nationaux, hauteur du soleil, saison, production de l'avant-veille et à l'émission, taille du parc estimée par le record de production connu.
* **Validation temporelle** : entraînement avril 2024 → septembre 2025, validation octobre 2025 → mars 2026 (nombre d'arbres et calibration), réentraînement, puis **un seul** passage sur le test.
* **Références** : persistance (même heure de l'avant-veille) et climatologie (moyenne par mois × heure).
* **Anti-fuite vérifiée par un test** : effacer toute la production postérieure à l'heure d'émission ne change aucune variable du jour prévu.

## Lancer le projet

Guide pas à pas (Windows compris) : **[docs/GUIDE.md](docs/GUIDE.md)**

```bash
pip install -r requirements-dev.txt
make data        # télécharge les 3 fichiers bruts (5-15 min) — ou copie-les dans data/raw/
make all         # préparation + modèles + rapport (~6 min)
make test        # 10 tests, sur données synthétiques (ne nécessite pas les vraies données)
make dashboard   # http://localhost:8501 : rejouer n'importe quel jour du test
```

![Dashboard](docs/dashboard.png)

## Structure

```
├── configs/config.yaml       # heure d'émission, dates de découpage, hypothèse de coût
├── scripts/recuperer_donnees.py   # téléchargement RTE + Open-Meteo (bibliothèque standard uniquement)
├── src/enr/
│   ├── prepare.py            # nettoyage, alignement horaire, contrôles qualité
│   ├── features.py           # variables « à la date d'émission »
│   ├── model.py              # références, LightGBM quantile, calibration, expériences
│   └── report.py             # figures + RAPPORT.md
├── dashboard/app.py          # Streamlit
├── tests/                    # données synthétiques au format réel, test anti-fuite
└── reports/                  # rapport, métriques, contrôles qualité, figures
```

## Limites

* La variable `previous_day1` d'Open-Meteo est la prévision faite environ 24 h avant chaque heure, une bonne approximation de ce qu'un prévisionniste a sous la main la veille à 10:00.
* 14 points météo seulement : pondérer une grille plus fine par la puissance installée améliorerait l'éolien.
* La prévision officielle de RTE pour l'éolien et le solaire n'est pas en open data : pas de comparaison directe.
* Le coût de 10 €/MWh est une hypothèse d'ordre de grandeur.

**Sources** : RTE éCO2mix via ODRÉ (Licence Ouverte Etalab) · Open-Meteo, API *Previous Runs* (CC BY 4.0).
