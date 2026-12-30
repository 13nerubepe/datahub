"""Crée la configuration et de fausses sources pour essayer DataHub.

python -m app.demo               crée .env (s'il n'existe pas) et les sources de démonstration
python -m app.demo --nouveautes  ajoute des ventes, pour tester la copie des nouveautés
"""

import os
import random
import secrets
import sys
from datetime import datetime, timedelta

from cryptography.fernet import Fernet
from sqlalchemy import Column, DateTime, Engine, ForeignKey, Integer, MetaData, Numeric, String, Table, func, insert, select

from .config import RACINE, creer_moteur, variable
from .securite import en_ligne

boutique, magasin = MetaData(), MetaData()

clients = Table(
    "clients", boutique, Column("id", Integer, primary_key=True), Column("nom", String(80)), Column("email", String(120)),
    Column("telephone", String(20)), Column("ville", String(60)), Column("modifie_le", DateTime, index=True),
)
produits = Table(
    "produits", boutique, Column("id", Integer, primary_key=True), Column("sku", String(20)), Column("nom", String(80)),
    Column("categorie", String(40)), Column("prix", Numeric(10, 2)), Column("modifie_le", DateTime, index=True),
)
commandes = Table(
    "commandes", boutique, Column("id", Integer, primary_key=True), Column("client_id", Integer, ForeignKey("clients.id")),
    Column("statut", String(20)), Column("creee_le", DateTime), Column("modifie_le", DateTime, index=True),
)
lignes = Table(
    "lignes_commande", boutique, Column("id", Integer, primary_key=True), Column("commande_id", Integer, ForeignKey("commandes.id")),
    Column("produit_id", Integer, ForeignKey("produits.id")), Column("quantite", Integer), Column("prix_unitaire", Numeric(10, 2)),
)
cartes = Table(
    "porteurs_carte", magasin, Column("num_carte", Integer, primary_key=True), Column("nom_complet", String(80)),
    Column("mail", String(120)), Column("localite", String(60)),
)
articles = Table("articles", magasin, Column("code", String(20), primary_key=True), Column("designation", String(80)))
tickets = Table(
    "tickets", magasin, Column("id", Integer, primary_key=True), Column("date_vente", String(10)), Column("num_carte", Integer),
    Column("code_article", String(20)), Column("qte", Integer), Column("total_centimes", Integer),
)

CATALOGUE = [
    ("LIV-001", "Roman policier", "Livres", 8.90), ("LIV-002", "Atlas illustré", "Livres", 34.50), ("LIV-003", "Livre de cuisine", "Livres", 24.90),
    ("JEU-001", "Puzzle 1000 pièces", "Jeux", 15.90), ("JEU-002", "Jeu de stratégie", "Jeux", 42.00), ("JEU-003", "Cartes à jouer", "Jeux", 5.50),
    ("MAI-001", "Lampe de bureau", "Maison", 39.90), ("MAI-002", "Mug en grès", "Maison", 12.00), ("MAI-003", "Plaid en laine", "Maison", 59.00),
]
VILLES = ["Paris", "Lyon", "Lille", "Nantes", "Marseille"]


def creer_env() -> None:
    env = RACINE / ".env"
    if env.exists() or en_ligne():
        return
    modele = (RACINE / ".env.example").read_text(encoding="utf-8")
    modele = modele.replace("CLE_PSEUDO=", f"CLE_PSEUDO={secrets.token_hex(32)}")
    env.write_text(modele.replace("CLE_SECRETS=", f"CLE_SECRETS={Fernet.generate_key().decode()}"), encoding="utf-8")
    print("Fichier .env créé.")


def moteur_demo(nom: str) -> Engine:
    adresse = variable(nom)
    # Garde-fou : ce script efface et recrée des tables, il ne doit jamais toucher une vraie base.
    if not adresse.startswith("sqlite") and os.environ.get("DATAHUB_TEST") != "1":
        sys.exit(f"{nom} ne désigne pas une base de démonstration SQLite : rien n'a été modifié.")
    return creer_moteur(adresse)


def ajouter_ventes(b: Engine, m: Engine, debut: datetime, jours: int, commandes_par_jour: int, tickets_par_jour: int, alea: random.Random) -> None:
    with b.begin() as cb, m.begin() as cm:
        id_commande = cb.scalar(select(func.max(commandes.c.id))) or 0
        id_ligne = cb.scalar(select(func.max(lignes.c.id))) or 0
        id_ticket = cm.scalar(select(func.max(tickets.c.id))) or 0
        nb_clients, nb_cartes = cb.scalar(select(func.count()).select_from(clients)), cm.scalar(select(func.count()).select_from(cartes))
        lot_commandes, lot_lignes, lot_tickets = [], [], []
        for jour in (debut + timedelta(n) for n in range(jours)):
            fin_annee = 2 if jour.month in (11, 12) else 1
            for _ in range(alea.randint(1, commandes_par_jour * fin_annee)):
                id_commande += 1
                quand = jour.replace(hour=alea.randint(8, 22), minute=alea.randint(0, 59), second=0, microsecond=0)
                statut = alea.choices(["livree", "payee", "annulee"], [80, 12, 8])[0]
                lot_commandes.append({"id": id_commande, "client_id": alea.randint(1, nb_clients), "statut": statut, "creee_le": quand, "modifie_le": quand})
                for produit in alea.sample(range(len(CATALOGUE)), alea.randint(1, 3)):
                    id_ligne += 1
                    lot_lignes.append({"id": id_ligne, "commande_id": id_commande, "produit_id": produit + 1, "quantite": alea.randint(1, 3), "prix_unitaire": CATALOGUE[produit][3]})
            for _ in range(alea.randint(1, tickets_par_jour * fin_annee)):
                id_ticket += 1
                sku, _, _, prix = alea.choice(CATALOGUE)
                quantite = alea.randint(1, 3)
                lot_tickets.append({
                    "id": id_ticket, "date_vente": jour.strftime("%d/%m/%Y"), "num_carte": alea.choice([None, alea.randint(1, nb_cartes)]),
                    "code_article": sku.replace("-", "").lower(), "qte": quantite, "total_centimes": round(quantite * prix * 100),
                })
        cb.execute(insert(commandes), lot_commandes)
        cb.execute(insert(lignes), lot_lignes)
        cm.execute(insert(tickets), lot_tickets)
    print(f"{len(lot_commandes)} commandes et {len(lot_tickets)} tickets ajoutés.")


def creer_sources(b: Engine, m: Engine) -> None:
    alea = random.Random(2026)
    aujourdhui = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    debut = datetime(aujourdhui.year - 1, 1, 1)
    for moteur, tables in ((b, boutique), (m, magasin)):
        tables.drop_all(moteur)
        tables.create_all(moteur)
    with b.begin() as connexion:
        connexion.execute(insert(clients), [
            {"id": i, "nom": f"Client {i}", "email": f"client{i}@example.com", "telephone": f"06000000{i:02d}", "ville": alea.choice(VILLES), "modifie_le": debut}
            for i in range(1, 81)
        ])
        connexion.execute(insert(produits), [
            {"id": i, "sku": sku, "nom": nom, "categorie": categorie, "prix": prix, "modifie_le": debut}
            for i, (sku, nom, categorie, prix) in enumerate(CATALOGUE, 1)
        ])
    with m.begin() as connexion:
        # Les cartes 1 à 30 appartiennent à des clients de la boutique, avec un email saisi en majuscules.
        connexion.execute(insert(cartes), [
            {"num_carte": i, "nom_complet": f"Porteur {i}", "mail": f"CLIENT{i}@EXAMPLE.COM" if i <= 30 else f"carte{i}@example.com", "localite": alea.choice(VILLES)}
            for i in range(1, 61)
        ])
        connexion.execute(insert(articles), [{"code": sku.replace("-", "").lower(), "designation": nom.upper()} for sku, nom, _, _ in CATALOGUE])
    ajouter_ventes(b, m, debut, (aujourdhui - debut).days, 4, 6, alea)

    mois = [f"{annee}-{n:02d}" for annee in (debut.year, aujourdhui.year) for n in range(1, 13) if (annee, n) <= (aujourdhui.year, aujourdhui.month)]
    texte = "mois;objectif\n" + "".join(f"{m};{'21 000,00' if m[-2:] in ('11', '12') else '13 000,00'}\n" for m in mois)
    (RACINE / "data" / "objectifs.csv").write_text(texte, encoding="utf-8")


if __name__ == "__main__":
    creer_env()
    from dotenv import load_dotenv

    load_dotenv(RACINE / ".env")
    (RACINE / "data").mkdir(exist_ok=True)
    base_boutique, base_magasin = moteur_demo("SOURCE_BOUTIQUE_URL"), moteur_demo("SOURCE_MAGASIN_URL")
    if "--nouveautes" in sys.argv[1:]:
        ajouter_ventes(base_boutique, base_magasin, datetime.now(), 1, 8, 12, random.Random())
    else:
        creer_sources(base_boutique, base_magasin)
        print("Sources de démonstration prêtes. Étape suivante : python -m app")
