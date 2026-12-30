"""Plusieurs structures dans la même application : séparation, rôles, métiers et fichiers envoyés."""

import base64
import io

import openpyxl
import pytest
from fastapi.testclient import TestClient
from test_datahub import MOT_DE_PASSE, bases, inscrire, reussie, valeur  # noqa: F401

from app import comptes, config, metiers
from app.api import app
from app.EDA import lire_recettes

VENTES = "Date;Montant TTC;Article;Magasin\n03/01/2026;45 000 FCFA;Riz;Douala\n04/01/2026;12500;Huile;Garoua\n02/02/2026;30 000 F;Riz;Douala\n"


@pytest.fixture
def deux(bases):
    return inscrire("Alpha SARL", "boutique"), inscrire("Beta Finance", "microfinance")


def envoyer(client, nom, contenu):
    return client.put("/api/fichiers", params={"nom": nom}, content=contenu if isinstance(contenu, bytes) else contenu.encode())


def espace(client):
    return client.get("/api/session").json()["structure"]["espace"]


def copier(client):
    with config.dans_espace(espace(client)):
        return reussie()


def preparer_ventes(client):
    assert envoyer(client, "ventes.csv", VENTES).status_code == 200
    copier(client)
    trouve = client.post("/api/modeles/ventes/reconnaissance", json={"table": "fichiers/ventes.csv"}).json()
    assert trouve == {"date": "Date", "montant": "Montant TTC", "produit": "Article", "point_de_vente": "Magasin"}
    return {"origines": [{"table": "fichiers/ventes.csv", "champs": {k: {"colonne": v} for k, v in trouve.items()}}]}


def test_une_structure_ne_voit_jamais_l_autre(deux):
    alpha, beta = deux
    assert espace(alpha) == "entrepot" and espace(beta).startswith("structure_")
    assert alpha.put("/api/modeles/ventes", json=preparer_ventes(alpha)).status_code == 200
    copier(alpha)
    assert alpha.get("/api/entrepot").json() and alpha.get("/api/rapports").json()
    for chemin in ("/api/entrepot", "/api/rapports", "/api/recettes", "/api/syncs", "/api/fichiers"):
        assert beta.get(chemin).json() == [], chemin
    assert beta.get("/api/sources").json() == []  # ni les fichiers d'Alpha, ni les sources de l'ordinateur
    assert beta.get("/api/entrepot/fiche_ventes/lignes").status_code == 400
    assert beta.delete("/api/fichiers", params={"nom": "ventes.csv"}).status_code == 404
    assert beta.put("/api/sources/boutique/selection", json=[{"nom": "clients", "colonnes": ["ville"]}]).status_code == 404
    # Même nom de fichier dans les deux structures : chacune garde le sien.
    assert envoyer(beta, "ventes.csv", "date;montant\n01/01/2026;7\n").status_code == 200
    copier(beta)
    assert [t["colonnes"] for t in beta.get("/api/modeles").json()["tables"]] == [["date", "montant"]]
    assert len(alpha.get("/api/modeles").json()["tables"][0]["colonnes"]) == 4


def test_membres_d_une_autre_structure(deux):
    alpha, beta = deux
    membre = alpha.get("/api/session").json()["utilisateur"]["id"]
    assert beta.delete(f"/api/membres/{membre}").status_code == 400
    assert beta.put(f"/api/membres/{membre}", json={"role": "lecteur"}).status_code == 400
    assert alpha.get("/api/membres").json()["membres"][0]["role"] == "responsable"


def test_sans_structure_ouverte_rien_ne_s_ouvre(bases):
    import contextvars

    with pytest.raises(config.ConfigError):
        contextvars.Context().run(config.entrepot)
    for mauvais in ("../autre", "structure_x", 'a"; DROP SCHEMA public'):
        with pytest.raises(config.ConfigError):
            config.ouvrir_espace(mauvais)


def test_pseudonymes_differents_par_structure(deux):
    cles = []
    for client in deux:
        with config.dans_espace(espace(client)):
            cles.append(config.cle_pseudo())
    assert cles[0] != cles[1]


def test_exemple_dans_une_nouvelle_structure(deux):
    _, beta = deux
    assert beta.post("/api/exemple").status_code == 204
    copier(beta)
    assert {t["nom"] for t in beta.get("/api/entrepot").json()} >= {"ventes", "ventes_par_mois"}
    assert {s["nom"] for s in beta.get("/api/sources").json()} == {"boutique", "magasin", "objectifs"}


# --- Métiers --------------------------------------------------------------------------------------


def test_catalogue_complet():
    """Chaque fiche de chaque métier donne des tables valides quand tout est rempli."""
    assert len(metiers.secteurs()) >= 40
    for s in metiers.secteurs():
        assert s["libelle"] and s["groupe"] and s["fiches"]
        for nom in s["fiches"]:
            f = metiers.fiche(nom)
            origine = metiers.OrigineFiche(table="fichiers/x.csv", champs={c["nom"]: metiers.Contenu(colonne=c["nom"]) for c in f["champs"]})
            recettes = metiers.composer(f, [origine])
            assert len(recettes) == 1 + len(f["rapports"])
            choix = {"fichiers": {"x.csv": metiers_table([c["nom"] for c in f["champs"]])}}
            from app.EDA import verifier_toutes

            verifier_toutes(recettes, choix)
            requis = {c["nom"]: metiers.Contenu(colonne=c["nom"]) for c in f["champs"] if c["obligatoire"]}
            assert len(metiers.composer(f, [metiers.OrigineFiche(table="fichiers/x.csv", champs=requis)])) >= 2, nom


def metiers_table(colonnes):
    from app.selections import TableChoisie

    return TableChoisie(nom="x.csv", colonnes=colonnes)


def test_rapports_du_metier(deux):
    alpha, _ = deux
    remplie = preparer_ventes(alpha)
    modeles = alpha.get("/api/modeles").json()
    assert [f["id"] for f in modeles["fiches"]] == ["ventes", "stock", "depenses"] and modeles["fiches"][0]["origines"] is None
    apercu = alpha.post("/api/modeles/ventes/apercu", json=remplie).json()
    assert apercu["lignes"][0]["montant"] in (45000, "45000") and not apercu["avertissements"]
    # Un deuxième fichier s'ajoute au premier, avec un point de vente écrit à la main.
    envoyer(alpha, "maroua.csv", "jour;total\n05/02/2026;1000\n")
    copier(alpha)
    remplie["origines"].append({"table": "fichiers/maroua.csv", "champs": {"date": {"colonne": "jour"}, "montant": {"colonne": "total"}, "point_de_vente": {"constante": "Maroua"}}})
    assert alpha.put("/api/modeles/ventes", json=remplie).json() == {"rapports": 3}
    copier(alpha)
    rapports = {r["nom"]: r for r in alpha.get("/api/rapports").json()}
    assert set(rapports) == {"rapport_ventes_par_mois", "rapport_ventes_par_produit", "rapport_ventes_par_point_de_vente"}
    r = rapports["rapport_ventes_par_point_de_vente"]
    g = alpha.get(f"/api/entrepot/{r['nom']}/graphique", params={"axe": r["axe"], "mesure": r["mesure"]}).json()
    assert dict(zip(g["libelles"], g["series"][0]["valeurs"])) == {"Douala": 75000, "Garoua": 12500, "Maroua": 1000} and g["total"] == 88500
    # Moins de champs : le rapport devenu impossible disparaît.
    for o in remplie["origines"]:
        o["champs"].pop("produit", None)
    alpha.put("/api/modeles/ventes", json=remplie)
    with config.dans_espace(espace(alpha)), config.entrepot().connect() as dwh:
        assert {r.nom for r in lire_recettes(dwh)} == {"fiche_ventes", "rapport_ventes_par_mois", "rapport_ventes_par_point_de_vente"}
    assert alpha.delete("/api/modeles/ventes").status_code == 204
    assert alpha.get("/api/recettes").json() == [] and alpha.get("/api/rapports").json() == []


def test_fiche_incomplete(deux):
    detail = deux[0].put("/api/modeles/ventes", json={"origines": [{"table": "fichiers/x.csv", "champs": {"date": {"colonne": "d"}}}]}).json()["detail"]
    assert detail == "Indiquez où se trouve : Montant."
    assert deux[0].put("/api/modeles/pirate", json={"origines": [{"table": "a/b", "champs": {}}]}).status_code == 400


# --- Fichiers envoyés -----------------------------------------------------------------------------


def test_fichiers_envoyes(deux):
    alpha, _ = deux
    classeur = openpyxl.Workbook()
    classeur.active.title = "Janvier"
    for ligne in (["nom", "email", "ville"], ["Awa", "awa@exemple.com", "Douala"]):
        classeur.active.append(ligne)
    tampon = io.BytesIO()
    classeur.save(tampon)
    recu = envoyer(alpha, "C:\\dossier/clients.xlsx", tampon.getvalue()).json()
    assert recu == {"nom": "C: dossier clients.xlsx", "tables": ["C: dossier clients.xlsx : Janvier"], "ecartees": ["nom"]}
    choix = next(s for s in alpha.get("/api/sources").json() if s["nom"] == "fichiers")["selection"][0]
    assert choix["colonnes"] == ["email", "ville"] and choix["masquer"] == ["email"]
    copier(alpha)
    for nom, contenu in (("x.exe", b"MZ"), ("vide.csv", b""), ("faux.xlsx", b"pas un classeur")):
        assert envoyer(alpha, nom, contenu).status_code == 400
    assert [f["nom"] for f in alpha.get("/api/fichiers").json()] == ["C: dossier clients.xlsx"]
    assert alpha.delete("/api/fichiers", params={"nom": "C: dossier clients.xlsx"}).status_code == 204
    assert "fichiers" not in [s["nom"] for s in alpha.get("/api/sources").json()]


def test_fichier_utilise_par_un_rapport(deux):
    alpha, _ = deux
    alpha.put("/api/modeles/ventes", json=preparer_ventes(alpha))
    assert alpha.delete("/api/fichiers", params={"nom": "ventes.csv"}).status_code == 400
    # Le même fichier, mis à jour, remplace l'ancien sans rien régler de nouveau.
    assert envoyer(alpha, "ventes.csv", VENTES + "05/03/2026;500;Riz;Douala\n").status_code == 200
    copier(alpha)
    assert alpha.get("/api/entrepot/rapport_ventes_par_mois/graphique", params={"axe": "date", "mesure": "montant"}).json()["total"] == 88000


# --- Comptes et rôles -----------------------------------------------------------------------------


def test_invitation_et_roles(deux):
    alpha, beta = deux
    secret = alpha.post("/api/membres/invitations", json={"pour": "Paul", "role": "lecteur"}).json()["secret"]
    assert secret not in alpha.get("/api/membres").text
    paul = TestClient(app, base_url="http://localhost", headers={"X-DataHub": "1"})
    assert paul.get(f"/api/invitations/{secret}").json() == {"structure": "Alpha SARL", "role": "lecteur"}
    personne = {"nom": "Paul Etoa", "email": "paul@exemple.com", "mot_de_passe": MOT_DE_PASSE}
    assert paul.post(f"/api/invitations/{secret}", json=personne | {"mot_de_passe": "court"}).status_code == 400
    assert paul.post(f"/api/invitations/{secret}", json=personne).json()["structure"]["nom"] == "Alpha SARL"
    assert paul.post(f"/api/invitations/{secret}", json=personne).status_code == 400  # une seule fois
    assert espace(paul) == espace(alpha) != espace(beta)

    refuses = [("GET", "/api/membres"), ("GET", "/api/sources"), ("GET", "/api/connexions/x"), ("PUT", "/api/structure"), ("POST", "/api/syncs"), ("PUT", "/api/fichiers"), ("POST", "/api/structure/suppression")]
    assert {paul.request(m, c).status_code for m, c in refuses} == {403}
    assert {paul.get(c).status_code for c in ("/api/entrepot", "/api/rapports", "/api/syncs", "/api/structure")} == {200}
    identifiant = paul.get("/api/session").json()["utilisateur"]["id"]
    assert alpha.put(f"/api/membres/{identifiant}", json={"role": "editeur"}).status_code == 204
    assert paul.get("/api/sources").status_code == 200 and paul.get("/api/membres").status_code == 403 and paul.put("/api/structure").status_code == 403
    assert alpha.delete(f"/api/membres/{identifiant}").status_code == 204
    assert paul.get("/api/rapports").status_code == 401


def test_dernier_responsable(deux):
    alpha, _ = deux
    moi = alpha.get("/api/session").json()["utilisateur"]["id"]
    assert "au moins un responsable" in alpha.delete(f"/api/membres/{moi}").json()["detail"]
    assert alpha.put(f"/api/membres/{moi}", json={"role": "lecteur"}).status_code == 400
    assert alpha.get("/api/membres").status_code == 200


def test_changer_de_mot_de_passe(deux):
    alpha, _ = deux
    autre = TestClient(app, base_url="http://localhost", headers={"X-DataHub": "1"})
    assert autre.post("/api/session", json={"email": "alpha@exemple.com", "mot_de_passe": MOT_DE_PASSE}).status_code == 200
    assert alpha.put("/api/moi/mot-de-passe", json={"ancien": "faux", "nouveau": "nouveau-mot-de-passe"}).status_code == 400
    assert alpha.put("/api/moi/mot-de-passe", json={"ancien": MOT_DE_PASSE, "nouveau": "nouveau-mot-de-passe"}).status_code == 200
    assert alpha.get("/api/recettes").status_code == 200 and autre.get("/api/recettes").status_code == 401


@pytest.mark.parametrize(("change", "message"), [
    ({"mot_de_passe": "court"}, "10 caractères"), ({"mot_de_passe": "aaaaaaaaaaaaa"}, "deviner"), ({"email": "sans-arobase"}, "email"), ({"email": "alpha@exemple.com"}, "existe déjà"),
])
def test_inscription_refusee(deux, change, message):
    saisie = {"nom": "Awa", "email": "gamma@exemple.com", "mot_de_passe": MOT_DE_PASSE, "structure": {"nom": "Gamma", "secteur": "ecole"}} | change
    assert message in deux[0].post("/api/inscription", json=saisie).json()["detail"]
    assert len(comptes.lister_structures()) == 2


def test_fiche_de_la_structure(deux):
    alpha, beta = deux
    base = {"nom": "Alpha SARL", "secteur": "autre", "ville": "Douala", "sites": 3}
    assert "Précisez" in alpha.put("/api/structure", json=base).json()["detail"]
    assert alpha.put("/api/structure", json=base | {"secteur": "pirate"}).status_code == 400
    png = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 50).decode()
    svg = "data:image/svg+xml;base64," + base64.b64encode(b"<svg onload='x'/>").decode()
    faux = "data:image/png;base64," + base64.b64encode(b"<script>").decode()
    for mauvais in (svg, faux, "data:image/png;base64,***"):
        assert alpha.put("/api/structure", json=base | {"precision": "Pressing", "logo": mauvais}).status_code == 400
    assert alpha.put("/api/structure", json=base | {"precision": "Pressing", "logo": png}).status_code == 204
    s = alpha.get("/api/structure").json()
    assert (s["secteur_libelle"], s["precision"], s["sites"], s["logo"]) == ("Autre activité", "Pressing", 3, png)
    assert beta.get("/api/structure").json()["secteur_libelle"] == "Microfinance"


def test_supprimer_sa_structure(deux):
    alpha, beta = deux
    preparer_ventes(beta)
    disparu = espace(beta)
    assert beta.post("/api/structure/suppression", json={"mot_de_passe": "faux"}).status_code == 400
    assert beta.post("/api/structure/suppression", json={"mot_de_passe": MOT_DE_PASSE}).status_code == 200
    assert beta.get("/api/recettes").status_code == 401 and disparu not in config._ouverts
    assert beta.post("/api/session", json={"email": "beta@exemple.com", "mot_de_passe": MOT_DE_PASSE}).status_code == 401
    if config.entrepot().dialect.name == "sqlite":
        assert not config.chemin_sqlite(disparu).exists()
    else:
        assert not valeur(config.entrepot(), f"SELECT COUNT(*) FROM pg_namespace WHERE nspname = '{disparu}'")
    assert alpha.get("/api/recettes").status_code == 200
