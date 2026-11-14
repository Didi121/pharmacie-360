"""Écran stock : tableau des médicaments, recherche instantanée, alertes."""
from __future__ import annotations

from textual import work
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.css.query import NoMatches
from textual.widgets import Button, DataTable, Input, Select, Static

from ..api_client import ErreurApi
from ..widgets.badges import annoter_peremptions, legende_stock, texte_stock
from ..widgets.chrome import EcranAvecChrome
from ..widgets.icones import etiquette_app, suffixe_app
from ..widgets.texte import tronquer

# Largeurs fixes : un nom long ne doit pas cacher le stock ni le prix.
LARGEUR_CODE = 9
LARGEUR_NOM = 24
LARGEUR_FORME = 10
LARGEUR_STOCK = 20
LARGEUR_PRIX = 14
LARGEUR_SEUIL = 5

# TVA de la ligne de facture fournisseur (chantier P) : (libellé, valeur).
OPTIONS_TVA_LIGNE: tuple[tuple[str, str], ...] = (
    ("Taux du produit", "produit"),
    ("Exonéré", "exonere"),
    ("Taux saisi", "explicite"),
)


class EcranStock(EcranAvecChrome):
    """Liste les médicaments ; mode « alertes » si en_alerte=True."""

    BINDINGS = [("escape", "retour", "Retour")]

    def __init__(self, en_alerte: bool = False) -> None:
        super().__init__(classes="module-alertes" if en_alerte else "module-stock")
        self.en_alerte = en_alerte
        self.medicaments: list[dict] = []

    def composer(self) -> ComposeResult:
        titre = etiquette_app(
            self.app,
            "alertes" if self.en_alerte else "stock",
            "Alertes de stock" if self.en_alerte else "Stock",
        )
        with Vertical(id="conteneur"):
            yield Static(titre, id="titre")
            with Horizontal():
                yield Input(placeholder="Rechercher (nom, code…)", id="recherche")
                yield Button(etiquette_app(self.app, "rafraichir", "Rafraîchir"), id="rafraichir")
            if "entree_stock" in getattr(self.app.api, "permissions", []):
                # Entrée de stock (réception) : sélectionner une ligne, saisir
                # la quantité reçue + traçabilité (lot, péremption) + prix
                # facultatifs (chantier K). Le prix public est TOUJOURS
                # saisissable ; l'achat et le HT seulement avec
                # « voir_prix_achat ». Champ vide = ne pas toucher.
                with Horizontal():
                    yield Input(value="1", placeholder="Qté", id="quantite", restrict="[0-9]*")
                    yield Input(placeholder="N° lot", id="lot")
                    yield Input(placeholder="AAAA-MM-JJ", id="peremption")
                    if "voir_prix_achat" in self.app.api.permissions:
                        yield Input(placeholder="Achat", id="achat", restrict="[0-9]*")
                    yield Input(placeholder="Public", id="prix-vente", restrict="[0-9]*")
                    if "voir_prix_achat" in self.app.api.permissions:
                        yield Input(placeholder="HT", id="montant-ht", restrict="[0-9]*")
                    yield Button(etiquette_app(self.app, "ajouter", "Entrée"), id="entree")
                with Horizontal():
                    yield Select(
                        options=list(OPTIONS_TVA_LIGNE),
                        id="tva-mode",
                        allow_blank=False,
                        value="produit",
                        compact=True,
                    )
                    yield Input(
                        placeholder="TVA % si taux saisi (1-100)",
                        id="tva-taux",
                        restrict="[0-9]*",
                    )
                # Multi-lots : une entrée par lot ; répéter pour le même article.
                yield Static(
                    "Multi-lots : une entrée par lot — répéter pour recevoir "
                    "plusieurs lots du même article. Prix vide = inchangé ; "
                    "PP vide + achat saisi → achat × 1,31. "
                    "TVA de la ligne : taux du produit, exonéré, ou un taux saisi. "
                    "La fiche produit ne change pas.",
                    id="aide-lots",
                )
            yield DataTable(id="tableau")
            yield Static("", id="article")
            yield Static(legende_stock(self.app), id="legende-stock")
            yield Static("", id="etat")
            yield Button(etiquette_app(self.app, "retour", "Retour"), id="retour")

    def on_mount(self) -> None:
        tableau = self.query_one("#tableau", DataTable)
        tableau.add_column("Code", width=LARGEUR_CODE)
        tableau.add_column("Nom", width=LARGEUR_NOM)
        tableau.add_column("Forme", width=LARGEUR_FORME)
        tableau.add_column("Stock", width=LARGEUR_STOCK)
        tableau.add_column("Prix", width=LARGEUR_PRIX)
        tableau.add_column("Seuil", width=LARGEUR_SEUIL)
        tableau.cursor_type = "row"
        self.selection: str | None = None
        self.charger("")

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        valeur = event.row_key.value if event.row_key else None
        self.selection = str(valeur) if valeur is not None else None

    def on_data_table_row_highlighted(
        self, event: DataTable.RowHighlighted
    ) -> None:
        """Le tableau tronque les noms : la ligne complète s'affiche en dessous."""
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
            f"{self.app.api.formater_prix(medicament['prix_vente_min'])} — "
            f"seuil {medicament['seuil_alerte']}",
        )

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id == "recherche":
            self.charger(event.input.value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "rafraichir":
            self.charger(self.query_one("#recherche", Input).value)
        elif event.button.id == "entree":
            self._entrer_stock()
        elif event.button.id == "retour":
            self.app.pop_screen()

    def _entrer_stock(self) -> None:
        """Entrée de stock : ajoute la quantité reçue à l'article sélectionné,
        avec la traçabilité (lot, péremption) et les prix facultatifs si saisis."""
        if self.selection is None:
            self.app.notify("Sélectionnez d'abord une ligne du tableau.", severity="warning")
            return
        try:
            quantite = int(self.query_one("#quantite", Input).value.strip())
        except (ValueError, NoMatches):
            self.app.notify("Quantité invalide.", severity="error")
            return
        if quantite <= 0:
            self.app.notify("Quantité invalide.", severity="error")
            return
        try:
            lot = self.query_one("#lot", Input).value.strip()
            peremption = self.query_one("#peremption", Input).value.strip()
        except NoMatches:
            lot, peremption = "", ""
        # Prix facultatifs (chantier K) : champ vide ou absent = ne pas envoyer.
        achat, prix_vente, montant_ht = None, None, None
        for identifiant, destination in (
            ("achat", "achat"), ("prix-vente", "prix_vente"), ("montant-ht", "montant_ht"),
        ):
            try:
                texte = self.query_one(f"#{identifiant}", Input).value.strip()
            except NoMatches:
                texte = ""
            if not texte:
                continue
            try:
                valeur = int(texte)
            except ValueError:
                continue  # champ non numérique : ignoré (saisie incomplète)
            if valeur < 0:
                self.app.notify("Les prix doivent être des entiers positifs ou nuls.", severity="error")
                return
            if destination == "achat":
                achat = valeur
            elif destination == "prix_vente":
                prix_vente = valeur
            else:
                montant_ht = valeur
        try:
            tva_ligne = self._tva_ligne()
        except ValueError as exc:
            self.app.notify(str(exc), severity="error")
            return
        self._envoyer_entree(
            int(self.selection), quantite, lot, peremption,
            self.query_one("#recherche", Input).value,
            prix_achat_min=achat, prix_vente_min=prix_vente, montant_ht_min=montant_ht,
            tva_ligne=tva_ligne,
        )

    def _tva_ligne(self) -> int | None:
        """La TVA de CETTE entrée : None = taux du produit, -1 = exonéré, 1..100 = saisi.

        Le taux de la fiche produit n'est pas concerné.
        """
        try:
            mode = self.query_one("#tva-mode", Select).value
        except NoMatches:
            return None
        if mode in (None, Select.NULL, "produit"):
            return None
        if mode == "exonere":
            return -1
        try:
            texte = self.query_one("#tva-taux", Input).value.strip()
        except NoMatches:
            texte = ""
        if not texte.isdigit() or not 1 <= int(texte) <= 100:
            raise ValueError("Saisissez un taux de TVA entre 1 et 100.")
        return int(texte)

    @work
    async def _envoyer_entree(
        self, medicament_id: int, quantite: int, lot: str, peremption: str,
        recherche: str, prix_achat_min: int | None = None,
        prix_vente_min: int | None = None, montant_ht_min: int | None = None,
        tva_ligne: int | None = None,
    ) -> None:
        try:
            medicament = await self.app.api.reapprovisionner(
                medicament_id, quantite, numero_lot=lot, date_peremption=peremption,
                prix_achat_min=prix_achat_min, prix_vente_min=prix_vente_min,
                montant_ht_min=montant_ht_min, tva_ligne=tva_ligne,
            )
        except ErreurApi as exc:
            self.app.notify(etiquette_app(self.app, "erreur", str(exc)), severity="error")
            return
        message = suffixe_app(
            self.app, "ok", f"Entrée : +{quantite} pour « {medicament['nom']} »"
        )
        if lot:
            message += f" (lot {lot})"
        # Résumé fiscal de la facture fournisseur (chantier K) : HT, TVA, AIB,
        # TTC — présent uniquement pour les comptes qui voient les coûts.
        fiscal = medicament.get("fiscal")
        if fiscal:
            message += (
                f" — HT {fiscal['montant_ht_min']}, TVA {fiscal['tva_min']}, "
                f"AIB {fiscal['aib_min']}, TTC {fiscal['ttc_min']}"
            )
        self.app.notify(message, severity="information")
        # Les champs lot/péremption/prix se vident : le lot suivant du même article
        # se saisit immédiatement, sans risque de re-soumettre le lot précédent
        # par mégarde (le même numéro compléterait le même lot, silencieusement).
        self.query_one("#lot", Input).value = ""
        self.query_one("#peremption", Input).value = ""
        for identifiant in ("achat", "prix-vente", "montant-ht", "tva-taux"):
            try:
                self.query_one(f"#{identifiant}", Input).value = ""
            except NoMatches:
                pass
        try:
            self.query_one("#tva-mode", Select).value = "produit"
        except NoMatches:
            pass
        self.charger(recherche)

    @work(exclusive=True)
    async def charger(self, recherche: str) -> None:
        """Charge la liste. exclusive=True : une nouvelle recherche annule la précédente."""
        try:
            if self.en_alerte:
                self.medicaments = await self.app.api.alertes()
            else:
                self.medicaments = await self.app.api.lister_medicaments(recherche)
        except ErreurApi as exc:
            self._maj("#etat", etiquette_app(self.app, "erreur", str(exc)))
            return
        # La péremption proche vient des lots (/api/peremptions). Un échec ici
        # n'empêche pas d'afficher le stock : les badges de quantité restent.
        if hasattr(self.app.api, "peremptions"):
            try:
                perimes = await self.app.api.peremptions()
            except ErreurApi:
                perimes = []
            annoter_peremptions(self.medicaments, perimes)
        self._remplir()

    def _remplir(self) -> None:
        try:
            tableau = self.query_one("#tableau", DataTable)
        except NoMatches:
            return  # écran quitté pendant l'appel réseau
        tableau.clear()
        for medicament in self.medicaments:
            tableau.add_row(
                tronquer(medicament["code"], LARGEUR_CODE),
                tronquer(medicament["nom"], LARGEUR_NOM),
                tronquer(medicament["forme"], LARGEUR_FORME),
                texte_stock(medicament, getattr(self.app, "icones", None)),
                self.app.api.formater_prix(medicament["prix_vente_min"]),
                str(medicament["seuil_alerte"]),
                key=str(medicament["id"]),
            )
        self._maj("#etat", f"{len(self.medicaments)} médicament(s) affiché(s)")

    def _maj(self, identifiant: str, texte: str) -> None:
        try:
            self.query_one(identifiant, Static).update(texte)
        except NoMatches:
            pass

    def action_retour(self) -> None:
        self.app.pop_screen()
