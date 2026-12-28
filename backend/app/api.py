"""API de DataHub. Lancement : python -m app"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import exploration
from .config import ConfigError, entrepot, message_sur
from .connexions import (
    CONNECTEURS, Saisie, en_source, enregistrer_connexion, essayer, lire_connexions, preparer, secrets_de, structure, supprimer_connexion, toutes_sources,
)
from .exemple import RECETTES, SELECTION
from .extraction import nom_brut, supprimer_copies_inutiles
from .modele import journal
from .EDA import Recette, apercu, enregistrer_recette, lire_recettes, supprimer_recette, verifier_recette
from .selections import TableChoisie, enregistrer_selection, lire_selection, verifier_selection
from .sync import DejaEnCours, prendre_verrou, synchroniser

app = FastAPI(title="DataHub", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)


@app.middleware("http")
async def refuser_autres_sites(requete: Request, suite):
    """Empêche un autre site ouvert dans le navigateur de modifier DataHub : il ne peut pas envoyer cet en-tête."""
    if requete.method not in ("GET", "HEAD") and "x-datahub" not in requete.headers:
        return JSONResponse({"detail": "En-tête X-DataHub manquant."}, status_code=403)
    return await suite(requete)


# L'API n'a pas encore de connexion utilisateur : elle ne répond que sur la machine locale.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.exception_handler(ConfigError)
def erreur_config(_, erreur: Exception):
    return JSONResponse({"detail": str(erreur)}, status_code=400)


@app.exception_handler(DBAPIError)
def erreur_base(_, erreur: Exception):
    return JSONResponse({"detail": message_sur(erreur)}, status_code=503)


@app.exception_handler(DejaEnCours)
def erreur_verrou(_, erreur: Exception):
    return JSONResponse({"detail": f"{erreur} Réessayez quand elle sera terminée."}, status_code=409)


@app.exception_handler(RequestValidationError)
def erreur_saisie(_, erreur: RequestValidationError):
    premiere = erreur.errors()[0]
    if premiere["type"] == "string_pattern_mismatch":
        detail = f"Nom invalide : « {premiere['input']} ». Utilisez des minuscules, des chiffres et _, en commençant par une lettre."
    else:
        detail = f"Saisie incomplète ({' > '.join(str(p) for p in premiere['loc'][1:])})."
    return JSONResponse({"detail": detail}, status_code=422)


@contextmanager
def lecture():
    with entrepot().connect() as connexion:
        yield connexion


@contextmanager
def ecriture():
    """Écriture protégée : pas de changement de réglages pendant une synchronisation."""
    verrou = prendre_verrou()
    try:
        with entrepot().begin() as connexion:
            yield connexion
    finally:
        verrou.release()


def _source(nom: str) -> dict:
    with lecture() as dwh:
        source = next((s for s in toutes_sources(dwh) if s["nom"] == nom), None)
    if source is None:
        raise HTTPException(404, "Cette source n'existe pas.")
    return source


def _tables(source: dict) -> list[dict]:
    tables, _, erreur = structure(source)
    if erreur:
        raise ConfigError(f"{source['libelle']} : {erreur}")
    return tables


@app.get("/api/sources")
def sources(actualiser: bool = False):
    with lecture() as dwh:
        choix = lire_selection(dwh)
        liste = toutes_sources(dwh)
    with ThreadPoolExecutor(8) as taches:
        structures = list(taches.map(lambda s: structure(s, actualiser), liste))
    return [
        {
            "nom": s["nom"], "libelle": s["libelle"], "type": s["type"], "modifiable": s["modifiable"],
            "tables": tables, "remarques": remarques, "erreur": erreur, "selection": list(choix.get(s["nom"], {}).values()),
        }
        for s, (tables, remarques, erreur) in zip(liste, structures)
    ]


@app.put("/api/sources/{nom}/selection", status_code=204)
def choisir_tables(nom: str, tables: list[TableChoisie]):
    source = _source(nom)
    if tables:
        verifier_selection(tables, _tables(source))
    with ecriture() as dwh:
        enregistrer_selection(nom, tables, dwh)
        choix = lire_selection(dwh)
        for recette in lire_recettes(dwh):
            verifier_recette(recette, choix)


@app.get("/api/connecteurs")
def connecteurs():
    return CONNECTEURS


@app.get("/api/connexions/{nom}")
def voir_connexion(nom: str):
    """Coordonnées d'une source, sans ses mots de passe."""
    with lecture() as dwh:
        c = next((c for c in lire_connexions(dwh) if c["nom"] == nom), None)
    if c is None:
        raise HTTPException(404, "Cette source n'existe pas ou se règle dans le fichier sources.yml.")
    secrets = secrets_de(c["connecteur"], c["champs"])
    return {
        "nom": nom, "libelle": c["libelle"], "connecteur": c["connecteur"],
        "champs": {k: v for k, v in c["champs"].items() if k not in secrets}, "secrets_enregistres": list(secrets),
    }


def _essai(saisie: Saisie, nom: str | None) -> tuple[list[dict], list[str]]:
    with lecture() as dwh:
        interne, champs = preparer(saisie, nom, dwh)
    return essayer(en_source(interne, saisie.libelle, saisie.connecteur, champs), list(secrets_de(saisie.connecteur, champs).values()))


@app.post("/api/connexions/essai")
def essayer_connexion(saisie: Saisie, nom: str | None = None):
    tables, remarques = _essai(saisie, nom)
    return {"tables": [t["nom"] for t in tables], "remarques": remarques}


@app.post("/api/connexions", status_code=201)
def ajouter_connexion(saisie: Saisie):
    _essai(saisie, None)
    with ecriture() as dwh:
        nom, champs = preparer(saisie, None, dwh)
        enregistrer_connexion(nom, saisie, champs, dwh)
    return {"nom": nom}


@app.put("/api/connexions/{nom}")
def modifier_connexion(nom: str, saisie: Saisie):
    _essai(saisie, nom)
    with ecriture() as dwh:
        enregistrer_connexion(nom, saisie, preparer(saisie, nom, dwh)[1], dwh)
    return {"nom": nom}


@app.delete("/api/connexions/{nom}", status_code=204)
def retirer_connexion(nom: str):
    """Oublie une source, son mot de passe et les copies de ses tables. La source elle-même n'est pas touchée."""
    with ecriture() as dwh:
        supprimer_connexion(nom, dwh)
        enregistrer_selection(nom, [], dwh)
        choix = lire_selection(dwh)
        for recette in lire_recettes(dwh):
            verifier_recette(recette, choix)
        supprimer_copies_inutiles({nom_brut(s, t) for s, tables in choix.items() for t in tables}, dwh)


@app.get("/api/recettes")
def recettes():
    with lecture() as dwh:
        return lire_recettes(dwh)


@app.post("/api/recettes/apercu")
def voir_apercu(recette: Recette):
    with lecture() as dwh:
        verifier_recette(recette, lire_selection(dwh))
        return apercu(recette, dwh)


@app.put("/api/recettes/{nom}", status_code=204)
def enregistrer(nom: str, recette: Recette, creation: bool = False):
    if recette.nom != nom:
        raise HTTPException(400, "Le nom de la table ne correspond pas à l'adresse.")
    with ecriture() as dwh:
        if creation and any(r.nom == nom for r in lire_recettes(dwh)):
            raise ConfigError(f"Une table nommée {nom} existe déjà.")
        verifier_recette(recette, lire_selection(dwh))
        enregistrer_recette(recette, dwh)


@app.delete("/api/recettes/{nom}", status_code=204)
def supprimer(nom: str):
    with ecriture() as dwh:
        supprimer_recette(nom, dwh)


@app.post("/api/exemple", status_code=204)
def charger_exemple():
    """Installe l'exemple Ventes, seulement si rien n'a encore été choisi ni construit."""
    with lecture() as dwh:
        connues = {s["nom"]: s for s in toutes_sources(dwh)}
    if not set(SELECTION) <= set(connues):
        raise ConfigError("L'exemple a besoin des sources de démonstration.")
    for nom, tables in SELECTION.items():
        verifier_selection(tables, _tables(connues[nom]))
    with ecriture() as dwh:
        if lire_selection(dwh) or lire_recettes(dwh):
            raise ConfigError("L'exemple ne peut être chargé que dans un entrepôt vide.")
        for nom, tables in SELECTION.items():
            enregistrer_selection(nom, tables, dwh)
        for recette in RECETTES:
            enregistrer_recette(recette, dwh)


@app.get("/api/syncs")
def syncs():
    with lecture() as dwh:
        lignes = dwh.execute(select(journal).order_by(journal.c.id.desc()).limit(20)).mappings().all()
    resultat = []
    for ligne in lignes:
        detail = json.loads(ligne["detail"] or "{}")
        resultat.append({
            **ligne,
            "debut": ligne["debut"].replace(tzinfo=UTC),
            "fin": ligne["fin"] and ligne["fin"].replace(tzinfo=UTC),
            "detail": {"lignes": detail.get("lignes", {}), "tables": detail.get("tables", {})},
        })
    return resultat


@app.post("/api/syncs", status_code=202)
def lancer(mode: Literal["nouveautes", "complet", "construction"] = "nouveautes"):
    entrepot()
    verrou = prendre_verrou()
    threading.Thread(target=synchroniser, args=(mode, verrou)).start()
    return {"statut": "en_cours"}


@app.get("/api/entrepot")
def tables_construites():
    with lecture() as dwh:
        return exploration.lister(dwh)


@app.get("/api/entrepot/{nom}/lignes")
def lignes(nom: str, debut: int = Query(0, ge=0), nombre: int = Query(10, ge=1, le=100)):
    with lecture() as dwh:
        return exploration.lire_lignes(nom, debut, nombre, dwh)


@app.get("/api/entrepot/{nom}/graphique")
def graphique(nom: str, axe: str, mesure: str | None = None, serie: str | None = None):
    with lecture() as dwh:
        return exploration.graphique(nom, axe, mesure, serie, dwh)
