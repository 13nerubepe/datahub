"""Administration d'une structure, administration de la plateforme, et données des graphiques."""

import pytest
from fastapi.testclient import TestClient
from test_datahub import MOT_DE_PASSE, api, bases, exemple, inscrire, reussie  # noqa: F401
from test_structures import copier, deux, envoyer, espace, preparer_ventes  # noqa: F401

from app import config, exploration, gestion
from app.api import app

PATRON = {"nom": "Le Concepteur", "email": "patron@exemple.com", "mot_de_passe": "cinq-tortues-rouges"}


def client(base_url="http://localhost"):
    return TestClient(app, base_url=base_url, headers={"X-DataHub": "1"})


@pytest.fixture
def patron(deux):
    c = client()
    assert c.get("/api/plateforme/session").json() == {"en_ligne": False, "installee": False, "connecte": False, "nom": None, "email": None}
    assert c.post("/api/plateforme/installation", json=PATRON).status_code == 201
    return c


def structures(patron):
    return {s["nom"]: s for s in patron.get("/api/plateforme/structures").json()}


def suivre(patron, nom, **suivi):
    return patron.put(f"/api/plateforme/structures/{structures(patron)[nom]['id']}", json=suivi)


def reglages(patron, **valeurs):
    return patron.put("/api/plateforme/reglages", json=valeurs)


# --- Séparation des deux administrations -----------------------------------------------------------


def test_le_concepteur_ne_voit_aucune_donnee(patron, deux):
    alpha, _ = deux
    alpha.put("/api/modeles/ventes", json=preparer_ventes(alpha))
    copier(alpha)
    for chemin in ("/api/entrepot", "/api/rapports", "/api/sources", "/api/fichiers", "/api/membres", "/api/administration/activite"):
        assert patron.get(chemin).status_code == 401, chemin
    texte = patron.get("/api/plateforme/structures").text
    assert "Riz" not in texte and "scrypt" not in texte and '"octets"' in texte


def test_une_structure_n_administre_pas_la_plateforme(patron, deux):
    alpha, _ = deux
    routes = [(m, r.path) for r in app.routes if getattr(r, "path", "").startswith("/api/plateforme/") for m in r.methods if m != "HEAD"]
    fermees = [(m, c) for m, c in routes if not c.endswith(("/session", "/installation"))]
    assert len(fermees) >= 9
    for methode, chemin in fermees:
        assert alpha.request(methode, chemin.replace("{nom}", "x").replace("{membre}", "y")).status_code == 401, chemin
    # Même en recopiant son cookie de structure sur l'administration.
    jeton = alpha.cookies.get("datahub_session")
    assert TestClient(app, base_url="http://localhost", cookies={"datahub_plateforme": jeton}).get("/api/plateforme/apercu").status_code == 401


def test_un_seul_compte_concepteur(patron):
    assert "déjà un compte" in client().post("/api/plateforme/installation", json=PATRON | {"email": "autre@exemple.com"}).json()["detail"]
    autre = client()
    assert autre.post("/api/plateforme/session", json={"email": PATRON["email"], "mot_de_passe": "faux"}).status_code == 401
    assert autre.post("/api/plateforme/session", json={"email": PATRON["email"], "mot_de_passe": PATRON["mot_de_passe"]}).json()["connecte"]
    assert patron.put("/api/plateforme/mot-de-passe", json={"ancien": PATRON["mot_de_passe"], "nouveau": "six-tortues-jaunes"}).status_code == 200
    assert patron.get("/api/plateforme/apercu").status_code == 200 and autre.get("/api/plateforme/apercu").status_code == 401


def test_installation_en_ligne_avec_code(bases, monkeypatch):
    monkeypatch.setenv("DATAHUB_EN_LIGNE", "1")
    c = client("https://localhost")
    assert "CODE_CONCEPTEUR" in c.post("/api/plateforme/installation", json=PATRON).json()["detail"]
    monkeypatch.setenv("CODE_CONCEPTEUR", "un-code-tres-long-1234")
    assert "pas le bon" in c.post("/api/plateforme/installation", json=PATRON | {"code": "faux"}).json()["detail"]
    reponse = c.post("/api/plateforme/installation", json=PATRON | {"code": "un-code-tres-long-1234"})
    assert reponse.status_code == 201 and "path=/api/plateforme" in reponse.headers["set-cookie"].lower() and "secure" in reponse.headers["set-cookie"].lower()


# --- Ce que gère le concepteur ----------------------------------------------------------------------


def test_suspendre_puis_retablir(patron, deux):
    alpha, beta = deux
    assert suivre(patron, "Alpha SARL", statut="suspendue", motif="Facture de mars", note="rappeler lundi").status_code == 204
    session = alpha.get("/api/session").json()
    assert session["statut"] == "suspendue" and session["motif"] == "Facture de mars" and "rappeler" not in str(session)
    assert alpha.get("/api/rapports").status_code == 403 and beta.get("/api/rapports").status_code == 200
    assert suivre(patron, "Alpha SARL", statut="active").status_code == 204
    assert alpha.get("/api/rapports").status_code == 200
    actions = [a["action"] for a in alpha.get("/api/administration/activite").json()]
    assert actions[:2] == ["a activé l'espace de la structure", "a suspendu l'espace de la structure"]


def test_validation_des_nouvelles_structures(patron):
    assert reglages(patron, validation=True, annonce="Maintenance samedi", contact="699 00 00 00").status_code == 204
    gamma = inscrire("Gamma", "ecole")
    session = gamma.get("/api/session").json()
    assert (session["statut"], session["annonce"], session["contact"]) == ("en_attente", "Maintenance samedi", "699 00 00 00")
    assert gamma.get("/api/entrepot").status_code == 403
    apercu = patron.get("/api/plateforme/apercu").json()
    assert (apercu["structures"], apercu["actives"], apercu["en_attente"]) == (3, 2, 1) and apercu["par_mois"]["total"] == 3
    reglages(patron, inscriptions=False)
    assert client().get("/api/session").json()["inscriptions"] is False
    with pytest.raises(AssertionError, match="fermées"):
        inscrire("Delta")


def test_offres_et_limites(patron, deux):
    alpha, _ = deux
    offre = {"nom": "Petite", "prix": "5 000 FCFA", "membres": 2, "stockage": 1}
    assert suivre(patron, "Alpha SARL", offre="Petite").status_code == 400
    assert reglages(patron, offres=[offre], offre_depart="Petite").status_code == 204
    assert suivre(patron, "Alpha SARL", offre="Petite", echeance="2026-02-30").status_code == 400
    assert suivre(patron, "Alpha SARL", offre="Petite", echeance="2020-01-01").status_code == 204
    assert patron.get("/api/plateforme/apercu").json()["echues"] == 1
    assert reglages(patron, offres=[]).status_code == 400  # encore utilisée

    assert alpha.post("/api/membres/invitations", json={"pour": "Paul", "role": "lecteur"}).status_code == 201
    assert "limitée à 2 membres" in alpha.post("/api/membres/invitations", json={"pour": "Eva", "role": "lecteur"}).json()["detail"]
    assert "plein" in envoyer(alpha, "gros.csv", "a;b\n" + "1;2\n" * 400_000).json()["detail"]
    utilisation = alpha.get("/api/administration/utilisation").json()
    assert utilisation["offre"]["nom"] == "Petite" and utilisation["octets"] > 0 and utilisation["membres"] == 1
    assert structures(patron)["Alpha SARL"]["suivi"]["echeance"] == "2020-01-01"
    assert inscrire("Gamma", "ecole").get("/api/administration/utilisation").json()["offre"]["nom"] == "Petite"


def test_supprimer_une_structure(patron, deux):
    _, beta = deux
    cible, disparu = structures(patron)["Beta Finance"]["id"], espace(beta)
    chemin = f"/api/plateforme/structures/{cible}/suppression"
    assert patron.post(chemin, json={"nom": "Autre", "mot_de_passe": PATRON["mot_de_passe"]}).status_code == 400
    assert patron.post(chemin, json={"nom": "Beta Finance", "mot_de_passe": "faux"}).status_code == 400
    assert patron.post(chemin, json={"nom": "Beta Finance", "mot_de_passe": PATRON["mot_de_passe"]}).status_code == 204
    assert beta.get("/api/rapports").status_code == 401 and set(structures(patron)) == {"Alpha SARL"} and disparu not in config._ouverts
    assert patron.get("/api/plateforme/activite").json()[0]["action"] == "a supprimé la structure Beta Finance"


# --- Ce que gère la structure -----------------------------------------------------------------------


def test_mot_de_passe_oublie(patron, deux):
    alpha, _ = deux
    fiche = structures(patron)["Alpha SARL"]
    chemin = f"/api/plateforme/structures/{fiche['id']}/lien/{fiche['responsables'][0]['id']}"
    ancien, secret = (patron.post(chemin).json()["secret"] for _ in range(2))
    visiteur = client()
    assert visiteur.get(f"/api/liens/{ancien}").status_code == 400  # un nouveau lien annule le précédent
    assert visiteur.get(f"/api/liens/{secret}").json() == {"nom": "Awa Ndi", "email": "alpha@exemple.com"}
    assert visiteur.post(f"/api/liens/{secret}", json={"nouveau": "court"}).status_code == 400
    assert visiteur.post(f"/api/liens/{secret}", json={"nouveau": "dix-souris-grises"}).json()["connecte"]
    assert visiteur.post(f"/api/liens/{secret}", json={"nouveau": "dix-souris-grises"}).status_code == 400
    assert alpha.get("/api/rapports").status_code == 401  # anciennes sessions fermées
    # La structure voit que l'administration a créé un lien.
    assert "Administration de la plateforme" in visiteur.get("/api/administration/activite").text


def test_suspendre_un_membre(deux):
    alpha, beta = deux
    secret = alpha.post("/api/membres/invitations", json={"pour": "Paul", "role": "editeur"}).json()["secret"]
    paul = client()
    paul.post(f"/api/invitations/{secret}", json={"nom": "Paul Etoa", "email": "paul@exemple.com", "mot_de_passe": MOT_DE_PASSE})
    identifiant = paul.get("/api/session").json()["utilisateur"]["id"]
    moi = alpha.get("/api/session").json()["utilisateur"]["id"]
    assert beta.put(f"/api/membres/{identifiant}/acces", json={"bloque": True}).status_code == 400
    assert beta.post(f"/api/membres/{identifiant}/lien").status_code == 400
    assert paul.post(f"/api/membres/{moi}/lien").status_code == 403 and paul.get("/api/administration/activite").status_code == 403
    assert alpha.put(f"/api/membres/{moi}/acces", json={"bloque": True}).status_code == 400
    assert alpha.put(f"/api/membres/{identifiant}/acces", json={"bloque": True}).status_code == 204
    assert paul.get("/api/rapports").status_code == 401
    assert "suspendu" in paul.post("/api/session", json={"email": "paul@exemple.com", "mot_de_passe": MOT_DE_PASSE}).json()["detail"]
    assert alpha.put(f"/api/membres/{identifiant}/acces", json={"bloque": False}).status_code == 204
    assert paul.get("/api/rapports").status_code == 200


def test_journal_d_activite(deux):
    alpha, beta = deux
    envoyer(alpha, "ventes.csv", "date;montant\n01/01/2026;7\n")
    envoyer(alpha, "refuse.exe", "x")
    actions = [(a["auteur"], a["action"]) for a in alpha.get("/api/administration/activite").json()]
    assert actions == [("Awa Ndi", "a envoyé le fichier ventes.csv"), ("Awa Ndi", "a créé l'espace de la structure")]
    assert "ventes.csv" not in beta.get("/api/administration/activite").text
    for i in range(60):
        gestion.noter("abc", "x", f"action {i}")
    page = gestion.lire_activite("abc")
    assert len(page) == 50 and len(gestion.lire_activite("abc", page[-1]["id"])) == 10


# --- Données des graphiques -------------------------------------------------------------------------


def test_ce_que_le_graphique_peut_montrer(exemple):
    reussie()
    lire = lambda nom, **p: exemple.get(f"/api/entrepot/{nom}/graphique", params=p).json()  # noqa: E731
    g = lire("ventes", axe="jour", mesure="montant")
    assert g["par_mois"] and g["additif"] and g["complet"]
    assert lire("ventes", axe="client", mesure="montant")["complet"] is False  # plus de 12 clients
    assert lire("ventes_par_mois", axe="canal", mesure="clients")["additif"] is False  # clients distincts


def test_nuage_et_repartition(exemple):
    reussie()
    points = exemple.get("/api/entrepot/ventes/nuage?x=quantite&y=montant").json()
    assert len(points["points"]) == 2000 < points["lignes"] and len(points["points"][0]) == 2
    tranches = exemple.get("/api/entrepot/ventes/repartition?colonne=montant").json()
    assert tranches["ordonne"] and sum(tranches["series"][0]["valeurs"]) == tranches["total"] == points["lignes"]
    assert 5 <= len(tranches["libelles"]) <= 12 and tranches["libelles"][0] == "0 à 20"
    for mauvais in ("nuage?x=canal&y=montant", "repartition?colonne=pirate", "repartition?colonne=jour"):
        assert exemple.get(f"/api/entrepot/ventes/{mauvais}").status_code == 400


@pytest.mark.parametrize(("ecart", "pas"), [(0.9, 1), (12, 20), (0.03, 0.05), (51, 100), (100, 100)])
def test_pas_rond(ecart, pas):
    assert exploration._pas_rond(ecart) == pytest.approx(pas)


def test_forme_gardee_pour_la_structure(deux):
    alpha, beta = deux
    alpha.put("/api/modeles/ventes", json=preparer_ventes(alpha))
    copier(alpha)
    nom = "rapport_ventes_par_mois"
    assert alpha.put(f"/api/rapports/{nom}/forme", json={"forme": "aires"}).status_code == 204
    assert alpha.get("/api/rapports").json()[0]["forme"] == "aires"
    assert alpha.put(f"/api/rapports/{nom}/forme", json={"forme": "camembert géant"}).status_code == 422
    assert beta.put(f"/api/rapports/{nom}/forme", json={"forme": "aires"}).status_code == 404
    alpha.put(f"/api/rapports/{nom}/forme", json={"forme": None})
    assert alpha.get("/api/rapports").json()[0]["forme"] is None
