"""Licence locale (SA-02, schéma v3).

L'officine enregistre une clé `P360-XXXX-XXXX-XXXX`. Seules son empreinte
SHA-256 et ses 4 derniers caractères sont conservés ; la clé en clair ne va ni
en base, ni dans le journal, ni dans un log.

Aucun appel réseau : la console n'existe pas encore dans cette phase. Le statut
reste `en_attente` et la caisse continue de fonctionner normalement (le blocage
éventuel arrivera avec SA-20, et jamais dans l'état `en_attente`).
"""
from __future__ import annotations

import hashlib
import re
import sqlite3

from .base_donnees import transaction
from .securite import journaliser_sans_commit

# Alphabet sans caractères ambigus (plan §11.1) : ni I, ni O, ni 0, ni 1.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
FORMAT = re.compile(
    rf"^P360-[{ALPHABET}]{{4}}-[{ALPHABET}]{{4}}-[{ALPHABET}]{{4}}$"
)


class ErreurLicence(Exception):
    """Clé mal formée."""


class OfficineAbsente(Exception):
    """La licence ne peut pas être enregistrée sans identité d'officine."""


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
