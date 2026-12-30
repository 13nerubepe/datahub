"""Sources ajoutées par l'utilisateur : dossier, S3 (simulé par moto) et serveurs réels si TEST_SERVEUR_* est défini."""

import io
import os
from datetime import date

import boto3
import openpyxl
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from moto.server import ThreadedMotoServer
from sqlalchemy import make_url, text
from test_datahub import MOT_DE_PASSE, api, bases, choisir, reussie, valeur  # noqa: F401

from app import config, connexions, demo


def contenus() -> dict[str, bytes]:
    classeur, excel, parquet = openpyxl.Workbook(), io.BytesIO(), io.BytesIO()
    classeur.active.title = "Janvier"
    for ligne in (["Produit", "Prix (€) %", None], ["Lampe", 39.9, None], ["Mug", 12, None]):
        classeur.active.append(ligne)
    classeur.create_sheet("Vide")
    classeur.save(excel)
    pq.write_table(pa.table({"jour": [date(2025, 1, 2), None], "total": [1.5, float("nan")], "ok": [True, False]}), parquet)
    return {
        "ventes.csv": "ville;email;ville\nParis;a@b.fr;x\nLyon;;y\n".encode("cp1252"),
        "2025/prix.xlsx": excel.getvalue(),
        "2025/jours.parquet": parquet.getvalue(),
        "abime.xlsx": b"rien",
        "notes.pdf": b"%PDF",
    }


ATTENDUES = {"ventes.csv", "2025 > prix.xlsx : Janvier", "2025 > jours.parquet"}


def verifier_fichiers(api, dwh, saisie):
    essai = api.post("/api/connexions/essai", json=saisie)
    assert set(essai.json()["tables"]) == ATTENDUES, essai.text
    nom = api.post("/api/connexions", json=saisie).json()["nom"]
    source = next(s for s in api.get("/api/sources").json() if s["nom"] == nom)
    assert source["modifiable"] and "abime.xlsx" in source["remarques"][0]
    colonnes = {t["nom"]: [(c["nom"], c["type"]) for c in t["colonnes"]] for t in source["tables"]}
    assert colonnes["ventes.csv"] == [("ville", "texte"), ("email", "texte"), ("ville (2)", "texte")]
    assert colonnes["2025 > jours.parquet"] == [("jour", "date"), ("total", "nombre"), ("ok", "oui/non")]
    choix = [
        {"nom": "ventes.csv", "colonnes": ["ville", "email"], "masquer": ["email"]},
        {"nom": "2025 > prix.xlsx : Janvier", "colonnes": ["Produit", "Prix (€) %"]},
        {"nom": "2025 > jours.parquet", "colonnes": ["jour", "total", "ok"]},
    ]
    assert choisir(api, nom, *choix).status_code == 204
    assert reussie()["lignes"][nom] == {"ventes.csv": 2, "2025 > prix.xlsx : Janvier": 2, "2025 > jours.parquet": 2}
    table = f"{nom}/2025 > prix.xlsx : Janvier"
    recette = {
        "nom": "prix", "colonnes": [{"nom": "produit", "type": "texte"}, {"nom": "prix", "type": "nombre"}],
        "origines": [{"table": table, "valeurs": [{"colonne": f"{table}/Produit"}, {"colonne": f"{table}/Prix (€) %"}]}],
    }
    assert api.put("/api/recettes/prix", json=recette).status_code == 204
    assert reussie("construction")["tables"]["prix"] == {"niveau": "silver", "lignes": 2, "avertissements": []}
    assert float(valeur(dwh, "SELECT SUM(prix) FROM silver_prix")) == pytest.approx(51.9)
    # Retrait : refusé tant qu'une table s'en sert, puis tout est effacé.
    assert "prix" in api.delete(f"/api/connexions/{nom}").json()["detail"]
    api.delete("/api/recettes/prix")
    assert api.delete(f"/api/connexions/{nom}").status_code == 204
    assert valeur(dwh, "SELECT COUNT(*) FROM copie_brute") == 0


def test_dossier(bases, api, tmp_path):
    dossier = tmp_path / "exports"
    for nom, contenu in contenus().items():
        (dossier / nom).parent.mkdir(parents=True, exist_ok=True)
        (dossier / nom).write_bytes(contenu)
    verifier_fichiers(api, bases[2], {"libelle": "Été 2025", "connecteur": "dossier", "champs": {"chemin": str(dossier)}})
    refus = api.post("/api/connexions", json={"libelle": "x", "connecteur": "dossier", "champs": {"chemin": str(dossier / "absent")}})
    assert "introuvable" in refus.json()["detail"]


@pytest.fixture
def s3():
    serveur = ThreadedMotoServer(port=0)
    serveur.start()
    hote, port = serveur.get_host_and_port()
    adresse = f"http://127.0.0.1:{port}"
    client = boto3.client("s3", endpoint_url=adresse, region_name="us-east-1", aws_access_key_id="cle", aws_secret_access_key="tres-secret")
    client.create_bucket(Bucket="donnees")
    for nom, contenu in contenus().items():
        client.put_object(Bucket="donnees", Key=f"exports/{nom}", Body=contenu)
    client.put_object(Bucket="donnees", Key="autre/hors.csv", Body=b"a;b\n1;2\n")
    yield {"bucket": "donnees", "region": "us-east-1", "dossier": "exports", "cle_acces": "cle", "cle_secrete": "tres-secret", "serveur": adresse}
    serveur.stop()


def test_s3(bases, api, s3):
    verifier_fichiers(api, bases[2], {"libelle": "Bucket", "connecteur": "s3", "champs": s3})
    absent = api.post("/api/connexions/essai", json={"libelle": "x", "connecteur": "s3", "champs": {**s3, "bucket": "absent"}})
    assert "bucket n'existe pas" in absent.json()["detail"]


def test_mot_de_passe_protege(bases, api, s3):
    saisie = {"libelle": "Bucket", "connecteur": "s3", "champs": s3}
    nom = api.post("/api/connexions", json=saisie).json()["nom"]
    fiche = api.get(f"/api/connexions/{nom}")
    assert "tres-secret" not in fiche.text and fiche.json()["secrets_enregistres"] == ["cle_secrete"]
    assert "tres-secret" not in api.get("/api/sources").text
    assert "tres-secret" not in valeur(bases[2], "SELECT definition || secrets FROM connexion")

    sans_secret = {k: v for k, v in s3.items() if k != "cle_secrete"}
    assert api.put(f"/api/connexions/{nom}", json={**saisie, "libelle": "Renommé", "champs": {**sans_secret, "dossier": ""}}).status_code == 200
    ailleurs = api.put(f"/api/connexions/{nom}", json={**saisie, "champs": {**sans_secret, "serveur": "http://pirate.example"}})
    assert ailleurs.status_code == 400 and "saisissez de nouveau" in ailleurs.json()["detail"]


def test_cle_perdue(bases, api, s3, monkeypatch):
    api.post("/api/connexions", json={"libelle": "Bucket", "connecteur": "s3", "champs": s3})
    monkeypatch.setenv("CLE_SECRETS", "YWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWFhYWE=")
    # Les sessions sont fermées aussi : il faut se reconnecter.
    assert api.get("/api/sources").status_code == 401
    api.post("/api/session", json={"email": "boutique@exemple.com", "mot_de_passe": MOT_DE_PASSE})
    source = next(s for s in api.get("/api/sources").json() if s["nom"] == "bucket")
    assert "saisir de nouveau" in source["erreur"]


def test_cle_creee_dans_env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RACINE", tmp_path)
    monkeypatch.setenv("CLE_SECRETS", "")
    (tmp_path / ".env").write_text("CLE_PSEUDO=abc\nCLE_SECRETS=\n", encoding="utf-8")
    assert config.coffre().decrypt(config.coffre().encrypt(b"x")) == b"x"
    contenu = (tmp_path / ".env").read_text(encoding="utf-8")
    assert contenu.startswith("CLE_PSEUDO=abc\n") and contenu.count("CLE_SECRETS=") == 1


def test_saisies_refusees(api):
    base = {"hote": "127.0.0.1", "port": 1, "base": "b", "utilisateur": "u", "mot_de_passe": "motdepasse!"}
    ferme = api.post("/api/connexions/essai", json={"libelle": "x", "connecteur": "postgresql", "champs": base}).json()["detail"]
    assert "refuse la connexion" in ferme and "motdepasse!" not in ferme
    for connecteur, champs in (("inconnu", {}), ("mysql", {**base, "hote": ""}), ("mysql", {**base, "port": 99999})):
        assert api.post("/api/connexions/essai", json={"libelle": "x", "connecteur": connecteur, "champs": champs}).status_code == 400


@pytest.mark.parametrize("connecteur", ["postgresql", "mysql"])
def test_vrai_serveur(bases, api, connecteur):
    adresse = os.environ.get(f"TEST_SERVEUR_{connecteur.upper()}")
    if not adresse:
        pytest.skip("serveur non fourni")
    url = make_url(adresse)
    moteur = config.creer_moteur(url)
    demo.boutique.drop_all(moteur)
    with moteur.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS stocks"))
        c.execute(text("CREATE TABLE stocks (id INTEGER PRIMARY KEY, nom VARCHAR(20), quantite INTEGER, prix NUMERIC(8,2))"))
        c.execute(text("INSERT INTO stocks VALUES (1, 'Été', 5, 2.50), (2, NULL, 7, 1.00)"))
    moteur.dispose()
    champs = {"hote": url.host, "port": url.port, "base": url.database, "utilisateur": url.username, "mot_de_passe": url.password}
    saisie = {"libelle": "Production", "connecteur": connecteur, "champs": champs}
    faux = api.post("/api/connexions/essai", json={**saisie, "champs": {**champs, "mot_de_passe": "faux-mdp"}}).json()["detail"]
    assert "refusé" in faux and "faux-mdp" not in faux
    absente = api.post("/api/connexions/essai", json={**saisie, "champs": {**champs, "base": "absente"}}).json()["detail"]
    assert "base n'existe pas" in absente or "droit" in absente or "refusé" in absente
    nom = api.post("/api/connexions", json=saisie).json()["nom"]
    assert choisir(api, nom, {"nom": "stocks", "colonnes": ["id", "nom", "quantite", "prix"], "curseur": "id"}).status_code == 204
    assert reussie()["lignes"][nom] == {"stocks": 2}
    assert valeur(bases[2], f"SELECT nom FROM bronze_{nom}_stocks WHERE id = 1") == "Été"
    source = connexions.en_source("x", "x", connecteur, champs)
    lecteur = connexions.lister_tables.__globals__["ouvrir_base"](source)
    with pytest.raises(Exception), lecteur.begin() as c:
        c.execute(text("DELETE FROM stocks"))
    lecteur.dispose()


def test_schema_postgresql(bases, api):
    adresse = os.environ.get("TEST_SERVEUR_POSTGRESQL")
    if not adresse:
        pytest.skip("serveur non fourni")
    url = make_url(adresse)
    moteur = config.creer_moteur(url)
    with moteur.begin() as c:
        for ordre in ("DROP SCHEMA IF EXISTS rh CASCADE", "CREATE SCHEMA rh", "CREATE TABLE rh.postes (id INTEGER PRIMARY KEY)", "INSERT INTO rh.postes VALUES (1)"):
            c.execute(text(ordre))
    moteur.dispose()
    champs = {"hote": url.host, "port": str(url.port), "base": url.database, "utilisateur": url.username, "mot_de_passe": url.password, "schema": "rh", "ssl": True}
    reponse = api.post("/api/connexions", json={"libelle": "RH", "connecteur": "postgresql", "champs": champs})
    assert reponse.status_code == 201, reponse.text
    choisir(api, "rh", {"nom": "postes", "colonnes": ["id"]})
    assert reussie()["lignes"]["rh"] == {"postes": 1}
