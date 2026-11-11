"""Écran journal : la piste d'audit, filtrable par personne et par action."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, DataTable, Input, Select, Static

from ..api_client import ErreurApi
from ..widgets.chrome import EcranAvecChrome
from ..widgets.icones import etiquette_app

# Les actions du journal avec leur libellé français (même liste que le web).
ACTIONS_JOURNAL: tuple[tuple[str, str], ...] = (
    ("connexion", "connexion"),
    ("vente", "vente"),
    ("annulation_vente", "annulation de vente"),
    ("reapprovisionnement", "entrée en stock"),
    ("reception_commande", "réception de commande"),
    ("inventaire", "inventaire"),
    ("ajout_medicament", "ajout produit"),
    ("modification_medicament", "modification produit"),
    ("suppression_medicament", "suppression produit"),
    ("ajout_fournisseur", "ajout fournisseur"),
    ("modification_fournisseur", "modification fournisseur"),
    ("suppression_fournisseur", "suppression fournisseur"),
    ("ajout_client", "ajout client"),
    ("suppression_client", "suppression client"),
    ("creation_commande", "création commande"),
    ("modification_commande", "modification commande"),
    ("suppression_commande", "suppression commande"),
    ("commande_envoyee", "envoi commande"),
    ("commande_recue", "commande reçue"),
    ("creation_compte", "création compte"),
    ("reinitialisation_mot_de_passe", "réinitialisation mdp"),
    ("changement_mot_de_passe", "changement mdp"),
    ("desactivation_compte", "désactivation compte"),
    ("activation_compte", "activation compte"),
    ("definition_modules", "définition modules"),
    ("definition_permissions", "définition opérations"),
    ("suggestion_commande", "suggestion de commande"),
    ("import_bdpm", "import catalogue"),
)

PAR_PAGE = 100


class EcranJournal(EcranAvecChrome):
    """Le journal d'audit : qui a fait quoi, quand (avec filtres et « voir plus »)."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self) -> None:
        super().__init__(classes="module-journal")
        self.entrees: list[dict] = []
        self.termine = False  # vrai quand la dernière page est affichée
        self.chargement_en_cours = False
        self.generation = 0   # change à chaque réinitialisation (résultats périmés ignorés)

    def composer(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(etiquette_app(self.app, "journal", "Journal d'audit"), id="titre")
            yield Static("Qui a fait quoi, quand.", id="sous-titre")
            with Horizontal():
                yield Input(placeholder="Personne (nom exact)…", id="filtre-auteur")
                yield Select(
                    options=list(ACTIONS_JOURNAL),
                    prompt="Toutes les actions",
                    allow_blank=True,
                    id="filtre-action",
                )
                yield Button(etiquette_app(self.app, "rafraichir", "Rafraîchir"), id="rafraichir")
            yield DataTable(id="tableau")
            yield Static("", id="etat")
            with Horizontal():
                yield Button(etiquette_app(self.app, "voir_plus", "Voir plus"), id="voir-plus")
                yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_columns("Date", "Personne", "Action", "Détails")
        tableau.cursor_type = "row"
        self.charger()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "rafraichir":
            self.charger()
        elif event.button.id == "voir-plus":
            self.charger_suite()
        elif event.button.id == "retour":
            self.app.pop_screen()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "filtre-auteur":
            self.charger()

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id == "filtre-action":
            self.charger()

    def _filtres(self) -> tuple[str, str]:
        """Les valeurs actuelles des filtres (l'écran peut être en cours de quitter)."""
        try:
            auteur = self.query_one("#filtre-auteur", Input).value.strip()
        except NoMatches:
            auteur = ""
        try:
            select = self.query_one("#filtre-action", Select)
            valeur = select.value
            action = "" if valeur is Select.NULL else str(valeur)
        except NoMatches:
            action = ""
        return auteur, action

    @work(exclusive=True)
    async def charger(self) -> None:
        """Recharge la première page (changement de filtre ou rafraîchissement)."""
        self.generation += 1
        self.entrees = []
        self.termine = False
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant un appel réseau
        tableau.clear()
        await self._charger_page(0, self.generation)

    @work(exclusive=True)
    async def charger_suite(self) -> None:
        """Ajoute la page suivante à celles déjà affichées (« voir plus »)."""
        if self.termine or self.chargement_en_cours:
            return
        await self._charger_page(len(self.entrees), self.generation)

    async def _charger_page(self, decalage: int, generation: int) -> None:
        self.chargement_en_cours = True
        try:
            auteur, action = self._filtres()
            page = await self.app.api.journal(
                auteur=auteur, action=action, limite=PAR_PAGE, decalage=decalage
            )
        except ErreurApi as exc:
            self._maj("#etat", etiquette_app(self.app, "erreur", str(exc)))
            return
        finally:
            self.chargement_en_cours = False
        # Une réinitialisation est passée pendant l'appel réseau : ce résultat
        # appartient à l'ancien filtre, on le jette.
        if generation != self.generation:
            return
        if decalage == 0:
            self.entrees = page
        else:
            self.entrees.extend(page)
        self.termine = len(page) < PAR_PAGE
        self._remplir(page)

    def _remplir(self, page: list[dict]) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        # Le vidage initial est fait par charger() ; ici on ne fait qu'ajouter
        # (une page vide « voir plus » ne doit pas effacer ce qui est affiché).
        for entree in page:
            tableau.add_row(
                entree["cree_le"].replace("T", " ")[:16],
                entree["auteur"],
                entree["action"],
                entree["details"],
                key=str(entree["id"]),
            )
        try:
            bouton = self.query_one("#voir-plus", Button)
        except NoMatches:
            return
        bouton.disabled = self.termine
        suite = "" if self.termine else " — « Voir plus » pour remonter plus loin"
        if self.entrees:
            self._maj("#etat", f"{len(self.entrees)} entrée(s) affichée(s){suite}")
        else:
            self._maj("#etat", "Aucune entrée pour ce filtre.")

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_retour(self) -> None:
        self.app.pop_screen()
