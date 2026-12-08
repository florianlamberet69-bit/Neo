// Effets visuels de l'interface : purement décoratifs, rien ici ne parle à Python
const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;   // Windows demande moins d'animations ?
const noyauVisuel = document.getElementById("noyau");
// La teinte d'ambiance de toute l'interface suit l'état de Néo (voir --ambiance dans style.css)
const suivreEtat = () => { document.body.dataset.etat = noyauVisuel.className; };
new MutationObserver(suivreEtat).observe(noyauVisuel, { attributes: true, attributeFilter: ["class"] });
suivreEtat();

// --- 1. Séquence de démarrage ---
const LIGNES = [
  "> Initialisation du noyau...",
  "> Chargement de la mémoire...",
  "> Connexion au cerveau...",
  "> Calibrage de l'hologramme...",
  "> NÉO EST EN LIGNE",
];
const journal = document.getElementById("journal");
const demarrage = document.getElementById("demarrage");
LIGNES.forEach((ligne, i) => setTimeout(() => { journal.textContent += ligne + "\n"; }, 350 * i));
setTimeout(() => demarrage.classList.add("fini"), 350 * LIGNES.length + 400);    // fondu
setTimeout(() => demarrage.remove(), 350 * LIGNES.length + 1400);                // on l'enlève

// --- 2. Le trou noir : derrière Néo, un quadrillage en spirale qui tourne et s'enfonce vers le centre ---
// Tout est dessiné sur le canvas « particules », sous l'interface :
//   - la grille : des anneaux qui glissent vers le centre (profondeur) et des bras en spirale qui tournent
//   - l'horizon : un disque noir derrière la tête, cerclé d'un anneau de lumière (anneau de photons)
//   - le disque d'accrétion : de la matière qui tourne vite autour, plus brillante du côté qui vient vers nous
//   - des étoiles aspirées en spirale, avec une traînée, de plus en plus vite près du centre
//   - des ondes de choc et des arcs électriques selon l'état de Néo (il parle, il réfléchit...)
// La couleur suit la teinte d'ambiance (--ambiance), la vitesse suit l'état ; la souris décale la profondeur.
const toile = document.getElementById("particules");
const ctx = toile.getContext("2d");
const VITESSE_TROU = { veille: 1, ecoute: 1.25, conversation: 1.3, reflexion: 2, parole: 1.6, calibrage: 1.15 };
let centreX = 0, centreY = 0, horizon = 120, rayonMax = 1000;
let sourisX = 0, sourisY = 0, decalX = 0, decalY = 0;
let etoiles = [], disque = [], chocs = [], arcs = [], pulsations = [];
let rotationInterieur = 0, impulsion = 0.3;
let ambiance = [0, 229, 255], vitesseTrou = 1, phaseAnneaux = 0, rotationSpirale = 0, instantTrou = 0, etatTrou = "veille";
addEventListener("mousemove", (e) => { sourisX = e.clientX / innerWidth - 0.5; sourisY = e.clientY / innerHeight - 0.5; });

// La teinte d'ambiance, lue dans le CSS (elle change en douceur : on la relit souvent)
function lireAmbiance() {
  const v = getComputedStyle(document.body).getPropertyValue("--ambiance").trim();
  const n = v.match(/[\d.]+/g);
  if (v.startsWith("rgb") && n) ambiance = n.slice(0, 3).map(Number);
  else if (/^#[0-9a-f]{6}$/i.test(v)) ambiance = [1, 3, 5].map((i) => parseInt(v.slice(i, i + 2), 16));
}
setInterval(lireAmbiance, 250);
const rgba = (c, a) => `rgba(${c[0] | 0}, ${c[1] | 0}, ${c[2] | 0}, ${a})`;
const melange = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
const OR = [255, 198, 92], VIOLET = [180, 92, 255], BLANC = [235, 250, 255];
const ANNEAU = [196, 110, 255];   // l'anneau autour de la tête : violet, pour trancher avec la grille

// Le trou noir est centré sur la tête de Néo
function placerTrou() {
  toile.width = innerWidth;
  toile.height = innerHeight;
  const r = noyauVisuel.getBoundingClientRect();
  if (r.width) {
    // le cercle englobe toute la tête (avec ses éclats), le buste et l'état écrit dessous (« ENDORMI »)
    const texte = document.getElementById("etat").getBoundingClientRect();
    // et le sol hexagonal sous le buste, qui va jusqu'aux coins bas du cadre : le cercle passe par ces coins
    const haut = r.top + r.height * 0.02, bas = Math.max(r.bottom, texte.bottom + 18);
    centreX = r.left + r.width / 2;
    centreY = (haut + bas) / 2;
    horizon = Math.max((bas - haut) / 2, Math.hypot(r.width * 0.47, r.bottom - centreY)) * 1.06;   // (un peu de marge : rien ne touche le bord)
  } else { centreX = innerWidth / 2; centreY = innerHeight / 2; }
  rayonMax = Math.hypot(Math.max(centreX, innerWidth - centreX), Math.max(centreY, innerHeight - centreY)) * 1.05;
}

function nouvelleEtoile(partout) {
  const r = partout ? horizon * 1.2 + Math.random() * (rayonMax - horizon * 1.2) : rayonMax * (0.85 + Math.random() * 0.2);
  const teinte = Math.random();
  return { a: Math.random() * Math.PI * 2, r, taille: 0.4 + Math.random() * 0.8, vif: 0.4 + Math.random() * 0.6,
           couleur: teinte < 0.45 ? null : teinte < 0.75 ? OR : teinte < 0.9 ? VIOLET : BLANC };
}
function creerTrou() {
  placerTrou();
  etoiles = Array.from({ length: 150 }, () => nouvelleEtoile(true));
  disque = Array.from({ length: 260 }, () => ({ a: Math.random() * Math.PI * 2, d: Math.pow(Math.random(), 1.6),
                                                 taille: 0.5 + Math.random() * 1.3, chaud: Math.random() }));
}

// La profondeur d'un anneau (0 = au bord de l'écran, 1 = au fond du trou) → son rayon
const rayonProfondeur = (d) => horizon + (rayonMax - horizon) * Math.pow(1 - d, 2.4);

function dessinerTrou(t) {
  const dt = Math.max(0, Math.min(0.05, (t - instantTrou) / 1000 || 0.016));
  instantTrou = t;
  const etatActuel = noyauVisuel.className;
  if (etatActuel !== etatTrou) {                       // changement d'état : une onde de choc
    if (etatActuel === "parole") chocs.push({ r: horizon, sens: 1, vie: 1, couleur: OR });
    if (etatActuel === "reflexion") chocs.push({ r: rayonMax * 0.7, sens: -1, vie: 1, couleur: VIOLET });
    if (etatActuel === "ecoute" || etatActuel === "conversation") chocs.push({ r: rayonMax * 0.5, sens: -1, vie: 1, couleur: null });
    etatTrou = etatActuel;
  }
  if (Math.random() < dt / 9) chocs.push({ r: rayonMax * 0.6, sens: -1, vie: 0.6, couleur: null });   // de temps en temps
  vitesseTrou += ((VITESSE_TROU[etatActuel] ?? 1) - vitesseTrou) * Math.min(1, dt * 1.5);
  phaseAnneaux += dt * 0.045 * vitesseTrou;
  rotationSpirale += dt * 0.025 * vitesseTrou;
  decalX += (sourisX * -60 - decalX) * 0.04;
  decalY += (sourisY * -40 - decalY) * 0.04;
  const amb = ambiance;
  const l = toile.width, h = toile.height;
  ctx.clearRect(0, 0, l, h);
  ctx.globalCompositeOperation = "lighter";

  // Le fond du puits : le centre de chaque anneau glisse avec la souris (plus c'est profond, plus il bouge)
  const centreA = (d) => [centreX + decalX * d * d, centreY + decalY * d * d];

  // ----- La grille en spirale -----
  const NA = 22, NB = 24, PAS = 36;
  const degrade = ctx.createRadialGradient(centreX, centreY, horizon, centreX, centreY, rayonMax);
  degrade.addColorStop(0, rgba(amb, 0));
  degrade.addColorStop(0.04, rgba(amb, 0.45));
  degrade.addColorStop(0.2, rgba(amb, 0.22));
  degrade.addColorStop(0.55, rgba(amb, 0.09));
  degrade.addColorStop(1, rgba(amb, 0.03));
  ctx.beginPath();
  for (let i = 0; i < NA; i++) {                       // les anneaux, qui s'enfoncent
    const d = (i + (phaseAnneaux % 1)) / NA;
    const [x, y] = centreA(d), r = rayonProfondeur(d);
    ctx.moveTo(x + r, y);
    ctx.ellipse(x, y, r, r * 0.92, 0, 0, Math.PI * 2);
  }
  for (let b = 0; b < NB; b++) {                       // les bras, enroulés de plus en plus vers le centre
    const a0 = (b / NB) * Math.PI * 2 + rotationSpirale;
    for (let k = 0; k <= PAS; k++) {
      const d = k / PAS, r = rayonProfondeur(d), [x, y] = centreA(d);
      const a = a0 + 2.6 * Math.pow(d, 1.7);
      const px = x + Math.cos(a) * r, py = y + Math.sin(a) * r * 0.92;
      if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
    }
  }
  ctx.strokeStyle = degrade;
  ctx.lineWidth = 0.8;
  ctx.stroke();
  ctx.globalAlpha = 0.18;                              // une 2e passe un peu plus large : la lueur
  ctx.lineWidth = 1.8;
  ctx.stroke();
  ctx.globalAlpha = 1;

  // ----- Les ondes de choc -----
  for (let i = chocs.length - 1; i >= 0; i--) {
    const c = chocs[i];
    c.r += c.sens * dt * (c.sens > 0 ? 300 : 150 + 60000 / Math.max(c.r, 40)) * (0.6 + 0.4 * vitesseTrou);
    c.vie -= dt * 0.55;
    if (c.vie <= 0 || c.r < horizon || c.r > rayonMax) { chocs.splice(i, 1); continue; }
    const coul = c.couleur || amb;
    ctx.strokeStyle = rgba(coul, 0.9 * c.vie);
    ctx.lineWidth = 1.2;
    ctx.beginPath(); ctx.ellipse(centreX, centreY, c.r, c.r * 0.92, 0, 0, Math.PI * 2); ctx.stroke();
    ctx.strokeStyle = rgba(coul, 0.15 * c.vie);
    ctx.lineWidth = 5;
    ctx.stroke();
  }

  // ----- Les étoiles aspirées -----
  ctx.lineCap = "round";
  for (let i = 0; i < etoiles.length; i++) {
    const e = etoiles[i];
    const x0 = centreX + Math.cos(e.a) * e.r, y0 = centreY + Math.sin(e.a) * e.r * 0.92;
    const chute = (18 + 12000 / e.r) * vitesseTrou * 0.4;
    e.r -= chute * dt;
    e.a += (0.02 + 25 / e.r) * vitesseTrou * 0.5 * dt;
    if (e.r < horizon * 1.03) { etoiles[i] = nouvelleEtoile(false); continue; }
    const x1 = centreX + Math.cos(e.a) * e.r, y1 = centreY + Math.sin(e.a) * e.r * 0.92;
    const proche = Math.min(1, horizon * 2.2 / e.r);  // près du trou : plus vive et plus étirée
    const coul = e.couleur || amb;
    ctx.strokeStyle = rgba(coul, Math.min(1, e.vif * (0.5 + 0.8 * proche)));
    ctx.lineWidth = e.taille * (1 + proche * 0.4);
    ctx.beginPath();
    ctx.moveTo(x1 + (x0 - x1) * (3 + 5 * proche), y1 + (y0 - y1) * (3 + 5 * proche));
    ctx.lineTo(x1, y1);
    ctx.stroke();
  }

  // ----- L'horizon : le disque noir, et l'anneau de photons autour -----
  ctx.globalCompositeOperation = "source-over";
  const noir = ctx.createRadialGradient(centreX, centreY, 0, centreX, centreY, horizon * 1.08);
  noir.addColorStop(0, "rgba(0, 0, 0, 0.92)");
  noir.addColorStop(0.85, "rgba(0, 0, 0, 0.88)");
  noir.addColorStop(1, "rgba(0, 0, 0, 0)");
  ctx.fillStyle = noir;
  ctx.beginPath(); ctx.arc(centreX, centreY, horizon * 1.08, 0, Math.PI * 2); ctx.fill();
  ctx.globalCompositeOperation = "lighter";

  // ----- L'intérieur du trou noir : ce qui tombe dedans (derrière Néo, visible autour de lui) -----
  ctx.save();
  ctx.beginPath(); ctx.arc(centreX, centreY, horizon * 1.0, 0, Math.PI * 2); ctx.clip();
  rotationInterieur += dt * 0.06 * vitesseTrou;
  // b) des anneaux de lumière déviée (lentille gravitationnelle) : fins, en pointillés, qui tournent en sens contraires
  ctx.lineWidth = 0.8;
  [[0.9, 1, VIOLET, [2, 9]], [0.76, -1.4, amb, [14, 10, 2, 10]], [0.6, 1.9, OR, [1, 6]], [0.45, -2.6, amb, [24, 18]]].forEach(([k, sens, coul, tirets], i) => {
    ctx.setLineDash(tirets);
    ctx.lineDashOffset = -rotationInterieur * sens * 60 * (1 + i * 0.3);
    ctx.strokeStyle = rgba(coul, 0.38 + 0.18 * Math.sin(t / 900 + i * 1.7));
    ctx.beginPath(); ctx.ellipse(centreX, centreY, horizon * k, horizon * k * 0.94, 0, 0, Math.PI * 2); ctx.stroke();
  });
  ctx.setLineDash([]);
  // c) des rayons de lumière aspirés, du bord vers le centre, qui tournent lentement et scintillent
  for (let i = 0; i < 14; i++) {
    const a = (i / 14) * Math.PI * 2 - rotationInterieur * 0.5 + Math.sin(i * 7.3) * 0.2;
    const vif = Math.max(0, Math.sin(t / 1300 * (0.7 + (i % 4) * 0.25) + i * 2.1));
    if (vif < 0.05) continue;
    const x1 = centreX + Math.cos(a) * horizon, y1 = centreY + Math.sin(a) * horizon * 0.94;
    const x2 = centreX + Math.cos(a + 0.35) * horizon * 0.35, y2 = centreY + Math.sin(a + 0.35) * horizon * 0.35 * 0.94;
    const rayon = ctx.createLinearGradient(x1, y1, x2, y2);
    rayon.addColorStop(0, rgba(melange(amb, BLANC, 0.3), 0.5 * vif));
    rayon.addColorStop(1, rgba(amb, 0));
    ctx.strokeStyle = rayon;
    ctx.lineWidth = 1 + vif;
    ctx.beginPath(); ctx.moveTo(x1, y1);
    ctx.quadraticCurveTo(centreX + Math.cos(a + 0.12) * horizon * 0.7, centreY + Math.sin(a + 0.12) * horizon * 0.66, x2, y2);
    ctx.stroke();
  }
  // d) des pulsations dorées qui partent du centre, seulement quand il parle
  if (etatActuel === "parole") {
    impulsion -= dt * 0.4;                                      // une pulsation toutes les 2,5 s
    if (impulsion <= 0) { pulsations.push({ k: 0.15, couleur: OR }); impulsion = 1; }
  } else impulsion = 0.3;                                       // (la 1re onde part peu après le début de la parole)
  for (let i = pulsations.length - 1; i >= 0; i--) {
    const pu = pulsations[i];
    pu.k += dt * 0.2;
    if (pu.k > 1) { pulsations.splice(i, 1); continue; }
    const r = horizon * pu.k, force = Math.sin(Math.PI * pu.k);
    const anneauP = ctx.createRadialGradient(centreX, centreY, r * 0.82, centreX, centreY, r);
    anneauP.addColorStop(0, rgba(pu.couleur, 0));
    anneauP.addColorStop(0.85, rgba(pu.couleur, 0.25 * force));
    anneauP.addColorStop(1, rgba(melange(pu.couleur, BLANC, 0.4), 0.4 * force));
    ctx.fillStyle = anneauP;
    ctx.beginPath(); ctx.arc(centreX, centreY, r, 0, Math.PI * 2); ctx.fill();
  }
  // e) un voile de lumière qui tourne contre le bord intérieur (comme la matière vue juste avant de disparaître)
  const voile = ctx.createConicGradient ? ctx.createConicGradient(rotationInterieur * 2, centreX, centreY) : null;
  if (voile) {
    [[0, 0], [0.12, 0.35], [0.25, 0], [0.5, 0], [0.62, 0.26], [0.75, 0], [1, 0]].forEach(([o, al], j) => voile.addColorStop(o, rgba(j % 2 ? VIOLET : amb, al)));
    ctx.strokeStyle = voile;
    ctx.lineWidth = horizon * 0.09;
    ctx.beginPath(); ctx.arc(centreX, centreY, horizon * 0.955, 0, Math.PI * 2); ctx.stroke();
  }
  ctx.restore();
  const pulsation = 0.75 + 0.25 * Math.sin(t / 1000 * (1.2 + vitesseTrou)) ;
  // (dans un dégradé radial, l'intérieur du 1er cercle prend la 1re couleur : on part donc de 0, transparent)
  const halo = ctx.createRadialGradient(centreX, centreY, 0, centreX, centreY, horizon * 1.45);
  halo.addColorStop(0, rgba(amb, 0));
  halo.addColorStop(0.64, rgba(amb, 0));
  halo.addColorStop(0.69, rgba(melange(ANNEAU, BLANC, 0.3), 0.75 * pulsation));
  halo.addColorStop(0.76, rgba(ANNEAU, 0.3 * pulsation));
  halo.addColorStop(1, rgba(amb, 0));
  ctx.fillStyle = halo;
  ctx.beginPath(); ctx.arc(centreX, centreY, horizon * 1.45, 0, Math.PI * 2); ctx.fill();
  ctx.strokeStyle = rgba(melange(ANNEAU, BLANC, 0.45), 0.8 * pulsation);
  ctx.lineWidth = 1.6;
  ctx.beginPath(); ctx.arc(centreX, centreY, horizon * 1.0, 0, Math.PI * 2); ctx.stroke();

  // ----- Le disque d'accrétion : incliné, il traverse derrière la tête (caché au milieu, visible sur les côtés) -----
  const inclinaison = -0.18, cosI = Math.cos(inclinaison), sinI = Math.sin(inclinaison);
  for (const p of disque) {
    const r = horizon * (1.1 + p.d * 1.5);
    p.a += dt * vitesseTrou * 0.35 * Math.pow(horizon / r, 1.5);
    const ex = Math.cos(p.a) * r, ey = Math.sin(p.a) * r * 0.2;
    const x = centreX + ex * cosI - ey * sinI, y = centreY + ex * sinI + ey * cosI;
    const cote = Math.abs(x - centreX) / (horizon * 0.95);  // derrière le visage : effacé
    if (cote < 1) continue;
    const doppler = 0.35 + 0.65 * (0.5 + 0.5 * Math.cos(p.a + Math.PI / 2));   // le côté qui vient vers nous brille plus
    const coul = melange(p.chaud > 0.5 ? OR : amb, BLANC, (1 - p.d) * 0.5);
    ctx.fillStyle = rgba(coul, doppler * (1 - p.d * 0.6) * Math.min(1, (cote - 1) * 3));
    ctx.beginPath(); ctx.arc(x, y, p.taille * (2 - p.d * 0.8), 0, Math.PI * 2); ctx.fill();
  }

  // ----- Les arcs électriques autour de l'horizon (surtout quand il réfléchit) -----
  const frequence = etatActuel === "reflexion" ? 7 : etatActuel === "parole" ? 2.5 : 0.35;
  if (Math.random() < dt * frequence) {
    const a = Math.random() * Math.PI * 2, longueur = horizon * (0.25 + Math.random() * 0.45);
    const morceaux = [];
    for (let k = 0; k <= 7; k++) {
      const r = horizon * 1.02 + longueur * k / 7, da = (Math.random() - 0.5) * 0.12;
      morceaux.push([centreX + Math.cos(a + da) * r, centreY + Math.sin(a + da) * r]);
    }
    arcs.push({ morceaux, vie: 1, couleur: etatActuel === "parole" ? OR : etatActuel === "reflexion" ? VIOLET : amb });
  }
  for (let i = arcs.length - 1; i >= 0; i--) {
    const arc = arcs[i];
    arc.vie -= dt * 4;
    if (arc.vie <= 0) { arcs.splice(i, 1); continue; }
    ctx.beginPath();
    arc.morceaux.forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.strokeStyle = rgba(melange(arc.couleur, BLANC, 0.5), arc.vie * 0.9);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.strokeStyle = rgba(arc.couleur, arc.vie * 0.18);
    ctx.lineWidth = 3;
    ctx.stroke();
  }
  ctx.globalCompositeOperation = "source-over";

  if (!calme) requestAnimationFrame(dessinerTrou);
}

creerTrou();
lireAmbiance();
addEventListener("resize", placerTrou);
new ResizeObserver(placerTrou).observe(noyauVisuel);
requestAnimationFrame(dessinerTrou);          // (animations réduites dans Windows : une seule image, immobile)

// --- 3. Onde sonore sous le noyau ---
const onde = document.getElementById("onde");
const octx = onde.getContext("2d");
const AMPLEUR = { veille: 3, ecoute: 8, conversation: 10, reflexion: 5, parole: 20, calibrage: 5 };
let ampleur = 3, t = 0;

function dessinerOnde() {
  const etatActuel = noyauVisuel.className;
  // quand il parle, la hauteur suit le volume réel de sa voix (syllabes, pauses) au lieu d'osciller toute seule
  const cible = etatActuel === "parole" && window.niveauVoixNeo !== undefined ? 3 + 18 * window.niveauVoixNeo : (AMPLEUR[etatActuel] ?? 3);
  ampleur += (cible - ampleur) * 0.12;                        // change en douceur, pas d'un coup
  t += etatActuel === "reflexion" ? 0.12 : etatActuel === "parole" ? 0.035 : 0.04;
  const l = onde.width, h = onde.height;
  octx.clearRect(0, 0, l, h);
  octx.strokeStyle = etatActuel === "parole" ? "#ffc65c" : "#00e5ff";
  octx.shadowColor = octx.strokeStyle;
  octx.shadowBlur = 8;
  for (let couche = 0; couche < 2; couche++) {                // 2 vagues superposées
    octx.globalAlpha = 1 - couche * 0.45;
    octx.beginPath();
    for (let x = 0; x <= l; x += 4) {
      const bord = Math.sin(Math.PI * x / l);                 // la vague s'aplatit sur les côtés
      const variation = 0.75 + 0.25 * Math.sin(t * 1.3 + couche);
      const y = h / 2 + Math.sin(x * 0.025 + t + couche * 2) * ampleur * bord * variation;
      if (x === 0) octx.moveTo(x, y); else octx.lineTo(x, y);
    }
    octx.stroke();
  }
  octx.globalAlpha = 1;
  requestAnimationFrame(dessinerOnde);
}
if (!calme) dessinerOnde();

// --- 3 bis. Le réseau neuronal en 3D autour du visage ---
// Trois anneaux de neurones en orbite, vus en perspective. Ce qui est derrière la tête est dessiné
// sur le canvas "reseau" (sous le visage), ce qui est devant sur "reseau-avant" (par-dessus).
const reseauArriere = document.getElementById("reseau").getContext("2d");
const reseauAvant = document.getElementById("reseau-avant").getContext("2d");
const COULEURS_NEURONES = ["#00e5ff", "#b45cff", "#ff4fd8", "#ffc65c", "#3dffa8"];
const neurones = [], synapses = [], influx = [];
let tailleReseau = 0;

// Fabrique un anneau de neurones (en 3D, rayon 1), incliné de deux angles
function anneauNeurones(nombre, inclinaisonX, inclinaisonZ) {
  const debut = neurones.length;
  for (let i = 0; i < nombre; i++) {
    const a = (i / nombre) * 2 * Math.PI + Math.random() * 0.15;
    const r = 0.92 + Math.random() * 0.16, h = (Math.random() - 0.5) * 0.12;
    let x = Math.cos(a) * r, y = h, z = Math.sin(a) * r;
    [x, y] = [x * Math.cos(inclinaisonZ) - y * Math.sin(inclinaisonZ), x * Math.sin(inclinaisonZ) + y * Math.cos(inclinaisonZ)];
    [y, z] = [y * Math.cos(inclinaisonX) - z * Math.sin(inclinaisonX), y * Math.sin(inclinaisonX) + z * Math.cos(inclinaisonX)];
    neurones.push({ x, y, z, couleur: COULEURS_NEURONES[i % COULEURS_NEURONES.length], energie: 0 });
  }
  for (let i = 0; i < nombre; i++) {                     // chaque neurone est relié à ses 2 voisins suivants
    synapses.push([debut + i, debut + ((i + 1) % nombre)], [debut + i, debut + ((i + 2) % nombre)]);
  }
}
const anneaux = [];
for (const [nombre, inclX, inclZ] of [[26, 0.32, 0], [22, 0.32, -1.05], [22, 0.32, 1.05]]) {
  anneaux.push([neurones.length, nombre]);
  anneauNeurones(nombre, inclX, inclZ);
}
// Des ponts entre chaque paire d'anneaux (vers le neurone le plus proche de l'autre anneau)
for (const [debutA, nombreA] of anneaux) {
  for (const [debutB, nombreB] of anneaux) {
    if (debutA >= debutB) continue;
    for (let i = debutA; i < debutA + nombreA; i += 2) {
      let meilleur = debutB, distance = Infinity;
      for (let j = debutB; j < debutB + nombreB; j++) {
        const d = Math.hypot(neurones[i].x - neurones[j].x, neurones[i].y - neurones[j].y, neurones[i].z - neurones[j].z);
        if (d < distance) { distance = d; meilleur = j; }
      }
      if (distance < 0.9) synapses.push([i, meilleur]);
    }
  }
}

new ResizeObserver(() => {
  const canvas = document.getElementById("reseau");
  tailleReseau = canvas.clientWidth;
  const echelle = Math.min(devicePixelRatio, 1.5);       // pas plus : on ménage la carte graphique
  for (const ctx of [reseauArriere, reseauAvant]) {
    ctx.canvas.width = ctx.canvas.height = Math.round(tailleReseau * echelle);
    ctx.setTransform(echelle, 0, 0, echelle, 0, 0);
  }
}).observe(document.getElementById("reseau"));

// Comment Néo "pense" selon son état : nombre d'influx par seconde, vitesse, couleur
const REGLAGES_RESEAU = {
  veille: { influx: 5, vitesse: 0.6, rotation: 0.12 }, ecoute: { influx: 9, vitesse: 0.9, rotation: 0.18 },
  conversation: { influx: 11, vitesse: 1.0, rotation: 0.2 },
  reflexion: { influx: 28, vitesse: 1.8, rotation: 0.45 }, parole: { influx: 14, vitesse: 1.2, rotation: 0.25, or: true },
};

let rotationReseau = 0, dernierInstant = 0, reserveInflux = 0;
function dessinerReseau(t) {
  const dt = Math.min(0.1, (t - dernierInstant) / 1000 || 0);
  dernierInstant = t;
  const reglage = REGLAGES_RESEAU[noyauVisuel.className] || REGLAGES_RESEAU.veille;
  rotationReseau += reglage.rotation * dt;
  const s = tailleReseau, c = s / 2, R = s * 0.34, recul = 4;   // recul = distance de la "caméra"

  // On fait tourner chaque neurone autour de l'axe vertical, puis on le projette en perspective
  const cosR = Math.cos(rotationReseau), sinR = Math.sin(rotationReseau);
  const vus = neurones.map((n) => {
    const x = n.x * cosR + n.z * sinR, z = -n.x * sinR + n.z * cosR;
    const p = recul / (recul - z);                         // plus proche = plus grand
    n.energie = Math.max(0, n.energie - dt * 1.5);
    return { sx: c + x * R * p, sy: c + n.y * R * p * 1.05, z, p };
  });

  // De nouveaux influx partent de neurones au hasard
  reserveInflux += reglage.influx * dt;
  while (reserveInflux >= 1 && influx.length < 110) {
    reserveInflux -= 1;
    const syn = synapses[Math.floor(Math.random() * synapses.length)];
    const sens = Math.random() < 0.5;
    influx.push({ de: sens ? syn[0] : syn[1], vers: sens ? syn[1] : syn[0], avance: 0,
                  couleur: reglage.or ? "#ffc65c" : neurones[sens ? syn[0] : syn[1]].couleur });
  }

  for (const ctx of [reseauArriere, reseauAvant]) ctx.clearRect(0, 0, s, s);
  const toile = () => reseauArriere;   // tout derrière la tête : rien ne passe plus devant le visage
  const visibilite = (z) => 0.3 + 0.7 * ((z + 1.1) / 2.2);         // le lointain est plus pâle
  // Devant le visage, le réseau devient transparent pour laisser voir les yeux et la bouche
  const devantVisage = (x, y, z) => {
    if (z <= 0.05) return 1;
    const dx = (x - c) / (0.24 * s), dy = (y - c) / (0.28 * s);
    return dx * dx + dy * dy < 1 ? 0.3 : 1;
  };

  // Les synapses : des fils fins
  for (const [a, b] of synapses) {
    const A = vus[a], B = vus[b], ctx = toile((A.z + B.z) / 2);
    ctx.globalAlpha = visibilite((A.z + B.z) / 2) * 0.5 * devantVisage((A.sx + B.sx) / 2, (A.sy + B.sy) / 2, (A.z + B.z) / 2);
    ctx.strokeStyle = neurones[a].couleur;
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(A.sx, A.sy); ctx.lineTo(B.sx, B.sy); ctx.stroke();
  }

  // Les influx : des étincelles qui voyagent le long des fils
  for (let i = influx.length - 1; i >= 0; i--) {
    const f = influx[i];
    f.avance += dt * reglage.vitesse;
    if (f.avance >= 1) { neurones[f.vers].energie = 1; influx.splice(i, 1); continue; }   // il allume le neurone d'arrivée
    const A = vus[f.de], B = vus[f.vers];
    const x = A.sx + (B.sx - A.sx) * f.avance, y = A.sy + (B.sy - A.sy) * f.avance, z = A.z + (B.z - A.z) * f.avance;
    const ctx = toile(z), p = A.p + (B.p - A.p) * f.avance;
    ctx.globalAlpha = visibilite(z) * devantVisage(x, y, z);
    ctx.fillStyle = f.couleur; ctx.shadowColor = f.couleur; ctx.shadowBlur = 8;
    ctx.beginPath(); ctx.arc(x, y, 2.2 * p, 0, 2 * Math.PI); ctx.fill();
    ctx.shadowBlur = 0;
  }

  // Les neurones : des points lumineux qui grossissent quand un influx les atteint
  vus.forEach((v, i) => {
    const n = neurones[i], ctx = toile(v.z);
    ctx.globalAlpha = visibilite(v.z) * (0.6 + 0.4 * n.energie) * devantVisage(v.sx, v.sy, v.z);
    ctx.fillStyle = n.couleur; ctx.shadowColor = n.couleur; ctx.shadowBlur = 6 + n.energie * 10;
    ctx.beginPath(); ctx.arc(v.sx, v.sy, (2.2 + n.energie * 2.5) * v.p, 0, 2 * Math.PI); ctx.fill();
    ctx.shadowBlur = 0;
  });
  reseauArriere.globalAlpha = reseauAvant.globalAlpha = 1;

  if (calme) setTimeout(() => requestAnimationFrame(dessinerReseau), 1000);   // animations réduites
  else requestAnimationFrame(dessinerReseau);
}
requestAnimationFrame(dessinerReseau);

// --- 4. Radar (dessiné en continu sur un canvas) ---
const radar = document.getElementById("radar");
const rctx = radar.getContext("2d");
const COULEURS_RADAR = ["#00e5ff", "#b45cff", "#ff4fd8", "#3dffa8"];   // cyan, violet, magenta, vert
const TRAINEE = Math.PI / 2.5;                  // longueur de la traînée du balayage (72°)
const pointsRadar = [];
let tailleRadar = 0;

// Le canvas suit la taille de la fenêtre (net aussi sur les écrans haute définition)
new ResizeObserver(() => {
  tailleRadar = radar.clientWidth;
  radar.width = radar.height = Math.round(tailleRadar * devicePixelRatio);
  rctx.setTransform(devicePixelRatio, 0, 0, devicePixelRatio, 0, 0);
}).observe(radar);

// Fait apparaître un point sur le radar (doré et plus gros = une recherche web)
function pointRadar(important = false) {
  pointsRadar.push({
    angle: Math.random() * 2 * Math.PI, distance: 0.15 + Math.random() * 0.75, ne: performance.now(),
    couleur: important ? "#ffc65c" : COULEURS_RADAR[Math.floor(Math.random() * COULEURS_RADAR.length)],
    important, vie: important ? 7000 : 4500,
  });
}
setInterval(pointRadar, 1800);                  // un point "d'ambiance" toutes les 1,8 s

function anneauGradue(cx, cy, r, rotation, couleur) {
  rctx.strokeStyle = couleur;
  for (let i = 0; i < 72; i++) {                 // un trait tous les 5°, un grand tous les 30°
    const a = rotation + (i * Math.PI) / 36, long = i % 6 === 0 ? 7 : 3;
    rctx.globalAlpha = i % 6 === 0 ? 0.9 : 0.45;
    rctx.beginPath();
    rctx.moveTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r);
    rctx.lineTo(cx + Math.cos(a) * (r - long), cy + Math.sin(a) * (r - long));
    rctx.stroke();
  }
  rctx.globalAlpha = 1;
}

function dessinerRadar(t) {
  const s = tailleRadar, cx = s / 2, cy = s / 2, R = s / 2 - 16;
  if (R > 10) {
    const sec = t / 1000, balayage = (sec * 1.3) % (2 * Math.PI);
    rctx.clearRect(0, 0, s, s);
    rctx.lineWidth = 1;

    // Le fond : un disque sombre avec un léger halo violet
    const fond = rctx.createRadialGradient(cx, cy, 0, cx, cy, R);
    fond.addColorStop(0, "rgba(180, 92, 255, 0.14)");
    fond.addColorStop(0.6, "rgba(0, 40, 60, 0.35)");
    fond.addColorStop(1, "rgba(0, 229, 255, 0.08)");
    rctx.fillStyle = fond;
    rctx.beginPath(); rctx.arc(cx, cy, R, 0, 2 * Math.PI); rctx.fill();

    // La grille : cercles et croix
    rctx.strokeStyle = "rgba(0, 229, 255, 0.18)";
    for (const f of [0.25, 0.5, 0.75]) { rctx.beginPath(); rctx.arc(cx, cy, R * f, 0, 2 * Math.PI); rctx.stroke(); }
    rctx.beginPath();
    rctx.moveTo(cx - R, cy); rctx.lineTo(cx + R, cy); rctx.moveTo(cx, cy - R); rctx.lineTo(cx, cy + R);
    rctx.stroke();

    // Les anneaux qui tournent : gradué (cyan), pointillés (violet), arcs (magenta)
    anneauGradue(cx, cy, R, sec * 0.08, "#00e5ff");
    rctx.strokeStyle = "rgba(180, 92, 255, 0.8)";
    rctx.setLineDash([3, 6]);
    rctx.lineDashOffset = -sec * 12;
    rctx.beginPath(); rctx.arc(cx, cy, R * 0.88, 0, 2 * Math.PI); rctx.stroke();
    rctx.setLineDash([]);
    rctx.strokeStyle = "rgba(255, 79, 216, 0.75)";
    rctx.lineWidth = 2;
    for (let i = 0; i < 3; i++) {
      const debut = -sec * 0.6 + (i * 2 * Math.PI) / 3;
      rctx.beginPath(); rctx.arc(cx, cy, R * 0.62, debut, debut + 0.7); rctx.stroke();
    }
    rctx.lineWidth = 1;

    // Le balayage : une traînée en dégradé cyan → violet, et sa ligne lumineuse
    const trainee = rctx.createConicGradient(balayage - TRAINEE, cx, cy);
    const fin = TRAINEE / (2 * Math.PI);
    trainee.addColorStop(0, "rgba(180, 92, 255, 0)");
    trainee.addColorStop(fin * 0.6, "rgba(180, 92, 255, 0.18)");
    trainee.addColorStop(fin, "rgba(0, 229, 255, 0.55)");
    trainee.addColorStop(Math.min(1, fin + 0.001), "rgba(0, 229, 255, 0)");
    rctx.fillStyle = trainee;
    rctx.beginPath(); rctx.moveTo(cx, cy); rctx.arc(cx, cy, R, balayage - TRAINEE, balayage); rctx.fill();
    rctx.strokeStyle = "#00e5ff";
    rctx.shadowColor = "#00e5ff"; rctx.shadowBlur = 8;
    rctx.beginPath(); rctx.moveTo(cx, cy); rctx.lineTo(cx + Math.cos(balayage) * R, cy + Math.sin(balayage) * R);
    rctx.stroke();

    // Les points : ils s'illuminent quand le balayage passe dessus, et laissent une onde
    for (let i = pointsRadar.length - 1; i >= 0; i--) {
      const p = pointsRadar[i], age = t - p.ne;
      if (age > p.vie) { pointsRadar.splice(i, 1); continue; }
      const x = cx + Math.cos(p.angle) * p.distance * R, y = cy + Math.sin(p.angle) * p.distance * R;
      const retard = (balayage - p.angle + 2 * Math.PI) % (2 * Math.PI);   // temps depuis le passage du balayage
      const eclat = Math.max(0, 1 - retard / 1.2);
      const fondu = Math.min(1, age / 300) * Math.min(1, (p.vie - age) / 800);
      rctx.globalAlpha = fondu * (0.45 + 0.55 * eclat);
      rctx.fillStyle = p.couleur; rctx.shadowColor = p.couleur; rctx.shadowBlur = 10;
      rctx.beginPath(); rctx.arc(x, y, (p.important ? 3.5 : 2.2) + eclat * 1.5, 0, 2 * Math.PI); rctx.fill();
      rctx.shadowBlur = 0;
      rctx.strokeStyle = p.couleur;
      for (let onde = 0; onde < (p.important ? 2 : 1); onde++) {      // l'onde qui s'élargit
        const avance = ((age / 1600) + onde * 0.5) % 1;
        rctx.globalAlpha = fondu * (1 - avance) * 0.8;
        rctx.beginPath(); rctx.arc(x, y, 3 + avance * (p.important ? 18 : 11), 0, 2 * Math.PI); rctx.stroke();
      }
    }
    rctx.globalAlpha = 1;

    // Ta position au centre : un point doré qui pulse
    const pouls = (Math.sin(sec * 3) + 1) / 2;
    rctx.fillStyle = "#ffc65c"; rctx.shadowColor = "#ffc65c"; rctx.shadowBlur = 12;
    rctx.beginPath(); rctx.arc(cx, cy, 3 + pouls, 0, 2 * Math.PI); rctx.fill();
    rctx.shadowBlur = 0;
    rctx.strokeStyle = `rgba(255, 198, 92, ${0.6 - pouls * 0.4})`;
    rctx.beginPath(); rctx.arc(cx, cy, 6 + pouls * 6, 0, 2 * Math.PI); rctx.stroke();

    // Les points cardinaux, et l'angle du balayage
    rctx.font = "10px Bahnschrift, sans-serif";
    rctx.textAlign = "center"; rctx.textBaseline = "middle";
    rctx.fillStyle = "rgba(201, 246, 255, 0.85)";
    for (const [lettre, a] of [["N", -Math.PI / 2], ["E", 0], ["S", Math.PI / 2], ["O", Math.PI]]) {
      rctx.fillText(lettre, cx + Math.cos(a) * (R + 9), cy + Math.sin(a) * (R + 9));
    }
  }
  if (calme) setTimeout(() => requestAnimationFrame(dessinerRadar), 1000);   // animations réduites
  else requestAnimationFrame(dessinerRadar);
}
requestAnimationFrame(dessinerRadar);

// Ta position sous le radar (envoyée par meteo.js) : ville + coordonnées, copiables d'un clic
const positionRadar = {};
const zoneCoords = document.getElementById("position-coords");

function afficherPosition(infos) {
  Object.assign(positionRadar, infos);
  const { lat, lon, ville, precision } = positionRadar;
  if (ville !== undefined) document.getElementById("position-ville").textContent = "◎ " + (ville || "Lieu inconnu");
  if (lat === undefined) return;
  const degres = (v, plus, moins) => Math.abs(v).toFixed(4).replace(".", ",") + "° " + (v >= 0 ? plus : moins);
  zoneCoords.textContent = degres(lat, "N", "S") + " · " + degres(lon, "E", "O");
  zoneCoords.title = "Cliquer pour copier" + (precision ? ` (précision : environ ${Math.round(precision)} m)` : "");
}

zoneCoords.addEventListener("click", async () => {
  if (positionRadar.lat === undefined) return;
  const texte = positionRadar.lat.toFixed(4) + ", " + positionRadar.lon.toFixed(4);   // format Google Maps
  try {
    await navigator.clipboard.writeText(texte);
    zoneCoords.classList.add("copie");
    setTimeout(() => zoneCoords.classList.remove("copie"), 1500);
  } catch {
    zoneCoords.title = "Copie impossible : sélectionne le texte et fais Ctrl+C";
  }
});

// --- 7. Fenêtres : déplacer, replier, agrandir (et retenir ta disposition) ---
const zone = document.querySelector("main");
// Écran étroit (téléphone, ou fenêtre du PC très rétrécie) : affichage "appli mobile".
// La Météo devient alors une fenêtre d'onglet (ouverte depuis le menu ☰, en plein écran)
const ecranEtroit = matchMedia("(max-width: 820px)");
const surTelephone = () => ecranEtroit.matches;
function majMeteoMobile() {
  const meteo = document.getElementById("p-meteo");
  meteo.classList.toggle("tiroir", surTelephone());
  if (!surTelephone()) meteo.classList.remove("ouverte");
  document.body.classList.remove("menu-ouvert");
}
majMeteoMobile();
ecranEtroit.addEventListener("change", majMeteoMobile);
// Sur écran tactile, « Maj+Entrée » ne veut rien dire : on retire cette aide des zones d'écriture
if (matchMedia("(pointer: coarse)").matches) {
  const sansAideClavier = () => document.querySelectorAll('[placeholder*="Maj+Entrée"]').forEach((z) => {
    z.placeholder = z.placeholder.replace(/\s*\(Maj\+Entrée[^)]*\)/, "");
  });
  sansAideClavier();
  let attente = null;
  new MutationObserver(() => { clearTimeout(attente); attente = setTimeout(sansAideClavier, 300); }).observe(document.body, { childList: true, subtree: true });
}
let premierPlan = 10;

const onglets = document.querySelectorAll(".onglet[data-fenetre]");   // « Système neuronal » ouvre sa propre fenêtre

// Le petit bouton ◐ dans le titre d'une fenêtre : règle l'opacité de cette fenêtre seulement (retenue).
// Double-clic sur ◐ : la fenêtre reprend le réglage général (bouton ◐ de l'en-tête).
function ajouterReglageOpacite(f, titre) {
  const reglage = document.createElement("span");
  reglage.className = "opacite-fenetre";
  reglage.innerHTML = '<button type="button" class="bouton-opacite" title="Opacité de cette fenêtre (double-clic : réglage général)">◐</button>'
    + '<span class="opacite-pop" hidden><input type="range" min="20" max="100" step="5" aria-label="Opacité de cette fenêtre"><span></span></span>';
  titre.append(reglage);
  const bouton = reglage.querySelector("button"), pop = reglage.querySelector(".opacite-pop");
  const curseur = pop.querySelector("input"), valeur = pop.querySelector("span");
  const cle = "opacite-" + f.id;
  const appliquer = (v) => {
    f.style.setProperty("--opacite", v / 100);
    f.classList.add("opacite-perso");
    curseur.value = v;
    valeur.textContent = v + " %";
    localStorage.setItem(cle, v);
  };
  const memo = Number(localStorage.getItem(cle));
  if (memo) appliquer(memo);
  else {
    curseur.value = Number(localStorage.getItem("opacite")) || 80;
    valeur.textContent = curseur.value + " %";
  }
  // Un clic sur le réglage ne doit ni déplacer ni replier la fenêtre
  reglage.addEventListener("pointerdown", (e) => e.stopPropagation());
  bouton.addEventListener("click", () => {
    for (const autre of document.querySelectorAll(".opacite-pop")) if (autre !== pop) autre.hidden = true;
    pop.hidden = !pop.hidden;
  });
  // Oublier le réglage de cette fenêtre : elle reprend le réglage général
  f.oublierOpacite = (general) => {
    localStorage.removeItem(cle);
    f.style.removeProperty("--opacite");
    f.classList.remove("opacite-perso");
    curseur.value = general;
    valeur.textContent = general + " %";
    pop.hidden = true;
  };
  bouton.addEventListener("dblclick", () => f.oublierOpacite(Number(localStorage.getItem("opacite")) || 80));
  curseur.addEventListener("input", () => appliquer(Number(curseur.value)));
}
document.addEventListener("pointerdown", () => {          // un clic ailleurs referme les curseurs des fenêtres
  for (const pop of document.querySelectorAll(".opacite-pop")) pop.hidden = true;
});

function sauverFenetre(f) {
  localStorage.setItem("fenetre-" + f.id, JSON.stringify({
    left: f.style.left, top: f.style.top, width: f.style.width, height: f.style.height,
    replie: f.classList.contains("replie"),
    ancreX: f.dataset.ancreX, ancreY: f.dataset.ancreY, droite: f.dataset.droite, bas: f.dataset.bas,
  }));
}

// Après un déplacement, on retient de quel côté la fenêtre est rangée :
// à droite → elle restera collée au bord droit si tu réduis la fenêtre de Néo (pareil pour le bas)
function retenirAncrage(f) {
  if (!f.style.left || !f.offsetWidth) return;   // jamais déplacée, ou cachée : rien à retenir
  const l = zone.clientWidth, h = zone.clientHeight;
  f.dataset.ancreX = f.offsetLeft + f.offsetWidth / 2 > l / 2 ? "droite" : "gauche";
  f.dataset.ancreY = f.offsetTop + f.offsetHeight / 2 > h / 2 ? "bas" : "haut";
  f.dataset.droite = Math.max(0, l - f.offsetLeft - f.offsetWidth);
  f.dataset.bas = Math.max(0, h - f.offsetTop - f.offsetHeight);
}

// Garde une fenêtre (libre, pas d'onglet) dans l'écran, collée à son bord
function ajusterFenetre(f) {
  if (surTelephone() || f.classList.contains("tiroir") || !f.style.left || !f.offsetWidth) return;
  const l = zone.clientWidth, h = zone.clientHeight;
  let x = f.offsetLeft, y = f.offsetTop;
  if (f.dataset.ancreX === "droite") x = l - f.offsetWidth - Number(f.dataset.droite || 0);
  if (f.dataset.ancreY === "bas") y = h - f.offsetHeight - Number(f.dataset.bas || 0);
  f.style.left = Math.max(0, Math.min(x, l - f.offsetWidth)) + "px";
  f.style.top = Math.max(0, Math.min(y, h - f.offsetHeight)) + "px";
}
addEventListener("resize", () => document.querySelectorAll(".fenetre").forEach(ajusterFenetre));

// Fermer une seule fenêtre d'onglet (bouton ✕ ou touche Échap)
function fermerFenetre(f) {
  f.classList.remove("ouverte", "active");
  majFlou();
  majOnglets();
}
addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  const ouvertes = [...document.querySelectorAll(".tiroir.ouverte")];
  if (!ouvertes.length) return;
  // celle du dessus = la plus haute dans la pile
  ouvertes.sort((a, b) => (Number(b.style.zIndex) || 0) - (Number(a.style.zIndex) || 0));
  fermerFenetre(ouvertes[0]);
});

// Le nom de l'onglet s'allume en doré quand sa fenêtre est ouverte
function majOnglets() {
  for (const o of onglets) {
    o.classList.toggle("ouvert", document.getElementById(o.dataset.fenetre).classList.contains("ouverte"));
  }
}

// Le flou n'est mis que si au moins une fenêtre est au premier plan
const majFlou = () => zone.classList.toggle("focus", Boolean(document.querySelector(".fenetre.active")));

// Clic sur un onglet : sa fenêtre s'ouvre au milieu, en plus des autres (re-clic = la fermer)
// L'ouverture holographique : une ligne de lumière balaie la fenêtre et la dévoile
function balayerFenetre(f) {
  if (calme) return;
  f.classList.remove("deploiement");
  void f.offsetWidth;                      // relance l'animation
  f.classList.add("deploiement");
  const ligne = document.createElement("span");
  ligne.className = "balayage-fenetre";
  f.append(ligne);
  setTimeout(() => { ligne.remove(); f.classList.remove("deploiement"); }, 600);
}
// Le reflet du bord, ajouté au premier survol (les fiches refont le contenu de leur fenêtre : on le remet si besoin)
document.addEventListener("mouseover", (e) => {
  const f = e.target.closest?.(".fenetre");
  if (f && !f.querySelector(":scope > .reflet")) f.append(Object.assign(document.createElement("span"), { className: "reflet" }));
});
// Au démarrage, les fenêtres déjà là s'allument l'une après l'autre
setTimeout(() => document.querySelectorAll(".fenetre:not(.tiroir)").forEach((f, i) => setTimeout(() => balayerFenetre(f), 160 * i)),
           350 * LIGNES.length + 700);

function basculerOnglet(f) {
  if (f.classList.contains("ouverte")) {
    f.classList.remove("ouverte", "active");
  } else {
    const decalage = 30 * document.querySelectorAll(".tiroir.ouverte").length;   // en cascade s'il y en a plusieurs
    f.classList.add("ouverte", "active");
    zone.classList.remove("parle");   // un onglet ouvert : lui seul est net
    f.style.left = Math.max(0, (zone.clientWidth - f.offsetWidth) / 2 + decalage) + "px";
    f.style.top = Math.max(0, (zone.clientHeight - f.offsetHeight) / 2 + decalage) + "px";
    f.style.zIndex = ++premierPlan;
    balayerFenetre(f);
  }
  majFlou();
  majOnglets();
}

for (const o of onglets) {
  o.addEventListener("click", () => {
    if (surTelephone()) {   // téléphone : une seule fenêtre à la fois, et le menu se referme
      for (const t of document.querySelectorAll(".tiroir.ouverte")) if (t.id !== o.dataset.fenetre) t.classList.remove("ouverte", "active");
      document.body.classList.remove("menu-ouvert");
    }
    basculerOnglet(document.getElementById(o.dataset.fenetre));
  });
}

// Bouton ☰ (téléphone) : ouvre ou ferme le menu en plein écran
document.getElementById("menu-mobile").addEventListener("click", () => document.body.classList.toggle("menu-ouvert"));

// Premier plan : une fenêtre cliquée rejoint le groupe net (Ctrl+clic = la retirer du groupe)
function choisirFenetre(f, retirer) {
  if (retirer) f.classList.toggle("active");
  else f.classList.add("active");
  zone.classList.toggle("parle", f.id === "p-conversation");   // tu écris à Néo : rien ne devient flou
  majFlou();
}

// Quand tu parles ou écris à Néo, le reste de l'écran reste net
function conversationEnCours() { zone.classList.add("parle"); }
document.getElementById("p-conversation").addEventListener("focusin", conversationEnCours);

// Un clic dans le vide (hors des fenêtres et des onglets) : les onglets se ferment, tout redevient net
zone.addEventListener("pointerdown", (e) => {
  if (e.target.closest(".fenetre, #menu, #p-radar")) return;
  for (const t of document.querySelectorAll(".tiroir.ouverte")) t.classList.remove("ouverte");
  for (const f of document.querySelectorAll(".fenetre.active")) f.classList.remove("active");
  zone.classList.remove("focus");
  majOnglets();
});

for (const f of document.querySelectorAll(".fenetre")) {
  // Fenêtre d'un onglet : elle s'ouvre toujours au milieu (la Météo n'en est une que sur téléphone)
  const ongletFixe = f.classList.contains("tiroir") && f.id !== "p-meteo";
  // On remet la fenêtre comme tu l'avais laissée (pour un onglet : seulement sa taille)
  const memo = JSON.parse(localStorage.getItem("fenetre-" + f.id) || "null");
  if (memo) {
    Object.assign(f.style, { width: memo.width, height: memo.height });
    if (!ongletFixe) {
      Object.assign(f.style, { left: memo.left, top: memo.top });
      f.classList.toggle("replie", Boolean(memo.replie) && Boolean(f.querySelector("h2")));   // (sans titre : jamais repliée)
      if (memo.ancreX) Object.assign(f.dataset, { ancreX: memo.ancreX, ancreY: memo.ancreY, droite: memo.droite, bas: memo.bas });
      else retenirAncrage(f);       // ancienne sauvegarde : on calcule son côté maintenant
      ajusterFenetre(f);            // et on la ramène dans l'écran si besoin
    }
  }

  f.addEventListener("pointerdown", (e) => {
    f.style.zIndex = ++premierPlan;                 // passe devant
    choisirFenetre(f, e.ctrlKey);
  });

  // Fenêtre sans titre (la Météo) : on la tire par n'importe quel endroit qui n'est pas un bouton, un champ, un jour...
  const sansTitre = !f.querySelector("h2");
  const titre = sansTitre ? f : f.querySelector("h2");
  const INTERACTIF = "input, textarea, select, button, a, li, label, table, .meteo-jour, .meteo-actuel, .opacite-fenetre, .fermer-fenetre";
  // Le bouton ✕ : ferme cette fenêtre seulement (visible sur les fenêtres d'onglet)
  const fermer = document.createElement("button");
  fermer.type = "button";
  fermer.className = "fermer-fenetre";
  fermer.title = "Fermer cette fenêtre (Échap)";
  fermer.textContent = "✕";
  fermer.addEventListener("pointerdown", (e) => e.stopPropagation());   // ni déplacer, ni passer devant
  fermer.addEventListener("click", () => fermerFenetre(f));
  titre.append(fermer);
  ajouterReglageOpacite(f, titre);
  titre.addEventListener("pointerdown", (e) => {
    if (sansTitre && (e.target.closest(INTERACTIF) || e.button !== 0)) return;
    // (sans titre : pas sur le coin qui sert à agrandir)
    if (sansTitre && e.clientX > f.getBoundingClientRect().right - 18 && e.clientY > f.getBoundingClientRect().bottom - 18) return;
    const depart = { x: e.clientX, y: e.clientY, left: f.offsetLeft, top: f.offsetTop };
    let bouge = false;
    titre.setPointerCapture(e.pointerId);         // on suit la souris même si elle sort du titre
    const deplacer = (ev) => {
      const dx = ev.clientX - depart.x, dy = ev.clientY - depart.y;
      if (!bouge && Math.hypot(dx, dy) < 5) return;   // un tout petit mouvement = un simple clic
      bouge = true;
      // La fenêtre reste dans l'écran
      f.style.left = Math.min(Math.max(0, depart.left + dx), zone.clientWidth - 60) + "px";
      f.style.top = Math.min(Math.max(0, depart.top + dy), zone.clientHeight - 30) + "px";
    };
    const lacher = () => {
      titre.removeEventListener("pointermove", deplacer);
      titre.removeEventListener("pointerup", lacher);
      const tiroir = f.classList.contains("tiroir");
      if (!bouge && !e.ctrlKey && !tiroir && !sansTitre) f.classList.toggle("replie");   // clic sans bouger = replier
      if (bouge) retenirAncrage(f);                                        // rangée à gauche ou à droite ?
      sauverFenetre(f);
    };
    titre.addEventListener("pointermove", deplacer);
    titre.addEventListener("pointerup", lacher);
  });

  // Quand tu tires le coin pour agrandir, on retient la nouvelle taille.
  // Fenêtre petite (moins de 220 px de haut) : on cache sa zone d'écriture
  new ResizeObserver(() => {
    if (!f.classList.contains("replie")) f.classList.toggle("petite", Boolean(f.style.height) && f.offsetHeight < 220);
    sauverFenetre(f);
  }).observe(f);
}

// Bouton ⟲ : on oublie la disposition et on recharge la page
document.getElementById("reinitialiser").addEventListener("click", () => {
  for (const f of document.querySelectorAll(".fenetre")) {
    localStorage.removeItem("fenetre-" + f.id);
    localStorage.removeItem("opacite-" + f.id);
  }
  localStorage.removeItem("radar-disposition");
  location.reload();
});

// --- Le radar (sans cadre) : on le déplace en le tirant, on change sa taille avec le coin ◢ ---
// Le lieu et les coordonnées suivent : même place, taille proportionnelle. Disposition retenue.
(() => {
  const bloc = document.getElementById("p-radar");
  if (!bloc) return;
  const LARGEUR = 210, RAPPORT = 240 / 210, MIN = 110, MAX = 520;
  const poignee = document.createElement("div");
  poignee.className = "poignee-radar";
  poignee.title = "Tirer pour agrandir ou réduire le radar";
  poignee.textContent = "◢";
  bloc.append(poignee);

  function taille(l) {
    l = Math.round(Math.max(MIN, Math.min(MAX, l)));
    bloc.style.width = l + "px";
    bloc.style.height = Math.round(l * RAPPORT) + "px";
    bloc.style.setProperty("--echelle-radar", (l / LARGEUR).toFixed(3));
  }
  function garderDansLEcran() {
    if (!bloc.style.left || !bloc.offsetWidth) return;
    bloc.style.left = Math.max(0, Math.min(bloc.offsetLeft, zone.clientWidth - bloc.offsetWidth)) + "px";
    bloc.style.top = Math.max(0, Math.min(bloc.offsetTop, zone.clientHeight - bloc.offsetHeight)) + "px";
  }
  const sauver = () => localStorage.setItem("radar-disposition", JSON.stringify(
    { left: bloc.style.left, top: bloc.style.top, largeur: bloc.offsetWidth }));
  const memo = JSON.parse(localStorage.getItem("radar-disposition") || "null");
  if (memo) {
    taille(memo.largeur || LARGEUR);
    if (memo.left) Object.assign(bloc.style, { left: memo.left, top: memo.top, bottom: "auto" });
    requestAnimationFrame(garderDansLEcran);
  }
  addEventListener("resize", garderDansLEcran);

  // Le menu de gauche s'arrête au-dessus du radar quand le radar est sous lui (sinon il prend toute la hauteur)
  const menu = document.getElementById("menu");
  function ajusterMenu() {
    if (!menu || surTelephone()) { if (menu) menu.style.maxHeight = ""; return; }
    menu.style.maxHeight = "";
    const m = menu.getBoundingClientRect(), r = bloc.getBoundingClientRect();
    const dessous = r.width && r.left < m.right && r.right > m.left && r.top > m.top;
    if (dessous) menu.style.maxHeight = Math.max(160, r.top - m.top - 12) + "px";
  }
  addEventListener("resize", ajusterMenu);
  requestAnimationFrame(ajusterMenu);

  // Glisser pour déplacer (un simple clic sur les coordonnées les copie toujours)
  bloc.addEventListener("pointerdown", (e) => {
    if (e.button !== 0 || surTelephone()) return;
    const agrandir = e.target === poignee;
    const depart = { x: e.clientX, y: e.clientY, left: bloc.offsetLeft, top: bloc.offsetTop, largeur: bloc.offsetWidth };
    let bouge = false;
    try { bloc.setPointerCapture(e.pointerId); } catch { /* (événement simulé) */ }
    const suivre = (ev) => {
      const dx = ev.clientX - depart.x, dy = ev.clientY - depart.y;
      if (!bouge && Math.hypot(dx, dy) < 5) return;
      bouge = true;
      bloc.classList.add("deplace");
      if (agrandir) {                        // le coin haut-gauche reste en place
        bloc.style.left = depart.left + "px"; bloc.style.top = depart.top + "px"; bloc.style.bottom = "auto";
        taille(depart.largeur + Math.max(dx, dy / RAPPORT));
      } else {
        bloc.style.left = Math.min(Math.max(0, depart.left + dx), zone.clientWidth - 40) + "px";
        bloc.style.top = Math.min(Math.max(0, depart.top + dy), zone.clientHeight - 40) + "px";
        bloc.style.bottom = "auto";
      }
    };
    const lacher = () => {
      bloc.removeEventListener("pointermove", suivre);
      bloc.removeEventListener("pointerup", lacher);
      bloc.removeEventListener("pointercancel", lacher);
      bloc.classList.remove("deplace");
      if (bouge) { garderDansLEcran(); sauver(); ajusterMenu(); }
    };
    bloc.addEventListener("pointermove", suivre);
    bloc.addEventListener("pointerup", lacher);
    bloc.addEventListener("pointercancel", lacher);
  });
  // (après un glissement, le « clic » sur les coordonnées ne doit pas les copier)
  let glisse = false;
  bloc.addEventListener("pointermove", (e) => { if (e.buttons) glisse = bloc.classList.contains("deplace") || glisse; });
  bloc.addEventListener("click", (e) => { if (glisse) { e.stopPropagation(); glisse = false; } }, true);
  bloc.addEventListener("pointerdown", () => { glisse = false; }, true);
})();

// Boutons A− / A+ : la taille du texte des fenêtres (de 80 % à 150 %, retenue)
let tailleTexte = Number(localStorage.getItem("taille-texte")) || 1;
function appliquerTailleTexte(ecart) {
  tailleTexte = Math.min(1.5, Math.max(0.8, Math.round((tailleTexte + ecart) * 10) / 10));
  document.documentElement.style.setProperty("--taille-texte", tailleTexte);
  localStorage.setItem("taille-texte", tailleTexte);
}
appliquerTailleTexte(0);
document.getElementById("texte-moins").addEventListener("click", () => appliquerTailleTexte(-0.1));
document.getElementById("texte-plus").addEventListener("click", () => appliquerTailleTexte(0.1));

// Bouton ◐ : l'opacité des fenêtres au premier plan (de 40 % à 100 %, 80 % au départ, retenue)
const curseurOpacite = document.getElementById("opacite-curseur");
const panneauOpacite = document.getElementById("opacite-panneau");
function appliquerOpacite(pourcent) {
  document.documentElement.style.setProperty("--opacite", pourcent / 100);
  document.getElementById("opacite-valeur").textContent = pourcent + " %";
  curseurOpacite.value = pourcent;
  localStorage.setItem("opacite", pourcent);
}
appliquerOpacite(Number(localStorage.getItem("opacite")) || 80);
curseurOpacite.addEventListener("input", () => {
  const v = Number(curseurOpacite.value);
  appliquerOpacite(v);
  // Réglage général = toutes les fenêtres : celles qui avaient leur propre réglage le reprennent
  for (const f of document.querySelectorAll(".fenetre")) if (f.classList.contains("opacite-perso")) f.oublierOpacite(v);
});
document.getElementById("opacite").addEventListener("click", () => { panneauOpacite.hidden = !panneauOpacite.hidden; });
document.addEventListener("pointerdown", (e) => {          // un clic ailleurs referme le curseur
  if (!e.target.closest(".reglage-opacite")) panneauOpacite.hidden = true;
});

// --- 8. Plein écran ---
document.getElementById("plein-ecran").addEventListener("click", () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen();
});

// --- 9. Carte de la mémoire (nouvelle fenêtre) ---
function ouvrirCarte() {
  document.body.classList.remove("menu-ouvert");   // téléphone : le menu se referme
  window.open("/memoire.html", "carte-memoire-neo", "width=1100,height=750");
}
document.getElementById("carte-memoire").addEventListener("click", ouvrirCarte);

// --- 9 bis. Néo Trading (nouvelle fenêtre) ---
document.getElementById("ouvrir-trading").addEventListener("click", () => {
  document.body.classList.remove("menu-ouvert");
  window.open("/trading.html", "neo-trading", "width=1500,height=900");
});

// --- 10. Liseuse : lire un long texte en grand, au milieu de l'écran, et écrire à côté ---
// ouvrirLiseuse(titre, texte, options)
//   options.markdown : le texte est mis en forme (titres, listes, gras… : les réponses de Néo)
//   options.cibles   : ce qu'on peut modifier depuis la liseuse (une note, un champ d'une fiche…)
//                      [{ libelle, valeur, cle, enregistrer: async (texte, poster) => nouveau texte à afficher, ou null }]
//   options.suivre   : fonction qui redonne { texte, html } à jour (la Discussion en direct)
//   options.cle      : nom du brouillon (sans cible) ; par défaut, un brouillon commun à toutes les liseuses
// Ce que tu écris est gardé tout seul (brouillon) : tu le retrouves en rouvrant, même après un redémarrage.
// Ouverture : double-clic sur un message, boutons ⤢, bouton LISEUSE de la Discussion, recherche (Ctrl+K).
const liseuse = document.createElement("div");
liseuse.id = "liseuse";
liseuse.hidden = true;
liseuse.innerHTML = `
  <div class="liseuse-cadre">
    <div class="liseuse-barre">
      <span class="liseuse-titre"></span>
      <button type="button" class="liseuse-bouton-ecrire" title="Ouvrir / fermer le cadre d'écriture">✎ ÉCRIRE</button>
      <button type="button" class="liseuse-copier" title="Copier tout le texte">COPIER</button>
      <button type="button" class="liseuse-fermer" title="Fermer (Échap)">✕</button>
    </div>
    <div class="liseuse-corps">
      <div class="liseuse-texte"></div>
      <div class="liseuse-ecriture" hidden>
        <div class="liseuse-ecriture-haut">
          <select class="liseuse-cible" title="Ce que tu modifies"></select>
          <span class="liseuse-info"></span>
        </div>
        <textarea class="liseuse-zone" spellcheck="true"></textarea>
        <div class="liseuse-actions">
          <button type="button" class="liseuse-annuler" title="Revenir au texte enregistré">ANNULER</button>
          <button type="button" class="liseuse-enregistrer" title="Enregistrer la modification (Ctrl+Entrée)">ENREGISTRER</button>
          <button type="button" class="liseuse-neo" title="Envoyer ce texte à Néo">ENVOYER À NÉO</button>
          <button type="button" class="liseuse-note" title="Garder ce texte dans une nouvelle note">EN NOTE</button>
        </div>
      </div>
    </div>
  </div>`;
document.body.append(liseuse);
const partieLiseuse = (classe) => liseuse.querySelector("." + classe);
const liseuseTexte = partieLiseuse("liseuse-texte"), ecriture = partieLiseuse("liseuse-ecriture");
const zoneEcriture = partieLiseuse("liseuse-zone"), choixCible = partieLiseuse("liseuse-cible");
const infoEcriture = partieLiseuse("liseuse-info");
let lecture = { cibles: [], suivre: null, cle: "", index: 0, brut: "" };

// --- Les brouillons, gardés dans le navigateur ---
const cleBrouillon = () => "brouillon:" + (lecture.cibles[lecture.index]?.cle || lecture.cle);
const lireBrouillon = () => localStorage.getItem(cleBrouillon());
function garderBrouillon() {
  const c = lecture.cibles[lecture.index];
  const texte = zoneEcriture.value;
  // rien à garder : vide, ou identique au texte enregistré
  if (!texte.trim() || (c && texte === c.valeur)) localStorage.removeItem(cleBrouillon());
  else localStorage.setItem(cleBrouillon(), texte);
}
const oublierBrouillon = () => localStorage.removeItem(cleBrouillon());

// Le texte lu : mis en forme (html) ou brut, en restant en bas si on y était (Discussion en direct)
function afficherTexteLiseuse(texte, html) {
  const enBas = liseuseTexte.scrollHeight - liseuseTexte.scrollTop - liseuseTexte.clientHeight < 40;
  lecture.brut = texte;
  liseuseTexte.classList.toggle("mis-en-forme", html !== undefined);
  if (html !== undefined) liseuseTexte.innerHTML = html;
  else liseuseTexte.textContent = texte;
  if (lecture.suivre && enBas) liseuseTexte.scrollTop = liseuseTexte.scrollHeight;
}

function ouvrirLiseuse(titre, texte, options = {}) {
  fermerLiseuse();
  lecture = {
    cibles: (options.cibles || []).map((c, i) => ({ cle: `${titre}#${i}`, ...c })),
    suivre: options.suivre || null,
    cle: options.cle || (options.suivre ? "discussion" : "commun"),
    index: 0, brut: "", markdown: Boolean(options.markdown),
  };
  partieLiseuse("liseuse-titre").textContent = titre;
  if (lecture.suivre) { const t = lecture.suivre(); afficherTexteLiseuse(t.texte, t.html); }
  else afficherTexteLiseuse(texte, lecture.markdown ? rendreMarkdown(texte) : undefined);
  choixCible.replaceChildren(...lecture.cibles.map((c, i) => new Option("Modifier : " + c.libelle, i)));
  choixCible.hidden = lecture.cibles.length < 2;
  partieLiseuse("liseuse-enregistrer").hidden = !lecture.cibles.length;
  partieLiseuse("liseuse-annuler").hidden = !lecture.cibles.length;
  partieLiseuse("liseuse-neo").textContent = lecture.suivre ? "ENVOYER" : "ENVOYER À NÉO";
  zoneEcriture.placeholder = lecture.cibles.length ? ""
    : lecture.suivre ? "Écris à Néo... (Ctrl+Entrée : envoyer)"
    : "Brouillon : écris ici (il est gardé tout seul), puis envoie-le à Néo ou garde-le en note.";
  remplirZone();
  liseuse.hidden = false;
  liseuseTexte.scrollTop = lecture.suivre ? liseuseTexte.scrollHeight : 0;
  // Le cadre d'écriture : ouvert pour la Discussion ou s'il y a un brouillon, sinon comme tu l'as laissé
  montrerEcriture(Boolean(lecture.suivre || lireBrouillon() || localStorage.getItem("liseuse-ecrire")));
}

// Le cadre d'écriture reçoit le brouillon s'il y en a un, sinon le texte de ce qu'on modifie
function remplirZone() {
  const c = lecture.cibles[lecture.index];
  const brouillon = lireBrouillon();
  zoneEcriture.value = brouillon ?? (c ? c.valeur : "");
  if (brouillon !== null && c) infoEcriture.textContent = "Brouillon récupéré : pas encore enregistré";
  else if (brouillon !== null) infoEcriture.textContent = "Brouillon récupéré";
  else infoEcriture.textContent = c && lecture.cibles.length === 1 ? "Modifier : " + c.libelle : "";
}

function montrerEcriture(oui) {
  ecriture.hidden = !oui;
  liseuse.classList.toggle("avec-ecriture", oui);
  partieLiseuse("liseuse-bouton-ecrire").classList.toggle("choisi", oui);
  if (oui) zoneEcriture.focus();
}

// Fermer : ce qui est écrit reste dans le brouillon, rien n'est perdu
function fermerLiseuse() {
  if (liseuse.hidden) return;
  garderBrouillon();
  liseuse.hidden = true;
  lecture.suivre = null;
}

// Envoie au serveur ; en cas de refus, le message s'affiche au-dessus du cadre d'écriture
async function posterLiseuse(adresse, donnees) {
  const reponse = await fetch(adresse, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(donnees),
  });
  if (reponse.ok) return true;
  const details = await reponse.json().catch(() => ({}));
  infoEcriture.textContent = "⚠ " + (details.erreur || "Erreur " + reponse.status);
  return false;
}

async function enregistrerLiseuse() {
  const c = lecture.cibles[lecture.index];
  if (!c) return;
  const texte = zoneEcriture.value.trim();
  const nouveau = await c.enregistrer(texte, posterLiseuse);
  if (nouveau === null || nouveau === undefined) return;
  c.valeur = texte;
  zoneEcriture.value = texte;
  oublierBrouillon();
  afficherTexteLiseuse(nouveau, lecture.markdown ? rendreMarkdown(nouveau) : undefined);
  infoEcriture.textContent = "Enregistré ✓";
}

// Brouillon envoyé (à Néo ou en note) : on vide le cadre, sauf si on modifiait une note ou une fiche
function brouillonEnvoye(message) {
  if (!lecture.cibles.length) { zoneEcriture.value = ""; oublierBrouillon(); }
  infoEcriture.textContent = message;
  zoneEcriture.focus();
}
async function envoyerANeo() {
  const texte = zoneEcriture.value.trim();
  if (!texte || !confirmerLongTexte(texte)) return;
  if (await posterLiseuse("/message", { texte })) brouillonEnvoye("Envoyé à Néo ✓");
}
async function garderEnNote() {
  const texte = zoneEcriture.value.trim();
  if (texte && await posterLiseuse("/notes", { texte })) brouillonEnvoye("Note créée ✓");
}

partieLiseuse("liseuse-enregistrer").addEventListener("click", enregistrerLiseuse);
partieLiseuse("liseuse-annuler").addEventListener("click", () => {
  const c = lecture.cibles[lecture.index];
  if (!c || (zoneEcriture.value !== c.valeur && !confirm("Revenir au texte enregistré (tes changements seront perdus) ?"))) return;
  oublierBrouillon();
  remplirZone();
});
partieLiseuse("liseuse-neo").addEventListener("click", envoyerANeo);
partieLiseuse("liseuse-note").addEventListener("click", garderEnNote);
partieLiseuse("liseuse-bouton-ecrire").addEventListener("click", () => {
  const oui = ecriture.hidden;
  localStorage.setItem("liseuse-ecrire", oui ? "1" : "");
  montrerEcriture(oui);
});
choixCible.addEventListener("change", () => {
  garderBrouillon();                 // le texte du champ précédent reste dans son brouillon
  lecture.index = Number(choixCible.value);
  remplirZone();
});
let minuterieBrouillon = 0;
zoneEcriture.addEventListener("input", () => {
  clearTimeout(minuterieBrouillon);
  minuterieBrouillon = setTimeout(garderBrouillon, 400);   // gardé dès que tu t'arrêtes d'écrire
  if (lecture.cibles.length) infoEcriture.textContent = "Pas encore enregistré (brouillon gardé)";
});
zoneEcriture.addEventListener("keydown", (e) => {   // Ctrl+Entrée : enregistrer (ou envoyer, dans la Discussion)
  if (e.key !== "Enter" || !(e.ctrlKey || e.metaKey)) return;
  e.preventDefault();
  if (lecture.cibles.length) enregistrerLiseuse();
  else if (lecture.suivre) envoyerANeo();
});
addEventListener("beforeunload", () => { if (!liseuse.hidden) garderBrouillon(); });

liseuse.addEventListener("click", (e) => { if (e.target === liseuse) fermerLiseuse(); });
partieLiseuse("liseuse-fermer").addEventListener("click", fermerLiseuse);
partieLiseuse("liseuse-copier").addEventListener("click", async (e) => {
  await navigator.clipboard.writeText(lecture.brut);
  e.target.textContent = "COPIÉ ✓";
  setTimeout(() => { e.target.textContent = "COPIER"; }, 1500);
});
addEventListener("keydown", (e) => {          // Échap ferme d'abord la liseuse (avant les fenêtres)
  if (e.key === "Escape" && !liseuse.hidden) { e.stopImmediatePropagation(); fermerLiseuse(); }
}, true);
document.addEventListener("dblclick", (e) => {
  const bulle = e.target.closest(".bulle");
  if (!bulle || e.target.closest("#liseuse")) return;
  window.getSelection()?.removeAllRanges();   // le double-clic ne laisse pas un mot sélectionné
  const neo = bulle.classList.contains("neo");
  ouvrirLiseuse(bulle.classList.contains("toi") ? "Toi" : neo ? "Néo" : "Message", texteBulle(bulle), { markdown: neo });
});

// --- Mode liseuse de la Discussion : toute la conversation en grand, mise à jour en direct, et on écrit à Néo à côté ---
const filConversation = document.getElementById("conversation");
function contenuConversation() {
  const bulles = [...filConversation.querySelectorAll(".bulle")];
  const texte = bulles.map((b) =>
    (b.classList.contains("toi") ? "TOI ›\n" : b.classList.contains("neo") ? "NÉO ›\n" : "· ") + texteBulle(b),
  ).join("\n\n");
  const html = bulles.map((b) => {
    const qui = b.classList.contains("toi") ? "toi" : b.classList.contains("neo") ? "neo" : "systeme";
    const corps = qui === "neo" ? rendreMarkdown(texteBulle(b)) : "<p>" + echapperHtml(texteBulle(b)).replace(/\n/g, "<br>") + "</p>";
    const entete = qui === "toi" ? "TOI ›" : qui === "neo" ? "NÉO ›" : "";
    return `<section class="liseuse-message ${qui}">${entete ? `<div class="liseuse-qui">${entete}</div>` : ""}${corps}</section>`;
  }).join("");
  return { texte, html };
}
document.getElementById("conv-liseuse").addEventListener("click", () =>
  ouvrirLiseuse("Discussion avec Néo", "", { suivre: contenuConversation }));
let majDiscussionPrevue = 0;
new MutationObserver(() => {
  if (liseuse.hidden || !lecture.suivre || majDiscussionPrevue) return;
  majDiscussionPrevue = requestAnimationFrame(() => {      // au plus une mise à jour par image
    majDiscussionPrevue = 0;
    if (!liseuse.hidden && lecture.suivre) { const t = lecture.suivre(); afficherTexteLiseuse(t.texte, t.html); }
  });
}).observe(filConversation, { childList: true, subtree: true, characterData: true });

// Un petit bouton ⤢ « Lire en grand » pour les cartes (fiches, agents, discussions…).
// texte peut être une fonction : il est alors calculé au moment du clic. options : voir ouvrirLiseuse.
function boutonLiseuse(titre, texte, classe = "", options = {}) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "fiches-bouton bouton-liseuse " + classe;
  b.textContent = "⤢";
  b.title = "Lire en grand (et écrire à côté)";
  b.addEventListener("click", (e) => {
    e.stopPropagation();   // ne déclenche pas le clic de la carte (ouvrir, activer…)
    ouvrirLiseuse(titre, typeof texte === "function" ? texte() : texte,
                  typeof options === "function" ? options() : options);
  });
  return b;
}

// --- 11. Recherche globale (Ctrl+K, ou « Rechercher » dans le menu) : notes, souvenirs, fiches, discussions ---
const recherche = document.createElement("div");
recherche.id = "recherche-globale";
recherche.hidden = true;
recherche.innerHTML = `
  <div class="recherche-cadre">
    <input class="recherche-champ" type="search" placeholder="Chercher dans les notes, souvenirs, fiches, discussions...">
    <div class="recherche-info">Écris au moins 2 lettres · ↑ ↓ pour choisir · Entrée pour ouvrir · Échap pour fermer</div>
    <div class="recherche-resultats"></div>
  </div>`;
document.body.append(recherche);
const champRecherche = recherche.querySelector(".recherche-champ");
const resultatsRecherche = recherche.querySelector(".recherche-resultats");
const infoRecherche = recherche.querySelector(".recherche-info");
let trouves = [], choisi = 0, numeroRecherche = 0;
const ETIQUETTES = { note: "NOTE", souvenir: "SOUVENIR", fiche: "FICHE", discussion: "DISCUSSION" };

function ouvrirRecherche() {
  recherche.hidden = false;
  champRecherche.select();
  champRecherche.focus();
}
const fermerRecherche = () => { recherche.hidden = true; };

let minuterieRecherche = 0;
champRecherche.addEventListener("input", () => {
  clearTimeout(minuterieRecherche);
  minuterieRecherche = setTimeout(lancerRecherche, 200);    // on attend que tu t'arrêtes de taper
});
async function lancerRecherche() {
  const q = champRecherche.value.trim();
  const numero = ++numeroRecherche;
  if (q.length < 2) { trouves = []; afficherResultats(); return; }
  const reponse = await fetch("/recherche?q=" + encodeURIComponent(q));
  if (numero !== numeroRecherche) return;                   // une recherche plus récente est partie
  trouves = reponse.ok ? await reponse.json() : [];
  choisi = 0;
  afficherResultats();
  infoRecherche.textContent = trouves.length ? `${trouves.length} résultat(s)` : "Rien trouvé.";
}

function afficherResultats() {
  resultatsRecherche.replaceChildren(...trouves.map((r, i) => {
    const ligne = document.createElement("button");
    ligne.type = "button";
    ligne.className = "recherche-resultat" + (i === choisi ? " choisi" : "");
    const etiquette = document.createElement("span");
    etiquette.className = "recherche-type " + r.type;
    etiquette.textContent = ETIQUETTES[r.type] || r.type;
    const titre = document.createElement("span");
    titre.className = "recherche-titre";
    titre.textContent = r.titre;
    const extrait = document.createElement("span");
    extrait.className = "recherche-extrait";
    extrait.textContent = r.extrait;
    ligne.append(etiquette, titre, extrait);
    ligne.addEventListener("click", () => ouvrirResultat(r));
    ligne.addEventListener("mousemove", () => { if (choisi !== i) { choisi = i; marquerChoisi(); } });
    return ligne;
  }));
}
function marquerChoisi() {
  [...resultatsRecherche.children].forEach((l, i) => l.classList.toggle("choisi", i === choisi));
  resultatsRecherche.children[choisi]?.scrollIntoView({ block: "nearest" });
}

champRecherche.addEventListener("keydown", (e) => {
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    if (!trouves.length) return;
    choisi = (choisi + (e.key === "ArrowDown" ? 1 : -1) + trouves.length) % trouves.length;
    marquerChoisi();
  } else if (e.key === "Enter" && trouves[choisi]) {
    e.preventDefault();
    ouvrirResultat(trouves[choisi]);
  }
});

// Un résultat s'ouvre dans la liseuse, avec de quoi le modifier à côté quand c'est possible
async function ouvrirResultat(r) {
  fermerRecherche();
  if (r.type === "note") {
    ouvrirLiseuse("Note", r.texte, { cibles: [{
      libelle: "la note", valeur: r.texte, cle: "note-" + r.id,
      enregistrer: async (t, poster) => (t && await poster(`/notes/${r.id}`, { texte: t }) ? t : null),
    }] });
  } else if (r.type === "souvenir") {
    ouvrirLiseuse(r.titre, r.texte, { cibles: [{
      libelle: "le souvenir", valeur: r.texte, cle: "souvenir-" + r.id,
      enregistrer: async (t, poster) => (t && await poster(`/souvenirs/${r.id}`, { texte: t }) ? t : null),
    }] });
  } else if (r.type === "fiche") {
    let texte = r.texte;
    ouvrirLiseuse(r.titre, texte, { cibles: r.longs.map((champ) => ({
      libelle: champ.libelle, valeur: champ.valeur || "", cle: `fiche-${r.id}-${champ.cle}`,
      enregistrer: async (t, poster) => {
        if (!await poster(`/fiches/${r.section}/${r.categorie}/${r.id}`, { [champ.cle]: t })) return null;
        // le texte lu : on remplace l'ancien contenu du champ par le nouveau
        const ancien = `${champ.libelle} : ${champ.valeur || ""}`;
        texte = texte.includes(ancien) && champ.valeur ? texte.replace(ancien, `${champ.libelle} : ${t}`) : texte + `\n${champ.libelle} : ${t}`;
        champ.valeur = t;
        return texte;
      },
    })) });
  } else if (r.type === "discussion") {
    const reponse = await fetch(`/discussions/${r.id}`);
    if (!reponse.ok) return;
    ouvrirDiscussionLiseuse(await reponse.json());
  }
}

// Une discussion rangée, en entier dans la liseuse (les réponses de Néo mises en forme)
function ouvrirDiscussionLiseuse(d) {
  const messages = d.messages.filter((m) => typeof m.content === "string");
  const texte = messages.map((m) => (m.role === "user" ? "TOI ›\n" : "NÉO ›\n") + m.content).join("\n\n");
  const html = messages.map((m) => {
    const qui = m.role === "user" ? "toi" : "neo";
    const corps = qui === "neo" ? rendreMarkdown(m.content) : "<p>" + echapperHtml(m.content).replace(/\n/g, "<br>") + "</p>";
    return `<section class="liseuse-message ${qui}"><div class="liseuse-qui">${qui === "toi" ? "TOI ›" : "NÉO ›"}</div>${corps}</section>`;
  }).join("");
  ouvrirLiseuse(d.titre, texte, { cle: "discussion-" + d.id });
  afficherTexteLiseuse(texte, html);
}

recherche.addEventListener("click", (e) => { if (e.target === recherche) fermerRecherche(); });
addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {   // Ctrl+K : ouvrir la recherche, où que tu sois
    e.preventDefault();
    fermerLiseuse();
    ouvrirRecherche();
  } else if (e.key === "Escape" && !recherche.hidden) {
    e.stopImmediatePropagation();
    fermerRecherche();
  }
}, true);
document.getElementById("ouvrir-recherche").addEventListener("click", () => {
  document.body.classList.remove("menu-ouvert");   // téléphone : le menu se referme
  ouvrirRecherche();
});
