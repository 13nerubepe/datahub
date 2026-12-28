"""Lecture des tables construites : liste, lignes et données de graphique."""

from datetime import date
from decimal import Decimal

from sqlalchemy import Connection, MetaData, Table, Text, cast, func, inspect, select

from .config import ConfigError
from .EDA import Recette, lire_recettes

MAX_SERIES = 5
MAX_BARRES = 12


def _simple(valeur):
    return float(valeur) if isinstance(valeur, Decimal) else valeur.isoformat() if isinstance(valeur, date) else valeur


def _trouver(nom: str, dwh: Connection) -> tuple[Table, Recette]:
    recette = next((r for r in lire_recettes(dwh) if r.nom == nom), None)
    if recette is None or not inspect(dwh).has_table(f"{recette.niveau}_{nom}"):
        raise ConfigError(f"La table {nom} n'est pas encore construite.")
    return Table(f"{recette.niveau}_{nom}", MetaData(), autoload_with=dwh), recette


def lister(dwh: Connection) -> list[dict]:
    resultat = []
    for recette in sorted(lire_recettes(dwh), key=lambda r: (r.niveau, r.nom)):  # gold d'abord
        if inspect(dwh).has_table(f"{recette.niveau}_{recette.nom}"):
            table = Table(f"{recette.niveau}_{recette.nom}", MetaData(), autoload_with=dwh)
            types = {c.nom: c.type for c in recette.colonnes}
            colonnes = [{"nom": c.name, "type": types.get(c.name, "texte")} for c in table.c]
            resultat.append({"nom": recette.nom, "niveau": recette.niveau, "colonnes": colonnes, "lignes": dwh.scalar(select(func.count()).select_from(table))})
    return resultat


def lire_lignes(nom: str, debut: int, nombre: int, dwh: Connection) -> list[dict]:
    table, _ = _trouver(nom, dwh)
    ordre = [c for c in table.c]
    return [{k: _simple(v) for k, v in l.items()} for l in dwh.execute(select(table).order_by(*ordre).offset(debut).limit(nombre)).mappings()]


def graphique(nom: str, axe: str, mesure: str | None, serie: str | None, dwh: Connection) -> dict:
    """Somme d'une colonne (ou nombre de lignes) par valeur de l'axe. Les dates sont regroupées par mois."""
    table, recette = _trouver(nom, dwh)
    types = {c.nom: c.type for c in recette.colonnes}
    for colonne in filter(None, (axe, mesure, serie)):
        if colonne not in table.c or colonne not in types:
            raise ConfigError(f"La colonne {colonne} n'existe pas dans {nom}.")
    if mesure and types[mesure] != "nombre":
        raise ConfigError(f"La colonne {mesure} n'est pas un nombre.")

    def groupe(colonne: str):
        return func.substr(cast(table.c[colonne], Text), 1, 7) if types[colonne] == "date" else table.c[colonne]

    valeur = func.coalesce(func.sum(table.c[mesure]), 0) if mesure else func.count()
    total = float(dwh.scalar(select(valeur).select_from(table)) or 0)
    x = groupe(axe).label("x")
    chronologique = types[axe] == "date"
    requete = select(x, valeur.label("v")).group_by(x)
    if chronologique:
        # Les 36 derniers mois au plus.
        barres = [l.x for l in dwh.execute(requete.where(table.c[axe].is_not(None)).order_by(x.desc()).limit(36))][::-1]
    else:
        barres = [l.x for l in dwh.execute(requete.order_by(valeur.desc()).limit(MAX_BARRES))]

    if not serie or serie == axe:
        valeurs = {l.x: float(l.v) for l in dwh.execute(requete)}
        series = [{"nom": None, "valeurs": [valeurs.get(b, 0) for b in barres]}]
    else:
        s = groupe(serie).label("s")
        noms = [l.s for l in dwh.execute(select(s, valeur).group_by(s).order_by(valeur.desc()))]
        principaux = noms if len(noms) <= MAX_SERIES else noms[: MAX_SERIES - 1]
        sommes: dict = {}
        for l in dwh.execute(select(x, s, valeur.label("v")).group_by(x, s)):
            cle = (l.x, l.s if l.s in principaux else "Autres")
            sommes[cle] = sommes.get(cle, 0) + float(l.v)
        affichees = principaux if len(noms) <= MAX_SERIES else [*principaux, "Autres"]
        series = [{"nom": "(vide)" if n is None else str(_simple(n)), "valeurs": [sommes.get((b, n), 0) for b in barres]} for n in affichees]
    return {"total": total, "par_mois": chronologique, "libelles": ["(vide)" if b is None else str(_simple(b)) for b in barres], "series": series}
