"""Administration de la plateforme, réservée à son concepteur.

Le concepteur gère les structures : statut, offre, échéance, taille. Il n'a aucun accès à leurs données :
sa session est séparée de celle des structures, et aucune fonction d'ici ne lit une table d'un entrepôt.
"""

import hmac
import json
import os
from collections import Counter
from datetime import UTC
from dataclasses import dataclass

from sqlalchemy import func, insert, select, update

from . import comptes, gestion
from .config import ConfigError
from .gestion import PLATEFORME, base
from .metiers import secteur
from .modele import acces, activite, concepteur, structure, utilisateur
from .modele import gestion as table_gestion
from .securite import en_ligne


@dataclass(frozen=True)
class Concepteur:
    id: str
    nom: str
    email: str
    version: int


# --- Compte du concepteur -------------------------------------------------------------------------


def installee() -> bool:
    with base().connect() as c:
        return bool(c.scalar(select(func.count()).select_from(concepteur)))


def installer(personne: comptes.Personne, code: str) -> Concepteur:
    """Crée l'unique compte du concepteur. En ligne, un code connu de l'hébergeur prouve que c'est bien lui."""
    if en_ligne():
        attendu = os.environ.get("CODE_CONCEPTEUR", "").strip()
        if len(attendu) < 16:
            raise ConfigError("Définissez d'abord CODE_CONCEPTEUR chez votre hébergeur (16 caractères au moins).")
        comptes._compter("installation", 5, 3600, "Trop d'essais. Réessayez dans une heure.")
        if not hmac.compare_digest(code.strip().encode(), attendu.encode()):
            raise ConfigError("Ce code n'est pas le bon. Il se trouve chez votre hébergeur, dans la variable CODE_CONCEPTEUR.")
    email, empreinte = comptes._email(personne.email), comptes._empreinte(personne.mot_de_passe, personne.email, personne.nom)
    with base().begin() as c:
        if c.scalar(select(func.count()).select_from(concepteur)):
            raise ConfigError("L'administration a déjà un compte. Connectez-vous.")
        # Toujours le même identifiant : deux créations simultanées ne peuvent pas réussir toutes les deux.
        c.execute(insert(concepteur).values(id=PLATEFORME, nom=" ".join(personne.nom.split()), email=email, mot_de_passe=empreinte, version=1))
    return lire_concepteur(PLATEFORME, 1)


def lire_concepteur(identifiant: str, version: int) -> Concepteur | None:
    with base().connect() as c:
        l = c.execute(select(concepteur).where(concepteur.c.id == identifiant, concepteur.c.version == version)).first()
    return Concepteur(l.id, l.nom, l.email, l.version) if l else None


def se_connecter(email: str, mot_de_passe: str) -> Concepteur | None:
    comptes._compter("plateforme", comptes.MAX_ECHECS, comptes.FENETRE, "Trop d'essais. Réessayez dans 5 minutes.")
    with base().connect() as c:
        l = c.execute(select(concepteur).where(concepteur.c.email == email.strip().lower())).first()
    if not comptes._correct(mot_de_passe, l.mot_de_passe if l else comptes._LEURRE) or not l:
        return None
    comptes._oublier("plateforme")
    return Concepteur(l.id, l.nom, l.email, l.version)


def verifier(moi: Concepteur, mot_de_passe: str) -> None:
    if se_connecter(moi.email, mot_de_passe) is None:
        raise ConfigError("Mot de passe incorrect.")


def changer_mot_de_passe(moi: Concepteur, ancien: str, nouveau: str) -> Concepteur:
    verifier(moi, ancien)
    with base().begin() as c:
        c.execute(update(concepteur).where(concepteur.c.id == moi.id).values(mot_de_passe=comptes._empreinte(nouveau, moi.email, moi.nom), version=moi.version + 1))
    return lire_concepteur(moi.id, moi.version + 1)


# --- Structures -----------------------------------------------------------------------------------


def lister() -> list[dict]:
    with base().connect() as c:
        structures = c.execute(
            select(structure, table_gestion.c.statut, table_gestion.c.motif, table_gestion.c.offre, table_gestion.c.echeance, table_gestion.c.note)
            .outerjoin(table_gestion, table_gestion.c.structure_id == structure.c.id).order_by(structure.c.creee_le.desc())
        ).mappings().all()
        personnes = c.execute(
            select(utilisateur.c.id, utilisateur.c.structure_id, utilisateur.c.nom, utilisateur.c.email, utilisateur.c.role, acces.c.derniere_connexion)
            .outerjoin(acces, acces.c.utilisateur_id == utilisateur.c.id).order_by(utilisateur.c.cree_le)
        ).mappings().all()
        derniers = dict(c.execute(select(activite.c.structure_id, func.max(activite.c.quand)).group_by(activite.c.structure_id)).all())
    resultat = []
    for s in structures:
        fiche, membres = json.loads(s["definition"]), [p for p in personnes if p["structure_id"] == s["id"]]
        dates = [d for d in (derniers.get(s["id"]), *(m["derniere_connexion"] for m in membres)) if d]
        resultat.append({
            "id": s["id"], "nom": s["nom"], "secteur": secteur(s["secteur"])["libelle"], "creee_le": s["creee_le"].replace(tzinfo=UTC),
            **{k: fiche.get(k) for k in ("precision", "forme", "ville", "pays", "telephone", "email", "effectif", "sites")},
            "suivi": gestion.Suivi(**{k: s[k] for k in ("statut", "motif", "offre", "echeance", "note")} if s["statut"] else {}).model_dump(),
            "responsables": [{k: m[k] for k in ("id", "nom", "email")} for m in membres if m["role"] == "responsable"], "membres": len(membres),
            "octets": gestion.occupation(s["espace"]), "derniere_activite": max(dates).replace(tzinfo=UTC) if dates else None,
        })
    return resultat


def espace_de(structure_id: str) -> tuple[str, str]:
    with base().connect() as c:
        l = c.execute(select(structure.c.nom, structure.c.espace).where(structure.c.id == structure_id)).first()
    if l is None:
        raise ConfigError("Cette structure n'existe pas.")
    return l.nom, l.espace


def apercu() -> dict:
    """Chiffres de la plateforme, dans la forme attendue par les graphiques."""
    structures = lister()

    def graphique(comptage: list[tuple[str, int]], par_mois: bool) -> dict:
        return {
            "total": sum(n for _, n in comptage), "par_mois": par_mois, "additif": True, "complet": True,
            "libelles": [l for l, _ in comptage], "series": [{"nom": None, "valeurs": [n for _, n in comptage]}],
        }

    statuts = Counter(s["suivi"]["statut"] for s in structures)
    limite = gestion.maintenant().date().isoformat()
    return {
        "structures": len(structures), "actives": statuts["active"], "en_attente": statuts["en_attente"], "suspendues": statuts["suspendue"],
        "echues": sum(bool(s["suivi"]["echeance"]) and s["suivi"]["echeance"] < limite for s in structures),
        "membres": sum(s["membres"] for s in structures), "octets": sum(s["octets"] for s in structures),
        "par_mois": graphique(sorted(Counter(s["creee_le"].strftime("%Y-%m") for s in structures).items())[-12:], True),
        "par_secteur": graphique(Counter(s["secteur"] for s in structures).most_common(12), False),
    }
