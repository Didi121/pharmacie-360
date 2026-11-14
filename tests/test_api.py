"""Tests de l'API (API-01 à API-17) — voir plan-tests.md.

Chaque test s'exécute sur une base temporaire : le serveur de test tourne en
mémoire (TestClient), sans ouvrir de port réseau.
"""
import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_api.db")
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


def _ajouter_medicament(client, jeton: str, code: str = "CIP-001") -> int:
    """Ajoute un médicament via l'API et renvoie son identifiant."""
    reponse = client.post(
        "/api/medicaments",
        headers=_entetes(jeton),
        json={
            "code": code, "nom": "Paracétamol", "dosage": "500 mg", "forme": "comprimé",
            "prix_achat_min": 150, "prix_vente_min": 300, "stock": 50, "seuil_alerte": 5,
        },
    )
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["id"]


@pytest.fixture
def jeton_pharmacien(client) -> str:
    _creer_compte("dr.api")
    return _connecter(client, "dr.api")


@pytest.fixture
def jeton_vendeur(client) -> str:
    _creer_compte("vendeur.api", role="vendeur")
    return _connecter(client, "vendeur.api")


# API-01 : la route de santé renvoie l'état et le profil monnaie.
def test_sante(client):
    reponse = client.get("/api/sante")
    assert reponse.status_code == 200
    corps = reponse.json()
    # SA-01 : l'identité de l'officine ne doit rien ajouter à la santé publique.
    assert set(corps) == {"etat", "monnaie", "fiscalite"}
    assert corps["etat"] == "ok"
    assert corps["monnaie"]["code"] == "XOF"
    assert corps["monnaie"]["symbole"] == "FCFA"
    assert corps["monnaie"]["divisions"] == 1
    assert corps["monnaie"]["coefficient_prix_public"] == {
        "numerateur": 131, "denominateur": 100,
    }
    # /health : alias pour les outils de surveillance (même contenu).
    alias = client.get("/health")
    assert alias.status_code == 200
    assert set(alias.json()) == {"etat", "monnaie"}
    assert alias.json()["etat"] == "ok"


# API-02 : sans jeton, l'accès est refusé.
def test_acces_sans_jeton(client):
    assert client.get("/api/medicaments").status_code == 401


# API-03 : la connexion valide renvoie un jeton, le nom et le rôle.
def test_connexion_valide(client, jeton_pharmacien):
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.api", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["role"] == "pharmacien"
    assert corps["nom_utilisateur"] == "dr.api"
    assert corps["jeton"]


# API-04 : mauvais mot de passe → 401 avec message neutre.
def test_connexion_mauvais_mot_de_passe(client, jeton_pharmacien):
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.api", "mot_de_passe": "mauvais"},
    )
    assert reponse.status_code == 401
    assert reponse.json()["detail"] == (
        "Connexion refusée : nom d'utilisateur ou mot de passe incorrect."
    )


# API-05 : un pharmacien peut créer un compte.
def test_creation_compte_par_pharmacien(client, jeton_pharmacien):
    reponse = client.post(
        "/api/auth/comptes",
        headers=_entetes(jeton_pharmacien),
        json={"nom_utilisateur": "nouveau", "mot_de_passe": "motdepasse456", "role": "vendeur"},
    )
    assert reponse.status_code == 201
    assert reponse.json()["nom_utilisateur"] == "nouveau"


# API-06 : un vendeur ne peut pas créer de compte.
def test_creation_compte_par_vendeur(client, jeton_vendeur):
    reponse = client.post(
        "/api/auth/comptes",
        headers=_entetes(jeton_vendeur),
        json={"nom_utilisateur": "intrus", "mot_de_passe": "motdepasse456", "role": "vendeur"},
    )
    assert reponse.status_code == 403


# API-07 : nom d'utilisateur déjà pris → 409.
def test_creation_compte_duplique(client, jeton_pharmacien):
    reponse = client.post(
        "/api/auth/comptes",
        headers=_entetes(jeton_pharmacien),
        json={"nom_utilisateur": "dr.api", "mot_de_passe": "motdepasse456", "role": "vendeur"},
    )
    assert reponse.status_code == 409


# API-08 : un pharmacien peut ajouter un médicament.
def test_ajout_medicament_par_pharmacien(client, jeton_pharmacien):
    identifiant = _ajouter_medicament(client, jeton_pharmacien)
    reponse = client.get("/api/medicaments", headers=_entetes(jeton_pharmacien))
    assert reponse.status_code == 200
    assert reponse.json()[0]["id"] == identifiant
    assert reponse.json()[0]["prix_vente_min"] == 300


# La route accepte une limite : le web ne télécharge pas 12 000 fiches.
def test_liste_medicaments_limitee(client, jeton_pharmacien):
    _ajouter_medicament(client, jeton_pharmacien, code="CIP-L1")
    _ajouter_medicament(client, jeton_pharmacien, code="CIP-L2")
    reponse = client.get(
        "/api/medicaments?limite=1", headers=_entetes(jeton_pharmacien)
    )
    assert reponse.status_code == 200
    assert len(reponse.json()) == 1


def test_detail_medicament(client, jeton_pharmacien):
    identifiant = _ajouter_medicament(client, jeton_pharmacien, code="DET-1")
    reponse = client.get(
        f"/api/medicaments/{identifiant}", headers=_entetes(jeton_pharmacien)
    )
    assert reponse.status_code == 200
    assert reponse.json()["id"] == identifiant
    assert reponse.json()["code"] == "DET-1"


def test_medicaments_choix_pour_filtres(client, jeton_pharmacien):
    identifiant = _ajouter_medicament(client, jeton_pharmacien, code="CHX-1")
    reponse = client.get("/api/medicaments/choix", headers=_entetes(jeton_pharmacien))
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps == [{"id": identifiant, "nom": "Paracétamol"}]


# API-09 : un vendeur ne peut pas ajouter de médicament.
def test_ajout_medicament_par_vendeur(client, jeton_vendeur):
    reponse = client.post(
        "/api/medicaments",
        headers=_entetes(jeton_vendeur),
        json={
            "code": "CIP-001", "nom": "Paracétamol", "dosage": "500 mg", "forme": "comprimé",
            "prix_achat_min": 150, "prix_vente_min": 300, "stock": 50, "seuil_alerte": 5,
        },
    )
    assert reponse.status_code == 403


# API-10 : modifier un médicament via l'API.
def test_modification_medicament(client, jeton_pharmacien):
    identifiant = _ajouter_medicament(client, jeton_pharmacien)
    reponse = client.put(
        f"/api/medicaments/{identifiant}",
        headers=_entetes(jeton_pharmacien),
        json={"prix_vente_min": 350},
    )
    assert reponse.status_code == 200
    assert reponse.json()["prix_vente_min"] == 350
    assert reponse.json()["stock"] == 50


# API-11 : supprimer un médicament (204), il disparaît ensuite.
def test_suppression_medicament(client, jeton_pharmacien):
    identifiant = _ajouter_medicament(client, jeton_pharmacien)
    reponse = client.delete(
        f"/api/medicaments/{identifiant}", headers=_entetes(jeton_pharmacien)
    )
    assert reponse.status_code == 204
    reponse = client.get("/api/medicaments", headers=_entetes(jeton_pharmacien))
    assert reponse.json() == []


# API-12 : les entrées invalides sont refusées avant d'atteindre la logique (422).
@pytest.mark.parametrize("chemin,corps", [
    ("/api/ventes", {"lignes": [{"medicament_id": 1, "quantite": 0}]}),
    ("/api/medicaments", {"code": "X", "nom": "Y", "stock": -5}),
    ("/api/auth/comptes", {"nom_utilisateur": "x", "mot_de_passe": "12345678", "role": "directeur"}),
])
def test_validation_entrees(client, jeton_pharmacien, chemin, corps):
    reponse = client.post(chemin, headers=_entetes(jeton_pharmacien), json=corps)
    assert reponse.status_code == 422


# API-13 : scénario complet — le pharmacien crée l'article, le vendeur vend.
def test_vente_complete(client, jeton_pharmacien, jeton_vendeur):
    identifiant = _ajouter_medicament(client, jeton_pharmacien)
    reponse = client.post(
        "/api/ventes",
        headers=_entetes(jeton_vendeur),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 2}]},
    )
    assert reponse.status_code == 201
    assert reponse.json()["total_min"] == 600
    reponse = client.get("/api/medicaments", headers=_entetes(jeton_vendeur))
    assert reponse.json()[0]["stock"] == 48


# API-14 : vente au-delà du stock → 400.
def test_vente_stock_insuffisant(client, jeton_pharmacien):
    identifiant = _ajouter_medicament(client, jeton_pharmacien)
    reponse = client.post(
        "/api/ventes",
        headers=_entetes(jeton_pharmacien),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 999}]},
    )
    assert reponse.status_code == 400
    assert "Stock insuffisant" in reponse.json()["detail"]


# API-15 : l'historique est réservé aux pharmaciens.
def test_historique_ventes_reserve_pharmacien(client, jeton_pharmacien, jeton_vendeur):
    identifiant = _ajouter_medicament(client, jeton_pharmacien)
    client.post(
        "/api/ventes",
        headers=_entetes(jeton_vendeur),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]},
    )
    assert client.get("/api/ventes", headers=_entetes(jeton_vendeur)).status_code == 403
    reponse = client.get("/api/ventes", headers=_entetes(jeton_pharmacien))
    assert reponse.status_code == 200
    assert len(reponse.json()) == 1


# API-16 : un médicament sous le seuil apparaît dans /api/alertes.
def test_alertes_endpoint(client, jeton_pharmacien):
    client.post(
        "/api/medicaments",
        headers=_entetes(jeton_pharmacien),
        json={
            "code": "A1", "nom": "Bas", "dosage": "", "forme": "",
            "prix_achat_min": 0, "prix_vente_min": 0, "stock": 2, "seuil_alerte": 5,
        },
    )
    reponse = client.get("/api/alertes", headers=_entetes(jeton_pharmacien))
    assert reponse.status_code == 200
    assert [m["nom"] for m in reponse.json()] == ["Bas"]


# API-17 : les statistiques sont cohérentes avec la base.
def test_stats_endpoint(client, jeton_pharmacien, jeton_vendeur):
    identifiant = _ajouter_medicament(client, jeton_pharmacien)
    client.post(
        "/api/ventes",
        headers=_entetes(jeton_vendeur),
        json={"lignes": [{"medicament_id": identifiant, "quantite": 2}]},
    )
    reponse = client.get("/api/stats", headers=_entetes(jeton_pharmacien))
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["nb_medicaments"] == 1
    assert corps["nb_ventes_jour"] == 1
    assert corps["total_ventes_jour_min"] == 600
    # Valeur du stock au prix d'achat : 50 - 2 vendues = 48 × 150 FCFA.
    assert corps["valeur_stock_achat_min"] == 48 * 150


# --- Sessions révocables (chantier C, issue #13) ----------------------------

def _sessions(client) -> list[dict]:
    """Les lignes de la table `sessions` de la base temporaire du test."""
    conn = base_donnees.connexion()
    try:
        lignes = conn.execute(
            "SELECT * FROM sessions ORDER BY id"
        ).fetchall()
        return [dict(ligne) for ligne in lignes]
    finally:
        conn.close()


def _modifier_session(client, jti: str, colonne: str, valeur: str) -> None:
    """Modifie directement une ligne `sessions` (le test simule l'écoulement du temps)."""
    conn = base_donnees.connexion()
    try:
        conn.execute(
            f"UPDATE sessions SET {colonne} = datetime('now', ?) WHERE jti = ?",
            (valeur, jti),
        )
        conn.commit()
    finally:
        conn.close()


# API-18 : la déconnexion révoque le jeton côté serveur (même copié, il meurt).
def test_deconnexion_revoque_le_jeton(client, jeton_pharmacien):
    reponse = client.post("/api/auth/deconnexion", headers=_entetes(jeton_pharmacien))
    assert reponse.status_code == 200
    reponse = client.get("/api/medicaments", headers=_entetes(jeton_pharmacien))
    assert reponse.status_code == 401
    assert "révoquée" in reponse.json()["detail"]
    # La ligne `sessions` porte bien la date de révocation.
    assert all(s["revoquee_le"] for s in _sessions(client))


# API-19 : changer son mot de passe révoque toutes les sessions du compte.
def test_changement_mot_de_passe_revoque_toutes_les_sessions(client):
    _creer_compte("dr.api")
    jeton1 = _connecter(client, "dr.api")
    jeton2 = _connecter(client, "dr.api")  # un second appareil
    reponse = client.post(
        "/api/auth/mot_de_passe",
        headers=_entetes(jeton1),
        json={"mot_de_passe_actuel": "motdepasse123", "nouveau_mot_de_passe": "nouveaumdp456"},
    )
    assert reponse.status_code == 200
    # Les deux jetons sont révoqués (y compris celui qui a servi au changement).
    assert client.get("/api/medicaments", headers=_entetes(jeton1)).status_code == 401
    assert client.get("/api/medicaments", headers=_entetes(jeton2)).status_code == 401
    # On se reconnecte avec le nouveau mot de passe.
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.api", "mot_de_passe": "nouveaumdp456"},
    )
    assert reponse.status_code == 200


# API-20 : désactiver un compte révoque ses sessions.
def test_desactivation_revoque_les_sessions(client, jeton_pharmacien, jeton_vendeur):
    # Identifiant du vendeur de la fixture.
    reponse = client.get("/api/auth/comptes", headers=_entetes(jeton_pharmacien))
    vendeur_api = next(
        c for c in reponse.json() if c["nom_utilisateur"] == "vendeur.api"
    )
    reponse = client.post(
        f"/api/auth/comptes/{vendeur_api['id']}/activation",
        headers=_entetes(jeton_pharmacien),
        json={"actif": False},
    )
    assert reponse.status_code == 200
    reponse = client.get("/api/medicaments", headers=_entetes(jeton_vendeur))
    assert reponse.status_code == 401


# API-21 : l'inactivité est jugée par le serveur (derniere_activite dépassée → 401).
def test_inactivite_refusee_par_le_serveur(client, jeton_pharmacien):
    _modifier_session(
        client, _sessions(client)[0]["jti"], "derniere_activite", "-901 seconds"
    )
    reponse = client.get("/api/medicaments", headers=_entetes(jeton_pharmacien))
    assert reponse.status_code == 401
    assert "expirée" in reponse.json()["detail"]


# API-22 : chaque requête rafraîchit derniere_activite.
def test_chaque_requete_rafraichit_derniere_activite(client, jeton_pharmacien):
    _modifier_session(client, _sessions(client)[0]["jti"], "derniere_activite", "-60 seconds")
    avant = _sessions(client)[0]["derniere_activite"]
    assert client.get("/api/medicaments", headers=_entetes(jeton_pharmacien)).status_code == 200
    assert _sessions(client)[0]["derniere_activite"] != avant


# API-23 : la connexion crée une ligne de session par jeton, et clôture les expirées.
def test_connexion_cree_et_nettoie_les_sessions(client):
    _creer_compte("dr.api")
    jeton1 = _connecter(client, "dr.api")
    jeton2 = _connecter(client, "dr.api")
    lignes = _sessions(client)
    assert len(lignes) == 2
    assert lignes[0]["jti"] != lignes[1]["jti"]
    assert all(not ligne["revoquee_le"] for ligne in lignes)
    # L'un des deux jetons est arrivé à échéance : la prochaine connexion le
    # clôture et ouvre une nouvelle ligne (jamais de vieille ligne « active »).
    _modifier_session(client, lignes[0]["jti"], "expire_le", "-1 second")
    _connecter(client, "dr.api")
    lignes = _sessions(client)
    assert len(lignes) == 3
    par_jti = {ligne["jti"]: ligne for ligne in lignes}
    assert par_jti[lignes[0]["jti"]]["revoquee_le"]  # l'expirée a été clôturée
    assert not par_jti[lignes[1]["jti"]]["revoquee_le"]  # la valable reste ouverte
    actives = [l for l in lignes if not l["revoquee_le"]]
    assert len(actives) == 2
    # L'ancien jeton expiré est refusé ; le jeton valable fonctionne toujours.
    assert client.get("/api/medicaments", headers=_entetes(jeton1)).status_code == 401
    assert client.get("/api/medicaments", headers=_entetes(jeton2)).status_code == 200
