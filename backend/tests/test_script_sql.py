"""Data warehouse en un fichier .sql, importé pour de vrai quand PostgreSQL ou MySQL est disponible."""

import os

import pytest
from sqlalchemy import create_engine, text
from test_datahub import api, bases, inscrire, reussie  # noqa: F401

PIEGES = "date;montant;ville\n05/10/2026;1234,56;L'Étoile \\ d'or\n06/10/2026;-3;\"a;b\"\n07/10/2026;0,1;\"'); DROP TABLE x; --\"\n08/11/2026;;🚕 Mokolo"


def preparer(api):
    assert api.put("/api/fichiers", params={"nom": "v.csv"}, content=PIEGES.encode()).status_code < 300
    reussie()
    champs = {"date": {"colonne": "date"}, "montant": {"colonne": "montant"}, "point_de_vente": {"colonne": "ville"}}
    assert api.put("/api/modeles/ventes", json={"origines": [{"table": "fichiers/v.csv", "champs": champs}]}).status_code < 300
    reussie("construction")


def lire(api, **params):
    return api.get("/api/entrepot/script", params=params)


def test_contenu(api):
    assert lire(api, base="mysql").status_code == 400
    preparer(api)
    r = lire(api, base="postgresql")
    assert r.status_code == 200 and "datahub_postgresql.sql" in r.headers["content-disposition"]
    assert 'CREATE TABLE "gold_rapport_ventes_par_mois"' in r.text and "silver_" not in r.text and "bronze_" not in r.text
    assert "`silver_fiche_ventes`" in lire(api, base="mysql", detail=True).text
    assert lire(api, base="oracle").status_code == 422


@pytest.mark.parametrize("base", ["postgresql", "mysql"])
def test_import_reel(api, base):
    adresse = os.environ.get(f"TEST_IMPORT_{base.upper()}")
    if not adresse:
        pytest.skip(f"TEST_IMPORT_{base.upper()} absent")
    preparer(api)
    script = lire(api, base=base, detail=True).text
    moteur = create_engine(adresse, **({"connect_args": {"client_flag": 65536}} if base == "mysql" else {}))
    for _ in range(2):  # importer une seconde fois remplace les tables
        brute = moteur.raw_connection()
        curseur = brute.cursor()
        curseur.execute(script)
        while base == "mysql" and curseur.nextset():
            pass
        brute.commit()
        brute.close()
    with moteur.connect() as c:
        lignes = c.execute(text("SELECT id, date, montant, point_de_vente FROM silver_fiche_ventes ORDER BY date")).all()
        assert [l.point_de_vente for l in lignes] == ["L'Étoile \\ d'or", "a;b", "'); DROP TABLE x; --", "🚕 Mokolo"]
        assert [None if l.montant is None else float(l.montant) for l in lignes] == [1234.56, -3, 0.1, None] and sorted(l.id for l in lignes) == [1, 2, 3, 4]
        assert str(lignes[0].date) == "2026-10-05" and c.scalar(text("SELECT COUNT(*) FROM gold_rapport_ventes_par_mois")) == 2
    moteur.dispose()
