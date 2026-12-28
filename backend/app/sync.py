"""Synchronisation : copie des sources, construction des tables, journal.

En ligne de commande : python -m app.sync [--complet]
"""

import json
import sys
from datetime import UTC, datetime

from filelock import FileLock, Timeout
from sqlalchemy import insert, update

from .config import RACINE, entrepot
from .connexions import expliquer, toutes_sources
from .extraction import copier_source, nom_brut, supprimer_copies_inutiles
from .modele import journal
from .EDA import construire, lire_recettes, verifier_recette
from .selections import lire_selection


class DejaEnCours(Exception):
    pass


def maintenant() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def synchroniser(mode: str = "nouveautes", verrou: FileLock | None = None) -> dict:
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
                for recette in recettes:
                    verifier_recette(recette, choix)
                if mode != "construction":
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
    """Empêche deux synchronisations simultanées, même entre l'interface et une tâche planifiée."""
    (RACINE / "data").mkdir(exist_ok=True)
    verrou = FileLock(RACINE / "data" / "sync.lock", thread_local=False)
    try:
        verrou.acquire(timeout=0)
    except Timeout as erreur:
        raise DejaEnCours("Une synchronisation est déjà en cours.") from erreur
    return verrou


if __name__ == "__main__":
    try:
        bilan = synchroniser("complet" if "--complet" in sys.argv[1:] else "nouveautes")
    except Exception as erreur:
        sys.exit(expliquer(erreur))
    if bilan["statut"] != "reussie":
        sys.exit(f"Échec. {bilan['message']}")
    if not bilan["detail"]["lignes"]:
        print("Aucune table choisie. Ouvrez la page Sources de l'interface.")
    for source, tables in bilan["detail"]["lignes"].items():
        print("Copié depuis", source, ":", ", ".join(f"{table} {n}" for table, n in tables.items()))
    for nom, table in bilan["detail"]["tables"].items():
        print("Construit :", nom, f"({table['lignes']} lignes)", *table["avertissements"], sep=" ")
    print("Synchronisation réussie.")
