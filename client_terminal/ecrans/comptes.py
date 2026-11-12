"""Écran comptes : utilisateurs, rôles, modules et opérations autorisées.

Deux niveaux, comme le serveur : les MODULES ouvrent les menus, les OPÉRATIONS
(permissions) autorisent les écritures. Un compte sans « gerer_acces » ne voit
que le changement de son propre mot de passe — le serveur refuse le reste.
"""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, DataTable, Input, Select, Static

from ..api_client import ErreurApi
from ..navigation import lancer_deconnexion
from ..widgets.chrome import EcranAvecChrome
from ..widgets.confirmation import Confirmation
from ..widgets.icones import etiquette_app, suffixe_app

ROLES: tuple[tuple[str, str], ...] = (
    ("Pharmacien", "pharmacien"),
    ("Assistant", "assistant"),
    ("Vendeur", "vendeur"),
    ("Caissier", "caissier"),
)

# Catalogue affiché pour la saisie (mêmes identifiants que le serveur).
MODULES: str = (
    "tableau, stock, entrees, inventaire, produits, fournisseurs, commandes, "
    "ventes, comptes, journal, caisse, chat"
)
OPERATIONS: str = (
    "ajouter_produit, modifier_produit, supprimer_produit, entree_stock, "
    "inventaire, annuler_vente, gerer_acces, ajouter_fournisseur, "
    "modifier_fournisseur, supprimer_fournisseur, creer_commande, "
    "envoyer_commande, recevoir_commande, gerer_produits_controles, "
    "voir_prix_achat"
)


def _liste(texte: str) -> list[str]:
    """« a, b ; c » → ["a", "b", "c"] (virgules ou points-virgules acceptés)."""
    return [
        morceau.strip()
        for morceau in texte.replace(";", ",").split(",")
        if morceau.strip()
    ]


class EcranComptes(EcranAvecChrome):
    """Gestion des comptes (pharmacien) et changement de son mot de passe."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self) -> None:
        super().__init__(classes="module-comptes")
        self.comptes: list[dict] = []
        self.selection: str | None = None

    def composer(self) -> ComposeResult:
        gestionnaire = "gerer_acces" in getattr(self.app.api, "permissions", [])
        with Vertical(id="conteneur"):
            yield Static(
                etiquette_app(self.app, "utilisateur", "Comptes et accès"), id="titre"
            )
            yield Static(
                "Un compte = un rôle + des modules (menus) + des opérations "
                "(écritures). Liste vide = aucun accès.",
                id="sous-titre",
            )
            if gestionnaire:
                with Horizontal():
                    yield Input(placeholder="Nom du nouveau compte", id="c-nom")
                    yield Input(
                        placeholder="Mot de passe (8 caractères min.)",
                        password=True,
                        id="c-mdp",
                    )
                    yield Select(
                        options=list(ROLES),
                        id="c-role",
                        allow_blank=False,
                        value="pharmacien",
                    )
                    yield Button(
                        etiquette_app(self.app, "ajouter", "Créer le compte"),
                        variant="primary",
                        id="creer",
                    )
                yield DataTable(id="tableau")
                yield Static(
                    f"Modules : {MODULES}\nOpérations : {OPERATIONS}",
                    id="aide-droits",
                )
                with Horizontal():
                    yield Input(placeholder="Modules du compte sélectionné", id="c-modules")
                    yield Input(
                        placeholder="Opérations du compte sélectionné", id="c-permissions"
                    )
                    yield Button(
                        etiquette_app(self.app, "enregistrer", "Enregistrer les droits"),
                        id="enregistrer-droits",
                    )
                with Horizontal():
                    yield Input(
                        placeholder="Nouveau mot de passe du compte sélectionné",
                        password=True,
                        id="c-nouveau-mdp",
                    )
                    yield Button(
                        etiquette_app(self.app, "enregistrer", "Réinitialiser"),
                        id="reinitialiser",
                    )
                    yield Button(
                        etiquette_app(self.app, "utilisateur", "Activer / désactiver"),
                        id="activation",
                    )
            yield Static("Mon mot de passe", id="section-mdp")
            with Horizontal():
                yield Input(placeholder="Mot de passe actuel", password=True, id="m-actuel")
                yield Input(
                    placeholder="Nouveau mot de passe (8 min.)",
                    password=True,
                    id="m-nouveau",
                )
                yield Button(
                    etiquette_app(self.app, "enregistrer", "Changer mon mot de passe"),
                    id="changer-mdp",
                )
            yield Static("", id="etat")
            yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")

    def on_mount(self) -> None:
        if "gerer_acces" not in getattr(self.app.api, "permissions", []):
            return  # simple utilisateur : seul son mot de passe l'intéresse
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_columns("Nom", "Rôle", "Actif", "Modules", "Opérations")
        tableau.cursor_type = "row"
        self.charger()

    @work(exclusive=True)
    async def charger(self) -> None:
        try:
            self.comptes = await self.app.api.lister_comptes()
        except ErreurApi as exc:
            self._maj("#etat", etiquette_app(self.app, "erreur", str(exc)))
            return
        self._remplir_tableau()
        self._maj("#etat", f"{len(self.comptes)} compte(s)")

    def _remplir_tableau(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        tableau.clear()
        for compte in self.comptes:
            tableau.add_row(
                compte["nom_utilisateur"],
                compte["role"],
                "oui" if compte.get("actif") else "non",
                ", ".join(compte.get("modules", [])),
                ", ".join(compte.get("permissions", [])),
                key=str(compte["id"]),
            )

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        valeur = event.row_key.value if event.row_key else None
        self.selection = str(valeur) if valeur is not None else None
        if self.selection is None:
            return
        compte = next(
            (c for c in self.comptes if str(c["id"]) == self.selection), None
        )
        if compte is None:
            return
        try:
            self.query_one("#c-modules", Input).value = ", ".join(
                compte.get("modules", [])
            )
            self.query_one("#c-permissions", Input).value = ", ".join(
                compte.get("permissions", [])
            )
        except NoMatches:
            pass

    def on_button_pressed(self, event: Button.Pressed) -> None:
        identifiant = event.button.id
        if identifiant == "creer":
            self._creer()
        elif identifiant == "enregistrer-droits":
            self._enregistrer_droits()
        elif identifiant == "reinitialiser":
            self._reinitialiser()
        elif identifiant == "activation":
            self._demander_activation()
        elif identifiant == "changer-mdp":
            self._changer_mon_mot_de_passe()
        elif identifiant == "retour":
            self.app.pop_screen()

    # --- Comptes (gestionnaire) -------------------------------------------

    def _compte_selectionne(self) -> dict | None:
        if self.selection is None:
            self.app.notify(
                "Sélectionnez d'abord un compte du tableau.", severity="warning"
            )
            return None
        return next(
            (c for c in self.comptes if str(c["id"]) == self.selection), None
        )

    def _creer(self) -> None:
        try:
            nom = self.query_one("#c-nom", Input).value.strip()
            mot_de_passe = self.query_one("#c-mdp", Input).value
            role = str(self.query_one("#c-role", Select).value)
        except NoMatches:
            return
        if not nom or not mot_de_passe:
            self.app.notify(
                "Le nom et le mot de passe sont obligatoires.", severity="warning"
            )
            return
        self._envoyer_creation(nom, mot_de_passe, role)

    @work
    async def _envoyer_creation(
        self, nom: str, mot_de_passe: str, role: str
    ) -> None:
        try:
            compte = await self.app.api.creer_compte(nom, mot_de_passe, role)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(
            suffixe_app(
                self.app, "ok",
                f"Compte « {compte['nom_utilisateur']} » créé ({compte['role']})",
            ),
            severity="information",
        )
        try:
            self.query_one("#c-nom", Input).value = ""
            self.query_one("#c-mdp", Input).value = ""
        except NoMatches:
            return
        self.charger()

    def _enregistrer_droits(self) -> None:
        compte = self._compte_selectionne()
        if compte is None:
            return
        try:
            modules = _liste(self.query_one("#c-modules", Input).value)
            permissions = _liste(self.query_one("#c-permissions", Input).value)
        except NoMatches:
            return
        self._envoyer_droits(int(compte["id"]), modules, permissions)

    @work
    async def _envoyer_droits(
        self, compte_id: int, modules: list[str], permissions: list[str]
    ) -> None:
        try:
            await self.app.api.definir_modules(compte_id, modules)
            await self.app.api.definir_permissions(compte_id, permissions)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(
            suffixe_app(self.app, "ok", "Droits du compte enregistrés"),
            severity="information",
        )
        self.charger()

    def _reinitialiser(self) -> None:
        compte = self._compte_selectionne()
        if compte is None:
            return
        try:
            nouveau = self.query_one("#c-nouveau-mdp", Input).value
        except NoMatches:
            return
        if not nouveau:
            self.app.notify("Saisissez le nouveau mot de passe.", severity="warning")
            return
        self._envoyer_reinitialisation(int(compte["id"]), nouveau)

    @work
    async def _envoyer_reinitialisation(
        self, compte_id: int, nouveau: str
    ) -> None:
        try:
            await self.app.api.reinitialiser_mot_de_passe(compte_id, nouveau)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(
            suffixe_app(self.app, "ok", "Mot de passe réinitialisé"),
            severity="information",
        )
        try:
            self.query_one("#c-nouveau-mdp", Input).value = ""
        except NoMatches:
            pass

    def _demander_activation(self) -> None:
        compte = self._compte_selectionne()
        if compte is None:
            return
        actif = bool(compte.get("actif"))
        if actif:
            self.app.push_screen(
                Confirmation(
                    f"Désactiver « {compte['nom_utilisateur']} » ? "
                    "Ses sessions seront révoquées.",
                    titre="Désactiver le compte",
                ),
                callback=lambda confirme: (
                    self._basculer(int(compte["id"]), False) if confirme else None
                ),
            )
            return
        self._basculer(int(compte["id"]), True)

    @work
    async def _basculer(self, compte_id: int, actif: bool) -> None:
        try:
            await self.app.api.basculer_activation(compte_id, actif)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(
            suffixe_app(
                self.app, "ok",
                f"Compte {'activé' if actif else 'désactivé'}",
            ),
            severity="information",
        )
        self.charger()

    # --- Mon mot de passe -------------------------------------------------

    def _changer_mon_mot_de_passe(self) -> None:
        try:
            actuel = self.query_one("#m-actuel", Input).value
            nouveau = self.query_one("#m-nouveau", Input).value
        except NoMatches:
            return
        if not actuel or not nouveau:
            self.app.notify(
                "Saisissez le mot de passe actuel et le nouveau.", severity="warning"
            )
            return
        self._envoyer_mon_mot_de_passe(actuel, nouveau)

    @work
    async def _envoyer_mon_mot_de_passe(self, actuel: str, nouveau: str) -> None:
        try:
            await self.app.api.changer_mon_mot_de_passe(actuel, nouveau)
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        self.app.notify(
            suffixe_app(
                self.app, "ok",
                "Mot de passe changé — reconnectez-vous avec le nouveau.",
            ),
            severity="information",
        )
        # Le serveur révoque TOUTES les sessions au changement de mot de passe,
        # y compris celle-ci : on revient à l'écran de connexion au lieu de
        # laisser un jeton mort et des erreurs 401 à chaque clic.
        lancer_deconnexion(self.app)

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_retour(self) -> None:
        self.app.pop_screen()
