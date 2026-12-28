"""API de DataHub. Lancement : python -m app"""

import json
import threading
from datetime import UTC

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import OperationalError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import ConfigError, entrepot, lire_sources, message_sur
from .modele import dim_client, dim_date, dim_produit, fait_objectifs, fait_ventes, journal
from .sync import DejaEnCours, prendre_verrou, synchroniser

app = FastAPI(title="DataHub", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
# L'API n'a pas encore de connexion utilisateur : elle ne répond que sur la machine locale.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.exception_handler(ConfigError)
@app.exception_handler(OperationalError)
def erreur_config(_, erreur: Exception):
    return JSONResponse({"detail": message_sur(erreur)}, status_code=503)


@app.get("/api/sources")
def sources():
    return [
        {
            "nom": s["nom"], "libelle": s["libelle"], "type": s["type"],
            "tables": [
                {"nom": t["nom"], "increment": bool(t.get("curseur")), "masquees": t.get("masquer", []), "exclues": t.get("exclure", [])}
                for t in s.get("tables", [{**s, "curseur": None}])
            ],
        }
        for s in lire_sources()
    ]


@app.get("/api/syncs")
def syncs():
    dwh = entrepot()
    if not inspect(dwh).has_table(journal.name):
        return []
    with dwh.connect() as connexion:
        lignes = connexion.execute(select(journal).order_by(journal.c.id.desc()).limit(20)).mappings().all()
    return [
        {
            **ligne,
            "debut": ligne["debut"].replace(tzinfo=UTC),
            "fin": ligne["fin"] and ligne["fin"].replace(tzinfo=UTC),
            "detail": json.loads(ligne["detail"] or "{}"),
        }
        for ligne in lignes
    ]


# L'en-tête obligatoire empêche un autre site ouvert dans le navigateur de déclencher une synchronisation.
@app.post("/api/syncs", status_code=202)
def lancer(complet: bool = False, x_datahub: str = Header()):
    entrepot()
    try:
        verrou = prendre_verrou()
    except DejaEnCours as erreur:
        raise HTTPException(409, str(erreur)) from erreur
    threading.Thread(target=synchroniser, args=(complet, verrou)).start()
    return {"statut": "en_cours"}


@app.get("/api/entrepot")
def resume():
    dwh = entrepot()
    if not inspect(dwh).has_table(fait_ventes.name):
        return None
    montant = func.sum(fait_ventes.c.montant)
    with dwh.connect() as connexion:
        total, ventes = connexion.execute(select(montant, func.count())).one()
        if not ventes:
            return None
        clients = select(func.count()).select_from(dim_client).where(dim_client.c.id_client != 0)
        par_mois = connexion.execute(
            select(dim_date.c.mois, fait_ventes.c.canal, montant)
            .join(dim_date, dim_date.c.id_date == fait_ventes.c.id_date)
            .group_by(dim_date.c.mois, fait_ventes.c.canal)
        ).all()
        objectifs = {m: float(o) for m, o in connexion.execute(select(fait_objectifs.c.mois, fait_objectifs.c.objectif))}
        produits = connexion.execute(
            select(dim_produit.c.nom, dim_produit.c.categorie, func.sum(fait_ventes.c.quantite), montant)
            .join(dim_produit, dim_produit.c.id_produit == fait_ventes.c.id_produit)
            .group_by(dim_produit.c.id_produit, dim_produit.c.nom, dim_produit.c.categorie)
            .order_by(montant.desc()).limit(10)
        ).all()
        mois = sorted({m for m, _, _ in par_mois} | set(objectifs))
        valeurs = {(m, c): float(v) for m, c, v in par_mois}
        return {
            "chiffre_affaires": float(total),
            "ventes": ventes,
            "clients": connexion.scalar(clients),
            "clients_communs": connexion.scalar(clients.where(dim_client.c.canaux == "boutique et magasin")),
            "mois": [
                {"mois": m, "boutique": valeurs.get((m, "boutique"), 0), "magasin": valeurs.get((m, "magasin"), 0), "objectif": objectifs.get(m)}
                for m in mois
            ],
            "produits": [{"nom": n, "categorie": c, "quantite": q, "montant": float(v)} for n, c, q, v in produits],
        }
