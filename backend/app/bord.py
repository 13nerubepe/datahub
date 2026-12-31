"""Tableau de bord filtrable : cartes de chiffres, graphiques et détail, recalculés ensemble sur les lignes Silver.

Un filtre s'applique à chaque sujet qui possède la colonne. Pour les autres, la réponse dit qu'il est sans effet,
pour qu'un graphique non filtré ne soit pas pris pour un graphique filtré.
"""

import calendar
import json
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import Connection, Table, Text, cast, func, select

from . import metiers, pilotage, questions
from .config import ConfigError
from .exploration import tracer

MAX_CHOIX = 30  # au-delà, une liste de cases à cocher n'est plus utilisable
MAX_FILTRES = 4
MAX_CARTES = 3
MAX_DETAIL = 100


@dataclass
class Filtres:
    du: date | None = None
    au: date | None = None
    valeurs: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Sujet:
    rang: int
    fiche: dict
    table: Table
    types: dict[str, str]

    def libelle(self, champ: str) -> str:
        return next(c["libelle"] for c in self.fiche["champs"] if c["nom"] == champ)

    def valeur(self, agregat: str, champ: str | None):
        c = self.table.c[champ] if champ else None
        return {
            "somme": lambda: func.coalesce(func.sum(c), 0), "nombre": lambda: func.count() if c is None else func.count(c),
            "distinct": lambda: func.count(c.distinct()), "moyenne": lambda: func.avg(c), "minimum": lambda: func.min(c), "maximum": lambda: func.max(c),
        }[agregat]()

    def mesures(self, rapport: dict) -> list[tuple[str, str, str | None]]:
        return [m for m in rapport["mesures"] if m[2] is None or m[2] in self.types]

    def conditions(self, f: Filtres) -> list:
        ou = [self.table.c[champ].in_(valeurs) for champ, valeurs in f.valeurs.items() if champ in self.types]
        if self.types.get("date") == "date":
            ou += [self.table.c.date >= f.du] if f.du else []
            ou += [self.table.c.date <= f.au] if f.au else []
        return ou

    def sans_effet(self, f: Filtres, noms: dict[str, str]) -> list[str]:
        manquants = [noms.get(champ, champ) for champ in f.valeurs if champ not in self.types]
        return (["Période"] if (f.du or f.au) and self.types.get("date") != "date" else []) + manquants


def lire_filtres(du: date | None, au: date | None, texte: str) -> Filtres:
    try:
        brut = json.loads(texte)
        valeurs = {str(c): [str(v) for v in vs][:200] for c, vs in brut.items() if vs}
    except (ValueError, AttributeError, TypeError) as erreur:
        raise ConfigError("Filtres illisibles.") from erreur
    if du and au and du > au:
        raise ConfigError("La date de début doit précéder la date de fin.")
    return Filtres(du, au, valeurs)


def periode_precedente(du: date, au: date) -> tuple[date, date]:
    """Même durée, juste avant. Des mois entiers se comparent à des mois entiers, même s'ils n'ont pas autant de jours."""
    if du.day == 1:
        mois = (au.year - du.year) * 12 + au.month - du.month + 1

        def reculer(d: date) -> date:
            rang = d.year * 12 + d.month - 1 - mois
            annee, m = divmod(rang, 12)
            dernier = calendar.monthrange(annee, m + 1)[1]
            fin_de_mois = d.day == calendar.monthrange(d.year, d.month)[1]
            return date(annee, m + 1, dernier if fin_de_mois else min(d.day, dernier))

        return reculer(du).replace(day=1), reculer(au)
    duree = au - du
    fin = du - timedelta(days=1)
    return fin - duree, fin


def _sujets(dwh: Connection) -> list[Sujet]:
    connues = questions.tables(dwh)
    return [
        Sujet(rang, metiers.fiche(f), connues[f"fiche_{f}"][0], {c.nom: c.type for c in connues[f"fiche_{f}"][1].colonnes})
        for rang, f in enumerate(i for i in metiers.lire_fiches(dwh) if f"fiche_{i}" in connues)
    ]


def _choix(sujets: list[Sujet], actifs: set[str], dwh: Connection) -> list[dict]:
    """Colonnes de texte avec peu de valeurs. Celles que plusieurs sujets partagent passent d'abord."""
    champs: dict[str, dict] = {}
    for s in sujets:
        for champ, type_champ in s.types.items():
            if type_champ != "texte":
                continue
            c = s.table.c[champ]
            valeurs = list(dwh.scalars(select(c).where(c.is_not(None)).group_by(c).limit(MAX_CHOIX + 1)))
            infos = champs.setdefault(champ, {"champ": champ, "libelle": s.libelle(champ), "valeurs": set(), "sujets": 0, "trop": False})
            infos["trop"] |= len(valeurs) > MAX_CHOIX or any(pilotage.PSEUDONYME.fullmatch(str(v)) for v in valeurs)
            infos["valeurs"] |= set(valeurs)
            infos["sujets"] += 1
    bons = [c for c in champs.values() if not c["trop"] and 2 <= len(c["valeurs"]) <= MAX_CHOIX]
    bons.sort(key=lambda c: (c["champ"] not in actifs, -c["sujets"]))
    gardes = {c["champ"] for c in bons[:MAX_FILTRES]}
    # L'ordre reste celui des fiches, pour que les listes ne bougent pas quand on coche une case.
    return [{"champ": c["champ"], "libelle": c["libelle"], "valeurs": sorted(c["valeurs"], key=metiers._simple)} for c in champs.values() if c["champ"] in gardes]


def _carte(s: Sujet, mesure: tuple, f: Filtres, noms: dict, dwh: Connection) -> dict:
    nom, agregat, champ = mesure
    ou, calcul = s.conditions(f), s.valeur(agregat, champ)
    lire = lambda conditions: dwh.scalar(select(calcul).select_from(s.table).where(*conditions))  # noqa: E731
    valeur, avant, points = lire(ou), None, []
    if s.types.get("date") == "date":
        if f.du and f.au:
            du, au = periode_precedente(f.du, f.au)
            avant = lire(s.conditions(Filtres(du, au, f.valeurs)))
        mois = func.substr(cast(s.table.c.date, Text), 1, 7).label("m")
        lignes = dwh.execute(select(mois, calcul.label("v")).select_from(s.table).where(*ou, s.table.c.date.is_not(None)).group_by(mois).order_by(mois.desc()).limit(12)).all()
        points = [{"mois": l.m, "valeur": float(l.v or 0)} for l in reversed(lignes)]
    valeur, avant = (None if v is None else float(v) for v in (valeur, avant))
    return {
        "cle": f"{s.fiche['id']}/{nom}", "sujet": s.rang, "fiche": s.fiche["titre"], "libelle": pilotage._libelle(nom, agregat), "valeur": valeur,
        "variation": (valeur - avant) / abs(avant) if valeur is not None and avant else None, "points": points, "sans_effet": s.sans_effet(f, noms),
    }


def _cartes(sujets: list[Sujet], f: Filtres, noms: dict, dwh: Connection) -> list[dict]:
    files = [[(s, m) for m in s.mesures(s.fiche["rapports"][0])] for s in sujets]
    choisies: list = []
    while any(files) and len(choisies) < MAX_CARTES:
        for file in files:
            if file and len(choisies) < MAX_CARTES:
                choisies.append(file.pop(0))
    choisies.sort(key=lambda c: c[0].rang)
    return [_carte(s, m, f, noms, dwh) for s, m in choisies]


def _rapports(sujets: list[Sujet], f: Filtres, noms: dict, filtrables: set[str], dwh: Connection) -> list[dict]:
    construits = {r["nom"]: r for r in metiers.lister_rapports(dwh)}
    resultat = []
    for s in sujets:
        for r in s.fiche["rapports"]:
            nom = f"rapport_{r['nom']}"
            if nom not in construits:
                continue
            axes = [a for a in r["axes"] if a[0] in s.types]
            mesure, agregat, champ = s.mesures(r)[0]
            ou = s.conditions(f)
            for c, operateur, v in r["filtres"]:
                ou.append(questions._condition(questions.FiltreCalcul(colonne=c, operateur=operateur, valeur=v), s.table.c[c], s.types[c], dwh)[0])

            # Sur une courte période, un seul mois ne montrerait qu'une barre : on passe aux jours.
            par_jour = axes[0][0] == "date" and s.types["date"] == "date" and bool(f.du and f.au) and (f.au - f.du).days < 62

            def groupe(champ_axe: str):
                return func.substr(cast(s.table.c[champ_axe], Text), 1, 10 if par_jour else 7) if s.types[champ_axe] == "date" else s.table.c[champ_axe]

            axe = axes[0][0]
            resultat.append({
                **{k: construits[nom][k] for k in ("nom", "titre", "fiche", "mesure", "forme", "total")}, "sujet": s.rang, "champ": axe if axe in filtrables else None,
                "sans_effet": s.sans_effet(f, noms), "par_jour": par_jour,
                "graphique": tracer(
                    s.table, groupe(axe), s.table.c[axe] if s.types[axe] == "date" else None, s.valeur(agregat, champ),
                    groupe(axes[1][0]) if len(axes) > 1 else None, agregat in ("somme", "nombre"), ou, dwh, par_jour,
                ),
            })
    return resultat


def _detail(sujets: list[Sujet], f: Filtres, noms: dict, fiche: str | None, par: str | None, dwh: Connection) -> dict | None:
    choix = [{"fiche": s.fiche["id"], "par": c["nom"], "libelle": f"{s.fiche['titre']}, {c['libelle'].lower()}"} for s in sujets for c in s.fiche["champs"] if s.types.get(c["nom"]) == "texte"]
    if not choix:
        return None
    voulu = next((c for c in choix if (c["fiche"], c["par"]) == (fiche, par)), choix[0])
    s = next(s for s in sujets if s.fiche["id"] == voulu["fiche"])
    # Les mesures du rapport qui porte sur cette colonne, sinon celles du premier rapport.
    rapport = next((r for r in s.fiche["rapports"] if r["axes"][0][0] == voulu["par"] and not r["filtres"]), s.fiche["rapports"][0])
    mesures = s.mesures(rapport) or [("lignes", "nombre", None)]
    c, calculs = s.table.c[voulu["par"]], [s.valeur(a, champ).label(f"m{i}") for i, (_, a, champ) in enumerate(mesures)]
    requete = select(c.label("nom"), *calculs).select_from(s.table).where(*s.conditions(f)).group_by(c)
    lignes = [{"nom": questions._court(l[0]), "valeurs": [None if v is None else float(v) for v in l[1:]]} for l in dwh.execute(requete.order_by(calculs[0].desc(), c).limit(MAX_DETAIL))]
    return {
        **voulu, "choix": choix, "sujet": s.rang, "titre": s.libelle(voulu["par"]), "colonnes": [pilotage._libelle(n, a).capitalize() for n, a, _ in mesures], "lignes": lignes,
        "groupes": dwh.scalar(select(func.count()).select_from(requete.subquery())), "sans_effet": s.sans_effet(f, noms),
    }


def tableau(f: Filtres, fiche: str | None, par: str | None, dwh: Connection) -> dict:
    sujets = _sujets(dwh)
    tous = {c["nom"]: c["libelle"] for s in sujets for c in s.fiche["champs"] if s.types.get(c["nom"]) == "texte"}
    if inconnus := set(f.valeurs) - set(tous):
        raise ConfigError(f"Filtre inconnu : {', '.join(sorted(inconnus))}.")
    filtres = _choix(sujets, set(f.valeurs), dwh)
    bornes = [dwh.execute(select(func.min(s.table.c.date), func.max(s.table.c.date))).one() for s in sujets if s.types.get("date") == "date"]
    remplies = [b for b in bornes if b[0]]
    return {
        "filtres": filtres, "dates": {"min": min(b[0] for b in remplies), "max": max(b[1] for b in remplies)} if remplies else None,
        "cartes": _cartes(sujets, f, tous, dwh), "rapports": _rapports(sujets, f, tous, {c["champ"] for c in filtres}, dwh), "detail": _detail(sujets, f, tous, fiche, par, dwh),
    }
