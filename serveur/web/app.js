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
let vueActive = "tableau";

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
    changerVue("tableau");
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
  if (cible.dataset.plus) modifierQuantite(cible.dataset.plus, +1);
  if (cible.dataset.moins) modifierQuantite(cible.dataset.moins, -1);
});

// --- Démarrage ---------------------------------------------------------------
(async function demarrer() {
  await verifierServeur();
  if (etat.jeton) {
    $("vue-connexion").classList.add("cache");
    $("vue-app").classList.remove("cache");
    changerVue("tableau");
  }
})();
