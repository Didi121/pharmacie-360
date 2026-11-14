"""Activation de la licence auprès de la console (SA-09).

La clé de licence n'est **jamais** stockée en clair : le pharmacien la saisit
une seconde fois au moment de l'activation, elle part une seule fois vers la
console, puis elle est oubliée. Seules son empreinte et son aperçu restent en
base locale (SA-02).

Après succès :

- la licence locale passe en `active` avec la formule et l'expiration de la
  console, et `verifiee_le` est renseigné ;
- la clé publique de la console est épinglée dans
  `officine.cle_publique_console` pour vérifier les réponses suivantes.

Une URL de console vide ne bloque jamais la caisse : l'activation répond
simplement « Console non configurée. ».
"""
from __future__ import annotations

import hashlib
import ipaddress
import sqlite3
from datetime import date, datetime, timezone
from urllib.parse import urlsplit

import httpx

from . import cles, config, licence, officine
from .base_donnees import transaction
from .securite import journaliser_sans_commit

DELAI_CONSOLE_S = 10.0
MESSAGE_REFUS = "Clé refusée."
STATUTS = ("active", "suspendue", "expiree")
FORMULES = ("essai", "annuelle")


class ErreurActivation(Exception):
    """Activation impossible ; le message est destiné au pharmacien."""


class ConsoleNonConfiguree(ErreurActivation):
    """`PHARMACIE_CONSOLE_URL` est vide : aucun appel réseau n'est tenté."""


class ConsoleNonSecurisee(ErreurActivation):
    """La console distante doit être jointe en HTTPS."""


class OfficineAbsente(ErreurActivation):
    """L'identité locale doit être enregistrée avant l'activation."""


class LicenceAbsente(ErreurActivation):
    """Aucune clé de licence n'a été enregistrée localement."""


class CleRefusee(ErreurActivation):
    """Clé mal formée, différente de la licence locale, ou refusée par la console."""


class ActivationConflit(ErreurActivation):
    """La licence est déjà liée à une autre clé publique."""


class TropDeTentatives(ErreurActivation):
    """La console bloque temporairement cette adresse."""


class ConsoleInjoignable(ErreurActivation):
    """La console n'a pas répondu (réseau, DNS, délai dépassé)."""


class ReponseInvalide(ErreurActivation):
    """La console a répondu autre chose qu'une activation exploitable."""


def _url_activation() -> str:
    base = (config.CONSOLE_URL or "").strip().rstrip("/")
    if not base:
        raise ConsoleNonConfiguree("Console non configurée.")
    try:
        url = urlsplit(base)
        # Accéder à `port` valide aussi les ports mal formés (par exemple
        # « https://console:abc ») avant de tenter une connexion.
        _ = url.port
        hote = (url.hostname or "").lower()
        local = hote == "localhost"
        if hote:
            try:
                local = local or ipaddress.ip_address(hote).is_loopback
            except ValueError:
                pass
    except ValueError as exc:
        raise ConsoleNonSecurisee("Adresse de console invalide.") from exc

    # En production, une clé de licence ne doit jamais être envoyée en clair.
    # HTTP est toléré uniquement sur la boucle locale pour les installations
    # où les deux processus tournent sur la même machine et pour les tests.
    if (
        url.scheme != "https"
        and not (url.scheme == "http" and local)
    ) or (
        not url.netloc
        or url.username
        or url.password
        or url.query
        or url.fragment
    ):
        raise ConsoleNonSecurisee(
            "La console doit utiliser HTTPS (HTTP est permis uniquement en local)."
        )
    return f"{base}/api/activation"


def _valider_reponse(
    donnees: object, id_public_local: str
) -> tuple[str, str, str, str, str]:
    if not isinstance(donnees, dict):
        raise ReponseInvalide("La console a renvoyé une réponse invalide.")

    id_public = str(donnees.get("id_public", "")).strip()
    if id_public != id_public_local:
        raise ReponseInvalide(
            "La console a renvoyé un identifiant d'officine incohérent."
        )

    statut = str(donnees.get("statut", "")).strip()
    if statut not in STATUTS:
        raise ReponseInvalide("La console a renvoyé un statut de licence inconnu.")

    formule = str(donnees.get("formule", "")).strip()
    if formule not in FORMULES:
        raise ReponseInvalide("La console a renvoyé une formule inconnue.")

    expire_le = str(donnees.get("expire_le", "")).strip()
    try:
        date.fromisoformat(expire_le)
    except ValueError as exc:
        raise ReponseInvalide(
            "La console a renvoyé une date d'expiration invalide."
        ) from exc

    cle_console = str(donnees.get("cle_publique_console", "")).strip()
    try:
        cles.decoder_cle_publique(cle_console)
    except ValueError as exc:
        raise ReponseInvalide(
            "La console a renvoyé une clé publique invalide."
        ) from exc

    cle_publication = str(
        donnees.get("cle_publique_publication_console", "")
    ).strip()
    if cle_publication:
        try:
            cles.decoder_cle_publique(cle_publication)
        except ValueError as exc:
            raise ReponseInvalide(
                "La console a renvoyé une clé de publication invalide."
            ) from exc

    return statut, formule, expire_le, cle_console, cle_publication


def activer(
    conn: sqlite3.Connection,
    cle_licence: str,
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Active la licence locale et épingle la clé publique de la console."""
    url = _url_activation()

    identite = officine.lire_officine(conn)
    if identite is None:
        raise OfficineAbsente(
            "Enregistrez d'abord l'identité de l'officine avant l'activation."
        )

    locale = licence.lire_licence(conn)
    if locale is None:
        raise LicenceAbsente(
            "Aucune licence enregistrée : saisissez la clé avant de l'activer."
        )

    cle_licence = str(cle_licence or "").strip().upper()
    if not licence.FORMAT.fullmatch(cle_licence):
        raise CleRefusee(MESSAGE_REFUS)

    empreinte = hashlib.sha256(cle_licence.encode("utf-8")).hexdigest()
    if empreinte != locale["empreinte"]:
        # La clé ne correspond pas à celle enregistrée localement : inutile
        # d'interroger la console.
        raise CleRefusee(MESSAGE_REFUS)

    charge = {
        "cle_licence": cle_licence,
        "cle_publique": cles.cle_publique_base64(),
        "id_public": identite["id_public"],
        "nom": identite["nom"],
        "ville": identite["ville"],
    }

    try:
        with httpx.Client(timeout=DELAI_CONSOLE_S) as client:
            reponse = client.post(url, json=charge)
    except httpx.RequestError as exc:
        raise ConsoleInjoignable(
            "Console injoignable ; réessayez plus tard."
        ) from exc

    if reponse.status_code == 401:
        raise CleRefusee(MESSAGE_REFUS)
    if reponse.status_code == 409:
        raise ActivationConflit(
            "Cette licence est déjà activée avec une autre clé."
        )
    if reponse.status_code == 429:
        raise TropDeTentatives(
            "Trop de tentatives ; réessayez dans quelques minutes."
        )
    if reponse.status_code != 200:
        raise ReponseInvalide(
            f"La console a refusé l'activation (code {reponse.status_code})."
        )

    try:
        donnees = reponse.json()
    except ValueError as exc:
        raise ReponseInvalide(
            "La console a renvoyé une réponse illisible."
        ) from exc

    statut, formule, expire_le, cle_console, cle_publication = _valider_reponse(
        donnees, identite["id_public"]
    )
    cle_console_epinglee = identite.get("cle_publique_console") or ""
    if cle_console_epinglee and cle_console_epinglee != cle_console:
        raise ReponseInvalide(
            "La clé publique de la console a changé depuis l'activation."
        )
    cle_publication_epinglee = (
        identite.get("cle_publique_publication_console") or ""
    )
    if cle_publication and cle_publication_epinglee and cle_publication_epinglee != cle_publication:
        raise ReponseInvalide(
            "La clé de publication de la console a changé depuis l'activation."
        )
    verifiee_le = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    with transaction(conn, immediate=True):
        epinglee = conn.execute(
            "SELECT cle_publique_console, cle_publique_publication_console "
            "FROM officine WHERE id = 1"
        ).fetchone()
        if epinglee is None:
            raise OfficineAbsente(
                "Enregistrez d'abord l'identité de l'officine avant l'activation."
            )
        cle_actuelle = epinglee["cle_publique_console"] or ""
        if cle_actuelle and cle_actuelle != cle_console:
            raise ReponseInvalide(
                "La clé publique de la console a changé depuis l'activation."
            )
        publication_actuelle = epinglee["cle_publique_publication_console"] or ""
        if publication_actuelle and cle_publication and publication_actuelle != cle_publication:
            raise ReponseInvalide(
                "La clé de publication de la console a changé depuis l'activation."
            )
        conn.execute(
            "UPDATE licence_locale SET statut = ?, formule = ?, "
            "expire_le = ?, verifiee_le = ?, "
            "modifie_le = datetime('now') WHERE id = 1",
            (statut, formule, expire_le, verifiee_le),
        )
        if not cle_actuelle:
            conn.execute(
                "UPDATE officine SET cle_publique_console = ? WHERE id = 1",
                (cle_console,),
            )
        if cle_publication and not publication_actuelle:
            conn.execute(
                "UPDATE officine SET cle_publique_publication_console = ? WHERE id = 1",
                (cle_publication,),
            )
        journaliser_sans_commit(
            conn,
            utilisateur_id,
            "activation_licence",
            (
                f"Licence activée ({formule}), expiration {expire_le}, "
                f"clé de console épinglée."
            ),
        )

    return {
        "id_public": identite["id_public"],
        "statut": statut,
        "formule": formule,
        "expire_le": expire_le,
        "cle_publique_console": cle_console,
        "cle_publique_publication_console": cle_publication,
    }
