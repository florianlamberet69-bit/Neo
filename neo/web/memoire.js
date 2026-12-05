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
};
const ORIGINE_TEXTE = {
  florian: "Tu me l'as confié",
  neo: "Retenu par Néo de lui-même",
  inconnue: "Souvenir d'avant (origine non notée)",
};

// --- L'état de la page ---
let palette = "spectre";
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

// --- Chargement des souvenirs ---

function creerFibre(b, souvenir, alea, cle) {
  const d = unitaire(dansCone(b.dir, souvenir ? 0.32 : 0.42, alea));
  const longueur = souvenir ? 0.85 + alea() * 0.35 : 0.4 + Math.pow(alea(), 0.6) * 1.05;
  const [u, v] = perpendiculaires(b.dir);
  const courbure = fois(plus(fois(u, alea() - 0.5), fois(v, alea() - 0.5)), 0.14);
  const dOrbe = unitaire(dansCone(b.dir, 0.75, alea));
  return {
    cle, b, souvenir, phase: alea() * TOUR, nouveau: null,
    neurone: { bout: fois(d, longueur), ctrl: plus(fois(b.dir, longueur * 0.35), courbure) },
    orbe: { bout: fois(dOrbe, 1 + alea() * 0.06), ctrl: fois(dOrbe, 0.45) },
    anneau: { angle: alea() * TOUR, ecart: souvenir ? 0 : (alea() - 0.5) * 0.09, h: (alea() - 0.5) * 0.05 },
    pos: [0, 0, 0], ctrl: [0, 0, 0],   // tout part du noyau : c'est l'explosion du démarrage
  };
}

async function charger() {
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
    b.souvenirs.forEach((s) => ajouterFibre(b, s, alea, "s:" + s.texte, fibresAvant));
    for (let k = 0; k < decor; k++) ajouterFibre(b, null, alea, "d:" + k, fibresAvant);
  }
  connus = new Set(fibres.map((f) => f.cle));
  if (focus) focus = branches.find((b) => b.nom === focus.nom) || null;
  if (selection) selection = fibres.find((f) => f.cle === selection.cle) || null;
  if (!selection) fermerFiche();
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
    ligne.className = "ligne mono" + (focus === b ? " actif" : "");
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
    ligne.append(pt, nom, nb);
    ligne.addEventListener("click", () => basculerFocus(b));
    panneau.append(ligne);
  }
  document.getElementById("resultats").textContent =
    recherche ? `${trouves} RÉSULTAT${trouves > 1 ? "S" : ""} POUR « ${recherche.toUpperCase()} »` : "";
}

function basculerFocus(b) {
  focus = focus === b ? null : b;
  majTextes();
}

function ouvrirFiche(f) {
  selection = f;
  const b = f.b;
  const rub = document.getElementById("fiche-rubrique");
  rub.textContent = b.nom.toUpperCase();
  rub.style.color = rub.style.borderColor = couleur(b);
  document.getElementById("fiche-texte").textContent = f.souvenir.texte;
  document.getElementById("fiche-origine").textContent = ORIGINE_TEXTE[f.souvenir.origine] || ORIGINE_TEXTE.inconnue;
  const voisins = document.getElementById("fiche-voisins");
  voisins.replaceChildren();
  for (const autre of fibres) {
    if (autre.b !== b || !autre.souvenir || autre === f) continue;
    const li = document.createElement("li");
    li.textContent = autre.souvenir.texte;
    li.addEventListener("click", () => ouvrirFiche(autre));
    voisins.append(li);
  }
  if (!voisins.children.length) {
    const li = document.createElement("li");
    li.textContent = "Aucun autre souvenir dans cette branche.";
    voisins.append(li);
  }
  document.getElementById("fiche").classList.add("ouverte");
  eclairs.push(creerEclair(b, f));
}

function fermerFiche() {
  selection = null;
  document.getElementById("fiche").classList.remove("ouverte");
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
    const pb = projeter(f.pos), pc = projeter(f.ctrl);
    const c = couleur(f.b);
    const lum = clarte(pb.z), m = attenuation(f);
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

  // 2. Les souvenirs : des points brillants
  for (const p of points) {
    const f = p.f;
    const enAvant = survole === f || selection === f || correspond(f);
    const rayon = (enAvant ? 22 : 13) * (0.6 + p.lum * 0.5);
    ctx.globalAlpha = p.m * (0.7 + 0.3 * Math.sin(temps * 2 + f.phase));
    halo(p.x, p.y, rayon, couleur(f.b));
    if (f.nouveau !== null && temps - f.nouveau < 3) {   // un nouveau souvenir : des ondes autour de lui
      const age = (temps - f.nouveau) / 3;
      ctx.globalAlpha = 1 - age;
      ctx.strokeStyle = couleur(f.b);
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(p.x, p.y, 8 + age * 60, 0, TOUR); ctx.stroke();
    }
  }
  cliquables = points;

  // 3. Le noyau : une étoile blanche qui respire
  const pulsation = 1 + Math.sin(temps * 2.2) * 0.08;
  ctx.globalAlpha = 0.9;
  halo(coeur.x, coeur.y, coeur.k * 0.3 * pulsation, "#5fd8ff");
  ctx.globalAlpha = 1;
  halo(coeur.x, coeur.y, coeur.k * 0.09 * pulsation, "#ffffff");
  for (let i = ondes.length - 1; i >= 0; i--) {          // les ondes de choc
    const age = (temps - ondes[i].debut) / 1.6;
    if (age > 1) { ondes.splice(i, 1); continue; }
    ctx.globalAlpha = (1 - age) * 0.7;
    ctx.strokeStyle = "#bff4ff";
    ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(coeur.x, coeur.y, age * coeur.k * 1.6, 0, TOUR); ctx.stroke();
  }

  // 4. Les éclairs
  if (branches.length && Math.random() < (vue === "neurone" ? 0.025 : 0.008) * pas) {
    eclairs.push(creerEclair(branches[Math.floor(Math.random() * branches.length)]));
  }
  for (let i = eclairs.length - 1; i >= 0; i--) {
    const e = eclairs[i];
    e.vie -= 0.05 * pas;
    if (e.vie <= 0 || !branches.includes(e.b)) { eclairs.splice(i, 1); continue; }
    if (Math.random() < 0.3) e.decalages = e.decalages.map((d) => d + (Math.random() - 0.5) * 0.08);
    dessinerEclair(e, coeur);
  }

  // 5. Les étiquettes (dessinées normalement, par-dessus)
  ctx.globalCompositeOperation = "source-over";
  for (const b of branches) rapprocher(b.ancre, ancreDe(b), 0.045);
  const ordre = placerEtiquettes().sort((a, c) => c.p.z - a.p.z);
  for (const { b, p } of ordre) etiquetteBranche(b, p);
  for (const p of points) {
    const f = p.f;
    if (survole === f || selection === f || correspond(f) || focus === f.b) etiquetteSouvenir(f, p);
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
  const liste = branches.map((b) => {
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

function etiquetteSouvenir(f, p) {
  const texte = f.souvenir.texte.length > 46 ? f.souvenir.texte.slice(0, 46) + "…" : f.souvenir.texte;
  ctx.font = "12px 'Segoe UI', sans-serif";
  const largeur = ctx.measureText(texte).width + 14;
  const aDroite = p.x < L - largeur - 30;
  const x = aDroite ? p.x + 14 : p.x - 14 - largeur, y = p.y - 11;
  ctx.globalAlpha = 0.92;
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
    cam.lacet += dx * 0.006;
    cam.tangage = borner(cam.tangage + dy * 0.006, -1.4, 1.4);
    cam.pause = temps + 4;   // la rotation automatique reprend 4 secondes après
  }
  survole = trouver(e.clientX, e.clientY);
  toile.style.cursor = glisse && glisse.distance > 6 ? "grabbing" : survole ? "pointer" : "grab";
});

toile.addEventListener("pointerup", (e) => {
  if (glisse && glisse.distance < 6) {   // pas de glissement : c'est un clic
    const cible = trouver(e.clientX, e.clientY);
    if (cible?.souvenir) ouvrirFiche(cible);
    else if (cible) basculerFocus(cible);
    else if (focus) basculerFocus(focus);
  }
  glisse = null;
});

toile.addEventListener("wheel", (e) => {
  e.preventDefault();
  cam.zoom = borner(cam.zoom * (e.deltaY > 0 ? 0.92 : 1.08), 0.45, 3.5);
}, { passive: false });

addEventListener("keydown", (e) => {
  if (e.key === "Escape") { if (selection) fermerFiche(); else if (focus) basculerFocus(focus); }
});

// --- Les boutons ---

document.getElementById("fermer-fiche").addEventListener("click", fermerFiche);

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
  bouton.title = nom;
  bouton.style.background = `conic-gradient(${PALETTES[nom].slice(0, 6).join(", ")}, ${PALETTES[nom][0]})`;
  bouton.classList.toggle("actif", nom === palette);
  bouton.addEventListener("click", () => {
    palette = nom;
    zoneCouleurs.querySelectorAll("button").forEach((x) => x.classList.toggle("actif", x === bouton));
    majTextes();
    if (selection) ouvrirFiche(selection);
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
  if (["souvenir_ajoute", "souvenir_oublie", "souvenir_classe"].includes(a.type)) charger();
};

addEventListener("resize", redimensionner);
redimensionner();
charger();
requestAnimationFrame(dessiner);
