"""TVA ajustable à la réception / entrée — chantier P (issue #43)."""
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, fiscalite, securite
from serveur.main import app


def _client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "tva_ligne.db")
    base_donnees.initialiser_base()
    return TestClient(app)


def _ph(client):
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, "ph", "motdepasse123", "pharmacien")
    finally:
        conn.close()
    return client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "ph", "mot_de_passe": "motdepasse123"},
    ).json()["jeton"]


def _h(j):
    return {"Authorization": f"Bearer {j}"}


def _med(client, jeton, *, tva=18, code="CIP-P"):
    return client.post("/api/medicaments", headers=_h(jeton), json={
        "code": code, "nom": "Para", "prix_achat_min": 1000, "prix_vente_min": 1310,
        "stock": 0, "seuil_alerte": 5, "tva_taux": tva,
    }).json()


def test_resoudre_tva_ligne():
    assert fiscalite.resoudre_tva_ligne(18, None) == (18, "taux du produit")
    assert fiscalite.resoudre_tva_ligne(18, -1)[0] == -1
    assert fiscalite.resoudre_tva_ligne(18, 5)[0] == 5


def test_entree_exoneree_sans_toucher_le_produit(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    j = _ph(client)
    m = _med(client, j)
    r = client.post(f"/api/medicaments/{m['id']}/reapprovisionner", headers=_h(j), json={
        "quantite": 10, "numero_lot": "L1", "date_peremption": "2028-01-01",
        "montant_ht_min": 10000, "tva_ligne": -1,
    })
    assert r.status_code == 200, r.text
    assert r.json()["fiscal"]["tva_min"] == 0
    # Le produit reste à 18 %
    fiche = client.get("/api/medicaments", headers=_h(j)).json()
    assert next(x for x in fiche if x["id"] == m["id"])["tva_taux"] == 18


def test_entree_taux_explicite(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    j = _ph(client)
    m = _med(client, j, code="CIP-P2")
    r = client.post(f"/api/medicaments/{m['id']}/reapprovisionner", headers=_h(j), json={
        "quantite": 10, "numero_lot": "L2", "date_peremption": "2028-01-01",
        "montant_ht_min": 10000, "tva_ligne": 5,
    })
    assert r.status_code == 200, r.text
    assert r.json()["fiscal"]["tva_min"] == 500  # 5 % de 10000
    fiche = client.get("/api/medicaments", headers=_h(j)).json()
    assert next(x for x in fiche if x["id"] == m["id"])["tva_taux"] == 18


def test_entree_defaut_taux_produit(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    j = _ph(client)
    m = _med(client, j, code="CIP-P3")
    r = client.post(f"/api/medicaments/{m['id']}/reapprovisionner", headers=_h(j), json={
        "quantite": 10, "numero_lot": "L3", "date_peremption": "2028-01-01",
        "montant_ht_min": 10000,
    })
    assert r.status_code == 200, r.text
    assert r.json()["fiscal"]["tva_min"] == 1800  # 18 %
