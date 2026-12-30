"""Synchronisation : copie des sources, construction des tables, journal.

En ligne de commande, pour toutes les structures : python -m app.sync [--complet]
"""

import json
import sys
from datetime import UTC, datetime

from filelock import FileLock, Timeout
from sqlalchemy import insert, update

from .config import RACINE, dans_espace, entrepot, espace_actif
from .connexions import expliquer, toutes_sources
from .gestion import lire_suivi, verifier_stockage
from .extraction import copier_source, nom_brut, supprimer_copies_inutiles
from .modele import journal
from .EDA import construire, lire_recettes, verifier_toutes
from .selections import lire_selection


class DejaEnCours(Exception):
    pass


def maintenant() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def synchroniser(mode: str = "nouveautes", verrou: FileLock | None = None, structure_id: str | None = None) -> dict:
    """Lance une synchronisation. Tout est validé d'un bloc : en cas d'erreur, l'entrepôt ne change pas.

    mode : nouveautes, complet, ou construction (reconstruit les tables sans relire les sources)
    """
    verrou = verrou or prendre_verrou()
    try:
        dwh = entrepot()
        with dwh.begin() as connexion:
            # Nous avons le verrou : une ligne encore « en cours » vient d'un arrêt brutal.
            connexion.execute(update(journal).where(journal.c.statut == "en_cours").values(statut="interrompue", fin=maintenant()))
            identifiant = connexion.execute(
                insert(journal).values(debut=maintenant(), mode=mode, statut="en_cours")
            ).inserted_primary_key[0]

        detail: dict[str, dict] = {"lignes": {}, "tables": {}}
        etape = "Configuration"
        try:
            with dwh.begin() as connexion:
                choix = lire_selection(connexion)
                recettes = lire_recettes(connexion)
                verifier_toutes(recettes, choix)
                if mode != "construction":
                    etape = "Espace disponible"
                    if structure_id:
                        verifier_stockage(structure_id)
                    sources = [s for s in toutes_sources(connexion) if s["nom"] in choix]
                    for source in sources:
                        etape = source["libelle"]
                        detail["lignes"][source["nom"]] = copier_source(source, choix[source["nom"]], connexion, mode == "complet")
                    supprimer_copies_inutiles({nom_brut(s["nom"], t) for s in sources for t in choix[s["nom"]]}, connexion)
                etape = "Construction"
                detail["tables"] = construire(recettes, connexion)
            resultat = {"statut": "reussie", "message": None}
        except Exception as erreur:
            resultat = {"statut": "echouee", "message": f"{etape} : {expliquer(erreur)}"}

        with dwh.begin() as connexion:
            connexion.execute(update(journal).where(journal.c.id == identifiant).values(fin=maintenant(), detail=json.dumps(detail), **resultat))
        return {"id": identifiant, "detail": detail, **resultat}
    finally:
        verrou.release()


def prendre_verrou() -> FileLock:
    """Empêche deux synchronisations simultanées dans une structure, même entre l'interface et une tâche planifiée."""
    (RACINE / "data").mkdir(exist_ok=True)
    verrou = FileLock(RACINE / "data" / f"sync-{espace_actif()}.lock", thread_local=False)
    try:
        verrou.acquire(timeout=0)
    except Timeout as erreur:
        raise DejaEnCours("Une synchronisation est déjà en cours.") from erreur
    return verrou


def afficher(bilan: dict) -> None:
    if bilan["statut"] != "reussie":
        print("Échec.", bilan["message"])
        return
    if not bilan["detail"]["lignes"]:
        print("Aucune table choisie. Ouvrez la page Sources de l'interface.")
    for source, tables in bilan["detail"]["lignes"].items():
        print("Copié depuis", source, ":", ", ".join(f"{table} {n}" for table, n in tables.items()))
    for nom, table in bilan["detail"]["tables"].items():
        print("Construit :", table["niveau"], nom, f"({table['lignes']} lignes)", *table["avertissements"], sep=" ")


if __name__ == "__main__":
    from .comptes import lister_structures

    echecs = 0
    for s in lister_structures():
        if lire_suivi(s["id"]).statut != "active":
            continue
        print(f"--- {s['nom']}")
        try:
            with dans_espace(s["espace"]):
                resultat = synchroniser("complet" if "--complet" in sys.argv[1:] else "nouveautes", structure_id=s["id"])
            afficher(resultat)
            echecs += resultat["statut"] != "reussie"
        except Exception as erreur:  # une structure en échec ne bloque pas les autres
            print("Échec.", expliquer(erreur))
            echecs += 1
    sys.exit(1 if echecs else 0)
