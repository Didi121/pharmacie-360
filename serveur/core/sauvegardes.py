"""Trace locale des sauvegardes (SA-04, schéma v5).

Chaque sauvegarde laisse une ligne dans ``evenements_sauvegarde`` : succès ou
échec, nom de fichier relatif, taille et empreinte SHA-256. Le fichier copié
reste la référence : cette trace ne le déplace, ne le chiffre et ne l'envoie
jamais.

Depuis SA-05, l'événement est aussi empilé dans la file locale de remontée
(``file_remontee``) **dans la même transaction**. La charge ne contient que le
nom relatif, la taille, l'empreinte et le résultat — jamais le fichier ni un
chemin absolu.

Le code d'erreur est une liste fermée. On n'écrit jamais le texte d'une
exception : elle peut citer un chemin ou une donnée métier. Le nom de fichier
stocké est relatif (``pharmacie-….db``), jamais le chemin absolu qui peut
contenir le nom de l'utilisateur.
"""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import config, file_remontee
from .base_donnees import transaction
from .securite import journaliser_sans_commit

CODES_ERREUR: tuple[str, ...] = ("", "sauvegarde_echouee")


class ErreurSauvegarde(Exception):
    """Valeur invalide pour la trace d'une sauvegarde."""


def empreinte_fichier(chemin: Path) -> str:
    """Empreinte SHA-256 du fichier, lue par blocs (les bases peuvent être grosses)."""
    sha = hashlib.sha256()
    with chemin.open("rb") as fichier:
        for morceau in iter(lambda: fichier.read(1024 * 1024), b""):
            sha.update(morceau)
    return sha.hexdigest()


def enregistrer_evenement(
    conn: sqlite3.Connection,
    *,
    fichier: str | Path,
    succes: bool,
    code_erreur: str = "",
    utilisateur_id: int | None = None,
) -> dict:
    """Enregistre une sauvegarde réussie ou échouée, et renvoie la ligne créée.

    Si ``succes`` est vrai mais que le fichier est absent ou illisible, la ligne
    est enregistrée comme un échec ``sauvegarde_echouee`` : on ne prétend jamais
    qu'une copie existe sans l'avoir vérifiée.
    """
    if code_erreur not in CODES_ERREUR:
        raise ErreurSauvegarde(
            "Code d'erreur inconnu. Valeurs acceptées : "
            + ", ".join(repr(code) for code in CODES_ERREUR)
            + "."
        )
    if succes and code_erreur:
        raise ErreurSauvegarde("Une sauvegarde réussie ne porte pas de code d'erreur.")
    if not succes and not code_erreur:
        code_erreur = "sauvegarde_echouee"

    chemin = Path(fichier)
    nom = chemin.name
    taille = 0
    empreinte = ""
    if succes:
        try:
            taille = max(0, int(chemin.stat().st_size))
            empreinte = empreinte_fichier(chemin)
        except OSError:
            succes = False
            code_erreur = "sauvegarde_echouee"
            taille = 0
            empreinte = ""

    if succes:
        details = (
            f"Sauvegarde : {nom}, {taille} octets, empreinte {empreinte}"
        )
    else:
        details = f"Sauvegarde échouée : {nom} ({code_erreur})"

    with transaction(conn):
        curseur = conn.execute(
            "INSERT INTO evenements_sauvegarde "
            "(fichier, succes, taille_octets, empreinte, code_erreur) "
            "VALUES (?, ?, ?, ?, ?)",
            (nom, 1 if succes else 0, taille, empreinte, code_erreur),
        )
        ligne = conn.execute(
            "SELECT * FROM evenements_sauvegarde WHERE id = ?",
            (curseur.lastrowid,),
        ).fetchone()
        assert ligne is not None  # la transaction vient de l'insérer
        file_remontee.empiler_sans_commit(
            conn,
            "sauvegarde",
            {
                "fichier": ligne["fichier"],
                "succes": ligne["succes"],
                "taille_octets": ligne["taille_octets"],
                "empreinte": ligne["empreinte"],
                "code_erreur": ligne["code_erreur"],
                "cree_le": ligne["cree_le"],
            },
        )
        journaliser_sans_commit(conn, utilisateur_id, "sauvegarde", details)

    ligne = conn.execute(
        "SELECT * FROM evenements_sauvegarde WHERE id = ?", (curseur.lastrowid,)
    ).fetchone()
    assert ligne is not None  # la transaction vient de l'insérer
    return dict(ligne)


def declencher_sauvegarde_locale(
    conn: sqlite3.Connection,
    *,
    utilisateur_id: int | None = None,
    dossier: Path | None = None,
) -> dict:
    """Copie la base ouverte vers ``CHEMIN_SAUVEGARDES`` et trace le résultat.

    Utilise l'API ``backup()`` de SQLite : sûre même pendant que le serveur
    écrit. Aucun chemin absolu n'est journalisé.
    """
    destination_dossier = Path(dossier or config.CHEMIN_SAUVEGARDES)
    destination_dossier.mkdir(parents=True, exist_ok=True)
    horodatage = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")
    destination = destination_dossier / f"pharmacie-{horodatage}.db"
    chemin_base = Path(config.CHEMIN_BASE)
    if not chemin_base.is_file():
        return enregistrer_evenement(
            conn,
            fichier=destination.name,
            succes=False,
            utilisateur_id=utilisateur_id,
        )
    source_conn = sqlite3.connect(str(chemin_base), timeout=5)
    dest_conn = sqlite3.connect(str(destination), timeout=5)
    try:
        source_conn.backup(dest_conn)
    except sqlite3.Error:
        dest_conn.close()
        source_conn.close()
        if destination.exists():
            destination.unlink(missing_ok=True)
        return enregistrer_evenement(
            conn,
            fichier=destination.name,
            succes=False,
            utilisateur_id=utilisateur_id,
        )
    finally:
        try:
            dest_conn.close()
        finally:
            source_conn.close()
    return enregistrer_evenement(
        conn,
        fichier=destination,
        succes=True,
        utilisateur_id=utilisateur_id,
    )
