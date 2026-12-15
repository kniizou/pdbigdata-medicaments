# Référentiel CNOPS 2014 — Estimation du prix public de vente

Mini-projet de Processus décisionnel Big Data — EMSI.

Le projet estime le prix public de vente historique à partir de la substance
active, du dosage, de son unité, de la forme et de la présentation. L’application
permet de consulter le référentiel, de comparer les prix et de rejouer l’ingestion
des fichiers avec Spark Structured Streaming.

## Données

Source — [Référentiel des médicaments, CNOPS](https://data.gov.ma/data/fr/dataset/referentiel-des-medicaments).

Télécharger `ref-des-medicaments-cnops-2014.xlsx` et le placer dans le dossier
Téléchargements. Le classeur contient 5 917 fiches. Parmi elles, 5 709 ont un PPV
strictement positif et 208 ont un PPV à zéro. Les chiffres concernent le
référentiel historique de 2014.

## Installation locale sur macOS

Environnement testé avec Python 3.11.17 et Java 17. Depuis la racine du projet :

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Reconstruire les données et le modèle

Exécuter ces commandes dans l’ordre depuis une copie propre du dépôt.
Au premier lancement, Spark récupère les bibliothèques Java de Delta Lake.

```bash
export SPARK_LOCAL_IP=127.0.0.1

python scripts/convertir_excel.py \
  "$HOME/Downloads/ref-des-medicaments-cnops-2014.xlsx" \
  data/brut/medicaments_cnops_2014.csv

python scripts/preparer_lots.py data/brut/medicaments_cnops_2014.csv data/lots
python scripts/simuler_flux.py
python scripts/ingerer_bronze.py
python scripts/preparer_silver.py
python scripts/preparer_gold.py
python scripts/entrainer_modele.py
python scripts/entrainer_modele_log.py
```

Le script de découpage utilise un dossier de sortie vide. Pour rejouer
uniquement la démonstration, utiliser le bouton de l’application. Chaque
simulation possède son propre dossier et son propre checkpoint.

## Lancer l’application

Terminal 1 — API FastAPI et moteur Spark.

```bash
source .venv/bin/activate
SPARK_LOCAL_IP=127.0.0.1 python -m uvicorn app.api:app --port 8000
```

Terminal 2 — interface Streamlit.

```bash
source .venv/bin/activate
python -m streamlit run app/interface.py
```

Ouvrir [Streamlit](http://localhost:8501). La documentation interactive de l’API
est disponible sur [FastAPI](http://127.0.0.1:8000/docs).

## Exécuter le notebook

```bash
source .venv/bin/activate
python -m pip install jupyterlab
python -m jupyter lab CNOPS_2014_Pipeline_Spark.ipynb
```

Dans JupyterLab, choisir **Run → Run All Cells**. Le notebook utilise un dossier
temporaire pour rejouer le pipeline complet.

## Résultats locaux

La régression linéaire entraînée sur `log(1 + PPV)` obtient une MAE de
234,54 DH en validation croisée et de 185,78 DH sur le jeu de test. La référence
qui prédit le prix médian d’entraînement obtient une MAE de 245,08 DH sur le
même test. Ce jeu avait déjà été consulté lors du premier essai, donc la
comparaison finale sur le test est exploratoire.
