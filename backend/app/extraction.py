"""Lecture des sources et copie vers la zone brute de l'entrepôt (tables raw_<source>_<table>)."""

import csv
import hashlib
import hmac
import json
import re
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from itertools import batched

from sqlalchemy import (
    BigInteger, Boolean, Column, Connection, Date, DateTime, Float, Integer, LargeBinary, MetaData, Numeric, Table, Text,
    delete, func, insert, inspect, or_, select,
)
from sqlalchemy.dialects import postgresql, sqlite

from .config import RACINE, ConfigError, creer_moteur, variable
from .modele import copie
from .selections import TableChoisie

TAILLE_LOT = 1000
# Une transaction longue peut apparaître avec une date déjà dépassée : on relit donc les dernières minutes.
CHEVAUCHEMENT = timedelta(minutes=10)
# Noms de colonnes qui contiennent souvent des données personnelles : l'interface propose de les protéger.
EMAIL = re.compile(r"e?_?mail|courriel", re.I)
PERSONNEL = re.compile(r"tel(ephone)?$|phone|mobile|prenom|first_?name|last_?name|full_?name|nom_(complet|famille)|adresse|address|naissance|birth|iban|passw|mot_de_passe|secu", re.I)
TABLE_PERSONNES = re.compile(r"client|customer|user|utilisateur|personne|contact|employe|salarie|porteur|patient|eleve|etudiant", re.I)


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


def nom_brut(source: str, table: str) -> str:
    nom = f"raw_{source}_{table}"
    # PostgreSQL limite les noms à 63 caractères.
    return nom if len(nom) <= 60 else f"{nom[:50]}_{hashlib.sha256(nom.encode()).hexdigest()[:8]}"


def protection_conseillee(table: str, colonne: str) -> str:
    if EMAIL.search(colonne):
        return "masquer"
    if PERSONNEL.search(colonne) or (colonne.lower() in ("nom", "name") and TABLE_PERSONNES.search(table)):
        return "ignorer"
    return "copier"


def _libelle_type(type_source) -> str:
    if isinstance(type_source, Boolean):
        return "oui/non"
    if isinstance(type_source, (Integer, Numeric, Float)):
        return "nombre"
    if isinstance(type_source, (Date, DateTime)):
        return "date"
    return "texte"


def lister_tables(source: dict) -> list[dict]:
    """Tables et colonnes disponibles dans une source, sans lire les données."""
    interdites = set(source.get("interdire", []))

    def colonne(table: str, nom: str, type_source, cle: bool) -> dict:
        return {
            "nom": nom, "type": _libelle_type(type_source), "cle": cle, "conseil": protection_conseillee(table, nom),
            "curseur": isinstance(type_source, (Integer, DateTime)) and not isinstance(type_source, Boolean),
        }

    if source["type"] == "csv":
        entetes, _ = _ouvrir_csv(source)
        nom = source["nom"]
        return [{"nom": nom, "colonnes": [{**colonne(nom, e, Text(), False), "curseur": False} for e in entetes if f"{nom}.{e}" not in interdites]}]

    moteur = creer_moteur(variable(source["url_env"]), lecture_seule=True)
    try:
        inspecteur = inspect(moteur)
        cles = inspecteur.get_multi_pk_constraint()
        tables = []
        for (schema, nom), colonnes in sorted(inspecteur.get_multi_columns().items(), key=lambda t: t[0][1]):
            if nom in interdites:
                continue
            cle = (cles.get((schema, nom)) or {}).get("constrained_columns") or []
            # Les fichiers et images stockés en base n'ont pas leur place dans l'entrepôt.
            gardees = [c for c in colonnes if f"{nom}.{c['name']}" not in interdites and not isinstance(c["type"], LargeBinary)]
            tables.append({"nom": nom, "colonnes": [colonne(nom, c["name"], c["type"], c["name"] in cle) for c in gardees]})
        return tables
    finally:
        moteur.dispose()


def copier_source(source: dict, choix: dict[str, TableChoisie], dwh: Connection, complet: bool) -> dict[str, int]:
    """Copie les tables choisies et renvoie le nombre de lignes lues par table."""
    if source["type"] == "csv":
        return {nom: _copier_csv(source, table, dwh) for nom, table in choix.items()}
    moteur = creer_moteur(variable(source["url_env"]), lecture_seule=True)
    try:
        with moteur.connect() as connexion:
            return {nom: _copier_table(source["nom"], table, connexion, dwh, complet) for nom, table in choix.items()}
    finally:
        moteur.dispose()


def _copier_table(nom_source: str, choix: TableChoisie, connexion: Connection, dwh: Connection, complet: bool) -> int:
    if not inspect(connexion).has_table(choix.nom):
        raise ConfigError(f"La table {choix.nom} n'existe plus dans la source.")
    origine = Table(choix.nom, MetaData(), autoload_with=connexion, resolve_fks=False)
    if absentes := set(choix.colonnes) - set(origine.c.keys()):
        raise ConfigError(f"Colonnes disparues de la table {choix.nom} : {', '.join(sorted(absentes))}.")

    masquer, curseur = set(choix.masquer), choix.curseur
    cle = [c.name for c in origine.primary_key] if curseur else []
    if curseur and not cle:
        raise ConfigError(f"La table {choix.nom} n'a plus de clé primaire.")
    colonnes = [c for c in origine.c if c.name in choix.colonnes]
    cible = Table(
        nom_brut(nom_source, choix.nom),
        MetaData(),
        *(Column(c.name, Text() if c.name in masquer else type_entrepot(c.type), primary_key=c.name in cle, autoincrement=False) for c in colonnes),
    )
    nouvelle = _preparer(cible, masquer, dwh)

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


def _preparer(cible: Table, masquer: set[str], dwh: Connection) -> bool:
    """Crée la table brute, ou la recrée si ses réglages ont changé. Renvoie True si elle est neuve."""
    signature = json.dumps({"colonnes": [[c.name, str(c.type), c.primary_key] for c in cible.c], "masquer": sorted(masquer)})
    if inspect(dwh).has_table(cible.name):
        if dwh.scalar(select(copie.c.signature).where(copie.c.nom == cible.name)) == signature:
            return False
        cible.drop(dwh)
    cible.create(dwh)
    dwh.execute(delete(copie).where(copie.c.nom == cible.name))
    dwh.execute(insert(copie).values(nom=cible.name, signature=signature))
    return True


def supprimer_copies_inutiles(utiles: set[str], dwh: Connection) -> None:
    """Efface les copies des tables que l'utilisateur ne veut plus."""
    for nom in dwh.scalars(select(copie.c.nom)).all():
        if nom not in utiles:
            Table(nom, MetaData()).drop(dwh, checkfirst=True)
            dwh.execute(delete(copie).where(copie.c.nom == nom))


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


def _ouvrir_csv(source: dict) -> tuple[list[str], Iterable[dict]]:
    chemin = RACINE / source["chemin"]
    if not chemin.exists():
        raise ConfigError(f"Le fichier {source['chemin']} est introuvable.")
    contenu = chemin.read_bytes()
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = contenu.decode("cp1252")
    lignes = texte.splitlines(keepends=True)
    if not lignes:
        raise ConfigError(f"Le fichier {source['chemin']} est vide.")
    lecteur = csv.DictReader(lignes, delimiter=max(";,\t|", key=lignes[0].count))
    entetes = [e.strip() for e in lecteur.fieldnames or []]
    if not all(entetes) or len(set(entetes)) != len(entetes):
        raise ConfigError(f"Les en-têtes de {source['chemin']} doivent être remplis et tous différents.")
    lecteur.fieldnames = entetes
    return entetes, lecteur


def _copier_csv(source: dict, choix: TableChoisie, dwh: Connection) -> int:
    entetes, lignes = _ouvrir_csv(source)
    if absentes := set(choix.colonnes) - set(entetes):
        raise ConfigError(f"Colonnes disparues de {source['chemin']} : {', '.join(sorted(absentes))}.")
    masquer = set(choix.masquer)
    secret = variable("CLE_PSEUDO") if masquer else ""
    cible = Table(nom_brut(source["nom"], choix.nom), MetaData(), *(Column(e, Text()) for e in entetes if e in choix.colonnes))
    _preparer(cible, masquer, dwh)
    dwh.execute(delete(cible))
    return _ecrire(cible, ({c.name: pseudonymiser(l[c.name], secret) if c.name in masquer else l[c.name] for c in cible.c} for l in lignes), dwh, [])
