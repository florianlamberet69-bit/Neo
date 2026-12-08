// Les zones de la page qu'on va remplir
const conversation = document.getElementById("conversation");
const formulaire = document.getElementById("formulaire");
const saisie = document.getElementById("saisie");
const listeRecherches = document.getElementById("recherches");
const noyau = document.getElementById("noyau");
const etat = document.getElementById("etat");
const statut = document.getElementById("statut");
const horloge = document.getElementById("horloge");
const boutonMicro = document.getElementById("micro");
let microActif = false;

let bulleNeo = null;       // la bulle de Néo en train de s'écrire
let sousTitres = false;    // true quand Néo parle : le texte s'affiche au rythme de la voix

// Écrit un nombre sur 2 chiffres : 7 → "07"
const deuxChiffres = (n) => String(n).padStart(2, "0");

const ETATS = {
  veille: "ENDORMI",
  ecoute: "À L'ÉCOUTE",
  conversation: "EN CONVERSATION",
  reflexion: "ANALYSE EN COURS",
  parole: "TRANSMISSION",
  calibrage: "CALIBRAGE DU MICRO",
};

// Ajoute une bulle dans la conversation.
// Le texte est toujours échappé : jamais exécuté comme du code (sécurité). Néo est mis en forme (texte.js).
function ajouterBulle(auteur, texte) {
  const bulle = document.createElement("div");
  bulle.className = "bulle " + auteur;
  remplirBulle(bulle, texte);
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

async function chargerHistorique() {
  const messages = await (await fetch("/historique")).json();
  for (const m of messages) {
    // La demande d'une tâche automatique s'affiche comme une annonce, pas comme un message de toi
    const tache = m.role === "user" && m.content.match(/^\[Tâche automatique « (.+?) »\]/);
    if (tache) ajouterBulle("systeme", "Tâche auto · " + tache[1]);
    else ajouterBulle(m.role === "user" ? "toi" : "neo", m.content);
  }
}

// --- La transcription en direct et le chronomètre (sous l'avatar) ---
const zoneDirect = document.getElementById("direct");
const boutonLatence = document.getElementById("latence");
let effacerDirect = null, derniereIA = null;
function afficherDirect(texte, duree = 6000) {
  clearTimeout(effacerDirect);
  if (texte) {
    zoneDirect.textContent = texte;                                // toute ta phrase, même longue
    zoneDirect.classList.toggle("longue", texte.length > 140);
    zoneDirect.classList.toggle("tres-longue", texte.length > 320);
    zoneDirect.classList.add("visible");
    zoneDirect.scrollTop = zoneDirect.scrollHeight;                // (la fin de ce que tu dis reste visible)
    effacerDirect = setTimeout(() => afficherDirect(""), duree);   // (si la phrase n'aboutit pas)
  } else {
    zoneDirect.classList.remove("visible");
  }
}
const secondes = (v) => (v === null || v === undefined ? "—" : v.toFixed(1).replace(".", ",") + " s");
function afficherLatence(m) {
  if (!m.vocal || m.total === null || m.total === undefined) return;
  boutonLatence.hidden = false;
  boutonLatence.textContent = "⏱ " + secondes(m.total);
  boutonLatence.className = m.total > 3 ? "lente" : m.total < 1.8 ? "rapide" : "";
  boutonLatence.title = "Temps de réponse (de la fin de ta phrase au début de sa réponse)\n"
    + "· transcription : " + secondes(m.transcription) + "\n"
    + "· premier mot de Claude : " + secondes(m.reflexion) + "\n"
    + "· premier son : " + secondes(m.attente) + "\n"
    + (m.moyenne ? "Médiane des dernières réponses : " + secondes(m.moyenne) + "\n" : "")
    + (derniereIA ? "IA : " + derniereIA.ia + " (" + derniereIA.raison + ")" : "");
}
boutonLatence.addEventListener("click", async () => {
  const r = await (await fetch("/latences")).json();
  const o = await (await fetch("/orchestrateur")).json();
  if (o.niveaux) {
    const n = o.niveaux;
    ajouterBulle("systeme", `🧭 Orchestrateur : ${n.rapide || 0} petites demandes (Haiku), ${n.courant || 0} courantes `
      + `(Sonnet), ${n.expert || 0} exigeantes (ton IA). Économie estimée : ${o.economie_pourcent} % `
      + `(${o.economie_dollars.toFixed(2)} $).`);
  }
  if (!r.nombre) return;
  ajouterBulle("systeme", `⏱ Sur les ${r.nombre} dernières réponses vocales : médiane ${secondes(r.mediane)} `
    + `(meilleure ${secondes(r.meilleure)}, pire ${secondes(r.pire)}). En détail, médianes : transcription `
    + `${secondes(r.transcription)}, premier mot ${secondes(r.reflexion)}, premier son ${secondes(r.attente)}.`);
});

// --- Le canal d'annonces en direct venant de Python ---
const flux = new EventSource("/flux?page=" + encodeURIComponent(window.NEO_PAGE || ""));
// Le point à côté du logo : vert = en ligne, rouge = connexion perdue
flux.onopen = () => {
  statut.title = "Système en ligne"; statut.className = "";
  window.dispatchEvent(new CustomEvent("neo-connexion", { detail: { enLigne: true } }));
};
flux.onerror = () => {
  statut.title = "Connexion perdue"; statut.className = "hors-ligne";
  window.dispatchEvent(new CustomEvent("neo-connexion", { detail: { enLigne: false } }));   // (l'avatar grésille)
};
flux.onmessage = (e) => {
  const a = JSON.parse(e.data);
  window.dispatchEvent(new CustomEvent("neo-evenement", { detail: a }));   // l'avatar écoute tout (émotions, souvenirs...)
  switch (a.type) {
    case "message_utilisateur":
      // Ta demande complète reste affichée sous l'avatar pendant que Néo réfléchit et commence à répondre
      if (a.vocal) afficherDirect(a.texte, 20000); else afficherDirect("");
      ajouterBulle("toi", a.texte);
      if (typeof conversationEnCours === "function") conversationEnCours();   // tu parles : rien ne devient flou
      bulleNeo = null;
      sousTitres = Boolean(a.vocal);
      break;
    case "texte":
      if (sousTitres) break;      // en vocal, le texte arrivera avec la voix
      if (!bulleNeo) bulleNeo = ajouterBulle("neo", "");
      completerBulle(bulleNeo, a.morceau);
      break;
    case "etat":
      changerEtat(a.etat);
      if (a.etat === "veille" || a.etat === "ecoute" || a.etat === "conversation") sousTitres = false;
      break;
    case "voix_lecture":          // un son commence, se met en pause, reprend, finit → la bouche de l'avatar
    case "voix_pause":
    case "voix_reprise":
    case "voix_fin":
    case "voix_enveloppe":        // (voix en flux : le volume arrive au fil du son)
      window.dispatchEvent(new CustomEvent("neo-voix", { detail: a }));
      break;
    case "parole_phrase":         // Néo commence à dire une phrase → on l'affiche
      if (!bulleNeo) bulleNeo = ajouterBulle("neo", "");
      completerBulle(bulleNeo, (bulleNeo.brut ? " " : "") + a.texte);
      break;
    case "recherche_debut":
      ajouterBulle("systeme", "🔎 Recherche sur le web...");
      bulleNeo = null;
      break;
    case "recherche":
      ajouterRecherche(a.requete);
      pointRadar(true);          // un point doré sur le radar
      break;
    case "souvenir_ajoute":
      ajouterBulle("systeme", "💾 Retenu : " + a.fait);
      break;
    case "souvenir_oublie":
      ajouterBulle("systeme", "🗑️ Oublié : " + a.souvenir);
      break;
    case "souvenir_classe":
      ajouterBulle("systeme", "🗂️ Rangé dans « " + a.rubrique + " » : " + a.souvenir);
      break;
    case "note_ajoutee":
      ajouterBulle("systeme", "Noté : " + a.texte);
      chargerNotes();
      break;
    case "note_supprimee":
      ajouterBulle("systeme", "Note supprimée : " + a.texte);
      chargerNotes();
      break;
    case "notes_modifiees":
      chargerNotes();
      break;
    case "agenda_ajoute":
    case "agenda_modifie":
    case "agenda_supprime":
      ajouterBulle("systeme", { agenda_ajoute: "Agenda, ajouté : ", agenda_modifie: "Agenda, modifié : ",
                                agenda_supprime: "Agenda, supprimé : " }[a.type] + a.texte);
      chargerAgenda();
      break;
    case "agenda_change":
      chargerAgenda();
      break;
    case "meteo_consultee":
      ajouterBulle("systeme", "Météo consultée : " + a.lieu);
      break;
    case "pc_action":
      ajouterBulle("systeme", "PC : " + a.texte);
      break;
    case "fiche_ajoutee":
    case "fiche_modifiee":
    case "fiche_supprimee":
      ajouterBulle("systeme", { fiche_ajoutee: "Ajouté — ", fiche_modifiee: "Modifié — ",
                                fiche_supprimee: "Supprimé — " }[a.type] + a.texte);
      break;
    case "fiches_modifiees":
      rafraichirFiches(a.section, a.categorie);
      break;
    case "discussions_modifiees":
      rafraichirDiscussions();
      break;
    case "discussion_rangee":
      ajouterBulle("systeme", "Rangé dans Bibliothèque › Discussions : " + a.texte);
      break;
    case "conversation_effacee":
      conversation.replaceChildren();
      bulleNeo = null;
      ajouterBulle("systeme", "Nouvelle discussion. L'ancienne est rangée dans Bibliothèque › Discussions.");
      break;
    case "conversation_reprise":
      conversation.replaceChildren();
      bulleNeo = null;
      chargerHistorique();
      break;
    case "agents_modifies":
      rafraichirAgents();
      break;
    case "assistant_change":
      ajouterBulle("systeme", a.assistant ? "Assistant actif : " + a.assistant : "Retour à Néo.");
      rafraichirAgents();
      break;
    case "tache_auto_debut":
      ajouterBulle("systeme", "Tâche auto · " + a.tache);
      bulleNeo = null;
      sousTitres = false;
      break;
    case "tache_auto_rangee":
      ajouterBulle("systeme", a.texte);
      break;
    case "consommation":
      chargerConsommation();
      break;
    case "rappel":
      ajouterBulle("systeme", "RAPPEL : " + a.texte);
      signalerRappel();
      break;
    case "sources":
      ajouterSources(a.liste);
      break;
    case "info":
      ajouterBulle("systeme", a.message);
      break;
    case "voix_modifiee":         // voix changée (dans le panneau ou en le demandant à Néo)
      if (typeof chargerVoix === "function") chargerVoix();
      break;
    case "hochement":             // tu marques une pause : Néo « hoche la tête » (il t'écoute, continue)
      noyau.animate(
        [{ filter: "brightness(1)" }, { filter: "brightness(1.6)" }, { filter: "brightness(1)" }],
        { duration: 450, easing: "ease-out" });
      break;
    case "suite_phrase": {        // tu continuais ta phrase : la bulle incomplète est remplacée par la phrase entière
      const bulles = conversation.querySelectorAll(".bulle.toi");
      if (bulles.length) bulles[bulles.length - 1].remove();
      bulleNeo = null;
      break;
    }
    case "pas_pour_moi": {        // ce n'était pas pour Néo : la bulle disparaît
      const bulles = conversation.querySelectorAll(".bulle.toi");
      if (bulles.length) bulles[bulles.length - 1].remove();
      if (bulleNeo) { bulleNeo.remove(); bulleNeo = null; }
      ajouterBulle("systeme", "🔇 Ce n'était pas pour moi, je continue d'écouter.");
      break;
    }
    case "entendu_ignore":        // phrase douteuse en conversation (télé, discussion à côté) : ignorée
      afficherDirect("");
      ajouterBulle("systeme", "🔇 Pas sûr que c'était pour moi : « " + a.texte + " » (redis « Néo » si oui)");
      break;
    case "interruption":
      ajouterBulle("systeme", "⏹ Interrompu.");
      bulleNeo = null;
      sousTitres = false;
      break;
    case "avertissement":
      ajouterBulle("systeme", a.message);
      break;
    case "erreur":
      ajouterBulle("erreur", a.message);
      break;
    case "micro":
      afficherMicro(a.actif);
      break;
    case "reveil":                // Néo se réveille et te salue (micro coupé)
      ajouterBulle("neo", a.texte);
      break;
    case "eveil":                 // le bouton Réveiller / Endormir (aussi dans les autres fenêtres ouvertes)
      afficherEveil(a.eveille);
      break;
    case "transcription_direct":  // ce que tu dis, pendant que tu parles
      afficherDirect(a.texte);
      break;
    case "latence":               // le chronomètre : temps de réponse de Néo
      afficherLatence(a);
      break;
    case "orchestration":         // l'IA choisie par l'orchestrateur pour cette demande
      derniereIA = a;
      window.dispatchEvent(new CustomEvent("neo-orchestration", { detail: a }));
      break;
    case "orchestrateur_modifie": // mode ou conseiller changés (panneau, ou demandé à Néo)
      window.dispatchEvent(new CustomEvent("neo-orchestrateur-modifie"));
      break;
  }
};

// --- Couper Néo : clic sur son visage, ou Échap, pendant qu'il réfléchit ou parle ---
function neoOccupe() {
  return noyau.classList.contains("parole") || noyau.classList.contains("reflexion");
}

async function interrompreNeo() {
  if (!neoOccupe()) return false;
  await fetch("/interrompre", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  });
  return true;
}

noyau.addEventListener("click", interrompreNeo);
addEventListener("keydown", (e) => {     // Échap : d'abord couper Néo s'il parle (sinon, les fenêtres)
  if (e.key === "Escape" && neoOccupe()) {
    e.stopImmediatePropagation();
    interrompreNeo();
  }
}, true);

// --- Bouton micro ---
function afficherMicro(actif) {
  microActif = actif;
  boutonMicro.classList.toggle("actif", actif);
  document.getElementById("micro-etat").textContent = actif ? "ON" : "OFF";
  boutonMicro.title = actif ? "Micro allumé : dis « Néo » puis ta demande (« stop » pour le couper)"
                            : "Micro éteint : clique pour l'allumer";
}

boutonMicro.addEventListener("click", async () => {
  const reponse = await fetch("/micro", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ actif: !microActif }),
  });
  if (!reponse.ok) ajouterBulle("erreur", "Impossible de changer l'état du micro.");
});

// Réveiller / Endormir : un seul bouton. Réveillé, Néo te salue (micro coupé) ; endormi, il se tait et repasse en veille
let neoEveille = false;
function afficherEveil(eveille) {
  neoEveille = eveille;
  const b = document.getElementById("reveil");
  if (!b) return;
  b.textContent = eveille ? "☾ Endormir" : "☀ Réveiller";
  b.classList.toggle("eveille", eveille);
  b.title = eveille ? "Endormir Néo : il se tait, coupe le micro et repasse en veille"
                    : "Réveiller Néo (le micro reste coupé) : il te salue et te propose les dernières informations";
}
document.getElementById("reveil")?.addEventListener("click", async () => {
  const reponse = await fetch("/reveil", { method: "POST", headers: { "Content-Type": "application/json" },
                                           body: JSON.stringify({ eveille: !neoEveille }) });
  if (!reponse.ok) ajouterBulle("erreur", neoEveille ? "Impossible d'endormir Néo." : "Impossible de réveiller Néo.");
  else afficherEveil((await reponse.json()).eveille);
});
fetch("/reveil").then((r) => r.json()).then((d) => afficherEveil(Boolean(d.eveille))).catch(() => {});

async function chargerEtatMicro() {
  const etatMicro = await (await fetch("/micro")).json();
  afficherMicro(etatMicro.actif);
}

// --- Zone d'écriture : plusieurs lignes, sans limite de longueur (on peut coller un long texte) ---
function ajusterSaisie() {            // la zone grandit avec le texte (jusqu'à 40 % de l'écran, puis elle défile)
  saisie.style.height = "auto";
  saisie.style.height = saisie.scrollHeight + 2 + "px";
}
saisie.addEventListener("input", ajusterSaisie);
saisie.addEventListener("keydown", (e) => {   // Entrée = envoyer, Maj+Entrée = nouvelle ligne
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    formulaire.requestSubmit();
  }
});

// --- Envoi d'un message ---
// Les idées de questions de l'accueil (Communication vide) : un clic = la question est envoyée
for (const b of document.querySelectorAll("#accueil-conv .suggestion")) {
  b.addEventListener("click", () => {
    saisie.value = b.textContent;
    formulaire.requestSubmit();
  });
}

formulaire.addEventListener("submit", async (e) => {
  e.preventDefault();                 // empêche la page de se recharger
  const texte = saisie.value.trim();
  if (!texte || !confirmerLongTexte(texte)) return;
  saisie.value = "";
  ajusterSaisie();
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
chargerHistorique();
chargerEtatMicro();
