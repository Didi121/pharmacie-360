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


def test_suggestion_ignore_sans_fournisseur(tmp_path, monkeypatch):
    client, jeton = _contexte(tmp_path, monkeypatch)
    client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": "SANS-F", "nom": "X", "prix_achat_min": 0, "prix_vente_min": 0,
        "stock": 0, "seuil_alerte": 10})
    assert client.get("/api/suggestions", headers=_entetes(jeton)).json() == []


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
    # « recue » ne passe plus par changer_statut : la réception exige lot + date.
    r = client.post(f"/api/commandes/{commande_id}/statut", headers=_entetes(jeton),
                    json={"statut": "recue"})
    assert r.status_code == 400
    assert "réceptionner" in r.json()["detail"]
    # la réception entre le stock (lot et péremption obligatoires)
    r = client.post(f"/api/commandes/{commande_id}/receptionner", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 18,
                    "numero_lot": "LOT-A", "date_peremption": "2028-06-30"}]})
    assert r.status_code == 200
    assert r.json()["statut"] == "recue"
    med = client.get("/api/medicaments", headers=_entetes(jeton)).json()[0]
    assert med["stock"] == 20  # 2 + 18
    # la suggestion est désormais vide
    assert client.get("/api/suggestions", headers=_entetes(jeton)).json() == []


def test_reception_refuse_sans_lot_ni_peremption(tmp_path, monkeypatch):
    """Une réception sans numéro de lot ou sans péremption est refusée."""
    client, jeton = _contexte(tmp_path, monkeypatch)
    f = _fournisseur(client, jeton)
    identifiant = _med(client, jeton, f, stock=2)
    commande = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": f, "lignes": [{"medicament_id": identifiant, "quantite": 5}]}).json()
    client.post(f"/api/commandes/{commande['id']}/statut", headers=_entetes(jeton),
                json={"statut": "envoyee"})
    # sans lot → le schéma refuse (champ obligatoire, 422)
    r = client.post(f"/api/commandes/{commande['id']}/receptionner", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 5, "date_peremption": "2028-06-30"}]})
    assert r.status_code == 422
    # sans péremption → refus aussi
    r = client.post(f"/api/commandes/{commande['id']}/receptionner", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 5, "numero_lot": "LOT-A"}]})
    assert r.status_code == 422
    # péremption au mauvais format → 400 (validation métier)
    r = client.post(f"/api/commandes/{commande['id']}/receptionner", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 5,
                    "numero_lot": "LOT-A", "date_peremption": "30/06/2028"}]})
    assert r.status_code == 400
    # la commande n'est pas reçue et le stock n'a pas bougé
    med = client.get("/api/medicaments", headers=_entetes(jeton)).json()[0]
    assert med["stock"] == 2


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
