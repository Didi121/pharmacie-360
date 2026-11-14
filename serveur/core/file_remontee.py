"""File locale de remontée vers la console Super admin (SA-05, SA-10).

La file est **locale et rejouable**. Tant que ``PHARMACIE_CONSOLE_URL`` est vide
(le défaut), ``envoyer_file()`` retourne immédiatement et les lignes restent en
place. Quand l'URL est renseignée et qu'une licence a été activée, les lignes
techniques ``sante``, ``sauvegarde``, ``audit`` et ``mise_a_jour`` sont envoyées
signées avec Ed25519. Une licence suspendue ou expirée continue d'envoyer : la
réponse signée de la console porte l'état qui la rétablira le cas échéant.

Règles :

- ``cle_idempotence`` est un UUID UNIQUE : réempiler la même clé ne crée pas de
  deuxième ligne et renvoie la ligne déjà présente ;
- une charge de plus de **64 Ko** est conservée localement avec le code
  ``charge_trop_grosse`` et n'est jamais envoyée — rien n'est coupé en silence ;
- le type est choisi dans une liste fermée ;
- un échec réseau laisse la ligne intacte, augmente ``tentatives`` et programme
  le prochain essai : 30 s, 2 min, 10 min, 1 h, puis toutes les 6 h ;
- l'envoi n'est jamais déclenché par ``POST /api/ventes``.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone

import httpx

from . import cles, config, consentements, licence, officine, signature
from .base_donnees import transaction
from .securite import journaliser_sans_commit

TYPES_REMONTEE: tuple[str, ...] = (
    "sante",
    "sauvegarde",
    "audit",
    "licence",
    "mise_a_jour",
    "maintenance",
    "consentement",
)
TYPES_ENVOI: tuple[str, ...] = (
    "sante",
    "sauvegarde",
    "audit",
    "mise_a_jour",
    "maintenance",
    "consentement",
)
TAILLE_MAX_CHARGE = 64 * 1024  # 64 Ko par ligne, en octets UTF-8.
CODES_ERREUR: tuple[str, ...] = (
    "",
    "charge_trop_grosse",
    "envoi_refuse",
    "reseau",
    "licence_suspendue",
)
CODE_CHARGE_TROP_GROSSE = "charge_trop_grosse"

# Liste blanche exacte du plan §8.1 : seules ces actions d'audit partent vers
# la console sans consentement explicite. Aucune vente, aucun client, aucun
# prix, aucune ligne du registre des stupéfiants.
LISTE_BLANCHE_AUDIT: tuple[str, ...] = (
    "connexion",
    "deconnexion",
    "creation_compte",
    "definition_modules",
    "definition_permissions",
    "activation_compte",
    "desactivation_compte",
    "changement_mot_de_passe",
    "reinitialisation_mot_de_passe",
    "ajout_forme",
    "identite_officine",
    "licence_enregistree",
    "licence_activee",
    "licence_suspendue",
    "sauvegarde",
    "mise_a_jour_demarree",
    "mise_a_jour_reussie",
    "mise_a_jour_echec",
    "mise_a_jour_retour_arriere",
    "ouverture_acces_maintenance",
    "fermeture_acces_maintenance",
    "consentement_accorde",
    "consentement_revoque",
)

# Délais de réessai après un échec (en secondes). Le i-ème échec utilise
# DELAIS_REESSAI[min(i - 1, len(...) - 1)] : 30 s, 2 min, 10 min, 1 h, 6 h.
DELAIS_REESSAI = [30, 120, 600, 3600, 6 * 3600]


class ErreurFile(Exception):
    """Valeur invalide pour une ligne de la file de remontée."""


def _utc_now() -> datetime:
    """Instant présent en UTC — injectable dans les tests."""
    return datetime.now(timezone.utc)


def _normaliser_cle(cle_idempotence: str | uuid.UUID | None) -> str:
    """Une clé UUID canonique (minuscules), ou un UUID neuf si elle est absente."""
    if cle_idempotence is None:
        return str(uuid.uuid4())
    try:
        return str(uuid.UUID(str(cle_idempotence)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ErreurFile(
            "La clé d'idempotence doit être un UUID valide."
        ) from exc


def _serialiser_charge(charge: object) -> str:
    """Valide et compacte la charge JSON (aucun texte d'exception stocké)."""
    valeur = charge
    if isinstance(charge, bytes):
        try:
            valeur = charge.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ErreurFile("La charge doit être un texte UTF-8.") from exc
    if isinstance(valeur, str):
        try:
            valeur = json.loads(valeur)
        except json.JSONDecodeError as exc:
            raise ErreurFile("La charge doit être un JSON valide.") from exc
    try:
        return json.dumps(
            valeur, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
    except (TypeError, ValueError) as exc:
        raise ErreurFile("La charge doit être sérialisable en JSON.") from exc


def empiler_sans_commit(
    conn: sqlite3.Connection,
    type_remontee: str,
    charge: object,
    *,
    cle_idempotence: str | uuid.UUID | None = None,
) -> dict:
    """Empile une remontée SANS valider : à utiliser dans une transaction ouverte.

    La même clé d'idempotence ne crée qu'une ligne : si elle existe déjà, la
    ligne existante est renvoyée telle quelle (la charge n'est pas remplacée).
    Une charge trop grosse est marquée ``charge_trop_grosse`` mais reste locale.
    """
    if type_remontee not in TYPES_REMONTEE:
        raise ErreurFile(
            "Type de remontée inconnu. Valeurs acceptées : "
            + ", ".join(repr(valeur) for valeur in TYPES_REMONTEE)
            + "."
        )
    cle = _normaliser_cle(cle_idempotence)
    charge_injectee = charge
    if isinstance(charge, dict):
        charge_injectee = dict(charge)
        charge_injectee["type"] = type_remontee
        charge_injectee["cle_idempotence"] = cle
    charge_json = _serialiser_charge(charge_injectee)
    taille = len(charge_json.encode("utf-8"))
    code_erreur = (
        CODE_CHARGE_TROP_GROSSE if taille > TAILLE_MAX_CHARGE else ""
    )

    conn.execute(
        """
        INSERT INTO file_remontee
            (cle_idempotence, type, charge_json, derniere_erreur_code)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(cle_idempotence) DO NOTHING
        """,
        (cle, type_remontee, charge_json, code_erreur),
    )
    ligne = conn.execute(
        "SELECT * FROM file_remontee WHERE cle_idempotence = ?", (cle,)
    ).fetchone()
    assert ligne is not None  # insérée, ou déjà présente avec cette clé
    return dict(ligne)


def empiler(
    conn: sqlite3.Connection,
    type_remontee: str,
    charge: object,
    *,
    cle_idempotence: str | uuid.UUID | None = None,
) -> dict:
    """Empile une remontée et valide l'écriture (transaction propre)."""
    with transaction(conn):
        return empiler_sans_commit(
            conn, type_remontee, charge, cle_idempotence=cle_idempotence
        )


def compter_en_attente(conn: sqlite3.Connection) -> int:
    """Lignes encore à envoyer, hors charges définitivement bloquées."""
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM file_remontee "
            "WHERE envoye_le = '' AND derniere_erreur_code != ?",
            (CODE_CHARGE_TROP_GROSSE,),
        ).fetchone()[0]
    )


def compter_bloquees(conn: sqlite3.Connection) -> int:
    """Lignes conservées mais jamais envoyables (charge de plus de 64 Ko)."""
    return int(
        conn.execute(
            "SELECT COUNT(*) FROM file_remontee "
            "WHERE envoye_le = '' AND derniere_erreur_code = ?",
            (CODE_CHARGE_TROP_GROSSE,),
        ).fetchone()[0]
    )


def _lignes_journal_consentement(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Lignes métier éligibles si le consentement correspondant est actif."""
    resultat: list[sqlite3.Row] = []
    if consentements.actif(conn, "ventes"):
        placeholders = ",".join("?" for _ in consentements.ACTIONS_VENTES)
        resultat.extend(
            conn.execute(
                f"SELECT * FROM journal WHERE remonte_le = '' "
                f"AND action IN ({placeholders}) ORDER BY id",
                consentements.ACTIONS_VENTES,
            ).fetchall()
        )
    if consentements.actif(conn, "clients"):
        placeholders = ",".join("?" for _ in consentements.ACTIONS_CLIENTS)
        resultat.extend(
            conn.execute(
                f"SELECT * FROM journal WHERE remonte_le = '' "
                f"AND action IN ({placeholders}) ORDER BY id",
                consentements.ACTIONS_CLIENTS,
            ).fetchall()
        )
    if consentements.actif(conn, "prix"):
        lignes = conn.execute(
            "SELECT * FROM journal WHERE remonte_le = '' "
            "AND action = 'modification_medicament' ORDER BY id"
        ).fetchall()
        for ligne in lignes:
            if consentements.details_contient_prix(str(ligne["details"] or "")):
                resultat.append(ligne)
    return resultat


def empiler_audit(conn: sqlite3.Connection) -> int:
    """Empile dans la file les lignes du journal autorisées et non encore remontées.

    Seules les actions de ``LISTE_BLANCHE_AUDIT`` sont copiées. Une ligne déjà
    empilée (``remonte_le`` non vide) est ignorée : la file locale gère les
    réessais. Les actions métier partent uniquement si le consentement explicite
    correspondant est actif (plan §8.3).

    Renvoie le nombre de lignes empilées.
    """
    placeholders = ",".join("?" for _ in LISTE_BLANCHE_AUDIT)
    lignes_blanches = conn.execute(
        f"SELECT * FROM journal "
        f"WHERE remonte_le = '' AND action IN ({placeholders}) "
        f"ORDER BY id",
        tuple(LISTE_BLANCHE_AUDIT),
    ).fetchall()
    lignes_consent = _lignes_journal_consentement(conn)
    vus: set[int] = set()
    lignes: list[sqlite3.Row] = []
    for ligne in list(lignes_blanches) + list(lignes_consent):
        journal_id = int(ligne["id"])
        if journal_id in vus:
            continue
        vus.add(journal_id)
        lignes.append(ligne)
    lignes.sort(key=lambda row: int(row["id"]))

    empilees = 0
    with transaction(conn):
        for ligne in lignes:
            journal_id = int(ligne["id"])
            cle_idempotence = uuid.uuid5(
                uuid.NAMESPACE_OID, f"audit-{journal_id}"
            )
            charge = {
                "journal_id": journal_id,
                "auteur": ligne["utilisateur_nom"] or "",
                "action": ligne["action"],
                "details": ligne["details"] or "",
                "cree_le": ligne["cree_le"],
            }
            empiler_sans_commit(conn, "audit", charge, cle_idempotence=cle_idempotence)
            conn.execute(
                "UPDATE journal SET remonte_le = 'en_file' WHERE id = ?",
                (journal_id,),
            )
            empilees += 1
    return empilees


def _prochaine_tentative(tentatives: int, reference: datetime) -> str:
    """Calcule l'heure du prochain essai après un échec."""
    index = min(tentatives, len(DELAIS_REESSAI)) - 1
    if index < 0:
        index = 0
    delta = timedelta(seconds=DELAIS_REESSAI[index])
    return (reference + delta).strftime("%Y-%m-%d %H:%M:%S")


def _detail_reponse(reponse: httpx.Response) -> str:
    """Extrait le message d'erreur d'une réponse, sans jamais lever."""
    try:
        corps = reponse.json()
    except Exception:
        return ""
    if isinstance(corps, dict):
        return str(corps.get("detail", ""))
    return ""


def _marquer_succes(
    conn: sqlite3.Connection,
    ligne: sqlite3.Row,
    envoye_le: str,
) -> None:
    with transaction(conn):
        conn.execute(
            "UPDATE file_remontee SET envoye_le = ?, "
            "derniere_erreur_code = '', prochaine_tentative = '' "
            "WHERE id = ?",
            (envoye_le, int(ligne["id"])),
        )


def _marquer_echec(
    conn: sqlite3.Connection,
    ligne: sqlite3.Row,
    reference_le: str,
    code_erreur: str,
) -> None:
    tentatives = int(ligne["tentatives"]) + 1
    prochain = _prochaine_tentative(tentatives, datetime.strptime(
        reference_le, "%Y-%m-%d %H:%M:%S"
    ).replace(tzinfo=timezone.utc))
    with transaction(conn):
        conn.execute(
            "UPDATE file_remontee SET tentatives = ?, "
            "derniere_erreur_code = ?, prochaine_tentative = ? "
            "WHERE id = ?",
            (tentatives, code_erreur, prochain, int(ligne["id"])),
        )


def _licence_depuis_reponse(corps: bytes) -> dict | None:
    """L'état de licence annoncé dans une réponse signée, ou None.

    Une réponse sans bloc ``licence`` (ancienne console) est acceptée telle
    quelle ; un bloc présent mais invalide est ignoré pour ne jamais faire
    échouer l'envoi d'une remontée déjà acceptée.
    """
    try:
        charge = json.loads(corps.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(charge, dict):
        return None
    annonce = charge.get("licence")
    if not isinstance(annonce, dict):
        return None

    statut = str(annonce.get("statut", "")).strip()
    formule = str(annonce.get("formule", "")).strip()
    expire_le = str(annonce.get("expire_le", "")).strip()
    if statut not in licence.STATUTS or formule not in licence.FORMULES:
        return None
    try:
        date.fromisoformat(expire_le)
    except ValueError:
        return None
    return {"statut": statut, "formule": formule, "expire_le": expire_le}


def _mettre_a_jour_licence_locale(
    conn: sqlite3.Connection, corps: bytes, verifiee_le: str
) -> None:
    """Applique l'annonce signée de la console à ``licence_locale``."""
    annonce = _licence_depuis_reponse(corps)
    if annonce is None:
        return
    ancienne = licence.lire_licence(conn)
    ancien_statut = str(ancienne.get("statut", "")) if ancienne else ""
    with transaction(conn):
        conn.execute(
            "UPDATE licence_locale SET statut = ?, formule = ?, "
            "expire_le = ?, verifiee_le = ?, modifie_le = datetime('now') "
            "WHERE id = 1",
            (
                annonce["statut"],
                annonce["formule"],
                annonce["expire_le"],
                verifiee_le,
            ),
        )
        if annonce["statut"] != ancien_statut:
            if annonce["statut"] == "suspendue":
                journaliser_sans_commit(
                    conn,
                    None,
                    "licence_suspendue",
                    "Licence suspendue par la console.",
                )
            elif annonce["statut"] == "active":
                journaliser_sans_commit(
                    conn,
                    None,
                    "licence_activee",
                    "Licence active confirmée par la console.",
                )


def _suspendre_licence_locale(conn: sqlite3.Connection) -> None:
    """Passe la licence locale en suspendue (réponse 401 de la console)."""
    with transaction(conn):
        conn.execute(
            "UPDATE licence_locale SET statut = 'suspendue', "
            "modifie_le = datetime('now') WHERE id = 1"
        )


def _marquer_journal_remonte(
    conn: sqlite3.Connection, charge_json: str, reference_iso: str
) -> None:
    """Marque la ligne de journal correspondante comme remontée avec succès."""
    try:
        charge = json.loads(charge_json)
    except json.JSONDecodeError:
        return
    if not isinstance(charge, dict):
        return
    journal_id = charge.get("journal_id")
    if not isinstance(journal_id, int):
        return
    with transaction(conn):
        conn.execute(
            "UPDATE journal SET remonte_le = ? WHERE id = ?",
            (reference_iso, journal_id),
        )


def envoyer_file(conn: sqlite3.Connection) -> dict:
    """Envoie la file vers la console quand tout est prêt.

    Conditions pour tenter un envoi :

    - ``PHARMACIE_CONSOLE_URL`` est renseignée ;
    - l'identité de l'officine existe et la clé publique de la console est
      épinglée ;
    - une licence locale a déjà été activée (``active``, ``suspendue`` ou
      ``expiree``).

    Les lignes ``sante``, ``sauvegarde``, ``audit`` et ``mise_a_jour`` non bloquées et dont l'heure
    de prochaine tentative est atteinte sont envoyées une par une. Un échec
    réseau ou une réponse non vérifiée laisse la ligne en place et programme le
    prochain essai. Une réponse 200 signée met aussi à jour la licence locale
    (statut, formule, expiration, date de vérification). Un 401 "Licence
    suspendue" met la licence locale en ``suspendue``.
    """
    restantes = compter_en_attente(conn)
    bloquees = compter_bloquees(conn)

    if not config.CONSOLE_URL:
        return {
            "envoyees": 0,
            "restantes": restantes,
            "bloquees": bloquees,
            "raison": "console_non_configuree",
        }

    identite = officine.lire_officine(conn)
    if identite is None or not identite.get("cle_publique_console"):
        return {
            "envoyees": 0,
            "restantes": restantes,
            "bloquees": bloquees,
            "raison": "console_non_prete",
        }

    # Une licence suspendue ou expirée continue d'envoyer : c'est le seul
    # moyen de recevoir l'annonce signée qui la rétablira. Avant la première
    # activation (``en_attente``), il n'y a rien à annoncer.
    licence_locale = licence.lire_licence(conn)
    if (
        licence_locale is None
        or licence_locale.get("statut") not in ("active", "suspendue", "expiree")
    ):
        return {
            "envoyees": 0,
            "restantes": restantes,
            "bloquees": bloquees,
            "raison": "licence_inactive",
        }

    cle_privee = cles.charger_ou_creer_cle_privee()
    try:
        cle_publique_console = cles.decoder_cle_publique(
            identite["cle_publique_console"]
        )
    except ValueError:
        return {
            "envoyees": 0,
            "restantes": restantes,
            "bloquees": bloquees,
            "raison": "console_non_prete",
        }

    url = f"{config.CONSOLE_URL.rstrip('/')}/api/remontees"
    reference_dt = _utc_now()
    reference_iso = reference_dt.strftime("%Y-%m-%d %H:%M:%S")
    reference_unix = int(reference_dt.timestamp())

    placeholders = ",".join("?" for _ in TYPES_ENVOI)
    lignes = conn.execute(
        "SELECT * FROM file_remontee "
        f"WHERE envoye_le = '' AND type IN ({placeholders}) "
        "AND derniere_erreur_code != ? "
        "AND (prochaine_tentative = '' OR prochaine_tentative <= ?) "
        "ORDER BY id LIMIT 50",
        (*TYPES_ENVOI, CODE_CHARGE_TROP_GROSSE, reference_iso),
    ).fetchall()

    envoyees = 0
    echecs = 0

    with httpx.Client(timeout=10.0) as client:
        for ligne in lignes:
            corps = ligne["charge_json"].encode("utf-8")
            nonce = str(uuid.uuid4())
            horodatage = str(reference_unix)
            signature_requete = signature.signer(
                cle_privee,
                "POST",
                "/api/remontees",
                horodatage,
                nonce,
                corps,
            )
            en_tetes = {
                "X-Officine-Id": identite["id_public"],
                "X-Horodatage": horodatage,
                "X-Nonce": nonce,
                "X-Signature": signature_requete,
                "Content-Type": "application/json",
            }

            try:
                reponse = client.post(url, headers=en_tetes, content=corps)
            except httpx.RequestError:
                _marquer_echec(conn, ligne, reference_iso, "reseau")
                echecs += 1
                continue

            if reponse.status_code == 200:
                signature_console = reponse.headers.get(
                    "X-Signature-Console", ""
                )
                if signature.verifier(
                    cle_publique_console,
                    signature_console,
                    "POST",
                    "/api/remontees",
                    horodatage,
                    nonce,
                    reponse.content,
                ):
                    _mettre_a_jour_licence_locale(
                        conn, reponse.content, reference_iso
                    )
                    _marquer_succes(conn, ligne, reference_iso)
                    if ligne["type"] == "audit":
                        _marquer_journal_remonte(conn, ligne["charge_json"], reference_iso)
                    envoyees += 1
                else:
                    _marquer_echec(conn, ligne, reference_iso, "envoi_refuse")
                    echecs += 1
            elif reponse.status_code == 401:
                detail = _detail_reponse(reponse)
                if "suspendue" in detail.lower():
                    _marquer_echec(
                        conn, ligne, reference_iso, "licence_suspendue"
                    )
                    _suspendre_licence_locale(conn)
                else:
                    _marquer_echec(
                        conn, ligne, reference_iso, "envoi_refuse"
                    )
                echecs += 1
            else:
                _marquer_echec(conn, ligne, reference_iso, "envoi_refuse")
                echecs += 1

    restantes = compter_en_attente(conn)
    bloquees = compter_bloquees(conn)
    raison = "" if envoyees or not echecs else "echec_envoi"
    return {
        "envoyees": envoyees,
        "restantes": restantes,
        "bloquees": bloquees,
        "raison": raison,
    }
