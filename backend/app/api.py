"""API de DataHub. Lancement : python -m app"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import copy_context
from datetime import date, UTC
from typing import Literal
from urllib.parse import quote

from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.exc import DBAPIError
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import bord, comptes, exploration, export, fichiers, gestion, metiers, pilotage, planification, plateforme, questions, retrait, script_sql, securite
from .assistant import Demande, Reglages, enregistrer_reglages, lire_reglages, preparer_contexte, proposer
from .comptes import Utilisateur
from .config import RACINE, ConfigError, dans_espace, entrepot, message_sur
from .connexions import (
    CONNECTEURS, Saisie, en_source, enregistrer_connexion, essayer, lire_connexions, preparer, secrets_de, structure, toutes_sources,
)
from .exemple import RECETTES, SELECTION
from .extraction import nom_brut, supprimer_copies_inutiles
from .modele import fichier, journal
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


def _connecte(requete: Request) -> Utilisateur | None:
    session = securite.lire_session(requete.cookies.get(securite.COOKIE))
    return comptes.lire_utilisateur(*session) if session else None


def _concepteur(requete: Request) -> plateforme.Concepteur | None:
    session = securite.lire_session(requete.cookies.get(securite.COOKIE_PLATEFORME))
    return plateforme.lire_concepteur(*session) if session else None


# Ce qui est écrit dans le journal d'activité, une fois l'action réussie. Le détail vient du nom dans l'adresse.
ACTIONS = {
    ("PUT", "/api/sources/{nom}/selection"): "a choisi les tables à copier dans la source {nom}",
    ("POST", "/api/connexions"): "a ajouté une source",
    ("PUT", "/api/connexions/{nom}"): "a modifié la source {nom}",
    ("DELETE", "/api/sources/{nom}"): "a retiré la source {nom}",
    ("DELETE", "/api/sources-retirees"): "a remis les sources d'exemple",
    ("DELETE", "/api/connexions/{nom}"): "a retiré la source {nom}",
    ("PUT", "/api/fichiers"): "a envoyé le fichier {nom}",
    ("DELETE", "/api/fichiers"): "a retiré le fichier {nom}",
    ("PUT", "/api/modeles/{nom}"): "a préparé les rapports « {nom} »",
    ("DELETE", "/api/modeles/{nom}"): "a supprimé les rapports « {nom} »",
    ("PUT", "/api/recettes"): "a validé des tables proposées par l'assistant",
    ("PUT", "/api/recettes/{nom}"): "a enregistré la table {nom}",
    ("DELETE", "/api/recettes/{nom}"): "a supprimé la table {nom}",
    ("PUT", "/api/assistant"): "a réglé l'assistant IA",
    ("POST", "/api/exemple"): "a chargé l'exemple de ventes",
    ("POST", "/api/syncs"): "a lancé une copie ou une construction",
    ("POST", "/api/decisions"): "a noté une décision",
    ("PUT", "/api/decisions/{nom}"): "a modifié une décision",
    ("DELETE", "/api/decisions/{nom}"): "a supprimé une décision",
    ("PUT", "/api/decisions/objectifs/{sujet}/{mesure}"): "a changé un objectif",
    ("PUT", "/api/planification"): "a réglé la mise à jour automatique",
    ("PUT", "/api/structure"): "a modifié les renseignements de la structure",
    ("PUT", "/api/moi/mot-de-passe"): "a changé son mot de passe",
}


def _journaliser(requete: Request, u: Utilisateur) -> None:
    route = getattr(requete.scope.get("route"), "path", None)
    action = getattr(requete.state, "action", None) or ACTIONS.get((requete.method, route))
    if action:
        nom = requete.path_params.get("nom") or requete.query_params.get("nom", "")
        gestion.noter(u.structure_id, u.nom, action.replace("{nom}", nom[:120]))


@app.middleware("http")
async def exiger_connexion(requete: Request, suite):
    """Toute l'API demande une session, et chaque requête est enfermée dans l'entrepôt de sa structure."""
    chemin = requete.url.path
    if not chemin.startswith("/api") or securite.libre(chemin) or chemin in securite.PLATEFORME_LIBRES:
        reponse = await suite(requete)
    elif chemin == securite.PLATEFORME or chemin.startswith(f"{securite.PLATEFORME}/"):
        try:
            concepteur = await run_in_threadpool(_concepteur, requete)
        except (DBAPIError, ConfigError) as erreur:
            reponse = JSONResponse({"detail": message_sur(erreur)}, status_code=503)
        else:
            requete.state.concepteur = concepteur
            reponse = await suite(requete) if concepteur else JSONResponse({"detail": "Connectez-vous à l'administration."}, status_code=401)
    else:
        try:
            utilisateur = await run_in_threadpool(_connecte, requete)
        except (DBAPIError, ConfigError) as erreur:
            utilisateur, reponse = None, JSONResponse({"detail": message_sur(erreur)}, status_code=503)
        else:
            if utilisateur is None:
                reponse = JSONResponse({"detail": "Connectez-vous pour continuer."}, status_code=401)
            elif utilisateur.statut != "active" and not chemin.startswith("/api/moi"):
                reponse = JSONResponse({"detail": "L'espace de votre structure n'est pas ouvert pour le moment."}, status_code=403)
            elif not securite.autorise(utilisateur.role, requete.method, chemin):
                reponse = JSONResponse({"detail": "Votre rôle ne permet pas cette action. Demandez au responsable de votre structure."}, status_code=403)
            else:
                requete.state.utilisateur = utilisateur
                with dans_espace(utilisateur.espace):
                    reponse = await suite(requete)
                if reponse.status_code < 400 and requete.method not in ("GET", "HEAD"):
                    await run_in_threadpool(_journaliser, requete, utilisateur)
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


@app.get("/api/sante")
def sante():
    return {"statut": "ok"}


# --- Comptes --------------------------------------------------------------------------------------


class Identifiants(BaseModel):
    email: str = Field(max_length=200)
    mot_de_passe: str = Field(max_length=200)


class NouveauMotDePasse(BaseModel):
    ancien: str = Field(max_length=200)
    nouveau: str = Field(max_length=200)


class Confirmation(BaseModel):
    mot_de_passe: str = Field(max_length=200)


class NouvelleInvitation(BaseModel):
    pour: str = Field(min_length=1, max_length=200)
    role: comptes.Role


class NouveauRole(BaseModel):
    role: comptes.Role


# À augmenter ici et dans session.service.ts quand l'interface a besoin d'un serveur plus récent.
VERSION = 6


def _session(u: Utilisateur | None) -> dict:
    base = {"version": VERSION, "en_ligne": securite.en_ligne(), "inscriptions": securite.inscriptions_ouvertes() and gestion.lire_reglages().inscriptions, "connecte": u is not None}
    if u is None:
        return base
    s, suivi, reglages = comptes.lire_structure(u.structure_id), gestion.lire_suivi(u.structure_id), gestion.lire_reglages()
    return base | {
        "statut": suivi.statut, "motif": suivi.motif, "annonce": reglages.annonce, "contact": reglages.contact,
        "utilisateur": {"id": u.id, "nom": u.nom, "email": u.email, "role": u.role},
        "structure": {k: s[k] for k in ("nom", "secteur", "secteur_libelle", "precision", "ville", "pays", "logo")} | {"espace": u.espace},
    }


def _ouvrir(u: Utilisateur, code: int = 200) -> JSONResponse:
    reponse = JSONResponse(_session(u), status_code=code)
    reponse.set_cookie(
        securite.COOKIE, securite.creer_session(u.id, u.version), max_age=securite.DUREE_SESSION, httponly=True, secure=securite.en_ligne(), samesite="strict", path="/api",
    )
    return reponse


def _moi(requete: Request) -> Utilisateur:
    return requete.state.utilisateur


@app.get("/api/session")
def voir_session(requete: Request):
    return _session(_connecte(requete))


@app.post("/api/session")
def se_connecter(saisie: Identifiants):
    utilisateur = comptes.se_connecter(saisie.email, saisie.mot_de_passe)
    if utilisateur is None:
        raise HTTPException(401, "Adresse email ou mot de passe incorrect.")
    gestion.noter(utilisateur.structure_id, utilisateur.nom, "s'est connecté")
    return _ouvrir(utilisateur)


@app.delete("/api/session")
def se_deconnecter():
    reponse = JSONResponse(_session(None))
    reponse.delete_cookie(securite.COOKIE, path="/api", httponly=True, secure=securite.en_ligne(), samesite="strict")
    return reponse


@app.get("/api/secteurs")
def secteurs():
    """Liste déroulante des métiers, avec les rapports préparés pour chacun."""
    return [{**{k: s[k] for k in ("id", "libelle", "groupe")}, "fiches": [metiers.fiche(f)["titre"] for f in s["fiches"]]} for s in metiers.secteurs()]


@app.post("/api/inscription", status_code=201)
def inscrire(saisie: comptes.Inscription):
    u = comptes.inscrire(saisie)
    gestion.noter(u.structure_id, u.nom, "a créé l'espace de la structure")
    return _ouvrir(u, 201)


@app.get("/api/invitations/{secret}")
def voir_invitation(secret: str):
    return comptes.lire_invitation(secret)


@app.post("/api/invitations/{secret}", status_code=201)
def accepter_invitation(secret: str, personne: comptes.Personne):
    u = comptes.accepter(secret, personne)
    gestion.noter(u.structure_id, u.nom, f"a rejoint la structure comme {u.role}")
    return _ouvrir(u, 201)


class NouveauSecret(BaseModel):
    nouveau: str = Field(max_length=200)


@app.get("/api/liens/{secret}")
def voir_lien(secret: str):
    ligne = comptes.lire_lien(secret)
    return {"nom": ligne.nom, "email": ligne.email}


@app.post("/api/liens/{secret}")
def utiliser_lien(secret: str, saisie: NouveauSecret):
    u = comptes.utiliser_lien(secret, saisie.nouveau)
    gestion.noter(u.structure_id, u.nom, "a choisi un nouveau mot de passe avec un lien")
    return _ouvrir(u)


@app.put("/api/moi/mot-de-passe")
def changer_mot_de_passe(saisie: NouveauMotDePasse, requete: Request):
    return _ouvrir(comptes.changer_mot_de_passe(_moi(requete), saisie.ancien, saisie.nouveau))


@app.get("/api/structure")
def voir_structure(requete: Request):
    return comptes.lire_structure(_moi(requete).structure_id)


@app.put("/api/structure", status_code=204)
def modifier_structure(saisie: comptes.Structure, requete: Request):
    comptes.modifier_structure(_moi(requete).structure_id, saisie)


@app.post("/api/structure/suppression")
def supprimer_structure(saisie: Confirmation, requete: Request):
    verrou = prendre_verrou()
    try:
        comptes.supprimer_structure(_moi(requete), saisie.mot_de_passe)
    finally:
        verrou.release()
    return se_deconnecter()


@app.get("/api/membres")
def membres(requete: Request):
    return comptes.lister_membres(_moi(requete).structure_id)


@app.put("/api/membres/{nom}", status_code=204)
def changer_role(nom: str, saisie: NouveauRole, requete: Request):
    qui = comptes.changer_role(_moi(requete).structure_id, nom, saisie.role)
    requete.state.action = f"a donné le rôle {saisie.role} à {qui}"


@app.delete("/api/membres/{nom}", status_code=204)
def retirer_membre(nom: str, requete: Request):
    requete.state.action = f"a retiré le membre {comptes.retirer_membre(_moi(requete).structure_id, nom)}"


@app.post("/api/membres/invitations", status_code=201)
def inviter(saisie: NouvelleInvitation, requete: Request):
    secret = comptes.inviter(_moi(requete).structure_id, saisie.pour, saisie.role)
    requete.state.action = f"a invité {saisie.pour} comme {saisie.role}"
    return {"secret": secret}


@app.delete("/api/membres/invitations/{nom}", status_code=204)
def annuler_invitation(nom: str, requete: Request):
    comptes.annuler_invitation(_moi(requete).structure_id, nom)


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


@app.get("/api/sources/{nom}/dependances")
def voir_dependances(nom: str, fichier: str | None = None):
    """Tables qui disparaîtraient avec cette source, ou avec ce fichier envoyé."""
    with lecture() as dwh:
        return [{"nom": r.nom, "niveau": r.niveau} for r in retrait.dependances(nom, fichier, dwh)]


@app.delete("/api/sources/{nom}", status_code=204)
@app.delete("/api/connexions/{nom}", status_code=204)
def retirer_source(nom: str, avec_tables: bool = False):
    """Oublie une source, son mot de passe et les copies de ses tables. La source elle-même n'est pas touchée."""
    with ecriture() as dwh:
        retrait.retirer(nom, None, avec_tables, dwh)


@app.get("/api/sources-retirees")
def sources_retirees():
    with lecture() as dwh:
        return retrait.retirees(dwh)


@app.delete("/api/sources-retirees", status_code=204)
def remettre_sources():
    with ecriture() as dwh:
        retrait.remettre(dwh)


class Blocage(BaseModel):
    bloque: bool


@app.put("/api/membres/{nom}/acces", status_code=204)
def bloquer_membre(nom: str, saisie: Blocage, requete: Request):
    qui = comptes.bloquer_membre(_moi(requete).structure_id, nom, saisie.bloque)
    requete.state.action = f"a {'suspendu' if saisie.bloque else 'rétabli'} l'accès de {qui}"


@app.post("/api/membres/{nom}/lien", status_code=201)
def lien_membre(nom: str, requete: Request):
    qui, secret = comptes.creer_lien(_moi(requete).structure_id, nom)
    requete.state.action = f"a créé un lien de nouveau mot de passe pour {qui}"
    return {"secret": secret}


# --- Administration de la structure ---------------------------------------------------------------


@app.get("/api/administration/activite")
def voir_activite(requete: Request, avant: int | None = None):
    return gestion.lire_activite(_moi(requete).structure_id, avant)


@app.get("/api/administration/utilisation")
def voir_utilisation(requete: Request):
    return gestion.utilisation(_moi(requete).structure_id, _moi(requete).espace)


# --- Administration de la plateforme, par son concepteur ---------------------------------------------


class Installation(comptes.Personne):
    code: str = Field(default="", max_length=200)


class Suppression(BaseModel):
    mot_de_passe: str = Field(max_length=200)
    nom: str = Field(max_length=100)


def _session_plateforme(c: plateforme.Concepteur | None) -> dict:
    return {"en_ligne": securite.en_ligne(), "installee": plateforme.installee(), "connecte": c is not None, "nom": c.nom if c else None, "email": c.email if c else None}


def _ouvrir_plateforme(c: plateforme.Concepteur, code: int = 200) -> JSONResponse:
    reponse = JSONResponse(_session_plateforme(c), status_code=code)
    # Le cookie n'est envoyé qu'aux adresses de l'administration.
    reponse.set_cookie(
        securite.COOKIE_PLATEFORME, securite.creer_session(c.id, c.version), max_age=securite.DUREE_SESSION, httponly=True, secure=securite.en_ligne(),
        samesite="strict", path=securite.PLATEFORME,
    )
    return reponse


@app.get("/api/plateforme/session")
def voir_session_plateforme(requete: Request):
    return _session_plateforme(_concepteur(requete))


@app.post("/api/plateforme/session")
def ouvrir_plateforme(saisie: Identifiants):
    c = plateforme.se_connecter(saisie.email, saisie.mot_de_passe)
    if c is None:
        raise HTTPException(401, "Adresse email ou mot de passe incorrect.")
    gestion.noter(gestion.PLATEFORME, c.nom, "s'est connecté à l'administration")
    return _ouvrir_plateforme(c)


@app.delete("/api/plateforme/session")
def fermer_plateforme():
    reponse = JSONResponse(_session_plateforme(None))
    reponse.delete_cookie(securite.COOKIE_PLATEFORME, path=securite.PLATEFORME, httponly=True, secure=securite.en_ligne(), samesite="strict")
    return reponse


@app.post("/api/plateforme/installation", status_code=201)
def installer_plateforme(saisie: Installation):
    c = plateforme.installer(saisie, saisie.code)
    gestion.noter(gestion.PLATEFORME, c.nom, "a créé le compte de l'administration")
    return _ouvrir_plateforme(c, 201)


@app.put("/api/plateforme/mot-de-passe")
def changer_mot_de_passe_plateforme(saisie: NouveauMotDePasse, requete: Request):
    return _ouvrir_plateforme(plateforme.changer_mot_de_passe(requete.state.concepteur, saisie.ancien, saisie.nouveau))


@app.get("/api/plateforme/apercu")
def apercu_plateforme():
    return plateforme.apercu()


@app.get("/api/plateforme/structures")
def structures_plateforme():
    return plateforme.lister()


@app.put("/api/plateforme/structures/{nom}", status_code=204)
def suivre_structure(nom: str, saisie: gestion.Suivi, requete: Request):
    libelle, avant = plateforme.espace_de(nom)[0], gestion.lire_suivi(nom)
    gestion.enregistrer_suivi(nom, saisie)
    if saisie.statut != avant.statut:
        mot = {"active": "activé", "suspendue": "suspendu", "en_attente": "mis en attente"}[saisie.statut]
        gestion.noter(nom, "Administration de la plateforme", f"a {mot} l'espace de la structure")
        gestion.noter(gestion.PLATEFORME, requete.state.concepteur.nom, f"a {mot} l'espace de {libelle}")
    else:
        gestion.noter(gestion.PLATEFORME, requete.state.concepteur.nom, f"a modifié le suivi de {libelle}")


@app.post("/api/plateforme/structures/{nom}/lien/{membre}", status_code=201)
def lien_responsable(nom: str, membre: str, requete: Request):
    qui, secret = comptes.creer_lien(nom, membre)
    # La structure voit toujours ce que l'administration a fait chez elle.
    gestion.noter(nom, "Administration de la plateforme", f"a créé un lien de nouveau mot de passe pour {qui}")
    gestion.noter(gestion.PLATEFORME, requete.state.concepteur.nom, f"a créé un lien de nouveau mot de passe pour {qui}, de {plateforme.espace_de(nom)[0]}")
    return {"secret": secret}


@app.post("/api/plateforme/structures/{nom}/suppression", status_code=204)
def effacer_structure(nom: str, saisie: Suppression, requete: Request):
    libelle, espace = plateforme.espace_de(nom)
    if saisie.nom.strip() != libelle:
        raise ConfigError("Le nom saisi ne correspond pas à la structure.")
    plateforme.verifier(requete.state.concepteur, saisie.mot_de_passe)
    with dans_espace(espace):
        verrou = prendre_verrou()
        try:
            comptes.effacer_structure(nom, espace)
        finally:
            verrou.release()
    gestion.noter(gestion.PLATEFORME, requete.state.concepteur.nom, f"a supprimé la structure {libelle}")


@app.get("/api/plateforme/reglages")
def reglages_plateforme():
    return gestion.lire_reglages()


@app.put("/api/plateforme/reglages", status_code=204)
def regler_plateforme(saisie: gestion.Reglages, requete: Request):
    gestion.enregistrer_reglages(saisie)
    gestion.noter(gestion.PLATEFORME, requete.state.concepteur.nom, "a modifié les réglages de la plateforme")


@app.get("/api/plateforme/activite")
def activite_plateforme(avant: int | None = None):
    return gestion.lire_activite(gestion.PLATEFORME, avant)


# --- Fichiers envoyés -----------------------------------------------------------------------------


@app.get("/api/fichiers")
def voir_fichiers():
    with lecture() as dwh:
        lignes = dwh.execute(select(fichier.c.nom, fichier.c.taille, fichier.c.ajoute_le).order_by(fichier.c.nom)).mappings().all()
    return [{**l, "ajoute_le": l["ajoute_le"].replace(tzinfo=UTC)} for l in lignes]


@app.put("/api/fichiers")
async def envoyer_fichier(requete: Request, nom: str = Query(max_length=300)):
    """Reçoit un fichier et choisit ses colonnes d'office. L'utilisateur peut les changer dans la page Sources."""
    contenu = bytearray()
    async for morceau in requete.stream():
        contenu += morceau
        if len(contenu) > fichiers.MAX_TAILLE:
            raise ConfigError(f"Ce fichier dépasse {fichiers.MAX_TAILLE // 1024 // 1024} Mo.")
    await run_in_threadpool(gestion.verifier_stockage, _moi(requete).structure_id, len(contenu))
    return await run_in_threadpool(_recevoir, nom, bytes(contenu))


def _recevoir(nom: str, contenu: bytes) -> dict:
    with ecriture() as dwh:
        propre = fichiers.recevoir(nom, contenu, dwh)
    tables = [t for t in _tables(_source("fichiers")) if t["nom"] == propre or t["nom"].startswith(f"{propre} : ")]
    with ecriture() as dwh:
        choix = dict(lire_selection(dwh).get("fichiers", {}))
        for t in tables:
            presentes = {c["nom"] for c in t["colonnes"]}
            if t["nom"] in choix and set(choix[t["nom"]].colonnes) <= presentes:
                continue  # même fichier renvoyé : on garde les réglages de l'utilisateur
            gardees = [c for c in t["colonnes"] if c["conseil"] != "ignorer"] or t["colonnes"]
            choix[t["nom"]] = TableChoisie(nom=t["nom"], colonnes=[c["nom"] for c in gardees], masquer=[c["nom"] for c in gardees if c["conseil"] == "masquer"])
        enregistrer_selection("fichiers", list(choix.values()), dwh)
        try:
            verifier_toutes(lire_recettes(dwh), lire_selection(dwh))
        except ConfigError as erreur:
            raise ConfigError(f"{propre} a bien été reçu, mais des tables utilisaient l'ancienne version. {erreur}") from erreur
    ecartees = sorted({c["nom"] for t in tables for c in t["colonnes"] if c["conseil"] == "ignorer"} - {c for t in choix.values() for c in t.colonnes})
    return {"nom": propre, "tables": [t["nom"] for t in tables], "ecartees": ecartees}


@app.delete("/api/fichiers", status_code=204)
def retirer_fichier(nom: str, avec_tables: bool = False):
    with ecriture() as dwh:
        retrait.retirer("fichiers", nom, avec_tables, dwh)


# --- Rapports préparés selon le métier --------------------------------------------------------------


class FicheRemplie(BaseModel):
    origines: list[metiers.OrigineFiche] = Field(min_length=1, max_length=20)


class TableARelire(BaseModel):
    table: str


@app.get("/api/modeles")
def modeles(requete: Request):
    s = comptes.lire_structure(_moi(requete).structure_id)
    with lecture() as dwh:
        remplies = metiers.lire_fiches(dwh)
        libelles = {x["nom"]: x["libelle"] for x in toutes_sources(dwh)}
        tables = metiers.tables_copiees(dwh)
    # Les fiches du métier, puis celles déjà remplies avant un changement de métier.
    utiles = list(dict.fromkeys([*metiers.secteur(s["secteur"])["fiches"], *remplies]))
    return {
        "secteur": s["secteur_libelle"],
        "tables": [{**t, "libelle": f"{libelles.get(t['table'].partition('/')[0], '')} › {t['table'].partition('/')[2]}"} for t in tables],
        "fiches": [
            {
                **{k: f[k] for k in ("id", "titre", "aide")},
                "champs": [{k: c[k] for k in ("nom", "libelle", "type", "obligatoire")} for c in f["champs"]],
                "rapports": [r["titre"] for r in f["rapports"]],
                "origines": remplies.get(f["id"]),
            }
            for f in map(metiers.fiche, utiles)
        ],
    }


@app.post("/api/modeles/{nom}/reconnaissance")
def reconnaitre(nom: str, saisie: TableARelire):
    f = metiers.fiche(nom)
    with lecture() as dwh:
        table = next((t for t in metiers.tables_copiees(dwh) if t["table"] == saisie.table), None)
    if table is None:
        raise ConfigError("Cette table n'est pas encore copiée.")
    return metiers.reconnaitre(f, table["colonnes"])


@app.post("/api/modeles/{nom}/apercu")
def apercu_modele(nom: str, saisie: FicheRemplie):
    silver = metiers.composer(metiers.fiche(nom), saisie.origines)[0]
    with lecture() as dwh:
        verifier_toutes([silver], lire_selection(dwh))
        return apercu(silver, dwh)


@app.put("/api/modeles/{nom}")
def enregistrer_modele(nom: str, saisie: FicheRemplie):
    f = metiers.fiche(nom)
    with ecriture() as dwh:
        metiers.enregistrer_fiche(f, saisie.origines, dwh)
        verifier_toutes(lire_recettes(dwh), lire_selection(dwh))
        return {"rapports": len(metiers.composer(f, saisie.origines)) - 1}


@app.delete("/api/modeles/{nom}", status_code=204)
def supprimer_modele(nom: str):
    with ecriture() as dwh:
        metiers.supprimer_fiche(metiers.fiche(nom), dwh)
        verifier_toutes(lire_recettes(dwh), lire_selection(dwh))


@app.get("/api/rapports")
def rapports():
    with lecture() as dwh:
        return metiers.lister_rapports(dwh)


@app.get("/api/rapports/tableau")
def tableau_de_bord(
    du: date | None = None, au: date | None = None, filtres: str = Query("{}", max_length=8000), fiche: str | None = None, par: str | None = None,
):
    """Toute la page d'un coup, avec les mêmes filtres partout. filtres : {"ville": ["Douala"]} en JSON."""
    with lecture() as dwh:
        return bord.tableau(bord.lire_filtres(du, au, filtres), fiche, par, dwh)


class Forme(BaseModel):
    forme: Literal[exploration.FORMES] | None = None  # vide : revenir à la forme conseillée


@app.put("/api/rapports/{nom}/forme", status_code=204)
def choisir_forme(nom: str, saisie: Forme):
    with ecriture() as dwh:
        if not any(r.nom == nom for r in lire_recettes(dwh)):
            raise HTTPException(404, "Cette table n'existe pas.")
        exploration.enregistrer_forme(nom, saisie.forme, dwh)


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


@app.get("/api/assistant/questions")
def questions_pretes():
    """Questions auxquelles DataHub répond sans IA."""
    with lecture() as dwh:
        return questions.pretes(dwh)


def _repondre(calcul: questions.Calcul | None) -> dict:
    with lecture() as dwh:
        return questions.repondre(calcul, dwh) if calcul else questions.points_a_traiter(dwh)


@app.post("/api/assistant/calcul")
def calculer(calcul: questions.Calcul | None = Body(default=None, embed=True)):
    try:
        return _repondre(calcul)
    except questions.SansReponse as reponse:
        return {**questions.VIDE, "texte": str(reponse)}


@app.post("/api/assistant/question")
def poser_question(question: questions.Question):
    """L'IA traduit la question, DataHub fait le calcul. Aucune connexion à l'entrepôt ne reste ouverte pendant que l'IA réfléchit."""
    with lecture() as dwh:
        reglages = lire_reglages(dwh)
        if reglages is None:
            raise ConfigError("Reliez d'abord une IA pour écrire vos propres questions.")
        connaissances = questions.contexte(question.exemples, dwh)
    return questions.demander(question, connaissances, reglages, _repondre)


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
        connues = {s["nom"]: s for s in toutes_sources(dwh, exemple=True)}
    if not set(SELECTION) <= set(connues):
        raise ConfigError("L'exemple a besoin des sources de démonstration.")
    for nom, tables in SELECTION.items():
        verifier_selection(tables, _tables(connues[nom]))
    with ecriture() as dwh:
        if lire_selection(dwh) or lire_recettes(dwh):
            raise ConfigError("L'exemple ne peut être chargé que dans un entrepôt vide.")
        retrait.remettre(dwh)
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
def lancer(requete: Request, mode: Literal["nouveautes", "complet", "construction"] = "nouveautes"):
    entrepot()
    verrou = prendre_verrou()
    # Le fil garde la structure de l'utilisateur qui a lancé la copie.
    threading.Thread(target=copy_context().run, args=(synchroniser, mode, verrou, _moi(requete).structure_id)).start()
    return {"statut": "en_cours"}


# --- Tableau de décision ----------------------------------------------------------------------------


@app.get("/api/decisions")
def voir_decisions():
    with lecture() as dwh:
        return pilotage.tableau(dwh)


@app.post("/api/decisions", status_code=201)
def prendre_decision(saisie: pilotage.Decision, requete: Request):
    with ecriture() as dwh:
        return {"id": pilotage.prendre_decision(saisie, _moi(requete).nom, dwh)}


@app.put("/api/decisions/objectifs/{sujet}/{mesure}", status_code=204)
def fixer_objectif(sujet: str, mesure: str, saisie: pilotage.Objectif):
    with ecriture() as dwh:
        pilotage.fixer_objectif(f"{sujet}/{mesure}", saisie, dwh)


@app.put("/api/decisions/{nom}", status_code=204)
def modifier_decision(nom: str, saisie: pilotage.Decision):
    with ecriture() as dwh:
        pilotage.modifier_decision(nom, saisie, dwh)


@app.delete("/api/decisions/{nom}", status_code=204)
def supprimer_decision(nom: str):
    with ecriture() as dwh:
        pilotage.supprimer_decision(nom, dwh)


# --- Exports et liens pour d'autres logiciels ---------------------------------------------------------

TYPES = {
    "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
    "json": "application/json",
    "sql": "application/sql; charset=utf-8",
}


def _telecharger(contenu, nom: str, format: str) -> Response:
    entetes = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f'{nom}.{format}')}"}
    if isinstance(contenu, bytes):
        return Response(contenu, media_type=TYPES[format], headers=entetes)
    return StreamingResponse(contenu, media_type=TYPES[format], headers=entetes)


@app.get("/api/rapports/export")
def exporter_rapports(requete: Request, format: Literal["pptx", "xlsx"], formes: str = Query("", max_length=8000), couleurs: str = Query("", max_length=60)):
    """Tous les rapports de la structure. « formes » : nom:forme séparés par des virgules, telles qu'affichées à l'écran."""
    s = comptes.lire_structure(_moi(requete).structure_id)
    with lecture() as dwh:
        lus = export.rassembler(dict(f.split(":", 1) for f in formes.split(",") if ":" in f), dwh)
        dernier = dwh.scalar(select(journal.c.fin).where(journal.c.statut == "reussie", journal.c.mode != "construction").order_by(journal.c.id.desc()).limit(1))
    details = [s["precision"] or s["secteur_libelle"], s["ville"], f"données du {dernier:%d/%m/%Y}" if dernier else ""]
    fabriquer = export.powerpoint if format == "pptx" else export.excel
    return _telecharger(fabriquer(s, ", ".join(d for d in details if d), lus, export.lire_couleurs(couleurs)), f"Rapports {s['nom']}", format)


@app.get("/api/entrepot/script")
def telecharger_entrepot(requete: Request, base: script_sql.Base, detail: bool = False):
    """Tout l'entrepôt en un fichier, à importer dans la base d'une autre application."""
    return _telecharger(script_sql.ecrire(_moi(requete).espace, base, detail), f"datahub_{base}", "sql")


@app.get("/api/entrepot/{nom}/export")
def exporter_table(nom: str, format: Literal["csv", "xlsx"], requete: Request):
    if format == "csv":
        return _telecharger(export.lire_table(_moi(requete).espace, nom, "csv"), nom, "csv")
    with lecture() as dwh:
        return _telecharger(export.table_excel(nom, dwh), nom, "xlsx")


class NouveauLien(BaseModel):
    nom: str = Field(min_length=1, max_length=60)
    detail: bool = False


@app.get("/api/administration/liens")
def voir_liens(requete: Request):
    return comptes.lister_liens_externes(_moi(requete).structure_id)


@app.post("/api/administration/liens", status_code=201)
def creer_lien_externe(saisie: NouveauLien, requete: Request):
    secret = comptes.creer_lien_externe(_moi(requete).structure_id, saisie.nom, saisie.detail)
    requete.state.action = f"a créé un lien pour un autre logiciel : {saisie.nom}"
    return {"secret": secret}


@app.delete("/api/administration/liens/{nom}", status_code=204)
def supprimer_lien_externe(nom: str, requete: Request):
    comptes.supprimer_lien_externe(_moi(requete).structure_id, nom)
    requete.state.action = "a supprimé un lien pour un autre logiciel"


@app.get("/api/flux/{secret}/{fichier_demande}")
def flux(secret: str, fichier_demande: str):
    """Lecture d'une table par Power BI, Excel ou Google Sheets. Le secret du lien remplace la connexion."""
    ouvert = comptes.ouvrir_lien_externe(secret)
    nom, _, format = fichier_demande.rpartition(".")
    if ouvert is None or format not in ("json", "csv"):
        raise HTTPException(404, "Ce lien n'existe pas ou a été supprimé.")
    espace, detail = ouvert
    lignes = export.lire_table(espace, nom, "json" if format == "json" else "flux-csv", ("silver", "gold") if detail else ("gold",))
    return StreamingResponse(lignes, media_type=TYPES[format])


@app.get("/api/planification")
def voir_planification(requete: Request):
    return planification.lire(_moi(requete).structure_id)


@app.put("/api/planification")
def planifier(plan: planification.Plan, requete: Request):
    planification.enregistrer(_moi(requete).structure_id, plan)
    return planification.lire(_moi(requete).structure_id)


@app.get("/api/entrepot")
def tables_construites():
    with lecture() as dwh:
        formes = exploration.lire_formes(dwh)
        return [t | {"forme": formes.get(t["nom"])} for t in exploration.lister(dwh)]


@app.get("/api/entrepot/{nom}/lignes")
def lignes(nom: str, debut: int = Query(0, ge=0), nombre: int = Query(10, ge=1, le=100)):
    with lecture() as dwh:
        return exploration.lire_lignes(nom, debut, nombre, dwh)


@app.get("/api/entrepot/{nom}/graphique")
def graphique(nom: str, axe: str, mesure: str | None = None, serie: str | None = None):
    with lecture() as dwh:
        return exploration.graphique(nom, axe, mesure, serie, dwh)


@app.get("/api/entrepot/{nom}/nuage")
def nuage(nom: str, x: str, y: str):
    with lecture() as dwh:
        return exploration.nuage(nom, x, y, dwh)


@app.get("/api/entrepot/{nom}/repartition")
def repartition(nom: str, colonne: str):
    with lecture() as dwh:
        return exploration.repartition(nom, colonne, dwh)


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
