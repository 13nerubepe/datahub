"""Métiers et rapports préparés. Le contenu est dans metiers.yml : on peut l'enrichir sans toucher au code.

L'utilisateur indique où se trouve chaque information. DataHub en tire une table Silver, puis un rapport Gold
pour chaque question dont tous les champs sont remplis.
"""

import json
import re
import unicodedata
from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field
from sqlalchemy import Connection, delete, insert, inspect, select

from .config import ConfigError
from .EDA import Recette, enregistrer_recette, lire_recettes, supprimer_recette
from .extraction import nom_brut
from .exploration import lire_formes
from .modele import modele_metier
from .selections import lire_selection


class Contenu(BaseModel):
    colonne: str | None = None
    constante: str | None = Field(default=None, max_length=100)


class OrigineFiche(BaseModel):
    table: str  # source/table
    champs: dict[str, Contenu]


@cache
def _catalogue() -> tuple[list[dict], dict[str, dict]]:
    brut = yaml.safe_load((Path(__file__).parent / "metiers.yml").read_text(encoding="utf-8"))
    secteurs = [
        # Le libellé peut contenir des virgules : tout ce qui précède la liste des fiches en fait partie.
        {"id": identifiant, "libelle": ", ".join(infos[:-1]), "groupe": groupe, "fiches": infos[-1]}
        for groupe, membres in brut["secteurs"].items() for identifiant, infos in membres.items()
    ]
    fiches = {}
    for identifiant, fiche in brut["fiches"].items():
        champs = [
            {"nom": nom, "libelle": ", ".join(infos[:-2]), "type": infos[-2].rstrip("*"), "obligatoire": infos[-2].endswith("*"), "habituels": infos[-1]}
            for nom, infos in fiche["champs"].items()
        ]
        rapports = []
        for nom, infos in fiche["rapports"].items():
            premier = next(i for i, x in enumerate(infos) if isinstance(x, list))
            axes, mesures, *filtres = infos[premier:]
            rapports.append({
                "nom": nom, "titre": ", ".join(infos[:premier]),
                "axes": [(a.partition(":")[0], a.partition(":")[2] or None) for a in axes],
                "mesures": [(m, *(c.split() + [None])[:2]) for m, c in mesures.items()],
                "filtres": [f.split(" ", 2) for f in (filtres[0] if filtres else [])],
            })
        fiches[identifiant] = {"id": identifiant, "titre": fiche["titre"], "aide": fiche["aide"], "sens": fiche.get("sens", "haut"), "champs": champs, "rapports": rapports}
    return secteurs, fiches


def secteurs() -> list[dict]:
    return _catalogue()[0]


def secteur(identifiant: str) -> dict:
    trouve = next((s for s in secteurs() if s["id"] == identifiant), None)
    if trouve is None:
        raise ConfigError("Choisissez un domaine d'activité dans la liste.")
    return trouve


def fiche(identifiant: str) -> dict:
    if identifiant not in _catalogue()[1]:
        raise ConfigError("Ce modèle n'existe pas.")
    return _catalogue()[1][identifiant]


# --- Reconnaître les colonnes ---------------------------------------------------------------------


def _simple(texte: str) -> str:
    sans_accents = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", re.sub(r"([a-z])([A-Z])", r"\1_\2", sans_accents).lower()).strip("_")


def reconnaitre(f: dict, colonnes: list[str]) -> dict[str, str]:
    """Propose une colonne pour chaque champ, d'après son nom. L'utilisateur corrige si besoin."""
    simples = {c: _simple(c) for c in colonnes}
    notes = []
    for i, champ in enumerate(f["champs"]):
        for rang, habituel in enumerate(champ["habituels"]):
            for colonne, simple in simples.items():
                if simple == habituel or simple.replace("_", "") == habituel.replace("_", ""):
                    notes.append((0, rang, i, champ["nom"], colonne))
                elif len(habituel) > 3 and set(habituel.split("_")) <= set(simple.split("_")):
                    notes.append((1, rang, i, champ["nom"], colonne))
    resultat: dict[str, str] = {}
    for _, _, _, champ, colonne in sorted(notes):
        if champ not in resultat and colonne not in resultat.values():
            resultat[champ] = colonne
    return resultat


def tables_copiees(dwh: Connection) -> list[dict]:
    inspecteur = inspect(dwh)
    return [
        {"table": f"{source}/{nom}", "colonnes": choix.colonnes}
        for source, tables in lire_selection(dwh).items() for nom, choix in tables.items() if inspecteur.has_table(nom_brut(source, nom))
    ]


# --- Passer d'une fiche à des tables ---------------------------------------------------------------


def _remplis(origines: list[OrigineFiche]) -> set[str]:
    return {nom for o in origines for nom, c in o.champs.items() if c.colonne or (c.constante or "").strip()}


def composer(f: dict, origines: list[OrigineFiche]) -> list[Recette]:
    """Une table Silver, puis les rapports Gold possibles avec les champs remplis."""
    champs = {c["nom"]: c for c in f["champs"]}
    for o in origines:
        if inconnus := set(o.champs) - set(champs):
            raise ConfigError(f"Champ inconnu : {', '.join(sorted(inconnus))}.")
        if manquants := [c["libelle"] for c in f["champs"] if c["obligatoire"] and c["nom"] not in _remplis([o])]:
            raise ConfigError(f"Indiquez où se trouve : {', '.join(manquants)}.")
    remplis = _remplis(origines)
    colonnes = [c for c in f["champs"] if c["nom"] in remplis]

    def valeur(o: OrigineFiche, nom: str) -> dict:
        contenu = o.champs.get(nom) or Contenu()
        if contenu.colonne:
            return {"colonne": f"{o.table}/{contenu.colonne}"}
        return {"constante": contenu.constante.strip()} if (contenu.constante or "").strip() else {}

    silver = f"fiche_{f['id']}"
    recettes = [Recette(
        nom=silver, colonnes=[{"nom": c["nom"], "type": c["type"]} for c in colonnes],
        origines=[{"table": o.table, "valeurs": [valeur(o, c["nom"]) for c in colonnes]} for o in origines],
    )]
    for r in f["rapports"]:
        axes = [a for a in r["axes"] if a[0] in remplis]
        mesures = [m for m in r["mesures"] if m[2] is None or m[2] in remplis]
        # Le premier axe et la première mesure font le rapport. Les autres le complètent s'ils sont disponibles.
        if r["axes"][0] not in axes or r["mesures"][0] not in mesures or any(x[0] not in remplis for x in r["filtres"]):
            continue
        recettes.append(Recette(
            nom=f"rapport_{r['nom']}", niveau="gold",
            colonnes=[
                *({"nom": nom, "type": champs[nom]["type"], "periode": periode} for nom, periode in axes),
                *({"nom": f"{nom}_total" if nom in dict(axes) else nom, "type": "nombre", "agregat": agregat} for nom, agregat, _ in mesures),
            ],
            origines=[{
                "table": f"silver/{silver}",
                "filtres": [{"colonne": f"silver/{silver}/{c}", "operateur": op, "valeur": v} for c, op, v in r["filtres"]],
                "valeurs": [*({"colonne": f"silver/{silver}/{nom}"} for nom, _ in axes), *({"colonne": f"silver/{silver}/{c}"} if c else {} for _, _, c in mesures)],
            }],
        ))
    return recettes


def lire_fiches(dwh: Connection) -> dict[str, list[OrigineFiche]]:
    """Fiches remplies dont la table Silver existe toujours."""
    noms = {r.nom for r in lire_recettes(dwh)}
    return {
        l.fiche: [OrigineFiche(**o) for o in json.loads(l.definition)]
        for l in dwh.execute(select(modele_metier)) if f"fiche_{l.fiche}" in noms and l.fiche in _catalogue()[1]
    }


def _noms(f: dict) -> set[str]:
    return {f"fiche_{f['id']}", *(f"rapport_{r['nom']}" for r in f["rapports"])}


def enregistrer_fiche(f: dict, origines: list[OrigineFiche], dwh: Connection) -> None:
    existantes = {r.nom for r in lire_recettes(dwh)}
    if existantes & _noms(f) and not dwh.scalar(select(modele_metier.c.fiche).where(modele_metier.c.fiche == f["id"])):
        raise ConfigError(f"Une table nommée {sorted(existantes & _noms(f))[0]} existe déjà dans Traitement. Supprimez-la d'abord.")
    nouvelles = composer(f, origines)
    for nom in existantes & _noms(f) - {r.nom for r in nouvelles}:
        supprimer_recette(nom, dwh)
    for recette in nouvelles:
        enregistrer_recette(recette, dwh)
    dwh.execute(delete(modele_metier).where(modele_metier.c.fiche == f["id"]))
    dwh.execute(insert(modele_metier).values(fiche=f["id"], definition=json.dumps([o.model_dump() for o in origines])))


def supprimer_fiche(f: dict, dwh: Connection) -> None:
    for nom in {r.nom for r in lire_recettes(dwh)} & _noms(f):
        supprimer_recette(nom, dwh)
    dwh.execute(delete(modele_metier).where(modele_metier.c.fiche == f["id"]))


def lister_rapports(dwh: Connection) -> list[dict]:
    """Rapports construits, dans l'ordre du catalogue, avec ce qu'il faut pour tracer leur graphique."""
    recettes, formes = {r.nom: r for r in lire_recettes(dwh)}, lire_formes(dwh)
    inspecteur, resultat = inspect(dwh), []
    for identifiant in lire_fiches(dwh):
        f = fiche(identifiant)
        for r in f["rapports"]:
            nom = f"rapport_{r['nom']}"
            if nom not in recettes or not inspecteur.has_table(f"gold_{nom}"):
                continue
            axes = [c for c in recettes[nom].colonnes if not c.agregat]
            mesures = [c for c in recettes[nom].colonnes if c.agregat]
            if not axes or not mesures:  # table modifiée à la main dans Traitement
                continue
            resultat.append({
                "nom": nom, "titre": r["titre"], "fiche": f["titre"], "axe": axes[0].nom, "serie": axes[1].nom if len(axes) > 1 else None,
                "mesure": mesures[0].nom, "total": mesures[0].agregat in ("somme", "nombre"), "forme": formes.get(nom),
            })
    return resultat
