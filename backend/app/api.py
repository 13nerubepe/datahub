"""API de DataHub. Lancement : python -m app"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import exploration, securite
from .assistant import Demande, Reglages, enregistrer_reglages, lire_reglages, preparer_contexte, proposer
from .config import RACINE, ConfigError, entrepot, message_sur
from .connexions import (
    CONNECTEURS, Saisie, en_source, enregistrer_connexion, essayer, lire_connexions, preparer, secrets_de, structure, supprimer_connexion, toutes_sources,
)
from .exemple import RECETTES, SELECTION
from .extraction import nom_brut, supprimer_copies_inutiles
from .modele import journal
from .EDA import Recette, apercu, enregistrer_recette, essai_a_blanc, lire_recettes, supprimer_recette, verifier_toutes
from .selections import TableChoisie, enregistrer_selection, lire_selection, verifier_selection
from .sync import DejaEnCours, prendre_verrou, synchroniser

app = FastAPI(title="DataHub", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)


@app.middleware("http")
async def refuser_autres_sites(requete: Request, suite):
    """Empêche un autre site ouvert dans le navigateur de modifier DataHub : il ne peut pas envoyer cet en-tête."""
    if requete.method not in ("GET", "HEAD") and "x-datahub" not in requete.headers:
        return JSONResponse({"detail": "En-tête X-DataHub manquant."}, status_code=403)
    return await suite(requete)


@app.middleware("http")
async def exiger_connexion(requete: Request, suite):
    """En ligne, toute l'API demande une session. Seules la page de connexion et la sonde de l'hébergeur sont libres."""
    chemin = requete.url.path
    protegee = securite.en_ligne() and chemin.startswith("/api") and chemin not in securite.LIBRES
    if protegee and not securite.session_valide(requete.cookies.get(securite.COOKIE)):
        reponse = JSONResponse({"detail": "Connectez-vous pour continuer."}, status_code=401)
    else:
        reponse = await suite(requete)
    reponse.headers.update(securite.EN_TETES)
    if chemin.startswith("/api"):
        reponse.headers["Cache-Control"] = "no-store"
    if securite.en_ligne():
        reponse.headers["Strict-Transport-Security"] = "max-age=31536000"
    return reponse


class HotesAutorises(TrustedHostMiddleware):
    """La sonde de l'hébergeur peut appeler le serveur par son adresse interne. Elle ne révèle rien."""

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/api/sante":
            await self.app(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)


# Sur un ordinateur personnel, l'API ne répond qu'à cet ordinateur.
app.add_middleware(HotesAutorises, allowed_hosts=securite.hotes_autorises())


class MotDePasse(BaseModel):
    mot_de_passe: str = Field(max_length=200)


@app.get("/api/sante")
def sante():
    return {"statut": "ok"}


@app.get("/api/session")
def voir_session(requete: Request):
    return {"en_ligne": securite.en_ligne(), "connecte": not securite.en_ligne() or securite.session_valide(requete.cookies.get(securite.COOKIE))}


@app.post("/api/session")
def se_connecter(saisie: MotDePasse):
    if not securite.en_ligne():
        raise HTTPException(400, "La connexion n'est utile que lorsque DataHub est en ligne.")
    if not securite.verifier_mot_de_passe(saisie.mot_de_passe):
        raise HTTPException(401, "Mot de passe incorrect.")
    reponse = JSONResponse({"en_ligne": True, "connecte": True})
    reponse.set_cookie(securite.COOKIE, securite.creer_session(), max_age=securite.DUREE_SESSION, httponly=True, secure=True, samesite="strict", path="/api")
    return reponse


@app.delete("/api/session")
def se_deconnecter():
    reponse = JSONResponse({"en_ligne": securite.en_ligne(), "connecte": False})
    reponse.delete_cookie(securite.COOKIE, path="/api", httponly=True, secure=True, samesite="strict")
    return reponse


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
        verifier_toutes(lire_recettes(dwh), choix)


@app.get("/api/connecteurs")
def connecteurs():
    # En ligne, un « dossier de cet ordinateur » serait celui du serveur.
    return [c for c in CONNECTEURS if not (c["type"] == "dossier" and securite.en_ligne())]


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
        verifier_toutes(lire_recettes(dwh), choix)
        supprimer_copies_inutiles({nom_brut(s, t) for s, tables in choix.items() for t in tables}, dwh)


@app.get("/api/recettes")
def recettes():
    with lecture() as dwh:
        return lire_recettes(dwh)


def _ajouter_recettes(nouvelles: list[Recette], dwh) -> None:
    for recette in nouvelles:
        enregistrer_recette(recette, dwh)
    verifier_toutes(lire_recettes(dwh), lire_selection(dwh))


@app.post("/api/recettes/apercu")
def voir_apercu(recette: Recette):
    with lecture() as dwh:
        autres = [r for r in lire_recettes(dwh) if r.niveau == "silver" and r.nom != recette.nom]
        verifier_toutes([*(autres if recette.niveau == "gold" else []), recette], lire_selection(dwh))
        return apercu(recette, dwh)


@app.put("/api/recettes", status_code=204)
def enregistrer_lot(recettes: list[Recette]):
    """Enregistre ensemble plusieurs tables, par exemple une proposition validée de l'assistant."""
    with ecriture() as dwh:
        _ajouter_recettes(recettes, dwh)


@app.put("/api/recettes/{nom}", status_code=204)
def enregistrer(nom: str, recette: Recette, creation: bool = False):
    if recette.nom != nom:
        raise HTTPException(400, "Le nom de la table ne correspond pas à l'adresse.")
    with ecriture() as dwh:
        if creation and any(r.nom == nom for r in lire_recettes(dwh)):
            raise ConfigError(f"Une table nommée {nom} existe déjà.")
        _ajouter_recettes([recette], dwh)


@app.delete("/api/recettes/{nom}", status_code=204)
def supprimer(nom: str):
    with ecriture() as dwh:
        supprimer_recette(nom, dwh)
        verifier_toutes(lire_recettes(dwh), lire_selection(dwh))


@app.get("/api/assistant")
def voir_assistant():
    with lecture() as dwh:
        reglages = lire_reglages(dwh)
    return {"adresse": reglages.adresse, "modele": reglages.modele, "cle_enregistree": bool(reglages.cle)} if reglages else None


@app.put("/api/assistant", status_code=204)
def regler_assistant(reglages: Reglages):
    with ecriture() as dwh:
        enregistrer_reglages(reglages, dwh)


@app.post("/api/assistant/propositions")
def demander_propositions(demande: Demande):
    """L'IA propose, DataHub vérifie. Rien n'est enregistré : c'est l'utilisateur qui valide ensuite."""
    with lecture() as dwh:
        reglages, contexte = lire_reglages(dwh), preparer_contexte(demande, dwh)
    if reglages is None:
        raise ConfigError("Réglez d'abord l'assistant : adresse et modèle.")

    def verifier(nouvelles: list[Recette]) -> dict[str, dict]:
        verrou = prendre_verrou()
        try:
            with entrepot().connect() as dwh, dwh.begin() as transaction:
                noms = {r.nom for r in nouvelles}
                ensemble = [*(r for r in lire_recettes(dwh) if r.nom not in noms), *nouvelles]
                verifier_toutes(ensemble, lire_selection(dwh))
                utiles = {o.table for r in nouvelles for o in r.origines} | {j.table for r in nouvelles for o in r.origines for j in o.jointures}
                try:
                    return essai_a_blanc([r for r in ensemble if r.nom in noms or f"silver/{r.nom}" in utiles and r.niveau == "silver"], dwh)
                finally:
                    transaction.rollback()
        finally:
            verrou.release()

    return proposer(demande, contexte, reglages, verifier)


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


# --- Interface web, quand elle a été construite (npm run build) -------------------------------------

INTERFACE = RACINE.parent / "dist" / "datahub" / "browser"


@app.get("/{chemin:path}", include_in_schema=False)
def interface(chemin: str):
    if chemin == "api" or chemin.startswith("api/"):
        raise HTTPException(404, "Cette adresse n'existe pas.")
    fichier = (INTERFACE / chemin).resolve()
    if chemin and fichier.is_relative_to(INTERFACE.resolve()) and fichier.is_file():
        # Les fichiers d'Angular portent une empreinte dans leur nom : ils ne changent jamais.
        duree = "public, max-age=31536000, immutable" if fichier.suffix in (".js", ".css") else "public, max-age=3600"
        return FileResponse(fichier, headers={"Cache-Control": duree})
    if not (INTERFACE / "index.html").is_file():
        raise HTTPException(404, "L'interface n'est pas construite. Sur votre ordinateur, ouvrez http://localhost:4200")
    return FileResponse(INTERFACE / "index.html", headers={"Cache-Control": "no-cache"})
