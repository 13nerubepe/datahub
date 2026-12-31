"""Data warehouse complet en un fichier .sql, à importer dans la base d'une autre application (Spring Boot, Laravel, Django…)."""

from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from sqlalchemy import Date, MetaData, Numeric, Table, inspect, select

from .config import ConfigError, ouvrir_espace
from .EDA import lire_recettes

LOT = 500  # lignes par INSERT : assez pour aller vite, sans dépasser la taille acceptée par MySQL
Base = Literal["postgresql", "mysql"]
# TEXT ne peut pas servir d'index en MySQL, mais une valeur plus longue que VARCHAR serait refusée : TEXT ne perd rien.
TYPES = {"postgresql": {"cle": "BIGINT PRIMARY KEY", "nombre": "NUMERIC", "date": "DATE", "texte": "TEXT"},
         "mysql": {"cle": "BIGINT PRIMARY KEY", "nombre": "DECIMAL(38,10)", "date": "DATE", "texte": "LONGTEXT"}}
DEBUT = {
    "postgresql": "SET client_encoding TO 'UTF8';\nSET standard_conforming_strings TO on;\nBEGIN;\n",
    # Sans ce mode, MySQL lit la barre oblique inversée comme un caractère spécial.
    "mysql": "SET NAMES utf8mb4;\nSET @ancien_mode = @@SESSION.sql_mode;\nSET SESSION sql_mode = CONCAT(@@SESSION.sql_mode, ',NO_BACKSLASH_ESCAPES');\nSTART TRANSACTION;\n",
}
FIN = {"postgresql": "COMMIT;\n", "mysql": "COMMIT;\nSET SESSION sql_mode = @ancien_mode;\n"}


def _valeur(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, Decimal):
        return f"{v.normalize():f}"
    if isinstance(v, (int, float)):
        return repr(v)
    texte = v.isoformat() if isinstance(v, date) else str(v)
    return "'" + texte.replace("\x00", "").replace("'", "''") + "'"


def ecrire(espace: str, base: Base, detail: bool) -> Iterator[str]:
    """Une ligne « id » est ajoutée à chaque table, car une application a besoin d'une clé primaire."""
    connexion = ouvrir_espace(espace).connect()
    try:
        inspecteur = inspect(connexion)
        noms = [f"{r.niveau}_{r.nom}" for r in sorted(lire_recettes(connexion), key=lambda r: (r.niveau, r.nom)) if r.niveau == "gold" or detail]
        tables = [Table(n, MetaData(), autoload_with=connexion) for n in noms if inspecteur.has_table(n)]
        if not tables:
            raise ConfigError("Le data warehouse est vide. Préparez d'abord vos rapports.")
    except BaseException:
        connexion.close()
        raise

    def nom_sql(nom: str) -> str:
        return f"`{nom}`" if base == "mysql" else f'"{nom}"'

    def produire() -> Iterator[str]:
        with connexion:
            yield f"-- Data warehouse DataHub du {datetime.now(UTC):%Y-%m-%d}, pour {'MySQL ou MariaDB' if base == 'mysql' else 'PostgreSQL'}.\n"
            yield "-- Attention : les tables du même nom déjà présentes sont remplacées.\n\n" + DEBUT[base]
            types = TYPES[base]
            for table in tables:
                cle = "id" if "id" not in table.c else "datahub_id"
                colonnes = [f"{nom_sql(cle)} {types['cle']}"]
                colonnes += [f"{nom_sql(c.name)} {types['date' if isinstance(c.type, Date) else 'nombre' if isinstance(c.type, Numeric) else 'texte']}" for c in table.c]
                suffixe = " DEFAULT CHARSET=utf8mb4" if base == "mysql" else ""
                yield f"\nDROP TABLE IF EXISTS {nom_sql(table.name)};\nCREATE TABLE {nom_sql(table.name)} (\n  " + ",\n  ".join(colonnes) + f"\n){suffixe};\n"
                debut = f"INSERT INTO {nom_sql(table.name)} ({', '.join(nom_sql(n) for n in (cle, *table.c.keys()))}) VALUES\n"
                rang = 0
                resultat = connexion.execution_options(stream_results=True, yield_per=LOT).execute(select(table).order_by(*table.c))
                for lot in resultat.partitions(LOT):
                    lignes = [f"({', '.join([str(rang + i), *map(_valeur, ligne)])})" for i, ligne in enumerate(lot, 1)]
                    rang += len(lignes)
                    yield debut + ",\n".join(lignes) + ";\n"
            yield "\n" + FIN[base]

    return produire()
