"""Exports PowerPoint, Excel et CSV, et liens de lecture pour Power BI."""

import base64
import io

import openpyxl
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from test_datahub import bases  # noqa: F401
from test_structures import copier, deux, envoyer, espace, preparer_ventes  # noqa: F401

from app import export, exploration
from app.api import app


@pytest.fixture
def ventes(deux):
    alpha, _ = deux
    alpha.put("/api/modeles/ventes", json=preparer_ventes(alpha))
    copier(alpha)
    return alpha


def exporter(client, format, **parametres):
    reponse = client.get("/api/rapports/export", params={"format": format} | parametres)
    assert reponse.status_code == 200, reponse.text
    assert "filename*=UTF-8''Rapports%20Alpha%20SARL" in reponse.headers["content-disposition"]
    return io.BytesIO(reponse.content)


def test_powerpoint(ventes):
    tampon = io.BytesIO()
    Image.new("RGB", (60, 30), "red").save(tampon, "PNG")
    logo = "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode()
    assert ventes.put("/api/structure", json={"nom": "Alpha SARL", "secteur": "boutique", "ville": "Douala", "logo": logo}).status_code == 204
    p = Presentation(exporter(ventes, "pptx", formes="rapport_ventes_par_mois:courbe,rapport_ventes_par_produit:secteurs"))
    assert [d.shapes.title.text for d in p.slides] == ["Alpha SARL", "Ventes par mois", "Produits les plus vendus", "Ventes par point de vente"]
    graphiques = [s.chart for d in p.slides for s in d.shapes if s.has_chart]
    assert [str(g.chart_type).split(" ")[0] for g in graphiques] == ["LINE_MARKERS", "DOUGHNUT", "COLUMN_CLUSTERED"]
    assert list(graphiques[0].plots[0].categories) == ["janv. 2026", "févr. 2026"] and list(graphiques[0].series[0].values) == [57500, 30000]
    assert graphiques[0].value_axis.minimum_scale == graphiques[2].value_axis.minimum_scale == 0  # jamais d'axe coupé
    assert any("Total montant : 87\u202f500" in s.text_frame.text for s in p.slides[1].shapes if s.has_text_frame)


@pytest.mark.parametrize("forme", exploration.FORMES)
def test_toutes_les_formes(forme):
    for series in ([("montant", [3.0, 2.5, 1.0])], [("a", [3, 2, 1]), ("b", [1, 1, 1])]):
        r = export.Rapport("Titre / avec : des * signes", "Ventes", "montant", 6.5, forme, ["A", "B", "=1+1"], series)
        structure = {"nom": "=Alpha", "logo": None}
        assert len(Presentation(io.BytesIO(export.powerpoint(structure, "x", [r, r], export.ENCRE))).slides) == 3
        classeur = openpyxl.load_workbook(io.BytesIO(export.excel(structure, "x", [r, r], export.ENCRE)))
        assert len(classeur.sheetnames) == 3 and classeur["Sommaire"]["A1"].data_type == "s"
        assert len(classeur.worksheets[1]._charts) == (forme not in ("chiffre", "tableau"))


def test_excel(ventes):
    classeur = openpyxl.load_workbook(exporter(ventes, "xlsx"))
    assert classeur.sheetnames == ["Sommaire", "Ventes par mois", "Produits les plus vendus", "Ventes par point de vente"]
    feuille = classeur["Ventes par point de vente"]
    assert [[c.value for c in l] for l in feuille.iter_rows(min_row=3, max_col=2)] == [["Ventes", "montant"], ["Douala", 75000], ["Garoua", 12500]]
    assert classeur["Sommaire"]["C5"].value == 87500


def test_rien_a_exporter_et_couleurs(deux, ventes):
    assert "Mes rapports" in deux[1].get("/api/rapports/export?format=pptx").json()["detail"]
    assert ventes.get("/api/rapports/export?format=pptx&couleurs=rouge").status_code == 400
    exporter(ventes, "pptx", couleurs="70455f,d0623f,b39a45,a98fa3,8aa08c,d9a08c,38293a")


def test_table_entiere(ventes):
    envoyer(ventes, "v2.csv", 'date;Montant TTC;Article;Magasin\n03/01/2026;45,5;"=CMD(1);x";Douala\n04/01/2026;-3;Riz;\n')
    copier(ventes)
    ventes.put("/api/modeles/ventes", json={"origines": [{"table": "fichiers/v2.csv", "champs": {"date": {"colonne": "date"}, "montant": {"colonne": "Montant TTC"}, "produit": {"colonne": "Article"}, "point_de_vente": {"colonne": "Magasin"}}}]})
    copier(ventes)
    lignes = ventes.get("/api/entrepot/fiche_ventes/export?format=csv").content.decode("utf-8-sig").splitlines()
    assert lignes[0] == "date;montant;produit;point_de_vente" and lignes[2] == "2026-01-04;-3;Riz;"
    assert lignes[1].startswith("2026-01-03;45,5") and lignes[1].endswith("\"'=CMD(1);x\";Douala")
    f = openpyxl.load_workbook(io.BytesIO(ventes.get("/api/entrepot/fiche_ventes/export?format=xlsx").content)).active
    assert f["C2"].value == "=CMD(1);x" and f["C2"].data_type == "s" and f["B2"].value == 45.5 and f["A2"].is_date
    assert ventes.get("/api/entrepot/pirate/export?format=csv").status_code == 400


def test_liens_pour_power_bi(deux, ventes):
    _, beta = deux
    creer = lambda detail: ventes.post("/api/administration/liens", json={"nom": "Power BI", "detail": detail}).json()["secret"]  # noqa: E731
    rapports, tout = creer(False), creer(True)
    dehors = TestClient(app, base_url="http://localhost")
    lignes = dehors.get(f"/api/flux/{rapports}/rapport_ventes_par_point_de_vente.json").json()
    assert lignes == [{"point_de_vente": "Douala", "montant": 75000.0, "ventes": 2.0}, {"point_de_vente": "Garoua", "montant": 12500.0, "ventes": 1.0}]
    assert dehors.get(f"/api/flux/{rapports}/rapport_ventes_par_mois.csv").text.splitlines()[1].startswith("2026-01-01,57500")
    assert dehors.get(f"/api/flux/{rapports}/fiche_ventes.json").status_code == 400  # données ligne par ligne non accordées
    assert len(dehors.get(f"/api/flux/{tout}/fiche_ventes.json").json()) == 3
    for mauvais in ("x/rapport_ventes_par_mois.json", f"{tout}/journal_sync.json", f"{tout}/bronze_fichiers_ventes.json", f"{tout}/rapport_ventes_par_mois.exe"):
        assert dehors.get(f"/api/flux/{mauvais}").status_code in (400, 404), mauvais
    # Le secret n'est jamais réaffiché, et un lien ne donne accès à rien d'autre.
    liens = ventes.get("/api/administration/liens")
    assert tout not in liens.text and [l["dernier_usage"] is not None for l in liens.json()] == [True, True]
    assert dehors.get("/api/rapports", headers={"Authorization": f"Bearer {tout}"}).status_code == 401
    assert beta.get("/api/administration/liens").json() == []
    beta.delete(f"/api/administration/liens/{liens.json()[1]['id']}")
    assert dehors.get(f"/api/flux/{tout}/fiche_ventes.json").status_code == 200
    ventes.delete(f"/api/administration/liens/{liens.json()[1]['id']}")
    assert dehors.get(f"/api/flux/{tout}/fiche_ventes.json").status_code == 404
