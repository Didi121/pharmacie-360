"""Tests du chantier G (issue #17), volets TVA et vente sans prix.

- Les `tva_taux = 0` existants (produits) sont migrés vers -1 (exonéré) ; les
  lignes de vente figées à 0 reçoivent le taux global EN CLAIR (18) : les
  factures déjà émises gardent exactement leurs chiffres.
- Le défaut d'un médicament neuf est -1 ; 0 est refusé avec un message clair.
- La facture applique uniquement le taux saisi sur le produit : -1 = exonéré,
  seul un taux explicite (18, 5, …) est taxé.
- Une vente dont le prix de vente est 0 est refusée avant toute écriture.
"""
import pytest

from serveur.core import base_donnees, stock, ventes


# --- Sémantique du taux --------------------------------------------------------

def test_taux_ligne_exonere_et_taux_explicites():
    assert ventes.taux_ligne(-1) == 0.0
    assert ventes.taux_ligne(18) == 0.18
    assert ventes.taux_ligne(5) == 0.05
    # 0 n'a plus aucun sens : il n'est jamais taxé (et n'existe plus en base).
    assert ventes.taux_ligne(0) == 0.0


def test_decomposition_ttc_arrondit_au_franc_sans_flottant():
    """L'arrondi monétaire est entier, moitié vers le haut.

    15 FCFA à 20 % tombe juste sur x,5. L'ancien calcul (round Python sur un
    flottant) arrondissait au pair et donnait un HT de 12 au lieu de 13.
    Le cas courant 18 % (600 FCFA → HT 508) ne change pas.
    """
    classique = ventes.decomposition_ttc(600, 0.18)
    assert classique == {"ht_min": 508, "tva_min": 92, "ttc_min": 600}
    juste = ventes.decomposition_ttc(15, 0.20)
    assert juste == {"ht_min": 13, "tva_min": 2, "ttc_min": 15}
    exonere = ventes.decomposition_ttc(15, 0.0)
    assert exonere["tva_min"] == 0
    assert exonere["ht_min"] == 15


def test_defaut_medicament_neuf_exonere(conn, pharmacien):
    """Un médicament ajouté sans taux est exonéré (-1), pas taxé à 18 %."""
    identifiant = stock.ajouter_medicament(
        conn, code="G-DEF", nom="Défaut", stock=5, prix_vente_min=300,
        utilisateur_id=pharmacien,
    )
    assert stock.obtenir_medicament(conn, identifiant)["tva_taux"] == -1


def test_taux_zero_refuse_avec_message_clair(conn, pharmacien):
    with pytest.raises(stock.ErreurStock, match="taux de TVA"):
        stock.ajouter_medicament(
            conn, code="G-ZERO", nom="Taux zéro", tva_taux=0,
            utilisateur_id=pharmacien,
        )


def test_facture_exoneree_sans_tva(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="G-EXO", nom="Exonéré", stock=5, prix_achat_min=150,
        prix_vente_min=300, utilisateur_id=pharmacien,
    )
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien
    )
    assert vente["tva_min"] == 0
    assert vente["ht_min"] == 300


def test_facture_taxe_uniquement_le_taux_explicite(conn, pharmacien):
    identifiant = stock.ajouter_medicament(
        conn, code="G-18", nom="Taxé", stock=5, prix_achat_min=150,
        prix_vente_min=300, tva_taux=18, utilisateur_id=pharmacien,
    )
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien
    )
    assert vente["tva_min"] == 300 - round(300 / 1.18)


def test_migration_produits_zero_vers_exoneres(tmp_path):
    """Une base avec tva_taux = 0 (produit et ligne de vente) est migrée :
    le produit devient exonéré (-1), la ligne figée reçoit 18 EN CLAIR."""
    chemin = tmp_path / "avant-tva.db"
    connexion = base_donnees.connexion(chemin)
    connexion.executescript(
        """
        CREATE TABLE utilisateurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom_utilisateur TEXT NOT NULL UNIQUE,
            mot_de_passe_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            cree_le TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO utilisateurs (nom_utilisateur, mot_de_passe_hash, role)
        VALUES ('ancien.vendeur', 'x', 'pharmacien');
        CREATE TABLE medicaments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE, nom TEXT NOT NULL,
            dosage TEXT NOT NULL DEFAULT '', forme TEXT NOT NULL DEFAULT '',
            prix_achat_min INTEGER NOT NULL DEFAULT 0,
            prix_vente_min INTEGER NOT NULL DEFAULT 0,
            stock INTEGER NOT NULL DEFAULT 0,
            seuil_alerte INTEGER NOT NULL DEFAULT 5,
            fournisseur_id INTEGER,
            numero_lot TEXT NOT NULL DEFAULT '',
            date_peremption TEXT NOT NULL DEFAULT '',
            liste TEXT NOT NULL DEFAULT '',
            tva_taux INTEGER NOT NULL DEFAULT 0,
            dci TEXT NOT NULL DEFAULT '',
            cree_le TEXT NOT NULL DEFAULT (datetime('now')),
            modifie_le TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO medicaments (code, nom, prix_vente_min, stock, tva_taux)
        VALUES ('A', 'Ancien produit', 300, 10, 0);
        CREATE TABLE ventes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            utilisateur_id INTEGER NOT NULL,
            client_id INTEGER,
            total_min INTEGER NOT NULL DEFAULT 0,
            mode_paiement TEXT NOT NULL DEFAULT 'especes',
            reference_paiement TEXT NOT NULL DEFAULT '',
            statut TEXT NOT NULL DEFAULT 'validee',
            cree_le TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO ventes (utilisateur_id, total_min) VALUES (1, 300);
        CREATE TABLE lignes_vente (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vente_id INTEGER NOT NULL REFERENCES ventes(id) ON DELETE CASCADE,
            medicament_id INTEGER NOT NULL REFERENCES medicaments(id),
            quantite INTEGER NOT NULL CHECK (quantite > 0),
            prix_unitaire_min INTEGER NOT NULL,
            prix_achat_min INTEGER NOT NULL DEFAULT 0,
            tva_taux INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO lignes_vente (vente_id, medicament_id, quantite,
                                  prix_unitaire_min, tva_taux)
        VALUES (1, 1, 1, 300, 0);
        """
    )
    connexion.commit()
    connexion.close()
    base_donnees.initialiser_base(chemin)
    connexion = base_donnees.connexion(chemin)
    try:
        produit = connexion.execute(
            "SELECT tva_taux FROM medicaments WHERE id = 1"
        ).fetchone()
        assert produit["tva_taux"] == -1
        ligne = connexion.execute(
            "SELECT tva_taux FROM lignes_vente WHERE id = 1"
        ).fetchone()
        assert ligne["tva_taux"] == 18
        # L'ancienne vente garde exactement ses chiffres (TVA 46 sur 300 TTC).
        detail = ventes.obtenir_vente(connexion, 1)
        assert detail["tva_min"] == 300 - round(300 / 1.18)
        assert detail["ht_min"] == round(300 / 1.18)
    finally:
        connexion.close()


# --- Vente sans prix refusée ---------------------------------------------------

def test_vente_sans_prix_refusee(conn, pharmacien):
    """Une vente dont le prix de vente est 0 est refusée AVANT toute écriture :
    ni vente, ni mouvement de stock, ni entrée d'audit « vente »."""
    identifiant = stock.ajouter_medicament(
        conn, code="G-SANSPRIX", nom="Sans prix", stock=10, prix_vente_min=0,
        utilisateur_id=pharmacien,
    )
    with pytest.raises(ventes.ErreurVente, match="pas de prix de vente"):
        ventes.enregistrer_vente(
            conn, [{"medicament_id": identifiant, "quantite": 1}], pharmacien
        )
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0
    assert stock.obtenir_medicament(conn, identifiant)["stock"] == 10
    assert conn.execute(
        "SELECT COUNT(*) AS n FROM journal WHERE action = 'vente'"
    ).fetchone()["n"] == 0


def test_vente_panier_mixte_sans_prix_rien_n_est_ecrit(conn, pharmacien):
    """Si UNE ligne du panier n'a pas de prix, toute la vente est refusée
    (y compris les lignes correctes du même panier)."""
    sans_prix = stock.ajouter_medicament(
        conn, code="G-SP", nom="Sans prix", stock=10, prix_vente_min=0,
        utilisateur_id=pharmacien,
    )
    avec_prix = stock.ajouter_medicament(
        conn, code="G-AP", nom="Avec prix", stock=10, prix_vente_min=300,
        utilisateur_id=pharmacien,
    )
    with pytest.raises(ventes.ErreurVente, match="pas de prix de vente"):
        ventes.enregistrer_vente(
            conn,
            [
                {"medicament_id": avec_prix, "quantite": 1},
                {"medicament_id": sans_prix, "quantite": 1},
            ],
            pharmacien,
        )
    assert conn.execute("SELECT COUNT(*) AS n FROM ventes").fetchone()["n"] == 0
    assert stock.obtenir_medicament(conn, sans_prix)["stock"] == 10
    assert stock.obtenir_medicament(conn, avec_prix)["stock"] == 10
