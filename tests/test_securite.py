"""Tests de la sécurité (SEC-01 à SEC-10) — voir plan-tests.md."""
import pytest

from serveur.core import securite


# SEC-01 : le mot de passe n'apparaît jamais en clair dans la base.
def test_creation_et_hachage(conn):
    identifiant = securite.creer_utilisateur(conn, "Dr.Test", "motdepasse123", "pharmacien")
    ligne = conn.execute(
        "SELECT * FROM utilisateurs WHERE id = ?", (identifiant,)
    ).fetchone()
    assert ligne["mot_de_passe_hash"] != "motdepasse123"
    assert "motdepasse123" not in ligne["mot_de_passe_hash"]
    # le nom est normalisé en minuscules
    assert ligne["nom_utilisateur"] == "dr.test"


# SEC-02 : la comparaison bon / mauvais mot de passe.
def test_verification_mot_de_passe(conn, pharmacien):
    ligne = conn.execute(
        "SELECT mot_de_passe_hash FROM utilisateurs WHERE id = ?", (pharmacien,)
    ).fetchone()
    assert securite.verifier_mot_de_passe("motdepasse123", ligne["mot_de_passe_hash"]) is True
    assert securite.verifier_mot_de_passe("mauvais", ligne["mot_de_passe_hash"]) is False


# SEC-03 : la connexion avec les bons identifiants.
def test_authentification_reussie(conn, pharmacien):
    utilisateur = securite.authentifier(conn, "dr.test", "motdepasse123")
    assert utilisateur["id"] == pharmacien
    assert utilisateur["nom_utilisateur"] == "dr.test"
    assert utilisateur["role"] == "pharmacien"


# SEC-04 : connexion avec un utilisateur inexistant.
def test_authentification_inconnu(conn):
    with pytest.raises(securite.ErreurAuthentification):
        securite.authentifier(conn, "inconnu", "motdepasse123")


# SEC-05 : même message d'erreur que SEC-04 (ne révèle pas si le compte existe).
def test_authentification_mauvais_mot_de_passe(conn, pharmacien):
    with pytest.raises(securite.ErreurAuthentification) as info:
        securite.authentifier(conn, "dr.test", "mauvais")
    with pytest.raises(securite.ErreurAuthentification) as info2:
        securite.authentifier(conn, "inconnu", "mauvais")
    assert str(info.value) == str(info2.value)


# SEC-06 : refus d'un mot de passe de moins de 8 caractères.
def test_mot_de_passe_trop_court(conn):
    with pytest.raises(ValueError, match="au moins 8"):
        securite.creer_utilisateur(conn, "court", "1234567", "vendeur")


# SEC-07 : refus d'un rôle inconnu.
def test_role_invalide(conn):
    with pytest.raises(ValueError, match="Rôle inconnu"):
        securite.creer_utilisateur(conn, "role", "motdepasse123", "directeur")


# SEC-08 : refus d'un nom d'utilisateur déjà pris (même avec une casse différente).
def test_nom_utilisateur_duplique(conn, pharmacien):
    with pytest.raises(ValueError, match="existe déjà"):
        securite.creer_utilisateur(conn, "DR.TEST", "autrepass123", "vendeur")


# SEC-09 : un jeton valide se décode avec le bon id et le bon rôle.
def test_jeton_creation_decodage(pharmacien):
    jeton = securite.creer_jeton(pharmacien, "pharmacien")
    contenu = securite.decoder_jeton(jeton)
    assert contenu["id"] == pharmacien
    assert contenu["role"] == "pharmacien"


# SEC-10 : un jeton altéré est refusé.
def test_jeton_modifie(pharmacien):
    jeton = securite.creer_jeton(pharmacien, "pharmacien")
    with pytest.raises(securite.ErreurAuthentification):
        securite.decoder_jeton(jeton + "x")
