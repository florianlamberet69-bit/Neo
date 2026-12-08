// --- L'avatar de Néo : une vraie tête scannée en 3D, affichée en hologramme ---
//
// La tête vient d'un scan 3D réel : « Infinite, 3D Head Scan » de Lee Perry-Smith (www.ir-ltd.net),
// sous licence Creative Commons Attribution 3.0 (voir avatar-tete-LICENCE.txt). Elle a été convertie en
// lignes de scan (avatar-tete.bin) : des coupes horizontales et verticales de la vraie surface, plus une
// poussière de points. Le visage est remodelé (plus féminin), le crâne est ouvert sur un cerveau holographique
// où vit le vrai réseau neuronal de Néo (ses souvenirs). Rendu WebGL, sans bibliothèque.
//
// Mouvement : au repos, il respire et jette parfois un coup d'œil ailleurs ; quand vous parlez ensemble, il se tourne
// vers toi et bouge doucement ; sa bouche suit la voix et le texte prononcé ; son visage prend l'émotion de ce qu'il
// dit (joie, rire, surprise, peine, concentration, curiosité) ; il hoche la tête quand tu parles ; il s'assoupit après
// 3 minutes sans rien ; ses souvenirs s'allument dans le cerveau quand ils servent ; il grésille si la connexion se perd.
// On peut aussi le tourner à la souris : il reste où tu le laisses.
// Tests : ?avatar_angle= (figé) avec avatar_emotion=, avatar_rire, avatar_sommeil=, avatar_glitch=, avatar_eclair,
//         avatar_ecart=, avatar_respire=, avatar_expression=, avatar_levres=, avatar_bouche=, avatar_voix=, avatar_souris=x,y
(() => {
  const toile = document.getElementById("avatar");
  if (!toile) return;
  const noyauAvatar = document.getElementById("noyau");
  const parametres = new URLSearchParams(location.search);
  const EXPRESSION = parametres.get("avatar_expression");          // (tests : forcer une expression)
  const LEVRES_TEST = parametres.has("avatar_levres") ? Number(parametres.get("avatar_levres")) : null;
  const BOUCHE_TEST = parametres.has("avatar_bouche") ? Number(parametres.get("avatar_bouche")) : null;   // (ouverture 0..1)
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
  // Les lignes du scan, tracées en continu (de fins segments) par-dessus les points : des traits nets
  const MAX_LIGNES = 600000, donneesLignes = new Float32Array(MAX_LIGNES * PAR_POINT);
  let nbLignes = 0;
  function ajouterSegment(a, b) {                                   // a, b : [p, n, type, valeur]
    if (nbLignes + 2 > MAX_LIGNES) return;
    for (const [q, n, type, valeur] of [a, b]) {
      donneesLignes.set([q[0], q[1], q[2], n[0], n[1], n[2], type, valeur], nbLignes * PAR_POINT);
      nbLignes++;
    }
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
    for (const [R, n] of [[1.0, 1500], [1.04, 900]]) {               // (assez serré pour rester dans le cercle du trou noir)
      for (let k = 0; k < n; k++) ajouter([R, (Math.random() - 0.5) * 0.006, 0], [0, 0, 1], 11, (k / n) * Math.PI * 2);
    }
    for (let k = 0; k < 7; k++) {                                     // de petits nœuds lumineux
      const a0 = (k / 7) * Math.PI * 2 + 0.3;
      for (let j = 0; j < 40; j++) ajouter([1.0 + (Math.random() - 0.5) * 0.02, (Math.random() - 0.5) * 0.02, 1], [0, 0, 1], 11, a0 + (Math.random() - 0.5) * 0.02);
    }
  }
  // Le crâne part en morceaux : au-dessus d'une ligne inclinée (du haut du front vers la nuque), il se fissure,
  // des éclats se détachent et s'éloignent en flottant, de plus en plus loin, jusqu'au trou où l'on voit le cerveau.
  // Les éclats sont des cellules de Voronoï (en 3D) découpées dans la vraie surface du scan.
  const hauteurCoupe = (z, a) => 0.62 + 0.3 * (z - 0.6) + 0.02 * Math.sin(a * 7);
  const BANDE = 0.3, CELLULE = 0.16, CENTRE_TETE = [0, 0.3, -0.12];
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
    if (d < 0 || t <= 0) return { intact: true, fissure: v.bord < 0.013 };           // fissures autour du trou
    if (t >= 1.0 || hachage(ci, cj, ck, 7) < 0.85 * t ** 1.2) return "trou";
    if (v.centre[2] < -0.3 && hachage(ci, cj, ck, 8) < 0.55) return "trou";         // (derrière la tête : moins de blocs)       // les éclats déjà partis (plus nombreux : moins de fouillis)
    const dir = v.centre.map((c, i) => c - CENTRE_TETE[i]), l = Math.hypot(...dir);
    const ecart = 0.02 + 0.17 * t ** 1.5;                                          // (ils restent groupés autour du crâne)
    const deplacement = dir.map((c, i) => (c / l) * ecart + [0, 0.05, -0.03][i] * t * t);
    return { deplacement, phase: hachage(ci, cj, ck, 9), bord: v.bord < 0.018, t };
  }
  // Le cerveau : deux hémisphères dont les plis (les circonvolutions) sont dessinés en lignes de lumière
  const CERVEAU = [0, 0.64, -0.31], RAYONS_CERVEAU = [0.58, 0.48, 0.65];   // il remplit le crâne et dépasse un peu du trou
  const dansCerveau = ([x, y, z], k = 1) => ((x - CERVEAU[0]) / RAYONS_CERVEAU[0]) ** 2 + ((y - CERVEAU[1]) / RAYONS_CERVEAU[1]) ** 2
                                           + ((z - CERVEAU[2]) / RAYONS_CERVEAU[2]) ** 2 < k * k;
  function* cortex() {
    for (let k = 0; k < 260000; k++) {
      let d = [Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5];
      const l = Math.hypot(...d); if (l > 0.5 || l < 0.01) continue;
      d = d.map((c) => c / l);
      if (Math.abs(d[0]) < 0.04 || d[1] < -0.62) continue;                   // la scissure entre les hémisphères ; le dessous
      const f = Math.sin(17 * d[0] + 2 * Math.sin(9 * d[1])) * Math.sin(13 * d[2] + 2 * Math.sin(7 * d[0])) + 0.5 * Math.sin(15 * (d[1] + d[2]));
      if (Math.abs(f) > 0.1) continue;                                    // on ne garde que les lignes des plis
      const gonfle = 1 - 0.06 * (1 - Math.abs(d[0]));                     // chaque hémisphère un peu bombé
      ajouter([CERVEAU[0] + d[0] * RAYONS_CERVEAU[0], CERVEAU[1] + d[1] * RAYONS_CERVEAU[1] * gonfle, CERVEAU[2] + d[2] * RAYONS_CERVEAU[2]],
              d, 12, Math.random());
      if (k % 30000 === 0) yield;
    }
  }
  // Le réseau neuronal de Néo : un noyau, un centre par rubrique de souvenirs (chacun sa couleur), un neurone par
  // souvenir, et des connexions où passent des influx. Reconstruit quand ses souvenirs changent.
  const placeSouvenir = new Map(), centresReseau = [];                                      // id du souvenir → position de son neurone
  let idsParRubrique = new Map(), listeSouvenirs = [];                  // (pour savoir quel souvenir s'allume)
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
    placeSouvenir.clear();
    centresReseau.length = 0;
    for (let k = 0; k < 30; k++) ajouter(noyau.map((c) => c + (Math.random() - 0.5) * 0.03), [Math.random(), 0.5, 1], 13, 1);
    const n = Math.max(1, rubriques.length), centres = [];
    rubriques.forEach(([, nb], i) => {
      const y = 1 - (2 * (i + 0.5)) / n, rr = Math.sqrt(1 - y * y), a = i * 2.399963;   // répartis sur une sphère
      const d = [rr * Math.cos(a), y * 0.8, rr * Math.sin(a)];
      const centre = versCerveau(d.map((c, j) => CERVEAU[j] + c * RAYONS_CERVEAU[j] * 0.58));
      const teinte = i / n;
      centres.push([centre, teinte]);
      centresReseau.push(centre);
      for (let k = 0; k < 14; k++) ajouter(centre.map((c) => c + (Math.random() - 0.5) * 0.025), [Math.random(), teinte, 1], 13, 1);
      lien(noyau, centre, 0.18, Math.random(), teinte, 1);
      const ids = idsParRubrique.get(rubriques[i][0]) || [], places = [];
      for (let j = 0; j < Math.min(nb, 60); j++) {                        // un neurone par souvenir
        const o = [Math.random() - 0.5, Math.random() - 0.5, Math.random() - 0.5], lo = Math.hypot(...o) || 1;
        const rr2 = 0.08 + Math.random() * 0.12;
        const pos = versCerveau(centre.map((c, m) => c + (o[m] / lo) * rr2), 0.92);
        ajouter(pos, [Math.random(), teinte, 1], 13, 1);
        lien(centre, pos, 0.06, Math.random(), teinte, 0.6);
        places.push(pos);
      }
      ids.forEach((id, j) => placeSouvenir.set(id, places.length ? places[j % places.length] : centre));   // (au-delà de 60 : on partage)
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
  // Le contour des lèvres : un trait fin (le bord des lèvres, avec l'arc de Cupidon en haut). Chaque point prend la
  // place, la normale et le poids de mâchoire de la peau juste dessous : il suit la bouche quand elle bouge.
  // (courbes mesurées sur le scan remodelé : bord du haut vers y -0,425 au centre, du bas vers -0,575, coins vers ±0,2)
  const bordHautLevre = (ax) => -0.425 + 0.01 * Math.exp(-(((ax - 0.045) / 0.025) ** 2)) - 0.004 * Math.exp(-((ax / 0.015) ** 2))
                                - 3.0 * Math.max(0, ax - 0.05) ** 2;
  const bordBasLevre = (ax) => -0.575 + 1.75 * ax * ax;
  function contourLevres(peau) {
    const proche = (x, y) => {
      let mieux = null, d = 1e9;
      for (const q of peau) {
        const e = (q[0][0] - x) ** 2 + (q[0][1] - y) ** 2 - 0.02 * q[0][2];   // (à égalité : la surface de devant)
        if (e < d) { d = e; mieux = q; }
      }
      return mieux;
    };
    if (!peau.length) return;
    for (const cote of [-1, 1]) {
      for (let ax0 = 0; ax0 <= 0.205; ax0 += 0.0026) {
        // le bord extérieur de chaque lèvre, puis leur bord intérieur (la fente de la bouche) : bouche fermée, les deux
        // bords intérieurs se touchent ; quand il parle, celui du bas descend avec la mâchoire et la bouche s'ouvre
        const fente = -0.49 - 0.25 * ax0 * ax0;
        const [xb, yb] = retrecirBouche(cote * ax0, bordBasLevre(ax0), 0.7);
        const poidsBas = (proche(xb, yb) || [0, 0, 0])[2];                  // (la lèvre du bas bouge d'un bloc)
        for (const [y0, poids, interieur] of [[bordHautLevre(ax0), 0, 0], [bordBasLevre(ax0), poidsBas, 0],
                                              [fente + 0.0025, 0, 1], [fente - 0.0025, poidsBas, 1]]) {
          const [x, y] = retrecirBouche(cote * ax0, y0, 0.7);                // (les courbes ont été mesurées avant la réduction)
          const q = proche(x, y);
          if (!q) continue;
          ajouter([x, y, q[0][2] + 0.003], q[1], interieur ? 0.66 : 0.65, poids);
        }
      }
    }
  }
  // L'intérieur de la bouche (type 10 ; 10.2 dents du haut, 10.4 dents du bas, 10.7 langue ; valeur = suit la mâchoire)
  function interieurBouche(peau) {
    if (!peau.length) return;
    const profondeur = (x, y) => {                                      // la surface de la peau à cet endroit (devant)
      let mieux = null, d = 1e9;
      for (const q of peau) {
        const e = (q[0][0] - x) ** 2 + (q[0][1] - y) ** 2 - 0.02 * q[0][2];
        if (e < d) { d = e; mieux = q; }
      }
      return mieux ? mieux[0][2] : null;
    };
    for (let ax0 = -0.12; ax0 <= 0.12; ax0 += 0.0035) {
      const fente = -0.49 - 0.25 * ax0 * ax0;
      const [x, yf] = retrecirBouche(ax0, fente, 0.7);
      const z0 = profondeur(x, yf);
      if (z0 === null) continue;
      const recul = 0.022 + 0.6 * ax0 * ax0;                            // (l'arcade dentaire suit la courbe de la bouche)
      for (let j = 0; j < 5; j++) {
        const h = j * 0.0045;
        ajouter([x, yf - 0.002 - h, z0 - recul], [0, 0, 1], 10.2, 0);           // dents du haut (ne bougent pas)
        ajouter([x, yf - 0.03 + h, z0 - recul - 0.004], [0, 0, 1], 10.4, 1);   // dents du bas (suivent la mâchoire)
      }
      if (Math.abs(ax0) < 0.09) for (let j = 0; j < 4; j++) {
        ajouter([x * 0.9, yf - 0.03 - j * 0.004, z0 - recul - 0.03 - j * 0.006], [0, 0, 1], 10.7, 1);   // la langue
      }
    }
  }
  // Le relief des oreilles : l'ourlet (le bord le plus éloigné du centre de l'oreille, sauf côté visage où
  // elle s'attache) et le pli intérieur qui suit l'ourlet un peu plus à l'intérieur. Type 6.45 ; valeur 0 = ourlet,
  // 1 = pli intérieur.
  function reliefOreilles(pts) {
    for (const cote of [-1, 1]) {
      const ici = pts.filter((q) => Math.sign(q[0][0]) === cote);
      if (ici.length < 80) continue;
      let sy = 0, sz = 0, sp = 0;
      for (const [p] of ici) {
        const w = Math.max(0, Math.abs(p[0]) - 0.56) ** 2;
        sy += p[1] * w; sz += p[2] * w; sp += w;
      }
      if (!sp) continue;
      const cy = sy / sp, cz = sz / sp, N = 64, bord = new Array(N).fill(null);
      const caseDe = (p) => Math.floor(((Math.atan2(p[1] - cy, p[2] - cz) + Math.PI) / (2 * Math.PI)) * N) % N;
      for (const [p, n] of ici) {
        if (Math.abs(p[0]) < 0.6) continue;                              // seulement ce qui dépasse de la tête
        const k = caseDe(p), d = Math.hypot(p[1] - cy, p[2] - cz);
        if (!bord[k] || d > bord[k].d) bord[k] = { p, n, d };
      }
      for (let k = 0; k < N; k++) {                                       // (le bord de la zone découpée n'est pas l'oreille)
        const b = bord[k];
        if (b && (Math.abs(b.p[1] + 0.15) > 0.26 || Math.abs(b.p[2] + 0.2) > 0.28)) bord[k] = null;
      }
      // l'ourlet est lissé (moyenne avec les voisins) pour un trait régulier
      const lisseBord = bord.map((b, k) => {
        const v = [bord[(k + N - 1) % N], b, bord[(k + 1) % N]].filter(Boolean);
        return b && v.length ? { p: [0, 1, 2].map((i) => v.reduce((s, q) => s + q.p[i], 0) / v.length), n: b.n, d: b.d } : null;
      });
      const devant = (k) => Math.abs(((k + 0.5) / N) * 2 * Math.PI - Math.PI) < 0.75;   // côté visage : l'oreille s'attache
      const plis = new Array(N).fill(null);
      for (let k = 0; k < N; k++) {
        const b = lisseBord[k];
        if (!b || devant(k)) continue;
        // le pli intérieur : au 2/3 du rayon, le point de la peau qui ressort le plus
        const ty = cy + 0.66 * (b.p[1] - cy), tz = cz + 0.66 * (b.p[2] - cz);
        let mieux = null;
        for (const [p, n] of ici) {
          if (Math.hypot(p[1] - ty, p[2] - tz) < 0.014 && (!mieux || Math.abs(p[0]) > Math.abs(mieux.p[0]))) mieux = { p, n };
        }
        const a = ((k + 0.5) / N) * 2 * Math.PI - Math.PI;                  // (angle : 0 = vers le visage, π/2 = en haut)
        if (mieux && (a > 0.9 || a < -2.3)) plis[k] = mieux;
      }
      for (const [liste, valeur, pas] of [[lisseBord, 0, 0.0028], [plis, 1, 0.0035]]) {
        for (let k = 0; k < N; k++) {
          const a = liste[k], b = liste[(k + 1) % N];
          if (!a || !b || devant(k) || devant((k + 1) % N)) continue;
          const l = Math.hypot(...a.p.map((c, i) => c - b.p[i]));
          if (l > 0.06) continue;                                            // (un trou dans le scan : on ne relie pas)
          for (let t = 0; t < 1; t += pas / Math.max(l, pas)) {
            const q = a.p.map((c, i) => c + (b.p[i] - c) * t + a.n[i] * 0.004);
            ajouter(q, a.n, 6.45, valeur);
          }
        }
      }
    }
  }
  // Les circuits des tempes : de fins tracés à angles droits, de la tempe vers l'oreille, avec un petit nœud au
  // bout ; une impulsion les parcourt quand Néo réfléchit ou parle. Type 6.1 (valeur = avancée le long du tracé),
  // 6.13 pour les nœuds. Tracés en (angle autour de la tête, hauteur).
  const CIRCUITS = [
    [[0.98, 0.13], [1.16, 0.13], [1.26, 0.2], [1.47, 0.2]],
    [[1.03, 0.045], [1.2, 0.045], [1.29, 0.1], [1.45, 0.1]],
    [[1.08, 0.25], [1.21, 0.25], [1.3, 0.3]],
    [[1.12, -0.03], [1.27, -0.03], [1.33, 0.02]],
  ];
  // Un tracé : des points tout le long (valeur = avancée, pour l'impulsion) et un petit anneau au bout
  function dessinerCircuit(trace, cote, depart) {
    const longueurs = trace.slice(1).map((q, k) => Math.hypot((q[0] - trace[k][0]) * 0.62, q[1] - trace[k][1]));
    const total = longueurs.reduce((s, l) => s + l, 0);
    let fait = 0;
    for (let k = 0; k + 1 < trace.length; k++) {
      const [a1, y1] = trace[k], [a2, y2] = trace[k + 1], n = Math.ceil(longueurs[k] / 0.0025);
      for (let j = 0; j < n; j++) {
        const t = j / n, c = surCasque(y1 + (y2 - y1) * t, cote * (a1 + (a2 - a1) * t), -0.008);
        if (c) ajouter(c[0], c[1], 6.1, depart + ((fait + longueurs[k] * t) / total) * 0.6);
      }
      fait += longueurs[k];
    }
    const [af, yf] = trace[trace.length - 1];
    for (let k = 0; k < 16; k++) {
      const th = (k / 16) * 2 * Math.PI;
      const c = surCasque(yf + 0.0055 * Math.sin(th), cote * (af + 0.0088 * Math.cos(th)), -0.008);
      if (c) ajouter(c[0], c[1], 6.13, depart);
    }
  }
  // Un hasard qui donne toujours les mêmes tirages : les circuits sont les mêmes à chaque fois
  function hasardFixe(graine) {
    let s = graine >>> 0;
    return () => {
      s = (s + 0x6d2b79f5) >>> 0;
      let t = Math.imul(s ^ (s >>> 15), s | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  // Là où un circuit peut passer (a = angle autour de la tête, côté droit ; y = hauteur) : pas sur les yeux, les
  // sourcils, le nez, la bouche ni le crâne ouvert
  function circuitLibre(a, y) {
    if (y > (a > 0.95 ? 0.3 : a > 0.6 ? 0.42 : 0.48) || y < -1.02 || a > 1.42 || a < 0.03) return false;   // (le front, jusqu'au crâne ouvert)
    if (((a - 0.4) / 0.28) ** 2 + ((y + 0.06) / 0.125) ** 2 < 1) return false;     // l'œil
    if (y > -0.02 && y < 0.15 && a > 0.1 && a < 0.84) return false;               // le sourcil
    if (a < 0.25 && y > -0.42 && y < 0.05) return false;                          // le nez
    if (a < 0.46 && y > -0.7 && y < -0.37) return false;                          // la bouche
    if (a < 0.1 && y > -0.86 && y < -0.7) return false;                           // (le creux du menton : dégagé)
    return true;
  }
  // Les circuits : sur les tempes (dessinés à la main) et sur tout le visage (tirés au hasard, mais toujours les
  // mêmes) — des tracés à angles de 45° qui ne se croisent pas, avec un nœud au bout ; les deux côtés sont
  // identiques. Une impulsion les parcourt (plus vive quand Néo réfléchit ou parle), décalée d'un tracé à l'autre.
  // Les circuits du cou : ils partent sous la mâchoire, descendent le long du cou, puis s'écartent vers les épaules
  // ou descendent sur le torse (angles de 45°, un nœud au bout). Posés directement sur les points du scan (sur le
  // buste, la carte de la peau est trop irrégulière). Les deux côtés sont identiques.
  function chercheurPeau(peau, portee = 0.025) {     // donne le point de la peau devant (x, y) : le plus en avant tout près
    const grille = new Map(), C = 0.03;
    for (const q of peau) {
      const cle = Math.floor(q[0][0] / C) + "," + Math.floor(q[0][1] / C);
      if (!grille.has(cle)) grille.set(cle, []);
      grille.get(cle).push(q);
    }
    return (x, y) => {
      let mieux = null, dm = 0;
      const i = Math.floor(x / C), j = Math.floor(y / C);
      for (let di = -1; di <= 1; di++) for (let dj = -1; dj <= 1; dj++) {
        for (const q of grille.get((i + di) + "," + (j + dj)) || []) {
          const d = Math.hypot(q[0][0] - x, q[0][1] - y);
          if (d < portee && (!mieux || q[0][2] - 3 * d > mieux[0][2] - 3 * dm)) { mieux = q; dm = d; }
        }
      }
      return mieux;
    };
  }
  // Le contour du nez : l'aile (de haut en bas, en s'arrondissant), la base jusqu'à la columelle, et un trait
  // discret sur chaque flanc de l'arête. Type 6.46 (même lumière que le relief des oreilles) ; valeur 0 = trait
  // net, 1 = trait discret.
  function contourNez(peau) {
    if (!peau.length) return;
    const surPeau = chercheurPeau(peau, 0.018);
    const lignes = [
      [0, [[0.058, -0.215], [0.085, -0.24], [0.102, -0.27], [0.106, -0.3], [0.094, -0.322], [0.072, -0.334]]],
      [1, [[0.036, -0.03], [0.042, -0.09], [0.048, -0.15], [0.054, -0.2]]],
    ];
    for (const cote of [-1, 1]) {
      for (const [valeur, ligne] of lignes) {
        for (let m = 0; m + 1 < ligne.length; m++) {
          const [x1, y1] = ligne[m], [x2, y2] = ligne[m + 1], n = Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 0.0022);
          for (let j = 0; j < n; j++) {
            const t = j / n, q = surPeau(cote * (x1 + (x2 - x1) * t), y1 + (y2 - y1) * t);
            if (q) ajouter(q[0].map((c, d) => c + q[1][d] * 0.004), q[1], 6.46, valeur);
          }
        }
      }
    }
  }
  function circuitsCou(peau) {
    if (!peau.length) return;
    const surPeau = chercheurPeau(peau);
    const hasard = hasardFixe(404);
    const traces = [];
    for (let i = 0; i < 7; i++) {
      const x0 = 0.035 + i * 0.032, y0 = -0.8 - 0.012 * i;          // sous la mâchoire, côte à côte
      const yCoude = -1.08 - i * 0.025;                              // ils descendent le cou, puis tournent
      const t = [[x0, y0], [x0, yCoude]];
      if (i % 2 === 0) {                                             // vers l'épaule
        const ecart = 0.16 + i * 0.05;
        t.push([x0 + ecart, yCoude - ecart * 0.55], [x0 + ecart + 0.18 + 0.03 * i, yCoude - ecart * 0.55 - 0.03]);
      } else {                                                       // sur le torse
        const ecart = 0.06 + i * 0.025;
        t.push([x0 + ecart, yCoude - ecart], [x0 + ecart, -1.62 + 0.02 * i]);
        if (i === 3) t.push([x0 + ecart + 0.07, -1.69]);
      }
      traces.push(t);
    }
    for (let i = 0; i < 4; i++) {                                    // de petites dérivations sur le torse
      const x = 0.12 + i * 0.09, y = -1.3 - 0.06 * i;
      traces.push([[x, y], [x + 0.05, y - 0.05], [x + 0.05, y - 0.16]]);
    }
    for (const cote of [-1, 1]) {
      for (const [k, trace] of traces.entries()) {
        const depart = ((k * 0.37) % 1) + 2 * (k % 4);               // (le départ de l'impulsion, et sa couleur)
        const longueurs = trace.slice(1).map((q, m) => Math.hypot(q[0] - trace[m][0], q[1] - trace[m][1]));
        const total = longueurs.reduce((a, b) => a + b, 0);
        let fait = 0;
        for (let m = 0; m + 1 < trace.length; m++) {
          const [x1, y1] = trace[m], [x2, y2] = trace[m + 1], n = Math.ceil(longueurs[m] / 0.0025);
          for (let j = 0; j < n; j++) {
            const tt = j / n, q = surPeau(cote * (x1 + (x2 - x1) * tt), y1 + (y2 - y1) * tt);
            if (q) ajouter(q[0].map((c, d) => c + q[1][d] * 0.007), q[1], 6.1, depart + ((fait + longueurs[m] * tt) / total) * 0.6);
          }
          fait += longueurs[m];
        }
        const [xf, yf] = trace[trace.length - 1];
        for (let j = 0; j < 16; j++) {
          const th = (j / 16) * 2 * Math.PI, q = surPeau(cote * (xf + 0.009 * Math.cos(th)), yf + 0.009 * Math.sin(th));
          if (q) ajouter(q[0].map((c, d) => c + q[1][d] * 0.007), q[1], 6.13, depart);
        }
      }
    }
    hasard();
  }
  function circuitsTempes() {
    const hasard = hasardFixe(2026);
    const occupe = new Set();
    const caseDe = (a, y) => `${Math.round(a * 0.62 / 0.022)},${Math.round(y / 0.022)}`;
    const marquer = (trace) => {
      for (let k = 0; k + 1 < trace.length; k++) {
        for (let t = 0; t <= 1; t += 0.1) occupe.add(caseDe(trace[k][0] + (trace[k + 1][0] - trace[k][0]) * t, trace[k][1] + (trace[k + 1][1] - trace[k][1]) * t));
      }
    };
    const traces = CIRCUITS.map((t) => t.map(([a, y]) => [a, y]));
    traces.forEach(marquer);
    // (au hasard : pas au milieu du visage — sous les yeux, le long du nez, autour de la bouche — ni au milieu du front)
    const libre = (a, y) => circuitLibre(a, y) && !(a < 0.5 && y < 0.02 && y > -0.78) && !(a < 0.32 && y > 0.14);
    for (let essais = 0; essais < 12000 && traces.length < CIRCUITS.length + 72; essais++) {
      // (1 fois sur 8 sur le front, sinon le tour du visage, les joues, la mâchoire)
      const surFront = hasard() < 0.12;
      let a = surFront ? 0.03 + hasard() * 0.95 : 0.04 + hasard() * 1.36, y = surFront ? 0.14 + hasard() * 0.34 : -1.0 + hasard() * 1.38;
      if (!libre(a, y) || occupe.has(caseDe(a, y))) continue;
      const trace = [[a, y]];
      let dir = Math.floor(hasard() * 8);
      const nb = 2 + Math.floor(hasard() * 3);
      for (let k = 0; k < nb; k++) {
        const L = 0.03 + hasard() * 0.055, ang = (dir * Math.PI) / 4;
        const na = a + (Math.cos(ang) * L) / 0.62, ny = y + Math.sin(ang) * L;
        let bon = true;
        for (let t = 0.2; t <= 1.001 && bon; t += 0.1) {
          const ta = a + (na - a) * t, ty = y + (ny - y) * t;
          if (!libre(ta, ty) || occupe.has(caseDe(ta, ty))) bon = false;
        }
        if (!bon) break;
        a = na; y = ny;
        trace.push([a, y]);
        dir = (dir + (hasard() < 0.5 ? 1 : 7)) % 8;                          // un virage à 45°
      }
      if (trace.length < 2) continue;
      marquer(trace);
      traces.push(trace);
    }
    const departs = traces.map(() => hasard() + 2 * Math.floor(hasard() * 4));   // (+ 2 × la couleur de son impulsion)
    for (const cote of [-1, 1]) traces.forEach((trace, i) => dessinerCircuit(trace, cote, departs[i]));
  }
  // ---------- 4. La fabrication (petit à petit : la tête se matérialise) ----------
  function infoPeau(s) {                                             // [type, valeur] d'un point de peau du scan
    const [bx, by, bz] = s.brut;                                    // la mâchoire, repérée sur le scan d'origine
    const machoire = lisse(-0.53, -0.59, by) * (1 - lisse(-0.88, -1.02, by)) * lisse(0.1, 0.35, bz) * (1 - lisse(0.3, 0.5, Math.abs(bx)));
    const levre = Math.hypot(bx / 0.2, (by + 0.555) / 0.07) < 1 && bz > 0.6 ? 0.3 : 0;   // les lèvres
    return [s.genre + levre + 0.099 * (s.creux || 0), machoire];
  }
  function* fabriquer(scan, lignes = []) {
    construireCarte(scan);
    yield;
    // a) La peau : lignes de scan et poussière
    let i = 0;
    const autourBouche = [];                                         // (pour poser le contour des lèvres sur la peau)
    const autourOreilles = [];                                       // (pour dessiner l'ourlet des oreilles)
    const autourCou = [];                                            // (pour poser les circuits du cou, des épaules et du torse)
    const autourNez = [];                                            // (pour dessiner le contour du nez)
    for (const s of scan) {
      const [x, y, z] = s.p;
      const morceau = eclat(s.p);                                     // le crâne qui part en morceaux
      if (morceau === "trou") continue;
      if (morceau && !morceau.intact) {
        const q = s.p.map((c, k) => c + morceau.deplacement[k]);
        ajouter(q, s.n, morceau.bord ? 15.3 : 15, morceau.phase);
        if (morceau.bord) for (const e of [0.025, 0.05]) ajouter(q.map((c, k) => c - s.n[k] * e), s.n, 15.6, morceau.phase);   // l'épaisseur de l'os
        if (Math.random() < 0.012 * morceau.t) ajouter(q, s.n, 3, Math.random());                   // des débris
        if (++i % 6000 === 0) yield;
        continue;
      }
      if (morceau && morceau.fissure) ajouter(s.p, s.n, 15.3, 0);     // une fissure qui court sur le crâne
      if (dansOeil(s.p)) continue;                                   // (la place des globes oculaires)
      const [type, machoire] = infoPeau(s);
      ajouter(s.p, s.n, type, machoire);
      if (z > 0.5 && Math.abs(x) < 0.27 && y < -0.33 && y > -0.68) autourBouche.push([s.p, s.n, machoire]);
      if (Math.abs(x) > 0.56 && Math.abs(y + 0.15) < 0.3 && Math.abs(z + 0.2) < 0.32) autourOreilles.push([s.p, s.n]);
      if (y < -0.72 && s.n[2] > -0.25) autourCou.push([s.p, s.n]);
      if (z > 0.4 && Math.abs(x) < 0.2 && y < 0.0 && y > -0.4) autourNez.push([s.p, s.n]);
      if (z < -0.35 && x < 0.25 && y > -0.7 && y < 0.5 && Math.random() < 0.05) ajouter(s.p, s.n, 3, Math.random());
      if (++i % 6000 === 0) yield;
    }
    for (const [a, b] of lignes) {                                  // les lignes continues (pas dans le crâne ouvert ni les yeux)
      const ma = eclat(a.p), mb = eclat(b.p);
      if (ma === "trou" || mb === "trou" || (ma && !ma.intact) || (mb && !mb.intact) || dansOeil(a.p) || dansOeil(b.p)) continue;
      const [ta, va] = infoPeau(a), [tb, vb] = infoPeau(b);
      ajouterSegment([a.p, a.n, ta, va], [b.p, b.n, tb, vb]);
      if (++i % 6000 === 0) yield;
    }
    lignesPretes = true;
    globes();
    sourcils();
    contourLevres(autourBouche);
    interieurBouche(autourBouche);
    reliefOreilles(autourOreilles);
    contourNez(autourNez);
    circuitsTempes();
    circuitsCou(autourCou);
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
    const R = 0.21, SOL = -1.62;
    for (let q = -14; q <= 14; q++) {
      for (let r = -14; r <= 14; r++) {
        const cx = R * 1.5 * q, cz = R * Math.sqrt(3) * (r + q / 2);
        if (Math.hypot(cx, cz) > 3.6) continue;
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
    x *= 1 - 0.06 * bas;                                                       // mâchoire et menton un peu plus fins (0,13 : trop affiné)
    const epaules = lisse(-1.15, -1.5, y);                                    // (plus bas, les épaules reprennent leur largeur)
    const cou = 1 - (0.12 * lisse(-0.82, -1.12, y) + 0.05 * lisse(-0.62, -0.92, y) * (1 - lisse(0.12, 0.34, z))) * (1 - 0.55 * epaules);   // cou plus fin, jusque sous la mâchoire
    x *= cou; z = -0.2 + (z + 0.2) * cou;
    z -= 0.015 * lisse(-0.62, -0.8, y) * lisse(0.3, 0.6, z);                  // menton un peu moins avancé (0,035 : il fuyait)
    const nez = 1 - lisse(0.5, 1.0, Math.hypot(x / 0.2, (y + 0.15) / 0.27));
    // nez plus fin et un peu moins long, mais qui garde sa projection (pointe vers 0,80 au lieu de 0,86 sur le scan)
    if (nez > 0) { z -= nez * Math.max(0, z - 0.62) * 0.25; x *= 1 - 0.3 * nez; y += nez * (y + 0.15) * -0.06; }
    const arete = Math.exp(-(((y + 0.02) / 0.13) ** 2)) * Math.exp(-((x / 0.09) ** 2));
    x *= 1 - 0.12 * arete;                                                     // arête du nez plus étroite
    z -= 0.035 * lisse(0.06, 0.13, y) * (1 - lisse(0.22, 0.32, y)) * (1 - lisse(0.3, 0.45, Math.abs(x))) * lisse(0.5, 0.58, z);  // arcade
    const levres = 1 - lisse(0.55, 1.0, Math.hypot(x / 0.23, (y + 0.55) / 0.11));
    if (levres > 0) { z += 0.018 * levres; y += (y + 0.54) * 0.18 * levres; x *= 1 - 0.05 * levres; }   // lèvres pleines
    for (const [cx, cy] of YEUX) {                                             // grands yeux
      const w = 1 - lisse(0.45, 1.0, Math.hypot((x - cx) / 0.14, (y - cy) / 0.1));
      if (w > 0) { x = cx + (x - cx) * (1 + 0.15 * w); y = cy + (y - cy) * (1 + 0.3 * w); }
    }
    const ax = Math.abs(x);
    x *= 1 - 0.012 * lisse(-0.38, -0.62, y) * (1 - lisse(-0.85, -1.0, y)) * lisse(0.22, 0.48, ax);   // mâchoire en V
    const pommette = Math.exp(-(((y + 0.16) / 0.09) ** 2) - (((ax - 0.44) / 0.13) ** 2));
    const devant = lisse(0.0, 0.25, z);
    z += 0.022 * pommette * devant; x *= 1 + 0.025 * pommette * devant;            // pommettes hautes
    const ailes = Math.exp(-(((y + 0.29) / 0.085) ** 2) - ((x / 0.22) ** 2));
    x *= 1 - 0.22 * ailes;                                                          // ailes du nez resserrées (0,36 : nez pincé)
    const pointe = Math.exp(-(((y + 0.24) / 0.06) ** 2) - ((x / 0.07) ** 2));
    y += 0.022 * pointe * lisse(0.55, 0.72, z);                                    // pointe du nez un peu relevée
    x *= 1 - 0.12 * pointe * lisse(0.6, 0.75, z);                                  // et plus fine
    const creuxArete = Math.exp(-(((y + 0.07) / 0.06) ** 2) - ((x / 0.06) ** 2)) * lisse(0.62, 0.72, z);
    z -= 0.012 * creuxArete;                                                       // l'arête très légèrement creusée
    // angles de la mâchoire plus fins, joues un peu creusées sous les pommettes, menton mieux dessiné
    const angleMachoire = Math.exp(-(((y + 0.68) / 0.16) ** 2) - (((ax - 0.42) / 0.14) ** 2)) * lisse(-0.45, 0.1, z);
    x *= 1 - 0.015 * angleMachoire;                                              // (0,07 : angles trop rabotés)
    const creux = Math.exp(-(((y + 0.42) / 0.1) ** 2) - (((ax - 0.4) / 0.1) ** 2)) * lisse(0.1, 0.4, z);
    z -= 0.01 * creux; x *= 1 - 0.004 * creux;
    const menton = Math.exp(-(((y + 0.86) / 0.09) ** 2) - ((x / 0.14) ** 2)) * lisse(0.3, 0.55, z);
    z += 0.022 * menton;
    // oreilles moins décollées ; tempes et haut du crâne un peu moins larges (proportions moins enfantines)
    const oreille = Math.exp(-(((y + 0.15) / 0.28) ** 2) - (((z + 0.22) / 0.3) ** 2));
    const axo = Math.abs(x);
    if (axo > 0.6) x = Math.sign(x) * (0.6 + (axo - 0.6) * (1 - 0.45 * oreille));
    x *= 1 - 0.04 * lisse(-0.05, 0.35, y) * (1 - oreille);
    y += 0.085 * bas;                                                          // bas du visage plus court
    z -= 0.025 * lisse(-0.2, -0.7, y) * lisse(0.15, 0.5, z);                   // et un peu moins saillant de profil
    [x, y] = retrecirBouche(x, y, z);
    return affinerNuque([x, y, z]);
  }
  // La bouche, plus petite (elle était trop grande pour le visage) : moins large, un peu moins haute
  const BOUCHE = { y: -0.49, largeur: 0.15, hauteur: 0.1 };
  function retrecirBouche(x, y, z) {
    const zb = Math.exp(-((x / 0.3) ** 2) - (((y - BOUCHE.y) / 0.13) ** 2)) * lisse(0.35, 0.6, z);
    return [x * (1 - BOUCHE.largeur * zb), BOUCHE.y + (y - BOUCHE.y) * (1 - BOUCHE.hauteur * zb)];
  }
  // La nuque : le scan d'origine (un homme) a un cou épais qui descend tout droit du crâne. On la creuse sous
  // l'os du crâne, puis elle redescend en pente douce vers les épaules (profils mesurés : arrière d'origine → voulu).
  const NUQUE = [   // y, arrière d'origine, arrière voulu
    [-0.4, -0.991, -0.99], [-0.5, -0.9, -0.84], [-0.6, -0.906, -0.66], [-0.7, -0.889, -0.54], [-0.8, -0.862, -0.48],
    [-0.9, -0.812, -0.45], [-1.0, -0.773, -0.44], [-1.1, -0.827, -0.5], [-1.2, -0.92, -0.62], [-1.3, -1.03, -0.82],
    [-1.4, -1.097, -1.0], [-1.5, -1.135, -1.135]];
  const PIVOT_NUQUE = -0.12;
  function affinerNuque([x, y, z]) {
    if (z >= PIVOT_NUQUE || y > -0.4 || y < -1.5) return [x, y, z];
    const i = Math.min(NUQUE.length - 2, Math.floor((-0.4 - y) / 0.1));
    const t = (NUQUE[i][0] - y) / 0.1;
    const avant = NUQUE[i][1] + (NUQUE[i + 1][1] - NUQUE[i][1]) * t, apres = NUQUE[i][2] + (NUQUE[i + 1][2] - NUQUE[i][2]) * t;
    const k = (apres - PIVOT_NUQUE) / (avant - PIVOT_NUQUE);
    const vers = lisse(PIVOT_NUQUE, PIVOT_NUQUE - 0.25, z);                 // (les côtés du cou bougent moins que l'arrière)
    return [x * (1 - 0.06 * vers * (1 - k)), y, PIVOT_NUQUE + (z - PIVOT_NUQUE) * (1 + (k - 1) * (0.35 + 0.65 * vers))];
  }

  // Le scan : 10 octets par point (x, y, z en int16 ÷ 10000 ; normale en int8 ÷ 127 ; genre)
  const AXE_SCAN = -0.044;                             // l'axe réel du visage scanné (nez, lèvres, menton) : on recentre
  function lireScan(tampon) {
    const v = new DataView(tampon), scan = [];
    for (let o = 0; o + 10 <= tampon.byteLength; o += 10) {
      const brut = [v.getInt16(o, true) / 1e4 - AXE_SCAN, v.getInt16(o + 2, true) / 1e4, v.getInt16(o + 4, true) / 1e4];
      if (brut[0] < 0) continue;                       // le scan n'est pas symétrique (une narine plus forte) :
      const n = [v.getInt8(o + 6) / 127, v.getInt8(o + 7) / 127, v.getInt8(o + 8) / 127], octet = v.getUint8(o + 9);
      const genre = octet & 3, creux = (octet >> 2) / 63;   // (scan v2 : l'occlusion ambiante, 0 dehors … 1 au fond d'un creux)
      scan.push({ p: feminiser(brut), brut, n, genre, creux });
      if (brut[0] > 0.0008) {                          // on garde la moitié droite et on la recopie en miroir
        const miroir = [-brut[0], brut[1], brut[2]];
        scan.push({ p: feminiser(miroir), brut: miroir, n: [-n[0], n[1], n[2]], genre, creux });
      }
    }
    return scan;
  }
  function lireLignes(tampon) {                        // des paires de points (mêmes enregistrements que le scan)
    const v = new DataView(tampon), lignes = [];
    const lire = (o, miroir) => {
      const x = v.getInt16(o, true) / 1e4 - AXE_SCAN, octet = v.getUint8(o + 9);
      const brut = [miroir ? -x : x, v.getInt16(o + 2, true) / 1e4, v.getInt16(o + 4, true) / 1e4];
      const n = [(miroir ? -1 : 1) * v.getInt8(o + 6) / 127, v.getInt8(o + 7) / 127, v.getInt8(o + 8) / 127];
      return { p: feminiser(brut), brut, n, genre: octet & 3, creux: (octet >> 2) / 63 };
    };
    for (let o = 0; o + 20 <= tampon.byteLength; o += 20) {
      lignes.push([lire(o, false), lire(o + 10, false)]);
      if (v.getInt16(o, true) / 1e4 - AXE_SCAN > 0.0008 || v.getInt16(o + 10, true) / 1e4 - AXE_SCAN > 0.0008) lignes.push([lire(o, true), lire(o + 10, true)]);
    }
    return lignes;
  }

  // Les yeux : de vrais globes oculaires, posés dans l'ouverture des yeux du scan (mesurée : x 0,10 → 0,28 ;
  // y -0,015 → -0,105), dessinés comme le visage en lignes de lumière. Ils tournent pour te regarder ; les
  // paupières du scan les encadrent. (types 9 : 9.0 le globe, 9.6 le reflet, 9.7 paupière inférieure, 9.8 paupière
// supérieure, 9.9 les cils)
  const OEIL_X = 0.234, OEIL_Y = -0.06, GLOBE = 0.085, AMANDE = [0.097, 0.058];   // (l'ouverture de l'œil : demi-largeur, demi-hauteur)
  const ARC = 0.76, BAS = 0.7;                       // (courbe de la paupière supérieure ; hauteur de l'inférieure)
  // (les deux paupières sont placées pour que l'ouverture soit centrée sur l'iris quand il te regarde)
  const zSurface = (x, y) => { const q = surface(y, angleDe(x, 0.55)); return q ? q[2] : 0.53; };
  let centreGlobe = [OEIL_X, OEIL_Y, 0.45];
  const dansOeil = ([x, y, z]) => Math.hypot((Math.abs(x) - OEIL_X) / (AMANDE[0] * 0.95), (y - OEIL_Y) / (AMANDE[1] * (y < OEIL_Y ? BAS + 0.05 : 0.95))) < 1 && z > 0.38;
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
      const bordCils = (dx) => AMANDE[1] * (ARC * Math.sqrt(Math.max(0, 1 - (dx / AMANDE[0]) ** 2)) - 0.1) + 0.003 * (dx * cote / AMANDE[0]);
      const surPaupiere = (dx, y, plus = 0) => {
        const zz = (RP + plus) ** 2 - dx * dx - y * y;
        return zz > 0 ? [c[0] + dx, c[1] + y, c[2] + Math.sqrt(zz)] : null;
      };
      const haut = AMANDE[1] * 1.15;
      for (let yy = -0.01; yy <= AMANDE[1] * 1.7; yy += 0.0055) {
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
        const bas = -AMANDE[1] * BAS * Math.sqrt(Math.max(0, 1 - (dx / AMANDE[0]) ** 2)) + 0.002 * (dx * cote / AMANDE[0]);
        for (let e = 0; e <= 0.0091; e += 0.003) {
          const q = surPaupiere(dx, bas + e);
          if (q) ajouter(q, q.map((v, i) => (v - c[i]) / RP), 9.7, e / 0.009);
        }
      }
      for (let k = 0; k < 2; k++) {                                          // un 2e reflet, tout petit (l'œil humide)
        const q = point(0.3 + Math.random() * 0.02, -0.8 + Math.random() * 0.2);
        ajouter([q[0], q[1], q[2] + 0.003], [0, 0, 1], 9.6, 0.5);
      }
      for (let k = 0; k < 40; k++) {                                         // le reflet (il ne tourne pas avec l'œil)
        const q = point(0.2 + Math.sqrt(Math.random()) * 0.09, 2.2 + Math.random() * 0.5);
        ajouter([q[0], q[1], q[2] + 0.003], [0, 0, 1], 9.6, 1);
      }
    }
  }
  // Les sourcils : de vrais poils, posés sur l'arcade. Ils commencent au-dessus du coin intérieur de l'œil et
  // dépassent son coin extérieur ; l'arc est aux deux tiers. Côté nez les poils se dressent, puis ils se couchent
  // vers la tempe ; épais au départ, effilés au bout. (type 6.35 ; valeur = 0 à la racine → 1 à la pointe)
  const SOURCIL = { debut: OEIL_X - AMANDE[0] - 0.012, fin: OEIL_X + AMANDE[0] + 0.05, bas: OEIL_Y + AMANDE[1] * ARC + 0.03 };
  function ligneSourcil(u) {                                             // hauteur du milieu du sourcil (u : 0 nez → 1 tempe)
    const SOMMET = 0.66;
    return u < SOMMET ? SOURCIL.bas + 0.006 + 0.03 * Math.sin((u / SOMMET) * Math.PI / 2)
                      : SOURCIL.bas + 0.036 - 0.042 * ((u - SOMMET) / (1 - SOMMET)) ** 1.4;
  }
  function sourcils() {
    const largeur = SOURCIL.fin - SOURCIL.debut;
    for (const cote of [-1, 1]) {
      for (let k = 0; k < 650; k++) {
        const u = Math.random() ** 0.85;                                     // (un peu plus dense côté nez)
        const epais = 0.026 * (1 - u) ** 0.8 + 0.006 * u;
        const v = (Math.random() - 0.5) * 2;                                // -1 bas … +1 haut du sourcil
        const x0 = SOURCIL.debut + u * largeur, y0 = ligneSourcil(u) + v * epais / 2;
        // l'angle du poil : dressé au départ, puis couché le long du sourcil (les poils du haut et du bas se croisent)
        const pente = (ligneSourcil(Math.min(1, u + 0.02)) - ligneSourcil(Math.max(0, u - 0.02))) / (0.04 * largeur);
        const couche = Math.atan(pente) - 0.12 * v;
        const theta = u < 0.12 ? 1.25 : u < 0.4 ? 1.25 + (couche - 1.25) * lisse(0.12, 0.4, u) : couche;
        const long = (0.011 + 0.008 * Math.sin(Math.min(1, u * 1.6) * Math.PI / 2) - 0.006 * lisse(0.75, 1, u)) * (0.8 + 0.4 * Math.random());
        for (let j = 0; j <= 5; j++) {
          const t = j / 5, courbe = -0.15 * t * t;                          // (le poil se recourbe un peu vers le bas)
          const x = x0 + Math.cos(theta + courbe) * long * t, y = y0 + Math.sin(theta + courbe) * long * t;
          const c = surCasque(y, angleDe(cote * x, 0.55), -0.007);
          if (c) ajouter(c[0], c[1], 6.35, t);
        }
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
    uniform float uPasse, uLigne;
    varying float vLigne;
    uniform vec3 uTeinte, uOeil;
    uniform mat3 uRotCorps;                 // le buste tourne moins que la tête
    uniform float uRespire, uMiClos, uGlitch, uEcart, uLumiere, uPupille;
    uniform float uCou;                     // la tête tournée par rapport au buste (les tendons du cou se dessinent)
    uniform vec3 uAmbiance;                 // la lumière de l'heure (plus chaude le soir, plus froide la nuit)
    uniform vec4 uAmande;                   // l'ouverture de l'œil : demi-largeur, demi-hauteur, courbe de la paupière
    uniform vec4 uEclairs[4];               // souvenirs qui s'allument : position, âge en secondes (< 0 : rien)
    varying vec3 vCouleur;
    // Les lèvres : la zone entre leurs deux bords (mêmes courbes que le contour, bouche réduite comprise)
    float dansLevres(vec3 q) {
      if (q.z < 0.5) return 0.0;
      float ax = abs(q.x) / 0.85, y = -0.49 + (q.y + 0.49) / 0.9;
      float haut = -0.425 + 0.01 * exp(-pow((ax - 0.045) / 0.025, 2.0)) - 0.004 * exp(-pow(ax / 0.015, 2.0))
                   - 3.0 * pow(max(0.0, ax - 0.05), 2.0);
      float bas = -0.575 + 1.75 * ax * ax;
      return smoothstep(0.004, -0.004, y - haut) * smoothstep(-0.004, 0.004, y - bas) * (1.0 - smoothstep(0.195, 0.21, ax));
    }
    const vec3 ROSE_LISERE = vec3(0.95, 0.32, 0.85);   // le liseré du côté droit : un rose qui tire sur le violet
    const vec3 PEAU_OMBRE = vec3(0.58, 0.38, 1.0);     // la peau : violet dans les ombres et les contours…
    const vec3 PEAU_LUMIERE = vec3(0.58, 0.78, 1.0);   // … bleu lavande là où la lumière la touche
    const vec3 LAVANDE = vec3(0.80, 0.70, 1.0);
    float hasard(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
    vec3 couleurCircuit(float k) {                    // cyan, turquoise, bleu glacier, or : à l'opposé du violet de la peau
      k = mod(k, 4.0);
      vec3 c0 = vec3(0.2, 0.95, 1.0), c1 = vec3(0.15, 1.0, 0.78), c2 = vec3(0.5, 0.82, 1.0), c3 = vec3(1.0, 0.8, 0.4);
      vec3 a = k < 1.0 ? c0 : k < 2.0 ? c1 : k < 3.0 ? c2 : c3;
      vec3 b = k < 1.0 ? c1 : k < 2.0 ? c2 : k < 3.0 ? c3 : c0;
      return mix(a, b, smoothstep(0.0, 1.0, fract(k)));
    }
    void main() {
      float type = aInfo.x, g = aInfo.y;
      vec3 p = aPos, n = aNorm;
      float alpha = 1.0;
      vec3 couleur = vec3(0.52, 0.48, 1.0);
      float corps = 0.0;                                                // 0 la tête … 1 le buste (épaules, poitrine)
      float foyer = 0.0, onde = 0.0;                                    // (souvenirs qui s'allument)
      float tete = 0.0, traine = 0.0;                                   // (l'impulsion électrique des circuits)
      if (type > 6.05 && type < 6.15) {
        float vitesse = 0.32 + 0.6 * uActivite + 0.3 * uVoix;
        float ph = fract(g + (type > 6.12 ? 0.6 : 0.0) - uTemps * vitesse);   // (les nœuds : à l'arrivée de l'impulsion)
        tete = smoothstep(0.955, 0.993, ph) * (1.0 - smoothstep(0.993, 1.0, ph));
        traine = pow(smoothstep(0.62, 0.993, ph), 3.0) * (1.0 - smoothstep(0.993, 1.0, ph));
        // l'électricité crépite : le tracé tremble un instant au passage de l'impulsion
        float instantC = floor(uTemps * 38.0);
        p += (vec3(hasard(vec3(instantC, g * 517.0, 1.0)), hasard(vec3(instantC, g * 517.0, 2.0)), 0.0) - vec3(0.5, 0.5, 0.0)) * 0.006 * tete;
        corps = smoothstep(-0.98, -1.3, aPos.y);                          // (sur le buste : ils suivent le buste, comme la peau)
        p.y += uRespire * 0.022 * corps;
        p.z += uRespire * 0.018 * corps * smoothstep(-0.6, 0.1, aPos.z);
        p.x *= 1.0 + uRespire * 0.012 * corps;
      }
      if (type < 2.5) {
        corps = smoothstep(-0.98, -1.3, aPos.y);
        // la respiration : les épaules montent un peu, la poitrine s'ouvre
        p.y += uRespire * 0.022 * corps;
        p.z += uRespire * 0.018 * corps * smoothstep(-0.6, 0.1, aPos.z);
        p.x *= 1.0 + uRespire * 0.012 * corps;
        float aileNez = exp(-pow((abs(aPos.x) - 0.075) / 0.04, 2.0) - pow((aPos.y + 0.3) / 0.035, 2.0)) * step(0.45, aPos.z);
        p.x += sign(aPos.x) * aileNez * 0.006 * max(uRespire, 0.0);      // (les narines s'ouvrent à l'inspiration)
        // la bouche s'ouvre : seule la lèvre du bas descend (le menton suit à peine, le reste du visage ne bouge pas)
        float levreBas = smoothstep(-0.485, -0.515, aPos.y) * (1.0 - smoothstep(-0.6, -0.67, aPos.y)) * (1.0 - smoothstep(0.12, 0.2, abs(aPos.x)));
        p.y -= uBouche * g * 0.068 * (0.1 + 0.9 * levreBas);
        if (p.z > 0.3) {                                                // le sourire : coins de la bouche et pommettes qui montent
          float ax = abs(aPos.x), ay = aPos.y;
          // les lèvres s'étirent en courbe : plus on va vers les coins, plus elles montent et s'écartent
          float bande = exp(-pow((ay + 0.56) / 0.085, 2.0)) * (1.0 - smoothstep(0.2, 0.31, ax));
          float courbe = pow(min(ax / 0.187, 1.15), 2.0) * bande;
          float coins = exp(-pow((ax - 0.187) / 0.06, 2.0) - pow((ay + 0.56) / 0.06, 2.0));       // les coins, creusés
          float joues = exp(-pow((ax - 0.32) / 0.12, 2.0) - pow((ay + 0.3) / 0.11, 2.0));        // les pommettes
          float sillon = exp(-pow((ax - 0.27) / 0.05, 2.0) - pow((ay + 0.45) / 0.1, 2.0));       // le pli du sourire
          p += vec3(sign(aPos.x) * (0.026 * courbe + 0.008 * joues),
                    0.05 * courbe + 0.012 * coins + 0.02 * joues + 0.008 * sillon,
                    -0.018 * coins + 0.026 * joues - 0.01 * sillon) * uSourire;
          // la forme des lèvres selon le son : étirées (i, é) ou arrondies et avancées (o, u, ou)
          float zoneBouche = exp(-pow((ay + 0.56) / 0.1, 2.0)) * (1.0 - smoothstep(0.17, 0.29, ax));
          float etire = max(uLevres, 0.0), rond = max(-uLevres, 0.0);
          p.x *= 1.0 + zoneBouche * (0.1 * etire - 0.22 * rond);
          p.z += zoneBouche * 0.032 * rond * (1.0 - smoothstep(0.0, 0.22, ax));
        }
      }
      if (type > 6.2 && type < 6.4) {                                   // les sourcils : levés quand il t'écoute, froncés quand il réfléchit
        float interieur = smoothstep(0.36, 0.14, abs(p.x));
        p.y += uSourcil > 0.0 ? uSourcil * 0.02 * (0.6 + 0.4 * interieur) : uSourcil * 0.03 * interieur;
        p.x += sign(p.x) * min(uSourcil, 0.0) * 0.014 * interieur;
      }
      if (type > 4.5 && type < 5.5)                                     // le sol ondule avec la voix
        p.y += uVoix * 0.03 * smoothstep(0.6, 1.0, sin(length(p.xz) * 4.0 - uTemps * 1.6)) * smoothstep(3.6, 0.3, length(p.xz));
      if (type > 15.5) {                                                // le halo derrière la tête : il vibre avec la voix
        float ang = atan(n.y, n.x);
        float spectre = 0.5 + 0.5 * sin(ang * 3.0 + uTemps * 2.0) * sin(ang * 2.0 - uTemps * 1.4);
        float k = 1.0 + 0.01 * sin(ang * 8.0 + uTemps) + uVoix * (fract(type) > 0.3 ? g * 0.16 * spectre : 0.02);
        p = vec3(p.x * k, 0.1 + (p.y - 0.1) * k, p.z);
      } else if (type > 14.5) {                                         // les éclats du crâne flottent doucement
        float agite = 1.0 + 1.5 * max(uEcart, 0.0);                     // (plus agités quand il réfléchit)
        p += n * 0.012 * agite * sin(uTemps * 0.9 * agite + g * 6.2832) + vec3(0.0, 0.008 * sin(uTemps * 0.6 + g * 12.0), 0.0);
        // ils s'écartent quand il réfléchit fort, se resserrent quand il t'écoute (les plus hauts bougent le plus)
        float haut = clamp((aPos.y - (0.62 + 0.3 * (aPos.z - 0.6))) / 0.3, 0.0, 1.0);
        p += normalize(aPos - vec3(0.0, 0.3, -0.12)) * uEcart * (0.025 + 0.07 * haut);
      } else if (type > 11.5) {                                         // le cerveau respire doucement
        p = vec3(0.0, 0.64, -0.31) + (p - vec3(0.0, 0.64, -0.31)) * (1.0 + 0.012 * sin(uTemps * 1.1));
      } else if (type > 10.5) {                                         // l'anneau qui tourne autour de la tête
        float th = g + uTemps * 0.12;
        vec3 e1 = vec3(1.0, 0.0, 0.0), e2 = vec3(0.0, -0.17, 0.985);
        n = cos(th) * e1 + sin(th) * e2;
        p = vec3(0.0, 0.86, -0.12) + aPos.x * n + vec3(0.0, aPos.y, 0.0);
      } else if (type > 9.95 && type < 10.5) {                           // l'intérieur de la bouche suit la mâchoire
        p.y -= uBouche * g * 0.06;
      } else if (type > 8.5) {                                          // les yeux : le globe tourne pour regarder
        vec3 c = vec3(sign(p.x) * uGlobe.x, uGlobe.y, uGlobe.z);
        if (fract(type) < 0.5) {
          // vers toi : les deux yeux convergent (la caméra est à 4 m, un peu plus haut que les yeux)
          float lacet = uRegard.x * 10.0 - sign(c.x) * 0.058, tangage = -uRegard.y * 14.0 - 0.04;
          vec3 v = p - c;
          v = vec3(v.x * cos(lacet) + v.z * sin(lacet), v.y, -v.x * sin(lacet) + v.z * cos(lacet));
          v = vec3(v.x, v.y * cos(tangage) - v.z * sin(tangage), v.y * sin(tangage) + v.z * cos(tangage));
          p = c + v;
          n = normalize(v);
        }
        float f9 = fract(type);
        if (f9 > 0.5 && f9 < 0.65) p.xy += uRegard * 0.4;              // (le reflet glisse sur la cornée)
        // la paupière supérieure : au clignement, et mi-close (sommeil, rire, concentration ; < 0 : yeux écarquillés)
        float ferme = uPaupiere + (1.0 - uPaupiere) * uMiClos;
        if (f9 < 0.65 && uMiClos > 0.01) {                              // le globe disparaît sous la paupière qui descend
          float dx = clamp((p.x - c.x) / uAmande.x, -1.0, 1.0);
          float bordHaut = uAmande.y * (uAmande.z * sqrt(1.0 - dx * dx) - 0.1) + 0.004 - uMiClos * (1.0 - uPaupiere) * uAmande.y * 1.6;
          alpha *= mix(1.0, smoothstep(bordHaut + 0.003, bordHaut - 0.003, p.y - c.y), smoothstep(0.0, 0.08, uMiClos));
        }
        if (f9 > 0.75) {                                                // la paupière supérieure et les cils descendent au clignement
          vec3 v = p - c;
          float d = ferme * (1.0 - (f9 > 0.85 ? 0.0 : g)) * uAmande.y * 1.6;
          v.y -= d;
          if (f9 < 0.85) { v.z = sqrt(max(0.0, 0.089 * 0.089 - v.x * v.x - v.y * v.y)); n = normalize(v); }
          p = c + v;
        } else if (f9 > 0.65) {
          p.y += uPaupiere * 0.008 + uSourire * 0.009;                  // la paupière inférieure remonte (clignement, sourire)
        }
        vec2 l = (p.xy - c.xy) / uAmande.xy;
        if (l.y < 0.0) l.y /= uAmande.w / 0.92;                        // hors de l'amande : caché par les paupières (l'inférieure est plus haute)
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
      vec3 w = mix(uRot * p, uRotCorps * p, corps), nw = normalize(mix(uRot * n, uRotCorps * n, corps));
      // les interférences : des bandes horizontales décalées, comme un hologramme qui capte mal
      float bandeG = floor((w.y + 2.0) * 22.0), instant = floor(uTemps * 14.0), parasite = 0.0;
      if (uGlitch > 0.001 && hasard(vec3(bandeG, instant, 1.0)) < uGlitch * 0.45) {
        parasite = hasard(vec3(bandeG, instant, 2.0)) - 0.5;
        w.x += parasite * 0.16 * uGlitch;
      }
      vec4 clip = uPV * vec4(w, 1.0);
      gl_Position = clip;
      vec3 vers = normalize(uOeil - w);
      float ndv = dot(nw, vers), bord = 1.0 - abs(ndv);
      float cle = max(dot(nw, normalize(vec3(-0.5, 0.45, 0.75))), 0.0);    // lumière douce, devant à gauche
      float rose = smoothstep(0.1, 0.8, nw.x) * pow(bord, 0.7);             // le liseré rose, côté droit
      float scan = smoothstep(0.035, 0.0, abs(p.y - uFlotte - uScan));     // la ligne de scan qui monte
      if (type > 15.5) {                                  // le halo
        float ang = atan(aNorm.y, aNorm.x);
        couleur = mix(vec3(0.4, 0.8, 1.0), vec3(0.75, 0.4, 1.0), 0.5 + 0.5 * sin(ang * 2.0 + uTemps * 0.5));
        alpha = fract(type) > 0.3 ? (0.03 + 0.9 * uVoix) * (1.0 - 0.6 * g) : 0.12 + 0.45 * uVoix;
      } else if (type > 14.5) {                           // les éclats du crâne : la matière de la peau, bords lumineux
        float f = fract(type);
        couleur = mix(mix(PEAU_OMBRE, PEAU_LUMIERE, 0.55 * cle), ROSE_LISERE, rose);
        float lum = 0.07 + 0.32 * cle + 0.65 * pow(bord, 2.0) + 0.6 * scan;   // (plus doux : les éclats ne volent plus la vedette)
        if (ndv < 0.0) lum *= 0.35;
        float palpite = 0.75 + 0.25 * sin(uTemps * 2.2 + g * 6.2832);                // chaque éclat respire à son rythme
        if (f > 0.5) { couleur = mix(vec3(0.58, 0.36, 1.0), vec3(0.4, 0.75, 1.0), 0.5 + 0.5 * sin(uTemps * 0.7 + g * 9.0)); lum = 0.55 * palpite; }   // la tranche de l'os
        else if (f > 0.2) { couleur = mix(vec3(0.55, 0.8, 1.0), vec3(1.0, 0.45, 0.9), 0.5 + 0.5 * sin(g * 20.0 + uTemps)); lum = 0.9 * palpite; }   // les cassures
        alpha *= lum;
      } else if (type > 11.5) {                           // le cerveau et le réseau neuronal
        vec3 arcEnCiel = clamp(abs(fract(aNorm.y + vec3(0.0, 2.0 / 3.0, 1.0 / 3.0)) * 6.0 - 3.0) - 1.0, 0.0, 1.0);
        vec3 teinteRubrique = mix(arcEnCiel, vec3(0.6, 0.55, 1.0), 0.45);
        // un souvenir qui sert : son neurone s'allume, et une onde de lumière part de lui à travers le réseau
        for (int i = 0; i < 4; i++) {
          vec4 e = uEclairs[i];
          if (e.w < 0.0) continue;
          float dist = length(aPos - e.xyz);
          foyer += exp(-dist * dist / 0.005) * exp(-e.w * 0.5) * smoothstep(0.0, 0.15, e.w);
          onde += exp(-pow((dist - e.w * 0.45) / 0.05, 2.0)) * exp(-e.w * 0.9) + 0.12 * exp(-e.w * 2.5);
        }
        // une vague de lumière qui part du centre du cerveau, plus souvent quand il réfléchit
        float dc = length(aPos - vec3(0.0, 0.64, -0.31));
        float vague = exp(-pow((dc - fract(uTemps * (0.22 + 0.25 * uActivite)) * 0.85) / 0.055, 2.0));
        float eclair = step(0.975 - 0.03 * uActivite, fract(sin(floor(uTemps * 4.0) * 12.9 + aNorm.x * 917.3) * 43758.5));
        if (type < 12.5) {                                // les plis du cortex
          couleur = mix(vec3(0.62, 0.42, 1.0), vec3(0.35, 0.85, 1.0), 0.5 + 0.5 * sin(p.y * 7.0 + p.z * 4.0 + uTemps * 0.6));
          alpha = (0.45 + 0.85 * pow(bord, 1.4)) * (0.8 + 0.2 * sin(uTemps * 1.6 + g * 30.0)) + 0.45 * scan;
          couleur = mix(couleur, vec3(1.0, 0.85, 0.5), min(1.0, onde * 1.5));
          couleur = mix(couleur, vec3(0.75, 1.0, 1.0), 0.6 * vague);
          alpha = alpha * 1.6 + 1.2 * onde + 0.8 * vague;
        } else if (type < 13.5) {                         // les neurones : ils palpitent
          couleur = mix(teinteRubrique, vec3(1.0), 0.25 * aNorm.z);
          alpha = (aNorm.z > 0.5 ? 1.8 : 0.9) * (0.6 + 0.4 * sin(uTemps * (1.6 + uActivite) + aNorm.x * 40.0));
          couleur = mix(couleur, vec3(1.0, 0.9, 0.6), min(1.0, foyer + 0.6 * onde));
          couleur = mix(couleur, vec3(1.0), 0.7 * eclair + 0.4 * vague);              // des éclairs : un neurone qui s'allume d'un coup
          alpha += 3.0 * foyer + 0.8 * onde + 2.5 * eclair + 1.2 * vague;
        } else {                                          // les connexions, et les influx qui y passent
          float influx = smoothstep(0.82, 1.0, fract(g - uTemps * (0.3 + 0.35 * fract(aNorm.x * 7.0)) * (0.7 + uActivite) + aNorm.x));
          couleur = mix(teinteRubrique, vec3(1.0), 0.55 * influx);
          alpha = 0.22 + 0.25 * aNorm.z + influx * (0.7 + 1.2 * aNorm.z) * (0.6 + 0.6 * uActivite);
          couleur = mix(couleur, vec3(1.0, 0.9, 0.6), min(1.0, foyer + onde));
          couleur = mix(couleur, vec3(0.75, 1.0, 1.0), 0.5 * vague);
          alpha += 1.2 * foyer + 0.9 * onde + 0.7 * vague;
        }
      } else if (type > 10.5) {                           // l'anneau : en pointillés, avec ses nœuds
        couleur = mix(vec3(0.4, 0.8, 1.0), vec3(0.72, 0.42, 1.0), 0.5 + 0.5 * sin(g * 2.0));
        float tiret = step(0.3, fract(g * 9.0 / 6.2832 * (aPos.x > 1.18 ? 3.0 : 1.0)));
        alpha = (aPos.z > 0.5 ? 0.9 : 0.28 * tiret) * (ndv > 0.0 ? 1.0 : 0.3);
        alpha *= 1.0 - smoothstep(-0.25, 0.05, w.z) * (1.0 - smoothstep(0.62, 0.95, abs(w.x)));   // devant la tête : caché
      } else if (type > 9.95 && type < 10.5) {             // l'intérieur de la bouche : visible seulement ouverte
        float ouvert = smoothstep(0.08, 0.45, uBouche);
        float milieu = 1.0 - smoothstep(0.05, 0.12, abs(aPos.x));         // (plus sombre vers le fond des joues)
        if (fract(type) > 0.6) { couleur = vec3(0.85, 0.35, 0.7); alpha = 0.18 * ouvert * milieu; }
        else { couleur = vec3(0.85, 0.82, 1.0); alpha = (fract(type) < 0.3 ? 0.32 : 0.2) * ouvert * (0.35 + 0.65 * milieu); }
        if (ndv < 0.0) alpha = 0.0;
      } else if (type > 8.5) {                            // les yeux : ils s'allument quand Néo t'écoute
        if (fract(type) < 0.5) {                          // le globe : la même matière que la peau…
          couleur = mix(LAVANDE, ROSE_LISERE, rose);
          float lum = (0.03 + 0.16 * cle) * (1.0 - smoothstep(0.7, 1.1, g));   // le blanc, discret, qui s'efface vers les coins
          float th = g;                                   // (angle depuis l'axe du regard)
          float azimut = atan(aPos.y - uGlobe.y, aPos.x - sign(aPos.x) * uGlobe.x);
          float pupille = 0.19 * uPupille;                // (elle s'élargit quand il est attentif, se serre au repos)
          if (th < pupille) {                             // … la pupille, sombre
            lum *= 0.12;
          } else if (th < 0.52) {                         // … l'iris : des fibres en rayons, un anneau clair autour de la pupille
            float r = (th - pupille) / (0.52 - pupille);
            float fibres = 0.75 + 0.25 * sin(azimut * 23.0 + 3.0 * sin(azimut * 7.0)) * sin(azimut * 41.0 + r * 4.0);
            couleur = mix(vec3(0.30, 0.22, 0.85), vec3(0.55, 0.85, 1.0), smoothstep(0.55, 0.0, r));   // violet au bord, bleu clair au centre
            couleur = mix(couleur, vec3(0.9, 0.95, 1.0), 0.3 * smoothstep(0.15, 0.0, r));
            couleur = mix(couleur, vec3(0.75, 0.5, 1.0), 0.35 * smoothstep(0.45, 0.6, fibres) * r);   // quelques fibres lilas
            lum = (0.62 + 0.3 * cle) * uYeux * fibres * (1.0 - 0.3 * smoothstep(0.7, 1.0, r));
            lum *= 1.0 + 0.5 * smoothstep(0.25, 0.0, abs(r - 0.18));     // (une couronne lumineuse autour de la pupille)
          } else if (th < 0.58) {                         // … son bord : un anneau sombre et net (le regard plus profond)
            couleur = vec3(0.22, 0.1, 0.55);
            lum = 0.45 * uYeux;
          }
          alpha *= lum;
        } else if (fract(type) > 0.65) {                  // les paupières et les cils
          float f9 = fract(type);
          vec3 c9 = vec3(sign(p.x) * uGlobe.x, uGlobe.y, uGlobe.z);
          float coin = 1.0 - smoothstep(0.55, 1.0, abs((p.x - c9.x) / uAmande.x));   // s'efface vers les coins
          if (f9 > 0.85) {                                // les cils : de fins brins lilas
            couleur = vec3(0.6, 0.5, 1.0);
            alpha *= 0.3 * (0.3 + 0.7 * g) * (0.3 + 0.7 * coin);
          } else {                                        // la peau des paupières
            couleur = mix(mix(PEAU_OMBRE, PEAU_LUMIERE, 0.5 * cle), ROSE_LISERE, rose);
            couleur = mix(couleur, vec3(0.85, 0.4, 1.0), 0.3);                    // un peu de fard violet sur les paupières
            float lum = 0.035 + 0.24 * cle + 0.45 * pow(bord, 2.4);
            if (f9 > 0.75) {
              float trait = smoothstep(0.045, 0.0, g) * coin;                    // le bord des cils : un trait fin
              float pli = smoothstep(0.09, 0.0, abs(g - 0.8)) * 0.12;            // le pli de la paupière
              couleur = mix(couleur, vec3(0.8, 0.75, 1.0), 0.6 * trait);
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
        float frT = fract(type);
        float creux = frT < 0.2 ? frT / 0.099 : (frT > 0.29 && frT < 0.45 ? (frT - 0.3) / 0.099 : 0.0);   // (scan v2 : l'occlusion)
        bool traitLevres = abs(type - 0.655) < 0.01;                  // (0.65 bord extérieur, 0.66 bord intérieur)
        couleur = mix(PEAU_OMBRE, PEAU_LUMIERE, 0.65 * cle * (1.0 - 0.6 * corps));   // violet dans l'ombre, lavande dans la lumière
        couleur = mix(couleur, ROSE_LISERE, rose);
        float teinteLevres = dansLevres(aPos);                          // les lèvres : orchidée
        couleur = mix(couleur, vec3(0.88, 0.45, 1.0), 0.6 * teinteLevres);
        // le modelé du visage (zones mesurées sur le scan) : ce qui avance prend la lumière, ce qui se creuse s'assombrit
        float face = step(0.35, aPos.z) * (1.0 - corps);
        float axv = abs(aPos.x);
        float pommette = exp(-pow((axv - 0.33) / 0.09, 2.0) - pow((aPos.y + 0.2) / 0.07, 2.0)) * face;
        float arete = exp(-pow(aPos.x / 0.025, 2.0)) * smoothstep(-0.02, -0.08, aPos.y) * (1.0 - smoothstep(-0.26, -0.3, aPos.y)) * face;
        float front = exp(-pow(aPos.x / 0.16, 2.0) - pow((aPos.y - 0.25) / 0.12, 2.0)) * face;
        float menton = exp(-pow(aPos.x / 0.07, 2.0) - pow((aPos.y + 0.7) / 0.035, 2.0)) * face;
        float gloss = exp(-pow(aPos.x / 0.05, 2.0) - pow((aPos.y + 0.545) / 0.012, 2.0)) * face;    // le reflet de la lèvre du bas
        float sillonNez = exp(-pow((axv - 0.15 - 0.33 * (-0.33 - aPos.y)) / 0.018, 2.0)) * smoothstep(-0.29, -0.34, aPos.y) * (1.0 - smoothstep(-0.46, -0.5, aPos.y)) * face;
        float orbite = exp(-pow((axv - 0.24) / 0.12, 2.0) - pow((aPos.y - 0.03) / 0.04, 2.0)) * face;   // sous le sourcil, l'orbite se creuse
        float tempe = exp(-pow((axv - 0.47) / 0.06, 2.0) - pow((aPos.y - 0.02) / 0.12, 2.0)) * face;
        couleur = mix(couleur, vec3(0.95, 0.55, 1.0), 0.35 * pommette);   // un peu de rose sur les pommettes
        couleur = mix(couleur, LAVANDE, 0.5 * (arete + front + menton) + 0.8 * gloss);
        float narines = smoothstep(0.2, 0.1, abs(aPos.x)) * smoothstep(0.1, 0.03, abs(aPos.y + 0.3)) * step(0.4, aPos.z);
        float sousOeil = exp(-pow((abs(aPos.x) - 0.234) / 0.1, 2.0) - pow((aPos.y + 0.1) / 0.035, 2.0)) * step(0.35, aPos.z);
        float lum = 0.045 + 0.34 * cle + (0.6 * pow(bord, 3.0) + 1.1 * smoothstep(0.85, 0.97, bord)) * (1.0 - 0.45 * narines) * (1.0 - 0.6 * sousOeil);   // intérieur sombre, contour net
        lum += 0.07 * narines;                                            // (les narines : une ombre douce, pas deux trous)
        lum *= 1.0 + 0.3 * teinteLevres;
        lum *= (1.0 + 0.45 * pommette + 0.5 * arete + 0.25 * front + 0.35 * menton + 1.2 * gloss) * (1.0 - 0.45 * sillonNez) * (1.0 - 0.3 * orbite) * (1.0 - 0.25 * tempe);
        // les tendons du cou (de derrière l'oreille jusqu'au creux du cou) : à peine visibles, nets quand la tête tourne
        float zoneCou = smoothstep(-0.62, -0.72, aPos.y) * (1.0 - smoothstep(-1.12, -1.22, aPos.y)) * step(-0.15, aPos.z);
        float tendon = exp(-pow((abs(aPos.x) - (0.05 + 0.5 * (aPos.y + 1.15))) / 0.028, 2.0)) * zoneCou;
        float tire = clamp(abs(uCou) * 2.2, 0.0, 1.0) * (sign(aPos.x) * uCou < 0.0 ? 1.0 : 0.35);
        lum *= 1.0 + 0.7 * tendon * (0.2 + tire);
        // les oreilles : un modelé doux plutôt qu'un anneau lumineux
        float oreille = smoothstep(0.55, 0.66, abs(aPos.x)) * exp(-pow((aPos.y + 0.15) / 0.22, 2.0) - pow((aPos.z + 0.2) / 0.24, 2.0)) * (1.0 - corps);
        lum = mix(lum, 0.04 + 0.36 * cle + 0.7 * pow(bord, 2.6), 0.75 * oreille);
        if (aPos.z > 0.45) {                                              // le relief de la bouche (mesuré sur le scan)
          float ax = abs(aPos.x);
          float jonction = exp(-pow((aPos.y + 0.495 + 1.65 * aPos.x * aPos.x) / 0.013, 2.0)) * (1.0 - smoothstep(0.13, 0.19, ax));
          float sousLevre = exp(-pow((aPos.y + 0.63) / 0.025, 2.0)) * (1.0 - smoothstep(0.06, 0.16, ax));     // le creux du menton
          float philtrum = exp(-pow((ax - 0.035) / 0.012, 2.0)) * smoothstep(-0.41, -0.37, aPos.y) * (1.0 - smoothstep(-0.34, -0.31, aPos.y));
          lum *= (1.0 - 0.8 * jonction) * (1.0 - 0.35 * sousLevre) * (1.0 + 0.35 * philtrum);
        }
        if (type > 0.5 && type < 1.5 && !traitLevres) lum *= 0.95;        // méridiens un peu plus discrets (la grille se lit dans les deux sens)
        if (type > 1.5) lum *= 0.25 + 0.55 * step(0.93, fract(hasard(p) + uTemps * 0.15));   // poussière qui scintille (discrète)
        float flux = smoothstep(0.82, 1.0, fract(p.y * 2.2 - uTemps * 0.35)); // une onde de lumière qui parcourt la tête
        lum *= 1.0 + 0.45 * flux;
        lum *= 1.0 - 0.6 * smoothstep(0.08, 0.75, creux);                // les creux (narines, coins des yeux, oreilles, sous le menton)
        float reflet = pow(max(dot(nw, normalize(normalize(vec3(-0.5, 0.45, 0.75)) + vers)), 0.0), 26.0);
        lum += 0.11 * reflet * (1.0 - corps) * (1.0 - creux);            // un reflet doux (front, arête du nez, pommettes)
        lum = pow(max(lum, 0.0), 1.1) * 1.4;                            // (plus de contraste : des lignes plus nettes)
        if (ndv < 0.0) lum *= 0.22;                                       // l'arrière, vu à travers
        if (traitLevres) {                                                // le contour des lèvres : un trait fin, rosé
          couleur = vec3(0.9, 0.6, 1.0);
          float centre = 0.5 + 0.5 * exp(-pow(aPos.x / 0.09, 2.0));
          lum = ndv > 0.0 ? 0.26 * centre * smoothstep(0.185, 0.11, abs(aPos.x)) : 0.0;
          if (type > 0.655) { couleur = vec3(0.5, 0.3, 0.85); lum *= 0.5 + 0.8 * min(1.0, uBouche * 3.0); }   // la fente : discrète fermée, plus nette ouverte
        }
        lum += 0.7 * scan;
        alpha *= 1.5 * lum * smoothstep(-1.8, -1.25, p.y - uFlotte)      // le buste s'efface vers le bas… (×1,5 : des points plus fins)
               * (1.0 - corps * smoothstep(0.55, 1.05, abs(p.x)));             // … et vers le bout des épaules
      } else if (type > 4.5 && type < 5.5) {             // le sol
        float onde = uVoix * smoothstep(0.6, 1.0, sin(length(p.xz) * 4.0 - uTemps * 1.6));   // peu d'ondes, lentes, au rythme de sa voix
        alpha = (0.2 + 0.9 * onde) * smoothstep(3.6, 0.7, length(p.xz));
        couleur = mix(vec3(0.38, 0.38, 0.9), vec3(0.85, 0.5, 1.0), onde);
      } else if (type > 6.32 && type < 6.4) {            // les poils des sourcils : fins, plus clairs vers la pointe
        couleur = mix(vec3(0.46, 0.34, 0.95), vec3(0.6, 0.62, 1.0), g);
        alpha = (ndv > 0.0 ? 0.013 : 0.002) * (1.0 - 0.5 * g);
      } else if (type > 6.05 && type < 6.15) {           // les circuits des tempes : une impulsion qui court
        float eveil = 0.35 + 0.65 * max(uActivite, uVoix);
        float teinte = floor(g * 0.5) + 0.5 + 0.5 * sin(uTemps * 0.25 + floor(g * 0.5) * 1.7);   // (elle glisse vers la suivante)
        vec3 vive = mix(couleurCircuit(teinte), LAVANDE, 0.35);              // (adoucie : en accord avec la peau)
        float crepite = 0.6 + 0.4 * hasard(vec3(floor(uTemps * 26.0), g * 311.0, 4.0));
        float etincelle = step(0.997, hasard(vec3(floor(uTemps * 9.0), floor(g * 45.0), 3.0)));   // un arc, de temps en temps
        couleur = mix(mix(vec3(0.1, 0.72, 0.95), vive, 0.45), vive, min(1.0, traine * 1.6 + etincelle));   // (chaque tracé a sa teinte)
        couleur = mix(couleur, vec3(0.95, 0.98, 1.0), 0.3 * tete);           // (la tête de l'impulsion : presque blanche)
        if (type > 6.12) alpha = 0.06 + 0.13 * eveil * (0.5 + 0.5 * sin(uTemps * 2.0 + g * 20.0)) + 1.1 * tete * eveil;   // le nœud s'allume à l'arrivée
        else alpha = 0.075 + ((0.45 * traine + 1.15 * tete) * crepite + 0.6 * etincelle) * eveil;
        alpha = alpha * (ndv > 0.0 ? 1.0 : 0.04) + 0.3 * scan;
        alpha *= smoothstep(-1.85, -1.4, aPos.y) * (1.0 - step(aPos.y, -1.0) * smoothstep(0.75, 1.1, abs(aPos.x)));   // (le buste s'efface)
      } else if (type > 6.42 && type < 6.48) {           // le relief des oreilles : l'ourlet net, le pli intérieur discret
        couleur = mix(vec3(0.78, 0.7, 1.0), vec3(0.58, 0.48, 0.98), g);
        bool nez = type > 6.455;
        alpha = (ndv > -0.15 ? 1.0 : 0.08) * (g < 0.5 ? (nez ? 0.2 : 0.45) : (nez ? 0.07 : 0.22)) * (0.55 + 0.45 * cle + 0.6 * pow(bord, 2.0)) + 0.3 * scan;
      } else if (type > 5.5 && type < 6.5) {             // lumières cyan (circuits, anneaux)
        couleur = vec3(0.5, 0.75, 1.0);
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
        couleur = mix(couleur, vec3(0.8, 0.8, 1.0), 0.4);
        if (type > 3.5) alpha *= 1.0 + 2.0 * uVoix;                    // les poussières s'allument quand il parle
      }
      if (parasite != 0.0) couleur = parasite > 0.0 ? vec3(1.0, 0.25, 0.7) : vec3(0.2, 0.7, 1.0);   // (bande parasitée)
      if (uGlitch > 0.001) alpha *= 1.0 - 0.5 * uGlitch * step(0.8, hasard(vec3(instant, bandeG, 3.0)));
      if (uLigne > 0.5) alpha *= 0.5;                                  // (les lignes continues : fines, un peu moins fortes)
      vLigne = uLigne;
      vCouleur = mix(couleur, uTeinte, uMelange) * alpha * uLumiere * uAmbiance;
      gl_PointSize = uTaille * (type > 15.5 ? 1.0 : type > 14.5 ? 1.3 : type > 3.5 && type < 4.5 ? 1.8 : type > 5.5 && type < 7.5 ? 1.35 : type > 13.5 ? 1.15 : type > 12.5 ? (aNorm.z > 0.5 ? 3.2 : 2.0) * (1.0 + 1.6 * min(1.0, foyer)) : type > 11.5 ? 0.85 : type > 10.5 ? (aPos.z > 0.5 ? 1.6 : 1.0) : type > 8.5 ? 0.8 : type < 2.5 ? 0.72 : 1.0) * (4.5 / clip.w);   // (la peau : des lignes fines et nettes)
      if (uPasse > 0.5) {                                 // passe de profondeur : seule la peau, en gros points, un peu reculée
        if (type > 2.5 || abs(type - 0.655) < 0.01) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); gl_PointSize = 1.0; }
        else { gl_Position = uPV * vec4(w + normalize(w - uOeil) * 0.07, 1.0); gl_PointSize *= 2.6; }
      }
    }`;
  const FRAGMENTS = `
    precision mediump float;
    varying vec3 vCouleur;
    varying float vLigne;
    void main() {
      if (vLigne > 0.5) { gl_FragColor = vec4(vCouleur, max(vCouleur.r, max(vCouleur.g, vCouleur.b))); return; }   // (les lignes : un trait plein)
      vec2 d = gl_PointCoord - 0.5;
      float r = dot(d, d);
      if (r > 0.25) discard;
      float coeur = exp(-r * 30.0), disque = smoothstep(0.25, 0.13, r);   // (un bord franc : des traits nets)
      vec3 c = vCouleur * (0.6 * coeur + 0.85 * disque) * 1.3;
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
  const tamponLignesGL = gl.createBuffer();
  let lignesPretes = false, lignesEnvoyees = 0;
  const tamponPoints = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, tamponPoints);
  gl.bufferData(gl.ARRAY_BUFFER, donnees.byteLength, gl.DYNAMIC_DRAW);
  const attribut = (nom, taille, decalage) => {
    const a = gl.getAttribLocation(programme, nom);
    gl.enableVertexAttribArray(a);
    gl.vertexAttribPointer(a, taille, gl.FLOAT, false, PAR_POINT * 4, decalage);
  };
  const attributs = () => { attribut("aPos", 3, 0); attribut("aNorm", 3, 12); attribut("aInfo", 2, 24); };
  attributs();
  const u = {};
  for (const nom of ["uAmande", "uPupille", "uRotCorps", "uRespire", "uMiClos", "uGlitch", "uEcart", "uLumiere", "uEclairs", "uPV", "uRot", "uTemps", "uBouche", "uScan", "uTaille", "uFlotte", "uMelange", "uTeinte", "uOeil", "uRegard", "uPaupiere", "uYeux", "uActivite", "uGlobe", "uPasse", "uSourcil", "uSourire", "uVoix", "uLevres", "uCou", "uAmbiance", "uLigne"]) {
    u[nom] = gl.getUniformLocation(programme, nom);
  }
  gl.enable(gl.DEPTH_TEST);              // la peau cache ce qui est derrière elle (passe de profondeur)
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.ONE, gl.ONE);          // les points s'additionnent : effet de lumière

  // La caméra (matrices écrites à la main : pas de bibliothèque)
  const OEIL = [0, 0.16, 4.85], CIBLE = [0, -0.3, 0];   // (un peu en retrait : on voit les épaules)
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
      const compte = new Map(), ids = new Map(), liste = await r.json();
      for (const s of liste) {
        const rub = s.rubrique || "non classé";
        compte.set(rub, (compte.get(rub) || 0) + 1);
        if (!ids.has(rub)) ids.set(rub, []);
        ids.get(rub).push(s.id);
      }
      rubriques = [...compte].sort((a, b) => a[0].localeCompare(b[0], "fr"));
      idsParRubrique = ids;
      listeSouvenirs = liste.map((s) => ({ id: s.id, mots: motsCles(s.texte || "") })).filter((s) => s.mots.size);
    } catch {
      if (rubriquesConnues) return;                                 // (on garde le réseau d'avant)
      rubriques = DEMO;                                             // hors ligne : un réseau d'exemple
    }
    const empreinte = JSON.stringify(rubriques) + JSON.stringify([...idsParRubrique]);
    if (empreinte === empreinteReseau) return;
    empreinteReseau = empreinte;
    rubriquesConnues = rubriques;
    reconstruireReseau();
  }
  lireSouvenirs();
  setInterval(lireSouvenirs, 45000);
  const fichierScan = toile.dataset.scan || "/avatar-tete.bin";
  const fichierLignes = fichierScan.replace("avatar-tete", "avatar-lignes");
  Promise.all([
    fetch(fichierScan).then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); }),
    fetch(fichierLignes).then((r) => (r.ok ? r.arrayBuffer() : null)).catch(() => null),   // (sans lignes : les points seuls)
  ])
    .then(([tampon, tamponLignes]) => { fabrique = fabriquer(lireScan(tampon), tamponLignes ? lireLignes(tamponLignes) : []); })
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
  let sourcil = 0, sourire = 0, voixFond = 0, levres = 0, ecart = 0, pupille = 1, phaseRespire = 0, teteRegard = 0, teteCible = 0;
  const RESPIRE_TEST = parametres.has("avatar_respire") ? Number(parametres.get("avatar_respire")) : 0;
  const ECART_TEST = parametres.has("avatar_ecart") ? Number(parametres.get("avatar_ecart")) : null;
  // (matrices 3×3 rangées par lignes ; colonnes() les met dans l'ordre attendu par WebGL)
  const rotY = (a) => [Math.cos(a), 0, Math.sin(a), 0, 1, 0, -Math.sin(a), 0, Math.cos(a)];
  const rotX = (a) => [1, 0, 0, 0, Math.cos(a), -Math.sin(a), 0, Math.sin(a), Math.cos(a)];
  const rotZ = (a) => [Math.cos(a), -Math.sin(a), 0, Math.sin(a), Math.cos(a), 0, 0, 0, 1];
  const produit = (a, b) => [0, 1, 2].flatMap((l) => [0, 1, 2].map((c) => a[l * 3] * b[c] + a[l * 3 + 1] * b[3 + c] + a[l * 3 + 2] * b[6 + c]));
  const colonnes = (m) => [m[0], m[3], m[6], m[1], m[4], m[7], m[2], m[5], m[8]];
  let regard = [0, 0], saccade = [0, 0], prochaineSaccade = 0, clin = -1e9, prochainClin = performance.now() + 3000, yeuxAllumes = 0.4;

  // ---------- Les émotions : lues dans ce que Néo dit (et un peu dans ce que tu lui dis) ----------
  // Chaque phrase est lue au moment où il la prononce : son visage change avec elle.
  const sansAccents = (t) => t.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
  const EMOTIONS = {
    //            sourcils, sourire, paupières (mi-closes > 0, écarquillées < 0), tête penchée sur le côté, tête baissée
    joie:      { sourcil: 0.45, sourire: 1.0, miClos: 0.12, roulis: 0.03, baisse: -0.02 },
    amuse:     { sourcil: 0.3, sourire: 1.15, miClos: 0.3, roulis: 0.05, baisse: -0.03 },
    surpris:   { sourcil: 1.25, sourire: 0.15, miClos: -0.18, roulis: 0.0, baisse: -0.04 },
    desole:    { sourcil: 0.55, sourire: -0.35, miClos: 0.18, roulis: 0.06, baisse: 0.05 },
    concentre: { sourcil: -0.55, sourire: 0.05, miClos: 0.14, roulis: 0.0, baisse: 0.03 },
    curieux:   { sourcil: 0.6, sourire: 0.3, miClos: -0.05, roulis: 0.09, baisse: 0.0 },
  };
  const INDICES = [
    ["amuse", 3, /\b(ha ?ha|ah ?ah|hi ?hi|he ?he|mdr|ptdr|lol)\b|😂|🤣|😆|😜|😝/],
    ["amuse", 1.5, /\b(blague|marrant|drole|rigol\w*|humour|plaisant\w*|farceur)\b|😄|😁|😉/],
    ["joie", 1.5, /\b(super|genial|parfait|top|bravo|chouette|ravie?|trop bien|excellent\w*|youpi|felicitations|bonne nouvelle|formidable|magnifique|adore|heureu\w*|content\w*|cool)\b|😊|🙂|❤|🎉|🥳/],
    ["surpris", 2, /\b(oh|waouh|wow|ouah|ouahou|incroyable|serieux ?\?|vraiment ?\?|pas possible|dingue|etonnant|impressionnant|fou)\b|😮|😲|😯|\?!|!\?/],
    ["desole", 2, /\b(desolee?|dommage|malheureusement|triste|navree?|aie|courage|mince|zut|oups|helas|regrette|pas de chance)\b|😔|😢|😞|🥺/],
    ["concentre", 1, /\b(voyons|attends|je regarde|je verifie|je cherche|calcul\w*|hmm+|euh|etape|d'abord|ensuite|precisement|analyse)\b/],
  ];
  function lireEmotion(texte) {
    const t = sansAccents(texte || "");
    if (!t.trim()) return null;
    const score = {};
    for (const [nom, poids, motif] of INDICES) if (motif.test(t)) score[nom] = (score[nom] || 0) + poids;
    const exclamations = (t.match(/!/g) || []).length;
    if (exclamations) { score.joie = (score.joie || 0) + 0.6 * Math.min(2, exclamations); }
    if (/\?\s*$/.test(t.trim()) && !score.surpris) score.curieux = (score.curieux || 0) + 1.2;
    const meilleur = Object.entries(score).sort((a, b) => b[1] - a[1])[0];
    if (!meilleur || meilleur[1] < 1) return null;
    return { nom: meilleur[0], force: Math.min(1, 0.45 + meilleur[1] * 0.2), rire: /\b(ha ?ha|ah ?ah|hi ?hi|mdr|ptdr)\b|😂|🤣|😆/.test(t) };
  }
  let emotion = null;                         // { nom, force, debut, fin }
  const emo = { sourcil: 0, sourire: 0, miClos: 0, roulis: 0, baisse: 0 }, poidsEmotion = { v: 0 };
  function ressentir(texte, duree = 4500, attenuation = 1) {
    const e = lireEmotion(texte);
    if (!e) return;
    const maintenant = performance.now();
    emotion = { nom: e.nom, force: e.force * attenuation, debut: maintenant, fin: maintenant + duree,
                cote: emotion && maintenant - emotion.fin < 3000 ? emotion.cote : Math.random() < 0.5 ? -1 : 1 };
    if (e.rire && attenuation >= 1) rireDepuis = maintenant;
  }
  if (parametres.has("avatar_emotion")) {                              // (tests : ?avatar_emotion=joie|amuse|surpris|desole|concentre|curieux)
    emotion = { nom: parametres.get("avatar_emotion"), force: 1, debut: -1e9, fin: 1e15, cote: 1 };
  }

  // ---------- Les gestes : rire, hochement de tête ----------
  let rireDepuis = -1e9, hocheDepuis = -1e9, dernierHochement = 0, longueurDirect = 0;
  // micro-expressions : sourcils sur les mots appuyés, petit « oui » de la tête en fin de phrase ;
  // quand tu parles : il se penche un peu vers toi, ses sourcils réagissent au fil de tes mots
  let accentDepuis = -1e9, niveauLisse = 0, petitHocheDepuis = -1e9, dernierPetitHoche = 0;
  let ecouteDepuis = -1e9, motDepuis = -1e9, longueurMots = 0, penche = 0;
  if (parametres.has("avatar_rire")) rireDepuis = 1e15;                // (tests : rire figé à son milieu)
  function geste(maintenant) {                // → { baisse, saut, rire } : décalages de la tête
    let baisse = 0, saut = 0, rire = 0;
    const tr = (maintenant - rireDepuis) / 1000;
    if (rireDepuis === 1e15) { rire = 1; saut = 0.012; }
    else if (tr >= 0 && tr < 1.6) {          // le rire : la tête sursaute en petites secousses, les yeux se plissent
      rire = Math.sin(Math.min(1, tr / 0.2) * Math.PI / 2) * (1 - lisse(1.0, 1.6, tr));
      saut = rire * 0.014 * Math.abs(Math.sin(tr * Math.PI * 6.5));
      baisse -= rire * 0.04;
    }
    const th = (maintenant - hocheDepuis) / 1000;
    if (th >= 0 && th < 0.9) baisse += 0.075 * Math.sin((th / 0.45) * Math.PI) * (1 - th / 0.9);   // deux petits « oui »
    const tp = (maintenant - petitHocheDepuis) / 1000;
    if (tp >= 0 && tp < 0.6) baisse += 0.03 * Math.sin((tp / 0.6) * Math.PI);                     // un « oui » discret
    return { baisse, saut, rire };
  }

  // ---------- La somnolence : sans rien faire pendant un moment, il s'assoupit ----------
  const DELAI_SOMMEIL = 3 * 60 * 1000;
  let derniereActivite = performance.now(), sommeil = 0, etatPrecedent = "";
  const SOMMEIL_TEST = parametres.has("avatar_sommeil") ? Number(parametres.get("avatar_sommeil")) : null;
  const reveiller = () => {
    if (sommeil > 0.3) { clin = performance.now(); prochainClin = clin + 380; }   // il se réveille : il cligne deux fois
    derniereActivite = performance.now();
  };
  window.addEventListener("pointermove", reveiller, { passive: true });
  window.addEventListener("keydown", reveiller);

  // ---------- Les interférences (connexion perdue, erreur, et de temps en temps, un petit grésillement) ----------
  let horsLigne = false, glitchPic = 0, gresillementJusqua = 0, prochainGresillement = performance.now() + 20000 + Math.random() * 40000;
  const GLITCH_TEST = parametres.has("avatar_glitch") ? Number(parametres.get("avatar_glitch")) : null;
  window.addEventListener("neo-connexion", (e) => { horsLigne = !e.detail.enLigne; if (horsLigne) glitchPic = 1; });

  // ---------- Les souvenirs qui s'allument quand ils servent ----------
  const MOTS_VIDES = new Set(("avec dans pour sans sous chez vers mais donc puis alors comme quand quoi tout tous toute toutes "
    + "elle elles ils nous vous leur leurs cette ceux celle celui cela ceci sont etait etre avoir fait faire plus moins tres "
    + "bien aussi encore deja jamais toujours rien quelque chose ainsi autre autres meme memes peut veut aime aimes aimer "
    + "florian neo souvenir parce depuis avant apres pendant entre leur notre votre mien tien sien").split(" "));
  function motsCles(texte) {
    const mots = new Set();
    for (const m of sansAccents(texte).split(/[^a-z0-9]+/)) {
      if (m.length < 4 || MOTS_VIDES.has(m)) continue;
      mots.add(m.length > 5 ? m.slice(0, 6) : m.replace(/s$/, ""));   // (racine grossière : pluriels, conjugaisons)
    }
    return mots;
  }
  const eclairs = [];                         // { pos, debut }
  const ECLAIRS_TEST = parametres.has("avatar_eclair");                // (tests : quelques souvenirs allumés)
  function allumer(pos, maintenant = performance.now()) {
    if (!pos) return;
    if (eclairs.some((e) => e.pos === pos && maintenant - e.debut < 2500)) return;
    eclairs.push({ pos, debut: maintenant });
    while (eclairs.length > 4) eclairs.shift();
  }
  function souvenirsEvoques(texte, maximum = 2) {
    const mots = motsCles(texte);
    if (!mots.size) return;
    const trouves = [];
    for (const s of listeSouvenirs) {
      let communs = 0;
      for (const m of s.mots) if (mots.has(m)) communs++;
      const score = communs / Math.min(5, s.mots.size);
      if (communs >= 2 || (communs >= 1 && s.mots.size <= 2)) if (score >= 0.34) trouves.push([score, s.id]);
    }
    trouves.sort((a, b) => b[0] - a[0]).slice(0, maximum).forEach(([, id], k) => {
      setTimeout(() => allumer(placeSouvenir.get(id)), k * 350);
    });
  }

  // ---------- Ce qui se passe (annonces du serveur, relayées par app.js) ----------
  let vocalEnCours = false, phraseEcrite = "";
  window.addEventListener("neo-evenement", (e) => {
    const a = e.detail || {};
    if (a.type !== "voix_enveloppe" && a.type !== "latence") derniereActivite = performance.now();
    switch (a.type) {
      case "message_utilisateur":
        vocalEnCours = Boolean(a.vocal); phraseEcrite = ""; longueurDirect = 0; longueurMots = 0;
        ressentir(a.texte, 3500, 0.6);       // il compatit déjà pendant qu'il réfléchit
        souvenirsEvoques(a.texte, 1);
        break;
      case "texte":                          // à l'écrit : on lit ses phrases à mesure qu'elles arrivent
        if (vocalEnCours) break;
        phraseEcrite += a.morceau || "";
        if (/[.!?…]\s*$|\n/.test(phraseEcrite) || phraseEcrite.length > 220) {
          ressentir(phraseEcrite);
          souvenirsEvoques(phraseEcrite);
          phraseEcrite = "";
        }
        break;
      case "hochement":
        hocheDepuis = performance.now();
        break;
      case "transcription_direct":           // tu parles : il se penche vers toi, réagit à tes mots, acquiesce parfois
        ecouteDepuis = performance.now();
        if ((a.texte || "").length > longueurMots + 12) { motDepuis = ecouteDepuis; longueurMots = (a.texte || "").length; }
        if ((a.texte || "").length > longueurDirect + 30 && performance.now() - dernierHochement > 6000 && Math.random() < 0.5) {
          hocheDepuis = dernierHochement = performance.now();
        }
        if ((a.texte || "").length > longueurDirect + 30) longueurDirect = (a.texte || "").length;
        break;
      case "souvenir_ajoute":                // un nouveau souvenir : le réseau se reconstruit, puis il s'allume
        lireSouvenirs().then(() => {
          const cible = motsCles(a.fait || "");
          const s = listeSouvenirs.find((x) => x.mots.size === cible.size && [...x.mots].every((m) => cible.has(m)));
          if (s) allumer(placeSouvenir.get(s.id));
        });
        break;
      case "souvenir_oublie":
      case "souvenir_classe":
        lireSouvenirs();
        break;
      case "erreur":
        glitchPic = 1;
        break;
      case "avertissement":
        glitchPic = Math.max(glitchPic, 0.5);
        break;
    }
  });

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
      const lecture = { id, debut: maintenant, pauseDepuis: null, enveloppe: null, voyelles: voyelles(e.detail.texte) };
      voixEnCours = lecture;
      if (e.detail.texte) {              // la phrase qui commence : son émotion, les souvenirs qu'elle évoque
        ressentir(e.detail.texte);
        souvenirsEvoques(e.detail.texte);
      }
      if (e.detail.flux) {               // voix en flux : l'enveloppe arrivera morceau par morceau
        Object.assign(lecture, { enveloppe: [], forme: [], fort: 0.06, milieu: null, ecart: 0.15 });
      } else {
        enveloppeDe(id).then((a) => {
          if (!a) return;
          const essai = { enveloppe: a.env };                  // on compte d'avance ses syllabes
          suivreSyllabes(essai, a.env.length);
          Object.assign(lecture, { enveloppe: a.env, forme: a.forme, nbSyllabes: essai.syllabes ? essai.syllabes.k + 1 : 0 });
        }).catch(() => {});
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
      if (maintenant - dernierPetitHoche > 4000 && Math.random() < 0.6) petitHocheDepuis = dernierPetitHoche = maintenant;
    }
  });
  // ---------- Les lèvres selon le texte prononcé ----------
  // On connaît la phrase dite : on en tire la suite de ses voyelles (a, é, i, o, ou...) et les consonnes qui
  // ferment la bouche (m, b, p). Chaque « bosse » du volume de la voix est une syllabe : on lui donne sa voyelle.
  const VISEMES = {                   // forme : -1 arrondie … +1 étirée ; ouverture de la mâchoire
    a: { forme: 0.15, ouv: 1.15 }, e: { forme: 0, ouv: 0.75 }, é: { forme: 0.65, ouv: 0.75 }, i: { forme: 0.95, ouv: 0.6 },
    o: { forme: -0.65, ouv: 0.9 }, u: { forme: -1, ouv: 0.5 }, ou: { forme: -1, ouv: 0.55 }, an: { forme: -0.25, ouv: 0.95 },
    on: { forme: -0.75, ouv: 0.7 }, in: { forme: 0.4, ouv: 0.8 },
  };
  const MOTIF_VOYELLES = /eau|au|ou|oû|où|oi|oy|ain|ein|aim|ai|ei|an|am|en|em|on|om|in|im|un|eu|œu|[aàâ]|[éèêë]|[iîïy]|[oô]|[uûü]|e/gy;
  function voyelles(texte) {
    const liste = [];
    for (const mot of (texte || "").toLowerCase().split(/[^a-zàâäéèêëîïôöùûüçœ]+/)) {
      if (!mot) continue;
      let consonnes = "", dansLeMot = 0;
      for (let i = 0; i < mot.length;) {
        MOTIF_VOYELLES.lastIndex = i;
        const m = MOTIF_VOYELLES.exec(mot);
        if (!m) { consonnes += mot[i]; i++; continue; }
        let v = m[0];
        const suivant = mot[i + v.length] || "";
        const nasale = /^(an|am|en|em|on|om|in|im|un|ain|ein|aim)$/.test(v);
        if (v[0] === "u" && /[qg]$/.test(consonnes)) { consonnes += "u"; i++; continue; }   // « qu », « gu » : pas de voyelle
        if (nasale && /[aeiouyéèêàâîôûnm]/.test(suivant)) {     // « a-n » suivi d'une voyelle (ou « nn ») : pas une nasale
          v = v[0] === "a" && v.length === 3 ? "ai" : v.slice(0, -1);
        }
        i += v.length;
        const fin = i >= mot.length || (i === mot.length - 1 && mot[i] === "s");
        if (v === "e" && fin && dansLeMot) { consonnes = ""; continue; }   // le « e » muet en fin de mot
        const cle = { eau: "o", au: "o", ou: "ou", "oû": "ou", "où": "ou", oi: "a", oy: "a", ai: "é", ei: "é", eu: "e", "œu": "e",
                      an: "an", am: "an", en: "an", em: "an", on: "on", om: "on", in: "in", im: "in", un: "in", ain: "in", ein: "in", aim: "in",
                      à: "a", â: "a", é: "é", è: "é", ê: "é", ë: "é", î: "i", ï: "i", y: "i", ô: "o", û: "u", ü: "u" }[v] || v;
        liste.push({ ...(VISEMES[cle] || VISEMES.e), ferme: /[mbp]/.test(consonnes) ? 1 : /[fv]/.test(consonnes) ? 0.6 : 0 });
        dansLeMot++;
        consonnes = "";
      }
    }
    return liste;
  }
  // Le suivi des syllabes dans le volume : une montée puis une descente = une syllabe
  function suivreSyllabes(l, jusqua) {
    const env = l.enveloppe;
    if (!env) return;
    const s = l.syllabes || (l.syllabes = { i: 0, k: 0, phase: "monte", max: 0, min: 1, aFrames: [] });
    const moyenne = (i) => (env[Math.max(0, i - 1)] + env[i] + env[Math.min(env.length - 1, i + 1)]) / 3;
    for (; s.i <= Math.min(jusqua, env.length - 2); s.i++) {
      const v = moyenne(s.i);
      if (s.phase === "monte") {
        s.max = Math.max(s.max, v);
        if (s.max > 0.22 && v < s.max * 0.72) { s.phase = "descend"; s.min = v; }
      } else {
        s.min = Math.min(s.min, v);
        if (v > s.min + 0.12 && v > s.min * 1.5) { s.phase = "monte"; s.max = v; s.k++; }
      }
      s.aFrames[s.i] = s.k * 2 + (s.phase === "descend" ? 1 : 0);
    }
  }
  function visemeVoix(maintenant) {   // { forme, ouv } selon le texte, ou null
    const v = voixEnCours;
    if (!v || !v.voyelles || !v.voyelles.length || !v.enveloppe || v.pauseDepuis !== null) return null;
    const i = Math.floor((maintenant - v.debut + 40) / PAS_ENVELOPPE);
    if (i < 0) return null;
    suivreSyllabes(v, i);
    const code = v.syllabes.aFrames[Math.min(i, v.syllabes.aFrames.length - 1)];
    if (code === undefined) return null;
    const k = Math.floor(code / 2), descend = code % 2 === 1;
    // en mode fichier on connaît toutes les syllabes : on étale les voyelles dessus (au cas où il en manque, ou en trop)
    const echelle = v.nbSyllabes ? v.voyelles.length / v.nbSyllabes : 1;
    const n = Math.min(v.voyelles.length - 1, Math.floor(k * echelle));
    const actuelle = v.voyelles[n], suivante = v.voyelles[Math.min(v.voyelles.length - 1, n + 1)];
    // en fin de syllabe, si la suivante commence par m, b ou p, les lèvres se ferment
    return { forme: actuelle.forme, ouv: actuelle.ouv * (descend && suivante !== actuelle ? 1 - 0.75 * suivante.ferme : 1) };
  }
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

  // La lumière de l'heure : dorée le matin, neutre la journée, chaude le soir, bleutée la nuit (?avatar_heure=20 : tests)
  const AMBIANCES = [[0, [0.88, 0.92, 1.08]], [5, [0.9, 0.93, 1.06]], [7.5, [1.06, 1.0, 0.93]], [11, [1, 1, 1]], [17, [1, 1, 1]],
                     [20, [1.1, 0.95, 0.86]], [22.5, [0.92, 0.93, 1.06]], [24, [0.88, 0.92, 1.08]]];
  const HEURE_TEST = parametres.has("avatar_heure") ? Number(parametres.get("avatar_heure")) : null;
  function ambiance() {
    const d = new Date(), h = HEURE_TEST !== null ? HEURE_TEST : d.getHours() + d.getMinutes() / 60;
    for (let i = 0; i < AMBIANCES.length - 1; i++) {
      const [h0, c0] = AMBIANCES[i], [h1, c1] = AMBIANCES[i + 1];
      if (h >= h0 && h <= h1) return c0.map((v, j) => v + (c1[j] - v) * ((h - h0) / (h1 - h0)));
    }
    return [1, 1, 1];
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
    const ratio = Math.min((window.devicePixelRatio || 1) * surechantillon, 2.5);   // (suréchantillonnage : un rendu plus net)
    const l = Math.round(toile.clientWidth * ratio), h = Math.round(toile.clientHeight * ratio);
    if (toile.width !== l || toile.height !== h) { toile.width = l; toile.height = h; }
    gl.viewport(0, 0, toile.width, toile.height);
    return ratio;
  }

  // Le suréchantillonnage (image calculée 1,5 fois plus fine) : abandonné si l'ordinateur peine (images trop lentes)
  let surechantillon = 2, lentes = 0, mesurees = 0;
  function surveillerVitesse(ecart) {
    if (surechantillon === 1 || !fabricationFinie || document.hidden) return;   // (on ne mesure qu'une fois l'avatar construit)
    mesurees++;
    if (ecart > 45) lentes++;                                 // (moins de ~22 images par seconde)
    if (mesurees >= 120) {
      if (lentes > 60) surechantillon = surechantillon > 1.5 ? 1.5 : 1;   // plus de la moitié trop lentes : on allège (×1,5, puis normal)
      lentes = mesurees = 0;
    }
  }
  function image(maintenant) {
    surveillerVitesse(maintenant - dernier);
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

    // Le mouvement : immobile au repos (il respire, à peine) ; pendant que vous parlez ensemble, il se tourne vers
    // toi et bouge doucement ; à la souris, tu le tournes où tu veux (il y reste ensuite).
    const etat = noyauAvatar.className;
    const enDiscussion = /conversation|parole|reflexion/.test(etat);
    if (etat !== etatPrecedent) { if (etat !== "veille") reveiller(); etatPrecedent = etat; }
    vivacite += ((enDiscussion ? 1 : 0) - vivacite) * Math.min(1, dt * 1.5);
    const statique = FIGE !== null;                                    // (capture de test : pas de mouvement)

    // La somnolence : après un long moment sans rien, il s'assoupit (paupières lourdes, lumière qui baisse)
    const cibleSommeil = etat === "veille" && maintenant - derniereActivite > DELAI_SOMMEIL ? 1 : 0;
    sommeil = SOMMEIL_TEST !== null ? SOMMEIL_TEST : sommeil + (cibleSommeil - sommeil) * Math.min(1, dt * (cibleSommeil > sommeil ? 0.12 : 3));

    // L'émotion du moment (elle s'installe en un quart de seconde et s'efface doucement)
    let poids = 0;
    if (emotion) {
      const reste = emotion.fin - maintenant;
      if (reste < -1500) emotion = null;
      else poids = emotion.force * Math.min(1, (maintenant - emotion.debut) / 250) * lisse(-1500, 0, reste);
    }
    const cibleEmo = emotion && EMOTIONS[emotion.nom];
    for (const k of Object.keys(emo)) {
      const but = cibleEmo ? cibleEmo[k] * poids : 0;
      emo[k] += (but - emo[k]) * (statique ? 1 : Math.min(1, dt * 6));
    }
    poidsEmotion.v += (poids - poidsEmotion.v) * (statique ? 1 : Math.min(1, dt * 6));
    const gestes = geste(maintenant);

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
    // La respiration (plus lente et plus profonde quand il somnole), et un très léger balancement au repos
    phaseRespire += (dt * 2 * Math.PI) / (4.6 + 2.2 * sommeil);
    const respire = statique ? RESPIRE_TEST : Math.sin(phaseRespire) * (1 + 0.6 * sommeil);
    const calme = statique ? 0 : 1 - vivacite;
    const balance = calme * (0.01 * Math.sin(t * 0.21) + 0.006 * Math.sin(t * 0.37 + 1));
    teteRegard += (teteCible - teteRegard) * Math.min(1, dt * 3);
    const angleVu = angle + balance + (statique ? 0 : teteRegard);
    penche += ((etat === "parole" ? 0 : lisse(2500, 0, maintenant - ecouteDepuis)) - penche) * Math.min(1, dt * 2);
    const inclinaison = 0.03 * penche - 0.012 * Math.exp(-Math.max(0, maintenant - accentDepuis) / 350)
                      + vivacite * (0.035 * Math.sin(t * 0.8) + (etat === "reflexion" ? 0.06 : 0)
                                    + (etat === "parole" ? 0.02 * Math.sin(t * 3.1) : 0))
                      + calme * (0.007 * Math.sin(t * 0.29) + 0.004 * respire)
                      + gestes.baisse + emo.baisse + 0.1 * sommeil;
    const roulis = emo.roulis * (emotion ? emotion.cote : 1) + 0.06 * sommeil + 0.035 * penche;
    const rot = colonnes(produit(produit(rotY(angleVu), rotX(inclinaison)), rotZ(roulis)));
    const rotCorps = colonnes(rotY(angle * 0.3 + balance * 0.5));      // le buste suit à peine la tête

    // La bouche suit le volume réel de la voix (sinon, en secours, un mouvement imité) ; le texte dit la forme des lèvres
    const niveau = niveauVoix(maintenant);
    if (niveau !== null) {
      if (niveau > 0.85 && niveauLisse < 0.5 && maintenant - accentDepuis > 1100) accentDepuis = maintenant;
      niveauLisse += (niveau - niveauLisse) * Math.min(1, dt * 6);
    }
    const accent = Math.exp(-Math.max(0, maintenant - accentDepuis) / 350);
    const pulseEcoute = Math.exp(-Math.max(0, maintenant - motDepuis) / 400);
    const viseme = visemeVoix(maintenant);
    let cibleBouche = niveau !== null ? Math.min(1, niveau * (viseme ? viseme.ouv : 1))
      : etat === "parole" ? 0.3 + 0.7 * Math.abs(Math.sin(t * 9.1) * Math.sin(t * 5.3 + 1)) : 0;
    if (niveau === null && etat !== "parole") {                          // sans parler : il rit, ou reste bouche bée
      cibleBouche = Math.max(cibleBouche, 0.22 * gestes.rire * (0.5 + 0.5 * Math.abs(Math.sin(t * 20))),
                             emotion && emotion.nom === "surpris" ? 0.18 * poidsEmotion.v : 0);
    }
    bouche += (cibleBouche - bouche) * (statique ? 1 : Math.min(1, dt * (cibleBouche > bouche ? 30 : 16)));
    if (BOUCHE_TEST !== null) bouche = BOUCHE_TEST;

    // Le regard : vers toi (il compense la rotation de la tête), avec de petits mouvements d'yeux, parfois un coup
    // d'œil ailleurs (la tête suit un peu), et des clignements
    if (maintenant > prochaineSaccade) {
      const attentif = enDiscussion || etat === "ecoute";
      if (sommeil < 0.5 && Math.random() < (attentif ? 0.06 : 0.22)) {
        const cote = Math.random() < 0.5 ? -1 : 1;
        saccade = [cote * (0.02 + Math.random() * 0.012), (Math.random() - 0.35) * 0.014];
        teteCible = attentif ? 0 : cote * 0.05;
        prochaineSaccade = maintenant + 700 + Math.random() * 800;
        if (Math.random() < 0.5) { clin = maintenant; prochainClin = Math.max(prochainClin, maintenant + 1500); }
      } else {
        saccade = attentif ? [(Math.random() - 0.5) * 0.004, (Math.random() - 0.5) * 0.003]
                           : [(Math.random() - 0.5) * 0.012, (Math.random() - 0.5) * 0.006];
        teteCible = 0;
        prochaineSaccade = maintenant + (attentif ? 900 : 1200) + Math.random() * 2600;
      }
    }
    let [gx, gy] = cibleRegard(maintenant);
    if (etat === "reflexion") { gx += 0.02 * Math.sign(Math.sin(t * 0.35)); gy += 0.016; }   // il réfléchit : le regard part en haut, sur le côté
    gy -= 0.008 * sommeil;
    regard[0] += (gx + saccade[0] - regard[0]) * Math.min(1, dt * 14);
    regard[1] += (gy + saccade[1] - regard[1]) * Math.min(1, dt * 14);
    if (maintenant > prochainClin) { clin = maintenant; prochainClin = maintenant + (2500 + Math.random() * 4000) * (1 + 2 * sommeil); }
    const depuisClin = (maintenant - clin) / 1000;
    const dureeClin = 0.16 + 0.25 * sommeil;
    const paupiere = depuisClin < dureeClin ? Math.sin((depuisClin / dureeClin) * Math.PI) : 0;
    const cibleYeux = (/ecoute|conversation/.test(etat) ? 1.15 : etat === "parole" ? 1.0
                    : etat === "reflexion" ? 0.7 + 0.25 * Math.sin(t * 6) : 0.75) * (1 - 0.5 * sommeil)
                    + (emotion && emotion.nom === "surpris" ? 0.25 * poidsEmotion.v : 0);
    yeuxAllumes += (cibleYeux - yeuxAllumes) * Math.min(1, dt * 4);
    // L'expression : sourcils levés quand il t'écoute, froncés quand il réfléchit ; sourire en conversation ;
    // par-dessus, l'émotion de ce qu'il dit, et le rire
    const ex = EXPRESSION || etat;
    const baseSourcil = ex === "reflexion" ? -0.8 : /ecoute|conversation/.test(ex) ? 0.6 : ex === "parole" ? 0.2 + 0.5 * bouche : ex === "sourire" ? 0.3 : 0;
    const baseSourire = ex === "reflexion" ? 0 : ex === "parole" ? 0.55 : /ecoute|conversation/.test(ex) ? 0.5 : ex === "sourire" ? 1 : 0.15;
    const cibleSourcil = baseSourcil * (1 - poidsEmotion.v) + emo.sourcil - 0.3 * sommeil + 0.35 * accent + 0.25 * pulseEcoute;
    const cibleSourire = Math.max(baseSourire * (1 - poidsEmotion.v) * (1 - sommeil) + emo.sourire, 1.1 * gestes.rire);
    sourcil += (cibleSourcil - sourcil) * (statique ? 1 : Math.min(1, dt * 5));
    sourire += (cibleSourire - sourire) * (statique ? 1 : Math.min(1, dt * 3));
    const miClos = Math.min(0.85, Math.max(-0.2, 0.0 + emo.miClos + 0.32 * gestes.rire + 0.62 * sommeil));
    const ciblePupille = (/ecoute|conversation/.test(etat) ? 1.18 : etat === "reflexion" ? 1.08 : 1.0)
                       + (emotion && /joie|amuse|curieux/.test(emotion.nom) ? 0.1 * poidsEmotion.v : 0) - 0.15 * sommeil;
    pupille += (ciblePupille - pupille) * (statique ? 1 : Math.min(1, dt * 1.2));
    const forme = formeVoix(maintenant);
    const formeSon = forme !== null ? forme : etat === "parole" ? 0.5 * Math.sin(t * 4.3) * Math.sin(t * 2.1 + 1) : 0;
    const cibleLevres = LEVRES_TEST !== null ? LEVRES_TEST : viseme ? 0.2 * formeSon + 0.8 * viseme.forme : formeSon;
    levres += (cibleLevres - levres) * (LEVRES_TEST !== null ? 1 : Math.min(1, dt * 22));
    voixFond = VOIX_TEST !== null ? VOIX_TEST : voixFond + (bouche - voixFond) * Math.min(1, dt * 10);
    // Les éclats du crâne : écartés quand il réfléchit fort, resserrés quand il t'écoute
    const cibleEcart = ECART_TEST !== null ? ECART_TEST : (etat === "reflexion" ? 1 : /ecoute|conversation/.test(etat) ? -0.6
                     : etat === "parole" ? 0.15 + 0.5 * voixFond : 0) - 0.4 * sommeil;
    ecart += (cibleEcart - ecart) * (statique ? 1 : Math.min(1, dt * 1.5));
    // Les interférences
    if (maintenant > prochainGresillement) {
      if (sommeil < 0.5 && !statique) gresillementJusqua = maintenant + 120 + Math.random() * 120;
      prochainGresillement = maintenant + 25000 + Math.random() * 45000;
    }
    glitchPic *= Math.pow(0.2, dt);
    const glitch = GLITCH_TEST !== null ? GLITCH_TEST
      : Math.max(horsLigne ? 0.45 + 0.3 * Math.max(0, Math.sin(t * 2.3) * Math.sin(t * 5.1)) : 0, glitchPic,
                 maintenant < gresillementJusqua ? 0.3 : 0);
    // Les souvenirs allumés
    const eclairsShader = new Float32Array(16).fill(-1);
    const actifs = ECLAIRS_TEST ? centresReseau.slice(0, 2).map((pos, i) => ({ pos, age: 0.6 + i * 0.8 }))
      : eclairs.map((e) => ({ pos: e.pos, age: (maintenant - e.debut) / 1000 })).filter((e) => e.age < 7);
    actifs.slice(0, 4).forEach((e, i) => eclairsShader.set([e.pos[0], e.pos[1], e.pos[2], e.age], i * 4));

    const ratio = dimensionner();
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.uniformMatrix4fv(u.uPV, false, multiplier(perspective(0.6, toile.width / toile.height, 0.1, 20), VUE));
    gl.uniformMatrix3fv(u.uRot, false, rot);
    gl.uniformMatrix3fv(u.uRotCorps, false, rotCorps);
    gl.uniform1f(u.uTemps, FIGE !== null ? 3 : t);
    gl.uniform1f(u.uBouche, bouche);
    gl.uniform1f(u.uScan, FIGE !== null ? -3 : ((t * 0.3) % 1) * 3.0 - 1.7);
    gl.uniform1f(u.uTaille, 1.5 * ratio * (toile.clientWidth / 380));
    gl.uniform1f(u.uFlotte, FIGE !== null ? gestes.saut : 0.025 * Math.sin(t * 0.8) * vivacite + gestes.saut + 0.003 * respire);
    gl.uniform1f(u.uMelange, etat === "parole" ? 0.4 : etat === "veille" ? 0 : 0.18);
    gl.uniform3fv(u.uTeinte, teinte);
    gl.uniform3fv(u.uOeil, OEIL);
    gl.uniform2fv(u.uRegard, FIGE !== null ? cibleRegard(maintenant) : regard);
    gl.uniform1f(u.uPaupiere, FIGE !== null ? 0 : paupiere);
    gl.uniform1f(u.uYeux, FIGE !== null ? 1 - 0.5 * sommeil : yeuxAllumes);
    activite += ((etat === "reflexion" ? 1.6 : etat === "parole" ? 1.0 : enDiscussion ? 0.7 : 0.35) * (1 - 0.6 * sommeil) - activite) * Math.min(1, dt * 2);
    gl.uniform1f(u.uActivite, FIGE !== null ? 1 : activite);
    gl.uniform3fv(u.uGlobe, centreGlobe);
    gl.uniform1f(u.uSourcil, sourcil);
    gl.uniform1f(u.uSourire, sourire);
    gl.uniform1f(u.uVoix, voixFond);
    window.niveauVoixNeo = voixFond;        // (l'onde sous le noyau suit aussi sa voix)
    gl.uniform1f(u.uLevres, levres);
    gl.uniform1f(u.uRespire, respire);
    gl.uniform1f(u.uMiClos, miClos);
    gl.uniform1f(u.uPupille, pupille);
    gl.uniform4fv(u.uAmande, [AMANDE[0], AMANDE[1], ARC, BAS]);
    gl.uniform1f(u.uGlitch, glitch);
    gl.uniform1f(u.uEcart, ecart);
    gl.uniform1f(u.uLumiere, 1 - 0.45 * sommeil);
    gl.uniform1f(u.uCou, angleVu - (angle * 0.3 + balance * 0.5));
    gl.uniform3fv(u.uAmbiance, ambiance());
    gl.uniform4fv(u.uEclairs, eclairsShader);
    // 1) la profondeur de la peau seule (rien n'est dessiné) ; 2) tout, sauf ce qui est caché derrière la peau
    gl.colorMask(false, false, false, false); gl.depthMask(true); gl.depthFunc(gl.LESS); gl.uniform1f(u.uPasse, 1);
    gl.drawArrays(gl.POINTS, 0, dejaEnvoyes);
    gl.colorMask(true, true, true, true); gl.depthMask(false); gl.depthFunc(gl.LEQUAL); gl.uniform1f(u.uPasse, 0);
    gl.drawArrays(gl.POINTS, 0, dejaEnvoyes);
    if (lignesPretes && nbLignes) {                                   // 3) les lignes continues, par-dessus
      gl.bindBuffer(gl.ARRAY_BUFFER, tamponLignesGL);
      if (lignesEnvoyees !== nbLignes) { gl.bufferData(gl.ARRAY_BUFFER, donneesLignes.subarray(0, nbLignes * PAR_POINT), gl.STATIC_DRAW); lignesEnvoyees = nbLignes; }
      attributs();
      gl.uniform1f(u.uLigne, 1);
      gl.drawArrays(gl.LINES, 0, nbLignes);
      gl.uniform1f(u.uLigne, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, tamponPoints);
      attributs();
    }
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
