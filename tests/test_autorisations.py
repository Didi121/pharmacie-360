"""Tests du chantier A — autorisations explicites (issue #11, 2026-11-04).

Décisions de l'audit officine-erp ↔ P360 :
- colonnes `modules_explicites` / `permissions_explicites` : 0 = préréglage du
  rôle, 1 + liste vide = aucune opération (l'écran Comptes n'écrase plus rien
  en décochant la dernière case) ;
- le préréglage de l'assistant ne contient plus `gerer_produits_controles` ;
- les cases s'appliquent à TOUS les rôles (plus de court-circuit pharmacien) ;
- une seule permission d'administration : `gerer_acces` (création, modules,
  permissions, activation, réinitialisation de mot de passe) ;
- protection du dernier pharmacien actif : refus de lui retirer `gerer_acces`
  et refus de le désactiver.
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_autorisations.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


def _creer(nom: str, role: str = "pharmacien", mdp: str = "motdepasse123") -> None:
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, nom, mdp, role)
    finally:
        conn.close()


def _jeton(client, nom: str, mdp: str = "motdepasse123") -> str:
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": mdp},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def _entetes(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


def _ajouter_med(client, jeton: str, code: str = "CIP-X", **extra) -> int:
    corps = {"code": code, "nom": "Paracétamol", "prix_achat_min": 150,
             "prix_vente_min": 300, "stock": 10, "seuil_alerte": 5, **extra}
    reponse = client.post("/api/medicaments", headers=_entetes(jeton), json=corps)
    assert reponse.status_code == 201, reponse.text
    return reponse.json()["id"]


# --- Cœur : colonnes explicites -----------------------------------------------

def test_colonnes_explicites_a_zero_a_la_creation(conn):
    """Un nouveau compte part du préréglage de son rôle (0 = préréglage)."""
    identifiant = securite.creer_utilisateur(conn, "nouveau", "motdepasse123", "vendeur")
    ligne = conn.execute(
        "SELECT modules_explicites, permissions_explicites FROM utilisateurs WHERE id = ?",
        (identifiant,),
    ).fetchone()
    assert ligne["modules_explicites"] == 0
    assert ligne["permissions_explicites"] == 0


def test_migration_base_existante_conserve_le_preset(tmp_path):
    """Une base existante (ancien schéma, sans les colonnes ni le rôle assistant)
    reçoit les colonnes à 0 = préréglage : les comptes gardent leurs droits.

    C'est le chemin de mise à jour des bases réelles : léger et sans perte.
    """
    chemin = tmp_path / "ancienne.db"
    conn = sqlite3.connect(str(chemin))
    conn.executescript(
        """
        CREATE TABLE utilisateurs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom_utilisateur TEXT NOT NULL UNIQUE,
            mot_de_passe_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('pharmacien', 'vendeur', 'caissier')),
            peut_encaisser INTEGER NOT NULL DEFAULT 1 CHECK (peut_encaisser IN (0, 1)),
            modules TEXT NOT NULL DEFAULT '',
            permissions TEXT NOT NULL DEFAULT '',
            actif INTEGER NOT NULL DEFAULT 1 CHECK (actif IN (0, 1)),
            cree_le TEXT NOT NULL DEFAULT (datetime('now'))
        );
        INSERT INTO utilisateurs (nom_utilisateur, mot_de_passe_hash, role, permissions)
        VALUES ('ancien', 'x', 'pharmacien', '');
        """
    )
    conn.commit()
    conn.close()
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        colonnes = {ligne["name"] for ligne in conn.execute("PRAGMA table_info(utilisateurs)")}
        assert {"modules_explicites", "permissions_explicites"} <= colonnes
        ligne = conn.execute(
            "SELECT role, modules_explicites, permissions_explicites"
            " FROM utilisateurs WHERE nom_utilisateur = 'ancien'"
        ).fetchone()
        assert ligne["role"] == "pharmacien"
        assert ligne["modules_explicites"] == 0  # préréglage : droits conservés
        assert ligne["permissions_explicites"] == 0
        identifiant = conn.execute(
            "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'ancien'"
        ).fetchone()["id"]
        # le préréglage du pharmacien s'applique toujours (liste complète)
        assert "gerer_acces" in securite.permissions_utilisateur(conn, identifiant)
    finally:
        conn.close()


def test_liste_vide_explicite_aucune_operation(conn):
    """1 + liste vide = aucune opération : l'enregistrement est explicite, même vide."""
    ph1 = securite.creer_utilisateur(conn, "ph1", "motdepasse123", "pharmacien")
    ph2 = securite.creer_utilisateur(conn, "ph2", "motdepasse123", "pharmacien")
    # ph2 peut être vidé de ses opérations (ph1 garde la gestion des accès)
    resultat = securite.definir_permissions(conn, ph2, [])
    assert resultat["permissions"] == []
    # les modules n'ont pas de protection : ph1 peut être vidé de ses menus
    resultat = securite.definir_modules(conn, ph1, [])
    assert resultat["modules"] == []
    ligne = conn.execute(
        "SELECT permissions, permissions_explicites FROM utilisateurs WHERE id = ?",
        (ph2,),
    ).fetchone()
    assert ligne["permissions"] == "" and ligne["permissions_explicites"] == 1
    ligne = conn.execute(
        "SELECT modules, modules_explicites FROM utilisateurs WHERE id = ?",
        (ph1,),
    ).fetchone()
    assert ligne["modules"] == "" and ligne["modules_explicites"] == 1


def test_preset_pharmacien_complet(conn, pharmacien):
    """Sans liste explicite, le pharmacien garde tous les préréglages."""
    assert securite.permissions_utilisateur(conn, pharmacien) == list(securite.PERMISSIONS_DISPONIBLES)
    assert securite.modules_utilisateur(conn, pharmacien) == list(securite.MODULES_DISPONIBLES)


def test_preset_assistant_sans_produits_controles(conn):
    """Dispenser les produits contrôlés est une case à cocher, pas un droit de naissance."""
    assert "gerer_produits_controles" not in securite.PERMISSIONS_PAR_ROLE["assistant"]
    identifiant = securite.creer_utilisateur(conn, "assistant.test", "motdepasse123", "assistant")
    assert securite.permissions_utilisateur(conn, identifiant) == []


def test_permissions_administration_fusionnees(conn, pharmacien):
    """Une seule permission d'administration : « gerer_acces ».

    Les anciennes permissions « creer_compte » et « reinitialiser_mot_de_passe »
    n'existent plus : plus personne ne peut réécrire ses modules avec le seul
    droit « mot de passe ».
    """
    assert "creer_compte" not in securite.PERMISSIONS_DISPONIBLES
    assert "reinitialiser_mot_de_passe" not in securite.PERMISSIONS_DISPONIBLES
    with pytest.raises(ValueError, match="inconnue"):
        securite.definir_permissions(conn, pharmacien, ["creer_compte"])
    with pytest.raises(ValueError, match="inconnue"):
        securite.definir_permissions(conn, pharmacien, ["reinitialiser_mot_de_passe"])


# --- Cœur : protection du dernier pharmacien actif ----------------------------

def test_retrait_gerer_acces_refuse_au_dernier_gestionnaire(conn):
    """Tant qu'un autre pharmacien actif gère les accès, on peut retirer la
    permission ; au dernier, c'est refusé."""
    ph1 = securite.creer_utilisateur(conn, "ph1", "motdepasse123", "pharmacien")
    ph2 = securite.creer_utilisateur(conn, "ph2", "motdepasse123", "pharmacien")
    securite.definir_permissions(conn, ph2, ["ajouter_produit"])
    assert "gerer_acces" not in securite.permissions_utilisateur(conn, ph2)
    with pytest.raises(ValueError, match="gerer_acces"):
        securite.definir_permissions(conn, ph1, ["ajouter_produit"])
    # la protection n'a rien modifié
    assert "gerer_acces" in securite.permissions_utilisateur(conn, ph1)


def test_desactivation_dernier_pharmacien_refusee(conn):
    """Impossible de désactiver le dernier pharmacien actif."""
    ph1 = securite.creer_utilisateur(conn, "ph1", "motdepasse123", "pharmacien")
    with pytest.raises(ValueError, match="dernier pharmacien"):
        securite.basculer_activation(conn, ph1, False)
    ph2 = securite.creer_utilisateur(conn, "ph2", "motdepasse123", "pharmacien")
    securite.basculer_activation(conn, ph1, False)
    with pytest.raises(ValueError, match="dernier pharmacien"):
        securite.basculer_activation(conn, ph2, False)


def test_desactivation_seul_gestionnaire_refusee(conn):
    """Même avec un autre pharmacien actif, celui qui gère les accès ne peut
    pas être désactivé s'il est le dernier à les gérer (pas de verrouillage)."""
    ph1 = securite.creer_utilisateur(conn, "ph1", "motdepasse123", "pharmacien")
    ph2 = securite.creer_utilisateur(conn, "ph2", "motdepasse123", "pharmacien")
    securite.definir_permissions(conn, ph2, ["ajouter_produit"])
    with pytest.raises(ValueError, match="gerer_acces"):
        securite.basculer_activation(conn, ph1, False)
    # ph2 (sans gerer_acces) reste désactivable
    securite.basculer_activation(conn, ph2, False)


def test_pas_de_protection_pour_les_autres_roles(conn):
    """La protection ne concerne que le rôle pharmacien."""
    vendeur_id = securite.creer_utilisateur(conn, "ven.test", "motdepasse123", "vendeur")
    securite.definir_permissions(conn, vendeur_id, ["gerer_acces"])
    securite.definir_permissions(conn, vendeur_id, [])
    securite.basculer_activation(conn, vendeur_id, False)
    ligne = conn.execute("SELECT actif FROM utilisateurs WHERE id = ?", (vendeur_id,)).fetchone()
    assert ligne["actif"] == 0


# --- API : cases appliquées à tous les rôles ----------------------------------

def test_connexion_renvoie_modules_et_permissions(client):
    """La réponse de connexion contient les permissions résolues du compte."""
    _creer("ph")
    _creer("ven", "vendeur")
    reponse = client.post("/api/auth/connexion",
                          json={"nom_utilisateur": "ven", "mot_de_passe": "motdepasse123"})
    assert reponse.status_code == 200
    assert reponse.json()["permissions"] == []
    assert "caisse" in reponse.json()["modules"]  # préréglage vendeur conservé
    reponse = client.post("/api/auth/connexion",
                          json={"nom_utilisateur": "ph", "mot_de_passe": "motdepasse123"})
    assert set(reponse.json()["permissions"]) == set(securite.PERMISSIONS_DISPONIBLES)


def test_cases_appliquees_au_pharmacien(client):
    """Décocher une case change les droits du pharmacien lui-même."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    # permissions explicites réduites : « ajouter_produit » retiré → 403
    # (« gerer_acces » reste cochée : le pharmacien est le dernier gestionnaire)
    reponse = client.post("/api/auth/comptes/1/permissions", headers=_entetes(jeton),
                          json={"permissions": ["entree_stock", "gerer_acces"]})
    assert reponse.status_code == 200
    assert client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": "X", "nom": "X", "prix_achat_min": 0, "prix_vente_min": 0}).status_code == 403
    assert client.post(f"/api/medicaments/{identifiant}/reapprovisionner",
                       headers=_entetes(jeton), json={
                           "quantite": 1, "numero_lot": "LOT-A",
                           "date_peremption": "2028-01-01",
                       }).status_code == 200
    # modules explicites réduits : « ventes » retiré → 403 ; stock toujours lisible
    reponse = client.post("/api/auth/comptes/1/modules", headers=_entetes(jeton),
                          json={"modules": ["stock"]})
    assert reponse.status_code == 200
    assert reponse.json()["modules"] == ["stock"]
    assert client.get("/api/ventes", headers=_entetes(jeton)).status_code == 403
    assert client.get("/api/medicaments", headers=_entetes(jeton)).status_code == 200


def test_vente_sans_module_caisse_refusee_meme_pharmacien(client):
    """La coche « caisse » s'applique aussi au pharmacien."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    client.post("/api/auth/comptes/1/modules", headers=_entetes(jeton),
                json={"modules": ["stock", "comptes"]})
    reponse = client.post("/api/ventes", headers=_entetes(jeton),
                          json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]})
    assert reponse.status_code == 403
    # la caisse redonnée → la vente repasse
    client.post("/api/auth/comptes/1/modules", headers=_entetes(jeton),
                json={"modules": ["stock", "comptes", "caisse"]})
    assert client.post("/api/ventes", headers=_entetes(jeton),
                       json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]}).status_code == 201


def test_produit_controle_sans_permission_refuse_meme_pharmacien(client):
    """La coche « gerer_produits_controles » s'applique aussi au pharmacien."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton, liste="stupéfiants")
    ligne = {"medicament_id": identifiant, "quantite": 1,
             "ordonnance": {
                 "date_prescription": "2026-10-28", "numero_ordonnance": "ORD-1",
                 "prescripteur_nom": "Dr Akakpo", "prescripteur_numero": "0587-B",
                 "prescripteur_contact": "+229 97 00 11 22",
                 "prescripteur_qualite": "Médecin généraliste",
                 "formation_sanitaire": "CNHU-HKM",
                 "patient": "Mme Soglo — +229 96 00 33 44",
             }}
    client.post("/api/auth/comptes/1/permissions", headers=_entetes(jeton),
                json={"permissions": ["ajouter_produit", "gerer_acces"]})
    reponse = client.post("/api/ventes", headers=_entetes(jeton),
                          json={"lignes": [ligne]})
    assert reponse.status_code == 403
    # la permission redonnée → la vente passe
    client.post("/api/auth/comptes/1/permissions", headers=_entetes(jeton),
                json={"permissions": ["ajouter_produit", "gerer_produits_controles", "gerer_acces"]})
    assert client.post("/api/ventes", headers=_entetes(jeton),
                       json={"lignes": [ligne]}).status_code == 201


def test_statut_commande_sans_permission_refuse_meme_pharmacien(client):
    """L'envoi d'une commande suit sa coche, même pour un pharmacien."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    fournisseur = client.post("/api/fournisseurs", headers=_entetes(jeton),
                              json={"nom": "Labo"}).json()["id"]
    identifiant = _ajouter_med(client, jeton, fournisseur_id=fournisseur)
    commande = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": fournisseur,
        "lignes": [{"medicament_id": identifiant, "quantite": 2}],
    }).json()
    client.post("/api/auth/comptes/1/permissions", headers=_entetes(jeton),
                json={"permissions": ["creer_commande", "gerer_acces"]})
    reponse = client.post(f"/api/commandes/{commande['id']}/statut",
                          headers=_entetes(jeton), json={"statut": "envoyee"})
    assert reponse.status_code == 403
    client.post("/api/auth/comptes/1/permissions", headers=_entetes(jeton),
                json={"permissions": ["creer_commande", "envoyer_commande", "gerer_acces"]})
    assert client.post(f"/api/commandes/{commande['id']}/statut",
                       headers=_entetes(jeton), json={"statut": "envoyee"}).status_code == 200


# --- API : une seule permission d'administration ------------------------------

def test_gestion_comptes_uniquement_gerer_acces(client):
    """Modules, permissions, activation et mot de passe passent tous par
    « gerer_acces » — et la création aussi."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    portes = [
        ("/api/auth/comptes", {"nom_utilisateur": "x", "mot_de_passe": "motdepasse123", "role": "vendeur"}),
        ("/api/auth/comptes/1/modules", {"modules": ["stock"]}),
        ("/api/auth/comptes/1/permissions", {"permissions": ["entree_stock"]}),
        ("/api/auth/comptes/1/activation", {"actif": False}),
        ("/api/auth/comptes/1/mot_de_passe", {"nouveau_mot_de_passe": "nouveaumdp123"}),
    ]
    # sans « gerer_acces », toutes les portes de gestion sont fermées
    for chemin, corps in portes:
        reponse = client.post(chemin, headers=_entetes(jeton_ven), json=corps)
        assert reponse.status_code == 403, chemin
    # l'ancienne permission « reinitialiser_mot_de_passe » n'existe plus
    reponse = client.post("/api/auth/comptes/2/permissions", headers=_entetes(jeton_ph),
                          json={"permissions": ["reinitialiser_mot_de_passe"]})
    assert reponse.status_code == 400
    # avec « gerer_acces », le vendeur gère tout (tous les rôles)
    client.post("/api/auth/comptes/2/permissions", headers=_entetes(jeton_ph),
                json={"permissions": ["gerer_acces"]})
    assert client.post("/api/auth/comptes", headers=_entetes(jeton_ven), json={
        "nom_utilisateur": "nouv", "mot_de_passe": "motdepasse123", "role": "caissier"}).status_code == 201
    assert client.post("/api/auth/comptes/3/modules", headers=_entetes(jeton_ven),
                       json={"modules": ["stock"]}).status_code == 200
    assert client.post("/api/auth/comptes/3/permissions", headers=_entetes(jeton_ven),
                       json={"permissions": ["gerer_produits_controles"]}).status_code == 400
    assert client.post("/api/auth/comptes/3/activation", headers=_entetes(jeton_ven),
                       json={"actif": False}).status_code == 200
    assert client.post("/api/auth/comptes/3/mot_de_passe", headers=_entetes(jeton_ven),
                       json={"nouveau_mot_de_passe": "nouveaumdp123"}).status_code == 200


def test_lectures_stock_et_fournisseurs_suivent_les_modules(client):
    """Retirer les menus retire aussi la lecture par l'API.

    Alertes et péremptions : module « stock » ou « tableau ».
    Fiches fournisseurs (téléphone, e-mail, IFU) : fournisseurs, entrées,
    produits ou commandes. Un compte limité à « comptes » ne lit plus rien
    de tout cela ; un jeton valide ne suffit plus.
    """
    _creer("ph")
    _creer("limite", "vendeur")
    conn = base_donnees.connexion()
    try:
        limite = conn.execute(
            "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'limite'"
        ).fetchone()["id"]
        securite.definir_modules(conn, limite, ["comptes"], par_utilisateur_id=limite)
    finally:
        conn.close()
    jeton = _jeton(client, "limite")
    for chemin in ("/api/alertes", "/api/peremptions", "/api/fournisseurs"):
        refus = client.get(chemin, headers=_entetes(jeton))
        assert refus.status_code == 403, chemin

    conn = base_donnees.connexion()
    try:
        securite.definir_modules(conn, limite, ["tableau"])
    finally:
        conn.close()
    # Le jeton déjà émis relit les modules en base à chaque requête.
    assert client.get("/api/alertes", headers=_entetes(jeton)).status_code == 200
    assert client.get("/api/peremptions", headers=_entetes(jeton)).status_code == 200
    assert client.get("/api/fournisseurs", headers=_entetes(jeton)).status_code == 403

    conn = base_donnees.connexion()
    try:
        securite.definir_modules(conn, limite, ["entrees"])
    finally:
        conn.close()
    assert client.get("/api/fournisseurs", headers=_entetes(jeton)).status_code == 200
    assert client.get("/api/alertes", headers=_entetes(jeton)).status_code == 403


# --- API : protection du dernier pharmacien actif -----------------------------

def test_dernier_pharmacien_protege_via_api(client):
    """Retirer « gerer_acces » ou désactiver le dernier pharmacien actif est refusé."""
    _creer("ph1")
    _creer("ph2")
    jeton = _jeton(client, "ph1")
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton)).json()
    ids = {c["nom_utilisateur"]: c["id"] for c in comptes}
    # ph2 peut perdre la gestion : ph1 la garde
    reponse = client.post(f"/api/auth/comptes/{ids['ph2']}/permissions",
                          headers=_entetes(jeton), json={"permissions": ["ajouter_produit"]})
    assert reponse.status_code == 200
    # ph1 est le dernier gestionnaire → refusé
    reponse = client.post(f"/api/auth/comptes/{ids['ph1']}/permissions",
                          headers=_entetes(jeton), json={"permissions": ["ajouter_produit"]})
    assert reponse.status_code == 400
    assert "gerer_acces" in reponse.json()["detail"]
    # la désactivation de ph2 passe, celle de ph1 (dernier actif) est refusée
    assert client.post(f"/api/auth/comptes/{ids['ph2']}/activation",
                       headers=_entetes(jeton), json={"actif": False}).status_code == 200
    reponse = client.post(f"/api/auth/comptes/{ids['ph1']}/activation",
                          headers=_entetes(jeton), json={"actif": False})
    assert reponse.status_code == 400
