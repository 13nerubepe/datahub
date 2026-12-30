"""Mise à jour automatique : chaque structure choisit quand ses données sont recopiées.

Un seul fil d'exécution surveille les heures prévues et traite les structures l'une après l'autre.
Si DataHub était arrêté à l'heure prévue, la copie est faite dès qu'il redémarre.
"""

import logging
import threading
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field
from sqlalchemy import delete, insert, select, update

from . import gestion
from .config import ConfigError, dans_espace
from .gestion import base, maintenant
from .modele import planification, structure
from .sync import DejaEnCours, synchroniser

INTERVALLE = 30  # secondes entre deux vérifications
NOUVEL_ESSAI = timedelta(minutes=30)
MAX_ESSAIS = 3  # une coupure de réseau ne doit pas faire perdre la journée
AUTEUR = "Mise à jour automatique"


class Plan(BaseModel):
    frequence: Literal["jamais", "heures", "jour", "semaine"] = "jamais"
    heures: Literal[1, 3, 6, 12] = 6
    heure: str = Field(default="02:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    jour: int = Field(default=0, ge=0, le=6)  # 0 : lundi
    complet: bool = False  # relire toutes les lignes, pour tenir compte des suppressions
    fuseau: str = Field(default="Africa/Douala", max_length=60)


def prochaine_date(plan: Plan, apres: datetime) -> datetime:
    """Prochaine heure prévue, en UTC, strictement après la date donnée (UTC aussi)."""
    if plan.frequence == "heures":
        return apres + timedelta(hours=plan.heures)
    try:
        fuseau = ZoneInfo(plan.fuseau)
    except (ZoneInfoNotFoundError, ValueError) as erreur:
        raise ConfigError("Ce fuseau horaire est inconnu.") from erreur
    ici = apres.replace(tzinfo=UTC).astimezone(fuseau)
    heure, minute = map(int, plan.heure.split(":"))
    for n in range(9):
        date = (ici + timedelta(days=n)).date()
        candidate = datetime(date.year, date.month, date.day, heure, minute, tzinfo=fuseau).astimezone(UTC).replace(tzinfo=None)
        if candidate > apres and (plan.frequence == "jour" or date.weekday() == plan.jour):
            return candidate
    raise AssertionError("une semaine contient toujours le jour demandé")


def lire(structure_id: str) -> dict:
    with base().connect() as c:
        ligne = c.execute(select(planification).where(planification.c.structure_id == structure_id)).first()
    if ligne is None:
        return {**Plan().model_dump(), "prochaine": None}
    return {**Plan.model_validate_json(ligne.definition).model_dump(), "prochaine": ligne.prochaine.replace(tzinfo=UTC)}


def enregistrer(structure_id: str, plan: Plan) -> None:
    prochaine = None if plan.frequence == "jamais" else prochaine_date(plan, maintenant())
    with base().begin() as c:
        c.execute(delete(planification).where(planification.c.structure_id == structure_id))
        if prochaine:
            c.execute(insert(planification).values(structure_id=structure_id, definition=plan.model_dump_json(), prochaine=prochaine, essais=0))


def _traiter(ligne) -> None:
    plan, debut = Plan.model_validate_json(ligne.definition), maintenant()
    prevue = prochaine_date(plan, debut)
    with base().begin() as c:
        # L'heure suivante est réservée avant de commencer. Si un autre processus l'a déjà fait, on ne copie pas deux fois.
        reservee = c.execute(
            update(planification).where(planification.c.structure_id == ligne.structure_id, planification.c.prochaine == ligne.prochaine).values(prochaine=prevue)
        ).rowcount
    if not reservee or gestion.lire_suivi(ligne.structure_id).statut != "active":
        return
    try:
        with dans_espace(ligne.espace):
            bilan = synchroniser("complet" if plan.complet else "nouveautes", structure_id=ligne.structure_id)
        reussie, message = bilan["statut"] == "reussie", bilan["message"]
    except DejaEnCours:  # quelqu'un copie déjà à la main
        return
    except Exception as erreur:
        logging.getLogger(__name__).exception("Mise à jour automatique interrompue")
        reussie, message = False, f"Erreur inattendue ({type(erreur).__name__})."
    essais = 0 if reussie else ligne.essais + 1
    valeurs = {"essais": essais % MAX_ESSAIS}
    if not reussie and essais < MAX_ESSAIS:
        valeurs["prochaine"] = min(prevue, maintenant() + NOUVEL_ESSAI)
    with base().begin() as c:
        # Sans effet si l'utilisateur a changé ses réglages pendant la copie.
        c.execute(update(planification).where(planification.c.structure_id == ligne.structure_id, planification.c.prochaine == prevue).values(**valeurs))
    gestion.noter(ligne.structure_id, AUTEUR, "a mis les données à jour" if reussie else f"a échoué. {message}")


def passer() -> int:
    """Traite toutes les structures dont l'heure est arrivée. Renvoie leur nombre."""
    with base().connect() as c:
        attendues = c.execute(
            select(planification, structure.c.espace).join(structure, structure.c.id == planification.c.structure_id)
            .where(planification.c.prochaine <= maintenant()).order_by(planification.c.prochaine)
        ).all()
    for ligne in attendues:
        try:
            _traiter(ligne)
        except Exception:  # une structure en échec ne bloque pas les autres
            logging.getLogger(__name__).exception("Planification en échec")
    return len(attendues)


def demarrer() -> threading.Event:
    """Lance la surveillance en arrière-plan. Elle s'arrête avec DataHub."""
    arret = threading.Event()

    def surveiller():
        while not arret.wait(INTERVALLE):
            try:
                passer()
            except Exception:  # base injoignable un moment : on réessaie au tour suivant
                logging.getLogger(__name__).exception("Surveillance des mises à jour en échec")

    threading.Thread(target=surveiller, daemon=True, name="planification").start()
    return arret
