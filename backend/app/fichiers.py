"""Lecture de fichiers CSV, Excel, Parquet et JSON : dossier du PC, stockage S3 ou portail web.

Chaque fichier (ou chaque feuille d'un classeur Excel) devient une table.
"""

import csv
import hashlib
import io
import math
import re
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import islice
from pathlib import Path

import boto3
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq
from botocore.config import Config
from sqlalchemy import Connection, LargeBinary, delete, func, insert, select

from . import web
from .config import DELAI, RACINE, ConfigError, ouvrir_espace
from .modele import fichier as envoye
from .securite import en_ligne, exiger_adresse_publique

EXTENSIONS = (".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".parquet", ".json")
MAX_FICHIERS = 100
# Un hébergement gratuit a très peu de mémoire.
MAX_TAILLE = (25 if en_ligne() else 200) * 1024 * 1024
DEBUT = 1024 * 1024  # suffisant pour lire les en-têtes d'un CSV


@dataclass
class Fichier:
    nom: str  # chemin relatif, affiché avec « > »
    taille: int
    lire: Callable[[int | None], bytes]  # nombre d'octets au plus, ou None pour tout


def _chercher(source: dict) -> tuple[list[Fichier], list[str]]:
    trouves = {"s3": _dans_s3, "envoi": _envoyes}.get(source["type"], _dans_dossier)(source)
    liste = list(islice(trouves, MAX_FICHIERS + 1))
    remarques = [f"Seuls les {MAX_FICHIERS} premiers fichiers sont affichés. Précisez un sous-dossier."] if len(liste) > MAX_FICHIERS else []
    return liste[:MAX_FICHIERS], remarques


def _dans_dossier(source: dict) -> Iterable[Fichier]:
    racine = Path(source["chemin"]).expanduser()
    if source["type"] == "csv":  # un seul fichier, déclaré dans sources.yml
        chemin = RACINE / racine
        if not chemin.is_file():
            raise ConfigError(f"Le fichier {source['chemin']} est introuvable.")
        yield _fichier_local(source["nom"], chemin)
        return
    if not racine.is_absolute() or not racine.is_dir():
        raise ConfigError(f"Le dossier {source['chemin']} est introuvable. Indiquez son chemin complet, par exemple C:\\Users\\moi\\Documents\\exports.")
    for chemin in sorted(racine.rglob("*")):
        # « ~$ » : fichier temporaire d'Excel pendant qu'un classeur est ouvert.
        if chemin.suffix.lower() in EXTENSIONS and not chemin.name.startswith(("~$", ".")) and chemin.is_file():
            yield _fichier_local(chemin.relative_to(racine).as_posix().replace("/", " > "), chemin)


def _fichier_local(nom: str, chemin: Path) -> Fichier:
    def lire(limite: int | None) -> bytes:
        with chemin.open("rb") as f:
            return f.read() if limite is None else f.read(limite)

    return Fichier(nom, chemin.stat().st_size, lire)


def _envoyes(source: dict) -> Iterable[Fichier]:
    """Fichiers envoyés depuis le navigateur, gardés dans l'entrepôt de la structure."""
    moteur = ouvrir_espace(source["espace"])

    def lecteur(nom: str) -> Callable[[int | None], bytes]:
        def lire(limite: int | None) -> bytes:
            contenu = envoye.c.contenu if limite is None else func.substr(envoye.c.contenu, 1, limite, type_=LargeBinary)
            with moteur.connect() as connexion:
                return bytes(connexion.scalar(select(contenu).where(envoye.c.nom == nom)) or b"")

        return lire

    with moteur.connect() as connexion:
        presents = connexion.execute(select(envoye.c.nom, envoye.c.taille).order_by(envoye.c.nom)).all()
    for nom, taille in presents:
        yield Fichier(nom, taille, lecteur(nom))


MAX_TOTAL = (100 if en_ligne() else 1000) * 1024 * 1024


def recevoir(nom: str, contenu: bytes, dwh: Connection) -> str:
    """Enregistre un fichier envoyé. Le même nom remplace l'ancien fichier."""
    # Le nom devient un nom de table : ni dossier, ni caractère de séparation.
    propre = " ".join(re.sub(r"[/\\\x00-\x1f]+", " ", nom).split())
    if Path(propre).suffix.lower() not in EXTENSIONS:
        raise ConfigError("Format non pris en charge. Envoyez un fichier Excel (.xlsx), CSV, Parquet ou JSON.")
    if not 5 <= len(propre) <= 120:
        raise ConfigError("Le nom du fichier est trop long. Raccourcissez-le.")
    if not contenu:
        raise ConfigError("Ce fichier est vide.")
    autres = dwh.scalar(select(func.coalesce(func.sum(envoye.c.taille), 0)).where(envoye.c.nom != propre))
    if autres + len(contenu) > MAX_TOTAL:
        raise ConfigError(f"L'espace réservé aux fichiers est plein ({MAX_TOTAL // 1024 // 1024} Mo). Retirez d'anciens fichiers.")
    try:
        structure = _structure(Fichier(propre, len(contenu), lambda limite: contenu if limite is None else contenu[:limite]), {}, Path(propre).suffix.lower())
    except ConfigError:
        raise
    except Exception as erreur:
        raise ConfigError(f"{propre} est illisible. Ouvrez-le, enregistrez-le de nouveau, puis réessayez.") from erreur
    if not structure:
        raise ConfigError(f"{propre} ne contient aucune colonne.")
    dwh.execute(delete(envoye).where(envoye.c.nom == propre))
    dwh.execute(insert(envoye).values(
        nom=propre, taille=len(contenu), empreinte=hashlib.sha256(contenu).hexdigest(), ajoute_le=datetime.now(UTC).replace(tzinfo=None), contenu=contenu,
    ))
    return propre


def _dans_s3(source: dict) -> Iterable[Fichier]:
    if source.get("serveur"):
        exiger_adresse_publique(source["serveur"])
    client = boto3.client(
        "s3",
        region_name=source["region"],
        endpoint_url=source.get("serveur") or None,
        aws_access_key_id=source["cle_acces"],
        aws_secret_access_key=source["cle_secrete"],
        config=Config(connect_timeout=DELAI, read_timeout=60, retries={"max_attempts": 2}),
    )
    bucket, prefixe = source["bucket"], (source.get("dossier") or "").strip("/")
    prefixe = f"{prefixe}/" if prefixe else ""

    def lecteur(cle: str, taille: int) -> Callable[[int | None], bytes]:
        def lire(limite: int | None) -> bytes:
            plage = {} if limite is None or taille <= limite else {"Range": f"bytes=0-{limite - 1}"}
            return client.get_object(Bucket=bucket, Key=cle, **plage)["Body"].read()

        return lire

    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefixe):
        for objet in page.get("Contents", []):
            if objet["Key"].lower().endswith(EXTENSIONS):
                yield Fichier(objet["Key"].removeprefix(prefixe).replace("/", " > "), objet["Size"], lecteur(objet["Key"], objet["Size"]))


def _extension(fichier: Fichier, source: dict) -> str:
    return ".csv" if source["type"] == "csv" else Path(fichier.nom).suffix.lower()


def _tout_lire(fichier: Fichier) -> bytes:
    if fichier.taille > MAX_TAILLE:
        raise ConfigError(f"{fichier.nom} dépasse {MAX_TAILLE // 1024 // 1024} Mo.")
    return fichier.lire(None)


def nommer(entetes: Iterable) -> list[str]:
    """Noms de colonnes utilisables : jamais vides ni en double."""
    noms: list[str] = []
    for i, entete in enumerate(entetes, 1):
        nom = base = " ".join(str(entete).split()) if entete is not None and str(entete).strip() else f"colonne_{i}"
        n = 2
        while nom in noms:
            nom, n = f"{base} ({n})", n + 1
        noms.append(nom)
    return noms


def _lire_csv(contenu: bytes, nom: str, tronque: bool = False) -> tuple[list[str], Iterable[list]]:
    if tronque:
        contenu = contenu[: contenu.rfind(b"\n") + 1]
    try:
        texte = contenu.decode("utf-8-sig")
    except UnicodeDecodeError:
        texte = contenu.decode("cp1252", errors="replace")
    premiere = texte.lstrip("\r\n").splitlines()[:1]
    if not premiere:
        raise ConfigError(f"{nom} est vide.")
    lecteur = csv.reader(io.StringIO(texte.lstrip("\r\n"), newline=""), delimiter=max(";,\t|", key=premiere[0].count))
    return nommer(next(lecteur)), lecteur


def _lire_feuille(classeur, feuille: str) -> tuple[list[str], Iterable[tuple]]:
    lignes = classeur[feuille].iter_rows(values_only=True)
    entetes = list(next(lignes, ()))
    while entetes and entetes[-1] is None:
        entetes.pop()
    return nommer(entetes), lignes


def _type_parquet(t: pa.DataType) -> str:
    if pa.types.is_boolean(t):
        return "oui/non"
    if pa.types.is_integer(t) or pa.types.is_floating(t) or pa.types.is_decimal(t):
        return "nombre"
    return "date" if pa.types.is_date(t) or pa.types.is_timestamp(t) else "texte"


def _lire_json(lignes: list[dict]) -> tuple[list[str], list[list], list[str]]:
    """En-têtes, lignes et types. Toutes les lignes sont parcourues, car elles n'ont pas toujours les mêmes champs."""
    cles = list(dict.fromkeys(cle for ligne in lignes for cle in ligne))
    types = []
    for cle in cles:
        valeurs = [ligne[cle] for ligne in lignes if ligne.get(cle) is not None]
        booleens = [isinstance(v, bool) for v in valeurs]
        types.append(
            "oui/non" if valeurs and all(booleens) else "nombre" if valeurs and not any(booleens) and all(isinstance(v, (int, float)) for v in valeurs) else "texte"
        )
    return nommer(cles), [[ligne.get(cle) for cle in cles] for ligne in lignes], types


def _structure(fichier: Fichier, source: dict, extension: str) -> list[tuple[str, list[tuple[str, str]]]]:
    if extension == ".json":
        lignes = web.trouver_lignes(web.decoder(_tout_lire(fichier), fichier.nom), source.get("emplacement"), fichier.nom)
        if not lignes:
            raise ConfigError(f"{fichier.nom} ne contient aucune ligne.")
        entetes, _, types = _lire_json(lignes)
        return [(fichier.nom, list(zip(entetes, types)))]
    if extension == ".parquet":
        schema = pq.read_schema(io.BytesIO(_tout_lire(fichier)))
        return [(fichier.nom, list(zip(nommer(schema.names), map(_type_parquet, schema.types))))]
    if extension in (".xlsx", ".xlsm"):
        classeur = openpyxl.load_workbook(io.BytesIO(_tout_lire(fichier)), read_only=True, data_only=True)
        feuilles = [(f"{fichier.nom} : {f.title}", _lire_feuille(classeur, f.title)[0]) for f in classeur.worksheets]
        return [(nom, [(c, "texte") for c in colonnes]) for nom, colonnes in feuilles if colonnes]
    entetes, _ = _lire_csv(fichier.lire(DEBUT), fichier.nom, tronque=fichier.taille > DEBUT)
    return [(fichier.nom, [(c, "texte") for c in entetes])]


def _format_web(source: dict, nom: str, adresse: str, entetes_seuls: bool) -> tuple[Fichier, str]:
    contenu, extension, _ = web.Portail(source).telecharger(adresse, nom, MAX_TAILLE, DEBUT if entetes_seuls else None)
    coupe = entetes_seuls and extension == ".csv" and len(contenu) > DEBUT
    return Fichier(nom, DEBUT + 1 if coupe else len(contenu), lambda limite: contenu if limite is None else contenu[:limite]), extension


def _structure_web(source: dict, nom: str, adresse: str):
    fichier, extension = _format_web(source, nom, adresse, entetes_seuls=True)
    return _structure(fichier, source, extension)


def lister(source: dict) -> tuple[list[tuple[str, list[tuple[str, str]]]], list[str]]:
    if source["type"] == "web":
        trouves, remarques = web.lire_adresses(source["adresses"]), []
    else:
        trouves, remarques = _chercher(source)

    def essayer(fichier):
        if isinstance(fichier, tuple):
            nom, adresse = fichier
            try:
                return _structure_web(source, nom, adresse), None
            except ConfigError as erreur:
                return [], str(erreur)
            except Exception as erreur:
                return [], f"{nom} : contenu illisible ({type(erreur).__name__})."
        try:
            return _structure(fichier, source, _extension(fichier, source)), None
        except ConfigError as erreur:
            return [], f"Fichier ignoré. {erreur}"
        except Exception as erreur:  # un fichier abîmé ne doit pas cacher les autres
            return [], f"Fichier illisible, ignoré : {fichier.nom} ({type(erreur).__name__})."

    tables = []
    with ThreadPoolExecutor(8) as taches:
        for structure, remarque in taches.map(essayer, trouves):
            tables.extend(structure)
            if remarque:
                remarques.append(remarque)
    return tables, remarques


def ouvrir(source: dict, table: str) -> tuple[list[str], Iterable]:
    """En-têtes et lignes d'une table. Le fichier est relu en entier à chaque copie."""
    if source["type"] == "web":
        for nom, adresse in web.lire_adresses(source["adresses"]):
            if table == nom or table.startswith(f"{nom} : "):
                fichier, extension = _format_web(source, nom, adresse, entetes_seuls=False)
                if extension == ".json":
                    # Relit la première page, puis suit les suivantes.
                    return _lire_json(list(web.Portail(source).objets(adresse, nom, source.get("emplacement"), MAX_TAILLE)))[:2]
                if resultat := _contenu(fichier, extension, table, source):
                    return resultat
    else:
        for fichier in _chercher(source)[0]:
            if table == fichier.nom or table.startswith(f"{fichier.nom} : "):
                if resultat := _contenu(fichier, _extension(fichier, source), table, source):
                    return resultat
    raise ConfigError(f"{table} est introuvable dans la source.")


def _contenu(fichier: Fichier, extension: str, table: str, source: dict) -> tuple[list[str], Iterable] | None:
    if extension in (".xlsx", ".xlsm"):
        classeur = openpyxl.load_workbook(io.BytesIO(_tout_lire(fichier)), read_only=True, data_only=True)
        feuille = table.removeprefix(f"{fichier.nom} : ")
        return _lire_feuille(classeur, feuille) if feuille in classeur.sheetnames else None
    if table != fichier.nom:
        return None
    contenu = _tout_lire(fichier)
    if extension == ".parquet":
        parquet = pq.ParquetFile(io.BytesIO(contenu))
        lignes = (ligne for lot in parquet.iter_batches(1000) for ligne in zip(*(c.to_pylist() for c in lot.columns)))
        return nommer(parquet.schema_arrow.names), lignes
    if extension == ".json":
        return _lire_json(web.trouver_lignes(web.decoder(contenu, fichier.nom), source.get("emplacement"), fichier.nom))[:2]
    return _lire_csv(contenu, fichier.nom)


def en_texte(valeur) -> str | None:
    if valeur is None or (isinstance(valeur, float) and math.isnan(valeur)):
        return None
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    return str(valeur)
