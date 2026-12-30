"""Tests de bout en bout. Les bases viennent des variables d'environnement, SQLite par défaut."""

import os
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, text

os.environ.setdefault("CLE_PSEUDO", "cle-de-test")
os.environ.setdefault("CLE_SECRETS", "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE=")
os.environ["DATAHUB_TEST"] = "1"

from app import EDA, comptes, config, connexions, demo, extraction, fichiers, sync  # noqa: E402
from app.api import app  # noqa: E402


@pytest.fixture
def bases(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    for nom in ("DWH_URL", "SOURCE_BOUTIQUE_URL", "SOURCE_MAGASIN_URL"):
        monkeypatch.setenv(nom, os.environ.get(f"TEST_{nom}", f"sqlite:///{(tmp_path / nom).as_posix()}.db"))
    for module in (demo, fichiers, sync):
        monkeypatch.setattr(module, "RACINE", tmp_path)
    config.fermer_tout()
    connexions._memoire.clear()
    comptes._essais.clear()
    b, m = demo.moteur_demo("SOURCE_BOUTIQUE_URL"), demo.moteur_demo("SOURCE_MAGASIN_URL")
    if os.environ["DWH_URL"].startswith("postgres"):
        nettoyage = config.creer_moteur(os.environ["DWH_URL"])
        with nettoyage.begin() as c:
            for schema in c.scalars(text("SELECT nspname FROM pg_namespace WHERE nspname = 'comptes' OR nspname LIKE 'structure\\_%' OR nspname = 'public'")).all():
                c.exec_driver_sql(f'DROP SCHEMA "{schema}" CASCADE')
            c.exec_driver_sql('CREATE SCHEMA "public"')
        nettoyage.dispose()
    demo.creer_sources(b, m)
    # Les tests qui appellent directement le moteur travaillent dans l'entrepôt de la première structure.
    with config.dans_espace(config.PRINCIPAL):
        yield b, m, config.entrepot()
    for moteur in (b, m):
        moteur.dispose()
    config.fermer_tout()


MOT_DE_PASSE = "sept-lapins-bleus"


def inscrire(nom="Boutique Test", secteur="boutique", base_url="http://localhost", **structure):
    """Nouvelle structure, et son responsable connecté."""
    client = TestClient(app, base_url=base_url, headers={"X-DataHub": "1"})
    email = f"{nom.split()[0].lower()}@exemple.com"
    reponse = client.post("/api/inscription", json={"nom": "Awa Ndi", "email": email, "mot_de_passe": MOT_DE_PASSE, "structure": {"nom": nom, "secteur": secteur, **structure}})
    assert reponse.status_code == 201, reponse.text
    return client


@pytest.fixture
def api(bases):
    return inscrire()


@pytest.fixture
def exemple(api):
    assert api.post("/api/exemple").status_code == 204
    return api


def valeur(moteur, requete):
    with moteur.connect() as c:
        return c.scalar(text(requete))


def reussie(mode="nouveautes"):
    bilan = sync.synchroniser(mode)
    assert bilan["statut"] == "reussie", bilan["message"]
    return bilan["detail"]


def attendu(b, m):
    ligne = valeur(b, "SELECT SUM(l.quantite * l.prix_unitaire) FROM lignes_commande l JOIN commandes c ON c.id = l.commande_id WHERE c.statut <> 'annulee'")
    return float(ligne) + float(valeur(m, "SELECT SUM(total_centimes) FROM tickets")) / 100


def choisir(api, source, *tables):
    return api.put(f"/api/sources/{source}/selection", json=list(tables))


def table_simple(**options):
    """Table « villes » construite sur les clients de la boutique."""
    return {
        "nom": "villes", "colonnes": [{"nom": "ville", "type": "texte"}], "cle": ["ville"],
        "origines": [{"table": "boutique/clients", "valeurs": [{"colonne": "boutique/clients/ville", "traitement": "majuscules"}]}], **options,
    }


def test_exemple_ventes(bases, exemple):
    b, m, dwh = bases
    detail = reussie()
    assert float(valeur(dwh, "SELECT SUM(montant) FROM silver_ventes")) == pytest.approx(attendu(b, m), abs=0.01)
    assert detail["tables"]["clients"]["lignes"] == 80 + 60 - 30
    assert detail["tables"]["produits"]["lignes"] == 9
    assert valeur(dwh, "SELECT COUNT(*) FROM silver_produits WHERE categorie IS NULL OR nom = 'ATLAS ILLUSTRÉ'") == 0
    assert all(t["avertissements"] == [] for t in detail["tables"].values())
    assert exemple.post("/api/exemple").status_code == 400


def test_nouveautes_et_mise_a_jour(bases, exemple):
    b, m, dwh = bases
    total = reussie()["lignes"]["boutique"]["commandes"]
    demo.ajouter_ventes(b, m, datetime.now(), 1, 8, 12, random.Random(1))
    with b.begin() as c:
        c.execute(text("UPDATE commandes SET statut = 'annulee', modifie_le = :d WHERE id = 1"), {"d": datetime.now()})
    lues = reussie()["lignes"]
    assert 0 < lues["boutique"]["commandes"] < 50 < total
    assert float(valeur(dwh, "SELECT SUM(montant) FROM silver_ventes")) == pytest.approx(attendu(b, m), abs=0.01)


def test_suppression_vue_par_la_copie_complete(bases, exemple):
    _, m, dwh = bases
    reussie()
    with m.begin() as c:
        c.execute(text("DELETE FROM tickets WHERE id = 1"))
    reussie("complet")
    assert valeur(dwh, "SELECT COUNT(*) FROM bronze_magasin_tickets WHERE id = 1") == 0


def test_choix_libre_de_l_utilisateur(bases, api):
    dwh = bases[2]
    structure = {s["nom"]: s for s in api.get("/api/sources").json()}
    clients = next(t for t in structure["boutique"]["tables"] if t["nom"] == "clients")
    conseils = {c["nom"]: c["conseil"] for c in clients["colonnes"]}
    assert conseils["email"] == "masquer" and conseils["nom"] == "ignorer" and conseils["ville"] == "copier"
    assert "telephone" not in conseils  # interdite dans sources.yml

    assert choisir(api, "boutique", {"nom": "clients", "colonnes": ["ville"]}).status_code == 204
    reussie()
    with dwh.connect() as c:
        assert list(c.execute(text("SELECT * FROM bronze_boutique_clients")).keys()) == ["ville"]
    assert len(api.post("/api/recettes/apercu", json=table_simple()).json()["lignes"]) == 5
    assert api.put("/api/recettes/villes?creation=true", json=table_simple()).status_code == 204
    assert "existe déjà" in api.put("/api/recettes/villes?creation=true", json=table_simple()).json()["detail"]
    assert reussie("construction")["tables"]["villes"]["lignes"] == 5
    assert valeur(dwh, "SELECT COUNT(*) FROM silver_villes WHERE ville = 'PARIS'") == 1

    # Une table utilisée ne peut pas être retirée, puis tout disparaît quand on supprime.
    assert "villes" in choisir(api, "boutique").json()["detail"]
    assert api.delete("/api/recettes/villes").status_code == 204
    assert choisir(api, "boutique").status_code == 204
    reussie()
    with dwh.connect() as c:
        assert not {"silver_villes", "bronze_boutique_clients"} & set(extraction.inspect(c).get_table_names())


def test_selection_refusee(api):
    refus = [
        {"nom": "absente", "colonnes": ["id"]},
        {"nom": "clients", "colonnes": []},
        {"nom": "clients", "colonnes": ["telephone"]},
        {"nom": "clients", "colonnes": ["ville", "modifie_le"], "curseur": "modifie_le"},
        {"nom": "clients", "colonnes": ["id", "ville"], "curseur": "ville"},
    ]
    assert [choisir(api, "boutique", t).status_code for t in refus] == [400] * len(refus)


def test_masquer_apres_coup_efface_les_valeurs_en_clair(bases, api):
    dwh = bases[2]
    table = {"nom": "clients", "colonnes": ["id", "email", "modifie_le"], "curseur": "modifie_le"}
    choisir(api, "boutique", table)
    reussie()
    assert "@" in valeur(dwh, "SELECT MIN(email) FROM bronze_boutique_clients")
    choisir(api, "boutique", {**table, "masquer": ["email"]})
    reussie()
    assert valeur(dwh, "SELECT COUNT(*) FROM bronze_boutique_clients WHERE email LIKE '%@%' OR LENGTH(email) <> 64") == 0


def test_recette_refusee(api):
    choisir(api, "boutique", {"nom": "clients", "colonnes": ["id", "ville"]})
    base = table_simple()
    refus = [
        table_simple(nom="Mes Villes"),
        table_simple(cle=["pays"]),
        table_simple(colonnes=[*base["colonnes"], *base["colonnes"]]),
        table_simple(origines=[{"table": "boutique/produits", "valeurs": [{}]}]),
        table_simple(origines=[{"table": "boutique/clients", "valeurs": [{"colonne": "boutique/clients/email"}]}]),
        table_simple(origines=[{"table": "boutique/clients", "valeurs": [{"colonne": "boutique/clients/id", "calcul": "*", "par_nombre": 2}]}]),
    ]
    codes = [api.put(f"/api/recettes/{r['nom']}", json=r) for r in refus]
    assert all(r.status_code in (400, 422) and isinstance(r.json()["detail"], str) for r in codes)


def test_avertissements(bases, api):
    """Valeurs illisibles et liaison qui multiplie les lignes : signalées, sans bloquer."""
    choisir(api, "boutique", {"nom": "commandes", "colonnes": ["id", "statut"]}, {"nom": "lignes_commande", "colonnes": ["commande_id"]})
    recette = {
        "nom": "essai", "colonnes": [{"nom": "statut", "type": "nombre"}],
        "origines": [{
            "table": "boutique/commandes",
            "jointures": [{"table": "boutique/lignes_commande", "gauche": "boutique/commandes/id", "droite": "commande_id"}],
            "valeurs": [{"colonne": "boutique/commandes/statut"}],
        }],
    }
    assert api.put("/api/recettes/essai", json=recette).status_code == 204
    messages = " ".join(reussie()["tables"]["essai"]["avertissements"])
    assert "multiplient" in messages and "impossibles à lire" in messages


def test_echec_sans_effet(bases, exemple):
    b, _, dwh = bases
    reussie()
    avant = valeur(dwh, "SELECT COUNT(*) FROM silver_ventes"), valeur(dwh, "SELECT COUNT(*) FROM bronze_boutique_commandes")
    demo.ajouter_ventes(b, bases[1], datetime.now(), 1, 8, 12, random.Random(1))
    os.remove(fichiers.RACINE / "data" / "objectifs.csv")
    bilan = sync.synchroniser("complet")
    assert bilan["statut"] == "echouee" and "introuvable" in bilan["message"]
    assert avant == (valeur(dwh, "SELECT COUNT(*) FROM silver_ventes"), valeur(dwh, "SELECT COUNT(*) FROM bronze_boutique_commandes"))


def test_source_en_lecture_seule(bases):
    moteur = config.creer_moteur(os.environ["SOURCE_BOUTIQUE_URL"], lecture_seule=True)
    with pytest.raises(Exception), moteur.begin() as c:
        c.execute(text("DELETE FROM lignes_commande"))
    moteur.dispose()
    assert valeur(bases[0], "SELECT COUNT(*) FROM lignes_commande") > 0


def test_exploration(bases, exemple):
    reussie()
    ventes = next(t for t in exemple.get("/api/entrepot").json() if t["nom"] == "ventes")
    assert len(exemple.get("/api/entrepot/ventes/lignes?debut=10&nombre=25").json()) == 25 < ventes["lignes"]
    g = exemple.get("/api/entrepot/ventes/graphique?axe=jour&mesure=montant&serie=canal").json()
    assert {s["nom"] for s in g["series"]} == {"Boutique en ligne", "Magasins"}
    assert sum(sum(s["valeurs"]) for s in g["series"]) == pytest.approx(g["total"], abs=0.01)
    g = exemple.get("/api/entrepot/ventes/graphique?axe=canal&serie=reference").json()
    assert len(g["series"]) == 5 and sum(sum(s["valeurs"]) for s in g["series"]) == ventes["lignes"]
    assert exemple.get("/api/entrepot/ventes/graphique?axe=pirate").status_code == 400


def test_premiere_ouverture_simultanee(bases):
    with ThreadPoolExecutor(8) as taches:
        assert len(set(map(id, taches.map(lambda _: config.ouvrir_espace("structure_0123456789ab"), range(8))))) == 1
    assert valeur(config.ouvrir_espace("structure_0123456789ab"), "SELECT COUNT(*) FROM recette") == 0


def test_protections_api(bases, exemple):
    sans_en_tete = TestClient(app, base_url="http://localhost", cookies=dict(exemple.cookies))
    assert sans_en_tete.get("/api/syncs").status_code == 200 and sans_en_tete.post("/api/syncs").status_code == 403
    assert TestClient(app, base_url="http://pirate.example").get("/api/syncs").status_code == 400
    verrou = sync.prendre_verrou()
    assert exemple.post("/api/syncs").status_code == 409
    assert exemple.delete("/api/recettes/ventes").status_code == 409
    verrou.release()


@pytest.mark.parametrize(("texte", "resultat"), [("1 234,50 €", Decimal("1234.50")), ("-3", Decimal(-3)), ("abc", None), ("", None), ("nan", None)])
def test_nombres(texte, resultat):
    assert EDA.en_nombre(texte) == resultat


@pytest.mark.parametrize(("texte", "resultat"), [("31/12/2025", date(2025, 12, 31)), ("2025-01-02 10:00", date(2025, 1, 2)), ("31/02/2025", None), ("hier", None)])
def test_dates(texte, resultat):
    assert EDA.en_date(texte) == resultat


def test_filtres():
    assert EDA.garder(10, "superieur", "9") and not EDA.garder("10", "inferieur", "9")
    assert EDA.garder(date(2025, 5, 1), "superieur", "30/04/2025")
    assert EDA.garder(" Paris", "egal", "paris") and EDA.garder(None, "different", "x")
    assert EDA.garder("  ", "vide", "") and not EDA.garder(None, "egal", "")


def test_message_sans_mot_de_passe():
    assert "secret" not in config.message_sur(ValueError("échec postgresql://moi:secret@hote/base"))
