"""Choix de l'utilisateur : quelles tables et quelles colonnes copier depuis chaque source."""

import json

from pydantic import BaseModel
from sqlalchemy import Connection, delete, insert, select

from .config import ConfigError
from .modele import selection


class TableChoisie(BaseModel):
    nom: str
    colonnes: list[str]
    masquer: list[str] = []
    curseur: str | None = None


def lire_selection(dwh: Connection) -> dict[str, dict[str, TableChoisie]]:
    choix: dict[str, dict[str, TableChoisie]] = {}
    for ligne in dwh.execute(select(selection).order_by(selection.c.source, selection.c.nom_table)):
        choix.setdefault(ligne.source, {})[ligne.nom_table] = TableChoisie(**json.loads(ligne.definition))
    return choix


def verifier_selection(tables: list[TableChoisie], structure: list[dict]) -> None:
    connues = {t["nom"]: t for t in structure}
    for table in tables:
        if table.nom not in connues:
            raise ConfigError(f"La table {table.nom} n'existe pas ou n'est pas autorisée.")
        colonnes = {c["nom"]: c for c in connues[table.nom]["colonnes"]}
        if not table.colonnes:
            raise ConfigError(f"Gardez au moins une colonne dans la table {table.nom}.")
        if inconnues := set(table.colonnes) - set(colonnes):
            raise ConfigError(f"Colonnes inconnues ou non autorisées dans {table.nom} : {', '.join(sorted(inconnues))}.")
        if not set(table.masquer) <= set(table.colonnes):
            raise ConfigError(f"Une colonne pseudonymisée de {table.nom} n'est pas copiée.")
        if table.curseur:
            cle = {c["nom"] for c in colonnes.values() if c["cle"]}
            if not cle:
                raise ConfigError(f"{table.nom} n'a pas de clé primaire : elle doit être recopiée en entier.")
            if not colonnes.get(table.curseur, {}).get("curseur"):
                raise ConfigError(f"La colonne {table.curseur} ne permet pas de repérer les nouveautés de {table.nom}.")
            necessaires = cle | {table.curseur}
            if not necessaires <= set(table.colonnes) - set(table.masquer):
                raise ConfigError(f"Pour copier seulement les nouveautés de {table.nom}, gardez ces colonnes telles quelles : {', '.join(sorted(necessaires))}.")


def enregistrer_selection(source: str, tables: list[TableChoisie], dwh: Connection) -> None:
    dwh.execute(delete(selection).where(selection.c.source == source))
    if tables:
        dwh.execute(insert(selection), [{"source": source, "nom_table": t.nom, "definition": t.model_dump_json()} for t in tables])
