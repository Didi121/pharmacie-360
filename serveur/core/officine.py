"""Identité locale de l'officine (SA-01, schéma v2).

Une officine = une seule ligne (id = 1). L'identifiant public est un UUID
généré sur place au premier enregistrement ; il ne change JAMAIS, même si le
nom ou la ville sont corrigés ensuite. C'est lui que la console reconnaîtra.

Aucun secret ici : ni clé privée, ni clé de licence (voir les tickets SA-02 et
SA-08). L'écriture est réservée à la permission « gerer_acces ».
"""
from __future__ import annotations

import sqlite3
import uuid

from .base_donnees import transaction
from .securite import journaliser_sans_commit

PAYS_DEFAUT = "Bénin"


class ErreurOfficine(Exception):
    """Donnée invalide pour l'identité de l'officine."""


def lire_officine(conn: sqlite3.Connection) -> dict | None:
    """L'identité enregistrée, ou None tant que l'officine n'a pas été créée."""
    ligne = conn.execute("SELECT * FROM officine WHERE id = 1").fetchone()
    return dict(ligne) if ligne else None


def enregistrer_officine(
    conn: sqlite3.Connection,
    *,
    nom: str,
    ville: str,
    pays: str = PAYS_DEFAUT,
    utilisateur_id: int | None = None,
) -> dict:
    """Crée l'officine ou met à jour la même ligne (jamais une deuxième).

    Seuls le nom, la ville et le pays changent. L'identifiant public et la date
    de création restent figés ; l'action est écrite au journal d'audit.
    """
    nom = (nom or "").strip()
    ville = (ville or "").strip()
    pays = (pays or "").strip() or PAYS_DEFAUT
    if not nom:
        raise ErreurOfficine("Le nom de l'officine est obligatoire.")
    if not ville:
        raise ErreurOfficine("La ville de l'officine est obligatoire.")

    with transaction(conn):
        existante = conn.execute("SELECT id FROM officine WHERE id = 1").fetchone()
        if existante is None:
            conn.execute(
                "INSERT INTO officine (id, id_public, nom, ville, pays) "
                "VALUES (1, ?, ?, ?, ?)",
                (str(uuid.uuid4()), nom, ville, pays),
            )
        else:
            conn.execute(
                "UPDATE officine SET nom = ?, ville = ?, pays = ?, "
                "modifie_le = datetime('now') WHERE id = 1",
                (nom, ville, pays),
            )
        journaliser_sans_commit(
            conn,
            utilisateur_id,
            "identite_officine",
            f"Identité de l'officine : « {nom} », {ville} ({pays})",
        )
    enregistree = lire_officine(conn)
    assert enregistree is not None  # la transaction vient de la créer
    return enregistree
