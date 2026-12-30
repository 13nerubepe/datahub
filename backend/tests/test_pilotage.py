"""Tableau de décision : comparaisons, objectifs, points à traiter et décisions."""

from datetime import date

import pytest
from test_datahub import bases  # noqa: F401
from test_structures import copier, deux, envoyer, espace  # noqa: F401

from app import config, pilotage

AUJOURDHUI = date(2026, 12, 20)


def charger(client, fiche, lignes, colonnes):
    nom = f"{fiche}.csv"
    assert envoyer(client, nom, "\n".join([";".join(colonnes), *lignes])).status_code == 200
    copier(client)
    reponse = client.put(f"/api/modeles/{fiche}", json={"origines": [{"table": f"fichiers/{nom}", "champs": {c: {"colonne": c} for c in colonnes}}]})
    assert reponse.status_code == 200, reponse.text
    copier(client)


def ventes(client, *mois):
    """Pour chaque mois : (année-mois, montant à Douala, montant à Garoua, dernier jour), réparti sur dix ventes par ville."""
    lignes = []
    for m, douala, garoua, dernier in mois:
        for i in range(10):
            jour = 1 + i * (dernier - 1) // 9
            lignes += [f"{m}-{jour:02d};{douala / 10};Douala", f"{m}-{jour:02d};{garoua / 10};Garoua"]
    charger(client, "ventes", lignes, ["date", "montant", "point_de_vente"])


def lire(client, jour=AUJOURDHUI):
    with config.dans_espace(espace(client)), config.entrepot().connect() as dwh:
        return pilotage.tableau(dwh, jour)


def points(client, jour=AUJOURDHUI):
    return {p["cle"]: p for p in lire(client, jour)["points"]}


@pytest.mark.parametrize(("derniere", "aujourdhui", "attendu"), [
    ("2026-12-20", "2026-12-20", "2026-11-01"), ("2026-11-30", "2026-12-20", "2026-11-01"), ("2026-11-28", "2026-12-20", "2026-11-01"),
    ("2026-11-15", "2026-12-20", "2026-10-01"), ("2026-12-31", "2026-12-31", "2026-11-01"), ("2026-01-31", "2026-02-02", "2026-01-01"), ("2026-01-10", "2026-01-10", "2025-12-01"),
])
def test_seuls_les_mois_termines_sont_compares(derniere, aujourdhui, attendu):
    assert pilotage.dernier_mois_complet(date.fromisoformat(derniere), date.fromisoformat(aujourdhui)) == date.fromisoformat(attendu)


def test_baisse_et_sa_cause(deux):
    alpha, beta = deux
    ventes(alpha, ("2026-10", 1000, 1000, 31), ("2026-11", 950, 400, 30), ("2026-12", 300, 100, 20))
    t = lire(alpha)
    montant = next(i for i in t["indicateurs"] if i["cle"] == "ventes/montant")
    assert (montant["mois"], montant["valeur"], montant["precedente"]) == ("novembre 2026", 1350, 2000) and montant["variation"] == pytest.approx(-0.325)
    assert montant["en_cours"]["valeur"] == 400 and montant["en_cours"]["rythme"] == pytest.approx(620)
    assert montant["libelle"] == "montant" and pilotage._libelle("eleves", "distinct") == "nombre d'élèves" and pilotage._libelle("ventes", "nombre") == "nombre de ventes"
    assert [h["valeur"] for h in montant["historique"]][-2:] == [2000, 1350] and len(montant["historique"]) == 6
    p = points(alpha)["variation/ventes/montant"]
    assert p["gravite"] == "urgent" and p["titre"] == "Ventes : baisse de 32 %" and "Garoua (point de vente ou ville) : −600" in p["detail"]
    assert lire(beta) == {"indicateurs": [], "points": [], "decisions": []}


def test_hausse_petite_variation_et_peu_de_lignes(deux):
    alpha, beta = deux
    ventes(alpha, ("2026-10", 1000, 1000, 31), ("2026-11", 3000, 1000, 30))  # une hausse des ventes n'est pas un problème
    assert not [c for c in points(alpha) if c.startswith("variation")]
    charger(beta, "ventes", ["2026-10-01;900", "2026-10-31;900", "2026-11-30;100"], ["date", "montant"])
    assert not [c for c in points(beta) if c.startswith("variation")]  # trop peu de lignes pour conclure


def test_depenses_en_hausse(deux):
    alpha, _ = deux
    charger(alpha, "depenses", [f"2026-{m}-{j:02d};{v};{n}" for m, v in (("10", 100), ("11", 118)) for j, n in enumerate(["Loyer", "Transport"] * 15, 1)], ["date", "montant", "categorie"])
    p = points(alpha)["variation/depenses/montant"]
    assert p["gravite"] == "attention" and "hausse de 18 %" in p["titre"]


def test_retards_ruptures_et_donnees_anciennes(deux):
    alpha, beta = deux
    charger(beta, "credits", [f"2026-08-{j:02d};1000;{r};{t};{a}" for j, r, t, a in ((1, 800, 40, "Garoua"), (2, 200, 5, "Douala"), (3, 500, 0, "Douala"))], ["date", "montant", "reste", "retard", "agence"])
    p = points(beta)
    assert p["metier/retards_par_agence"]["titre"] == "Crédits en retard : 1\u202f000" and "80 % du montant pour Garoua" in p["metier/retards_par_agence"]["detail"]
    assert "03/08/2026" in p["donnees/credits"]["detail"]
    charger(alpha, "stock", ["Riz;0;2027-12-01", "Lait;5;2027-01-10", "Sel;9;2028-01-01"], ["produit", "quantite", "peremption"])
    p = points(alpha)
    assert p["metier/articles_en_rupture"]["titre"] == "Articles en rupture : 1" and "Riz" in p["metier/articles_en_rupture"]["detail"]
    assert p["metier/peremption"]["valeur"] == 1


def test_dependance_a_un_client(deux):
    alpha, _ = deux
    charger(alpha, "ventes", [f"2026-11-{j:02d};{600 if c == 'A' else 100};{c}" for j, c in enumerate("ABCDE" * 6, 1)], ["date", "montant", "client"])
    p = points(alpha)["concentration/ventes/client"]
    assert p["gravite"] == "info" and "« A »" in p["detail"] and "60 %" in p["detail"]


def test_date_future_ignoree(deux):
    alpha, _ = deux
    ventes(alpha, ("2026-10", 1000, 1000, 31), ("2026-11", 1000, 1000, 30), ("2027-05", 10, 10, 20))
    assert lire(alpha)["indicateurs"][0]["mois"] == "novembre 2026"


def test_objectif(deux):
    alpha, beta = deux
    ventes(alpha, ("2026-11", 1000, 1000, 30), ("2026-12", 300, 100, 20))
    fixer = lambda v, cle="ventes/montant": alpha.put(f"/api/decisions/objectifs/{cle}", json={"valeur": v}).status_code  # noqa: E731
    assert fixer(1000) == 204 and "finirait à 620, pour un objectif de 1\u202f000" in points(alpha)["objectif/ventes/montant"]["detail"]
    assert fixer(600) == 204 and "objectif/ventes/montant" not in points(alpha)
    assert fixer(-5) == 422 and fixer(5, "ventes/pirate") == 400
    assert fixer(None) == 204 and lire(alpha)["indicateurs"][0]["objectif"] is None


def test_decision_et_son_effet(deux):
    _, beta = deux
    colonnes = ["date", "montant", "reste", "retard", "agence"]
    charger(beta, "credits", ["2026-08-01;1000;800;40;Garoua", "2026-08-02;1000;200;5;Douala"], colonnes)
    d = {"sujet": "Crédits en retard", "texte": "Relancer les 10 plus gros dossiers", "responsable": "Paul", "echeance": "2026-12-31", "point": "metier/retards_par_agence"}
    identifiant = beta.post("/api/decisions", json=d).json()["id"]
    charger(beta, "credits", ["2026-08-01;1000;300;40;Garoua", "2026-08-02;1000;0;0;Douala"], colonnes)
    lue = beta.get("/api/decisions").json()["decisions"][0]
    assert (lue["depart"], lue["actuelle"], lue["auteur"], lue["statut"], lue["disparu"]) == (1000, 300, "Awa Ndi", "a_faire", False)
    assert beta.put(f"/api/decisions/{identifiant}", json=d | {"statut": "faite", "point": "autre"}).status_code == 204
    lue = beta.get("/api/decisions").json()["decisions"][0]
    assert lue["statut"] == "faite" and lue["point"] == "metier/retards_par_agence"
    assert beta.post("/api/decisions", json=d | {"echeance": "2026-02-31"}).status_code == 400
    assert beta.put("/api/decisions/absente", json=d).status_code == 400
    assert deux[0].get("/api/decisions").json()["decisions"] == []
    assert beta.delete(f"/api/decisions/{identifiant}").status_code == 204 and beta.get("/api/decisions").json()["decisions"] == []


def test_lecteur_consulte_sans_decider(deux):
    from app import securite

    assert securite.autorise("lecteur", "GET", "/api/decisions") and not securite.autorise("lecteur", "POST", "/api/decisions") and securite.autorise("editeur", "POST", "/api/decisions")
