#!/usr/bin/env python3
"""Capture avant/après du chantier O (formulaires réception/entrées aérés — issue #42).

Scénario identique avant/après, sur une base TEMPORAIRE (jamais les données
réelles) :
  1. connexion au web ;
  2. écran Entrées : la ligne de saisie de l'article — mobile (360 px) et
     bureau (1280 px) ;
  3. écran Commandes → formulaire de réception, avec un deuxième lot ajouté
     par « + Ajouter un lot » (quantité 5 → total ⚠ 17/12) — mobile et bureau ;
  4. contrôle anti-débordement : à 360 px, aucun défilement horizontal
     (document.scrollWidth <= largeur de la fenêtre).

Prérequis : un serveur sur ADRESSE_SERVEUR (avec PHARMACIE_BASE temporaire),
un compte pharmacien (nom/mot de passe en arguments) et geckodriver.
Le scénario crée lui-même ses données via l'API.

Note technique (JOURNAL-PROJET) : dans Firefox headless, `execute/sync` est
intermittent après un changement de vue. Les attentes passent donc par la
recherche d'élément NATIVE (element) — fiable — et les lectures JS restent
rares et patientes. Autre limite de Firefox headless : 500 px de largeur de
fenêtre minimale. Le mobile est donc capturé dans un iframe de 360 px
(page-outil temporaire `serveur/web/mobile-360.html`, créée puis supprimée par
ce script) et seule l'image de l'iframe est enregistrée.

Usage : python scripts/capturer_chantier_o.py <nom> <motdepasse> <prefixe_sortie> [--mobile-seul]
  ex.   python scripts/capturer_chantier_o.py dr.test motdepasse123 captures/chantier-o-avant
        python scripts/capturer_chantier_o.py dr.test motdepasse123 captures/chantier-o-apres
  --mobile-seul : uniquement les captures mobiles (reprise après une capture bureau).
"""
import base64
import os
import pathlib
import subprocess
import sys
import time

import httpx

PORT = int(os.environ.get("GECKODRIVER_PORT", "4444"))
BASE = f"http://127.0.0.1:{PORT}"
ADRESSE_SERVEUR = os.environ.get("ADRESSE_SERVEUR", "http://127.0.0.1:8000")
CLE_ELEMENT = "element-6066-11e4-a52e-4f735466cecf"

CODE_PRODUIT = "CIP-O-CAP"

# Page OUTIL (créée puis supprimée par ce script, jamais livrée) : Firefox
# headless impose 500 px de largeur minimale de fenêtre ; l'application est
# chargée dans un iframe de 360 px et seule l'image de l'iframe est capturée.
PAGE_CADRE_MOBILE = pathlib.Path(__file__).resolve().parent.parent / "serveur" / "web" / "mobile-360.html"
CONTENU_PAGE_CADRE_MOBILE = """<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <title>Capture mobile 360 px — chantier O</title>
  <style>
    html, body { margin: 0; padding: 0; background: #ffffff; }
    iframe { display: block; width: 360px; height: 800px; border: 0; }
  </style>
</head>
<body>
  <iframe src="/index.html" title="application"></iframe>
</body>
</html>
"""


def creer_page_cadre_mobile() -> None:
    """Sert la page-outil du cadre mobile (idempotent, écrasée à chaque passage)."""
    PAGE_CADRE_MOBILE.write_text(CONTENU_PAGE_CADRE_MOBILE, encoding="utf-8")


def supprimer_page_cadre_mobile() -> None:
    """Retire la page-outil : aucun fichier parasite dans le client web livré."""
    try:
        PAGE_CADRE_MOBILE.unlink()
    except FileNotFoundError:
        pass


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
    """Pilotage direct de geckodriver (API WebDriver), comme capturer_prix_aib.py."""

    def __init__(self, session_id: str):
        self.session = session_id

    def executer(self, script: str, args=None) -> object:
        # Lecture JS : rare et patiente (le moteur headless peut mettre
        # plusieurs dizaines de secondes à répondre après un changement de vue).
        reponse = httpx.post(
            f"{BASE}/session/{self.session}/execute/sync",
            json={"script": script, "args": args or []},
            timeout=180,
        )
        reponse.raise_for_status()
        return reponse.json()["value"]

    def _element(self, selecteur: str, essais: int = 40) -> str:
        for _ in range(essais):
            reponse = httpx.post(
                f"{BASE}/session/{self.session}/element",
                json={"using": "css selector", "value": selecteur},
                timeout=30,
            )
            if reponse.status_code == 200:
                return reponse.json()["value"][CLE_ELEMENT]
            if "no such element" not in reponse.text:
                reponse.raise_for_status()
            time.sleep(1.0)
        raise AssertionError(f"Élément introuvable : {selecteur}")

    def attendre_element(self, selecteur: str, description: str, essais: int = 60, pause: float = 1.0) -> str:
        """Attend un élément par recherche NATIVE (fiable en headless)."""
        for _ in range(essais):
            reponse = httpx.post(
                f"{BASE}/session/{self.session}/element",
                json={"using": "css selector", "value": selecteur},
                timeout=30,
            )
            if reponse.status_code == 200:
                return reponse.json()["value"][CLE_ELEMENT]
            if "no such element" not in reponse.text:
                reponse.raise_for_status()
            time.sleep(pause)
        raise AssertionError(f"Élément jamais apparu : {description} ({selecteur})")

    def attendre_disparition(self, selecteur: str, description: str, essais: int = 30, pause: float = 1.0) -> None:
        """Attend qu'un élément disparaisse (recherche NATIVE)."""
        for _ in range(essais):
            reponse = httpx.post(
                f"{BASE}/session/{self.session}/element",
                json={"using": "css selector", "value": selecteur},
                timeout=30,
            )
            if reponse.status_code == 404:
                return
            time.sleep(pause)
        raise AssertionError(f"Élément toujours présent : {description} ({selecteur})")

    def attendre_texte(self, selecteur: str, fragment: str, description: str, essais: int = 40, pause: float = 1.0) -> None:
        """Attend qu'un texte apparaisse dans un élément (lecture JS patiente)."""
        for _ in range(essais):
            contenu = str(self.executer(
                f"const e = document.querySelector({selecteur!r}); return e ? e.textContent : '';"
            ))
            if fragment in contenu:
                return
            time.sleep(pause)
        raise AssertionError(f"Texte jamais apparu : {description} ({selecteur})")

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
        # Le rafraîchissement automatique (10 s) peut remplacer l'élément entre
        # la recherche et le clic (400 « stale element »), et la barre de
        # navigation fixe peut masquer un bouton en bas d'écran (400 « element
        # click intercepted »). On re-recherche, on recentre l'élément dans la
        # fenêtre, puis on retente — comme un vrai utilisateur qui reclique.
        for _ in range(3):
            identifiant = self._element(selecteur)
            reponse = httpx.post(
                f"{BASE}/session/{self.session}/element/{identifiant}/click", json={}, timeout=30
            )
            if reponse.status_code == 200:
                return
            corps = reponse.json().get("value", {})
            if not isinstance(corps, dict) or corps.get("error") != "element click intercepted":
                reponse.raise_for_status()
            # Recentrer l'élément au milieu de la fenêtre puis retenter.
            self.executer(
                f"document.querySelector({selecteur!r}).scrollIntoView({{block: 'center'}});"
            )
            time.sleep(0.5)
        raise AssertionError(f"Impossible de cliquer (élément masqué ou remplacé) : {selecteur}")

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

    def changer_cadre(self, identifiant_element: str | None = None) -> None:
        """Bascule dans un iframe (identifiant d'élément WebDriver) ou revient
        au document parent (identifiant_element = None)."""
        corps = {"id": None}
        if identifiant_element is not None:
            corps["id"] = {CLE_ELEMENT: identifiant_element}
        httpx.post(
            f"{BASE}/session/{self.session}/frame", json=corps, timeout=30
        ).raise_for_status()

    def capture(self, chemin: str) -> None:
        reponse = httpx.get(f"{BASE}/session/{self.session}/screenshot", timeout=60)
        reponse.raise_for_status()
        with open(chemin, "wb") as fichier:
            fichier.write(base64.b64decode(reponse.json()["value"]))
        print(f"Capture enregistrée : {chemin}")

    def capture_element(self, identifiant_element: str, chemin: str) -> None:
        """Capture d'un seul élément (l'iframe mobile de 360 px), sans le reste
        de la fenêtre — Firefox headless impose 500 px de largeur minimale. On
        doit donc être dans le contexte PARENT pour capturer l'élément iframe."""
        reponse = httpx.get(
            f"{BASE}/session/{self.session}/element/{identifiant_element}/screenshot",
            timeout=60,
        )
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
    """Crée le fournisseur, l'article et une commande envoyée ;
    renvoie (jeton, fournisseur, produit, commande_id)."""
    client = httpx.Client(base_url=ADRESSE_SERVEUR, timeout=30)
    r = client.post("/api/auth/connexion",
                    json={"nom_utilisateur": nom, "mot_de_passe": mot_de_passe})
    r.raise_for_status()
    jeton = r.json()["jeton"]
    entetes = {"Authorization": f"Bearer {jeton}"}

    fournisseurs = client.get("/api/fournisseurs", headers=entetes).json()
    fournisseur = next((f for f in fournisseurs if f["nom"] == "Labo O"), None)
    if fournisseur is None:
        fournisseur = client.post("/api/fournisseurs", headers=entetes,
                                  json={"nom": "Labo O", "ifu_actif": True}).json()

    existants = client.get("/api/medicaments", headers=entetes).json()
    produit = next((m for m in existants if m["code"] == CODE_PRODUIT), None)
    if produit is None:
        r = client.post("/api/medicaments", headers=entetes, json={
            "code": CODE_PRODUIT, "nom": "Paracétamol O", "prix_achat_min": 150,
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


def verifier_absence_debordement(navigateur: Navigateur) -> None:
    """WEB-06 : signale un défilement horizontal à 360 px (avertissement, pas
    bloquant : l'état « avant » peut déborder, c'est ce que le chantier corrige)."""
    largeur = navigateur.executer(
        "return Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) <= window.innerWidth + 1;"
    )
    if not largeur:
        debordement = navigateur.executer(
            "return document.documentElement.scrollWidth + ' px pour une fenêtre de ' + window.innerWidth + ' px';"
        )
        print(f"Avertissement — débordement horizontal à 360 px : {debordement}")
    else:
        print("Mise en page à 360 px : aucun défilement horizontal ✓")


def remplir_connexion(navigateur: Navigateur, nom: str, mot_de_passe: str) -> None:
    """Remplit le formulaire de connexion et attend l'application (contexte
    courant : fenêtre ou iframe). La page doit déjà être chargée."""
    navigateur.attendre_element("#champ-nom", "le formulaire de connexion", essais=60)
    navigateur.remplir("#champ-nom", nom)
    navigateur.remplir("#champ-mot-de-passe", mot_de_passe)
    navigateur.cliquer('#formulaire-connexion button[type="submit"]')
    # Après la connexion, l'application se dévoile : l'écran connexion disparaît.
    attendre(
        lambda: "cache" in str(navigateur.executer(
            "return document.getElementById('vue-connexion').className;"
        )),
        "la connexion mène à l'application",
        essais=60,
    )
    time.sleep(2)


def connexion(navigateur: Navigateur, nom: str, mot_de_passe: str) -> None:
    """Charge la page de l'application puis se connecte (fenêtre)."""
    navigateur.url(ADRESSE_SERVEUR + "/")
    remplir_connexion(navigateur, nom, mot_de_passe)


def assurer_connexion(navigateur: Navigateur, nom: str, mot_de_passe: str) -> None:
    """Connecte l'application si elle ne l'est pas déjà (dans l'iframe mobile,
    le jeton de session de l'onglet est partagé : elle démarre connectée)."""
    classe = str(navigateur.executer(
        "return document.getElementById('vue-connexion').className;"
    ))
    if "cache" not in classe:
        remplir_connexion(navigateur, nom, mot_de_passe)


def ouvrir_entrees(navigateur: Navigateur, produit: dict) -> None:
    """Écran Entrées : attend la ligne de saisie de l'article."""
    navigateur.cliquer('button[data-vue="entrees"]')
    navigateur.attendre_element(
        f'[data-entrer="{produit["id"]}"]', "la ligne d'entrée de l'article", essais=60
    )
    time.sleep(2)


def ouvrir_reception_deux_lots(navigateur: Navigateur, produit: dict, commande_id: int) -> None:
    """Écran Commandes → réception, avec un 2e lot (quantité 5 → total ⚠ 17/12)."""
    navigateur.cliquer('button[data-vue="commandes"]')
    navigateur.attendre_element(
        f'[data-receptionner-commande="{commande_id}"]', "le bouton de réception de la commande", essais=60
    )
    time.sleep(2)
    navigateur.cliquer(f'[data-receptionner-commande="{commande_id}"]')
    navigateur.attendre_element("#bouton-valider-reception", "le formulaire de réception", essais=60)
    time.sleep(2)
    # « + Ajouter un lot » : le clic peut tomber sur un bouton remplacé par
    # le rafraîchissement automatique (10 s) — on reclique tant que le
    # deuxième bloc de lot n'apparaît pas.
    for tentative in range(5):
        navigateur.cliquer(f'[data-ajouter-lot="{produit["id"]}"]')
        try:
            navigateur.attendre_element(
                f'[data-ligne-reception][data-medicament="{produit["id"]}"] [data-lot-reception] + [data-lot-reception]',
                "le deuxième lot est ajouté",
                essais=20,
            )
            break
        except AssertionError:
            if tentative == 4:
                raise
    # Deuxième lot : quantité 5 → total reçu 17 / commandé 12 (⚠).
    navigateur.remplir(
        f'[data-ligne-reception][data-medicament="{produit["id"]}"] [data-lot-reception] + [data-lot-reception] [data-quantite-reception]', "5"
    )
    time.sleep(1)


def main() -> int:
    nom, mot_de_passe, prefixe = sys.argv[1], sys.argv[2], sys.argv[3]
    mobile_seul = "--mobile-seul" in sys.argv[4:]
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

        if not mobile_seul:
            # --- Bureau (1280 px) ---
            connexion(navigateur, nom, mot_de_passe)
            ouvrir_entrees(navigateur, produit)
            navigateur.capture(f"{prefixe}-2-entrees-bureau.png")
            ouvrir_reception_deux_lots(navigateur, produit, commande_id)
            navigateur.capture(f"{prefixe}-4-reception-bureau.png")
            print("Total affiché (bureau) : " + str(navigateur.executer(
                "const e = document.querySelector('[data-total-reception]'); return e ? e.textContent : '';"
            )))

        # --- Mobile (360 px réels, via un iframe) ---
        # Firefox headless impose 500 px de largeur minimale de fenêtre : une
        # vraie fenêtre de 360 px est impossible. L'application est donc chargée
        # dans un iframe de 360 px (page-outil temporaire mobile-360.html, même
        # origine : le jeton de session est partagé) et seule l'image de
        # l'iframe est capturée — une vraie mise en page de 360 px, pas une
        # fenêtre réduite.
        creer_page_cadre_mobile()
        navigateur.url(ADRESSE_SERVEUR + "/mobile-360.html")
        iframe = navigateur.attendre_element("iframe", "le cadre mobile de 360 px", essais=60)
        navigateur.changer_cadre(iframe)
        # L'application démarre déjà connectée (même onglet, jeton partagé) —
        # sinon on se connecte dans le cadre.
        assurer_connexion(navigateur, nom, mot_de_passe)
        navigateur.attendre_element('button[data-vue="entrees"]', "l'application dans le cadre", essais=60)
        time.sleep(2)
        ouvrir_entrees(navigateur, produit)
        navigateur.changer_cadre(None)
        navigateur.capture_element(iframe, f"{prefixe}-1-entrees-mobile.png")
        navigateur.changer_cadre(iframe)
        verifier_absence_debordement(navigateur)
        ouvrir_reception_deux_lots(navigateur, produit, commande_id)
        navigateur.changer_cadre(None)
        navigateur.capture_element(iframe, f"{prefixe}-3-reception-mobile.png")
        navigateur.changer_cadre(iframe)
        verifier_absence_debordement(navigateur)
        print("Total affiché (mobile) : " + str(navigateur.executer(
            "const e = document.querySelector('[data-total-reception]'); return e ? e.textContent : '';"
        )))
        navigateur.changer_cadre(None)

        print("Scénario terminé.")
        return 0
    finally:
        if navigateur is not None:
            navigateur.fermer()
        supprimer_page_cadre_mobile()


if __name__ == "__main__":
    sys.exit(main())
