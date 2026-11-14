"""Commandes fournisseurs : préparation, envoi, réception, suggestions, relances.

La suggestion de fin de journée propose la quantité à commander pour couvrir
le besoin estimé : besoin = max(seuil d'alerte × 2, ventes des 7 derniers jours).
Le fournisseur se choisit à la validation (UBIPHARM, LABOREX…), pas obligatoirement
avant sur la fiche produit.
"""
from __future__ import annotations

import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from . import fiscalite
from .base_donnees import transaction
from .securite import journaliser_sans_commit
from .stock import _stock_lots, _stock_total, _valider_date, prix_public, trouver_ou_creer_lot

STATUTS: tuple[str, ...] = ("brouillon", "envoyee", "recue")
DELAI_RELANCE_JOURS = 7

_horloge: Callable[[], datetime] = lambda: datetime.now(timezone.utc)


def fixer_horloge(fournisseur: Callable[[], datetime] | None) -> None:
    """Injecte l'horloge des relances (tests) ; None rétablit l'heure UTC."""
    global _horloge
    if fournisseur is None:
        _horloge = lambda: datetime.now(timezone.utc)
    else:
        _horloge = fournisseur


def reinitialiser_horloge() -> None:
    fixer_horloge(None)


def _maintenant() -> datetime:
    instant = _horloge()
    if instant.tzinfo is None:
        return instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(timezone.utc)


def _lire_instant(valeur: object) -> datetime | None:
    texte = str(valeur or "").strip().replace("T", " ")[:19]
    if not texte:
        return None
    try:
        return datetime.strptime(texte, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _est_en_retard(commande: dict, *, maintenant: datetime, jours: int) -> bool:
    if commande.get("statut") != "envoyee":
        return False
    envoye = _lire_instant(commande.get("envoye_le"))
    if envoye is None:
        return False
    return maintenant - envoye >= timedelta(days=jours)


class ErreurCommande(Exception):
    """Problème métier sur une commande."""


# --- Suggestions -------------------------------------------------------------

def suggestions(conn: sqlite3.Connection) -> list[dict]:
    """Les produits à commander, avec la quantité suggérée.

    Un produit sans fournisseur apparaît quand même : l'opérateur choisit le
    grossiste au moment de valider. Les références du catalogue jamais reçues,
    jamais vendues et sans fournisseur (import BDPM fantôme) sont exclues pour
    ne pas noyer l'écran sous 12 000 lignes.
    """
    lignes = conn.execute(
        f"""
        SELECT m.id, m.code, m.nom, {_stock_lots('m')} AS stock, m.seuil_alerte,
               m.fournisseur_id, f.nom AS fournisseur_nom,
               COALESCE(SUM(CASE WHEN v.statut = 'validee' AND v.cree_le >= datetime('now', '-7 days')
                                 THEN l.quantite ELSE 0 END), 0) AS ventes_7j,
               EXISTS (SELECT 1 FROM lots lo WHERE lo.medicament_id = m.id) AS a_deja_eu_lot
        FROM medicaments m
        LEFT JOIN fournisseurs f ON f.id = m.fournisseur_id
        LEFT JOIN lignes_vente l ON l.medicament_id = m.id
        LEFT JOIN ventes v ON v.id = l.vente_id
        GROUP BY m.id
        ORDER BY m.nom COLLATE NOCASE
        """
    ).fetchall()
    resultat: list[dict] = []
    for ligne in lignes:
        besoin = max(ligne["seuil_alerte"] * 2, ligne["ventes_7j"])
        a_commander = max(0, besoin - ligne["stock"])
        if a_commander <= 0:
            continue
        # Catalogue importé jamais touché : pas dans les suggestions.
        if (
            ligne["fournisseur_id"] is None
            and ligne["ventes_7j"] == 0
            and ligne["stock"] == 0
            and not ligne["a_deja_eu_lot"]
        ):
            continue
        resultat.append({
            "medicament_id": ligne["id"],
            "code": ligne["code"],
            "nom": ligne["nom"],
            "stock": ligne["stock"],
            "seuil_alerte": ligne["seuil_alerte"],
            "ventes_7j": ligne["ventes_7j"],
            "besoin": besoin,
            "a_commander": a_commander,
            "fournisseur_id": ligne["fournisseur_id"],
            "fournisseur_nom": ligne["fournisseur_nom"] or "",
        })
    return resultat


# --- Commandes ---------------------------------------------------------------

def _lignes_validees(conn: sqlite3.Connection, lignes: list[dict]) -> list[dict]:
    """Valide les lignes d'une commande avant toute écriture (tout ou rien).

    Renvoie une liste normalisée {medicament_id, quantite} : identifiants
    entiers, quantités strictement positives et articles existants.
    """
    preparees: list[dict] = []
    for ligne in lignes:
        try:
            medicament_id = int(ligne["medicament_id"])
            quantite = int(ligne["quantite"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ErreurCommande(
                "Chaque ligne doit contenir medicament_id et quantite (entiers)."
            ) from exc
        if quantite <= 0:
            raise ErreurCommande("La quantité doit être un entier strictement positif.")
        medicament = conn.execute(
            "SELECT id, nom FROM medicaments WHERE id = ?", (medicament_id,)
        ).fetchone()
        if medicament is None:
            raise ErreurCommande(f"Aucun médicament avec l'identifiant {medicament_id}.")
        preparees.append({"medicament_id": medicament_id, "quantite": quantite})
    return preparees


def creer_commande(
    conn: sqlite3.Connection,
    fournisseur_id: int,
    lignes: list[dict],
    *,
    utilisateur_id: int | None = None,
    memoriser_fournisseur: bool = False,
) -> dict:
    """Crée une commande « brouillon » chez un fournisseur.

    Si memoriser_fournisseur est vrai, chaque article de la commande reçoit
    ce fournisseur comme fournisseur habituel (prochaines suggestions).
    """
    fournisseur = conn.execute(
        "SELECT * FROM fournisseurs WHERE id = ?", (fournisseur_id,)
    ).fetchone()
    if fournisseur is None:
        raise ErreurCommande(f"Aucun fournisseur avec l'identifiant {fournisseur_id}.")
    if not lignes:
        raise ErreurCommande("La commande est vide.")
    preparees = _lignes_validees(conn, lignes)
    with transaction(conn):
        curseur = conn.execute(
            "INSERT INTO commandes (fournisseur_id) VALUES (?)", (fournisseur_id,)
        )
        commande_id = curseur.lastrowid
        for ligne in preparees:
            conn.execute(
                "INSERT INTO lignes_commande (commande_id, medicament_id, quantite) VALUES (?, ?, ?)",
                (commande_id, ligne["medicament_id"], ligne["quantite"]),
            )
            if memoriser_fournisseur:
                conn.execute(
                    "UPDATE medicaments SET fournisseur_id = ?, modifie_le = datetime('now') "
                    "WHERE id = ?",
                    (fournisseur_id, ligne["medicament_id"]),
                )
        journaliser_sans_commit(
            conn, utilisateur_id, "creation_commande",
            f"Commande n°{commande_id} chez « {fournisseur['nom']} » ({len(preparees)} ligne(s))",
        )
    return obtenir_commande(conn, commande_id)


def modifier_commande_brouillon(
    conn: sqlite3.Connection,
    commande_id: int,
    fournisseur_id: int,
    lignes: list[dict],
    *,
    utilisateur_id: int | None = None,
    memoriser_fournisseur: bool = False,
) -> dict:
    """Modifie une commande encore en brouillon (fournisseur et lignes).

    La disponibilité change souvent après la préparation : l'opérateur peut
    changer de grossiste, ajuster les quantités, retirer un article ou en
    ajouter. Les lignes sont REMPLACÉES par celles fournies ; le stock n'est
    jamais touché tant que la commande n'est pas réceptionnée. Une commande
    déjà envoyée ou reçue est refusée.
    """
    commande = obtenir_commande(conn, commande_id)
    if commande["statut"] != "brouillon":
        raise ErreurCommande(
            "Seule une commande en brouillon peut être modifiée "
            f"(statut actuel : « {commande['statut']} »)."
        )
    fournisseur = conn.execute(
        "SELECT * FROM fournisseurs WHERE id = ?", (fournisseur_id,)
    ).fetchone()
    if fournisseur is None:
        raise ErreurCommande(f"Aucun fournisseur avec l'identifiant {fournisseur_id}.")
    if not lignes:
        raise ErreurCommande("La commande est vide.")
    preparees = _lignes_validees(conn, lignes)
    with transaction(conn):
        conn.execute(
            "UPDATE commandes SET fournisseur_id = ? WHERE id = ?",
            (fournisseur_id, commande_id),
        )
        conn.execute("DELETE FROM lignes_commande WHERE commande_id = ?", (commande_id,))
        for ligne in preparees:
            conn.execute(
                "INSERT INTO lignes_commande (commande_id, medicament_id, quantite) VALUES (?, ?, ?)",
                (commande_id, ligne["medicament_id"], ligne["quantite"]),
            )
            if memoriser_fournisseur:
                conn.execute(
                    "UPDATE medicaments SET fournisseur_id = ?, modifie_le = datetime('now') "
                    "WHERE id = ?",
                    (fournisseur_id, ligne["medicament_id"]),
                )
        details = f"Modification de la commande n°{commande_id} ({len(preparees)} ligne(s))"
        if int(fournisseur_id) != int(commande["fournisseur_id"]):
            details += (
                f" : fournisseur « {commande['fournisseur_nom']} » → « {fournisseur['nom']} »"
            )
        journaliser_sans_commit(conn, utilisateur_id, "modification_commande", details)
    return obtenir_commande(conn, commande_id)


def lister_commandes(conn: sqlite3.Connection) -> list[dict]:
    lignes = conn.execute(
        """
        SELECT c.id, c.statut, c.cree_le, c.envoye_le, f.nom AS fournisseur_nom,
               COUNT(l.id) AS nb_lignes, COALESCE(SUM(l.quantite), 0) AS nb_articles
        FROM commandes c
        JOIN fournisseurs f ON f.id = c.fournisseur_id
        LEFT JOIN lignes_commande l ON l.commande_id = c.id
        GROUP BY c.id
        ORDER BY c.id DESC
        """
    ).fetchall()
    maintenant = _maintenant()
    resultat = []
    for ligne in lignes:
        commande = dict(ligne)
        commande["en_retard"] = _est_en_retard(
            commande, maintenant=maintenant, jours=DELAI_RELANCE_JOURS
        )
        resultat.append(commande)
    return resultat


def relances(conn: sqlite3.Connection, *, jours: int = DELAI_RELANCE_JOURS) -> list[dict]:
    """Commandes envoyées et non reçues depuis au moins ``jours`` jours."""
    maintenant = _maintenant()
    attente = []
    for commande in lister_commandes(conn):
        if not _est_en_retard(commande, maintenant=maintenant, jours=jours):
            continue
        envoye = _lire_instant(commande.get("envoye_le"))
        assert envoye is not None
        commande["jours_attente"] = (maintenant - envoye).days
        attente.append(commande)
    attente.sort(key=lambda item: item["jours_attente"], reverse=True)
    return attente


def obtenir_commande(conn: sqlite3.Connection, commande_id: int) -> dict:
    commande = conn.execute(
        """
        SELECT c.*, f.nom AS fournisseur_nom
        FROM commandes c JOIN fournisseurs f ON f.id = c.fournisseur_id
        WHERE c.id = ?
        """,
        (commande_id,),
    ).fetchone()
    if commande is None:
        raise ErreurCommande(f"Aucune commande avec l'identifiant {commande_id}.")
    lignes = conn.execute(
        """
        SELECT l.quantite, m.id AS medicament_id, m.code, m.nom
        FROM lignes_commande l JOIN medicaments m ON m.id = l.medicament_id
        WHERE l.commande_id = ?
        """,
        (commande_id,),
    ).fetchall()
    return {**dict(commande), "lignes": [dict(ligne) for ligne in lignes]}


def changer_statut(
    conn: sqlite3.Connection,
    commande_id: int,
    statut: str,
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Fait avancer une commande : brouillon → envoyee (seul passage autorisé ici).

    La réception ne passe plus par ce chemin : seule receptionner_commande()
    fait entrer les articles en stock, avec un numéro de lot et une date de
    péremption obligatoires. envoye_le n'est écrit qu'à l'envoi, plus jamais
    réécrit à la réception.
    """
    if statut not in STATUTS:
        raise ErreurCommande(f"Statut inconnu : {statut}.")
    if statut == "recue":
        raise ErreurCommande(
            "Utiliser « réceptionner » : les quantités reçues entrent en stock "
            "avec un numéro de lot et une date de péremption obligatoires."
        )
    commande = obtenir_commande(conn, commande_id)
    ordre = {s: i for i, s in enumerate(STATUTS)}
    if ordre[statut] <= ordre[commande["statut"]]:
        raise ErreurCommande(
            f"Impossible de passer de « {commande['statut']} » à « {statut} »."
        )
    with transaction(conn):
        conn.execute(
            "UPDATE commandes SET statut = 'envoyee', envoye_le = datetime('now') WHERE id = ?",
            (commande_id,),
        )
        journaliser_sans_commit(
            conn, utilisateur_id, "commande_envoyee",
            f"Commande n°{commande_id} : statut « envoyee »",
        )
    return obtenir_commande(conn, commande_id)


def supprimer_commande(
    conn: sqlite3.Connection,
    commande_id: int,
    *,
    utilisateur_id: int | None = None,
) -> None:
    """Supprime une commande encore en brouillon (les autres restent dans l'historique)."""
    commande = obtenir_commande(conn, commande_id)
    if commande["statut"] != "brouillon":
        raise ErreurCommande("Seule une commande en brouillon peut être supprimée.")
    with transaction(conn):
        conn.execute("DELETE FROM commandes WHERE id = ?", (commande_id,))
        journaliser_sans_commit(
            conn, utilisateur_id, "suppression_commande", f"Suppression de la commande n°{commande_id}"
        )


def _entier_prix(valeur: object, libelle: str) -> int:
    """Refuse tout ce qui n'est pas un entier positif ou nul (prix d'une ligne)."""
    if isinstance(valeur, bool) or not isinstance(valeur, int) or valeur < 0:
        raise ErreurCommande(f"{libelle} doit être un entier positif ou nul.")
    return valeur


def receptionner_commande(
    conn: sqlite3.Connection,
    commande_id: int,
    lignes: list[dict],
    *,
    utilisateur_id: int | None = None,
    appliquer_prix_achat: bool = True,
) -> dict:
    """Réceptionne une commande émise : les quantités RÉELLEMENT livrées entrent en stock.

    lignes : liste de {"medicament_id": int, "quantite": int, "numero_lot": str,
    "date_peremption": str} + champs facultatifs du chantier K (issue #33) :
    "prix_achat_min", "prix_vente_min" (prix public), "montant_ht_min". Le
    numéro de lot ET la date de péremption sont obligatoires sur chaque ligne :
    chaque réception crée (ou complète) un lot dédié — un nouveau lot n'écrase
    plus jamais le lot précédent. envoye_le n'est pas réécrit. Chaque réception
    est journalisée avec le numéro de commande et la traçabilité (lot + péremption).

    En UNE seule validation : le prix d'achat saisi met à jour le produit et le
    prix_achat_min du lot ; le prix public saisi est conservé exactement (vide +
    achat saisi → achat × 1,31) ; le montant HT saisi (ou calculé quantité ×
    achat appliqué) donne TVA, AIB (selon l'IFU du fournisseur de la commande)
    et TTC, enregistrés dans la même transaction (table factures_fournisseurs).

    appliquer_prix_achat=False (compte sans « voir_prix_achat ») : la réception
    reste possible mais les prix d'achat et le HT envoyés sont ignorés.
    """
    commande = obtenir_commande(conn, commande_id)
    if commande["statut"] != "envoyee":
        raise ErreurCommande("Seule une commande « envoyee » peut être réceptionnée.")
    if not lignes:
        raise ErreurCommande("La réception est vide.")
    medicaments_commande = {l["medicament_id"] for l in commande["lignes"]}
    # Prix facultatifs validés AVANT la transaction (tout ou rien) ; sans la
    # permission « voir_prix_achat », l'achat et le HT envoyés sont ignorés.
    lignes_preparees: list[dict] = []
    for ligne in lignes:
        try:
            medicament_id = int(ligne["medicament_id"])
            quantite = int(ligne["quantite"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ErreurCommande(
                "Chaque ligne doit contenir medicament_id et quantite (entiers)."
            ) from exc
        prix_achat = ligne.get("prix_achat_min")
        prix_vente = ligne.get("prix_vente_min")
        montant_ht = ligne.get("montant_ht_min")
        tva_ligne = ligne.get("tva_ligne")
        if prix_achat is not None:
            prix_achat = _entier_prix(prix_achat, "Le prix d'achat")
        if prix_vente is not None:
            prix_vente = _entier_prix(prix_vente, "Le prix de vente")
        if montant_ht is not None:
            montant_ht = _entier_prix(montant_ht, "Le montant HT")
        if tva_ligne is not None:
            if isinstance(tva_ligne, bool) or not isinstance(tva_ligne, int):
                raise ErreurCommande("Le taux de TVA de la ligne doit être un entier.")
            tva_ligne = int(tva_ligne)
        if not appliquer_prix_achat:
            prix_achat = None
            montant_ht = None
        lignes_preparees.append({
            "medicament_id": medicament_id,
            "quantite": quantite,
            "numero_lot": str(ligne.get("numero_lot", "")).strip(),
            "date_peremption": str(ligne.get("date_peremption", "")).strip(),
            "prix_achat_min": prix_achat,
            "prix_vente_min": prix_vente,
            "montant_ht_min": montant_ht,
            "tva_ligne": tva_ligne,
        })
    # L'AIB suit l'IFU du fournisseur de la COMMANDE (la facture est la sienne).
    ifu_actif = fiscalite.ifu_fournisseur_connu(conn, commande["fournisseur_id"])
    montants_lignes: list[dict] = []
    with transaction(conn, immediate=True):
        # La facture fournisseur de la réception : une seule pour toute la
        # commande, ses lignes sont ajoutées au fil des lots reçus.
        facture_id = fiscalite.creer_facture_sans_commit(
            conn, commande_id=commande_id, fournisseur_id=commande["fournisseur_id"],
            utilisateur_id=utilisateur_id,
        )
        for ligne in lignes_preparees:
            medicament_id = ligne["medicament_id"]
            quantite = ligne["quantite"]
            if medicament_id not in medicaments_commande:
                raise ErreurCommande(
                    f"L'article n°{medicament_id} ne fait pas partie de la commande n°{commande_id}."
                )
            if quantite <= 0:
                raise ErreurCommande("La quantité reçue doit être un entier strictement positif.")
            medicament = conn.execute(
                "SELECT * FROM medicaments WHERE id = ?", (medicament_id,)
            ).fetchone()
            lot = ligne["numero_lot"]
            peremption = ligne["date_peremption"]
            if not lot:
                raise ErreurCommande(
                    f"Ligne « {medicament['nom']} » : le numéro de lot est obligatoire."
                )
            if not peremption:
                raise ErreurCommande(
                    f"Ligne « {medicament['nom']} » : la date de péremption est obligatoire."
                )
            peremption = _valider_date(peremption)
            # Prix appliqués à la ligne : l'achat saisi (ou l'existant), et la
            # vente saisie — sinon recalculée × 1,31 si un achat est saisi.
            achat_final = (
                medicament["prix_achat_min"]
                if ligne["prix_achat_min"] is None
                else ligne["prix_achat_min"]
            )
            if ligne["prix_vente_min"] is not None:
                vente_final = ligne["prix_vente_min"]
            elif ligne["prix_achat_min"] is not None:
                vente_final = prix_public(achat_final)
            else:
                vente_final = medicament["prix_vente_min"]
            # L'ancien stock est relu DANS la transaction (verrou déjà pris) :
            # la valeur journalisée (avant) précède bien la ligne de réception.
            avant = _stock_total(conn, medicament_id)
            # La quantité reçue entre dans un LOT (le lot de la réception, ou un
            # nouveau lot si ce numéro n'existe pas encore pour l'article).
            lot_id = trouver_ou_creer_lot(
                conn, medicament_id, lot, peremption,
                prix_achat_min=achat_final,
            )
            conn.execute(
                "UPDATE lots SET quantite = quantite + ?, prix_achat_min = ? WHERE id = ?",
                (quantite, achat_final, lot_id),
            )
            if ligne["prix_achat_min"] is not None or ligne["prix_vente_min"] is not None:
                conn.execute(
                    "UPDATE medicaments SET prix_achat_min = ?, prix_vente_min = ? WHERE id = ?",
                    (achat_final, vente_final, medicament_id),
                )
            conn.execute(
                """
                UPDATE medicaments SET numero_lot = ?, date_peremption = ?,
                       modifie_le = datetime('now')
                WHERE id = ?
                """,
                (lot, peremption, medicament_id),
            )
            apres = avant + quantite
            # Facture fournisseur : HT saisi ou calculé (quantité × achat appliqué),
            # puis TVA, AIB et TTC enregistrés dans la même transaction.
            montant_ht = (
                quantite * achat_final
                if ligne["montant_ht_min"] is None
                else ligne["montant_ht_min"]
            )
            try:
                tva_effective, libelle_tva = fiscalite.resoudre_tva_ligne(
                    medicament["tva_taux"], ligne["tva_ligne"]
                )
            except ValueError as exc:
                raise ErreurCommande(str(exc)) from exc
            montants = fiscalite.enregistrer_ligne_facture_sans_commit(
                conn, facture_id=facture_id, medicament_id=medicament_id,
                quantite=quantite, prix_achat_min=achat_final,
                tva_taux_produit=tva_effective, montant_ht_min=montant_ht,
                ifu_actif=ifu_actif,
            )
            montants_lignes.append(montants)
            # Le journal porte la réception (avant/apres), les changements de
            # prix (ancien → nouveau) et les montants fiscaux de la ligne.
            details = (
                f"Réception commande n°{commande_id} : +{quantite} pour « {medicament['nom']} »"
                f" (stock {avant} → {apres}, lot {lot}, péremption {peremption})"
            )
            changements = []
            if (
                ligne["prix_achat_min"] is not None
                and ligne["prix_achat_min"] != medicament["prix_achat_min"]
            ):
                changements.append(
                    f"prix d'achat : {medicament['prix_achat_min']} → {achat_final}"
                )
            if vente_final != medicament["prix_vente_min"]:
                changements.append(
                    f"prix de vente : {medicament['prix_vente_min']} → {vente_final}"
                )
            if ligne["tva_ligne"] is not None:
                changements.append(f"TVA ligne : {libelle_tva}")
            if changements:
                details += " (" + "; ".join(changements) + ")"
            if montant_ht > 0:
                details += (
                    f" — facture fournisseur : HT {montants['montant_ht_min']}, "
                    f"TVA {montants['tva_min']}, AIB {montants['aib_min']}, "
                    f"TTC {montants['ttc_min']}"
                )
            journaliser_sans_commit(
                conn, utilisateur_id, "reception_commande", details,
                avant=avant, apres=apres,
            )
        # La commande passe « recue » sans réécrire envoye_le (l'heure d'envoi
        # reste celle du passage à « envoyee »).
        conn.execute(
            "UPDATE commandes SET statut = 'recue' WHERE id = ?",
            (commande_id,),
        )
        totaux = fiscalite.cloturer_facture_sans_commit(conn, facture_id, montants_lignes)
    resultat = obtenir_commande(conn, commande_id)
    resultat["fiscal"] = totaux
    return resultat
