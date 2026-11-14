"""Ventes : enregistrement d'un panier, décrément du stock, historique, statistiques.

Une vente est UNE transaction : soit tout est enregistré (la vente, ses lignes,
la décrémentation du stock, la facture interne et l'entrée d'audit), soit rien.
"""
from __future__ import annotations

import sqlite3

from . import config, facturation, horloge, licence, partenaires, registre, stock
from .base_donnees import transaction
from .securite import journaliser_sans_commit

MODES_PAIEMENT: tuple[str, ...] = ("especes", "momo", "carte")


def taux_ligne(tva_taux: int) -> float:
    """Le taux effectif d'une ligne (chantier G) : -1 = exonéré ; seul un taux
    explicite (1..100) est taxé. 0 n'a plus aucun sens : il n'est jamais taxé
    (et n'existe plus en base après la migration)."""
    if tva_taux is None or tva_taux <= 0:
        return 0.0
    return tva_taux / 100


def decomposition_ttc(total_ttc_min: int, taux: float | None = None) -> dict:
    """Décompose un total TTC en HT / TVA (TVA « en dedans »), en francs entiers.

    HT = arrondi au franc de TTC × 100 / (100 + taux %). La moitié est
    arrondie vers le haut, comme l'AIB et la TVA des factures fournisseurs
    (jamais l'arrondi bancaire de ``round`` sur un flottant, qui écarte
    d'un franc dès qu'un taux explicite tombe juste sur x,5 — par exemple
    15 FCFA à 20 %). TVA = TTC − HT.
    """
    if taux is None:
        taux_pourcent = config.TVA_TAUX_POURCENT
    else:
        taux_pourcent = int(round(taux * 100))
    if taux_pourcent <= 0:
        return {"ht_min": total_ttc_min, "tva_min": 0, "ttc_min": total_ttc_min}
    denominateur = 100 + taux_pourcent
    ht = (total_ttc_min * 100 + denominateur // 2) // denominateur
    return {"ht_min": ht, "tva_min": total_ttc_min - ht, "ttc_min": total_ttc_min}


class ErreurVente(Exception):
    """Problème métier sur une vente (panier vide, stock insuffisant…)."""


class ErreurControle(ErreurVente):
    """Vente d'un stupéfiant (liste = « stupéfiants ») sans habilitation."""


def enregistrer_vente(
    conn: sqlite3.Connection,
    lignes: list[dict],
    utilisateur_id: int,
    *,
    client_nom: str = "",
    client_telephone: str = "",
    mode_paiement: str = "especes",
    reference_paiement: str = "",
    autorise_controles: bool = False,
) -> dict:
    """Enregistre une vente complète et renvoie son détail (avec facture).

    lignes : liste de {"medicament_id": int, "quantite": int,
    "ordonnance": dict} — l'ordonnance (grille officielle) est exigée pour
    chaque ligne dont le produit est un stupéfiant (liste = « stupéfiants »).
    Les doublons d'un même article sont additionnés AVANT la vérification du
    stock : on ne peut jamais vendre plus que ce qui est réellement disponible.
    Une ligne dont le prix de vente est 0 est REFUSÉE (chantier G) : plus
    aucune vente ne part à facture nulle.
    Chaque vente validée reçoit une facture interne (compteur local F-AAAA-
    NNNNNNNNN, année de l'horloge Africa/Porto-Novo — pas une MECeF).

    Stupéfiants (chantier F, issue #16) : la grille officielle (ordonnance,
    prescripteur, malade…) doit être complète et chaque ligne vendue écrit une
    ligne du registre append-only — le tout DANS la même transaction : si la
    ligne de registre ne s'écrit pas, la vente n'existe pas et le stock ne
    bouge pas.
    """
    # La licence est vérifiée AVANT la transaction : un refus ne doit écrire
    # ni vente, ni ligne de vente, ni mouvement de stock, ni ligne de journal.
    licence.verifier_vente(conn)

    if not lignes:
        raise ErreurVente("Le panier est vide.")
    if mode_paiement not in MODES_PAIEMENT:
        raise ErreurVente(
            f"Mode de paiement inconnu : {mode_paiement}. "
            f"Modes possibles : {', '.join(MODES_PAIEMENT)}."
        )

    # 1) Agréger les quantités par médicament, en validant chaque ligne.
    # L'ordonnance d'une ligne contrôlée suit l'agrégat (la première saisie).
    panier: dict[int, dict] = {}
    for ligne in lignes:
        try:
            medicament_id = int(ligne["medicament_id"])
            quantite = int(ligne["quantite"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ErreurVente(
                "Chaque ligne doit contenir medicament_id et quantite (entiers)."
            ) from exc
        if quantite <= 0:
            raise ErreurVente("La quantité doit être un entier strictement positif.")
        agregat = panier.setdefault(
            medicament_id, {"quantite": 0, "ordonnance": None}
        )
        agregat["quantite"] += quantite
        if agregat["ordonnance"] is None:
            agregat["ordonnance"] = ligne.get("ordonnance")

    # 2) Vérifier tout le panier AVANT d'écrire, puis tout écrire d'un bloc.
    # Le verrou est pris dès l'ouverture (BEGIN IMMEDIATE) : une seconde caisse
    # ne peut pas lire ni écrire le stock pendant que cette vente se déroule.
    # La sortie de stock n'a lieu que si la garde de l'UPDATE (stock >= quantité)
    # accepte l'écriture (rowcount == 1) : le stock ne peut jamais devenir négatif.
    with transaction(conn, immediate=True):
        total_min = 0
        detail: list[tuple[dict, int, dict | None]] = []
        for medicament_id, agregat in panier.items():
            quantite = agregat["quantite"]
            try:
                medicament = stock.obtenir_medicament(conn, medicament_id)
            except stock.MedicamentIntrouvable as exc:
                raise ErreurVente(str(exc)) from exc
            # Chantier G (issue #17) : une vente dont le prix de vente est 0
            # partait à facture nulle — elle est désormais refusée, AVANT toute
            # écriture (la transaction n'a encore rien fait).
            if medicament["prix_vente_min"] <= 0:
                raise ErreurVente(
                    f"« {medicament['nom']} » n'a pas de prix de vente : "
                    "vente refusée (saisissez d'abord un prix avant de vendre)."
                )
            # Règle réglementaire : stupéfiants (liste = « stupéfiants »)
            # réservés aux comptes habilités.
            if medicament["liste"] == "stupéfiants" and not autorise_controles:
                raise ErreurControle(
                    f"« {medicament['nom']} » est un stupéfiant : "
                    "vente réservée aux comptes habilités."
                )
            ordonnance = None
            if medicament["liste"] == "stupéfiants":
                # Chantier F : la grille officielle doit être complète AVANT
                # toute écriture (tout est refusé, stock compris).
                try:
                    ordonnance = registre.valider_ordonnance(
                        agregat["ordonnance"], medicament["nom"]
                    )
                except registre.ErreurRegistre as exc:
                    raise ErreurVente(str(exc)) from exc
            total_min += medicament["prix_vente_min"] * quantite
            detail.append((medicament, quantite, ordonnance))

        client_id = partenaires.trouver_ou_creer_client(
            conn, client_nom, client_telephone, utilisateur_id=utilisateur_id
        )
        curseur = conn.execute(
            """
            INSERT INTO ventes (utilisateur_id, client_id, total_min, mode_paiement, reference_paiement)
            VALUES (?, ?, ?, ?, ?)
            """,
            (utilisateur_id, client_id, total_min, mode_paiement, reference_paiement.strip()),
        )
        vente_id = curseur.lastrowid
        # La date de dispensation du registre = la date de la vente elle-même
        # (relue dans la table, pas recalculée : une seule vérité).
        date_dispensation = conn.execute(
            "SELECT cree_le FROM ventes WHERE id = ?", (vente_id,)
        ).fetchone()["cree_le"]
        # L'auteur du registre : identifiant ET nom recopiés en texte.
        auteur = conn.execute(
            "SELECT nom_utilisateur FROM utilisateurs WHERE id = ?",
            (utilisateur_id,),
        ).fetchone()
        auteur_nom = auteur["nom_utilisateur"] if auteur else ""
        sorties: list[dict] = []
        for medicament, quantite, ordonnance in detail:
            conn.execute(
                """
                INSERT INTO lignes_vente (vente_id, medicament_id, quantite, prix_unitaire_min, prix_achat_min, tva_taux)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (vente_id, medicament["id"], quantite,
                 medicament["prix_vente_min"], medicament["prix_achat_min"],
                 medicament["tva_taux"]),
            )
            # Sortie FEFO : le lot qui périme en premier sort d'abord.
            # Un lot périmé refuse la vente tant qu'il n'est pas écarté.
            try:
                lots_consommes = stock.sortir_lots_fefo(
                    conn, medicament["id"], quantite, nom=medicament["nom"]
                )
            except stock.ErreurStock as exc:
                raise ErreurVente(str(exc)) from exc
            # Stupéfiant : une ligne de registre par lot réellement
            # sorti (identité du lot recopiée), dans la transaction en cours.
            if ordonnance is not None:
                for lot in lots_consommes:
                    registre.ecrire_ligne_sans_commit(
                        conn,
                        vente_id=vente_id,
                        ordonnance=ordonnance,
                        medicament=medicament,
                        lot=lot,
                        quantite=lot["quantite"],
                        auteur_id=utilisateur_id,
                        auteur_nom=auteur_nom,
                        date_dispensation=date_dispensation,
                    )
            sorties.append({
                "nom": medicament["nom"],
                "quantite": quantite,
                "avant": medicament["stock"],
                "apres": medicament["stock"] - quantite,
                "lots": lots_consommes,
            })
        numero_facture = facturation.creer_facture_sans_commit(
            conn, vente_id, horloge.annee_porto_novo()
        )
        # Le journal détaille le stock AVANT/APRÈS ligne par ligne (comme
        # old_values/new_values d'officine-erp), avec le lot sorti (FEFO), le
        # paiement et le numéro de facture. Une seule entrée par ligne vendue.
        for sortie in sorties:
            lots_libelle = ", ".join(
                lot["numero_lot"] or "sans n°" for lot in sortie["lots"]
            )
            journaliser_sans_commit(
                conn, utilisateur_id, "vente",
                f"Vente n°{vente_id} : « {sortie['nom']} » {sortie['quantite']} sortie(s) "
                f"(stock {sortie['avant']} → {sortie['apres']}, lot {lots_libelle}), "
                f"paiement {mode_paiement}, facture {numero_facture}",
                avant=sortie["avant"], apres=sortie["apres"],
            )

    return obtenir_vente(conn, vente_id)


# --- Lecture --------------------------------------------------------------

def obtenir_vente(conn: sqlite3.Connection, vente_id: int) -> dict:
    """Renvoie une vente avec ses lignes, sa facture, son avoir éventuel et son client."""
    vente = conn.execute(
        """
        SELECT v.*, COALESCE(c.nom, '') AS client_nom, COALESCE(c.telephone, '') AS client_telephone,
               f.numero AS facture_numero, f.cree_le AS facture_cree_le,
               a.numero AS avoir_numero,
               u.nom_utilisateur AS vendeur
        FROM ventes v
        LEFT JOIN clients c ON c.id = v.client_id
        LEFT JOIN factures f ON f.vente_id = v.id
        LEFT JOIN avoirs a ON a.facture_id = f.id
        JOIN utilisateurs u ON u.id = v.utilisateur_id
        WHERE v.id = ?
        """,
        (vente_id,),
    ).fetchone()
    if vente is None:
        raise ErreurVente(f"Aucune vente avec l'identifiant {vente_id}.")
    lignes = conn.execute(
        """
        SELECT l.quantite, l.prix_unitaire_min, l.prix_achat_min, l.tva_taux, m.nom, m.code
        FROM lignes_vente l
        JOIN medicaments m ON m.id = l.medicament_id
        WHERE l.vente_id = ?
        """,
        (vente_id,),
    ).fetchall()
    marge_min = sum(
        (ligne["prix_unitaire_min"] - ligne["prix_achat_min"]) * ligne["quantite"]
        for ligne in lignes
    )
    # Fiscalité par ligne : chaque ligne a SON taux (figé à la vente) :
    # -1 = exonéré, seul un taux explicite (18, 5, …) est taxé (chantier G).
    ht_total, tva_total = 0, 0
    for ligne in lignes:
        ttc_ligne = ligne["prix_unitaire_min"] * ligne["quantite"]
        taux = taux_ligne(ligne["tva_taux"])
        fiscal = decomposition_ttc(ttc_ligne, taux)
        ht_total += fiscal["ht_min"]
        tva_total += fiscal["tva_min"]
    return {
        "id": vente["id"],
        "utilisateur_id": vente["utilisateur_id"],
        "vendeur": vente["vendeur"],
        "client_id": vente["client_id"],
        "client_nom": vente["client_nom"],
        "client_telephone": vente["client_telephone"],
        "total_min": vente["total_min"],           # TTC
        "ht_min": ht_total,
        "tva_min": tva_total,
        "marge_min": marge_min,                    # marge brute (vente - achat figé)
        "mode_paiement": vente["mode_paiement"],
        "reference_paiement": vente["reference_paiement"],
        "statut": vente["statut"],
        "facture_numero": vente["facture_numero"],
        "facture_cree_le": vente["facture_cree_le"],
        "avoir_numero": vente["avoir_numero"],
        "cree_le": vente["cree_le"],
        "lignes": [dict(ligne) for ligne in lignes],
    }


def lister_ventes(conn: sqlite3.Connection, *, limite: int = 100) -> list[dict]:
    """L'historique des ventes, la plus récente en premier, avec vendeur, facture, client et marge."""
    lignes = conn.execute(
        """
        SELECT v.id, v.total_min, v.mode_paiement, v.statut, v.cree_le,
               u.nom_utilisateur AS vendeur,
               COALESCE(c.nom, '') AS client_nom,
               f.numero AS facture_numero,
               COALESCE(SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)), 0) AS marge_min
        FROM ventes v
        JOIN utilisateurs u ON u.id = v.utilisateur_id
        LEFT JOIN clients c ON c.id = v.client_id
        LEFT JOIN factures f ON f.vente_id = v.id
        LEFT JOIN lignes_vente l ON l.vente_id = v.id
        GROUP BY v.id
        ORDER BY v.id DESC
        LIMIT ?
        """,
        (limite,),
    ).fetchall()
    return [dict(ligne) for ligne in lignes]


def statistiques(conn: sqlite3.Connection) -> dict:
    """Quelques chiffres pour le tableau de bord (ventes valides uniquement).

    Marge = ventes TTC - achats figés à la vente ; TVA collectée sur la journée ;
    valeur du stock = articles restants × prix d'achat courant (voir
    stock.valeur_stock_achat). Le « jour » est celui de l'horloge unique
    Africa/Porto-Novo : la borne du jour est la date locale courante, et la
    date de chaque vente (stockée en UTC) est relue en heure locale — une
    vente de 00 h 30 à Porto-Novo compte donc pour le jour de caisse déjà
    entamé, jamais pour la veille.
    """
    jour = horloge.date_porto_novo()
    modificateur = horloge.modificateur_jour_local()
    nb_medicaments = conn.execute(
        "SELECT COUNT(*) AS n FROM medicaments"
    ).fetchone()["n"]
    nb_alertes = conn.execute(
        f"SELECT COUNT(*) AS n FROM medicaments WHERE {stock._stock_lots()} <= seuil_alerte"
    ).fetchone()["n"]
    jour_stats = conn.execute(
        """
        SELECT COALESCE(SUM(v.total_min), 0) AS total,
               COALESCE(SUM(l.quantite * (l.prix_unitaire_min - l.prix_achat_min)), 0) AS marge,
               COUNT(DISTINCT v.id) AS nb
        FROM ventes v
        LEFT JOIN lignes_vente l ON l.vente_id = v.id
        WHERE v.statut = 'validee' AND date(v.cree_le, ?) = ?
        """,
        (modificateur, jour),
    ).fetchone()
    # TVA collectée : somme des TVA par ligne (chaque ligne a son taux figé).
    lignes_jour = conn.execute(
        """
        SELECT l.quantite, l.prix_unitaire_min, l.tva_taux
        FROM ventes v
        JOIN lignes_vente l ON l.vente_id = v.id
        WHERE v.statut = 'validee' AND date(v.cree_le, ?) = ?
        """,
        (modificateur, jour),
    ).fetchall()
    tva_jour = 0
    for ligne in lignes_jour:
        ttc = ligne["prix_unitaire_min"] * ligne["quantite"]
        tva_jour += decomposition_ttc(ttc, taux_ligne(ligne["tva_taux"]))["tva_min"]
    return {
        "nb_medicaments": nb_medicaments,
        "nb_alertes": nb_alertes,
        "total_ventes_jour_min": jour_stats["total"],
        "marge_jour_min": jour_stats["marge"],
        "tva_jour_min": tva_jour,
        "nb_ventes_jour": jour_stats["nb"],
        "valeur_stock_achat_min": stock.valeur_stock_achat(conn),
    }


def rapport_caisse(conn: sqlite3.Connection) -> dict:
    """Le rapport de caisse du jour : encaissements valides par mode de paiement.

    Même convention de « jour » que le tableau de bord : borne et dates relues
    en heure locale (horloge unique Africa/Porto-Novo, dates stockées en UTC).
    Les ventes annulées ne comptent pas dans les encaissements ; les
    annulations du jour sont données à part (nombre et montant remboursé) pour
    rapprocher le tiroir-caisse à la fermeture. Le montant remboursé se lit
    dans la table des AVOIRS (chaque annulation crée un avoir lié à la
    facture) : plus aucune comparaison de texte — le journal garde quand même
    le texte exact « Annulation de la vente n°… (stock restauré) » écrit par
    annuler_vente(), pour l'audit.
    """
    jour = horloge.date_porto_novo()
    modificateur = horloge.modificateur_jour_local()
    lignes = conn.execute(
        """
        SELECT mode_paiement, COUNT(*) AS nombre, SUM(total_min) AS total_min
        FROM ventes
        WHERE statut = 'validee' AND date(cree_le, ?) = ?
        GROUP BY mode_paiement
        """,
        (modificateur, jour),
    ).fetchall()
    par_mode: dict[str, dict[str, int]] = {
        mode: {"nombre": 0, "total_min": 0} for mode in MODES_PAIEMENT
    }
    for ligne in lignes:
        mode = ligne["mode_paiement"]
        if mode in par_mode:
            par_mode[mode] = {
                "nombre": ligne["nombre"],
                "total_min": ligne["total_min"],
            }
    # Les annulations du jour = les avoirs créés aujourd'hui (un par vente
    # annulée) ; le montant remboursé est le total de la vente annulée, relu
    # sur la table des ventes via la facture — jamais sur le texte du journal.
    nb_annulations = conn.execute(
        """
        SELECT COUNT(*) AS n FROM avoirs
        WHERE date(cree_le, ?) = ?
        """,
        (modificateur, jour),
    ).fetchone()["n"]
    rembourse = conn.execute(
        """
        SELECT COALESCE(SUM(v.total_min), 0) AS total_min
        FROM avoirs a
        JOIN factures f ON f.id = a.facture_id
        JOIN ventes v ON v.id = f.vente_id
        WHERE date(a.cree_le, ?) = ?
        """,
        (modificateur, jour),
    ).fetchone()["total_min"]
    return {
        "modes": par_mode,
        "nb_ventes_jour": sum(mode["nombre"] for mode in par_mode.values()),
        "total_ventes_jour_min": sum(mode["total_min"] for mode in par_mode.values()),
        "nb_annulations_jour": nb_annulations,
        "rembourse_jour_min": rembourse,
    }


# --- Annulation (retour) ----------------------------------------------------

def annuler_vente(
    conn: sqlite3.Connection,
    vente_id: int,
    *,
    utilisateur_id: int | None = None,
) -> dict:
    """Annule une vente : avoir créé, stock restauré, statut « annulee », audit.

    La facture et les lignes restent en base (l'historique est intact) : le
    statut « annulee » et l'entrée d'audit tracent l'opération. Un avoir
    A-AAAA-NNNNNNNNN est créé et lié à la facture — son numéro ne réutilise
    jamais celui de la facture (séquence distincte, année de l'horloge
    Africa/Porto-Novo). Le texte exact de l'entrée d'audit ci-dessous reste
    tel quel (l'audit est infalsifiable) ; le rapport de caisse lit désormais
    le remboursement dans la table des avoirs, pas dans ce texte.

    Stupéfiants (chantier F) : les lignes du registre ne sont PAS effacées —
    une seconde ligne de retour est ajoutée, liée à chaque dispensation, avec
    la quantité rendue.
    """
    vente = conn.execute("SELECT * FROM ventes WHERE id = ?", (vente_id,)).fetchone()
    if vente is None:
        raise ErreurVente(f"Aucune vente avec l'identifiant {vente_id}.")
    if vente["statut"] == "annulee":
        raise ErreurVente("Cette vente est déjà annulée.")
    lignes = conn.execute(
        "SELECT medicament_id, quantite FROM lignes_vente WHERE vente_id = ?",
        (vente_id,),
    ).fetchall()
    facture = conn.execute(
        "SELECT id, numero FROM factures WHERE vente_id = ?", (vente_id,)
    ).fetchone()
    auteur = None
    if utilisateur_id is not None:
        auteur = conn.execute(
            "SELECT nom_utilisateur FROM utilisateurs WHERE id = ?",
            (utilisateur_id,),
        ).fetchone()
    with transaction(conn, immediate=True):
        conn.execute(
            "UPDATE ventes SET statut = 'annulee' WHERE id = ?", (vente_id,)
        )
        for ligne in lignes:
            stock.restaurer_lot_fefo(
                conn, ligne["medicament_id"], ligne["quantite"], vente_id=vente_id
            )
        if facture:
            facturation.creer_avoir_sans_commit(
                conn, facture["id"], horloge.annee_porto_novo()
            )
        # Registre des produits contrôlés : l'annulation n'efface RIEN. Une
        # seconde ligne est ajoutée, liée à chaque dispensation, avec la
        # quantité rendue — la première reste intacte. Les champs sont recopiés
        # depuis la première ligne, jamais depuis le catalogue.
        for ligne_dispensation in registre.lignes_dispensation(conn, vente_id):
            registre.ajouter_retour_sans_commit(
                conn, ligne_dispensation, ligne_dispensation["quantite"],
                auteur_id=utilisateur_id,
                auteur_nom=auteur["nom_utilisateur"] if auteur else "",
                date_retour=conn.execute("SELECT datetime('now') AS d").fetchone()["d"],
            )
        journaliser_sans_commit(
            conn, utilisateur_id, "annulation_vente",
            f"Annulation de la vente n°{vente_id} (stock restauré)",
        )
    return obtenir_vente(conn, vente_id)
