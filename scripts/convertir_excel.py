import argparse
import csv
from pathlib import Path

from openpyxl import load_workbook

parser = argparse.ArgumentParser(
    description="Convertir le référentiel CNOPS en CSV brut."
)
parser.add_argument("excel", type=Path, help="Chemin du classeur Excel")
parser.add_argument("csv", type=Path, help="Chemin du CSV à créer")
args = parser.parse_args()

if not args.excel.is_file():
    parser.error(f"Fichier Excel introuvable : {args.excel}")

classeur = load_workbook(args.excel, read_only=True, data_only=True)
try:
    feuille = classeur["Réf. des médicaments"]
    lignes = feuille.iter_rows(values_only=True)
    colonnes = next(lignes)

    args.csv.parent.mkdir(parents=True, exist_ok=True)
    nombre_lignes = 0

    with args.csv.open("w", encoding="utf-8", newline="") as fichier:
        writer = csv.writer(fichier)
        writer.writerow(colonnes)

        # Conserver toutes les lignes renseignées, y compris les PPV nuls.
        for ligne in lignes:
            if any(valeur is not None for valeur in ligne):
                writer.writerow(ligne)
                nombre_lignes += 1

    print(f"CSV créé : {args.csv}")
    print(f"Colonnes : {len(colonnes)}")
    print(f"Lignes de données : {nombre_lignes}")
finally:
    classeur.close()
