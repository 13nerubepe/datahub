"""Tests de bout en bout. Les bases viennent des variables d'environnement, SQLite par défaut."""

import os
import random
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

os.environ.setdefault("CLE_PSEUDO", "cle-de-test")
os.environ["DATAHUB_TEST"] = "1"

from app import config, demo, extraction, sync  # noqa: E402
from app.modele import dim_client, fait_ventes, metier, technique  # noqa: E402


@pytest.fixture
def bases(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    for nom in ("DWH_URL", "SOURCE_BOUTIQUE_URL", "SOURCE_MAGASIN_URL"):
        monkeypatch.setenv(nom, os.environ.get(f"TEST_{nom}", f"sqlite:///{(tmp_path / nom).as_posix()}.db"))
    for module in (demo, extraction, sync):
        monkeypatch.setattr(module, "RACINE", tmp_path)
    monkeypatch.setattr(config, "_entrepot", None)
    b, m, dwh = demo.moteur_demo("SOURCE_BOUTIQUE_URL"), demo.moteur_demo("SOURCE_MAGASIN_URL"), config.entrepot()
    metier.drop_all(dwh)
    technique.drop_all(dwh)
    with dwh.begin() as c:
        for s in config.lire_sources():
            for t in s.get("tables", [None]):
                c.execute(text(f"DROP TABLE IF EXISTS raw_{s['nom']}" + (f"_{t['nom']}" if t else "")))
    demo.creer_sources(b, m)
    yield b, m, dwh
    for moteur in (b, m, dwh):
        moteur.dispose()


def valeur(moteur, requete):
    with moteur.connect() as c:
        return c.scalar(requete if not isinstance(requete, str) else text(requete))


def reussie(**options):
    bilan = sync.synchroniser(**options)
    assert bilan["statut"] == "reussie", bilan["message"]
    return bilan["detail"]


def attendu(b, m):
    ligne = valeur(b, "SELECT SUM(l.quantite * l.prix_unitaire) FROM lignes_commande l JOIN commandes c ON c.id = l.commande_id WHERE c.statut <> 'annulee'")
    return float(ligne) + float(valeur(m, "SELECT SUM(total_centimes) FROM tickets")) / 100


def test_chiffre_affaires_et_clients_communs(bases):
    b, m, dwh = bases
    reussie()
    assert float(valeur(dwh, select(func.sum(fait_ventes.c.montant)))) == pytest.approx(attendu(b, m), abs=0.01)
    assert valeur(dwh, select(func.count()).select_from(dim_client)) == 80 + 60 - 30 + 1
    assert valeur(dwh, select(func.count()).select_from(dim_client).where(dim_client.c.canaux == "boutique et magasin")) == 30


def test_nouveautes_seulement_et_mise_a_jour(bases):
    b, m, dwh = bases
    total = reussie()["boutique"]["commandes"]
    demo.ajouter_ventes(b, m, datetime.now(), 1, 8, 12, random.Random(1))
    with b.begin() as c:
        c.execute(text("UPDATE commandes SET statut = 'annulee', modifie_le = :d WHERE id = 1"), {"d": datetime.now()})
    detail = reussie()
    assert 0 < detail["boutique"]["commandes"] < 50 < total
    assert detail["magasin"]["tickets"] < 50
    assert float(valeur(dwh, select(func.sum(fait_ventes.c.montant)))) == pytest.approx(attendu(b, m), abs=0.01)


def test_suppression_vue_par_la_copie_complete(bases):
    b, m, dwh = bases
    reussie()
    with m.begin() as c:
        c.execute(text("DELETE FROM tickets WHERE id = 1"))
    reussie(complet=True)
    assert valeur(dwh, "SELECT COUNT(*) FROM raw_magasin_tickets WHERE id = 1") == 0


def test_aucune_donnee_personnelle(bases):
    dwh = bases[2]
    reussie()
    with dwh.connect() as c:
        lignes = c.execute(text("SELECT * FROM raw_boutique_clients")).mappings().all()
    assert {"nom", "telephone"}.isdisjoint(lignes[0].keys())
    assert all("@" not in l["email"] and len(l["email"]) == 64 for l in lignes)


def test_source_en_lecture_seule(bases):
    moteur = config.creer_moteur(os.environ["SOURCE_BOUTIQUE_URL"], lecture_seule=True)
    with pytest.raises(Exception), moteur.begin() as c:
        c.execute(text("DELETE FROM lignes_commande"))
    moteur.dispose()
    assert valeur(bases[0], "SELECT COUNT(*) FROM lignes_commande") > 0


def test_echec_sans_effet_sur_l_entrepot(bases):
    b, m, dwh = bases
    reussie()
    avant = valeur(dwh, select(func.sum(fait_ventes.c.montant)))
    with m.begin() as c:
        c.execute(text("INSERT INTO tickets (id, date_vente, code_article, qte, total_centimes) VALUES (999999, '01/01/2026', 'inconnu', 1, 100)"))
    bilan = sync.synchroniser()
    assert bilan["statut"] == "echouee" and "tickets de caisse" in bilan["message"]
    assert valeur(dwh, select(func.sum(fait_ventes.c.montant))) == avant
    assert valeur(dwh, "SELECT COUNT(*) FROM raw_magasin_tickets WHERE id = 999999") == 0


def test_nouvelle_colonne(bases):
    b, _, dwh = bases
    total = reussie()["boutique"]["produits"]
    with b.begin() as c:
        c.execute(text("ALTER TABLE produits ADD COLUMN poids INTEGER"))
    assert reussie()["boutique"]["produits"] == total
    assert valeur(dwh, "SELECT COUNT(poids) FROM raw_boutique_produits") == 0


def test_api(bases):
    from app.api import app

    client = TestClient(app, base_url="http://localhost")
    assert client.get("/api/entrepot").json() is None
    assert client.post("/api/syncs").status_code == 422
    assert TestClient(app, base_url="http://pirate.example").get("/api/syncs").status_code == 400
    verrou = sync.prendre_verrou()
    assert client.post("/api/syncs", headers={"X-DataHub": "1"}).status_code == 409
    verrou.release()
    reussie()
    resume = client.get("/api/entrepot").json()
    assert resume["clients_communs"] == 30
    assert sum(m["boutique"] + m["magasin"] for m in resume["mois"]) == pytest.approx(resume["chiffre_affaires"], abs=0.01)
    assert client.get("/api/syncs").json()[0]["statut"] == "reussie"
    assert "url" not in client.get("/api/sources").text


def test_message_sans_mot_de_passe():
    assert "secret" not in config.message_sur(ValueError("échec postgresql://moi:secret@hote/base"))
