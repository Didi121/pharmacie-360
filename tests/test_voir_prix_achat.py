"""Tests du chantier E — permission « voir_prix_achat » (issue #15, 2026-11-05).

Décisions figées ici :
- « voir_prix_achat » est une PERMISSION : présente dans le préréglage du rôle
  pharmacien, absente des autres rôles, cochable dans l'écran Comptes comme
  les autres (jamais un « if rôle == pharmacien ») ;
- prix d'achat, marge et valeur du stock ne sortent de l'API que si le compte
  a la permission (réponses comptoir masquées) ;
- GET /api/medicaments exige le module « stock » ;
- POST /api/assistant/chat exige le module « chat ».
"""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_voir_prix_achat.db")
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
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _entetes(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


def _ajouter_med(client, jeton: str, *, numero_lot: str = "", date_peremption: str = "") -> int:
    """Crée un article (achat 150, vente 300, stock 50, alerte 5) via l'API."""
    reponse = client.post(
        "/api/medicaments",
        headers=_entetes(jeton),
        json={
            "code": "CIP-E", "nom": "Paracétamol", "prix_achat_min": 150,
            "prix_vente_min": 300, "stock": 50, "seuil_alerte": 5,
            "numero_lot": numero_lot, "date_peremption": date_peremption,
        },
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["id"]


def _id_compte(client, jeton_admin: str, nom: str) -> int:
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_admin)).json()
    return next(c["id"] for c in comptes if c["nom_utilisateur"] == nom)


# --- La permission : préréglages et cases de l'écran Comptes ------------------

def test_voir_prix_achat_dans_les_presets():
    """La permission est dans le préréglage du pharmacien, absente des autres."""
    assert "voir_prix_achat" in securite.PERMISSIONS_DISPONIBLES
    assert "voir_prix_achat" in securite.PERMISSIONS_PAR_ROLE["pharmacien"]
    for role in ("vendeur", "caissier", "assistant"):
        assert "voir_prix_achat" not in securite.PERMISSIONS_PAR_ROLE[role]


def test_connexion_expose_la_permission_selon_le_role(client):
    """La connexion renvoie les permissions résolues : voir_prix_achat y figure
    pour le pharmacien (préréglage), pas pour le vendeur."""
    _creer("ph")
    _creer("ven", "vendeur")
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "ph", "mot_de_passe": "motdepasse123"},
    ).json()
    assert "voir_prix_achat" in reponse["permissions"]
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "ven", "mot_de_passe": "motdepasse123"},
    ).json()
    assert "voir_prix_achat" not in reponse["permissions"]


def test_permission_cochable_comme_les_autres(client):
    """Un vendeur peut recevoir « voir_prix_achat » via l'écran Comptes : c'est
    une case comme les autres, pas un privilège du rôle pharmacien."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    identifiant = _ajouter_med(client, jeton_ph)
    vendeur_id = _id_compte(client, jeton_ph, "ven")
    reponse = client.post(
        f"/api/auth/comptes/{vendeur_id}/permissions",
        headers=_entetes(jeton_ph),
        json={"permissions": ["voir_prix_achat"]},
    )
    assert reponse.status_code == 200
    assert reponse.json()["permissions"] == ["voir_prix_achat"]
    # Les droits sont relus à chaque requête : le prix d'achat apparaît.
    med = client.get("/api/medicaments", headers=_entetes(jeton_ven)).json()[0]
    assert med["id"] == identifiant
    assert med["prix_achat_min"] == 150


def test_pharmacien_sans_la_case_ne_voit_pas_les_couts(client):
    """La règle suit la permission, pas le rôle : un pharmacien dont on a
    décoché les cases ne voit plus le prix d'achat."""
    _creer("ph1")
    _creer("ph2")
    jeton_ph1 = _jeton(client, "ph1")
    jeton_ph2 = _jeton(client, "ph2")
    _ajouter_med(client, jeton_ph1)
    # ph1 garde la gestion des accès ; ph2 devient une liste explicite sans
    # « voir_prix_achat » (mais avec de quoi gérer le stock).
    ph2_id = _id_compte(client, jeton_ph1, "ph2")
    reponse = client.post(
        f"/api/auth/comptes/{ph2_id}/permissions",
        headers=_entetes(jeton_ph1),
        json={"permissions": ["ajouter_produit", "gerer_acces"]},
    )
    assert reponse.status_code == 200
    med = client.get("/api/medicaments", headers=_entetes(jeton_ph2)).json()[0]
    assert "prix_achat_min" not in med
    assert med["prix_vente_min"] == 300
    # ph1 (préréglage intact) voit toujours le prix d'achat.
    assert client.get("/api/medicaments", headers=_entetes(jeton_ph1)).json()[0]["prix_achat_min"] == 150


# --- Réponses comptoir : prix d'achat, marge et valeur du stock absents -------

def test_medicaments_sans_prix_d_achat_pour_le_vendeur(client):
    """Le comptoir lit la liste des articles sans le prix d'achat."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    _ajouter_med(client, jeton_ph)
    plein = client.get("/api/medicaments", headers=_entetes(jeton_ph)).json()
    assert plein[0]["prix_achat_min"] == 150
    masque = client.get("/api/medicaments", headers=_entetes(jeton_ven)).json()
    assert "prix_achat_min" not in masque[0]
    assert masque[0]["prix_vente_min"] == 300   # le prix de vente reste visible
    assert masque[0]["stock"] == 50


def test_alertes_et_peremptions_sans_prix_d_achat(client):
    """/alertes et /peremptions ne demandent qu'un jeton, mais n'exposent plus
    le prix d'achat aux comptes sans la permission."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    peremption_proche = (date.today() + timedelta(days=15)).isoformat()
    _ajouter_med(client, jeton_ph, numero_lot="LOT-E", date_peremption=peremption_proche)
    client.post(
        "/api/medicaments",
        headers=_entetes(jeton_ph),
        json={"code": "CIP-BAS", "nom": "Bas", "prix_achat_min": 0,
              "prix_vente_min": 0, "stock": 2, "seuil_alerte": 5},
    )
    for chemin in ("/api/alertes", "/api/peremptions"):
        reponse = client.get(chemin, headers=_entetes(jeton_ven))
        assert reponse.status_code == 200, chemin
        assert len(reponse.json()) >= 1, chemin
        for med in reponse.json():
            assert "prix_achat_min" not in med, chemin


def test_vente_au_comptoir_sans_marge_ni_prix_d_achat(client):
    """La réponse d'une vente encaissée ne contient ni marge ni prix d'achat
    pour un compte sans la permission ; le pharmacien les garde."""
    _creer("ph")
    _creer("caisse", "caissier")
    jeton_ph = _jeton(client, "ph")
    jeton_caissier = _jeton(client, "caisse")
    identifiant = _ajouter_med(client, jeton_ph)
    masquee = client.post(
        "/api/ventes",
        headers=_entetes(jeton_caissier),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 2}]},
    ).json()
    assert masquee["total_min"] == 600
    assert "marge_min" not in masquee
    for ligne in masquee["lignes"]:
        assert "prix_achat_min" not in ligne
    pleine = client.post(
        "/api/ventes",
        headers=_entetes(jeton_ph),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]},
    ).json()
    assert pleine["marge_min"] == 150
    assert pleine["lignes"][0]["prix_achat_min"] == 150


def test_stats_sans_marge_ni_valeur_du_stock(client):
    """Le tableau de bord d'un vendeur reçoit les totaux et la TVA, mais ni la
    marge ni la valeur du stock (permission requise)."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    identifiant = _ajouter_med(client, jeton_ph)
    client.post(
        "/api/ventes",
        headers=_entetes(jeton_ven),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 2}]},
    )
    masque = client.get("/api/stats", headers=_entetes(jeton_ven)).json()
    assert masque["total_ventes_jour_min"] == 600
    assert "marge_jour_min" not in masque
    assert "valeur_stock_achat_min" not in masque
    plein = client.get("/api/stats", headers=_entetes(jeton_ph)).json()
    assert plein["marge_jour_min"] == 300
    assert plein["valeur_stock_achat_min"] == 48 * 150


def test_historique_detail_analyses_et_export_masquent_la_marge(client):
    """Toutes les lectures enrichies des ventes masquent la marge sans la
    permission — y compris l'export CSV (colonne vide)."""
    _creer("ph1")
    _creer("ph2")
    jeton_ph1 = _jeton(client, "ph1")
    jeton_ph2 = _jeton(client, "ph2")
    identifiant = _ajouter_med(client, jeton_ph1)
    vente = client.post(
        "/api/ventes",
        headers=_entetes(jeton_ph2),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 2}]},
    ).json()
    # ph2 : liste explicite SANS « voir_prix_achat » (permission, pas rôle).
    ph2_id = _id_compte(client, jeton_ph1, "ph2")
    client.post(
        f"/api/auth/comptes/{ph2_id}/permissions",
        headers=_entetes(jeton_ph1),
        json={"permissions": ["ajouter_produit", "gerer_acces"]},
    )
    # Historique et détail : plus de marge.
    for chemin, est_liste in (("/api/ventes", True), (f"/api/ventes/{vente['id']}", False)):
        corps = client.get(chemin, headers=_entetes(jeton_ph2)).json()
        elements = corps if est_liste else [corps]
        assert all("marge_min" not in element for element in elements), chemin
    detail = client.get(f"/api/ventes/{vente['id']}", headers=_entetes(jeton_ph2)).json()
    assert all("prix_achat_min" not in ligne for ligne in detail["lignes"])
    # Analyse : la marge disparaît des totaux, des ventes et des regroupements.
    analyse = client.get("/api/analyses/ventes", headers=_entetes(jeton_ph2)).json()
    assert "marge_min" not in analyse["totaux"]
    assert all("marge_min" not in v for v in analyse["ventes"])
    assert all("marge_min" not in j for j in analyse["par_jour"])
    assert all("marge_min" not in p for p in analyse["par_produit"])
    # Export : colonne marge vide (l'en-tête reste stable).
    export = client.get("/api/export/ventes", headers=_entetes(jeton_ph2)).text
    lignes = export.strip().split("\r\n")
    assert "marge_min" in lignes[0]
    assert lignes[1].split(";")[9] == ""
    # Le pharmacien au préréglage complet garde tout.
    plein = client.get("/api/analyses/ventes", headers=_entetes(jeton_ph1)).json()
    assert plein["totaux"]["marge_min"] == 300
    assert client.get("/api/export/ventes", headers=_entetes(jeton_ph1)).text.strip().split("\r\n")[1].split(";")[9] == "300"


# --- Modules exigés par les routes -------------------------------------------

def test_medicaments_exigent_le_module_stock(client):
    """GET /api/medicaments refuse (403) sans le module « stock », même pour
    un pharmacien (la coche s'applique à tous les rôles)."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    ph_id = _id_compte(client, jeton, "ph")
    client.post(
        f"/api/auth/comptes/{ph_id}/modules",
        headers=_entetes(jeton),
        json={"modules": ["caisse", "comptes"]},
    )
    assert client.get("/api/medicaments", headers=_entetes(jeton)).status_code == 403
    client.post(
        f"/api/auth/comptes/{ph_id}/modules",
        headers=_entetes(jeton),
        json={"modules": ["stock", "caisse", "comptes"]},
    )
    assert client.get("/api/medicaments", headers=_entetes(jeton)).status_code == 200


def test_assistant_chat_exige_le_module_chat(client):
    """POST /api/assistant/chat refuse (403) sans le module « chat »."""
    _creer("caisse", "caissier")   # préréglage caissier : pas de module chat
    _creer("ven", "vendeur")       # préréglage vendeur : chat inclus
    jeton_caissier = _jeton(client, "caisse")
    jeton_ven = _jeton(client, "ven")
    reponse = client.post(
        "/api/assistant/chat",
        headers=_entetes(jeton_caissier),
        json={"question": "Bonjour"},
    )
    assert reponse.status_code == 403
    reponse = client.post(
        "/api/assistant/chat",
        headers=_entetes(jeton_ven),
        json={"question": "Bonjour"},
    )
    assert reponse.status_code == 200
