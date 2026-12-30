"""Tables techniques de DataHub. Les données sont dans bronze_* (copies), silver_* (nettoyées) et gold_* (résumées)."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, LargeBinary, MetaData, String, Table, Text

technique = MetaData()

journal = Table(
    "journal_sync", technique,
    Column("id", Integer, primary_key=True),
    Column("debut", DateTime, nullable=False),  # UTC
    Column("fin", DateTime),
    Column("mode", String(12), nullable=False),  # nouveautes, complet, construction
    Column("statut", String(12), nullable=False),  # en_cours, reussie, echouee, interrompue
    Column("message", Text),
    Column("detail", Text),  # JSON : {"lignes": {source: {table: n}}, "tables": {nom: {niveau, lignes, avertissements}}}
)
# Tables et colonnes choisies par l'utilisateur dans chaque source.
selection = Table(
    "selection_source", technique,
    Column("source", String(60), primary_key=True),
    Column("nom_table", String(200), primary_key=True),
    Column("definition", Text, nullable=False),  # JSON : voir selections.TableChoisie
)
# Réglages avec lesquels chaque table brute a été copiée : s'ils changent, elle est recopiée en entier.
copie = Table(
    "copie_brute", technique,
    Column("nom", String(63), primary_key=True),
    Column("signature", Text, nullable=False),
)
# Tables d'entrepôt décrites par l'utilisateur.
recette = Table(
    "recette", technique,
    Column("nom", String(50), primary_key=True),
    Column("definition", Text, nullable=False),  # JSON : voir EDA.Recette
)
# Sources ajoutées par l'utilisateur.
connexion = Table(
    "connexion", technique,
    Column("nom", String(60), primary_key=True),
    Column("definition", Text, nullable=False),  # JSON : libellé, connecteur et champs non secrets
    Column("secrets", Text, nullable=False),  # JSON chiffré avec CLE_SECRETS
)
# Réglages de l'assistant IA.
assistant = Table(
    "assistant", technique,
    Column("id", Integer, primary_key=True),
    Column("definition", Text, nullable=False),  # JSON : adresse et modèle
    Column("cle", Text, nullable=False),  # chiffrée avec CLE_SECRETS
)
# Fiches métier remplies par l'utilisateur : où se trouve chaque information.
modele_metier = Table(
    "modele_metier", technique,
    Column("fiche", String(40), primary_key=True),
    Column("definition", Text, nullable=False),  # JSON : voir metiers.OrigineFiche
)
# Fichiers envoyés depuis le navigateur. Ils sont dans l'entrepôt, donc jamais mélangés entre structures.
fichier = Table(
    "fichier", technique,
    Column("nom", String(150), primary_key=True),
    Column("taille", Integer, nullable=False),
    Column("empreinte", String(64), nullable=False),
    Column("ajoute_le", DateTime, nullable=False),  # UTC
    Column("contenu", LargeBinary, nullable=False),
)

# --- Comptes : rangés à part des entrepôts ----------------------------------------------------------

comptes = MetaData()

structure = Table(
    "structure", comptes,
    Column("id", String(12), primary_key=True),
    Column("espace", String(40), nullable=False, unique=True),  # entrepôt propre à la structure
    Column("nom", String(100), nullable=False),
    Column("secteur", String(40), nullable=False),
    Column("definition", Text, nullable=False),  # JSON : voir comptes.Structure
    Column("creee_le", DateTime, nullable=False),
)
utilisateur = Table(
    "utilisateur", comptes,
    Column("id", String(12), primary_key=True),
    Column("structure_id", String(12), ForeignKey("structure.id"), nullable=False),
    Column("nom", String(100), nullable=False),
    Column("email", String(200), nullable=False, unique=True),
    Column("mot_de_passe", String(200), nullable=False),  # empreinte scrypt
    Column("role", String(12), nullable=False),  # responsable, editeur, lecteur
    Column("version", Integer, nullable=False),  # augmente pour fermer les sessions ouvertes
    Column("cree_le", DateTime, nullable=False),
)
invitation = Table(
    "invitation", comptes,
    Column("id", String(12), primary_key=True),
    Column("empreinte", String(64), nullable=False, unique=True),  # le lien lui-même n'est pas gardé
    Column("structure_id", String(12), ForeignKey("structure.id"), nullable=False),
    Column("role", String(12), nullable=False),
    Column("pour", String(200), nullable=False),
    Column("expire_le", DateTime, nullable=False),
)
