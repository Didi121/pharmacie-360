"""Client HTTP asynchrone vers l'API du serveur Pharmacie 360.

Tous les appels sont asynchrones (httpx.AsyncClient) : l'interface Textual ne
se fige jamais pendant une requête réseau. L'adresse du serveur se règle via
la variable d'environnement PHARMACIE_SERVEUR (défaut : http://127.0.0.1:8000).
"""
from __future__ import annotations

import os

import httpx

ADRESSE_SERVEUR = os.getenv("PHARMACIE_SERVEUR", "http://127.0.0.1:8000")


class ErreurApi(Exception):
    """Le serveur a répondu par une erreur, ou est injoignable."""


class ClientApi:
    """Regroupe les appels à l'API, avec des messages d'erreur en français."""

    def __init__(self) -> None:
        self._client = httpx.AsyncClient(base_url=ADRESSE_SERVEUR, timeout=10.0)
        self.jeton: str | None = None
        self.role: str = ""
        self.modules: list[str] = []
        self.permissions: list[str] = []
        self.nom_utilisateur: str = ""
        # Profil monnaie reçu du serveur via /api/sante (mis à jour à la connexion).
        self.monnaie: dict = {"code": "XOF", "symbole": "FCFA", "divisions": 1}

    def _entetes(self) -> dict:
        return {"Authorization": f"Bearer {self.jeton}"} if self.jeton else {}

    async def _requete(self, methode: str, chemin: str, **arguments) -> dict:
        try:
            reponse = await self._client.request(methode, chemin, **arguments)
        except httpx.HTTPError as exc:
            raise ErreurApi(
                f"Serveur injoignable ({ADRESSE_SERVEUR}). Vérifier qu'il tourne."
            ) from exc
        if reponse.status_code >= 400:
            detail: object = "Erreur inconnue."
            try:
                detail = reponse.json().get("detail", detail)
            except ValueError:
                pass
            if isinstance(detail, list) and detail:
                champ = str(detail[0].get("loc", ["?"])[-1])
                detail = f"Entrée invalide (champ « {champ} »)."
            raise ErreurApi(f"Erreur {reponse.status_code} : {detail}")
        if reponse.status_code == 204:
            return {}
        return reponse.json()

    # --- Général -----------------------------------------------------------

    async def sante(self) -> dict:
        """Interroge le serveur et mémorise le profil monnaie."""
        donnees = await self._requete("GET", "/api/sante")
        self.monnaie = donnees.get("monnaie", self.monnaie)
        return donnees

    # --- Authentification --------------------------------------------------

    async def connexion(self, nom_utilisateur: str, mot_de_passe: str) -> dict:
        """Se connecte et mémorise le jeton pour les appels suivants."""
        donnees = await self._requete(
            "POST", "/api/auth/connexion",
            json={"nom_utilisateur": nom_utilisateur, "mot_de_passe": mot_de_passe},
        )
        self.jeton = donnees["jeton"]
        self.role = donnees.get("role", "")
        self.modules = list(donnees.get("modules", []))
        self.permissions = list(donnees.get("permissions", []))
        self.nom_utilisateur = donnees.get("nom_utilisateur", "")
        return donnees

    async def deconnexion(self) -> None:
        """Révoque la session côté serveur et oublie le jeton local."""
        try:
            if self.jeton:
                await self._requete(
                    "POST", "/api/auth/deconnexion", headers=self._entetes()
                )
        finally:
            self.jeton = None
            self.role = ""
            self.modules = []
            self.permissions = []
            self.nom_utilisateur = ""

    # --- Stock -------------------------------------------------------------

    async def lister_medicaments(self, recherche: str = "") -> list[dict]:
        return await self._requete(
            "GET", "/api/medicaments",
            params={"recherche": recherche},
            headers=self._entetes(),
        )

    async def alertes(self) -> list[dict]:
        return await self._requete("GET", "/api/alertes", headers=self._entetes())

    async def peremptions(self) -> list[dict]:
        """Lots périmés ou proches de la péremption (horizon fixé par le serveur)."""
        return await self._requete("GET", "/api/peremptions", headers=self._entetes())

    async def reapprovisionner(
        self, medicament_id: int, quantite: int,
        numero_lot: str = "", date_peremption: str = "", fournisseur_id: int | None = None,
        prix_achat_min: int | None = None, prix_vente_min: int | None = None,
        montant_ht_min: int | None = None, tva_ligne: int | None = None,
    ) -> dict:
        """Entrée de stock : quantité reçue + traçabilité (lot, péremption,
        fournisseur) + prix facultatifs (chantier K : None = ne pas envoyer).
        La réponse porte « fiscal » (HT, TVA, AIB, TTC) pour les comptes
        autorisés à voir les coûts."""
        corps: dict = {
            "quantite": quantite,
            "numero_lot": numero_lot,
            "date_peremption": date_peremption,
            "fournisseur_id": fournisseur_id,
        }
        if prix_achat_min is not None:
            corps["prix_achat_min"] = prix_achat_min
        if prix_vente_min is not None:
            corps["prix_vente_min"] = prix_vente_min
        if montant_ht_min is not None:
            corps["montant_ht_min"] = montant_ht_min
        # None = taux du produit (on n'envoie rien). -1 = exonéré. 1..100 = taux saisi.
        if tva_ligne is not None:
            corps["tva_ligne"] = tva_ligne
        return await self._requete(
            "POST", f"/api/medicaments/{medicament_id}/reapprovisionner",
            json=corps,
            headers=self._entetes(),
        )

    # --- Produits (catalogue, pharmacien) ---------------------------------

    async def ajouter_medicament(self, champs: dict) -> dict:
        return await self._requete(
            "POST", "/api/medicaments", json=champs, headers=self._entetes()
        )

    async def modifier_medicament(self, medicament_id: int, champs: dict) -> dict:
        return await self._requete(
            "PUT", f"/api/medicaments/{medicament_id}", json=champs, headers=self._entetes()
        )

    async def supprimer_medicament(self, medicament_id: int) -> None:
        await self._requete(
            "DELETE", f"/api/medicaments/{medicament_id}", headers=self._entetes()
        )

    # --- Ventes ------------------------------------------------------------

    async def enregistrer_vente(self, lignes: list[dict]) -> dict:
        return await self._requete(
            "POST", "/api/ventes", json={"lignes": lignes}, headers=self._entetes()
        )

    async def lister_ventes(self) -> list[dict]:
        """L'historique des ventes (module « ventes », réservé aux pharmaciens)."""
        return await self._requete("GET", "/api/ventes", headers=self._entetes())

    async def obtenir_vente(self, vente_id: int) -> dict:
        """Le détail d'une vente : lignes, facture, client et statut."""
        return await self._requete(
            "GET", f"/api/ventes/{vente_id}", headers=self._entetes()
        )

    async def annuler_vente(self, vente_id: int) -> dict:
        """Annule une vente (retour) : avoir créé, stock restauré, piste conservée."""
        return await self._requete(
            "POST", f"/api/ventes/{vente_id}/annuler", headers=self._entetes()
        )

    # --- Fournisseurs ------------------------------------------------------

    async def lister_fournisseurs(self) -> list[dict]:
        """Les fiches fournisseurs (choix du grossiste d'une commande)."""
        return await self._requete(
            "GET", "/api/fournisseurs", headers=self._entetes()
        )

    # --- Commandes fournisseurs -------------------------------------------

    async def lister_commandes(self) -> list[dict]:
        """Les commandes, la plus récente en premier (module « commandes »)."""
        return await self._requete("GET", "/api/commandes", headers=self._entetes())

    async def obtenir_commande(self, commande_id: int) -> dict:
        """Une commande et ses lignes."""
        return await self._requete(
            "GET", f"/api/commandes/{commande_id}", headers=self._entetes()
        )

    async def suggestions_commande(self) -> list[dict]:
        """Les articles à réapprovisionner, avec la quantité suggérée."""
        return await self._requete(
            "GET", "/api/suggestions", headers=self._entetes()
        )

    async def creer_commande(
        self,
        fournisseur_id: int,
        lignes: list[dict],
        memoriser_fournisseur: bool = False,
    ) -> dict:
        """Crée un brouillon de commande chez un grossiste."""
        return await self._requete(
            "POST", "/api/commandes",
            json={
                "fournisseur_id": fournisseur_id,
                "lignes": lignes,
                "memoriser_fournisseur": memoriser_fournisseur,
            },
            headers=self._entetes(),
        )

    async def envoyer_commande(self, commande_id: int) -> dict:
        """Passe un brouillon au statut « envoyée »."""
        return await self._requete(
            "POST", f"/api/commandes/{commande_id}/statut",
            json={"statut": "envoyee"},
            headers=self._entetes(),
        )

    async def receptionner_commande(
        self, commande_id: int, lignes: list[dict]
    ) -> dict:
        """Réceptionne une commande envoyée : chaque ligne entre en stock avec son lot."""
        return await self._requete(
            "POST", f"/api/commandes/{commande_id}/receptionner",
            json={"lignes": lignes},
            headers=self._entetes(),
        )

    async def supprimer_commande(self, commande_id: int) -> None:
        """Supprime une commande encore en brouillon."""
        await self._requete(
            "DELETE", f"/api/commandes/{commande_id}", headers=self._entetes()
        )

    # --- Comptes et accès --------------------------------------------------

    async def lister_comptes(self) -> list[dict]:
        """Les comptes (permission « gerer_acces »), sans mot de passe."""
        return await self._requete(
            "GET", "/api/auth/comptes", headers=self._entetes()
        )

    async def creer_compte(
        self, nom_utilisateur: str, mot_de_passe: str, role: str
    ) -> dict:
        """Crée un compte utilisateur."""
        return await self._requete(
            "POST", "/api/auth/comptes",
            json={
                "nom_utilisateur": nom_utilisateur,
                "mot_de_passe": mot_de_passe,
                "role": role,
            },
            headers=self._entetes(),
        )

    async def basculer_activation(self, utilisateur_id: int, actif: bool) -> dict:
        """Active ou désactive un compte (la désactivation révoque ses sessions)."""
        return await self._requete(
            "POST", f"/api/auth/comptes/{utilisateur_id}/activation",
            json={"actif": actif},
            headers=self._entetes(),
        )

    async def definir_modules(
        self, utilisateur_id: int, modules: list[str]
    ) -> dict:
        """Remplace la liste des modules (menus) accordés à un compte."""
        return await self._requete(
            "POST", f"/api/auth/comptes/{utilisateur_id}/modules",
            json={"modules": modules},
            headers=self._entetes(),
        )

    async def definir_permissions(
        self, utilisateur_id: int, permissions: list[str]
    ) -> dict:
        """Remplace la liste des opérations autorisées d'un compte."""
        return await self._requete(
            "POST", f"/api/auth/comptes/{utilisateur_id}/permissions",
            json={"permissions": permissions},
            headers=self._entetes(),
        )

    async def changer_mon_mot_de_passe(
        self, mot_de_passe_actuel: str, nouveau_mot_de_passe: str
    ) -> dict:
        """Chaque compte change son propre mot de passe (l'actuel est exigé)."""
        return await self._requete(
            "POST", "/api/auth/mot_de_passe",
            json={
                "mot_de_passe_actuel": mot_de_passe_actuel,
                "nouveau_mot_de_passe": nouveau_mot_de_passe,
            },
            headers=self._entetes(),
        )

    async def reinitialiser_mot_de_passe(
        self, utilisateur_id: int, nouveau_mot_de_passe: str
    ) -> dict:
        """Réinitialise le mot de passe d'un compte (permission « gerer_acces »)."""
        return await self._requete(
            "POST", f"/api/auth/comptes/{utilisateur_id}/mot_de_passe",
            json={"nouveau_mot_de_passe": nouveau_mot_de_passe},
            headers=self._entetes(),
        )

    # --- Journal d'audit ----------------------------------------------------

    async def journal(
        self,
        auteur: str = "",
        action: str = "",
        limite: int = 200,
        decalage: int = 0,
    ) -> list[dict]:
        """Les entrées d'audit, filtrables (auteur, action) et paginées."""
        return await self._requete(
            "GET", "/api/journal",
            params={"auteur": auteur, "action": action,
                    "limite": limite, "decalage": decalage},
            headers=self._entetes(),
        )

    # --- Registre des stupéfiants ------------------------------------------

    async def registre_controles(self, limite: int = 100, decalage: int = 0) -> list[dict]:
        """La consultation du registre officiel (lecture seule, comptes habilités)."""
        return await self._requete(
            "GET", "/api/registre-controles",
            params={"limite": limite, "decalage": decalage},
            headers=self._entetes(),
        )

    # --- Assistant IA (phase 5) --------------------------------------------

    async def questionner_assistant(self, question: str) -> dict:
        return await self._requete(
            "POST", "/api/assistant/chat", json={"question": question}, headers=self._entetes()
        )

    # --- Formatage ---------------------------------------------------------

    def formater_prix(self, montant_min: int) -> str:
        """Affiche un montant (unités mineures) avec la monnaie du serveur."""
        divisions = self.monnaie.get("divisions", 1)
        symbole = self.monnaie.get("symbole", "FCFA")
        valeur = montant_min / divisions
        if divisions == 1:
            return f"{valeur:,.0f} {symbole}".replace(",", " ")
        return f"{valeur:,.2f} {symbole}".replace(",", " ")
