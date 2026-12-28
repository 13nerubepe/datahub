"""Copie des sources vers la zone brute de l'entrepôt (tables raw_<source>_<table>)."""

import csv
import hashlib
import hmac
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from itertools import batched

from sqlalchemy import (
    BigInteger, Boolean, Column, Connection, Date, DateTime, Float, Integer, LargeBinary, MetaData, Numeric, Table, Text,
    delete, func, inspect, or_, select,
)
from sqlalchemy.dialects import postgresql, sqlite

from .config import RACINE, ConfigError, creer_moteur, variable

TAILLE_LOT = 1000
# Une transaction longue peut apparaître avec une date déjà dépassée : on relit donc les dernières minutes.
CHEVAUCHEMENT = timedelta(minutes=10)


def pseudonymiser(valeur, cle: str) -> str | None:
    if valeur is None or not str(valeur).strip():
        return None
    return hmac.new(cle.encode(), str(valeur).strip().lower().encode(), hashlib.sha256).hexdigest()


def type_entrepot(type_source):
    if isinstance(type_source, Boolean):
        return Boolean()
    if isinstance(type_source, Integer):
        return BigInteger()
    if isinstance(type_source, Float):
        return Float()
    if isinstance(type_source, Numeric):
        return Numeric(type_source.precision, type_source.scale)
    if isinstance(type_source, DateTime):
        return DateTime(timezone=type_source.timezone)
    if isinstance(type_source, Date):
        return Date()
    return Text()


def copier_source(source: dict, dwh: Connection, complet: bool) -> dict[str, int]:
    """Copie une source et renvoie le nombre de lignes lues par table."""
    if source["type"] == "csv":
        return {source["nom"]: _copier_csv(source, dwh)}
    moteur = creer_moteur(variable(source["url_env"]), lecture_seule=True)
    try:
        with moteur.connect() as connexion:
            return {t["nom"]: _copier_table(source["nom"], t, connexion, dwh, complet) for t in source["tables"]}
    finally:
        moteur.dispose()


def _copier_table(nom_source: str, config: dict, connexion: Connection, dwh: Connection, complet: bool) -> int:
    nom = config["nom"]
    if not inspect(connexion).has_table(nom):
        raise ConfigError(f"La table {nom} n'existe pas dans la source {nom_source}.")
    origine = Table(nom, MetaData(), autoload_with=connexion)

    masquer, exclure = set(config.get("masquer", [])), set(config.get("exclure", []))
    cle = config.get("cle") or [c.name for c in origine.primary_key]
    cle = [cle] if isinstance(cle, str) else cle
    curseur = config.get("curseur")
    inconnues = (masquer | exclure | set(cle) | ({curseur} if curseur else set())) - set(origine.c.keys())
    if inconnues:
        raise ConfigError(f"Colonnes absentes de {nom_source}.{nom} : {', '.join(sorted(inconnues))}.")
    if curseur and not cle:
        raise ConfigError(f"{nom_source}.{nom} n'a pas de clé primaire : ajoutez « cle » dans sources.yml.")
    if (exclure & set(cle)) or (curseur in masquer | exclure):
        raise ConfigError(f"La clé et le curseur de {nom_source}.{nom} doivent être copiés tels quels.")

    # Les fichiers et images stockés en base n'ont pas leur place dans l'entrepôt.
    colonnes = [c for c in origine.c if c.name not in exclure and not isinstance(c.type, LargeBinary)]
    cible = Table(
        f"raw_{nom_source}_{nom}",
        MetaData(),
        *(Column(c.name, Text() if c.name in masquer else type_entrepot(c.type), primary_key=c.name in cle, autoincrement=False) for c in colonnes),
    )
    nouvelle = _preparer(cible, dwh)

    requete = select(*colonnes)
    if curseur and not complet and not nouvelle:
        dernier = dwh.scalar(select(func.max(cible.c[curseur])))
        if dernier is not None:
            if isinstance(dernier, datetime):
                dernier -= CHEVAUCHEMENT
            requete = requete.where(or_(origine.c[curseur] >= dernier, origine.c[curseur].is_(None)))
    else:
        dwh.execute(delete(cible))

    secret = variable("CLE_PSEUDO") if masquer else ""
    textes = {c.name for c in cible.c if isinstance(c.type, Text)}

    def lignes() -> Iterator[dict]:
        resultat = connexion.execution_options(stream_results=True, yield_per=TAILLE_LOT).execute(requete)
        for ligne in resultat.mappings():
            valeurs = {}
            for nom_colonne, valeur in ligne.items():
                if nom_colonne in masquer:
                    valeur = pseudonymiser(valeur, secret)
                elif nom_colonne in textes and valeur is not None:
                    valeur = str(valeur)
                valeurs[nom_colonne] = valeur
            yield valeurs

    return _ecrire(cible, lignes(), dwh, cle)


def _preparer(cible: Table, dwh: Connection) -> bool:
    """Crée la table brute, ou la recrée si les colonnes de la source ont changé. Renvoie True si elle est vide."""
    if inspect(dwh).has_table(cible.name):
        existantes = {c["name"] for c in inspect(dwh).get_columns(cible.name)}
        if existantes == set(cible.c.keys()):
            return False
        cible.drop(dwh)
    cible.create(dwh)
    return True


def _ecrire(cible: Table, lignes: Iterable[dict], dwh: Connection, cle: list[str]) -> int:
    total = 0
    dialecte = postgresql if dwh.dialect.name == "postgresql" else sqlite
    ordre = dialecte.insert(cible)
    if cle:
        autres = {c.name: ordre.excluded[c.name] for c in cible.c if c.name not in cle}
        ordre = ordre.on_conflict_do_update(index_elements=cle, set_=autres) if autres else ordre.on_conflict_do_nothing(index_elements=cle)
    for lot in batched(lignes, TAILLE_LOT):
        dwh.execute(ordre, list(lot))
        total += len(lot)
    return total


def _copier_csv(source: dict, dwh: Connection) -> int:
    chemin = RACINE / source["chemin"]
    if not chemin.exists():
        raise ConfigError(f"Le fichier {source['chemin']} est introuvable.")
    contenu = chemin.read_bytes()
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = contenu.decode("cp1252")
    lignes_texte = texte.splitlines(keepends=True)
    if not lignes_texte:
        raise ConfigError(f"Le fichier {source['chemin']} est vide.")
    separateur = max(";,\t|", key=lignes_texte[0].count)
    lecteur = csv.DictReader(lignes_texte, delimiter=separateur)
    entetes = [e.strip() for e in lecteur.fieldnames or []]
    if not all(entetes) or len(set(entetes)) != len(entetes):
        raise ConfigError(f"Les en-têtes de {source['chemin']} doivent être remplis et tous différents.")
    lecteur.fieldnames = entetes

    exclure, masquer = set(source.get("exclure", [])), set(source.get("masquer", []))
    inconnues = (exclure | masquer) - set(entetes)
    if inconnues:
        raise ConfigError(f"Colonnes absentes de {source['chemin']} : {', '.join(sorted(inconnues))}.")
    gardees = [e for e in entetes if e not in exclure]
    secret = variable("CLE_PSEUDO") if masquer else ""
    cible = Table(f"raw_{source['nom']}", MetaData(), *(Column(e, Text()) for e in gardees))
    _preparer(cible, dwh)
    dwh.execute(delete(cible))
    return _ecrire(cible, ({e: pseudonymiser(l[e], secret) if e in masquer else l[e] for e in gardees} for l in lecteur), dwh, [])
