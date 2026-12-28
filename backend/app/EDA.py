"""Tables d'entrepôt décrites par l'utilisateur, et leur construction à partir des copies.

Une recette empile une ou plusieurs origines. Chaque origine part d'une table copiée, à laquelle on peut
relier d'autres tables, filtre les lignes, puis remplit les colonnes voulues.
Une colonne copiée est désignée par « source/table/colonne ».
"""

import json
import re
import uuid
from collections import Counter
from collections.abc import Iterator
from datetime import date, datetime
from decimal import Decimal, DivisionByZero, InvalidOperation
from itertools import batched
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import Column, Connection, Date, Index, MetaData, Numeric, Table, Text, cast, delete, func, insert, inspect, select
from sqlalchemy.dialects import postgresql, sqlite

from .config import ConfigError
from .extraction import TAILLE_LOT, nom_brut
from .modele import recette as table_recettes
from .selections import TableChoisie

NOM = r"^[a-z][a-z0-9_]{0,49}$"
TYPES = {"texte": Text, "nombre": Numeric, "date": Date}


class Colonne(BaseModel):
    nom: str = Field(pattern=NOM)
    type: Literal["texte", "nombre", "date"]


class Jointure(BaseModel):
    table: str  # source/table
    gauche: str  # source/table/colonne, dans une table déjà reliée
    droite: str  # colonne de la table ajoutée


class Filtre(BaseModel):
    colonne: str
    operateur: Literal["egal", "different", "contient", "superieur", "inferieur", "vide", "rempli"]
    valeur: str = ""


class Valeur(BaseModel):
    """Contenu d'une colonne : une colonne copiée, ou un texte fixe, ou rien."""

    colonne: str | None = None
    constante: str | None = None
    traitement: Literal["aucun", "majuscules", "minuscules", "code"] = "aucun"
    calcul: Literal["*", "/", "+", "-"] | None = None
    par: str | None = None  # colonne copiée
    par_nombre: float | None = None


class Origine(BaseModel):
    table: str
    jointures: list[Jointure] = []
    filtres: list[Filtre] = []
    valeurs: list[Valeur]  # une par colonne de la recette, dans le même ordre


class Recette(BaseModel):
    nom: str = Field(pattern=NOM)
    colonnes: list[Colonne] = Field(min_length=1, max_length=200)
    cle: list[str] = []  # une seule ligne par valeur de ces colonnes
    origines: list[Origine] = Field(min_length=1, max_length=20)


# --- Enregistrement et vérification ---------------------------------------------------------------


def lire_recettes(dwh: Connection) -> list[Recette]:
    return [Recette(**json.loads(d)) for d in dwh.scalars(select(table_recettes.c.definition).order_by(table_recettes.c.nom))]


def enregistrer_recette(recette: Recette, dwh: Connection) -> None:
    dwh.execute(delete(table_recettes).where(table_recettes.c.nom == recette.nom))
    dwh.execute(insert(table_recettes).values(nom=recette.nom, definition=recette.model_dump_json()))


def supprimer_recette(nom: str, dwh: Connection) -> None:
    if not dwh.execute(delete(table_recettes).where(table_recettes.c.nom == nom)).rowcount:
        raise ConfigError(f"La table {nom} n'existe pas.")
    Table(f"dw_{nom}", MetaData()).drop(dwh, checkfirst=True)


def verifier_recette(recette: Recette, choix: dict[str, dict[str, TableChoisie]]) -> None:
    """Vérifie que tout ce que la recette utilise est bien copié."""
    noms = [c.nom for c in recette.colonnes]
    if doubles := [n for n, total in Counter(noms).items() if total > 1]:
        raise ConfigError(f"Deux colonnes portent le même nom : {', '.join(doubles)}.")
    if not set(recette.cle) <= set(noms):
        raise ConfigError("Une colonne choisie contre les doublons n'existe pas dans la table.")

    def colonnes_de(table: str) -> set[str]:
        source, _, nom = table.partition("/")
        if nom not in choix.get(source, {}):
            raise ConfigError(f"« {recette.nom} » utilise la table {nom or '(non choisie)'}, qui n'est pas copiée. Choisissez-la dans la page Sources.")
        return set(choix[source][nom].colonnes)

    for origine in recette.origines:
        disponibles = {f"{origine.table}/{c}" for c in colonnes_de(origine.table)}
        tables = {origine.table}

        def exiger(reference: str) -> None:
            if reference not in disponibles:
                raise ConfigError(f"« {recette.nom} » utilise une colonne qui n'est pas copiée ou pas reliée : {reference or '(non choisie)'}.")

        for jointure in origine.jointures:
            if jointure.table in tables:
                raise ConfigError(f"« {recette.nom} » relie deux fois la table {jointure.table}.")
            exiger(jointure.gauche)
            disponibles |= {f"{jointure.table}/{c}" for c in colonnes_de(jointure.table)}
            exiger(f"{jointure.table}/{jointure.droite}")
            tables.add(jointure.table)
        for filtre in origine.filtres:
            exiger(filtre.colonne)
        if len(origine.valeurs) != len(recette.colonnes):
            raise ConfigError(f"« {recette.nom} » est incomplète : une origine ne remplit pas toutes les colonnes.")
        for colonne, valeur in zip(recette.colonnes, origine.valeurs):
            if valeur.colonne is not None:
                exiger(valeur.colonne)
            if valeur.calcul:
                if colonne.type != "nombre":
                    raise ConfigError(f"Le calcul de la colonne {colonne.nom} demande le type nombre.")
                if valeur.par is not None:
                    exiger(valeur.par)
                elif valeur.par_nombre is None:
                    raise ConfigError(f"Complétez le calcul de la colonne {colonne.nom}.")


# --- Traitement des valeurs -----------------------------------------------------------------------


def en_texte(valeur) -> str | None:
    if valeur is None:
        return None
    if isinstance(valeur, bool):
        return "oui" if valeur else "non"
    return str(valeur).strip() or None


def en_nombre(valeur) -> Decimal | None:
    if valeur is None:
        return None
    if isinstance(valeur, bool):
        return Decimal(int(valeur))
    texte = re.sub(r"[\s€]", "", str(valeur)).replace(",", ".")
    try:
        nombre = Decimal(texte)
    except InvalidOperation:
        return None
    return nombre if nombre.is_finite() else None


def en_date(valeur) -> date | None:
    if isinstance(valeur, datetime):
        return valeur.date()
    if valeur is None or isinstance(valeur, date):
        return valeur
    texte = str(valeur).strip()
    try:
        if m := re.match(r"(\d{4})-(\d{2})-(\d{2})(?!\d)", texte):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.match(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?!\d)", texte):
            return date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        pass
    return None


CONVERSIONS = {"texte": en_texte, "nombre": en_nombre, "date": en_date}


def garder(valeur, operateur: str, attendu: str) -> bool:
    texte = en_texte(valeur)
    if operateur == "vide":
        return texte is None
    if operateur == "rempli":
        return texte is not None
    if texte is None:
        return operateur == "different"
    if operateur == "contient":
        return attendu.strip().casefold() in texte.casefold()
    for convertir in (en_nombre, en_date, lambda v: str(v).strip().casefold()):
        a, b = convertir(valeur), convertir(attendu)
        if a is not None and b is not None:
            return {"egal": a == b, "different": a != b, "superieur": a > b, "inferieur": a < b}[operateur]
    return False


def calculer(valeur: Valeur, type_colonne: str, ligne: dict, anomalies: Counter, nom: str):
    brut = valeur.constante if valeur.colonne is None else ligne[valeur.colonne]
    resultat = CONVERSIONS[type_colonne](brut)
    if resultat is None:
        if en_texte(brut) is not None:
            anomalies[nom] += 1
        return None
    if type_colonne == "texte":
        if valeur.traitement == "majuscules":
            return resultat.upper()
        if valeur.traitement == "minuscules":
            return resultat.lower()
        if valeur.traitement == "code":
            return re.sub(r"[\W_]", "", resultat).upper() or None
    if type_colonne == "nombre" and valeur.calcul:
        autre = en_nombre(valeur.par_nombre if valeur.par is None else ligne[valeur.par])
        if autre is None:
            return None
        try:
            return {"*": lambda: resultat * autre, "/": lambda: resultat / autre, "+": lambda: resultat + autre, "-": lambda: resultat - autre}[valeur.calcul]()
        except (DivisionByZero, InvalidOperation):
            anomalies[nom] += 1
            return None
    return resultat


# --- Construction ---------------------------------------------------------------------------------


def _charger(reference: str, dwh: Connection) -> Table:
    source, _, nom = reference.partition("/")
    brute = nom_brut(source, nom)
    if not inspect(dwh).has_table(brute):
        raise ConfigError(f"La table {nom} n'a pas encore été copiée. Lancez une copie dans la page Sources.")
    return Table(brute, MetaData(), autoload_with=dwh)


def lignes_origine(recette: Recette, origine: Origine, dwh: Connection, avertissements: list[str], limite: int | None = None) -> Iterator[dict]:
    tables = {origine.table: _charger(origine.table, dwh)}
    base = depuis = tables[origine.table]

    def colonne(reference: str):
        source, table, nom = reference.split("/", 2)
        cible = tables[f"{source}/{table}"]
        if nom not in cible.c:
            raise ConfigError(f"La colonne {nom} de {table} n'a pas encore été copiée. Lancez une copie dans la page Sources.")
        return cible.c[nom]

    for jointure in origine.jointures:
        tables[jointure.table] = _charger(jointure.table, dwh)
        # Comparaison en texte : la même référence peut être un nombre dans une source et un texte dans l'autre.
        depuis = depuis.outerjoin(tables[jointure.table], cast(colonne(jointure.gauche), Text) == cast(colonne(f"{jointure.table}/{jointure.droite}"), Text))

    references = {r for v in origine.valeurs for r in (v.colonne, v.par if v.calcul else None) if r} | {f.colonne for f in origine.filtres}
    ordre = sorted(references)
    requete = select(*(colonne(r).label(f"c{i}") for i, r in enumerate(ordre)), base.c[0].label("temoin")).select_from(depuis)
    if limite:
        requete = requete.limit(limite)

    anomalies: Counter = Counter()
    lues = 0
    for brute in dwh.execute(requete, execution_options={"stream_results": True, "yield_per": TAILLE_LOT}):
        lues += 1
        ligne = dict(zip(ordre, brute))
        if all(garder(ligne[f.colonne], f.operateur, f.valeur) for f in origine.filtres):
            yield {c.nom: calculer(v, c.type, ligne, anomalies, c.nom) for c, v in zip(recette.colonnes, origine.valeurs)}

    nom_base = origine.table.partition("/")[2]
    if not limite and origine.jointures:
        attendues = dwh.scalar(select(func.count()).select_from(base))
        if lues > attendues:
            avertissements.append(f"{nom_base} : les tables reliées multiplient les lignes ({attendues} au départ, {lues} après). Des montants peuvent être comptés plusieurs fois.")
    types = {c.nom: c.type for c in recette.colonnes}
    avertissements.extend(f"{nom_base} : {n} valeur(s) de « {nom} » impossibles à lire comme {types[nom]}, laissées vides." for nom, n in anomalies.items())


def apercu(recette: Recette, dwh: Connection, nombre: int = 5) -> dict:
    """Premières lignes de chaque origine, sans rien écrire."""
    avertissements: list[str] = []
    lignes = []
    for origine in recette.origines:
        lignes.extend(list(lignes_origine(recette, origine, dwh, avertissements, limite=500))[:nombre])
    return {"lignes": lignes, "avertissements": avertissements}


def construire(recettes: list[Recette], dwh: Connection) -> dict[str, dict]:
    """Construit toutes les tables à côté des anciennes, puis les remplace en une fois."""
    bilan, remplacements = {}, []
    for recette in recettes:
        avertissements: list[str] = []
        provisoire = Table(f"tmp_{uuid.uuid4().hex}", MetaData(), *(Column(c.nom, TYPES[c.type]()) for c in recette.colonnes))
        if recette.cle:
            Index(f"uq_{uuid.uuid4().hex}", *(provisoire.c[n] for n in recette.cle), unique=True)
        provisoire.create(dwh)
        ordre = (postgresql if dwh.dialect.name == "postgresql" else sqlite).insert(provisoire)
        if recette.cle:
            # Doublon : la première origine l'emporte, les suivantes ne font que remplir les trous.
            autres = {c.name: func.coalesce(c, ordre.excluded[c.name]) for c in provisoire.c if c.name not in recette.cle}
            ordre = ordre.on_conflict_do_update(index_elements=recette.cle, set_=autres) if autres else ordre.on_conflict_do_nothing(index_elements=recette.cle)
        for origine in recette.origines:
            for lot in batched(lignes_origine(recette, origine, dwh, avertissements), TAILLE_LOT):
                dwh.execute(ordre, list(lot))
        bilan[recette.nom] = {"lignes": dwh.scalar(select(func.count()).select_from(provisoire)), "avertissements": avertissements}
        remplacements.append((provisoire.name, f"dw_{recette.nom}"))
    for provisoire, definitif in remplacements:
        Table(definitif, MetaData()).drop(dwh, checkfirst=True)
        dwh.exec_driver_sql(f'ALTER TABLE "{provisoire}" RENAME TO "{definitif}"')
    return bilan
