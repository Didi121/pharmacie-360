"""Tests bonus (hors plan des 76) : rapport de caisse du jour (issue #3).

Le rapport aide à rapprocher le tiroir-caisse à la fermeture :
- encaissements valides du jour, détaillés par mode de paiement ;
- annulations du jour (nombre et montant remboursé), qui ne comptent pas
  dans les encaissements.
"""
import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite, stock, ventes
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_rapport.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


def _creer_compte(nom: str, role: str = "pharmacien") -> None:
    """Crée un compte directement dans la base (amorçage des tests)."""
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, nom, "motdepasse123", role)
    finally:
        conn.close()


def _connecter(client, nom: str) -> str:
    """Se connecte via l'API et renvoie le jeton."""
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _entetes(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


# --- Cœur métier : rapport_caisse() ------------------------------------------

def test_rapport_caisse_par_mode(conn, pharmacien, paracetamol):
    """Les encaissements valides du jour sont totalisés par mode de paiement."""
    sirop = stock.ajouter_medicament(
        conn, code="S1", nom="Sirop toux", prix_vente_min=1000, stock=10,
        utilisateur_id=pharmacien,
    )
    ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien,
        mode_paiement="especes",
    )
    ventes.enregistrer_vente(
        conn, [{"medicament_id": sirop, "quantite": 1}], pharmacien,
        mode_paiement="momo",
    )
    ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien,
        mode_paiement="especes",
    )
    ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien,
        mode_paiement="carte",
    )
    rapport = ventes.rapport_caisse(conn)
    # Chaque mode est présent (même à zéro) et détaillé : nombre + montant.
    assert set(rapport["modes"]) == set(ventes.MODES_PAIEMENT)
    assert rapport["modes"]["especes"] == {"nombre": 2, "total_min": 900}
    assert rapport["modes"]["momo"] == {"nombre": 1, "total_min": 1000}
    assert rapport["modes"]["carte"] == {"nombre": 1, "total_min": 300}
    # Les totaux généraux correspondent à la somme des modes.
    assert rapport["nb_ventes_jour"] == 4
    assert rapport["total_ventes_jour_min"] == 2200
    # Aucune annulation : les lignes correspondantes sont à zéro.
    assert rapport["nb_annulations_jour"] == 0
    assert rapport["rembourse_jour_min"] == 0


def test_rapport_caisse_annulations(conn, pharmacien, paracetamol):
    """Une vente annulée sort des encaissements et apparaît dans les annulations."""
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien,
        mode_paiement="especes",
    )
    avant = ventes.rapport_caisse(conn)
    assert avant["modes"]["especes"]["total_min"] == 600
    ventes.annuler_vente(conn, vente["id"], utilisateur_id=pharmacien)
    rapport = ventes.rapport_caisse(conn)
    # L'annulation du jour est comptée avec son montant remboursé…
    assert rapport["nb_annulations_jour"] == 1
    assert rapport["rembourse_jour_min"] == 600
    # …et la vente annulée ne compte plus dans les encaissements du jour.
    assert rapport["modes"]["especes"] == {"nombre": 0, "total_min": 0}
    assert rapport["nb_ventes_jour"] == 0
    assert rapport["total_ventes_jour_min"] == 0


# --- API : GET /api/rapport-caisse --------------------------------------------

def test_rapport_caisse_route(client):
    """La route renvoie le rapport (le vendeur y accède aussi : module « tableau »)."""
    _creer_compte("dr.rapport")
    _creer_compte("vendeur.rapport", role="vendeur")
    jeton = _connecter(client, "dr.rapport")
    ajout = client.post(
        "/api/medicaments",
        headers=_entetes(jeton),
        json={
            "code": "CIP-RAP-001", "nom": "Paracétamol", "dosage": "500 mg",
            "forme": "comprimé", "prix_achat_min": 150, "prix_vente_min": 300,
            "stock": 50, "seuil_alerte": 5,
        },
    )
    assert ajout.status_code == 201
    jeton_vendeur = _connecter(client, "vendeur.rapport")
    vente_api = client.post(
        "/api/ventes",
        headers=_entetes(jeton_vendeur),
        json={
            "lignes": [{"medicament_id": ajout.json()["id"], "quantite": 2}],
            "mode_paiement": "momo",
        },
    )
    assert vente_api.status_code == 201
    reponse = client.get("/api/rapport-caisse", headers=_entetes(jeton))
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["modes"]["momo"] == {"nombre": 1, "total_min": 600}
    assert corps["nb_ventes_jour"] == 1
    assert corps["total_ventes_jour_min"] == 600
    # Le vendeur voit le même rapport (préréglage : module « tableau »).
    reponse_vendeur = client.get(
        "/api/rapport-caisse", headers=_entetes(jeton_vendeur)
    )
    assert reponse_vendeur.status_code == 200
    assert reponse_vendeur.json() == corps


def test_rapport_caisse_refuse_sans_module(client):
    """Un compte sans les modules « caisse » ni « tableau » est refusé (403)."""
    _creer_compte("dr.rapport")
    _creer_compte("vendeur.limite", role="vendeur")
    jeton = _connecter(client, "dr.rapport")
    jeton_limite = _connecter(client, "vendeur.limite")
    # Modules explicites réduits à « stock » : ni caisse ni tableau.
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton)).json()
    identifiant_limite = next(
        c["id"] for c in comptes if c["nom_utilisateur"] == "vendeur.limite"
    )
    reponse = client.post(
        f"/api/auth/comptes/{identifiant_limite}/modules",
        headers=_entetes(jeton),
        json={"modules": ["stock"]},
    )
    assert reponse.status_code == 200
    refus = client.get("/api/rapport-caisse", headers=_entetes(jeton_limite))
    assert refus.status_code == 403
    assert "caisse" in refus.json()["detail"]
