import argparse
import shutil
import time
from pathlib import Path

parser = argparse.ArgumentParser(
    description="Déposer progressivement les CSV dans le dossier d'entrée."
)
parser.add_argument("--source", type=Path, default=Path("data/lots"))
parser.add_argument("--destination", type=Path, default=Path("data/entree_flux"))
parser.add_argument("--delai", type=float, default=2)
args = parser.parse_args()

if args.delai < 0:
    parser.error("--delai doit être positif ou nul.")

lots = sorted(args.source.glob("lot_*.csv"))
if not lots:
    parser.error(f"Aucun lot CSV dans {args.source}")

args.destination.mkdir(parents=True, exist_ok=True)

# Une relance reprend avec les lots encore absents du dossier d'entrée.
lots_restants = [
    lot for lot in lots if not (args.destination / lot.name).exists()
]

for numero, lot in enumerate(lots_restants, start=1):
    cible = args.destination / lot.name
    temporaire = args.destination / f".{lot.name}.tmp"

    shutil.copyfile(lot, temporaire)
    temporaire.rename(cible)
    print(f"[{numero}/{len(lots_restants)}] Déposé : {cible}", flush=True)

    if numero < len(lots_restants):
        time.sleep(args.delai)

print(f"Simulation terminée : {len(lots_restants)} nouveau(x) lot(s).")
