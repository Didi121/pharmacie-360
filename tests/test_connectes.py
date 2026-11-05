"""Sessions actives pour le tableau de bord admin — issue #9."""
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


def _client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "connectes.db")
    base_donnees.initialiser_base()
    return TestClient(app)


def test_connectes_liste_la_session_courante(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, "ph", "motdepasse123", "pharmacien")
    finally:
        conn.close()
    r = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "ph", "mot_de_passe": "motdepasse123"},
    )
    jeton = r.json()["jeton"]
    h = {"Authorization": f"Bearer {jeton}"}
    connectes = client.get("/api/auth/connectes", headers=h).json()
    assert len(connectes) >= 1
    assert connectes[0]["nom_utilisateur"] == "ph"
    assert "derniere_activite" in connectes[0]


def test_connectes_interdit_au_caissier(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, "cai", "motdepasse123", "caissier")
    finally:
        conn.close()
    jeton = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "cai", "mot_de_passe": "motdepasse123"},
    ).json()["jeton"]
    r = client.get(
        "/api/auth/connectes",
        headers={"Authorization": f"Bearer {jeton}"},
    )
    assert r.status_code == 403
