"""Lecture de données sur le web : fichiers publiés sur un portail et API JSON."""

import json
import re
from collections.abc import Iterator
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

import httpx

from .config import DELAI, ConfigError
from .securite import exiger_adresse_publique

MAX_ADRESSES = 50
MAX_PAGES = 2000
MAX_REDIRECTIONS = 5
LOCAUX = ("localhost", "127.0.0.1", "::1")
LISTES = ("results", "data", "items", "records", "value", "rows", "features")
TOTAUX = ("total_count", "totalCount", "total", "count")


def lire_adresses(texte: str) -> list[tuple[str, str]]:
    """Une adresse par ligne, avec un nom facultatif : « ventes = https://... »."""
    resultat: list[tuple[str, str]] = []
    for ligne in filter(None, (l.strip() for l in texte.splitlines())):
        nomme = re.match(r"([^=:/?]+?)\s*=\s*(https?://\S+)$", ligne)
        nom, adresse = (nomme[1], nomme[2]) if nomme else ("", ligne)
        morceaux = urlsplit(adresse)
        if morceaux.scheme not in ("http", "https") or not morceaux.hostname or " " in adresse:
            raise ConfigError(f"Adresse invalide : « {ligne[:80]} ». Elle doit commencer par https://")
        if morceaux.username or morceaux.password:
            raise ConfigError("Ne mettez pas de mot de passe dans l'adresse. Utilisez les champs d'authentification.")
        base = nom or unquote(morceaux.path.rstrip("/").rsplit("/", 1)[-1]) or morceaux.hostname
        nom, n = base, 2
        while nom in (connu for connu, _ in resultat):
            nom, n = f"{base} ({n})", n + 1
        resultat.append((nom, _lien_direct(adresse)))
    if not resultat:
        raise ConfigError("Indiquez au moins une adresse.")
    if len(resultat) > MAX_ADRESSES:
        raise ConfigError(f"Une source peut contenir {MAX_ADRESSES} adresses au plus.")
    return resultat


def hotes(texte: str) -> set[tuple[str, str]]:
    return {(urlsplit(a).scheme, urlsplit(a).netloc.lower()) for _, a in lire_adresses(texte)}


def verifier_chiffrement(texte: str) -> None:
    for _, adresse in lire_adresses(texte):
        if urlsplit(adresse).scheme == "http" and urlsplit(adresse).hostname not in LOCAUX:
            raise ConfigError("Une clé ou un mot de passe ne peut être envoyé qu'à une adresse en https://")


def _lien_direct(adresse: str) -> str:
    """Un lien de partage Google Sheets ouvre une page web : on prend l'export CSV de la même feuille."""
    if m := re.match(r"https://docs\.google\.com/spreadsheets/d/([\w-]+)/(edit|view)", adresse):
        feuille = re.search(r"gid=(\d+)", adresse)
        return f"https://docs.google.com/spreadsheets/d/{m[1]}/export?format=csv" + (f"&gid={feuille[1]}" if feuille else "")
    return adresse


def detecter(debut: bytes, nom: str) -> str:
    """Format d'après le contenu, car une adresse web n'a pas toujours d'extension."""
    if debut[:4] == b"PAR1":
        return ".parquet"
    if debut[:4] == b"PK\x03\x04":
        return ".xlsx"
    texte = debut.removeprefix(b"\xef\xbb\xbf").lstrip()
    if texte[:1] in (b"{", b"["):
        return ".json"
    if texte[:1] == b"<":
        raise ConfigError(f"{nom} : cette adresse ouvre une page web, pas des données. Copiez plutôt le lien de téléchargement du fichier ou l'adresse de l'API. Une page qui demande de se connecter ne peut pas être lue.")
    if b"\x00" in debut[:1000] or debut[:2] == b"\x1f\x8b":
        raise ConfigError(f"{nom} : format non pris en charge. Utilisez CSV, Excel, Parquet ou JSON.")
    return ".csv"


class Portail:
    """Client HTTP d'une source. La clé n'est envoyée qu'aux serveurs saisis par l'utilisateur."""

    def __init__(self, source: dict):
        self.mode = source.get("authentification") or "aucune"
        self.nom_cle = source.get("nom_cle")
        self.utilisateur = source.get("utilisateur")
        self.secret = source.get("cle") or ""
        self.autorises = hotes(source["adresses"])

    def telecharger(self, adresse: str, nom: str, maximum: int, debut_csv: int | None = None) -> tuple[bytes, str, str | None]:
        """Contenu, format et adresse de la page suivante annoncée par le serveur."""
        for _ in range(MAX_REDIRECTIONS + 1):
            exiger_adresse_publique(adresse)
            morceaux = urlsplit(adresse)
            entetes, parametres, auth = {"User-Agent": "DataHub", "Accept": "*/*"}, None, None
            if self.mode != "aucune" and (morceaux.scheme, morceaux.netloc.lower()) in self.autorises:
                if self.mode == "jeton":
                    entetes["Authorization"] = f"Bearer {self.secret}"
                elif self.mode == "entete":
                    entetes[self.nom_cle] = self.secret
                elif self.mode == "parametre":
                    parametres = {self.nom_cle: self.secret}
                else:
                    auth = httpx.BasicAuth(self.utilisateur or "", self.secret)
            url = httpx.URL(adresse)
            if parametres:
                url = url.copy_merge_params(parametres)
            try:
                with (
                    httpx.Client(timeout=httpx.Timeout(60, connect=DELAI), transport=httpx.HTTPTransport(retries=1)) as client,
                    client.stream("GET", url, headers=entetes, auth=auth) as reponse,
                ):
                    if reponse.has_redirect_location:
                        adresse = urljoin(adresse, reponse.headers["location"])
                        continue
                    self._verifier(reponse.status_code, nom)
                    contenu, format_ = bytearray(), None
                    for morceau in reponse.iter_bytes():
                        contenu += morceau
                        if format_ is None and len(contenu) >= 1000:
                            format_ = detecter(bytes(contenu), nom)
                        if format_ == ".csv" and debut_csv and len(contenu) > debut_csv:
                            break
                        if len(contenu) > maximum:
                            raise ConfigError(f"{nom} dépasse {maximum // 1024 // 1024} Mo.")
                    if not contenu.strip():
                        raise ConfigError(f"{nom} est vide.")
                    suivante = reponse.links.get("next", {}).get("url")
                    return bytes(contenu), format_ or detecter(bytes(contenu), nom), suivante and urljoin(adresse, suivante)
            except httpx.TimeoutException as erreur:
                raise ConfigError(f"{nom} : le serveur ne répond pas.") from erreur
            except httpx.ConnectError as erreur:
                raise ConfigError(f"{nom} : impossible de joindre le serveur. Vérifiez l'adresse et votre connexion internet.") from erreur
            except (httpx.HTTPError, httpx.InvalidURL, ValueError) as erreur:
                raise ConfigError(f"{nom} : lecture interrompue ({type(erreur).__name__}).") from erreur
        raise ConfigError(f"{nom} : trop de redirections.")

    @staticmethod
    def _verifier(code: int, nom: str) -> None:
        if code < 400:
            return
        raison = {
            401: "accès refusé. Vérifiez la clé ou le mot de passe",
            403: "accès refusé. Ce compte n'a pas le droit de lire ces données",
            404: "cette adresse n'existe pas",
            429: "trop de demandes, le serveur demande d'attendre",
        }.get(code, "le serveur a répondu par une erreur")
        raise ConfigError(f"{nom} : {raison} (code {code}).")

    def objets(self, adresse: str, nom: str, chemin: str | None, maximum: int, une_page: bool = False) -> Iterator[dict]:
        """Lignes d'une API JSON, en suivant les pages quand l'API indique la suivante."""
        vues, lignes, octets, annonce = set(), 0, 0, None
        while adresse:
            if adresse in vues or len(vues) >= MAX_PAGES:
                raise ConfigError(f"{nom} : la pagination de l'API ne se termine pas.")
            vues.add(adresse)
            contenu, format_, suivante = self.telecharger(adresse, nom, maximum)
            octets += len(contenu)
            if octets > maximum:
                raise ConfigError(f"{nom} dépasse {maximum // 1024 // 1024} Mo.")
            if format_ != ".json":
                raise ConfigError(f"{nom} : l'API n'a pas renvoyé de JSON.")
            corps = decoder(contenu, nom)
            page = trouver_lignes(corps, chemin, nom)
            lignes += len(page)
            yield from page
            if une_page:
                return
            if annonce is None and isinstance(corps, dict):
                annonce = next((corps[c] for c in TOTAUX if isinstance(corps.get(c), int) and not isinstance(corps[c], bool)), None)
            suivante = suivante or _page_suivante(corps)
            suivante = urljoin(adresse, suivante) if suivante else None
            if suivante and (urlsplit(suivante).scheme, urlsplit(suivante).netloc.lower()) not in self.autorises:
                raise ConfigError(f"{nom} : la page suivante est sur un autre serveur ({urlsplit(suivante).hostname}).")
            if suivante and self.mode == "parametre":
                # Certaines API recopient la clé dans l'adresse suivante : elle est remise à chaque appel.
                suivante = str(httpx.URL(suivante).copy_remove_param(self.nom_cle)) if self.nom_cle in parse_qs(urlsplit(suivante).query) else suivante
            adresse = suivante
        if annonce and annonce > lignes:
            raise ConfigError(f"{nom} : l'API annonce {annonce} lignes mais n'en donne que {lignes}. Utilisez son adresse d'export complet, ou augmentez la limite dans l'adresse.")


def decoder(contenu: bytes, nom: str):
    try:
        return json.loads(contenu.decode("utf-8-sig"))
    except ValueError as erreur:
        raise ConfigError(f"{nom} n'est pas un JSON valide.") from erreur


def trouver_lignes(corps, chemin: str | None, nom: str) -> list[dict]:
    """La liste de lignes d'une réponse JSON, à l'emplacement indiqué ou deviné."""
    if chemin:
        for cle in chemin.split("."):
            if not isinstance(corps, dict) or cle not in corps:
                raise ConfigError(f"{nom} : l'emplacement « {chemin} » n'existe pas dans la réponse.")
            corps = corps[cle]
    elif isinstance(corps, dict):
        listes = {c: v for c, v in corps.items() if isinstance(v, list) and all(isinstance(x, dict) for x in v)}
        connue = next((c for c in LISTES if c in listes), None)
        if connue is None and isinstance(corps.get("data"), dict):
            return trouver_lignes(corps["data"], None, nom)
        if connue is None and len(listes) > 1:
            raise ConfigError(f"{nom} : plusieurs listes possibles ({', '.join(listes)}). Indiquez l'emplacement des lignes.")
        corps = listes[connue] if connue else next(iter(listes.values()), [corps])
    if isinstance(corps, dict):
        corps = [corps]
    if not isinstance(corps, list):
        raise ConfigError(f"{nom} : aucune liste de lignes trouvée dans la réponse.")
    return [aplatir(x) if isinstance(x, dict) else {"valeur": x} for x in corps]


def aplatir(objet: dict, prefixe: str = "") -> dict:
    """{"adresse": {"ville": "Lyon"}} devient {"adresse.ville": "Lyon"}. Les listes restent du JSON."""
    plat = {}
    for cle, valeur in objet.items():
        if isinstance(valeur, dict) and valeur:
            plat |= aplatir(valeur, f"{prefixe}{cle}.")
        else:
            plat[f"{prefixe}{cle}"] = json.dumps(valeur, ensure_ascii=False) if isinstance(valeur, (list, dict)) else valeur
    return plat


def _page_suivante(corps) -> str | None:
    if not isinstance(corps, dict):
        return None
    liens = corps.get("links") if isinstance(corps.get("links"), dict) else {}
    for candidat in (corps.get("next"), liens.get("next"), corps.get("next_page"), corps.get("@odata.nextLink")):
        if isinstance(candidat, dict):
            candidat = candidat.get("href")
        if isinstance(candidat, str) and re.match(r"https?://|/|\?", candidat):
            return candidat
    return None
