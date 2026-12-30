"""Comptes : structures, utilisateurs, invitations et mots de passe.

Chaque structure a son propre entrepôt (voir config.ouvrir_espace). Un utilisateur appartient à une seule structure.

En ligne de commande, pour quelqu'un qui a oublié son mot de passe : python -m app.comptes adresse@exemple.com
"""

import base64
import binascii
import getpass
import hashlib
import hmac
import json
import re
import secrets
import sys
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import Connection, delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from .config import COMPTES, PRINCIPAL, ConfigError, effacer_espace, ouvrir_espace
from .metiers import secteur
from .modele import invitation, structure, utilisateur
from .securite import en_ligne, inscriptions_ouvertes

Role = Literal["responsable", "editeur", "lecteur"]
MIN_MOT_DE_PASSE = 10
DUREE_INVITATION = timedelta(days=7)
MAX_LOGO = 200 * 1024
IMAGES = {"image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff", "image/webp": b"RIFF"}


class Structure(BaseModel):
    nom: str = Field(min_length=2, max_length=100)
    secteur: str = Field(max_length=40)
    precision: str = Field(default="", max_length=100)  # activité exacte, surtout pour « Autre »
    forme: str = Field(default="", max_length=60)
    pays: str = Field(default="Cameroun", max_length=60)
    ville: str = Field(default="", max_length=60)
    telephone: str = Field(default="", max_length=30)
    email: str = Field(default="", max_length=200)
    effectif: str = Field(default="", max_length=30)
    sites: int | None = Field(default=None, ge=1, le=100_000)
    logo: str | None = Field(default=None, max_length=MAX_LOGO * 2)  # image en data:


class Personne(BaseModel):
    nom: str = Field(min_length=2, max_length=100)
    email: str = Field(max_length=200)
    mot_de_passe: str = Field(max_length=200)


class Inscription(Personne):
    structure: Structure


@dataclass(frozen=True)
class Utilisateur:
    id: str
    nom: str
    email: str
    role: str
    version: int
    structure_id: str
    espace: str


def _maintenant() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _base():
    return ouvrir_espace(COMPTES)


def _identifiant() -> str:
    return secrets.token_hex(6)


# --- Vérifications --------------------------------------------------------------------------------


def _email(texte: str) -> str:
    propre = texte.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]{2,}", propre):
        raise ConfigError("Cette adresse email n'est pas valide.")
    return propre


def _verifier_structure(s: Structure) -> Structure:
    s = s.model_copy(update={n: " ".join(v.split()) for n, v in s.model_dump(exclude={"logo", "secteur"}).items() if isinstance(v, str)})
    secteur(s.secteur)
    if len(s.nom) < 2:
        raise ConfigError("Indiquez le nom de la structure.")
    if s.secteur == "autre" and not s.precision:
        raise ConfigError("Précisez votre activité.")
    if s.logo:
        entete, _, corps = s.logo.partition(",")
        type_image = entete.removeprefix("data:").removesuffix(";base64")
        try:
            image = base64.b64decode(corps, validate=True)
        except (binascii.Error, ValueError) as erreur:
            raise ConfigError("Le logo est illisible.") from erreur
        # Le format est vérifié dans l'image elle-même. Le SVG est refusé, car il peut contenir du code.
        if type_image not in IMAGES or not image.startswith(IMAGES[type_image]):
            raise ConfigError("Le logo doit être une image PNG, JPEG ou WebP.")
        if len(image) > MAX_LOGO:
            raise ConfigError("Le logo est trop lourd (200 Ko au plus).")
    return s


# --- Mots de passe --------------------------------------------------------------------------------

N, R, P = 2**14, 8, 5
_calculs = threading.Semaphore(2)  # chaque calcul prend 16 Mo : on limite leur nombre en même temps


def _scrypt(mot_de_passe: str, sel: bytes) -> bytes:
    with _calculs:
        return hashlib.scrypt(mot_de_passe.encode(), salt=sel, n=N, r=R, p=P, maxmem=64 * 1024 * 1024, dklen=32)


def _empreinte(mot_de_passe: str, *personnel: str) -> str:
    if len(mot_de_passe) < MIN_MOT_DE_PASSE:
        raise ConfigError(f"Le mot de passe doit contenir au moins {MIN_MOT_DE_PASSE} caractères.")
    if len(set(mot_de_passe)) < 4 or mot_de_passe.lower() in {p.lower() for p in personnel}:
        raise ConfigError("Ce mot de passe est trop facile à deviner.")
    sel = secrets.token_bytes(16)
    return f"scrypt${sel.hex()}${_scrypt(mot_de_passe, sel).hex()}"


def _correct(mot_de_passe: str, empreinte: str) -> bool:
    _, sel, attendu = empreinte.split("$")
    return hmac.compare_digest(_scrypt(mot_de_passe, bytes.fromhex(sel)).hex(), attendu)


_LEURRE = f"scrypt${'00' * 16}${'00' * 32}"
MAX_ECHECS, FENETRE = 10, 300  # essais ratés acceptés par adresse et par tranche de 5 minutes
MAX_CREATIONS = 30  # structures créées par heure, tous visiteurs confondus
_essais: dict[str, list[float]] = {}
_acces = threading.Lock()


def _compter(cle: str, maximum: int, duree: int, message: str) -> None:
    """Note un essai et refuse au-delà du maximum. Compté avant la vérification, pour résister aux essais simultanés."""
    maintenant = time.monotonic()
    with _acces:
        for ancienne in [k for k, v in _essais.items() if not v or maintenant - v[-1] > 3600]:
            del _essais[ancienne]
        recents = [t for t in _essais.get(cle, []) if maintenant - t < duree]
        if len(recents) >= maximum:
            raise ConfigError(message)
        _essais[cle] = [*recents, maintenant]


def _oublier(cle: str) -> None:
    with _acces:
        _essais.pop(cle, None)


# --- Connexion ------------------------------------------------------------------------------------


def _requete():
    return select(utilisateur, structure.c.espace).join(structure, structure.c.id == utilisateur.c.structure_id)


def _personne(ligne) -> Utilisateur:
    return Utilisateur(ligne.id, ligne.nom, ligne.email, ligne.role, ligne.version, ligne.structure_id, ligne.espace)


def lire_utilisateur(identifiant: str, version: int) -> Utilisateur | None:
    with _base().connect() as c:
        ligne = c.execute(_requete().where(utilisateur.c.id == identifiant, utilisateur.c.version == version)).first()
    return _personne(ligne) if ligne else None


def se_connecter(email: str, mot_de_passe: str) -> Utilisateur | None:
    cle = email.strip().lower()
    _compter(f"connexion|{cle}", MAX_ECHECS, FENETRE, "Trop d'essais. Réessayez dans 5 minutes.")
    with _base().connect() as c:
        ligne = c.execute(_requete().where(utilisateur.c.email == cle)).first()
    # Même durée de réponse si l'adresse est inconnue.
    if not _correct(mot_de_passe, ligne.mot_de_passe if ligne else _LEURRE) or not ligne:
        return None
    _oublier(f"connexion|{cle}")
    return _personne(ligne)


def _ajouter(personne: Personne, structure_id: str, role: str, empreinte: str, c: Connection) -> str:
    identifiant = _identifiant()
    try:
        c.execute(insert(utilisateur).values(
            id=identifiant, structure_id=structure_id, nom=" ".join(personne.nom.split()), email=_email(personne.email),
            mot_de_passe=empreinte, role=role, version=1, cree_le=_maintenant(),
        ))
    except IntegrityError as erreur:
        raise ConfigError("Un compte existe déjà avec cette adresse email. Connectez-vous.") from erreur
    return identifiant


def inscrire(saisie: Inscription) -> Utilisateur:
    """Crée une structure, son responsable et son entrepôt vide."""
    if not inscriptions_ouvertes():
        raise ConfigError("Les inscriptions sont fermées pour le moment.")
    s = _verifier_structure(saisie.structure)
    email = _email(saisie.email)
    if en_ligne():
        _compter("creation", MAX_CREATIONS, 3600, "Beaucoup d'inscriptions en ce moment. Réessayez dans une heure.")
    empreinte = _empreinte(saisie.mot_de_passe, email, saisie.nom, s.nom)
    with _base().begin() as c:
        premiere = not c.scalar(select(func.count()).select_from(structure))
        structure_id = _identifiant()
        # Sur un ordinateur personnel, la première structure garde les données déjà présentes.
        espace = PRINCIPAL if premiere and not en_ligne() else f"structure_{structure_id}"
        c.execute(insert(structure).values(id=structure_id, espace=espace, nom=s.nom, secteur=s.secteur, definition=s.model_dump_json(), creee_le=_maintenant()))
        identifiant = _ajouter(saisie, structure_id, "responsable", empreinte, c)
    ouvrir_espace(espace)
    return lire_utilisateur(identifiant, 1)


def changer_mot_de_passe(u: Utilisateur, ancien: str, nouveau: str) -> Utilisateur:
    """Ferme les autres sessions de l'utilisateur."""
    _verifier(u, ancien)
    return _remplacer(u.id, u.version, _empreinte(nouveau, u.email, u.nom))


def _verifier(u: Utilisateur, mot_de_passe: str) -> None:
    _compter(f"verification|{u.id}", MAX_ECHECS, FENETRE, "Trop d'essais. Réessayez dans 5 minutes.")
    with _base().connect() as c:
        empreinte = c.scalar(select(utilisateur.c.mot_de_passe).where(utilisateur.c.id == u.id))
    if not empreinte or not _correct(mot_de_passe, empreinte):
        raise ConfigError("Mot de passe actuel incorrect.")
    _oublier(f"verification|{u.id}")


def _remplacer(identifiant: str, version: int, empreinte: str) -> Utilisateur:
    with _base().begin() as c:
        c.execute(update(utilisateur).where(utilisateur.c.id == identifiant).values(mot_de_passe=empreinte, version=version + 1))
    return lire_utilisateur(identifiant, version + 1)


# --- Structure ------------------------------------------------------------------------------------


def lister_structures() -> list[dict]:
    with _base().connect() as c:
        return [dict(l) for l in c.execute(select(structure.c.id, structure.c.nom, structure.c.espace).order_by(structure.c.creee_le)).mappings()]


def lire_structure(identifiant: str) -> dict:
    with _base().connect() as c:
        ligne = c.execute(select(structure).where(structure.c.id == identifiant)).one()
    return {**Structure(**json.loads(ligne.definition)).model_dump(), "secteur_libelle": secteur(ligne.secteur)["libelle"], "creee_le": ligne.creee_le.replace(tzinfo=UTC)}


def modifier_structure(identifiant: str, saisie: Structure) -> None:
    s = _verifier_structure(saisie)
    with _base().begin() as c:
        c.execute(update(structure).where(structure.c.id == identifiant).values(nom=s.nom, secteur=s.secteur, definition=s.model_dump_json()))


def supprimer_structure(u: Utilisateur, mot_de_passe: str) -> None:
    """Efface l'entrepôt, les comptes et les invitations. Rien n'est récupérable ensuite."""
    _verifier(u, mot_de_passe)
    effacer_espace(u.espace)
    with _base().begin() as c:
        c.execute(delete(invitation).where(invitation.c.structure_id == u.structure_id))
        c.execute(delete(utilisateur).where(utilisateur.c.structure_id == u.structure_id))
        c.execute(delete(structure).where(structure.c.id == u.structure_id))


# --- Membres et invitations -----------------------------------------------------------------------


def lister_membres(structure_id: str) -> dict:
    with _base().connect() as c:
        membres = c.execute(
            select(utilisateur.c.id, utilisateur.c.nom, utilisateur.c.email, utilisateur.c.role).where(utilisateur.c.structure_id == structure_id).order_by(utilisateur.c.cree_le)
        ).mappings().all()
        attentes = c.execute(
            select(invitation.c.id, invitation.c.pour, invitation.c.role, invitation.c.expire_le)
            .where(invitation.c.structure_id == structure_id, invitation.c.expire_le > _maintenant()).order_by(invitation.c.expire_le)
        ).mappings().all()
    return {"membres": [dict(m) for m in membres], "invitations": [{**i, "expire_le": i["expire_le"].replace(tzinfo=UTC)} for i in attentes]}


def _garder_un_responsable(structure_id: str, c: Connection) -> None:
    if not c.scalar(select(func.count()).where(utilisateur.c.structure_id == structure_id, utilisateur.c.role == "responsable")):
        raise ConfigError("La structure doit garder au moins un responsable.")


def changer_role(structure_id: str, membre: str, role: Role) -> None:
    with _base().begin() as c:
        if not c.execute(update(utilisateur).where(utilisateur.c.id == membre, utilisateur.c.structure_id == structure_id).values(role=role)).rowcount:
            raise ConfigError("Ce membre n'existe pas.")
        _garder_un_responsable(structure_id, c)


def retirer_membre(structure_id: str, membre: str) -> None:
    with _base().begin() as c:
        if not c.execute(delete(utilisateur).where(utilisateur.c.id == membre, utilisateur.c.structure_id == structure_id)).rowcount:
            raise ConfigError("Ce membre n'existe pas.")
        _garder_un_responsable(structure_id, c)


def inviter(structure_id: str, pour: str, role: Role) -> str:
    """Renvoie le secret du lien. Il n'est montré qu'une fois."""
    secret = secrets.token_urlsafe(24)
    with _base().begin() as c:
        c.execute(delete(invitation).where(invitation.c.expire_le < _maintenant()))
        if c.scalar(select(func.count()).where(invitation.c.structure_id == structure_id)) >= 50:
            raise ConfigError("Trop d'invitations en attente. Annulez-en quelques-unes.")
        c.execute(insert(invitation).values(
            id=_identifiant(), empreinte=hashlib.sha256(secret.encode()).hexdigest(), structure_id=structure_id, role=role,
            pour=" ".join(pour.split())[:200], expire_le=_maintenant() + DUREE_INVITATION,
        ))
    return secret


def annuler_invitation(structure_id: str, identifiant: str) -> None:
    with _base().begin() as c:
        c.execute(delete(invitation).where(invitation.c.id == identifiant, invitation.c.structure_id == structure_id))


def _trouver_invitation(secret: str, c: Connection):
    ligne = c.execute(
        select(invitation, structure.c.nom.label("structure"))
        .join(structure, structure.c.id == invitation.c.structure_id)
        .where(invitation.c.empreinte == hashlib.sha256(secret.encode()).hexdigest(), invitation.c.expire_le > _maintenant())
    ).first()
    if ligne is None:
        raise ConfigError("Ce lien n'est plus valable. Demandez une nouvelle invitation à votre responsable.")
    return ligne


def lire_invitation(secret: str) -> dict:
    with _base().connect() as c:
        ligne = _trouver_invitation(secret, c)
    return {"structure": ligne.structure, "role": ligne.role}


def accepter(secret: str, personne: Personne) -> Utilisateur:
    lire_invitation(secret)  # pas de calcul coûteux pour un lien inventé
    empreinte = _empreinte(personne.mot_de_passe, personne.email, personne.nom)
    with _base().begin() as c:
        ligne = _trouver_invitation(secret, c)
        # Le lien ne sert qu'une fois, même si deux personnes l'ouvrent ensemble.
        if not c.execute(delete(invitation).where(invitation.c.id == ligne.id)).rowcount:
            raise ConfigError("Ce lien vient d'être utilisé.")
        identifiant = _ajouter(personne, ligne.structure_id, ligne.role, empreinte, c)
    return lire_utilisateur(identifiant, 1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Indiquez l'adresse email du compte : python -m app.comptes adresse@exemple.com")
    with _base().connect() as base:
        trouve = base.execute(_requete().where(utilisateur.c.email == sys.argv[1].strip().lower())).first()
    if trouve is None:
        sys.exit("Aucun compte avec cette adresse.")
    try:
        _remplacer(trouve.id, trouve.version, _empreinte(getpass.getpass("Nouveau mot de passe (rien ne s'affiche) : "), trouve.email, trouve.nom))
    except ConfigError as erreur:
        sys.exit(str(erreur))
    print("Mot de passe remplacé. Les sessions ouvertes sont fermées.")
