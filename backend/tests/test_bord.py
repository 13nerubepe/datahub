"""Tableau de bord filtrable."""

import json
from datetime import date

import pytest
from test_datahub import api, bases, inscrire, reussie  # noqa: F401
from test_questions import preparer

from app.bord import periode_precedente


def lire(api, filtres=None, **params):
    r = api.get("/api/rapports/tableau", params={"filtres": json.dumps(filtres or {}), **params})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize(("du", "au", "avant"), [
    ((2026, 11, 1), (2026, 11, 30), ((2026, 10, 1), (2026, 10, 31))),
    ((2026, 3, 1), (2026, 3, 31), ((2026, 2, 1), (2026, 2, 28))),
    ((2026, 1, 1), (2026, 3, 31), ((2025, 10, 1), (2025, 12, 31))),
    ((2026, 3, 1), (2026, 3, 30), ((2026, 2, 1), (2026, 2, 28))),
    ((2026, 12, 1), (2026, 12, 12), ((2026, 11, 1), (2026, 11, 12))),
    ((2026, 11, 10), (2026, 11, 16), ((2026, 11, 3), (2026, 11, 9))),
])
def test_periode_precedente(du, au, avant):
    assert periode_precedente(date(*du), date(*au)) == (date(*avant[0]), date(*avant[1]))


def test_tableau_et_filtres(api):
    preparer(api)
    # Un second sujet, sans ville : le filtre n'a pas d'effet sur lui, et la réponse le dit.
    depenses = "date;montant;categorie\n05/10/2026;300;Loyer\n05/11/2026;700;Transport"
    assert api.put("/api/fichiers", params={"nom": "depenses.csv"}, content=depenses.encode()).status_code < 300
    reussie()
    champs = {c: {"colonne": c} for c in ("date", "montant", "categorie")}
    assert api.put("/api/modeles/depenses", json={"origines": [{"table": "fichiers/depenses.csv", "champs": champs}]}).status_code < 300
    reussie("construction")

    t = lire(api)
    cartes = {c["cle"]: c for c in t["cartes"]}
    assert cartes["ventes/montant"]["valeur"] == 13200 and cartes["depenses/montant"]["valeur"] == 1000 and len(cartes) == 3
    assert cartes["ventes/montant"]["variation"] is None and [p["mois"] for p in cartes["ventes/montant"]["points"]] == ["2026-10", "2026-11"]
    assert t["dates"] == {"min": "2026-10-01", "max": "2026-11-15"}
    villes = next(f for f in t["filtres"] if f["champ"] == "point_de_vente")
    assert villes["valeurs"] == ["Douala", "Garoua", "Yaoundé"]
    # Sans filtre, les graphiques disent la même chose que les rapports Gold.
    for r in api.get("/api/rapports").json():
        attendu = api.get(f"/api/entrepot/{r['nom']}/graphique", params={"axe": r["axe"], "mesure": r["mesure"], **({"serie": r["serie"]} if r["serie"] else {})}).json()
        assert next(x for x in t["rapports"] if x["nom"] == r["nom"])["graphique"] == attendu

    t = lire(api, {"point_de_vente": ["Yaoundé", "Garoua"]}, du="2026-11-01", au="2026-11-30")
    cartes = {c["cle"]: c for c in t["cartes"]}
    assert cartes["ventes/montant"]["valeur"] == 3200 and cartes["ventes/montant"]["sans_effet"] == []
    assert cartes["depenses/montant"]["valeur"] == 700 and cartes["depenses/montant"]["sans_effet"] == ["Point de vente ou ville"]
    assert round(cartes["depenses/montant"]["variation"], 2) == 1.33
    jours = next(r for r in t["rapports"] if r["nom"] == "rapport_ventes_par_mois")
    assert jours["par_jour"] and jours["graphique"]["libelles"][0] == "2026-11-01" and not jours["graphique"]["par_mois"] and jours["graphique"]["ordonne"]
    rapport = next(r for r in t["rapports"] if r["nom"] == "rapport_ventes_par_point_de_vente")
    assert rapport["graphique"]["libelles"] == ["Yaoundé", "Garoua"] and rapport["champ"] == "point_de_vente"

    d = lire(api, fiche="ventes", par="client")["detail"]
    assert d["titre"] == "Client" and d["lignes"][0]["nom"] == "C1" and d["lignes"][0]["valeurs"][0] == 4000 and d["groupes"] == 10
    assert api.get("/api/rapports/tableau", params={"filtres": '{"montant": ["1"]}'}).status_code == 400
    assert api.get("/api/rapports/tableau", params={"filtres": "n'importe quoi"}).status_code == 400
    assert api.get("/api/rapports/tableau", params={"du": "2026-12-01", "au": "2026-11-01"}).status_code == 400


def test_sans_rapport(api):
    assert lire(api) == {"filtres": [], "dates": None, "cartes": [], "rapports": [], "detail": None}
