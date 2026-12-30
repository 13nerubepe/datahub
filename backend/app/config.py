"""Lecture de la configuration : fichier .env et sources.yml."""

import base64
import hashlib
import hmac
import os
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

import yaml
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import URL, make_url

from .modele import comptes, technique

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


# --- Espaces : un entrepôt séparé par structure ------------------------------------------------------
#
# SQLite : un fichier par structure. PostgreSQL : un schéma par structure, dans la même base.

PRINCIPAL = "entrepot"  # entrepôt d'origine de cet ordinateur, repris par la première structure
COMPTES = "comptes"
ESPACE_VALIDE = re.compile(r"entrepot|comptes|structure_[0-9a-f]{12}")

_espace: ContextVar[str] = ContextVar("espace")
_ouverts: dict[str, Engine] = {}
_postgres: Engine | None = None
_ouverture = threading.RLock()


def espace_actif() -> str:
    try:
        return _espace.get()
    except LookupError as erreur:  # ne jamais deviner la structure : mieux vaut s'arrêter
        raise ConfigError("Aucune structure n'est ouverte.") from erreur


@contextmanager
def dans_espace(nom: str):
    jeton = _espace.set(nom)
    try:
        yield
    finally:
        _espace.reset(jeton)


def _schema(espace: str) -> str:
    return "public" if espace == PRINCIPAL else espace


def chemin_sqlite(espace: str) -> Path:
    principal = (RACINE / make_url(variable("DWH_URL")).database).resolve()
    return principal if espace == PRINCIPAL else principal.parent / ("comptes.db" if espace == COMPTES else f"structures/{espace}.db")


def _racine_postgres(adresse: str) -> Engine:
    global _postgres
    if _postgres is None:
        # Sans requêtes préparées, DataHub fonctionne aussi derrière un répartiteur de connexions (Neon, Supabase).
        _postgres = creer_moteur(adresse, options={"prepare_threshold": None})

        @event.listens_for(_postgres, "begin")
        def placer(connexion):
            # À chaque transaction : une connexion réutilisée ne garde jamais l'espace de la structure précédente.
            if espace := connexion.get_execution_options().get("espace"):
                connexion.exec_driver_sql(f'SET LOCAL search_path TO "{_schema(espace)}"')

    return _postgres


def ouvrir_espace(espace: str) -> Engine:
    """Ouvre un espace une seule fois et crée ses tables techniques, même si plusieurs requêtes arrivent ensemble."""
    if not ESPACE_VALIDE.fullmatch(espace):
        raise ConfigError("Espace invalide.")
    with _ouverture:
        if espace not in _ouverts:
            adresse = variable("DWH_URL")
            if make_url(adresse).get_backend_name() == "sqlite":
                moteur = creer_moteur(URL.create("sqlite", database=str(chemin_sqlite(espace))))
                _transactions_sqlite(moteur)
                # Permet de consulter l'entrepôt pendant une synchronisation.
                with moteur.connect() as connexion:
                    connexion.connection.execute("PRAGMA journal_mode = WAL")
            else:
                racine = _racine_postgres(adresse)
                with racine.begin() as connexion:
                    connexion.exec_driver_sql(f'CREATE SCHEMA IF NOT EXISTS "{_schema(espace)}"')
                moteur = racine.execution_options(espace=espace)
            (comptes if espace == COMPTES else technique).create_all(moteur)
            _ouverts[espace] = moteur
        return _ouverts[espace]


def entrepot() -> Engine:
    """Entrepôt de la structure de l'utilisateur connecté."""
    return ouvrir_espace(espace_actif())


def effacer_espace(espace: str) -> None:
    """Efface définitivement l'entrepôt d'une structure."""
    moteur = ouvrir_espace(espace)
    with _ouverture:
        if moteur.dialect.name == "sqlite":
            moteur.dispose()
            chemin = chemin_sqlite(espace)
            for suffixe in ("", "-wal", "-shm"):
                chemin.with_name(chemin.name + suffixe).unlink(missing_ok=True)
        else:
            with _racine_postgres(variable("DWH_URL")).begin() as connexion:
                connexion.exec_driver_sql(f'DROP SCHEMA "{_schema(espace)}" CASCADE')
                if espace == PRINCIPAL:
                    connexion.exec_driver_sql('CREATE SCHEMA "public"')
        _ouverts.pop(espace)


def fermer_tout() -> None:
    global _postgres
    with _ouverture:
        for moteur in _ouverts.values():
            moteur.dispose()
        _ouverts.clear()
        if _postgres is not None:
            _postgres.dispose()
        _postgres = None


def cle_pseudo() -> str:
    """Clé de pseudonymisation propre à la structure : deux structures ne peuvent pas rapprocher leurs clients."""
    cle, espace = variable("CLE_PSEUDO"), espace_actif()
    return cle if espace == PRINCIPAL else hmac.new(cle.encode(), espace.encode(), hashlib.sha256).hexdigest()


def sources_fixes(chemin: Path = RACINE / "sources.yml") -> list[dict]:
    """Sources déclarées dans sources.yml. Celles que l'utilisateur ajoute sont dans connexions.py."""
    sources = yaml.safe_load(chemin.read_text(encoding="utf-8")) or []
    for source in sources:
        if not NOM_VALIDE.fullmatch(source["nom"]) or source["nom"] in ("silver", "gold", "fichiers"):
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
