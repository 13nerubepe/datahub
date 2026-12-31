"""Sources ajoutées par l'utilisateur : connecteurs disponibles, coordonnées et mots de passe chiffrés."""

import hashlib
import json
import re
import threading
import time
import unicodedata

from cryptography.fernet import InvalidToken
from pydantic import BaseModel, Field
from sqlalchemy import Connection, delete, insert, select
from sqlalchemy.engine import URL

from . import web
from .config import PRINCIPAL, ConfigError, coffre, espace_actif, message_sur, sources_fixes
from .extraction import lister_tables
from .modele import connexion, fichier, selection, source_retiree
from .securite import en_ligne, exiger_adresse_publique


def _champ(nom, libelle, type="texte", obligatoire=True, defaut=None, aide=None, options=None, si=None) -> dict:
    """options : choix possibles. si : le champ n'apparaît que pour ces valeurs d'authentification."""
    return {"nom": nom, "libelle": libelle, "type": type, "obligatoire": obligatoire, "defaut": defaut, "aide": aide, "options": options, "si": si}


def _serveur(port: int, aide_schema: str | None) -> list[dict]:
    champs = [
        _champ("hote", "Adresse du serveur", aide="Par exemple localhost, 192.168.1.20 ou mabase.abc123.eu-west-3.rds.amazonaws.com"),
        _champ("port", "Port", "nombre", defaut=port),
        _champ("base", "Nom de la base"),
        _champ("utilisateur", "Utilisateur", aide="De préférence un compte en lecture seule"),
        _champ("mot_de_passe", "Mot de passe", "secret", obligatoire=False),
    ]
    if aide_schema:
        champs.append(_champ("schema", "Schéma", obligatoire=False, aide=aide_schema))
    return [*champs, _champ("ssl", "Exiger une connexion chiffrée (SSL)", "booleen", obligatoire=False, defaut=False, aide="Recommandé si le serveur n'est pas sur votre PC")]


CONNECTEURS = [
    {"type": "postgresql", "libelle": "PostgreSQL", "aide": "Sur votre PC, un serveur, AWS RDS ou Aurora", "champs": _serveur(5432, "Vide : schéma public")},
    {"type": "mysql", "libelle": "MySQL ou MariaDB", "aide": "Sur votre PC, un serveur, AWS RDS ou Aurora", "champs": _serveur(3306, None)},
    {"type": "sqlserver", "libelle": "SQL Server", "aide": "Sur votre PC, un serveur, Azure SQL ou AWS RDS", "champs": _serveur(1433, "Vide : schéma par défaut du compte, souvent dbo")},
    {
        "type": "s3", "libelle": "AWS S3", "aide": "Fichiers CSV, Excel, Parquet et JSON, aussi pour un stockage compatible S3",
        "champs": [
            _champ("bucket", "Nom du bucket"),
            _champ("region", "Région", defaut="eu-west-3"),
            _champ("dossier", "Dossier", obligatoire=False, aide="Vide : tout le bucket"),
            _champ("cle_acces", "Identifiant de clé d'accès", aide="D'un utilisateur IAM limité à la lecture de ce bucket"),
            _champ("cle_secrete", "Clé d'accès secrète", "secret"),
            _champ("serveur", "Adresse du service", obligatoire=False, aide="Seulement pour un service autre qu'AWS, par exemple MinIO ou OVHcloud"),
        ],
    },
    {
        "type": "web", "libelle": "Portail web ou API", "aide": "Un ou plusieurs liens vers des fichiers ou des API, publics ou protégés par une clé",
        "champs": [
            _champ(
                "adresses", "Adresses, une par ligne", "multiligne",
                aide="Lien de téléchargement (CSV, Excel, Parquet, JSON), adresse d'API ou lien Google Sheets partagé. Pour choisir le nom : ventes = https://…",
            ),
            _champ("authentification", "Accès", "choix", defaut="aucune", options=[
                {"valeur": "aucune", "libelle": "Public, sans clé"},
                {"valeur": "jeton", "libelle": "Jeton (Bearer)"},
                {"valeur": "entete", "libelle": "Clé d'API dans un en-tête"},
                {"valeur": "parametre", "libelle": "Clé d'API dans l'adresse"},
                {"valeur": "identifiants", "libelle": "Utilisateur et mot de passe"},
            ]),
            _champ("nom_cle", "Nom de la clé", aide="Donné par la documentation du portail, par exemple X-API-Key ou api_key", si=["entete", "parametre"]),
            _champ("utilisateur", "Utilisateur", si=["identifiants"]),
            _champ("cle", "Clé, jeton ou mot de passe", "secret", si=["jeton", "entete", "parametre", "identifiants"]),
            _champ("emplacement", "Emplacement des lignes dans le JSON", obligatoire=False, aide="Vide : trouvé automatiquement. Par exemple data.items"),
        ],
    },
    {
        "type": "dossier", "libelle": "Dossier de fichiers", "aide": "Fichiers CSV, Excel, Parquet et JSON de cet ordinateur",
        "champs": [_champ("chemin", "Chemin du dossier", aide="Par exemple C:\\Users\\moi\\Documents\\exports. Les sous-dossiers sont inclus.")],
    },
]
PAR_TYPE = {c["type"]: c for c in CONNECTEURS}
PILOTES = {"postgresql": "postgresql+psycopg", "mysql": "mysql+pymysql", "sqlserver": "mssql+pymssql"}


class Saisie(BaseModel):
    libelle: str = Field(min_length=1, max_length=60)
    connecteur: str
    champs: dict[str, str | int | bool | None]


def _nettoyer(saisie: Saisie, ancienne: dict | None) -> dict:
    """Vérifie les champs saisis et reprend le mot de passe enregistré si l'utilisateur ne l'a pas ressaisi."""
    connecteur = PAR_TYPE.get(saisie.connecteur)
    if connecteur is None:
        raise ConfigError("Ce type de source n'existe pas.")
    if saisie.connecteur == "dossier" and en_ligne():
        raise ConfigError("En ligne, DataHub ne peut pas lire un dossier de votre ordinateur. Utilisez S3 ou un lien web.")
    if ancienne and ancienne["connecteur"] != saisie.connecteur:
        raise ConfigError("Le type d'une source ne peut pas changer. Ajoutez plutôt une nouvelle source.")
    propres = {}
    for champ in connecteur["champs"]:
        valeur = saisie.champs.get(champ["nom"])
        if isinstance(valeur, str) and champ["type"] != "secret":
            valeur = valeur.strip()
        if champ["si"] and saisie.champs.get("authentification") not in champ["si"]:
            valeur = None
        propres[champ["nom"]] = None if valeur == "" else valeur
    secrets = [c["nom"] for c in connecteur["champs"] if c["type"] == "secret"]
    if ancienne:
        # Le mot de passe enregistré n'est jamais envoyé à un autre serveur que celui pour lequel il a été saisi.
        inchangee = all(propres[n] == ancienne["champs"].get(n) for n in propres if n in ("hote", "port", "utilisateur", "ssl", "cle_acces", "serveur", "authentification", "nom_cle"))
        if inchangee and saisie.connecteur == "web":
            inchangee = web.hotes(propres["adresses"] or "") <= web.hotes(ancienne["champs"]["adresses"])
        for nom in secrets:
            attendu = next(c for c in connecteur["champs"] if c["nom"] == nom)["si"]
            if attendu and propres["authentification"] not in attendu:
                continue
            if propres[nom] is None and ancienne["champs"].get(nom):
                if not inchangee:
                    raise ConfigError("Les coordonnées ont changé : saisissez de nouveau le mot de passe ou la clé secrète.")
                propres[nom] = ancienne["champs"][nom]
    for champ in connecteur["champs"]:
        valeur = propres[champ["nom"]]
        if champ["si"] and propres.get("authentification") not in champ["si"]:
            continue
        if champ["type"] == "choix" and valeur not in [o["valeur"] for o in champ["options"]]:
            raise ConfigError(f"Choisissez une valeur pour « {champ['libelle']} ».")
        if champ["obligatoire"] and valeur is None:
            raise ConfigError(f"Remplissez le champ « {champ['libelle']} ».")
        if champ["type"] == "nombre" and valeur is not None and not (str(valeur).isdigit() and 0 < int(valeur) < 65536):
            raise ConfigError(f"Le champ « {champ['libelle']} » doit être un nombre entre 1 et 65535.")
        if champ["type"] == "nombre" and valeur is not None:
            propres[champ["nom"]] = int(valeur)
    if saisie.connecteur == "web":
        web.lire_adresses(propres["adresses"])
        if propres["nom_cle"] and not re.fullmatch(r"[A-Za-z0-9_-]{1,60}", propres["nom_cle"]):
            raise ConfigError("Le nom de la clé ne peut contenir que des lettres, des chiffres, - et _.")
        if propres["cle"]:
            web.verifier_chiffrement(propres["adresses"])
    if propres.get("serveur") and not re.match(r"https?://", propres["serveur"]):
        raise ConfigError("L'adresse du service doit commencer par https://")
    return propres


def en_source(nom: str, libelle: str, connecteur: str, champs: dict) -> dict:
    """Traduit des coordonnées en source lisible par le module d'extraction."""
    source = {"nom": nom, "libelle": libelle, "connecteur": connecteur, "modifiable": True}
    if connecteur not in PILOTES:
        return {**source, **champs, "nom": nom, "type": connecteur}
    options = {}
    if champs.get("ssl"):
        # Échanges chiffrés. Le certificat du serveur n'est pas vérifié.
        options = {
            "postgresql": {"sslmode": "require"},
            "mysql": {"ssl": {"check_hostname": False, "verify_mode": False}},
            "sqlserver": {"encryption": "require"},
        }[connecteur]
    url = URL.create(PILOTES[connecteur], champs["utilisateur"], champs.get("mot_de_passe"), champs["hote"], champs["port"], champs["base"])
    return {**source, "type": "base", "url": url, "options": options, "schema": champs.get("schema")}


def expliquer(erreur: Exception, secrets: list[str] | None = None) -> str:
    """Message en français pour les erreurs de connexion courantes, sans aucun mot de passe."""
    message = message_sur(erreur)
    if isinstance(erreur, ConfigError):
        return message
    for secret in secrets or []:
        message = message.replace(secret, "***")
    causes = [
        (r"password authentication|access denied|login failed|authentication failed|SignatureDoesNotMatch|InvalidAccessKeyId|\b1045\b", "Identifiant ou mot de passe refusé."),
        (r"AccessDenied|\b403\b|permission denied|command denied", "Ce compte n'a pas le droit de lire ces données."),
        (r"NoSuchBucket", "Ce bucket n'existe pas."),
        (r"database .* does not exist|unknown database|cannot open database", "Cette base n'existe pas sur le serveur, ou le compte n'y a pas accès."),
        (r"resolve|getaddrinfo|name or service|nodename", "Adresse du serveur introuvable. Vérifiez qu'elle est bien écrite."),
        (r"lost connection|server has gone away|connection reset", "Le serveur a coupé la connexion. Votre réseau ou un pare-feu bloque peut-être ce port."),
        (r"refused|refusé", "Le serveur refuse la connexion. Vérifiez le port et que la base est démarrée."),
        (r"time(d)? ?out|unreachable|EndpointConnection|can't connect|connection failed|unable to connect", "Le serveur ne répond pas. Vérifiez l'adresse, le port, le pare-feu ou le groupe de sécurité AWS."),
        (r"\bssl\b|\btls\b", "Le serveur n'accepte pas la connexion chiffrée demandée, ou l'exige."),
    ]
    entier = f"{erreur} {message}"
    explication = next((texte for motif, texte in causes if re.search(motif, entier, flags=re.I)), None)
    return f"{explication} (Détail : {message})" if explication else message


def essayer(source: dict, secrets: list[str]) -> tuple[list[dict], list[str]]:
    try:
        tables, remarques = lister_tables(source)
    except Exception as erreur:
        raise ConfigError(expliquer(erreur, secrets)) from erreur
    if not tables and remarques:
        raise ConfigError(" ".join(remarques[:3]))
    if not tables:
        raise ConfigError("La connexion fonctionne, mais aucune table ou aucun fichier lisible n'a été trouvé.")
    return tables, remarques


# --- Enregistrement -------------------------------------------------------------------------------


def lire_connexions(dwh: Connection) -> list[dict]:
    """Connexions enregistrées, mots de passe compris : à ne jamais renvoyer telles quelles à l'interface."""
    resultat = []
    for ligne in dwh.execute(select(connexion).order_by(connexion.c.nom)):
        definition = json.loads(ligne.definition)
        try:
            secrets, perdu = json.loads(coffre().decrypt(ligne.secrets.encode())), False
        except (InvalidToken, ValueError):
            secrets, perdu = {}, True
        resultat.append({**definition, "nom": ligne.nom, "champs": {**definition["champs"], **secrets}, "perdu": perdu})
    return resultat


def secrets_de(connecteur: str, champs: dict) -> dict[str, str]:
    return {c["nom"]: champs[c["nom"]] for c in PAR_TYPE[connecteur]["champs"] if c["type"] == "secret" and champs.get(c["nom"])}


def preparer(saisie: Saisie, nom: str | None, dwh: Connection) -> tuple[str, dict]:
    """Nom interne et champs vérifiés d'une source nouvelle (nom absent) ou modifiée."""
    connexions = {c["nom"]: c for c in lire_connexions(dwh)}
    if nom is not None:
        if nom not in connexions:
            raise ConfigError("Cette source n'existe pas ou se règle dans le fichier sources.yml.")
        return nom, _nettoyer(saisie, connexions[nom])
    pris = {"silver", "gold", "fichiers", *(s["nom"] for s in sources_fixes()), *connexions}
    sans_accents = unicodedata.normalize("NFKD", saisie.libelle).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "_", sans_accents).strip("_")[:25].strip("_")
    base = base if re.match(r"[a-z]", base) else f"source_{base}".strip("_")
    nom, n = base, 2
    while nom in pris:
        nom, n = f"{base}_{n}", n + 1
    return nom, _nettoyer(saisie, None)


def enregistrer_connexion(nom: str, saisie: Saisie, champs: dict, dwh: Connection) -> None:
    secrets = secrets_de(saisie.connecteur, champs)
    definition = {"libelle": saisie.libelle.strip(), "connecteur": saisie.connecteur, "champs": {k: v for k, v in champs.items() if k not in secrets}}
    dwh.execute(delete(connexion).where(connexion.c.nom == nom))
    dwh.execute(insert(connexion).values(nom=nom, definition=json.dumps(definition), secrets=coffre().encrypt(json.dumps(secrets).encode()).decode()))


def supprimer_connexion(nom: str, dwh: Connection) -> None:
    if not dwh.execute(delete(connexion).where(connexion.c.nom == nom)).rowcount:
        raise ConfigError("Cette source n'existe pas ou se règle dans le fichier sources.yml.")


def toutes_sources(dwh: Connection, exemple: bool = False) -> list[dict]:
    """Sources de la structure ouverte.

    Celles de sources.yml sont celles de l'ordinateur : seule la première structure les voit d'office.
    Les autres ne les voient que si elles ont chargé l'exemple.
    """
    choisies = set(dwh.scalars(select(selection.c.source).distinct()))
    retirees = set(dwh.scalars(select(source_retiree.c.nom)))
    d_office = espace_actif() == PRINCIPAL
    resultat = [{**s, "modifiable": False} for s in sources_fixes() if exemple or s["nom"] in choisies or (d_office and s["nom"] not in retirees)]
    if etat := [f"{l.nom}:{l.empreinte}" for l in dwh.execute(select(fichier.c.nom, fichier.c.empreinte).order_by(fichier.c.nom))]:
        resultat.append({"nom": "fichiers", "libelle": "Fichiers envoyés", "type": "envoi", "modifiable": False, "espace": espace_actif(), "etat": etat})
    for c in lire_connexions(dwh):
        source = en_source(c["nom"], c["libelle"], c["connecteur"], c["champs"])
        if c["perdu"]:
            source["url_env"], source["perdu"] = None, True
        resultat.append(source)
    return resultat


# --- Structure des sources, gardée quelques minutes pour ne pas interroger la production à chaque page ---

DUREE, DUREE_ERREUR = 300, 20
_memoire: dict[str, tuple[float, tuple]] = {}  # clé : empreinte de toutes les coordonnées, donc jamais partagée par erreur
_acces = threading.Lock()


def structure(source: dict, actualiser: bool = False) -> tuple[list[dict], list[str], str | None]:
    """Tables, remarques et message d'erreur éventuel."""
    if source.get("perdu"):
        return [], [], "Le mot de passe enregistré n'est plus lisible, car la clé CLE_SECRETS a changé. Modifiez la source pour le saisir de nouveau."
    complet = repr({k: v.render_as_string(hide_password=False) if isinstance(v, URL) else v for k, v in source.items()})
    signature = hashlib.sha256(complet.encode()).hexdigest()
    with _acces:
        connue = _memoire.get(signature)
    if connue and not actualiser and time.monotonic() < connue[0]:
        return connue[1]
    try:
        tables, remarques = lister_tables(source)
        resultat, duree = (tables, remarques, None), DUREE
    except Exception as erreur:  # une source injoignable ne doit pas cacher les autres
        secrets = [v for v in (source.get("cle_secrete"), source.get("cle"), source["url"].password if source.get("url") else None) if v]
        resultat, duree = ([], [], expliquer(erreur, secrets)), DUREE_ERREUR
    with _acces:
        maintenant = time.monotonic()
        for ancienne in [k for k, v in _memoire.items() if v[0] < maintenant]:
            del _memoire[ancienne]
        _memoire[signature] = (maintenant + duree, resultat)
    return resultat
