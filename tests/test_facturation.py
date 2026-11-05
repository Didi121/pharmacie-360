"""Tests de la facturation interne et des avoirs (issue #14, chantier D).

F-AAAA-NNNNNNNNN : compteur local de factures (pas une MECeF).
A-AAAA-NNNNNNNNN : avoir créé à l'annulation, lié à la facture, séquence
distincte — le numéro de la facture n'est jamais réutilisé.
"""
import pytest

from serveur.core import facturation, horloge, ventes


def test_facture_suit_l_annee_de_l_horloge(conn, pharmacien, paracetamol, monkeypatch):
    """Le numéro de facture suit l'année de l'horloge Africa/Porto-Novo.

    La séquence repart à 1 à chaque année : F-2025-000000001 puis, une fois
    l'horloge passée en 2026, F-2026-000000001.
    """
    monkeypatch.setattr(horloge, "annee_porto_novo", lambda: "2025")
    premiere = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    assert premiere["facture_numero"] == "F-2025-000000001"
    monkeypatch.setattr(horloge, "annee_porto_novo", lambda: "2026")
    seconde = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    assert seconde["facture_numero"] == "F-2026-000000001"


def test_annulation_cree_avoir_lie_a_la_facture(conn, pharmacien, paracetamol):
    """À l'annulation, un avoir A-AAAA-NNNNNNNNN est créé et lié à la facture."""
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien
    )
    detail = ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    assert detail["statut"] == "annulee"
    avoir = detail["avoir_numero"]
    # A-AAAA-NNNNNNNNN, même année que la facture, séquence d'avoirs n° 1.
    assert avoir.startswith("A-" + vente["facture_numero"][2:6] + "-")
    assert avoir.endswith("000000001")
    facture = facturation.obtenir_facture(conn, vente["id"])
    assert facturation.obtenir_avoir(conn, facture["id"])["numero"] == avoir


def test_avoir_ne_reutilise_pas_le_numero_de_facture(conn, pharmacien, paracetamol):
    """L'avoir a sa propre séquence : ni le numéro, ni la suite des factures
    ne sont touchés par l'annulation."""
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    suivante = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    # La facture suivante continue la séquence des factures…
    assert suivante["facture_numero"].endswith("000000002")
    # …et l'avoir, lui, n'a pas repris le numéro de la facture annulée.
    facture = facturation.obtenir_facture(conn, vente["id"])
    avoir = facturation.obtenir_avoir(conn, facture["id"])
    assert avoir["numero"] != vente["facture_numero"]
    assert avoir["numero"].startswith("A-")


def test_avoirs_sequentiels_par_annee(conn, pharmacien, paracetamol):
    """Deux annulations la même année : A-…-000000001 puis A-…-000000002."""
    premiere = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    seconde = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    ventes.annuler_vente(conn, premiere["id"], utilisateur_id=pharmacien)
    ventes.annuler_vente(conn, seconde["id"], utilisateur_id=pharmacien)
    numeros = [
        ventes.obtenir_vente(conn, vente_id)["avoir_numero"]
        for vente_id in (premiere["id"], seconde["id"])
    ]
    assert numeros[0].endswith("000000001")
    assert numeros[1].endswith("000000002")


def test_un_seul_avoir_par_facture(conn, pharmacien, paracetamol):
    """Une vente ne s'annule qu'une fois : une seule ligne d'avoir en base."""
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    with pytest.raises(ventes.ErreurVente, match="déjà annulée"):
        ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    facture = facturation.obtenir_facture(conn, vente["id"])
    nb = conn.execute(
        "SELECT COUNT(*) AS n FROM avoirs WHERE facture_id = ?", (facture["id"],)
    ).fetchone()["n"]
    assert nb == 1


def test_annulation_sans_facture_reste_possible(conn, pharmacien, paracetamol):
    """Une base ancienne peut contenir une vente sans facture : l'annulation
    reste possible, simplement sans avoir."""
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    conn.execute("DELETE FROM factures WHERE vente_id = ?", (vente["id"],))
    conn.commit()
    detail = ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    assert detail["statut"] == "annulee"
    assert detail["avoir_numero"] is None


def test_prochain_numero_avoir_format(conn):
    """prochain_numero_avoir réserve une séquence d'avoirs A-AAAA-NNNNNNNNN."""
    assert facturation.prochain_numero_avoir(conn, "2026") == "A-2026-000000001"
    assert facturation.prochain_numero_avoir(conn, "2026") == "A-2026-000000002"
    assert facturation.prochain_numero_avoir(conn, "2027") == "A-2027-000000001"
