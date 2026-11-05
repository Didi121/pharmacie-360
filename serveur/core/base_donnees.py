"""Gestion de la connexion à la base SQLite.

Une seule base, côté serveur. Le mode WAL permet de lire pendant qu'on écrit,
et les clés étrangères sont activées pour garantir l'intégrité des relations.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import config


def _chemin_schema() -> Path:
    return Path(__file__).resolve().parent / "schema.sql"


def connexion(chemin: Path | None = None) -> sqlite3.Connection:
    """Ouvre une connexion SQLite correctement configurée.

    - WAL : lectures et écritures simultanées sans blocage.
    - timeout : attend jusqu'à 5 s si la base est verrouillée (ex. la
      sauvegarde automatique en cours) au lieu d'échouer immédiatement.
    - foreign_keys : les relations entre tables sont vérifiées.
    - row_factory : chaque ligne se lit par nom de colonne (ligne["nom"]).
    """
    # config.CHEMIN_BASE est relu à chaque appel : les tests peuvent le rediriger
    # vers une base temporaire.
    chemin = chemin or config.CHEMIN_BASE
    chemin.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False : FastAPI peut exécuter une route asynchrone dans un
    # autre thread que la dépendance qui a ouvert la connexion. Sans danger ici :
    # chaque requête possède SA propre connexion (jamais d'accès concurrent).
    conn = sqlite3.connect(str(chemin), timeout=5, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def initialiser_base(chemin: Path | None = None) -> None:
    """Crée les tables si elles n'existent pas encore (sans rien écraser),
    puis applique les migrations légères (colonnes ajoutées au fil des versions)."""
    conn = connexion(chemin)
    try:
        conn.executescript(_chemin_schema().read_text(encoding="utf-8"))
        _migrations(conn)
        conn.commit()
    finally:
        conn.close()


# DDL de la table utilisateurs à jour (utilisée par la migration des rôles).
DDL_UTILISATEURS_NOUVEAU = """
CREATE TABLE utilisateurs_nouvelle (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    nom_utilisateur   TEXT NOT NULL UNIQUE,
    mot_de_passe_hash TEXT NOT NULL,
    role              TEXT NOT NULL CHECK (role IN ('pharmacien', 'vendeur', 'caissier', 'assistant')),
    peut_encaisser    INTEGER NOT NULL DEFAULT 1 CHECK (peut_encaisser IN (0, 1)),
    modules           TEXT NOT NULL DEFAULT '',
    modules_explicites INTEGER NOT NULL DEFAULT 0 CHECK (modules_explicites IN (0, 1)),
    permissions       TEXT NOT NULL DEFAULT '',
    permissions_explicites INTEGER NOT NULL DEFAULT 0 CHECK (permissions_explicites IN (0, 1)),
    actif             INTEGER NOT NULL DEFAULT 1 CHECK (actif IN (0, 1)),
    cree_le           TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# Chantier F (issue #16) : DDL de la table medicaments SANS la colonne
# `controle` (remplacée par la classification `liste`), utilisée par la
# migration qui reconstruit la table des bases existantes.
DDL_MEDICAMENTS_NOUVEAU = """
CREATE TABLE medicaments_nouvelle (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    code             TEXT NOT NULL UNIQUE,
    nom              TEXT NOT NULL,
    dosage           TEXT NOT NULL DEFAULT '',
    forme            TEXT NOT NULL DEFAULT '',
    prix_achat_min   INTEGER NOT NULL DEFAULT 0,
    prix_vente_min   INTEGER NOT NULL DEFAULT 0,
    stock            INTEGER NOT NULL DEFAULT 0,
    seuil_alerte     INTEGER NOT NULL DEFAULT 5,
    fournisseur_id   INTEGER REFERENCES fournisseurs(id),
    numero_lot       TEXT NOT NULL DEFAULT '',
    date_peremption  TEXT NOT NULL DEFAULT '',
    liste            TEXT NOT NULL DEFAULT '',
    tva_taux         INTEGER NOT NULL DEFAULT 0,
    dci              TEXT NOT NULL DEFAULT '',
    cree_le          TEXT NOT NULL DEFAULT (datetime('now')),
    modifie_le       TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

# Chantier F : valeur du champ `liste` donnée par la migration aux produits
# importés avec controle = 0. Décision utilisateur attendue (issue #16) :
# « 1 » (sur ordonnance), « 2 » (libre) ou vide (à classer plus tard).
# Tant que la réponse n'est pas tranchée, la valeur reste vide : aucun produit
# n'est classé à la place de l'utilisateur.
LISTE_PAR_DEFAUT_IMPORT = ""


def _migrations(conn: sqlite3.Connection) -> None:
    """Migrations légères : ajoute les colonnes manquantes aux bases existantes."""
    # Chantier B, PR 3 : le journal garde l'ancienne et la nouvelle quantité de
    # stock (avant/apres) pour chaque écriture qui fait bouger le stock.
    colonnes_journal = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(journal)")}
    if "avant" not in colonnes_journal:
        conn.execute("ALTER TABLE journal ADD COLUMN avant INTEGER")
    if "apres" not in colonnes_journal:
        conn.execute("ALTER TABLE journal ADD COLUMN apres INTEGER")
    colonnes = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(utilisateurs)")}
    if "peut_encaisser" not in colonnes:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN peut_encaisser INTEGER NOT NULL DEFAULT 1"
        )
    if "modules" not in colonnes:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN modules TEXT NOT NULL DEFAULT ''"
        )
    if "permissions" not in colonnes:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN permissions TEXT NOT NULL DEFAULT ''"
        )
    # 0 = préréglage du rôle (comportement d'origine), 1 = liste explicite.
    if "modules_explicites" not in colonnes:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN modules_explicites INTEGER NOT NULL DEFAULT 0"
        )
    if "permissions_explicites" not in colonnes:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN permissions_explicites INTEGER NOT NULL DEFAULT 0"
        )
    colonnes_ventes = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(lignes_vente)")}
    if "prix_achat_min" not in colonnes_ventes:
        conn.execute(
            "ALTER TABLE lignes_vente ADD COLUMN prix_achat_min INTEGER NOT NULL DEFAULT 0"
        )
    colonnes_medicaments = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(medicaments)")}
    if "tva_taux" not in colonnes_medicaments:
        conn.execute(
            "ALTER TABLE medicaments ADD COLUMN tva_taux INTEGER NOT NULL DEFAULT 0"
        )
    if "dci" not in colonnes_medicaments:
        conn.execute(
            "ALTER TABLE medicaments ADD COLUMN dci TEXT NOT NULL DEFAULT ''"
        )
    if "controle" in colonnes_medicaments:
        # Chantier F (issue #16) : le booléen `controle` est remplacé par la
        # classification réglementaire à trois listes. Les produits contrôlés
        # deviennent des stupéfiants ; les autres gardent une liste vide (décidé
        # par l'utilisateur : à classer plus tard — LISTE_PAR_DEFAUT_IMPORT).
        # La table est reconstruite SANS la colonne controle (procédure SQLite
        # standard, mêmes identifiants : les clés étrangères des autres tables
        # suivent).
        if "liste" not in colonnes_medicaments:
            conn.execute(
                "ALTER TABLE medicaments ADD COLUMN liste TEXT NOT NULL DEFAULT ''"
            )
        # Colonnes attendues par la nouvelle table (les très anciennes bases
        # peuvent ne pas toutes les avoir).
        colonnes_medicaments |= {"liste"}
        for colonne in ("fournisseur_id", "numero_lot", "date_peremption",
                        "tva_taux", "dci", "dosage", "forme", "cree_le", "modifie_le"):
            if colonne in colonnes_medicaments:
                continue
            if colonne in ("fournisseur_id",):
                conn.execute(f"ALTER TABLE medicaments ADD COLUMN {colonne} INTEGER")
            elif colonne in ("tva_taux",):
                conn.execute(
                    f"ALTER TABLE medicaments ADD COLUMN {colonne} INTEGER NOT NULL DEFAULT 0"
                )
            else:
                conn.execute(
                    f"ALTER TABLE medicaments ADD COLUMN {colonne} TEXT NOT NULL DEFAULT ''"
                )
        conn.execute(
            "UPDATE medicaments SET liste = 'stupéfiants' WHERE controle = 1 AND liste = ''"
        )
        if LISTE_PAR_DEFAUT_IMPORT:
            conn.execute(
                "UPDATE medicaments SET liste = ? WHERE controle = 0 AND liste = ''",
                (LISTE_PAR_DEFAUT_IMPORT,),
            )
        # SQLite ignore PRAGMA foreign_keys=OFF s'il y a déjà une transaction
        # ouverte (les ALTER / UPDATE ci-dessus en ont ouvert une). Il faut
        # valider d'abord, sinon le DROP TABLE medicaments échoue à cause des
        # lots / ventes / commandes qui référencent encore l'ancienne table.
        conn.commit()
        conn.execute("PRAGMA foreign_keys=OFF")
        try:
            conn.execute(DDL_MEDICAMENTS_NOUVEAU)
            conn.execute(
                "INSERT INTO medicaments_nouvelle "
                "(id, code, nom, dosage, forme, prix_achat_min, prix_vente_min, stock,"
                " seuil_alerte, fournisseur_id, numero_lot, date_peremption, liste,"
                " tva_taux, dci, cree_le, modifie_le) "
                "SELECT id, code, nom, dosage, forme, prix_achat_min, prix_vente_min, stock,"
                " seuil_alerte, fournisseur_id, numero_lot, date_peremption, liste,"
                " tva_taux, dci, cree_le, modifie_le FROM medicaments"
            )
            conn.execute("DROP TABLE medicaments")
            conn.execute("ALTER TABLE medicaments_nouvelle RENAME TO medicaments")
            conn.commit()
        finally:
            conn.execute("PRAGMA foreign_keys=ON")
    elif "liste" not in colonnes_medicaments:
        conn.execute(
            "ALTER TABLE medicaments ADD COLUMN liste TEXT NOT NULL DEFAULT ''"
        )
    colonnes_lignes = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(lignes_vente)")}
    if "tva_taux" not in colonnes_lignes:
        conn.execute(
            "ALTER TABLE lignes_vente ADD COLUMN tva_taux INTEGER NOT NULL DEFAULT 0"
        )
    colonnes_utilisateurs = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(utilisateurs)")}
    if "actif" not in colonnes_utilisateurs:
        conn.execute(
            "ALTER TABLE utilisateurs ADD COLUMN actif INTEGER NOT NULL DEFAULT 1"
        )
    # Chantier K (issue #33) : indicateur IFU du fournisseur — actif par défaut
    # (AIB marchandises à 1 %), désactivable par fiche (AIB à 5 %).
    colonnes_fournisseurs = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(fournisseurs)")}
    if "ifu_actif" not in colonnes_fournisseurs:
        conn.execute(
            "ALTER TABLE fournisseurs ADD COLUMN ifu_actif INTEGER NOT NULL DEFAULT 1"
        )
    # Le rôle « assistant » a été ajouté : si la contrainte CHECK des rôles est
    # l'ancienne (3 rôles), reconstruire la table (procédure SQLite standard).
    sql_table = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'utilisateurs'"
    ).fetchone()
    if sql_table and "assistant" not in (sql_table["sql"] or ""):
        conn.commit()
        conn.execute("PRAGMA foreign_keys=OFF")
        try:
            conn.execute(DDL_UTILISATEURS_NOUVEAU)
            conn.execute(
                "INSERT INTO utilisateurs_nouvelle "
                "(id, nom_utilisateur, mot_de_passe_hash, role, peut_encaisser, modules,"
                " modules_explicites, permissions, permissions_explicites, actif, cree_le) "
                "SELECT id, nom_utilisateur, mot_de_passe_hash, role, peut_encaisser, modules,"
                " modules_explicites, permissions, permissions_explicites, actif, cree_le "
                "FROM utilisateurs"
            )
            conn.execute("DROP TABLE utilisateurs")
            conn.execute("ALTER TABLE utilisateurs_nouvelle RENAME TO utilisateurs")
            conn.commit()
        finally:
            conn.execute("PRAGMA foreign_keys=ON")
    # Table lots : au premier démarrage, chaque article qui a encore un stock
    # réel reçoit un LOT D'OUVERTURE (jamais une remise à zéro).
    if conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'lots'"
    ).fetchone() is None:
        return
    nb_lots = conn.execute("SELECT COUNT(*) AS n FROM lots").fetchone()["n"]
    if nb_lots == 0:
        conn.execute(
            """
            INSERT INTO lots (medicament_id, numero_lot, date_peremption, quantite, prix_achat_min)
            SELECT id,
                   CASE WHEN numero_lot != '' THEN numero_lot ELSE 'OUVERTURE' END,
                   date_peremption,
                   stock,
                   prix_achat_min
            FROM medicaments
            WHERE stock > 0
            """
        )


@contextmanager
def transaction(conn: sqlite3.Connection, *, immediate: bool = False):
    """Valide toutes les écritures du bloc si tout se passe bien, sinon annule tout.

    sqlite3 ouvre une transaction implicite (DEFERRED) à la première écriture ;
    ce gestionnaire garantit qu'un ensemble d'écritures (ex. une vente complète)
    réussit entièrement ou pas du tout.

    immediate=True ouvre la transaction en BEGIN IMMEDIATE : le verrou
    d'écriture est pris DÈS l'ouverture, avant même la première lecture. Une
    seconde caisse ne peut donc plus lire un stock périmé pendant qu'une vente
    le modifie — la vente concurrente attend puis relit, ou échoue
    immédiatement si le verrou est déjà pris.
    """
    if immediate:
        conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except Exception:
        conn.rollback()
        raise
    else:
        conn.commit()
