"""Versionnage du schéma SQLite (chantier R, issue #46).

Le numéro de schéma vit dans ``PRAGMA user_version`` (entier géré par SQLite).
Les migrations sont numérotées, séquentielles et idempotentes : chacune
s'applique au plus une fois, dans une transaction logique, puis incrémente
``user_version``.

La version 1 correspond à l'état du schéma au moment de l'introduction de ce
module (novembre 2026) : les bases existantes sont simplement marquées à 1
après avoir rejoué les ALTER déjà idempotents de ``base_donnees._migrations``.
Les bases neuves passent par ``schema.sql`` puis la même migration 1.

La version 2 ajoute la table ``officine`` (identité locale, SA-01).
La version 3 ajoute la table ``licence_locale`` (SA-02), qui ne stocke que
l'empreinte SHA-256 de la clé et son aperçu.
La version 4 ajoute la table ``instantanes_sante`` (SA-03, 48 lignes au plus).
La version 5 ajoute la table ``evenements_sauvegarde`` (SA-04) : succès ou
échec, nom relatif, taille, empreinte SHA-256, code d'erreur fermé.
La version 6 ajoute la table ``file_remontee`` (SA-05) : clé d'idempotence
UNIQUE, type fermé, charge JSON, état d'envoi et compteur de tentatives.
La version 7 ajoute ``officine.cle_publique_console`` (SA-09) : clé Ed25519
de la console épinglée à l'activation, vide avant.
La version 8 ajoute ``journal.remonte_le`` (SA-11) : horodatage de la remontée
à la console, vide tant que la ligne n'a pas été copiée.
La version 9 ajoute ``officine.cle_publique_publication_console`` (SA-14) :
clé publique de publication des paquets, épinglée à l'activation.
La version 10 ajoute la table ``acces_maintenance`` (SA-16) : empreinte du
jeton uniquement, motif, ouverture, expiration et fermeture.
La version 11 ajoute index sur ``medicaments``, l'index FTS5 ``medicaments_fts``
et ses triggers (recherche catalogues volumineux).
La version 12 ajoute la table ``consentements`` (SA-18) : catégorie, auteur
figé, début, fin et révocation.
"""
from __future__ import annotations

import sqlite3

# Version courante du schéma. À incrémenter UNIQUEMENT en ajoutant une
# migration numérotée ci-dessous — jamais en réécrivant l'historique.
SCHEMA_VERSION = 12


def lire_version(conn: sqlite3.Connection) -> int:
    """Le numéro de schéma actuel de la base ouverte."""
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def _fixer_version(conn: sqlite3.Connection, version: int) -> None:
    # PRAGMA user_version = N n'accepte pas de paramètre lié : l'entier est
    # validé ici avant d'être interpolé.
    if not isinstance(version, int) or version < 0:
        raise ValueError("La version de schéma doit être un entier ≥ 0.")
    conn.execute(f"PRAGMA user_version = {version}")


def _migration_1(conn: sqlite3.Connection) -> None:
    """État courant du schéma (ALTER idempotents déjà connus)."""
    # Import local pour éviter une dépendance circulaire au chargement du module.
    from . import base_donnees
    base_donnees._migrations(conn)


def _migration_2(conn: sqlite3.Connection) -> None:
    """Identité locale de l'officine (SA-01) : table `officine`, une ligne.

    `CREATE TABLE IF NOT EXISTS` rend la migration rejouable sur une base déjà
    complète (le schéma courant est exécuté avant les migrations).
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS officine (
            id          INTEGER PRIMARY KEY CHECK (id = 1),
            id_public   TEXT NOT NULL UNIQUE,
            nom         TEXT NOT NULL DEFAULT '',
            ville       TEXT NOT NULL DEFAULT '',
            pays        TEXT NOT NULL DEFAULT 'Bénin',
            cree_le     TEXT NOT NULL DEFAULT (datetime('now')),
            modifie_le  TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )


def _migration_3(conn: sqlite3.Connection) -> None:
    """Licence locale (SA-02) : table `licence_locale`, une ligne.

    La clé en clair n'est jamais stockée : empreinte SHA-256 + 4 derniers
    caractères seulement. Aucun appel réseau n'est fait par cette migration.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS licence_locale (
            id          INTEGER PRIMARY KEY CHECK (id = 1),
            empreinte   TEXT NOT NULL,
            apercu      TEXT NOT NULL,
            formule     TEXT NOT NULL DEFAULT 'essai'
                        CHECK (formule IN ('essai', 'annuelle')),
            expire_le   TEXT NOT NULL DEFAULT '',
            statut      TEXT NOT NULL DEFAULT 'en_attente'
                        CHECK (statut IN ('absente', 'en_attente', 'active', 'expiree', 'suspendue')),
            verifiee_le TEXT NOT NULL DEFAULT '',
            cree_le     TEXT NOT NULL DEFAULT (datetime('now')),
            modifie_le  TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )


def _migration_4(conn: sqlite3.Connection) -> None:
    """Instantanés techniques de santé (SA-03) : table `instantanes_sante`.

    Le plafond de 48 lignes est appliqué à l'écriture par
    ``serveur/core/sante.py``. Aucune donnée métier, aucun texte d'exception.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS instantanes_sante (
            id                         INTEGER PRIMARY KEY AUTOINCREMENT,
            version_application        TEXT NOT NULL,
            version_schema             INTEGER NOT NULL CHECK (version_schema >= 0),
            etat                       TEXT NOT NULL DEFAULT 'ok'
                                       CHECK (etat IN ('ok', 'attention', 'erreur')),
            taille_base_octets         INTEGER NOT NULL CHECK (taille_base_octets >= 0),
            espace_disque_libre_octets INTEGER NOT NULL CHECK (espace_disque_libre_octets >= 0),
            file_attente               INTEGER NOT NULL DEFAULT 0 CHECK (file_attente >= 0),
            code_erreur                TEXT NOT NULL DEFAULT ''
                                       CHECK (code_erreur IN ('', 'sauvegarde_echouee', 'envoi_refuse')),
            cree_le                    TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )


def _migration_5(conn: sqlite3.Connection) -> None:
    """Trace locale des sauvegardes (SA-04) : table `evenements_sauvegarde`.

    Le nom du fichier est relatif et l'empreinte est un SHA-256. Aucun chemin
    absolu, aucun texte d'exception.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS evenements_sauvegarde (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            fichier       TEXT NOT NULL DEFAULT '',
            succes        INTEGER NOT NULL CHECK (succes IN (0, 1)),
            taille_octets INTEGER NOT NULL DEFAULT 0 CHECK (taille_octets >= 0),
            empreinte     TEXT NOT NULL DEFAULT '',
            code_erreur   TEXT NOT NULL DEFAULT ''
                          CHECK (code_erreur IN ('', 'sauvegarde_echouee')),
            cree_le       TEXT NOT NULL DEFAULT (datetime('now'))
        )
        """
    )


def _migration_6(conn: sqlite3.Connection) -> None:
    """File locale de remontée (SA-05) : table `file_remontee`.

    Aucun envoi réseau n'est fait ici. Une charge trop grosse (> 64 Ko) est
    conservée avec le code ``charge_trop_grosse`` et ne sera jamais envoyée :
    on ne coupe pas une remontée en silence.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS file_remontee (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            cle_idempotence      TEXT NOT NULL UNIQUE,
            type                 TEXT NOT NULL
                                 CHECK (type IN ('sante', 'sauvegarde', 'audit',
                                                 'licence', 'mise_a_jour', 'maintenance')),
            charge_json          TEXT NOT NULL DEFAULT '{}',
            cree_le              TEXT NOT NULL DEFAULT (datetime('now')),
            envoye_le            TEXT NOT NULL DEFAULT '',
            tentatives           INTEGER NOT NULL DEFAULT 0 CHECK (tentatives >= 0),
            prochaine_tentative  TEXT NOT NULL DEFAULT '',
            derniere_erreur_code TEXT NOT NULL DEFAULT ''
                                 CHECK (derniere_erreur_code IN
                                        ('', 'charge_trop_grosse', 'envoi_refuse',
                                         'reseau', 'licence_suspendue'))
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS file_remontee_a_envoyer
            ON file_remontee (envoye_le, prochaine_tentative)
        """
    )


def _migration_7(conn: sqlite3.Connection) -> None:
    """Clé publique de la console épinglée à l'activation (SA-09).

    La colonne reste vide tant que l'officine n'est pas activée. Une migration
    idempotente : une base neuve reçoit déjà la colonne par ``schema.sql``.
    """
    colonnes = {
        ligne["name"]
        for ligne in conn.execute("PRAGMA table_info(officine)").fetchall()
    }
    if "cle_publique_console" not in colonnes:
        conn.execute(
            "ALTER TABLE officine "
            "ADD COLUMN cle_publique_console TEXT NOT NULL DEFAULT ''"
        )


def _migration_8(conn: sqlite3.Connection) -> None:
    """Horodatage de remontée du journal d'audit (SA-11).

    La colonne reste vide tant que la ligne n'a pas été copiée sur la console.
    """
    colonnes = {
        ligne["name"]
        for ligne in conn.execute("PRAGMA table_info(journal)").fetchall()
    }
    if "remonte_le" not in colonnes:
        conn.execute(
            "ALTER TABLE journal ADD COLUMN remonte_le TEXT NOT NULL DEFAULT ''"
        )


def retirer_fts_medicaments(conn: sqlite3.Connection) -> None:
    """Retire l'index FTS avant toute reconstruction de la table ``medicaments``."""
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='medicaments_fts'"
    ).fetchone():
        return
    for trigger in ("medicaments_fts_ai", "medicaments_fts_ad", "medicaments_fts_au"):
        conn.execute(f"DROP TRIGGER IF EXISTS {trigger}")
    conn.execute("DROP TABLE IF EXISTS medicaments_fts")


def poser_fts_medicaments(conn: sqlite3.Connection) -> None:
    """Crée l'index FTS5 et le peuple depuis ``medicaments`` (idempotent)."""
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='medicaments_fts'"
    ).fetchone():
        return
    conn.execute(
        """
        CREATE VIRTUAL TABLE medicaments_fts USING fts5(
            nom, code, dosage, forme, dci,
            content='medicaments', content_rowid='id',
            tokenize='unicode61'
        )
        """
    )
    conn.executescript(
        """
        CREATE TRIGGER medicaments_fts_ai AFTER INSERT ON medicaments BEGIN
            INSERT INTO medicaments_fts(rowid, nom, code, dosage, forme, dci)
            VALUES (new.id, new.nom, new.code, new.dosage, new.forme, new.dci);
        END;
        CREATE TRIGGER medicaments_fts_ad AFTER DELETE ON medicaments BEGIN
            INSERT INTO medicaments_fts(medicaments_fts, rowid, nom, code, dosage, forme, dci)
            VALUES ('delete', old.id, old.nom, old.code, old.dosage, old.forme, old.dci);
        END;
        CREATE TRIGGER medicaments_fts_au AFTER UPDATE ON medicaments BEGIN
            INSERT INTO medicaments_fts(medicaments_fts, rowid, nom, code, dosage, forme, dci)
            VALUES ('delete', old.id, old.nom, old.code, old.dosage, old.forme, old.dci);
            INSERT INTO medicaments_fts(rowid, nom, code, dosage, forme, dci)
            VALUES (new.id, new.nom, new.code, new.dosage, new.forme, new.dci);
        END;
        """
    )
    conn.execute(
        """
        INSERT INTO medicaments_fts(rowid, nom, code, dosage, forme, dci)
        SELECT id, nom, code, dosage, forme, dci FROM medicaments
        """
    )


def _migration_11(conn: sqlite3.Connection) -> None:
    """Index catalogue + FTS5 pour la recherche médicaments."""
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_medicaments_code ON medicaments (code)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_medicaments_nom "
        "ON medicaments (nom COLLATE NOCASE)"
    )
    poser_fts_medicaments(conn)


def _migration_10(conn: sqlite3.Connection) -> None:
    """Accès maintenance temporaire (SA-16) : table ``acces_maintenance``.

    Le jeton en clair n'est jamais stocké : seule l'empreinte SHA-256 est
    conservée. L'auteur (id + nom) est figé à l'ouverture.
    """
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS acces_maintenance (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            auteur_id       INTEGER NOT NULL,
            auteur_nom      TEXT NOT NULL,
            motif           TEXT NOT NULL,
            ouvert_le       TEXT NOT NULL DEFAULT (datetime('now')),
            expire_le       TEXT NOT NULL,
            ferme_le        TEXT NOT NULL DEFAULT '',
            empreinte_jeton TEXT NOT NULL
        )
        """
    )


def _migration_9(conn: sqlite3.Connection) -> None:
    """Clé publique de publication de la console (SA-14).

    Épinglée à l'activation pour vérifier les manifestes de mise à jour.
    """
    colonnes = {
        ligne["name"]
        for ligne in conn.execute("PRAGMA table_info(officine)").fetchall()
    }
    if "cle_publique_publication_console" not in colonnes:
        conn.execute(
            "ALTER TABLE officine "
            "ADD COLUMN cle_publique_publication_console TEXT NOT NULL DEFAULT ''"
        )


def _migration_12(conn: sqlite3.Connection) -> None:
    """Consentements explicites du pharmacien (SA-18)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS consentements (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            categorie   TEXT NOT NULL CHECK (categorie IN ('ventes', 'clients', 'prix')),
            auteur_id   INTEGER NOT NULL,
            auteur_nom  TEXT NOT NULL,
            debut_le    TEXT NOT NULL,
            fin_le      TEXT NOT NULL,
            revoque_le  TEXT NOT NULL DEFAULT ''
        )
        """
    )


# Liste ordonnée : l'indice 0 = migration vers la version 1, etc.
_MIGRATIONS = (
    _migration_1,
    _migration_2,
    _migration_3,
    _migration_4,
    _migration_5,
    _migration_6,
    _migration_7,
    _migration_8,
    _migration_9,
    _migration_10,
    _migration_11,
    _migration_12,
)


def appliquer(conn: sqlite3.Connection) -> int:
    """Applique les migrations manquantes et renvoie la version finale.

    Relancer l'initialisation ne rejoue rien si ``user_version`` est déjà à jour.
    """
    version = lire_version(conn)
    if version > SCHEMA_VERSION:
        # Base plus récente que ce code : on n'y touche pas.
        return version
    while version < SCHEMA_VERSION:
        suivante = version + 1
        _MIGRATIONS[suivante - 1](conn)
        _fixer_version(conn, suivante)
        version = suivante
    return version
