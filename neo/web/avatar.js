// --- L'avatar de Néo : une vraie tête scannée en 3D, affichée en hologramme ---
//
// La tête vient d'un scan 3D réel : « Infinite, 3D Head Scan » de Lee Perry-Smith (www.ir-ltd.net),
// sous licence Creative Commons Attribution 3.0 (voir avatar-tete-LICENCE.txt). Elle a été convertie en
// lignes de scan (avatar-tete.bin) : des coupes horizontales et verticales de la vraie surface, plus une
// poussière de points. Le visage est remodelé (plus féminin), le crâne est ouvert sur un cerveau holographique
// où vit le vrai réseau neuronal de Néo (ses souvenirs). Rendu WebGL, sans bibliothèque.
//
// Mouvement : immobile au repos ; quand vous parlez ensemble, elle se tourne vers toi et bouge doucement
// (sa mâchoire bouge quand il parle). On peut aussi la tourner à la souris : elle reste où tu la laisses.
(() => {
  const toile = document.getElementById("avatar");
  if (!toile) return;
  const noyauAvatar = document.getElementById("noyau");
  const parametres = new URLSearchParams(location.search);
  const EXPRESSION = parametres.get("avatar_expression");          // (tests : forcer une expression)
  const LEVRES_TEST = parametres.has("avatar_levres") ? Number(parametres.get("avatar_levres")) : null;
  const VOIX_TEST = parametres.has("avatar_voix") ? Number(parametres.get("avatar_voix")) : null;
  const FIGE = parametres.has("avatar_angle") ? Number(parametres.get("avatar_angle")) : null;   // pour les tests

  const lisse = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

  // ---------- 1. Les points ----------
  // Chaque point : position (3), normale (3), type, valeur (poids de la mâchoire, graine...).
  // Types : 0 ligne horizontale, 1 méridien, 2 poussière de peau, 3 particules qui s'échappent,
  //         4 poussières qui flottent, 5 sol, 6 lumière cyan, 7 lumière rose, 8 coque sombre (casque, écouteurs, micro),
//         9 iris (les yeux qui regardent), 11 anneau en orbite, 12 cortex (plis du cerveau),
//         13 neurones (un par souvenir, plus des neurones de décor), 14 connexions (avec leurs influx),
//         15 éclats du crâne (15.3 cassures et fissures, 15.6 tranche de l'os), 16 halo (16.5 barres qui vibrent)
  const MAX_POINTS = 520000, PAR_POINT = 8;
  const donnees = new Float32Array(MAX_POINTS * PAR_POINT);
  let nbPoints = 0, dejaEnvoyes = 0;
  function ajouter(p, n, type, valeur = 0) {
    if (nbPoints >= MAX_POINTS) return;
    donnees.set([p[0], p[1], p[2], n[0], n[1], n[2], type, valeur], nbPoints * PAR_POINT);
    nbPoints++;
  }

  // ---------- 2. La forme de la tête : une carte « rayon selon (hauteur, angle) », tirée du scan ----------
  // Elle sert à poser le casque, les circuits et l'arceau exactement sur la vraie tête.
  const AXE_Z = -0.1, Y0 = -1.9, PAS_Y = 0.01, NY = 300, NA = 180;
  const carteR = new Float32Array(NY * NA), carteN = new Float32Array(NY * NA * 3);
  const angleDe = (x, z) => Math.atan2(x, z - AXE_Z);            // 0 = devant, ±π = derrière
  const cellule = (y, a) => {
    const iy = Math.floor((y - Y0) / PAS_Y), ia = ((Math.floor(((a + Math.PI) / (2 * Math.PI)) * NA) % NA) + NA) % NA;
    return iy < 0 || iy >= NY ? -1 : iy * NA + ia;
  };
  function construireCarte(scan) {
    for (const s of scan) {
      const k = cellule(s.p[1], angleDe(s.p[0], s.p[2]));
      if (k < 0) continue;
      const r = Math.hypot(s.p[0], s.p[2] - AXE_Z);
      if (r > carteR[k]) { carteR[k] = r; carteN.set(s.n, k * 3); }
    }
    for (let iy = 0; iy < NY; iy++) {                                // les trous : le voisin le plus proche
      const ligne = iy * NA;
      if (!carteR.subarray(ligne, ligne + NA).some((r) => r > 0)) continue;
      for (let ia = 0; ia < NA; ia++) {
        if (carteR[ligne + ia] > 0) continue;
        for (let d = 1; d < NA / 2; d++) {
          const g = ligne + ((ia - d + NA) % NA), dr = ligne + ((ia + d) % NA);
          const src = carteR[g] > 0 ? g : carteR[dr] > 0 ? dr : -1;
          if (src >= 0) { carteR[ligne + ia] = carteR[src]; carteN.set(carteN.subarray(src * 3, src * 3 + 3), (ligne + ia) * 3); break; }
        }
      }
    }
  }
  const rayon = (y, a) => { const k = cellule(y, a); return k < 0 ? 0 : carteR[k]; };
  const normaleCarte = (y, a) => {
    const k = cellule(y, a);
    if (k < 0) return [Math.sin(a), 0, Math.cos(a)];
    const n = carteN.subarray(k * 3, k * 3 + 3), l = Math.hypot(n[0], n[1], n[2]) || 1;
    return [n[0] / l, n[1] / l, n[2] / l];
  };
  function surface(y, a) {
    const r = rayon(y, a);
    return r > 0 ? [Math.sin(a) * r, y, AXE_Z + Math.cos(a) * r] : null;
  }
  const dedans = (x, y, z, marge = 0) => Math.hypot(x, z - AXE_Z) < rayon(y, angleDe(x, z)) + marge;

  // ---------- 3. Le crâne ouvert, le cerveau, le réseau neuronal ----------
  const EPAISSEUR = 0.012;                                          // (les traits posés sur la peau)
  function surCasque(y, a, decalage = 0) {
    const p = surface(y, a);
    if (!p) return null;
    const n = normaleCarte(y, a), e = EPAISSEUR + decalage;
    return [[p[0] + n[0] * e, p[1] + n[1] * e, p[2] + n[2] * e], n];
  }
  function trait(points, type, pas = 0.006) {                       // un trait lumineux, dessiné en (angle, hauteur)
    for (let i = 0; i + 1 < points.length; i++) {
      const [a1, y1] = points[i], [a2, y2] = points[i + 1];
      const n = Math.max(2, Math.ceil(Math.hypot((a2 - a1) * 0.8, y2 - y1) / pas));
      for (let k = 0; k < n; k++) {
        const t = k / n, c = surCasque(y1 + (y2 - y1) * t, a1 + (a2 - a1) * t, 0.004);
        if (c) ajouter(c[0], c[1], type);
      }
    }
  }
  // L'anneau : deux fins cercles de lumière, en pointillés, qui tournent lentement autour de la tête
  // (la position est calculée dans le shader : x = rayon, y = petit écart, z = 1 pour les nœuds ; valeur = angle)
  function anneau() {
    for (const [R, n] of [[1.16, 1500], [1.2, 900]]) {
      for (let k = 0; k < n; k++) ajouter([R, (Math.random() - 0.5) * 0.006, 0], [0, 0, 1], 11, (k / n) * Math.PI * 2);
    }
    for (let k = 0; k < 7; k++) {                                     // de petits nœuds lumineux
      const a0 = (k / 7) * Math.PI * 2 + 0.3;
      for (let j = 0; j < 40; j++) ajouter([1.16 + (Math.random() - 0.5) * 0.02, (Math.random() - 0.5) * 0.02, 1], [0, 0, 1], 11, a0 + (Math.random() - 0.5) * 0.02);
    }
  }
  // Le crâne part en morceaux : au-dessus d'une ligne inclinée (du haut du front vers la nuque), il se fissure,
  // des éclats se détachent et s'éloignent en flottant, de plus en plus loin, jusqu'au trou où l'on voit le cerveau.
  // Les éclats sont des cellules de Voronoï (en 3D) découpées dans la vraie surface du scan.
  const hauteurCoupe = (z, a) => 0.62 + 0.3 * (z - 0.6) + 0.02 * Math.sin(a * 7);
  const BANDE = 0.26, CELLULE = 0.1, CENTRE_TETE = [0, 0.3, -0.12];
  const hachage = (i, j, k, n) => { const v = Math.sin(i * 127.1 + j * 311.7 + k * 74.7 + n * 19.3) * 43758.5453; return v - Math.floor(v); };
  function voronoi(p) {
    const c = p.map((v) => Math.floor(v / CELLULE));
    let d1 = 9, d2 = 9, cellule = null, centre = null;
    for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) for (let k = -1; k <= 1; k++) {
      const g = [c[0] + i, c[1] + j, c[2] + k];
      const sd = g.map((v, m) => (v + 0.15 + 0.7 * hachage(g[0], g[1], g[2], m)) * CELLULE);
      const d = Math.hypot(p[0] - sd[0], p[1] - sd[1], p[2] - sd[2]);
      if (d < d1) { d2 = d1; d1 = d; cellule = g; centre = sd; } else if (d < d2) d2 = d;
    }
    return { cellule, centre, bord: d2 - d1 };
  }
  // Pour un point de la peau : null (intact), "trou", ou l'éclat auquel il appartient (déplacement, phase, bord)
  function eclat(p) {
    const d = p[1] - hauteurCoupe(p[2], angleDe(p[0], p[2]));
    if (d < -0.08) return null;
    const v = voronoi(p), [ci, cj, ck] = v.cellule;
    const dc = v.centre[1] - hauteurCoupe(v.centre[2], angleDe(v.centre[0], v.centre[2]));
    const t = Math.max(0, Math.min(1.2, dc / BANDE));
    if (d < 0 || t <= 0) return { intact: true, fissure: v.bord < 0.01 };           // fissures autour du trou
    if (t >= 1 || hachage(ci, cj, ck, 7) < 0.85 * t ** 1.3) return "trou";        // les éclats déjà partis
    const dir = v.centre.map((c, i) => c - CENTRE_TETE[i]), l = Math.hypot(...dir);
    const ecart = 0.015 + 0.24 * t ** 1.6;
    const deplacement = dir.map((c, i) => (c / l) * ecart + [0, 0.07, -0.05][i] * t * t);
    return { deplacement, phase: hachage(ci, cj, ck, 9), bord: v.bord < 0.012, t };
  }
  // Le cerveau : deux hémisphères dont les plis (les circonvolutions) sont dessinés en lignes de lumière
  const CERVEAU = [0, 0.6, -0.32], RAYONS_CERVEAU = [0.56, 0.44, 0.62];
  const dansCerveau = ([x, y, z], k = 1) => ((x - CERVEAU[0]) / RAYONS_CERVEAU[0]) ** 2 + ((y - CERVEAU[1]) / RAYONS_CERVEAU[1]) ** 2
                                           + ((z - CERVEAU[2]) / RAYONS_CERVEAU[2]) ** 2 < k * k;
  function* cortex() {
    for (let k = 0; k < 220000; k++) {
      let d = [Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5];
      const l = Math.hypot(...d); if (l > 0.5 || l < 0.01) continue;
      d = d.map((c) => c / l);
      if (Math.abs(d[0]) < 0.04 || d[1] < -0.62) continue;                   // la scissure entre les hémisphères ; le dessous
      const f = Math.sin(17 * d[0] + 2 * Math.sin(9 * d[1])) * Math.sin(13 * d[2] + 2 * Math.sin(7 * d[0])) + 0.5 * Math.sin(15 * (d[1] + d[2]));
      if (Math.abs(f) > 0.085) continue;                                   // on ne garde que les lignes des plis
      const gonfle = 1 - 0.06 * (1 - Math.abs(d[0]));                     // chaque hémisphère un peu bombé
      ajouter([CERVEAU[0] + d[0] * RAYONS_CERVEAU[0], CERVEAU[1] + d[1] * RAYONS_CERVEAU[1] * gonfle, CERVEAU[2] + d[2] * RAYONS_CERVEAU[2]],
              d, 12, Math.random());
      if (k % 30000 === 0) yield;
    }
  }
  // Le réseau neuronal de Néo : un noyau, un centre par rubrique de souvenirs (chacun sa couleur), un neurone par
  // souvenir, et des connexions où passent des influx. Reconstruit quand ses souvenirs changent.
  const DEMO = [["projets", 6], ["famille", 4], ["goûts", 5], ["santé", 3], ["travail", 6], ["idées", 4], ["lieux", 3]];
  function versCerveau(p, k = 0.86) {                                   // ramène un point à l'intérieur du cerveau
    while (!dansCerveau(p, k)) p = p.map((c, i) => CERVEAU[i] + (c - CERVEAU[i]) * 0.95);
    return p;
  }
  function lien(a, b, courbe, graine, teinte, force) {
    const m = [0, 1, 2].map((i) => (a[i] + b[i]) / 2 + (Math.random() - 0.5) * courbe);
    const n = Math.max(8, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1], b[2] - a[2]) / 0.006));
    for (let k = 0; k <= n; k++) {
      const t = k / n, u = 1 - t;
      ajouter([0, 1, 2].map((i) => u * u * a[i] + 2 * u * t * m[i] + t * t * b[i]), [graine, teinte, force], 14, t);
    }
  }
  function reseauNeuronal(rubriques) {                                  // rubriques : [[nom, nombre de souvenirs], ...]
    const noyau = [CERVEAU[0], CERVEAU[1] - 0.04, CERVEAU[2]];
    for (let k = 0; k < 30; k++) ajouter(noyau.map((c) => c + (Math.random() - 0.5) * 0.03), [Math.random(), 0.5, 1], 13, 1);
    const n = Math.max(1, rubriques.length), centres = [];
    rubriques.forEach(([, nb], i) => {
      const y = 1 - (2 * (i + 0.5)) / n, rr = Math.sqrt(1 - y * y), a = i * 2.399963;   // répartis sur une sphère
      const d = [rr * Math.cos(a), y * 0.8, rr * Math.sin(a)];
      const centre = versCerveau(d.map((c, j) => CERVEAU[j] + c * RAYONS_CERVEAU[j] * 0.58));
      const teinte = i / n;
      centres.push([centre, teinte]);
      for (let k = 0; k < 14; k++) ajouter(centre.map((c) => c + (Math.random() - 0.5) * 0.025), [Math.random(), teinte, 1], 13, 1);
      lien(noyau, centre, 0.18, Math.random(), teinte, 1);
      for (let j = 0; j < Math.min(nb, 60); j++) {                        // un neurone par souvenir
        const o = [Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5], lo = Math.hypot(...o) || 1;
        const rr2 = 0.08 + Math.random() * 0.12;
        const pos = versCerveau(centre.map((c, m) => c + (o[m] / lo) * rr2), 0.92);
        ajouter(pos, [Math.random(), teinte, 1], 13, 1);
        lien(centre, pos, 0.06, Math.random(), teinte, 0.6);
      }
    });
    centres.forEach(([c, t], i) => {                                    // les rubriques se parlent entre elles
      const [c2] = centres[(i + 1) % centres.length];
      if (centres.length > 1) lien(c, c2, 0.25, Math.random(), t, 0.4);
    });
    for (let k = 0; k < 170; k++) {                                     // des neurones de décor, reliés au plus proche centre
      const o = [Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5];
      const pos = versCerveau(o.map((c, i) => CERVEAU[i] + c * 2 * RAYONS_CERVEAU[i]), 0.9);
      const proche = centres.reduce((m, x) => (Math.hypot(...x[0].map((c, i) => c - pos[i])) < Math.hypot(...m[0].map((c, i) => c - pos[i])) ? x : m),
                                    centres[0] || [noyau, 0.5]);
      ajouter(pos, [Math.random(), proche[1], 0.3], 13, 1);
      if (Math.random() < 0.6) lien(pos, proche[0], 0.08, Math.random(), proche[1], 0.25);
    }
  }
  // ---------- 4. La fabrication (petit à petit : la tête se matérialise) ----------
  function* fabriquer(scan) {
    construireCarte(scan);
    yield;
    // a) La peau : lignes de scan et poussière
    let i = 0;
    for (const s of scan) {
      const [x, y, z] = s.p;
      const morceau = eclat(s.p);                                     // le crâne qui part en morceaux
      if (morceau === "trou") continue;
      if (morceau && !morceau.intact) {
        const q = s.p.map((c, k) => c + morceau.deplacement[k]);
        ajouter(q, s.n, morceau.bord ? 15.3 : 15, morceau.phase);
        if (morceau.bord) ajouter(q.map((c, k) => c - s.n[k] * 0.03), s.n, 15.6, morceau.phase);   // l'épaisseur de l'os
        if (Math.random() < 0.012 * morceau.t) ajouter(q, s.n, 3, Math.random());                   // des débris
        if (++i % 6000 === 0) yield;
        continue;
      }
      if (morceau && morceau.fissure) ajouter(s.p, s.n, 15.3, 0);     // une fissure qui court sur le crâne
      if (dansOeil(s.p)) continue;                                   // (la place des globes oculaires)
      const [bx, by, bz] = s.brut;                                    // la mâchoire, repérée sur le scan d'origine
      const machoire = lisse(-0.53, -0.59, by) * (1 - lisse(-0.88, -1.02, by)) * lisse(0.1, 0.35, bz) * (1 - lisse(0.3, 0.5, Math.abs(bx)));
      const levre = Math.hypot(bx / 0.2, (by + 0.555) / 0.07) < 1 && bz > 0.6 ? 0.3 : 0;   // les lèvres
      ajouter(s.p, s.n, s.genre + levre, machoire);
      if (z < -0.35 && x < 0.25 && y > -0.7 && y < 0.5 && Math.random() < 0.05) ajouter(s.p, s.n, 3, Math.random());
      if (++i % 6000 === 0) yield;
    }
    globes();
    sourcils();
    yield;
    // b) Le cerveau, l'anneau
    yield* cortex();
    anneau();
    yield;
    // d) Les poussières qui flottent autour, et le sol en hexagones
    for (let k = 0; k < 700; k++) {
      const p = [(Math.random() - 0.5) * 3.4, Math.random() * 3.4 - 1.8, (Math.random() - 0.5) * 2.6];
      if (!dedans(p[0], p[1], p[2], 0.15)) ajouter(p, [0, 0, 1], 4, Math.random());
    }
    const R = 0.21, SOL = -1.75;
    for (let q = -9; q <= 9; q++) {
      for (let r = -9; r <= 9; r++) {
        const cx = R * 1.5 * q, cz = R * Math.sqrt(3) * (r + q / 2);
        if (Math.hypot(cx, cz) > 2.5) continue;
        for (let c = 0; c < 6; c++) {
          const a1 = (Math.PI / 3) * c, a2 = (Math.PI / 3) * (c + 1);
          const x1 = cx + R * Math.cos(a1), z1 = cz + R * Math.sin(a1), x2 = cx + R * Math.cos(a2), z2 = cz + R * Math.sin(a2);
          for (let t = 0; t < 1; t += 0.06) ajouter([x1 + (x2 - x1) * t, SOL, z1 + (z2 - z1) * t], [0, 1, 0], 5);
        }
      }
    }
    // f) Le halo derrière la tête : un cercle et des barres qui vibrent avec la voix
    for (let k = 0; k < 720; k++) {
      const a = (k / 720) * Math.PI * 2;
      ajouter([1.3 * Math.cos(a), 0.1 + 1.3 * Math.sin(a), -0.85], [Math.cos(a), Math.sin(a), 0], 16, 0);
    }
    for (let k = 0; k < 96; k++) {
      const a = (k / 96) * Math.PI * 2;
      for (let j = 1; j <= 7; j++) {
        const rr = 1.3 + j * 0.012;
        ajouter([rr * Math.cos(a), 0.1 + rr * Math.sin(a), -0.85], [Math.cos(a), Math.sin(a), 0], 16.5, j / 7);
      }
    }
    // e) Le réseau neuronal, en dernier : il est reconstruit quand les souvenirs changent
    debutReseau = nbPoints;
    reseauNeuronal(rubriquesConnues || []);
  }

  // Le visage plus féminin : le scan est remodelé en douceur (mâchoire et cou plus fins, bas du visage plus court,
  // nez plus petit, arcade adoucie, lèvres plus pleines, yeux un peu plus grands)
  const YEUX = [[-0.234, -0.07], [0.234, -0.07]];          // centres des yeux (x, y)
  function feminiser([x, y, z]) {
    const bas = lisse(-0.25, -0.78, y);
    x *= 1 - 0.13 * bas;                                                       // mâchoire et menton plus fins
    const cou = 1 - 0.22 * lisse(-0.82, -1.12, y) - 0.1 * lisse(-0.62, -0.92, y) * (1 - lisse(0.12, 0.34, z));   // cou plus fin, jusque sous la mâchoire
    x *= cou; z = -0.2 + (z + 0.2) * cou;
    z -= 0.035 * lisse(-0.62, -0.8, y) * lisse(0.3, 0.6, z);                  // menton moins avancé
    const nez = 1 - lisse(0.5, 1.0, Math.hypot(x / 0.2, (y + 0.15) / 0.27));
    if (nez > 0) { z -= nez * Math.max(0, z - 0.56) * 0.6; x *= 1 - 0.4 * nez; y += nez * (y + 0.15) * -0.08; }   // nez plus petit et plus fin
    z -= 0.035 * lisse(0.06, 0.13, y) * (1 - lisse(0.22, 0.32, y)) * (1 - lisse(0.3, 0.45, Math.abs(x))) * lisse(0.5, 0.58, z);  // arcade
    const levres = 1 - lisse(0.55, 1.0, Math.hypot(x / 0.23, (y + 0.55) / 0.11));
    if (levres > 0) { z += 0.03 * levres; y += (y + 0.54) * 0.18 * levres; x *= 1 - 0.05 * levres; }   // lèvres pleines
    for (const [cx, cy] of YEUX) {                                             // grands yeux
      const w = 1 - lisse(0.45, 1.0, Math.hypot((x - cx) / 0.13, (y - cy) / 0.09));
      if (w > 0) { x = cx + (x - cx) * (1 + 0.12 * w); y = cy + (y - cy) * (1 + 0.14 * w); }
    }
    const ax = Math.abs(x);
    x *= 1 - 0.045 * lisse(-0.38, -0.62, y) * (1 - lisse(-0.85, -1.0, y)) * lisse(0.22, 0.48, ax);   // mâchoire en V
    const pommette = Math.exp(-(((y + 0.16) / 0.09) ** 2) - (((ax - 0.44) / 0.13) ** 2));
    const devant = lisse(0.0, 0.25, z);
    z += 0.022 * pommette * devant; x *= 1 + 0.025 * pommette * devant;            // pommettes hautes
    const ailes = Math.exp(-(((y + 0.29) / 0.085) ** 2) - ((x / 0.22) ** 2));
    x *= 1 - 0.27 * ailes;                                                          // ailes du nez resserrées
    const pointe = Math.exp(-(((y + 0.24) / 0.06) ** 2) - ((x / 0.07) ** 2));
    y += 0.012 * pointe * lisse(0.55, 0.72, z);                                    // pointe du nez un peu relevée
    y += 0.085 * bas;                                                          // bas du visage plus court
    z -= 0.05 * lisse(-0.2, -0.7, y) * lisse(0.15, 0.5, z);                    // et moins saillant de profil
    return [x, y, z];
  }

  // Le scan : 10 octets par point (x, y, z en int16 ÷ 10000 ; normale en int8 ÷ 127 ; genre)
  const AXE_SCAN = -0.044;                             // l'axe réel du visage scanné (nez, lèvres, menton) : on recentre
  function lireScan(tampon) {
    const v = new DataView(tampon), scan = [];
    for (let o = 0; o + 10 <= tampon.byteLength; o += 10) {
      const brut = [v.getInt16(o, true) / 1e4 - AXE_SCAN, v.getInt16(o + 2, true) / 1e4, v.getInt16(o + 4, true) / 1e4];
      if (brut[0] < 0) continue;                       // le scan n'est pas symétrique (une narine plus forte) :
      const n = [v.getInt8(o + 6) / 127, v.getInt8(o + 7) / 127, v.getInt8(o + 8) / 127], genre = v.getUint8(o + 9);
      scan.push({ p: feminiser(brut), brut, n, genre });
      if (brut[0] > 0.0008) {                          // on garde la moitié droite et on la recopie en miroir
        const miroir = [-brut[0], brut[1], brut[2]];
        scan.push({ p: feminiser(miroir), brut: miroir, n: [-n[0], n[1], n[2]], genre });
      }
    }
    return scan;
  }

  // Les yeux : de vrais globes oculaires, posés dans l'ouverture des yeux du scan (mesurée : x 0,10 → 0,28 ;
  // y -0,015 → -0,105), dessinés comme le visage en lignes de lumière. Ils tournent pour te regarder ; les
  // paupières du scan les encadrent. (types 9 : 9.0 le globe, 9.6 le reflet, 9.7 paupière inférieure, 9.8 paupière
// supérieure, 9.9 les cils)
  const OEIL_X = 0.234, OEIL_Y = -0.06, GLOBE = 0.085, AMANDE = [0.09, 0.046];
  const zSurface = (x, y) => { const q = surface(y, angleDe(x, 0.55)); return q ? q[2] : 0.53; };
  let centreGlobe = [OEIL_X, OEIL_Y, 0.45];
  const dansOeil = ([x, y, z]) => Math.hypot((Math.abs(x) - OEIL_X) / (AMANDE[0] * 0.95), (y - OEIL_Y) / (AMANDE[1] * 0.95)) < 1 && z > 0.38;
  function globes() {
    centreGlobe = [OEIL_X, OEIL_Y, zSurface(OEIL_X, OEIL_Y) + 0.012 - GLOBE];
    const R = GLOBE;
    for (const cote of [-1, 1]) {
      const c = [cote * OEIL_X, OEIL_Y, centreGlobe[2]];
      const point = (th, ph) => [c[0] + R * Math.sin(th) * Math.cos(ph), c[1] + R * Math.sin(th) * Math.sin(ph), c[2] + R * Math.cos(th)];
      const normale = (q) => q.map((v, i) => (v - c[i]) / R);
      // tout le globe en lignes horizontales, comme le visage ; valeur = angle depuis l'axe du regard (pour l'iris)
      for (let yy = -0.078; yy <= 0.078; yy += 0.0065) {
        const ry = Math.sqrt(Math.max(0, R * R - yy * yy));
        for (let ph = -1.3; ph <= 1.3; ph += 0.0042 / Math.max(ry, 0.01)) {
          const q = [c[0] + ry * Math.sin(ph), c[1] + yy, c[2] + ry * Math.cos(ph)];
          if (Math.hypot((q[0] - c[0]) / (AMANDE[0] * 1.35), (q[1] - c[1]) / (AMANDE[1] * 1.6)) > 1) continue;
          ajouter(q, normale(q), 9.0, Math.acos(Math.min(1, (q[2] - c[2]) / R)));
        }
      }
      // la paupière supérieure : couvre le haut de l'amande ; valeur = 0 au bord des cils → 1 en haut (le pli vers 0,8)
      const RP = R + 0.004;
      const bordCils = (dx) => AMANDE[1] * (0.62 * Math.sqrt(Math.max(0, 1 - (dx / AMANDE[0]) ** 2)) - 0.1) + 0.006 * (dx * cote / AMANDE[0]);
      const surPaupiere = (dx, y, plus = 0) => {
        const zz = (RP + plus) ** 2 - dx * dx - y * y;
        return zz > 0 ? [c[0] + dx, c[1] + y, c[2] + Math.sqrt(zz)] : null;
      };
      const haut = AMANDE[1] * 1.15;
      for (let yy = -0.01; yy <= 0.075; yy += 0.0055) {
        for (let dx = -AMANDE[0]; dx <= AMANDE[0]; dx += 0.0032) {
          const b = bordCils(dx);
          if (yy < b - 0.0055) continue;
          const y = Math.max(yy, b), q = surPaupiere(dx, y);
          if (q) ajouter(q, q.map((v, i) => (v - c[i]) / RP), 9.8, Math.min(1, Math.max(0, (y - b) / (haut - b))));
        }
      }
      // les cils : de fins brins qui partent du bord, plus longs vers la tempe, légèrement recourbés
      for (let k = 0; k < 30; k++) {
        const t0 = -0.82 + 1.64 * (k + 0.3 + 0.4 * Math.random()) / 30, dx = t0 * AMANDE[0];
        const vers = t0 * cote, long = 0.006 + 0.008 * lisse(-0.7, 0.85, vers);
        const base = surPaupiere(dx, bordCils(dx), 0.001);
        if (!base) continue;
        for (let j = 0; j <= 6; j++) {
          const t = j / 6;
          ajouter([base[0] + long * 0.7 * t * t * t0, base[1] + long * (0.85 * t - 0.2 * t * t), base[2] + long * 0.9 * t], [0, 0, 1], 9.9, t);
        }
      }
      // la paupière inférieure : une bande fine sur le bas de l'œil, la ligne d'eau à peine marquée
      for (let dx = -AMANDE[0]; dx <= AMANDE[0]; dx += 0.0032) {
        const bas = -AMANDE[1] * 0.92 * Math.sqrt(Math.max(0, 1 - (dx / AMANDE[0]) ** 2));
        for (let e = 0; e <= 0.0091; e += 0.003) {
          const q = surPaupiere(dx, bas + e);
          if (q) ajouter(q, q.map((v, i) => (v - c[i]) / RP), 9.7, e / 0.009);
        }
      }
      for (let k = 0; k < 4; k++) {                                          // le reflet (il ne tourne pas avec l'œil)
        const q = point(0.16 + Math.random() * 0.05, 2.3 + Math.random() * 0.3);
        ajouter([q[0], q[1], q[2] + 0.003], [0, 0, 1], 9.6, 1);
      }
    }
  }
  // Les sourcils : sur l'arcade, une fine bande de points arquée et effilée vers la tempe
  function sourcils() {
    for (const cote of [-1, 1]) {
      for (let k = 0; k < 800; k++) {
        const u = Math.random();                                             // 0 = côté du nez, 1 = vers la tempe
        const x = cote * (0.085 + u * 0.23);
        const epais = 0.011 * (1 - 0.65 * u);
        const y = 0.028 + 0.035 * Math.sin(Math.min(1, u * 1.35) * Math.PI * 0.75) - 0.025 * u * u + (Math.random() - 0.5) * epais;
        const c = surCasque(y, angleDe(x, 0.55), -0.006);
        if (c) ajouter(c[0], c[1], 6.3, 0);
      }
    }
  }
  // ---------- 5. Le rendu WebGL ----------
  const gl = toile.getContext("webgl", { premultipliedAlpha: true, antialias: false, alpha: true, depth: true });
  if (!gl) return;   // (navigateur sans WebGL : pas d'avatar, le reste de l'interface marche)

  const SOMMETS = `
    precision highp float;
    attribute vec3 aPos; attribute vec3 aNorm; attribute vec2 aInfo;
    uniform mat4 uPV; uniform mat3 uRot;
    uniform float uTemps, uBouche, uScan, uTaille, uFlotte, uMelange, uPaupiere, uYeux, uActivite;
    uniform vec2 uRegard;
    uniform float uSourcil, uSourire, uVoix, uLevres;
    uniform vec3 uGlobe;
    uniform float uPasse;
    uniform vec3 uTeinte, uOeil;
    varying vec3 vCouleur;
    float hasard(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
    void main() {
      float type = aInfo.x, g = aInfo.y;
      vec3 p = aPos, n = aNorm;
      float alpha = 1.0;
      vec3 couleur = vec3(0.16, 0.95, 0.80);
      if (type < 2.5) {
        p.y -= uBouche * g * 0.07;                                      // la mâchoire
        if (p.z > 0.3) {                                                // le sourire : coins de la bouche et pommettes qui montent
          float ax = abs(aPos.x), ay = aPos.y;
          // les lèvres s'étirent en courbe : plus on va vers les coins, plus elles montent et s'écartent
          float bande = exp(-pow((ay + 0.56) / 0.085, 2.0)) * (1.0 - smoothstep(0.24, 0.36, ax));
          float courbe = pow(min(ax / 0.22, 1.15), 2.0) * bande;
          float coins = exp(-pow((ax - 0.22) / 0.07, 2.0) - pow((ay + 0.56) / 0.06, 2.0));       // les coins, creusés
          float joues = exp(-pow((ax - 0.32) / 0.12, 2.0) - pow((ay + 0.3) / 0.11, 2.0));        // les pommettes
          float sillon = exp(-pow((ax - 0.27) / 0.05, 2.0) - pow((ay + 0.45) / 0.1, 2.0));       // le pli du sourire
          p += vec3(sign(aPos.x) * (0.026 * courbe + 0.008 * joues),
                    0.05 * courbe + 0.012 * coins + 0.02 * joues + 0.008 * sillon,
                    -0.018 * coins + 0.026 * joues - 0.01 * sillon) * uSourire;
          // la forme des lèvres selon le son : étirées (i, é) ou arrondies et avancées (o, u, ou)
          float zoneBouche = exp(-pow((ay + 0.56) / 0.1, 2.0)) * (1.0 - smoothstep(0.2, 0.34, ax));
          float etire = max(uLevres, 0.0), rond = max(-uLevres, 0.0);
          p.x *= 1.0 + zoneBouche * (0.07 * etire - 0.17 * rond);
          p.z += zoneBouche * 0.022 * rond * (1.0 - smoothstep(0.0, 0.22, ax));
        }
      }
      if (type > 6.2 && type < 6.4) {                                   // les sourcils : levés quand il t'écoute, froncés quand il réfléchit
        float interieur = smoothstep(0.32, 0.1, abs(p.x));
        p.y += uSourcil > 0.0 ? uSourcil * 0.02 * (0.6 + 0.4 * interieur) : uSourcil * 0.03 * interieur;
        p.x += sign(p.x) * min(uSourcil, 0.0) * 0.014 * interieur;
      }
      if (type > 4.5 && type < 5.5)                                     // le sol ondule avec la voix
        p.y += uVoix * 0.035 * smoothstep(0.55, 1.0, sin(length(p.xz) * 8.0 - uTemps * 5.0)) * smoothstep(2.5, 0.3, length(p.xz));
      if (type > 15.5) {                                                // le halo derrière la tête : il vibre avec la voix
        float ang = atan(n.y, n.x);
        float spectre = 0.5 + 0.5 * sin(ang * 5.0 + uTemps * 6.0) * sin(ang * 3.0 - uTemps * 4.3);
        float k = 1.0 + 0.01 * sin(ang * 8.0 + uTemps) + uVoix * (fract(type) > 0.3 ? g * 0.16 * spectre : 0.02);
        p = vec3(p.x * k, 0.1 + (p.y - 0.1) * k, p.z);
      } else if (type > 14.5) {                                         // les éclats du crâne flottent doucement
        p += n * 0.012 * sin(uTemps * 0.9 + g * 6.2832) + vec3(0.0, 0.008 * sin(uTemps * 0.6 + g * 12.0), 0.0);
      } else if (type > 11.5) {                                         // le cerveau respire doucement
        p = vec3(0.0, 0.6, -0.32) + (p - vec3(0.0, 0.6, -0.32)) * (1.0 + 0.012 * sin(uTemps * 1.1));
      } else if (type > 10.5) {                                         // l'anneau qui tourne autour de la tête
        float th = g + uTemps * 0.12;
        vec3 e1 = vec3(1.0, 0.0, 0.0), e2 = vec3(0.0, -0.17, 0.985);
        n = cos(th) * e1 + sin(th) * e2;
        p = vec3(0.0, 0.86, -0.12) + aPos.x * n + vec3(0.0, aPos.y, 0.0);
      } else if (type > 8.5) {                                          // les yeux : le globe tourne pour regarder
        vec3 c = vec3(sign(p.x) * uGlobe.x, uGlobe.y, uGlobe.z);
        if (fract(type) < 0.5) {
          // vers toi : les deux yeux convergent (la caméra est à 4 m, un peu plus haut que les yeux)
          float lacet = uRegard.x * 10.0 - sign(c.x) * 0.058, tangage = -uRegard.y * 14.0 - 0.07;
          vec3 v = p - c;
          v = vec3(v.x * cos(lacet) + v.z * sin(lacet), v.y, -v.x * sin(lacet) + v.z * cos(lacet));
          v = vec3(v.x, v.y * cos(tangage) - v.z * sin(tangage), v.y * sin(tangage) + v.z * cos(tangage));
          p = c + v;
          n = normalize(v);
        }
        float f9 = fract(type);
        if (f9 > 0.75) {                                                // la paupière supérieure et les cils descendent au clignement
          vec3 v = p - c;
          float d = uPaupiere * (1.0 - (f9 > 0.85 ? 0.0 : g)) * 0.085;
          v.y -= d;
          if (f9 < 0.85) { v.z = sqrt(max(0.0, 0.089 * 0.089 - v.x * v.x - v.y * v.y)); n = normalize(v); }
          p = c + v;
        } else if (f9 > 0.65) {
          p.y += uPaupiere * 0.008 + uSourire * 0.009;                  // la paupière inférieure remonte (clignement, sourire)
        }
        vec2 l = (p.xy - c.xy) / vec2(0.09, 0.046);                    // hors de l'amande : caché par les paupières
        if (dot(l, l) > (f9 > 0.85 ? 1.3 : f9 > 0.65 ? 1.2 : 1.0)) alpha = 0.0;
        if (f9 < 0.65) alpha *= 1.0 - uPaupiere;                       // le clignement
      }
      if (type > 2.5 && type < 3.5) {                                   // particules qui s'échappent vers l'arrière
        float f = fract(uTemps * 0.07 + g);
        p += n * f * 0.5 + vec3(-0.35, 0.18, -0.25) * f * f;
        alpha = (1.0 - f) * 0.7;
      }
      if (type > 3.5 && type < 4.5) {                                   // poussières qui montent doucement
        p.y = mod(p.y + uTemps * 0.05 * (0.4 + g) + 1.8, 3.4) - 1.8;
        alpha = 0.22 + 0.22 * sin(uTemps * 1.3 + g * 40.0);
      }
      if (type < 4.5 || type > 5.5) p.y += uFlotte;
      vec3 w = uRot * p, nw = normalize(uRot * n);
      vec4 clip = uPV * vec4(w, 1.0);
      gl_Position = clip;
      vec3 vers = normalize(uOeil - w);
      float ndv = dot(nw, vers), bord = 1.0 - abs(ndv);
      float cle = max(dot(nw, normalize(vec3(-0.5, 0.45, 0.75))), 0.0);    // lumière douce, devant à gauche
      float rose = smoothstep(0.1, 0.8, nw.x) * pow(bord, 0.7);             // le liseré rose, côté droit
      float scan = smoothstep(0.035, 0.0, abs(p.y - uFlotte - uScan));     // la ligne de scan qui monte
      if (type > 15.5) {                                  // le halo
        float ang = atan(aNorm.y, aNorm.x);
        couleur = mix(vec3(0.3, 1.0, 0.9), vec3(0.8, 0.45, 1.0), 0.5 + 0.5 * sin(ang * 2.0 + uTemps * 0.5));
        alpha = fract(type) > 0.3 ? (0.03 + 0.9 * uVoix) * (1.0 - 0.6 * g) : 0.12 + 0.45 * uVoix;
      } else if (type > 14.5) {                           // les éclats du crâne : la matière de la peau, bords lumineux
        float f = fract(type);
        couleur = mix(couleur, vec3(1.0, 0.22, 0.55), rose);
        float lum = 0.035 + 0.26 * cle + 0.75 * pow(bord, 2.4) + 0.5 * scan;
        if (ndv < 0.0) lum *= 0.3;
        if (f > 0.5) { couleur = vec3(0.45, 0.35, 0.9); lum = 0.35; }                 // la tranche de l'os
        else if (f > 0.2) { couleur = mix(vec3(0.4, 1.0, 0.95), vec3(1.0, 0.45, 0.8), 0.5 + 0.5 * sin(g * 20.0 + uTemps)); lum = 0.9; }   // les cassures
        alpha *= lum;
      } else if (type > 11.5) {                           // le cerveau et le réseau neuronal
        vec3 arcEnCiel = clamp(abs(fract(aNorm.y + vec3(0.0, 2.0 / 3.0, 1.0 / 3.0)) * 6.0 - 3.0) - 1.0, 0.0, 1.0);
        vec3 teinteRubrique = mix(arcEnCiel, vec3(0.3, 1.0, 0.95), 0.35);
        if (type < 12.5) {                                // les plis du cortex
          couleur = mix(vec3(0.5, 0.45, 1.0), vec3(0.2, 0.95, 0.9), 0.5 + 0.5 * sin(p.y * 7.0 + p.z * 4.0 + uTemps * 0.6));
          alpha = (0.2 + 0.55 * pow(bord, 1.6)) * (0.75 + 0.25 * sin(uTemps * 1.6 + g * 30.0)) + 0.35 * scan;
        } else if (type < 13.5) {                         // les neurones : ils palpitent
          couleur = mix(teinteRubrique, vec3(1.0), 0.25 * aNorm.z);
          alpha = (aNorm.z > 0.5 ? 1.3 : 0.55) * (0.6 + 0.4 * sin(uTemps * (1.6 + uActivite) + aNorm.x * 40.0));
        } else {                                          // les connexions, et les influx qui y passent
          float influx = smoothstep(0.9, 1.0, fract(g - uTemps * (0.25 + 0.35 * fract(aNorm.x * 7.0)) * (0.6 + uActivite) + aNorm.x));
          couleur = mix(teinteRubrique, vec3(1.0), 0.4 * influx);
          alpha = 0.1 + 0.18 * aNorm.z + influx * (0.35 + 0.9 * aNorm.z) * (0.5 + 0.5 * uActivite);
        }
      } else if (type > 10.5) {                           // l'anneau : en pointillés, avec ses nœuds
        couleur = mix(vec3(0.3, 1.0, 0.9), vec3(0.75, 0.45, 1.0), 0.5 + 0.5 * sin(g * 2.0));
        float tiret = step(0.3, fract(g * 9.0 / 6.2832 * (aPos.x > 1.18 ? 3.0 : 1.0)));
        alpha = (aPos.z > 0.5 ? 0.9 : 0.28 * tiret) * (ndv > 0.0 ? 1.0 : 0.3);
      } else if (type > 8.5) {                            // les yeux : ils s'allument quand Néo t'écoute
        if (fract(type) < 0.5) {                          // le globe : la même matière que la peau…
          couleur = mix(couleur, vec3(1.0, 0.22, 0.55), rose);
          float lum = (0.03 + 0.16 * cle) * (1.0 - smoothstep(0.7, 1.1, g));   // le blanc, discret, qui s'efface vers les coins
          float th = g;                                   // (angle depuis l'axe du regard)
          if (th < 0.19) {                                // … la pupille, sombre
            lum *= 0.12;
          } else if (th < 0.49) {                         // … l'iris, en couleur : bleu électrique, plus clair près de la pupille
            couleur = mix(vec3(0.35, 0.5, 1.0), vec3(0.65, 0.9, 1.0), smoothstep(0.34, 0.2, th));
            lum = (0.5 + 0.3 * cle) * uYeux;
          } else if (th < 0.55) {                         // … son bord, violet
            couleur = vec3(0.62, 0.38, 1.0);
            lum = 0.75 * uYeux;
          }
          alpha *= lum;
        } else if (fract(type) > 0.65) {                  // les paupières et les cils
          float f9 = fract(type);
          vec3 c9 = vec3(sign(p.x) * uGlobe.x, uGlobe.y, uGlobe.z);
          float coin = 1.0 - smoothstep(0.55, 1.0, abs((p.x - c9.x) / 0.09));   // s'efface vers les coins
          if (f9 > 0.85) {                                // les cils : de fins brins lilas
            couleur = vec3(0.5, 0.55, 0.95);
            alpha *= 0.26 * (0.3 + 0.7 * g) * (0.3 + 0.7 * coin);
          } else {                                        // la peau des paupières
            couleur = mix(couleur, vec3(1.0, 0.22, 0.55), rose);
            float lum = 0.035 + 0.24 * cle + 0.45 * pow(bord, 2.4);
            if (f9 > 0.75) {
              float trait = smoothstep(0.045, 0.0, g) * coin;                    // le bord des cils : un trait fin
              float pli = smoothstep(0.09, 0.0, abs(g - 0.8)) * 0.12;            // le pli de la paupière
              couleur = mix(couleur, vec3(0.55, 0.6, 1.0), 0.6 * trait);
              lum = max(lum + pli, 0.2 * trait);
            } else {
              lum = 0.03 + 0.14 * cle + 0.08 * smoothstep(0.6, 1.0, g) * coin;  // pas de liseré ; la ligne d'eau, à peine
            }
            alpha *= lum;
          }
        } else {                                          // le reflet
          couleur = vec3(1.0);
        }
      } else if (type < 2.5) {                            // la peau : lignes de scan lumineuses
        float levre = step(0.2, fract(type));
        couleur = mix(couleur, vec3(1.0, 0.22, 0.55), max(rose, 0.75 * levre));
        float narines = smoothstep(0.2, 0.1, abs(aPos.x)) * smoothstep(0.1, 0.03, abs(aPos.y + 0.3)) * step(0.4, aPos.z);
        float lum = 0.035 + 0.26 * cle + (0.75 * pow(bord, 2.4) + 0.9 * smoothstep(0.8, 0.97, bord)) * (1.0 - 0.8 * narines);   // intérieur sombre, contour net
        lum *= 1.0 + 0.9 * levre;
        if (type > 0.5 && type < 1.5) lum *= 0.55;                        // méridiens plus discrets
        if (type > 1.5) lum *= 0.45 + 0.55 * step(0.93, fract(hasard(p) + uTemps * 0.15));   // poussière qui scintille
        float flux = smoothstep(0.82, 1.0, fract(p.y * 2.2 - uTemps * 0.35)); // une onde de lumière qui parcourt la tête
        lum *= 1.0 + 0.45 * flux;
        if (ndv < 0.0) lum *= 0.22;                                       // l'arrière, vu à travers
        lum += 0.7 * scan;
        alpha *= lum * smoothstep(-1.7, -1.05, p.y - uFlotte);            // le cou s'efface
      } else if (type > 4.5 && type < 5.5) {             // le sol
        float onde = uVoix * smoothstep(0.55, 1.0, sin(length(p.xz) * 8.0 - uTemps * 5.0));
        alpha = (0.2 + 0.9 * onde) * smoothstep(2.5, 0.5, length(p.xz));
        couleur = mix(vec3(0.18, 0.7, 0.7), vec3(0.6, 0.5, 1.0), onde);
      } else if (type > 5.5 && type < 6.5) {             // lumières cyan (circuits, anneaux)
        couleur = vec3(0.25, 1.0, 0.85);
        alpha = ndv > 0.0 ? 1.15 : 0.12;
        if (fract(type) > 0.2) alpha *= 0.07;                          // (sourcils, bas des paupières : une lumière douce)
      } else if (type > 6.5 && type < 7.5) {             // lumières roses
        couleur = vec3(1.0, 0.3, 0.65);
        alpha = ndv > 0.0 ? 1.0 : 0.1;
        if (fract(type) > 0.2) alpha *= 0.4;                           // (la ligne des paupières : discrète)
      } else if (type > 7.5) {                           // coque sombre (casque, écouteurs, micro)
        couleur = mix(vec3(0.42, 0.36, 0.75), vec3(1.0, 0.25, 0.6), rose);
        alpha = (0.04 + 0.1 * cle + 0.42 * pow(bord, 2.5)) * (ndv > 0.0 ? 1.0 : 0.2) + 0.25 * scan;
      } else {
        couleur = mix(couleur, vec3(0.7, 1.0, 0.95), 0.4);
        if (type > 3.5) alpha *= 1.0 + 2.0 * uVoix;                    // les poussières s'allument quand il parle
      }
      vCouleur = mix(couleur, uTeinte, uMelange) * alpha;
      gl_PointSize = uTaille * (type > 14.5 ? 1.0 : type > 3.5 && type < 4.5 ? 1.8 : type > 5.5 && type < 7.5 ? 1.35 : type > 13.5 ? 0.85 : type > 12.5 ? (aNorm.z > 0.5 ? 2.4 : 1.5) : type > 11.5 ? 0.85 : type > 10.5 ? (aPos.z > 0.5 ? 1.6 : 1.0) : type > 8.5 ? 0.8 : 1.0) * (4.5 / clip.w);
      if (uPasse > 0.5) {                                 // passe de profondeur : seule la peau, en gros points, un peu reculée
        if (type > 2.5) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); gl_PointSize = 1.0; }
        else { gl_Position = uPV * vec4(w + normalize(w - uOeil) * 0.07, 1.0); gl_PointSize *= 2.6; }
      }
    }`;
  const FRAGMENTS = `
    precision mediump float;
    varying vec3 vCouleur;
    void main() {
      vec2 d = gl_PointCoord - 0.5;
      float r = dot(d, d);
      if (r > 0.25) discard;
      vec3 c = vCouleur * (1.0 - r * 3.2);
      gl_FragColor = vec4(c, max(c.r, max(c.g, c.b)));
    }`;
  function shader(type, source) {
    const s = gl.createShader(type);
    gl.shaderSource(s, source);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    return s;
  }
  const programme = gl.createProgram();
  gl.attachShader(programme, shader(gl.VERTEX_SHADER, SOMMETS));
  gl.attachShader(programme, shader(gl.FRAGMENT_SHADER, FRAGMENTS));
  gl.linkProgram(programme);
  gl.useProgram(programme);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, donnees.byteLength, gl.DYNAMIC_DRAW);
  const attribut = (nom, taille, decalage) => {
    const a = gl.getAttribLocation(programme, nom);
    gl.enableVertexAttribArray(a);
    gl.vertexAttribPointer(a, taille, gl.FLOAT, false, PAR_POINT * 4, decalage);
  };
  attribut("aPos", 3, 0);
  attribut("aNorm", 3, 12);
  attribut("aInfo", 2, 24);
  const u = {};
  for (const nom of ["uPV", "uRot", "uTemps", "uBouche", "uScan", "uTaille", "uFlotte", "uMelange", "uTeinte", "uOeil", "uRegard", "uPaupiere", "uYeux", "uActivite", "uGlobe", "uPasse", "uSourcil", "uSourire", "uVoix", "uLevres"]) {
    u[nom] = gl.getUniformLocation(programme, nom);
  }
  gl.enable(gl.DEPTH_TEST);              // la peau cache ce qui est derrière elle (passe de profondeur)
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE);          // les points s'additionnent : effet de lumière

  // La caméra (matrices écrites à la main : pas de bibliothèque)
  const OEIL = [0, 0.22, 4.5], CIBLE = [0, -0.15, 0];
  function matriceVue() {                 // « regarder » de OEIL vers CIBLE, le haut en haut
    const norme = (v) => { const l = Math.hypot(...v); return v.map((c) => c / l); };
    const f = norme(CIBLE.map((c, i) => c - OEIL[i]));
    const s = norme([-f[2], 0, f[0]]);
    const h = [s[1] * f[2] - s[2] * f[1], s[2] * f[0] - s[0] * f[2], s[0] * f[1] - s[1] * f[0]];
    const scal = (a) => a[0] * OEIL[0] + a[1] * OEIL[1] + a[2] * OEIL[2];
    return [s[0], h[0], -f[0], 0, s[1], h[1], -f[1], 0, s[2], h[2], -f[2], 0, -scal(s), -scal(h), scal(f), 1];
  }
  function perspective(fov, aspect, pres, loin) {
    const f = 1 / Math.tan(fov / 2), nf = 1 / (pres - loin);
    return [f / aspect, 0, 0, 0, 0, f, 0, 0, 0, 0, (loin + pres) * nf, -1, 0, 0, 2 * loin * pres * nf, 0];
  }
  function multiplier(a, b) {             // a × b, matrices 4×4 rangées par colonnes
    const r = new Array(16).fill(0);
    for (let c = 0; c < 4; c++) for (let l = 0; l < 4; l++) for (let k = 0; k < 4; k++) r[c * 4 + l] += a[k * 4 + l] * b[c * 4 + k];
    return r;
  }
  const VUE = matriceVue();

  // ---------- 6. L'animation ----------
  let fabrique = null, fabricationFinie = false, activite = 0.35;
  let debutReseau = -1, rubriquesConnues = null, empreinteReseau = "";
  function reconstruireReseau() {
    if (!fabricationFinie || debutReseau < 0) return;               // (sinon : fait à la fin de la fabrication)
    nbPoints = debutReseau;
    reseauNeuronal(rubriquesConnues || []);
    gl.bufferSubData(gl.ARRAY_BUFFER, debutReseau * PAR_POINT * 4, donnees.subarray(debutReseau * PAR_POINT, nbPoints * PAR_POINT));
    dejaEnvoyes = nbPoints;
  }
  async function lireSouvenirs() {
    let rubriques;
    try {
      const r = await fetch("/souvenirs");
      if (!r.ok) throw new Error(r.status);
      const compte = new Map();
      for (const s of await r.json()) compte.set(s.rubrique || "non classé", (compte.get(s.rubrique || "non classé") || 0) + 1);
      rubriques = [...compte].sort((a, b) => a[0].localeCompare(b[0], "fr"));
    } catch {
      if (rubriquesConnues) return;                                 // (on garde le réseau d'avant)
      rubriques = DEMO;                                             // hors ligne : un réseau d'exemple
    }
    const empreinte = JSON.stringify(rubriques);
    if (empreinte === empreinteReseau) return;
    empreinteReseau = empreinte;
    rubriquesConnues = rubriques;
    reconstruireReseau();
  }
  lireSouvenirs();
  setInterval(lireSouvenirs, 45000);
  fetch(toile.dataset.scan || "/avatar-tete.bin")
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
    .then((tampon) => { fabrique = fabriquer(lireScan(tampon)); })
    .catch(() => { /* (scan introuvable : pas d'avatar) */ });

  // Au repos, la tête ne bouge pas : légèrement de trois quarts, ou là où tu l'as laissée à la souris
  const REPOS = 0.45;
  // On peut la tourner d'environ 50° au plus, à droite comme à gauche : le visage reste en vue, ses détails aussi
  const QUART = 0.88;
  const borner = (a) => Math.max(-QUART, Math.min(QUART, a));
  let repos = Number(localStorage.getItem("avatar_angle_tete"));
  if (localStorage.getItem("avatar_angle_tete") === null || !Number.isFinite(repos)) repos = REPOS;
  repos = borner(Math.atan2(Math.sin(repos), Math.cos(repos)));   // (un ancien angle enregistré, ramené entre -π et π)
  let angle = repos, vitesseManuelle = 0, glisse = null, manuelJusqua = 0, vivacite = 0;
  let bouche = 0, teinte = [0, 0.9, 1], dernier = performance.now();
  // Le regard suit la souris (quand elle bouge), sinon il te regarde, toi, en compensant la rotation de la tête
  const REGARD_X = 0.034, REGARD_Y = 0.013;
  let souris = null, sourisDepuis = -1e9;
  if (parametres.has("avatar_souris")) {                               // (tests : position de souris simulée)
    const [sx, sy] = parametres.get("avatar_souris").split(",").map(Number);
    souris = [sx * innerWidth, sy * innerHeight]; sourisDepuis = 1e12;
  }
  window.addEventListener("pointermove", (e) => { souris = [e.clientX, e.clientY]; sourisDepuis = performance.now(); });
  document.addEventListener("pointerleave", () => { sourisDepuis = -1e9; });
  function cibleRegard(maintenant) {
    const borne = (v, m) => Math.max(-m, Math.min(m, v));
    let x = -Math.sin(angle) * 0.022, y = 0.0;                          // vers toi
    if (souris && maintenant - sourisDepuis < 5000) {
      const b = toile.getBoundingClientRect();
      const dx = (souris[0] - (b.left + b.width / 2)) / Math.max(200, b.width);
      const dy = (souris[1] - (b.top + b.height * 0.42)) / Math.max(200, b.height);
      x = Math.atan(dx * 2.2) * 0.9 * REGARD_X * 1.3 - Math.sin(angle) * 0.012;
      y = -Math.atan(dy * 2.2) * 0.9 * REGARD_Y * 1.3;
    }
    return [borne(x, REGARD_X), borne(y, REGARD_Y)];
  }
  let sourcil = 0, sourire = 0, voixFond = 0, levres = 0;
  let regard = [0, 0], saccade = [0, 0], prochaineSaccade = 0, clin = -1e9, prochainClin = performance.now() + 3000, yeuxAllumes = 0.4;

  // ---------- La bouche synchronisée sur la voix ----------
  // Le serveur annonce chaque son qu'il joue ; on relit ce son, on en tire le volume toutes les 10 ms,
  // et la mâchoire s'ouvre selon le volume au moment exact de la lecture.
  const PAS_ENVELOPPE = 10;           // ms
  let voixEnCours = null;             // { id, debut, pauseDepuis, enveloppe }
  async function enveloppeDe(id) {
    const r = await fetch("/voix/lecture/" + encodeURIComponent(id));
    if (!r.ok) return null;
    const Hors = window.OfflineAudioContext || window.webkitOfflineAudioContext;
    const son = await new Hors(1, 1, 44100).decodeAudioData(await r.arrayBuffer());
    const canal = son.getChannelData(0), taille = Math.round((son.sampleRate * PAS_ENVELOPPE) / 1000);
    const env = new Float32Array(Math.ceil(canal.length / taille));
    for (let i = 0; i < env.length; i++) {
      let somme = 0;
      const fin = Math.min(canal.length, (i + 1) * taille);
      for (let k = i * taille; k < fin; k++) somme += canal[k] * canal[k];
      env[i] = Math.sqrt(somme / Math.max(1, fin - i * taille));
    }
    // la clarté : part de l'énergie dans les aigus (la dérivée du signal les fait ressortir)
    const clarte = new Float32Array(env.length);
    for (let i = 0; i < env.length; i++) {
      let total = 0, aigus = 0;
      const fin = Math.min(canal.length, (i + 1) * taille);
      for (let k = Math.max(1, i * taille); k < fin; k++) { const d = canal[k] - canal[k - 1]; aigus += d * d; total += canal[k] * canal[k]; }
      clarte[i] = total > 1e-7 ? Math.sqrt(aigus / total) : 0;
    }
    const tries = Array.from(env).filter((v) => v > 0.005).sort((a, b) => a - b);
    const fort = tries.length ? tries[Math.floor(tries.length * 0.92)] : 1;   // le volume « fort » de cette phrase
    // forme des lèvres : -1 arrondies … +1 étirées, par rapport à la clarté habituelle de cette voix (sons voisés)
    const voises = [];
    for (let i = 0; i < env.length; i++) if (env[i] > fort * 0.25) voises.push(clarte[i]);
    voises.sort((a, b) => a - b);
    const milieu = voises.length ? voises[Math.floor(voises.length / 2)] : 0;
    const ecart = voises.length ? Math.max(0.02, voises[Math.floor(voises.length * 0.85)] - voises[Math.floor(voises.length * 0.15)]) : 1;
    const forme = new Float32Array(env.length);
    for (let i = 0; i < env.length; i++) {
      const brut = env[i] > fort * 0.15 ? Math.max(-1, Math.min(1, (clarte[i] - milieu) / (ecart * 0.6))) : 0;
      forme[i] = i > 1 ? (brut + forme[i - 1] + forme[i - 2]) / 3 : brut;       // lissée sur 30 ms
    }
    for (let i = 0; i < env.length; i++) env[i] = Math.min(1, Math.max(0, (env[i] / fort - 0.12) / 0.88));
    return { env, forme };
  }
  window.addEventListener("neo-voix", (e) => {
    const { type, id } = e.detail || {};
    const maintenant = performance.now();
    if (type === "voix_lecture" && id) {
      const lecture = { id, debut: maintenant, pauseDepuis: null, enveloppe: null };
      voixEnCours = lecture;
      if (e.detail.flux) {               // voix en flux : l'enveloppe arrivera morceau par morceau
        Object.assign(lecture, { enveloppe: [], forme: [], fort: 0.06, milieu: null, ecart: 0.15 });
      } else {
        enveloppeDe(id).then((a) => { if (a) { lecture.enveloppe = a.env; lecture.forme = a.forme; } }).catch(() => {});
      }
    } else if (!voixEnCours || voixEnCours.id !== id) {
      return;
    } else if (type === "voix_enveloppe" && voixEnCours.enveloppe) {
      // normalisation au fil de l'eau (on ne connaît pas encore la fin de la phrase)
      const l = voixEnCours, env = e.detail.env || [], clarte = e.detail.clarte || [];
      for (let i = 0; i < env.length; i++) {
        const v = env[i], c = clarte[i] || 0;
        l.fort = Math.max(l.fort * 0.9995, v * 0.92);
        if (v > l.fort * 0.25) {
          l.milieu = l.milieu === null ? c : l.milieu + (c - l.milieu) * 0.02;
          l.ecart += (Math.abs(c - l.milieu) * 2.2 - l.ecart) * 0.02;
        }
        l.enveloppe.push(Math.min(1, Math.max(0, (v / l.fort - 0.12) / 0.88)));
        const brut = v > l.fort * 0.15 && l.milieu !== null ? Math.max(-1, Math.min(1, (c - l.milieu) / Math.max(0.02, l.ecart * 0.6))) : 0;
        const n = l.forme.length;
        l.forme.push(n > 1 ? (brut + l.forme[n - 1] + l.forme[n - 2]) / 3 : brut);
      }
    } else if (type === "voix_pause") {
      voixEnCours.pauseDepuis = maintenant;
    } else if (type === "voix_reprise" && voixEnCours.pauseDepuis !== null) {
      voixEnCours.debut += maintenant - voixEnCours.pauseDepuis;
      voixEnCours.pauseDepuis = null;
    } else if (type === "voix_fin") {
      voixEnCours = null;
    }
  });
  function niveauVoix(maintenant) {   // 0..1, ou null si on ne connaît pas le son
    const v = voixEnCours;
    if (!v || !v.enveloppe) return null;
    if (v.pauseDepuis !== null) return 0;
    const i = Math.floor((maintenant - v.debut + 40) / PAS_ENVELOPPE);   // (+40 ms : la bouche s'ouvre juste avant le son)
    if (i >= v.enveloppe.length) return 0;
    return v.enveloppe[Math.max(0, i)];
  }
  function formeVoix(maintenant) {    // -1 lèvres arrondies … +1 étirées, ou null
    const v = voixEnCours;
    if (!v || !v.forme || v.pauseDepuis !== null) return null;
    const i = Math.floor((maintenant - v.debut + 40) / PAS_ENVELOPPE);
    return i < v.forme.length ? v.forme[Math.max(0, i)] : 0;
  }

  function couleurEtat() {
    const brut = getComputedStyle(noyauAvatar).getPropertyValue("--couleur").trim();
    const m = /^#?([0-9a-f]{6})$/i.exec(brut);
    if (!m) return;
    const v = parseInt(m[1], 16);
    teinte = [((v >> 16) & 255) / 255, ((v >> 8) & 255) / 255, (v & 255) / 255];
  }
  couleurEtat();
  new MutationObserver(couleurEtat).observe(noyauAvatar, { attributes: true, attributeFilter: ["class"] });

  function dimensionner() {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const l = Math.round(toile.clientWidth * ratio), h = Math.round(toile.clientHeight * ratio);
    if (toile.width !== l || toile.height !== h) { toile.width = l; toile.height = h; }
    gl.viewport(0, 0, toile.width, toile.height);
    return ratio;
  }

  function image(maintenant) {
    const dt = Math.min(0.05, (maintenant - dernier) / 1000);
    dernier = maintenant;
    const t = maintenant / 1000;

    if (!fabricationFinie && fabrique) {                 // fabrication progressive (quelques ms par image)
      const debut = performance.now();
      while (performance.now() - debut < 8) {
        if (fabrique.next().done) { fabricationFinie = true; break; }
      }
      if (nbPoints > dejaEnvoyes) {
        gl.bufferSubData(gl.ARRAY_BUFFER, dejaEnvoyes * PAR_POINT * 4,
                         donnees.subarray(dejaEnvoyes * PAR_POINT, nbPoints * PAR_POINT));
        dejaEnvoyes = nbPoints;
      }
    }

    // Le mouvement : immobile au repos ; pendant que vous parlez ensemble, il se tourne vers toi et bouge
    // doucement ; à la souris, tu le tournes où tu veux (il y reste ensuite).
    const etat = noyauAvatar.className;
    const enDiscussion = /conversation|parole|reflexion/.test(etat);
    vivacite += ((enDiscussion ? 1 : 0) - vivacite) * Math.min(1, dt * 1.5);
    if (FIGE !== null) {
      angle = FIGE;
    } else if (glisse) {
      // (la souris fait tourner la tête)
    } else if (maintenant < manuelJusqua) {
      angle = borner(angle + vitesseManuelle * dt);
      if (Math.abs(angle) >= QUART) vitesseManuelle = 0;
      vitesseManuelle *= Math.pow(0.05, dt);
      repos = angle;
    } else {
      const but = enDiscussion ? 0.12 + 0.14 * Math.sin(t * 0.55) * vivacite : repos;   // vers toi, ou sa place
      angle += (but - angle) * Math.min(1, dt * 2.2);
    }
    const inclinaison = vivacite * (0.035 * Math.sin(t * 0.8) + (etat === "reflexion" ? 0.06 : 0)
                                    + (etat === "parole" ? 0.02 * Math.sin(t * 3.1) : 0));
    const ca = Math.cos(angle), sa = Math.sin(angle), ci = Math.cos(inclinaison), si = Math.sin(inclinaison);
    const rot = [ca, 0, -sa, sa * si, ci, ca * si, sa * ci, -si, ca * ci];   // Ry(angle) × Rx(inclinaison)

    // La bouche suit le volume réel de la voix (sinon, en secours, un mouvement imité)
    const niveau = niveauVoix(maintenant);
    const cibleBouche = niveau !== null ? niveau
      : etat === "parole" ? 0.3 + 0.7 * Math.abs(Math.sin(t * 9.1) * Math.sin(t * 5.3 + 1)) : 0;
    bouche += (cibleBouche - bouche) * Math.min(1, dt * (cibleBouche > bouche ? 30 : 16));

    // Le regard : vers toi (il compense la rotation de la tête), avec de petits mouvements d'yeux et des clignements
    if (maintenant > prochaineSaccade) {
      const attentif = enDiscussion || etat === "ecoute";
      saccade = attentif ? [(Math.random() - 0.5) * 0.004, (Math.random() - 0.5) * 0.003]
                         : [(Math.random() - 0.5) * 0.012, (Math.random() - 0.5) * 0.006];
      prochaineSaccade = maintenant + (attentif ? 900 : 1200) + Math.random() * 2600;
    }
    let [gx, gy] = cibleRegard(maintenant);
    if (etat === "reflexion") { gx += 0.014 * Math.sign(Math.sin(t * 0.35)); gy += 0.012; }   // il réfléchit : le regard part en haut, sur le côté
    regard[0] += (gx + saccade[0] - regard[0]) * Math.min(1, dt * 14);
    regard[1] += (gy + saccade[1] - regard[1]) * Math.min(1, dt * 14);
    if (maintenant > prochainClin) { clin = maintenant; prochainClin = maintenant + 2500 + Math.random() * 4000; }
    const depuisClin = (maintenant - clin) / 1000;
    const paupiere = depuisClin < 0.16 ? Math.sin((depuisClin / 0.16) * Math.PI) : 0;
    const cibleYeux = /ecoute|conversation/.test(etat) ? 1.15 : etat === "parole" ? 1.0
                    : etat === "reflexion" ? 0.7 + 0.25 * Math.sin(t * 6) : 0.75;
    yeuxAllumes += (cibleYeux - yeuxAllumes) * Math.min(1, dt * 4);
    // L'expression : sourcils levés quand il t'écoute, froncés quand il réfléchit ; sourire en conversation
    const ex = EXPRESSION || etat;
    const cibleSourcil = ex === "reflexion" ? -0.8 : /ecoute|conversation/.test(ex) ? 0.6 : ex === "parole" ? 0.2 + 0.5 * bouche : ex === "sourire" ? 0.3 : 0;
    const cibleSourire = ex === "reflexion" ? 0 : ex === "parole" ? 0.55 : /ecoute|conversation/.test(ex) ? 0.5 : ex === "sourire" ? 1 : 0.15;
    sourcil += (cibleSourcil - sourcil) * (FIGE !== null ? 1 : Math.min(1, dt * 5));
    sourire += (cibleSourire - sourire) * (FIGE !== null ? 1 : Math.min(1, dt * 3));
    const forme = formeVoix(maintenant);
    const cibleLevres = LEVRES_TEST !== null ? LEVRES_TEST : forme !== null ? forme
      : etat === "parole" ? 0.5 * Math.sin(t * 4.3) * Math.sin(t * 2.1 + 1) : 0;
    levres += (cibleLevres - levres) * (LEVRES_TEST !== null ? 1 : Math.min(1, dt * 18));
    voixFond = VOIX_TEST !== null ? VOIX_TEST : voixFond + (bouche - voixFond) * Math.min(1, dt * 10);

    const ratio = dimensionner();
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniformMatrix4fv(u.uPV, false, multiplier(perspective(0.6, toile.width / toile.height, 0.1, 20), VUE));
    gl.uniformMatrix3fv(u.uRot, false, rot);
    gl.uniform1f(u.uTemps, FIGE !== null ? 3 : t);
    gl.uniform1f(u.uBouche, bouche);
    gl.uniform1f(u.uScan, FIGE !== null ? -3 : ((t * 0.3) % 1) * 3.0 - 1.7);
    gl.uniform1f(u.uTaille, 1.5 * ratio * (toile.clientWidth / 380));
    gl.uniform1f(u.uFlotte, FIGE !== null ? 0 : 0.025 * Math.sin(t * 0.8) * vivacite);
    gl.uniform1f(u.uMelange, etat === "parole" ? 0.4 : etat === "veille" ? 0 : 0.18);
    gl.uniform3fv(u.uTeinte, teinte);
    gl.uniform3fv(u.uOeil, OEIL);
    gl.uniform2fv(u.uRegard, FIGE !== null ? cibleRegard(maintenant) : regard);
    gl.uniform1f(u.uPaupiere, FIGE !== null ? 0 : paupiere);
    gl.uniform1f(u.uYeux, FIGE !== null ? 1 : yeuxAllumes);
    activite += ((etat === "reflexion" ? 1.6 : etat === "parole" ? 1.0 : enDiscussion ? 0.7 : 0.35) - activite) * Math.min(1, dt * 2);
    gl.uniform1f(u.uActivite, FIGE !== null ? 1 : activite);
    gl.uniform3fv(u.uGlobe, centreGlobe);
    gl.uniform1f(u.uSourcil, sourcil);
    gl.uniform1f(u.uSourire, sourire);
    gl.uniform1f(u.uVoix, voixFond);
    gl.uniform1f(u.uLevres, levres);
    // 1) la profondeur de la peau seule (rien n'est dessiné) ; 2) tout, sauf ce qui est caché derrière la peau
    gl.colorMask(false, false, false, false); gl.depthMask(true); gl.depthFunc(gl.LESS); gl.uniform1f(u.uPasse, 1);
    gl.drawArrays(gl.POINTS, 0, dejaEnvoyes);
    gl.colorMask(true, true, true, true); gl.depthMask(false); gl.depthFunc(gl.LEQUAL); gl.uniform1f(u.uPasse, 0);
    gl.drawArrays(gl.POINTS, 0, dejaEnvoyes);
    if (FIGE !== null && fabricationFinie) { document.title = `avatar-pret points:${nbPoints}`; return; }
    requestAnimationFrame(image);
  }
  requestAnimationFrame(image);

  // ---------- 7. La souris : on fait tourner la tête (un simple clic, lui, coupe toujours Néo) ----------
  let aGlisse = false;
  toile.addEventListener("pointerdown", (e) => {
    glisse = { x: e.clientX, t: performance.now() };
    aGlisse = false;
    toile.setPointerCapture(e.pointerId);
  });
  toile.addEventListener("pointermove", (e) => {
    if (!glisse) return;
    const dx = e.clientX - glisse.x;
    if (Math.abs(dx) > 3) aGlisse = true;
    const dt = Math.max(1, performance.now() - glisse.t) / 1000;
    angle = borner(angle + dx * 0.012);
    vitesseManuelle = (dx * 0.012) / dt;
    glisse = { x: e.clientX, t: performance.now() };
  });
  const lacher = () => {
    if (!glisse) return;
    glisse = null;
    repos = angle;
    manuelJusqua = performance.now() + 1200;   // elle finit son élan, puis reste là
    setTimeout(() => localStorage.setItem("avatar_angle_tete", String(borner(repos))), 1300);
  };
  toile.addEventListener("pointerup", lacher);
  toile.addEventListener("pointercancel", lacher);
  // Après avoir fait tourner la tête, le « clic » ne doit pas couper Néo
  toile.addEventListener("click", (e) => { if (aGlisse) { e.stopPropagation(); aGlisse = false; } }, true);
})();
