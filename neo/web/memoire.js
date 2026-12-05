// Le système neuronal de Néo, en 3D.
// Un noyau lumineux d'où jaillissent des gerbes de fibres : une gerbe par rubrique de la mémoire.
// Chaque souvenir est un point brillant au bout d'une fibre ; les autres fibres sont le "décor".
// Trois vues : Neurone 3D (l'explosion), Orbe 3D (une sphère) et Anneaux à plat.
"use strict";

const toile = document.getElementById("carte");
const ctx = toile.getContext("2d");
const TOUR = Math.PI * 2;

const PALETTES = {
  spectre: ["#ff6a2b", "#ffc23d", "#22e5ff", "#ff4d5e", "#3dffa8", "#4f8bff", "#b45cff", "#ff4fd8", "#e8ff5c", "#ff9a4d"],
  feu:     ["#ff3d1f", "#ffb02e", "#ff5c8a", "#ffd94d", "#ff7a1f", "#ff8a5c", "#ffe7a3", "#ff4d4d", "#ffa35c", "#f2c14e"],
  glace:   ["#22e5ff", "#4f8bff", "#b9a6ff", "#3de8d0", "#8f8aff", "#7fdcff", "#6dffc7", "#c58cff", "#5ca8ff", "#3dffa8"],
  aurore:  ["#3dffa8", "#22e5ff", "#b45cff", "#6dffc7", "#4f8bff", "#ff6ad5", "#9dff5c", "#7fdcff", "#c58cff", "#3de8d0"],
  neon:    ["#ff2bd6", "#00f0ff", "#fff200", "#ff3864", "#7a5cff", "#00ff9f", "#ff8a00", "#2de2e6", "#f706cf", "#fdfdfd"],
  matrice: ["#3dff6a", "#00ff9f", "#b6ff3d", "#2bd96b", "#8dffb0", "#5cff3d", "#d4ff8a", "#00d48a", "#a6ffcf", "#3dffd0"],
  or:      ["#ffd36b", "#ffb02e", "#fff1c1", "#e8a23d", "#ffe08a", "#ffc65c", "#f2c14e", "#fffaf0", "#d9a441", "#ffcf7a"],
  plasma:  ["#b45cff", "#ff4fd8", "#4f8bff", "#ff6a9e", "#7a5cff", "#e05cff", "#5c7aff", "#ff8ad8", "#9d4dff", "#c58cff"],
  holo:    ["#a6f0ff", "#ffc6f3", "#c9b6ff", "#b6ffe0", "#fff3b6", "#9ad7ff", "#ffb6c9", "#d6c6ff", "#b6fff6", "#ffe0b6"],
};
// La couleur du noyau, des anneaux et des boutons, pour chaque palette
const NOYAUX = { spectre: "#5fd8ff", feu: "#ffb02e", glace: "#7fdcff", aurore: "#3dffa8", neon: "#ff2bd6",
                 matrice: "#3dff6a", or: "#ffd36b", plasma: "#b45cff", holo: "#c9f6ff" };
const NOMS_PALETTES = { spectre: "Spectre", feu: "Feu", glace: "Glace", aurore: "Aurore boréale", neon: "Néon",
                        matrice: "Matrice", or: "Or", plasma: "Plasma", holo: "Hologramme" };
const ORIGINE_TEXTE = {
  florian: "Tu me l'as confié",
  neo: "Retenu par Néo de lui-même",
  inconnue: "Souvenir d'avant (origine non notée)",
};

// --- L'état de la page ---
let palette = PALETTES[localStorage.getItem("memoire-palette")] ? localStorage.getItem("memoire-palette") : "spectre";
let effets = localStorage.getItem("memoire-effets") !== "non";
const masquees = new Set(JSON.parse(localStorage.getItem("memoire-masquees") || "[]"));   // branches cachées
let limite = null;        // la frise du temps : on ne montre que les souvenirs d'avant cette date (null = tous)
let modeLien = null;      // le souvenir qu'on est en train de relier à un autre
let enEdition = false;    // la fiche est-elle en mode « modifier / nouveau » ?
let aOuvrir = null;       // l'identifiant du souvenir à ouvrir dès qu'il sera chargé
const souris = { x: 0, y: 0 };
let vue = ["neurone", "orbe", "anneaux"].includes(new URLSearchParams(location.search).get("vue"))
  ? new URLSearchParams(location.search).get("vue") : "neurone";
let branches = [];        // une par rubrique : { nom, i, dir, souvenirs, rayonAnneau, ancre, boite }
let fibres = [];          // toutes les fibres lumineuses
let connus = null;        // les clés des fibres déjà affichées (pour repérer les nouveaux souvenirs)
let focus = null;         // la branche mise en avant
let selection = null;     // la fibre du souvenir ouvert dans la fiche
let survole = null;       // ce qui est sous la souris
let recherche = "";
let temps = 0;
let pas = 1;              // durée de la dernière image (1 = un soixantième de seconde)
let derniere = null;
const eclairs = [];
const ondes = [{ debut: 0 }];   // l'onde de choc du démarrage
let cliquables = [];      // les souvenirs visibles à l'écran, pour savoir sur quoi on clique

// La caméra : elle tourne autour du noyau
const cam = { lacet: 0.4, tangage: 0.22, zoom: 1, pause: 0 };
let L = 0, H = 0, focale = 1;
let trig = { cl: 1, sl: 0, ct: 1, st: 0 };

// --- Petits outils de calcul en 3D (un point = [x, y, z]) ---
const plus = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const fois = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
const croix = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const unitaire = (a) => fois(a, 1 / (Math.hypot(a[0], a[1], a[2]) || 1));
const borner = (x, min, max) => Math.max(min, Math.min(max, x));

// Deux directions perpendiculaires à "d" (pour écarter les fibres autour de leur axe)
function perpendiculaires(d) {
  const appui = Math.abs(d[1]) < 0.9 ? [0, 1, 0] : [1, 0, 0];
  const u = unitaire(croix(d, appui));
  return [u, croix(d, u)];
}

// Une direction prise au hasard dans un cône autour de "d"
function dansCone(d, ouverture, alea) {
  const [u, v] = perpendiculaires(d);
  const phi = alea() * TOUR, ecart = ouverture * Math.pow(alea(), 0.7);
  const cote = plus(fois(u, Math.cos(phi)), fois(v, Math.sin(phi)));
  return plus(fois(d, Math.cos(ecart)), fois(cote, Math.sin(ecart)));
}

// Des directions bien réparties sur une sphère (la "spirale d'or"), une par rubrique
function directions(n) {
  const liste = [];
  for (let i = 0; i < n; i++) {
    const y = n === 1 ? 0 : 1 - 2 * (i + 0.5) / n;
    const r = Math.sqrt(1 - y * y);
    const a = i * 2.39996;
    liste.push(unitaire([Math.cos(a) * r, y * 0.85, Math.sin(a) * r]));
  }
  return liste;
}

// Un hasard "prévisible" : le même nom donne toujours les mêmes nombres,
// pour que chaque branche garde sa forme d'une ouverture à l'autre
function hasard(graine) {
  let s = 0;
  for (const c of graine) s = (s * 31 + c.charCodeAt(0)) >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), s | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Passe d'un point 3D à un point sur l'écran (avec la perspective)
function projeter(p) {
  const x1 = p[0] * trig.cl - p[2] * trig.sl;
  const z1 = p[0] * trig.sl + p[2] * trig.cl;
  const y1 = p[1] * trig.ct - z1 * trig.st;
  const z2 = p[1] * trig.st + z1 * trig.ct;
  const k = focale / (z2 + 3.2);
  return { x: L / 2 + x1 * k, y: H / 2 + y1 * k, z: z2, k };
}
// Plus un point est proche de nous, plus il est lumineux
const clarte = (z) => borner(1 - (z + 1.4) / 2.8, 0, 1) * 0.75 + 0.25;

const couleur = (b) => PALETTES[palette][b.i % PALETTES[palette].length];
const noyau = () => NOYAUX[palette];

// --- Chargement des souvenirs ---

function creerFibre(b, souvenir, alea, cle) {
  const d = unitaire(dansCone(b.dir, souvenir ? 0.32 : 0.42, alea));
  const longueur = souvenir ? 0.85 + alea() * 0.35 : 0.4 + Math.pow(alea(), 0.6) * 1.05;
  const [u, v] = perpendiculaires(b.dir);
  const courbure = fois(plus(fois(u, alea() - 0.5), fois(v, alea() - 0.5)), 0.14);
  const dOrbe = unitaire(dansCone(b.dir, 0.75, alea));
  const pres = souvenir?.important ? 0.42 : 1;   // un souvenir important est épinglé près du noyau
  return {
    cle, b, souvenir, phase: alea() * TOUR, nouveau: null,
    neurone: { bout: fois(d, longueur * pres), ctrl: plus(fois(b.dir, longueur * 0.35 * pres), fois(courbure, pres)) },
    orbe: { bout: fois(dOrbe, (1 + alea() * 0.06) * pres), ctrl: fois(dOrbe, 0.45 * pres) },
    anneau: { angle: alea() * TOUR, ecart: souvenir ? 0 : (alea() - 0.5) * 0.09, h: (alea() - 0.5) * 0.05 },
    pos: [0, 0, 0], ctrl: [0, 0, 0],   // tout part du noyau : c'est l'explosion du démarrage
  };
}

let chargement = Promise.resolve();
function charger() {   // une seule mise à jour à la fois (sinon deux éclairs pour le même souvenir)
  chargement = chargement.then(chargerMaintenant).catch((e) => console.error(e));
  return chargement;
}

async function chargerMaintenant() {
  const liste = await (await fetch("/souvenirs")).json();
  const parRubrique = new Map();
  for (const s of liste) {
    const nom = s.rubrique || "non classé";
    if (!parRubrique.has(nom)) parRubrique.set(nom, []);
    parRubrique.get(nom).push(s);
  }
  const noms = [...parRubrique.keys()].sort((a, b) => a.localeCompare(b, "fr"));
  const dirs = directions(noms.length);
  const avant = new Map(branches.map((b) => [b.nom, b]));
  const fibresAvant = new Map(fibres.map((f) => [f.cle, f]));

  branches = noms.map((nom, i) => ({
    nom, i, dir: dirs[i], souvenirs: parRubrique.get(nom),
    rayonAnneau: 0.35 + 1.0 * (i + 1) / noms.length,
    ancre: avant.get(nom)?.ancre || [0, 0, 0], boite: null,
  }));
  fibres = [];
  for (const b of branches) {
    const alea = hasard(b.nom);
    const decor = Math.min(70 + b.souvenirs.length * 14, 220);
    b.souvenirs.forEach((s) => ajouterFibre(b, s, alea, "s:" + s.id, fibresAvant));
    for (let k = 0; k < decor; k++) ajouterFibre(b, null, alea, "d:" + k, fibresAvant);
  }
  connus = new Set(fibres.map((f) => f.cle));
  if (focus) focus = branches.find((b) => b.nom === focus.nom) || null;
  if (selection) selection = fibres.find((f) => f.cle === selection.cle) || null;
  if (aOuvrir) {
    const f = fibres.find((x) => x.souvenir && x.souvenir.id === aOuvrir);
    if (f) { selection = f; aOuvrir = null; enEdition = false; }
  }
  if (selection && !enEdition) ouvrirFiche(selection, false);
  else if (!selection && !enEdition) fermerFiche();
  if (modeLien) modeLien = fibres.find((f) => f.cle === modeLien.cle) || null;
  document.getElementById("bandeau").hidden = !modeLien;
  const rubriques = document.getElementById("liste-rubriques");
  rubriques.replaceChildren(...branches.map((b) => Object.assign(document.createElement("option"), { value: b.nom })));
  majFrise();
  majTextes();
}

function ajouterFibre(b, souvenir, alea, suffixe, fibresAvant) {
  const cle = b.nom + "|" + suffixe;
  const f = creerFibre(b, souvenir, alea, cle);
  const ancienne = fibresAvant.get(cle);
  if (ancienne) {                       // déjà là : elle repart d'où elle était
    f.pos = ancienne.pos; f.ctrl = ancienne.ctrl;
  } else if (souvenir && connus && !connus.has(cle)) {
    f.nouveau = temps;                  // un souvenir tout neuf : un éclair file vers lui
    eclairs.push(creerEclair(b, f));
  }
  fibres.push(f);
}

// --- Les textes autour de l'animation ---

const correspond = (f) => recherche && f.souvenir && f.souvenir.texte.toLowerCase().includes(recherche);
const NOMS_VUES = { neurone: "NEURONE", orbe: "ORBE", anneaux: "ANNEAUX" };

function majTextes() {
  const nbSouvenirs = branches.reduce((n, b) => n + b.souvenirs.length, 0);
  const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? "S" : ""}`;
  document.getElementById("resume").textContent =
    `3D · ${NOMS_VUES[vue]} · ${pluriel(nbSouvenirs, "SOUVENIR")} · ${pluriel(branches.length, "BRANCHE")}`;

  const panneau = document.getElementById("branches");
  panneau.replaceChildren();
  let trouves = 0;
  for (const b of branches) {
    const n = recherche ? b.souvenirs.filter((s) => s.texte.toLowerCase().includes(recherche)).length : b.souvenirs.length;
    trouves += n;
    const ligne = document.createElement("div");
    ligne.className = "ligne mono" + (focus === b ? " actif" : "") + (masquees.has(b.nom) ? " masquee" : "");
    const oeil = document.createElement("span");
    oeil.className = "oeil";
    oeil.textContent = masquees.has(b.nom) ? "○" : "◉";
    oeil.title = masquees.has(b.nom) ? "Montrer cette branche" : "Cacher cette branche";
    oeil.addEventListener("click", (e) => { e.stopPropagation(); basculerMasque(b.nom); });
    const pt = document.createElement("span");
    pt.className = "point";
    pt.style.background = couleur(b);
    pt.style.boxShadow = `0 0 6px ${couleur(b)}`;
    const nom = document.createElement("span");
    nom.className = "nom";
    nom.textContent = b.nom.toUpperCase();     // textContent : affiché comme du texte (sécurité)
    const nb = document.createElement("span");
    nb.className = "nb";
    nb.textContent = n;
    ligne.append(oeil, pt, nom, nb);
    ligne.addEventListener("click", () => basculerFocus(b));
    panneau.append(ligne);
  }
  document.getElementById("resultats").textContent =
    recherche ? `${trouves} RÉSULTAT${trouves > 1 ? "S" : ""} POUR « ${recherche.toUpperCase()} »` : "";
  document.getElementById("tout-afficher").hidden = !masquees.size;
}

function basculerMasque(nom) {
  if (masquees.has(nom)) masquees.delete(nom); else masquees.add(nom);
  localStorage.setItem("memoire-masquees", JSON.stringify([...masquees]));
  if (focus && masquees.has(focus.nom)) focus = null;
  if (selection && masquees.has(selection.b.nom)) fermerFiche();
  majTextes();
}

function basculerFocus(b) {
  focus = focus === b ? null : b;
  majTextes();
}

const parId = (id) => fibres.find((f) => f.souvenir && f.souvenir.id === id);

function dateLisible(iso) {
  const d = new Date(iso);
  return d.toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })
    + " à " + d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
}

function ligneVide(texte) {
  const li = document.createElement("li");
  li.className = "vide";
  li.textContent = texte;
  return li;
}

function ouvrirFiche(f, avecEclair = true) {
  selection = f;
  enEdition = false;
  const b = f.b, s = f.souvenir;
  document.getElementById("fiche-titre").textContent = s.important ? "SOUVENIR ★ IMPORTANT" : "SOUVENIR";
  document.getElementById("fiche-vue").hidden = false;
  document.getElementById("fiche-edition").hidden = true;
  const rub = document.getElementById("fiche-rubrique");
  rub.textContent = b.nom.toUpperCase();
  rub.style.color = rub.style.borderColor = couleur(b);
  document.getElementById("fiche-important").classList.toggle("oui", Boolean(s.important));
  document.getElementById("fiche-texte").textContent = s.texte;
  document.getElementById("fiche-origine").textContent = (ORIGINE_TEXTE[s.origine] || ORIGINE_TEXTE.inconnue)
    + (s.date ? " · le " + dateLisible(s.date) : "");

  const liens = document.getElementById("fiche-liens");
  liens.replaceChildren();
  for (const id of s.liens || []) {
    const autre = parId(id);
    if (!autre) continue;
    const li = document.createElement("li");
    const texte = document.createElement("span");
    texte.textContent = autre.souvenir.texte;
    texte.style.borderLeft = `2px solid ${couleur(autre.b)}`;
    texte.style.paddingLeft = "8px";
    texte.addEventListener("click", () => ouvrirFiche(autre));
    const delier = document.createElement("button");
    delier.type = "button";
    delier.textContent = "✕";
    delier.title = "Défaire ce lien";
    delier.addEventListener("click", () => relier(f, autre));
    li.append(texte, delier);
    liens.append(li);
  }
  if (!liens.children.length) liens.append(ligneVide("Aucun lien. « ⟷ Relier » pour en créer un."));

  const voisins = document.getElementById("fiche-voisins");
  voisins.replaceChildren();
  for (const autre of fibres) {
    if (autre.b !== b || !autre.souvenir || autre === f) continue;
    const li = document.createElement("li");
    li.textContent = (autre.souvenir.important ? "★ " : "") + autre.souvenir.texte;
    li.addEventListener("click", () => ouvrirFiche(autre));
    voisins.append(li);
  }
  if (!voisins.children.length) voisins.append(ligneVide("Aucun autre souvenir dans cette branche."));
  document.getElementById("fiche").classList.add("ouverte");
  if (avecEclair) eclairs.push(creerEclair(b, f));
}

function fermerFiche() {
  selection = null;
  enEdition = false;
  document.getElementById("fiche").classList.remove("ouverte");
}

// Le formulaire : f = le souvenir à modifier, ou null pour en créer un nouveau
function editer(f) {
  enEdition = true;
  selection = f;
  document.getElementById("fiche-titre").textContent = f ? "MODIFIER LE SOUVENIR" : "NOUVEAU SOUVENIR";
  document.getElementById("fiche-vue").hidden = true;
  document.getElementById("fiche-edition").hidden = false;
  document.getElementById("edit-texte").value = f ? f.souvenir.texte : "";
  document.getElementById("edit-rubrique").value = f ? f.b.nom : (focus ? focus.nom : "");
  document.getElementById("edit-erreur").textContent = "";
  document.getElementById("fiche").classList.add("ouverte");
  setTimeout(() => document.getElementById("edit-texte").focus(), 50);
}

// Envoie une demande au serveur de Néo ; renvoie la réponse, ou affiche l'erreur
async function envoyer(adresse, donnees = {}) {
  const r = await fetch(adresse, { method: "POST", headers: { "Content-Type": "application/json" },
                                   body: JSON.stringify(donnees) });
  const reponse = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(reponse.erreur || "Néo n'a pas pu enregistrer.");
  return reponse;
}

async function enregistrer(e) {
  e.preventDefault();
  const texte = document.getElementById("edit-texte").value.trim();
  const rubrique = document.getElementById("edit-rubrique").value.trim();
  const erreur = document.getElementById("edit-erreur");
  if (!texte) { erreur.textContent = "Écris d'abord le souvenir."; return; }
  try {
    const f = selection;
    const r = f ? await envoyer(`/souvenirs/${f.souvenir.id}`, { texte, rubrique })
                : await envoyer("/souvenirs", { texte, rubrique });
    aOuvrir = r.id;
    enEdition = false;
    if (masquees.has(r.rubrique)) basculerMasque(r.rubrique);   // on veut voir le souvenir qu'on vient d'écrire
    if (limite !== null) { limite = null; document.getElementById("frise-curseur").value = 1000; }
    await charger();
  } catch (err) {
    erreur.textContent = err.message;
  }
}

async function relier(f, autre) {
  try {
    await envoyer(`/souvenirs/${f.souvenir.id}/lier`, { autre: autre.souvenir.id });
    aOuvrir = f.souvenir.id;
    await charger();
  } catch (err) {
    alert(err.message);
  }
}

function lire(f) {
  envoyer(`/souvenirs/${f.souvenir.id}/lire`).catch(() => {
    // Néo ne peut pas parler (par exemple sur le téléphone) : c'est le navigateur qui lit
    speechSynthesis.speak(Object.assign(new SpeechSynthesisUtterance(f.souvenir.texte), { lang: "fr-FR" }));
  });
}

function commencerLien(f) {
  modeLien = f;
  document.getElementById("bandeau").hidden = false;
}

function arreterLien() {
  modeLien = null;
  document.getElementById("bandeau").hidden = true;
}

// --- Le souvenir au hasard : la caméra vole jusqu'à lui, la fiche s'ouvre, Néo le lit ---

function auHasard() {
  const visibles = cliquables.filter((p) => p.m > 0.2);
  if (!visibles.length) return;
  const f = visibles[Math.floor(Math.random() * visibles.length)].f;
  const [x, y, z] = cibleDe(f).bout;
  if (vue !== "anneaux") {
    let lacet = Math.atan2(-x, -z);
    lacet += Math.round((cam.lacet - lacet) / TOUR) * TOUR;   // le chemin le plus court
    cam.cible = { lacet, tangage: borner(Math.atan2(-y, Math.hypot(x, z)), -1.2, 1.2), zoom: 1.6 };
  } else {
    cam.cible = { lacet: cam.lacet, tangage: cam.tangage, zoom: 1.3 };
  }
  cam.pause = temps + 10;
  ondes.push({ debut: temps });
  ouvrirFiche(f);
  lire(f);
}

// --- La frise du temps ---

const dateDe = (s) => (s.date ? Date.parse(s.date) : 0);   // les anciens souvenirs n'ont pas de date
let frise = { debut: 0, fin: 0 };

function majFrise() {
  const dates = branches.flatMap((b) => b.souvenirs.map(dateDe)).filter((d) => d > 0);
  const curseur = document.getElementById("frise-curseur");
  curseur.disabled = !dates.length;
  document.getElementById("frise-lecture").disabled = !dates.length;
  frise = { debut: dates.length ? Math.min(...dates) - 60000 : 0, fin: Date.now() };
  if (!dates.length) {
    document.getElementById("frise-date").textContent = "PAS ENCORE DE DATES";
    curseur.title = "Les nouveaux souvenirs sont datés : ils apparaîtront sur la frise";
  } else majLimite();
}

function majLimite() {
  const v = Number(document.getElementById("frise-curseur").value);
  limite = v >= 1000 ? null : frise.debut + (frise.fin - frise.debut) * v / 1000;
  document.getElementById("frise-date").textContent = limite === null ? "AUJOURD'HUI"
    : new Date(limite).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }).toUpperCase();
}

let lecture = null;   // la frise qui avance toute seule
function basculerLecture() {
  const curseur = document.getElementById("frise-curseur");
  const bouton = document.getElementById("frise-lecture");
  if (lecture) { clearInterval(lecture); lecture = null; bouton.textContent = "▶"; return; }
  if (Number(curseur.value) >= 1000) curseur.value = 0;
  bouton.textContent = "❚❚";
  lecture = setInterval(() => {
    curseur.value = Math.min(1000, Number(curseur.value) + 4);
    majLimite();
    if (Number(curseur.value) >= 1000) basculerLecture();
  }, 30);
}

// --- Les éclairs : une ligne brisée qui file du noyau vers une branche ou un souvenir ---

function creerEclair(b, fibre = null) {
  const decalages = Array.from({ length: 12 }, () => (Math.random() - 0.5) * 0.22);
  return { b, fibre, decalages, vie: 1 };
}

function dessinerEclair(e, coeur) {
  const cible = projeter(e.fibre ? e.fibre.pos : e.b.ancre);
  const dx = cible.x - coeur.x, dy = cible.y - coeur.y;
  const longueur = Math.hypot(dx, dy) || 1;
  const nx = -dy / longueur, ny = dx / longueur;   // la direction perpendiculaire
  const n = e.decalages.length + 1;
  const trace = () => {
    ctx.beginPath();
    ctx.moveTo(coeur.x, coeur.y);
    for (let i = 1; i < n; i++) {
      const t = i / n, d = e.decalages[i - 1] * longueur * Math.sin(t * Math.PI);
      ctx.lineTo(coeur.x + dx * t + nx * d, coeur.y + dy * t + ny * d);
    }
    ctx.lineTo(cible.x, cible.y);
    ctx.stroke();
  };
  const scintille = e.vie * (0.55 + 0.45 * Math.random());
  ctx.strokeStyle = couleur(e.b);
  ctx.globalAlpha = scintille * 0.35;
  ctx.lineWidth = 5;
  trace();
  ctx.strokeStyle = "#ffffff";
  ctx.globalAlpha = scintille;
  ctx.lineWidth = 1.2;
  trace();
}

// --- Les lueurs : une petite image floue préparée une fois par couleur (bien plus rapide qu'un flou) ---

const lueurs = new Map();
function lueur(c) {
  if (!lueurs.has(c)) {
    const img = document.createElement("canvas");
    img.width = img.height = 64;
    const g = img.getContext("2d");
    const degrade = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    degrade.addColorStop(0, "#ffffff");
    degrade.addColorStop(0.18, c);
    degrade.addColorStop(1, "rgba(0, 0, 0, 0)");
    g.fillStyle = degrade;
    g.fillRect(0, 0, 64, 64);
    lueurs.set(c, img);
  }
  return lueurs.get(c);
}
function halo(x, y, rayon, c) {
  ctx.drawImage(lueur(c), x - rayon, y - rayon, rayon * 2, rayon * 2);
}

// --- Le ciel étoilé ---
const etoiles = Array.from({ length: 220 }, () => ({
  x: Math.random(), y: Math.random(), r: Math.random() * 1.1 + 0.2,
  phase: Math.random() * TOUR, profondeur: Math.random(),
}));

function dessinerEtoiles() {
  ctx.fillStyle = "#cfe8ff";
  for (const e of etoiles) {
    const x = (((e.x + cam.lacet * 0.02 * e.profondeur) % 1) + 1) % 1;   // elles bougent un peu avec la caméra
    ctx.globalAlpha = (0.15 + 0.45 * Math.abs(Math.sin(temps * 0.8 + e.phase))) * (0.3 + 0.7 * e.profondeur);
    ctx.fillRect(x * L, e.y * H, e.r, e.r);
  }
}

// --- Le dessin, recommencé à chaque image ---

// Où une fibre doit-elle aller, dans la vue actuelle ?
function cibleDe(f) {
  if (vue !== "anneaux") return f[vue];
  if (f.souvenir?.important) {           // à plat : les souvenirs importants tournent tout près du noyau
    const a = f.anneau.angle + temps * 0.12;
    const bout = [Math.cos(a) * 0.2, Math.sin(a) * 0.2, 0];
    return { bout, ctrl: fois(bout, 0.5) };
  }
  const sens = f.b.i % 2 ? 1 : -1;   // un anneau sur deux tourne dans l'autre sens
  const a = f.anneau.angle + temps * 0.05 * sens;
  const r = f.b.rayonAnneau + f.anneau.ecart;
  const bout = [Math.cos(a) * r, Math.sin(a) * r, f.anneau.h];
  return { bout, ctrl: fois(bout, 0.5) };
}

function ancreDe(b) {
  if (vue === "neurone") return fois(b.dir, 0.62);
  if (vue === "orbe") return fois(b.dir, 1.25);
  const a = -Math.PI / 2 + b.i * 2.39996;
  return [Math.cos(a) * b.rayonAnneau, Math.sin(a) * b.rayonAnneau, 0];
}

// Avance un point vers sa cible, à la même vitesse quel que soit le nombre d'images par seconde
function rapprocher(p, cible, vitesse) {
  const k = 1 - Math.pow(1 - vitesse, pas);
  for (let i = 0; i < 3; i++) p[i] += (cible[i] - p[i]) * k;
}

function bougerCamera() {
  if (cam.cible && !glisse) {             // vol vers un souvenir (le souvenir au hasard)
    const k = 1 - Math.pow(0.93, pas);
    cam.lacet += (cam.cible.lacet - cam.lacet) * k;
    cam.tangage += (cam.cible.tangage - cam.tangage) * k;
    cam.zoom += (cam.cible.zoom - cam.zoom) * k;
    if (Math.abs(cam.cible.lacet - cam.lacet) + Math.abs(cam.cible.zoom - cam.zoom) < 0.002) cam.cible = null;
  }
  const libre = !glisse && temps > cam.pause;
  if (libre && vue === "anneaux") {       // à plat : la caméra se remet bien en face
    const face = Math.round(cam.lacet / TOUR) * TOUR;
    const k = 1 - Math.pow(0.95, pas);
    cam.lacet += (face - cam.lacet) * k;
    cam.tangage += (0 - cam.tangage) * k;
  } else if (libre) {
    cam.lacet += 0.0016 * pas;            // lente rotation automatique
  }
  trig = { cl: Math.cos(cam.lacet), sl: Math.sin(cam.lacet), ct: Math.cos(cam.tangage), st: Math.sin(cam.tangage) };
  focale = Math.min(L, H) * (L < 820 ? 1.3 : 0.95) * cam.zoom;   // plus grand sur téléphone
}

function attenuation(f) {
  if (masquees.has(f.b.nom)) return 0;
  if (f.souvenir && limite !== null && dateDe(f.souvenir) > limite) return 0;
  let m = 1;
  if (focus && focus !== f.b) m *= 0.1;
  if (recherche && !correspond(f)) m *= 0.3;
  return m;
}

function dessiner(maintenant) {
  requestAnimationFrame(dessiner);
  pas = derniere === null ? 1 : Math.min((maintenant - derniere) / (1000 / 60), 6);
  derniere = maintenant;
  temps += pas / 60;
  bougerCamera();
  ctx.globalCompositeOperation = "source-over";
  ctx.globalAlpha = 1;
  ctx.clearRect(0, 0, L, H);
  dessinerEtoiles();

  ctx.globalCompositeOperation = "lighter";   // les lumières s'additionnent : effet lumineux
  const coeur = projeter([0, 0, 0]);
  if (effets && vue !== "anneaux") dessinerGrille();
  if (effets) dessinerParticules(coeur);
  const enDecor = vue === "neurone" ? 1 : 0.5;

  // Les anneaux guides de la vue "à plat"
  if (vue === "anneaux") {
    for (const b of branches) {
      ctx.strokeStyle = couleur(b);
      ctx.globalAlpha = 0.12 * (focus && focus !== b ? 0.2 : 1);
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let k = 0; k <= 72; k++) {
        const a = k / 72 * TOUR;
        const p = projeter([Math.cos(a) * b.rayonAnneau, Math.sin(a) * b.rayonAnneau, 0]);
        if (k === 0) ctx.moveTo(p.x, p.y); else ctx.lineTo(p.x, p.y);
      }
      ctx.stroke();
    }
  }

  // 1. Les fibres
  const points = [];
  for (const f of fibres) {
    const cible = cibleDe(f);
    const vitesse = f.nouveau !== null ? 0.025 : 0.045;
    rapprocher(f.pos, cible.bout, vitesse);
    rapprocher(f.ctrl, cible.ctrl, vitesse);
    const m = attenuation(f);
    if (f.souvenir) {   // un souvenir qui réapparaît (frise du temps) : des ondes autour de lui
      if (m === 0) f.cache = true;
      else if (f.cache) { f.cache = false; f.nouveau = temps; }
    }
    if (m === 0) continue;
    const pb = projeter(f.pos), pc = projeter(f.ctrl);
    const c = couleur(f.b);
    const lum = clarte(pb.z);
    const alpha = (f.souvenir ? 0.7 : 0.3 * enDecor) * lum * m;

    ctx.strokeStyle = c;
    ctx.globalAlpha = alpha;
    ctx.lineWidth = f.souvenir ? 1.3 : 0.7;
    ctx.beginPath();
    ctx.moveTo(coeur.x, coeur.y);
    ctx.quadraticCurveTo(pc.x, pc.y, pb.x, pb.y);
    ctx.stroke();

    // le bout de la fibre scintille
    ctx.fillStyle = c;
    ctx.globalAlpha = Math.min(1, alpha * 3.5 * (0.55 + 0.45 * Math.sin(temps * 3 + f.phase)));
    ctx.fillRect(pb.x - 1.2, pb.y - 1.2, 2.4, 2.4);

    // une impulsion lumineuse glisse le long de certaines fibres
    if (f.souvenir || f.phase < 0.7) {
      const t = (temps * 0.4 + f.phase) % 1, u = 1 - t;
      const x = u * u * coeur.x + 2 * u * t * pc.x + t * t * pb.x;
      const y = u * u * coeur.y + 2 * u * t * pc.y + t * t * pb.y;
      ctx.globalAlpha = Math.sin(t * Math.PI) * lum * m * (f.souvenir ? 0.9 : 0.5);
      halo(x, y, f.souvenir ? 7 : 4, c);
    }
    if (f.souvenir) points.push({ f, x: pb.x, y: pb.y, z: pb.z, lum, m });
  }

  // 2. Les liens entre souvenirs : un fil lumineux, et une étincelle qui fait l'aller-retour
  const pointDe = new Map(points.map((p) => [p.f.souvenir.id, p]));
  for (const p of points) {
    for (const id of p.f.souvenir.liens || []) {
      const q = pointDe.get(id);
      if (q && p.f.souvenir.id < id) dessinerLien(p, q);
    }
  }
  if (modeLien) {   // en train de relier : un fil en pointillés suit la souris
    const p = pointDe.get(modeLien.souvenir.id);
    if (p) {
      ctx.globalAlpha = 0.9;
      ctx.strokeStyle = couleur(modeLien.b);
      ctx.lineWidth = 1.5;
      ctx.setLineDash([6, 6]);
      ctx.lineDashOffset = -temps * 30;
      ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.lineTo(souris.x, souris.y); ctx.stroke();
      ctx.setLineDash([]);
    }
  }

  // 3. Les souvenirs : des points brillants
  for (const p of points) {
    const f = p.f;
    const important = f.souvenir.important;
    const enAvant = survole === f || selection === f || correspond(f);
    const rayon = (enAvant ? 22 : 13) * (important ? 1.5 : 1) * (0.6 + p.lum * 0.5);
    ctx.globalAlpha = p.m * (0.7 + 0.3 * Math.sin(temps * 2 + f.phase));
    halo(p.x, p.y, rayon, couleur(f.b));
    if (important) dessinerEtoile(p, couleur(f.b));
    if (f.nouveau !== null && temps - f.nouveau < 3) {   // un nouveau souvenir : des ondes autour de lui
      const age = (temps - f.nouveau) / 3;
      ctx.globalAlpha = 1 - age;
      ctx.strokeStyle = couleur(f.b);
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(p.x, p.y, 8 + age * 60, 0, TOUR); ctx.stroke();
    }
  }
  cliquables = points;

  // 4. Le noyau : une étoile blanche qui respire
  const pulsation = 1 + Math.sin(temps * 2.2) * 0.08;
  ctx.globalAlpha = 0.9;
  halo(coeur.x, coeur.y, coeur.k * 0.3 * pulsation, noyau());
  if (effets) dessinerAnneauxHud(coeur);
  ctx.globalAlpha = 1;
  halo(coeur.x, coeur.y, coeur.k * 0.09 * pulsation, "#ffffff");
  for (let i = ondes.length - 1; i >= 0; i--) {          // les ondes de choc
    const age = (temps - ondes[i].debut) / 1.6;
    if (age > 1) { ondes.splice(i, 1); continue; }
    ctx.globalAlpha = (1 - age) * 0.7;
    ctx.strokeStyle = noyau();
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(coeur.x, coeur.y, age * coeur.k * 1.6, 0, TOUR); ctx.stroke();
  }

  // 5. Les éclairs
  if (branches.length && Math.random() < (vue === "neurone" ? 0.025 : 0.008) * pas) {
    eclairs.push(creerEclair(branches[Math.floor(Math.random() * branches.length)]));
  }
  for (let i = eclairs.length - 1; i >= 0; i--) {
    const e = eclairs[i];
    e.vie -= 0.05 * pas;
    if (e.vie <= 0 || !branches.includes(e.b)) { eclairs.splice(i, 1); continue; }
    if (masquees.has(e.b.nom)) continue;
    if (Math.random() < 0.3) e.decalages = e.decalages.map((d) => d + (Math.random() - 0.5) * 0.08);
    dessinerEclair(e, coeur);
  }

  // 6. Les étiquettes (dessinées normalement, par-dessus)
  ctx.globalCompositeOperation = "source-over";
  for (const b of branches) { rapprocher(b.ancre, ancreDe(b), 0.045); b.boite = null; }
  const ordre = placerEtiquettes().sort((a, c) => c.p.z - a.p.z);
  for (const { b, p } of ordre) etiquetteBranche(b, p);
  for (const p of points) {
    const f = p.f;
    if (survole === f || selection === f || correspond(f) || focus === f.b || modeLien === f) etiquetteSouvenir(f, p);
    else if (f.souvenir.important) etiquetteSouvenir(f, p, true);
  }
  if (selection) {
    const p = points.find((q) => q.f === selection);
    if (p) {   // un anneau en pointillés qui tourne autour du souvenir ouvert
      ctx.globalAlpha = 1;
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.5;
      ctx.setLineDash([5, 5]);
      ctx.lineDashOffset = -temps * 40;
      ctx.beginPath(); ctx.arc(p.x, p.y, 16, 0, TOUR); ctx.stroke();
      ctx.setLineDash([]);
    }
  }
  if (!branches.length) {
    ctx.globalAlpha = 0.8;
    ctx.fillStyle = "#c9f6ff";
    ctx.font = "14px Consolas, monospace";
    ctx.textAlign = "center";
    ctx.fillText("AUCUN SOUVENIR POUR L'INSTANT", L / 2, H / 2 + 90);
  }
}

// Un lien entre deux souvenirs : une courbe aux couleurs des deux branches
function dessinerLien(p, q) {
  const dx = q.x - p.x, dy = q.y - p.y, d = Math.hypot(dx, dy) || 1;
  const cx = (p.x + q.x) / 2 - dy * 0.18, cy = (p.y + q.y) / 2 + dx * 0.18;   // un peu bombée
  const alpha = Math.min(p.m, q.m) * (0.55 + 0.45 * Math.min(p.lum, q.lum));
  const degrade = ctx.createLinearGradient(p.x, p.y, q.x, q.y);
  degrade.addColorStop(0, couleur(p.f.b));
  degrade.addColorStop(1, couleur(q.f.b));
  const trace = () => { ctx.beginPath(); ctx.moveTo(p.x, p.y); ctx.quadraticCurveTo(cx, cy, q.x, q.y); ctx.stroke(); };
  ctx.strokeStyle = degrade;
  ctx.globalAlpha = alpha * 0.3;
  ctx.lineWidth = 6;
  trace();
  ctx.globalAlpha = alpha * 0.9;
  ctx.lineWidth = 1.4;
  trace();
  // l'étincelle fait l'aller-retour
  const t = (Math.sin(temps * 1.4 + d * 0.01) + 1) / 2, u = 1 - t;
  const x = u * u * p.x + 2 * u * t * cx + t * t * q.x, y = u * u * p.y + 2 * u * t * cy + t * t * q.y;
  ctx.globalAlpha = alpha;
  halo(x, y, 9, "#ffffff");
}

// Un souvenir important : une étoile à quatre branches et un anneau qui tourne
function dessinerEtoile(p, c) {
  const r = 16 + 3 * Math.sin(temps * 3 + p.f.phase);
  ctx.globalAlpha = p.m * 0.9;
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(p.x - r, p.y); ctx.lineTo(p.x + r, p.y);
  ctx.moveTo(p.x, p.y - r); ctx.lineTo(p.x, p.y + r);
  ctx.stroke();
  ctx.strokeStyle = c;
  ctx.lineWidth = 1.2;
  const a = temps * 1.5 + p.f.phase;
  for (let k = 0; k < 3; k++) {
    ctx.beginPath(); ctx.arc(p.x, p.y, 20, a + k * TOUR / 3, a + k * TOUR / 3 + 1.2); ctx.stroke();
  }
}

// --- Les effets ---

// Une grille en perspective sous le cerveau, comme un sol holographique
function dessinerGrille() {
  ctx.strokeStyle = noyau();
  ctx.lineWidth = 0.7;
  const sol = 1.35, etendue = 3, pasGrille = 0.5;
  for (let i = -etendue; i <= etendue + 0.001; i += pasGrille) {
    for (const [a, b] of [[[i, sol, -etendue], [i, sol, etendue]], [[-etendue, sol, i], [etendue, sol, i]]]) {
      // chaque ligne en petits morceaux, qui s'effacent avec la distance
      for (let k = 0; k < 12; k++) {
        const t0 = k / 12, t1 = (k + 1) / 12;
        const m0 = [a[0] + (b[0] - a[0]) * t0, sol, a[2] + (b[2] - a[2]) * t0];
        const m1 = [a[0] + (b[0] - a[0]) * t1, sol, a[2] + (b[2] - a[2]) * t1];
        const p0 = projeter(m0), p1 = projeter(m1);
        if (p0.z < -2.9 || p1.z < -2.9) continue;   // derrière la caméra
        const loin = Math.hypot(m0[0], m0[2]) / etendue;
        ctx.globalAlpha = Math.max(0, 0.16 * (1 - loin)) * (0.7 + 0.3 * Math.sin(temps * 1.5 - loin * 6));
        ctx.beginPath(); ctx.moveTo(p0.x, p0.y); ctx.lineTo(p1.x, p1.y); ctx.stroke();
      }
    }
  }
}

// Des particules de données qui filent vers le noyau en laissant une traînée
const particules = Array.from({ length: 140 }, () => nouvelleParticule({}, true));
function nouvelleParticule(q, auHasardSurLeChemin = false) {
  const d = unitaire([Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5]);
  q.dir = d;
  q.r = auHasardSurLeChemin ? 0.3 + Math.random() * 2 : 2.2 + Math.random() * 0.5;
  q.v = 0.004 + Math.random() * 0.008;
  q.c = Math.floor(Math.random() * 10);
  return q;
}
function dessinerParticules(coeur) {
  const couleurs = PALETTES[palette];
  for (const q of particules) {
    q.r -= q.v * pas;
    if (q.r < 0.08) nouvelleParticule(q);
    const p = projeter(fois(q.dir, q.r)), t = projeter(fois(q.dir, q.r + 0.12));
    ctx.globalAlpha = Math.min(1, (2.4 - q.r) * 0.5) * 0.6 * clarte(p.z);
    ctx.strokeStyle = couleurs[q.c];
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(t.x, t.y); ctx.lineTo(p.x, p.y); ctx.stroke();
  }
}

// Des anneaux de visée autour du noyau, avec graduations, qui tournent dans les deux sens
function dessinerAnneauxHud(coeur) {
  const c = noyau(), R = coeur.k;
  ctx.strokeStyle = c;
  const anneaux = [[0.42, 0.5, [40, 14]], [0.55, -0.3, [3, 9]], [0.7, 0.18, [90, 30, 10, 30]]];
  for (const [r, vitesse, tirets] of anneaux) {
    ctx.globalAlpha = 0.28;
    ctx.lineWidth = 1;
    ctx.setLineDash(tirets.map((x) => x * R / 300));
    ctx.lineDashOffset = -temps * vitesse * R * 0.2;
    ctx.beginPath(); ctx.arc(coeur.x, coeur.y, R * r, 0, TOUR); ctx.stroke();
  }
  ctx.setLineDash([]);
  // graduations
  ctx.globalAlpha = 0.35;
  for (let k = 0; k < 60; k++) {
    const a = k / 60 * TOUR - temps * 0.08, long = k % 5 ? 0.02 : 0.05;
    ctx.beginPath();
    ctx.moveTo(coeur.x + Math.cos(a) * R * 0.78, coeur.y + Math.sin(a) * R * 0.78);
    ctx.lineTo(coeur.x + Math.cos(a) * R * (0.78 + long), coeur.y + Math.sin(a) * R * (0.78 + long));
    ctx.stroke();
  }
  // un arc de balayage façon radar
  const a = temps * 0.9;
  ctx.globalAlpha = 0.5;
  ctx.lineWidth = 3;
  ctx.beginPath(); ctx.arc(coeur.x, coeur.y, R * 0.62, a, a + 0.5); ctx.stroke();
}

// Les textes d'une étiquette de branche, et sa largeur
function textesBranche(b) {
  const n = b.souvenirs.length;
  const ligne1 = b.nom.toUpperCase();
  const ligne2 = `${n} SOUVENIR${n > 1 ? "S" : ""} · ${focus === b ? "FOCUS" : "ACTIF"}`;
  ctx.font = "bold 11px Consolas, 'Cascadia Mono', monospace";
  const largeur = Math.max(ctx.measureText(ligne1).width, ctx.measureText(ligne2).width * 0.92) + 16;
  return { ligne1, ligne2, largeur };
}

// Les étiquettes ne doivent pas se cacher les unes les autres : on écarte celles qui se chevauchent,
// puis elles glissent en douceur vers leur nouvelle place (b.ecart)
function placerEtiquettes() {
  const liste = branches.filter((b) => !masquees.has(b.nom)).map((b) => {
    const p = projeter(b.ancre);
    return { b, p, x: p.x, y: p.y, l: textesBranche(b).largeur };
  });
  for (let tour = 0; tour < 6; tour++) {
    for (let i = 0; i < liste.length; i++) {
      for (let j = i + 1; j < liste.length; j++) {
        const a = liste[i], c = liste[j];
        const chevX = (a.l + c.l) / 2 + 6 - Math.abs(a.x - c.x);
        const chevY = 34 + 6 - Math.abs(a.y - c.y);
        if (chevX > 0 && chevY > 0) {          // elles se touchent : on les écarte en hauteur
          const sens = a.y <= c.y ? -1 : 1;
          a.y += sens * chevY / 2; c.y -= sens * chevY / 2;
        }
      }
    }
  }
  for (const e of liste) {
    const ecart = e.b.ecart || [0, 0];
    const k = 1 - Math.pow(0.85, pas);
    ecart[0] += (e.x - e.p.x - ecart[0]) * k;
    ecart[1] += (e.y - e.p.y - ecart[1]) * k;
    e.b.ecart = ecart;
    e.p = { ...e.p, x: e.p.x + ecart[0], y: e.p.y + ecart[1] };
  }
  return liste;
}

// Une étiquette encadrée : « FAMILLE / 2 SOUVENIRS · ACTIF »
function etiquetteBranche(b, p) {
  const c = couleur(b);
  const { ligne1, ligne2, largeur } = textesBranche(b);
  ctx.font = "bold 11px Consolas, 'Cascadia Mono', monospace";
  const hauteur = 34, x = p.x - largeur / 2, y = p.y - hauteur / 2;
  ctx.globalAlpha = (focus && focus !== b ? 0.25 : 1) * (0.55 + 0.45 * clarte(p.z));
  ctx.fillStyle = "rgba(6, 9, 16, 0.8)";
  ctx.fillRect(x, y, largeur, hauteur);
  ctx.strokeStyle = c;
  ctx.lineWidth = survole === b ? 2 : 1;
  ctx.strokeRect(x + 0.5, y + 0.5, largeur - 1, hauteur - 1);
  ctx.fillStyle = c;
  ctx.textAlign = "left";
  ctx.fillText(ligne1, x + 8, y + 14);
  ctx.font = "10px Consolas, 'Cascadia Mono', monospace";
  ctx.globalAlpha *= 0.8;
  ctx.fillText(ligne2, x + 8, y + 27);
  b.boite = { x, y, largeur, hauteur };
}

function etiquetteSouvenir(f, p, discrete = false) {
  const max = discrete ? 24 : 46;
  const brut = (f.souvenir.important ? "★ " : "") + f.souvenir.texte;
  const texte = brut.length > max ? brut.slice(0, max) + "…" : brut;
  ctx.font = "12px 'Segoe UI', sans-serif";
  const largeur = ctx.measureText(texte).width + 14;
  const aDroite = p.x < L - largeur - 30;
  const x = aDroite ? p.x + 14 : p.x - 14 - largeur, y = p.y - 11;
  ctx.globalAlpha = (discrete ? 0.6 : 0.92) * p.m;
  ctx.fillStyle = "rgba(6, 9, 16, 0.85)";
  ctx.fillRect(x, y, largeur, 22);
  ctx.fillStyle = couleur(f.b);
  ctx.fillRect(aDroite ? x : x + largeur - 2, y, 2, 22);
  ctx.fillStyle = "#ffffff";
  ctx.textAlign = "left";
  ctx.fillText(texte, x + 7, y + 15);
}

// --- La souris et le doigt ---

let glisse = null;   // le glissement en cours (pour faire tourner)

function trouver(x, y) {
  let meilleur = null, distance = 14;
  for (const p of cliquables) {
    const d = Math.hypot(p.x - x, p.y - y);
    if (d < distance && p.m > 0.2) { meilleur = p.f; distance = d; }
  }
  if (meilleur) return meilleur;
  for (const b of branches) {
    const o = b.boite;
    if (o && x >= o.x && x <= o.x + o.largeur && y >= o.y && y <= o.y + o.hauteur) return b;
  }
  return null;
}

toile.addEventListener("pointerdown", (e) => {
  glisse = { x: e.clientX, y: e.clientY, distance: 0 };
  toile.setPointerCapture(e.pointerId);
});

toile.addEventListener("pointermove", (e) => {
  if (glisse) {
    const dx = e.clientX - glisse.x, dy = e.clientY - glisse.y;
    glisse.x = e.clientX; glisse.y = e.clientY;
    glisse.distance += Math.abs(dx) + Math.abs(dy);
    cam.cible = null;
    cam.lacet += dx * 0.006;
    cam.tangage = borner(cam.tangage + dy * 0.006, -1.4, 1.4);
    cam.pause = temps + 4;   // la rotation automatique reprend 4 secondes après
  }
  souris.x = e.clientX; souris.y = e.clientY;
  survole = trouver(e.clientX, e.clientY);
  toile.style.cursor = glisse && glisse.distance > 6 ? "grabbing" : survole ? "pointer" : "grab";
});

toile.addEventListener("pointerup", (e) => {
  if (glisse && glisse.distance < 6) {   // pas de glissement : c'est un clic
    const cible = trouver(e.clientX, e.clientY);
    if (modeLien) {
      const source = modeLien;
      arreterLien();
      if (cible?.souvenir && cible !== source) relier(source, cible);
    } else if (cible?.souvenir) ouvrirFiche(cible);
    else if (cible) basculerFocus(cible);
    else if (focus) basculerFocus(focus);
  }
  glisse = null;
});

toile.addEventListener("wheel", (e) => {
  e.preventDefault();
  cam.cible = null;
  cam.zoom = borner(cam.zoom * (e.deltaY > 0 ? 0.92 : 1.08), 0.45, 3.5);
}, { passive: false });

addEventListener("keydown", (e) => {
  const ecrit = e.target.matches("input, textarea");
  if (e.key === "Escape") {
    if (modeLien) arreterLien();
    else if (enEdition && selection) ouvrirFiche(selection, false);
    else if (selection || enEdition) fermerFiche();
    else if (focus) basculerFocus(focus);
  } else if (!ecrit && (e.key === "f" || e.key === "F")) basculerPleinEcran();
});

// --- Les boutons ---

document.getElementById("fermer-fiche").addEventListener("click", fermerFiche);
document.getElementById("nouveau").addEventListener("click", () => editer(null));
document.getElementById("hasard").addEventListener("click", auHasard);
document.getElementById("fiche-modifier").addEventListener("click", () => selection && editer(selection));
document.getElementById("fiche-lire").addEventListener("click", () => selection && lire(selection));
document.getElementById("fiche-relier").addEventListener("click", () => selection && commencerLien(selection));
document.getElementById("fiche-edition").addEventListener("submit", enregistrer);
document.getElementById("edit-annuler").addEventListener("click", () => (selection ? ouvrirFiche(selection, false) : fermerFiche()));
document.getElementById("fiche-important").addEventListener("click", async () => {
  if (!selection) return;
  try {
    await envoyer(`/souvenirs/${selection.souvenir.id}`, { important: !selection.souvenir.important });
    aOuvrir = selection.souvenir.id;
    ondes.push({ debut: temps });
    await charger();
  } catch (err) { alert(err.message); }
});
document.getElementById("fiche-oublier").addEventListener("click", async () => {
  if (!selection || !confirm(`Oublier ce souvenir pour de bon ?\n\n« ${selection.souvenir.texte} »`)) return;
  try {
    await envoyer(`/souvenirs/${selection.souvenir.id}/supprimer`);
    fermerFiche();
    await charger();
  } catch (err) { alert(err.message); }
});
document.getElementById("tout-afficher").addEventListener("click", () => {
  masquees.clear();
  localStorage.setItem("memoire-masquees", "[]");
  majTextes();
});
document.getElementById("frise-curseur").addEventListener("input", () => {
  if (lecture) basculerLecture();
  majLimite();
});
document.getElementById("frise-lecture").addEventListener("click", basculerLecture);

// Effets visuels : retenus d'une ouverture à l'autre
const boutonEffets = document.getElementById("effets");
function appliquerEffets() {
  boutonEffets.classList.toggle("actif", effets);
  document.body.classList.toggle("sans-effets", !effets);
  localStorage.setItem("memoire-effets", effets ? "oui" : "non");
}
boutonEffets.addEventListener("click", () => { effets = !effets; appliquerEffets(); });
appliquerEffets();

// Plein écran (bouton ⛶ ou touche F)
function basculerPleinEcran() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => {});
}
document.getElementById("plein-ecran").addEventListener("click", basculerPleinEcran);
document.addEventListener("fullscreenchange", () => {
  document.getElementById("plein-ecran").classList.toggle("actif", Boolean(document.fullscreenElement));
});

// La couleur d'accent des boutons suit la palette
function appliquerAccent() {
  const c = noyau();
  document.documentElement.style.setProperty("--accent", c);
  document.documentElement.style.setProperty("--accent-doux", c + "40");
}
appliquerAccent();

document.getElementById("recherche").addEventListener("input", (e) => {
  recherche = e.target.value.trim().toLowerCase();
  majTextes();
});

for (const bouton of document.querySelectorAll("#vues button")) {
  bouton.addEventListener("click", () => {
    vue = bouton.dataset.vue;
    document.querySelectorAll("#vues button").forEach((x) => x.classList.toggle("actif", x === bouton));
    if (vue === "anneaux") cam.pause = 0;   // la caméra se remet tout de suite en face
    ondes.push({ debut: temps });
    majTextes();
  });
}

const zoneCouleurs = document.getElementById("couleurs");
for (const nom of Object.keys(PALETTES)) {
  const bouton = document.createElement("button");
  bouton.type = "button";
  bouton.title = NOMS_PALETTES[nom];
  bouton.style.background = `conic-gradient(${PALETTES[nom].slice(0, 6).join(", ")}, ${PALETTES[nom][0]})`;
  bouton.classList.toggle("actif", nom === palette);
  bouton.addEventListener("click", () => {
    palette = nom;
    localStorage.setItem("memoire-palette", nom);
    zoneCouleurs.querySelectorAll("button").forEach((x) => x.classList.toggle("actif", x === bouton));
    appliquerAccent();
    ondes.push({ debut: temps });
    majTextes();
    if (selection && !enEdition) ouvrirFiche(selection, false);
  });
  zoneCouleurs.append(bouton);
}

document.querySelectorAll("#vues button").forEach((x) => x.classList.toggle("actif", x.dataset.vue === vue));

// L'horloge
const horloge = document.getElementById("horloge");
const majHorloge = () => { horloge.textContent = new Date().toLocaleTimeString("fr-FR"); };
setInterval(majHorloge, 1000);
majHorloge();

// La taille de l'écran (et la netteté sur les écrans haute définition)
function redimensionner() {
  const dpr = Math.min(devicePixelRatio || 1, 2);
  L = innerWidth; H = innerHeight;
  toile.width = L * dpr; toile.height = H * dpr;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

// Mise à jour en direct quand Néo retient, oublie ou range quelque chose
new EventSource("/flux").onmessage = (e) => {
  const a = JSON.parse(e.data);
  if (["souvenir_ajoute", "souvenir_oublie", "souvenir_classe", "souvenir_modifie"].includes(a.type)) charger();
};

addEventListener("resize", redimensionner);
redimensionner();
charger();
requestAnimationFrame(dessiner);
