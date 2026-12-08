"""Scan v2 de la tête de Néo (à partir de LeePerrySmith.glb).
- le maillage est lissé (triangles courbes « PN » : chaque triangle découpé en 9, bombé selon les normales) ;
- lignes horizontales tous les 0,02 et méridiens tous les 5°, deux fois plus serrés sur le nez et les oreilles ;
- quelques lignes de contour autour des yeux et de la bouche ;
- l'occlusion ambiante (les creux reçoivent moins de lumière) est calculée et rangée dans l'octet « genre » :
  genre = type (0 ligne, 1 méridien, 2 poussière) + 4 × occlusion (0..63) ;
- seuls les points visibles de l'extérieur sont gardés ; seule la moitié droite (x ≥ 0, recentrée) est écrite
  (l'avatar la recopie en miroir) ;
- en plus des points : les lignes elles-mêmes, en petits segments (fichier séparé, enregistrements par paires).
Usage : convertir2.py modele.glb points.bin lignes.bin"""
import math, random, struct, sys, bisect, time
sys.path.insert(0, __import__("os").path.dirname(__file__))
from lire_glb import lire

random.seed(7)
t0 = time.time()
pos, nor, ind = lire(sys.argv[1])
tris0 = [(ind[k], ind[k + 1], ind[k + 2]) for k in range(0, len(ind), 3)]
haut = max(p[1] for p in pos)
nez = max(pos, key=lambda p: p[2] if abs(p[0]) < 0.3 and p[1] > -1 else -99)
E = 1.30 / (haut - nez[1])
AXE = 0.044                                     # recentrage (l'axe réel du visage)
P0 = [(p[0] * E + AXE, (p[1] - nez[1]) * E - 0.25, (p[2] - nez[2]) * E + 0.86) for p in pos]
BAS = -1.85


def norme(v):
    l = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) or 1
    return (v[0] / l, v[1] / l, v[2] / l)


N0 = [norme(n) for n in nor]

# ---------- 1. Le maillage lissé (PN triangles, chaque arête coupée en S) ----------
S = 3
SP, SN, ST, cles = [], [], [], {}


def sommet(p, n):
    k = (round(p[0], 5), round(p[1], 5), round(p[2], 5))
    i = cles.get(k)
    if i is None:
        i = cles[k] = len(SP)
        SP.append(p); SN.append(n)
    return i


def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


for (a, b, c) in tris0:
    if max(P0[a][0], P0[b][0], P0[c][0]) < -0.03 or min(P0[a][1], P0[b][1], P0[c][1]) < BAS - 0.05:
        continue                                  # (la moitié gauche, et sous le buste : inutiles)
    P1, P2, P3, N1, N2, N3 = P0[a], P0[b], P0[c], N0[a], N0[b], N0[c]
    w = lambda Pi, Pj, Ni: dot(sub(Pj, Pi), Ni)
    b210 = mul(sub(add(mul(P1, 2), P2), mul(N1, w(P1, P2, N1))), 1 / 3)
    b120 = mul(sub(add(mul(P2, 2), P1), mul(N2, w(P2, P1, N2))), 1 / 3)
    b021 = mul(sub(add(mul(P2, 2), P3), mul(N2, w(P2, P3, N2))), 1 / 3)
    b012 = mul(sub(add(mul(P3, 2), P2), mul(N3, w(P3, P2, N3))), 1 / 3)
    b102 = mul(sub(add(mul(P3, 2), P1), mul(N3, w(P3, P1, N3))), 1 / 3)
    b201 = mul(sub(add(mul(P1, 2), P3), mul(N1, w(P1, P3, N1))), 1 / 3)
    Em = mul(add(add(add(b210, b120), add(b021, b012)), add(b102, b201)), 1 / 6)
    V = mul(add(add(P1, P2), P3), 1 / 3)
    b111 = add(Em, mul(sub(Em, V), 0.5))
    grille = {}
    for i in range(S + 1):
        for j in range(S + 1 - i):
            u, v = i / S, j / S
            ww = 1 - u - v                        # ww → P1, u → P2, v → P3
            p = (0, 0, 0)
            for coef, q in ((ww ** 3, P1), (u ** 3, P2), (v ** 3, P3), (3 * ww * ww * u, b210), (3 * ww * u * u, b120),
                            (3 * ww * ww * v, b201), (3 * u * u * v, b021), (3 * ww * v * v, b102), (3 * u * v * v, b012),
                            (6 * ww * u * v, b111)):
                p = add(p, mul(q, coef))
            n = norme(add(add(mul(N1, ww), mul(N2, u)), mul(N3, v)))
            grille[i, j] = sommet(p, n)
    for i in range(S):
        for j in range(S - i):
            ST.append((grille[i, j], grille[i + 1, j], grille[i, j + 1]))
            if i + j < S - 1:
                ST.append((grille[i + 1, j], grille[i + 1, j + 1], grille[i, j + 1]))
print("maillage lissé", len(SP), "sommets", len(ST), "triangles", round(time.time() - t0, 1), "s", flush=True)


# ---------- 2. Les zones de détail (nez, oreilles) ----------
def zone(p):
    x, y, z = p
    nz = math.sqrt((x / 0.15) ** 2 + ((y + 0.2) / 0.2) ** 2 + ((z - 0.7) / 0.25) ** 2)
    oz = math.sqrt(((abs(x) - 0.68) / 0.16) ** 2 + ((y + 0.15) / 0.28) ** 2 + ((z + 0.2) / 0.28) ** 2)
    return max(0.0, min(1.0, (1.35 - min(nz, oz)) / 0.35))


# ---------- 3. Les découpes : champ scalaire + niveaux ----------
def angle(p): return math.atan2(p[0], p[2] + 0.1)
def multiples(pas, decalage=0.0):
    return lambda lo, hi: [decalage + k * pas for k in range(math.ceil((lo - decalage) / pas), math.floor((hi - decalage) / pas) + 1)]
def oeil(p): return math.hypot((abs(p[0]) - 0.19), (p[1] + 0.06) / 0.72) if p[2] > 0.3 else None
def bouche(p): return math.hypot(p[0] / 0.235, (p[1] + 0.5) / 0.125) if p[2] > 0.35 else None
def liste(valeurs): return lambda lo, hi: [v for v in valeurs if lo <= v <= hi]

A5 = math.radians(5)
DECOUPES = [   # (champ, niveaux, genre, espacement des points, zone seulement, angulaire)
    (lambda p: p[1], multiples(0.02), 0, 0.0085, False, False),
    (lambda p: p[1], multiples(0.02, 0.01), 0, 0.0065, True, False),
    (angle, multiples(A5), 1, 0.0085, False, True),
    (angle, multiples(A5, A5 / 2), 1, 0.0065, True, True),
    (oeil, liste([0.125, 0.15, 0.175]), 1, 0.0085, False, False),
    # (les contours autour de la bouche : retirés, un effet de muselière)
]

points = []                       # (p, n, genre)
segments = []                     # listes de (p, n) : les lignes chaînées
for di, (champ, niveaux, genre, pas, enZone, angulaire) in enumerate(DECOUPES):
    vals = [champ(p) for p in SP]
    bouts = {}                    # clé de bout → [segment, ...]
    segs = []
    for (a, b, c) in ST:
        va, vb, vc = vals[a], vals[b], vals[c]
        if va is None or vb is None or vc is None:
            continue
        lo, hi = min(va, vb, vc), max(va, vb, vc)
        if angulaire and hi - lo > math.pi:
            continue
        for plan in niveaux(lo, hi):
            seg = []
            for (i, j, vi, vj) in ((a, b, va, vb), (b, c, vb, vc), (c, a, vc, va)):
                if (vi - plan) * (vj - plan) < 0:
                    t = (plan - vi) / (vj - vi)
                    seg.append((tuple(SP[i][k] + (SP[j][k] - SP[i][k]) * t for k in range(3)),
                                norme(tuple(SN[i][k] + (SN[j][k] - SN[i][k]) * t for k in range(3))),
                                (plan, min(i, j), max(i, j))))
            if len(seg) != 2:
                continue
            (p1, n1, k1), (p2, n2, k2) = seg
            if p1[1] < BAS and p2[1] < BAS:
                continue
            # les points (comme avant : espacés, un peu de hasard)
            d = math.dist(p1, p2)
            n = int(d / pas + random.random())          # (des segments courts : parfois aucun point, en moyenne le bon espacement)
            for k in range(n):
                t = (k + random.random() * 0.3) / n
                q = tuple(p1[m] + (p2[m] - p1[m]) * t for m in range(3))
                if q[0] < 0 or q[1] < BAS:
                    continue
                if enZone and random.random() > 0.55 * zone(q):
                    continue
                points.append((q, norme(tuple(n1[m] + (n2[m] - n1[m]) * t for m in range(3))), genre))
            # le segment, pour les lignes continues
            if enZone and zone(tuple((p1[m] + p2[m]) / 2 for m in range(3))) < 0.5:
                continue
            s = [(p1, n1, k1), (p2, n2, k2)]
            segs.append(s)
            bouts.setdefault(k1, []).append(len(segs) - 1)
            bouts.setdefault(k2, []).append(len(segs) - 1)
    # chaînage : on suit les segments de bout en bout
    vu = [False] * len(segs)
    for depart in range(len(segs)):
        if vu[depart]:
            continue
        vu[depart] = True
        chaine = [segs[depart][0], segs[depart][1]]
        for sens in (1, 0):
            while True:
                bout = chaine[-1] if sens else chaine[0]
                suite = [s for s in bouts.get(bout[2], []) if not vu[s]]
                if not suite:
                    break
                s = suite[0]; vu[s] = True
                autre = segs[s][1] if segs[s][0][2] == bout[2] else segs[s][0]
                if sens: chaine.append(autre)
                else: chaine.insert(0, autre)
        segments.append([(p, n) for p, n, _ in chaine])
    print("découpe", di, "points", len(points), "lignes", len(segments), round(time.time() - t0, 1), "s", flush=True)

# poussière de surface (répartie selon l'aire)
aires, total = [], 0
for (a, b, c) in ST:
    u, v = sub(SP[b], SP[a]), sub(SP[c], SP[a])
    cr = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    total += math.sqrt(dot(cr, cr)) / 2
    aires.append(total)
for _ in range(13000):
    a, b, c = ST[min(bisect.bisect(aires, random.random() * total), len(ST) - 1)]
    r1, r2 = random.random(), random.random()
    if r1 + r2 > 1: r1, r2 = 1 - r1, 1 - r2
    w = (1 - r1 - r2, r1, r2)
    q = tuple(sum(w[i] * SP[s][m] for i, s in enumerate((a, b, c))) for m in range(3))
    if q[0] >= 0 and q[1] >= BAS:
        points.append((q, norme(tuple(sum(w[i] * SN[s][m] for i, s in enumerate((a, b, c))) for m in range(3))), 2))


# ---------- 4. Les lignes : coupées à x = 0, rééchantillonnées tous les 0,01 ----------
def reechantillonner(ch, pas=0.01):
    # couper ce qui passe à gauche (x < 0) : on garde les morceaux de droite, raccordés exactement à x = 0
    morceaux, cour = [], []
    for k, (p, n) in enumerate(ch):
        if p[0] >= 0 and p[1] >= BAS:
            if not cour and k > 0 and (ch[k - 1][0][0] < 0) and ch[k - 1][0][1] >= BAS:
                q, m = ch[k - 1]; t = q[0] / (q[0] - p[0])
                cour.append((tuple(q[i] + (p[i] - q[i]) * t for i in range(3)), norme(tuple(m[i] + (n[i] - m[i]) * t for i in range(3)))))
            cour.append((p, n))
        else:
            if cour and p[0] < 0 and p[1] >= BAS:
                q, m = cour[-1]; t = q[0] / (q[0] - p[0])
                cour.append((tuple(q[i] + (p[i] - q[i]) * t for i in range(3)), norme(tuple(m[i] + (n[i] - m[i]) * t for i in range(3)))))
            if len(cour) > 1: morceaux.append(cour)
            cour = []
    if len(cour) > 1: morceaux.append(cour)
    sortie = []
    for mc in morceaux:
        L = [0.0]
        for k in range(1, len(mc)): L.append(L[-1] + math.dist(mc[k - 1][0], mc[k][0]))
        if L[-1] < 0.004: continue
        nb = max(1, round(L[-1] / pas))
        res, k = [], 0
        for s in range(nb + 1):
            cible = L[-1] * s / nb
            while k < len(mc) - 2 and L[k + 1] < cible: k += 1
            t = 0 if L[k + 1] == L[k] else (cible - L[k]) / (L[k + 1] - L[k])
            (p, n), (q, m) = mc[k], mc[k + 1]
            res.append((tuple(p[i] + (q[i] - p[i]) * t for i in range(3)), norme(tuple(n[i] + (m[i] - n[i]) * t for i in range(3)))))
        sortie.append(res)
    return sortie


lignes = []
genres_lignes = []
# (le genre de chaque ligne : on le retrouve par la découpe — refait ici simplement : y constant → horizontale)
for ch in segments:
    for r in reechantillonner(ch):
        ys = [p[1] for p, _ in r]
        g = 0 if max(ys) - min(ys) < 1e-6 else 1
        lignes.append((r, g))
print("lignes rééchantillonnées", len(lignes), "sommets", sum(len(r) for r, _ in lignes), round(time.time() - t0, 1), "s", flush=True)

# ---------- 5. Visibilité et occlusion ambiante (sur le maillage d'origine, vu de 45 directions) ----------
P = P0
dirs = []
ND = 60
for i in range(ND):
    y = 1 - 2 * (i + 0.5) / ND
    if y < -0.5: continue
    r = math.sqrt(1 - y * y); a = i * 2.399963
    dirs.append((r * math.sin(a), y, r * math.cos(a)))
PIX, T, TOL = 0.008, 400, 0.02
requetes = [p for p in points] + [(p, n, g) for r, g in lignes for p, n in r]
vus = [0.0] * len(requetes)
poids = [0.0] * len(requetes)
visible = bytearray(len(requetes))
for di, (dx, dy, dz) in enumerate(dirs):
    ref = (0, 1, 0) if abs(dy) < 0.9 else (1, 0, 0)
    ux, uy, uz = dy * ref[2] - dz * ref[1], dz * ref[0] - dx * ref[2], dx * ref[1] - dy * ref[0]
    l = math.sqrt(ux * ux + uy * uy + uz * uz); ux, uy, uz = ux / l, uy / l, uz / l
    vx, vy, vz = dy * uz - dz * uy, dz * ux - dx * uz, dx * uy - dy * ux
    proj = [((x * ux + y * uy + z * uz) / PIX + T / 2, (x * vx + y * vy + z * vz) / PIX + T / 2, x * dx + y * dy + z * dz) for x, y, z in P]
    zb = [-1e9] * (T * T)
    for a, b, c in tris0:
        A, B, C = proj[a], proj[b], proj[c]
        x0 = max(0, int(min(A[0], B[0], C[0]))); x1 = min(T - 1, int(max(A[0], B[0], C[0])) + 1)
        y0 = max(0, int(min(A[1], B[1], C[1]))); y1 = min(T - 1, int(max(A[1], B[1], C[1])) + 1)
        den = (B[1] - C[1]) * (A[0] - C[0]) + (C[0] - B[0]) * (A[1] - C[1])
        if abs(den) < 1e-9: continue
        for py in range(y0, y1 + 1):
            for px in range(x0, x1 + 1):
                w1 = ((B[1] - C[1]) * (px - C[0]) + (C[0] - B[0]) * (py - C[1])) / den
                w2 = ((C[1] - A[1]) * (px - C[0]) + (A[0] - C[0]) * (py - C[1])) / den
                w3 = 1 - w1 - w2
                if w1 < -0.02 or w2 < -0.02 or w3 < -0.02: continue
                z = w1 * A[2] + w2 * B[2] + w3 * C[2]
                k = py * T + px
                if z > zb[k]: zb[k] = z
    for i, (q, n, g) in enumerate(requetes):
        cosv = n[0] * dx + n[1] * dy + n[2] * dz
        if cosv < 0.05: continue
        x, y, z = q
        # (P0 est déjà recentré, comme les points)
        px = int((x * ux + y * uy + z * uz) / PIX + T / 2); py = int((x * vx + y * vy + z * vz) / PIX + T / 2)
        prof = x * dx + y * dy + z * dz
        m = -1e9
        for j in (-1, 0, 1):
            if 0 <= py + j < T:
                base = (py + j) * T
                for i2 in (-1, 0, 1):
                    if 0 <= px + i2 < T and zb[base + px + i2] > m: m = zb[base + px + i2]
        poids[i] += cosv
        if prof >= m - TOL:
            vus[i] += cosv; visible[i] = 1
    if di % 5 == 0: print("direction", di, "/", len(dirs), round(time.time() - t0, 1), "s", flush=True)


def octet(i, g):
    occ = 0.0 if poids[i] <= 0 else 1.0 - vus[i] / poids[i]
    return g + 4 * max(0, min(63, round(occ * 63)))


def enregistrement(q, n, b):
    return struct.pack("<hhhbbbB", int(round((q[0] - AXE) * 10000)), int(round(q[1] * 10000)), int(round(q[2] * 10000)),
                       *(int(round(c * 127)) for c in n), b)


with open(sys.argv[2], "wb") as f:
    gardes = 0
    for i, (q, n, g) in enumerate(points):
        if visible[i]:
            f.write(enregistrement(q, n, octet(i, g))); gardes += 1
print("points gardés", gardes, "sur", len(points))
with open(sys.argv[3], "wb") as f:
    i, nseg = len(points), 0
    for r, g in lignes:
        for k in range(len(r) - 1):
            if visible[i + k] and visible[i + k + 1]:
                f.write(enregistrement(*r[k], octet(i + k, g)) + enregistrement(*r[k + 1], octet(i + k + 1, g))); nseg += 1
        i += len(r)
print("segments gardés", nseg, round(time.time() - t0, 1), "s")
