"""Niveau Gold et assistant IA, avec une fausse IA locale."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from sqlalchemy import inspect
from test_datahub import api, bases, choisir, exemple, reussie, table_simple, valeur  # noqa: F401

from app import EDA


def test_gold_coherent_avec_silver(bases, exemple):
    dwh = bases[2]
    detail = reussie()["tables"]
    assert {n: t["niveau"] for n, t in detail.items()}["ventes_par_mois"] == "gold"
    total = float(valeur(dwh, "SELECT SUM(montant) FROM silver_ventes"))
    assert float(valeur(dwh, "SELECT SUM(montant) FROM gold_ventes_par_mois")) == pytest.approx(total, abs=0.01)
    assert float(valeur(dwh, "SELECT SUM(montant) FROM gold_ventes_par_produit")) == pytest.approx(total, abs=0.01)
    assert valeur(dwh, "SELECT SUM(ventes) FROM gold_ventes_par_mois") == detail["ventes"]["lignes"]
    assert detail["ventes_par_produit"]["lignes"] == 9
    # Même résultat qu'un calcul fait par la base.
    sql = "SELECT COUNT(DISTINCT client) FROM silver_ventes WHERE canal = 'Magasins' AND SUBSTR(CAST(jour AS TEXT), 1, 7) = '2025-03'"
    assert valeur(dwh, "SELECT clients FROM gold_ventes_par_mois WHERE canal = 'Magasins' AND CAST(mois AS TEXT) = '2025-03-01'") == valeur(dwh, sql)
    assert exemple.get("/api/entrepot").json()[0]["niveau"] == "gold"


def test_agregats():
    recette = EDA.Recette(
        nom="x", niveau="gold", origines=[{"table": "silver/a", "valeurs": []}],
        colonnes=[{"nom": "g", "type": "texte"}, *({"nom": a, "type": "nombre", "agregat": a} for a in ("somme", "moyenne", "nombre", "distinct", "minimum", "maximum"))],
    )
    mesures = ("somme", "moyenne", "nombre", "distinct", "minimum", "maximum")
    lignes = [{"g": "a", **dict.fromkeys(mesures, v)} for v in (1, 2, 2, None)] + [{"g": None, **dict.fromkeys(mesures)}]
    a, vide = EDA.regrouper(recette, lignes)
    assert [a[m] for m in mesures] == [5, round(5 / 3, 6), 3, 2, 1, 2]
    assert [vide[m] for m in mesures] == [None, None, 0, 0, None, None]
    assert EDA.debut_periode(EDA.date(2025, 8, 9), "trimestre") == EDA.date(2025, 7, 1)


def test_gold_refuse(exemple):
    reussie()
    base = {"nom": "g", "niveau": "gold", "colonnes": [{"nom": "n", "type": "nombre", "agregat": "nombre"}]}
    cas = [
        ({**base, "origines": [{"table": "boutique/clients", "valeurs": [{}]}]}, "table Silver"),
        ({**base, "cle": ["n"], "origines": [{"table": "silver/clients", "valeurs": [{}]}]}, "regroupement"),
        ({**base, "colonnes": [{"nom": "n", "type": "texte", "agregat": "somme"}], "origines": [{"table": "silver/clients", "valeurs": [{}]}]}, "type nombre"),
        (table_simple(colonnes=[{"nom": "ville", "type": "nombre", "agregat": "nombre"}]), "Gold"),
    ]
    for recette, message in cas:
        assert message in exemple.put(f"/api/recettes/{recette['nom']}", json=recette).json()["detail"]
    assert "ventes_par" in exemple.delete("/api/recettes/ventes").json()["detail"]
    ok = {**base, "origines": [{"table": "silver/clients", "valeurs": [{}]}]}
    assert exemple.post("/api/recettes/apercu", json=ok).json()["lignes"] == [{"n": 110}] or exemple.post("/api/recettes/apercu", json=ok).json()["lignes"] == [{"n": "110"}]


BONNE = {
    "resume": "Chiffre d'affaires par ville.",
    "tables": [
        {
            "nom": "ventes_ville", "niveau": "silver", "explication": "Ventes en ligne nettoyées.",
            "colonnes": [{"nom": "ville", "type": "texte"}, {"nom": "montant", "type": "nombre"}],
            "origines": [{
                "table": "boutique/lignes_commande",
                "jointures": [
                    {"table": "boutique/commandes", "gauche": "boutique/lignes_commande/commande_id", "droite": "id"},
                    {"table": "boutique/clients", "gauche": "boutique/commandes/client_id", "droite": "id"},
                ],
                "valeurs": {"ville": "boutique/clients/ville", "montant": {"colonne": "boutique/lignes_commande/quantite", "calcul": "*", "par": "boutique/lignes_commande/prix_unitaire"}},
            }],
        },
        {
            "nom": "ca_ville", "niveau": "gold", "explication": "Total par ville.",
            "colonnes": [{"nom": "ville", "type": "texte"}, {"nom": "montant", "type": "nombre", "agregat": "somme"}],
            "origines": [{"table": "silver/ventes_ville", "valeurs": {"ville": {"colonne": "silver/ventes_ville/ville"}, "montant": {"colonne": "silver/ventes_ville/montant"}}}],
        },
    ],
}


@pytest.fixture
def ia():
    class FausseIA(BaseHTTPRequestHandler):
        reponses: list = []
        recues: list = []
        code = 200

        def do_POST(self):
            corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            FausseIA.recues.append((self.headers.get("Authorization"), corps))
            texte = FausseIA.reponses.pop(0) if len(FausseIA.reponses) > 1 else FausseIA.reponses[0]
            sortie = json.dumps({"choices": [{"message": {"content": texte}}]}).encode()
            self.send_response(FausseIA.code)
            self.send_header("Content-Length", str(len(sortie)))
            self.end_headers()
            self.wfile.write(sortie)

        def log_message(self, *_):
            pass

    serveur = HTTPServer(("127.0.0.1", 0), FausseIA)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    FausseIA.adresse = f"http://127.0.0.1:{serveur.server_port}/v1"
    yield FausseIA
    serveur.shutdown()


def regler(api, ia, **options):
    return api.put("/api/assistant", json={"adresse": ia.adresse, "modele": "essai", "cle": "cle-ia-secrete", **options})


def demander(api, **options):
    return api.post("/api/assistant/propositions", json={"objectif": "Le chiffre d'affaires par ville", **options})


def test_assistant_se_corrige_puis_utilisateur_valide(bases, exemple, ia):
    dwh = bases[2]
    reussie()
    assert "Réglez" in demander(exemple).json()["detail"]
    assert regler(exemple, ia).status_code == 204
    fausse = json.loads(json.dumps(BONNE))
    fausse["tables"][0]["origines"][0]["valeurs"]["ville"] = "boutique/clients/pays"
    ia.reponses = ["Bien sûr !", json.dumps(fausse), f"<think>{{}}</think>```json\n{json.dumps(BONNE)}\n```"]
    avant = set(inspect(dwh).get_table_names())
    proposition = demander(exemple).json()
    assert proposition["essais"] == 3 and [t["recette"]["nom"] for t in proposition["tables"]] == ["ventes_ville", "ca_ville"]
    assert len(proposition["tables"][1]["lignes"]) == 5
    assert "boutique/clients/pays" in ia.recues[-1][1]["messages"][-1]["content"]
    assert ia.recues[0][0] == "Bearer cle-ia-secrete"

    # Rien n'est écrit avant la validation.
    assert set(inspect(dwh).get_table_names()) == avant
    assert "ca_ville" not in [r["nom"] for r in exemple.get("/api/recettes").json()]

    recettes = [t["recette"] for t in proposition["tables"]]
    assert "Silver" in exemple.put("/api/recettes", json=recettes[1:]).json()["detail"]
    assert exemple.put("/api/recettes", json=recettes).status_code == 204
    assert reussie("construction")["tables"]["ca_ville"]["lignes"] == 5


def test_donnees_envoyees_a_l_ia(bases, exemple, ia):
    reussie()
    regler(exemple, ia)
    ia.reponses = [json.dumps(BONNE)]
    demander(exemple)
    envoye = json.dumps(ia.recues[-1][1], ensure_ascii=False)
    assert "boutique/clients/ville" in envoye and "Marseille" not in envoye
    demander(exemple, exemples=True)
    envoye = json.dumps(ia.recues[-1][1], ensure_ascii=False)
    empreinte = valeur(bases[2], "SELECT email FROM bronze_boutique_clients WHERE id = 1")
    assert "Marseille" in envoye and "annulee" in envoye and empreinte[:20] not in envoye


def test_abandon_et_erreurs(exemple, ia):
    reussie()
    regler(exemple, ia)
    ia.reponses = ["je ne sais pas"]
    assert "en 3 essais" in demander(exemple).json()["detail"] and len(ia.recues) == 3
    ia.code = 401
    assert "clé est refusée" in demander(exemple).json()["detail"]
    regler(exemple, ia, adresse="http://127.0.0.1:1/v1")
    assert "Ollama" in demander(exemple).json()["detail"]


def test_cle_de_l_assistant(bases, api, ia):
    regler(api, ia)
    assert api.get("/api/assistant").json() == {"adresse": ia.adresse, "modele": "essai", "cle_enregistree": True}
    assert "cle-ia-secrete" not in valeur(bases[2], "SELECT definition || cle FROM assistant")
    assert regler(api, ia, cle=None, modele="autre").status_code == 204 and api.get("/api/assistant").json()["cle_enregistree"]
    assert "saisissez de nouveau" in regler(api, ia, cle=None, adresse="https://pirate.example/v1").json()["detail"]
    assert "https://" in regler(api, ia, adresse="http://pirate.example/v1").json()["detail"]
    regler(api, ia, cle=None, adresse="http://localhost:11434/v1")
    assert not api.get("/api/assistant").json()["cle_enregistree"]
