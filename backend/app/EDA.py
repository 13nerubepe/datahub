"""Traitement Bronze → Silver → Gold : règles décrites par l'utilisateur, et construction des tables.

Silver : données copiées, nettoyées et réunies. Gold : tables Silver résumées (sommes, moyennes, nombres...).
Une recette empile une ou plusieurs origines. Chaque origine part d'une table, à laquelle on peut relier
d'autres tables, filtre les lignes, puis remplit les colonnes voulues.
Une colonne est désignée par « source/table/colonne », ou « silver/table/colonne » pour une recette Gold.
"""

import json
import re
import uuid
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import date, datetime
from decimal import Decimal, DivisionByZero, InvalidOperation
from itertools import batched, islice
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
SILVER = "silver"
MAX_GROUPES = 1_000_000
LIMITE_GOLD = 20_000  # lignes lues pour un aperçu Gold


class Colonne(BaseModel):
    nom: str = Field(pattern=NOM)
    type: Literal["texte", "nombre", "date"]
    # Niveau Gold : sans agrégat, la colonne sert à regrouper les lignes.
    agregat: Literal["somme", "moyenne", "nombre", "distinct", "minimum", "maximum"] | None = None
    periode: Literal["mois", "trimestre", "annee"] | None = None  # date ramenée au premier jour de la période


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
    niveau: Literal["silver", "gold"] = "silver"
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
    for niveau in ("silver", "gold"):
        Table(f"{niveau}_{nom}", MetaData()).drop(dwh, checkfirst=True)


def verifier_toutes(recettes: list[Recette], choix: dict[str, dict[str, TableChoisie]]) -> None:
    """Vérifie l'ensemble : une recette Gold peut utiliser toutes les tables Silver."""
    silver = {r.nom: TableChoisie(nom=r.nom, colonnes=[c.nom for c in r.colonnes]) for r in recettes if r.niveau == "silver"}
    for recette in recettes:
        verifier_recette(recette, {SILVER: silver} if recette.niveau == "gold" else choix)


def verifier_recette(recette: Recette, choix: dict[str, dict[str, TableChoisie]]) -> None:
    """Vérifie que tout ce que la recette utilise est bien copié."""
    noms = [c.nom for c in recette.colonnes]
    if doubles := [n for n, total in Counter(noms).items() if total > 1]:
        raise ConfigError(f"Deux colonnes portent le même nom : {', '.join(doubles)}.")
    for c in recette.colonnes:
        if c.agregat and recette.niveau != "gold":
            raise ConfigError(f"La colonne {c.nom} fait un regroupement : c'est possible seulement au niveau Gold.")
        if c.agregat in ("somme", "moyenne", "nombre", "distinct") and c.type != "nombre":
            raise ConfigError(f"La colonne {c.nom} doit être de type nombre.")
        if c.periode and (c.type != "date" or c.agregat):
            raise ConfigError(f"Seule une date qui sert à regrouper peut être ramenée au mois ou à l'année : {c.nom}.")
    if recette.niveau == "gold" and recette.cle:
        raise ConfigError("Au niveau Gold, utilisez un regroupement plutôt que « Sans doublon ».")
    if not set(recette.cle) <= set(noms):
        raise ConfigError("Une colonne choisie contre les doublons n'existe pas dans la table.")

    def colonnes_de(table: str) -> set[str]:
        source, _, nom = table.partition("/")
        if recette.niveau == "gold" and (source != SILVER or nom not in choix.get(SILVER, {})):
            raise ConfigError(f"« {recette.nom} » est au niveau Gold : elle doit utiliser une table Silver existante, pas {table or '(non choisie)'}.")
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
    # « 45 000 FCFA », « 12,50 € » : l'espace et la monnaie ne changent pas le nombre.
    texte = re.sub(r"\s|€|(?:f?\s*cfa|xaf|xof|fr?s?)\.?\s*$", "", str(valeur), flags=re.I).replace(",", ".")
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


def debut_periode(jour: date, periode: str) -> date:
    mois = {"mois": jour.month, "trimestre": (jour.month - 1) // 3 * 3 + 1, "annee": 1}[periode]
    return date(jour.year, mois, 1)


def calculer(valeur: Valeur, colonne: Colonne, ligne: dict, anomalies: Counter):
    nom, type_colonne = colonne.nom, colonne.type
    brut = valeur.constante if valeur.colonne is None else ligne[valeur.colonne]
    if colonne.agregat in ("nombre", "distinct"):
        # On compte des valeurs, quel que soit leur type. Sans colonne choisie, on compte les lignes.
        return 1 if colonne.agregat == "nombre" and valeur.colonne is None else en_texte(brut)
    resultat = CONVERSIONS[type_colonne](brut)
    if resultat is None:
        if en_texte(brut) is not None:
            anomalies[nom] += 1
        return None
    if colonne.periode:
        return debut_periode(resultat, colonne.periode)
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


def _charger(reference: str, dwh: Connection, provisoires: dict[str, str]) -> Table:
    source, _, nom = reference.partition("/")
    brute = provisoires.get(nom, f"silver_{nom}") if source == SILVER else nom_brut(source, nom)
    if not inspect(dwh).has_table(brute):
        if source == SILVER:
            raise ConfigError(f"La table Silver {nom} n'est pas encore construite.")
        raise ConfigError(f"La table {nom} n'a pas encore été copiée. Lancez une copie dans la page Sources.")
    return Table(brute, MetaData(), autoload_with=dwh)


def lignes_origine(recette: Recette, origine: Origine, dwh: Connection, avertissements: list[str], limite: int | None = None, provisoires: dict[str, str] | None = None) -> Iterator[dict]:
    provisoires = provisoires or {}
    tables = {origine.table: _charger(origine.table, dwh, provisoires)}
    base = depuis = tables[origine.table]

    def colonne(reference: str):
        source, table, nom = reference.split("/", 2)
        cible = tables[f"{source}/{table}"]
        if nom not in cible.c:
            raise ConfigError(f"La colonne {nom} de {table} n'a pas encore été copiée. Lancez une copie dans la page Sources.")
        return cible.c[nom]

    for jointure in origine.jointures:
        tables[jointure.table] = _charger(jointure.table, dwh, provisoires)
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
            yield {c.nom: calculer(v, c, ligne, anomalies) for c, v in zip(recette.colonnes, origine.valeurs)}

    nom_base = origine.table.partition("/")[2]
    if not limite and origine.jointures:
        attendues = dwh.scalar(select(func.count()).select_from(base))
        if lues > attendues:
            avertissements.append(f"{nom_base} : les tables reliées multiplient les lignes ({attendues} au départ, {lues} après). Des montants peuvent être comptés plusieurs fois.")
    types = {c.nom: c.type for c in recette.colonnes}
    avertissements.extend(f"{nom_base} : {n} valeur(s) de « {nom} » impossibles à lire comme {types[nom]}, laissées vides." for nom, n in anomalies.items())


def regrouper(recette: Recette, lignes: Iterable[dict]) -> Iterator[dict]:
    """Une ligne par groupe. Les valeurs vides ne comptent ni dans les sommes ni dans les moyennes."""
    axes = [c.nom for c in recette.colonnes if c.agregat is None]
    mesures = [(c.nom, c.agregat) for c in recette.colonnes if c.agregat]
    groupes: dict[tuple, dict] = {}
    for ligne in lignes:
        cle = tuple(ligne[a] for a in axes)
        cumul = groupes.get(cle)
        if cumul is None:
            if len(groupes) >= MAX_GROUPES:
                raise ConfigError(f"« {recette.nom} » produit trop de groupes. Regroupez par moins de colonnes, ou par mois plutôt que par jour.")
            cumul = groupes[cle] = {nom: [0, set() if agregat == "distinct" else None] for nom, agregat in mesures}
        for nom, agregat in mesures:
            if (valeur := ligne[nom]) is None:
                continue
            etat = cumul[nom]
            etat[0] += 1
            if agregat == "distinct":
                etat[1].add(valeur)
            elif agregat in ("somme", "moyenne"):
                etat[1] = valeur if etat[1] is None else etat[1] + valeur
            elif agregat == "minimum":
                etat[1] = valeur if etat[1] is None else min(etat[1], valeur)
            elif agregat == "maximum":
                etat[1] = valeur if etat[1] is None else max(etat[1], valeur)
    for cle, cumul in groupes.items():
        resultat = dict(zip(axes, cle))
        for nom, agregat in mesures:
            nombre, etat = cumul[nom]
            if agregat == "nombre":
                etat = nombre
            elif agregat == "distinct":
                etat = len(etat)
            elif agregat == "moyenne" and nombre:
                etat = round(etat / nombre, 6)
            resultat[nom] = etat
        yield {c.nom: resultat[c.nom] for c in recette.colonnes}


def apercu(recette: Recette, dwh: Connection, nombre: int = 5) -> dict:
    """Premières lignes, sans rien écrire : par origine en Silver, après regroupement en Gold."""
    avertissements: list[str] = []
    if recette.niveau == "gold":
        lues = (l for o in recette.origines for l in lignes_origine(recette, o, dwh, avertissements, limite=LIMITE_GOLD))
        lignes = list(islice(_finaliser(recette, lues), 10))
    else:
        lignes = []
        for origine in recette.origines:
            lignes.extend(list(lignes_origine(recette, origine, dwh, avertissements, limite=500))[:nombre])
    return {"lignes": lignes, "avertissements": avertissements}


def _finaliser(recette: Recette, lignes: Iterable[dict]) -> Iterable[dict]:
    return regrouper(recette, lignes) if any(c.agregat for c in recette.colonnes) else lignes


def _remplir(recette: Recette, dwh: Connection, provisoires: dict[str, str], limite: int | None) -> tuple[Table, list[str]]:
    avertissements: list[str] = []
    table = Table(f"tmp_{uuid.uuid4().hex}", MetaData(), *(Column(c.nom, TYPES[c.type]()) for c in recette.colonnes))
    if recette.cle:
        Index(f"uq_{uuid.uuid4().hex}", *(table.c[n] for n in recette.cle), unique=True)
    table.create(dwh)
    ordre = (postgresql if dwh.dialect.name == "postgresql" else sqlite).insert(table)
    if recette.cle:
        # Doublon : la première origine l'emporte, les suivantes ne font que remplir les trous.
        autres = {c.name: func.coalesce(c, ordre.excluded[c.name]) for c in table.c if c.name not in recette.cle}
        ordre = ordre.on_conflict_do_update(index_elements=recette.cle, set_=autres) if autres else ordre.on_conflict_do_nothing(index_elements=recette.cle)
    lues = (l for o in recette.origines for l in lignes_origine(recette, o, dwh, avertissements, limite, provisoires))
    for lot in batched(_finaliser(recette, lues), TAILLE_LOT):
        dwh.execute(ordre, list(lot))
    return table, avertissements


def construire(recettes: list[Recette], dwh: Connection) -> dict[str, dict]:
    """Construit Silver puis Gold à côté des anciennes tables, puis remplace le tout en une fois."""
    bilan, provisoires, remplacements = {}, {}, []
    for recette in sorted(recettes, key=lambda r: r.niveau, reverse=True):  # silver avant gold
        table, avertissements = _remplir(recette, dwh, provisoires, None)
        if recette.niveau == "silver":
            provisoires[recette.nom] = table.name
        bilan[recette.nom] = {"niveau": recette.niveau, "lignes": dwh.scalar(select(func.count()).select_from(table)), "avertissements": avertissements}
        remplacements.append((table.name, recette))
    for provisoire, recette in remplacements:
        # dw_ : nom utilisé avant l'arrivée des niveaux Silver et Gold.
        for ancien in (f"silver_{recette.nom}", f"gold_{recette.nom}", f"dw_{recette.nom}"):
            Table(ancien, MetaData()).drop(dwh, checkfirst=True)
        dwh.exec_driver_sql(f'ALTER TABLE "{provisoire}" RENAME TO "{recette.niveau}_{recette.nom}"')
    return bilan


def essai_a_blanc(recettes: list[Recette], dwh: Connection, limite: int = LIMITE_GOLD) -> dict[str, dict]:
    """Construit les tables dans des tables provisoires et en montre quelques lignes. L'appelant doit tout annuler."""
    resultat, provisoires = {}, {}
    for recette in sorted(recettes, key=lambda r: r.niveau, reverse=True):
        table, avertissements = _remplir(recette, dwh, provisoires, limite)
        if recette.niveau == "silver":
            provisoires[recette.nom] = table.name
        lignes = [dict(l) for l in dwh.execute(select(table).limit(5)).mappings()]
        resultat[recette.nom] = {"lignes": lignes, "avertissements": avertissements}
    return resultat
