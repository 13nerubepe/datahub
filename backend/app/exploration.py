"""Lecture des tables construites : liste, lignes et données de graphique."""

import math
from datetime import date
from decimal import Decimal

from sqlalchemy import Connection, MetaData, Table, Text, cast, delete, func, insert, inspect, select

from .config import ConfigError
from .EDA import Recette, lire_recettes
from .modele import forme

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
    agregat = next((c.agregat for c in recette.colonnes if c.nom == mesure), None)
    # Additionner des moyennes ou des nombres de clients distincts n'a pas de sens : certaines formes sont alors exclues.
    additif = agregat in (None, "somme", "nombre")
    return tracer(table, groupe(axe), table.c[axe] if types[axe] == "date" else None, valeur, groupe(serie) if serie and serie != axe else None, additif, [], dwh)


def tracer(table: Table, axe, date_axe, valeur, serie, additif: bool, ou: list, dwh: Connection, par_jour: bool = False) -> dict:
    """Valeur par groupe de l'axe. date_axe : colonne d'origine si l'axe est un mois ou un jour, sinon None. ou : conditions sur les lignes."""
    total = float(dwh.scalar(select(valeur).select_from(table).where(*ou)) or 0)
    x, chronologique = axe.label("x"), date_axe is not None
    requete = select(x, valeur.label("v")).select_from(table).where(*ou).group_by(x)
    if chronologique:
        # Les 36 derniers mois au plus.
        barres = [l.x for l in dwh.execute(requete.where(date_axe.is_not(None)).order_by(x.desc()).limit(62 if par_jour else 36))][::-1]
    else:
        barres = [l.x for l in dwh.execute(requete.order_by(valeur.desc()).limit(MAX_BARRES))]

    if serie is None:
        valeurs = {l.x: float(l.v or 0) for l in dwh.execute(requete)}
        series = [{"nom": None, "valeurs": [valeurs.get(b, 0) for b in barres]}]
    else:
        s = serie.label("s")
        noms = [l.s for l in dwh.execute(select(s, valeur).select_from(table).where(*ou).group_by(s).order_by(valeur.desc()))]
        principaux = noms if len(noms) <= MAX_SERIES else noms[: MAX_SERIES - 1]
        sommes: dict = {}
        for l in dwh.execute(select(x, s, valeur.label("v")).select_from(table).where(*ou).group_by(x, s)):
            cle = (l.x, l.s if l.s in principaux else "Autres")
            sommes[cle] = sommes.get(cle, 0) + float(l.v or 0)
        affichees = principaux if len(noms) <= MAX_SERIES else [*principaux, "Autres"]
        series = [{"nom": "(vide)" if n is None else str(_simple(n)), "valeurs": [sommes.get((b, n), 0) for b in barres]} for n in affichees]
    groupes = dwh.scalar(select(func.count()).select_from(select(x).select_from(table).where(*ou).group_by(x).subquery()))
    return {
        "total": total, "par_mois": chronologique and not par_jour, "additif": additif, "complet": len(barres) == groupes, **({"ordonne": True} if par_jour else {}),
        "libelles": ["(vide)" if b is None else str(_simple(b)) for b in barres], "series": series,
    }


MAX_POINTS = 2000


def _colonnes_nombre(nom: str, noms: list[str], dwh: Connection) -> list:
    table, recette = _trouver(nom, dwh)
    types = {c.nom: c.type for c in recette.colonnes}
    for colonne in noms:
        if colonne not in table.c or types.get(colonne) != "nombre":
            raise ConfigError(f"La colonne {colonne} n'est pas un nombre.")
    return [table.c[n] for n in noms]


def nuage(nom: str, x: str, y: str, dwh: Connection) -> dict:
    """Une ligne par point, pour voir si deux nombres évoluent ensemble."""
    a, b = _colonnes_nombre(nom, [x, y], dwh)
    remplies = [a.is_not(None), b.is_not(None)]
    points = [[float(l[0]), float(l[1])] for l in dwh.execute(select(a, b).where(*remplies).limit(MAX_POINTS))]
    return {"points": points, "lignes": dwh.scalar(select(func.count()).select_from(a.table).where(*remplies))}


def _pas_rond(brut: float) -> float:
    ordre = 10 ** math.floor(math.log10(brut))
    return next(m * ordre for m in (1, 2, 5, 10) if m * ordre >= brut * 0.999)


def repartition(nom: str, colonne: str, dwh: Connection) -> dict:
    """Nombre de lignes par tranche de valeurs."""
    (c,) = _colonnes_nombre(nom, [colonne], dwh)
    petit, grand, nombre = dwh.execute(select(func.min(c), func.max(c), func.count(c))).one()
    base = {"total": nombre, "par_mois": False, "additif": True, "complet": True, "ordonne": True}
    if not nombre:
        return {**base, "libelles": [], "series": [{"nom": None, "valeurs": []}]}
    petit, grand = float(petit), float(grand)
    pas = _pas_rond((grand - petit) / 10) if grand > petit else 1
    depart = math.floor(petit / pas)
    tranches = [0] * (math.floor(grand / pas) - depart + 1)
    for (valeur,) in dwh.execute(select(c).where(c.is_not(None)), execution_options={"stream_results": True, "yield_per": 5000}):
        tranches[min(max(math.floor(float(valeur) / pas) - depart, 0), len(tranches) - 1)] += 1

    def ecrire(n: float) -> str:
        return f"{round(n, 6):,.6f}".rstrip("0").rstrip(".").replace(",", " ").replace(".", ",")

    libelles = [ecrire(petit)] if grand == petit else [f"{ecrire((depart + i) * pas)} à {ecrire((depart + i + 1) * pas)}" for i in range(len(tranches))]
    return {**base, "libelles": libelles, "series": [{"nom": None, "valeurs": tranches}]}


# --- Forme de graphique choisie par la structure ----------------------------------------------------

FORMES = ("barres", "barres_horizontales", "courbe", "aires", "secteurs", "barres_empilees", "barres_groupees", "radar", "chiffre", "tableau")


def lire_formes(dwh: Connection) -> dict[str, str]:
    return dict(dwh.execute(select(forme.c.nom, forme.c.forme)).all())


def enregistrer_forme(nom: str, choisie: str | None, dwh: Connection) -> None:
    dwh.execute(delete(forme).where(forme.c.nom == nom))
    if choisie:
        dwh.execute(insert(forme).values(nom=nom, forme=choisie))
