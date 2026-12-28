"""Portails web et API, avec un petit serveur local."""

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest
from test_connexions import contenus
from test_datahub import api, bases, choisir, reussie, valeur  # noqa: F401

from app import web
from app.config import ConfigError

CLE = "cle-tres-secrete"
LIGNES = [{"id": i, "adresse": {"ville": "Lyon"}, "tags": ["a"], "actif": True} for i in range(5)] + [{"id": 5, "note": "é"}]


class Portail(BaseHTTPRequestHandler):
    recus: list = []
    ailleurs = ""

    def do_GET(self):
        url = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        Portail.recus.append((self.server.server_port, url.path, dict(self.headers), q))
        corps, code, entetes = b"", 200, {}
        ici = f"http://127.0.0.1:{self.server.server_port}"
        if url.path == "/ventes.csv":
            corps = b"ville;total\nParis;1\nLyon;2\n"
        elif url.path == "/telecharger":
            corps = contenus()["2025/prix.xlsx"]
        elif url.path == "/page":
            corps = b"<!doctype html><html>Connexion</html>"
        elif url.path == "/api":
            n = int(q.get("page", 1))
            suite = f"{ici}/api?page={n + 1}" if n < 3 else None
            corps = json.dumps({"count": 6, "next": suite, "results": LIGNES[(n - 1) * 2 : n * 2]}).encode()
        elif url.path == "/partiel":
            corps = json.dumps({"total_count": 500, "results": LIGNES}).encode()
        elif url.path == "/entete-lien":
            corps = json.dumps(LIGNES[:3] if "p" not in q else LIGNES[3:]).encode()
            entetes = {} if "p" in q else {"Link": '</entete-lien?p=2>; rel="next"'}
        elif url.path == "/prive":
            basique = "Basic " + base64.b64encode(f"moi:{CLE}".encode()).decode()
            admis = CLE in (q.get("api_key"), self.headers.get("X-API-Key")) or self.headers.get("Authorization") in (f"Bearer {CLE}", basique)
            code, corps = (200, b"a,b\n1,2\n") if admis else (401, b"non")
        elif url.path == "/renvoi":
            code, entetes = 302, {"Location": f"{Portail.ailleurs}/ventes.csv"}
        elif url.path == "/fuite":
            corps = json.dumps({"next": f"{Portail.ailleurs}/api", "results": LIGNES}).encode()
        else:
            code = 404
        self.send_response(code)
        for k, v in {**entetes, "Content-Length": str(len(corps))}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *_):
        pass


@pytest.fixture
def portail():
    serveurs = [ThreadingHTTPServer(("127.0.0.1", 0), Portail) for _ in range(2)]
    for s in serveurs:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    Portail.recus.clear()
    Portail.ailleurs = f"http://127.0.0.1:{serveurs[1].server_port}"
    yield f"http://127.0.0.1:{serveurs[0].server_port}"
    for s in serveurs:
        s.shutdown()


def saisie(adresses, **champs):
    return {"libelle": "Portail", "connecteur": "web", "champs": {"adresses": adresses, "authentification": "aucune", **champs}}


def essai(api, *args, **champs):
    return api.post("/api/connexions/essai", json=saisie(*args, **champs)).json()


def test_plusieurs_adresses(bases, api, portail):
    adresses = f"{portail}/ventes.csv\n\nprix = {portail}/telecharger\npersonnes = {portail}/api\nliens = {portail}/entete-lien\n{portail}/absent.csv"
    reponse = essai(api, adresses)
    assert reponse["tables"] == ["ventes.csv", "prix : Janvier", "personnes", "liens"] and "n'existe pas" in reponse["remarques"][0]
    nom = api.post("/api/connexions", json=saisie(adresses)).json()["nom"]
    tables = {t["nom"]: [(c["nom"], c["type"]) for c in t["colonnes"]] for t in next(s for s in api.get("/api/sources").json() if s["nom"] == nom)["tables"]}
    assert tables["personnes"] == [("id", "nombre"), ("adresse.ville", "texte"), ("tags", "texte"), ("actif", "oui/non")]
    choix = [
        {"nom": "ventes.csv", "colonnes": ["ville", "total"]}, {"nom": "prix : Janvier", "colonnes": ["Produit"]},
        {"nom": "personnes", "colonnes": ["id", "adresse.ville", "actif"]}, {"nom": "liens", "colonnes": ["id"]},
    ]
    assert choisir(api, nom, *choix).status_code == 204
    # Toutes les pages sont lues, que la suite soit dans le JSON ou dans l'en-tête Link.
    assert reussie()["lignes"][nom] == {"ventes.csv": 2, "prix : Janvier": 2, "personnes": 6, "liens": 6}


def test_copie_partielle_refusee(api, portail):
    nom = api.post("/api/connexions", json=saisie(f"{portail}/partiel")).json()["nom"]
    choisir(api, nom, {"nom": "partiel", "colonnes": ["id"]})
    from app import sync

    bilan = sync.synchroniser()
    assert bilan["statut"] == "echouee" and "annonce 500 lignes" in bilan["message"]


@pytest.mark.parametrize("champs", [
    {"authentification": "jeton"}, {"authentification": "entete", "nom_cle": "X-API-Key"},
    {"authentification": "parametre", "nom_cle": "api_key"}, {"authentification": "identifiants", "utilisateur": "moi"},
])
def test_acces_protege(api, portail, champs):
    assert essai(api, f"{portail}/prive", **champs, cle=CLE)["tables"] == ["prive"]
    refus = essai(api, f"{portail}/prive", **champs, cle="faux-code")["detail"]
    assert "accès refusé" in refus and "faux-code" not in refus


def test_cle_jamais_envoyee_ailleurs(bases, api, portail):
    autre = int(Portail.ailleurs.rsplit(":", 1)[1])
    protege = {"authentification": "entete", "nom_cle": "X-API-Key", "cle": CLE}
    assert essai(api, f"{portail}/renvoi", **protege)["tables"] == ["renvoi"]
    recus = [r for r in Portail.recus if r[0] == autre]
    assert recus and all(CLE not in str(r) for r in recus)

    nom = api.post("/api/connexions", json=saisie(f"{portail}/prive", **protege)).json()["nom"]
    assert CLE not in api.get(f"/api/connexions/{nom}").text
    sans_cle = {k: v for k, v in protege.items() if k != "cle"}
    meme = api.put(f"/api/connexions/{nom}", json=saisie(f"{portail}/prive\n{portail}/ventes.csv", **sans_cle))
    assert meme.status_code == 200, meme.text
    ailleurs = api.put(f"/api/connexions/{nom}", json=saisie(f"{Portail.ailleurs}/prive", **sans_cle))
    assert "saisissez de nouveau" in ailleurs.json()["detail"]
    assert "https://" in essai(api, "http://exemple.fr/a.csv", **protege)["detail"]

    with pytest.raises(ConfigError, match="autre serveur"):
        list(web.Portail({"adresses": portail}).objets(f"{portail}/fuite", "fuite", None, 10**6))


def test_messages(api, portail):
    assert "page web" in essai(api, f"{portail}/page")["detail"]
    assert "invalide" in essai(api, "ftp://x/y")["detail"]
    assert "au moins une adresse" in essai(api, "  \n ")["detail"] or "Remplissez" in essai(api, "  \n ")["detail"]
    assert "joindre" in essai(api, "http://127.0.0.1:1/x.csv")["detail"]
    assert "emplacement" in essai(api, f"{portail}/api", emplacement="a.b")["detail"]


def test_google_sheets():
    lien = "https://docs.google.com/spreadsheets/d/abc_1-2/edit?usp=sharing#gid=42"
    assert web.lire_adresses(f"stock = {lien}") == [("stock", "https://docs.google.com/spreadsheets/d/abc_1-2/export?format=csv&gid=42")]


def test_emplacement_des_lignes():
    assert web.trouver_lignes({"data": {"items": [{"a": 1}]}}, None, "x") == [{"a": 1}]
    assert web.trouver_lignes({"a": [{"x": 1}], "b": [{"y": 1}]}, "b", "x") == [{"y": 1}]
    with pytest.raises(ConfigError, match="plusieurs listes"):
        web.trouver_lignes({"a": [{"x": 1}], "b": [{"y": 1}]}, None, "x")
