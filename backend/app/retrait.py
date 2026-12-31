"""Retirer une source ou un fichier dont on n'a plus besoin, avec les tables qui en dépendent si l'utilisateur est d'accord."""

from fastapi import HTTPException
from sqlalchemy import Connection, delete, insert, select

from . import metiers
from .config import PRINCIPAL, ConfigError, espace_actif, sources_fixes
from .connexions import supprimer_connexion
from .EDA import SILVER, Recette, lire_recettes, supprimer_recette, verifier_toutes
from .extraction import nom_brut, supprimer_copies_inutiles
from .modele import connexion, fichier, source_retiree
from .selections import TableChoisie, enregistrer_selection, lire_selection


def _tables_de(recette: Recette) -> set[str]:
    return {t for o in recette.origines for t in (o.table, *(j.table for j in o.jointures))}


def _reste(source: str, nom_fichier: str | None, dwh: Connection) -> list[TableChoisie]:
    """Tables encore choisies après le retrait. Un classeur Excel donne une table par feuille : « ventes.xlsx : Janvier »."""
    if nom_fichier is None:
        return []
    return [t for n, t in lire_selection(dwh).get(source, {}).items() if n != nom_fichier and not n.startswith(f"{nom_fichier} : ")]


def dependances(source: str, nom_fichier: str | None, dwh: Connection) -> list[Recette]:
    """Tables Silver qui lisent la source, puis tables Gold qui lisent ces tables Silver."""
    gardees = {t.nom for t in _reste(source, nom_fichier, dwh)}
    perdues = {f"{source}/{n}" for n in lire_selection(dwh).get(source, {}) if n not in gardees}
    recettes = lire_recettes(dwh)
    silver = [r for r in recettes if r.niveau == "silver" and _tables_de(r) & perdues]
    noms = {f"{SILVER}/{r.nom}" for r in silver}
    return silver + [r for r in recettes if r.niveau == "gold" and _tables_de(r) & noms]


def retirer(source: str, nom_fichier: str | None, avec_tables: bool, dwh: Connection) -> None:
    """Oublie la source et ses copies. La source elle-même (base, fichier d'origine) n'est jamais touchée."""
    touchees = dependances(source, nom_fichier, dwh)
    if touchees and not avec_tables:
        raise ConfigError(f"Encore utilisée par : {', '.join(r.nom for r in touchees)}. Confirmez aussi la suppression de ces tables.")

    if nom_fichier is not None:
        if not dwh.execute(delete(fichier).where(fichier.c.nom == nom_fichier)).rowcount:
            raise HTTPException(404, "Ce fichier n'existe pas.")
    elif dwh.scalar(select(connexion.c.nom).where(connexion.c.nom == source)):
        supprimer_connexion(source, dwh)
    elif source in {s["nom"] for s in sources_fixes()}:
        # Déclarée dans sources.yml : elle est seulement cachée, et peut revenir.
        dwh.execute(delete(source_retiree).where(source_retiree.c.nom == source))
        dwh.execute(insert(source_retiree).values(nom=source))
    else:
        raise ConfigError("Cette source ne peut pas être supprimée d'un coup. Retirez ses fichiers un par un.")

    noms = {r.nom for r in touchees}
    for fiche in list(metiers.lire_fiches(dwh)):
        if f"fiche_{fiche}" in noms:
            metiers.supprimer_fiche(metiers.fiche(fiche), dwh)
    for nom in {r.nom for r in lire_recettes(dwh)} & noms:
        supprimer_recette(nom, dwh)

    enregistrer_selection(source, _reste(source, nom_fichier, dwh), dwh)
    choix = lire_selection(dwh)
    verifier_toutes(lire_recettes(dwh), choix)
    supprimer_copies_inutiles({nom_brut(s, t) for s, tables in choix.items() for t in tables}, dwh)


def retirees(dwh: Connection) -> list[str]:
    """Libellés des sources de l'ordinateur qui peuvent être remises."""
    if espace_actif() != PRINCIPAL:
        return []
    noms = set(dwh.scalars(select(source_retiree.c.nom)))
    return [s["libelle"] for s in sources_fixes() if s["nom"] in noms]


def remettre(dwh: Connection) -> None:
    dwh.execute(delete(source_retiree))
