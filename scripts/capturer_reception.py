#!/usr/bin/env python3
"""Capture avant/après du chantier J (réception multi-lots, issue #30).

Scénario identique avant/après, sur une base TEMPORAIRE (jamais les données
réelles) :
  1. connexion au web ;
  2. écran commandes → ouverture de la réception de la commande envoyée ;
  3. import du CSV de réception avec DEUX lignes du même code ;
  4. bouton « + Ajouter un lot » (après uniquement — absent avant) ;
  5. validation (--valider) puis contrôle des lots dans la base temporaire ;
  6. écran stock (fournisseur affiché dans la liste) ;
  7. écran produits (fournisseur affiché dans le détail).

Prérequis : un serveur sur ADRESSE_SERVEUR (avec PHARMACIE_BASE temporaire),
un compte pharmacien (nom/mot de passe en arguments) et geckodriver.
Le scénario crée lui-même ses données via l'API (fournisseur, deux articles,
commande envoyée) avec le compte donné.

Usage : python scripts/capturer_reception.py <nom> <motdepasse> <prefixe_sortie> [--valider]
  ex.   python scripts/capturer_reception.py dr.test motdepasse123 captures/reception-avant
        python scripts/capturer_reception.py dr.test motdepasse123 captures/reception-apres --valider
"""
import base64
import os
import sqlite3
import subprocess
import sys
import tempfile
import time

import httpx

PORT = int(os.environ.get("GECKODRIVER_PORT", "4444"))
BASE = f"http://127.0.0.1:{PORT}"
ADRESSE_SERVEUR = os.environ.get("ADRESSE_SERVEUR", "http://127.0.0.1:8000")
CHEMIN_BASE = os.environ.get("PHARMACIE_BASE", "")
CLE_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"

CODE_PRODUIT_A = "CIP-J-A"
CODE_PRODUIT_B = "CIP-J-B"


def attendre(condition, description, essais=240, pause=0.5):
    """Réessaie jusqu'à ce que la condition (fonction) soit vraie."""
    for _ in range(essais):
        try:
            if condition():
                return
        except Exception:
            pass
        time.sleep(pause)
    raise AssertionError(f"Condition jamais remplie : {description}")


def geckodriver_pret() -> bool:
    try:
        return httpx.get(f"{BASE}/status", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


class Navigateur:
    """Pilotage direct de geckodriver (API WebDriver), comme capturer_sessions.py."""

    def __init__(self, session_id: str):
        self.session = session_id

    def executer(self, script: str, args=None) -> object:
        reponse = httpx.post(
            f"{BASE}/session/{self.session}/execute/sync",
            json={"script": script, "args": args or []},
            timeout=60,
        )
        reponse.raise_for_status()
        return reponse.json()["value"]

    def _element(self, selecteur: str) -> str:
        for _ in range(10):
            reponse = httpx.post(
                f"{BASE}/session/{self.session}/element",
                json={"using": "css selector", "value": selecteur},
                timeout=30,
            )
            if reponse.status_code == 200:
                return reponse.json()["value"][CLE_ELEMENT]
            if "no such element" not in reponse.text:
                reponse.raise_for_status()
            time.sleep(0.5)
        raise AssertionError(f"Élément introuvable : {selecteur}")

    def remplir(self, selecteur: str, texte: str) -> None:
        identifiant = self._element(selecteur)
        httpx.post(
            f"{BASE}/session/{self.session}/element/{identifiant}/clear", json={}, timeout=30
        ).raise_for_status()
        httpx.post(
            f"{BASE}/session/{self.session}/element/{identifiant}/value",
            json={"text": texte, "value": list(texte)},
            timeout=30,
        ).raise_for_status()

    def importer_fichier(self, selecteur: str, chemin: str) -> None:
        """Fournit un fichier à l'input type=file, puis lance l'import du CSV.

        Les événements synthétiques dispatchés depuis un script WebDriver ne
        remontent pas jusqu'au document (comportement Firefox) : on appelle
        donc directement la fonction d'import de la page, avec le même objet
        d'événement (target = l'input portant le fichier) que l'écouteur
        délégué lui passerait lors d'un vrai choix de fichier.
        """
        with open(chemin, encoding="utf-8") as fichier:
            contenu = fichier.read()
        self.executer(
            """
            const contenu = arguments[0];
            const fichier = new File([contenu], 'reception.csv', {type: 'text/csv'});
            const depot = new DataTransfer();
            depot.items.add(fichier);
            const champ = document.querySelector(arguments[1]);
            champ.files = depot.files;
            importerReceptionCsv({target: champ});
            """,
            [contenu, selecteur],
        )

    def cliquer(self, selecteur: str) -> None:
        identifiant = self._element(selecteur)
        httpx.post(
            f"{BASE}/session/{self.session}/element/{identifiant}/click", json={}, timeout=30
        ).raise_for_status()

    def url(self, adresse: str) -> None:
        reponse = httpx.post(
            f"{BASE}/session/{self.session}/url", json={"url": adresse}, timeout=60
        )
        reponse.raise_for_status()

    def taille(self, largeur: int, hauteur: int) -> None:
        httpx.post(
            f"{BASE}/session/{self.session}/window/rect",
            json={"width": largeur, "height": hauteur},
            timeout=30,
        ).raise_for_status()

    def capture(self, chemin: str) -> None:
        reponse = httpx.get(f"{BASE}/session/{self.session}/screenshot", timeout=60)
        reponse.raise_for_status()
        with open(chemin, "wb") as fichier:
            fichier.write(base64.b64decode(reponse.json()["value"]))
        print(f"Capture enregistrée : {chemin}")

    def fermer(self) -> None:
        try:
            httpx.delete(f"{BASE}/session/{self.session}", timeout=30)
        except httpx.HTTPError:
            pass


# --- Préparation des données (API, base temporaire) --------------------------

def creer_donnees(nom: str, mot_de_passe: str) -> tuple[str, dict, dict, int, str]:
    """Crée fournisseur, deux articles, une commande envoyée ; renvoie jeton +
    commande + chemin du CSV de réception à deux lots pour le produit A."""
    client = httpx.Client(base_url=ADRESSE_SERVEUR, timeout=30)
    r = client.post("/api/auth/connexion",
                    json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe})
    r.raise_for_status()
    jeton = r.json()["jeton"]
    entetes = {"Authorization": f"Bearer {jeton}"}

    # Idempotent : un relancement réutilise les données déjà créées.
    fournisseurs = client.get("/api/fournisseurs", headers=entetes).json()
    fournisseur = next((f for f in fournisseurs if f["nom"] == "Labo Central"), None)
    if fournisseur is None:
        fournisseur = client.post("/api/fournisseurs", headers=entetes,
                                  json={"nom": "Labo Central"}).json()

    def ajouter(code: str, nom_produit: str, prix: int) -> dict:
        existants = client.get("/api/medicaments", headers=entetes).json()
        produit = next((m for m in existants if m["code"] == code), None)
        if produit is not None:
            return produit
        r = client.post("/api/medicaments", headers=entetes, json={
            "code": code, "nom": nom_produit, "prix_achat_min": prix,
            "prix_vente_min": prix, "stock": 0, "seuil_alerte": 5,
            "fournisseur_id": fournisseur["id"],
        })
        r.raise_for_status()
        return r.json()

    produit_a = ajouter(CODE_PRODUIT_A, "Paracétamol J", 500)
    produit_b = ajouter(CODE_PRODUIT_B, "Amoxicilline J", 1200)

    r = client.post("/api/commandes", headers=entetes, json={
        "fournisseur_id": fournisseur["id"],
        "lignes": [
            {"medicament_id": produit_a["id"], "quantite": 100},
            {"medicament_id": produit_b["id"], "quantite": 20},
        ],
    })
    r.raise_for_status()
    commande = r.json()
    client.post(f"/api/commandes/{commande['id']}/statut", headers=entetes,
                json={"statut": "envoyee"}).raise_for_status()

    # CSV de réception : DEUX lignes du même code (deux lots pour un produit).
    csv_chemin = os.path.join(tempfile.gettempdir(), "reception-deux-lots.csv")
    with open(csv_chemin, "w", encoding="utf-8") as fichier:
        fichier.write("code;quantite;lot;peremption\n")
        fichier.write(f"{CODE_PRODUIT_A};60;LOT-A;2028-06-01\n")
        fichier.write(f"{CODE_PRODUIT_A};40;LOT-B;2028-09-01\n")
    return jeton, commande, produit_a, produit_b, csv_chemin


def lots_du_produit_a() -> dict:
    """Les lots du produit A lus directement dans la base temporaire (contrôle)."""
    if not CHEMIN_BASE:
        return {}
    conn = sqlite3.connect(CHEMIN_BASE)
    try:
        conn.row_factory = sqlite3.Row
        lignes = conn.execute(
            "SELECT l.numero_lot, l.quantite FROM lots l "
            "JOIN medicaments m ON m.id = l.medicament_id WHERE m.code = ?",
            (CODE_PRODUIT_A,),
        ).fetchall()
        return {l["numero_lot"]: l["quantite"] for l in lignes}
    finally:
        conn.close()


def main() -> int:
    nom, mot_de_passe, prefixe = sys.argv[1], sys.argv[2], sys.argv[3]
    valider = "--valider" in sys.argv[4:]
    jeton, commande, produit_a, produit_b, csv_chemin = creer_donnees(nom, mot_de_passe)

    if not geckodriver_pret():
        subprocess.Popen(
            ["geckodriver", "--port", str(PORT)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    navigateur = None
    try:
        attendre(geckodriver_pret, "geckodriver prêt", essais=240)
        reponse = httpx.post(
            f"{BASE}/session",
            json={"capabilities": {"alwaysMatch": {"moz:firefoxOptions": {"args": ["-headless"]}}}},
            timeout=120,
        )
        reponse.raise_for_status()
        navigateur = Navigateur(reponse.json()["value"]["sessionId"])
        navigateur.taille(1280, 900)

        # 1. Connexion au web.
        navigateur.url(ADRESSE_SERVEUR + "/")
        attendre(lambda: "joignable" in str(navigateur.executer(
            "const e = document.getElementById('etat-serveur'); return e ? e.textContent : '';"
        )), "le serveur est joignable")
        navigateur.remplir("#champ-nom", nom)
        navigateur.remplir("#champ-mot-de-passe", mot_de_passe)
        navigateur.cliquer('#formulaire-connexion button[type="submit"]')
        attendre(
            lambda: "cache" not in str(navigateur.executer(
                "return document.getElementById('vue-app').className;"
            )),
            "la connexion mène à l'application",
        )

        # 2. Écran commandes → réception de la commande envoyée.
        navigateur.cliquer('button[data-vue="commandes"]')
        attendre(
            lambda: bool(navigateur.executer(
                f"return document.querySelector('[data-receptionner-commande=\"{commande['id']}\"]');"
            )),
            "le bouton de réception de la commande apparaît",
        )
        navigateur.cliquer(f'[data-receptionner-commande="{commande["id"]}"]')
        attendre(
            lambda: bool(navigateur.executer("return document.getElementById('bouton-valider-reception');")),
            "le formulaire de réception s'ouvre",
        )
        navigateur.capture(f"{prefixe}-1-reception-formulaire.png")

        # 3. Import du CSV « deux lignes du même code ».
        navigateur.importer_fichier("#fichier-reception", csv_chemin)
        # Condition valable avant (une seule ligne : le dernier lot du CSV gagne)
        # et après (une ligne par lot du CSV) : un champ lot du premier produit
        # contient LOT-B, la deuxième ligne du fichier.
        attendre(
            lambda: bool(navigateur.executer(
                "const ligne = document.querySelector('[data-ligne-reception]');"
                "if (!ligne) return false;"
                "const champs = ligne.querySelectorAll('input.saisie-lot');"
                "return Array.from(champs).some((c) => c.value === 'LOT-B');"
            )),
            "l'import CSV remplit le lot LOT-B du premier produit",
        )
        time.sleep(0.8)  # laisse l'import se terminer avant la capture
        navigateur.capture(f"{prefixe}-2-reception-csv-deux-lots.png")

        # 4. Bouton « + Ajouter un lot » (après uniquement : absent avant).
        if navigateur.executer("return document.querySelector('[data-ajouter-lot]');"):
            navigateur.cliquer('[data-ajouter-lot="' + str(produit_a["id"]) + '"]')
            navigateur.executer(
                """
                const lignes = document.querySelectorAll('[data-ligne-reception]');
                const ligne = Array.from(lignes).find(
                    (l) => l.dataset.medicament === arguments[0]);
                const lots = ligne.querySelectorAll('[data-lot-reception]');
                const dernier = lots[lots.length - 1];
                dernier.querySelector('[data-quantite-reception]').value = '5';
                dernier.querySelector('[data-champ-lot-reception]').value = 'LOT-C';
                dernier.querySelector('[data-peremption-reception]').value = '2028-12-01';
                // Les événements synthétiques ne remontent pas jusqu'au document
                // (Firefox headless) : on appelle le recalcul qu'un vrai clavier
                // déclencherait via l'écouteur d'« input ».
                majTotalReception(ligne);
                """,
                [str(produit_a["id"])],
            )
            # Le total (105) diffère du commandé (100) : l'avertissement ⚠ doit
            # être affiché, sans bloquer.
            avertissement = navigateur.executer(
                """
                const lignes = document.querySelectorAll('[data-ligne-reception]');
                const ligne = Array.from(lignes).find(
                    (l) => l.dataset.medicament === arguments[0]);
                return ligne.querySelector('[data-total-reception]').textContent;
                """,
                [str(produit_a["id"])],
            )
            assert "105" in str(avertissement) and "⚠" in str(avertissement), avertissement
            print(f"Total comparé au commandé : {avertissement}")
            navigateur.capture(f"{prefixe}-3-reception-lot-supplementaire.png")
        else:
            print("Bouton « + Ajouter un lot » absent (version avant) : capture sautée.")

        # 5. Validation de la réception (après seulement : le formulaire multi-lots).
        if valider:
            # Renseigne aussi le lot du second article (péremption obligatoire).
            navigateur.executer(
                """
                const lignes = document.querySelectorAll('[data-ligne-reception]');
                const ligne = Array.from(lignes).find(
                    (l) => l.dataset.medicament === arguments[0]);
                ligne.querySelector('[data-champ-lot-reception]').value = 'LOT-B2';
                ligne.querySelector('[data-peremption-reception]').value = '2028-10-01';
                """,
                [str(produit_b["id"])],
            )
            navigateur.cliquer("#bouton-valider-reception")
            attendre(
                lambda: not navigateur.executer(
                    "return document.getElementById('reception-commande').innerHTML.trim();"
                ),
                "le formulaire de réception se ferme après validation",
            )
            commande_api = httpx.get(
                f"{ADRESSE_SERVEUR}/api/commandes/{commande['id']}",
                headers={"Authorization": f"Bearer {jeton}"},
                timeout=30,
            ).json()
            assert commande_api["statut"] == "recue", commande_api
            print("Réception validée → commande « recue » ✓")
            print(f"Lots du produit A dans la base temporaire : {lots_du_produit_a()}")

        # 6. Écran stock (fournisseur affiché dans la liste).
        navigateur.cliquer('button[data-vue="stock"]')
        attendre(
            lambda: len(navigateur.executer(
                "return document.querySelectorAll('#liste-stock li');"
            ) or []) >= 2,
            "la liste de stock contient les deux articles",
        )
        navigateur.capture(f"{prefixe}-4-liste-stock-fournisseur.png")

        # 7. Écran produits (fournisseur affiché dans le détail).
        navigateur.cliquer('button[data-vue="produits"]')
        attendre(
            lambda: len(navigateur.executer(
                "return document.querySelectorAll('#liste-produits li');"
            ) or []) >= 2,
            "la liste des produits contient les deux articles",
        )
        navigateur.capture(f"{prefixe}-5-liste-produits-fournisseur.png")

        print("Scénario terminé.")
        return 0
    finally:
        if navigateur is not None:
            navigateur.fermer()


if __name__ == "__main__":
    sys.exit(main())
