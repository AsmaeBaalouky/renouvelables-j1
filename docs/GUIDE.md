# Guide pratique : installer, lancer, tester, publier sur GitHub

Ce guide part de zéro. Les commandes sont données pour **Windows (PowerShell)**, avec l'équivalent Mac/Linux quand il diffère.

---

## 1. Prérequis

| Outil | Vérifier | Si absent |
|---|---|---|
| Python 3.11 ou plus | `python --version` | python.org → Download (sous Windows, cocher **Add Python to PATH**) |
| Git | `git --version` | git-scm.com |
| VS Code (conseillé) | – | code.visualstudio.com |

## 2. Installation

Décompresse le zip, par exemple sur ton Bureau, puis ouvre le dossier `renouvelables-j1` dans VS Code
(**Fichier → Ouvrir le dossier**). Ouvre le terminal (**Terminal → Nouveau terminal**) :

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1          # Mac/Linux : source .venv/bin/activate
pip install -r requirements-dev.txt
```

> Si PowerShell refuse d'activer l'environnement (« l'exécution de scripts est désactivée ») :
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, réponds **O**, puis relance la commande d'activation.

## 3. Mettre les données en place

Le projet a besoin de 3 fichiers dans `data\raw\` : `eco2mix_def.csv.gz`, `eco2mix_tr.csv.gz` et `meteo_veille.csv.gz`.

**Tu les as déjà** (téléchargés sur ton Bureau) : copie-les simplement.

```powershell
mkdir data\raw
copy $HOME\Desktop\*.csv.gz data\raw\
```

**Pour les retélécharger** (données à jour, 5 à 15 minutes) :

```powershell
mkdir data\raw
cd data\raw
python ..\..\scripts\recuperer_donnees.py
cd ..\..
```

Le script n'utilise que la bibliothèque standard. Il cherche lui-même le modèle météo qui a archivé les prévisions de la veille.
Les données de RTE sont plus récentes à chaque téléchargement : les chiffres changeront légèrement par rapport au rapport fourni.

## 4. Lancer le projet

Sous Windows, `make` n'existe pas : utilise directement les commandes Python (colonne de droite).

| Étape | Mac/Linux | Windows (PowerShell) |
|---|---|---|
| Définir le chemin du code (une fois par terminal) | – | `$env:PYTHONPATH = "src"` |
| Préparation + contrôles qualité | `make prepare` | `python -m enr prepare` |
| Modèles (≈ 6 min) | `make model` | `python -m enr model` |
| Figures + rapport | `make report` | `python -m enr report` |
| Les trois d'un coup | `make all` | `python -m enr all` |
| Tests | `make test` | `python -m pytest -q` |
| Tableau de bord | `make dashboard` | `streamlit run dashboard/app.py` |

Ce que tu dois voir à la fin de `all` :

```
prepare | Jeu horaire prêt : 23,448 heures ...
model   | eolien : MAE 770.4 MW (persistance 3159.4, climatologie 2784.5) | météo observée 682.8 | ...
model   | solaire : MAE 582.7 MW (persistance 1068.1, climatologie 1053.5) | ... | sans parc 831.1 | ...
```

Résultats : `reports/RAPPORT.md` (ouvre-le dans VS Code puis **Ctrl+Maj+V** pour l'aperçu), `reports/figures/`, et le
tableau de bord sur http://localhost:8501.

## 5. Tester

```powershell
python -m pytest -q        # attendu : 10 passed
```

Les tests n'utilisent **pas** les vraies données : `tests/conftest.py` fabrique des fichiers synthétiques au format exact
des vrais, avec les mêmes défauts (doublon au changement d'heure, heure manquante, pas de 30 min), puis lance
tout le pipeline dans un dossier temporaire. C'est ce qui permet à GitHub de tester le projet sans les données.

| Fichier | Ce qu'il vérifie |
|---|---|
| `test_pipeline.py` | Contrôles qualité, série horaire continue, rapport généré |
| `test_features.py` | **Anti-fuite** : effacer la production après l'heure d'émission ne change aucune variable ; météo de la veille bien utilisée ; hauteur du soleil physiquement correcte |
| `test_model.py` | Le modèle bat les références ; P10 ≤ P50 ≤ P90 ; le test commence après la validation |

## 6. Problèmes fréquents

| Symptôme | Solution |
|---|---|
| `No module named enr` | `$env:PYTHONPATH = "src"` (Windows) ou passe par `make` |
| `can't open file ...recuperer_donnees.py` | Tu n'es pas dans le bon dossier : `cd` vers le dossier du projet (voir § 3) |
| `FileNotFoundError ... data/raw/...csv.gz` | Les 3 fichiers ne sont pas dans `data\raw\` (§ 3) |
| `Contrôle bloquant en échec` | Lis la ligne marquée ERROR : une donnée source a changé de format ou est incohérente |
| Le tableau de bord affiche une erreur | Lance d'abord `python -m enr all` |
| `git push` refusé (fichier > 100 Mo) | Un fichier de données a été ajouté : `git rm --cached <fichier>` puis vérifie le `.gitignore` |
