"""Protection de DataHub quand il est publié sur internet."""

import pytest
from fastapi.testclient import TestClient
from test_datahub import MOT_DE_PASSE, api, bases, inscrire  # noqa: F401

from app import config, connexions, securite
from app.api import VERSION, app
from app.config import ConfigError

@pytest.fixture
def visiteur(bases, monkeypatch):
    monkeypatch.setenv("DATAHUB_EN_LIGNE", "1")
    # https : le cookie de session n'est jamais envoyé en clair.
    return TestClient(app, base_url="https://localhost", headers={"X-DataHub": "1"})


@pytest.fixture
def en_ligne(visiteur):
    return inscrire(base_url="https://localhost")


def test_tout_est_ferme_sans_connexion(visiteur):
    # Chaque route de l'API est essayée : une route ajoutée plus tard sans protection ferait échouer ce test.
    routes = [(m, r.path) for r in app.routes if getattr(r, "methods", None) and r.path.startswith("/api") for m in r.methods if m != "HEAD"]
    assert len(routes) > 60
    libres = set()
    for methode, chemin in routes:
        if visiteur.request(methode, chemin.replace("{nom}", "x")).status_code != 401:
            libres.add(chemin)
    assert libres == {"/api/sante", "/api/session", "/api/secteurs", "/api/inscription", "/api/invitations/{secret}", "/api/liens/{secret}", "/api/flux/{secret}/{fichier_demande}", "/api/plateforme/session", "/api/plateforme/installation"}
    session = visiteur.get("/api/session").json()
    assert session == {"version": VERSION, "en_ligne": True, "inscriptions": True, "connecte": False}
    autre = TestClient(app, base_url="https://10.0.0.1")
    assert autre.get("/api/sante").status_code == 200 and autre.get("/api/session").status_code == 400


def test_connexion_puis_deconnexion(en_ligne, visiteur):
    identifiants = {"email": " Boutique@Exemple.com", "mot_de_passe": MOT_DE_PASSE}
    assert visiteur.post("/api/session", json=identifiants | {"mot_de_passe": "faux"}).status_code == 401
    assert visiteur.post("/api/session", json=identifiants | {"email": "inconnu@exemple.com"}).json() == {"detail": "Adresse email ou mot de passe incorrect."}
    reponse = visiteur.post("/api/session", json=identifiants)
    cookie = reponse.headers["set-cookie"].lower()
    assert reponse.status_code == 200 and all(mot in cookie for mot in ("httponly", "secure", "samesite=strict"))
    assert "mot_de_passe" not in reponse.text and "scrypt" not in reponse.text
    recettes = visiteur.get("/api/recettes")
    assert recettes.status_code == 200 and recettes.headers["cache-control"] == "no-store"
    assert "dossier" not in [c["type"] for c in visiteur.get("/api/connecteurs").json()]
    visiteur.delete("/api/session")
    assert visiteur.get("/api/recettes").status_code == 401


def test_sessions_falsifiees_ou_expirees(bases, monkeypatch):
    bonne = securite.creer_session("abc", 1)
    assert securite.lire_session(bonne) == ("abc", 1)
    identifiant, version, expiration, signature = bonne.split(".")
    for jeton in (None, "", "x", "a.b.c.d", f"autre.1.{expiration}.{signature}", f"abc.2.{expiration}.{signature}", f"abc.1.{int(expiration) + 1}.{signature}", f"abc.1.{expiration}.é"):
        assert securite.lire_session(jeton) is None
    monkeypatch.setattr(securite.time, "time", lambda: int(expiration) + 1)
    assert securite.lire_session(bonne) is None
    monkeypatch.undo()
    monkeypatch.setenv("CLE_SECRETS", "autre")
    assert securite.lire_session(bonne) is None


def test_trop_d_essais(en_ligne, visiteur):
    faux = {"email": "boutique@exemple.com", "mot_de_passe": "faux"}
    assert [visiteur.post("/api/session", json=faux).status_code for _ in range(12)] == [401] * 10 + [400] * 2
    assert "5 minutes" in visiteur.post("/api/session", json=faux | {"mot_de_passe": MOT_DE_PASSE}).json()["detail"]
    # Les essais sur un compte ne bloquent pas les autres.
    assert visiteur.post("/api/session", json=faux | {"email": "autre@exemple.com"}).status_code == 401


def test_inscriptions_fermees(visiteur, monkeypatch):
    monkeypatch.setenv("DATAHUB_INSCRIPTIONS", "0")
    with pytest.raises(AssertionError, match="fermées"):
        inscrire(base_url="https://localhost")


@pytest.mark.parametrize("adresse", ["localhost", "127.0.0.1", "10.0.0.5", "192.168.1.20", "http://169.254.169.254/latest", "http://[::1]/x"])
def test_reseau_interne_interdit(en_ligne, adresse):
    with pytest.raises(ConfigError, match="accessible depuis internet"):
        securite.exiger_adresse_publique(adresse)


def test_sources_internes_refusees(en_ligne, tmp_path):
    base = {"hote": "127.0.0.1", "port": 5432, "base": "b", "utilisateur": "u", "mot_de_passe": "x"}
    essais = [
        ("postgresql", base), ("web", {"adresses": "http://127.0.0.1:9/a.csv", "authentification": "aucune"}), ("dossier", {"chemin": str(tmp_path)}),
        ("s3", {"bucket": "b", "region": "r", "cle_acces": "a", "cle_secrete": "s", "serveur": "https://127.0.0.1"}),
    ]
    for connecteur, champs in essais:
        detail = en_ligne.post("/api/connexions/essai", json={"libelle": "x", "connecteur": connecteur, "champs": champs}).json()["detail"]
        assert "internet" in detail or "En ligne" in detail, detail


def test_demarrage_refuse_si_mal_regle(monkeypatch):
    securite.verifier_configuration()  # rien à vérifier sur un ordinateur personnel
    bons = {"DATAHUB_EN_LIGNE": "1", "CLE_PSEUDO": "a", "CLE_SECRETS": "b", "DWH_URL": "postgresql://u:p@h/b", "RENDER_EXTERNAL_HOSTNAME": "x.onrender.com"}
    for nom, valeur in bons.items():
        monkeypatch.setenv(nom, valeur)
    monkeypatch.delenv("DATAHUB_HOTES", raising=False)
    securite.verifier_configuration()
    assert securite.hotes_autorises() == ["x.onrender.com"]
    for nom, mauvais in (("DWH_URL", "sqlite:///a.db"), ("CLE_SECRETS", ""), ("RENDER_EXTERNAL_HOSTNAME", "")):
        with monkeypatch.context() as m:
            m.setenv(nom, mauvais)
            with pytest.raises(ConfigError):
                securite.verifier_configuration()


def test_cle_de_l_hebergeur(monkeypatch):
    monkeypatch.setenv("CLE_SECRETS", "nImporte+quel/texte=")
    assert config.coffre().decrypt(config.coffre().encrypt(b"x")) == b"x"


def test_sur_un_ordinateur(api):
    assert api.get("/api/session").json()["connecte"] and api.get("/api/recettes").status_code == 200
    assert "dossier" in [c["type"] for c in api.get("/api/connecteurs").json()]


def test_interface_sans_sortir_du_dossier(api, monkeypatch, tmp_path):
    from app import api as module

    (tmp_path / "web").mkdir()
    (tmp_path / "web" / "index.html").write_text("<app-root>")
    (tmp_path / "secret.txt").write_text("secret")
    monkeypatch.setattr(module, "INTERFACE", tmp_path / "web")
    assert "app-root" in api.get("/sources/ajouter").text
    assert "app-root" in api.get("/%2e%2e/secret.txt").text and "app-root" in api.get("/..%2fsecret.txt").text
    assert api.get("/api/inconnue").status_code == 404
