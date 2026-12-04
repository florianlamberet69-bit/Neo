// La carte de la mémoire : Néo au centre, ses rubriques autour, et les souvenirs de chaque rubrique
const toile = document.getElementById("carte");
const ctx = toile.getContext("2d");
const info = document.getElementById("bulle-info");
const compteur = document.getElementById("compteur");
const TOUR = Math.PI * 2;   // un tour complet de cercle

// Couleurs des souvenirs selon leur origine : chaudes pour toi, froides pour Néo
const TEINTES = { florian: [0, 60], neo: [170, 290] };
const ORIGINE_TEXTE = { florian: "Tu me l'as confié · ", neo: "Retenu par Néo · ", inconnue: "" };

let rubriques = [];           // { nom, couleur, angle, progres, ouverture, souvenirs: [...] }
const ouvertes = new Set();   // les rubriques dépliées
let survole = null;           // la rubrique ou le souvenir sous la souris
let temps = 0;
let apparition = 0;           // de 0 à 1 : les rubriques jaillissent du centre à l'ouverture
let premierChargement = true;
const ondesChoc = [];         // les anneaux qui partent d'une rubrique quand tu cliques
const etincelles = [];        // la gerbe d'étincelles d'un nouveau souvenir

// Le ciel étoilé (positions entre 0 et 1, multipliées par la taille de la fenêtre)
const etoiles = Array.from({ length: 160 }, () => ({
  x: Math.random(), y: Math.random(), r: Math.random() * 1.2 + 0.3,
  phase: Math.random() * TOUR, profondeur: Math.random(),
}));

// Effet "rebond" : l'animation dépasse un peu sa cible, puis revient
const rebond = (t) => 1 + 2.7 * Math.pow(t - 1, 3) + 1.7 * Math.pow(t - 1, 2);

function couleurSouvenir(origine, rang, total) {
  const plage = TEINTES[origine];
  if (!plage) return "hsl(0, 0%, 82%)";                  // blanc = "Avant"
  return `hsl(${Math.round(plage[0] + (plage[1] - plage[0]) * rang / Math.max(total - 1, 1))}, 100%, 62%)`;
}

async function charger() {
  const liste = await (await fetch("/souvenirs")).json();
  compteur.textContent = String(liste.length).padStart(2, "0") + " SOUVENIRS";
  const dejaVus = new Set(rubriques.flatMap((r) => r.souvenirs.map((s) => s.texte)));
  const total = {}, rang = {};
  for (const s of liste) total[s.origine] = (total[s.origine] || 0) + 1;
  // On range les souvenirs par rubrique
  const parRubrique = new Map();
  for (const s of liste) {
    rang[s.origine] = (rang[s.origine] ?? -1) + 1;
    const nom = s.rubrique || "non classé";
    if (!parRubrique.has(nom)) parRubrique.set(nom, []);
    parRubrique.get(nom).push({
      texte: s.texte, origine: s.origine,
      couleur: couleurSouvenir(s.origine, rang[s.origine], total[s.origine]),
      nouveau: !premierChargement && !dejaVus.has(s.texte) ? temps : null,   // arrivé à l'instant ?
    });
  }
  const noms = [...parRubrique.keys()].sort((a, b) => a.localeCompare(b, "fr"));
  const avant = new Map(rubriques.map((r) => [r.nom, r]));
  rubriques = noms.map((nom, i) => ({
    nom,
    couleur: `hsl(${Math.round(360 * i / noms.length)}, 90%, 65%)`,   // une couleur par rubrique
    angle: 2 * Math.PI * i / noms.length,
    progres: avant.get(nom)?.progres ?? 0,          // 0 = fermée, 1 = dépliée
    souvenirs: parRubrique.get(nom),
  }));
  // Un nouveau souvenir : sa rubrique s'ouvre toute seule pour te le montrer
  for (const r of rubriques) if (r.souvenirs.some((s) => s.nouveau !== null)) ouvertes.add(r.nom);
  premierChargement = false;
}

function redimensionner() {
  toile.width = toile.clientWidth;
  toile.height = toile.clientHeight;
}

// --- Petits outils de dessin ---

function cercle(x, y, rayon) {
  ctx.beginPath(); ctx.arc(x, y, rayon, 0, TOUR);
}

// Plusieurs fibres ondulantes entre deux points, avec des impulsions qui glissent le long
function fibres(x1, y1, x2, y2, couleur, opacite, nombre, amplitude) {
  const angle = Math.atan2(y2 - y1, x2 - x1);
  let mx0 = 0, my0 = 0;   // la courbe de la 1re fibre, suivie par les impulsions
  ctx.strokeStyle = couleur;
  for (let f = 0; f < nombre; f++) {
    const ondulation = Math.sin(temps * 2 + f * 1.7 + x2 * 0.01) * amplitude;
    const mx = (x1 + x2) / 2 + Math.cos(angle + Math.PI / 2) * ondulation;
    const my = (y1 + y2) / 2 + Math.sin(angle + Math.PI / 2) * ondulation;
    if (f === 0) { mx0 = mx; my0 = my; }
    ctx.globalAlpha = opacite;
    ctx.lineWidth = f === 0 ? 1.6 : 0.7;
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.quadraticCurveTo(mx, my, x2, y2); ctx.stroke();
  }
  // 3 impulsions lumineuses qui suivent la courbe
  ctx.fillStyle = couleur;
  for (let k = 0; k < 3; k++) {
    const t = (temps * 0.5 + k / 3 + x2 * 0.001) % 1;
    const u = 1 - t;
    ctx.globalAlpha = opacite * Math.sin(t * Math.PI);   // apparaît puis s'efface
    cercle(u * u * x1 + 2 * u * t * mx0 + t * t * x2,     // un point sur la courbe
           u * u * y1 + 2 * u * t * my0 + t * t * y2, 2.2);
    ctx.fill();
  }
}

function point(x, y, rayon, couleur, lueur) {
  ctx.fillStyle = couleur;
  ctx.shadowColor = couleur;
  ctx.shadowBlur = lueur;
  cercle(x, y, rayon); ctx.fill();
  ctx.shadowBlur = 0;
}

// Anneau en pointillés qui tourne (survol)
function anneauTournant(x, y, rayon, couleur) {
  ctx.globalAlpha = 0.9;
  ctx.strokeStyle = couleur;
  ctx.lineWidth = 1.2;
  ctx.setLineDash([4, 5]);
  ctx.lineDashOffset = -temps * 60;
  cercle(x, y, rayon); ctx.stroke();
  ctx.setLineDash([]);
}

function etiquette(texte, x, y, angle, couleur, police) {
  const aDroite = Math.cos(angle) >= 0;
  ctx.fillStyle = couleur;
  ctx.font = police;
  ctx.textAlign = aDroite ? "left" : "right";
  ctx.fillText(texte, x + (aDroite ? 14 : -14), y + 4);
}

function lancerEtincelles(x, y, couleur) {
  for (let i = 0; i < 24; i++) {
    const a = Math.random() * TOUR, v = Math.random() * 3 + 1;
    etincelles.push({ x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, vie: 1, couleur });
  }
}

function dessinerEtoiles(l, h) {
  ctx.fillStyle = "#c9f6ff";
  for (const e of etoiles) {
    const x = ((e.x + temps * 0.003 * (0.3 + e.profondeur)) % 1) * l;   // les proches vont plus vite
    ctx.globalAlpha = (0.2 + 0.5 * Math.abs(Math.sin(temps * 1.5 + e.phase))) * (0.4 + e.profondeur * 0.6);
    cercle(x, e.y * h, e.r); ctx.fill();
  }
}

// --- Le dessin, recommencé à chaque image ---

function dessiner() {
  temps += 0.01;
  apparition = Math.min(1, apparition + 0.012);
  const l = toile.width, h = toile.height, cx = l / 2, cy = h / 2;
  const rayon = Math.min(l, h) / 2 * 0.85;
  ctx.clearRect(0, 0, l, h);
  ctx.globalCompositeOperation = "source-over";
  dessinerEtoiles(l, h);
  ctx.globalCompositeOperation = "lighter";   // les couleurs s'additionnent = effet lumineux

  // Les ondes qui partent du cœur de Néo
  ctx.strokeStyle = "#00e5ff";
  ctx.lineWidth = 1.5;
  for (let k = 0; k < 2; k++) {
    const p = (temps * 0.35 + k * 0.5) % 1;
    ctx.globalAlpha = (1 - p) * 0.25;
    cercle(cx, cy, 50 + p * rayon); ctx.stroke();
  }

  // 1. Positions : les rubriques en cercle, leurs souvenirs en éventail vers l'extérieur
  rubriques.forEach((r, i) => {
    const cible = ouvertes.has(r.nom) ? 1 : 0;
    r.progres += Math.sign(cible - r.progres) * Math.min(0.04, Math.abs(cible - r.progres));
    r.ouverture = cible ? rebond(r.progres) : r.progres;   // rebond quand elle s'ouvre
    r.a = r.angle + temps * 0.05;                           // lente rotation
    const d = rayon * 0.42 * rebond(apparition) + Math.sin(temps * 1.3 + i) * 4;   // jaillit puis flotte
    r.x = cx + Math.cos(r.a) * d;
    r.y = cy + Math.sin(r.a) * d;
    const k = r.souvenirs.length;
    const ecart = Math.min(0.4, 2.4 / k);
    r.souvenirs.forEach((s, j) => {
      s.a = r.a + (j - (k - 1) / 2) * ecart;
      const ds = rayon * (0.34 + 0.08 * (j % 2)) * r.ouverture + Math.sin(temps * 1.7 + j * 1.3) * 4;
      s.x = r.x + Math.cos(s.a) * ds;
      s.y = r.y + Math.sin(s.a) * ds;
    });
  });

  // 2. Les fibres du centre vers chaque rubrique
  for (const r of rubriques) {
    fibres(cx, cy, r.x, r.y, r.couleur, (survole === r ? 0.9 : 0.35) * apparition, 4, 30);
  }

  // 3. Les souvenirs des rubriques ouvertes
  for (const r of rubriques) {
    if (r.progres < 0.02) continue;
    const visible = Math.min(1, r.progres);
    for (const s of r.souvenirs) {
      fibres(r.x, r.y, s.x, s.y, s.couleur, (survole === s ? 0.9 : 0.35) * visible, 3, 16);
      ctx.globalAlpha = visible;
      point(s.x, s.y, survole === s ? 7 : 4.5, s.couleur, survole === s ? 20 : 10);
      if (survole === s) anneauTournant(s.x, s.y, 13, s.couleur);
      // Un souvenir tout neuf : un anneau lumineux et une gerbe d'étincelles
      if (s.nouveau !== null && temps - s.nouveau < 2) {
        const age = (temps - s.nouveau) / 2;
        ctx.globalAlpha = 1 - age;
        ctx.strokeStyle = s.couleur;
        ctx.lineWidth = 2;
        cercle(s.x, s.y, 6 + age * 40); ctx.stroke();
        if (!s.etincelles && r.progres > 0.9) { s.etincelles = true; lancerEtincelles(s.x, s.y, s.couleur); }
      }
      if (r.progres > 0.5) {
        ctx.globalAlpha = visible * 0.85;
        const texte = s.texte.length > 28 ? s.texte.slice(0, 28) + "…" : s.texte;
        etiquette(texte, s.x, s.y, s.a, s.couleur, "12px Bahnschrift, Segoe UI, sans-serif");
      }
    }
  }

  // 4. Les rubriques : halo qui pulse, satellites, gros point et nom
  rubriques.forEach((r, i) => {
    const pulsation = (temps * 0.8 + i * 0.37) % 1;
    ctx.globalAlpha = (1 - pulsation) * 0.6 * apparition;
    ctx.strokeStyle = r.couleur;
    ctx.lineWidth = 1;
    cercle(r.x, r.y, 10 + pulsation * 16); ctx.stroke();
    // Les satellites : un par souvenir (8 max), visibles quand la rubrique est fermée
    const nb = Math.min(r.souvenirs.length, 8);
    ctx.fillStyle = r.couleur;
    for (let k = 0; k < nb; k++) {
      const a = temps * 1.5 + k * TOUR / nb;
      ctx.globalAlpha = (1 - Math.min(1, r.progres)) * apparition * 0.8;
      cercle(r.x + Math.cos(a) * 20, r.y + Math.sin(a) * 20, 1.6); ctx.fill();
    }
    ctx.globalAlpha = apparition;
    point(r.x, r.y, survole === r ? 12 : 9, r.couleur, 18);
    if (survole === r) anneauTournant(r.x, r.y, 19, r.couleur);
    ctx.globalAlpha = apparition;
    etiquette(`${r.nom.toUpperCase()} (${r.souvenirs.length})`, r.x, r.y, r.a, r.couleur,
              "bold 13px Bahnschrift, Segoe UI, sans-serif");
  });

  // 5. Les ondes de choc (clic sur une rubrique)
  for (let i = ondesChoc.length - 1; i >= 0; i--) {
    const o = ondesChoc[i], age = temps - o.debut;
    if (age > 0.6) { ondesChoc.splice(i, 1); continue; }
    ctx.globalAlpha = 1 - age / 0.6;
    ctx.strokeStyle = o.couleur;
    ctx.lineWidth = 2;
    cercle(o.x, o.y, 10 + age * 250); ctx.stroke();
  }

  // 6. Les étincelles : elles ralentissent et s'éteignent
  for (let i = etincelles.length - 1; i >= 0; i--) {
    const e = etincelles[i];
    e.x += e.vx; e.y += e.vy; e.vx *= 0.96; e.vy *= 0.96; e.vie -= 0.015;
    if (e.vie <= 0) { etincelles.splice(i, 1); continue; }
    ctx.globalAlpha = e.vie;
    ctx.fillStyle = e.couleur;
    cercle(e.x, e.y, 1.8); ctx.fill();
  }

  // 7. Le cœur de Néo : 3 anneaux qui tournent en sens opposés, et le halo
  ctx.globalCompositeOperation = "source-over";
  ctx.strokeStyle = "#00e5ff";
  ctx.lineWidth = 1.5;
  for (let i = 0; i < 3; i++) {
    ctx.globalAlpha = 0.5 - i * 0.12;
    ctx.setLineDash([8 + i * 6, 10 + i * 4]);
    ctx.lineDashOffset = temps * (i % 2 ? -40 : 40) * (i + 1);
    cercle(cx, cy, 58 + i * 12); ctx.stroke();
  }
  ctx.setLineDash([]);
  ctx.globalAlpha = 1;
  const halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, 46);
  halo.addColorStop(0, "#ffffff");
  halo.addColorStop(0.3, "#00e5ff");
  halo.addColorStop(1, "rgba(0, 229, 255, 0)");
  ctx.fillStyle = halo;
  cercle(cx, cy, 46 + Math.sin(temps * 3) * 3); ctx.fill();
  ctx.fillStyle = "#010409";
  ctx.font = "bold 13px Bahnschrift, Segoe UI, sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("NÉO", cx, cy + 5);
  if (!rubriques.length) {
    ctx.fillStyle = "#c9f6ff";
    ctx.fillText("Aucun souvenir pour l'instant", cx, cy + 100);
  }
  requestAnimationFrame(dessiner);
}

// Qu'y a-t-il sous la souris ? (d'abord les souvenirs visibles, puis les rubriques)
function trouver(x, y) {
  for (const r of rubriques) {
    if (r.progres < 0.5) continue;
    const s = r.souvenirs.find((s) => Math.hypot(s.x - x, s.y - y) < 12);
    if (s) return s;
  }
  return rubriques.find((r) => Math.hypot(r.x - x, r.y - y) < 16) || null;
}

toile.addEventListener("mousemove", (e) => {
  survole = trouver(e.offsetX, e.offsetY);
  toile.style.cursor = survole ? "pointer" : "default";
  if (!survole) { info.classList.remove("visible"); return; }
  if (survole.souvenirs) {   // c'est une rubrique
    const n = survole.souvenirs.length;
    info.textContent = `${survole.nom} · ${n} souvenir${n > 1 ? "s" : ""} · clic pour `
                     + (ouvertes.has(survole.nom) ? "refermer" : "ouvrir");
  } else {
    info.textContent = (ORIGINE_TEXTE[survole.origine] || "") + survole.texte;   // affiché comme du texte (sécurité)
  }
  info.style.borderColor = survole.couleur;
  info.style.left = e.clientX + 16 + "px";
  info.style.top = e.clientY + 16 + "px";
  info.classList.add("visible");
});

// Un clic sur une rubrique l'ouvre ou la referme, avec une onde de choc
toile.addEventListener("click", () => {
  if (!survole?.souvenirs) return;
  if (ouvertes.has(survole.nom)) ouvertes.delete(survole.nom);
  else ouvertes.add(survole.nom);
  ondesChoc.push({ x: survole.x, y: survole.y, debut: temps, couleur: survole.couleur });
});

// Mise à jour en direct quand Néo retient, oublie ou range quelque chose
new EventSource("/flux").onmessage = (e) => {
  const a = JSON.parse(e.data);
  if (["souvenir_ajoute", "souvenir_oublie", "souvenir_classe"].includes(a.type)) charger();
};

addEventListener("resize", redimensionner);
redimensionner();
charger();
dessiner();
