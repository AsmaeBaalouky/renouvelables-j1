# Prévoir la veille la production éolienne et solaire française

*Rapport généré automatiquement le 12/12/2026 (`make report`) · données réelles RTE et Open-Meteo*

## L'essentiel

* **Le problème.** RTE, les producteurs et les traders doivent savoir **la veille** combien produiront les
  éoliennes et les panneaux solaires, heure par heure. Chaque MWh mal prévu doit être compensé, et cela coûte cher.
* **La méthode.** Chaque jour J à 10:00 UTC, on prévoit les 24 heures de J+1 avec :
  la météo **prévue la veille** en 14 points de France, la production connue jusqu'à l'émission, et la taille du parc.
* **Les résultats** (test : 2026-04-01 → 2026-12-03, période jamais vue par le modèle) :

| | Éolien | Solaire |
|---|---:|---:|
| Erreur moyenne du modèle | **770 MW** (3,8 % du parc) | **583 MW** (2,4 % du parc) |
| Réduction de l'erreur vs la meilleure méthode simple | **−72 %** | **−45 %** |
| Intervalle P10-P90 : part des cas couverts (objectif 80 %) | 86,9 % | 80,8 % |
| Coût annuel des écarts (hypothèse 10 €/MWh), méthode simple → modèle | 244 → **68 M€** | 92 → **51 M€** |

**Trois enseignements :**

1. **Utiliser la météo quasi observée, c'est tricher, et ça flatte les scores.** Avec le dernier run météo, qu'on
   ne peut pas connaître la veille, l'erreur éolienne serait de 683 MW au lieu de 770 MW :
   l'honnêteté coûte **13 %** en éolien et 1 % en solaire. Ce projet n'utilise que la météo de la veille.
2. **Le parc solaire grossit vite, il faut prévoir un taux de charge et non des MW.** Sans cette normalisation,
   l'erreur solaire augmente de **43 %** et le modèle sous-estime systématiquement la production
   (biais de -683 MW).
3. **Le vent se prévoit surtout par le vent à 100 m** (hauteur des pales), dans les zones à forte densité d'éoliennes
   (Grand Est, Hauts-de-France, Beauce) et en mer. Le solaire s'appuie sur le rayonnement prévu et sur la production
   de l'avant-veille.

![Semaine](figures/semaine_exemple.png)

## 1. Données

| Source | Contenu | Période |
|---|---|---|
| RTE éCO2mix national (consolidé/définitif + temps réel) | Production éolienne et solaire, pas 30 min puis 15 min | janvier 2024 → décembre 2026 |
| Open-Meteo, API « Previous Runs » | 9 variables météo **prévues la veille** (et dernier run), 14 points | avril 2024 → décembre 2026 |

Le jeu final compte **23 448 heures**. Défauts réels trouvés et traités (détail : `reports/data_quality.md`) :

* **Changement d'heure** : 6 horodatages en double au passage à l'heure d'été, dont
  2 avec des valeurs différentes (moyennées, écart inférieur à 15 %), et 3 heures
  manquantes au passage à l'heure d'hiver (interpolées, car isolées).
* **Pas de temps mélangés** : 30 min dans l'historique, 15 min en temps réel → moyenne horaire.
* **Décalage d'une heure** : Open-Meteo donne le rayonnement moyen de l'heure *précédente*. Aligner la production
  sur la fin de l'heure fait passer la corrélation solaire/rayonnement de 0,942 à 0,952.

![Parc solaire](figures/parc_solaire.png)

## 2. Méthode

* **Point de vue réaliste** : la prévision est émise le jour J à 10:00 UTC, avant le marché
  de la veille. Toute variable est calculée avec les seules données disponibles à ce moment-là, ce qui est vérifié par un test automatique.
* **Cible** : le **facteur de charge** (production ÷ taille du parc), la taille du parc étant estimée par le record de
  production connu à la date d'émission.
* **Modèle** : LightGBM en régression quantile → P10, P50 et P90. L'intervalle est ensuite **calibré** sur la
  période de validation (méthode conforme, dite CQR) pour viser 80 % de couverture.
* **Validation temporelle** : entraînement jusqu'au 2025-09-30, validation jusqu'au
  2026-03-31 (choix du nombre d'arbres et calibration), réentraînement, puis **un seul** passage sur le test.
* **Références** : persistance (même heure de l'avant-veille, la dernière journée complète connue) et climatologie
  (facteur de charge moyen par mois et par heure × taille du parc).

## 3. Résultats détaillés (période de test)

### Éolien (parc moyen estimé : 20 046 MW)

| Approche | MAE (MW) | MAE / parc | RMSE (MW) | Biais (MW) |
|---|---:|---:|---:|---:|
| Persistance | 3 159 | 15,8 % | 4 195 | 40 |
| Climatologie | 2 784 | 13,9 % | 3 595 | 264 |
| **LightGBM, météo de la veille** | 770 | 3,8 % | 1 074 | -132 |
| LightGBM, météo quasi observée (irréaliste) | 683 | 3,4 % | 954 | -113 |

### Solaire (parc moyen estimé : 24 445 MW)

| Approche | MAE (MW) | MAE / parc | RMSE (MW) | Biais (MW) |
|---|---:|---:|---:|---:|
| Persistance | 1 068 | 4,4 % | 2 173 | 21 |
| Climatologie | 1 054 | 4,3 % | 1 889 | -163 |
| **LightGBM, météo de la veille** | 583 | 2,4 % | 1 149 | 191 |
| LightGBM, météo quasi observée (irréaliste) | 574 | 2,4 % | 1 140 | 214 |
| LightGBM sans taille du parc | 831 | 3,4 % | 1 540 | -683 |

![Erreurs](figures/erreurs_par_approche.png)

![Dérive](figures/derive_solaire.png)

**Intervalles de confiance.** Avant calibration, l'intervalle P10-P90 ne couvrait que
66,7 % des heures en éolien et 76,5 % en solaire.
Après calibration : 86,9 % et 80,8 %. L'éolien est
un peu trop prudent, car la calibration a été apprise en hiver (validation), quand le vent est plus difficile à prévoir.

![Variables](figures/importance_variables.png)

![Lieux](figures/importance_lieux_eolien.png)

![Heures](figures/erreur_par_heure.png)

Le jour le plus difficile en éolien est le 08/09/2026 (erreur moyenne de 2 584 MW sur la journée).

## 4. Limites et suites

* **Météo « de la veille »** : la variable `previous_day1` d'Open-Meteo est la prévision faite environ 24 h avant
  chaque heure. C'est très proche, sans être identique, de ce qu'un prévisionniste a sous la main à 10:00 la veille.
* **14 points seulement** : une grille plus fine, pondérée par la puissance installée par commune (registre ODRÉ),
  améliorerait surtout l'éolien.
* **Taille du parc** : le record de production réagit avec retard (le solaire ne bat ses records qu'au printemps).
  Le registre officiel des installations serait plus précis.
* **Coût des écarts** : 10 €/MWh est une hypothèse d'ordre de grandeur, pas un prix de marché réel.
* **Suite naturelle** : comparer à la prévision officielle de RTE (non publiée en open data pour l'éolien et le solaire)
  et passer à une prévision par région.
