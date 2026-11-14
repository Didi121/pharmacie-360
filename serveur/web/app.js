"use strict";

/* ============================================================
   Pharmacie 360 — client web (téléphone/tablette)
   Aucun framework : HTML + CSS + fetch. Tout le reste est côté serveur.
   ============================================================ */

// --- État de la session ----------------------------------------------
// Le jeton vit dans sessionStorage (et non plus localStorage) : il disparaît
// quand l'onglet se ferme, au lieu de survivre dans le navigateur. Un onglet
// rouvert affiche donc l'écran de connexion (chantier C, issue #13).
const etat = {
  jeton: sessionStorage.getItem("pharmacie_jeton") || null,
  nom: sessionStorage.getItem("pharmacie_nom") || "",
  role: sessionStorage.getItem("pharmacie_role") || "",
  modules: JSON.parse(sessionStorage.getItem("pharmacie_modules") || "[]"),
  permissions: JSON.parse(sessionStorage.getItem("pharmacie_permissions") || "[]"),
  monnaie: {
    code: "XOF", symbole: "FCFA", divisions: 1,
    coefficient_prix_public: { numerateur: 131, denominateur: 100 },
  },
  // Les taux fiscaux des factures fournisseurs (affichage ; le calcul exact
  // de l'AIB reste côté serveur — chantier K, issue #33).
  fiscalite: { tva_pourcent: 18, aib_marchandises_ifu_pourcent: 1, aib_sans_ifu_pourcent: 5 },
  panier: [], // [{ medicament_id, nom, prix_vente_min, stock, quantite }]
};

// La liste officielle des modules (miroir de serveur/core/securite.py).
const MODULES = ["tableau", "stock", "entrees", "inventaire", "produits",
                 "fournisseurs", "ventes", "comptes", "journal",
                 "caisse", "chat", "commandes"];

// Les opérations sensibles (miroir de serveur/core/securite.py) : chacune peut
// être accordée ou retirée à un compte, indépendamment des menus. La gestion
// des comptes est regroupée sous la seule permission « gerer_acces ».
const PERMISSIONS = ["ajouter_produit", "modifier_produit", "supprimer_produit",
                     "entree_stock", "inventaire", "annuler_vente",
                     "gerer_acces",
                     "ajouter_fournisseur", "modifier_fournisseur", "supprimer_fournisseur",
                     "creer_commande", "envoyer_commande", "recevoir_commande",
                     "gerer_produits_controles", "voir_prix_achat"];

// --- Petites aides ----------------------------------------------------
function $(id) { return document.getElementById(id); }

function afficherToast(message, erreur = false) {
  const toast = $("toast");
  toast.textContent = message;
  toast.className = "visible" + (erreur ? " erreur" : "");
  clearTimeout(afficherToast.minuteur);
  afficherToast.minuteur = setTimeout(() => { toast.className = ""; }, 4000);
}

function formaterPrix(montant) {
  const divisions = etat.monnaie.divisions || 1;
  const valeur = montant / divisions;
  const options = divisions === 1
    ? { maximumFractionDigits: 0 }
    : { minimumFractionDigits: 2 };
  return valeur.toLocaleString("fr-FR", options) + " " + etat.monnaie.symbole;
}

function echapper(texte) {
  return String(texte).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

// La classification réglementaire (Bénin) affichée à l'écran (chantier F).
function libelleListe(liste) {
  if (liste === "stupéfiants") return "Stupéfiants";
  if (liste === "1") return "Liste 1";
  if (liste === "2") return "Liste 2";
  return "";
}

// La permission « voir_prix_achat » décide si les coûts (prix d'achat, marge,
// valeur du stock) s'affichent : sans elle, l'API ne les renvoie déjà pas.
function peutVoirCouts() {
  return etat.permissions.includes("voir_prix_achat");
}

// --- Appels à l'API ----------------------------------------------------
async function api(chemin, options = {}) {
  const entetes = { "Content-Type": "application/json", ...(options.entetes || {}) };
  if (etat.jeton) entetes.Authorization = "Bearer " + etat.jeton;
  let reponse;
  try {
    reponse = await fetch("/api" + chemin, { ...options, headers: entetes });
  } catch (_) {
    throw new Error("Serveur injoignable. Vérifier qu'il tourne.");
  }
  // Un 401 sur la connexion signifie simplement que les identifiants sont
  // refusés. Le message « session expirée » ne concerne que les appels faits
  // avec un jeton déjà établi.
  if (reponse.status === 401 && chemin !== "/auth/connexion") {
    deconnecter();
    throw new Error("Session expirée : reconnectez-vous.");
  }
  if (!reponse.ok) {
    let detail = "Erreur " + reponse.status;
    try {
      const corps = await reponse.json();
      if (Array.isArray(corps.detail)) detail = "Entrée invalide : " + corps.detail[0].loc.join(".");
      else if (corps.detail) detail = corps.detail;
    } catch (_) { /* le détail reste « Erreur NNN » */ }
    throw new Error(detail);
  }
  if (reponse.status === 204) return null;
  return reponse.json();
}

// --- Inactivité -----------------------------------------------------------
// Plus de minuteur local : l'inactivité est jugée PAR LE SERVEUR (chantier C).
// Chaque requête rafraîchit `derniere_activite` de la table `sessions` ; un
// jeton resté sans requête au-delà du délai est rejeté (401 → déconnexion).
// Un onglet fermé cesse ses requêtes, donc sa session expire d'elle-même.

// --- Navigation entre les écrans ---------------------------------------
// Les modules renvoyés par le serveur (déjà résolus : liste explicite OU
// préréglage du rôle) décident des menus, pour TOUS les rôles.

let vueActive = "tableau";

function appliquerNavigation() {
  const vues = etat.modules;
  for (const bouton of document.querySelectorAll(".barre-navigation button[data-vue], #barre-admin button[data-vue]")) {
    bouton.classList.toggle("cache", !vues.includes(bouton.dataset.vue));
  }
  // La barre ADMIN apparaît dès qu'au moins un de ses boutons est visible.
  const boutonsAdmin = document.querySelectorAll("#barre-admin button[data-vue]");
  const adminVisible = [...boutonsAdmin].some((bouton) => !bouton.classList.contains("cache"));
  $("barre-admin").classList.toggle("cache", !adminVisible);
  // La gestion des comptes suit la permission « gerer_acces » (tous les rôles).
  $("gestion-comptes").classList.toggle("cache", !etat.permissions.includes("gerer_acces"));
  // La consultation du registre suit la permission « gerer_produits_controles ».
  const boutonRegistre = document.querySelector('button[data-vue="registre"]');
  if (boutonRegistre) {
    boutonRegistre.classList.toggle("cache", !etat.permissions.includes("gerer_produits_controles"));
  }
  // Le caissier arrive directement sur la caisse, quel que soit le poste.
  changerVue(etat.role === "caissier" && vues.includes("caisse") ? "caisse" : "tableau");
}

function changerVue(nom) {
  vueActive = nom;
  for (const element of document.querySelectorAll(".vue-interne")) {
    element.classList.toggle("cache", element.id !== "vue-" + nom);
  }
  for (const bouton of document.querySelectorAll(".barre-navigation button[data-vue], #barre-admin button[data-vue]")) {
    bouton.classList.toggle("actif", bouton.dataset.vue === nom);
  }
  // L'écran Entrées est un formulaire de réception : on le charge à l'ouverture,
  // pas toutes les 10 s (voir rafraichirVueActive).
  if (nom === "entrees") {
    chargerEntrees();
    return;
  }
  rafraichirVueActive();
}

// Temps réel : la vue active se rafraîchit toute seule (une vente faite au
// terminal apparaît sur le web sans recharger la page — test WEB-07).
function rafraichirVueActive() {
  if (!etat.jeton) return;
  // Écran Entrées : formulaire de réception en cours. Un rechargement
  // automatique effacerait quantités, lots, prix et fournisseur choisi.
  // Il est chargé à l'ouverture, à la recherche et après chaque validation.
  if (vueActive === "entrees") return;
  // Écran Commandes : jamais de rechargement pendant une saisie (quantité,
  // grossiste, ligne décochée), une réception ouverte ou un détail affiché —
  // sinon le travail de l'opérateur serait perdu.
  if (vueActive === "commandes") {
    if (commandesModifiees) return;
    if ($("resultat-commandes").textContent.trim() !== "") return;
    if ($("reception-commande").innerHTML.trim() !== "") return;
    const actif = document.activeElement;
    if (actif && actif.closest && actif.closest("#vue-commandes")) return;
  }
  const actions = {
    tableau: chargerTableau,
    stock: chargerStock,
    entrees: chargerEntrees,
    inventaire: chargerInventaire,
    produits: chargerProduits,
    fournisseurs: chargerFournisseurs,
    commandes: chargerCommandes,
    ventes: chargerVentes,
    comptes: chargerComptes,
    journal: rafraichirJournal,
    caisse: rafraichirCaisse,
    registre: chargerRegistre,
    chat: () => {},
  };
  actions[vueActive]();
}

setInterval(rafraichirVueActive, 10000);

// --- Connexion / déconnexion -------------------------------------------
async function verifierServeur() {
  try {
    const sante = await api("/sante");
    if (sante && sante.monnaie) etat.monnaie = { ...etat.monnaie, ...sante.monnaie };
    if (sante && sante.fiscalite) etat.fiscalite = { ...etat.fiscalite, ...sante.fiscalite };
    $("etat-serveur").textContent = "Serveur joignable ✓";
  } catch (erreur) {
    $("etat-serveur").textContent = "❌ " + erreur.message;
  }
}

async function seConnecter(evenement) {
  evenement.preventDefault();
  $("erreur-connexion").textContent = "";
  try {
    const donnees = await api("/auth/connexion", {
      method: "POST",
      body: JSON.stringify({
        nom_utilisateur: $("champ-nom").value.trim(),
        mot_de_passe: $("champ-mot-de-passe").value,
      }),
    });
    etat.jeton = donnees.jeton;
    etat.nom = donnees.nom_utilisateur;
    etat.role = donnees.role;
    etat.modules = donnees.modules || [];
    etat.permissions = donnees.permissions || [];
    sessionStorage.setItem("pharmacie_jeton", donnees.jeton);
    sessionStorage.setItem("pharmacie_nom", donnees.nom_utilisateur);
    sessionStorage.setItem("pharmacie_role", donnees.role);
    sessionStorage.setItem("pharmacie_modules", JSON.stringify(etat.modules));
    sessionStorage.setItem("pharmacie_permissions", JSON.stringify(etat.permissions));
    $("vue-connexion").classList.add("cache");
    $("vue-app").classList.remove("cache");
    $("champ-mot-de-passe").value = "";
    afficherOperateur();
    afficherBandeauLicence(donnees.licence);
    appliquerNavigation();
    afficherToast("Connecté : " + donnees.nom_utilisateur + " (" + donnees.role + ")");
  } catch (erreur) {
    $("erreur-connexion").textContent = erreur.message;
  }
}

function afficherBandeauLicence(licence) {
  const bandeau = $("bandeau-licence");
  if (!bandeau) return;
  const texte = licence && licence.avertissement ? licence.avertissement : "";
  bandeau.textContent = texte;
  bandeau.classList.toggle("cache", !texte);
}

function afficherOperateur() {
  const badge = $("badge-operateur");
  if (!badge) return;
  badge.textContent = etat.nom ? (etat.nom + " · " + (etat.role || "")) : "—";
}

function deconnecter() {
  const jeton = etat.jeton;
  etat.jeton = null;
  officineChargee = false;
  licenceChargee = false;
  sessionStorage.removeItem("pharmacie_jeton");
  $("vue-app").classList.add("cache");
  $("vue-connexion").classList.remove("cache");
  afficherBandeauLicence(null);
  afficherOperateur();
  // La déconnexion révoque la session CÔTÉ SERVEUR : le jeton, même copié,
  // est refusé à la prochaine requête. L'appel est envoyé sans attendre (si
  // le serveur est injoignable, la session expirera d'elle-même).
  if (jeton) {
    fetch("/api/auth/deconnexion", {
      method: "POST",
      headers: { Authorization: "Bearer " + jeton },
    }).catch(() => {});
  }
}

// --- Tableau de bord -----------------------------------------------------
// Le rafraîchissement temps réel (10 s) remet à jour les chiffres SANS vider
// l'écran au préalable : plus de clignotement « — » ni de saut de liste.
let tableauEnCours = false;
let tableauHtmlAlertes = null;
let tableauHtmlPeremptions = null;
let tableauHtmlConnectes = null;

function majHtmlSiChange(identifiant, html, ancien) {
  if (html === ancien) return ancien;
  const element = $(identifiant);
  if (element) element.innerHTML = html;
  return html;
}

async function chargerTableau() {
  if (tableauEnCours) return;   // pas deux rafraîchissements superposés
  tableauEnCours = true;
  const peutVoirStats = etat.modules.includes("tableau");

  try {
    const alertes = await api("/alertes");
    $("stat-alertes").textContent = alertes.length;
    tableauHtmlAlertes = majHtmlSiChange(
      "liste-alertes",
      alertes.map((m) => (
        "<li><div class='infos'><div class='nom'>" + echapper(m.nom) + "</div>" +
        "<div class='detail'>stock : " + m.stock + " (seuil " + m.seuil_alerte + ")</div></div>" +
        "<span class='stock-faible'>" + m.stock + " ⚠</span></li>"
      )).join("") || "<li class='sous-titre'>Aucune alerte 🎉</li>",
      tableauHtmlAlertes,
    );

    const peremptions = await api("/peremptions");
    tableauHtmlPeremptions = majHtmlSiChange(
      "liste-peremptions",
      peremptions.map((m) => (
        "<li><div class='infos'><div class='nom'>" + echapper(m.nom) + "</div>" +
        "<div class='detail'>péremption : " + m.date_peremption +
        (m.numero_lot ? " · lot " + echapper(m.numero_lot) : "") +
        " · stock : " + m.stock + "</div></div><span class='stock-faible'>⚠</span></li>"
      )).join("") || "<li class='sous-titre'>Aucune péremption proche.</li>",
      tableauHtmlPeremptions,
    );

    $("message-tableau").textContent = "";
    if (peutVoirStats) {
      const stats = await api("/stats");
      $("stat-medicaments").textContent = stats.nb_medicaments;
      $("stat-ventes").textContent = stats.nb_ventes_jour;
      $("stat-total").textContent = formaterPrix(stats.total_ventes_jour_min);
      // Sans la permission « voir_prix_achat », l'API ne renvoie ni la marge
      // ni la valeur du stock : les cases restent à « — ».
      $("stat-marge").textContent = stats.marge_jour_min === undefined
        ? "—" : formaterPrix(stats.marge_jour_min);
      $("stat-tva").textContent = formaterPrix(stats.tva_jour_min);
      $("stat-valeur-stock").textContent = stats.valeur_stock_achat_min === undefined
        ? "—" : formaterPrix(stats.valeur_stock_achat_min);
    } else {
      $("message-tableau").textContent = "Tableau de bord détaillé : module « tableau » non accordé à ce compte.";
    }

    // Sessions actives : réservé à qui gère les accès (admin).
    const titreC = $("titre-connectes");
    const listeC = $("liste-connectes");
    if (etat.permissions.includes("gerer_acces")) {
      titreC.classList.remove("cache");
      listeC.classList.remove("cache");
      try {
        const connectes = await api("/auth/connectes");
        tableauHtmlConnectes = majHtmlSiChange(
          "liste-connectes",
          connectes.length === 0
            ? "<li class='sous-titre'>Personne d'autre connecté.</li>"
            : connectes.map((s) => (
              "<li><div class='infos'><div class='nom'>" + echapper(s.nom_utilisateur) +
              " <span class='detail'>(" + echapper(s.role) + ")</span></div>" +
              "<div class='detail'>depuis " + (s.cree_le || "").slice(0, 16).replace("T", " ") +
              " · dernière activité " + (s.derniere_activite || "").slice(0, 16).replace("T", " ") +
              "</div></div></li>"
            )).join(""),
          tableauHtmlConnectes,
        );
      } catch (err) {
        listeC.innerHTML = "<li class='sous-titre'>❌ " + echapper(err.message) + "</li>";
      }
    } else {
      titreC.classList.add("cache");
      listeC.classList.add("cache");
      listeC.innerHTML = "";
    }
  } catch (erreur) {
    $("message-tableau").textContent = "❌ " + erreur.message;
  } finally {
    tableauEnCours = false;
  }
}

// --- Stock ----------------------------------------------------------------
async function chargerStock() {
  const recherche = $("recherche-stock").value.trim();
  try {
    // On demande 501 pour savoir s'il existe d'autres résultats, mais on n'en
    // affiche que 500 : inutile de transférer 5 Mo de JSON à chaque recherche.
    const medicaments = await api(
      "/medicaments?limite=501&recherche=" + encodeURIComponent(recherche)
    );
    const affiches = medicaments.slice(0, 500);   // l'affichage reste fluide
    $("liste-stock").innerHTML = affiches.map((m) => {
      const faible = m.stock <= m.seuil_alerte ? " stock-faible" : "";
      return (
        "<li>" +
        "<div class='infos'><div class='nom'>" + echapper(m.nom) + "</div>" +
        "<div class='detail'>" + echapper(m.code) + (m.forme ? " · " + echapper(m.forme) : "") +
        (m.fournisseur_nom ? " · fournisseur : " + echapper(m.fournisseur_nom) : "") +
        " · stock : <span data-stock='" + m.id + "'>" + m.stock + "</span></div></div>" +
        "<span class='prix" + faible + "'>" + formaterPrix(m.prix_vente_min) + "</span>" +
        "<button class='bouton-ajouter' data-ajouter='" + m.id + "' title='Ajouter au panier'>➕</button>" +
        "</li>"
      );
    }).join("");
    if (medicaments.length === 0) {
      $("liste-stock").innerHTML = "<li class='sous-titre'>Aucun médicament trouvé.</li>";
    } else if (medicaments.length > 500) {
      $("liste-stock").innerHTML +=
        "<li class='sous-titre'>Plus de 500 résultats — utilisez la recherche pour affiner.</li>";
    }
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Entrées en stock (réception de marchandise, module « entrees ») -------
// Chantier K (issue #33) : le prix public (PP) est TOUJOURS saisissable ;
// le prix d'achat et le montant HT ne s'affichent qu'avec « voir_prix_achat ».
// Un champ vide = ne pas toucher (PP vide + achat saisi → le serveur calcule
// achat × 1,31 ; HT vide → quantité × prix d'achat appliqué). L'AIB, la TVA
// et le TTC sont calculés côté serveur et affichés après la validation.
const CHAMPS_SAISIE_ENTREE = [
  ["data-quantite-entree", "qte-"],
  ["data-lot-entree", "lot-"],
  ["data-peremption-entree", "per-"],
  ["data-achat-entree", "achat-"],
  ["data-pp-entree", "pp-"],
  ["data-ht-entree", "ht-"],
  ["data-tva-mode-entree", "tva-mode-"],
  ["data-tva-explicite-entree", "tva-exp-"],
];

function saisiesEntreesActuelles() {
  // Relit les champs déjà remplis : une recherche ou une validation ne doit
  // pas effacer une réception en cours de saisie.
  const gardes = {};
  for (const [attribut, prefixe] of CHAMPS_SAISIE_ENTREE) {
    for (const champ of document.querySelectorAll("#liste-entrees [" + attribut + "]")) {
      if (attribut === "data-quantite-entree" && champ.value === "1") continue;
      if (champ.value !== "") {
        gardes[prefixe + champ.getAttribute(attribut)] = champ.value;
      }
    }
  }
  return gardes;
}

function oublierSaisieEntree(identifiant) {
  // La ligne vient d'être validée : on repart de zéro pour ne pas la rejouer
  // au prochain rendu (le serveur renvoie les nouvelles valeurs).
  for (const [attribut] of CHAMPS_SAISIE_ENTREE) {
    const champ = document.querySelector(
      "#liste-entrees [" + attribut + "='" + identifiant + "']"
    );
    if (!champ) continue;
    if (attribut === "data-quantite-entree") champ.value = "1";
    else if (attribut === "data-tva-mode-entree") champ.value = "produit";
    else champ.value = "";
  }
}

function htmlChampsEntree(medicament, saisies) {
  // Chantier O (issue #42) : chaque champ porte son LIBELLÉ visible au-dessus
  // (plus de devinette de placeholder) et le bloc s'aère en grille.
  saisies = saisies || {};
  const garde = (cle, defaut) => (
    saisies[cle] !== undefined ? saisies[cle] : defaut
  );
  const modeTva = garde("tva-mode-" + medicament.id, "produit");
  const optionTva = (valeur, libelle) => (
    "<option value='" + valeur + "'" +
    (modeTva === valeur ? " selected" : "") + ">" + libelle + "</option>"
  );
  return (
    "<div class='champs-entree'>" +
    "<label class='champ'>Quantité" +
    "<input class='saisie-quantite' type='number' min='1' value='" +
    echapper(garde("qte-" + medicament.id, "1")) +
    "' data-quantite-entree='" + medicament.id + "'>" +
    "</label>" +
    "<label class='champ'>N° de lot" +
    "<input class='saisie-lot' data-lot-entree='" + medicament.id + "' value='" +
    echapper(garde("lot-" + medicament.id, medicament.numero_lot || "")) + "'>" +
    "</label>" +
    "<label class='champ'>Péremption" +
    "<input class='saisie-peremption' type='date' data-peremption-entree='" +
    medicament.id + "' value='" +
    echapper(garde("per-" + medicament.id, medicament.date_peremption || "")) + "'>" +
    "</label>" +
    (peutVoirCouts()
      ? "<label class='champ'>Achat (FCFA)" +
        "<input class='saisie-prix' type='number' min='0' placeholder='Facultatif' data-achat-entree='" +
        medicament.id + "' value='" +
        echapper(garde("achat-" + medicament.id, "")) + "'>" +
        "</label>"
      : "") +
    "<label class='champ'>Prix public (FCFA)" +
    "<input class='saisie-prix' type='number' min='0' placeholder='Facultatif' data-pp-entree='" +
    medicament.id + "' value='" +
    echapper(garde("pp-" + medicament.id, "")) + "'>" +
    "</label>" +
    (peutVoirCouts()
      ? "<label class='champ'>Montant HT (FCFA)" +
        "<input class='saisie-prix' type='number' min='0' placeholder='Facultatif' data-ht-entree='" +
        medicament.id + "' value='" +
        echapper(garde("ht-" + medicament.id, "")) + "'>" +
        "</label>"
      : "") +
    "<label class='champ'>TVA" +
    "<select data-tva-mode-entree='" + medicament.id + "'>" +
    optionTva("produit", "Taux du produit") +
    optionTva("exonere", "Exonéré") +
    optionTva("explicite", "Taux saisi…") +
    "</select></label>" +
    "<label class='champ" + (modeTva === "explicite" ? "" : " cache") +
    "' data-tva-explicite-bloc-entree='" + medicament.id + "'>TVA % " +
    "<input class='saisie-prix' type='number' min='1' max='100' placeholder='ex. 18' data-tva-explicite-entree='" +
    medicament.id + "' value='" +
    echapper(garde("tva-exp-" + medicament.id, "")) + "'>" +
    "</label>" +
    "<button class='bouton-ajouter' data-entrer='" + medicament.id + "' title=\"Valider l'entrée\">➕</button>" +
    "</div>"
  );
}

const LIMITE_ENTREES = 50;
const LIMITE_RECHERCHE_LIBRE = 30;
let generationEntrees = 0;

async function chargerEntrees() {
  const generation = ++generationEntrees;
  const recherche = $("recherche-entrees").value.trim();
  const saisies = saisiesEntreesActuelles();
  try {
    // Ne jamais demander les 12 000 articles : l'écran n'en affiche que 50.
    const [medicaments, fournisseurs] = await Promise.all([
      api("/medicaments?limite=" + LIMITE_ENTREES +
          "&recherche=" + encodeURIComponent(recherche)),
      api("/fournisseurs"),
    ]);
    if (generation !== generationEntrees) return;   // réponse obsolète
    remplirSelectFournisseurs(
      "entree-fournisseur", fournisseurs, "Fournisseur de la réception…"
    );
    $("liste-entrees").innerHTML = medicaments.map((m) => (
      // Chantier O (issue #42) : le nom de l'article sur sa propre ligne et
      // les champs de saisie en dessous, toute la largeur (voir style.css).
      "<li class='ligne-entree'>" +
      "<div class='infos'><div class='nom'>" + echapper(m.nom) + "</div>" +
      "<div class='detail'>" + echapper(m.code) + " · stock actuel : " + m.stock +
      (m.fournisseur_nom ? " · fournisseur : " + echapper(m.fournisseur_nom) : "") +
      (m.numero_lot ? " · lot " + echapper(m.numero_lot) : "") +
      (m.date_peremption ? " · péremption " + m.date_peremption : "") + "</div></div>" +
      htmlChampsEntree(m, saisies) +
      "</li>"
    )).join("");
    if (medicaments.length === 0) {
      $("liste-entrees").innerHTML = "<li class='sous-titre'>Aucun article trouvé.</li>";
    }
    if ($("resume-entrees")) {
      $("resume-entrees").textContent = medicaments.length === 0
        ? ""
        : medicaments.length >= LIMITE_ENTREES
          ? LIMITE_ENTREES + " premiers résultats affichés — précisez la recherche pour affiner."
          : medicaments.length + " résultat(s) affiché(s).";
    }
  } catch (erreur) {
    if (generation !== generationEntrees) return;
    afficherToast(erreur.message, true);
  }
}

// Le résumé fiscal d'une entrée/réception, affiché après la validation.
function formaterFiscal(fiscal) {
  if (!fiscal || typeof fiscal.montant_ht_min !== "number") return "";
  return " — HT " + formaterPrix(fiscal.montant_ht_min) +
    " · TVA " + formaterPrix(fiscal.tva_min) +
    " · AIB " + formaterPrix(fiscal.aib_min) +
    " · TTC " + formaterPrix(fiscal.ttc_min) +
    " (net à payer " + formaterPrix(fiscal.net_a_payer_min) + ")";
}

async function entrerStock(identifiant) {
  const champ = document.querySelector('[data-quantite-entree="' + identifiant + '"]');
  const quantite = parseInt(champ ? champ.value : "0", 10);
  if (!quantite || quantite <= 0) {
    afficherToast("Quantité invalide.", true);
    return;
  }
  const lot = document.querySelector('[data-lot-entree="' + identifiant + '"]');
  const peremption = document.querySelector('[data-peremption-entree="' + identifiant + '"]');
  const corps = {
    quantite,
    numero_lot: lot ? lot.value.trim() : "",
    date_peremption: peremption ? peremption.value : "",
  };
  if ($("entree-fournisseur").value) {
    corps.fournisseur_id = parseInt($("entree-fournisseur").value, 10);
  }
  // Les prix sont facultatifs : champ vide (ou masqué) = ne pas envoyer.
  const achat = prixSaisiVersMineures(
    document.querySelector('[data-achat-entree="' + identifiant + '"]')?.value || ""
  );
  if (achat !== null) corps.prix_achat_min = achat;
  const pp = prixSaisiVersMineures(
    document.querySelector('[data-pp-entree="' + identifiant + '"]')?.value || ""
  );
  if (pp !== null) corps.prix_vente_min = pp;
  const ht = prixSaisiVersMineures(
    document.querySelector('[data-ht-entree="' + identifiant + '"]')?.value || ""
  );
  if (ht !== null) corps.montant_ht_min = ht;
  const tvaLigne = lireTvaLigne(
    document.querySelector('[data-tva-mode-entree="' + identifiant + '"]'),
    document.querySelector('[data-tva-explicite-entree="' + identifiant + '"]'),
  );
  if (tvaLigne === false) return;
  if (tvaLigne !== null) corps.tva_ligne = tvaLigne;
  try {
    const reponse = await api("/medicaments/" + identifiant + "/reapprovisionner", {
      method: "POST",
      body: JSON.stringify(corps),
    });
    afficherToast("Entrée de stock : +" + quantite + " ✓"
      + (corps.numero_lot ? " (lot " + corps.numero_lot + ")" : "")
      + formaterFiscal(reponse.fiscal));
    oublierSaisieEntree(identifiant);
    chargerEntrees();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

function lireTvaLigne(selectMode, champExplicite) {
  // null = taux du produit ; -1 = exonéré ; 1..100 = saisi ; false = erreur UI.
  if (!selectMode) return null;
  const mode = selectMode.value;
  if (mode === "produit") return null;
  if (mode === "exonere") return -1;
  const taux = parseInt((champExplicite && champExplicite.value) || "", 10);
  if (!taux || taux < 1 || taux > 100) {
    afficherToast("Saisissez un taux de TVA entre 1 et 100.", true);
    return false;
  }
  return taux;
}

// --- Inventaire (comptage en brouillon → validation tracée, permission « inventaire ») --
let inventaireBrouillon = null;   // identifiant du comptage en attente de validation

async function chargerInventaire() {
  $("resultat-inventaire").textContent = "";
  inventaireBrouillon = null;
  $("bouton-valider-inventaire").style.display = "none";
  try {
    const medicaments = await api("/medicaments");
    $("liste-inventaire").innerHTML = medicaments.map((m) => (
      "<li>" +
      "<div class='infos'><div class='nom'>" + echapper(m.nom) + "</div>" +
      "<div class='detail'>" + echapper(m.code) + " · théorique : " + m.stock + "</div></div>" +
      "<input class='saisie-quantite' type='number' min='0' value='" + m.stock + "' data-compte='" + m.id + "'>" +
      "</li>"
    )).join("");
    if (medicaments.length === 0) {
      $("liste-inventaire").innerHTML = "<li class='sous-titre'>Aucun article à compter.</li>";
    }
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function enregistrerInventaire() {
  const ajustements = [];
  for (const champ of document.querySelectorAll("[data-compte]")) {
    const valeur = parseInt(champ.value, 10);
    if (Number.isNaN(valeur) || valeur < 0) {
      afficherToast("Stock compté invalide.", true);
      return;
    }
    ajustements.push({ medicament_id: parseInt(champ.dataset.compte, 10), stock_reel: valeur });
  }
  if (ajustements.length === 0) {
    afficherToast("Rien à enregistrer.", true);
    return;
  }
  try {
    const brouillon = await api("/inventaire", {
      method: "POST",
      body: JSON.stringify({ ajustements }),
    });
    inventaireBrouillon = brouillon.id;
    const lignes = brouillon.lignes
      .map((e) => e.nom + " : écart " + (e.ecart >= 0 ? "+" : "") + e.ecart)
      .join(" · ");
    $("resultat-inventaire").textContent =
      "Comptage enregistré (brouillon, rien d'appliqué) — écarts : " + lignes;
    $("bouton-valider-inventaire").style.display = "";
    afficherToast("Comptage enregistré (brouillon) ✓");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function validerInventaire() {
  if (!inventaireBrouillon) {
    afficherToast("Aucun comptage en attente de validation.", true);
    return;
  }
  try {
    const resultat = await api("/inventaire/" + inventaireBrouillon + "/valider", {
      method: "POST",
      body: "{}",
    });
    const lignes = resultat.lignes
      .map((e) => e.nom + " : " + e.avant + " → " + e.apres)
      .join(" · ");
    // La liste est rafraîchie (stocks théoriques à jour), puis les écarts
    // appliqués restent affichés sous la liste.
    await chargerInventaire();
    $("resultat-inventaire").textContent =
      "Inventaire validé — journal avant/après : " + lignes;
    afficherToast("Inventaire validé ✓ (écarts tracés au journal)");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Produits (catalogue : ajouter / modifier / supprimer, permissions) ------
let produitEnEdition = null;
let produitsCache = [];

function prixSaisiVersMineures(valeur) {
  // La saisie est dans la monnaie d'affichage ; on convertit en unités mineures.
  const nombre = parseFloat(valeur);
  if (Number.isNaN(nombre) || nombre < 0) return null;
  return Math.round(nombre * (etat.monnaie.divisions || 1));
}

function prixPublicDepuisAchat(achatMin) {
  const coeff = etat.monnaie.coefficient_prix_public || { numerateur: 131, denominateur: 100 };
  const num = coeff.numerateur || 131;
  const den = coeff.denominateur || 100;
  if (!achatMin || achatMin <= 0) return 0;
  return Math.floor((achatMin * num + Math.floor(den / 2)) / den);
}

let prixVenteSaisiALaMain = false;

function appliquerPrixPublicDepuisAchat() {
  if (prixVenteSaisiALaMain) return;
  const achat = prixSaisiVersMineures($("p-prix-achat").value);
  if (achat === null) return;
  const publicMin = prixPublicDepuisAchat(achat);
  const divisions = etat.monnaie.divisions || 1;
  $("p-prix-vente").value = publicMin ? String(publicMin / divisions) : "";
}

function remplirSelectFournisseurs(identifiant, fournisseurs, placeholder) {
  // Le choix en cours est conservé et la liste n'est reconstruite que si elle
  // a réellement changé : un rafraîchissement ne doit ni vider la sélection
  // ni refermer le menu que l'opérateur est en train d'ouvrir.
  const select = $(identifiant);
  if (!select) return;
  const signature = placeholder + "|" +
    fournisseurs.map((f) => f.id + ":" + f.nom).join("|");
  if (select.dataset.signature === signature) return;
  select.dataset.signature = signature;
  const choisi = select.value;
  select.innerHTML = "<option value=''>" + echapper(placeholder) + "</option>" +
    fournisseurs.map((f) => (
      "<option value='" + f.id + "'>" + echapper(f.nom) + "</option>"
    )).join("");
  if (choisi) select.value = choisi;
}

function remplirSelectFournisseurProduit(fournisseurs) {
  remplirSelectFournisseurs("p-fournisseur", fournisseurs, "Fournisseur (facultatif)");
}

async function chargerFournisseursPourFormulaire() {
  try {
    const fournisseurs = await api("/fournisseurs");
    remplirSelectFournisseurProduit(fournisseurs);
  } catch (_) { /* facultatif */ }
}

async function chargerFormes() {
  const datalist = $("liste-formes");
  if (!datalist) return;
  try {
    const formesListe = await api("/formes");
    datalist.innerHTML = formesListe.map((f) =>
      "<option value=\"" + echapper(f.nom) + "\">"
    ).join("");
  } catch (_erreur) {
    datalist.innerHTML = "";
  }
}

async function ajouterFormeCatalogue() {
  const nom = $("p-forme").value.trim();
  if (!nom) {
    afficherToast("Saisissez une forme avant de l'ajouter.", true);
    return;
  }
  try {
    await api("/formes", { method: "POST", body: JSON.stringify({ nom }) });
    afficherToast("Forme « " + nom + " » ajoutée ✓");
    await chargerFormes();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function chargerProduits() {
  try {
    // Le champ prix d'achat n'est montré qu'aux comptes autorisés : sans la
    // permission « voir_prix_achat », l'API ne renvoie déjà pas ce coût.
    $("p-prix-achat").classList.toggle("cache", !peutVoirCouts());
    await chargerFormes();
    // Le sélecteur « Fournisseur » de la fiche produit doit refléter la base
    // des fournisseurs existants (et non rester vide).
    await chargerFournisseursPourFormulaire();
    produitsCache = await api("/medicaments");
    $("liste-produits").innerHTML = produitsCache.map((m) => {
      // Les coûts (achat, marge) ne sont montrés qu'aux comptes autorisés :
      // sans la permission, l'API ne renvoie même pas le prix d'achat.
      const avecCouts = peutVoirCouts();
      const marge = avecCouts ? m.prix_vente_min - m.prix_achat_min : 0;
      const margePourcent = avecCouts && m.prix_achat_min > 0 ? Math.round(marge / m.prix_achat_min * 100) : 0;
      return (
        "<li>" +
        "<div class='infos'><div class='nom'>" + echapper(m.nom) +
        (m.liste === "stupéfiants" ? " ⚠" : "") + "</div>" +
        "<div class='detail'>" + echapper(m.code) +
        (m.liste ? " · " + echapper(libelleListe(m.liste)) : "") +
        (m.dci ? " · DCI : " + echapper(m.dci.slice(0, 80)) : "") +
        (avecCouts ? " · achat " + formaterPrix(m.prix_achat_min) : "") +
        " · vente " + formaterPrix(m.prix_vente_min) +
        (avecCouts ? " · marge " + formaterPrix(marge) + " (" + margePourcent + " %)" : "") +
        " · stock " + m.stock + " (seuil " + m.seuil_alerte + ")" +
        (m.fournisseur_nom ? " · fournisseur : " + echapper(m.fournisseur_nom) : "") +
        (m.numero_lot ? " · lot " + echapper(m.numero_lot) : "") +
        (m.date_peremption ? " · péremption " + m.date_peremption : "") +
        "</div></div>" +
        "<button data-editer-produit='" + m.id + "' title='Modifier'>✏️</button>" +
        "<button data-supprimer-produit='" + m.id + "' title='Supprimer'>🗑</button>" +
        "</li>"
      );
    }).join("");
    if (produitsCache.length === 0) {
      $("liste-produits").innerHTML = "<li class='sous-titre'>Aucun produit.</li>";
    }
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

function figerChampsStock(figer) {
  // Sur une fiche existante, stock / lot / péremption ne réécrivent pas les lots.
  for (const id of ["p-stock", "p-lot", "p-peremption"]) {
    $(id).readOnly = figer;
    $(id).disabled = figer;
  }
}

function viderFormulaireProduit() {
  produitEnEdition = null;
  prixVenteSaisiALaMain = false;
  figerChampsStock(false);
  $("mode-produits").textContent = "Nouveau produit";
  $("bouton-produit").textContent = "➕ Ajouter le produit";
  $("bouton-annuler-produit").classList.add("cache");
  // Le prix d'achat n'est pas proposé aux comptes sans « voir_prix_achat » :
  // ils ne doivent ni le voir ni l'envoyer (coût interne).
  $("p-prix-achat").classList.toggle("cache", !peutVoirCouts());
  for (const id of ["p-code", "p-nom", "p-dosage", "p-forme", "p-prix-achat", "p-prix-vente", "p-stock", "p-seuil", "p-lot", "p-peremption"]) {
    $(id).value = "";
  }
  $("p-fournisseur").value = "";
  $("p-liste").value = "";
  $("p-tva").value = "";
  $("p-dci").value = "";
}

function editerProduit(identifiant) {
  const produit = produitsCache.find((m) => String(m.id) === String(identifiant));
  if (!produit) return;
  produitEnEdition = identifiant;
  figerChampsStock(true);
  $("mode-produits").textContent = "Modification : " + produit.nom + " (" + produit.code + ")";
  $("bouton-produit").textContent = "💾 Enregistrer les modifications";
  $("bouton-annuler-produit").classList.remove("cache");
  $("p-code").value = produit.code;
  $("p-nom").value = produit.nom;
  $("p-dosage").value = produit.dosage || "";
  $("p-forme").value = produit.forme || "";
  // Sans « voir_prix_achat », le champ d'achat est masqué : le prix d'achat
  // existant reste inchangé à l'enregistrement.
  $("p-prix-achat").classList.toggle("cache", !peutVoirCouts());
  if (peutVoirCouts()) {
    $("p-prix-achat").value = (produit.prix_achat_min / (etat.monnaie.divisions || 1)).toString();
  } else {
    $("p-prix-achat").value = "";
  }
  $("p-prix-vente").value = (produit.prix_vente_min / (etat.monnaie.divisions || 1)).toString();
  prixVenteSaisiALaMain = true;
  $("p-stock").value = produit.stock;
  $("p-seuil").value = produit.seuil_alerte;
  $("p-fournisseur").value = produit.fournisseur_id ? String(produit.fournisseur_id) : "";
  $("p-lot").value = produit.numero_lot || "";
  $("p-peremption").value = produit.date_peremption || "";
  $("p-liste").value = produit.liste || "";
  $("p-tva").value = produit.tva_taux > 0 ? produit.tva_taux : "";
  $("p-dci").value = produit.dci || "";
  window.scrollTo({ top: 0, behavior: "smooth" });
}

async function enregistrerProduit(evenement) {
  evenement.preventDefault();
  const prixVente = prixSaisiVersMineures($("p-prix-vente").value);
  if (prixVente === null) { afficherToast("Prix de vente invalide.", true); return; }
  const corps = {
    code: $("p-code").value.trim(),
    nom: $("p-nom").value.trim(),
    dosage: $("p-dosage").value.trim(),
    forme: $("p-forme").value.trim(),
    prix_vente_min: prixVente,
    stock: parseInt($("p-stock").value || "0", 10),
    seuil_alerte: parseInt($("p-seuil").value || "5", 10),
    fournisseur_id: $("p-fournisseur").value ? parseInt($("p-fournisseur").value, 10) : null,
    numero_lot: $("p-lot").value.trim(),
    date_peremption: $("p-peremption").value,
    liste: $("p-liste").value,
    tva_taux: parseInt($("p-tva").value || "-1", 10),
    dci: $("p-dci").value.trim(),
  };
  // Sans « voir_prix_achat », le prix d'achat n'est ni lu ni modifié :
  // à la création il vaut 0 (le prix public est saisi à la main), en
  // modification il n'est pas envoyé (le serveur le conserve).
  if (peutVoirCouts() || produitEnEdition === null) {
    corps.prix_achat_min = peutVoirCouts()
      ? (prixSaisiVersMineures($("p-prix-achat").value) ?? 0)
      : 0;
  }
  try {
    if (produitEnEdition === null) {
      await api("/medicaments", { method: "POST", body: JSON.stringify(corps) });
      afficherToast("Produit ajouté ✓");
    } else {
      const modification = { ...corps };
      // Le stock réel et l'identité des lots ne passent pas par la fiche.
      delete modification.stock;
      delete modification.numero_lot;
      delete modification.date_peremption;
      await api("/medicaments/" + produitEnEdition, { method: "PUT", body: JSON.stringify(modification) });
      afficherToast("Produit modifié ✓");
    }
    viderFormulaireProduit();
    chargerProduits();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function supprimerProduit(identifiant, bouton) {
  // Double-clic de sécurité (plus léger qu'une boîte de dialogue).
  if (bouton.dataset.confirme === "1") {
    try {
      await api("/medicaments/" + identifiant, { method: "DELETE" });
      afficherToast("Produit supprimé ✓");
      chargerProduits();
    } catch (erreur) {
      afficherToast(erreur.message, true);
    }
    return;
  }
  bouton.dataset.confirme = "1";
  bouton.textContent = "⚠ sûr ?";
  setTimeout(() => { bouton.dataset.confirme = "0"; bouton.textContent = "🗑"; }, 4000);
}

// --- Fournisseurs (module « fournisseurs ») ---------------------------------
let fournisseurEnEdition = null;

async function chargerFournisseurs() {
  try {
    const fournisseurs = await api("/fournisseurs");
    chargerFournisseurs.cache = fournisseurs;
    // Un ajout / une modification ici doit aussi apparaître dans le sélecteur
    // de la fiche produit (onglet Produits), sans recharger la page.
    remplirSelectFournisseurProduit(fournisseurs);
    $("liste-fournisseurs").innerHTML = fournisseurs.map((f) => (
      "<li><div class='infos'><div class='nom'>" + echapper(f.nom) +
      (f.ifu_actif ? "" : " (IFU désactivé)") + "</div>" +
      "<div class='detail'>" + echapper(f.telephone) + (f.email ? " · " + echapper(f.email) : "") +
      " · AIB " + (f.ifu_actif
        ? etat.fiscalite.aib_marchandises_ifu_pourcent + " %"
        : etat.fiscalite.aib_sans_ifu_pourcent + " %") +
      "</div></div>" +
      "<button data-editer-fournisseur='" + f.id + "'>✏️</button>" +
      "<button data-supprimer-fournisseur='" + f.id + "'>🗑</button></li>"
    )).join("");
    if (fournisseurs.length === 0) {
      $("liste-fournisseurs").innerHTML = "<li class='sous-titre'>Aucun fournisseur.</li>";
    }
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

function editerFournisseur(identifiant) {
  const fournisseur = (chargerFournisseurs.cache || []).find((f) => String(f.id) === String(identifiant));
  if (!fournisseur) { afficherToast("Fournisseur introuvable — rafraîchissez.", true); return; }
  fournisseurEnEdition = identifiant;
  $("mode-fournisseur").textContent = "Modification : " + fournisseur.nom;
  $("bouton-fournisseur").textContent = "💾 Enregistrer";
  $("f-nom").value = fournisseur.nom;
  $("f-tel").value = fournisseur.telephone || "";
  $("f-email").value = fournisseur.email || "";
  $("f-ifu").checked = fournisseur.ifu_actif !== 0;
}

async function enregistrerFournisseur(evenement) {
  evenement.preventDefault();
  const corps = {
    nom: $("f-nom").value.trim(),
    telephone: $("f-tel").value.trim(),
    email: $("f-email").value.trim(),
    ifu_actif: $("f-ifu").checked,
  };
  try {
    if (fournisseurEnEdition === null) {
      await api("/fournisseurs", { method: "POST", body: JSON.stringify(corps) });
      afficherToast("Fournisseur ajouté ✓");
    } else {
      await api("/fournisseurs/" + fournisseurEnEdition, { method: "PUT", body: JSON.stringify(corps) });
      afficherToast("Fournisseur modifié ✓");
    }
    fournisseurEnEdition = null;
    $("mode-fournisseur").textContent = "Nouveau fournisseur";
    $("bouton-fournisseur").textContent = "➕ Ajouter le fournisseur";
    $("f-nom").value = ""; $("f-tel").value = ""; $("f-email").value = "";
    $("f-ifu").checked = true;
    chargerFournisseurs();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function supprimerFournisseur(identifiant, bouton) {
  if (bouton.dataset.confirme === "1") {
    try {
      await api("/fournisseurs/" + identifiant, { method: "DELETE" });
      afficherToast("Fournisseur supprimé ✓");
      chargerFournisseurs();
    } catch (erreur) {
      afficherToast(erreur.message, true);
    }
    return;
  }
  bouton.dataset.confirme = "1";
  bouton.textContent = "⚠ sûr ?";
  setTimeout(() => { bouton.dataset.confirme = "0"; bouton.textContent = "🗑"; }, 4000);
}

// --- Commandes fournisseurs + suggestion de fin de journée ---------------------
let suggestionsCache = [];

let fournisseursSuggestions = [];

// Grossiste choisi pour toutes les lignes ; les lignes qui pointent ailleurs
// sont des exceptions (rupture, non disponibilité) signalées à l'écran.
let grossisteGlobal = "";

// Dès que l'opérateur touche au formulaire de commande, le rafraîchissement
// automatique (10 s) est suspendu : il ne doit jamais perdre une quantité, une
// ligne décochée ou un grossiste choisi pendant qu'il travaille.
let commandesModifiees = false;

// Brouillon en cours de modification dans le formulaire « commande libre ».
// null = création d'une nouvelle commande ; un identifiant = édition.
let commandeEnEdition = null;
let fournisseurEdition = null;

function optionsFournisseursSuggestion(selectionId) {
  const vide = "<option value=''>Choisir le grossiste…</option>";
  return vide + fournisseursSuggestions.map((f) => (
    "<option value='" + f.id + "'" +
    (selectionId && String(selectionId) === String(f.id) ? " selected" : "") +
    ">" + echapper(f.nom) + "</option>"
  )).join("");
}

function nomFournisseur(identifiant) {
  const fournisseur = fournisseursSuggestions.find((f) => String(f.id) === String(identifiant));
  return fournisseur ? fournisseur.nom : "";
}

function appliquerGrossisteGlobal(identifiant) {
  if (!identifiant) {
    // Revenir à « Choisir un grossiste… » ne doit pas vider les lignes :
    // le bouton « Grossistes habituels » sert à cela, ligne par ligne.
    $("grossiste-global").value = grossisteGlobal;
    return;
  }
  grossisteGlobal = String(identifiant);
  let modifiees = 0;
  for (const li of document.querySelectorAll("#liste-suggestions .suggestion-ligne")) {
    const select = li.querySelector("[data-fournisseur-suggestion]");
    if (!select) continue;
    if (select.value !== grossisteGlobal) {
      select.value = grossisteGlobal;
      modifiees++;
    }
  }
  resumerCommandesSuggestions();
  if (grossisteGlobal) {
    const nom = nomFournisseur(grossisteGlobal);
    afficherToast("Toutes les lignes chez " + nom + " ✓" +
      (modifiees ? " (" + modifiees + " ligne(s) ajustée(s))" : ""));
  }
}

function repartirGrossistesHabituels() {
  grossisteGlobal = "";
  $("grossiste-global").value = "";
  for (const li of document.querySelectorAll("#liste-suggestions .suggestion-ligne")) {
    const select = li.querySelector("[data-fournisseur-suggestion]");
    if (select) select.value = li.dataset.fournisseurHabituel || "";
  }
  resumerCommandesSuggestions();
  afficherToast("Grossistes habituels rétablis ✓");
}

function resumerCommandesSuggestions() {
  const parGrossiste = new Map();
  let cochees = 0;
  let sansGrossiste = 0;
  for (const li of document.querySelectorAll("#liste-suggestions .suggestion-ligne")) {
    const inclure = li.querySelector("[data-inclure-suggestion]");
    const select = li.querySelector("[data-fournisseur-suggestion]");
    const identifiant = select ? select.value : "";
    // Une ligne chez un autre grossiste que le choix global est une exception
    // assumée (produit en rupture chez le grossiste principal).
    li.classList.toggle(
      "exception-grossiste",
      Boolean(inclure && inclure.checked && grossisteGlobal && identifiant && identifiant !== grossisteGlobal),
    );
    if (!inclure || !inclure.checked) continue;
    cochees++;
    if (!identifiant) {
      sansGrossiste++;
      continue;
    }
    const entree = parGrossiste.get(identifiant) || {
      nom: nomFournisseur(identifiant), lignes: 0,
    };
    entree.lignes++;
    parGrossiste.set(identifiant, entree);
  }
  const resume = $("resume-commandes-suggestions");
  if (!resume) return;
  if (suggestionsCache.length === 0) {
    resume.textContent = "";
    resume.classList.remove("avertissement");
    return;
  }
  const morceaux = [...parGrossiste.values()]
    .sort((a, b) => b.lignes - a.lignes)
    .map((e) => e.nom + " (" + e.lignes + " ligne" + (e.lignes > 1 ? "s" : "") + ")");
  let texte;
  if (cochees === 0) {
    texte = "Aucune ligne cochée.";
  } else if (morceaux.length === 0) {
    texte = "Aucun grossiste choisi pour les lignes cochées.";
  } else {
    texte = "Commande(s) à créer : " + morceaux.join(" · ");
  }
  if (sansGrossiste > 0) {
    texte += " — ⚠ " + sansGrossiste + " ligne(s) cochée(s) sans grossiste.";
  }
  resume.textContent = texte;
  resume.classList.toggle("avertissement", sansGrossiste > 0);
}

async function chargerCommandes() {
  $("resultat-commandes").textContent = "";
  try {
    const [suggestions, commandes, fournisseurs] = await Promise.all([
      api("/suggestions"),
      api("/commandes"),
      api("/fournisseurs"),
    ]);
    suggestionsCache = suggestions;
    fournisseursSuggestions = fournisseurs;
    const optionsF = "<option value=''>Fournisseur…</option>" +
      fournisseurs.map((f) => "<option value='" + f.id + "'>" + echapper(f.nom) + "</option>").join("");
    $("import-fournisseur").innerHTML = optionsF;
    if ($("libre-fournisseur")) {
      const fournisseurChoisi = commandeEnEdition ? fournisseurEdition : $("libre-fournisseur").value;
      $("libre-fournisseur").innerHTML = optionsF;
      if (fournisseurChoisi) $("libre-fournisseur").value = String(fournisseurChoisi);
    }

    // Le choix « tout chez un même grossiste » se fait une fois pour toutes
    // les lignes ; chaque ligne peut ensuite être changée (rupture).
    $("grossiste-global").innerHTML =
      "<option value=''>Choisir un grossiste…</option>" +
      fournisseurs.map((f) => "<option value='" + f.id + "'>" + echapper(f.nom) + "</option>").join("");
    grossisteGlobal = "";
    const habituels = suggestionsCache.map((s) => s.fournisseur_id);
    if (habituels.length > 0 && habituels.every((id) => id && String(id) === String(habituels[0]))) {
      grossisteGlobal = String(habituels[0]);
      $("grossiste-global").value = grossisteGlobal;
    }
    $("barre-grossiste-suggestions").classList.toggle("cache", suggestionsCache.length === 0);

    $("liste-suggestions").innerHTML = suggestionsCache.map((s) => (
      "<li class='suggestion-ligne' data-medicament='" + s.medicament_id + "'" +
      " data-fournisseur-habituel='" + (s.fournisseur_id || "") + "'>" +
      "<label class='case-a-cocher'><input type='checkbox' data-inclure-suggestion checked title='Commander (décocher = rupture, non commandé)'></label>" +
      "<div class='infos'><div class='nom'>" + echapper(s.nom) + " <span class='detail'>(" + echapper(s.code) + ")</span></div>" +
      "<div class='detail'>stock " + s.stock + " · ventes 7 j : " + s.ventes_7j +
      " · besoin " + s.besoin + "</div>" +
      "<div class='champs-suggestion'>" +
      "<input type='number' min='1' class='saisie-quantite' data-qte-suggestion value='" + s.a_commander + "' title='Quantité'>" +
      "<select data-fournisseur-suggestion>" + optionsFournisseursSuggestion(s.fournisseur_id) + "</select>" +
      "<span class='badge-exception' title='Ce produit sera commandé chez un autre grossiste que le choix global'>autre grossiste</span>" +
      "</div></div></li>"
    )).join("");
    if (suggestionsCache.length === 0) {
      $("liste-suggestions").innerHTML = "<li class='sous-titre'>Rien à commander : le stock couvre les besoins 🎉</li>";
    }
    $("bouton-creer-commandes").classList.toggle("cache", suggestionsCache.length === 0);
    resumerCommandesSuggestions();

    const relances = commandes.filter((c) => c.en_retard);
    $("resume-relances").textContent = relances.length
      ? relances.length + " commande(s) envoyée(s) depuis plus de 7 jours, sans réception."
      : "";
    $("liste-commandes").innerHTML = commandes.map((c) => (
      "<li class='" + (c.statut === "recue" ? "vente-annulee" : "") + "'>" +
      "<div class='infos'><div class='nom'>n° " + c.id + " · " + echapper(c.fournisseur_nom) +
      (c.en_retard ? " · à relancer" : "") + "</div>" +
      "<div class='detail'>" + c.cree_le.slice(0, 16).replace("T", " ") + " · " + c.nb_lignes +
      " ligne(s) · " + c.nb_articles + " article(s) · " + c.statut + "</div></div>" +
      "<button data-detail-commande='" + c.id + "'>👁</button>" +
      "<button data-exporter-commande='" + c.id + "' title='Exporter CSV'>⬇</button>" +
      (c.statut === "brouillon" ? "<button data-modifier-commande='" + c.id + "' title='Modifier le brouillon (grossiste, quantités, articles)'>✏️</button>" : "") +
      (c.statut === "brouillon" ? "<button data-statut-commande='" + c.id + "' data-statut='envoyee' title='Marquer envoyée'>✉️</button>" : "") +
      (c.statut === "envoyee" ? "<button data-receptionner-commande='" + c.id + "' title='Réceptionner (lot et péremption obligatoires)'>📥</button>" : "") +
      (c.statut === "brouillon" ? "<button data-supprimer-commande='" + c.id + "'>🗑</button>" : "") +
      "</li>"
    )).join("");
    if (commandes.length === 0) {
      $("liste-commandes").innerHTML = "<li class='sous-titre'>Aucune commande pour l'instant.</li>";
    }
    // Le formulaire vient d'être reconstruit avec les valeurs du serveur.
    // Une édition de brouillon en cours reste protégée du rafraîchissement.
    commandesModifiees = commandeEnEdition !== null;
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function creerCommandesSuggestions() {
  // L'opérateur a ajusté / refusé / choisi le grossiste ligne par ligne.
  const parFournisseur = {};
  const noms = {};
  for (const li of document.querySelectorAll("#liste-suggestions .suggestion-ligne")) {
    const inclure = li.querySelector("[data-inclure-suggestion]");
    if (!inclure || !inclure.checked) continue;
    const quantite = parseInt(li.querySelector("[data-qte-suggestion]").value, 10);
    const fournisseurId = parseInt(li.querySelector("[data-fournisseur-suggestion]").value, 10);
    const medicamentId = parseInt(li.dataset.medicament, 10);
    if (!quantite || quantite <= 0) {
      afficherToast("Quantité invalide sur une ligne cochée.", true);
      return;
    }
    if (!fournisseurId) {
      afficherToast("Choisissez un grossiste pour chaque ligne cochée (UBIPHARM, LABOREX…).", true);
      return;
    }
    const select = li.querySelector("[data-fournisseur-suggestion]");
    const nom = select.options[select.selectedIndex].textContent;
    noms[fournisseurId] = nom;
    (parFournisseur[fournisseurId] = parFournisseur[fournisseurId] || []).push({
      medicament_id: medicamentId,
      quantite,
    });
  }
  const ids = Object.keys(parFournisseur);
  if (ids.length === 0) {
    afficherToast("Aucune ligne sélectionnée.", true);
    return;
  }
  const memoriser = $("memoriser-fournisseur-suggestions").checked;
  const crees = [];
  for (const fournisseurId of ids) {
    try {
      await api("/commandes", {
        method: "POST",
        body: JSON.stringify({
          fournisseur_id: parseInt(fournisseurId, 10),
          lignes: parFournisseur[fournisseurId],
          memoriser_fournisseur: memoriser,
        }),
      });
      crees.push(noms[fournisseurId]);
    } catch (erreur) {
      afficherToast(erreur.message, true);
      return;
    }
  }
  afficherToast("Commandes créées : " + crees.join(", ") + " ✓");
  chargerCommandes();
}

async function changerStatutCommande(identifiant, statut) {
  try {
    await api("/commandes/" + identifiant + "/statut", {
      method: "POST",
      body: JSON.stringify({ statut }),
    });
    if (commandeEnEdition && String(commandeEnEdition) === String(identifiant)) {
      reinitialiserFormulaireLibre();
    }
    afficherToast(statut === "recue" ? "Commande reçue — stock entré ✓" : "Commande marquée envoyée ✓");
    chargerCommandes();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function supprimerCommande(identifiant, bouton) {
  if (bouton.dataset.confirme === "1") {
    try {
      await api("/commandes/" + identifiant, { method: "DELETE" });
      if (commandeEnEdition && String(commandeEnEdition) === String(identifiant)) {
        reinitialiserFormulaireLibre();
      }
      afficherToast("Commande supprimée ✓");
      chargerCommandes();
    } catch (erreur) {
      afficherToast(erreur.message, true);
    }
    return;
  }
  bouton.dataset.confirme = "1";
  bouton.textContent = "⚠ sûr ?";
  setTimeout(() => { bouton.dataset.confirme = "0"; bouton.textContent = "🗑"; }, 4000);
}

async function chargerDetailCommande(identifiant) {
  try {
    const c = await api("/commandes/" + identifiant);
    const lignes = c.lignes.map((l) => (
      "<li><div class='infos'><div class='nom'>" + echapper(l.nom) + "</div>" +
      "<div class='detail'>" + echapper(l.code) + "</div></div>" +
      "<span>× " + l.quantite + "</span></li>"
    )).join("");
    $("resultat-commandes").innerHTML =
      "<div class='carte'><h3>Commande n° " + c.id + " — " + echapper(c.fournisseur_nom) + "</h3>" +
      "<p class='detail'>Statut : " + c.statut + " · créée le " + c.cree_le.slice(0, 16).replace("T", " ") + "</p>" +
      "<ul class='liste'>" + lignes + "</ul></div>";
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Réception guidée (quantités réelles + lot/péremption, un ou plusieurs lots) --
function htmlLigneLot(valeurs) {
  // Une ligne de lot : quantité + n° de lot + péremption + prix facultatifs
  // (chantier K). Chaque lot reçu devient une ligne distincte envoyée au
  // backend (un lot par ligne). Le prix public est TOUJOURS saisissable ;
  // l'achat et le HT seulement avec « voir_prix_achat ».
  // Chantier O (issue #42) : chaque champ porte son LIBELLÉ visible au-dessus
  // et chaque lot forme son propre bloc (bordure, voir style.css).
  valeurs = valeurs || {};
  return (
    "<div class='lot-reception' data-lot-reception>" +
    "<label class='champ'>Quantité" +
    "<input class='saisie-quantite' type='number' min='1' value='" + (valeurs.quantite || "") + "' data-quantite-reception>" +
    "</label>" +
    "<label class='champ'>N° de lot" +
    "<input class='saisie-lot' value='" + echapper(valeurs.numero_lot || "") + "' data-champ-lot-reception>" +
    "</label>" +
    "<label class='champ'>Péremption" +
    "<input class='saisie-peremption' type='date' value='" + (valeurs.date_peremption || "") + "' data-peremption-reception>" +
    "</label>" +
    (peutVoirCouts()
      ? "<label class='champ'>Achat (FCFA)" +
        "<input class='saisie-prix' type='number' min='0' placeholder='Facultatif' data-achat-reception>" +
        "</label>"
      : "") +
    "<label class='champ'>Prix public (FCFA)" +
    "<input class='saisie-prix' type='number' min='0' placeholder='Facultatif' data-pp-reception>" +
    "</label>" +
    (peutVoirCouts()
      ? "<label class='champ'>Montant HT (FCFA)" +
        "<input class='saisie-prix' type='number' min='0' placeholder='Facultatif' data-ht-reception>" +
        "</label>"
      : "") +
    "<label class='champ'>TVA" +
    "<select data-tva-mode-reception>" +
    "<option value='produit'>Taux du produit</option>" +
    "<option value='exonere'>Exonéré</option>" +
    "<option value='explicite'>Taux saisi…</option>" +
    "</select></label>" +
    "<label class='champ cache' data-tva-explicite-bloc-reception>TVA % " +
    "<input class='saisie-prix' type='number' min='1' max='100' placeholder='ex. 18' data-tva-explicite-reception>" +
    "</label>" +
    "</div>"
  );
}

function majTotalReception(ligne) {
  // Le total reçu de la ligne, comparé au commandé : avertissement (⚠) si
  // différent, jamais bloquant (seule chaque quantité > 0 est exigée).
  const commande = parseInt(ligne.dataset.commande, 10) || 0;
  let total = 0;
  for (const champ of ligne.querySelectorAll("[data-quantite-reception]")) {
    total += parseInt(champ.value || "0", 10);
  }
  const affichage = ligne.querySelector("[data-total-reception]");
  if (!affichage) return;
  affichage.textContent = "reçu : " + total + " / commandé " + commande + (total === commande ? " ✓" : " ⚠");
  affichage.className = "total-reception" + (total === commande ? "" : " avertissement");
}

function ajouterLot(identifiant) {
  // Une ligne de lot de plus pour le produit (commande reçue en plusieurs lots).
  const ligne = document.querySelector('[data-ligne-reception][data-medicament="' + identifiant + '"]');
  if (!ligne) return;
  ligne.querySelector(".lots-reception").insertAdjacentHTML("beforeend", htmlLigneLot({}));
  majTotalReception(ligne);
}

async function ouvrirReception(identifiant) {
  try {
    const c = await api("/commandes/" + identifiant);
    $("reception-commande").innerHTML =
      "<div class='carte' id='reception-formulaire'>" +
      "<h3>📥 Réception de la commande n° " + c.id + " — " + echapper(c.fournisseur_nom) + "</h3>" +
      "<p class='sous-titre'>Saisir la quantité réellement livrée, le lot et la péremption. " +
      "Un article reçu en plusieurs lots : « + Ajouter un lot ». Prix facultatifs : " +
      "le prix public (PP) est toujours saisissable, l'achat et le montant HT avec " +
      "« voir_prix_achat » ; TVA, AIB et TTC sont calculés à la validation.</p>" +
      "<label>Remplir depuis un CSV (code;quantite;lot;peremption) — plusieurs lignes du même code créent plusieurs lots : " +
      "<input type='file' id='fichier-reception' accept='.csv,text/csv'></label>" +
      c.lignes.map((l) => (
        "<li class='detail' data-ligne-reception data-medicament='" + l.medicament_id + "' data-commande='" + l.quantite + "'>" +
        "<div class='nom'>" + echapper(l.nom) + " (" + echapper(l.code) + ") — commandé : " + l.quantite + "</div>" +
        "<div class='lots-reception'>" + htmlLigneLot({ quantite: l.quantite }) + "</div>" +
        "<div class='total-reception' data-total-reception>reçu : " + l.quantite + " / commandé " + l.quantite + " ✓</div>" +
        "<button class='bouton-lot' data-ajouter-lot='" + l.medicament_id + "'>+ Ajouter un lot</button>" +
        "</li>"
      )).join("") +
      "<button id='bouton-valider-reception' class='principal' data-commande='" + c.id + "'>✅ Valider la réception (entrée en stock)</button>" +
      "<button onclick=\"document.getElementById('reception-commande').innerHTML=''\">✕ Fermer</button>" +
      "</div>";
    $("reception-commande").scrollIntoView({ behavior: "smooth" });
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function validerReception(identifiant) {
  // Une ligne envoyée PAR LOT : le backend traite chaque lot séparément.
  // Une ligne de lot entièrement vide est ignorée ; un lot rempli exige une
  // quantité > 0. Un total différent du commandé avertit, sans bloquer.
  // Les prix facultatifs (achat, PP, HT) suivent chaque lot : vide = non envoyé.
  const lignes = [];
  let ecart = false;
  for (const bloc of document.querySelectorAll("[data-ligne-reception]")) {
    const commande = parseInt(bloc.dataset.commande, 10) || 0;
    let total = 0;
    for (const lotBloc of bloc.querySelectorAll("[data-lot-reception]")) {
      const quantiteTexte = lotBloc.querySelector("[data-quantite-reception]").value.trim();
      const lot = lotBloc.querySelector("[data-champ-lot-reception]").value.trim();
      const peremption = lotBloc.querySelector("[data-peremption-reception]").value;
      const achat = prixSaisiVersMineures(lotBloc.querySelector("[data-achat-reception]")?.value || "");
      const pp = prixSaisiVersMineures(lotBloc.querySelector("[data-pp-reception]")?.value || "");
      const ht = prixSaisiVersMineures(lotBloc.querySelector("[data-ht-reception]")?.value || "");
      const modeTva = lotBloc.querySelector("[data-tva-mode-reception]");
      if (!quantiteTexte && !lot && !peremption && achat === null && pp === null && ht === null
          && (!modeTva || modeTva.value === "produit")) continue;  // ligne de lot inutilisée
      const quantite = parseInt(quantiteTexte, 10);
      if (!quantite || quantite <= 0) {
        afficherToast("Quantité invalide pour un lot (chaque lot reçu doit être > 0).", true);
        return;
      }
      total += quantite;
      const ligne = {
        medicament_id: parseInt(bloc.dataset.medicament, 10),
        quantite,
        numero_lot: lot,
        date_peremption: peremption,
      };
      if (achat !== null) ligne.prix_achat_min = achat;
      if (pp !== null) ligne.prix_vente_min = pp;
      if (ht !== null) ligne.montant_ht_min = ht;
      const tvaLigne = lireTvaLigne(
        modeTva,
        lotBloc.querySelector("[data-tva-explicite-reception]"),
      );
      if (tvaLigne === false) return;
      if (tvaLigne !== null) ligne.tva_ligne = tvaLigne;
      lignes.push(ligne);
    }
    if (total !== commande) ecart = true;
  }
  if (lignes.length === 0) {
    afficherToast("Aucun lot saisi : rien à réceptionner.", true);
    return;
  }
  try {
    const reponse = await api("/commandes/" + identifiant + "/receptionner", {
      method: "POST",
      body: JSON.stringify({ lignes }),
    });
    afficherToast("Réception enregistrée — stock entré ✓"
      + (ecart ? " (quantité différente du commandé : avertissement non bloquant)" : "")
      + formaterFiscal(reponse.fiscal));
    $("reception-commande").innerHTML = "";
    chargerCommandes();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- CSV : téléchargement, parsing, import -------------------------------------
async function telechargerCsv(chemin, nomFichier) {
  try {
    const reponse = await fetch("/api" + chemin, {
      headers: { Authorization: "Bearer " + etat.jeton },
    });
    if (!reponse.ok) { afficherToast("Export impossible.", true); return; }
    const blob = await reponse.blob();
    const lien = document.createElement("a");
    lien.href = URL.createObjectURL(blob);
    lien.download = nomFichier;
    lien.click();
    URL.revokeObjectURL(lien.href);
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

function parserCsv(texte) {
  // Format attendu : entête facultative (première cellule « code »), séparateur « ; ».
  const lignes = texte.split(/\r?\n/).filter((l) => l.trim() !== "");
  const resultat = lignes.map((l) => l.split(";").map((c) => c.trim()));
  if (resultat.length > 0 && resultat[0][0].toLowerCase() === "code") {
    resultat.shift();
  }
  return resultat;
}

async function importerCommandeCsv() {
  const fichier = $("fichier-import-commande");
  const fournisseurId = parseInt($("import-fournisseur").value || "0", 10);
  if (!fournisseurId) { afficherToast("Choisissez d'abord le fournisseur.", true); return; }
  if (!fichier.files.length) return;
  const texte = await fichier.files[0].text();
  const lignes = parserCsv(texte);
  if (lignes.length === 0) { afficherToast("CSV vide.", true); return; }
  const medicaments = await api("/medicaments");
  const parCode = new Map(medicaments.map((m) => [m.code, m.id]));
  const commande = [];
  const inconnus = [];
  for (const [code, quantiteBrute] of lignes) {
    const quantite = parseInt(quantiteBrute, 10);
    const identifiant = parCode.get(code);
    if (!identifiant) { inconnus.push(code); continue; }
    if (!quantite || quantite <= 0) { inconnus.push(code + " (quantité invalide)"); continue; }
    commande.push({ medicament_id: identifiant, quantite });
  }
  if (inconnus.length > 0) {
    afficherToast("Codes inconnus ou invalides : " + inconnus.join(", "), true);
    return;
  }
  if (commande.length === 0) { afficherToast("Aucune ligne valide.", true); return; }
  try {
    await api("/commandes", {
      method: "POST",
      body: JSON.stringify({ fournisseur_id: fournisseurId, lignes: commande }),
    });
    afficherToast("Commande importée (" + commande.length + " ligne(s)) ✓");
    fichier.value = "";
    chargerCommandes();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function importerReceptionCsv(evenement) {
  // Remplit le formulaire de réception depuis code;quantite;lot;peremption.
  // Plusieurs lignes du même code = plusieurs lots : la première ligne du CSV
  // remplit la première ligne de lot du produit, chaque ligne suivante du même
  // code AJOUTE une ligne de lot (jamais d'écrasement).
  const fichier = evenement.target.files[0];
  if (!fichier) return;
  const texte = await fichier.text();
  const lignes = parserCsv(texte);
  const blocs = document.querySelectorAll("[data-ligne-reception]");
  let commande = null;
  try {
    commande = await api("/commandes/" + $("bouton-valider-reception").dataset.commande);
  } catch (_) { /* formulaire déjà fermé */ }
  const codeVersBloc = new Map();
  if (commande) {
    for (const bloc of blocs) {
      const ligne = commande.lignes.find((l) => String(l.medicament_id) === bloc.dataset.medicament);
      if (ligne) codeVersBloc.set(ligne.code, bloc);
    }
  }
  const dejaPose = new Map();   // bloc → nombre de lignes CSV déjà posées dessus
  let remplis = 0;
  for (const [code, quantite, lot, peremption] of lignes) {
    const bloc = codeVersBloc.get(code);
    if (!bloc) continue;
    const numero = dejaPose.get(bloc) || 0;
    let lotBloc = bloc.querySelectorAll("[data-lot-reception]")[numero];
    if (!lotBloc) {
      ajouterLot(bloc.dataset.medicament);
      lotBloc = bloc.querySelectorAll("[data-lot-reception]")[numero];
    }
    lotBloc.querySelector("[data-quantite-reception]").value = quantite || "";
    lotBloc.querySelector("[data-champ-lot-reception]").value = lot || "";
    lotBloc.querySelector("[data-peremption-reception]").value = peremption || "";
    dejaPose.set(bloc, numero + 1);
    remplis += 1;
  }
  for (const bloc of blocs) majTotalReception(bloc);
  afficherToast(remplis > 0 ? "CSV appliqué : " + remplis + " ligne(s) ✓" : "Aucune ligne reconnue.", !remplis);
}

// --- Ventes, factures, annulation, analyse, export (module « ventes ») --------
// La requête d'analyse reprend les filtres remplis ; vide = tout l'historique.
function parametresFiltresVentes() {
  const correspondances = [
    ["debut", "debut"], ["fin", "fin"],
    ["produit", "produit_id"], ["client", "client_id"],
    ["operateur", "utilisateur_id"],
  ];
  const champs = [];
  for (const [suffixe, nom] of correspondances) {
    const element = $("ana-v-" + suffixe);
    if (element && element.value) champs.push(nom + "=" + encodeURIComponent(element.value));
  }
  const mode = $("ana-v-mode");
  if (mode && mode.value) champs.push("mode_paiement=" + encodeURIComponent(mode.value));
  return champs.length ? "?" + champs.join("&") : "";
}

function remplirSelection(identifiant, entres, libelleVide) {
  // Remplit un menu déroulant de filtre en conservant le choix courant.
  const selection = $(identifiant);
  const valeur = selection.value;
  selection.innerHTML = "<option value=''>" + libelleVide + "</option>" +
    entres.map((e) => "<option value='" + e.id + "'>" + echapper(e.nom) + "</option>").join("");
  if ([...selection.options].some((o) => o.value === valeur)) selection.value = valeur;
}

async function preparerFiltresVentes() {
  // Les listes de référence des filtres (produits, clients, opérateurs).
  // Si une liste n'est pas accessible, le filtre reste simplement vide.
  try {
    const medicaments = await api("/medicaments/choix");
    remplirSelection("ana-v-produit", medicaments, "Tous les produits");
  } catch (_) { /* filtre produit indisponible */ }
  try {
    const clients = await api("/clients");
    remplirSelection("ana-v-client", clients, "Tous les clients");
  } catch (_) { /* filtre client indisponible */ }
  try {
    const comptes = await api("/comptes");
    remplirSelection("ana-v-operateur", comptes, "Tous les opérateurs");
  } catch (_) { /* filtre opérateur indisponible */ }
}

async function chargerVentes() {
  await preparerFiltresVentes();
  const requete = "/analyses/ventes" + parametresFiltresVentes();
  try {
    const analyse = await api(requete);
    const t = analyse.totaux;
    // La marge n'est renvoyée par l'API qu'aux comptes avec « voir_prix_achat ».
    const margeTotale = t.marge_min === undefined ? "" : " · marge " + formaterPrix(t.marge_min);
    $("ana-v-totaux").textContent =
      t.nb_ventes + " vente(s) · total " + formaterPrix(t.total_min) +
      margeTotale + " · " + t.quantites + " article(s)";
    // Les regroupements utiles : modes de paiement, jours, produits, opérateurs.
    const groupes = [];
    if (analyse.par_mode_paiement.length) {
      groupes.push("<li><div class='infos'><div class='nom'>Paiements</div><div class='detail'>" +
        analyse.par_mode_paiement.map((m) => m.mode_paiement + " : " + m.nombre + " vente(s), " + formaterPrix(m.total_min)).join(" · ") +
        "</div></div></li>");
    }
    if (analyse.par_jour.length) {
      groupes.push("<li><div class='infos'><div class='nom'>Par jour</div><div class='detail'>" +
        analyse.par_jour.map((j) => j.jour + " : " + j.nombre + " vente(s), " + formaterPrix(j.total_min)).join(" · ") +
        "</div></div></li>");
    }
    if (analyse.par_produit.length) {
      const top = analyse.par_produit.slice(0, 5);
      groupes.push("<li><div class='infos'><div class='nom'>Meilleures ventes</div><div class='detail'>" +
        top.map((p) => echapper(p.nom) + " × " + p.quantite + " (" + formaterPrix(p.total_min) + ")").join(" · ") +
        "</div></div></li>");
    }
    if (analyse.par_operateur.length) {
      groupes.push("<li><div class='infos'><div class='nom'>Par opérateur</div><div class='detail'>" +
        analyse.par_operateur.map((o) => echapper(o.operateur) + " : " + o.nombre + " vente(s), " + formaterPrix(o.total_min)).join(" · ") +
        "</div></div></li>");
    }
    $("ana-v-groupes").innerHTML = groupes.join("");
    const ventes = analyse.ventes;
    $("liste-ventes").innerHTML = ventes.map((v) => (
      "<li class='" + (v.statut === "annulee" ? "vente-annulee" : "") + "'>" +
      "<div class='infos'><div class='nom'>" + (v.facture_numero || "—") + "</div>" +
      "<div class='detail'>" + v.cree_le.slice(0, 16).replace("T", " ") + " · " + echapper(v.vendeur) +
      (v.client_nom ? " · client : " + echapper(v.client_nom) : "") +
      " · " + v.mode_paiement +
      (v.statut === "annulee" ? " · ANNULÉE" : "") + "</div></div>" +
      "<span class='prix'>" + formaterPrix(v.total_min) + "</span>" +
      "<button data-detail-vente='" + v.id + "'>🧾</button>" +
      (v.statut === "validee" ? "<button data-annuler-vente='" + v.id + "' title='Annuler (retour)'>↩</button>" : "") +
      "</li>"
    )).join("");
    if (ventes.length === 0) {
      $("liste-ventes").innerHTML = "<li class='sous-titre'>Aucune vente sur cette sélection.</li>";
    } else if (ventes.length >= 500) {
      $("liste-ventes").innerHTML +=
        "<li class='sous-titre'>… 500 premières ventes — affinez les filtres pour la suite.</li>";
    }
  } catch (erreur) {
    $("liste-ventes").innerHTML = "<li class='sous-titre'>❌ " + echapper(erreur.message) + "</li>";
  }
}

async function chargerDetailVente(identifiant) {
  try {
    const v = await api("/ventes/" + identifiant);
    const lignes = v.lignes.map((l) => (
      "<li><div class='infos'><div class='nom'>" + echapper(l.nom) + "</div>" +
      "<div class='detail'>" + echapper(l.code) + "</div></div>" +
      "<span>" + l.quantite + " × " + formaterPrix(l.prix_unitaire_min) + "</span></li>"
    )).join("");
    $("detail-vente").innerHTML =
      "<div class='carte facture' id='facture-a-imprimer'>" +
      "<h2>🧾 Facture interne " + echapper(v.facture_numero) + "</h2>" +
      "<p class='detail'>Date : " + v.cree_le.slice(0, 16).replace("T", " ") + "</p>" +
      "<p class='detail'>Vendeur : " + echapper(v.vendeur) + "</p>" +
      (v.client_nom ? "<p class='detail'>Client : " + echapper(v.client_nom) +
        (v.client_telephone ? " · " + echapper(v.client_telephone) : "") + "</p>" : "") +
      "<ul class='liste'>" + lignes + "</ul>" +
      "<p class='detail'>Total HT : " + formaterPrix(v.ht_min) + "</p>" +
      "<p class='detail'>TVA : " + formaterPrix(v.tva_min) + "</p>" +
      "<p class='total'>Total TTC : " + formaterPrix(v.total_min) + "</p>" +
      "<p class='detail'>Paiement : " + v.mode_paiement +
        (v.reference_paiement ? " · réf. " + echapper(v.reference_paiement) : "") + "</p>" +
      (v.statut === "annulee" ? "<p class='stock-faible'>⚠ VENTE ANNULÉE — Avoir " +
        echapper(v.avoir_numero || "—") + "</p>" : "") +
      "</div>" +
      "<button onclick='window.print()'>🖨 Imprimer la facture</button>" +
      "<button onclick=\"document.getElementById('detail-vente').innerHTML=''\">✕ Fermer</button>";
    $("detail-vente").scrollIntoView({ behavior: "smooth" });
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function annulerVente(identifiant, bouton) {
  if (bouton.dataset.confirme === "1") {
    try {
      const vente = await api("/ventes/" + identifiant + "/annuler", { method: "POST" });
      afficherToast("Vente annulée — avoir " + (vente.avoir_numero || "—") +
        " créé, stock restauré ✓");
      chargerVentes();
      $("detail-vente").innerHTML = "";
    } catch (erreur) {
      afficherToast(erreur.message, true);
    }
    return;
  }
  bouton.dataset.confirme = "1";
  bouton.textContent = "⚠ sûr ?";
  setTimeout(() => { bouton.dataset.confirme = "0"; bouton.textContent = "↩"; }, 4000);
}

async function exporterVentes() {
  // L'export reprend les filtres affichés (aucun filtre = tout l'historique).
  telechargerCsv("/export/ventes" + parametresFiltresVentes(), "ventes.csv");
}

// --- Identité de l'officine (SA-01) -------------------------------------------
// Chargée une fois par session : le rafraîchissement des comptes (10 s) ne doit
// pas réécrire le formulaire pendant que l'opérateur le remplit.
let officineChargee = false;
let licenceChargee = false;

function libelleStatutLicence(statut) {
  return ({
    en_attente: "en attente",
    active: "active",
    expiree: "expirée",
    suspendue: "suspendue",
  })[statut] || statut;
}

async function chargerLicence(force = false) {
  if (!etat.permissions.includes("gerer_acces")) return;
  if (licenceChargee && !force) return;
  try {
    const l = await api("/officine/licence");
    afficherBandeauLicence(l);
    if (!l.apercu || l.statut === "absente") {
      $("l-etat").textContent = "Aucune clé enregistrée.";
    } else {
      $("l-etat").textContent = "clé …" + l.apercu + " · " +
        libelleStatutLicence(l.statut) +
        (l.expire_le ? " · expire le " + l.expire_le : "") +
        (l.verifiee_le ? " · vérifiée le " + l.verifiee_le : "");
    }
    licenceChargee = true;
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function enregistrerLicence(evenement) {
  evenement.preventDefault();
  try {
    const l = await api("/officine/licence", {
      method: "POST",
      body: JSON.stringify({ cle: $("l-cle").value.trim() }),
    });
    $("l-cle").value = "";
    afficherToast("Clé de licence enregistrée ✓");
    $("l-etat").textContent = "clé …" + l.apercu + " · " +
      libelleStatutLicence(l.statut);
    licenceChargee = true;
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function activerLicence(evenement) {
  evenement.preventDefault();
  const champ = $("l-cle-activation");
  const bouton = $("l-bouton-activer");
  const etatActivation = $("l-activation-etat");
  bouton.disabled = true;
  etatActivation.textContent = "Activation en cours…";
  try {
    const l = await api("/officine/activation", {
      method: "POST",
      body: JSON.stringify({ cle: champ.value.trim() }),
    });
    etatActivation.textContent = "Licence activée · " +
      libelleStatutLicence(l.statut) + " · expire le " + l.expire_le +
      " · clé publique de la console épinglée.";
    $("o-identifiant").textContent = "Identifiant public : " + l.id_public +
      " — stable, clé de la console épinglée ✓";
    afficherToast("Licence activée ✓");
    await chargerLicence(true);
  } catch (erreur) {
    etatActivation.textContent = erreur.message;
    afficherToast(erreur.message, true);
  } finally {
    // La seconde saisie ne reste ni dans le champ ni dans le navigateur.
    champ.value = "";
    bouton.disabled = false;
  }
}

async function chargerOfficine(force = false) {
  if (!etat.permissions.includes("gerer_acces")) return;
  if (officineChargee && !force) return;
  try {
    const o = await api("/officine");
    $("o-nom").value = o.nom || "";
    $("o-ville").value = o.ville || "";
    $("o-pays").value = o.pays || "Bénin";
    $("o-identifiant").textContent = o.id_public
      ? "Identifiant public : " + o.id_public + " — stable, il ne change jamais."
      : "L'identifiant public sera créé au premier enregistrement.";
    officineChargee = true;
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function enregistrerOfficine(evenement) {
  evenement.preventDefault();
  try {
    const o = await api("/officine", {
      method: "PUT",
      body: JSON.stringify({
        nom: $("o-nom").value.trim(),
        ville: $("o-ville").value.trim(),
        pays: $("o-pays").value.trim() || "Bénin",
      }),
    });
    afficherToast("Identité de l'officine enregistrée ✓");
    $("o-identifiant").textContent =
      "Identifiant public : " + o.id_public + " — stable, il ne change jamais.";
    officineChargee = true;
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Comptes (gestion + mon mot de passe) -------------------------------------
async function chargerComptes() {
  if (!etat.permissions.includes("gerer_acces")) return;
  chargerOfficine();
  chargerLicence();
  try {
    const comptes = await api("/auth/comptes");
    $("liste-comptes").innerHTML = comptes.map((c) => (
      "<li><div class='infos'><div class='nom'>" + echapper(c.nom_utilisateur) +
      (c.actif ? "" : " ⏸") + "</div>" +
      "<div class='detail'>" + c.role + (c.actif ? "" : " · COMPTE DÉSACTIVÉ") +
      " · " + c.modules.length + " module(s) · " +
      c.permissions.length + " opération(s) · créé le " + c.cree_le.slice(0, 10) + "</div>" +
      "<details class='modules-coches'><summary>🔧 Modules (menus)</summary><div class='grille-modules'>" +
      MODULES.map((m) => (
        "<label><input type='checkbox' data-module='" + m + "' data-compte-module='" + c.id + "'" +
        (c.modules.includes(m) ? " checked" : "") + "> " + m + "</label>"
      )).join("") +
      "</div><p class='sous-titre'>" +
      (c.modules_explicites
        ? "Liste explicite — enregistrer une liste vide = aucun menu."
        : "Préréglage du rôle « " + c.role + " » — cocher une case le remplace par une liste explicite.") +
      "</p></details>" +
      "<details class='modules-coches'><summary>🔒 Opérations autorisées (écritures)</summary><div class='grille-modules'>" +
      PERMISSIONS.map((p) => (
        "<label><input type='checkbox' data-permission='" + p + "' data-compte-permission='" + c.id + "'" +
        (c.permissions.includes(p) ? " checked" : "") + "> " + p + "</label>"
      )).join("") +
      "</div><p class='sous-titre'>" +
      (c.permissions_explicites
        ? "Liste explicite — enregistrer une liste vide = aucune opération. "
        : "Préréglage du rôle « " + c.role + " » — cocher une case le remplace par une liste explicite. ") +
      "Chaque opération est refusée (403) si non cochée.</p></details></div>" +
      "<button data-basculer-activation='" + c.id + "' title='Activer/désactiver le compte'>" +
      (c.actif ? "⏸" : "▶") + "</button>" +
      "<button data-tracer-compte='" + echapper(c.nom_utilisateur) + "' title='Tracer ses actions'>🕵️</button>" +
      "<input class='saisie-mdp' type='password' placeholder='Nouveau mdp' data-mdp-compte='" + c.id + "'>" +
      "<button data-reinit-mdp='" + c.id + "' title='Réinitialiser le mot de passe'>🔑</button></li>"
    )).join("");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function enregistrerPermissions(compteId) {
  const coches = document.querySelectorAll('[data-compte-permission="' + compteId + '"]');
  const permissions = [];
  for (const coche of coches) {
    if (coche.checked) permissions.push(coche.dataset.permission);
  }
  try {
    await api("/auth/comptes/" + compteId + "/permissions", {
      method: "POST",
      body: JSON.stringify({ permissions }),
    });
    afficherToast("Opérations enregistrées ✓");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function enregistrerModules(compteId) {
  const coches = document.querySelectorAll('[data-compte-module="' + compteId + '"]');
  const modules = [];
  for (const coche of coches) {
    if (coche.checked) modules.push(coche.dataset.module);
  }
  try {
    await api("/auth/comptes/" + compteId + "/modules", {
      method: "POST",
      body: JSON.stringify({ modules }),
    });
    afficherToast("Modules enregistrés ✓");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function creerCompte(evenement) {
  evenement.preventDefault();
  try {
    await api("/auth/comptes", {
      method: "POST",
      body: JSON.stringify({
        nom_utilisateur: $("c-nom").value.trim(),
        mot_de_passe: $("c-mdp").value,
        role: $("c-role").value,
      }),
    });
    afficherToast("Compte créé ✓");
    $("c-nom").value = ""; $("c-mdp").value = "";
    chargerComptes();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function reinitialiserMotDePasse(identifiant) {
  const champ = document.querySelector('[data-mdp-compte="' + identifiant + '"]');
  const nouveau = champ ? champ.value : "";
  if (nouveau.length < 8) { afficherToast("Nouveau mot de passe : 8 caractères minimum.", true); return; }
  try {
    await api("/auth/comptes/" + identifiant + "/mot_de_passe", {
      method: "POST",
      body: JSON.stringify({ nouveau_mot_de_passe: nouveau }),
    });
    afficherToast("Mot de passe réinitialisé ✓");
    chargerComptes();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function changerMonMotDePasse(evenement) {
  evenement.preventDefault();
  try {
    await api("/auth/mot_de_passe", {
      method: "POST",
      body: JSON.stringify({
        mot_de_passe_actuel: $("m-actuel").value,
        nouveau_mot_de_passe: $("m-nouveau").value,
      }),
    });
    afficherToast("Mot de passe changé ✓");
    $("m-actuel").value = ""; $("m-nouveau").value = "";
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function basculerActivation(identifiant, actif) {
  try {
    await api("/auth/comptes/" + identifiant + "/activation", {
      method: "POST",
      body: JSON.stringify({ actif }),
    });
    afficherToast(actif ? "Compte activé ✓" : "Compte désactivé (sessions révoquées) ✓");
    chargerComptes();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Journal d'audit -----------------------------------------------------------
const JOURNAL_PAR_PAGE = 100;
let journalChargees = 0;    // entrées déjà affichées (pour le « voir plus »)
let journalTermine = false; // vrai quand la dernière page est atteinte
let journalEnCours = false; // évite deux chargements simultanés

function formaterEntreeJournal(e) {
  return "<li><div class='infos'><div class='nom'>" + echapper(e.action) + "</div>" +
    "<div class='detail'>" + e.cree_le.slice(0, 16).replace("T", " ") + " · " +
    "<strong>" + echapper(e.auteur) + "</strong> · " + echapper(e.details) + "</div></div></li>";
}

function mettreAJourEtatJournal(entrees) {
  $("etat-journal").textContent = entrees === 0
    ? "Aucune entrée pour ce filtre."
    : journalChargees + " entrée(s) affichée(s)"
      + (journalTermine ? " — fin du journal." : " — « Voir plus » pour remonter plus loin.");
  $("bouton-journal-plus").classList.toggle("cache", journalTermine);
}

// Première page (changement de filtre, ouverture de l'écran, « tracer un compte »).
async function chargerJournal() {
  journalChargees = 0;
  journalTermine = false;
  $("liste-journal").innerHTML = "";
  await chargerJournalPage();
}

// Chargement d'une page de plus, sans perdre ce qui est déjà affiché.
async function chargerJournalPage() {
  if (journalEnCours || journalTermine) return;
  journalEnCours = true;
  const auteur = $("filtre-auteur") ? $("filtre-auteur").value.trim() : "";
  const action = $("filtre-action") ? $("filtre-action").value : "";
  try {
    const entrees = await api("/journal?auteur=" + encodeURIComponent(auteur) +
      "&action=" + encodeURIComponent(action) +
      "&limite=" + JOURNAL_PAR_PAGE + "&decalage=" + journalChargees);
    journalChargees += entrees.length;
    journalTermine = entrees.length < JOURNAL_PAR_PAGE;
    $("liste-journal").innerHTML += entrees.map(formaterEntreeJournal).join("");
    mettreAJourEtatJournal(entrees.length);
  } catch (erreur) {
    afficherToast(erreur.message, true);
  } finally {
    journalEnCours = false;
  }
}

// Rafraîchissement périodique (toutes les 10 s) : on recharge les entrées déjà
// affichées sans remonter l'utilisateur à la première page.
async function rafraichirJournal() {
  if (journalChargees === 0) { await chargerJournal(); return; }
  if (journalEnCours) return;
  journalEnCours = true;
  const auteur = $("filtre-auteur") ? $("filtre-auteur").value.trim() : "";
  const action = $("filtre-action") ? $("filtre-action").value : "";
  try {
    const entrees = await api("/journal?auteur=" + encodeURIComponent(auteur) +
      "&action=" + encodeURIComponent(action) +
      "&limite=" + journalChargees + "&decalage=0");
    // Une nouvelle page n'a pu apparaître que si le filtre correspondait ;
    // on garde le compteur à jour pour le prochain « Voir plus ».
    journalTermine = entrees.length < journalChargees;
    $("liste-journal").innerHTML = entrees.map(formaterEntreeJournal).join("");
    mettreAJourEtatJournal(entrees.length);
  } catch (erreur) {
    afficherToast(erreur.message, true);
  } finally {
    journalEnCours = false;
  }
}

// Depuis l'écran Comptes : tracer toutes les actions d'un utilisateur.
function tracerCompte(nomUtilisateur) {
  changerVue("journal");
  $("filtre-auteur").value = nomUtilisateur;
  $("filtre-action").value = "";
  chargerJournal();
}

// --- Registre officiel des stupéfiants (chantier F, issue #16) ------------
// Consultation en LECTURE SEULE : aucune action ici, la table est append-only
// côté serveur (triggers) comme côté application.
async function chargerRegistre() {
  try {
    const lignes = await api("/registre-controles?limite=500&decalage=0");
    $("liste-registre").innerHTML = lignes.length === 0
      ? "<li class='sous-titre'>Le registre est vide — aucune dispensation de stupéfiant.</li>"
      : lignes.map((l) => (
        "<li class='" + (l.retour_de_id ? "vente-annulee" : "") + "'>" +
        "<div class='infos'><div class='nom'>N° " + l.numero_registre + " — " +
        echapper(l.specialite) + " (liste " + echapper(libelleListe(l.liste)) + ")" +
        (l.retour_de_id ? " — RETOUR de la ligne " + l.retour_de_id : "") + "</div>" +
        "<div class='detail'>" +
        l.date_dispensation.slice(0, 16).replace("T", " ") + " · " +
        l.quantite + " × " + formaterPrix(l.prix_unitaire_min) +
        " · lot " + echapper(l.numero_lot) + " (péremption " + echapper(l.date_peremption) + ")" +
        "</div>" +
        "<div class='detail'>Ordonnance " + echapper(l.numero_ordonnance) +
        " du " + echapper(l.date_prescription) + " — prescripteur : " +
        echapper(l.prescripteur_nom) + " (" + echapper(l.prescripteur_qualite) + ")" +
        ", " + echapper(l.formation_sanitaire) + "</div>" +
        "<div class='detail'>Malade / mandataire : " + echapper(l.patient) +
        " · auteur : " + echapper(l.auteur_nom) + "</div>" +
        "</div></li>"
      )).join("");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Panier et caisse -----------------------------------------------------
function trouverDansPanier(medicament) {
  return etat.panier.find((ligne) => ligne.medicament_id === medicament.id);
}

async function ajouterAuPanier(identifiant) {
  try {
    const medicament = await api("/medicaments/" + identifiant);
    if (!medicament) { afficherToast("Article introuvable.", true); return; }
    const ligne = trouverDansPanier(medicament);
    if (ligne) {
      ligne.quantite += 1;
    } else {
      etat.panier.push({
        medicament_id: medicament.id,
        nom: medicament.nom,
        prix_vente_min: medicament.prix_vente_min,
        stock: medicament.stock,
        liste: medicament.liste || "",
        quantite: 1,
        ordonnance: null,
      });
    }
    rafraichirPanier();
    afficherToast(medicament.nom + " ajouté au panier.");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

function modifierQuantite(identifiant, delta) {
  const ligne = etat.panier.find((l) => String(l.medicament_id) === String(identifiant));
  if (!ligne) return;
  ligne.quantite += delta;
  if (ligne.quantite <= 0) {
    etat.panier = etat.panier.filter((l) => l !== ligne);
  }
  rafraichirPanier();
}

function rafraichirPanier() {
  // L'opérateur est identifié : on sait de qui provient le panier.
  $("operateur-caisse").textContent = "Opérateur : " + etat.nom + " (" + etat.role + ")";
  const total = etat.panier.reduce((somme, l) => somme + l.prix_vente_min * l.quantite, 0);
  $("total-panier").textContent = "Total : " + formaterPrix(total);
  $("badge-panier").textContent = etat.panier.reduce((somme, l) => somme + l.quantite, 0);
  $("panier-vide").classList.toggle("cache", etat.panier.length > 0);
  $("liste-panier").innerHTML = etat.panier.map((l) => (
    "<li>" +
    "<div class='infos'><div class='nom'>" + echapper(l.nom) +
    (l.liste === "stupéfiants" ? " ⚠ stupéfiant" : "") + "</div>" +
    "<div class='detail'>" + formaterPrix(l.prix_vente_min) + " × " + l.quantite + "</div></div>" +
    "<button class='bouton-moins' data-moins='" + l.medicament_id + "'>−</button>" +
    "<button class='bouton-plus' data-plus='" + l.medicament_id + "'>+</button>" +
    "</li>"
  )).join("");
}

function majAffichagePaiement() {
  const mode = $("paiement-mode").value;
  $("paiement-reference").classList.toggle("cache", mode === "especes");
}

// --- Rapport de caisse du jour (contrôle du tiroir à la fermeture) ---------
function ligneRapport(emoji, nom, mode) {
  return (
    "<li><div class='infos'><div class='nom'>" + emoji + " " + nom + "</div>" +
    "<div class='detail'>" + mode.nombre + " vente(s)</div></div>" +
    "<span class='prix'>" + formaterPrix(mode.total_min) + "</span></li>"
  );
}

async function chargerRapportCaisse() {
  try {
    const rapport = await api("/rapport-caisse");
    $("rapport-caisse").classList.remove("cache");
    $("liste-rapport-caisse").innerHTML =
      ligneRapport("💵", "Espèces", rapport.modes.especes) +
      ligneRapport("📱", "Mobile Money", rapport.modes.momo) +
      ligneRapport("💳", "Carte", rapport.modes.carte) +
      "<li><div class='infos'><div class='nom'>Total encaissé</div></div>" +
      "<span class='prix'>" + formaterPrix(rapport.total_ventes_jour_min) + "</span></li>";
    $("note-rapport-caisse").textContent =
      "Espèces à compter = total espèces (hors fond de caisse). " +
      "Annulations du jour : " + rapport.nb_annulations_jour +
      " — remboursé : " + formaterPrix(rapport.rembourse_jour_min) + ".";
  } catch (erreur) {
    // Compte sans accès au rapport (ni module caisse ni tableau) : bloc masqué.
    $("rapport-caisse").classList.add("cache");
  }
}

function rafraichirCaisse() {
  rafraichirPanier();
  chargerRapportCaisse();
}

// --- Grille officielle des stupéfiants (chantier F, issue #16) -----------
// Chaque ligne « stupéfiants » du panier doit être accompagnée de sa grille
// (ordonnance, prescripteur, malade) AVANT l'encaissement : le serveur refuse
// une ligne sans grille complète, même si l'écran est contourné.
const CHAMPS_ORDONNANCE_IDS = {
  "ord-date-prescription": "date_prescription",
  "ord-numero": "numero_ordonnance",
  "ord-prescripteur-nom": "prescripteur_nom",
  "ord-prescripteur-numero": "prescripteur_numero",
  "ord-prescripteur-contact": "prescripteur_contact",
  "ord-prescripteur-qualite": "prescripteur_qualite",
  "ord-formation": "formation_sanitaire",
  "ord-patient": "patient",
};
let ordonnanceEnCours = null;   // la ligne du panier dont la grille est ouverte

function ouvrirGrille(ligne) {
  ordonnanceEnCours = ligne;
  $("ordonnance-produit").textContent = "Ligne contrôlée : " + ligne.nom;
  for (const identifiant of Object.keys(CHAMPS_ORDONNANCE_IDS)) {
    $(identifiant).value = "";
  }
  $("dialog-ordonnance").showModal();
}

function fermerGrille() {
  ordonnanceEnCours = null;
  $("dialog-ordonnance").close();
}

function validerGrille() {
  if (!ordonnanceEnCours) return;
  const ordonnance = {};
  for (const [identifiant, champ] of Object.entries(CHAMPS_ORDONNANCE_IDS)) {
    ordonnance[champ] = $(identifiant).value.trim();
  }
  ordonnanceEnCours.ordonnance = ordonnance;
  const suivante = etat.panier.find(
    (l) => l.liste === "stupéfiants" && !l.ordonnance
  );
  $("dialog-ordonnance").close();
  if (suivante) {
    ouvrirGrille(suivante);
  } else {
    encaisserApresGrille();
  }
}

async function encaisser() {
  if (etat.panier.length === 0) {
    afficherToast("Le panier est vide.", true);
    return;
  }
  const premiere = etat.panier.find(
    (l) => l.liste === "stupéfiants" && !l.ordonnance
  );
  if (premiere) {
    ouvrirGrille(premiere);
    return;
  }
  await encaisserApresGrille();
}

async function encaisserApresGrille() {
  const lignes = etat.panier.map((l) => ({
    medicament_id: l.medicament_id,
    quantite: l.quantite,
    ordonnance: l.ordonnance || null,
  }));
  try {
    const vente = await api("/ventes", {
      method: "POST",
      body: JSON.stringify({
        lignes,
        mode_paiement: $("paiement-mode").value,
        reference_paiement: $("paiement-reference").value.trim(),
        client_nom: $("client-nom").value.trim(),
        client_telephone: $("client-tel").value.trim(),
      }),
    });
    afficherToast("Vente enregistrée — Facture interne " + vente.facture_numero + " ✓");
    $("facture-encaissee").textContent = "Facture interne : " + vente.facture_numero +
      " · " + formaterPrix(vente.total_min) + " · " + vente.mode_paiement;
    $("client-nom").value = ""; $("client-tel").value = "";
    $("paiement-reference").value = "";
    etat.panier = [];
    rafraichirPanier();
    chargerRapportCaisse();   // le rapport suit la vente immédiatement
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Assistant IA ----------------------------------------------------------
async function envoyerQuestion(evenement) {
  evenement.preventDefault();
  const question = $("champ-question").value.trim();
  if (!question) return;
  ajouterMessage("question", question);
  $("champ-question").value = "";
  try {
    const donnees = await api("/assistant/chat", {
      method: "POST",
      body: JSON.stringify({ question }),
    });
    ajouterMessage("reponse", donnees.reponse);
  } catch (erreur) {
    ajouterMessage("reponse", "❌ " + erreur.message);
  }
}

function ajouterMessage(type, texte) {
  const bloc = document.createElement("div");
  bloc.className = "message " + type;
  const auteur = document.createElement("div");
  auteur.className = "auteur";
  auteur.textContent = type === "question" ? "Vous" : "Assistant";
  const corps = document.createElement("div");
  corps.textContent = texte;
  bloc.append(auteur, corps);
  $("historique-chat").append(bloc);
  bloc.scrollIntoView({ behavior: "smooth" });
}

// --- Commande libre (hors suggestions) --------------------------------------
let panierLibre = [];

function afficherPanierLibre() {
  const liste = $("liste-libre-panier");
  if (!liste) return;
  if (panierLibre.length === 0) {
    liste.innerHTML = "<li class='sous-titre'>Aucune ligne pour l'instant.</li>";
    return;
  }
  liste.innerHTML = panierLibre.map((l, i) => (
    "<li><div class='infos'><div class='nom'>" + echapper(l.nom) + "</div>" +
    "<div class='detail'>" + echapper(l.code) + "</div></div>" +
    "<input type='number' min='1' class='saisie-quantite' data-libre-quantite='" + i +
    "' value='" + l.quantite + "' title='Quantité'>" +
    "<button type='button' data-libre-retirer='" + i + "'>🗑</button></li>"
  )).join("");
}

function synchroniserPanierLibre() {
  // Les quantités sont modifiables directement dans le panier : on relit les
  // champs avant l'enregistrement (une valeur vide ou 0 est refusée).
  for (const champ of document.querySelectorAll("[data-libre-quantite]")) {
    const index = parseInt(champ.dataset.libreQuantite, 10);
    const quantite = parseInt(champ.value, 10);
    if (!panierLibre[index] || !quantite || quantite <= 0) {
      afficherToast("Chaque ligne doit avoir une quantité entière supérieure à 0.", true);
      return false;
    }
    panierLibre[index].quantite = quantite;
  }
  return true;
}

function reinitialiserFormulaireLibre() {
  commandeEnEdition = null;
  fournisseurEdition = null;
  panierLibre = [];
  afficherPanierLibre();
  if ($("libre-fournisseur")) $("libre-fournisseur").value = "";
  if ($("titre-commande-libre")) $("titre-commande-libre").textContent = "🛒 Nouvelle commande (libre)";
  if ($("aide-commande-libre")) {
    $("aide-commande-libre").textContent =
      "Sans passer par les suggestions : choisissez le grossiste, cherchez les produits, validez.";
  }
  if ($("bouton-libre-creer")) $("bouton-libre-creer").textContent = "📦 Créer la commande";
  if ($("bouton-libre-annuler")) $("bouton-libre-annuler").classList.add("cache");
  if ($("memoriser-fournisseur-libre")) $("memoriser-fournisseur-libre").checked = true;
  if ($("libre-recherche")) $("libre-recherche").value = "";
  if ($("liste-libre-resultats")) $("liste-libre-resultats").innerHTML = "";
}

function annulerEditionCommande() {
  reinitialiserFormulaireLibre();
  commandesModifiees = false;
  afficherToast("Modification annulée.");
}

async function chargerCommandePourEdition(identifiant) {
  try {
    const c = await api("/commandes/" + identifiant);
    if (c.statut !== "brouillon") {
      afficherToast("Seule une commande en brouillon peut être modifiée.", true);
      return;
    }
    commandeEnEdition = c.id;
    fournisseurEdition = c.fournisseur_id;
    panierLibre = c.lignes.map((l) => ({
      medicament_id: l.medicament_id,
      nom: l.nom,
      code: l.code,
      quantite: l.quantite,
    }));
    afficherPanierLibre();
    $("libre-fournisseur").value = String(c.fournisseur_id);
    $("titre-commande-libre").textContent = "✏️ Modifier la commande n° " + c.id;
    $("aide-commande-libre").textContent =
      "Changez le grossiste, les quantités, retirez ou ajoutez des produits. " +
      "Le stock n'entre qu'à la réception : le brouillon reste sans effet sur le stock.";
    $("bouton-libre-creer").textContent = "💾 Enregistrer les modifications";
    $("bouton-libre-annuler").classList.remove("cache");
    if ($("memoriser-fournisseur-libre")) $("memoriser-fournisseur-libre").checked = false;
    $("resultat-commandes").textContent = "";
    $("reception-commande").innerHTML = "";
    if ($("libre-recherche")) $("libre-recherche").value = "";
    if ($("liste-libre-resultats")) $("liste-libre-resultats").innerHTML = "";
    commandesModifiees = true;   // pas de rafraîchissement pendant l'édition
    $("titre-commande-libre").scrollIntoView({ behavior: "smooth", block: "start" });
    afficherToast("Commande n°" + c.id + " chargée pour modification.");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function rechercherLibre() {
  const q = ($("libre-recherche") && $("libre-recherche").value.trim()) || "";
  const liste = $("liste-libre-resultats");
  if (!liste) return;
  if (q.length < 2) {
    liste.innerHTML = "";
    return;
  }
  try {
    const medicaments = await api(
      "/medicaments?limite=" + LIMITE_RECHERCHE_LIBRE +
      "&recherche=" + encodeURIComponent(q)
    );
    liste.innerHTML = medicaments.slice(0, 20).map((m) => (
      "<li><div class='infos'><div class='nom'>" + echapper(m.nom) + "</div>" +
      "<div class='detail'>" + echapper(m.code) + " · stock " + m.stock + "</div></div>" +
      "<button type='button' data-libre-prendre='" + m.id + "' data-libre-nom='" +
      echapper(m.nom) + "' data-libre-code='" + echapper(m.code) + "'>➕</button></li>"
    )).join("");
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

function ajouterLigneLibre(medicamentId, nom, code) {
  const quantite = parseInt(($("libre-quantite") && $("libre-quantite").value) || "1", 10);
  if (!quantite || quantite <= 0) {
    afficherToast("Quantité invalide.", true);
    return;
  }
  const existant = panierLibre.find((l) => l.medicament_id === medicamentId);
  if (existant) {
    existant.quantite += quantite;
  } else {
    panierLibre.push({ medicament_id: medicamentId, nom, code, quantite });
  }
  afficherPanierLibre();
  if ($("libre-recherche")) $("libre-recherche").value = "";
  if ($("liste-libre-resultats")) $("liste-libre-resultats").innerHTML = "";
}

async function creerCommandeLibre() {
  const fournisseurId = parseInt(($("libre-fournisseur") && $("libre-fournisseur").value) || "0", 10);
  if (!fournisseurId) {
    afficherToast("Choisissez un grossiste.", true);
    return;
  }
  if (panierLibre.length === 0) {
    afficherToast("Ajoutez au moins un produit.", true);
    return;
  }
  if (!synchroniserPanierLibre()) return;
  const memoriser = $("memoriser-fournisseur-libre") && $("memoriser-fournisseur-libre").checked;
  const corps = {
    fournisseur_id: fournisseurId,
    lignes: panierLibre.map((l) => ({
      medicament_id: l.medicament_id,
      quantite: l.quantite,
    })),
    memoriser_fournisseur: !!memoriser,
  };
  try {
    if (commandeEnEdition) {
      const identifiant = commandeEnEdition;
      await api("/commandes/" + identifiant, {
        method: "PUT",
        body: JSON.stringify(corps),
      });
      reinitialiserFormulaireLibre();
      afficherToast("Commande n°" + identifiant + " modifiée ✓");
    } else {
      await api("/commandes", { method: "POST", body: JSON.stringify(corps) });
      afficherToast("Commande créée ✓");
      panierLibre = [];
      afficherPanierLibre();
    }
    chargerCommandes();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Écouteurs --------------------------------------------------------------
$("formulaire-connexion").addEventListener("submit", seConnecter);
$("bouton-deconnexion").addEventListener("click", deconnecter);
// Recherche différée : on n'envoie pas une requête à chaque touche.
let minuteurRechercheStock = null;
$("recherche-stock").addEventListener("input", () => {
  clearTimeout(minuteurRechercheStock);
  minuteurRechercheStock = setTimeout(chargerStock, 300);
});
let minuteurRechercheEntrees = null;
$("recherche-entrees").addEventListener("input", () => {
  clearTimeout(minuteurRechercheEntrees);
  minuteurRechercheEntrees = setTimeout(chargerEntrees, 350);
});
$("bouton-inventaire").addEventListener("click", enregistrerInventaire);
$("bouton-valider-inventaire").addEventListener("click", validerInventaire);
$("formulaire-produit").addEventListener("submit", enregistrerProduit);
$("p-prix-achat").addEventListener("input", appliquerPrixPublicDepuisAchat);
$("p-prix-vente").addEventListener("input", () => { prixVenteSaisiALaMain = true; });
$("bouton-annuler-produit").addEventListener("click", viderFormulaireProduit);
if ($("bouton-ajouter-forme")) $("bouton-ajouter-forme").addEventListener("click", ajouterFormeCatalogue);
$("formulaire-fournisseur").addEventListener("submit", enregistrerFournisseur);
$("bouton-export-ventes").addEventListener("click", exporterVentes);
$("bouton-creer-commandes").addEventListener("click", creerCommandesSuggestions);
$("bouton-export-suggestions").addEventListener("click", () => telechargerCsv("/export/suggestions", "suggestions.csv"));
// Choix groupé du grossiste : une seule sélection s'applique à toutes les lignes.
$("grossiste-global").addEventListener("change", () => {
  appliquerGrossisteGlobal($("grossiste-global").value);
});
$("bouton-repartir-grossistes").addEventListener("click", repartirGrossistesHabituels);
// Toute interaction dans l'écran Commandes suspend le rafraîchissement 10 s.
for (const typeEvenement of ["input", "change"]) {
  $("vue-commandes").addEventListener(typeEvenement, () => { commandesModifiees = true; });
}
$("liste-suggestions").addEventListener("change", (evenement) => {
  if (evenement.target.matches("[data-inclure-suggestion], [data-fournisseur-suggestion], [data-qte-suggestion]")) {
    resumerCommandesSuggestions();
  }
});
if ($("bouton-libre-ajouter")) $("bouton-libre-ajouter").addEventListener("click", () => {
  const premier = document.querySelector("#liste-libre-resultats [data-libre-prendre]");
  if (!premier) {
    afficherToast("Cherchez un produit puis choisissez-en un.", true);
    return;
  }
  ajouterLigneLibre(
    parseInt(premier.dataset.librePrendre, 10),
    premier.dataset.libreNom,
    premier.dataset.libreCode,
  );
});
let minuteurRechercheLibre = null;
if ($("libre-recherche")) {
  $("libre-recherche").addEventListener("input", () => {
    clearTimeout(minuteurRechercheLibre);
    minuteurRechercheLibre = setTimeout(rechercherLibre, 300);
  });
}
if ($("bouton-libre-creer")) $("bouton-libre-creer").addEventListener("click", creerCommandeLibre);
if ($("bouton-libre-annuler")) $("bouton-libre-annuler").addEventListener("click", annulerEditionCommande);
$("fichier-import-commande").addEventListener("change", importerCommandeCsv);
$("formulaire-compte").addEventListener("submit", creerCompte);
$("formulaire-mon-mdp").addEventListener("submit", changerMonMotDePasse);
$("formulaire-officine").addEventListener("submit", enregistrerOfficine);
$("formulaire-licence").addEventListener("submit", enregistrerLicence);
$("formulaire-activation-licence").addEventListener("submit", activerLicence);
$("bouton-encaisser").addEventListener("click", encaisser);
$("bouton-valider-ordonnance").addEventListener("click", validerGrille);
$("bouton-annuler-ordonnance").addEventListener("click", fermerGrille);
$("paiement-mode").addEventListener("change", majAffichagePaiement);
$("formulaire-chat").addEventListener("submit", envoyerQuestion);
$("filtre-auteur").addEventListener("input", chargerJournal);
$("filtre-action").addEventListener("change", chargerJournal);
$("bouton-journal-plus").addEventListener("click", chargerJournalPage);

// Filtres de l'écran Ventes : toute modification relance l'analyse.
for (const suffixe of ["debut", "fin", "produit", "client", "operateur", "mode"]) {
  const element = $("ana-v-" + suffixe);
  if (!element) continue;
  element.addEventListener("input", chargerVentes);
  element.addEventListener("change", chargerVentes);
}

for (const bouton of document.querySelectorAll(".barre-navigation button[data-vue], #barre-admin button[data-vue]")) {
  bouton.addEventListener("click", () => changerVue(bouton.dataset.vue));
}

// Clics délégués (les listes sont regénérées à chaque chargement).
document.addEventListener("click", (evenement) => {
  const prendre = evenement.target.closest("[data-libre-prendre]");
  if (prendre) {
    ajouterLigneLibre(
      parseInt(prendre.dataset.librePrendre, 10),
      prendre.dataset.libreNom,
      prendre.dataset.libreCode,
    );
    return;
  }
  const retirer = evenement.target.closest("[data-libre-retirer]");
  if (retirer) {
    panierLibre.splice(parseInt(retirer.dataset.libreRetirer, 10), 1);
    afficherPanierLibre();
    return;
  }
  const cible = evenement.target.closest("button");
  if (!cible) return;
  if (cible.dataset.ajouter) ajouterAuPanier(cible.dataset.ajouter);
  if (cible.dataset.entrer) entrerStock(cible.dataset.entrer);
  if (cible.dataset.editerProduit) editerProduit(cible.dataset.editerProduit);
  if (cible.dataset.supprimerProduit) supprimerProduit(cible.dataset.supprimerProduit, cible);
  if (cible.dataset.editerFournisseur) editerFournisseur(cible.dataset.editerFournisseur);
  if (cible.dataset.supprimerFournisseur) supprimerFournisseur(cible.dataset.supprimerFournisseur, cible);
  if (cible.dataset.detailVente) chargerDetailVente(cible.dataset.detailVente);
  if (cible.dataset.annulerVente) annulerVente(cible.dataset.annulerVente, cible);
  if (cible.dataset.detailCommande) chargerDetailCommande(cible.dataset.detailCommande);
  if (cible.dataset.modifierCommande) chargerCommandePourEdition(cible.dataset.modifierCommande);
  if (cible.dataset.statutCommande) changerStatutCommande(cible.dataset.statutCommande, cible.dataset.statut);
  if (cible.dataset.supprimerCommande) supprimerCommande(cible.dataset.supprimerCommande, cible);
  if (cible.dataset.exporterCommande) telechargerCsv("/export/commandes/" + cible.dataset.exporterCommande, "commande-" + cible.dataset.exporterCommande + ".csv");
  if (cible.dataset.receptionnerCommande) ouvrirReception(cible.dataset.receptionnerCommande);
  if (cible.id === "bouton-valider-reception") validerReception(cible.dataset.commande);
  if (cible.dataset.ajouterLot) ajouterLot(cible.dataset.ajouterLot);
  if (cible.dataset.reinitMdp) reinitialiserMotDePasse(cible.dataset.reinitMdp);
  if (cible.dataset.basculerActivation) {
    basculerActivation(cible.dataset.basculerActivation, cible.textContent.trim() === "▶");
  }
  if (cible.dataset.tracerCompte) tracerCompte(cible.dataset.tracerCompte);
  if (cible.dataset.plus) modifierQuantite(cible.dataset.plus, +1);
  if (cible.dataset.moins) modifierQuantite(cible.dataset.moins, -1);
});

// Cocher/décocher un module ou une opération sauvegarde immédiatement pour ce compte.
document.addEventListener("change", (evenement) => {
  const cible = evenement.target;
  if (cible.dataset.compteModule) enregistrerModules(cible.dataset.compteModule);
  if (cible.dataset.comptePermission) enregistrerPermissions(cible.dataset.comptePermission);
  if (cible.id === "fichier-reception") importerReceptionCsv(evenement);
});

// La saisie d'une quantité de lot met à jour le total reçu de la ligne
// (comparé au commandé : ⚠ si différent, jamais bloquant).
document.addEventListener("input", (evenement) => {
  if (!evenement.target.matches) return;
  if (evenement.target.matches("[data-libre-quantite]")) {
    const index = parseInt(evenement.target.dataset.libreQuantite, 10);
    const quantite = parseInt(evenement.target.value, 10);
    if (panierLibre[index] && quantite > 0) panierLibre[index].quantite = quantite;
    return;
  }
  if (!evenement.target.matches("[data-quantite-reception]")) return;
  const ligne = evenement.target.closest("[data-ligne-reception]");
  if (ligne) majTotalReception(ligne);
});

document.addEventListener("change", (evenement) => {
  const cible = evenement.target;
  if (!cible.matches) return;
  if (cible.matches("[data-tva-mode-entree]")) {
    const id = cible.getAttribute("data-tva-mode-entree");
    const bloc = document.querySelector('[data-tva-explicite-bloc-entree="' + id + '"]');
    if (bloc) bloc.classList.toggle("cache", cible.value !== "explicite");
  }
  if (cible.matches("[data-tva-mode-reception]")) {
    const bloc = cible.closest("[data-lot-reception]")
      ?.querySelector("[data-tva-explicite-bloc-reception]");
    if (bloc) bloc.classList.toggle("cache", cible.value !== "explicite");
  }
});

// --- Démarrage ---------------------------------------------------------------
(async function demarrer() {
  await verifierServeur();
  if (etat.jeton) {
    $("vue-connexion").classList.add("cache");
    $("vue-app").classList.remove("cache");
    afficherOperateur();
    appliquerNavigation();
  }
})();
