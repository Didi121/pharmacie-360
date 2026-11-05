#!/usr/bin/env python3
"""Capture avant/après du chantier K (prix d'achat, prix public, AIB — issue #33).

Scénario identique avant/après, sur une base TEMPORAIRE (jamais les données
réelles) :
  1. connexion au web ;
  2. écran Entrées : la ligne d'un article (avant : quantité/lot/péremption ;
     après : + prix d'achat, prix public, montant HT selon la permission) ;
  3. entrée validée avec achat 1000 et HT 10 000 (après : la notification
     affiche HT/TVA/AIB/TTC ; avant : simple notification d'entrée) ;
  4. écran Commandes → formulaire de réception (avant/après) ;
  5. écran Fournisseurs : indicateur « IFU actif » et taux d'AIB affichés ;
  6. --valider : réception avec achat 1000, PP 1500, HT 21 902 → notification
     avec AIB 219 (1 %) puis contrôle des lots et de la facture fournisseur
     dans la base temporaire.

Prérequis : un serveur sur ADRESSE_SERVEUR (avec PHARMACIE_BASE temporaire),
un compte pharmacien (nom/mot de passe en arguments) et geckodriver.
Le scénario crée lui-même ses données via l'API.

Usage : python scripts/capturer_prix_aib.py <nom> <motdepasse> <prefixe_sortie> [--valider]
  ex.   python scripts/capturer_prix_aib.py dr.test motdepasse123 captures/prix-aib-avant
        python scripts/capturer_prix_aib.py dr.test motdepasse123 captures/prix-aib-apres --valider
"""
import base64
import os
import sqlite3
import subprocess
import sys
import time

import httpx

PORT = int(os.environ.get("GECKODRIVER_PORT", "4444"))
BASE = f"http://127.0.0.1:{PORT}"
ADRESSE_SERVEUR = os.environ.get("ADRESSE_SERVEUR", "http://127.0.0.1:8000")
CHEMIN_BASE = os.environ.get("PHARMACIE_BASE", "")
CLE_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"

CODE_PRODUIT = "CIP-K-CAP"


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
    """Pilotage direct de geckodriver (API WebDriver), comme capturer_reception.py."""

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

def creer_donnees(nom: str, mot_de_passe: str) -> tuple[str, dict, dict, int]:
    """Crée le fournisseur (IFU actif), l'article et une commande envoyée ;
    renvoie (jeton, fournisseur, produit, commande_id)."""
    client = httpx.Client(base_url=ADRESSE_SERVEUR, timeout=30)
    r = client.post("/api/auth/connexion",
                    json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe})
    r.raise_for_status()
    jeton = r.json()["jeton"]
    entetes = {"Authorization": f"Bearer {jeton}"}

    fournisseurs = client.get("/api/fournisseurs", headers=entetes).json()
    fournisseur = next((f for f in fournisseurs if f["nom"] == "Labo K"), None)
    if fournisseur is None:
        fournisseur = client.post("/api/fournisseurs", headers=entetes,
                                  json={"nom": "Labo K", "ifu_actif": True}).json()

    existants = client.get("/api/medicaments", headers=entetes).json()
    produit = next((m for m in existants if m["code"] == CODE_PRODUIT), None)
    if produit is None:
        r = client.post("/api/medicaments", headers=entetes, json={
            "code": CODE_PRODUIT, "nom": "Paracétamol K", "prix_achat_min": 150,
            "prix_vente_min": 300, "stock": 0, "seuil_alerte": 5,
            "fournisseur_id": fournisseur["id"],
        })
        r.raise_for_status()
        produit = r.json()

    commandes = client.get("/api/commandes", headers=entetes).json()
    commande = next(
        (c for c in commandes if c["statut"] == "envoyee"), None
    )
    if commande is None:
        r = client.post("/api/commandes", headers=entetes, json={
            "fournisseur_id": fournisseur["id"],
            "lignes": [{"medicament_id": produit["id"], "quantite": 12}],
        })
        r.raise_for_status()
        commande = r.json()
        client.post(f"/api/commandes/{commande['id']}/statut", headers=entetes,
                    json={"statut": "envoyee"}).raise_for_status()
    return jeton, fournisseur, produit, commande["id"]


def controle_base() -> dict:
    """Lots, prix du produit et facture fournisseur lus dans la base temporaire."""
    if not CHEMIN_BASE:
        return {}
    conn = sqlite3.connect(CHEMIN_BASE)
    try:
        conn.row_factory = sqlite3.Row
        produit = conn.execute(
            "SELECT prix_achat_min, prix_vente_min FROM medicaments WHERE code = ?",
            (CODE_PRODUIT,),
        ).fetchone()
        lots = [
            {"lot": l["numero_lot"], "quantite": l["quantite"],
             "prix_achat_min": l["prix_achat_min"]}
            for l in conn.execute(
                "SELECT l.numero_lot, l.quantite, l.prix_achat_min FROM lots l "
                "JOIN medicaments m ON m.id = l.medicament_id WHERE m.code = ?",
                (CODE_PRODUIT,),
            )
        ]
        factures = [
            dict(f) for f in conn.execute(
                "SELECT montant_ht_min, tva_min, aib_min, ttc_min "
                "FROM factures_fournisseurs ORDER BY id DESC LIMIT 3"
            )
        ]
        return {
            "produit": dict(produit) if produit else None,
            "lots": lots,
            "factures": factures,
        }
    finally:
        conn.close()


def main() -> int:
    nom, mot_de_passe, prefixe = sys.argv[1], sys.argv[2], sys.argv[3]
    valider = "--valider" in sys.argv[4:]
    jeton, fournisseur, produit, commande_id = creer_donnees(nom, mot_de_passe)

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

        # 2. Écran Entrées : la ligne de saisie de l'article.
        navigateur.cliquer('button[data-vue="entrees"]')
        attendre(
            lambda: bool(navigateur.executer(
                f"return document.querySelector('[data-entrer=\"{produit['id']}\"]');"
            )),
            "la ligne d'entrée de l'article apparaît",
        )
        time.sleep(0.6)
        navigateur.capture(f"{prefixe}-1-entrees-ligne-prix.png")

        # 3. Entrée avec prix (après seulement : champs achat/PP/HT présents).
        navigateur.remplir(
            f'[data-quantite-entree="{produit["id"]}"]', "10"
        )
        navigateur.remplir(
            f'[data-lot-entree="{produit["id"]}"]', "LOT-K-CAP"
        )
        navigateur.remplir(
            f'[data-peremption-entree="{produit["id"]}"]', "2028-06-01"
        )
        achat_present = bool(navigateur.executer(
            f"return document.querySelector('[data-achat-entree=\"{produit['id']}\"]');"
        ))
        if achat_present:
            navigateur.remplir(
                f'[data-achat-entree="{produit["id"]}"]', "1000"
            )
            navigateur.remplir(
                f'[data-ht-entree="{produit["id"]}"]', "10000"
            )
            # Le PP est laissé VIDE volontairement : le serveur doit calculer
            # achat × 1,31 (1310).
        navigateur.cliquer(f'[data-entrer="{produit["id"]}"]')
        attendre(
            lambda: bool(navigateur.executer(
                "return document.getElementById('toast').textContent.includes('Entrée de stock');"
            )),
            "la notification d'entrée apparaît",
        )
        time.sleep(0.6)
        navigateur.capture(f"{prefixe}-2-entree-notification.png")
        print(f"Notification : {navigateur.executer('return document.getElementById(\"toast\").textContent;')}")

        # 4. Écran Commandes → formulaire de réception.
        navigateur.cliquer('button[data-vue="commandes"]')
        attendre(
            lambda: bool(navigateur.executer(
                f"return document.querySelector('[data-receptionner-commande=\"{commande_id}\"]');"
            )),
            "le bouton de réception de la commande apparaît",
        )
        navigateur.cliquer(f'[data-receptionner-commande="{commande_id}"]')
        attendre(
            lambda: bool(navigateur.executer("return document.getElementById('bouton-valider-reception');")),
            "le formulaire de réception s'ouvre",
        )
        time.sleep(0.6)
        navigateur.capture(f"{prefixe}-3-reception-formulaire-prix.png")

        # 5. Écran Fournisseurs : indicateur IFU + taux d'AIB.
        navigateur.cliquer('button[data-vue="fournisseurs"]')
        attendre(
            lambda: bool(navigateur.executer(
                "return document.querySelectorAll('#liste-fournisseurs li').length >= 1;"
            )),
            "la liste des fournisseurs s'affiche",
        )
        time.sleep(0.6)
        navigateur.capture(f"{prefixe}-4-fournisseurs-ifu.png")

        # 6. Validation de la réception avec prix (après seulement).
        if valider:
            navigateur.cliquer('button[data-vue="commandes"]')
            attendre(
                lambda: bool(navigateur.executer(
                    f"return document.querySelector('[data-receptionner-commande=\"{commande_id}\"]');"
                )),
                "le bouton de réception réapparaît",
            )
            navigateur.cliquer(f'[data-receptionner-commande="{commande_id}"]')
            attendre(
                lambda: bool(navigateur.executer("return document.getElementById('bouton-valider-reception');")),
                "le formulaire de réception se rouvre",
            )
            # Un lot : quantité, lot, péremption + achat 1000, PP 1500, HT 21902.
            navigateur.remplir("[data-quantite-reception]", "12")
            navigateur.remplir("[data-champ-lot-reception]", "LOT-K-REC")
            navigateur.remplir("[data-peremption-reception]", "2028-09-01")
            achat_rec = bool(navigateur.executer(
                "return document.querySelector('[data-achat-reception]');"
            ))
            if achat_rec:
                navigateur.remplir("[data-achat-reception]", "1000")
                navigateur.remplir("[data-ht-reception]", "21902")
            navigateur.remplir("[data-pp-reception]", "1500")
            navigateur.cliquer("#bouton-valider-reception")
            attendre(
                lambda: not navigateur.executer(
                    "return document.getElementById('reception-commande').innerHTML.trim();"
                ),
                "le formulaire de réception se ferme après validation",
            )
            time.sleep(0.6)
            navigateur.capture(f"{prefixe}-5-reception-notification.png")
            print(f"Notification réception : {navigateur.executer('return document.getElementById(\"toast\").textContent;')}")
            controle = controle_base()
            print(f"Contrôle base temporaire : {controle}")
            if achat_rec:
                # Après : AIB 219 (1 % de 21 902), produit à 1000/1500, lot à 1000.
                assert controle["factures"][0]["aib_min"] == 219, controle
                assert controle["produit"]["prix_achat_min"] == 1000, controle
                assert controle["produit"]["prix_vente_min"] == 1500, controle
                lot = next(l for l in controle["lots"] if l["lot"] == "LOT-K-REC")
                assert lot["prix_achat_min"] == 1000, controle

        print("Scénario terminé.")
        return 0
    finally:
        if navigateur is not None:
            navigateur.fermer()


if __name__ == "__main__":
    sys.exit(main())
