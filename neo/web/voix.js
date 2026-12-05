// --- La rubrique « voix » : compteur Deepgram du mois, et choix de la voix de Néo (avec un extrait à écouter) ---
const carteVoix = document.getElementById("carte-voix");
const panneauVoix = document.getElementById("panneau-voix");
let extraitEnCours = null;           // l'extrait audio qui joue (un seul à la fois)
// ElevenLabs : les filtres choisis et le nombre de pages affichées (gardés quand le panneau se rafraîchit)
const filtresEleven = { genre: "", usage: "conversation", recherche: "", pages: 1 };

async function lireEleven() {
  const resultat = { voix: [], encore: false };
  for (let page = 0; page < filtresEleven.pages; page++) {
    const params = new URLSearchParams({ page });
    if (filtresEleven.genre) params.set("genre", filtresEleven.genre);
    if (filtresEleven.usage) params.set("usage", filtresEleven.usage);
    if (filtresEleven.recherche) params.set("recherche", filtresEleven.recherche);
    const d = await (await fetch("/voix/eleven?" + params)).json();
    Object.assign(resultat, d, { voix: resultat.voix.concat(d.voix) });
    if (!d.encore) break;
  }
  return resultat;
}

function minutesTexte(m) {
  return m.toLocaleString("fr-FR", { maximumFractionDigits: 1 }) + " min";
}

async function chargerVoix() {
  let donnees;
  try {
    donnees = await (await fetch("/voix")).json();
  } catch {
    return;                          // serveur occupé ou coupé : on réessaiera
  }
  const dg = donnees.deepgram;
  // ElevenLabs (seulement panneau ouvert) : lu AVANT de reconstruire le panneau, pour ne jamais l'afficher deux fois
  const eleven = donnees.voix.find((v) => v.id === "eleven");
  let donneesEleven = null;
  if (eleven && eleven.disponible && !panneauVoix.hidden) {
    try { donneesEleven = await lireEleven(); } catch { /* on réessaiera */ }
  }
  const actuelle = donnees.voix.find((v) => v.actif);
  const euros = dg.dollars_mois * donnees.taux;

  // La carte de l'en-tête (même style que les cartes des IA)
  carteVoix.replaceChildren();
  const ligne = (classe, texte) => {
    const span = document.createElement("span");
    span.className = classe;
    span.textContent = texte;
    carteVoix.append(span);
  };
  ligne("ia-nom", "♪ " + (actuelle ? actuelle.nom : "Voix"));
  ligne("ia-tokens", dg.active ? "Deepgram " + minutesTexte(dg.minutes) : "Google");
  if (dg.active) ligne("ia-cout", formaterEuros(euros));
  carteVoix.title = "Voix de Néo et compteur Deepgram du mois · clic : changer de voix";

  // Le panneau détaillé
  panneauVoix.replaceChildren();
  const titre = (texte) => {
    const h = document.createElement("div");
    h.className = "voix-titre";
    h.textContent = texte;
    panneauVoix.append(h);
  };
  const info = (texte) => {
    const p = document.createElement("div");
    p.className = "voix-info";
    p.textContent = texte;
    panneauVoix.append(p);
  };

  titre("DEEPGRAM · CE MOIS-CI");
  if (dg.active) {
    info("Transcription de ta voix : " + minutesTexte(dg.minutes));
    info("Voix Deepgram : " + dg.caracteres.toLocaleString("fr-FR") + " caractères");
    info("Coût estimé : " + formaterEuros(euros));
    info("Crédit offert restant (estimation) : " + dg.credit_restant.toLocaleString("fr-FR") + " $");
  } else {
    info("Pas de clé Deepgram : la transcription passe par Google (gratuit).");
  }

  titre("VOIX DE NÉO");
  for (const v of donnees.voix) {
    const rangee = document.createElement("div");
    rangee.className = "voix-rangee" + (v.actif ? " actif" : "") + (v.disponible ? "" : " indisponible");

    const ecouter = document.createElement("button");
    ecouter.type = "button";
    ecouter.className = "voix-ecouter";
    ecouter.textContent = "▶";
    ecouter.title = "Écouter un extrait";
    ecouter.disabled = !v.disponible;
    ecouter.addEventListener("click", (e) => { e.stopPropagation(); ecouterVoix(v.id, ecouter); });

    const choisir = document.createElement("button");
    choisir.type = "button";
    choisir.className = "voix-choisir";
    choisir.disabled = !v.disponible || v.actif;
    const nom = document.createElement("span");
    nom.className = "voix-nom";
    nom.textContent = (v.actif ? "● " : "") + v.nom;
    const desc = document.createElement("span");
    desc.className = "voix-desc";
    desc.textContent = v.disponible ? v.description : v.description + " — clé Deepgram nécessaire";
    choisir.append(nom, desc);
    choisir.title = v.actif ? "Voix actuelle" : "Choisir cette voix";
    choisir.addEventListener("click", (e) => { e.stopPropagation(); choisirVoix(v.id, v.nom); });

    rangee.append(ecouter, choisir);
    panneauVoix.append(rangee);
  }

  // ElevenLabs : le quota du mois et le choix de la voix dans ta bibliothèque (seulement panneau ouvert)
  if (donneesEleven) afficherEleven(donneesEleven, titre, info);

  // Réglage fin de la voix actuelle (voix Microsoft seulement : Deepgram ne le permet pas en français)
  if (actuelle && actuelle.reglable) {
    titre("RÉGLER " + actuelle.nom.toUpperCase());
    const curseur = (cle, libelle, min, max, unite, aide) => {
      const rangee = document.createElement("label");
      rangee.className = "voix-curseur";
      const nom = document.createElement("span");
      nom.textContent = libelle;
      const entree = document.createElement("input");
      entree.type = "range";
      entree.min = min; entree.max = max; entree.step = 1;
      entree.value = actuelle.reglage[cle];
      const valeur = document.createElement("span");
      valeur.className = "voix-valeur";
      const afficher = () => { valeur.textContent = (entree.value > 0 ? "+" : "") + entree.value + " " + unite; };
      afficher();
      rangee.title = aide;
      entree.addEventListener("input", afficher);
      entree.addEventListener("change", () => reglerVoix(actuelle.id, { [cle]: Number(entree.value) }));
      rangee.append(nom, entree, valeur);
      panneauVoix.append(rangee);
    };
    curseur("hauteur", "Hauteur", -20, 20, "Hz", "Plus bas = voix plus grave et plus chaude");
    curseur("debit", "Débit", -30, 30, "%", "Plus haut = plus vive, plus bas = plus posée");
    curseur("volume", "Volume", -30, 30, "%", "Volume de la voix");
    const conseil = document.createElement("button");
    conseil.type = "button";
    conseil.className = "voix-conseil";
    conseil.textContent = "Réglage conseillé";
    conseil.addEventListener("click", () => reglerVoix(actuelle.id, { conseil: true }));
    panneauVoix.append(conseil);
  }
}

function afficherEleven(d, titre, info) {
  titre("ELEVENLABS · VOIX FRANÇAISES");
  const el = (balise, classe, texte) => {
    const x = document.createElement(balise);
    if (classe) x.className = classe;
    if (texte !== undefined) x.textContent = texte;
    return x;
  };

  // Le quota du mois, en barre
  const ab = d.abonnement;
  if (ab && ab.quota) {
    const part = Math.min(1, ab.utilises / ab.quota);
    const bloc = el("div", "eleven-quota");
    const barre = el("div", "eleven-barre");
    const rempli = el("div", "eleven-rempli" + (part > 0.85 ? " presque" : ""));
    rempli.style.width = (part * 100).toFixed(1) + "%";
    barre.append(rempli);
    let texte = ab.utilises.toLocaleString("fr-FR") + " / " + ab.quota.toLocaleString("fr-FR") + " caractères ce mois-ci";
    if (ab.renouvellement) {
      texte += " · renouvelé le " + new Date(ab.renouvellement * 1000).toLocaleDateString("fr-FR", { day: "numeric", month: "long" });
    }
    bloc.append(barre, el("div", "voix-info", texte));
    panneauVoix.append(bloc);
  } else if (ab && ab.erreur) {
    info(ab.erreur);
  }

  // La voix actuelle
  const infos = d.choisie_infos;
  const actuelle = el("div", "eleven-actuelle");
  actuelle.append(el("span", "eleven-etiquette", "Voix actuelle"),
    el("span", "voix-nom", infos ? infos.nom : (d.choisie ? "une voix non française : choisis-en une ci-dessous" : "aucune")));
  if (infos && infos.details) actuelle.append(el("span", "voix-desc", infos.details));
  panneauVoix.append(actuelle);

  // Les filtres : genre, usage, recherche
  const filtres = el("div", "eleven-filtres");
  const puce = (libelle, actif, changer) => {
    const b = el("button", "eleven-puce" + (actif ? " actif" : ""), libelle);
    b.type = "button";
    b.addEventListener("click", (e) => { e.stopPropagation(); changer(); filtresEleven.pages = 1; chargerVoix(); });
    filtres.append(b);
  };
  puce("Toutes", !filtresEleven.genre, () => { filtresEleven.genre = ""; });
  puce("Femmes", filtresEleven.genre === "female", () => { filtresEleven.genre = "female"; });
  puce("Hommes", filtresEleven.genre === "male", () => { filtresEleven.genre = "male"; });
  filtres.append(el("span", "eleven-separe", "|"));
  puce("Conversation", filtresEleven.usage === "conversation", () => { filtresEleven.usage = "conversation"; });
  puce("Tous usages", !filtresEleven.usage, () => { filtresEleven.usage = ""; });
  panneauVoix.append(filtres);

  const recherche = el("form", "eleven-recherche");
  const champ = el("input", "voix-id");
  champ.type = "search";
  champ.placeholder = "Chercher : chaleureuse, jeune, drôle, grave…";
  champ.value = filtresEleven.recherche;
  const go = el("button", "voix-conseil", "Chercher");
  go.type = "submit";
  recherche.append(champ, go);
  recherche.addEventListener("submit", (e) => {
    e.preventDefault();
    filtresEleven.recherche = champ.value.trim();
    filtresEleven.pages = 1;
    chargerVoix();
  });
  panneauVoix.append(recherche);

  if (d.erreur) {
    info("ElevenLabs : " + d.erreur + ".");
    return;
  }
  if (!d.voix.length) {
    info("Aucune voix française ne correspond. Essaie un autre mot ou « Tous usages ».");
    return;
  }

  // Les voix (extraits en français, gratuits)
  const liste = el("div", "eleven-liste");
  for (const v of d.voix) {
    const choisie = v.id === d.choisie;
    const rangee = el("div", "voix-rangee" + (choisie ? " actif" : ""));
    const ecouter = el("button", "voix-ecouter", "▶");
    ecouter.type = "button";
    ecouter.title = "Écouter un extrait (gratuit)";
    ecouter.disabled = !v.extrait;
    ecouter.addEventListener("click", (e) => { e.stopPropagation(); jouerExtrait(v.extrait, ecouter); });
    const choisir = el("button", "voix-choisir");
    choisir.type = "button";
    const titreVoix = el("span", "voix-nom", (choisie ? "● " : "") + v.nom);
    if (v.sous_titre) titreVoix.append(el("span", "eleven-sous-titre", " · " + v.sous_titre));
    choisir.append(titreVoix, el("span", "voix-desc", v.details));
    choisir.title = choisie ? "Voix actuelle" : "Néo parlera avec cette voix";
    choisir.disabled = choisie;
    choisir.addEventListener("click", async (e) => {
      e.stopPropagation();
      const r = await fetch("/voix/eleven", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: v.id, nom: v.nom, details: v.details }),
      });
      if (r.ok) ajouterBulle("systeme", "Néo parle maintenant avec la voix " + v.nom + " (ElevenLabs).");
      else ajouterBulle("erreur", "Impossible de choisir cette voix.");
      chargerVoix();
    });
    rangee.append(ecouter, choisir);
    liste.append(rangee);
  }
  panneauVoix.append(liste);
  if (d.encore) {
    const plus = el("button", "voix-conseil", "Plus de voix");
    plus.type = "button";
    plus.addEventListener("click", (e) => { e.stopPropagation(); filtresEleven.pages += 1; chargerVoix(); });
    panneauVoix.append(plus);
  }
}

function jouerExtrait(adresse, bouton) {
  if (extraitEnCours) extraitEnCours.pause();
  const audio = new Audio(adresse);
  extraitEnCours = audio;
  audio.addEventListener("playing", () => { bouton.textContent = "■"; });
  audio.addEventListener("ended", () => { bouton.textContent = "▶"; });
  audio.addEventListener("pause", () => { bouton.textContent = "▶"; });
  audio.play().catch(() => { bouton.textContent = "▶"; });
}

async function reglerVoix(id, changement) {
  const reponse = await fetch("/voix/reglage", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ voix: id, ...changement }),
  });
  if (!reponse.ok) {
    ajouterBulle("erreur", "Impossible de régler cette voix.");
    return;
  }
  await chargerVoix();
  const bouton = panneauVoix.querySelector(".voix-rangee.actif .voix-ecouter");
  if (bouton) ecouterVoix(id, bouton);       // on fait entendre le résultat tout de suite
}

function ecouterVoix(id, bouton) {
  if (extraitEnCours) extraitEnCours.pause();
  bouton.textContent = "…";
  const audio = new Audio("/voix/essai/" + encodeURIComponent(id));
  extraitEnCours = audio;
  audio.addEventListener("playing", () => { bouton.textContent = "■"; });
  audio.addEventListener("ended", () => { bouton.textContent = "▶"; });
  audio.addEventListener("pause", () => { bouton.textContent = "▶"; });
  audio.addEventListener("error", () => {
    bouton.textContent = "▶";
    ajouterBulle("erreur", "Impossible de faire écouter cette voix.");
  });
  audio.play().catch(() => { bouton.textContent = "▶"; });
}

async function choisirVoix(id, nom) {
  const reponse = await fetch("/voix", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ voix: id }),
  });
  if (reponse.ok) ajouterBulle("systeme", "Néo parle maintenant avec la voix " + nom + ".");
  else ajouterBulle("erreur", "Impossible de changer de voix.");
  chargerVoix();
}

// Ouvrir / fermer le panneau (un clic ailleurs le ferme)
carteVoix.addEventListener("click", (e) => {
  e.stopPropagation();
  panneauVoix.hidden = !panneauVoix.hidden;
  if (!panneauVoix.hidden) chargerVoix();
});
panneauVoix.addEventListener("click", (e) => e.stopPropagation());
document.addEventListener("click", () => { panneauVoix.hidden = true; });

// Mises à jour : le compteur toutes les 30 s (un changement de voix demandé à Néo arrive par app.js)
setInterval(() => { if (panneauVoix.hidden) chargerVoix(); }, 30000);
chargerVoix();
