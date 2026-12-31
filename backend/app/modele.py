"""Tables techniques de DataHub. Les données sont dans bronze_* (copies), silver_* (nettoyées) et gold_* (résumées)."""

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, LargeBinary, MetaData, String, Table, Text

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
# Sources de sources.yml que la structure ne veut plus voir.
source_retiree = Table(
    "source_retiree", technique,
    Column("nom", String(60), primary_key=True),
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
# Forme de graphique choisie par la structure pour une table, à la place de la forme conseillée.
forme = Table(
    "forme_graphique", technique,
    Column("nom", String(63), primary_key=True),
    Column("forme", String(30), nullable=False),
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

# Tableau de décision.
objectif = Table(
    "objectif", technique,
    Column("cle", String(100), primary_key=True),  # fiche/mesure
    Column("valeur", Float, nullable=False),  # par mois
)
decision = Table(
    "decision", technique,
    Column("id", String(12), primary_key=True),
    Column("sujet", String(200), nullable=False),
    Column("texte", Text, nullable=False),
    Column("responsable", String(100), nullable=False),
    Column("echeance", String(10), nullable=False),
    Column("statut", String(12), nullable=False),
    Column("point", String(120), nullable=False),
    Column("auteur", String(100), nullable=False),
    Column("creee_le", DateTime, nullable=False),  # UTC
    Column("depart", Float),  # valeur du point le jour de la décision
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
# Suivi d'une structure par le concepteur. Sans ligne ici, la structure est active et sans offre.
gestion = Table(
    "gestion", comptes,
    Column("structure_id", String(12), ForeignKey("structure.id"), primary_key=True),
    Column("statut", String(12), nullable=False),  # active, en_attente, suspendue
    Column("motif", Text, nullable=False),  # montré à la structure
    Column("offre", String(60), nullable=False),
    Column("echeance", String(10), nullable=False),  # AAAA-MM-JJ, ou vide
    Column("note", Text, nullable=False),  # visible du concepteur seulement
)
# Sans ligne ici, le compte est actif et ne s'est pas encore connecté depuis l'ajout de cette table.
acces = Table(
    "acces", comptes,
    Column("utilisateur_id", String(12), ForeignKey("utilisateur.id"), primary_key=True),
    Column("bloque", Boolean, nullable=False),
    Column("derniere_connexion", DateTime),
)
# Liens pour choisir un nouveau mot de passe.
reinitialisation = Table(
    "reinitialisation", comptes,
    Column("empreinte", String(64), primary_key=True),
    Column("utilisateur_id", String(12), ForeignKey("utilisateur.id"), nullable=False),
    Column("expire_le", DateTime, nullable=False),
)
activite = Table(
    "activite", comptes,
    Column("id", Integer, primary_key=True),
    Column("structure_id", String(12), nullable=False, index=True),  # « plateforme » : action du concepteur
    Column("quand", DateTime, nullable=False),
    Column("auteur", String(100), nullable=False),
    Column("action", Text, nullable=False),
)
concepteur = Table(
    "concepteur", comptes,
    Column("id", String(12), primary_key=True),
    Column("nom", String(100), nullable=False),
    Column("email", String(200), nullable=False, unique=True),
    Column("mot_de_passe", String(200), nullable=False),
    Column("version", Integer, nullable=False),
)
reglage = Table(
    "reglage", comptes,
    Column("id", Integer, primary_key=True),
    Column("definition", Text, nullable=False),  # JSON : voir gestion.Reglages
)
# Mise à jour automatique. Pas de ligne : la structure copie seulement à la main.
planification = Table(
    "planification", comptes,
    Column("structure_id", String(12), ForeignKey("structure.id"), primary_key=True),
    Column("definition", Text, nullable=False),  # JSON : voir planification.Plan
    Column("prochaine", DateTime, nullable=False, index=True),  # UTC
    Column("essais", Integer, nullable=False),  # échecs de suite
)
# Liens de lecture pour Power BI, Excel ou Google Sheets.
lien_externe = Table(
    "lien_externe", comptes,
    Column("id", String(12), primary_key=True),
    Column("structure_id", String(12), ForeignKey("structure.id"), nullable=False),
    Column("empreinte", String(64), nullable=False, unique=True),
    Column("nom", String(60), nullable=False),
    Column("detail", Boolean, nullable=False),  # vrai : aussi les tables Silver, ligne par ligne
    Column("cree_le", DateTime, nullable=False),
    Column("dernier_usage", DateTime),
)
