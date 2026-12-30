"""Protection de DataHub quand il est publié sur internet."""

import pytest
from fastapi.testclient import TestClient
from test_datahub import api, bases  # noqa: F401

from app import config, connexions, securite
from app.api import app
from app.config import ConfigError

MDP = "un-long-mot-de-passe"


@pytest.fixture
def en_ligne(bases, monkeypatch):
    monkeypatch.setenv("DATAHUB_EN_LIGNE", "1")
    monkeypatch.setenv("MOT_DE_PASSE_ADMIN", MDP)
    securite._echecs.clear()
    # https : le cookie de session n'est jamais envoyé en clair.
    return TestClient(app, base_url="https://localhost", headers={"X-DataHub": "1"})


def test_tout_est_ferme_sans_connexion(en_ligne):
    # Chaque route de l'API est essayée : une route ajoutée plus tard sans protection ferait échouer ce test.
    routes = [(m, r.path) for r in app.routes if getattr(r, "methods", None) and r.path.startswith("/api") for m in r.methods if m != "HEAD"]
    assert len(routes) > 20
    for methode, chemin in routes:
        if chemin not in securite.LIBRES:
            assert en_ligne.request(methode, chemin.replace("{nom}", "x")).status_code == 401, (methode, chemin)
    assert en_ligne.get("/api/sante").json() == {"statut": "ok"}
    assert en_ligne.get("/api/session").json() == {"en_ligne": True, "connecte": False}
    autre = TestClient(app, base_url="https://10.0.0.1")
    assert autre.get("/api/sante").status_code == 200 and autre.get("/api/session").status_code == 400


def test_connexion_puis_deconnexion(en_ligne):
    assert en_ligne.post("/api/session", json={"mot_de_passe": "faux"}).status_code == 401
    reponse = en_ligne.post("/api/session", json={"mot_de_passe": MDP})
    cookie = reponse.headers["set-cookie"].lower()
    assert all(mot in cookie for mot in ("httponly", "secure", "samesite=strict")) and MDP not in cookie
    recettes = en_ligne.get("/api/recettes")
    assert recettes.status_code == 200 and recettes.headers["cache-control"] == "no-store"
    assert "dossier" not in [c["type"] for c in en_ligne.get("/api/connecteurs").json()]
    en_ligne.delete("/api/session")
    assert en_ligne.get("/api/recettes").status_code == 401


def test_sessions_falsifiees_ou_expirees(en_ligne, monkeypatch):
    bonne = securite.creer_session()
    assert securite.session_valide(bonne)
    expiration, signature = bonne.split(".")
    for jeton in (None, "", "x", f"{int(expiration) + 1}.{signature}", f"{expiration}.", f"{expiration}.é"):
        assert not securite.session_valide(jeton)
    monkeypatch.setattr(securite.time, "time", lambda: int(expiration) + 1)
    assert not securite.session_valide(bonne)
    monkeypatch.undo()
    monkeypatch.setenv("CLE_SECRETS", "autre")
    monkeypatch.setenv("MOT_DE_PASSE_ADMIN", "un-nouveau-mot-de-passe")
    assert not securite.session_valide(bonne)


def test_trop_d_essais(en_ligne):
    codes = [en_ligne.post("/api/session", json={"mot_de_passe": f"faux{i}"}).status_code for i in range(12)]
    assert codes == [401] * 10 + [400] * 2
    assert "5 minutes" in en_ligne.post("/api/session", json={"mot_de_passe": MDP}).json()["detail"]


@pytest.mark.parametrize("adresse", ["localhost", "127.0.0.1", "10.0.0.5", "192.168.1.20", "http://169.254.169.254/latest", "http://[::1]/x"])
def test_reseau_interne_interdit(en_ligne, adresse):
    with pytest.raises(ConfigError, match="accessible depuis internet"):
        securite.exiger_adresse_publique(adresse)


def test_sources_internes_refusees(en_ligne, tmp_path):
    en_ligne.post("/api/session", json={"mot_de_passe": MDP})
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
    bons = {"DATAHUB_EN_LIGNE": "1", "MOT_DE_PASSE_ADMIN": MDP, "CLE_PSEUDO": "a", "CLE_SECRETS": "b", "DWH_URL": "postgresql://u:p@h/b", "RENDER_EXTERNAL_HOSTNAME": "x.onrender.com"}
    for nom, valeur in bons.items():
        monkeypatch.setenv(nom, valeur)
    monkeypatch.delenv("DATAHUB_HOTES", raising=False)
    securite.verifier_configuration()
    assert securite.hotes_autorises() == ["x.onrender.com"]
    for nom, mauvais in (("MOT_DE_PASSE_ADMIN", "court"), ("DWH_URL", "sqlite:///a.db"), ("CLE_SECRETS", ""), ("RENDER_EXTERNAL_HOSTNAME", "")):
        with monkeypatch.context() as m:
            m.setenv(nom, mauvais)
            with pytest.raises(ConfigError):
                securite.verifier_configuration()


def test_cle_de_l_hebergeur(monkeypatch):
    monkeypatch.setenv("CLE_SECRETS", "nImporte+quel/texte=")
    assert config.coffre().decrypt(config.coffre().encrypt(b"x")) == b"x"


def test_en_local_rien_ne_change(api):
    assert api.get("/api/session").json() == {"en_ligne": False, "connecte": True}
    assert api.get("/api/recettes").status_code == 200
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
