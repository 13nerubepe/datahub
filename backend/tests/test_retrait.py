"""Supprimer une source : ce qui en dépend est annoncé, puis effacé seulement si l'utilisateur est d'accord."""

from sqlalchemy import inspect
from test_datahub import api, bases, exemple, inscrire, reussie  # noqa: F401


def noms(api):
    return {s["nom"] for s in api.get("/api/sources").json()}


def test_source_encore_utilisee(exemple, bases):  # noqa: F811
    reussie()
    liees = {t["nom"] for t in exemple.get("/api/sources/magasin/dependances").json()}
    assert {"clients", "ventes", "ventes_par_mois"} <= liees
    refus = exemple.delete("/api/sources/magasin")
    assert refus.status_code == 400 and "ventes_par_mois" in refus.json()["detail"]
    assert "magasin" in noms(exemple) and "ventes" in {r["nom"] for r in exemple.get("/api/recettes").json()}

    assert exemple.delete("/api/sources/magasin", params={"avec_tables": True}).status_code == 204
    assert not liees & {r["nom"] for r in exemple.get("/api/recettes").json()}
    assert "magasin" not in noms(exemple) and "boutique" in noms(exemple)
    tables = set(inspect(bases[2]).get_table_names())
    assert not {t for t in tables if t.startswith(("bronze_magasin", "silver_ventes", "gold_ventes"))}
    assert "bronze_boutique_clients" in tables
    reussie()


def test_tout_supprimer_puis_remettre(api):
    for nom in ("boutique", "magasin", "objectifs"):
        assert api.delete(f"/api/sources/{nom}").status_code == 204
    assert noms(api) == set()
    assert len(api.get("/api/sources-retirees").json()) == 3
    assert api.delete("/api/sources-retirees").status_code == 204
    assert noms(api) == {"boutique", "magasin", "objectifs"} and api.get("/api/sources-retirees").json() == []


def test_fichier_utilise_par_un_rapport(api):
    contenu = "date;montant\n" + "\n".join(f"0{i}/01/2026;{i * 1000}" for i in range(1, 9))
    for nom in ("ventes.csv", "autre.csv"):
        assert api.put("/api/fichiers", params={"nom": nom}, content=contenu.encode()).status_code in (200, 201), nom
    reussie()
    table = "fichiers/ventes.csv"
    corps = {"origines": [{"table": table, "champs": {"date": {"colonne": "date"}, "montant": {"colonne": "montant"}}}]}
    reponse = api.put("/api/modeles/ventes", json=corps)
    assert reponse.status_code < 300, reponse.text
    liees = api.get("/api/sources/fichiers/dependances", params={"fichier": "ventes.csv"}).json()
    assert "fiche_ventes" in {t["nom"] for t in liees}
    assert api.get("/api/sources/fichiers/dependances", params={"fichier": "autre.csv"}).json() == []
    assert api.delete("/api/fichiers", params={"nom": "ventes.csv"}).status_code == 400
    assert api.delete("/api/fichiers", params={"nom": "ventes.csv", "avec_tables": True}).status_code == 204
    assert api.get("/api/recettes").json() == [] and [f["nom"] for f in api.get("/api/fichiers").json()] == ["autre.csv"]


def test_source_inconnue(api):
    assert api.delete("/api/sources/rien").status_code == 400
