// --- L'avatar de Néo : une vraie tête scannée en 3D, affichée en hologramme ---
//
// La tête vient d'un scan 3D réel : « Infinite, 3D Head Scan » de Lee Perry-Smith (www.ir-ltd.net),
// sous licence Creative Commons Attribution 3.0 (voir avatar-tete-LICENCE.txt). Elle a été convertie en
// lignes de scan (avatar-tete.bin) : des coupes horizontales et verticales de la vraie surface, plus une
// poussière de points. On y ajoute, d'après le modèle de Florian, un casque à circuits lumineux, des
// écouteurs et un micro. Rendu WebGL, sans bibliothèque.
//
// Mouvement : immobile au repos ; quand vous parlez ensemble, elle se tourne vers toi et bouge doucement
// (sa mâchoire bouge quand il parle). On peut aussi la tourner à la souris : elle reste où tu la laisses.
(() => {
  const toile = document.getElementById("avatar");
  if (!toile) return;
  const noyauAvatar = document.getElementById("noyau");
  const parametres = new URLSearchParams(location.search);
  const FIGE = parametres.has("avatar_angle") ? Number(parametres.get("avatar_angle")) : null;   // pour les tests

  const lisse = (a, b, x) => { const t = Math.max(0, Math.min(1, (x - a) / (b - a))); return t * t * (3 - 2 * t); };

  // ---------- 1. Les points ----------
  // Chaque point : position (3), normale (3), type, valeur (poids de la mâchoire, graine...).
  // Types : 0 ligne horizontale, 1 méridien, 2 poussière de peau, 3 particules qui s'échappent,
  //         4 poussières qui flottent, 5 sol, 6 lumière cyan, 7 lumière rose, 8 coque sombre (casque, écouteurs, micro)
  const MAX_POINTS = 260000, PAR_POINT = 8;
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

  // ---------- 3. Le casque, les écouteurs, le micro (d'après le modèle de Florian) ----------
  function bordCasque(a) {                                          // juste au-dessus des sourcils, plus bas sur les côtés
    const b = Math.abs(a);
    let y = 0.37 - 0.10 * lisse(0.35, 1.6, b) - 0.19 * lisse(1.6, Math.PI, b);
    if (b < 0.11) y -= 0.08;                                         // la languette, avec son emblème
    else if (b < 0.16) y -= 0.08 * (1 - (b - 0.11) / 0.05);
    return y;
  }
  const EPAISSEUR = 0.055;
  const sousLeCasque = (p) => p[1] > bordCasque(angleDe(p[0], p[2])) - 0.005;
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
  function cercle(a0, y0, r, type) {
    const pts = [];
    for (let k = 0; k <= 40; k++) pts.push([a0 + (Math.cos((k / 40) * Math.PI * 2) * r) / 0.8, y0 + Math.sin((k / 40) * Math.PI * 2) * r]);
    trait(pts, type);
  }
  const ECOUTEUR = { x: 0.9, y: 0.02, z: -0.35, R: 0.29 };          // pile sur les oreilles (elles sont vers l'arrière)
  const sousEcouteur = (p) => Math.abs(p[0]) > 0.55 && Math.hypot(p[1] - ECOUTEUR.y, p[2] - ECOUTEUR.z) < ECOUTEUR.R + 0.01;
  function ecouteur(cote) {
    const cx = cote * ECOUTEUR.x, { y: cy, z: cz, R } = ECOUTEUR;
    for (let r = 0.02; r <= R; r += 0.012) {                         // la face extérieure, avec ses anneaux
      const n = Math.max(12, Math.round(r * 260));
      const anneau = [0.08, 0.14, 0.2, 0.27].some((v) => Math.abs(r - v) < 0.006);
      const rose = Math.abs(r - 0.17) < 0.006;
      for (let k = 0; k < n; k++) {
        const t = (k / n) * Math.PI * 2, p = [cx + cote * 0.075, cy + Math.cos(t) * r, cz + Math.sin(t) * r];
        if (anneau && Math.sin(t * 3 + r * 40) > -0.6) ajouter(p, [cote, 0, 0], 6);
        else if (rose && Math.sin(t * 2) > 0.2) ajouter(p, [cote, 0, 0], 7);
        else ajouter(p, [cote, 0, 0], 8);
      }
    }
    for (let k = 0; k < 230; k++) {                                   // le tour du coussinet
      const t = (k / 230) * Math.PI * 2;
      for (let e = -0.05; e <= 0.075; e += 0.012) {
        ajouter([cx + cote * e, cy + Math.cos(t) * R, cz + Math.sin(t) * R], [0, Math.cos(t), Math.sin(t)],
                Math.abs(e - 0.075) < 0.006 ? 6 : 8);
      }
    }
  }
  function arceau() {                                                 // d'un écouteur à l'autre, par-dessus le casque
    for (let k = 0; k <= 280; k++) {
      const f = 0.1 * Math.PI + (k / 280) * 0.8 * Math.PI, dx = Math.cos(f), dy = Math.sin(f);
      for (const dz of [-0.045, -0.015, 0.015, 0.045]) {
        const z = ECOUTEUR.z + dz;
        let r = 0.2;
        while (r < 1.6 && dedans(dx * r, 0.12 + dy * r, z, EPAISSEUR + 0.03)) r += 0.01;
        ajouter([dx * r, 0.12 + dy * r, z], [dx, dy, 0], Math.abs(dz) > 0.04 ? 6 : 8);
      }
    }
  }
  function micro() {                                                  // de l'écouteur gauche jusqu'au coin de la bouche
    const A = [-0.93, -0.2, -0.2], B = [-0.80, -0.56, 0.22], C = [-0.33, -0.60, 0.63];
    for (let k = 0; k <= 170; k++) {
      const t = k / 170, u = 1 - t, p = [0, 1, 2].map((i) => u * u * A[i] + 2 * u * t * B[i] + t * t * C[i]);
      for (let a = 0; a < 6; a++) {
        const o = [Math.cos(a) * 0.014, Math.sin(a) * 0.014, 0];
        ajouter([p[0] + o[0], p[1] + o[1], p[2] + o[2]], [o[0] / 0.014, o[1] / 0.014, 0.3], t > 0.9 ? 6 : 8);
      }
    }
  }

  // ---------- 4. La fabrication (petit à petit : la tête se matérialise) ----------
  function* fabriquer(scan) {
    construireCarte(scan);
    yield;
    // a) La peau : lignes de scan et poussière, sauf sous le casque
    let i = 0;
    for (const s of scan) {
      const [x, y, z] = s.p;
      if (sousEcouteur(s.p)) continue;                              // les oreilles sont sous les écouteurs
      if (sousLeCasque(s.p)) {
        if (s.genre !== 2 && (i++ & 1) === 0) {                     // la coque du casque, posée sur le crâne
          ajouter([x + s.n[0] * EPAISSEUR, y + s.n[1] * EPAISSEUR, z + s.n[2] * EPAISSEUR], s.n, 8);
        }
        continue;
      }
      const machoire = lisse(-0.53, -0.59, y) * (1 - lisse(-0.88, -1.02, y)) * lisse(0.1, 0.35, z) * (1 - lisse(0.3, 0.5, Math.abs(x)));
      ajouter(s.p, s.n, s.genre, machoire);
      if (z < -0.35 && x < 0.25 && y > -0.7 && y < 0.5 && Math.random() < 0.05) ajouter(s.p, s.n, 3, Math.random());
      if (++i % 6000 === 0) yield;
    }
    yield;
    // b) Les lumières du casque : le double bord, la languette et son emblème, le panneau, l'écran, la jauge
    const bord = [], bord2 = [];
    for (let k = 0; k <= 400; k++) {
      const a = -Math.PI + (k / 400) * Math.PI * 2;
      bord.push([a, bordCasque(a) + 0.012]);
      bord2.push([a, bordCasque(a) + 0.06]);
    }
    trait(bord, 6, 0.004);
    trait(bord2.filter(([a]) => Math.abs(a) < 1.9), 6, 0.005);
    trait([[-0.06, 0.31], [0.06, 0.31], [0.06, 0.385], [-0.06, 0.385], [-0.06, 0.31]], 6, 0.004);
    trait([[-0.035, 0.33], [0.035, 0.33]], 6); trait([[-0.035, 0.35], [0.035, 0.35]], 6); trait([[-0.035, 0.367], [0.02, 0.367]], 6);
    trait([[-0.95, 0.58], [-0.75, 0.88], [0.75, 0.88], [0.95, 0.58], [0.55, 0.55], [0.18, 0.55], [0.12, 0.50],
           [-0.12, 0.50], [-0.18, 0.55], [-0.55, 0.55], [-0.95, 0.58]], 6, 0.004);
    trait([[-0.9, 0.95], [0.9, 0.95]], 6);
    for (let y = 0.77; y <= 0.84; y += 0.008) trait([[-0.55, y], [-0.18, y]], 6, 0.005);       // l'écran
    for (const [y, l] of [[0.71, 0.30], [0.685, 0.22], [0.66, 0.26], [0.635, 0.16]]) trait([[-0.62, y], [-0.62 + l, y]], 6, 0.007);
    cercle(0.42, 0.75, 0.085, 6); cercle(0.42, 0.75, 0.055, 6); cercle(0.42, 0.75, 0.02, 7);    // la jauge
    trait([[0.05, 0.62], [0.05, 0.70], [0.12, 0.74], [0.26, 0.74]], 6);
    trait([[-0.12, 0.64], [0.02, 0.64]], 7);
    trait([[0.62, 0.62], [0.78, 0.68], [0.78, 0.82]], 7);
    trait([[-1.1, 0.45], [-1.3, 0.55], [-1.3, 0.75]], 6); trait([[1.1, 0.45], [1.3, 0.55], [1.3, 0.75]], 6);
    yield;
    // c) Les écouteurs, l'arceau et le micro
    ecouteur(-1); ecouteur(1); arceau(); micro();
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
  }

  // Le scan : 10 octets par point (x, y, z en int16 ÷ 10000 ; normale en int8 ÷ 127 ; genre)
  function lireScan(tampon) {
    const v = new DataView(tampon), scan = [];
    for (let o = 0; o + 10 <= tampon.byteLength; o += 10) {
      scan.push({ p: [v.getInt16(o, true) / 1e4, v.getInt16(o + 2, true) / 1e4, v.getInt16(o + 4, true) / 1e4],
                  n: [v.getInt8(o + 6) / 127, v.getInt8(o + 7) / 127, v.getInt8(o + 8) / 127], genre: v.getUint8(o + 9) });
    }
    return scan;
  }

  // ---------- 5. Le rendu WebGL ----------
  const gl = toile.getContext("webgl", { premultipliedAlpha: true, antialias: false, alpha: true });
  if (!gl) return;   // (navigateur sans WebGL : pas d'avatar, le reste de l'interface marche)

  const SOMMETS = `
    precision highp float;
    attribute vec3 aPos; attribute vec3 aNorm; attribute vec2 aInfo;
    uniform mat4 uPV; uniform mat3 uRot;
    uniform float uTemps, uBouche, uScan, uTaille, uFlotte, uMelange;
    uniform vec3 uTeinte, uOeil;
    varying vec3 vCouleur;
    float hasard(vec3 p) { return fract(sin(dot(p, vec3(12.9898, 78.233, 37.719))) * 43758.5453); }
    void main() {
      float type = aInfo.x, g = aInfo.y;
      vec3 p = aPos, n = aNorm;
      float alpha = 1.0;
      vec3 couleur = vec3(0.16, 0.95, 0.80);
      if (type < 2.5) p.y -= uBouche * g * 0.07;                       // la mâchoire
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
      if (type < 2.5) {                                   // la peau : lignes de scan lumineuses
        couleur = mix(couleur, vec3(1.0, 0.22, 0.55), rose);
        float lum = 0.05 + 0.32 * cle + 0.75 * pow(bord, 2.2);
        if (type > 0.5 && type < 1.5) lum *= 0.55;                        // méridiens plus discrets
        if (type > 1.5) lum *= 0.45 + 0.55 * step(0.93, fract(hasard(p) + uTemps * 0.15));   // poussière qui scintille
        float flux = smoothstep(0.82, 1.0, fract(p.y * 2.2 - uTemps * 0.35)); // une onde de lumière qui parcourt la tête
        lum *= 1.0 + 0.45 * flux;
        if (ndv < 0.0) lum *= 0.22;                                       // l'arrière, vu à travers
        lum += 0.7 * scan;
        alpha *= lum * smoothstep(-1.7, -1.05, p.y - uFlotte);            // le cou s'efface
      } else if (type > 4.5 && type < 5.5) {             // le sol
        alpha = 0.2 * smoothstep(2.5, 0.5, length(p.xz));
        couleur = vec3(0.18, 0.7, 0.7);
      } else if (type > 5.5 && type < 6.5) {             // lumières cyan (circuits, anneaux)
        couleur = vec3(0.25, 1.0, 0.85);
        alpha = ndv > 0.0 ? 1.15 : 0.12;
      } else if (type > 6.5 && type < 7.5) {             // lumières roses
        couleur = vec3(1.0, 0.3, 0.65);
        alpha = ndv > 0.0 ? 1.0 : 0.1;
      } else if (type > 7.5) {                           // coque sombre (casque, écouteurs, micro)
        couleur = mix(vec3(0.42, 0.36, 0.75), vec3(1.0, 0.25, 0.6), rose);
        alpha = (0.04 + 0.1 * cle + 0.42 * pow(bord, 2.5)) * (ndv > 0.0 ? 1.0 : 0.2) + 0.25 * scan;
      } else {
        couleur = mix(couleur, vec3(0.7, 1.0, 0.95), 0.4);
      }
      vCouleur = mix(couleur, uTeinte, uMelange) * alpha;
      gl_PointSize = uTaille * (type > 3.5 && type < 4.5 ? 1.8 : type > 5.5 && type < 7.5 ? 1.35 : 1.0) * (4.5 / clip.w);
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
  for (const nom of ["uPV", "uRot", "uTemps", "uBouche", "uScan", "uTaille", "uFlotte", "uMelange", "uTeinte", "uOeil"]) {
    u[nom] = gl.getUniformLocation(programme, nom);
  }
  gl.disable(gl.DEPTH_TEST);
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
  let fabrique = null, fabricationFinie = false;
  fetch(toile.dataset.scan || "/avatar-tete.bin")
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); })
    .then((tampon) => { fabrique = fabriquer(lireScan(tampon)); })
    .catch(() => { /* (scan introuvable : pas d'avatar) */ });

  // Au repos, la tête ne bouge pas : légèrement de trois quarts, ou là où tu l'as laissée à la souris
  const REPOS = 0.45;
  let repos = Number(localStorage.getItem("avatar_angle_tete"));
  if (localStorage.getItem("avatar_angle_tete") === null || !Number.isFinite(repos)) repos = REPOS;
  let angle = repos, vitesseManuelle = 0, glisse = null, manuelJusqua = 0, vivacite = 0;
  let bouche = 0, teinte = [0, 0.9, 1], dernier = performance.now();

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
      angle += vitesseManuelle * dt;
      vitesseManuelle *= Math.pow(0.05, dt);
      repos = angle;
    } else {
      const but = enDiscussion ? 0.12 + 0.14 * Math.sin(t * 0.55) * vivacite : repos;   // vers toi, ou sa place
      const cible = but + Math.round((angle - but) / (Math.PI * 2)) * Math.PI * 2;      // par le plus court
      angle += (cible - angle) * Math.min(1, dt * 2.2);
    }
    const inclinaison = vivacite * (0.035 * Math.sin(t * 0.8) + (etat === "reflexion" ? 0.06 : 0)
                                    + (etat === "parole" ? 0.02 * Math.sin(t * 3.1) : 0));
    const ca = Math.cos(angle), sa = Math.sin(angle), ci = Math.cos(inclinaison), si = Math.sin(inclinaison);
    const rot = [ca, 0, -sa, sa * si, ci, ca * si, sa * ci, -si, ca * ci];   // Ry(angle) × Rx(inclinaison)

    const cibleBouche = etat === "parole" ? 0.3 + 0.7 * Math.abs(Math.sin(t * 9.1) * Math.sin(t * 5.3 + 1)) : 0;
    bouche += (cibleBouche - bouche) * Math.min(1, dt * 14);

    const ratio = dimensionner();
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.uniformMatrix4fv(u.uPV, false, multiplier(perspective(0.6, toile.width / toile.height, 0.1, 20), VUE));
    gl.uniformMatrix3fv(u.uRot, false, rot);
    gl.uniform1f(u.uTemps, FIGE !== null ? 3 : t);
    gl.uniform1f(u.uBouche, bouche);
    gl.uniform1f(u.uScan, FIGE !== null ? -3 : ((t * 0.3) % 1) * 3.0 - 1.7);
    gl.uniform1f(u.uTaille, 1.7 * ratio * (toile.clientWidth / 380));
    gl.uniform1f(u.uFlotte, FIGE !== null ? 0 : 0.025 * Math.sin(t * 0.8) * vivacite);
    gl.uniform1f(u.uMelange, etat === "parole" ? 0.4 : etat === "veille" ? 0 : 0.18);
    gl.uniform3fv(u.uTeinte, teinte);
    gl.uniform3fv(u.uOeil, OEIL);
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
    angle += dx * 0.012;
    vitesseManuelle = (dx * 0.012) / dt;
    glisse = { x: e.clientX, t: performance.now() };
  });
  const lacher = () => {
    if (!glisse) return;
    glisse = null;
    repos = angle;
    manuelJusqua = performance.now() + 1200;   // elle finit son élan, puis reste là
    setTimeout(() => localStorage.setItem("avatar_angle_tete", String(repos % (Math.PI * 2))), 1300);
  };
  toile.addEventListener("pointerup", lacher);
  toile.addEventListener("pointercancel", lacher);
  // Après avoir fait tourner la tête, le « clic » ne doit pas couper Néo
  toile.addEventListener("click", (e) => { if (aGlisse) { e.stopPropagation(); aGlisse = false; } }, true);
})();
