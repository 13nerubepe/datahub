"""Sessions, droits de chaque rôle, et protection supplémentaire quand DataHub est en ligne."""

import hashlib
import hmac
import ipaddress
import os
import re
import socket
import time
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from .config import ConfigError, variable

DUREE_SESSION = 12 * 3600
COOKIE = "datahub_session"
# Adresses utilisables sans être connecté. Tout le reste de l'API demande une session.
LIBRES = {"/api/sante", "/api/session", "/api/secteurs", "/api/inscription"}
INVITATION = re.compile(r"/api/(invitations|liens)/[^/]+|/api/flux/[^/]+/[^/]+")
# Le concepteur a sa propre session, limitée à ces adresses : elle n'ouvre jamais les données d'une structure.
PLATEFORME = "/api/plateforme"
PLATEFORME_LIBRES = {f"{PLATEFORME}/session", f"{PLATEFORME}/installation"}
COOKIE_PLATEFORME = "datahub_plateforme"

EN_TETES = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; "
        "img-src 'self' data: blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
}


def en_ligne() -> bool:
    return os.environ.get("DATAHUB_EN_LIGNE", "").strip() == "1"


def inscriptions_ouvertes() -> bool:
    return os.environ.get("DATAHUB_INSCRIPTIONS", "1").strip() != "0"


def hotes_autorises() -> list[str]:
    if not en_ligne():
        return ["localhost", "127.0.0.1"]
    # Render indique lui-même le nom public du service.
    noms = f"{os.environ.get('RENDER_EXTERNAL_HOSTNAME', '')},{os.environ.get('DATAHUB_HOTES', '')}"
    return [n.strip() for n in noms.split(",") if n.strip()]


def verifier_configuration() -> None:
    """Refuse de démarrer en ligne si un réglage de sécurité manque."""
    if not en_ligne():
        return
    variable("CLE_PSEUDO")
    variable("CLE_SECRETS")
    if make_url(variable("DWH_URL")).get_backend_name() == "sqlite":
        raise ConfigError("En ligne, DWH_URL doit désigner une base PostgreSQL : un fichier SQLite serait effacé à chaque redémarrage.")
    if not hotes_autorises():
        raise ConfigError("Indiquez le nom public du site dans DATAHUB_HOTES.")


# --- Session --------------------------------------------------------------------------------------


def _signature(contenu: str) -> str:
    cle = hashlib.sha256(f"session|{variable('CLE_SECRETS')}".encode()).digest()
    return hmac.new(cle, contenu.encode(), hashlib.sha256).hexdigest()


def creer_session(identifiant: str, version: int) -> str:
    contenu = f"{identifiant}.{version}.{int(time.time()) + DUREE_SESSION}"
    return f"{contenu}.{_signature(contenu)}"


def lire_session(jeton: str | None) -> tuple[str, int] | None:
    """Identifiant et version du compte, si la session est authentique et n'a pas expiré."""
    contenu, _, signature = (jeton or "").rpartition(".")
    if not contenu or not hmac.compare_digest(signature.encode(), _signature(contenu).encode()):
        return None
    identifiant, version, expiration = contenu.split(".")
    return (identifiant, int(version)) if int(expiration) > time.time() else None


# --- Droits ---------------------------------------------------------------------------------------

LECTURE = re.compile(r"/api/(entrepot|rapports|decisions|syncs|structure|moi)(/.*)?")
RESPONSABLE = re.compile(r"/api/(membres|administration)(/.*)?")


def libre(chemin: str) -> bool:
    return chemin in LIBRES or INVITATION.fullmatch(chemin) is not None


def autorise(role: str, methode: str, chemin: str) -> bool:
    """Responsable : tout. Éditeur : tout sauf la structure et ses membres. Lecteur : consulter les résultats."""
    if chemin.startswith("/api/moi"):
        return True
    if role == "responsable":
        return True
    if RESPONSABLE.fullmatch(chemin) or (chemin.startswith("/api/structure") and methode not in ("GET", "HEAD")):
        return False
    return role == "editeur" or (role == "lecteur" and methode in ("GET", "HEAD") and LECTURE.fullmatch(chemin) is not None)


# --- Adresses contactées --------------------------------------------------------------------------


def exiger_adresse_publique(adresse: str) -> None:
    """En ligne, « localhost » désigne le serveur de DataHub et non l'ordinateur de l'utilisateur.

    On refuse donc toute adresse interne, ce qui protège aussi le réseau de l'hébergeur.
    """
    if not en_ligne():
        return
    hote = urlsplit(adresse).hostname if "://" in adresse else adresse
    try:
        ips = {ligne[4][0] for ligne in socket.getaddrinfo(hote, None)}
    except (OSError, UnicodeError) as erreur:
        raise ConfigError(f"Adresse introuvable : {hote}.") from erreur
    if any(not ipaddress.ip_address(ip.split("%")[0]).is_global for ip in ips):
        raise ConfigError(f"{hote} n'est pas accessible depuis internet. En ligne, DataHub ne peut pas lire votre ordinateur ni un réseau privé.")
