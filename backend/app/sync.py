"""Synchronisation complète : extraction, transformation, journal.

En ligne de commande : python -m app.sync [--complet]
"""

import json
import sys
from datetime import UTC, datetime

from filelock import FileLock, Timeout
from sqlalchemy import insert, update

from .config import RACINE, entrepot, lire_sources, message_sur
from .extraction import copier_source
from .modele import journal, technique
from .transformation import transformer


class DejaEnCours(Exception):
    pass


def maintenant() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def synchroniser(complet: bool = False, verrou: FileLock | None = None) -> dict:
    """Lance une synchronisation. Tout est validé d'un bloc : en cas d'erreur, l'entrepôt ne change pas."""
    verrou = verrou or prendre_verrou()
    try:
        dwh = entrepot()
        technique.create_all(dwh)
        with dwh.begin() as connexion:
            # Nous avons le verrou : une ligne encore « en cours » vient d'un arrêt brutal.
            connexion.execute(update(journal).where(journal.c.statut == "en_cours").values(statut="interrompue", fin=maintenant()))
            identifiant = connexion.execute(
                insert(journal).values(debut=maintenant(), mode="complet" if complet else "nouveautes", statut="en_cours")
            ).inserted_primary_key[0]

        detail: dict[str, dict[str, int]] = {}
        etape = "configuration"
        try:
            with dwh.begin() as connexion:
                for source in lire_sources():
                    etape = source["libelle"]
                    detail[source["nom"]] = copier_source(source, connexion, complet)
                etape = "Transformation"
                transformer(connexion)
            resultat = {"statut": "reussie", "message": None}
        except Exception as erreur:
            resultat = {"statut": "echouee", "message": f"{etape} : {message_sur(erreur)}"}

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
        bilan = synchroniser(complet="--complet" in sys.argv[1:])
    except Exception as erreur:
        sys.exit(message_sur(erreur))
    for source, tables in bilan["detail"].items():
        print(source, ":", ", ".join(f"{table} {n}" for table, n in tables.items()))
    if bilan["statut"] != "reussie":
        sys.exit(f"Échec. {bilan['message']}")
    print("Synchronisation réussie.")
