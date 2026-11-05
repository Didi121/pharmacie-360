"""Catalogue des formes galéniques — chantier H (issue #21)."""
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, formes, securite
from serveur.main import app


def _client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "formes.db")
    base_donnees.initialiser_base()
    return TestClient(app)


def _creer_et_connecter(client, nom="ph", role="pharmacien"):
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, nom, "motdepasse123", role)
    finally:
        conn.close()
    r = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"},
    )
    assert r.status_code == 200
    return r.json()["jeton"]


def _h(jeton):
    return {"Authorization": f"Bearer {jeton}"}


def test_formes_copiees_depuis_medicaments(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    jeton = _creer_et_connecter(client)
    client.post("/api/medicaments", headers=_h(jeton), json={
        "code": "F1", "nom": "A", "forme": "Comprimé",
        "prix_achat_min": 50, "prix_vente_min": 100, "stock": 0,
    })
    client.post("/api/medicaments", headers=_h(jeton), json={
        "code": "F2", "nom": "B", "forme": "  comprimé ",
        "prix_achat_min": 50, "prix_vente_min": 100, "stock": 0,
    })
    client.post("/api/medicaments", headers=_h(jeton), json={
        "code": "F3", "nom": "C", "forme": "Sirop",
        "prix_achat_min": 50, "prix_vente_min": 100, "stock": 0,
    })
    liste = client.get("/api/formes", headers=_h(jeton)).json()
    noms = [f["nom"] for f in liste]
    assert "Comprimé" in noms or "comprimé" in [n.casefold() for n in noms]
    assert any(n.casefold() == "sirop" for n in noms)
    # Pas de doublon Comprimé / comprimé
    assert sum(1 for n in noms if n.casefold().strip() == "comprimé") == 1


def test_ajout_forme_et_doublon(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    jeton = _creer_et_connecter(client)
    r = client.post("/api/formes", headers=_h(jeton), json={"nom": "Gélule"})
    assert r.status_code == 201
    assert r.json()["nom"] == "Gélule"
    r2 = client.post("/api/formes", headers=_h(jeton), json={"nom": "  gélule "})
    assert r2.status_code == 400
    assert "existe déjà" in r2.json()["detail"]


def test_forme_refusee_sans_permission(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    jeton = _creer_et_connecter(client, nom="cai", role="caissier")
    r = client.post("/api/formes", headers=_h(jeton), json={"nom": "Ampoule"})
    assert r.status_code == 403


def test_produit_avec_forme_neuve_enrichit_le_catalogue(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    jeton = _creer_et_connecter(client)
    client.post("/api/medicaments", headers=_h(jeton), json={
        "code": "F4", "nom": "D", "forme": "Ovule",
        "prix_achat_min": 80, "prix_vente_min": 200, "stock": 0,
    })
    noms = [f["nom"] for f in client.get("/api/formes", headers=_h(jeton)).json()]
    assert "Ovule" in noms
