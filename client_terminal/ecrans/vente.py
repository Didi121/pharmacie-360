"""Écran caisse : choisir des articles, composer un panier, encaisser."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.screen import ModalScreen
from textual.widgets import Button, DataTable, Input, Static

from ..api_client import ErreurApi
from ..widgets.badges import annoter_peremptions, legende_stock, texte_stock
from ..widgets.chrome import EcranAvecChrome
from ..widgets.icones import etiquette_app, suffixe_app
from ..widgets.texte import tronquer

# Largeurs adaptées à la place réelle : le nom ne doit jamais pousser le stock
# et le prix hors écran. Le nom complet est rappelé sous le tableau.
# (code, nom, stock, prix) ; code = 0 signifie « colonne masquée ».
LAYOUTS_CAISSE: tuple[tuple[int, tuple[int, int, int, int]], ...] = (
    (120, (10, 30, 20, 14)),   # terminal large
    (100, (8, 16, 18, 12)),    # terminal courant
    (88, (0, 16, 14, 11)),     # code masqué, nom court
    (0, (0, 13, 12, 10)),      # très étroit : l'essentiel reste visible
)


def choisir_layout_caisse(largeur: int) -> tuple[int, int, int, int]:
    """La grille (code, nom, stock, prix) adaptée à la largeur du terminal.

    On prend le premier palier assez large ; le dernier (seuil 0) s'applique
    toujours. Un code de largeur 0 signifie que la colonne est masquée.
    """
    for seuil, dimensions in LAYOUTS_CAISSE:
        if largeur >= seuil:
            return dimensions
    return LAYOUTS_CAISSE[-1][1]

# La grille officielle, dans l'ordre de saisie : (identifiant de champ, libellé).
CHAMPS_GRILLE: tuple[tuple[str, str], ...] = (
    ("ord-date", "Date de prescription (AAAA-MM-JJ)"),
    ("ord-numero", "Numéro d'ordonnance"),
    ("ord-prescripteur-nom", "Prescripteur — nom"),
    ("ord-prescripteur-numero", "Prescripteur — n° d'inscription à l'Ordre"),
    ("ord-prescripteur-contact", "Prescripteur — contact"),
    ("ord-prescripteur-qualite", "Qualité du prescripteur"),
    ("ord-formation", "Formation sanitaire ayant délivré l'ordonnance"),
    ("ord-patient", "Malade / mandataire / détenteur de l'animal (nom et contact)"),
)

CHAMPS_GRILLE_API: dict[str, str] = {
    "ord-date": "date_prescription",
    "ord-numero": "numero_ordonnance",
    "ord-prescripteur-nom": "prescripteur_nom",
    "ord-prescripteur-numero": "prescripteur_numero",
    "ord-prescripteur-contact": "prescripteur_contact",
    "ord-prescripteur-qualite": "prescripteur_qualite",
    "ord-formation": "formation_sanitaire",
    "ord-patient": "patient",
}


class EcranOrdonnance(ModalScreen[dict | None]):
    """La grille officielle d'une ligne de stupéfiant, avant l'encaissement.

    Le serveur reste l'autorité (il refuse une grille incomplète même si cet
    écran est contourné) : ici on se contente de saisir et de transmettre.
    """

    BINDINGS = [("escape", "annuler", "Annuler")]

    def __init__(self, nom_produit: str) -> None:
        super().__init__(classes="module-ordonnance")
        self.nom_produit = nom_produit

    def compose(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(etiquette_app(self.app, "grille", "Grille officielle — ordonnance"), id="titre")
            yield Static(f"Ligne contrôlée : {self.nom_produit}", id="sous-titre")
            for identifiant, libelle in CHAMPS_GRILLE:
                yield Input(placeholder=libelle, id=identifiant)
            with Horizontal():
                yield Button(etiquette_app(self.app, "valider", "Valider la grille"), variant="primary", id="valider")
                yield Button(etiquette_app(self.app, "annuler", "Annuler"), id="annuler")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "valider":
            self._valider()
        elif event.button.id == "annuler":
            self.dismiss(None)

    def action_annuler(self) -> None:
        self.dismiss(None)

    def _valider(self) -> None:
        ordonnance: dict[str, str] = {}
        try:
            for identifiant, libelle in CHAMPS_GRILLE:
                valeur = self.query_one(f"#{identifiant}", Input).value.strip()
                if not valeur:
                    self.app.notify(
                        f"{libelle} est obligatoire.", severity="error"
                    )
                    return
                ordonnance[CHAMPS_GRILLE_API[identifiant]] = valeur
        except NoMatches:
            return  # écran quitté pendant la saisie
        self.dismiss(ordonnance)


class EcranVente(EcranAvecChrome):
    """Caisse : sélection → panier → encaissement (tout à la souris ou au clavier)."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self) -> None:
        super().__init__(classes="module-caisse")
        self.medicaments: list[dict] = []
        # medicament_id -> {"med": dict, "quantite": int}
        self.panier: dict[int, dict] = {}
        self.selection: str | None = None
        # (code, nom, stock, prix) : calculé au montage selon la largeur.
        self.dimensions: tuple[int, int, int, int] = LAYOUTS_CAISSE[-1][1]

    def composer(self) -> ComposeResult:
        with Vertical(id="conteneur"):
            yield Static(etiquette_app(self.app, "caisse", "Caisse"), id="titre")
            yield Static(
                f"Opérateur : {self.app.api.nom_utilisateur or '—'} "
                f"({self.app.api.role or '—'})", id="sous-titre"
            )
            with Horizontal():
                yield Input(placeholder="Rechercher", id="recherche")
                yield Input(value="1", placeholder="Qté", id="quantite", restrict="[0-9]*")
                yield Button(etiquette_app(self.app, "ajouter", "Ajouter"), variant="success", id="ajouter")
            yield DataTable(id="tableau")
            yield Static("", id="article")
            yield Static(legende_stock(self.app), id="legende-stock")
            yield Static("Panier vide.", id="panier")
            yield Static("Total : 0", id="total")
            with Horizontal():
                yield Button(etiquette_app(self.app, "encaisser", "Encaisser"), variant="primary", id="encaisser")
                yield Button(etiquette_app(self.app, "vider", "Vider"), id="vider")
                yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")

    def on_mount(self) -> None:
        self._appliquer_layout()
        self.charger("")

    def on_resize(self) -> None:
        """La fenêtre change de taille : on reprend le palier adapté."""
        if not self.is_mounted:
            return
        if choisir_layout_caisse(self.app.size.width) != self.dimensions:
            self._appliquer_layout()

    def _appliquer_layout(self) -> None:
        """Crée les colonnes du palier courant (le code peut être masqué)."""
        self.dimensions = choisir_layout_caisse(self.app.size.width)
        code, nom, stock, prix = self.dimensions
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return
        tableau.clear(columns=True)
        if code > 0:
            tableau.add_column("Code", width=code)
        tableau.add_column("Nom", width=nom)
        tableau.add_column("Stock", width=stock)
        tableau.add_column("Prix", width=prix)
        tableau.cursor_type = "row"
        if self.medicaments:
            self._remplir_tableau()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "recherche":
            self.charger(event.input.value)

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        valeur = event.row_key.value if event.row_key else None
        self.selection = str(valeur) if valeur is not None else None

    def on_data_table_row_highlighted(
        self, event: DataTable.RowHighlighted
    ) -> None:
        """Affiche le nom complet dès que le curseur passe sur une ligne."""
        valeur = event.row_key.value if event.row_key else None
        if valeur is not None:
            self._afficher_article(str(valeur))

    def _afficher_article(self, identifiant: str) -> None:
        medicament = next(
            (m for m in self.medicaments if str(m["id"]) == identifiant), None
        )
        if medicament is None:
            return
        self._maj(
            "#article",
            f"{medicament['code']} · {medicament['nom']} — "
            f"stock {medicament['stock']} — "
            f"{self.app.api.formater_prix(medicament['prix_vente_min'])}",
        )

    def on_button_pressed(self, event: Button.Pressed) -> None:
        identifiant = event.button.id
        if identifiant == "ajouter":
            self.ajouter_au_panier()
        elif identifiant == "vider":
            self.panier.clear()
            self._rafraichir_panier()
        elif identifiant == "encaisser":
            self._encaisser()
        elif identifiant == "retour":
            self.app.pop_screen()

    # --- Panier ------------------------------------------------------------

    def ajouter_au_panier(self) -> None:
        if self.selection is None:
            self.app.notify("Sélectionnez d'abord une ligne du tableau.", severity="warning")
            return
        medicament = next(
            (m for m in self.medicaments if str(m["id"]) == self.selection), None
        )
        if medicament is None:
            return
        try:
            quantite = int(self.query_one("#quantite", Input).value.strip())
        except ValueError:
            self.app.notify("Quantité invalide.", severity="error")
            return
        if quantite <= 0:
            self.app.notify("Quantité invalide.", severity="error")
            return
        if medicament["id"] not in self.panier:
            self.panier[medicament["id"]] = {"med": medicament, "quantite": 0}
        self.panier[medicament["id"]]["quantite"] += quantite
        self._rafraichir_panier()

    def _rafraichir_panier(self) -> None:
        try:
            panier = self.query_one("#panier", Static)
            total = self.query_one("#total", Static)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        if not self.panier:
            panier.update("Panier vide.")
            total.update("Total : 0")
            return
        lignes = []
        for element in self.panier.values():
            medicament = element["med"]
            montant = medicament["prix_vente_min"] * element["quantite"]
            lignes.append(
                f"- {medicament['nom']} × {element['quantite']} — "
                f"{self.app.api.formater_prix(montant)}"
            )
        total_panier = sum(
            e["med"]["prix_vente_min"] * e["quantite"] for e in self.panier.values()
        )
        panier.update("\n".join(lignes))
        total.update(f"Total : {self.app.api.formater_prix(total_panier)}")

    # --- Encaissement ------------------------------------------------------

    def _encaisser(self) -> None:
        if not self.panier:
            self.app.notify("Le panier est vide.", severity="warning")
            return
        # Chantier F : chaque ligne « stupéfiants » doit être accompagnée de sa
        # grille officielle AVANT l'envoi de la vente (le serveur refuse sinon).
        prochaine = next(
            (
                element for element in self.panier.values()
                if element["med"].get("liste") == "stupéfiants"
                and element.get("ordonnance") is None
            ),
            None,
        )
        if prochaine is not None:
            self.app.push_screen(
                EcranOrdonnance(prochaine["med"]["nom"]),
                callback=self._grille_remplie,
            )
            return
        self._envoyer_vente(self._lignes_vente())

    def _grille_remplie(self, ordonnance: dict | None) -> None:
        """Attache la grille saisie à sa ligne, puis passe à la suivante (ou encaisse)."""
        if not ordonnance:
            return  # annulée par l'opérateur : le panier reste en place
        for element in self.panier.values():
            if (
                element["med"].get("liste") == "stupéfiants"
                and element.get("ordonnance") is None
            ):
                element["ordonnance"] = ordonnance
                break
        self._encaisser()

    def _lignes_vente(self) -> list[dict]:
        return [
            {
                "medicament_id": identifiant,
                "quantite": element["quantite"],
                "ordonnance": element.get("ordonnance"),
            }
            for identifiant, element in self.panier.items()
        ]

    @work
    async def _envoyer_vente(self, lignes: list[dict]) -> None:
        try:
            vente = await self.app.api.enregistrer_vente(lignes)
        except ErreurApi as exc:
            self._notifier_erreur(str(exc))
            return
        self._vente_reussie(vente)

    def _vente_reussie(self, vente: dict) -> None:
        total = self.app.api.formater_prix(vente["total_min"])
        message = suffixe_app(self.app, "ok", f"Vente enregistrée : {total}")
        if vente.get("facture_numero"):
            message += f" — Facture interne {vente['facture_numero']}"
        self.app.notify(message, severity="information")
        self.panier.clear()
        self._rafraichir_panier()
        try:
            recherche = self.query_one("#recherche", Input).value
        except NoMatches:
            return
        self.charger(recherche)

    def _notifier_erreur(self, message: str) -> None:
        self.app.notify(etiquette_app(self.app, "erreur", message), severity="error")

    # --- Chargement --------------------------------------------------------

    @work(exclusive=True)
    async def charger(self, recherche: str) -> None:
        try:
            self.medicaments = await self.app.api.lister_medicaments(recherche)
        except ErreurApi as exc:
            self._notifier_erreur(str(exc))
            return
        if hasattr(self.app.api, "peremptions"):
            try:
                perimes = await self.app.api.peremptions()
            except ErreurApi:
                perimes = []
            annoter_peremptions(self.medicaments, perimes)
        self._remplir_tableau()

    def _remplir_tableau(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        tableau.clear()
        code, nom, _stock, _prix = self.dimensions
        for medicament in self.medicaments:
            cellules: list[object] = []
            if code > 0:
                cellules.append(tronquer(medicament["code"], code))
            cellules.extend(
                (
                    tronquer(medicament["nom"], nom),
                    texte_stock(medicament, getattr(self.app, "icones", None)),
                    self.app.api.formater_prix(medicament["prix_vente_min"]),
                )
            )
            tableau.add_row(*cellules, key=str(medicament["id"]))

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_retour(self) -> None:
        self.app.pop_screen()
