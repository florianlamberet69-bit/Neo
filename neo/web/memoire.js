// La carte de la mémoire : chaque souvenir est relié au cœur de Néo par des fibres de couleur
const toile = document.getElementById("carte");
const ctx = toile.getContext("2d");
const info = document.getElementById("bulle-info");
const compteur = document.getElementById("compteur");
let souvenirs = [];
let survole = null;    // le souvenir sous la souris
let temps = 0;

async function charger() {
  const liste = await (await fetch("/souvenirs")).json();
  const n = Math.max(liste.length, 1);
  compteur.textContent = String(liste.length).padStart(2, "0") + " SOUVENIRS";
  souvenirs = liste.map((texte, i) => ({
    texte,
    couleur: `hsl(${Math.round(360 * i / n)}, 100%, 62%)`,   // une couleur de l'arc-en-ciel par souvenir
    angle: 2 * Math.PI * i / n,                               // répartis tout autour du centre
    distance: 0.5 + 0.4 * ((i * 0.618) % 1),                  // à des distances variées (nombre d'or)
  }));
}

function redimensionner() {
  toile.width = toile.clientWidth;
  toile.height = toile.clientHeight;
}

function dessiner() {
  temps += 0.01;
  const l = toile.width, h = toile.height, cx = l / 2, cy = h / 2;
  const rayon = Math.min(l, h) / 2 * 0.8;
  ctx.clearRect(0, 0, l, h);
  ctx.globalCompositeOperation = "lighter";   // les couleurs s'additionnent = effet lumineux

  // Position de chaque souvenir (toute la carte tourne lentement)
  for (const s of souvenirs) {
    s.a = s.angle + temps * 0.05;
    s.x = cx + Math.cos(s.a) * s.distance * rayon;
    s.y = cy + Math.sin(s.a) * s.distance * rayon;
  }

  // Fins traits entre souvenirs voisins
  ctx.lineWidth = 0.6;
  souvenirs.forEach((s, i) => {
    const voisin = souvenirs[(i + 1) % souvenirs.length];
    if (voisin === s) return;
    ctx.globalAlpha = 0.15;
    ctx.strokeStyle = s.couleur;
    ctx.beginPath(); ctx.moveTo(s.x, s.y); ctx.lineTo(voisin.x, voisin.y); ctx.stroke();
  });

  for (const s of souvenirs) {
    const actif = s === survole;
    ctx.strokeStyle = s.couleur;
    ctx.fillStyle = s.couleur;
    // 4 fibres ondulantes du centre vers le souvenir
    for (let f = 0; f < 4; f++) {
      const ondulation = Math.sin(temps * 2 + f * 1.7 + s.angle * 3) * 40;
      const mx = (cx + s.x) / 2 + Math.cos(s.a + Math.PI / 2) * ondulation;
      const my = (cy + s.y) / 2 + Math.sin(s.a + Math.PI / 2) * ondulation;
      ctx.globalAlpha = actif ? 0.9 : 0.3;
      ctx.lineWidth = f === 0 ? 1.6 : 0.7;
      ctx.beginPath(); ctx.moveTo(cx, cy); ctx.quadraticCurveTo(mx, my, s.x, s.y); ctx.stroke();
    }
    // Une impulsion lumineuse qui voyage du centre vers le souvenir
    const p = (temps * 0.6 + s.distance) % 1;
    ctx.globalAlpha = 1 - p;
    ctx.beginPath(); ctx.arc(cx + (s.x - cx) * p, cy + (s.y - cy) * p, 2.5, 0, Math.PI * 2); ctx.fill();
    // Le point du souvenir
    ctx.globalAlpha = 1;
    ctx.shadowColor = s.couleur;
    ctx.shadowBlur = actif ? 20 : 10;
    ctx.beginPath(); ctx.arc(s.x, s.y, actif ? 7 : 4.5, 0, Math.PI * 2); ctx.fill();
    ctx.shadowBlur = 0;
    // L'étiquette : le début du souvenir
    ctx.globalAlpha = actif ? 1 : 0.8;
    ctx.font = "12px Bahnschrift, Segoe UI, sans-serif";
    ctx.textAlign = Math.cos(s.a) >= 0 ? "left" : "right";
    const decalage = Math.cos(s.a) >= 0 ? 12 : -12;
    const etiquette = s.texte.length > 28 ? s.texte.slice(0, 28) + "…" : s.texte;
    ctx.fillText(etiquette, s.x + decalage, s.y + 4);
  }

  // Le cœur de Néo au centre
  ctx.globalCompositeOperation = "source-over";
  ctx.globalAlpha = 1;
  const halo = ctx.createRadialGradient(cx, cy, 0, cx, cy, 46);
  halo.addColorStop(0, "#ffffff");
  halo.addColorStop(0.3, "#00e5ff");
  halo.addColorStop(1, "rgba(0, 229, 255, 0)");
  ctx.fillStyle = halo;
  ctx.beginPath(); ctx.arc(cx, cy, 46 + Math.sin(temps * 3) * 3, 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = "#010409";
  ctx.font = "bold 13px Bahnschrift, Segoe UI, sans-serif";
  ctx.textAlign = "center";
  ctx.fillText("NÉO", cx, cy + 5);

  if (!souvenirs.length) {
    ctx.fillStyle = "#c9f6ff";
    ctx.fillText("Aucun souvenir pour l'instant", cx, cy + 80);
  }
  requestAnimationFrame(dessiner);
}

// Survol : on cherche le souvenir le plus proche de la souris
toile.addEventListener("mousemove", (e) => {
  survole = souvenirs.find((s) => Math.hypot(s.x - e.offsetX, s.y - e.offsetY) < 14) || null;
  toile.style.cursor = survole ? "pointer" : "default";
  if (survole) {
    info.textContent = survole.texte;              // textContent = affiché comme du texte (sécurité)
    info.style.borderColor = survole.couleur;
    info.style.left = e.clientX + 16 + "px";
    info.style.top = e.clientY + 16 + "px";
    info.classList.add("visible");
  } else {
    info.classList.remove("visible");
  }
});

// Mise à jour en direct quand Néo retient ou oublie quelque chose
new EventSource("/flux").onmessage = (e) => {
  const a = JSON.parse(e.data);
  if (a.type === "souvenir_ajoute" || a.type === "souvenir_oublie") charger();
};

addEventListener("resize", redimensionner);
redimensionner();
charger();
dessiner();
