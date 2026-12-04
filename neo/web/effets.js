// Effets visuels de l'interface : purement décoratifs, rien ici ne parle à Python
const calme = matchMedia("(prefers-reduced-motion: reduce)").matches;   // Windows demande moins d'animations ?
const noyauVisuel = document.getElementById("noyau");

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

// --- 2. Particules reliées en réseau ---
const toile = document.getElementById("particules");
const ctx = toile.getContext("2d");
let points = [];

function creerParticules() {
  toile.width = innerWidth;
  toile.height = innerHeight;
  points = Array.from({ length: 140 }, () => ({
    x: Math.random() * toile.width, y: Math.random() * toile.height,
    vx: (Math.random() - 0.5) * 0.3, vy: (Math.random() - 0.5) * 0.3,   // vitesse lente
    r: Math.random() * 1.6 + 0.4,                                        // taille
  }));
}

function dessinerParticules() {
  ctx.clearRect(0, 0, toile.width, toile.height);
  for (const p of points) {
    // Le point avance ; s'il sort d'un côté, il revient de l'autre
    p.x = (p.x + p.vx + toile.width) % toile.width;
    p.y = (p.y + p.vy + toile.height) % toile.height;
    ctx.beginPath();
    ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(255, 198, 92, 0.5)";                          // points dorés
    ctx.fill();
  }
  // Un trait entre deux points proches (plus ils sont près, plus il est visible)
  for (let i = 0; i < points.length; i++) {
    for (let j = i + 1; j < points.length; j++) {
      const d = Math.hypot(points[i].x - points[j].x, points[i].y - points[j].y);
      if (d < 110) {
        ctx.strokeStyle = `rgba(255, 198, 92, ${0.15 * (1 - d / 110)})`;  // traits dorés
        ctx.beginPath();
        ctx.moveTo(points[i].x, points[i].y);
        ctx.lineTo(points[j].x, points[j].y);
        ctx.stroke();
      }
    }
  }
  requestAnimationFrame(dessinerParticules);   // on redessine à chaque image (~60 fois/seconde)
}

creerParticules();
addEventListener("resize", creerParticules);
if (!calme) dessinerParticules();

// --- 3. Onde sonore sous le noyau ---
const onde = document.getElementById("onde");
const octx = onde.getContext("2d");
const AMPLEUR = { veille: 3, ecoute: 8, reflexion: 5, parole: 20, calibrage: 5 };
let ampleur = 3, t = 0;

function dessinerOnde() {
  const etatActuel = noyauVisuel.className;
  ampleur += ((AMPLEUR[etatActuel] ?? 3) - ampleur) * 0.08;   // change en douceur, pas d'un coup
  t += etatActuel === "reflexion" ? 0.25 : 0.08;              // plus rapide quand il réfléchit
  const l = onde.width, h = onde.height;
  octx.clearRect(0, 0, l, h);
  octx.strokeStyle = etatActuel === "parole" ? "#ffc65c" : "#00e5ff";
  octx.shadowColor = octx.strokeStyle;
  octx.shadowBlur = 8;
  for (let couche = 0; couche < 3; couche++) {                // 3 vagues superposées
    octx.globalAlpha = 1 - couche * 0.3;
    octx.beginPath();
    for (let x = 0; x <= l; x += 4) {
      const bord = Math.sin(Math.PI * x / l);                 // la vague s'aplatit sur les côtés
      const variation = 0.6 + 0.4 * Math.sin(t * 3.1 + couche);
      const y = h / 2 + Math.sin(x * 0.04 + t + couche * 2) * ampleur * bord * variation;
      if (x === 0) octx.moveTo(x, y); else octx.lineTo(x, y);
    }
    octx.stroke();
  }
  octx.globalAlpha = 1;
  requestAnimationFrame(dessinerOnde);
}
if (!calme) dessinerOnde();

// --- 4. Radar ---
const radar = document.getElementById("radar");

// Fait apparaître un point sur le radar (doré = une recherche web)
function pointRadar(important = false) {
  const angle = Math.random() * 2 * Math.PI;
  const distance = Math.random() * 42;          // en % du rayon, pour rester dans le cercle
  const point = document.createElement("div");
  point.className = important ? "point or" : "point";
  point.style.left = 50 + distance * Math.cos(angle) + "%";
  point.style.top = 50 + distance * Math.sin(angle) + "%";
  radar.appendChild(point);
  setTimeout(() => point.remove(), 3000);       // il s'efface après 3 secondes
}
setInterval(pointRadar, 2500);                  // un petit point "d'ambiance" toutes les 2,5 s

// --- 7. Fenêtres : déplacer, replier, agrandir (et retenir ta disposition) ---
const zone = document.querySelector("main");
let premierPlan = 10;

function sauverFenetre(f) {
  localStorage.setItem("fenetre-" + f.id, JSON.stringify({
    left: f.style.left, top: f.style.top, width: f.style.width, height: f.style.height,
    replie: f.classList.contains("replie"),
  }));
}

for (const f of document.querySelectorAll(".fenetre")) {
  // On remet la fenêtre là où tu l'avais laissée
  const memo = JSON.parse(localStorage.getItem("fenetre-" + f.id) || "null");
  if (memo) {
    Object.assign(f.style, { left: memo.left, top: memo.top, width: memo.width, height: memo.height });
    f.classList.toggle("replie", memo.replie);
  }
  f.addEventListener("pointerdown", () => { f.style.zIndex = ++premierPlan; });   // passe devant

  const titre = f.querySelector("h2");
  titre.addEventListener("pointerdown", (e) => {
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
      if (!bouge) f.classList.toggle("replie");       // clic sans bouger = replier / déplier
      sauverFenetre(f);
    };
    titre.addEventListener("pointermove", deplacer);
    titre.addEventListener("pointerup", lacher);
  });

  // Quand tu tires le coin pour agrandir, on retient la nouvelle taille
  new ResizeObserver(() => sauverFenetre(f)).observe(f);
}

// Bouton ⟲ : on oublie la disposition et on recharge la page
document.getElementById("reinitialiser").addEventListener("click", () => {
  for (const f of document.querySelectorAll(".fenetre")) localStorage.removeItem("fenetre-" + f.id);
  location.reload();
});

// --- 8. Plein écran ---
document.getElementById("plein-ecran").addEventListener("click", () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen();
});

// --- 9. Carte de la mémoire (nouvelle fenêtre) ---
function ouvrirCarte() {
  window.open("/memoire.html", "carte-memoire-neo", "width=1100,height=750");
}
document.getElementById("carte-memoire").addEventListener("click", ouvrirCarte);
