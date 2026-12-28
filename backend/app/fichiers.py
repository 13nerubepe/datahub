"""Lecture de fichiers CSV, Excel et Parquet, dans un dossier du PC ou dans un stockage S3.

Chaque fichier (ou chaque feuille d'un classeur Excel) devient une table.
"""

import csv
import io
import math
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

import boto3
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq
from botocore.config import Config

from .config import DELAI, RACINE, ConfigError

EXTENSIONS = (".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".parquet")
MAX_FICHIERS = 100
MAX_TAILLE = 200 * 1024 * 1024
DEBUT = 1024 * 1024  # suffisant pour lire les en-têtes d'un CSV


@dataclass
class Fichier:
    nom: str  # chemin relatif, affiché avec « > »
    taille: int
    lire: Callable[[int | None], bytes]  # nombre d'octets au plus, ou None pour tout


def _chercher(source: dict) -> tuple[list[Fichier], list[str]]:
    trouves = _dans_s3(source) if source["type"] == "s3" else _dans_dossier(source)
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


def _dans_s3(source: dict) -> Iterable[Fichier]:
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


def _structure(fichier: Fichier, source: dict) -> list[tuple[str, list[tuple[str, str]]]]:
    extension = _extension(fichier, source)
    if extension == ".parquet":
        schema = pq.read_schema(io.BytesIO(_tout_lire(fichier)))
        return [(fichier.nom, list(zip(nommer(schema.names), map(_type_parquet, schema.types))))]
    if extension in (".xlsx", ".xlsm"):
        classeur = openpyxl.load_workbook(io.BytesIO(_tout_lire(fichier)), read_only=True, data_only=True)
        feuilles = [(f"{fichier.nom} : {f.title}", _lire_feuille(classeur, f.title)[0]) for f in classeur.worksheets]
        return [(nom, [(c, "texte") for c in colonnes]) for nom, colonnes in feuilles if colonnes]
    entetes, _ = _lire_csv(fichier.lire(DEBUT), fichier.nom, tronque=fichier.taille > DEBUT)
    return [(fichier.nom, [(c, "texte") for c in entetes])]


def lister(source: dict) -> tuple[list[tuple[str, list[tuple[str, str]]]], list[str]]:
    trouves, remarques = _chercher(source)

    def essayer(fichier: Fichier):
        try:
            return _structure(fichier, source), None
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
    for fichier in _chercher(source)[0]:
        extension = _extension(fichier, source)
        if extension in (".xlsx", ".xlsm") and table.startswith(f"{fichier.nom} : "):
            classeur = openpyxl.load_workbook(io.BytesIO(_tout_lire(fichier)), read_only=True, data_only=True)
            feuille = table.removeprefix(f"{fichier.nom} : ")
            if feuille in classeur.sheetnames:
                return _lire_feuille(classeur, feuille)
        elif fichier.nom == table:
            contenu = _tout_lire(fichier)
            if extension == ".parquet":
                parquet = pq.ParquetFile(io.BytesIO(contenu))
                lignes = (ligne for lot in parquet.iter_batches(1000) for ligne in zip(*(c.to_pylist() for c in lot.columns)))
                return nommer(parquet.schema_arrow.names), lignes
            return _lire_csv(contenu, fichier.nom)
    raise ConfigError(f"{table} est introuvable dans la source.")


def en_texte(valeur) -> str | None:
    if valeur is None or (isinstance(valeur, float) and math.isnan(valeur)):
        return None
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    return str(valeur)
