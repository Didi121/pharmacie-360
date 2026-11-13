"""Installation des paquets de mise à jour à la fermeture (SA-14).

Le protocole respecte le plan §9.3 :

1. Télécharger le paquet depuis la console, vérifier signature et empreinte.
2. Sauvegarder la base locale hors rotation.
3. Extraire le nouveau code dans ``releases/<version>/``.
4. Appliquer les migrations avec le nouveau code.
5. Basculer le lien ``courant``.
6. Vérifier la santé (``GET /api/sante``).
7. En cas d'échec avant la santé, retour arrière automatique : restauration du
   fichier de base et du lien ``courant``.

Tout le travail se fait dans une arborescence d'installation passée en
paramètre (par défaut la racine du projet). Les tests utilisent un répertoire
temporaire.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import uuid
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

import httpx

from . import base_donnees, cles, config, file_remontee, horloge, signature
from .base_donnees import transaction

HEURE_FERMETURE_DEFAUT = time(22, 30)
DUREE_FENETRE_DEFAUT_MIN = 120
DELAI_INACTIVITE_DEFAUT_MIN = 15


class ErreurMiseAJour(Exception):
    """Installation impossible ou retour arrière nécessaire."""


class SignatureInvalide(ErreurMiseAJour):
    """La signature du manifeste ou l'empreinte de l'archive est fausse."""


class SantéEchouee(ErreurMiseAJour):
    """La vérification de santé après mise à jour a échoué."""


CODES_COMPTE_RENDU = (
    "ok",
    "signature_invalide",
    "archive_invalide",
    "migration_echouee",
    "sante_echouee",
    "echec",
)


def _heure_fermeture() -> time:
    """Heure locale de fermeture, réglable via PHARMACIE_HEURE_FERMETURE."""
    brute = os.getenv("PHARMACIE_HEURE_FERMETURE", "")
    if brute:
        try:
            h, m = brute.split(":")
            return time(int(h), int(m))
        except (ValueError, TypeError):
            pass
    return HEURE_FERMETURE_DEFAUT


def _duree_fenetre_min() -> int:
    try:
        return int(os.getenv("PHARMACIE_DUREE_FENETRE_MIN", str(DUREE_FENETRE_DEFAUT_MIN)))
    except (TypeError, ValueError):
        return DUREE_FENETRE_DEFAUT_MIN


def _delai_inactivite_min() -> int:
    try:
        return int(
            os.getenv("PHARMACIE_DELAI_INACTIVITE_MIN", str(DELAI_INACTIVITE_DEFAUT_MIN))
        )
    except (TypeError, ValueError):
        return DELAI_INACTIVITE_DEFAUT_MIN


def _racine_installation() -> Path:
    """Racine de l'installation : contient ``courant``, ``releases/`` et ``data/``."""
    return Path(
        os.getenv(
            "PHARMACIE_RACINE_INSTALLATION",
            str(Path(__file__).resolve().parents[2]),
        )
    ).expanduser()


def chemin_base(racine: Path | None = None) -> Path:
    """Le fichier de base SQLite local.

    La base reste dans le dossier de données stable. Une racine de test peut
    toutefois fournir directement ``<racine>/data/pharmacie.db``.
    """
    chemin_configure = Path(config.CHEMIN_BASE).expanduser()
    if racine is None:
        return chemin_configure

    # En production, le dossier stable de données est conservé à côté du
    # code (`serveur/data/`) et non dans une release. Les tests peuvent quant
    # à eux fournir une racine minimale contenant directement `data/`.
    try:
        chemin_configure.relative_to(racine)
    except ValueError:
        if (racine / "serveur").is_dir():
            return racine / "serveur" / "data" / "pharmacie.db"
        return racine / "data" / "pharmacie.db"
    return chemin_configure


def chemin_courant(racine: Path | None = None) -> Path:
    if racine is None:
        racine = _racine_installation()
    return racine / "courant"


def chemin_release(racine: Path, version: str) -> Path:
    return racine / "releases" / version


def version_courante(racine: Path | None = None) -> str:
    """Version lue dans le fichier VERSION du lien courant."""
    lien = chemin_courant(racine)
    try:
        cible = lien.resolve()
    except OSError:
        return ""
    fichier = cible / "VERSION"
    try:
        return fichier.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def est_dans_fenetre(
    maintenant: datetime,
    heure: time | None = None,
    duree_min: int | None = None,
) -> bool:
    """Vrai si ``maintenant`` (Porto-Novo) est dans la fenêtre de fermeture."""
    heure = heure if heure is not None else _heure_fermeture()
    duree_min = duree_min if duree_min is not None else _duree_fenetre_min()

    # Convertit l'instant en heure Porto-Novo. La fenêtre traverse minuit
    # (22 h 30 → 00 h 30), donc on teste aussi le début de la veille.
    local = horloge.heure_porto_novo(maintenant)
    debut = datetime.combine(local.date(), heure, tzinfo=local.tzinfo)
    fin = debut + timedelta(minutes=duree_min)
    return debut <= local <= fin or debut - timedelta(days=1) <= local <= fin - timedelta(days=1)


def session_active(
    conn: sqlite3.Connection,
    maintenant: datetime,
    delai_min: int | None = None,
) -> bool:
    """Vrai si une session a eu une activité dans les ``delai_min`` dernières minutes."""
    delai_min = delai_min if delai_min is not None else _delai_inactivite_min()
    if maintenant.tzinfo is None:
        maintenant = maintenant.replace(tzinfo=timezone.utc)
    maintenant_utc = maintenant.astimezone(timezone.utc)
    depuis = (maintenant_utc - timedelta(minutes=delai_min)).strftime(
        "%Y-%m-%d %H:%M:%S"
    )
    maintenant_texte = maintenant_utc.strftime("%Y-%m-%d %H:%M:%S")
    ligne = conn.execute(
        "SELECT 1 FROM sessions "
        "WHERE revoquee_le = '' AND expire_le > ? "
        "AND derniere_activite >= ? LIMIT 1",
        (maintenant_texte, depuis),
    ).fetchone()
    return ligne is not None


def _signer_requete(
    cle_privee,
    id_public: str,
    chemin: str,
    horodatage: int,
    nonce: str,
) -> dict[str, str]:
    """En-têtes de signature Ed25519 pour une requête GET (corps vide)."""
    return {
        "X-Officine-Id": id_public,
        "X-Horodatage": str(horodatage),
        "X-Nonce": nonce,
        "X-Signature": signature.signer(
            cle_privee, "GET", chemin, horodatage, nonce, b""
        ),
    }


def telecharger_paquet(version: str) -> tuple[bytes, bytes, dict]:
    """Télécharge un paquet signé depuis la console.

    Renvoie ``(manifeste_bytes, archive_bytes, manifeste_dict)``.
    """
    if not config.CONSOLE_URL:
        raise ErreurMiseAJour("Console non configurée.")

    from . import officine

    conn = sqlite3.connect(str(config.CHEMIN_BASE), timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        identite = officine.lire_officine(conn)
        if identite is None or not identite.get("cle_publique_console"):
            raise ErreurMiseAJour("Officine non activée.")
        id_public = identite["id_public"]
        cle_publique_publication = identite.get("cle_publique_publication_console") or ""
        if not cle_publique_publication:
            raise ErreurMiseAJour("Clé de publication de la console manquante.")
    finally:
        conn.close()

    cle_privee = cles.charger_ou_creer_cle_privee()
    horodatage = int(datetime.now().timestamp())
    nonce = str(uuid.uuid4())
    chemin = f"/api/paquets/{version}/telecharger"
    url = f"{config.CONSOLE_URL.rstrip('/')}{chemin}"
    en_tetes = _signer_requete(cle_privee, id_public, chemin, horodatage, nonce)

    try:
        reponse = httpx.get(url, headers=en_tetes, timeout=30.0)
    except httpx.RequestError as exc:
        raise ErreurMiseAJour(f"Échec du téléchargement : {exc}") from exc

    if reponse.status_code == 401:
        raise ErreurMiseAJour("Authentification refusée par la console.")
    if reponse.status_code == 410:
        raise ErreurMiseAJour("Paquet retiré.")
    if reponse.status_code == 404:
        raise ErreurMiseAJour("Paquet introuvable sur la console.")
    if reponse.status_code != 200:
        raise ErreurMiseAJour(f"Console a répondu {reponse.status_code}.")

    try:
        corps = reponse.json()
    except json.JSONDecodeError as exc:
        raise ErreurMiseAJour("Réponse de la console invalide.") from exc
    if not isinstance(corps, dict):
        raise ErreurMiseAJour("Réponse de la console invalide.")

    try:
        archive_bytes = base64.b64decode(corps["archive_base64"], validate=True)
    except (KeyError, ValueError) as exc:
        raise ErreurMiseAJour("Archive manquante ou invalide.") from exc

    manifeste_dict = corps.get("manifeste", {})
    if not isinstance(manifeste_dict, dict):
        raise SignatureInvalide("Manifeste incomplet.")
    try:
        date_manifeste = manifeste_dict.get("date")
        if date_manifeste is None:
            date_manifeste = manifeste_dict["date_publication"]
        contenu_signe = {
            "version": manifeste_dict["version"],
            "version_schema_cible": manifeste_dict["version_schema_cible"],
            "empreinte_archive": manifeste_dict["empreinte_archive"],
            "notes": manifeste_dict.get("notes", ""),
            # La console expose `date_publication` depuis la base, tandis que
            # le fichier signé emploie le nom court `date`.
            "date": date_manifeste,
        }
        signature_manifeste = manifeste_dict["signature_manifeste"]
    except (KeyError, TypeError) as exc:
        raise SignatureInvalide("Manifeste incomplet.") from exc
    manifeste_bytes = json.dumps(
        contenu_signe, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")

    # Vérification de la signature du manifeste avec la clé publique de publication.
    try:
        cle_publique = cles.decoder_cle_publique(cle_publique_publication)
    except ValueError as exc:
        raise ErreurMiseAJour("Clé de publication de la console invalide.") from exc

    try:
        signature_brute = base64.b64decode(signature_manifeste, validate=True)
    except Exception as exc:
        raise SignatureInvalide("Signature du manifeste illisible.") from exc
    try:
        cle_publique.verify(signature_brute, manifeste_bytes)
    except Exception as exc:
        raise SignatureInvalide("Signature du manifeste invalide.") from exc

    return manifeste_bytes, archive_bytes, manifeste_dict


def _ecrire_paquet(racine: Path, version: str, manifeste_bytes: bytes, archive_bytes: bytes) -> Path:
    """Écrit l'archive et le manifeste locaux, renvoie le chemin de l'archive."""
    dossier = racine / "downloads" / version
    dossier.mkdir(parents=True, exist_ok=True)
    archive = dossier / "paquet.tar.gz"
    manifeste = dossier / "manifeste.json"
    archive.write_bytes(archive_bytes)
    manifeste.write_bytes(manifeste_bytes)
    return archive


def _verifier_empreinte(archive: Path, empreinte_attendue: str) -> None:
    sha = hashlib.sha256()
    with archive.open("rb") as f:
        for morceau in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(morceau)
    if sha.hexdigest() != empreinte_attendue:
        raise SignatureInvalide("Empreinte de l'archive invalide.")


def sauvegarder_base(racine: Path, version: str, maintenant: datetime) -> Path:
    """Copie la base actuelle avec l'API SQLite, hors rotation des 30."""
    source = chemin_base(racine)
    cible = source.parent / f"pharmacie-avant-maj-{version}-{int(maintenant.timestamp())}.db"
    cible.parent.mkdir(parents=True, exist_ok=True)
    if not source.exists():
        raise ErreurMiseAJour(f"Base locale introuvable : {source}")
    source_conn = sqlite3.connect(str(source), timeout=5)
    destination_conn = sqlite3.connect(str(cible), timeout=5)
    try:
        source_conn.backup(destination_conn)
    except Exception:
        cible.unlink(missing_ok=True)
        raise
    finally:
        destination_conn.close()
        source_conn.close()
    return cible


def extraire_paquet(archive: Path, release_dir: Path) -> None:
    """Extrait le paquet dans ``release_dir`` sans écraser .env ni la base."""
    release_dir.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tf:
        for membre in tf.getmembers():
            nom = Path(membre.name)
            if nom.is_absolute() or ".." in nom.parts:
                raise ErreurMiseAJour("Archive contenant un chemin invalide.")
            if membre.issym() or membre.islnk():
                raise ErreurMiseAJour("Archive contenant un lien symbolique invalide.")
            if ".env" in nom.parts or nom.suffix == ".db":
                continue
            tf.extract(membre, release_dir)


def appliquer_migrations_sous_processus(base_path: Path, release_dir: Path) -> None:
    """Lance le nouveau code pour appliquer les migrations sur ``base_path``."""
    environnement = os.environ.copy()
    environnement["PHARMACIE_BASE"] = str(base_path)
    chemin_python = str(release_dir)
    environnement["PYTHONPATH"] = (
        chemin_python
        + os.pathsep
        + environnement.get("PYTHONPATH", "")
    )
    resultat = subprocess.run(
        [
            sys.executable,
            "-m",
            "serveur.core.mise_a_jour",
            "--apply-migrations",
            str(base_path),
            str(release_dir),
        ],
        cwd=str(release_dir),
        env=environnement,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if resultat.returncode != 0:
        raise ErreurMiseAJour(
            f"Échec des migrations : {resultat.stdout} {resultat.stderr}"
        )


def basculer_courant(racine: Path, version: str) -> None:
    """Met à jour le lien symbolique ``courant`` vers ``releases/<version>``."""
    cible = chemin_release(racine, version)
    lien = chemin_courant(racine)
    if lien.exists() or lien.is_symlink():
        lien.unlink()
    lien.symlink_to(cible, target_is_directory=True)


def _lire_version_release(release_dir: Path) -> str:
    try:
        return (release_dir / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def verifier_sante_sous_processus(racine: Path) -> dict:
    """Lance le serveur courant et interroge /api/sante.

    Par défaut cette fonction démarre le nouveau code dans un sous-processus
    sur un port temporaire. Pour les tests, on injecte une fonction de
    vérification personnalisée.
    """
    import socket

    courant = chemin_courant(racine)
    main_script = courant / "serveur" / "main.py"
    if not main_script.exists():
        raise SantéEchouee("Serveur du nouveau code introuvable.")

    # Trouve un port libre.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "serveur.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--app-dir",
            str(courant),
        ],
        env={
            **os.environ,
            "PHARMACIE_BASE": str(chemin_base(racine)),
            "PHARMACIE_RACINE_INSTALLATION": str(racine),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        url = f"http://127.0.0.1:{port}/api/sante"
        for _ in range(50):
            try:
                reponse = httpx.get(url, timeout=1.0)
                if reponse.status_code == 200:
                    return reponse.json()
            except httpx.RequestError:
                pass
            import time as _time
            _time.sleep(0.2)
        raise SantéEchouee("Le serveur ne répond pas après la mise à jour.")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _journaliser(
    base_path: Path,
    action: str,
    details: str,
    utilisateur_nom: str = "systeme",
    *,
    version: str | None = None,
    statut: str | None = None,
    code: str = "",
) -> None:
    """Écrit l'audit et, pour une mise à jour, empile son compte-rendu."""
    conn = base_donnees.connexion(base_path)
    try:
        with transaction(conn):
            conn.execute(
                "INSERT INTO journal "
                "(utilisateur_id, utilisateur_nom, action, details) "
                "VALUES (?, ?, ?, ?)",
                (None, utilisateur_nom, action, details),
            )
            if version is not None and statut is not None:
                if code not in CODES_COMPTE_RENDU:
                    code = "echec"
                cle_idempotence = uuid.uuid5(
                    uuid.NAMESPACE_URL,
                    f"pharmacie-360:mise-a-jour:{version}:{statut}",
                )
                file_remontee.empiler_sans_commit(
                    conn,
                    "mise_a_jour",
                    {
                        "version": version,
                        "statut": statut,
                        "code": code,
                    },
                    cle_idempotence=cle_idempotence,
                )
    finally:
        conn.close()


def _restaurer(base_path: Path, backup_path: Path) -> None:
    """Restaure le fichier de base depuis la sauvegarde (WAL compris)."""
    if backup_path.exists():
        import shutil
        for suffixe in ("", "-wal", "-shm"):
            fichier = base_path.with_suffix(base_path.suffix + suffixe) if suffixe else base_path
            if fichier.exists():
                fichier.unlink()
        shutil.copy2(backup_path, base_path)


def _version_schema(base_path: Path) -> int:
    """Lit la version SQLite après le redémarrage de la nouvelle release."""
    conn = sqlite3.connect(str(base_path), timeout=5)
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def installer(
    version: str,
    *,
    maintenant: datetime | None = None,
    forcer: bool = False,
    racine: Path | None = None,
    _telecharger: callable | None = None,
    _appliquer_migrations: callable | None = None,
    _verifier_sante: callable | None = None,
) -> dict:
    """Installe un paquet vérifié et renvoie le résultat.

    Si ``forcer`` est False, l'installation n'est autorisée que dans la fenêtre
    de fermeture et sans session active.
    """
    maintenant = maintenant if maintenant is not None else datetime.now()
    racine = racine if racine is not None else _racine_installation()

    if not forcer:
        if not est_dans_fenetre(maintenant):
            raise ErreurMiseAJour("Hors de la fenêtre de fermeture.")
        base_path = chemin_base(racine)
        conn = sqlite3.connect(str(base_path), timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            if session_active(conn, maintenant):
                raise ErreurMiseAJour("Session active : installation reportée.")
        finally:
            conn.close()

    _telecharger = _telecharger if _telecharger is not None else telecharger_paquet
    _appliquer_migrations = (
        _appliquer_migrations if _appliquer_migrations is not None else appliquer_migrations_sous_processus
    )
    _verifier_sante = _verifier_sante if _verifier_sante is not None else verifier_sante_sous_processus

    # 1. Téléchargement et vérification.
    try:
        manifeste_bytes, archive_bytes, manifeste = _telecharger(version)
    except SignatureInvalide:
        raise

    try:
        if str(manifeste["version"]) != str(version):
            raise SignatureInvalide("Version du manifeste différente du paquet demandé.")
        version_schema_cible = int(manifeste["version_schema_cible"])
        empreinte_attendue = str(manifeste["empreinte_archive"])
    except (KeyError, TypeError, ValueError) as exc:
        raise SignatureInvalide("Manifeste incomplet.") from exc

    archive = _ecrire_paquet(racine, version, manifeste_bytes, archive_bytes)
    _verifier_empreinte(archive, empreinte_attendue)

    base_path = chemin_base(racine)
    version_precedente = version_courante(racine)

    # 2. Sauvegarde.
    backup = sauvegarder_base(racine, version, maintenant)

    release_dir = chemin_release(racine, version)
    phase = "extraction"
    try:
        # 3. Extraction.
        extraire_paquet(archive, release_dir)

        # 4. Migrations avec le nouveau code.
        phase = "migration"
        _appliquer_migrations(base_path, release_dir)

        # 5. Basculement.
        basculer_courant(racine, version)

        # 6. Santé.
        phase = "sante"
        sante = _verifier_sante(racine)
        if sante.get("etat") != "ok":
            raise SantéEchouee("La santé du nouveau code indique un problème.")
        if _version_schema(base_path) != version_schema_cible:
            raise SantéEchouee(
                "Le schéma SQLite ne correspond pas à la cible du manifeste."
            )

    except Exception as exc:
        # 8. Retour arrière automatique.
        _restaurer(base_path, backup)
        if version_precedente:
            basculer_courant(racine, version_precedente)
        if isinstance(exc, SantéEchouee) or phase == "sante":
            code = "sante_echouee"
        elif phase == "migration":
            code = "migration_echouee"
        elif isinstance(exc, SignatureInvalide):
            code = "signature_invalide"
        elif isinstance(exc, (tarfile.TarError, OSError)):
            code = "archive_invalide"
        else:
            code = "echec"
        _journaliser(
            base_path,
            "mise_a_jour_retour_arriere",
            f"Version {version}, code {code}.",
            version=version,
            statut="retour_arriere",
            code=code,
        )
        raise

    # 7. Succès.
    _journaliser(
        base_path,
        "mise_a_jour_reussie",
        f"Version {version} installée (schéma cible {manifeste['version_schema_cible']}).",
        version=version,
        statut="reussi",
        code="ok",
    )
    return {
        "version": version,
        "version_schema": version_schema_cible,
        "sante": sante,
        "backup": str(backup),
    }


def main() -> int:
    """Point d'entrée pour le sous-processus de migration."""
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--apply-migrations", action="store_true")
    parser.add_argument("base_path")
    parser.add_argument("release_dir")
    args = parser.parse_args()

    if args.apply_migrations:
        sys.path.insert(0, args.release_dir)
        from serveur.core import base_donnees
        from serveur.core import config as maj_config

        maj_config.CHEMIN_BASE = Path(args.base_path)
        base_donnees.initialiser_base()
    return 0


if __name__ == "__main__":
    sys.exit(main())
