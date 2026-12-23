"""Banc d'essai du desk COMPLET (sans IA) : rejoue jour par jour, sur plusieurs années, les desks tendance et momentum
avec EXACTEMENT les règles du desk en direct (desk.poids_tendance, desk.score_momentum, desk.facteur_vol,
desk.niveau_frein, desk.facteur_expo, desk._taux_frais) : même code des deux côtés, frais et glissement compris.

Ce qu'il ne rejoue pas : les IA (jugement non reproductible), le financement des ventes à découvert crypto (variable,
souvent en faveur des vendeurs en marché haussier), et la reprise après un frein de niveau 2 (supposée 30 jours après).
Biais connu : l'univers du momentum actions = les grandes valeurs d'AUJOURD'HUI (gagnants connus d'avance) ; le
momentum sur fonds indiciels n'a pas ce biais.

Lancer :  .venv\\Scripts\\python.exe -m neo.trading.banc_desk     (résultat dans data/banc_desk.json)
"""
import json
import math
import pickle
import statistics
import time

from neo import config
from neo.trading import desk, marche

SORTIE = config.DOSSIER_DATA / "banc_desk.json"
CACHE = config.DOSSIER_DATA / "banc_desk_cache.pkl"
DEBUT = "2020-06-01"
# Momentum sur fonds indiciels (secteurs, pays, matières, obligations) : pas de biais de survie.
FONDS = desk.FONDS_MOMENTUM
FONDS_GARDER = desk.FONDS_GARDER
REPRISE_JOURS = 30
J = 86400


# ---------------------------------------------------------------- données (mises en cache sur disque)
def _crypto(sym, debut):
    out, t = {}, debut * 1000
    while True:
        k = desk._spot("/api/v3/klines", symbol=sym, interval="1d", startTime=t, limit=1000)
        for x in k[:-1] if len(k) < 1000 else k:
            out[int(x[0]) // 1000 // J] = float(x[4])
        if len(k) < 1000:
            return out
        t = int(k[-1][0]) + J * 1000


def _action(sym):
    b = marche.bougies(sym, "1d", 3000)
    return {int(t) // J: c for t, c in zip(b["t"], b["c"])}


def charger_donnees(trace=print, rafraichir=False):
    if CACHE.exists() and not rafraichir and time.time() - CACHE.stat().st_mtime < 3 * J:
        return pickle.loads(CACHE.read_bytes())
    debut = int(time.mktime(time.strptime("2019-01-01", "%Y-%m-%d")))
    d = {"crypto": {}, "action": {}}
    for s in desk.CRYPTOS:
        try:
            d["crypto"][s] = _crypto(s, debut)
        except Exception as e:
            trace(f"  {s} ignoré : {e}")
    for s in dict.fromkeys(desk.UNIVERS_MOMENTUM + FONDS):
        try:
            d["action"][s] = _action(s)
        except Exception as e:
            trace(f"  {s} ignoré : {e}")
        time.sleep(0.2)
    CACHE.write_bytes(pickle.dumps(d))
    return d


# ---------------------------------------------------------------- simulation
def simuler(d, vol_cible=desk.VOL_COMPTE_CIBLE, frein=True, momentum="mixte", tendance_delta=True,
            part_t=0.4, part_m=0.2, depart=10000.0, debut=DEBUT, fin=None):
    vieux = desk.VOL_COMPTE_CIBLE
    desk.VOL_COMPTE_CIBLE = vol_cible
    try:
        return _simuler(d, frein, momentum, tendance_delta, part_t, part_m, depart, debut, fin)
    finally:
        desk.VOL_COMPTE_CIBLE = vieux


def _simuler(d, frein, momentum, tendance_delta, part_t, part_m, depart, debut, fin):
    j0 = int(time.mktime(time.strptime(debut, "%Y-%m-%d"))) // J
    j1 = fin or max(max(x) for x in d["crypto"].values())
    jours_bourse = sorted(d["action"]["SPY"])
    prix, hist, rend = {}, {}, {}
    for cl in ("crypto", "action"):
        for s, ser in d[cl].items():
            hist[s] = []
            rend[s] = {}
    qte = {}                                   # (desk, actif) → quantité signée
    cash, courbe, frais_total = depart, [], 0.0
    fr = {"niveau": 0, "sommet": depart, "jusqua": 0}
    f_vol, n_bourse, derniere_m = 1.0, 0, -999
    journal = {"freins": 0, "frais": 0.0, "f_vol_min": 1.0, "f_vol_moyen": []}

    def valeur():
        return cash + sum(q * prix.get(s, 0) for (_, s), q in qte.items())

    def trader(cle, voulu_q, taux):
        nonlocal cash, frais_total
        s = cle[1]
        dq = voulu_q - qte.get(cle, 0.0)
        if not dq:
            return
        cash -= dq * prix[s]
        f = abs(dq) * prix[s] * taux
        cash -= f
        frais_total += f
        qte[cle] = voulu_q

    for jour in range(j0 - 400, j1 + 1):
        bourse = jour in d["action"]["SPY"]
        for cl in ("crypto", "action"):
            for s, ser in d[cl].items():
                if jour in ser:
                    if s in prix and prix[s] > 0:
                        rend[s][jour] = math.log(ser[jour] / prix[s])
                    prix[s] = ser[jour]
                    hist[s].append(ser[jour])
        if bourse:
            n_bourse += 1
        if jour < j0:
            continue
        v = valeur()
        # ---- frein (sur le compte entier)
        if frein:
            if fr["niveau"] == 2 and jour >= fr["jusqua"]:
                fr.update(niveau=0, sommet=v)                  # reprise humaine supposée
            fr["sommet"] = max(fr["sommet"], v)
            avant = fr["niveau"]
            fr["niveau"] = desk.niveau_frein(1 - v / fr["sommet"], avant)
            if fr["niveau"] == 2 and avant != 2:
                fr["jusqua"] = jour + REPRISE_JOURS
                journal["freins"] += 1
        f_frein = {0: 1.0, 1: 0.5, 2: 0.0}[fr["niveau"]]
        if fr["niveau"] == 2:
            courbe.append((jour * J, valeur()))
            continue
        # ---- agitation du compte (corrélations comprises) : expositions « avant réduction »
        expos = {}
        for (_, s), q in qte.items():
            expos[s] = expos.get(s, 0.0) + q * prix[s] / (f_vol or 1)
        f_vol = desk.facteur_vol(desk.vol_compte(expos, {s: {k: r for k, r in rend[s].items() if k > jour - 90}
                                                          for s in expos}, v))
        journal["f_vol_min"] = min(journal["f_vol_min"], f_vol)
        journal["f_vol_moyen"].append(f_vol)
        # ---- desk tendance : chaque jour
        budget = part_t * v * f_frein * f_vol
        cibles = {s: desk.poids_tendance(hist[s]) for s in d["crypto"] if len(hist[s]) > 31 and jour in d["crypto"][s]}
        f_expo = desk.facteur_expo(0.0, sum(c["poids"] * budget for c in cibles.values()), v)
        for s, c in cibles.items():
            cle = ("t", s)
            voulu = c["poids"] * budget * f_expo
            actuel = qte.get(cle, 0.0) * prix[s]
            if actuel and actuel * voulu > 0 and abs(voulu - actuel) <= desk.TENDANCE_ECART * abs(actuel):
                continue
            taux = desk._taux_frais(s, "tendance")
            if not tendance_delta and actuel:                 # le desk en direct ferme puis rouvre
                trader(cle, 0.0, taux)
            trader(cle, voulu / prix[s] if abs(voulu) >= 20 else 0.0, taux)
        # ---- desk momentum : tous les 21 jours de Bourse
        if bourse and n_bourse - derniere_m >= 21:
            derniere_m = n_bourse
            budget_m = part_m * v * f_frein * f_vol
            choix = {}
            if momentum in ("actions", "mixte"):
                sc = sorted(((s, desk.score_momentum(hist[s])) for s in desk.UNIVERS_MOMENTUM if s in hist),
                            key=lambda x: -(x[1] if x[1] is not None else -9))
                top = [s for s, x in sc if x is not None][:desk.MOMENTUM_GARDER]
                part = budget_m * (1 - desk.FONDS_PART if momentum == "mixte" else 1.0)
                for s in top:
                    choix[("m", s)] = part / len(top)
            if momentum in ("fonds", "mixte"):
                sc = sorted(((s, desk.score_momentum(hist[s])) for s in FONDS if s in hist),
                            key=lambda x: -(x[1] if x[1] is not None else -9))
                top = [s for s, x in sc if x is not None and x > 0][:FONDS_GARDER]   # filtre absolu : hausse seulement
                part = budget_m * (desk.FONDS_PART if momentum == "mixte" else 1.0)
                for s in top:
                    choix[("f", s)] = choix.get(("f", s), 0) + part / FONDS_GARDER
            for cle in [k for k in qte if k[0] in ("m", "f")]:
                if cle not in choix:
                    trader(cle, 0.0, desk._taux_frais(cle[1], "momentum"))
            for cle, voulu in choix.items():
                actuel = qte.get(cle, 0.0) * prix[cle[1]]
                if actuel and abs(actuel - voulu) <= desk.TENDANCE_ECART * actuel:
                    continue
                trader(cle, voulu / prix[cle[1]], desk._taux_frais(cle[1], "momentum"))
        courbe.append((jour * J, valeur()))
    journal["f_vol_moyen"] = round(statistics.mean(journal["f_vol_moyen"]), 3) if journal["f_vol_moyen"] else 1.0
    journal["frais"] = round(frais_total, 2)
    return courbe, journal


def _ref(d, poids, debut=DEBUT, depart=10000.0):
    """Placement passif rééquilibré chaque mois : poids = {actif: part}."""
    j0 = int(time.mktime(time.strptime(debut, "%Y-%m-%d"))) // J
    j1 = max(max(x) for x in d["crypto"].values())
    prix, q, cash, courbe, mois = {}, {}, depart, [], None
    for jour in range(j0 - 10, j1 + 1):
        for s in poids:
            ser = d["crypto"].get(s) or d["action"].get(s)
            if jour in ser:
                prix[s] = ser[jour]
        if jour < j0 or len(prix) < len(poids):
            continue
        v = cash + sum(q.get(s, 0) * prix[s] for s in poids)
        m = time.strftime("%Y-%m", time.gmtime(jour * J))
        if m != mois:
            mois = m
            for s, p in poids.items():
                q[s] = v * p / prix[s]
            cash = v - sum(q[s] * prix[s] for s in poids)
        courbe.append((jour * J, cash + sum(q[s] * prix[s] for s in poids)))
    return courbe


def mesures(courbe):
    from neo.trading.banc_historique import _mesures
    m = _mesures(courbe, depart=courbe[0][1])
    milieu = courbe[len(courbe) // 2][0]
    a = [x for x in courbe if x[0] <= milieu]
    b = [x for x in courbe if x[0] >= milieu]
    m["1re_moitie"] = _mesures(a, depart=a[0][1]).get("sharpe")
    m["2e_moitie"] = _mesures(b, depart=b[0][1]).get("sharpe")
    annees = {}
    for t, v in courbe:
        annees.setdefault(time.strftime("%Y", time.gmtime(t)), []).append(v)
    prec = courbe[0][1]
    m["par_an"] = {}
    for an, vals in annees.items():
        m["par_an"][an] = round(vals[-1] / prec - 1, 4)
        prec = vals[-1]
    return m


VARIANTES = {
    "desk actuel (règles en vigueur)": {},
    "sans coupe-circuit de volatilité": dict(vol_cible=0),
    "avec une cible de volatilité à 12 %": dict(vol_cible=0.12),
    "sans frein": dict(frein=False),
    "momentum actions seules (biais de survie)": dict(momentum="actions"),
    "momentum fonds seuls": dict(momentum="fonds"),
    "tendance : fermer puis rouvrir (ancienne règle)": dict(tendance_delta=False),
}


def lancer(trace=print):
    d = charger_donnees(trace)
    res = {"t": time.time(), "debut": DEBUT, "variantes": {}, "references": {}}
    for nom, opt in VARIANTES.items():
        courbe, j = simuler(d, **opt)
        res["variantes"][nom] = {**mesures(courbe), **j}
        m = res["variantes"][nom]
        trace(f"{nom:62s} {m['gain_annuel']:+7.1%}/an  recul {m['pire_recul']:+6.1%}  Sharpe {m['sharpe']:5.2f} "
              f"({m['1re_moitie']:.2f} / {m['2e_moitie']:.2f})  frais {j['frais']:,.0f} $  freins {j['freins']}")
    for nom, poids in {"garder du bitcoin": {"BTCUSDT": 1}, "fonds S&P 500": {"SPY": 1},
                       "60 % actions / 40 % obligations": {"SPY": 0.6, "IEF": 0.4}}.items():
        m = mesures(_ref(d, poids))
        res["references"][nom] = m
        trace(f"{nom:62s} {m['gain_annuel']:+7.1%}/an  recul {m['pire_recul']:+6.1%}  Sharpe {m['sharpe']:5.2f} "
              f"({m['1re_moitie']:.2f} / {m['2e_moitie']:.2f})")
    SORTIE.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


if __name__ == "__main__":
    lancer()
