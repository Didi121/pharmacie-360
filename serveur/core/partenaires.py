"""Partenaires : fournisseurs et clients (fiches légères)."""
from __future__ import annotations

import sqlite3

from .base_donnees import transaction
from .securite import journaliser_sans_commit


class ErreurPartenaire(Exception):
    """Problème métier sur un fournisseur ou un client."""


# --- Fournisseurs ----------------------------------------------------------

def lister_fournisseurs(conn: sqlite3.Connection) -> list[dict]:
    lignes = conn.execute(
        "SELECT * FROM fournisseurs ORDER BY nom COLLATE NOCASE"
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def ajouter_fournisseur(
    conn: sqlite3.Connection,
    nom: str,
    telephone: str = "",
    email: str = "",
    *,
    ifu_actif: bool = True,
    utilisateur_id: int | None = None,
) -> int:
    nom = nom.strip()
    if not nom:
        raise ErreurPartenaire("Le nom du fournisseur est obligatoire.")
    try:
        with transaction(conn):
            curseur = conn.execute(
                "INSERT INTO fournisseurs (nom, telephone, email, ifu_actif) VALUES (?, ?, ?, ?)",
                (nom, telephone.strip(), email.strip(), 1 if ifu_actif else 0),
            )
            journaliser_sans_commit(
                conn, utilisateur_id, "ajout_fournisseur", f"Ajout du fournisseur « {nom} »"
            )
        return curseur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise ErreurPartenaire(f"Le fournisseur « {nom} » existe déjà.") from exc


def modifier_fournisseur(
    conn: sqlite3.Connection,
    fournisseur_id: int,
    *,
    nom: str | None = None,
    telephone: str | None = None,
    email: str | None = None,
    ifu_actif: bool | None = None,
    utilisateur_id: int | None = None,
) -> dict:
    champs = {}
    if nom is not None:
        nom = nom.strip()
        if not nom:
            raise ErreurPartenaire("Le nom du fournisseur est obligatoire.")
        champs["nom"] = nom
    if telephone is not None:
        champs["telephone"] = telephone.strip()
    if email is not None:
        champs["email"] = email.strip()
    if ifu_actif is not None:
        # L'indicateur IFU décide du taux d'AIB sur les marchandises :
        # actif → 1 % du HT, désactivé → 5 % (chantier K, issue #33).
        champs["ifu_actif"] = 1 if ifu_actif else 0
    if not champs:
        raise ErreurPartenaire("Aucun champ à modifier.")
    assignments = ", ".join(f"{champ} = ?" for champ in champs)
    with transaction(conn):
        curseur = conn.execute(
            f"UPDATE fournisseurs SET {assignments} WHERE id = ?",
            (*champs.values(), fournisseur_id),
        )
        if curseur.rowcount == 0:
            raise ErreurPartenaire(f"Aucun fournisseur avec l'identifiant {fournisseur_id}.")
        journaliser_sans_commit(
            conn, utilisateur_id, "modification_fournisseur", f"Modification du fournisseur n°{fournisseur_id}"
        )
    return dict(conn.execute("SELECT * FROM fournisseurs WHERE id = ?", (fournisseur_id,)).fetchone())


def supprimer_fournisseur(
    conn: sqlite3.Connection,
    fournisseur_id: int,
    *,
    utilisateur_id: int | None = None,
) -> None:
    ligne = conn.execute("SELECT * FROM fournisseurs WHERE id = ?", (fournisseur_id,)).fetchone()
    if ligne is None:
        raise ErreurPartenaire(f"Aucun fournisseur avec l'identifiant {fournisseur_id}.")
    try:
        with transaction(conn):
            conn.execute("DELETE FROM fournisseurs WHERE id = ?", (fournisseur_id,))
            journaliser_sans_commit(
                conn, utilisateur_id, "suppression_fournisseur", f"Suppression de « {ligne['nom']} »"
            )
    except sqlite3.IntegrityError as exc:
        raise ErreurPartenaire(
            f"Impossible de supprimer « {ligne['nom']} » : des médicaments y sont rattachés."
        ) from exc


# --- Clients ---------------------------------------------------------------

def lister_clients(conn: sqlite3.Connection) -> list[dict]:
    lignes = conn.execute("SELECT * FROM clients ORDER BY nom COLLATE NOCASE").fetchall()
    return [dict(ligne) for ligne in lignes]


def trouver_ou_creer_client(
    conn: sqlite3.Connection,
    nom: str,
    telephone: str = "",
    *,
    utilisateur_id: int | None = None,
) -> int | None:
    """Cherche un client par nom+téléphone ; le crée si absent. Sans nom → None.

    L'écriture rejoint la transaction de l'appelant (elle n'est PAS validée
    ici) : dans une vente, le client et la vente sont enregistrés ensemble,
    ou pas du tout. (Un commit ici validerait prématurément le travail en
    cours de l'appelant — voir enregistrer_vente dans ventes.py.)
    """
    nom = nom.strip()
    if not nom:
        return None
    telephone = telephone.strip()
    ligne = conn.execute(
        "SELECT id FROM clients WHERE nom = ? AND telephone = ?", (nom, telephone)
    ).fetchone()
    if ligne:
        return ligne["id"]
    curseur = conn.execute(
        "INSERT INTO clients (nom, telephone) VALUES (?, ?)", (nom, telephone)
    )
    journaliser_sans_commit(
        conn, utilisateur_id, "ajout_client", f"Client « {nom} » ({telephone})"
    )
    return curseur.lastrowid


def supprimer_client(
    conn: sqlite3.Connection,
    client_id: int,
    *,
    utilisateur_id: int | None = None,
) -> None:
    ligne = conn.execute("SELECT * FROM clients WHERE id = ?", (client_id,)).fetchone()
    if ligne is None:
        raise ErreurPartenaire(f"Aucun client avec l'identifiant {client_id}.")
    try:
        with transaction(conn):
            conn.execute("DELETE FROM clients WHERE id = ?", (client_id,))
            journaliser_sans_commit(
                conn, utilisateur_id, "suppression_client", f"Suppression du client « {ligne['nom']} »"
            )
    except sqlite3.IntegrityError as exc:
        raise ErreurPartenaire(
            f"Impossible de supprimer « {ligne['nom']} » : des ventes lui sont rattachées."
        ) from exc
