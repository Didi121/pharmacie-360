"""Tests des analyses et exports des ventes (ANA-xx) — voir plan-tests.md.

Chaque test travaille sur la base temporaire de conftest.py, jamais sur les
données réelles. Les dates des ventes sont positionnées à la main (UPDATE)
pour tester les filtres de période sans dépendre de l'horloge.
"""
import pytest
from fastapi.testclient import TestClient

from serveur.core import analyses, base_donnees, config, securite, stock, ventes
from serveur.core.base_donnees import transaction
from serveur.main import app


def _poser_date_vente(conn, vente_id: int, jour: str) -> None:
    """Force la date d'une vente (format AAAA-MM-JJ HH:MM:SS) pour les tests de période."""
    conn.execute("UPDATE ventes SET cree_le = ? WHERE id = ?", (f"{jour} 10:00:00", vente_id))
    conn.commit()


# --- Masquage des coûts (permission « voir_prix_achat », issue #15) ---------

def test_masquer_couts_recursif():
    """Sans la permission, les coûts disparaissent de toute la structure."""
    donnees = {
        "prix_achat_min": 150,
        "marge_jour_min": 300,
        "valeur_stock_achat_min": 7500,
        "totaux": {"total_min": 600, "marge_min": 300},
        "lignes": [{"nom": "Paracétamol", "prix_achat_min": 150, "prix_unitaire_min": 300}],
        "nb_ventes": 3,
    }
    assert analyses.masquer_couts(donnees) == {
        "totaux": {"total_min": 600},
        "lignes": [{"nom": "Paracétamol", "prix_unitaire_min": 300}],
        "nb_ventes": 3,
    }


def test_masquer_couts_conserve_avec_la_permission():
    """Avec « voir_prix_achat », la réponse repart inchangée."""
    donnees = {
        "prix_achat_min": 150,
        "totaux": {"total_min": 600, "marge_min": 300},
        "lignes": [{"prix_achat_min": 150, "prix_unitaire_min": 300}],
    }
    assert analyses.masquer_couts(donnees, permissions=["voir_prix_achat"]) == donnees
    # Les valeurs simples traversent sans être modifiées.
    assert analyses.masquer_couts(42) == 42
    assert analyses.masquer_couts("texte") == "texte"


# --- Ventes : totaux et filtres --------------------------------------------

def test_analyser_ventes_totaux(conn, pharmacien, vendeur, paracetamol):
    v1 = ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien)
    v2 = ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 3}], vendeur)
    analyse = analyses.analyser_ventes(conn)
    assert analyse["totaux"]["nb_ventes"] == 2
    assert analyse["totaux"]["total_min"] == 5 * 300
    assert analyse["totaux"]["marge_min"] == 5 * 150   # 300 - 150 de marge unitaire
    assert analyse["totaux"]["quantites"] == 5
    assert {v["id"] for v in analyse["ventes"]} == {v1["id"], v2["id"]}


def test_analyser_ventes_filtre_periode(conn, pharmacien, paracetamol):
    v1 = ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    v2 = ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    _poser_date_vente(conn, v1["id"], "2026-11-01")
    _poser_date_vente(conn, v2["id"], "2026-11-10")
    # Borne de début incluse, borne de fin incluse.
    analyse = analyses.analyser_ventes(conn, debut="2026-11-01", fin="2026-11-02")
    assert [v["id"] for v in analyse["ventes"]] == [v1["id"]]
    assert analyse["totaux"]["nb_ventes"] == 1
    # Seule la fin.
    assert [v["id"] for v in analyses.analyser_ventes(conn, fin="2026-11-01")["ventes"]] == [v1["id"]]
    # Seul le début.
    assert [v["id"] for v in analyses.analyser_ventes(conn, debut="2026-11-10")["ventes"]] == [v2["id"]]


def test_filtre_periode_suit_le_jour_de_porto_novo(conn, pharmacien, paracetamol):
    """Une vente de 23 h 30 UTC est déjà le lendemain à Porto-Novo (UTC+1).

    Le rapport de caisse le compte sur le jour local. L'analyse doit faire
    pareil : filtre de période ET regroupement « par jour ». Avant le
    correctif, date(cree_le) sans décalage la laissait sur la veille UTC.
    """
    vente = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien
    )
    conn.execute(
        "UPDATE ventes SET cree_le = ? WHERE id = ?",
        ("2026-01-01 23:30:00", vente["id"]),
    )
    conn.commit()
    veille = analyses.analyser_ventes(conn, debut="2026-01-01", fin="2026-01-01")
    assert veille["ventes"] == []
    assert veille["totaux"]["nb_ventes"] == 0
    jour = analyses.analyser_ventes(conn, debut="2026-01-02", fin="2026-01-02")
    assert [ligne["id"] for ligne in jour["ventes"]] == [vente["id"]]
    assert jour["totaux"]["nb_ventes"] == 1
    assert jour["par_jour"] == [
        {"jour": "2026-01-02", "nombre": 1, "total_min": 300, "marge_min": 150}
    ]
    # Le filtre produit ajoute un paramètre SQL avant ceux de la période :
    # l'ordre doit rester le bon (sinon la date serait lue comme un identifiant).
    avec_produit = analyses.analyser_ventes(
        conn, debut="2026-01-02", fin="2026-01-02", produit_id=paracetamol
    )
    assert avec_produit["totaux"]["nb_ventes"] == 1
    assert avec_produit["par_jour"][0]["jour"] == "2026-01-02"
    # L'export CSV utilise les mêmes bornes : la veille n'a que l'en-tête.
    csv_veille = analyses.exporter_ventes_csv(conn, debut="2026-01-01", fin="2026-01-01")
    assert len(csv_veille.strip().splitlines()) == 1
    csv_jour = analyses.exporter_ventes_csv(conn, debut="2026-01-02", fin="2026-01-02")
    assert "2026-01-01 23:30:00" in csv_jour


def test_analyser_ventes_filtre_produit(conn, pharmacien, paracetamol):
    sirop = stock.ajouter_medicament(
        conn, code="S1", nom="Sirop toux", prix_achat_min=100, prix_vente_min=1000, stock=20,
        utilisateur_id=pharmacien,
    )
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    v2 = ventes.enregistrer_vente(conn, [{"medicament_id": sirop, "quantite": 2}], pharmacien)
    analyse = analyses.analyser_ventes(conn, produit_id=sirop)
    assert [v["id"] for v in analyse["ventes"]] == [v2["id"]]
    assert analyse["totaux"]["total_min"] == 2000
    assert analyse["par_produit"][0]["nom"] == "Sirop toux"
    assert analyse["par_produit"][0]["quantite"] == 2


def test_analyser_ventes_filtre_produit_panier_mixte(conn, pharmacien, paracetamol):
    # Une vente mélange deux produits : filtrée sur un seul, les sommes ne
    # doivent porter que sur les LIGNES de ce produit (revue : le filtre
    # produit ne compte plus le ticket entier).
    sirop = stock.ajouter_medicament(
        conn, code="S1", nom="Sirop toux", prix_achat_min=400, prix_vente_min=1000, stock=20,
        utilisateur_id=pharmacien,
    )
    vente = ventes.enregistrer_vente(
        conn,
        [{"medicament_id": paracetamol, "quantite": 2},   # 2 × 300, marge 2 × 150
         {"medicament_id": sirop, "quantite": 1}],        # 1 × 1000, marge 1 × 600
        pharmacien,
    )
    analyse = analyses.analyser_ventes(conn, produit_id=sirop)
    # La vente complète est listée…
    assert [v["id"] for v in analyse["ventes"]] == [vente["id"]]
    # … mais les totaux ne comptent que les lignes du sirop.
    assert analyse["totaux"]["nb_ventes"] == 1
    assert analyse["totaux"]["total_min"] == 1000
    assert analyse["totaux"]["marge_min"] == 600
    assert analyse["totaux"]["quantites"] == 1
    assert analyse["par_produit"] == [
        {"medicament_id": sirop, "code": "S1", "nom": "Sirop toux",
         "quantite": 1, "total_min": 1000, "marge_min": 600}
    ]
    # Les regroupements par paiement et par opérateur suivent la même règle.
    assert analyse["par_mode_paiement"] == [
        {"mode_paiement": "especes", "nombre": 1, "total_min": 1000}
    ]
    assert analyse["par_operateur"][0]["total_min"] == 1000
    # Sans filtre produit, les totaux couvrent bien tout le ticket (contrôle).
    complet = analyses.analyser_ventes(conn)
    assert complet["totaux"]["total_min"] == 1600
    assert complet["totaux"]["quantites"] == 3


def test_analyser_ventes_filtre_client(conn, pharmacien, paracetamol):
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    v2 = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien, client_nom="Mme Koné",
    )
    client_id = conn.execute("SELECT id FROM clients WHERE nom = 'Mme Koné'").fetchone()["id"]
    analyse = analyses.analyser_ventes(conn, client_id=client_id)
    assert [v["id"] for v in analyse["ventes"]] == [v2["id"]]
    assert analyse["totaux"]["nb_ventes"] == 1


def test_analyser_ventes_filtre_mode_paiement(conn, pharmacien, paracetamol):
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    v2 = ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien, mode_paiement="carte",
    )
    analyse = analyses.analyser_ventes(conn, mode_paiement="carte")
    assert [v["id"] for v in analyse["ventes"]] == [v2["id"]]
    assert analyse["par_mode_paiement"] == [{"mode_paiement": "carte", "nombre": 1, "total_min": 300}]


def test_analyser_ventes_filtre_operateur(conn, pharmacien, vendeur, paracetamol):
    v1 = ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], vendeur)
    analyse = analyses.analyser_ventes(conn, utilisateur_id=pharmacien)
    assert [v["id"] for v in analyse["ventes"]] == [v1["id"]]
    assert analyse["par_operateur"] == [
        {"utilisateur_id": pharmacien, "operateur": "dr.test", "nombre": 1, "total_min": 300}
    ]


def test_analyser_ventes_annulees_hors_des_totaux(conn, pharmacien, paracetamol):
    v1 = ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien)
    v2 = ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    ventes.annuler_vente(conn, v2["id"], utilisateur_id=pharmacien)
    analyse = analyses.analyser_ventes(conn)
    # Les deux ventes restent listées (l'annulée est marquée)…
    assert {v["id"] for v in analyse["ventes"]} == {v1["id"], v2["id"]}
    statuts = {v["id"]: v["statut"] for v in analyse["ventes"]}
    assert statuts[v2["id"]] == "annulee"
    # … mais les totaux ne comptent que la vente validée.
    assert analyse["totaux"]["nb_ventes"] == 1
    assert analyse["totaux"]["total_min"] == 600
    assert analyse["totaux"]["quantites"] == 2


def test_analyser_ventes_regroupements(conn, pharmacien, vendeur, paracetamol):
    sirop = stock.ajouter_medicament(
        conn, code="S1", nom="Sirop toux", prix_achat_min=400, prix_vente_min=1000, stock=20,
        utilisateur_id=pharmacien,
    )
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien)
    ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 1}, {"medicament_id": sirop, "quantite": 1}],
        vendeur, mode_paiement="carte",
    )
    analyse = analyses.analyser_ventes(conn)
    assert analyse["par_mode_paiement"] == [
        {"mode_paiement": "carte", "nombre": 1, "total_min": 1300},
        {"mode_paiement": "especes", "nombre": 1, "total_min": 600},
    ]
    par_produit = {p["nom"]: p for p in analyse["par_produit"]}
    assert par_produit["Paracétamol"]["quantite"] == 3
    assert par_produit["Paracétamol"]["total_min"] == 900
    assert par_produit["Paracétamol"]["marge_min"] == 450
    assert par_produit["Sirop toux"]["quantite"] == 1
    assert par_produit["Sirop toux"]["marge_min"] == 600
    par_operateur = {o["operateur"]: o for o in analyse["par_operateur"]}
    assert par_operateur["vendeur.test"]["nombre"] == 1
    assert par_operateur["vendeur.test"]["total_min"] == 1300
    assert par_operateur["dr.test"]["total_min"] == 600
    assert len(analyse["par_jour"]) == 1


def test_analyser_ventes_filtres_invalides(conn, pharmacien):
    with pytest.raises(analyses.ErreurAnalyse, match="AAAA-MM-JJ"):
        analyses.analyser_ventes(conn, debut="01/11/2026")
    with pytest.raises(analyses.ErreurAnalyse, match="postérieure"):
        analyses.analyser_ventes(conn, debut="2026-11-10", fin="2026-11-01")
    with pytest.raises(analyses.ErreurAnalyse, match="Mode de paiement inconnu"):
        analyses.analyser_ventes(conn, mode_paiement="cheque")
    with pytest.raises(analyses.ErreurAnalyse, match="identifiant valide"):
        analyses.analyser_ventes(conn, produit_id=True)


# --- Ventes : export CSV ----------------------------------------------------

def test_exporter_ventes_csv(conn, pharmacien, paracetamol):
    ventes.enregistrer_vente(
        conn,
        [{"medicament_id": paracetamol, "quantite": 2}],
        pharmacien,
        client_nom="Mme Koné",
        client_telephone="0700000000",
        mode_paiement="momo",
        reference_paiement="REF-123",
    )
    texte = analyses.exporter_ventes_csv(conn)
    lignes = texte.strip().split("\r\n")
    assert lignes[0] == (
        "id;date;facture_numero;vendeur;client_nom;client_telephone;produits;"
        "nb_articles;total_min;marge_min;mode_paiement;reference_paiement;statut"
    )
    assert len(lignes) == 2                       # en-tête + une vente
    champs = lignes[1].split(";")
    assert champs[0] == "1"
    assert champs[3] == "dr.test"
    assert champs[4] == "Mme Koné"
    assert champs[5] == "0700000000"
    assert champs[6] == "Paracétamol × 2"
    assert champs[8] == "600"                     # total en entiers (unités mineures)
    assert champs[9] == "300"                     # marge
    assert champs[10] == "momo"
    assert champs[11] == "REF-123"
    assert champs[12] == "validee"


def test_exporter_ventes_csv_masque_la_marge_sans_permission(conn, pharmacien, paracetamol):
    """Sans « voir_prix_achat », la colonne marge de l'export est vide."""
    ventes.enregistrer_vente(
        conn, [{"medicament_id": paracetamol, "quantite": 2}], pharmacien,
    )
    texte = analyses.exporter_ventes_csv(conn, voir_prix_achat=False)
    champs = texte.strip().split("\r\n")[1].split(";")
    assert champs[8] == "600"                      # le total reste présent
    assert champs[9] == ""                         # la marge est masquée
    # Par défaut (comportement historique), la marge est présente.
    champs = analyses.exporter_ventes_csv(conn).strip().split("\r\n")[1].split(";")
    assert champs[9] == "300"


def test_exporter_ventes_csv_respecte_les_filtres(conn, pharmacien, vendeur, paracetamol):
    v1 = ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], pharmacien)
    ventes.enregistrer_vente(conn, [{"medicament_id": paracetamol, "quantite": 1}], vendeur)
    _poser_date_vente(conn, v1["id"], "2026-10-01")
    texte = analyses.exporter_ventes_csv(conn, utilisateur_id=vendeur, debut="2026-11-01")
    lignes = [l for l in texte.strip().split("\r\n") if l]
    assert len(lignes) == 2                       # en-tête + la vente du vendeur
    assert "vendeur.test" in lignes[1]
    assert "dr.test" not in lignes[1]


def test_exporter_ventes_csv_protege_les_formules(conn, pharmacien):
    # Revue : un nom commençant par =, +, - ou @ deviendrait une formule de
    # tableur à l'ouverture du CSV. Ces cellules doivent être neutralisées.
    produit = stock.ajouter_medicament(
        conn, code="=DANGER", nom="=SOMME(A1:A9)", prix_achat_min=100,
        prix_vente_min=200, stock=10, utilisateur_id=pharmacien,
    )
    ventes.enregistrer_vente(
        conn, [{"medicament_id": produit, "quantite": 1}], pharmacien,
        client_nom="+Client", client_telephone="@0600000000",
        reference_paiement="-ref",
    )
    texte = analyses.exporter_ventes_csv(conn)
    lignes = [l for l in texte.strip().split("\r\n") if l]
    champs = lignes[1].split(";")
    # Les cellules de texte dangereuses commencent par une apostrophe.
    assert champs[4] == "'+Client"
    assert champs[5] == "'@0600000000"
    assert champs[6] == "'=SOMME(A1:A9) × 1"
    assert champs[11] == "'-ref"
    # Un texte ordinaire n'est pas modifié.
    ventes.enregistrer_vente(
        conn, [{"medicament_id": produit, "quantite": 1}], pharmacien, client_nom="Mme Koné",
    )
    texte2 = analyses.exporter_ventes_csv(conn)
    lignes2 = [l for l in texte2.strip().split("\r\n") if l]
    assert lignes2[1].split(";")[4] == "Mme Koné"


def test_exporter_ventes_csv_refuse_au_dela_de_la_limite(conn, pharmacien):
    # Revue : pas de coupure silencieuse. Au-delà de la limite, l'export refuse
    # avec un message qui demande d'affiner les filtres.
    with transaction(conn):
        conn.executemany(
            "INSERT INTO ventes (utilisateur_id, total_min) VALUES (?, ?)",
            [(pharmacien, 100)] * (analyses.LIMITE_EXPORT_VENTES + 1),
        )
    with pytest.raises(analyses.ErreurAnalyse, match="Export refusé"):
        analyses.exporter_ventes_csv(conn)
    # Sous la limite, l'export passe.
    conn.execute("DELETE FROM ventes")
    conn.commit()
    texte = analyses.exporter_ventes_csv(conn)
    assert len([l for l in texte.strip().split("\r\n") if l]) == 1  # en-tête seul


# --- API : analyse des ventes et export -------------------------------------

@pytest.fixture
def client(tmp_path, monkeypatch):
    """Un client de test branché sur une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_analyses.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def jeton(client) -> str:
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, "dr.ana", "motdepasse123", "pharmacien")
    finally:
        conn.close()
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "dr.ana", "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200
    return reponse.json()["jeton"]


def test_api_analyses_ventes(client, jeton):
    entetes = {"Authorization": f"Bearer {jeton}"}
    produit = client.post("/api/medicaments", headers=entetes, json={
        "code": "CIP-ANA", "nom": "Paracétamol", "prix_achat_min": 150,
        "prix_vente_min": 300, "stock": 50, "seuil_alerte": 5,
    })
    assert produit.status_code == 201
    vente = client.post("/api/ventes", headers=entetes, json={
        "lignes": [{"medicament_id": produit.json()["id"], "quantite": 2}],
        "mode_paiement": "especes",
    })
    assert vente.status_code == 201
    reponse = client.get("/api/analyses/ventes", headers=entetes)
    assert reponse.status_code == 200
    corps = reponse.json()
    assert corps["totaux"]["total_min"] == 600
    assert len(corps["ventes"]) == 1
    # Filtre appliqué par l'API (produit inconnu → aucune vente).
    vide = client.get("/api/analyses/ventes?produit_id=9999", headers=entetes)
    assert vide.status_code == 200
    assert vide.json()["totaux"]["nb_ventes"] == 0
    # Filtre invalide refusé avec le message en français.
    invalide = client.get("/api/analyses/ventes?debut=01/11/2026", headers=entetes)
    assert invalide.status_code == 400
    assert "AAAA-MM-JJ" in invalide.json()["detail"]


def test_api_export_ventes_enrichi(client, jeton):
    entetes = {"Authorization": f"Bearer {jeton}"}
    produit = client.post("/api/medicaments", headers=entetes, json={
        "code": "CIP-ANA2", "nom": "Sirop", "prix_achat_min": 100,
        "prix_vente_min": 500, "stock": 50, "seuil_alerte": 5,
    }).json()["id"]
    client.post("/api/ventes", headers=entetes, json={
        "lignes": [{"medicament_id": produit, "quantite": 1}],
        "client_nom": "Mme Koné", "mode_paiement": "carte",
    })
    reponse = client.get("/api/export/ventes", headers=entetes)
    assert reponse.status_code == 200
    assert "text/csv" in reponse.headers["content-type"]
    assert reponse.headers["content-disposition"].startswith('attachment; filename="ventes.csv"')
    texte = reponse.text
    assert "client_telephone" in texte
    assert "Sirop × 1" in texte
    assert "Mme Koné" in texte
    # Les filtres s'appliquent aussi à l'export.
    filtre = client.get("/api/export/ventes?mode_paiement=momo", headers=entetes)
    assert filtre.status_code == 200
    assert len([l for l in filtre.text.strip().split("\r\n") if l]) == 1  # en-tête seul


def test_api_export_ventes_refuse_trop_de_ventes(client, jeton):
    # La route refuse un export trop volumineux (400) au lieu de couper en silence.
    entetes = {"Authorization": f"Bearer {jeton}"}
    conn = base_donnees.connexion()
    try:
        with transaction(conn):
            conn.executemany(
                "INSERT INTO ventes (utilisateur_id, total_min) VALUES (?, ?)",
                [(1, 100)] * (analyses.LIMITE_EXPORT_VENTES + 1),
            )
    finally:
        conn.close()
    reponse = client.get("/api/export/ventes", headers=entetes)
    assert reponse.status_code == 400
    assert "Export refusé" in reponse.json()["detail"]
    assert "Affinez" in reponse.json()["detail"]


def test_api_analyses_reservees_au_module(client, jeton):
    # Un vendeur n'a pas le module « ventes » : 403 sur l'analyse comme sur l'export.
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, "vendeur.ana", "motdepasse123", "vendeur")
    finally:
        conn.close()
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": "vendeur.ana", "mot_de_passe": "motdepasse123"},
    )
    jeton_vendeur = reponse.json()["jeton"]
    refus = client.get("/api/analyses/ventes", headers={"Authorization": f"Bearer {jeton_vendeur}"})
    assert refus.status_code == 403
    refus_csv = client.get("/api/export/ventes", headers={"Authorization": f"Bearer {jeton_vendeur}"})
    assert refus_csv.status_code == 403
    # Le pharmacien (module implicite) passe.
    ok = client.get("/api/analyses/ventes", headers={"Authorization": f"Bearer {jeton}"})
    assert ok.status_code == 200
