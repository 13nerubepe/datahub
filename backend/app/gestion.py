"""Ce qui entoure les structures : réglages de la plateforme, offres et limites, statut, espace occupé, activité."""

import json
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import delete, func, insert, inspect, select, text

from .config import COMPTES, ConfigError, chemin_sqlite, espace_actif, ouvrir_espace, _schema
from .modele import activite, gestion, invitation, reglage, structure, utilisateur

PLATEFORME = "plateforme"
GARDE = timedelta(days=365)
MO = 1024 * 1024


class Offre(BaseModel):
    nom: str = Field(min_length=1, max_length=60)
    prix: str = Field(default="", max_length=60)  # texte libre, par exemple « 15 000 FCFA par mois »
    membres: int | None = Field(default=None, ge=1, le=100_000)  # vide : sans limite
    stockage: int | None = Field(default=None, ge=1, le=10_000_000)  # en Mo


class Reglages(BaseModel):
    inscriptions: bool = True
    validation: bool = False  # une nouvelle structure attend l'accord du concepteur
    annonce: str = Field(default="", max_length=500)
    contact: str = Field(default="", max_length=200)
    offres: list[Offre] = Field(default=[], max_length=20)
    offre_depart: str = Field(default="", max_length=60)


class Suivi(BaseModel):
    statut: Literal["active", "en_attente", "suspendue"] = "active"
    motif: str = Field(default="", max_length=500)
    offre: str = Field(default="", max_length=60)
    echeance: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    note: str = Field(default="", max_length=2000)


def base():
    return ouvrir_espace(COMPTES)


def maintenant() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


# --- Réglages -------------------------------------------------------------------------------------


def lire_reglages() -> Reglages:
    with base().connect() as c:
        definition = c.scalar(select(reglage.c.definition))
    return Reglages(**json.loads(definition)) if definition else Reglages()


def enregistrer_reglages(r: Reglages) -> None:
    r = r.model_copy(update={"offres": [o.model_copy(update={"nom": " ".join(o.nom.split())}) for o in r.offres]})
    noms = [o.nom for o in r.offres]
    if "" in noms or len({n.lower() for n in noms}) < len(noms):
        raise ConfigError("Chaque offre doit avoir un nom différent.")
    if r.offre_depart and r.offre_depart not in noms:
        raise ConfigError("L'offre de départ n'existe plus. Choisissez-en une autre.")
    with base().begin() as c:
        utilisees = set(c.scalars(select(gestion.c.offre).where(gestion.c.offre != "").distinct()))
        if perdues := utilisees - set(noms):
            raise ConfigError(f"Des structures ont encore l'offre « {sorted(perdues)[0]} ». Changez-les d'offre avant de la retirer ou de la renommer.")
        c.execute(delete(reglage))
        c.execute(insert(reglage).values(id=1, definition=r.model_dump_json()))


# --- Suivi d'une structure ------------------------------------------------------------------------


def lire_suivi(structure_id: str) -> Suivi:
    with base().connect() as c:
        ligne = c.execute(select(gestion).where(gestion.c.structure_id == structure_id)).mappings().first()
    return Suivi(**{k: v for k, v in ligne.items() if k != "structure_id"}) if ligne else Suivi()


def enregistrer_suivi(structure_id: str, s: Suivi) -> None:
    if s.offre and s.offre not in {o.nom for o in lire_reglages().offres}:
        raise ConfigError("Cette offre n'existe pas.")
    if s.echeance:
        try:
            datetime.strptime(s.echeance, "%Y-%m-%d")
        except ValueError as erreur:
            raise ConfigError("La date d'échéance n'existe pas.") from erreur
    with base().begin() as c:
        if not c.scalar(select(func.count()).where(structure.c.id == structure_id)):
            raise ConfigError("Cette structure n'existe pas.")
        c.execute(delete(gestion).where(gestion.c.structure_id == structure_id))
        c.execute(insert(gestion).values(structure_id=structure_id, **s.model_dump()))


def offre_de(structure_id: str) -> Offre | None:
    nom = lire_suivi(structure_id).offre
    return next((o for o in lire_reglages().offres if o.nom == nom), None) if nom else None


# --- Limites --------------------------------------------------------------------------------------


def occupation(espace: str) -> int:
    """Octets occupés par l'entrepôt d'une structure."""
    moteur = ouvrir_espace(espace)
    if moteur.dialect.name == "sqlite":
        chemin = chemin_sqlite(espace)
        fichiers = (chemin, chemin.with_name(f"{chemin.name}-wal"))
        return sum(f.stat().st_size for f in fichiers if f.exists())
    with moteur.connect() as c:
        return int(c.scalar(
            text("SELECT COALESCE(SUM(pg_total_relation_size(c.oid)), 0) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = :s AND c.relkind = 'r'"),
            {"s": _schema(espace)},
        ))


def verifier_stockage(structure_id: str, ajout: int = 0) -> None:
    offre = offre_de(structure_id)
    if offre and offre.stockage and occupation(espace_actif()) + ajout > offre.stockage * MO:
        raise ConfigError(f"L'espace de l'offre « {offre.nom} » est plein ({offre.stockage} Mo). Copiez moins de tables ou de colonnes, ou changez d'offre.")


def verifier_membres(structure_id: str, c) -> None:
    offre = offre_de(structure_id)
    if offre and offre.membres:
        presents = c.scalar(select(func.count()).where(utilisateur.c.structure_id == structure_id))
        attendus = c.scalar(select(func.count()).where(invitation.c.structure_id == structure_id, invitation.c.expire_le > maintenant()))
        if presents + attendus >= offre.membres:
            raise ConfigError(f"L'offre « {offre.nom} » est limitée à {offre.membres} membre{'s' if offre.membres > 1 else ''}, invitations comprises.")


def utilisation(structure_id: str, espace: str) -> dict:
    suivi, offre, moteur = lire_suivi(structure_id), offre_de(structure_id), ouvrir_espace(espace)
    noms = inspect(moteur).get_table_names(schema=None if moteur.dialect.name == "sqlite" else _schema(espace))
    with base().connect() as c:
        membres = c.scalar(select(func.count()).where(utilisateur.c.structure_id == structure_id))
    return {
        "octets": occupation(espace), "membres": membres, "echeance": suivi.echeance,
        "tables": {niveau: sum(n.startswith(f"{niveau}_") for n in noms) for niveau in ("bronze", "silver", "gold")},
        "offre": offre.model_dump() if offre else None, "contact": lire_reglages().contact,
    }


# --- Journal d'activité ---------------------------------------------------------------------------


def noter(structure_id: str, auteur: str, action: str) -> None:
    """Garde une trace pendant un an. Jamais de données de la structure, seulement ce qui a été fait."""
    with base().begin() as c:
        c.execute(delete(activite).where(activite.c.quand < maintenant() - GARDE))
        c.execute(insert(activite).values(structure_id=structure_id, quand=maintenant(), auteur=auteur[:100], action=action[:300]))


def lire_activite(structure_id: str, avant: int | None = None, nombre: int = 50) -> list[dict]:
    requete = select(activite.c.id, activite.c.quand, activite.c.auteur, activite.c.action).where(activite.c.structure_id == structure_id)
    if avant:
        requete = requete.where(activite.c.id < avant)
    with base().connect() as c:
        return [{**l, "quand": l["quand"].replace(tzinfo=UTC)} for l in c.execute(requete.order_by(activite.c.id.desc()).limit(nombre)).mappings()]
