# Contrôles qualité des données

| Contrôle | Gravité | Lignes | Statut |
|---|---|---:|---|
| Lignes en double (changement d'heure) | warn | 6 | ⚠️ traité |
| Doublons aux valeurs différentes (remplacés par leur moyenne) | warn | 2 | ⚠️ traité |
| Doublons dont l'écart dépasse 15 % | error | 0 | ✅ |
| Heures manquantes avant traitement | warn | 3 | ⚠️ traité |
| Heures encore manquantes après interpolation | error | 0 | ✅ |
| Valeurs de production négatives | error | 0 | ✅ |
| Index horaire non unique | error | 0 | ✅ |
| Trous dans la série horaire | error | 0 | ✅ |
| Météo : doublons point × heure | error | 0 | ✅ |
| Météo : valeurs manquantes | warn | 0 | ✅ |
| Météo : vitesses ou rayonnements négatifs | error | 0 | ✅ |
| Météo : couverture nuageuse hors [0  100] | error | 0 | ✅ |
| Solaire > 0 en pleine nuit (rayonnement prévu nul partout) | warn | 22 | ⚠️ traité |
