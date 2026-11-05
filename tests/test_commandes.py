"""Tests bonus (hors plan des 76) : commandes fournisseurs + suggestions de fin de journée."""
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


def _client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_commandes.db")
    base_donnees.initialiser_base()
    return TestClient(app)


def _creer(nom: str, role: str = "pharmacien") -> None:
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, nom, "motdepasse123", role)
    finally:
        conn.close()


def _jeton(client, nom: str) -> str:
    r = client.post("/api/auth/connexion",
                    json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"})
    assert r.status_code == 200
    return r.json()["jeton"]


def _entetes(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


def _fournisseur(client, jeton: str) -> int:
    r = client.post("/api/fournisseurs", headers=_entetes(jeton), json={"nom": "Labo"})
    return r.json()["id"]


def _med(client, jeton: str, fournisseur_id: int, code: str = "CIP-X", stock: int = 2, seuil: int = 10) -> int:
    r = client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": code, "nom": "Paracétamol", "prix_achat_min": 100, "prix_vente_min": 200,
        "stock": stock, "seuil_alerte": seuil, "fournisseur_id": fournisseur_id})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _contexte(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    with client:
        _creer("ph")
        jeton = _jeton(client, "ph")
        return client, jeton


def test_suggestion_propose_les_produits_sous_seuil(tmp_path, monkeypatch):
    client, jeton = _contexte(tmp_path, monkeypatch)
    f = _fournisseur(client, jeton)
    _med(client, jeton, f, code="CIP-BAS", stock=2, seuil=10)   # besoin 20 → +18
    _med(client, jeton, f, code="CIP-OK", stock=100, seuil=10)  # rien
    r = client.get("/api/suggestions", headers=_entetes(jeton))
    assert r.status_code == 200
    suggestions = r.json()
    assert len(suggestions) == 1
    assert suggestions[0]["code"] == "CIP-BAS"
    assert suggestions[0]["a_commander"] == 18


def test_suggestion_ignore_catalogue_fantome(tmp_path, monkeypatch):
    """Import BDPM sans lot ni vente ni fournisseur : pas dans les suggestions."""
    client, jeton = _contexte(tmp_path, monkeypatch)
    client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": "SANS-F", "nom": "X", "prix_achat_min": 0, "prix_vente_min": 0,
        "stock": 0, "seuil_alerte": 10})
    assert client.get("/api/suggestions", headers=_entetes(jeton)).json() == []


def test_suggestion_sans_fournisseur_si_stock(tmp_path, monkeypatch):
    """Un article en stock bas apparaît même sans fournisseur déjà rattaché."""
    client, jeton = _contexte(tmp_path, monkeypatch)
    r = client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": "LIBRE", "nom": "Amoxi", "prix_achat_min": 100, "prix_vente_min": 200,
        "stock": 2, "seuil_alerte": 10})
    assert r.status_code == 201
    suggestions = client.get("/api/suggestions", headers=_entetes(jeton)).json()
    assert len(suggestions) == 1
    assert suggestions[0]["code"] == "LIBRE"
    assert suggestions[0]["fournisseur_id"] is None
    assert suggestions[0]["a_commander"] == 18


def test_commande_chez_ubipharm_sans_rattachement_prealable(tmp_path, monkeypatch):
    client, jeton = _contexte(tmp_path, monkeypatch)
    fournisseurs = client.get("/api/fournisseurs", headers=_entetes(jeton)).json()
    ubi = next(f["id"] for f in fournisseurs if f["nom"] == "UBIPHARM")
    med = client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": "CIP-U", "nom": "Sirop", "prix_achat_min": 50, "prix_vente_min": 100,
        "stock": 1, "seuil_alerte": 5}).json()["id"]
    r = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": ubi,
        "lignes": [{"medicament_id": med, "quantite": 9}],
        "memoriser_fournisseur": True,
    })
    assert r.status_code == 201
    assert r.json()["fournisseur_nom"] == "UBIPHARM"
    fiche = client.get("/api/medicaments", headers=_entetes(jeton)).json()
    article = next(m for m in fiche if m["id"] == med)
    assert article["fournisseur_id"] == ubi


def test_cycle_commande_brouillon_envoyee_recue(tmp_path, monkeypatch):
    client, jeton = _contexte(tmp_path, monkeypatch)
    f = _fournisseur(client, jeton)
    identifiant = _med(client, jeton, f, stock=2)
    r = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": f, "lignes": [{"medicament_id": identifiant, "quantite": 18}]})
    assert r.status_code == 201
    commande_id = r.json()["id"]
    assert r.json()["statut"] == "brouillon"
    assert client.post(f"/api/commandes/{commande_id}/statut", headers=_entetes(jeton),
                       json={"statut": "envoyee"}).status_code == 200
    # la réception passe par /receptionner (lot et péremption obligatoires)
    r = client.post(f"/api/commandes/{commande_id}/receptionner", headers=_entetes(jeton),
                    json={"lignes": [{"medicament_id": identifiant, "quantite": 18,
                                      "numero_lot": "LOT-C1", "date_peremption": "2028-06-01"}]})
    assert r.status_code == 200
    med = client.get("/api/medicaments", headers=_entetes(jeton)).json()[0]
    assert med["stock"] == 20  # 2 + 18
    # la suggestion est désormais vide
    assert client.get("/api/suggestions", headers=_entetes(jeton)).json() == []


def test_commande_invalide_ou_retour_arriere(tmp_path, monkeypatch):
    client, jeton = _contexte(tmp_path, monkeypatch)
    f = _fournisseur(client, jeton)
    identifiant = _med(client, jeton, f)
    r = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": f, "lignes": [{"medicament_id": identifiant, "quantite": 5}]})
    commande_id = r.json()["id"]
    # retour en arrière interdit
    assert client.post(f"/api/commandes/{commande_id}/statut", headers=_entetes(jeton),
                       json={"statut": "brouillon"}).status_code == 400
    # suppression d'un brouillon autorisée
    assert client.delete(f"/api/commandes/{commande_id}", headers=_entetes(jeton)).status_code == 204
    # suppression d'une commande envoyée refusée
    r = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": f, "lignes": [{"medicament_id": identifiant, "quantite": 5}]})
    commande_id = r.json()["id"]
    client.post(f"/api/commandes/{commande_id}/statut", headers=_entetes(jeton),
                json={"statut": "envoyee"})
    assert client.delete(f"/api/commandes/{commande_id}", headers=_entetes(jeton)).status_code == 400


def test_commandes_reservees_pharmacien(tmp_path, monkeypatch):
    client, jeton_ph = _contexte(tmp_path, monkeypatch)
    _creer("ven", "vendeur")
    jeton_ven = _jeton(client, "ven")
    assert client.get("/api/commandes", headers=_entetes(jeton_ven)).status_code == 403
    assert client.get("/api/suggestions", headers=_entetes(jeton_ven)).status_code == 403
    # le module « commandes » fait partie du préréglage pharmacien
    connexion = client.post("/api/auth/connexion",
                            json={"nom_utilisateur": "ph", "mot_de_passe": "motdepasse123"}).json()
    assert "commandes" in connexion["modules"]
