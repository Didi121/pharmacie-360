#!/usr/bin/env python3
"""Capture avant/après du chantier F (registre des stupéfiants, issue #16).

Scénario identique avant/après, sur une base TEMPORAIRE (jamais les données
réelles) :
  1. connexion au web ;
  2. un stupéfiant (liste = stupéfiants) est ajouté au panier ;
  3. écran caisse → clic « Encaisser » :
     — avant : la vente part sans grille (toast « Vente enregistrée ») ;
     — après : la grille officielle s'ouvre, on la remplit et on valide ;
  4. écran produits (le champ « Classification réglementaire » n'existe
     qu'après) ;
  5. consultation du registre (vue « Registre » — après uniquement).

Prérequis : un serveur sur ADRESSE_SERVEUR (avec PHARMACIE_BASE temporaire),
un compte pharmacien (nom/mot de passe en arguments) et geckodriver.
Le scénario crée lui-même son stupéfiant via l'API avec le compte donné.

Usage : python scripts/capturer_registre.py <nom> <motdepasse> <prefixe_sortie>
  ex.   python scripts/capturer_registre.py dr.test motdepasse123 captures/registre-avant
        python scripts/capturer_registre.py dr.test motdepasse123 captures/registre-apres
"""
import base64
import os
import subprocess
import sys
import time

import httpx

PORT = int(os.environ.get("GECKODRIVER_PORT", "4444"))
BASE = f"http://127.0.0.1:{PORT}"
ADRESSE_SERVEUR = os.environ.get("ADRESSE_SERVEUR", "http://127.0.0.1:8000")
CLE_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"

CODE_PRODUIT = "CIP-F-TRA"
CHAMPS_GRILLE = {
    "#ord-date-prescription": "2026-10-28",
    "#ord-numero": "ORD-2026-0187",
    "#ord-prescripteur-nom": "Dr Akakpo",
    "#ord-prescripteur-numero": "0587-B",
    "#ord-prescripteur-contact": "+229 97 00 11 22",
    "#ord-prescripteur-qualite": "Médecin généraliste",
    "#ord-formation": "CNHU-HKM de Cotonou",
    "#ord-patient": "Mme Soglo — +229 96 00 33 44",
}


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


def creer_produit_controle(nom: str, mot_de_passe: str) -> tuple[str, dict]:
    """Le compte et le stupéfiant de démonstration (via l'API, base temporaire)."""
    client = httpx.Client(base_url=ADRESSE_SERVEUR, timeout=30)
    r = client.post(
        "/api/auth/connexion",
        json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe},
    )
    r.raise_for_status()
    jeton = r.json()["jeton"]
    entetes = {"Authorization": f"Bearer {jeton}"}
    existants = client.get("/api/medicaments", headers=entetes).json()
    produit = next((m for m in existants if m["code"] == CODE_PRODUIT), None)
    if produit is None:
        # `controle` est ignoré après le chantier F (le modèle est la liste) et
        # suffisait avant : le même appel convient aux deux versions.
        r = client.post("/api/medicaments", headers=entetes, json={
            "code": CODE_PRODUIT, "nom": "Tramadol 50 mg", "dosage": "50 mg",
            "forme": "gélule", "prix_achat_min": 250, "prix_vente_min": 500,
            "stock": 20, "seuil_alerte": 5, "controle": True, "liste": "stupéfiants",
        })
        r.raise_for_status()
        produit = r.json()
    return jeton, produit


def main() -> int:
    nom, mot_de_passe, prefixe = sys.argv[1], sys.argv[2], sys.argv[3]
    jeton, produit = creer_produit_controle(nom, mot_de_passe)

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

        # 2. Produit contrôlé ajouté au panier depuis l'écran stock.
        navigateur.cliquer('button[data-vue="stock"]')
        attendre(
            lambda: bool(navigateur.executer(
                f"return document.querySelector('[data-ajouter=\"{produit['id']}\"]');"
            )),
            "le bouton d'ajout au panier du produit apparaît",
        )
        navigateur.cliquer(f'[data-ajouter="{produit["id"]}"]')

        # 3. Écran caisse : panier prêt, avant l'encaissement.
        navigateur.cliquer('button[data-vue="caisse"]')
        attendre(
            lambda: str(navigateur.executer(
                "return document.getElementById('total-panier').textContent;"
            )) != "Total : 0",
            "le panier contient le produit contrôlé",
        )
        navigateur.capture(f"{prefixe}-1-caisse-panier-controle.png")

        # 4. Clic « Encaisser » : avant, la vente part sans grille ; après,
        #    la grille officielle s'ouvre.
        navigateur.cliquer("#bouton-encaisser")
        time.sleep(1.2)
        if navigateur.executer("return document.getElementById('dialog-ordonnance');"):
            attendre(
                lambda: bool(navigateur.executer(
                    "return document.getElementById('dialog-ordonnance').open;"
                )),
                "la grille officielle s'ouvre",
            )
            navigateur.capture(f"{prefixe}-2-encaisser-grille-vide.png")
            for selecteur, texte in CHAMPS_GRILLE.items():
                navigateur.remplir(selecteur, texte)
            navigateur.capture(f"{prefixe}-3-grille-remplie.png")
            navigateur.cliquer("#bouton-valider-ordonnance")
            attendre(
                lambda: not navigateur.executer(
                    "const d = document.getElementById('dialog-ordonnance');"
                    "return d ? d.open : false;"
                ),
                "la grille se ferme après validation",
            )
            # Contrôle : la ligne de registre existe (via l'API, base temporaire).
            r = httpx.get(
                f"{ADRESSE_SERVEUR}/api/registre-controles",
                headers={"Authorization": f"Bearer {jeton}"},
                timeout=30,
            )
            r.raise_for_status()
            lignes = r.json()
            assert lignes, "aucune ligne de registre après la vente contrôlée"
            ligne = lignes[0]
            print(
                f"Registre : ligne n°{ligne['numero_registre']} — "
                f"{ligne['specialite']}, liste {ligne['liste']}, "
                f"{ligne['quantite']} × {ligne['prix_unitaire_min']} FCFA, "
                f"lot {ligne['numero_lot']} (péremption {ligne['date_peremption']}), "
                f"auteur {ligne['auteur_nom']}."
            )
        else:
            # Avant le chantier F : aucune grille, la vente est déjà partie.
            attendre(
                lambda: "Vente enregistrée" in str(navigateur.executer(
                    "const t = document.getElementById('toast'); return t ? t.textContent : '';"
                )),
                "la vente s'enregistre sans grille (version avant)",
            )
            navigateur.capture(f"{prefixe}-2-encaisser-sans-grille.png")
            print("Grille absente (version avant) : la vente est partie sans ordonnance.")

        # 5. Écran produits : le champ « Liste » n'existe qu'après.
        navigateur.cliquer('button[data-vue="produits"]')
        attendre(
            lambda: len(navigateur.executer(
                "return document.querySelectorAll('#liste-produits li');"
            ) or []) >= 1,
            "la liste des produits s'affiche",
        )
        navigateur.executer(
            "document.querySelector(arguments[0]).click();",
            [f'[data-editer-produit="{produit["id"]}"]'],
        )
        attendre(
            lambda: bool(navigateur.executer(
                "return document.getElementById('p-liste') || document.getElementById('p-controle');"
            )),
            "le formulaire produit s'affiche",
        )
        navigateur.capture(f"{prefixe}-4-produit-formulaire-liste.png")

        # 6. Consultation du registre (vue « Registre » — après uniquement).
        if navigateur.executer("return document.querySelector('button[data-vue=\"registre\"]:not(.cache)');"):
            navigateur.cliquer('button[data-vue="registre"]')
            attendre(
                lambda: len(navigateur.executer(
                    "return document.querySelectorAll('#liste-registre li');"
                ) or []) >= 1,
                "la consultation du registre affiche la ligne",
            )
            navigateur.capture(f"{prefixe}-5-registre-consultation.png")
        else:
            print("Vue « Registre » absente (version avant) : capture sautée.")

        print("Scénario terminé.")
        return 0
    finally:
        if navigateur is not None:
            navigateur.fermer()


if __name__ == "__main__":
    sys.exit(main())
