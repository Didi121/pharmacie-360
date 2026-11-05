"""Tests bonus (hors plan des 76) : gestion complète (2026-11-04).

E6 sécurité (force brute, révocation, mot de passe) · E7 comptes/audit ·
E8 péremption/lots · E9 fournisseurs · E10 clients/factures/MoMo ·
E11 historique/annulation/export.
"""
import csv
import io

import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_gestion.db")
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
    r = client.post("/api/auth/connexion",
                    json={"nom_utilisateur": nom, "mot_de_passe": mdp})
    assert r.status_code == 200, r.text
    return r.json()["jeton"]


def _entetes(jeton: str) -> dict:
    return {"Authorization": f"Bearer {jeton}"}


def _ajouter_med(client, jeton: str, code: str = "CIP-X", stock: int = 10, **extra) -> int:
    corps = {"code": code, "nom": "Paracétamol", "prix_achat_min": 150,
             "prix_vente_min": 300, "stock": stock, "seuil_alerte": 5, **extra}
    r = client.post("/api/medicaments", headers=_entetes(jeton), json=corps)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _grille_complete() -> dict:
    """La grille officielle complète exigée par le chantier F (issue #16)."""
    return {
        "date_prescription": "2026-10-28", "numero_ordonnance": "ORD-1",
        "prescripteur_nom": "Dr Akakpo", "prescripteur_numero": "0587-B",
        "prescripteur_contact": "+229 97 00 11 22",
        "prescripteur_qualite": "Médecin généraliste",
        "formation_sanitaire": "CNHU-HKM", "patient": "Mme Soglo — +229 96 00 33 44",
    }


# --- E6.1 : force brute ----------------------------------------------------

def test_force_brute_limitee(client):
    _creer("ph")
    for _ in range(5):
        client.post("/api/auth/connexion",
                    json={"nom_utilisateur": "ph", "mot_de_passe": "mauvais"})
    # même le bon mot de passe est bloqué pendant la fenêtre
    r = client.post("/api/auth/connexion",
                    json={"nom_utilisateur": "ph", "mot_de_passe": "motdepasse123"})
    assert r.status_code == 429


# --- E6.2 : révocation de session -------------------------------------------

def test_session_revoquee_compte_supprime(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    conn = base_donnees.connexion()
    try:
        conn.execute("DELETE FROM utilisateurs WHERE nom_utilisateur = 'ph'")
        conn.commit()
    finally:
        conn.close()
    assert client.get("/api/medicaments", headers=_entetes(jeton)).status_code == 401


# --- E6.4 : mot de passe par l'utilisateur ----------------------------------

def test_changement_mot_de_passe_soi_meme(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    r = client.post("/api/auth/mot_de_passe", headers=_entetes(jeton), json={
        "mot_de_passe_actuel": "motdepasse123", "nouveau_mot_de_passe": "nouveaumdp456"})
    assert r.status_code == 200
    assert client.post("/api/auth/connexion",
                       json={"nom_utilisateur": "ph", "mot_de_passe": "motdepasse123"}).status_code == 401
    assert client.post("/api/auth/connexion",
                       json={"nom_utilisateur": "ph", "mot_de_passe": "nouveaumdp456"}).status_code == 200


def test_changement_mot_de_passe_mauvais_actuel(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    r = client.post("/api/auth/mot_de_passe", headers=_entetes(jeton), json={
        "mot_de_passe_actuel": "mauvais", "nouveau_mot_de_passe": "nouveaumdp456"})
    assert r.status_code == 400


# --- E7 : comptes et journal -------------------------------------------------

def test_lister_comptes_sans_hash(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    r = client.get("/api/auth/comptes", headers=_entetes(jeton))
    assert r.status_code == 200
    comptes = r.json()
    assert any(c["nom_utilisateur"] == "ph" for c in comptes)
    assert all("mot_de_passe" not in c for c in comptes)


def test_reinitialisation_par_pharmacien(client):
    _creer("ph")
    _creer("ven", "vendeur")
    jeton = _jeton(client, "ph")
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton)).json()
    vendeur_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "ven")
    r = client.post(f"/api/auth/comptes/{vendeur_id}/mot_de_passe",
                    headers=_entetes(jeton), json={"nouveau_mot_de_passe": "nouveaumdp456"})
    assert r.status_code == 200
    assert client.post("/api/auth/connexion",
                       json={"nom_utilisateur": "ven", "mot_de_passe": "nouveaumdp456"}).status_code == 200


def test_lister_comptes_reserve_pharmacien(client):
    _creer("ph")
    _creer("ven", "vendeur")
    jeton = _jeton(client, "ven")
    assert client.get("/api/auth/comptes", headers=_entetes(jeton)).status_code == 403


def test_journal_endpoint(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    r = client.get("/api/journal", headers=_entetes(jeton))
    assert r.status_code == 200
    assert "connexion" in [e["action"] for e in r.json()]


def test_journal_reserve_pharmacien(client):
    _creer("ph")
    _creer("ven", "vendeur")
    jeton = _jeton(client, "ven")
    assert client.get("/api/journal", headers=_entetes(jeton)).status_code == 403


# --- Journal : pagination au-delà des 200 entrées (2026-11-04, issue #7) ------

def test_journal_pagination_api(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    conn = base_donnees.connexion()
    try:
        # 250 entrées d'audit en une seule transaction (rapide et silencieuse).
        with base_donnees.transaction(conn):
            for i in range(250):
                securite.journaliser_sans_commit(conn, None, "test", f"entrée {i}")
    finally:
        conn.close()
    page1 = client.get("/api/journal", params={"limite": 100, "decalage": 0},
                       headers=_entetes(jeton)).json()
    page2 = client.get("/api/journal", params={"limite": 100, "decalage": 100},
                       headers=_entetes(jeton)).json()
    page3 = client.get("/api/journal", params={"limite": 100, "decalage": 200},
                       headers=_entetes(jeton)).json()
    assert len(page1) == len(page2) == 100
    assert len(page3) >= 51          # les 50 restantes + la connexion du test
    identifiants = [e["id"] for e in page1 + page2 + page3]
    assert len(identifiants) == len(set(identifiants))
    # le défaut reste 200 (comportement d'avant, sans décalage)
    par_defaut = client.get("/api/journal", headers=_entetes(jeton)).json()
    assert len(par_defaut) == 200


def test_journal_pagination_parametres_invalides_api(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    assert client.get("/api/journal", params={"limite": 0},
                      headers=_entetes(jeton)).status_code == 422
    assert client.get("/api/journal", params={"limite": 1001},
                      headers=_entetes(jeton)).status_code == 422
    assert client.get("/api/journal", params={"decalage": -1},
                      headers=_entetes(jeton)).status_code == 422


# --- E8 : péremption / lots ---------------------------------------------------

def test_medicament_avec_lot_et_peremption(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    _ajouter_med(client, jeton, numero_lot="LOT-42", date_peremption="2027-12-31")
    med = client.get("/api/medicaments", headers=_entetes(jeton)).json()[0]
    assert med["numero_lot"] == "LOT-42"
    assert med["date_peremption"] == "2027-12-31"


def test_peremption_invalide_refusee(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    r = client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": "X", "nom": "X", "prix_achat_min": 0, "prix_vente_min": 0, "stock": 0,
        "date_peremption": "31/12/2027"})
    assert r.status_code == 400


def test_liste_peremptions(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    _ajouter_med(client, jeton, code="CIP-PERIME", date_peremption="2020-01-01")
    _ajouter_med(client, jeton, code="CIP-OK", date_peremption="2030-01-01")
    r = client.get("/api/peremptions", headers=_entetes(jeton))
    codes = [m["code"] for m in r.json()]
    assert "CIP-PERIME" in codes
    assert "CIP-OK" not in codes


# --- E9 : fournisseurs ---------------------------------------------------------

def test_fournisseur_crud_et_rattachement(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    r = client.post("/api/fournisseurs", headers=_entetes(jeton),
                    json={"nom": "Labo Santé", "telephone": "01020304"})
    assert r.status_code == 201
    fournisseur_id = r.json()["id"]
    _ajouter_med(client, jeton, fournisseur_id=fournisseur_id)
    med = client.get("/api/medicaments", headers=_entetes(jeton)).json()[0]
    assert med["fournisseur_id"] == fournisseur_id
    r = client.put(f"/api/fournisseurs/{fournisseur_id}", headers=_entetes(jeton),
                   json={"email": "contact@labo.com"})
    assert r.status_code == 200
    # rattaché à un médicament → suppression protégée
    assert client.delete(f"/api/fournisseurs/{fournisseur_id}",
                         headers=_entetes(jeton)).status_code == 400


def test_fournisseur_duplique(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    client.post("/api/fournisseurs", headers=_entetes(jeton), json={"nom": "Labo"})
    assert client.post("/api/fournisseurs", headers=_entetes(jeton),
                       json={"nom": "Labo"}).status_code == 400


# --- E10 : clients, factures internes, MoMo ---------------------------------------

def test_vente_avec_client_et_facture_momo(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    r = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 2}],
        "client_nom": "Mme Koné", "client_telephone": "0700000000",
        "mode_paiement": "momo", "reference_paiement": "TX-123"})
    assert r.status_code == 201, r.text
    vente = r.json()
    assert vente["client_nom"] == "Mme Koné"
    assert vente["mode_paiement"] == "momo"
    assert vente["reference_paiement"] == "TX-123"
    assert vente["facture_numero"].startswith("F-")
    assert vente["facture_numero"].endswith("000000001")


def test_factures_sequentielles_et_uniques(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton, stock=100)
    numeros = set()
    for _ in range(3):
        r = client.post("/api/ventes", headers=_entetes(jeton),
                        json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]})
        numeros.add(r.json()["facture_numero"])
    assert len(numeros) == 3


def test_mode_paiement_invalide(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    assert client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 1}],
        "mode_paiement": "cheque"}).status_code == 422


# --- E11 : historique, annulation, export --------------------------------------

def test_historique_et_detail(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    vente = client.post("/api/ventes", headers=_entetes(jeton),
                        json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]}).json()
    r = client.get("/api/ventes", headers=_entetes(jeton))
    assert r.status_code == 200
    assert any(v["facture_numero"] == vente["facture_numero"] for v in r.json())
    r = client.get(f"/api/ventes/{vente['id']}", headers=_entetes(jeton))
    assert r.status_code == 200
    assert r.json()["lignes"][0]["quantite"] == 1


def test_annulation_restaure_le_stock(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton, stock=10)
    vente = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 4}]}).json()
    r = client.post(f"/api/ventes/{vente['id']}/annuler", headers=_entetes(jeton))
    assert r.status_code == 200
    assert r.json()["statut"] == "annulee"
    assert client.get("/api/medicaments", headers=_entetes(jeton)).json()[0]["stock"] == 10
    # double annulation refusée
    assert client.post(f"/api/ventes/{vente['id']}/annuler",
                       headers=_entetes(jeton)).status_code == 400


def test_annulation_reservee_pharmacien(client):
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    identifiant = _ajouter_med(client, jeton_ph)
    vente = client.post("/api/ventes", headers=_entetes(jeton_ven),
                        json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]}).json()
    assert client.post(f"/api/ventes/{vente['id']}/annuler",
                       headers=_entetes(jeton_ven)).status_code == 403


def test_export_csv(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    client.post("/api/ventes", headers=_entetes(jeton),
                json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]})
    r = client.get("/api/export/ventes", headers=_entetes(jeton))
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    lignes = list(csv.DictReader(io.StringIO(r.text), delimiter=";"))
    assert len(lignes) == 1
    assert lignes[0]["facture_numero"].startswith("F-")


# --- Entrée en stock avec traçabilité (2026-11-04) -----------------------------

def test_entree_stock_avec_tracabilite(client):
    """Une réception peut enregistrer fournisseur, n° de lot et péremption."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    r = client.post("/api/fournisseurs", headers=_entetes(jeton), json={"nom": "Labo"})
    fournisseur_id = r.json()["id"]
    identifiant = _ajouter_med(client, jeton)
    r = client.post(f"/api/medicaments/{identifiant}/reapprovisionner",
                    headers=_entetes(jeton), json={
                        "quantite": 30, "numero_lot": "LOT-2026-A", 
                        "date_peremption": "2028-06-30", "fournisseur_id": fournisseur_id})
    assert r.status_code == 200
    med = client.get("/api/medicaments", headers=_entetes(jeton)).json()[0]
    assert med["stock"] == 40                    # 10 + 30
    assert med["numero_lot"] == "LOT-2026-A"
    assert med["date_peremption"] == "2028-06-30"
    assert med["fournisseur_id"] == fournisseur_id
    # le journal garde la trace
    journal = client.get("/api/journal", headers=_entetes(jeton)).json()
    entree = next(e for e in journal if e["action"] == "reapprovisionnement")
    assert "LOT-2026-A" in entree["details"]
    assert "2028-06-30" in entree["details"]


def test_entree_stock_peremption_invalide(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    r = client.post(f"/api/medicaments/{identifiant}/reapprovisionner",
                    headers=_entetes(jeton), json={"quantite": 5, "date_peremption": "30/06/2028"})
    assert r.status_code == 400


# --- Fiscalité, marges, réception de commandes (2026-11-05) ----------------------

def test_facture_fiscale_ht_tva_marge(client):
    """La facture décompose HT / TVA (18 % en dedans, taux explicite) et la marge est exacte."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton, tva_taux=18)   # achat 150, vente 300, TVA 18 %
    vente = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 2}]}).json()
    assert vente["total_min"] == 600
    assert vente["ht_min"] == round(600 / 1.18)   # 508
    assert vente["tva_min"] == 600 - round(600 / 1.18)
    assert vente["marge_min"] == 300               # 2 × (300 - 150)


def test_marge_figee_a_la_vente(client):
    """La marge d'une vente passée ne change pas si le prix d'achat change ensuite."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    vente = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 2}]}).json()
    assert vente["marge_min"] == 300
    client.put(f"/api/medicaments/{identifiant}", headers=_entetes(jeton),
               json={"prix_achat_min": 500})
    detail = client.get(f"/api/ventes/{vente['id']}", headers=_entetes(jeton)).json()
    assert detail["marge_min"] == 300   # figée


def test_changement_prix_journalise(client):
    """Chaque changement de prix est tracé avec l'ancien et le nouveau."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton)
    client.put(f"/api/medicaments/{identifiant}", headers=_entetes(jeton),
               json={"prix_vente_min": 350})
    journal = client.get("/api/journal", headers=_entetes(jeton)).json()
    entree = next(e for e in journal if e["action"] == "modification_medicament")
    assert "prix de vente : 300 → 350" in entree["details"]


def test_reception_commande_quantites_reelles(client):
    """La réception d'une commande émise entre la quantité réellement livrée + lot/péremption."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    f = client.post("/api/fournisseurs", headers=_entetes(jeton), json={"nom": "Labo"}).json()["id"]
    identifiant = _ajouter_med(client, jeton, fournisseur_id=f, stock=2)
    commande = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": f, "lignes": [{"medicament_id": identifiant, "quantite": 18}]}).json()
    client.post(f"/api/commandes/{commande['id']}/statut", headers=_entetes(jeton),
                json={"statut": "envoyee"})
    r = client.post(f"/api/commandes/{commande['id']}/receptionner", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 15,
                    "numero_lot": "LOT-REC-1", "date_peremption": "2028-05-01"}]})
    assert r.status_code == 200
    assert r.json()["statut"] == "recue"
    med = client.get("/api/medicaments", headers=_entetes(jeton)).json()[0]
    assert med["stock"] == 17            # 2 + 15 (quantité réelle)
    assert med["numero_lot"] == "LOT-REC-1"
    assert med["date_peremption"] == "2028-05-01"
    assert med["fournisseur_id"] == f
    journal = client.get("/api/journal", headers=_entetes(jeton)).json()
    entree = next(e for e in journal if e["action"] == "reception_commande")
    assert "commande n°" + str(commande["id"]) in entree["details"]


def test_reception_article_hors_commande_refusee(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    f = client.post("/api/fournisseurs", headers=_entetes(jeton), json={"nom": "Labo"}).json()["id"]
    identifiant = _ajouter_med(client, jeton, fournisseur_id=f)
    autre = _ajouter_med(client, jeton, code="CIP-AUTRE", fournisseur_id=f)
    commande = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": f, "lignes": [{"medicament_id": identifiant, "quantite": 5}]}).json()
    client.post(f"/api/commandes/{commande['id']}/statut", headers=_entetes(jeton),
                json={"statut": "envoyee"})
    r = client.post(f"/api/commandes/{commande['id']}/receptionner", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": autre, "quantite": 3}]})
    assert r.status_code == 400


def test_export_commande_csv(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    f = client.post("/api/fournisseurs", headers=_entetes(jeton), json={"nom": "Labo"}).json()["id"]
    identifiant = _ajouter_med(client, jeton, fournisseur_id=f)
    commande = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": f, "lignes": [{"medicament_id": identifiant, "quantite": 8}]}).json()
    r = client.get(f"/api/export/commandes/{commande['id']}", headers=_entetes(jeton))
    assert r.status_code == 200
    assert "text/csv" in r.headers["content-type"]
    assert "code;nom;quantite" in r.text
    assert "CIP-X" in r.text


def test_export_suggestions_csv(client):
    _creer("ph")
    jeton = _jeton(client, "ph")
    f = client.post("/api/fournisseurs", headers=_entetes(jeton), json={"nom": "Labo"}).json()["id"]
    _ajouter_med(client, jeton, fournisseur_id=f, stock=2, seuil=10)
    r = client.get("/api/export/suggestions", headers=_entetes(jeton))
    assert r.status_code == 200
    assert "code;nom;fournisseur" in r.text


# --- Produits contrôlés, comptes désactivés, audit append-only (inspiré d'officine-erp) --

def test_produit_controle_reserve_aux_habilités(client):
    """Un produit contrôlé exige la permission (ou le rôle pharmacien).

    Chantier F : une vente contrôlée exige en plus la grille officielle
    complète (ordonnance, prescripteur, malade) et une liste I ou II.
    """
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    identifiant = _ajouter_med(client, jeton_ph, liste="stupéfiants")
    ligne = {"medicament_id": identifiant, "quantite": 1,
             "ordonnance": _grille_complete()}
    # vendeur sans habilitation → 403
    r = client.post("/api/ventes", headers=_entetes(jeton_ven),
                    json={"lignes": [ligne]})
    assert r.status_code == 403
    # le pharmacien peut (grille complète)
    assert client.post("/api/ventes", headers=_entetes(jeton_ph),
                       json={"lignes": [ligne]}).status_code == 201
    # un vendeur explicitement habilité peut aussi
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    vendeur_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "ven")
    client.post(f"/api/auth/comptes/{vendeur_id}/permissions",
                headers=_entetes(jeton_ph), json={"permissions": ["gerer_produits_controles"]})
    assert client.post("/api/ventes", headers=_entetes(jeton_ven),
                       json={"lignes": [ligne]}).status_code == 201


def test_caissier_ne_peut_pas_recevoir_la_permission_controlee(client):
    """Règle réglementaire : le caissier ne reçoit jamais la permission contrôlée."""
    _creer("ph")
    _creer("caisse", "caissier")
    jeton_ph = _jeton(client, "ph")
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    caissier_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "caisse")
    r = client.post(f"/api/auth/comptes/{caissier_id}/permissions",
                    headers=_entetes(jeton_ph), json={"permissions": ["gerer_produits_controles"]})
    assert r.status_code == 400


def test_compte_desactive_401_uniforme_et_revocation(client):
    """Désactiver un compte : connexion refusée avec le même 401 que pour un inconnu,
    et les sessions existantes sont révoquées immédiatement."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    vendeur_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "ven")
    jeton_ven = _jeton(client, "ven")
    assert client.get("/api/medicaments", headers=_entetes(jeton_ven)).status_code == 200
    r = client.post(f"/api/auth/comptes/{vendeur_id}/activation",
                    headers=_entetes(jeton_ph), json={"actif": False})
    assert r.status_code == 200
    # session révoquée
    assert client.get("/api/medicaments", headers=_entetes(jeton_ven)).status_code == 401
    # même message que pour un compte inconnu (pas de fuite d'information)
    r1 = client.post("/api/auth/connexion",
                     json={"nom_utilisateur": "ven", "mot_de_passe": "motdepasse123"})
    r2 = client.post("/api/auth/connexion",
                     json={"nom_utilisateur": "inconnu", "mot_de_passe": "x"})
    assert r1.status_code == 401 and r2.status_code == 401
    assert r1.json()["detail"] == r2.json()["detail"]
    # réactivation → la connexion repasse
    client.post(f"/api/auth/comptes/{vendeur_id}/activation",
                headers=_entetes(jeton_ph), json={"actif": True})
    assert client.post("/api/auth/connexion",
                       json={"nom_utilisateur": "ven", "mot_de_passe": "motdepasse123"}).status_code == 200


def test_activation_reservee_gerer_acces(client):
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ven = _jeton(client, "ven")
    assert client.post("/api/auth/comptes/1/activation",
                       headers=_entetes(jeton_ven), json={"actif": False}).status_code == 403


def test_audit_append_only(client):
    """Le journal d'audit ne peut être ni modifié ni effacé, même en SQL direct."""
    _creer("ph")
    _jeton(client, "ph")  # la connexion crée une entrée d'audit
    conn = base_donnees.connexion()
    try:
        with pytest.raises(Exception):
            conn.execute("UPDATE journal SET action = 'truque' WHERE id = 1")
        with pytest.raises(Exception):
            conn.execute("DELETE FROM journal WHERE id = 1")
    finally:
        conn.close()


def test_assistant_peut_dispenser_les_controles(client):
    """Le profil assistant peut vendre les produits contrôlés SI on lui accorde
    la permission (case à cocher — plus un droit de naissance)."""
    _creer("ph")
    _creer("ass", "assistant")
    jeton_ph = _jeton(client, "ph")
    jeton_ass = _jeton(client, "ass")
    identifiant = _ajouter_med(client, jeton_ph, liste="stupéfiants")
    ligne = {"medicament_id": identifiant, "quantite": 1,
             "ordonnance": _grille_complete()}
    # préréglage assistant : caisse, mais PLUS la permission contrôlée
    connexion = client.post("/api/auth/connexion",
                            json={"nom_utilisateur": "ass", "mot_de_passe": "motdepasse123"}).json()
    assert "caisse" in connexion["modules"]
    assert connexion["permissions"] == []
    # sans la case cochée, la vente d'un produit contrôlé est refusée
    assert client.post("/api/ventes", headers=_entetes(jeton_ass),
                       json={"lignes": [ligne]}).status_code == 403
    # l'admin coche la permission → la vente passe
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    assistant_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "ass")
    client.post(f"/api/auth/comptes/{assistant_id}/permissions",
                headers=_entetes(jeton_ph), json={"permissions": ["gerer_produits_controles"]})
    assert client.post("/api/ventes", headers=_entetes(jeton_ass),
                       json={"lignes": [ligne]}).status_code == 201
    # mais l'assistant ne gère ni les accès ni le catalogue
    assert client.get("/api/auth/comptes", headers=_entetes(jeton_ass)).status_code == 403
    assert client.post("/api/medicaments", headers=_entetes(jeton_ass), json={
        "code": "X", "nom": "X", "prix_achat_min": 0, "prix_vente_min": 0}).status_code == 403


# --- Traçabilité : filtres du journal (2026-11-05) ------------------------------

def test_journal_filtre_par_auteur_et_action(client):
    """Retrouver facilement qui a fait quoi : filtres auteur et action."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    identifiant = _ajouter_med(client, jeton_ph)
    client.post("/api/ventes", headers=_entetes(jeton_ven),
                json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]})
    # filtre par auteur : seules les actions du vendeur
    r = client.get("/api/journal", params={"auteur": "ven"}, headers=_entetes(jeton_ph))
    assert r.status_code == 200
    assert all(e["auteur"] == "ven" for e in r.json())
    assert any(e["action"] == "vente" for e in r.json())
    # filtre par action : seules les ventes
    r = client.get("/api/journal", params={"action": "vente"}, headers=_entetes(jeton_ph))
    assert all(e["action"] == "vente" for e in r.json())
    # filtre combiné
    r = client.get("/api/journal", params={"auteur": "ven", "action": "vente"},
                   headers=_entetes(jeton_ph))
    assert len(r.json()) == 1
    assert r.json()[0]["auteur"] == "ven"


# --- TVA par produit + recherche DCI (2026-11-05) --------------------------------

def test_tva_par_produit(client):
    """Seul un taux saisi explicitement est taxé ; le défaut est exonéré (-1) et
    0 est refusé (chantier G, issue #17)."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant_defaut = _ajouter_med(client, jeton, code="CIP-DEFAUT")
    identifiant_exo = _ajouter_med(client, jeton, code="CIP-EXO", tva_taux=-1)
    identifiant_5 = _ajouter_med(client, jeton, code="CIP-5", tva_taux=5)
    identifiant_18 = _ajouter_med(client, jeton, code="CIP-18", tva_taux=18)
    # défaut (sans taux saisi) = exonéré : pas de TVA
    vente = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant_defaut, "quantite": 1}]}).json()
    assert vente["tva_min"] == 0
    assert vente["ht_min"] == 300
    # -1 explicite = exonéré : pas de TVA non plus
    vente = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant_exo, "quantite": 1}]}).json()
    assert vente["tva_min"] == 0
    assert vente["ht_min"] == 300
    # taux explicite 18 % : 300 TTC → TVA 46
    vente = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant_18, "quantite": 1}]}).json()
    assert vente["tva_min"] == 300 - round(300 / 1.18)
    # taux spécifique 5 %
    vente = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant_5, "quantite": 1}]}).json()
    assert vente["tva_min"] == 300 - round(300 / 1.05)
    # 0 n'a plus aucun sens : refusé avec un message clair.
    r = client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": "CIP-ZERO", "nom": "Taux zéro", "prix_achat_min": 150,
        "prix_vente_min": 300, "stock": 5, "seuil_alerte": 5, "tva_taux": 0})
    assert r.status_code == 400
    assert "taux de TVA" in r.json()["detail"]


def test_vente_sans_prix_refusee_api(client):
    """Une vente dont le prix de vente est 0 est refusée par l'API avec un
    message français clair (chantier G, issue #17)."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    identifiant = _ajouter_med(client, jeton, code="CIP-SANSPRIX",
                               prix_achat_min=0, prix_vente_min=0)
    r = client.post("/api/ventes", headers=_entetes(jeton), json={
        "lignes": [{"medicament_id": identifiant, "quantite": 1}]})
    assert r.status_code == 400
    assert "pas de prix de vente" in r.json()["detail"]


def test_recherche_par_dci(client):
    """La recherche trouve aussi par substance active (DCI)."""
    _creer("ph")
    jeton = _jeton(client, "ph")
    _ajouter_med(client, jeton, code="CIP-AMOX", nom="CLAMOXYL 500 mg", dci="AMOXICILLINE")
    r = client.get("/api/medicaments", params={"recherche": "amoxi"}, headers=_entetes(jeton))
    assert len(r.json()) == 1
    assert r.json()[0]["code"] == "CIP-AMOX"


# --- Permissions par opération (2026-11-04) ------------------------------------

def test_permissions_par_operation(client):
    """Chaque opération sensible est une permission cochable, indépendante des menus."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    identifiant = _ajouter_med(client, jeton_ph)
    # sans permission : l'entrée en stock est refusée
    assert client.post(f"/api/medicaments/{identifiant}/reapprovisionner",
                       headers=_entetes(jeton_ven), json={"quantite": 5}).status_code == 403
    # l'admin accorde UNIQUEMENT « entree_stock »
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    vendeur_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "ven")
    r = client.post(f"/api/auth/comptes/{vendeur_id}/permissions",
                    headers=_entetes(jeton_ph), json={"permissions": ["entree_stock"]})
    assert r.status_code == 200
    assert r.json()["permissions"] == ["entree_stock"]
    # l'entrée passe…
    assert client.post(f"/api/medicaments/{identifiant}/reapprovisionner",
                       headers=_entetes(jeton_ven), json={
                           "quantite": 5, "numero_lot": "LOT-E",
                           "date_peremption": "2028-01-01",
                       }).status_code == 200
    # …mais pas la modification ni la suppression (opérations distinctes)
    assert client.put(f"/api/medicaments/{identifiant}", headers=_entetes(jeton_ven),
                      json={"stock": 99}).status_code == 403
    assert client.delete(f"/api/medicaments/{identifiant}",
                         headers=_entetes(jeton_ven)).status_code == 403


def test_permissions_inconnues_et_reservees(client):
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    # un vendeur ne gère pas les accès
    assert client.post("/api/auth/comptes/1/permissions", headers=_entetes(jeton_ven),
                       json={"permissions": []}).status_code == 403
    # permission inconnue refusée
    assert client.post("/api/auth/comptes/1/permissions", headers=_entetes(jeton_ph),
                       json={"permissions": ["exploser"]}).status_code == 400


def test_lecture_gatee_par_module(client):
    """Les lectures (historique, journal…) suivent le module accordé."""
    _creer("ph")
    _creer("ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    identifiant = _ajouter_med(client, jeton_ph)
    client.post("/api/ventes", headers=_entetes(jeton_ven),
                json={"lignes": [{"medicament_id": identifiant, "quantite": 1}]})
    # préréglage vendeur : pas le module « ventes » → historique refusé
    assert client.get("/api/ventes", headers=_entetes(jeton_ven)).status_code == 403
    # l'admin accorde le module « ventes » (lecture)
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    vendeur_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "ven")
    client.post(f"/api/auth/comptes/{vendeur_id}/modules",
                headers=_entetes(jeton_ph), json={"modules": ["stock", "caisse", "ventes"]})
    assert client.get("/api/ventes", headers=_entetes(jeton_ven)).status_code == 200
    # mais l'annulation reste refusée (permission « annuler_vente » manquante)
    vente = client.get("/api/ventes", headers=_entetes(jeton_ph)).json()[0]
    assert client.post(f"/api/ventes/{vente['id']}/annuler",
                       headers=_entetes(jeton_ven)).status_code == 403
