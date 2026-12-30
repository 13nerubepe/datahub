"""Mise à jour automatique des données."""

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, update
from test_datahub import bases, inscrire  # noqa: F401
from test_structures import VENTES, copier, deux, envoyer, espace, preparer_ventes  # noqa: F401

from app import gestion, planification, sync
from app.modele import planification as table
from app.planification import Plan, prochaine_date


def regler(client, **plan):
    reponse = client.put("/api/planification", json={"frequence": "jour"} | plan)
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


def identifiant(client):
    e = espace(client)
    from app.comptes import lister_structures

    return next(s["id"] for s in lister_structures() if s["espace"] == e)


def avancer(client, **valeurs):
    """Fait comme si l'heure prévue était passée."""
    with gestion.base().begin() as c:
        c.execute(update(table).where(table.c.structure_id == identifiant(client)).values(prochaine=gestion.maintenant() - timedelta(hours=9), **valeurs))


def etat(client):
    with gestion.base().connect() as c:
        return c.execute(select(table).where(table.c.structure_id == identifiant(client))).first()


@pytest.mark.parametrize(("plan", "apres", "attendue"), [
    # Douala est à UTC+1 : 2 h du matin y correspond à 1 h UTC.
    ({"frequence": "jour", "heure": "02:00"}, "2026-12-30 00:30", "2026-12-30 01:00"),
    ({"frequence": "jour", "heure": "02:00"}, "2026-12-30 01:00", "2026-12-31 01:00"),
    ({"frequence": "jour", "heure": "00:15"}, "2026-12-31 23:30", "2027-01-01 23:15"),
    ({"frequence": "semaine", "heure": "06:00", "jour": 0}, "2026-12-30 12:00", "2027-01-04 05:00"),
    ({"frequence": "semaine", "heure": "06:00", "jour": 2}, "2026-12-30 05:00", "2027-01-06 05:00"),
    ({"frequence": "heures", "heures": 6}, "2026-12-30 20:10", "2026-12-31 02:10"),
    # Paris change d'heure : 8 h du matin reste 8 h pour la personne.
    ({"frequence": "jour", "heure": "08:00", "fuseau": "Europe/Paris"}, "2026-03-28 12:00", "2026-03-29 06:00"),
])
def test_prochaine_date(plan, apres, attendue):
    lire = lambda t: datetime.strptime(t, "%Y-%m-%d %H:%M")  # noqa: E731
    assert prochaine_date(Plan(**plan), lire(apres)) == lire(attendue)


def test_copie_a_l_heure_prevue(deux):
    alpha, beta = deux
    alpha.put("/api/modeles/ventes", json=preparer_ventes(alpha))
    copier(alpha)
    regler(alpha, heure="02:00")
    assert planification.passer() == 0  # pas encore l'heure
    envoyer(alpha, "ventes.csv", VENTES + "05/03/2026;500;Riz;Douala\n")
    avancer(alpha)
    assert planification.passer() == 1 and planification.passer() == 0
    total = alpha.get("/api/entrepot/rapport_ventes_par_mois/graphique", params={"axe": "date", "mesure": "montant"}).json()["total"]
    assert total == 88000
    assert alpha.get("/api/administration/activite").json()[0]["action"] == "a mis les données à jour"
    assert etat(alpha).prochaine > gestion.maintenant() and beta.get("/api/syncs").json() == []


def test_echec_puis_nouvel_essai(deux, monkeypatch):
    alpha, _ = deux
    regler(alpha)
    monkeypatch.setattr(planification, "synchroniser", lambda *a, **k: {"statut": "echouee", "message": "Le serveur ne répond pas."})
    for essai in (1, 2):
        avancer(alpha)
        planification.passer()
        assert etat(alpha).essais == essai and etat(alpha).prochaine <= gestion.maintenant() + timedelta(minutes=31)
    avancer(alpha)
    planification.passer()  # troisième échec : on attend l'heure normale
    assert etat(alpha).essais == 0
    assert "ne répond pas" in alpha.get("/api/administration/activite").json()[0]["action"]


def test_cas_ou_rien_n_est_copie(deux, monkeypatch):
    alpha, beta = deux
    appels = []
    monkeypatch.setattr(planification, "synchroniser", lambda *a, **k: appels.append(1))
    regler(alpha)
    gestion.enregistrer_suivi(identifiant(alpha), gestion.Suivi(statut="suspendue"))
    avancer(alpha)
    planification.passer()
    assert not appels and etat(alpha).prochaine > gestion.maintenant()

    # Deux processus voient la même heure : un seul copie.
    regler(beta)
    avancer(beta)
    with gestion.base().connect() as c:
        from app.modele import structure

        ligne = c.execute(select(table, structure.c.espace).join(structure, structure.c.id == table.c.structure_id).where(table.c.structure_id == identifiant(beta))).one()
    monkeypatch.setattr(planification, "synchroniser", lambda *a, **k: appels.append(1) or {"statut": "reussie", "message": None})
    planification._traiter(ligne)
    planification._traiter(ligne)
    assert len(appels) == 1

    def occupee(*a, **k):
        raise sync.DejaEnCours

    monkeypatch.setattr(planification, "synchroniser", occupee)
    avancer(beta)
    planification.passer()
    assert etat(beta).essais == 0


def test_arreter_et_refuser(deux):
    alpha, beta = deux
    assert alpha.get("/api/planification").json()["frequence"] == "jamais"
    assert regler(alpha, frequence="semaine", jour=4, heure="23:30")["prochaine"].endswith(("Z", "+00:00"))
    assert beta.get("/api/planification").json()["prochaine"] is None
    for mauvais in ({"heure": "25:00"}, {"frequence": "seconde"}, {"jour": 7}, {"frequence": "heures", "heures": 2}):
        assert alpha.put("/api/planification", json={"frequence": "jour"} | mauvais).status_code == 422
    assert alpha.put("/api/planification", json={"frequence": "jour", "fuseau": "../../etc"}).status_code == 400
    assert regler(alpha, frequence="jamais")["prochaine"] is None and etat(alpha) is None
