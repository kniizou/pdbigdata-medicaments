import shutil
from pathlib import Path
from threading import Event, Lock, Thread
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pyspark.sql.types import StringType, StructType

routeur = APIRouter(prefix="/flux")
projet = Path(__file__).resolve().parents[1]
verrou = Lock()
arret = Event()
etat = {"statut": "pret", "lignes_ingerees": 0, "historique": [], "erreur": None}

schema = StructType()
for colonne in (
    "CODE", "NOM", "DCI1", "DOSAGE1", "UNITE_DOSAGE1", "FORME",
    "PRESENTATION", "PPV", "PH", "PRIX_BR", "PRINCEPS_GENERIQUE",
    "TAUX_REMBOURSEMENT",
):
    schema.add(colonne, StringType())


def executer_flux(spark, lots):
    dossier = projet / "data" / "demo_flux" / uuid4().hex
    entree = dossier / "entree"
    bronze = dossier / "bronze"
    requete = None
    erreur = None

    try:
        entree.mkdir(parents=True)
        requete = (
            spark.readStream.schema(schema)
            .option("header", "true")
            .option("enforceSchema", "false")
            .csv(str(entree))
            .writeStream.format("delta")
            .option("checkpointLocation", str(dossier / "checkpoint"))
            .outputMode("append")
            .start(str(bronze))
        )

        for numero, lot in enumerate(lots, start=1):
            if arret.is_set():
                break

            # Publier le CSV après la fin de la copie.
            temporaire = entree / f".{lot.name}.tmp"
            shutil.copyfile(lot, temporaire)
            temporaire.rename(entree / lot.name)

            requete.processAllAvailable()
            total = spark.read.format("delta").load(str(bronze)).count()

            with verrou:
                etat["lignes_ingerees"] = total
                etat["historique"].append({"lot": numero, "lignes_ingerees": total})

            if numero < len(lots) and arret.wait(2):
                break
    except Exception as exc:
        erreur = str(exc)
    finally:
        if requete is not None:
            try:
                requete.stop()
            except Exception as exc:
                erreur = erreur or str(exc)

        with verrou:
            if erreur:
                etat.update(statut="erreur", erreur=erreur)
            else:
                complet = len(etat["historique"]) == len(lots)
                etat["statut"] = "termine" if complet else "arrete"


@routeur.post("/demarrer", status_code=202)
def demarrer_flux(request: Request):
    lots = sorted((projet / "data" / "lots").glob("lot_*.csv"))
    if not lots:
        raise HTTPException(404, "Aucun fichier dans data/lots.")

    with verrou:
        if etat["statut"] in {"en_cours", "arret_demande"}:
            raise HTTPException(409, "Une simulation est déjà active.")
        arret.clear()
        etat.update(statut="en_cours", lignes_ingerees=0, historique=[], erreur=None)
        Thread(
            target=executer_flux,
            args=(request.app.state.spark, lots),
            daemon=True,
        ).start()

    return {"statut": "en_cours"}


@routeur.get("/etat")
def lire_etat():
    with verrou:
        return {**etat, "historique": list(etat["historique"])}


@routeur.post("/arreter")
def arreter_flux():
    with verrou:
        if etat["statut"] == "en_cours":
            arret.set()
            etat["statut"] = "arret_demande"
        return {"statut": etat["statut"]}
