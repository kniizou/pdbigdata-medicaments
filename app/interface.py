"""Interface du référentiel CNOPS 2014. Lancer avec streamlit run app/interface.py."""

import os
import unicodedata
from datetime import datetime
from html import escape
from math import isfinite

import pandas as pd
import plotly.express as px
import requests
import streamlit as st


API_URL = os.getenv("CNOPS_API_URL", "http://127.0.0.1:8000").rstrip("/")
PALETTE = ["#0F9D78", "#2563EB"]
TYPES = {"Tous": None, "Princeps": "P", "Génériques": "G"}
TAILLES_LOTS = (1000, 1000, 1000, 1000, 1000, 917)
TOTAL_FICHES = sum(TAILLES_LOTS)
CHAMPS = {
    "dci": "DCI (substance active)",
    "dosage": "Dosage",
    "unite_dosage": "Unité de dosage",
    "forme": "Forme pharmaceutique",
    "presentation": "Présentation",
}
ZADRYL = dict(zip(CHAMPS, ("CETIRIZINE", "1", "MG", "SOLUTION BUVABLE", "1 FLACON 60 ML")))
# Résultats du test consignés dans le rapport CNOPS, indiqués comme tels à l'écran.
REFERENCE_RAPPORT = {"mae": 245.08, "rmse": 1202.76, "r2": -0.032}


def appel(route, methode="GET", **options):
    try:
        reponse = requests.request(
            methode, f"{API_URL}{route}", timeout=(3, 25), **options
        )
        reponse.raise_for_status()
        return reponse.json() if reponse.content else {}
    except requests.exceptions.Timeout:
        st.error(f"L’API met trop de temps à répondre sur {route}. Réessaie dans un instant.")
    except requests.exceptions.ConnectionError:
        st.error(f"FastAPI est inaccessible. Démarre le backend à l’adresse `{API_URL}`.", icon="⚠️")
    except requests.exceptions.HTTPError as erreur:
        st.error(f"FastAPI a renvoyé une erreur HTTP {erreur.response.status_code} sur {route}.")
    except ValueError:
        st.error(f"La réponse sur {route} est illisible. Un JSON est attendu.")
    except requests.exceptions.RequestException:
        st.error(f"La requête vers {route} a échoué. Vérifie l’adresse de FastAPI.")
    return None


def valeur(objet, *cles):
    if isinstance(objet, dict):
        for cle in cles:
            if objet.get(cle) is not None:
                return objet[cle]
    return None


def lignes(reponse, *cles):
    if isinstance(reponse, list):
        return [ligne for ligne in reponse if isinstance(ligne, dict)]
    contenu = valeur(reponse, *cles, "data", "items", "resultats")
    if isinstance(contenu, list):
        return lignes(contenu)
    return None


def nombre(entree):
    try:
        resultat = float(str(entree).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return resultat if isfinite(resultat) else None


def format_fr(entree, decimales=2, unite=""):
    resultat = nombre(entree)
    if resultat is None:
        return "—"
    return f"{resultat:,.{decimales}f}".replace(",", " ").replace(".", ",") + unite


def carte_kpi(conteneur, titre, resultat, icone, note=""):
    conteneur.markdown(
        f'<div class="cnops-carte">'
        f'<span class="cnops-icone" aria-hidden="true">{escape(icone)}</span>'
        f'<div class="cnops-kpi-valeur">{escape(resultat)}</div>'
        f'<div class="cnops-kpi-titre">{escape(titre)}</div>'
        f'<div class="cnops-note">{escape(note)}</div></div>',
        unsafe_allow_html=True,
    )


def graphique(figure):
    figure.update_layout(
        template="plotly_white",
        margin=dict(l=18, r=18, t=20, b=16),
        font=dict(family="Inter, sans-serif", color="#0F2A2E"),
        legend=dict(title_text="", orientation="h", y=-0.22),
        hoverlabel=dict(bgcolor="#0F2A2E", font_color="#FFFFFF", font_family="Inter, sans-serif"),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
    )
    figure.update_yaxes(gridcolor="#E3EEEB", zerolinecolor="#D4E5E0")
    hover = {
        "bar": "%{x}<br>%{y:,.2f} DH",
        "scatter": "%{x}<br>%{y}",
    }
    for trace in figure.data:
        if trace.type == "scatter" and "markers" == trace.mode:
            trace.update(hovertemplate="%{hovertext}<br>PPV réel · %{x:,.2f} DH<br>PPV estimé · %{y:,.2f} DH<extra></extra>"
                         if trace.hovertext is not None else
                         "PPV réel · %{x:,.2f} DH<br>PPV estimé · %{y:,.2f} DH<extra></extra>")
        elif trace.type in hover:
            trace.update(hovertemplate=hover[trace.type] + "<extra>%{fullData.name}</extra>")
    st.plotly_chart(figure, theme=None, use_container_width=True, config={"displayModeBar": False})


def demander_nouvel_essai():
    st.session_state.cnops_nouvel_essai = True


def accueil():
    nouvel_essai = st.session_state.pop("cnops_nouvel_essai", False)
    if nouvel_essai:
        with st.spinner("Vérification de la connexion à FastAPI…"):
            kpi = appel("/kpi")
        if kpi is not None:
            st.success("Connexion rétablie. Les indicateurs ont été actualisés.")
    else:
        kpi = appel("/kpi")
    indicateurs = (
        ("Fiches", "nombre_fiches", 0, ""),
        ("PPV exploitables", "nombre_ppv_exploitables", 0, ""),
        ("Génériques (types connus)", "part_generiques_parmi_types_connus_pct", 2, " %"),
        ("PPV moyen", "ppv_moyen_dh", 2, " DH"),
        ("PPV médian", "ppv_median_dh", 2, " DH"),
    )
    donnees = kpi if isinstance(kpi, dict) else {}
    for carte, indicateur, icone in zip(st.columns(5), indicateurs, ("📋", "✓", "💊", "↗", "◈")):
        libelle, cle, precision, unite = indicateur
        carte_kpi(carte, libelle, format_fr(donnees.get(cle), precision, unite), icone)

    st.subheader("Prix publics par type")
    if kpi is None:
        st.markdown("""
        <div class="cnops-attente">
          <strong>Graphique indisponible</strong>
          <p>Les indicateurs et les prix s’affichent dès que l’API répond.</p>
        </div>
        """, unsafe_allow_html=True)
        if nouvel_essai:
            st.caption("Nouvel essai terminé. Vérifie que le serveur FastAPI tourne avant de réessayer.")
        st.button("Réessayer la connexion", key="reessayer_kpi", on_click=demander_nouvel_essai)
        return
    reponse = appel("/prix-par-type")
    if reponse is None:
        return
    tableau = pd.DataFrame(lignes(reponse, "prix_par_type") or [])
    colonnes = {"type_medicament", "ppv_moyen_dh", "ppv_median_dh"}
    if tableau.empty or not colonnes.issubset(tableau.columns):
        st.info("Aucun prix par type à afficher.")
        return
    tableau = tableau.rename(columns={"ppv_moyen_dh": "Moyen", "ppv_median_dh": "Médian"})
    for colonne in ("Moyen", "Médian"):
        tableau[colonne] = tableau[colonne].map(nombre)
    graphique(px.bar(
        tableau, x="type_medicament", y=["Moyen", "Médian"], barmode="group",
        labels={"type_medicament": "Type de médicament", "value": "PPV (DH)"},
        color_discrete_sequence=PALETTE,
    ))


def flux():
    mode = st.radio(
        "Mode de démonstration",
        ("Présentation pas à pas", "Simulation Spark"),
        horizontal=True,
    )
    if mode == "Présentation pas à pas":
        flux_pas_a_pas()
    else:
        flux_spark()


def avancer_presentation_flux():
    etape = st.session_state.get("etape_flux_presentation", 0)
    st.session_state.etape_flux_presentation = min(etape + 1, len(TAILLES_LOTS))


def reinitialiser_presentation_flux():
    st.session_state.etape_flux_presentation = 0


def flux_pas_a_pas():
    st.info(
        "Tu contrôles la démonstration. Chaque clic avance d’un lot. "
        "Les compteurs illustrent le traitement des six CSV du référentiel CNOPS 2014.",
        icon="ℹ️",
    )
    st.caption("Ce mode reproduit les étapes à l’écran. L’exécution de Spark se fait en sélectionnant « Simulation Spark ».")

    nombre_lots = len(TAILLES_LOTS)
    etape = st.session_state.get("etape_flux_presentation", 0)
    gauche, droite = st.columns(2)
    gauche.button(
        f"▶ Traiter le lot {etape + 1}" if etape < nombre_lots else "✓ Tous les lots sont traités",
        type="primary", disabled=etape >= nombre_lots, key="presentation_lot_suivant",
        on_click=avancer_presentation_flux,
    )
    droite.button(
        "↺ Recommencer la présentation", key="presentation_flux_reset",
        on_click=reinitialiser_presentation_flux,
    )

    cumul = [0]
    for taille in TAILLES_LOTS[:etape]:
        cumul.append(cumul[-1] + taille)
    total = cumul[-1]

    st.subheader(f"Lot {etape} sur {nombre_lots}" if etape else "Avant le premier lot")
    if etape == 0:
        st.write("Bronze est vide au début de la présentation. Clique sur le premier bouton pour voir comment un CSV l’alimente.")
    elif etape == nombre_lots:
        st.success("Les 5 917 fiches sont maintenant représentées dans Bronze. La préparation Silver peut ensuite les nettoyer.")

    carte_kpi(st, "Fiches dans Bronze · démonstration", format_fr(total, 0), "▤")
    st.progress(total / TOTAL_FICHES, text=f"{etape} / {nombre_lots} lots traités")
    figure = px.line(
        pd.DataFrame({"Lot": list(range(etape + 1)), "Fiches": cumul}),
        x="Lot", y="Fiches", markers=True, line_shape="hv",
        labels={"Lot": "Nombre de lots traités", "Fiches": "Fiches dans Bronze"},
        color_discrete_sequence=PALETTE,
    )
    figure.update_xaxes(tickmode="linear", dtick=1, range=[-0.15, nombre_lots + 0.15])
    figure.update_yaxes(range=[0, TOTAL_FICHES * 1.08])
    graphique(figure)


def flux_spark():
    st.info(
        "Cette simulation rejoue l’arrivée des fiches du référentiel CNOPS 2014. "
        "Les 5 917 fiches historiques sont réparties en six fichiers CSV.",
        icon="ℹ️",
    )
    st.markdown(
        "**Dépôt progressif des 6 lots** → **Lecture par Spark** → "
        "**Enregistrement dans Bronze**"
    )
    st.caption("Les cinq premiers lots contiennent 1 000 fiches chacun. Le dernier en contient 917.")
    gauche, droite = st.columns(2)
    if gauche.button("▶️ Démarrer la simulation", type="primary"):
        if appel("/flux/demarrer", "POST") is not None:
            st.session_state.historique_flux = []
            st.success("Démarrage de la simulation demandé. Suis les fiches enregistrées ci-dessous.")
    if droite.button("⏹️ Arrêter la simulation"):
        if appel("/flux/arreter", "POST") is not None:
            st.success("Arrêt demandé.")
    suivi_flux()


@st.fragment(run_every=2)
def suivi_flux():
    etat = appel("/flux/etat")
    if etat is None:
        return
    statut = valeur(etat, "etat", "statut", "status")
    compteur = nombre(valeur(
        etat, "lignes_bronze", "nombre_lignes_bronze", "total_bronze",
        "lignes_ingerees", "lignes_traitees", "nombre_lignes", "total_lignes", "lignes",
    ))
    if statut is not None:
        cle = normaliser(statut, "statut").lower().replace("_", " ")
        classe, libelle = {
            "pret": ("neutre", "Prêt"), "idle": ("neutre", "Prêt"),
            "en cours": ("bleu", "En cours"), "running": ("bleu", "En cours"),
            "termine": ("vert", "Terminé"), "completed": ("vert", "Terminé"),
            "erreur": ("rouge", "Erreur"), "error": ("rouge", "Erreur"),
        }.get(cle, ("neutre", str(statut)))
        st.markdown(
            f'<span class="cnops-badge {classe}">{escape(libelle)}</span>',
            unsafe_allow_html=True,
        )
    if compteur is None or compteur < 0:
        st.info("Le compteur Bronze est indisponible dans la réponse de l’API.")
        return

    carte_kpi(
        st, "Fiches enregistrées dans Bronze", format_fr(compteur, 0), "▤",
        "Bronze conserve les données brutes lues par Spark.",
    )
    st.progress(
        min(compteur / TOTAL_FICHES, 1.0),
        text=f"{format_fr(compteur, 0)} / {format_fr(TOTAL_FICHES, 0)} fiches historiques enregistrées",
    )
    historique = st.session_state.setdefault("historique_flux", [])
    if historique and compteur < historique[-1]["Fiches"]:
        historique.clear()
    if not historique or compteur != historique[-1]["Fiches"]:
        historique.append({"Heure": datetime.now(), "Fiches": compteur})
    st.subheader("Progression des fiches enregistrées")
    graphique(px.line(
        pd.DataFrame(historique), x="Heure", y="Fiches", markers=True, line_shape="hv",
        labels={"Heure": "Heure du relevé", "Fiches": "Total des fiches dans Bronze"},
        color_discrete_sequence=PALETTE,
    ))
    st.caption(
        "L’interface relève le compteur toutes les 2 secondes. "
        "Si plusieurs lots sont traités entre deux relevés, la courbe les montre dans une seule montée."
    )


def exploration():
    st.write("Retrouve les fiches du référentiel CNOPS 2014 et consulte le prix public de vente enregistré.")
    with st.form("exploration"):
        gauche, milieu, droite = st.columns([3, 2, 1])
        recherche = gauche.text_input("Nom, substance active (DCI) ou code", placeholder="Ex. CETIRIZINE")
        type_medicament = milieu.selectbox("Type", TYPES.keys())
        limite = droite.number_input(
            "Maximum de fiches", min_value=1, value=50, step=10,
            help="Avec 50, la recherche affiche jusqu’à 50 fiches correspondantes.",
        )
        st.form_submit_button("🔎 Rechercher", type="primary")
    params = {"recherche": recherche.strip(), "limite": int(limite)}
    if TYPES[type_medicament]:
        params["type_medicament"] = TYPES[type_medicament]

    reponse = appel("/medicaments", params=params)
    if reponse is None:
        return
    fiches = lignes(reponse, "medicaments")
    if fiches is None:
        st.warning("Le format de la liste des médicaments est inattendu.")
    elif not fiches:
        st.info("Aucune fiche trouvée.")
    else:
        tableau = pd.DataFrame(fiches).rename(columns={
            "code": "Code", "nom": "Nom", "dci": "DCI", "dosage": "Dosage",
            "unite_dosage": "Unité", "forme": "Forme", "presentation": "Présentation",
            "ppv": "PPV (DH)", "princeps_generique": "Type",
        })
        st.caption(f"{len(tableau)} fiche(s) affichée(s)")
        st.dataframe(tableau, hide_index=True, use_container_width=True)


def scores_test(tableau):
    if tableau.empty:
        return {}
    reels = tableau["prix_reel"]
    residus = tableau["prediction"] - reels
    somme_carres = ((reels - reels.mean()) ** 2).sum()
    return {
        "mae": residus.abs().mean(),
        "rmse": (residus.pow(2).mean()) ** 0.5,
        "r2": 1 - residus.pow(2).sum() / somme_carres if somme_carres > 0 else None,
    }


def modele():
    st.write(
        "Le modèle estime le PPV historique à partir des caractéristiques du médicament. "
        "Cette page mesure ses erreurs sur les fiches de test."
    )
    reponse = appel("/metriques")
    mesures = valeur(reponse, "modele", "metriques", "test") or reponse
    reference = valeur(reponse, "reference_mediane", "reference", "baseline")
    if not isinstance(reference, dict):
        reference = {
            cle: valeur(reponse, f"{cle}_reference", f"reference_{cle}", f"baseline_{cle}")
            for cle in REFERENCE_RAPPORT
        }
    source_reference = "API"
    if all(valeur(reference, cle, f"{cle}_dh") is None for cle in REFERENCE_RAPPORT):
        reference = REFERENCE_RAPPORT
        source_reference = "jeu de test complet selon le rapport CNOPS 2014"

    predictions = appel("/predictions-test")
    axes = ["prix_reel", "prediction"]
    tableau = pd.DataFrame(lignes(predictions, "predictions", "predictions_test") or [])
    tableau = tableau.reindex(columns=list(dict.fromkeys([*tableau.columns, *axes])))
    tableau[axes] = tableau[axes].apply(lambda colonne: colonne.map(nombre))
    tableau = tableau.dropna(subset=axes)
    calcules = scores_test(tableau)

    for carte, (cle, titre, precision, unite, icone) in zip(st.columns(3), (
        ("mae", "MAE", 2, " DH", "↔"), ("rmse", "RMSE", 2, " DH", "≈"),
        ("r2", "R²", 3, "", "↗"),
    )):
        score = nombre(valeur(mesures, cle, f"{cle}_dh", titre))
        source_score = "Score fourni par l’API"
        if score is None:
            score = calcules.get(cle)
            source_score = (
                f"Calculé sur {len(tableau)} fiches renvoyées"
                if score is not None else "Score indisponible"
            )
        carte_kpi(
            carte, titre, format_fr(score, precision, unite), icone,
            f"{source_score} · Référence médiane "
            f"{format_fr(valeur(reference, cle, f'{cle}_dh'), precision, unite)}",
        )
    st.caption(f"Source de la référence médiane · {source_reference}")
    with st.expander("Comment lire ces scores ?"):
        st.markdown(
            "- **MAE** · écart moyen en dirhams entre le prix enregistré et le prix estimé.\n"
            "- **RMSE** · mesure qui donne davantage de poids aux grandes erreurs.\n"
            "- **R²** · mesure dans quelle mesure le modèle explique les variations de prix.\n"
            "- **Référence médiane** · prédit le même prix pour toutes les fiches, la médiane "
            "du jeu d’entraînement. Compare les scores sur le même ensemble de fiches."
        )
    st.subheader("Prix réels et estimés sur le test")
    if tableau.empty:
        st.info("Aucune paire de prix valide à afficher.")
        return
    figure = px.scatter(
        tableau, x="prix_reel", y="prediction",
        hover_name="nom" if "nom" in tableau else None,
        labels={"prix_reel": "PPV réel (DH)", "prediction": "PPV estimé (DH)"},
        color_discrete_sequence=PALETTE,
    )
    minimum = tableau[axes].min().min()
    maximum = tableau[axes].max().max()
    figure.add_shape(
        type="line", x0=minimum, y0=minimum, x1=maximum, y1=maximum,
        line=dict(dash="dash", color="#60798b"),
    )
    graphique(figure)
    st.caption("Chaque point est une fiche du test. Au-dessus de la diagonale, le modèle surestime le prix. En dessous, il le sous-estime.")

    afficher_ecarts_test(tableau)


@st.fragment
def afficher_ecarts_test(tableau):
    st.subheader("Fiches à examiner en priorité")
    st.caption(
        "Le seuil sélectionne les fiches à relire selon la taille de l’écart. "
        "Le tableau présente les 10 plus grands écarts au maximum."
    )
    seuil = st.number_input(
        "Écart absolu supérieur à (DH)", min_value=0.0, value=500.0, step=100.0,
        key="seuil_ecart_test",
    )
    ecarts = tableau.assign(
        ecart_dh=tableau["prediction"] - tableau["prix_reel"],
    )
    ecarts["ecart_absolu_dh"] = ecarts["ecart_dh"].abs()
    correspondances = ecarts.loc[ecarts["ecart_absolu_dh"] > seuil]
    st.metric(
        "Fiches au-dessus du seuil",
        f"{format_fr(len(correspondances), 0)} / {format_fr(len(tableau), 0)}",
    )
    if correspondances.empty:
        st.info("Aucune des prédictions reçues ne dépasse ce seuil.")
        return
    retenus = correspondances.nlargest(10, "ecart_absolu_dh")
    st.caption(f"{len(retenus)} fiche(s) affichée(s), classées du plus grand écart au plus petit.")
    champs = [
        champ for champ in ("nom", "code", "prix_reel", "prediction", "ecart_dh", "ecart_absolu_dh")
        if champ in retenus
    ]
    st.dataframe(
        retenus[champs].rename(columns={
            "nom": "Médicament", "code": "Code", "prix_reel": "PPV enregistré (DH)",
            "prediction": "PPV estimé (DH)", "ecart_dh": "Estimé − enregistré (DH)",
            "ecart_absolu_dh": "Écart absolu (DH)",
        }).round(2),
        hide_index=True,
        use_container_width=True,
    )



def normaliser(texte, champ):
    texte = " ".join(str(texte or "").upper().split())
    if champ == "dosage":
        dosage = nombre(texte)
        if dosage is not None:
            return dosage
    return "".join(
        lettre for lettre in unicodedata.normalize("NFKD", texte)
        if not unicodedata.combining(lettre)
    )


def comparer_ppv(saisie, estimation):
    recherche = saisie["nom"] or saisie["dci"]
    reponse = appel("/medicaments", params={"recherche": recherche, "limite": 100})
    if reponse is None:
        return
    fiches = lignes(reponse, "medicaments") or []
    correspondances = [
        fiche for fiche in fiches
        if all(normaliser(fiche.get(champ), champ) == normaliser(saisie[champ], champ)
               for champ in CHAMPS)
        and (not saisie["nom"] or normaliser(fiche.get("nom"), "nom") == normaliser(saisie["nom"], "nom"))
    ]
    if not correspondances:
        st.info("Aucune fiche correspondante parmi les résultats de la recherche.")
        return
    comparaisons = []
    for fiche in correspondances:
        prix = nombre(valeur(fiche, "ppv", "ppv_dh", "prix_reel"))
        if prix is not None and prix > 0:
            comparaisons.append({
                "Médicament": fiche.get("nom", "—"),
                "Code": fiche.get("code", "—"),
                "PPV réel": format_fr(prix, unite=" DH"),
                "Écart estimé − réel": format_fr(estimation - prix, unite=" DH"),
            })
    if comparaisons:
        st.dataframe(comparaisons, hide_index=True, use_container_width=True)
    else:
        st.info("Les fiches correspondantes ne contiennent aucun PPV exploitable.")


def charger_exemple(nom, valeurs):
    st.session_state.pop("resultat_prediction", None)
    st.session_state.update(valeurs, nom_commercial=nom)


def prediction():
    st.subheader("Choisir une fiche du catalogue")
    st.button(
        "💊 Essayer ZADRYL · Cetirizine", on_click=charger_exemple, args=("ZADRYL", ZADRYL),
    )
    with st.form("catalogue_prediction"):
        recherche = st.text_input(
            "Nom, substance active (DCI) ou code", placeholder="Ex. CETIRIZINE",
            help="Laisse la recherche vide pour parcourir les premières fiches du référentiel.",
        )
        if st.form_submit_button("Rechercher dans le catalogue"):
            st.session_state.pop("fiche_prediction", None)
            reponse = appel("/medicaments", params={"recherche": recherche.strip(), "limite": 100})
            st.session_state.resultats_catalogue_prediction = [
                fiche for fiche in (lignes(reponse, "medicaments") or [])
                if fiche.get("nom") and all(
                    fiche.get(cle) is not None and str(fiche[cle]).strip() for cle in CHAMPS
                )
            ] if reponse is not None else None
    fiches = st.session_state.get("resultats_catalogue_prediction")
    if fiches:
        choix = st.selectbox(
            "Fiche à utiliser", range(len(fiches)), index=None, key="fiche_prediction",
            format_func=lambda i: " · ".join(
                str(fiches[i][cle]) for cle in ("nom", "dosage", "unite_dosage", "forme", "presentation", "code")
                if fiches[i].get(cle) is not None
            ),
        )
        if choix is not None:
            fiche = fiches[choix]
            st.button(
                "Remplir le formulaire", on_click=charger_exemple,
                args=(str(fiche["nom"]), {cle: str(fiche[cle]).strip() for cle in CHAMPS}),
            )
    elif fiches == []:
        st.info("Aucune fiche avec les cinq caractéristiques nécessaires dans les résultats.")
    with st.form("prediction"):
        st.subheader("Caractéristiques du médicament")
        gauche, droite = st.columns(2)
        for index, (cle, libelle) in enumerate(CHAMPS.items()):
            (gauche if index % 2 == 0 else droite).text_input(libelle, key=cle)
        droite.text_input("Nom commercial (facultatif, pour la comparaison)", key="nom_commercial")
        soumettre = st.form_submit_button("Estimer le PPV", type="primary")
    if soumettre:
        st.session_state.pop("resultat_prediction", None)
        donnees = {champ: st.session_state[champ].strip() for champ in CHAMPS}
        if not all(donnees.values()):
            st.warning("Renseigne les cinq caractéristiques du médicament.")
            return
        reponse = appel("/prediction", "POST", json=donnees)
        estimation = nombre(valeur(reponse, "ppv_estime_dh"))
        if estimation is None:
            if reponse is not None:
                st.warning("L’API n’a pas renvoyé de PPV estimé exploitable.")
            return
        saisie = {**donnees, "nom": st.session_state.nom_commercial.strip()}
        st.session_state.resultat_prediction = estimation, saisie
    resultat = st.session_state.get("resultat_prediction")
    if resultat:
        estimation, saisie = resultat
        st.markdown(
            '<div class="cnops-resultat" aria-live="polite">'
            '<div class="cnops-kpi-titre">Prix public de vente estimé</div>'
            f'<div class="cnops-prix">{escape(format_fr(estimation))} <span>DH</span></div>'
            '<p>Estimation du PPV historique de 2014</p></div>',
            unsafe_allow_html=True,
        )
        st.subheader("Comparaison au référentiel 2014")
        comparer_ppv(saisie, estimation)


PAGES = {
    "🏠 Accueil": accueil,
    "📡 Flux temps réel": flux,
    "🔎 Exploration": exploration,
    "📊 Modèle ML": modele,
    "💊 Prédiction": prediction,
}


def changer_page(page):
    st.session_state.page_cnops = page


def main():
    st.set_page_config(
        page_title="PPV des médicaments · CNOPS 2014",
        page_icon="💊", layout="wide", initial_sidebar_state="expanded",
    )
    st.markdown("""
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
      :root {
        --cnops-fond: #F6FAF9;
        --cnops-texte: #0F2A2E;
        --cnops-vert: #0F9D78;
        --cnops-bleu: #2563EB;
        --cnops-alerte: #E4572E;
        --cnops-muet: #4F686A;
        --cnops-bord: #DDEBE8;
        --cnops-ombre: 0 4px 20px rgba(15,42,46,.06);
      }
      .stApp { background: var(--cnops-fond); color: var(--cnops-texte); }
      .stApp, .stApp :is(h1,h2,h3,p,label,button,input) {
        font-family: Inter, sans-serif;
      }
      #MainMenu, footer, [data-testid="stToolbar"],
      [data-testid="stDecoration"], [data-testid="stStatusWidget"] { display: none; }
      /* Conserver la commande d’ouverture du menu sur mobile. */
      [data-testid="stHeader"] { background: transparent; box-shadow: none; }
      [data-testid="stMainBlockContainer"] { max-width: 90rem; padding-top: 3.6rem; }
      [data-testid="stSidebar"] { background: var(--cnops-texte); }
      [data-testid="stSidebar"] :is(p, h2, label, small, button, svg) { color: #E7F5F2; }
      .cnops-logo { color: white; font-size: 1.28rem; font-weight: 800; padding: .25rem 0 1rem; }
      [data-testid="stSidebar"] {
        background: radial-gradient(ellipse at 0% 8%, #205A51 0%, #103733 35%, #0F2A2E 75%);
      }
      .cnops-identite {
        display:flex; align-items:center; gap:.8rem; padding: .5rem 0 1.15rem; color:#FFFFFF;
      }
      .cnops-symbole {
        display:grid; place-items:center; width:2.6rem; height:2.6rem; font-size:1.25rem;
        border-radius: 13px; background:#DDF8EC; box-shadow:0 6px 18px #071F2266;
      }
      .cnops-identite strong { display:block; font-size:1.12rem; }
      .cnops-identite small { display:block; color:#B5D8CD; font-size:.75rem; }
      .st-key-navigation_cnops button {
        min-height:2.75rem; justify-content:flex-start; border-radius:12px; padding-inline:.85rem;
        border:1px solid #B5D8CD33; background:#FFFFFF0A; color:#E7F5F2;
      }
      .st-key-navigation_cnops button:hover,
      .st-key-navigation_cnops button:focus-visible { border-color:#A3EACE; background:#FFFFFF20; }
      .st-key-navigation_cnops button[data-testid="stBaseButton-primary"] {
        background:#DDF8EC; border-color:#DDF8EC; box-shadow:inset 4px 0 #34C28D;
      }
      .st-key-navigation_cnops button[data-testid="stBaseButton-primary"] p { color:#13443C; }
      .cnops-hero {
        background: linear-gradient(115deg, #075844, #113C75);
        border: 1px solid #FFFFFF22; border-radius: 18px;
        padding: clamp(1.35rem, 3.2vw, 2.8rem); color: #FFFFFF;
        box-shadow: var(--cnops-ombre);
      }
      .cnops-hero-titre {
        color: #FFFFFF; font: 800 clamp(1.75rem, 3.4vw, 3.2rem)/1.1 Inter, sans-serif;
        letter-spacing: -.035em; max-width: 24ch; margin: .65rem 0 0;
      }
      .cnops-hero .cnops-hero-description {
        color: #E4F4F1; margin: .8rem 0 0; font-size: .95rem;
      }
      .cnops-hero-badge {
        display: inline-block; background: #FFFFFF15; border: 1px solid #FFFFFF50;
        border-radius: 999px; padding: .35rem .7rem; font-size: .75rem; font-weight: 600;
      }
      .cnops-attente {
        display: grid; place-content: center; min-height: 9rem; text-align: center;
        background: #FFFFFF; border: 1px dashed #B6D2CC; border-radius: 16px;
        padding: 1.2rem; box-shadow: var(--cnops-ombre);
      }
      .cnops-attente p { color: var(--cnops-muet); margin: .4rem 0 0; }
      .cnops-carte, .cnops-resultat, div[data-testid="stForm"],
      [data-testid="stPlotlyChart"], [data-testid="stDataFrame"] {
        background: white; border: 1px solid var(--cnops-bord); border-radius: 16px;
        box-shadow: var(--cnops-ombre);
      }
      .cnops-carte { padding: 1.2rem 1.15rem; height: 100%; transition: transform .18s, box-shadow .18s; }
      .cnops-carte:hover { transform: translateY(-2px); box-shadow: 0 8px 24px rgba(15,42,46,.10); }
      .cnops-icone {
        display: grid; place-items: center; width: 2.35rem; height: 2.35rem;
        border-radius: 11px; background: #DCF5ED; color: #087459; font-weight: 800;
      }
      [data-testid="stColumn"]:nth-child(even) .cnops-icone { background: #E8F0FF; color: var(--cnops-bleu); }
      .cnops-kpi-valeur { font-size: clamp(1.35rem, 2.1vw, 2.15rem); font-weight: 800; margin-top: .65rem; letter-spacing: -.045em; }
      .cnops-kpi-titre { color: var(--cnops-muet); font-size: .86rem; font-weight: 600; }
      .cnops-note { color: var(--cnops-muet); font-size: .77rem; }
      .cnops-note:empty { display: none; }
      .cnops-note:not(:empty) { margin-top: .6rem; }
      [data-testid="stMain"] :is(h2,h3) { color: var(--cnops-texte); letter-spacing: -.025em; }
      [data-testid="stMain"] :is(h2,h3)::before {
        content: ""; display: inline-block; width: .23rem; height: .82em;
        background: var(--cnops-vert); border-radius: 4px; margin-right: .65rem; vertical-align: -.04em;
      }
      div[data-testid="stForm"] { padding: clamp(1rem, 2.6vw, 2rem); }
      [data-testid="stPlotlyChart"], [data-testid="stDataFrame"] { overflow: hidden; }
      [data-testid="stProgress"] [data-baseweb="progress-bar"] > div > div,
      [data-testid="stProgress"] [role="progressbar"] > div > div {
        background: linear-gradient(90deg, var(--cnops-vert), var(--cnops-bleu));
      }
      .cnops-badge { display: inline-block; border-radius: 999px; padding: .35rem .75rem; font-size: .8rem; font-weight: 700; }
      .cnops-badge.neutre { background: #E9F1EF; color: #375B5A; }
      .cnops-badge.bleu { background: #E8F0FF; color: #1849AC; }
      .cnops-badge.vert { background: #DCF5ED; color: #087459; }
      .cnops-badge.rouge { background: #FDECE7; color: #A83619; }
      .st-key-exemples_ppv button {
        border-radius: 999px; background: #E8F8F2; color: #085D48; border-color: #C7EADD;
        padding: .35rem 1rem;
      }
      .st-key-exemples_ppv button:hover { background: #D7F3E8; border-color: var(--cnops-vert); }
      .cnops-resultat {
        text-align: center; padding: 2rem 1rem; background: linear-gradient(165deg, #FFFFFF, #E6F8F1);
        animation: cnops-apparition .4s ease-out both;
      }
      .cnops-prix { font-size: clamp(3rem, 8vw, 6.5rem); font-weight: 800; line-height: 1.1; color: #087459; letter-spacing: -.065em; }
      .cnops-prix span { font-size: .36em; letter-spacing: 0; }
      .cnops-resultat p { color: var(--cnops-muet); margin: .6rem 0 0; }
      @keyframes cnops-apparition { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: translateY(0); } }
      @media (prefers-reduced-motion: reduce) {
        .cnops-carte, .cnops-resultat { animation: none; transition: none; }
        .cnops-carte:hover { transform: none; }
      }
    </style>
    <div class="cnops-hero">
      <div class="cnops-hero-badge">Données historiques 2014 · Apache Spark</div>
      <div class="cnops-hero-titre" role="heading" aria-level="1">Prix public de vente des médicaments</div>
      <p class="cnops-hero-description">Explore le référentiel CNOPS et estime le prix public de vente d’un médicament.</p>
    </div>
    """, unsafe_allow_html=True)
    with st.sidebar:
        st.markdown(
            '<div class="cnops-identite"><span class="cnops-symbole" aria-hidden="true">💊</span>'
            '<div><strong>CNOPS</strong><small>Référentiel des médicaments · 2014</small></div></div>',
            unsafe_allow_html=True,
        )
        page = st.session_state.setdefault("page_cnops", next(iter(PAGES)))
        with st.container(key="navigation_cnops"):
            for titre in PAGES:
                st.button(
                    titre, key=f"nav_{titre}", type="primary" if titre == page else "secondary",
                    use_container_width=True, on_click=changer_page, args=(titre,),
                )
    st.header(page)
    PAGES[page]()


if __name__ == "__main__":
    main()
