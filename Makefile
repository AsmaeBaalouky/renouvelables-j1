.PHONY: install data all prepare model report test lint dashboard clean

PY := PYTHONPATH=src python -W ignore

install:      ## Installe les dépendances
	pip install -r requirements-dev.txt

data:         ## Télécharge les 3 fichiers bruts dans data/raw/ (RTE + Open-Meteo, 5-15 min)
	mkdir -p data/raw && cd data/raw && python ../../scripts/recuperer_donnees.py

prepare:      ## Nettoyage + contrôles qualité -> data/processed/
	$(PY) -m enr prepare

model:        ## Entraîne et évalue les modèles éolien et solaire (~10 min)
	$(PY) -m enr model

report:       ## Figures + reports/RAPPORT.md
	$(PY) -m enr report

all: prepare model report

test:         ## Tests (sur des données synthétiques : pas besoin des vraies données)
	$(PY) -m pytest -q

lint:
	ruff check src tests dashboard scripts

dashboard:    ## Tableau de bord -> http://localhost:8501
	streamlit run dashboard/app.py

clean:
	rm -rf data/processed models reports/*.json reports/*.md reports/figures/*.png
