// Les zones de la page qu'on va remplir
const conversation = document.getElementById("conversation");
const formulaire = document.getElementById("formulaire");
const saisie = document.getElementById("saisie");
const listeSouvenirs = document.getElementById("souvenirs");
const listeRecherches = document.getElementById("recherches");
const noyau = document.getElementById("noyau");
const etat = document.getElementById("etat");
const statut = document.getElementById("statut");
const horloge = document.getElementById("horloge");
const nbSouvenirs = document.getElementById("nb-souvenirs");
const nbRecherches = document.getElementById("nb-recherches");
const duree = document.getElementById("duree");

let bulleNeo = null;       // la bulle de Néo en train de s'écrire
let recherches = 0;        // nombre de recherches web depuis l'ouverture
let debutReponse = null;   // moment où tu as envoyé ton message

// Écrit un nombre sur 2 chiffres : 7 → "07"
const deuxChiffres = (n) => String(n).padStart(2, "0");

const ETATS = {
  veille: "EN VEILLE",
  ecoute: "À L'ÉCOUTE",
  reflexion: "ANALYSE EN COURS",
  parole: "TRANSMISSION",
};

// Ajoute une bulle dans la conversation.
// textContent = affiché comme du TEXTE, jamais exécuté comme du code (sécurité)
function ajouterBulle(auteur, texte) {
  const bulle = document.createElement("div");
  bulle.className = "bulle " + auteur;
  bulle.textContent = texte;
  conversation.appendChild(bulle);
  conversation.scrollTop = conversation.scrollHeight;
  return bulle;
}

function changerEtat(nouvelEtat) {
  noyau.className = nouvelEtat;
  etat.textContent = ETATS[nouvelEtat] || nouvelEtat.toUpperCase();
}

function ajouterRecherche(requete) {
  const ligne = document.createElement("li");
  ligne.textContent = "› " + requete;
  listeRecherches.prepend(ligne);
  while (listeRecherches.children.length > 6) listeRecherches.lastChild.remove();
}

function ajouterSources(liste) {
  const bloc = ajouterBulle("systeme", "Sources : ");
  for (const [titre, url] of liste) {
    if (!/^https?:\/\//.test(url)) continue;   // on n'accepte que de vrais liens web
    const lien = document.createElement("a");
    lien.href = url;
    lien.textContent = titre;
    lien.target = "_blank";
    lien.rel = "noopener";
    bloc.append(lien, " ");
  }
}

async function chargerSouvenirs() {
  const souvenirs = await (await fetch("/souvenirs")).json();
  nbSouvenirs.textContent = deuxChiffres(souvenirs.length);
  listeSouvenirs.replaceChildren();
  for (const s of souvenirs) {
    const ligne = document.createElement("li");
    ligne.textContent = "› " + s;
    listeSouvenirs.appendChild(ligne);
  }
}

async function chargerHistorique() {
  const messages = await (await fetch("/historique")).json();
  for (const m of messages) ajouterBulle(m.role === "user" ? "toi" : "neo", m.content);
}

// --- Le canal d'annonces en direct venant de Python ---
const flux = new EventSource("/flux");
flux.onopen = () => { statut.textContent = "SYSTÈME EN LIGNE"; statut.className = ""; };
flux.onerror = () => { statut.textContent = "CONNEXION PERDUE"; statut.className = "hors-ligne"; };
flux.onmessage = (e) => {
  const a = JSON.parse(e.data);
  switch (a.type) {
    case "message_utilisateur":
      ajouterBulle("toi", a.texte);
      bulleNeo = null;
      debutReponse = performance.now();   // on lance le chronomètre
      break;
    case "texte":
      if (!bulleNeo) bulleNeo = ajouterBulle("neo", "");
      bulleNeo.textContent += a.morceau;
      conversation.scrollTop = conversation.scrollHeight;
      break;
    case "etat":
      changerEtat(a.etat);
      if (a.etat === "veille" && debutReponse !== null) {   // réponse terminée : on arrête le chrono
        duree.textContent = ((performance.now() - debutReponse) / 1000).toFixed(1) + " s";
        debutReponse = null;
      }
      break;
    case "recherche_debut":
      ajouterBulle("systeme", "🔎 Recherche sur le web...");
      bulleNeo = null;
      break;
    case "recherche":
      ajouterRecherche(a.requete);
      nbRecherches.textContent = deuxChiffres(++recherches);
      break;
    case "souvenir_ajoute":
      ajouterBulle("systeme", "💾 Retenu : " + a.fait);
      chargerSouvenirs();
      break;
    case "souvenir_oublie":
      ajouterBulle("systeme", "🗑️ Oublié : " + a.souvenir);
      chargerSouvenirs();
      break;
    case "sources":
      ajouterSources(a.liste);
      break;
    case "avertissement":
      ajouterBulle("systeme", a.message);
      break;
    case "erreur":
      ajouterBulle("erreur", a.message);
      break;
  }
};

// --- Envoi d'un message ---
formulaire.addEventListener("submit", async (e) => {
  e.preventDefault();                 // empêche la page de se recharger
  const texte = saisie.value.trim();
  if (!texte) return;
  saisie.value = "";
  const reponse = await fetch("/message", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ texte }),
  });
  if (!reponse.ok) {
    const details = await reponse.json().catch(() => ({}));
    ajouterBulle("erreur", details.erreur || "Erreur " + reponse.status);
  }
});

// --- Horloge ---
function mettreAJourHorloge() {
  const maintenant = new Date();
  const date = maintenant.toLocaleDateString("fr-FR",
    { weekday: "long", day: "2-digit", month: "short", year: "numeric" });
  horloge.textContent = date.toUpperCase() + "   " + maintenant.toLocaleTimeString("fr-FR");
}
setInterval(mettreAJourHorloge, 1000);

mettreAJourHorloge();
chargerSouvenirs();
chargerHistorique();
