"""Installation des paquets de mise à jour — SA-14 (issue #65).

Les tests simulent l'arborescence d'installation dans un répertoire temporaire
(``courant``, ``releases/``, ``data/pharmacie.db``) et injectent les étapes
téléchargement / migrations / santé pour éviter le réseau et les sous-processus.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import tarfile
import uuid
from datetime import datetime, time, timezone
from io import BytesIO
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from serveur.core import (
    base_donnees,
    cles,
    config,
    licence,
    migrations,
    mise_a_jour,
    officine,
    securite,
)
from serveur.main import app


def _initialiser_base(base_path: Path) -> None:
    """Crée une base locale avec identité, licence active et clés."""
    base_path.parent.mkdir(parents=True, exist_ok=True)
    base_donnees.initialiser_base(base_path)
    conn = sqlite3.connect(str(base_path), timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        identite = officine.enregistrer_officine(
            conn, nom="Pharmacie Test", ville="Cotonou"
        )
        licence.enregistrer_licence(conn, "P360-ABCD-EFGH-JKLM")
        conn.execute(
            "UPDATE licence_locale SET statut = 'active', "
            "expire_le = '2099-12-31' WHERE id = 1"
        )
        # Clés de session et de publication factices pour les tests.
        cle_publique = cles.encoder_cle_publique(
            Ed25519PrivateKey.generate().public_key()
        )
        conn.execute(
            "UPDATE officine SET cle_publique_console = ?, "
            "cle_publique_publication_console = ? WHERE id = 1",
            (cle_publique, cle_publique),
        )
        conn.commit()
    finally:
        conn.close()


def _creer_code_release(racine: Path, version: str, schema: int) -> Path:
    """Crée un arbre de code minimal pour une release."""
    release = racine / "releases" / version
    release.mkdir(parents=True)
    (release / "VERSION").write_text(version + "\n", encoding="utf-8")
    core = release / "serveur" / "core"
    core.mkdir(parents=True)
    (core / "migrations.py").write_text(
        f"SCHEMA_VERSION = {schema}\n", encoding="utf-8"
    )
    (core / "__init__.py").write_text("", encoding="utf-8")
    (release / "serveur" / "__init__.py").write_text("", encoding="utf-8")
    main = release / "serveur" / "main.py"
    main.write_text(
        "from fastapi import FastAPI\n"
        "app = FastAPI()\n"
        "@app.get('/api/sante')\n"
        "def sante(): return {'etat': 'ok'}\n",
        encoding="utf-8",
    )
    return release


def _construire_paquet(release: Path) -> tuple[bytes, bytes, dict]:
    """Renvoie (manifeste_bytes, archive_bytes, manifeste_dict)."""
    archive_io = BytesIO()
    with tarfile.open(fileobj=archive_io, mode="w:gz") as tf:
        for chemin in sorted(release.rglob("*")):
            if chemin.is_file() and not chemin.is_symlink():
                tf.add(chemin, arcname=chemin.relative_to(release.parent))
    archive_bytes = archive_io.getvalue()
    empreinte = hashlib.sha256(archive_bytes).hexdigest()
    manifeste = {
        "version": (release / "VERSION").read_text(encoding="utf-8").strip(),
        "version_schema_cible": int(
            (release / "serveur" / "core" / "migrations.py")
            .read_text(encoding="utf-8")
            .split("=")[1]
            .strip()
        ),
        "empreinte_archive": empreinte,
        "notes": "",
        "date": "2026-11-12 12:00:00",
        "signature_manifeste": "",
    }
    manifeste_bytes = json.dumps(
        manifeste, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return manifeste_bytes, archive_bytes, manifeste


def _telechargeur(
    manifeste_bytes: bytes, archive_bytes: bytes, manifeste: dict
) -> callable:
    def _telecharger(_version: str) -> tuple[bytes, bytes, dict]:
        return manifeste_bytes, archive_bytes, manifeste

    return _telecharger


def _applique_migrations_ok(base_path: Path, release_dir: Path, schema_cible: int) -> None:
    """Simule l'application des migrations : met user_version à la cible."""
    conn = sqlite3.connect(str(base_path), timeout=5)
    try:
        conn.execute(f"PRAGMA user_version = {schema_cible}")
        conn.commit()
    finally:
        conn.close()


def _sante_ok(racine: Path) -> dict:
    return {"etat": "ok"}


def _sante_ko(racine: Path) -> dict:
    return {"etat": "erreur"}


def _sante_ok_avec_vente(racine: Path) -> dict:
    """Simule une vente après le redémarrage sain de la nouvelle release."""
    base = racine / "data" / "pharmacie.db"
    conn = sqlite3.connect(str(base), timeout=5)
    try:
        utilisateur_id = securite.creer_utilisateur(
            conn, "vendeur.apres.maj", "motdepasse123", "vendeur"
        )
        conn.execute(
            "INSERT INTO ventes "
            "(utilisateur_id, total_min, mode_paiement, reference_paiement) "
            "VALUES (?, ?, ?, ?)",
            (utilisateur_id, 1234, "especes", "vente-apres-sante"),
        )
        conn.commit()
    finally:
        conn.close()
    return {"etat": "ok"}


def _install_dir(tmp_path: Path) -> Path:
    racine = tmp_path / "install"
    racine.mkdir()
    # La base locale est au schéma courant du projet (9 après SA-14).
    from serveur.core import migrations

    v1 = _creer_code_release(racine, "0.3.0", migrations.SCHEMA_VERSION)
    courant = racine / "courant"
    courant.symlink_to(v1, target_is_directory=True)
    base = racine / "data" / "pharmacie.db"
    _initialiser_base(base)
    return racine


def test_signature_invalide_ne_modifie_rien(tmp_path, monkeypatch):
    racine = _install_dir(tmp_path)
    monkeypatch.setattr(config, "CHEMIN_BASE", racine / "data" / "pharmacie.db")

    def telecharger_faux(_version: str):
        raise mise_a_jour.SignatureInvalide("Signature fausse.")

    with pytest.raises(mise_a_jour.SignatureInvalide):
        mise_a_jour.installer(
            "0.99.0",
            forcer=True,
            racine=racine,
            _telecharger=telecharger_faux,
        )

    assert (racine / "courant").resolve().name == "0.3.0"
    assert not (racine / "downloads").exists()


def test_telechargement_verifie_le_manifeste_console(tmp_path, monkeypatch):
    """Le format enrichi renvoyé par la console reste signé sur le manifeste canonique."""
    base = tmp_path / "pharmacie.db"
    _initialiser_base(base)
    chemin_cle_officine = tmp_path / "cles" / "officine.key"
    monkeypatch.setattr(config, "CHEMIN_BASE", base)
    monkeypatch.setattr(config, "CHEMIN_CLE_OFFICINE", chemin_cle_officine)
    monkeypatch.setattr(config, "CONSOLE_URL", "https://console.test")

    cle_officine = cles.charger_ou_creer_cle_privee()
    cle_publication = Ed25519PrivateKey.generate()
    date_publication = "2026-11-12 12:00:00"
    contenu_signe = {
        "version": "0.99.0",
        "version_schema_cible": 99,
        "empreinte_archive": "a" * 64,
        "notes": "",
        "date": date_publication,
    }
    manifeste_bytes = json.dumps(
        contenu_signe, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    signature_manifeste = base64.b64encode(
        cle_publication.sign(manifeste_bytes)
    ).decode("ascii")
    cle_console = cles.encoder_cle_publique(cle_officine.public_key())
    cle_publication_base64 = cles.encoder_cle_publique(cle_publication.public_key())
    conn = sqlite3.connect(str(base), timeout=5)
    try:
        conn.execute(
            "UPDATE officine SET cle_publique_console = ?, "
            "cle_publique_publication_console = ? WHERE id = 1",
            (cle_console, cle_publication_base64),
        )
        conn.commit()
    finally:
        conn.close()

    archive_bytes = b"archive de test"
    reponse_json = {
        "version": "0.99.0",
        "manifeste": {
            **contenu_signe,
            "date_publication": date_publication,
            "signature_manifeste": signature_manifeste,
            "retire_le": "",
        },
        "archive_base64": base64.b64encode(archive_bytes).decode("ascii"),
    }

    class FauxReponse:
        status_code = 200

        def json(self):
            return reponse_json

    monkeypatch.setattr(mise_a_jour.httpx, "get", lambda *args, **kwargs: FauxReponse())
    manifeste_obtenu, archive_obtenue, _ = mise_a_jour.telecharger_paquet("0.99.0")
    assert manifeste_obtenu == manifeste_bytes
    assert archive_obtenue == archive_bytes


def test_succes_bascule_version_et_journalise(tmp_path, monkeypatch):
    racine = _install_dir(tmp_path)
    monkeypatch.setattr(config, "CHEMIN_BASE", racine / "data" / "pharmacie.db")
    v2 = _creer_code_release(racine, "0.99.0", 99)
    manifeste_bytes, archive_bytes, manifeste = _construire_paquet(v2)

    resultat = mise_a_jour.installer(
        "0.99.0",
        forcer=True,
        racine=racine,
        _telecharger=_telechargeur(manifeste_bytes, archive_bytes, manifeste),
        _appliquer_migrations=lambda bp, rd: _applique_migrations_ok(bp, rd, 99),
        _verifier_sante=_sante_ok_avec_vente,
    )

    assert resultat["version"] == "0.99.0"
    assert (racine / "courant").resolve().name == "0.99.0"
    conn = sqlite3.connect(str(racine / "data" / "pharmacie.db"), timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == 99
        assert conn.execute(
            "SELECT total_min FROM ventes WHERE reference_paiement = ?",
            ("vente-apres-sante",),
        ).fetchone()[0] == 1234
        compte_rendu = conn.execute(
            "SELECT * FROM file_remontee WHERE type = 'mise_a_jour'"
        ).fetchone()
        assert compte_rendu is not None
        charge = json.loads(compte_rendu["charge_json"])
        assert charge["version"] == "0.99.0"
        assert charge["statut"] == "reussi"
        assert charge["code"] == "ok"
        actions = [
            ligne["action"]
            for ligne in conn.execute("SELECT action FROM journal").fetchall()
        ]
        assert "mise_a_jour_reussie" in actions
        assert "mise_a_jour_retour_arriere" not in actions
    finally:
        conn.close()


def test_echec_migration_rollback_base_et_courant(tmp_path, monkeypatch):
    racine = _install_dir(tmp_path)
    monkeypatch.setattr(config, "CHEMIN_BASE", racine / "data" / "pharmacie.db")
    v2 = _creer_code_release(racine, "0.99.0", 99)
    manifeste_bytes, archive_bytes, manifeste = _construire_paquet(v2)

    def migration_echoue(_bp, _rd):
        raise mise_a_jour.ErreurMiseAJour("Migration bloquée.")

    with pytest.raises(mise_a_jour.ErreurMiseAJour):
        mise_a_jour.installer(
            "0.99.0",
            forcer=True,
            racine=racine,
            _telecharger=_telechargeur(manifeste_bytes, archive_bytes, manifeste),
            _appliquer_migrations=migration_echoue,
            _verifier_sante=_sante_ok,
        )

    conn = sqlite3.connect(str(racine / "data" / "pharmacie.db"), timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        assert (
            conn.execute("PRAGMA user_version").fetchone()[0]
            == migrations.SCHEMA_VERSION
        )
        actions = [
            ligne["action"]
            for ligne in conn.execute("SELECT action FROM journal").fetchall()
        ]
        assert "mise_a_jour_retour_arriere" in actions
        compte_rendu = conn.execute(
            "SELECT charge_json FROM file_remontee WHERE type = 'mise_a_jour'"
        ).fetchone()
        assert compte_rendu is not None
        charge = json.loads(compte_rendu["charge_json"])
        assert charge["statut"] == "retour_arriere"
        assert charge["code"] == "migration_echouee"
        assert "Migration bloquée" not in compte_rendu["charge_json"]
    finally:
        conn.close()
    assert (racine / "courant").resolve().name == "0.3.0"


def test_echec_sante_rollback_base_et_courant(tmp_path, monkeypatch):
    racine = _install_dir(tmp_path)
    monkeypatch.setattr(config, "CHEMIN_BASE", racine / "data" / "pharmacie.db")
    v2 = _creer_code_release(racine, "0.99.0", 99)
    manifeste_bytes, archive_bytes, manifeste = _construire_paquet(v2)

    with pytest.raises(mise_a_jour.SantéEchouee):
        mise_a_jour.installer(
            "0.99.0",
            forcer=True,
            racine=racine,
            _telecharger=_telechargeur(manifeste_bytes, archive_bytes, manifeste),
            _appliquer_migrations=lambda bp, rd: _applique_migrations_ok(bp, rd, 99),
            _verifier_sante=_sante_ko,
        )

    conn = sqlite3.connect(str(racine / "data" / "pharmacie.db"), timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        assert (
            conn.execute("PRAGMA user_version").fetchone()[0]
            == migrations.SCHEMA_VERSION
        )
        actions = [
            ligne["action"]
            for ligne in conn.execute("SELECT action FROM journal").fetchall()
        ]
        assert "mise_a_jour_retour_arriere" in actions
        compte_rendu = conn.execute(
            "SELECT charge_json FROM file_remontee WHERE type = 'mise_a_jour'"
        ).fetchone()
        assert compte_rendu is not None
        charge = json.loads(compte_rendu["charge_json"])
        assert charge["statut"] == "retour_arriere"
        assert charge["code"] == "sante_echouee"
    finally:
        conn.close()
    assert (racine / "courant").resolve().name == "0.3.0"


def test_empreinte_archive_invalide_renvoie_signature_invalide(tmp_path, monkeypatch):
    racine = _install_dir(tmp_path)
    monkeypatch.setattr(config, "CHEMIN_BASE", racine / "data" / "pharmacie.db")
    v2 = _creer_code_release(racine, "0.99.0", 99)
    manifeste_bytes, archive_bytes, manifeste = _construire_paquet(v2)
    manifeste["empreinte_archive"] = "0" * 64
    manifeste_bytes = json.dumps(
        manifeste, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")

    with pytest.raises(mise_a_jour.SignatureInvalide):
        mise_a_jour.installer(
            "0.99.0",
            forcer=True,
            racine=racine,
            _telecharger=_telechargeur(manifeste_bytes, archive_bytes, manifeste),
        )


def test_session_active_reporte_installation(tmp_path, monkeypatch):
    racine = _install_dir(tmp_path)
    monkeypatch.setattr(config, "CHEMIN_BASE", racine / "data" / "pharmacie.db")
    # Crée une session récente.
    conn = sqlite3.connect(str(racine / "data" / "pharmacie.db"), timeout=5)
    try:
        securite.creer_utilisateur(conn, "vendeur", "motdepasse123", "vendeur")
        utilisateur = conn.execute(
            "SELECT id FROM utilisateurs WHERE nom_utilisateur = 'vendeur'"
        ).fetchone()[0]
        conn.execute(
            "INSERT INTO sessions (utilisateur_id, jti, expire_le, derniere_activite) "
            "VALUES (?, ?, ?, ?)",
            (
                utilisateur,
                str(uuid.uuid4()),
                "2026-11-13 10:30:00",
                "2026-11-12 22:30:00",
            ),
        )
        conn.commit()
    finally:
        conn.close()

    maintenant = datetime(2026, 11, 12, 22, 30, tzinfo=timezone.utc)
    with pytest.raises(mise_a_jour.ErreurMiseAJour, match="Session active"):
        mise_a_jour.installer("0.99.0", maintenant=maintenant, racine=racine)


def test_hors_fenetre_reporte_installation(tmp_path, monkeypatch):
    racine = _install_dir(tmp_path)
    monkeypatch.setattr(config, "CHEMIN_BASE", racine / "data" / "pharmacie.db")
    # 14 h 00 : hors fenêtre 22 h 30 - 00 h 30.
    maintenant = datetime(2026, 11, 12, 14, 0, tzinfo=timezone.utc)
    with pytest.raises(mise_a_jour.ErreurMiseAJour):
        mise_a_jour.installer("0.99.0", maintenant=maintenant, racine=racine)


def test_fenetre_traversant_minuit_est_acceptee():
    debut = datetime(2026, 11, 12, 21, 30, tzinfo=timezone.utc)
    apres_minuit = datetime(2026, 11, 12, 23, 15, tzinfo=timezone.utc)
    assert mise_a_jour.est_dans_fenetre(debut)
    assert mise_a_jour.est_dans_fenetre(apres_minuit)


def test_extraction_ne_supprime_pas_la_base(tmp_path, monkeypatch):
    racine = _install_dir(tmp_path)
    monkeypatch.setattr(config, "CHEMIN_BASE", racine / "data" / "pharmacie.db")
    sentinelle = racine / "data" / "sentinelle.txt"
    sentinelle.write_text("je reste", encoding="utf-8")
    v2 = _creer_code_release(racine, "0.99.0", 99)
    manifeste_bytes, archive_bytes, manifeste = _construire_paquet(v2)

    mise_a_jour.installer(
        "0.99.0",
        forcer=True,
        racine=racine,
        _telecharger=_telechargeur(manifeste_bytes, archive_bytes, manifeste),
        _appliquer_migrations=lambda bp, rd: _applique_migrations_ok(bp, rd, 99),
        _verifier_sante=_sante_ok,
    )

    assert sentinelle.exists()
    assert sentinelle.read_text(encoding="utf-8") == "je reste"


@pytest.fixture
def client_maj(tmp_path, monkeypatch):
    """Client de test avec une base temporaire."""
    monkeypatch.setattr(config, "CHEMIN_BASE", tmp_path / "test_maj.db")
    base_donnees.initialiser_base()
    with TestClient(app) as test_client:
        yield test_client


def _connecter(client, nom: str, role: str = "pharmacien") -> str:
    conn = base_donnees.connexion()
    try:
        securite.creer_utilisateur(conn, nom, "motdepasse123", role)
    finally:
        conn.close()
    reponse = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": "motdepasse123"},
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["jeton"]


def test_route_installer_sans_jeton_renvoie_401(client_maj):
    reponse = client_maj.post("/api/maj/installer", json={"version": "0.99.0"})
    assert reponse.status_code == 401


def test_route_installer_vendeur_renvoie_403(client_maj, monkeypatch):
    monkeypatch.setattr(
        "serveur.api.routes.maj.mise_a_jour.installer",
        lambda *args, **kwargs: {"version": "0.99.0"},
    )
    jeton = _connecter(client_maj, "vendeur.test", "vendeur")
    reponse = client_maj.post(
        "/api/maj/installer",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"version": "0.99.0"},
    )
    assert reponse.status_code == 403


def test_route_installer_pharmacien_renvoie_200(client_maj, monkeypatch):
    def _installer(version, **kwargs):
        return {"version": version, "sante": {"etat": "ok"}}

    monkeypatch.setattr("serveur.api.routes.maj.mise_a_jour.installer", _installer)
    jeton = _connecter(client_maj, "dr.test", "pharmacien")
    reponse = client_maj.post(
        "/api/maj/installer",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"version": "0.99.0"},
    )
    assert reponse.status_code == 200, reponse.text
    assert reponse.json()["version"] == "0.99.0"


def test_route_installer_erreur_renvoie_409(client_maj, monkeypatch):
    def _installer(version, **kwargs):
        raise mise_a_jour.ErreurMiseAJour("Problème de mise à jour.")

    monkeypatch.setattr("serveur.api.routes.maj.mise_a_jour.installer", _installer)
    jeton = _connecter(client_maj, "dr.test", "pharmacien")
    reponse = client_maj.post(
        "/api/maj/installer",
        headers={"Authorization": f"Bearer {jeton}"},
        json={"version": "0.99.0"},
    )
    assert reponse.status_code == 409
    assert "Problème de mise à jour." in reponse.json()["detail"]
