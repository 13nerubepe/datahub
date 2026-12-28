"""Lecture de la configuration : fichier .env et sources.yml."""

import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url

RACINE = Path(__file__).resolve().parent.parent
NOM_VALIDE = re.compile(r"[a-z][a-z0-9_]*")

load_dotenv(RACINE / ".env")


class ConfigError(Exception):
    """Erreur de configuration, avec un message destiné à l'utilisateur."""


def variable(nom: str) -> str:
    valeur = os.environ.get(nom, "").strip()
    if not valeur:
        raise ConfigError(f"La variable {nom} est absente du fichier .env.")
    return valeur


def creer_moteur(adresse: str, lecture_seule: bool = False) -> Engine:
    url = make_url(adresse)
    dialecte = url.get_backend_name()
    if dialecte == "sqlite" and url.database and url.database != ":memory:":
        chemin = (RACINE / url.database).resolve()
        if lecture_seule and not chemin.exists():
            raise ConfigError(f"Le fichier {chemin.name} est introuvable. Lancez : python -m app.demo")
        chemin.parent.mkdir(parents=True, exist_ok=True)
        url = url.set(database=str(chemin))
    moteur = create_engine(url, pool_pre_ping=True)

    if lecture_seule:
        # Deuxième protection, en plus du compte en lecture seule : la session refuse toute écriture.
        ordre = {
            "sqlite": "PRAGMA query_only = ON",
            "postgresql": "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY",
            "mysql": "SET SESSION TRANSACTION READ ONLY",
            "mariadb": "SET SESSION TRANSACTION READ ONLY",
        }.get(dialecte)
        if ordre is None:
            raise ConfigError(f"Type de base non pris en charge : {dialecte}.")

        @event.listens_for(moteur, "connect")
        def verrouiller(connexion, _):
            curseur = connexion.cursor()
            curseur.execute(ordre)
            curseur.close()
            connexion.commit()

    return moteur


_entrepot: Engine | None = None


def entrepot() -> Engine:
    global _entrepot
    if _entrepot is None:
        _entrepot = creer_moteur(variable("DWH_URL"))
        if _entrepot.dialect.name == "sqlite":
            # Permet de consulter l'entrepôt pendant une synchronisation.
            with _entrepot.connect() as connexion:
                connexion.exec_driver_sql("PRAGMA journal_mode = WAL")
    return _entrepot


def lire_sources(chemin: Path = RACINE / "sources.yml") -> list[dict]:
    sources = yaml.safe_load(chemin.read_text(encoding="utf-8")) or []
    for source in sources:
        noms = [source["nom"], *(t["nom"] for t in source.get("tables", []))]
        if not NOM_VALIDE.fullmatch(noms[0]):
            raise ConfigError(f"Nom de source invalide : {noms[0]} (minuscules, chiffres et _ seulement).")
        if source["type"] not in ("base", "csv"):
            raise ConfigError(f"Type inconnu pour la source {source['nom']} : {source['type']}.")
    return sources


def message_sur(erreur: Exception) -> str:
    """Message d'erreur affichable : première ligne, sans mot de passe."""
    if isinstance(erreur, ConfigError):
        return str(erreur)
    origine = getattr(erreur, "orig", None) or erreur
    texte = (str(origine).splitlines() or [""])[0][:300]
    texte = re.sub(r"://[^@\s]+@", "://***@", texte)
    return f"{type(origine).__name__} : {texte}"
