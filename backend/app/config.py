"""Lecture de la configuration : fichier .env et sources.yml."""

import base64
import hashlib
import os
import re
import threading
from pathlib import Path

import yaml
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import URL, make_url

from .modele import technique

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


_creation_cle = threading.Lock()


def coffre() -> Fernet:
    """Chiffrement des mots de passe saisis dans l'interface. La clé est créée dans .env au premier usage."""
    with _creation_cle:
        if not os.environ.get("CLE_SECRETS", "").strip():
            cle = Fernet.generate_key().decode()
            env = RACINE / ".env"
            contenu = env.read_text(encoding="utf-8") if env.exists() else ""
            lignes = [ligne for ligne in contenu.splitlines() if not ligne.startswith("CLE_SECRETS=")]
            env.write_text("\n".join([*lignes, f"CLE_SECRETS={cle}", ""]), encoding="utf-8")
            os.environ["CLE_SECRETS"] = cle
    cle = os.environ["CLE_SECRETS"].strip()
    try:
        return Fernet(cle)
    except ValueError:  # clé générée par l'hébergeur, dans un autre format
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(cle.encode()).digest()))


DELAI = 10  # secondes pour joindre un serveur
OPTIONS = {
    "sqlite": {},
    "postgresql": {"connect_timeout": DELAI},
    "mysql": {"connect_timeout": DELAI},
    "mariadb": {"connect_timeout": DELAI},
    "mssql": {"login_timeout": DELAI},
}
# Deuxième protection, en plus du compte en lecture seule : la session refuse toute écriture.
# SQL Server n'a pas d'équivalent : DataHub n'y envoie que des lectures, le compte doit faire le reste.
VERROUS = {
    "sqlite": "PRAGMA query_only = ON",
    "postgresql": "SET SESSION CHARACTERISTICS AS TRANSACTION READ ONLY",
    "mysql": "SET SESSION TRANSACTION READ ONLY",
    "mariadb": "SET SESSION TRANSACTION READ ONLY",
}


def creer_moteur(adresse: str | URL, lecture_seule: bool = False, options: dict | None = None) -> Engine:
    url = make_url(adresse)
    if url.drivername in ("postgres", "postgresql"):  # forme donnée par la plupart des hébergeurs
        url = url.set(drivername="postgresql+psycopg")
    dialecte = url.get_backend_name()
    if dialecte not in OPTIONS:
        raise ConfigError(f"Type de base non pris en charge : {dialecte}.")
    if dialecte == "sqlite" and url.database and url.database != ":memory:":
        chemin = (RACINE / url.database).resolve()
        if lecture_seule and not chemin.exists():
            raise ConfigError(f"Le fichier {chemin.name} est introuvable. Lancez : python -m app.demo")
        chemin.parent.mkdir(parents=True, exist_ok=True)
        url = url.set(database=str(chemin))
    moteur = create_engine(url, pool_pre_ping=True, connect_args=OPTIONS[dialecte] | (options or {}))

    if lecture_seule and dialecte in VERROUS:

        @event.listens_for(moteur, "connect")
        def verrouiller(connexion, _):
            curseur = connexion.cursor()
            curseur.execute(VERROUS[dialecte])
            curseur.close()
            connexion.commit()

    return moteur


def _transactions_sqlite(moteur: Engine) -> None:
    """Par défaut, Python valide seul les créations de tables SQLite. On veut pouvoir tout annuler en cas d'échec."""

    @event.listens_for(moteur, "connect")
    def desactiver(connexion, _):
        connexion.isolation_level = None

    @event.listens_for(moteur, "begin")
    def commencer(connexion):
        connexion.exec_driver_sql("BEGIN")


_entrepot: Engine | None = None
_ouverture = threading.Lock()


def entrepot() -> Engine:
    """Ouvre l'entrepôt une seule fois et crée ses tables techniques, même si plusieurs requêtes arrivent ensemble."""
    global _entrepot
    with _ouverture:
        if _entrepot is None:
            adresse = variable("DWH_URL")
            # Sans requêtes préparées, DataHub fonctionne aussi derrière un répartiteur de connexions (Neon, Supabase).
            moteur = creer_moteur(adresse, options={"prepare_threshold": None} if adresse.startswith("postgres") else None)
            if moteur.dialect.name == "sqlite":
                _transactions_sqlite(moteur)
                # Permet de consulter l'entrepôt pendant une synchronisation.
                with moteur.connect() as connexion:
                    connexion.connection.execute("PRAGMA journal_mode = WAL")
            technique.create_all(moteur)
            _entrepot = moteur
        return _entrepot


def sources_fixes(chemin: Path = RACINE / "sources.yml") -> list[dict]:
    """Sources déclarées dans sources.yml. Celles que l'utilisateur ajoute sont dans connexions.py."""
    sources = yaml.safe_load(chemin.read_text(encoding="utf-8")) or []
    for source in sources:
        if not NOM_VALIDE.fullmatch(source["nom"]) or source["nom"] in ("silver", "gold"):
            raise ConfigError(f"Nom de source invalide : {source['nom']} (minuscules, chiffres et _ seulement).")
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
