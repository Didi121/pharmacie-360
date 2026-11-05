"""Tests du préchargement des grossistes répartiteurs (issue #22).

Au démarrage, les cinq grossistes ABMed sont insérés s'ils manquent ; relancer
l'initialisation ne crée aucun doublon ; une fiche existante (casse ou espaces
différents) n'est ni écrasée ni dupliquée. Toutes ces vérifications utilisent
des bases temporaires, jamais serveur/data/.
"""
from fastapi.testclient import TestClient

from serveur.core import base_donnees, config, grossistes, securite
from serveur.main import app

NOMS_ATTENDUS = ["UBPHAR", "UBIPHARM", "GAPOB", "SOBAPS", "LABOREX"]


def _noms(conn) -> list[str]:
    """Les noms des fournisseurs dans l'ordre d'insertion."""
    lignes = conn.execute("SELECT nom FROM fournisseurs ORDER BY id").fetchall()
    return [ligne["nom"] for ligne in lignes]


def test_base_neuve_contient_exactement_les_cinq_grossistes(tmp_path):
    """Une base neuve reçoit les cinq noms ABMed, sans téléphone ni e-mail."""
    chemin = tmp_path / "neuve.db"
    base_donnees.initialiser_base(chemin)
    assert grossistes.initialiser_grossistes(chemin) == NOMS_ATTENDUS
    conn = base_donnees.connexion(chemin)
    try:
        assert _noms(conn) == NOMS_ATTENDUS
        coordonnees = conn.execute(
            "SELECT telephone, email FROM fournisseurs"
        ).fetchall()
        assert all(
            ligne["telephone"] == "" and ligne["email"] == ""
            for ligne in coordonnees
        )
    finally:
        conn.close()


def test_relancer_l_initialisation_ne_cree_pas_de_doublon(tmp_path):
    """Une seconde initialisation n'insère rien et garde exactement cinq fiches."""
    chemin = tmp_path / "deux-fois.db"
    base_donnees.initialiser_base(chemin)
    grossistes.initialiser_grossistes(chemin)
    assert grossistes.initialiser_grossistes(chemin) == []
    conn = base_donnees.connexion(chemin)
    try:
        assert _noms(conn) == NOMS_ATTENDUS
        total = conn.execute("SELECT COUNT(*) AS n FROM fournisseurs").fetchone()["n"]
        assert total == 5
    finally:
        conn.close()


def test_fiche_existante_conserve_ses_coordonnees(tmp_path):
    """Un « Laborex » déjà présent avec un téléphone n'est ni écrasé ni dupliqué."""
    chemin = tmp_path / "existant.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute(
            "INSERT INTO fournisseurs (nom, telephone, email) VALUES (?, ?, ?)",
            ("Laborex", "01234567", "contact@laborex.bj"),
        )
        conn.execute(
            "INSERT INTO fournisseurs (nom, telephone) VALUES (?, ?)",
            ("Pharma Plus", "01010101"),
        )
        conn.commit()
    finally:
        conn.close()

    inserees = grossistes.initialiser_grossistes(chemin)
    assert "LABOREX" not in inserees
    conn = base_donnees.connexion(chemin)
    try:
        lignes = conn.execute(
            "SELECT nom, telephone, email FROM fournisseurs"
        ).fetchall()
        laborex = [
            ligne for ligne in lignes
            if "".join(ligne["nom"].split()).casefold() == "laborex"
        ]
        assert len(laborex) == 1
        assert laborex[0]["nom"] == "Laborex"                 # tel quel, pas réécrit
        assert laborex[0]["telephone"] == "01234567"          # coordonnées gardées
        assert laborex[0]["email"] == "contact@laborex.bj"
        pharma_plus = [
            ligne for ligne in lignes
            if "".join(ligne["nom"].split()).casefold() == "pharmaplus"
        ]
        assert len(pharma_plus) == 1                          # aucune fiche supprimée
        assert {ligne["nom"] for ligne in lignes} == {
            "Laborex", "Pharma Plus", "UBPHAR", "UBIPHARM", "GAPOB", "SOBAPS",
        }
    finally:
        conn.close()


def test_casse_et_espaces_ignores_pour_la_comparaison(tmp_path):
    """«   ubphar   » bloque UBPHAR, « UB PHARM » bloque UBPHARM : pas de doublon."""
    chemin = tmp_path / "variantes.db"
    base_donnees.initialiser_base(chemin)
    conn = base_donnees.connexion(chemin)
    try:
        conn.execute("INSERT INTO fournisseurs (nom) VALUES (?)", ("  ubphar  ",))
        conn.execute("INSERT INTO fournisseurs (nom) VALUES (?)", ("UB PHARM",))
        conn.commit()
    finally:
        conn.close()

    assert grossistes.initialiser_grossistes(chemin) == [
        "UBIPHARM", "GAPOB", "SOBAPS", "LABOREX",
    ]
    conn = base_donnees.connexion(chemin)
    try:
        # les variantes restent écrites telles quelles, sans fiche en double
        assert set(_noms(conn)) == {
            "  ubphar  ", "UB PHARM", "UBIPHARM", "GAPOB", "SOBAPS", "LABOREX",
        }
    finally:
        conn.close()


def test_demarrage_du_serveur_precharge_les_grossistes(tmp_path, monkeypatch):
    """Le démarrage (lifespan) est le chemin qui remplit la base réelle."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_grossistes.db")
    base_donnees.initialiser_base()
    with TestClient(app):
        pass  # le démarrage insère les grossistes manquants
    conn = base_donnees.connexion()
    try:
        assert _noms(conn) == NOMS_ATTENDUS
    finally:
        conn.close()


def test_les_cinq_noms_apparaissent_dans_la_liste_des_fournisseurs(tmp_path, monkeypatch):
    """L'écran Fournisseurs existant liste les cinq grossistes, sans nouvel écran."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_grossistes_api.db")
    base_donnees.initialiser_base()
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, "dr.grossistes", "motdepasse123", "pharmacien")
    finally:
        conn.close()
    with TestClient(app) as client:
        reponse = client.post(
            "/api/auth/connexion",
            json={"nom_utilisateur": "dr.grossistes", "mot_de_passe": "motdepasse123"},
        )
        assert reponse.status_code == 200, reponse.text
        jeton = reponse.json()["jeton"]
        reponse = client.get(
            "/api/fournisseurs", headers={"Authorization": f"Bearer {jeton}"}
        )
        assert reponse.status_code == 200
        noms = [fournisseur["nom"] for fournisseur in reponse.json()]
        assert all(nom in noms for nom in NOMS_ATTENDUS)
