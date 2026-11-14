"""Licence locale (SA-02, schéma v3).

L'officine enregistre une clé `P360-XXXX-XXXX-XXXX`. Seules son empreinte
SHA-256 et ses 4 derniers caractères sont conservés ; la clé en clair ne va ni
en base, ni dans le journal, ni dans un log.

Depuis SA-20, la licence décide aussi des **nouvelles ventes** : une licence
suspendue ou expirée les refuse (message français), mais la lecture du stock,
la sauvegarde et la connexion restent toujours possibles. L'état `en_attente`
et l'absence d'URL de console ne bloquent jamais : c'est ce qui permet
d'ouvrir une officine avant que la console n'ait répondu.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from datetime import date, datetime, timedelta, timezone

from . import config, horloge
from .base_donnees import transaction
from .securite import journaliser_sans_commit

# Alphabet sans caractères ambigus (plan §11.1) : ni I, ni O, ni 0, ni 1.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
FORMAT = re.compile(
    rf"^P360-[{ALPHABET}]{{4}}-[{ALPHABET}]{{4}}-[{ALPHABET}]{{4}}$"
)

STATUTS = ("active", "suspendue", "expiree")
FORMULES = ("essai", "annuelle")
GRACE_JOURS = 14
SEUIL_AVERTISSEMENT_JOURS = 7

MESSAGE_EXPIREE = (
    "Licence expirée : les nouvelles ventes sont bloquées. "
    "La lecture du stock, la sauvegarde et la connexion restent possibles."
)
MESSAGE_SUSPENDUE = (
    "Licence suspendue : les nouvelles ventes sont bloquées. "
    "La lecture du stock, la sauvegarde et la connexion restent possibles."
)
MESSAGE_GRACE = (
    "La console n'a pas confirmé la licence depuis plus de "
    f"{GRACE_JOURS} jours : les nouvelles ventes sont bloquées. "
    "La lecture du stock, la sauvegarde et la connexion restent possibles."
)


class ErreurLicence(Exception):
    """Clé mal formée."""


class OfficineAbsente(Exception):
    """La licence ne peut pas être enregistrée sans identité d'officine."""


class VenteBloquee(Exception):
    """La licence interdit les nouvelles ventes, pas la lecture ni la sauvegarde."""


def lire_licence(conn: sqlite3.Connection) -> dict | None:
    """La licence enregistrée, ou None tant qu'aucune clé n'a été saisie."""
    ligne = conn.execute("SELECT * FROM licence_locale WHERE id = 1").fetchone()
    return dict(ligne) if ligne else None


def enregistrer_licence(
    conn: sqlite3.Connection,
    cle: str,
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Vérifie la clé, puis enregistre son empreinte et son aperçu.

    Une nouvelle clé remet le statut à `en_attente` et efface l'ancienne date
    de vérification. Une seule ligne existe : la dernière clé remplace la
    précédente.
    """
    from . import officine

    if officine.lire_officine(conn) is None:
        raise OfficineAbsente(
            "Enregistrez d'abord l'identité de l'officine avant sa licence."
        )

    cle = (cle or "").strip().upper()
    if not FORMAT.fullmatch(cle):
        raise ErreurLicence(
            "Format de clé invalide. Attendu : P360-XXXX-XXXX-XXXX "
            f"(alphabet {ALPHABET})."
        )

    empreinte = hashlib.sha256(cle.encode("utf-8")).hexdigest()
    apercu = cle[-4:]
    with transaction(conn):
        existante = conn.execute(
            "SELECT id FROM licence_locale WHERE id = 1"
        ).fetchone()
        if existante is None:
            conn.execute(
                "INSERT INTO licence_locale "
                "(id, empreinte, apercu, formule, statut) "
                "VALUES (1, ?, ?, 'essai', 'en_attente')",
                (empreinte, apercu),
            )
        else:
            conn.execute(
                "UPDATE licence_locale SET empreinte = ?, apercu = ?, "
                "formule = 'essai', expire_le = '', statut = 'en_attente', "
                "verifiee_le = '', modifie_le = datetime('now') WHERE id = 1",
                (empreinte, apercu),
            )
        journaliser_sans_commit(
            conn,
            utilisateur_id,
            "licence_enregistree",
            f"Licence enregistrée : clé …{apercu} (essai, en attente)",
        )
    enregistree = lire_licence(conn)
    assert enregistree is not None  # la transaction vient de la créer
    return enregistree


def _date_iso(valeur: object) -> date | None:
    """Une date AAAA-MM-JJ, ou None si elle est vide ou invalide."""
    texte = str(valeur or "").strip()
    if not texte:
        return None
    try:
        return date.fromisoformat(texte)
    except ValueError:
        return None


def _horodatage_utc(valeur: object) -> datetime | None:
    """Un horodatage ``AAAA-MM-JJ HH:MM:SS`` stocké en UTC, ou None."""
    texte = str(valeur or "").strip()
    if not texte:
        return None
    try:
        return datetime.strptime(texte, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        return None


def _maintenant_utc(maintenant: datetime | None) -> datetime:
    if maintenant is None:
        return datetime.now(timezone.utc)
    if maintenant.tzinfo is None:
        return maintenant.replace(tzinfo=timezone.utc)
    return maintenant.astimezone(timezone.utc)


def etat_vente(
    conn: sqlite3.Connection, *, maintenant: datetime | None = None
) -> dict:
    """La règle de vente d'une licence (SA-20).

    Renvoie ``{"autorisee": bool, "raison": str, "message": str}``.

    Sans ``PHARMACIE_CONSOLE_URL``, rien ne change : aucune vente n'est
    bloquée. L'état ``en_attente`` ne bloque pas non plus, même si la console
    n'a jamais répondu : c'est ce qui permet d'ouvrir une officine avant que la
    console existe. Une licence absente ne bloque pas.
    """
    autorisee = {"autorisee": True, "raison": "", "message": ""}
    if not str(getattr(config, "CONSOLE_URL", "") or "").strip():
        return autorisee

    locale = lire_licence(conn)
    if locale is None:
        return autorisee

    statut = str(locale.get("statut", "") or "").strip()
    if statut in ("", "absente", "en_attente"):
        return autorisee
    if statut == "suspendue":
        return {
            "autorisee": False,
            "raison": "suspendue",
            "message": MESSAGE_SUSPENDUE,
        }
    if statut == "expiree":
        return {
            "autorisee": False,
            "raison": "expiree",
            "message": MESSAGE_EXPIREE,
        }

    instant = _maintenant_utc(maintenant)
    expire_le = _date_iso(locale.get("expire_le"))
    if expire_le is not None:
        aujourd_hui = date.fromisoformat(horloge.date_porto_novo(instant))
        if expire_le <= aujourd_hui:
            return {
                "autorisee": False,
                "raison": "expiree",
                "message": MESSAGE_EXPIREE,
            }

    # Grâce de 14 jours après la dernière confirmation par la console. Avant
    # la première activation, ``verifiee_le`` est vide : ce délai ne s'applique
    # donc jamais à une licence encore ``en_attente``.
    verifiee_le = _horodatage_utc(locale.get("verifiee_le"))
    if verifiee_le is not None and instant - verifiee_le > timedelta(
        days=GRACE_JOURS
    ):
        return {
            "autorisee": False,
            "raison": "grace",
            "message": MESSAGE_GRACE,
        }

    return autorisee


def vente_autorisee(
    conn: sqlite3.Connection, *, maintenant: datetime | None = None
) -> bool:
    """True si une nouvelle vente est permise par la licence locale."""
    return bool(etat_vente(conn, maintenant=maintenant)["autorisee"])


def verifier_vente(
    conn: sqlite3.Connection, *, maintenant: datetime | None = None
) -> None:
    """Lève ``VenteBloquee`` avec un message français si la vente est refusée."""
    etat = etat_vente(conn, maintenant=maintenant)
    if not etat["autorisee"]:
        raise VenteBloquee(etat["message"])


def avertissement_licence(
    conn: sqlite3.Connection, *, maintenant: datetime | None = None
) -> dict | None:
    """L'état de licence à afficher (bandeau 7 jours, expiration, suspension).

    Ne modifie rien en base. Renvoie None tant qu'aucune clé n'est enregistrée.
    """
    locale = lire_licence(conn)
    if locale is None or str(locale.get("statut", "") or "").strip() in (
        "",
        "absente",
    ):
        return None

    instant = _maintenant_utc(maintenant)
    statut = str(locale.get("statut", "") or "").strip()
    expire_le = _date_iso(locale.get("expire_le"))
    jours_restants = None
    avertissement = ""

    if expire_le is not None:
        aujourd_hui = date.fromisoformat(horloge.date_porto_novo(instant))
        jours_restants = (expire_le - aujourd_hui).days
        if statut == "active" and jours_restants <= 0:
            statut = "expiree"

    if statut == "suspendue":
        avertissement = MESSAGE_SUSPENDUE
    elif statut == "expiree":
        avertissement = MESSAGE_EXPIREE
    elif (
        jours_restants is not None
        and 0 < jours_restants <= SEUIL_AVERTISSEMENT_JOURS
    ):
        avertissement = (
            f"La licence expire dans {jours_restants} jour(s) "
            f"({expire_le.isoformat()})."
        )

    return {
        "statut": statut,
        "expire_le": expire_le.isoformat() if expire_le else "",
        "jours_restants": jours_restants,
        "avertissement": avertissement,
    }
