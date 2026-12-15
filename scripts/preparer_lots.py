import argparse
import csv
from itertools import islice
from pathlib import Path

parser = argparse.ArgumentParser(
    description="Découper le CSV brut en lots pour le flux simulé."
)
parser.add_argument("source", type=Path)
parser.add_argument("destination", type=Path)
parser.add_argument("--taille", type=int, default=1000)
args = parser.parse_args()

if args.taille < 1:
    parser.error("--taille doit être supérieure à zéro.")
if not args.source.is_file():
    parser.error(f"Fichier introuvable : {args.source}")

args.destination.mkdir(parents=True, exist_ok=True)
if any(args.destination.glob("lot_*.csv")):
    parser.error("Le dossier contient déjà des lots. Choisis un dossier vide.")

with args.source.open(encoding="utf-8", newline="") as source:
    lecteur = csv.reader(source)
    colonnes = next(lecteur, None)
    if not colonnes:
        parser.error("Le CSV source est vide.")

    total = 0
    numero = 0

    while lignes := list(islice(lecteur, args.taille)):
        numero += 1
        chemin = args.destination / f"lot_{numero:03d}.csv"

        # Chaque lot contient les mêmes en-têtes que le CSV brut.
        with chemin.open("w", encoding="utf-8", newline="") as fichier:
            writer = csv.writer(fichier)
            writer.writerow(colonnes)
            writer.writerows(lignes)

        total += len(lignes)
        print(f"{chemin.name} : {len(lignes)} lignes")

print(f"Total : {total} lignes dans {numero} lots")
