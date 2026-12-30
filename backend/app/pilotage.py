"""Tableau de décision : chiffres clés comparés au mois d'avant, objectifs, points à traiter et décisions prises.

Tout est calculé sur les tables Silver des fiches métier, avec des règles simples et lisibles ici.
Aucune conclusion n'est inventée : chaque point donne le chiffre qui l'a déclenché.
"""

import calendar
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import Connection, MetaData, Table, delete, func, insert, inspect, select, update

from .config import ConfigError
from .metiers import fiche, lire_fiches
from .modele import decision, objectif

VARIATION = 0.15  # une variation plus faible n'est pas signalée
MIN_LIGNES = 5  # avec moins de lignes, une variation ne veut rien dire
CONCENTRATION = 0.4
JOURS_MIN = 7  # avant, le rythme du mois en cours n'est pas fiable
RETARD_DONNEES = 35  # jours
PEREMPTION = 60  # jours
PSEUDONYME = re.compile(r"[0-9a-f]{64}")


class Objectif(BaseModel):
    valeur: float | None = Field(default=None, gt=0, le=1e15)  # vide : pas d'objectif


class Decision(BaseModel):
    sujet: str = Field(min_length=2, max_length=200)
    texte: str = Field(min_length=2, max_length=1000)
    responsable: str = Field(default="", max_length=100)
    echeance: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    statut: Literal["a_faire", "faite", "abandonnee"] = "a_faire"
    point: str = Field(default="", max_length=120)  # point à traiter qui l'a provoquée


@dataclass
class Mesure:
    """Un chiffre suivi chaque mois, par exemple le montant des ventes."""

    cle: str
    libelle: str
    sens: str  # haut : une hausse est bonne. bas : une baisse est bonne. neutre : ni l'un ni l'autre.
    agregat: str
    champ: str | None
    fiche: dict
    table: Table

    def calcul(self):
        c = self.table.c[self.champ] if self.champ else None
        return {
            "somme": lambda: func.coalesce(func.sum(c), 0), "nombre": lambda: func.count() if c is None else func.count(c),
            "distinct": lambda: func.count(c.distinct()), "moyenne": lambda: func.avg(c),
        }[self.agregat]()

    def sur(self, debut: date, fin: date, dwh: Connection) -> float | None:
        v = dwh.scalar(select(self.calcul()).select_from(self.table).where(self.table.c.date.between(debut, fin)))
        return None if v is None else float(v)


# --- Dates ----------------------------------------------------------------------------------------


def _fin(mois: date) -> date:
    return mois.replace(day=calendar.monthrange(mois.year, mois.month)[1])


def _precedent(mois: date) -> date:
    return (mois.replace(day=1) - timedelta(days=1)).replace(day=1)


def dernier_mois_complet(derniere: date, aujourdhui: date) -> date:
    """Un mois à moitié rempli ferait croire à une chute : on ne compare que des mois terminés."""
    mois = derniere.replace(day=1)
    termine = mois < aujourdhui.replace(day=1) and (_fin(mois) - derniere).days <= 2
    return mois if termine else _precedent(mois)


# --- Écriture -------------------------------------------------------------------------------------

NOMS_MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


def _mois(m: date) -> str:
    return f"{NOMS_MOIS[m.month - 1]} {m.year}"


def _nombre(v: float) -> str:
    return (f"{v:,.0f}" if abs(v) >= 100 or v == int(v) else f"{v:,.1f}").replace(",", "\u202f").replace(".", ",")


def _pourcent(v: float) -> str:
    return f"{abs(v) * 100:.0f} %"


# --- Mesures --------------------------------------------------------------------------------------


ACCENTS = {
    "depenses": "dépenses", "credits": "crédits", "operations": "opérations", "eleves": "élèves", "abonnes": "abonnés",
    "reservations": "réservations", "beneficiaires": "bénéficiaires", "quantite": "quantité", "paye": "montant payé",
}


def _libelle(nom: str, agregat: str) -> str:
    mot = ACCENTS.get(nom, nom.replace("_", " "))
    if agregat not in ("nombre", "distinct"):
        return mot
    return f"nombre d'{mot}" if mot[0] in "aeéiou" else f"nombre de {mot}"


def _mesures(dwh: Connection) -> tuple[list[Mesure], list[tuple[dict, Table]]]:
    inspecteur, mesures, fiches = inspect(dwh), [], []
    for identifiant in lire_fiches(dwh):
        f = fiche(identifiant)
        if not inspecteur.has_table(f"silver_fiche_{identifiant}"):
            continue
        table = Table(f"silver_fiche_{identifiant}", MetaData(), autoload_with=dwh)
        fiches.append((f, table))
        mensuel = next((r for r in f["rapports"] if r["axes"][0] == ("date", "mois")), None)
        if mensuel is None or "date" not in table.c:
            continue
        for nom, agregat, champ in mensuel["mesures"][:3]:
            if champ is None or champ in table.c:
                libelle = _libelle(nom, agregat)
                principal = nom == mensuel["mesures"][0][0]
                mesures.append(Mesure(f"{identifiant}/{nom}", libelle, f["sens"] if principal or agregat != "moyenne" else "neutre", agregat, champ, f, table))
    return mesures, fiches


def _cause(m: Mesure, avant: tuple[date, date], apres: tuple[date, date], ecart: float, dwh: Connection) -> str:
    """Cherche où se trouve l'essentiel d'une variation : une agence, un produit, un vendeur…"""
    if m.agregat not in ("somme", "nombre"):
        return ""
    meilleure = (0.0, "")
    for champ in m.fiche["champs"]:
        if champ["type"] != "texte" or champ["nom"] not in m.table.c:
            continue
        colonne = m.table.c[champ["nom"]]
        par_valeur = []
        for debut, fin in (avant, apres):
            lignes = dwh.execute(select(colonne, m.calcul()).select_from(m.table).where(m.table.c.date.between(debut, fin)).group_by(colonne).limit(201)).all()
            par_valeur.append({v: float(n) for v, n in lignes})
        valeurs = set(par_valeur[0]) | set(par_valeur[1])
        if not 2 <= len(valeurs) <= 200:
            continue
        for v in valeurs - {None}:
            difference = par_valeur[1].get(v, 0) - par_valeur[0].get(v, 0)
            part = difference / ecart
            if part > meilleure[0] and not PSEUDONYME.fullmatch(v):
                signe = "+" if difference > 0 else "−"
                meilleure = (part, f"Le plus gros écart vient de {v} ({champ['libelle'].lower()}) : {signe}{_nombre(abs(difference))}.")
    return meilleure[1] if meilleure[0] >= 0.35 else ""


# --- Points à traiter -----------------------------------------------------------------------------


def _point(cle: str, gravite: str, titre: str, detail: str, valeur: float | None = None, rapport: str | None = None) -> dict:
    return {"cle": cle, "gravite": gravite, "titre": titre, "detail": detail.strip(), "valeur": valeur, "rapport": rapport}


def _filtrer(table: Table, filtres: list) -> list:
    comparer = {"superieur": lambda c, v: c > v, "inferieur": lambda c, v: c < v}
    return [comparer[op](table.c[champ], float(v)) for champ, op, v in filtres]


def _points_du_metier(f: dict, table: Table, dwh: Connection) -> list[dict]:
    """Rapports qui ne montrent que des problèmes : retards, impayés, ruptures."""
    points, deja = [], set()
    for r in f["rapports"]:
        filtres = tuple(map(tuple, r["filtres"]))
        axe, (nom, agregat, champ) = r["axes"][0][0], r["mesures"][0]
        if not filtres or filtres in deja or axe not in table.c or any(x[0] not in table.c for x in filtres) or (champ and champ not in table.c):
            continue
        deja.add(filtres)
        condition = _filtrer(table, filtres)
        somme = func.sum(table.c[champ]) if agregat == "somme" else func.count()
        total, lignes = dwh.execute(select(func.coalesce(somme, 0), func.count()).select_from(table).where(*condition)).one()
        if not lignes:
            continue
        total = float(total)
        premiers = dwh.execute(select(table.c[axe], somme).select_from(table).where(*condition).group_by(table.c[axe]).order_by(somme.desc()).limit(3)).all()
        noms = [str(v) for v, _ in premiers if v is not None and not PSEUDONYME.fullmatch(str(v))]
        if agregat == "somme" and total and noms and premiers[0][0] is not None:
            detail = f"{lignes} lignes concernées, dont {_pourcent(float(premiers[0][1]) / total)} du montant pour {noms[0]}." if lignes > 1 else f"Une ligne concernée : {noms[0]}."
        else:
            detail = f"Par exemple : {', '.join(noms)}." if noms else ""
        titre = f"{r['titre'].split(' par ')[0]} : {_nombre(total)}"
        points.append(_point(f"metier/{r['nom']}", "urgent", titre, detail, total, f"rapport_{r['nom']}"))
    return points


def _concentration(m: Mesure, debut: date, fin: date, dwh: Connection) -> list[dict]:
    points = []
    for champ in m.fiche["champs"]:
        if champ["nom"] not in ("client", "produit", "fournisseur", "bailleur") or champ["nom"] not in m.table.c or m.agregat != "somme":
            continue
        colonne = m.table.c[champ["nom"]]
        lignes = dwh.execute(
            select(colonne, m.calcul().label("v")).where(m.table.c.date.between(debut, fin), colonne.is_not(None)).group_by(colonne).order_by(m.calcul().desc())
        ).all()
        total = sum(float(l.v) for l in lignes)
        if len(lignes) < 4 or total <= 0 or float(lignes[0].v) / total < CONCENTRATION:
            continue
        qui = f"« {lignes[0][0]} »" if not PSEUDONYME.fullmatch(lignes[0][0]) else "Une seule valeur"
        points.append(_point(
            f"concentration/{m.fiche['id']}/{champ['nom']}", "info", f"{m.fiche['titre']} : forte dépendance",
            f"{qui} ({champ['libelle'].lower()}) représente {_pourcent(float(lignes[0].v) / total)} du total sur 3 mois.", round(float(lignes[0].v) / total * 100, 1),
        ))
    return points


def tableau(dwh: Connection, aujourdhui: date | None = None) -> dict:
    aujourdhui = aujourdhui or date.today()
    mesures, fiches = _mesures(dwh)
    objectifs = {l.cle: float(l.valeur) for l in dwh.execute(select(objectif))}
    indicateurs, points = [], []
    dernieres: dict[str, date | None] = {}

    for m in mesures:
        identifiant = m.fiche["id"]
        if identifiant not in dernieres:
            # Une date future est une échéance ou une faute de saisie : elle ne doit pas décaler les comparaisons.
            dernieres[identifiant] = dwh.scalar(select(func.max(m.table.c.date)).where(m.table.c.date <= aujourdhui))
            if (d := dernieres[identifiant]) and (aujourdhui - d).days > RETARD_DONNEES:
                points.append(_point(f"donnees/{identifiant}", "attention", f"{m.fiche['titre']} : données anciennes", f"Rien après le {d:%d/%m/%Y}. Actualisez les données avant de décider.", float((aujourdhui - d).days)))
        derniere = dernieres[identifiant]
        if derniere is None:
            continue
        mois = dernier_mois_complet(derniere, aujourdhui)
        avant = _precedent(mois)
        valeur, ancienne = m.sur(mois, _fin(mois), dwh), m.sur(avant, _fin(avant), dwh)
        variation = (valeur - ancienne) / abs(ancienne) if valeur is not None and ancienne else None
        historique, x = [], mois
        for _ in range(6):
            historique.insert(0, {"mois": f"{x:%Y-%m}", "valeur": m.sur(x, _fin(x), dwh)})
            x = _precedent(x)

        # Mois en cours : utile pour suivre un objectif, jamais comparé tel quel à un mois entier.
        en_cours = None
        courant = derniere.replace(day=1)
        if courant > mois:
            fait = m.sur(courant, derniere, dwh)
            rythme = None
            if m.agregat in ("somme", "nombre") and derniere.day >= JOURS_MIN and fait is not None:
                rythme = fait / derniere.day * _fin(courant).day
            en_cours = {"mois": _mois(courant), "jusqu_au": derniere.isoformat(), "valeur": fait, "rythme": rythme}
        but = objectifs.get(m.cle)
        indicateurs.append({
            "cle": m.cle, "fiche": m.fiche["titre"], "libelle": m.libelle, "sens": m.sens, "mois": _mois(mois), "mois_precedent": _mois(avant),
            "valeur": valeur, "precedente": ancienne, "variation": variation, "historique": historique, "en_cours": en_cours, "objectif": but,
        })

        lignes = min(dwh.scalar(select(func.count()).select_from(m.table).where(m.table.c.date.between(d, _fin(d)))) for d in (mois, avant))
        mauvais = variation is not None and abs(variation) >= VARIATION and lignes >= MIN_LIGNES and ((m.sens == "haut" and variation < 0) or (m.sens == "bas" and variation > 0))
        if mauvais and m.cle.split("/")[1] == _principale(m.fiche):
            cause = _cause(m, (avant, _fin(avant)), (mois, _fin(mois)), valeur - ancienne, dwh)
            points.append(_point(
                f"variation/{m.cle}", "urgent" if abs(variation) >= 2 * VARIATION else "attention",
                f"{m.fiche['titre']} : {'baisse' if variation < 0 else 'hausse'} de {_pourcent(variation)}",
                f"{_nombre(valeur)} en {_mois(mois)}, contre {_nombre(ancienne)} en {_mois(avant)} ({m.libelle}). {cause}", valeur, _rapport_mensuel(m.fiche),
            ))
        if but and en_cours and en_cours["rythme"] is not None:
            risque = en_cours["rythme"] > but if m.sens == "bas" else en_cours["rythme"] < but * 0.95
            if risque:
                points.append(_point(
                    f"objectif/{m.cle}", "attention", f"{m.fiche['titre']} : objectif de {_mois(courant)} menacé",
                    f"Au rythme actuel, le mois finirait à {_nombre(en_cours['rythme'])}, pour {'un plafond' if m.sens == 'bas' else 'un objectif'} de {_nombre(but)} ({m.libelle}).", en_cours["rythme"],
                ))
        if m.cle.split("/")[1] == _principale(m.fiche):
            points.extend(_concentration(m, _precedent(avant), _fin(mois), dwh))

    for f, table in fiches:
        points.extend(_points_du_metier(f, table, dwh))
        if "peremption" in table.c:
            limite = aujourdhui + timedelta(days=PEREMPTION)
            n = dwh.scalar(select(func.count()).select_from(table).where(table.c.peremption <= limite, table.c.quantite > 0))
            if n:
                points.append(_point("metier/peremption", "urgent", f"Péremption proche : {n} article{'s' if n > 1 else ''}", f"Périmés ou à moins de {PEREMPTION} jours, encore en stock.", float(n)))
    points.sort(key=lambda p: ("urgent", "attention", "info").index(p["gravite"]))
    return {"indicateurs": indicateurs, "points": points, "decisions": lister_decisions(dwh, {p["cle"]: p["valeur"] for p in points})}


def _principale(f: dict) -> str:
    return next(r for r in f["rapports"] if r["axes"][0] == ("date", "mois"))["mesures"][0][0]


def _rapport_mensuel(f: dict) -> str:
    return "rapport_" + next(r for r in f["rapports"] if r["axes"][0] == ("date", "mois"))["nom"]


# --- Objectifs et décisions -----------------------------------------------------------------------


def fixer_objectif(cle: str, o: Objectif, dwh: Connection) -> None:
    if cle not in {m.cle for m in _mesures(dwh)[0]}:
        raise ConfigError("Ce chiffre n'est plus suivi.")
    dwh.execute(delete(objectif).where(objectif.c.cle == cle))
    if o.valeur:
        dwh.execute(insert(objectif).values(cle=cle, valeur=o.valeur))


def lister_decisions(dwh: Connection, valeurs: dict[str, float | None]) -> list[dict]:
    lignes = dwh.execute(select(decision).order_by(decision.c.creee_le.desc()).limit(200)).mappings().all()
    return [
        {
            **{k: l[k] for k in ("id", "sujet", "texte", "responsable", "echeance", "statut", "point", "auteur")},
            "creee_le": l["creee_le"].replace(tzinfo=UTC),
            # Pour juger de l'effet : la valeur du jour de la décision, et celle d'aujourd'hui.
            "depart": None if l["depart"] is None else float(l["depart"]), "actuelle": valeurs.get(l["point"]) if l["point"] else None, "disparu": bool(l["point"]) and l["point"] not in valeurs,
        }
        for l in lignes
    ]


def _verifier(d: Decision) -> dict:
    if d.echeance:
        try:
            date.fromisoformat(d.echeance)
        except ValueError as erreur:
            raise ConfigError("Cette date n'existe pas.") from erreur
    return {k: v.strip() for k, v in d.model_dump().items()}


def prendre_decision(d: Decision, auteur: str, dwh: Connection) -> str:
    propre, identifiant = _verifier(d), uuid.uuid4().hex[:12]
    depart = next((p["valeur"] for p in tableau(dwh)["points"] if p["cle"] == d.point), None) if d.point else None
    dwh.execute(insert(decision).values(id=identifiant, **propre, auteur=auteur, creee_le=datetime.now(UTC).replace(tzinfo=None), depart=depart))
    return identifiant


def modifier_decision(identifiant: str, d: Decision, dwh: Connection) -> None:
    propre = _verifier(d)
    propre.pop("point")  # le point d'origine ne change pas, sinon l'effet mesuré n'aurait plus de sens
    if not dwh.execute(update(decision).where(decision.c.id == identifiant).values(**propre)).rowcount:
        raise ConfigError("Cette décision n'existe plus.")


def supprimer_decision(identifiant: str, dwh: Connection) -> None:
    dwh.execute(delete(decision).where(decision.c.id == identifiant))
