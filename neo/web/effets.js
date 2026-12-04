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
  points = Array.from({ length: 70 }, () => ({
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
    ctx.fillStyle = "rgba(0, 229, 255, 0.5)";
    ctx.fill();
  }
  // Un trait entre deux points proches (plus ils sont près, plus il est visible)
  for (let i = 0; i < points.length; i++) {
    for (let j = i + 1; j < points.length; j++) {
      const d = Math.hypot(points[i].x - points[j].x, points[i].y - points[j].y);
      if (d < 110) {
        ctx.strokeStyle = `rgba(0, 229, 255, ${0.15 * (1 - d / 110)})`;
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

// --- 7. Panneaux repliables ---
for (const titre of document.querySelectorAll("#gauche h2")) {
  titre.addEventListener("click", () => titre.parentElement.classList.toggle("replie"));
}

// --- 8. Plein écran ---
document.getElementById("plein-ecran").addEventListener("click", () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen();
});
