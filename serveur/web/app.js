"use strict";

/* ============================================================
   Pharmacie 360 — client web (téléphone/tablette)
   Aucun framework : HTML + CSS + fetch. Tout le reste est côté serveur.
   ============================================================ */
// --- État de la session ----------------------------------------------
const etat = {
  jeton: localStorage.getItem("pharmacie_jeton") || null,
  nom: localStorage.getItem("pharmacie_nom") || "",
  role: localStorage.getItem("pharmacie_role") || "",
  monnaie: { code: "XOF", symbole: "FCFA", divisions: 1 },
  panier: [], // [{ medicament_id, nom, prix_vente_min, stock, quantite }]
};

// --- Petites aides ----------------------------------------------------
function $(id) { return document.getElementById(id); }

function afficherToast(message, erreur = false) {
  const toast = $("toast");
  toast.textContent = message;
  toast.className = "visible" + (erreur ? " erreur" : "");
  clearTimeout(afficherToast.minuteur);
  afficherToast.minuteur = setTimeout(() => { toast.className = ""; }, 3500);
}

function formaterPrix(montant) {
  const divisions = etat.monnaie.divisions || 1;
  const valeur = montant / divisions;
  const options = divisions === 1
    ? { maximumFractionDigits: 0 }
    : { minimumFractionDigits: 2 };
  return valeur.toLocaleString("fr-FR", options) + " " + etat.monnaie.symbole;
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
  if (reponse.status === 401) {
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

// --- Navigation entre les écrans ---------------------------------------
// Chaque rôle voit sa propre barre de navigation (léger : pas de menu inutile).
const VUES_PAR_ROLE = {
  pharmacien: ["tableau", "stock", "entrees", "inventaire", "produits", "caisse", "chat"],
  vendeur: ["tableau", "stock", "caisse", "chat"],
  caissier: ["stock", "caisse"],   // profil dédié à l'encaissement
};

let vueActive = "tableau";

function appliquerNavigation() {
  const vues = VUES_PAR_ROLE[etat.role] || VUES_PAR_ROLE.vendeur;
  for (const bouton of document.querySelectorAll(".barre-navigation button[data-vue]")) {
    bouton.classList.toggle("cache", !vues.includes(bouton.dataset.vue));
  }
  // Le caissier arrive directement sur la caisse, quel que soit le poste.
  changerVue(etat.role === "caissier" ? "caisse" : "tableau");
}

function changerVue(nom) {
  vueActive = nom;
  for (const element of document.querySelectorAll(".vue-interne")) {
    element.classList.toggle("cache", element.id !== "vue-" + nom);
  }
  for (const bouton of document.querySelectorAll(".barre-navigation button[data-vue]")) {
    bouton.classList.toggle("actif", bouton.dataset.vue === nom);
  }
  rafraichirVueActive();
}

// Temps réel : la vue active se rafraîchit toute seule (une vente faite au
// terminal apparaît sur le web sans recharger la page — test WEB-07).
function rafraichirVueActive() {
  if (!etat.jeton) return;
  const actions = {
    tableau: chargerTableau,
    stock: chargerStock,
    entrees: chargerEntrees,
    inventaire: chargerInventaire,
    produits: chargerProduits,
    caisse: rafraichirPanier,
    chat: () => {},
  };
  actions[vueActive]();
}

setInterval(rafraichirVueActive, 10000);

// --- Connexion / déconnexion -------------------------------------------
async function verifierServeur() {
  try {
    await api("/sante");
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
    localStorage.setItem("pharmacie_jeton", donnees.jeton);
    localStorage.setItem("pharmacie_nom", donnees.nom_utilisateur);
    localStorage.setItem("pharmacie_role", donnees.role);
    $("vue-connexion").classList.add("cache");
    $("vue-app").classList.remove("cache");
    $("champ-mot-de-passe").value = "";
    appliquerNavigation();
    afficherToast("Connecté : " + donnees.nom_utilisateur + " (" + donnees.role + ")");
  } catch (erreur) {
    $("erreur-connexion").textContent = erreur.message;
  }
}

function deconnecter() {
  etat.jeton = null;
  localStorage.removeItem("pharmacie_jeton");
  $("vue-app").classList.add("cache");
  $("vue-connexion").classList.remove("cache");
}

// --- Tableau de bord -----------------------------------------------------
async function chargerTableau() {
  const pharmacien = etat.role === "pharmacien";
  $("stat-medicaments").textContent = "—";
  $("stat-alertes").textContent = "—";
  $("stat-ventes").textContent = "—";
  $("stat-total").textContent = "—";
  $("message-tableau").textContent = "";
  $("liste-alertes").innerHTML = "";

  try {
    const alertes = await api("/alertes");
    $("stat-alertes").textContent = alertes.length;
    $("liste-alertes").innerHTML = alertes.map((m) => (
      "<li><div class='infos'><div class='nom'>" + m.nom + "</div>" +
      "<div class='detail'>stock : " + m.stock + " (seuil " + m.seuil_alerte + ")</div></div>" +
      "<span class='stock-faible'>" + m.stock + " ⚠</span></li>"
    )).join("");
    if (alertes.length === 0) {
      $("liste-alertes").innerHTML = "<li class='sous-titre'>Aucune alerte 🎉</li>";
    }

    if (pharmacien) {
      const stats = await api("/stats");
      $("stat-medicaments").textContent = stats.nb_medicaments;
      $("stat-ventes").textContent = stats.nb_ventes_jour;
      $("stat-total").textContent = formaterPrix(stats.total_ventes_jour_min);
    } else {
      $("message-tableau").textContent = "Tableau de bord détaillé réservé au pharmacien.";
    }
  } catch (erreur) {
    $("message-tableau").textContent = "❌ " + erreur.message;
  }
}

// --- Stock ----------------------------------------------------------------
async function chargerStock() {
  const recherche = $("recherche-stock").value.trim();
  try {
    const medicaments = await api("/medicaments?recherche=" + encodeURIComponent(recherche));
    $("liste-stock").innerHTML = medicaments.map((m) => {
      const faible = m.stock <= m.seuil_alerte ? " stock-faible" : "";
      return (
        "<li>" +
        "<div class='infos'><div class='nom'>" + m.nom + "</div>" +
        "<div class='detail'>" + m.code + (m.forme ? " · " + m.forme : "") +
        " · stock : <span data-stock='" + m.id + "'>" + m.stock + "</span></div></div>" +
        "<span class='prix" + faible + "'>" + formaterPrix(m.prix_vente_min) + "</span>" +
        "<button class='bouton-ajouter' data-ajouter='" + m.id + "' title='Ajouter au panier'>➕</button>" +
        "</li>"
      );
    }).join("");
    if (medicaments.length === 0) {
      $("liste-stock").innerHTML = "<li class='sous-titre'>Aucun médicament trouvé.</li>";
    }
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Entrées en stock (réception de marchandise, pharmacien) ----------------
async function chargerEntrees() {
  const recherche = $("recherche-entrees").value.trim();
  try {
    const medicaments = await api("/medicaments?recherche=" + encodeURIComponent(recherche));
    $("liste-entrees").innerHTML = medicaments.map((m) => (
      "<li>" +
      "<div class='infos'><div class='nom'>" + m.nom + "</div>" +
      "<div class='detail'>" + m.code + " · stock actuel : " + m.stock + "</div></div>" +
      "<input class='saisie-quantite' type='number' min='1' value='1' data-quantite-entree='" + m.id + "'>" +
      "<button class='bouton-ajouter' data-entrer='" + m.id + "' title='Valider l'entrée'>➕</button>" +
      "</li>"
    )).join("");
    if (medicaments.length === 0) {
      $("liste-entrees").innerHTML = "<li class='sous-titre'>Aucun article trouvé.</li>";
    }
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

async function entrerStock(identifiant) {
  const champ = document.querySelector('[data-quantite-entree="' + identifiant + '"]');
  const quantite = parseInt(champ ? champ.value : "0", 10);
  if (!quantite || quantite <= 0) {
    afficherToast("Quantité invalide.", true);
    return;
  }
  try {
    await api("/medicaments/" + identifiant + "/reapprovisionner", {
      method: "POST",
      body: JSON.stringify({ quantite }),
    });
    afficherToast("Entrée de stock : +" + quantite + " ✓");
    chargerEntrees();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Inventaire (comptage + écarts, pharmacien) ------------------------------
async function chargerInventaire() {
  $("resultat-inventaire").textContent = "";
  try {
    const medicaments = await api("/medicaments");
    $("liste-inventaire").innerHTML = medicaments.map((m) => (
      "<li>" +
      "<div class='infos'><div class='nom'>" + m.nom + "</div>" +
      "<div class='detail'>" + m.code + " · théorique : " + m.stock + "</div></div>" +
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
    const ecarts = await api("/inventaire", {
      method: "POST",
      body: JSON.stringify({ ajustements }),
    });
    const lignes = ecarts.map((e) => e.nom + " : écart " + (e.ecart >= 0 ? "+" : "") + e.ecart).join(" · ");
    afficherToast("Inventaire enregistré ✓");
    $("resultat-inventaire").textContent = "Écarts journalisés : " + lignes;
    chargerInventaire();
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

// --- Produits (catalogue : ajouter / modifier / supprimer, pharmacien) -------
let produitEnEdition = null;
let produitsCache = [];

function prixSaisiVersMineures(valeur) {
  // La saisie est dans la monnaie d'affichage ; on convertit en unités mineures.
  const nombre = parseFloat(valeur);
  if (Number.isNaN(nombre) || nombre < 0) return null;
  return Math.round(nombre * (etat.monnaie.divisions || 1));
}

async function chargerProduits() {
  try {
    produitsCache = await api("/medicaments");
    $("liste-produits").innerHTML = produitsCache.map((m) => (
      "<li>" +
      "<div class='infos'><div class='nom'>" + m.nom + "</div>" +
      "<div class='detail'>" + m.code + " · achat " + formaterPrix(m.prix_achat_min) +
      " · vente " + formaterPrix(m.prix_vente_min) + " · stock " + m.stock +
      " (seuil " + m.seuil_alerte + ")</div></div>" +
      "<button data-editer-produit='" + m.id + "' title='Modifier'>✏️</button>" +
      "<button data-supprimer-produit='" + m.id + "' title='Supprimer'>🗑</button>" +
      "</li>"
    )).join("");
    if (produitsCache.length === 0) {
      $("liste-produits").innerHTML = "<li class='sous-titre'>Aucun produit.</li>";
    }
  } catch (erreur) {
    afficherToast(erreur.message, true);
  }
}

function viderFormulaireProduit() {
  produitEnEdition = null;
  $("mode-produits").textContent = "Nouveau produit";
  $("bouton-produit").textContent = "➕ Ajouter le produit";
  $("bouton-annuler-produit").classList.add("cache");
  for (const id of ["p-code", "p-nom", "p-dosage", "p-forme", "p-prix-achat", "p-prix-vente", "p-stock", "p-seuil"]) {
    $(id).value = "";
  }
}

function editerProduit(identifiant) {
  const produit = produitsCache.find((m) => String(m.id) === String(identifiant));
  if (!produit) return;
  produitEnEdition = identifiant;
  $("mode-produits").textContent = "Modification : " + produit.nom + " (" + produit.code + ")";
  $("bouton-produit").textContent = "💾 Enregistrer les modifications";
  $("bouton-annuler-produit").classList.remove("cache");
  $("p-code").value = produit.code;
  $("p-nom").value = produit.nom;
  $("p-dosage").value = produit.dosage || "";
  $("p-forme").value = produit.forme || "";
  $("p-prix-achat").value = (produit.prix_achat_min / (etat.monnaie.divisions || 1)).toString();
  $("p-prix-vente").value = (produit.prix_vente_min / (etat.monnaie.divisions || 1)).toString();
  $("p-stock").value = produit.stock;
  $("p-seuil").value = produit.seuil_alerte;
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
    prix_achat_min: prixSaisiVersMineures($("p-prix-achat").value) ?? 0,
    prix_vente_min: prixVente,
    stock: parseInt($("p-stock").value || "0", 10),
    seuil_alerte: parseInt($("p-seuil").value || "5", 10),
  };
  try {
    if (produitEnEdition === null) {
      await api("/medicaments", { method: "POST", body: JSON.stringify(corps) });
      afficherToast("Produit ajouté ✓");
    } else {
      await api("/medicaments/" + produitEnEdition, { method: "PUT", body: JSON.stringify(corps) });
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

// --- Panier et caisse -----------------------------------------------------
function trouverDansPanier(medicament) {
  return etat.panier.find((ligne) => ligne.medicament_id === medicament.id);
}

async function ajouterAuPanier(identifiant) {
  try {
    const liste = await api("/medicaments?recherche=");
    const medicament = liste.find((m) => String(m.id) === String(identifiant));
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
        quantite: 1,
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
  const total = etat.panier.reduce((somme, l) => somme + l.prix_vente_min * l.quantite, 0);
  $("total-panier").textContent = "Total : " + formaterPrix(total);
  $("badge-panier").textContent = etat.panier.reduce((somme, l) => somme + l.quantite, 0);
  $("panier-vide").classList.toggle("cache", etat.panier.length > 0);
  $("liste-panier").innerHTML = etat.panier.map((l) => (
    "<li>" +
    "<div class='infos'><div class='nom'>" + l.nom + "</div>" +
    "<div class='detail'>" + formaterPrix(l.prix_vente_min) + " × " + l.quantite + "</div></div>" +
    "<button class='bouton-moins' data-moins='" + l.medicament_id + "'>−</button>" +
    "<button class='bouton-plus' data-plus='" + l.medicament_id + "'>+</button>" +
    "</li>"
  )).join("");
}

async function encaisser() {
  if (etat.panier.length === 0) {
    afficherToast("Le panier est vide.", true);
    return;
  }
  const lignes = etat.panier.map((l) => ({ medicament_id: l.medicament_id, quantite: l.quantite }));
  try {
    const vente = await api("/ventes", { method: "POST", body: JSON.stringify({ lignes }) });
    afficherToast("Vente enregistrée : " + formaterPrix(vente.total_min) + " ✓");
    etat.panier = [];
    rafraichirPanier();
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

// --- Écouteurs --------------------------------------------------------------
$("formulaire-connexion").addEventListener("submit", seConnecter);
$("bouton-deconnexion").addEventListener("click", deconnecter);
$("recherche-stock").addEventListener("input", chargerStock);
$("recherche-entrees").addEventListener("input", chargerEntrees);
$("bouton-inventaire").addEventListener("click", enregistrerInventaire);
$("formulaire-produit").addEventListener("submit", enregistrerProduit);
$("bouton-annuler-produit").addEventListener("click", viderFormulaireProduit);
$("bouton-encaisser").addEventListener("click", encaisser);
$("formulaire-chat").addEventListener("submit", envoyerQuestion);

for (const bouton of document.querySelectorAll(".barre-navigation button[data-vue]")) {
  bouton.addEventListener("click", () => changerVue(bouton.dataset.vue));
}

// Clics délégués (les listes sont regénérées à chaque chargement).
document.addEventListener("click", (evenement) => {
  const cible = evenement.target.closest("button");
  if (!cible) return;
  if (cible.dataset.ajouter) ajouterAuPanier(cible.dataset.ajouter);
  if (cible.dataset.entrer) entrerStock(cible.dataset.entrer);
  if (cible.dataset.editerProduit) editerProduit(cible.dataset.editerProduit);
  if (cible.dataset.supprimerProduit) supprimerProduit(cible.dataset.supprimerProduit, cible);
  if (cible.dataset.plus) modifierQuantite(cible.dataset.plus, +1);
  if (cible.dataset.moins) modifierQuantite(cible.dataset.moins, -1);
});

// --- Démarrage ---------------------------------------------------------------
(async function demarrer() {
  await verifierServeur();
  if (etat.jeton) {
    $("vue-connexion").classList.add("cache");
    $("vue-app").classList.remove("cache");
    appliquerNavigation();
  }
})();
