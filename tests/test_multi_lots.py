"""Réception multi-lots et fournisseur visible — chantier J (issue #30).

Chaque test travaille sur une base TEMPORAIRE (jamais les données réelles).
La réception multi-lots : une commande reçoit plusieurs lignes pour un même
produit (une par lot), le fournisseur du produit est renvoyé par l'API et le
terminal entre plusieurs lots en plusieurs entrées successives.
"""
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


def _client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_multi_lots.db")
    base_donnees.initialiser_base()
    return TestClient(app)


def _contexte(tmp_path, monkeypatch):
    """Une base temporaire avec pharmacien, fournisseur, article et commande envoyée."""
    client = _client(tmp_path, monkeypatch)
    with client:
        conn = base_donnees.connexion()
        try:
            securite.creer_utilisateur(conn, "ph", "motdepasse123", "pharmacien")
        finally:
            conn.close()
        r = client.post("/api/auth/connexion",
                        json={"nom_utilisateur": "ph", "mot_de_passe": "motdepasse123"})
        entetes = {"Authorization": f"Bearer {r.json()['jeton']}"}
        fournisseur = client.post("/api/fournisseurs", headers=entetes,
                                  json={"nom": "Labo"}).json()
        medicament = client.post("/api/medicaments", headers=entetes, json={
            "code": "CIP-J", "nom": "Paracétamol", "prix_achat_min": 100,
            "prix_vente_min": 200, "stock": 0, "seuil_alerte": 5,
            "fournisseur_id": fournisseur["id"]}).json()
        commande = client.post("/api/commandes", headers=entetes, json={
            "fournisseur_id": fournisseur["id"],
            "lignes": [{"medicament_id": medicament["id"], "quantite": 100}]}).json()
        client.post(f"/api/commandes/{commande['id']}/statut", headers=entetes,
                    json={"statut": "envoyee"})
        return client, entetes, medicament, commande


def _lots(medicament_id: int) -> dict:
    """Les lots de l'article (numéro → quantité), lus dans la base temporaire."""
    conn = base_donnees.connexion()
    try:
        lignes = conn.execute(
            "SELECT numero_lot, quantite FROM lots WHERE medicament_id = ?",
            (medicament_id,),
        ).fetchall()
        return {ligne["numero_lot"]: ligne["quantite"] for ligne in lignes}
    finally:
        conn.close()


def test_reception_deux_lots_meme_produit(tmp_path, monkeypatch):
    """Deux lignes de réception du même produit créent deux lots, stock = somme."""
    client, entetes, medicament, commande = _contexte(tmp_path, monkeypatch)
    r = client.post(f"/api/commandes/{commande['id']}/receptionner", headers=entetes, json={
        "lignes": [
            {"medicament_id": medicament["id"], "quantite": 60,
             "numero_lot": "LOT-A", "date_peremption": "2028-06-01"},
            {"medicament_id": medicament["id"], "quantite": 40,
             "numero_lot": "LOT-B", "date_peremption": "2028-09-01"},
        ]})
    assert r.status_code == 200
    assert r.json()["statut"] == "recue"
    assert _lots(medicament["id"]) == {"LOT-A": 60, "LOT-B": 40}
    med = client.get("/api/medicaments", headers=entetes).json()[0]
    assert med["stock"] == 100
    # une entrée de journal PAR LOT (traçabilité)
    journal = client.get("/api/journal", headers=entetes).json()
    entrees = [e for e in journal if e["action"] == "reception_commande"]
    assert len(entrees) == 2
    assert any("lot LOT-A" in e["details"] for e in entrees)
    assert any("lot LOT-B" in e["details"] for e in entrees)


def test_reception_quantite_negative_ou_nulle_refusee(tmp_path, monkeypatch):
    """Chaque lot reçu doit être strictement positif : le schéma de l'API
    refuse (422) et RIEN n'entre en stock (tout ou rien)."""
    client, entetes, medicament, commande = _contexte(tmp_path, monkeypatch)
    r = client.post(f"/api/commandes/{commande['id']}/receptionner", headers=entetes, json={
        "lignes": [
            {"medicament_id": medicament["id"], "quantite": 60,
             "numero_lot": "LOT-A", "date_peremption": "2028-06-01"},
            {"medicament_id": medicament["id"], "quantite": 0,
             "numero_lot": "LOT-B", "date_peremption": "2028-09-01"},
        ]})
    assert r.status_code == 422
    assert _lots(medicament["id"]) == {}


def test_medicaments_renvoie_fournisseur_id_et_nom(tmp_path, monkeypatch):
    """GET /api/medicaments renvoie fournisseur_id ET le nom du fournisseur."""
    client, entetes, medicament, _ = _contexte(tmp_path, monkeypatch)
    liste = client.get("/api/medicaments", headers=entetes).json()
    assert len(liste) == 1
    assert liste[0]["fournisseur_id"] == medicament["fournisseur_id"]
    assert liste[0]["fournisseur_nom"] == "Labo"


def test_medicament_sans_fournisseur_fournisseur_nom_vide(tmp_path, monkeypatch):
    """Sans fournisseur rattaché, le nom reste vide (jamais d'erreur)."""
    client, entetes, _, _ = _contexte(tmp_path, monkeypatch)
    client.post("/api/medicaments", headers=entetes, json={
        "code": "SANS-F", "nom": "Sans fournisseur", "prix_achat_min": 0,
        "prix_vente_min": 100, "stock": 0, "seuil_alerte": 5})
    liste = client.get("/api/medicaments", headers=entetes).json()
    sans = next(m for m in liste if m["code"] == "SANS-F")
    assert sans["fournisseur_id"] is None
    assert sans["fournisseur_nom"] is None


def test_terminal_deux_entrees_creent_deux_lots(tmp_path, monkeypatch):
    """Le terminal (entrée de stock directe) entre plusieurs lots en plusieurs
    entrées : chaque entrée crée ou complète son lot."""
    client, entetes, medicament, _ = _contexte(tmp_path, monkeypatch)
    for lot, quantite in [("LOT-A", 60), ("LOT-B", 40)]:
        r = client.post(f"/api/medicaments/{medicament['id']}/reapprovisionner",
                        headers=entetes,
                        json={"quantite": quantite, "numero_lot": lot,
                              "date_peremption": "2028-09-01"})
        assert r.status_code == 200, r.text
    assert _lots(medicament["id"]) == {"LOT-A": 60, "LOT-B": 40}
    med = client.get("/api/medicaments", headers=entetes).json()[0]
    assert med["stock"] == 100


def test_terminal_entree_vide_lot_pour_le_lot_suivant():
    """Après une entrée réussie, l'écran terminal vide lot et péremption : le
    lot suivant du même article se saisit immédiatement, sans risque de
    re-soumettre le lot précédent par mégarde (multi-lots au clavier)."""
    import asyncio

    from textual.widgets import Input

    from client_terminal.ecrans.stock import EcranStock
    from client_terminal.main import PharmacieApp

    class ApiFactice:
        """Client API factice : enregistre les entrées envoyées par l'écran."""
        role = "pharmacien"
        modules = ["stock"]
        permissions = ["entree_stock", "voir_prix_achat"]

        def __init__(self) -> None:
            self.entrees: list[tuple] = []

        async def sante(self) -> dict:
            return {}

        async def lister_medicaments(self, recherche: str = "") -> list[dict]:
            return [{"id": 7, "code": "CIP", "nom": "Paracétamol", "forme": "comprimé",
                     "stock": 10, "seuil_alerte": 5, "prix_vente_min": 200}]

        async def reapprovisionner(self, medicament_id, quantite,
                                   numero_lot="", date_peremption="",
                                   prix_achat_min=None, prix_vente_min=None,
                                   montant_ht_min=None, tva_ligne=None) -> dict:
            self.entrees.append((medicament_id, quantite, numero_lot, date_peremption,
                                 prix_achat_min, prix_vente_min, montant_ht_min))
            return {"nom": "Paracétamol"}

        def formater_prix(self, montant: int) -> str:
            return str(montant)

    async def scenario() -> None:
        app = PharmacieApp()
        app.api = ApiFactice()
        async with app.run_test() as pilot:
            ecran = EcranStock()
            await pilot.app.push_screen(ecran)
            await pilot.pause()
            ecran.selection = "7"
            ecran.query_one("#quantite", Input).value = "60"
            ecran.query_one("#lot", Input).value = "LOT-A"
            ecran.query_one("#peremption", Input).value = "2028-09-01"
            ecran._entrer_stock()
            await pilot.pause()
            assert app.api.entrees == [(7, 60, "LOT-A", "2028-09-01", None, None, None)]
            # prêt pour le lot suivant : lot et péremption vidés, sélection et
            # quantité conservées.
            assert ecran.query_one("#lot", Input).value == ""
            assert ecran.query_one("#peremption", Input).value == ""
            assert ecran.query_one("#quantite", Input).value == "60"
            assert ecran.selection == "7"

    asyncio.run(scenario())
