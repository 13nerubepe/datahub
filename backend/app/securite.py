"""Protection de DataHub quand il est en ligne : mot de passe, session, adresses autorisées.

Sur un ordinateur personnel, rien de cela n'est actif : l'API n'écoute que cet ordinateur.
"""

import hashlib
import hmac
import ipaddress
import os
import socket
import threading
import time
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from .config import ConfigError, variable

DUREE_SESSION = 12 * 3600
MAX_ECHECS, FENETRE = 10, 300  # essais ratés acceptés par tranche de 5 minutes
COOKIE = "datahub_session"
LIBRES = {"/api/sante", "/api/session"}

EN_TETES = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.cdnfonts.com; font-src 'self' data: https://fonts.cdnfonts.com; "
        "img-src 'self' data: blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
}


def en_ligne() -> bool:
    return os.environ.get("DATAHUB_EN_LIGNE", "").strip() == "1"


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
    if len(variable("MOT_DE_PASSE_ADMIN")) < 12:
        raise ConfigError("MOT_DE_PASSE_ADMIN doit contenir au moins 12 caractères.")
    variable("CLE_PSEUDO")
    variable("CLE_SECRETS")
    if make_url(variable("DWH_URL")).get_backend_name() == "sqlite":
        raise ConfigError("En ligne, DWH_URL doit désigner une base PostgreSQL : un fichier SQLite serait effacé à chaque redémarrage.")
    if not hotes_autorises():
        raise ConfigError("Indiquez le nom public du site dans DATAHUB_HOTES.")


# --- Session --------------------------------------------------------------------------------------


def _signature(expiration: str) -> str:
    # Changer le mot de passe ou la clé ferme toutes les sessions.
    cle = hashlib.sha256(f"session|{variable('CLE_SECRETS')}|{variable('MOT_DE_PASSE_ADMIN')}".encode()).digest()
    return hmac.new(cle, expiration.encode(), hashlib.sha256).hexdigest()


def creer_session() -> str:
    expiration = str(int(time.time()) + DUREE_SESSION)
    return f"{expiration}.{_signature(expiration)}"


def session_valide(jeton: str | None) -> bool:
    expiration, _, signature = (jeton or "").partition(".")
    return expiration.isdecimal() and hmac.compare_digest(signature.encode(), _signature(expiration).encode()) and int(expiration) > time.time()


_echecs: list[float] = []
_acces = threading.Lock()


def verifier_mot_de_passe(propose: str) -> bool:
    """Renvoie False si le mot de passe est faux. Bloque quelques minutes après trop d'essais."""
    with _acces:
        maintenant = time.monotonic()
        _echecs[:] = [t for t in _echecs if maintenant - t < FENETRE]
        if len(_echecs) >= MAX_ECHECS:
            raise ConfigError("Trop d'essais. Réessayez dans 5 minutes.")
        if hmac.compare_digest(propose.encode(), variable("MOT_DE_PASSE_ADMIN").encode()):
            _echecs.clear()
            return True
        _echecs.append(maintenant)
        return False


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
