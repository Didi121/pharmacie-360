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
