"""Reconstruction du modèle en étoile à partir de la zone brute, puis contrôles qualité."""

import re
from datetime import date, timedelta

from sqlalchemy import Connection, func, insert, select

from .config import RACINE, ConfigError
from .modele import dim_date, fait_ventes, metier


def lire_sql(fichier: str) -> list[tuple[str, str]]:
    """Découpe un fichier SQL en couples (dernier commentaire, requête)."""
    resultat = []
    for bloc in (RACINE / "transform" / fichier).read_text(encoding="utf-8").split(";\n"):
        commentaires = re.findall(r"^--\s*(.*)$", bloc, flags=re.M)
        requete = re.sub(r"^--.*$", "", bloc, flags=re.M).strip().rstrip(";")
        if requete:
            resultat.append((commentaires[-1] if commentaires else "", requete))
    return resultat


def transformer(dwh: Connection) -> None:
    metier.create_all(dwh)
    for table in reversed(metier.sorted_tables):
        dwh.execute(table.delete())
    for _, requete in lire_sql("entrepot.sql"):
        dwh.exec_driver_sql(requete)
    _remplir_calendrier(dwh)

    for libelle, requete in lire_sql("controles.sql"):
        anomalies = dwh.exec_driver_sql(requete).scalar()
        if anomalies:
            raise ConfigError(f"Contrôle qualité échoué ({abs(anomalies)} anomalies) : {libelle}.")


def _remplir_calendrier(dwh: Connection) -> None:
    premier, dernier = dwh.execute(select(func.min(fait_ventes.c.id_date), func.max(fait_ventes.c.id_date))).one()
    if premier is None:
        return
    debut, fin = date(premier // 10000, 1, 1), date(dernier // 10000, 12, 31)
    if (fin - debut).days > 366 * 100:
        raise ConfigError("Les dates de vente s'étendent sur plus d'un siècle : une source contient sans doute une date erronée.")
    jours = (debut + timedelta(n) for n in range((fin - debut).days + 1))
    dwh.execute(insert(dim_date), [
        {
            "id_date": int(j.strftime("%Y%m%d")), "jour": j, "annee": j.year, "trimestre": (j.month + 2) // 3,
            "mois": j.strftime("%Y-%m"), "jour_semaine": j.isoweekday(),
        }
        for j in jours
    ])
