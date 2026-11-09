"""Chantier K — réception et entrée : prix d'achat, prix public, AIB (issue #33).

Décisions figées ici :
- une SEULE validation : un seul POST applique stock + prix + journal + facture
  fournisseur (HT, TVA, AIB, TTC) dans la même transaction ;
- prix d'achat saisi → met à jour le produit ET le prix_achat_min du lot reçu ;
  prix public (PP) saisi → valeur exacte conservée ; PP vide + achat saisi →
  achat × 1,31 (arrondi au franc) ; rien de saisi → rien ne change ;
- PP toujours saisissable pour qui a « entree_stock » / « recevoir_commande » ;
  sans « voir_prix_achat », l'achat et le HT envoyés sont IGNORÉS (l'entrée
  réussit, les prix d'achat ne bougent pas) ;
- AIB paramétrable : 1 % HT marchandises avec IFU actif, 5 % sans IFU ;
  AIB = arrondi au franc de HT × taux (entiers FCFA, jamais de flottant) ;
- le fournisseur porte un indicateur « IFU actif » (défaut actif → 1 %) ;
- le journal note l'ancien et le nouveau prix quand ils changent.
"""
import pytest
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, securite
from serveur.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_reception_prix_aib.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


def _creer(client, nom: str, role: str = "pharmacien") -> None:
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


def _fournisseur(client, jeton: str, nom: str = "Labo", ifu_actif: bool = True) -> dict:
    reponse = client.post(
        "/api/fournisseurs", headers=_entetes(jeton),
        json={"nom": nom, "ifu_actif": ifu_actif},
    )
    assert reponse.status_code == 201, reponse.text
    fournisseurs = client.get("/api/fournisseurs", headers=_entetes(jeton)).json()
    return next(f for f in fournisseurs if f["nom"] == nom)


def _medicament(client, jeton: str, *, achat: int = 150, vente: int = 300,
                stock: int = 0, code: str = "CIP-K", fournisseur_id: int | None = None,
                tva_taux: int = 18) -> dict:
    reponse = client.post("/api/medicaments", headers=_entetes(jeton), json={
        "code": code, "nom": "Paracétamol", "prix_achat_min": achat,
        "prix_vente_min": vente, "stock": stock, "seuil_alerte": 5,
        "fournisseur_id": fournisseur_id, "tva_taux": tva_taux,
    })
    assert reponse.status_code == 201, reponse.text
    return reponse.json()


def _medicament_par_code(client, jeton: str, code: str) -> dict:
    liste = client.get("/api/medicaments", headers=_entetes(jeton)).json()
    return next(m for m in liste if m["code"] == code)


def _lots(medicament_id: int) -> dict:
    """Les lots de l'article (numéro → (quantité, prix_achat_min))."""
    conn = base_donnees.connexion()
    try:
        lignes = conn.execute(
            "SELECT numero_lot, quantite, prix_achat_min FROM lots WHERE medicament_id = ?",
            (medicament_id,),
        ).fetchall()
        return {l["numero_lot"]: (l["quantite"], l["prix_achat_min"]) for l in lignes}
    finally:
        conn.close()


def _factures_fournisseurs() -> list[dict]:
    conn = base_donnees.connexion()
    try:
        return [
            dict(ligne)
            for ligne in conn.execute(
                "SELECT id, commande_id, fournisseur_id, montant_ht_min, tva_min,"
                " aib_min, ttc_min FROM factures_fournisseurs ORDER BY id"
            )
        ]
    finally:
        conn.close()


# --- Entrée en stock : prix d'achat et prix public ----------------------------

def test_entree_achat_1000_vente_vide_calcule_le_public(client):
    """Entrée avec achat 1000 et PP vide → produit et lot à achat 1000, vente
    1310 (× 1,31), stock augmenté — en une seule requête."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    medicament = _medicament(client, jeton)
    reponse = client.post(
        f"/api/medicaments/{medicament['id']}/reapprovisionner",
        headers=_entetes(jeton),
        json={"quantite": 10, "numero_lot": "LOT-K1", "date_peremption": "2028-06-01",
              "prix_achat_min": 1000},
    )
    assert reponse.status_code == 200, reponse.text
    # Une seule validation : tout est déjà en place, sans second appel.
    maj = _medicament_par_code(client, jeton, "CIP-K")
    assert maj["stock"] == 10
    assert maj["prix_achat_min"] == 1000
    assert maj["prix_vente_min"] == 1310
    assert _lots(medicament["id"]) == {"LOT-K1": (10, 1000)}
    # Le journal note l'ancien et le nouveau prix, en plus de l'entrée de stock.
    journal = client.get("/api/journal", headers=_entetes(jeton)).json()
    entree = next(e for e in journal if e["action"] == "reapprovisionnement")
    assert "prix d'achat : 150 → 1000" in entree["details"]
    assert "prix de vente : 300 → 1310" in entree["details"]
    assert entree["avant"] == 0 and entree["apres"] == 10


def test_entree_achat_1000_vente_1500_conserve_le_public_saisi(client):
    """PP saisi = valeur exacte conservée (1500), l'achat est appliqué aussi."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    medicament = _medicament(client, jeton)
    reponse = client.post(
        f"/api/medicaments/{medicament['id']}/reapprovisionner",
        headers=_entetes(jeton),
        json={"quantite": 5, "numero_lot": "LOT-K2", "date_peremption": "2028-06-01",
              "prix_achat_min": 1000, "prix_vente_min": 1500},
    )
    assert reponse.status_code == 200, reponse.text
    maj = _medicament_par_code(client, jeton, "CIP-K")
    assert maj["prix_achat_min"] == 1000
    assert maj["prix_vente_min"] == 1500
    assert _lots(medicament["id"]) == {"LOT-K2": (5, 1000)}


def test_entree_prix_public_seul_est_conserve_sans_toucher_l_achat(client):
    """PP saisi sans achat : la vente change, l'achat du produit reste tel quel."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    medicament = _medicament(client, jeton)
    reponse = client.post(
        f"/api/medicaments/{medicament['id']}/reapprovisionner",
        headers=_entetes(jeton),
        json={"quantite": 2, "numero_lot": "LOT-K3", "date_peremption": "2028-06-01",
              "prix_vente_min": 400},
    )
    assert reponse.status_code == 200, reponse.text
    maj = _medicament_par_code(client, jeton, "CIP-K")
    assert maj["prix_achat_min"] == 150
    assert maj["prix_vente_min"] == 400
    assert _lots(medicament["id"]) == {"LOT-K3": (2, 150)}


def test_entree_sans_prix_ne_touche_ni_aux_prix_ni_au_lot_existant(client):
    """Sans prix envoyés : stock +, prix inchangés, le prix du lot existant
    n'est pas écrasé."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    medicament = _medicament(client, jeton)
    for _ in range(2):
        client.post(
            f"/api/medicaments/{medicament['id']}/reapprovisionner",
            headers=_entetes(jeton),
            json={"quantite": 1, "numero_lot": "LOT-K4", "date_peremption": "2028-06-01"},
        )
    maj = _medicament_par_code(client, jeton, "CIP-K")
    assert maj["prix_achat_min"] == 150
    assert maj["prix_vente_min"] == 300
    assert _lots(medicament["id"]) == {"LOT-K4": (2, 150)}


# --- Réception de commande : mêmes règles sur chaque ligne --------------------

def _commande_envoyee(client, jeton: str, medicament: dict, fournisseur: dict):
    reponse = client.post("/api/commandes", headers=_entetes(jeton), json={
        "fournisseur_id": fournisseur["id"],
        "lignes": [{"medicament_id": medicament["id"], "quantite": 12}],
    })
    assert reponse.status_code == 201, reponse.text
    commande = reponse.json()
    client.post(f"/api/commandes/{commande['id']}/statut", headers=_entetes(jeton),
                json={"statut": "envoyee"})
    return commande


def test_reception_avec_prix_sur_la_ligne(client):
    """Réception avec prix sur la ligne : mêmes effets que l'entrée directe."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    fournisseur = _fournisseur(client, jeton)
    medicament = _medicament(client, jeton, fournisseur_id=fournisseur["id"])
    commande = _commande_envoyee(client, jeton, medicament, fournisseur)
    reponse = client.post(
        f"/api/commandes/{commande['id']}/receptionner",
        headers=_entetes(jeton),
        json={"lignes": [{"medicament_id": medicament["id"], "quantite": 12,
                          "numero_lot": "LOT-KR", "date_peremption": "2028-09-01",
                          "prix_achat_min": 1000, "prix_vente_min": 1500}]},
    )
    assert reponse.status_code == 200, reponse.text
    maj = _medicament_par_code(client, jeton, "CIP-K")
    assert maj["stock"] == 12
    assert maj["prix_achat_min"] == 1000
    assert maj["prix_vente_min"] == 1500
    assert _lots(medicament["id"]) == {"LOT-KR": (12, 1000)}
    journal = client.get("/api/journal", headers=_entetes(jeton)).json()
    entree = next(e for e in journal if e["action"] == "reception_commande")
    assert "prix d'achat : 150 → 1000" in entree["details"]
    assert "prix de vente : 300 → 1500" in entree["details"]


def test_reception_prix_public_seule_par_un_compte_sans_voir_prix_achat(client):
    """Le PP est toujours saisissable : un compte « recevoir_commande » sans
    « voir_prix_achat » applique le PP, pas l'achat envoyé."""
    _creer(client, "ph")
    _creer(client, "rec", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_rec = _jeton(client, "rec")
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    rec_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "rec")
    client.post(
        f"/api/auth/comptes/{rec_id}/permissions",
        headers=_entetes(jeton_ph),
        json={"permissions": ["recevoir_commande", "creer_commande", "envoyer_commande"]},
    )
    fournisseur = _fournisseur(client, jeton_ph)
    medicament = _medicament(client, jeton_ph, fournisseur_id=fournisseur["id"])
    commande = _commande_envoyee(client, jeton_rec, medicament, fournisseur)
    reponse = client.post(
        f"/api/commandes/{commande['id']}/receptionner",
        headers=_entetes(jeton_rec),
        json={"lignes": [{"medicament_id": medicament["id"], "quantite": 12,
                          "numero_lot": "LOT-KR2", "date_peremption": "2028-09-01",
                          "prix_achat_min": 9999, "prix_vente_min": 1400}]},
    )
    assert reponse.status_code == 200, reponse.text
    maj = _medicament_par_code(client, jeton_ph, "CIP-K")
    assert maj["prix_achat_min"] == 150      # l'achat envoyé est ignoré
    assert maj["prix_vente_min"] == 1400     # le PP saisi est appliqué
    # La réponse ne contient pas le bloc fiscal (coût) sans la permission.
    assert "fiscal" not in reponse.json()


def test_entree_sans_voir_prix_achat_ignore_l_achat_et_le_ht(client):
    """Sans « voir_prix_achat » : l'entrée réussit, les prix d'achat ne bougent
    pas (achat et HT envoyés ignorés), le PP s'applique."""
    _creer(client, "ph")
    _creer(client, "ven", "vendeur")
    jeton_ph = _jeton(client, "ph")
    jeton_ven = _jeton(client, "ven")
    comptes = client.get("/api/auth/comptes", headers=_entetes(jeton_ph)).json()
    ven_id = next(c["id"] for c in comptes if c["nom_utilisateur"] == "ven")
    client.post(
        f"/api/auth/comptes/{ven_id}/permissions",
        headers=_entetes(jeton_ph),
        json={"permissions": ["entree_stock"]},
    )
    medicament = _medicament(client, jeton_ph)
    reponse = client.post(
        f"/api/medicaments/{medicament['id']}/reapprovisionner",
        headers=_entetes(jeton_ven),
        json={"quantite": 3, "numero_lot": "LOT-KV", "date_peremption": "2028-06-01",
              "prix_achat_min": 9999, "montant_ht_min": 50000, "prix_vente_min": 350},
    )
    assert reponse.status_code == 200, reponse.text
    maj = _medicament_par_code(client, jeton_ph, "CIP-K")
    assert maj["prix_achat_min"] == 150
    assert maj["prix_vente_min"] == 350
    assert _lots(medicament["id"]) == {"LOT-KV": (3, 150)}
    assert "fiscal" not in reponse.json()


# --- AIB : paramétrable, entier, selon l'IFU du fournisseur --------------------

def test_reception_ht_21902_aib_1_pourcent_avec_ifu(client):
    """Réception HT 21902, fournisseur IFU actif (défaut) → AIB 219 (1 %),
    TVA 3942 (18 %), TTC 25844 — montants entiers, une seule validation."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    fournisseur = _fournisseur(client, jeton)
    assert fournisseur["ifu_actif"] == 1
    medicament = _medicament(client, jeton, fournisseur_id=fournisseur["id"])
    commande = _commande_envoyee(client, jeton, medicament, fournisseur)
    reponse = client.post(
        f"/api/commandes/{commande['id']}/receptionner",
        headers=_entetes(jeton),
        json={"lignes": [{"medicament_id": medicament["id"], "quantite": 10,
                          "numero_lot": "LOT-AIB", "date_peremption": "2028-09-01",
                          "montant_ht_min": 21902}]},
    )
    assert reponse.status_code == 200, reponse.text
    fiscal = reponse.json()["fiscal"]
    assert fiscal["montant_ht_min"] == 21902
    assert fiscal["aib_min"] == 219
    assert fiscal["tva_min"] == 3942
    assert fiscal["ttc_min"] == 25844
    assert fiscal["net_a_payer_min"] == 25844 - 219
    # Enregistré en base : la facture fournisseur porte les mêmes montants.
    factures = _factures_fournisseurs()
    assert len(factures) == 1
    assert factures[0]["commande_id"] == commande["id"]
    assert factures[0]["montant_ht_min"] == 21902
    assert factures[0]["aib_min"] == 219
    # Le journal porte la ligne avec les montants fiscaux.
    journal = client.get("/api/journal", headers=_entetes(jeton)).json()
    entree = next(e for e in journal if e["action"] == "reception_commande")
    assert "AIB 219" in entree["details"]


def test_fournisseur_sans_ifu_aib_5_pourcent(client):
    """Fournisseur IFU désactivé → AIB 5 % sur le même HT (21902 → 1095)."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    fournisseur = _fournisseur(client, jeton, nom="SansIFU", ifu_actif=False)
    assert fournisseur["ifu_actif"] == 0
    medicament = _medicament(client, jeton, code="CIP-K5",
                             fournisseur_id=fournisseur["id"])
    commande = _commande_envoyee(client, jeton, medicament, fournisseur)
    reponse = client.post(
        f"/api/commandes/{commande['id']}/receptionner",
        headers=_entetes(jeton),
        json={"lignes": [{"medicament_id": medicament["id"], "quantite": 10,
                          "numero_lot": "LOT-AIB5", "date_peremption": "2028-09-01",
                          "montant_ht_min": 21902}]},
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["fiscal"]["aib_min"] == 1095


def test_aib_parametrable_par_configuration(client, monkeypatch):
    """Les taux vivent dans la config : changer le taux IFU change l'AIB,
    sans toucher à la logique."""
    monkeypatch.setattr(config, "AIB_MARCHANDISES_IFU_POURCENT", 2)
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    fournisseur = _fournisseur(client, jeton)
    medicament = _medicament(client, jeton, code="CIP-K2",
                             fournisseur_id=fournisseur["id"])
    commande = _commande_envoyee(client, jeton, medicament, fournisseur)
    reponse = client.post(
        f"/api/commandes/{commande['id']}/receptionner",
        headers=_entetes(jeton),
        json={"lignes": [{"medicament_id": medicament["id"], "quantite": 10,
                          "numero_lot": "LOT-AIB2", "date_peremption": "2028-09-01",
                          "montant_ht_min": 21902}]},
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["fiscal"]["aib_min"] == 438   # 21902 × 2 % arrondi


def test_entree_ht_calcule_si_non_saisi(client):
    """HT vide → quantité × prix d'achat appliqué ; AIB et TVA suivent."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    fournisseur = _fournisseur(client, jeton)
    medicament = _medicament(client, jeton, fournisseur_id=fournisseur["id"])
    reponse = client.post(
        f"/api/medicaments/{medicament['id']}/reapprovisionner",
        headers=_entetes(jeton),
        json={"quantite": 10, "numero_lot": "LOT-KHT", "date_peremption": "2028-06-01",
              "prix_achat_min": 1000},
    )
    assert reponse.status_code == 200, reponse.text
    fiscal = reponse.json()["fiscal"]
    assert fiscal["montant_ht_min"] == 10 * 1000
    assert fiscal["aib_min"] == 100        # 10 000 × 1 %
    assert fiscal["tva_min"] == 1800       # 10 000 × 18 %
    assert fiscal["ttc_min"] == 11800
    factures = _factures_fournisseurs()
    assert len(factures) == 1
    assert factures[0]["fournisseur_id"] == fournisseur["id"]


def test_produit_exonere_tva_zero_aib_toujours_calcule(client):
    """Produit exonéré (tva_taux = -1) : TVA 0, l'AIB reste sur le HT."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    fournisseur = _fournisseur(client, jeton)
    medicament = _medicament(client, jeton, code="CIP-EXO", tva_taux=-1,
                             fournisseur_id=fournisseur["id"])
    reponse = client.post(
        f"/api/medicaments/{medicament['id']}/reapprovisionner",
        headers=_entetes(jeton),
        json={"quantite": 1, "numero_lot": "LOT-EXO", "date_peremption": "2028-06-01",
              "montant_ht_min": 10000},
    )
    assert reponse.status_code == 200, reponse.text
    fiscal = reponse.json()["fiscal"]
    assert fiscal["tva_min"] == 0
    assert fiscal["aib_min"] == 100
    assert fiscal["ttc_min"] == 10000


def test_prix_negatifs_ou_montant_ht_invalide_refuses(client):
    """Des prix négatifs ou un HT non entier sont refusés avant la logique (422)."""
    _creer(client, "ph")
    jeton = _jeton(client, "ph")
    medicament = _medicament(client, jeton)
    for corps in (
        {"quantite": 1, "numero_lot": "L", "date_peremption": "2028-01-01",
         "prix_achat_min": -1},
        {"quantite": 1, "numero_lot": "L", "date_peremption": "2028-01-01",
         "prix_vente_min": -5},
        {"quantite": 1, "numero_lot": "L", "date_peremption": "2028-01-01",
         "montant_ht_min": -3},
    ):
        assert client.post(
            f"/api/medicaments/{medicament['id']}/reapprovisionner",
            headers=_entetes(jeton), json=corps,
        ).status_code == 422


def test_profil_fiscalite_expose_les_taux(client):
    """/api/sante expose les taux fiscaux (affichage côté client)."""
    sante = client.get("/api/sante").json()
    assert sante["fiscalite"]["tva_pourcent"] == 18
    assert sante["fiscalite"]["aib_marchandises_ifu_pourcent"] == 1
    assert sante["fiscalite"]["aib_sans_ifu_pourcent"] == 5


# --- Core : calculs fiscaux entiers -------------------------------------------

def test_montants_ligne_arrondis_au_franc():
    """Les montants fiscaux sont des entiers arrondis au franc (jamais de flottant)."""
    from serveur.core import fiscalite
    montants = fiscalite.montants_ligne(21902, tva_taux_produit=0, ifu_actif=True)
    assert montants == {
        "montant_ht_min": 21902, "tva_min": 3942, "aib_min": 219,
        "ttc_min": 25844, "net_a_payer_min": 25625,
    }
    assert all(isinstance(v, int) for v in montants.values())
    # Arrondi au franc : un demi-franc d'AIB part au franc supérieur.
    assert fiscalite.aib_sur_ht(50, ifu_actif=True) == 1
    assert fiscalite.aib_sur_ht(49, ifu_actif=True) == 0
    # Taux propre du produit et exonération (-1) — le taux global est 18 %.
    assert fiscalite.tva_sur_ht(1000, tva_taux_produit=10) == 100
    assert fiscalite.tva_sur_ht(1000, tva_taux_produit=-1) == 0
    assert fiscalite.tva_sur_ht(1000, tva_taux_produit=0) == 180


# --- Terminal : même comportement que le web ----------------------------------

def test_terminal_envoie_les_prix_saisis():
    """Le terminal envoie achat, PP et HT quand ils sont saisis (un seul appel)."""
    import asyncio

    from textual.widgets import Input

    from client_terminal.ecrans.stock import EcranStock
    from client_terminal.main import PharmacieApp

    class ApiFactice:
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
            ecran.query_one("#quantite", Input).value = "10"
            ecran.query_one("#lot", Input).value = "LOT-P"
            ecran.query_one("#peremption", Input).value = "2028-09-01"
            ecran.query_one("#achat", Input).value = "1000"
            ecran.query_one("#prix-vente", Input).value = "1500"
            ecran.query_one("#montant-ht", Input).value = "10000"
            ecran._entrer_stock()
            await pilot.pause()
            assert app.api.entrees == [(7, 10, "LOT-P", "2028-09-01", 1000, 1500, 10000)]

    asyncio.run(scenario())


def test_terminal_masque_achat_et_ht_sans_voir_prix_achat():
    """Sans « voir_prix_achat », l'écran d'entrée n'a ni champ achat ni champ
    HT ; le prix public reste toujours saisissable."""
    import asyncio

    from textual.css.query import NoMatches
    from textual.widgets import Input

    from client_terminal.ecrans.stock import EcranStock
    from client_terminal.main import PharmacieApp

    class ApiFactice:
        role = "pharmacien"
        modules = ["stock"]
        permissions = ["entree_stock"]

        async def sante(self) -> dict:
            return {}

        async def lister_medicaments(self, recherche: str = "") -> list[dict]:
            return []

        def formater_prix(self, montant: int) -> str:
            return str(montant)

    async def scenario() -> None:
        app = PharmacieApp()
        app.api = ApiFactice()
        async with app.run_test() as pilot:
            ecran = EcranStock()
            await pilot.app.push_screen(ecran)
            await pilot.pause()
            # Le PP existe toujours ; l'achat et le HT n'existent pas.
            ecran.query_one("#prix-vente", Input)
            with pytest.raises(NoMatches):
                ecran.query_one("#achat", Input)
            with pytest.raises(NoMatches):
                ecran.query_one("#montant-ht", Input)

    asyncio.run(scenario())
