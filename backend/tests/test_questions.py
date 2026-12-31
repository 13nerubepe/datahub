"""Assistant en questions et réponses : l'IA traduit, DataHub calcule."""

import json

from test_datahub import api, bases, exemple, inscrire, reussie  # noqa: F401
from test_gold_assistant import ia, regler  # noqa: F401

VENTES = "date;montant;ville;client\n" + "\n".join(
    [f"{j:02d}/10/2026;1000;Douala;C{j}" for j in range(1, 11)] + [f"{j:02d}/11/2026;500;Yaoundé;C1" for j in range(1, 7)] + ["15/11/2026;200;Garoua;C2"]
)


def preparer(api):
    assert api.put("/api/fichiers", params={"nom": "ventes.csv"}, content=VENTES.encode()).status_code < 300
    reussie()
    champs = {"date": {"colonne": "date"}, "montant": {"colonne": "montant"}, "point_de_vente": {"colonne": "ville"}, "client": {"colonne": "client"}}
    assert api.put("/api/modeles/ventes", json={"origines": [{"table": "fichiers/ventes.csv", "champs": champs}]}).status_code < 300
    reussie("construction")


def calcul(api, **c):
    return api.post("/api/assistant/calcul", json={"calcul": {"table": "fiche_ventes", "calcul": "somme", "mesure": "montant", **c}})


def test_calculs(api):
    preparer(api)
    assert calcul(api).json()["texte"] == "Total de montant : 13\u202f200."
    r = calcul(api, par="point_de_vente").json()
    assert r["texte"] == "En tête : Douala, avec 10\u202f000, soit 76 % du total. Ensuite : Yaoundé (3\u202f000), Garoua (200)."
    assert r["graphique"]["libelles"] == ["Douala", "Yaoundé", "Garoua"] and r["graphique"]["complet"] and r["graphique"]["total"] == 13200
    r = calcul(api, par="point_de_vente", ordre="plus_petit", limite=1).json()
    assert r["texte"] == "Le plus faible : Garoua, avec 200." and not r["graphique"]["complet"]
    r = calcul(api, par="date").json()
    assert r["graphique"]["libelles"] == ["2026-10", "2026-11"] and "octobre 2026 (10\u202f000)" in r["texte"]
    assert calcul(api, par="date", periode="annee").json()["graphique"]["libelles"] == ["2026"]
    assert calcul(api, calcul="distinct", mesure="client").json()["graphique"] is None
    assert calcul(api, calcul="distinct", mesure="client").json()["texte"].endswith(": 10.")
    # Sans accent ni majuscule, et sur une période.
    filtres = [{"colonne": "point_de_vente", "operateur": "egal", "valeur": "YAOUNDE"}, {"colonne": "date", "operateur": "au_moins", "valeur": "2026-11-03"}, {"colonne": "date", "operateur": "au_plus", "valeur": "2026-11-30"}]
    r = calcul(api, filtres=filtres).json()
    assert r["texte"].endswith(": 2\u202f000.") and "date : à partir du 3 novembre 2026" in r["detail"] and "4 lignes lues" in r["detail"]
    assert calcul(api, filtres=[{"colonne": "montant", "operateur": "superieur", "valeur": "5000"}]).json()["texte"] == "Aucune ligne ne correspond à cette question."


def test_calculs_refuses(api):
    preparer(api)
    for mauvais in ({"table": "comptes"}, {"mesure": "ville_secrete"}, {"mesure": "client"}, {"par": "x; DROP TABLE"}, {"filtres": [{"colonne": "date", "operateur": "egal", "valeur": "hier"}]}):
        assert calcul(api, **mauvais).status_code == 400, mauvais
    r = calcul(api, filtres=[{"colonne": "point_de_vente", "operateur": "egal", "valeur": "Kribi"}])
    assert r.status_code == 200 and r.json()["texte"] == "Je ne trouve pas « Kribi » dans point de vente. Valeurs existantes : Douala, Garoua, Yaoundé."


def test_questions_pretes_sans_ia(api):
    assert api.get("/api/assistant/questions").json() == []
    preparer(api)
    pretes = api.get("/api/assistant/questions").json()
    assert [q["question"] for q in pretes][:2] == ["Que dois-je traiter en premier ?", "Ventes par mois"]
    for q in pretes:
        r = api.post("/api/assistant/calcul", json={"calcul": q["calcul"]})
        assert r.status_code == 200 and r.json()["texte"], q
    assert api.post("/api/assistant/question", json={"question": "Mes ventes ?"}).status_code == 400


def test_questions_pretes_sur_ses_propres_tables(exemple):
    reussie()
    pretes = exemple.get("/api/assistant/questions").json()
    assert pretes and all(exemple.post("/api/assistant/calcul", json={"calcul": q["calcul"]}).status_code == 200 for q in pretes)


def test_l_ia_traduit_et_ne_voit_aucun_chiffre(api, ia):
    preparer(api)
    regler(api, ia)
    bon = {"calcul": {"table": "fiche_ventes", "calcul": "somme", "mesure": "montant", "par": "point_de_vente", "periode": None}}
    ia.recues.clear()
    ia.reponses[:] = ["Bien sûr !", json.dumps({"calcul": {**bon["calcul"], "mesure": "prix"}}), f"```json\n{json.dumps(bon)}\n```"]
    r = api.post("/api/assistant/question", json={"question": "Quelle ville vend le plus ?"}).json()
    assert r["texte"].startswith("En tête : Douala") and r["calcul"]["par"] == "point_de_vente" and len(ia.recues) == 3
    envoye = json.dumps(ia.recues[-1][1], ensure_ascii=False)
    assert "prix n'existe pas" in envoye and "Garoua" not in envoye and "13200" not in envoye

    # La question suivante reçoit le calcul d'avant, et les valeurs seulement si l'utilisateur l'accepte.
    ia.reponses[:] = [json.dumps({"impossible": "Il manque les frais de livraison."})]
    suite = {"question": "Et les livraisons ?", "avant": [{"question": "Quelle ville vend le plus ?", "calcul": r["calcul"]}], "exemples": True}
    r = api.post("/api/assistant/question", json=suite).json()
    assert "frais de livraison" in r["texte"] and r["graphique"] is None
    messages = ia.recues[-1][1]["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"] and "Garoua" in messages[0]["content"]

    ia.reponses[:] = ['{"points": true}']
    assert "points" in api.post("/api/assistant/question", json={"question": "Que faire ?"}).json()
    ia.reponses[:] = ["n'importe quoi"]
    assert "pas réussi" in api.post("/api/assistant/question", json={"question": "Que faire ?"}).json()["texte"]
