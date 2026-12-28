"""Tables de l'entrepôt : dimensions, faits et journal des synchronisations."""

from sqlalchemy import BigInteger, Column, Date, DateTime, Integer, MetaData, Numeric, String, Table, Text

# Les tables de ce groupe sont reconstruites à chaque synchronisation.
metier = MetaData()

dim_date = Table(
    "dim_date", metier,
    Column("id_date", Integer, primary_key=True, autoincrement=False),  # 20250131
    Column("jour", Date, nullable=False),
    Column("annee", Integer, nullable=False),
    Column("trimestre", Integer, nullable=False),
    Column("mois", String(7), nullable=False),  # 2025-01
    Column("jour_semaine", Integer, nullable=False),  # 1 = lundi
)
dim_client = Table(
    "dim_client", metier,
    Column("id_client", Integer, primary_key=True, autoincrement=False),  # 0 = client inconnu
    Column("cle_client", Text, nullable=False, unique=True),
    Column("ville", Text),
    Column("canaux", Text, nullable=False),
)
dim_produit = Table(
    "dim_produit", metier,
    Column("id_produit", Integer, primary_key=True, autoincrement=False),
    Column("reference", Text, nullable=False, unique=True),
    Column("nom", Text, nullable=False),
    Column("categorie", Text),
)
corr_client = Table(
    "corr_client", metier,
    Column("source", String(20), primary_key=True),
    Column("id_source", BigInteger, primary_key=True, autoincrement=False),
    Column("cle_client", Text, nullable=False),
    Column("ville", Text),
)
fait_ventes = Table(
    "fait_ventes", metier,
    Column("id_vente", String(60), primary_key=True),
    Column("id_date", Integer, nullable=False, index=True),
    Column("id_client", Integer, nullable=False, index=True),
    Column("id_produit", Integer, nullable=False, index=True),
    Column("canal", String(20), nullable=False),
    Column("quantite", Integer, nullable=False),
    Column("montant", Numeric(14, 2), nullable=False),
)
fait_objectifs = Table(
    "fait_objectifs", metier,
    Column("mois", String(7), primary_key=True),
    Column("objectif", Numeric(14, 2), nullable=False),
)

technique = MetaData()

journal = Table(
    "journal_sync", technique,
    Column("id", Integer, primary_key=True),
    Column("debut", DateTime, nullable=False),  # UTC
    Column("fin", DateTime),
    Column("mode", String(12), nullable=False),
    Column("statut", String(12), nullable=False),  # en_cours, reussie, echouee, interrompue
    Column("message", Text),
    Column("detail", Text),  # JSON : lignes lues par table
)
