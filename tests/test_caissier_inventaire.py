"""Tests bonus (hors plan des 76) : profil caissier et module inventaire.

Demandés par l'utilisateur (2026-11-04) :
- un profil dédié « caissier » qui peut encaisser depuis n'importe quel poste,
  sans aucun droit sur le reste ;
- un module d'inventaire (comptage → écarts journalisés).
"""
import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_caissier.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


def _creer(nom: str, role: str = "pharmacien") -> None:
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, nom, "motdepasse123", role)
    finally:
        conn.close()


def _jeton(client, nom: str) -> str:
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200
    return reponse.json()["jeton"]


def _entetes(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


def _ajouter_med(client, jeton: str) -> int:
    reponse = client.post(
        "/api/medicaments",
        headers=_entetes(jeton),
        json={"code": "CIP-X", "nom": "Paracétamol", "prix_achat_min": 150,
              "prix_vente_min": 300, "stock": 10, "seuil_alerte": 5},
    )
    assert reponse.status_code == 201
    return reponse.json()["id"]


# --- Profil caissier ------------------------------------------------------

def test_caissier_peut_encaisser(client):
    """Le caissier peut vendre (sa fonction dédiée), depuis n'importe quel poste."""
    _creer("ph", "pharmacien")
    _creer("caisse", "caissier")
    jeton_ph = _jeton(client, "ph")
    jeton_caissier = _jeton(client, "caisse")
    identifiant = _ajouter_med(client, jeton_ph)
    reponse = client.post(
        "/api/ventes",
        headers=_entetes(jeton_caissier),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 2}]},
    )
    assert reponse.status_code == 201
    assert reponse.json()["total_min"] == 600


def test_caissier_peut_lire_le_stock(client):
    """La caisse a besoin de la liste des articles (stock + prix)."""
    _creer("ph", "pharmacien")
    _creer("caisse", "caissier")
    jeton_ph = _jeton(client, "ph")
    jeton_caissier = _jeton(client, "caisse")
    _ajouter_med(client, jeton_ph)
    assert client.get("/api/medicaments", headers=_entetes(jeton_caissier)).status_code == 200


def test_caissier_limite_aux_taches_de_caisse(client):
    """Le caissier ne peut ni créer de compte, ni modifier le stock, ni voir les chiffres."""
    _creer("ph", "pharmacien")
    _creer("caisse", "caissier")
    jeton_caissier = _jeton(client, "caisse")
    assert client.post("/api/auth/comptes", headers=_entetes(jeton_caissier), json={
        "nom_utilisateur": "intrus", "mot_de_passe": "motdepasse456",
        "role": "caissier"}).status_code == 403
    assert client.post("/api/medicaments", headers=_entetes(jeton_caissier), json={
        "code": "X", "nom": "X", "prix_achat_min": 0, "prix_vente_min": 0}).status_code == 403
    assert client.get("/api/stats", headers=_entetes(jeton_caissier)).status_code == 403
    assert client.get("/api/ventes", headers=_entetes(jeton_caissier)).status_code == 403
    assert client.post("/api/inventaire", headers=_entetes(jeton_caissier), json={
        "ajustements": [{"medicament_id": 1, "stock_reel": 0}]}).status_code == 403


def test_modules_selectifs_par_compte(client):
    """L'admin coche les modules souhaités par compte ; la caisse suit la coche « caisse »."""
    _creer("ph", "pharmacien")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    identifiant = _ajouter_med(client, jeton_ph)
    # préréglage vendeur : caisse incluse → la vente passe
    connexion = client.post("/api/auth/connexion",
                            json={"nom_utilisateur": "ven", "mot_de_passe": "motdepasse123"}).json()
    assert "caisse" in connexion["modules"]
    assert client.post("/api/ventes", headers=_entetes(jeton_ven), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 1}]}).status_code == 201
    # l'admin retire la caisse (liste explicite)
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    vendeur_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "ven")
    r = client.post(f"/api/auth/comptes/{vendeur_id}/modules",
                    headers=_entetes(jeton_ph), json={"modules": ["stock", "chat"]})
    assert r.status_code == 200
    assert r.json()["modules"] == ["stock", "chat"]
    # vente refusée (403), stock toujours lisible
    assert client.post("/api/ventes", headers=_entetes(jeton_ven), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 1}]}).status_code == 403
    assert client.get("/api/medicaments", headers=_entetes(jeton_ven)).status_code == 200
    # l'admin redonne la caisse → la vente repasse
    client.post(f"/api/auth/comptes/{vendeur_id}/modules",
                headers=_entetes(jeton_ph), json={"modules": ["stock", "chat", "caisse"]})
    assert client.post("/api/ventes", headers=_entetes(jeton_ven), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 1}]}).status_code == 201


def test_modules_reserves_pharmacien_et_valides(client):
    _creer("ph", "pharmacien")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    # un vendeur ne peut pas définir les modules (permission « gerer_acces »)
    assert client.post("/api/auth/comptes/1/modules", headers=_entetes(jeton_ven),
                       json={"modules": ["stock"]}).status_code == 403
    # module inconnu refusé
    assert client.post("/api/auth/comptes/1/modules", headers=_entetes(jeton_ph),
                       json={"modules": ["mystere"]}).status_code == 400
    # liste vide = liste explicite vide : aucun module (plus de préréglage)
    r = client.post("/api/auth/comptes/1/modules", headers=_entetes(jeton_ph),
                    json={"modules": []})
    assert r.status_code == 200
    assert r.json()["modules"] == []  # aucun menu, même pour un pharmacien


def test_creation_compte_caissier_par_pharmacien(client):
    """Le pharmacien peut créer des profils caissier."""
    _creer("ph", "pharmacien")
    jeton = _jeton(client, "ph")
    reponse = client.post("/api/auth/comptes", headers=_entetes(jeton), json={
        "nom_utilisateur": "caisse2", "mot_de_passe": "motdepasse456", "role": "caissier"})
    assert reponse.status_code == 201


# --- Module inventaire ----------------------------------------------------

def test_inventaire_brouillon_puis_validation(client):
    """Le comptage en brouillon n'applique rien ; la validation met le stock à jour."""
    _creer("ph", "pharmacien")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    # 1) Saisie du comptage : brouillon, aucun effet sur le stock.
    reponse = client.post("/api/inventaire", headers=_entetes(jeton), json={
        "ajustements": [{"medicament_id": identifiant, "stock_reel": 7}]})
    assert reponse.status_code == 201
    brouillon = reponse.json()
    assert brouillon["statut"] == "brouillon"
    assert brouillon["lignes"][0]["avant"] == 10
    assert brouillon["lignes"][0]["apres"] == 7
    assert brouillon["lignes"][0]["ecart"] == -3
    liste = client.get("/api/medicaments", headers=_entetes(jeton)).json()
    assert liste[0]["stock"] == 10    # rien n'a été appliqué
    # 2) Validation : le stock compté est appliqué, les écarts renvoyés.
    valide = client.post(
        f"/api/inventaire/{brouillon['id']}/valider",
        headers=_entetes(jeton), json={},
    )
    assert valide.status_code == 200
    resultat = valide.json()
    assert resultat["statut"] == "valide"
    assert resultat["lignes"][0]["avant"] == 10
    assert resultat["lignes"][0]["apres"] == 7
    assert resultat["lignes"][0]["ecart"] == -3
    liste = client.get("/api/medicaments", headers=_entetes(jeton)).json()
    assert liste[0]["stock"] == 7


def test_inventaire_validation_refuse_sans_permission(client):
    """Un compte sans la permission « inventaire » reçoit 403 à la validation."""
    _creer("ph", "pharmacien")
    _creer("caisse", "caissier")
    jeton_ph = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton_ph)
    brouillon = client.post("/api/inventaire", headers=_entetes(jeton_ph), json={
        "ajustements": [{"medicament_id": identifiant, "stock_reel": 7}]}).json()
    jeton_caissier = _jeton(client, "caisse")
    refus = client.post(
        f"/api/inventaire/{brouillon['id']}/valider",
        headers=_entetes(jeton_caissier), json={},
    )
    assert refus.status_code == 403


def test_inventaire_journalise_avant_apres_a_la_validation(client):
    """La validation trace l'ancienne et la nouvelle quantité dans le journal."""
    _creer("ph", "pharmacien")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    brouillon = client.post("/api/inventaire", headers=_entetes(jeton), json={
        "ajustements": [{"medicament_id": identifiant, "stock_reel": 9}]}).json()
    conn = base_donnees.connexion()
    try:
        # Le brouillon n'a RIEN journalisé.
        assert conn.execute(
            "SELECT COUNT(*) AS n FROM journal WHERE action = 'inventaire'"
        ).fetchone()["n"] == 0
    finally:
        conn.close()
    client.post(f"/api/inventaire/{brouillon['id']}/valider",
                headers=_entetes(jeton), json={})
    conn = base_donnees.connexion()
    try:
        entree = conn.execute("SELECT * FROM journal WHERE action = 'inventaire'").fetchone()
        assert entree is not None
        assert "écart" in entree["details"]
        assert entree["avant"] == 10
        assert entree["apres"] == 9
        assert "OUVERTURE" in entree["details"]   # le n° de lot concerné
    finally:
        conn.close()


def test_inventaire_entree_invalide(client):
    _creer("ph", "pharmacien")
    jeton = _jeton(client, "ph")
    assert client.post("/api/inventaire", headers=_entetes(jeton), json={
        "ajustements": [{"medicament_id": 1, "stock_reel": -1}]}).status_code == 422
