"""Lecture des sources et copie vers le niveau Bronze de l'entrepôt (tables bronze_<source>_<table>)."""

import hashlib
import hmac
import json
import re
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta
from itertools import batched

from sqlalchemy import (
    BigInteger, Boolean, Column, Connection, Date, DateTime, Engine, Float, Integer, LargeBinary, MetaData, Numeric, Table, Text,
    delete, func, insert, inspect, or_, select,
)
from sqlalchemy.dialects import postgresql, sqlite

from . import fichiers
from .config import ConfigError, creer_moteur, variable
from .modele import copie
from .securite import exiger_adresse_publique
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
    nom = f"bronze_{source}_{table}"
    # PostgreSQL limite les noms à 63 caractères, et un nom de fichier peut contenir n'importe quoi.
    if len(nom) <= 60 and re.fullmatch(r"\w+", nom, flags=re.ASCII):
        return nom
    return f"{re.sub(r'[^A-Za-z0-9]+', '_', nom)[:50]}_{hashlib.sha256(nom.encode()).hexdigest()[:8]}"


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


def ouvrir_base(source: dict) -> Engine:
    adresse = source.get("url") or variable(source["url_env"])
    if source.get("url") is not None:
        exiger_adresse_publique(source["url"].host)
    return creer_moteur(adresse, lecture_seule=True, options=source.get("options"))


def lister_tables(source: dict) -> tuple[list[dict], list[str]]:
    """Tables et colonnes disponibles dans une source, sans copier les données, et remarques éventuelles."""
    interdites = set(source.get("interdire", []))
    if source["type"] != "base":
        structure, remarques = fichiers.lister(source)
        tables = [
            {
                "nom": nom,
                "colonnes": [
                    {"nom": c, "type": t, "cle": False, "conseil": protection_conseillee(nom, c), "curseur": False}
                    for c, t in colonnes if f"{nom}.{c}" not in interdites
                ],
            }
            for nom, colonnes in structure if nom not in interdites
        ]
        return tables, remarques

    moteur, schema = ouvrir_base(source), source.get("schema")
    try:
        inspecteur = inspect(moteur)
        cles = inspecteur.get_multi_pk_constraint(schema=schema)
        tables = []
        for (s, nom), colonnes in sorted(inspecteur.get_multi_columns(schema=schema).items(), key=lambda t: t[0][1]):
            if nom in interdites:
                continue
            cle = (cles.get((s, nom)) or {}).get("constrained_columns") or []
            tables.append({
                "nom": nom,
                "colonnes": [
                    {
                        "nom": c["name"], "type": _libelle_type(c["type"]), "cle": c["name"] in cle, "conseil": protection_conseillee(nom, c["name"]),
                        "curseur": isinstance(c["type"], (Integer, DateTime)) and not isinstance(c["type"], Boolean),
                    }
                    # Les fichiers et images stockés en base n'ont pas leur place dans l'entrepôt.
                    for c in colonnes if f"{nom}.{c['name']}" not in interdites and not isinstance(c["type"], LargeBinary)
                ],
            })
        return tables, []
    finally:
        moteur.dispose()


def copier_source(source: dict, choix: dict[str, TableChoisie], dwh: Connection, complet: bool) -> dict[str, int]:
    """Copie les tables choisies et renvoie le nombre de lignes lues par table."""
    if source["type"] != "base":
        return {nom: _copier_fichier(source, table, dwh) for nom, table in choix.items()}
    moteur = ouvrir_base(source)
    try:
        with moteur.connect() as connexion:
            return {nom: _copier_table(source, table, connexion, dwh, complet) for nom, table in choix.items()}
    finally:
        moteur.dispose()


def _copier_table(source: dict, choix: TableChoisie, connexion: Connection, dwh: Connection, complet: bool) -> int:
    schema = source.get("schema")
    if not inspect(connexion).has_table(choix.nom, schema=schema):
        raise ConfigError(f"La table {choix.nom} n'existe plus dans la source.")
    origine = Table(choix.nom, MetaData(), schema=schema, autoload_with=connexion, resolve_fks=False)
    if absentes := set(choix.colonnes) - set(origine.c.keys()):
        raise ConfigError(f"Colonnes disparues de la table {choix.nom} : {', '.join(sorted(absentes))}.")

    masquer, curseur = set(choix.masquer), choix.curseur
    cle = [c.name for c in origine.primary_key] if curseur else []
    if curseur and not cle:
        raise ConfigError(f"La table {choix.nom} n'a plus de clé primaire.")
    colonnes = [c for c in origine.c if c.name in choix.colonnes]
    cible = Table(
        nom_brut(source["nom"], choix.nom),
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


def _copier_fichier(source: dict, choix: TableChoisie, dwh: Connection) -> int:
    entetes, lignes = fichiers.ouvrir(source, choix.nom)
    if absentes := set(choix.colonnes) - set(entetes):
        raise ConfigError(f"Colonnes disparues de {choix.nom} : {', '.join(sorted(absentes))}.")
    masquer = set(choix.masquer)
    secret = variable("CLE_PSEUDO") if masquer else ""
    # Tout est gardé en texte : le type est choisi à l'étape de traitement.
    cible = Table(nom_brut(source["nom"], choix.nom), MetaData(), *(Column(e, Text()) for e in entetes if e in choix.colonnes))
    _preparer(cible, masquer, dwh)
    dwh.execute(delete(cible))
    places = [(e, i) for i, e in enumerate(entetes) if e in cible.c]

    def valeurs() -> Iterator[dict]:
        for ligne in lignes:
            textes = {e: fichiers.en_texte(ligne[i]) if i < len(ligne) else None for e, i in places}
            if any(v is not None for v in textes.values()):
                yield {e: pseudonymiser(v, secret) if e in masquer else v for e, v in textes.items()}

    return _ecrire(cible, valeurs(), dwh, [])
