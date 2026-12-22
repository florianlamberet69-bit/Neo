"""Banc d'essai historique du Desk : rejoue les stratégies sur le passé, SANS appeler les IA (gratuit).

Ce qu'on ne peut pas rejouer : le jugement de Fable et d'Opus, le carnet d'ordres et les baleines (pas d'historique
public) — ils comptent pour zéro ici. Ce qu'on rejoue : les signaux calculables, la calibration « marche en avant »
(chaque mois, seulement avec le passé), les stops et objectifs, les frais, le financement et la taille des mises.

Lancer :  .venv\\Scripts\\python.exe -m neo.trading.banc_historique   (≈ 2 à 4 min, résultat dans data/banc_historique.json)
"""
import bisect
import json
import math
import statistics
import time

from neo import config
from neo.trading import desk, marche

JOURS_CRYPTO = 365
FRAIS_C, FRAIS_A = desk.FRAIS["crypto"], desk.FRAIS["action"]
SORTIE = config.DOSSIER_DATA / "banc_historique.json"


# ---------------------------------------------------------------- données --------------------------------------

def _klines_1h(sym, jours):
    fin, lots = None, []
    while sum(len(l) for l in lots) < jours * 24:
        params = dict(symbol=sym, interval="1h", limit=1000)
        if fin:
            params["endTime"] = fin
        lot = desk._spot("/api/v3/klines", **params)
        if not lot:
            break
        lots.insert(0, lot)
        fin = lot[0][0] - 1
    b = [x for l in lots for x in l][-jours * 24:]
    return {"t": [x[0] // 1000 for x in b], "o": [float(x[1]) for x in b], "h": [float(x[2]) for x in b],
            "l": [float(x[3]) for x in b], "c": [float(x[4]) for x in b], "v": [float(x[5]) for x in b],
            "tb": [float(x[9]) for x in b]}


def _financements(sym, debut):
    """Taux de financement historiques (toutes les 8 h) → liste (t, taux)."""
    sortie, depart = [], debut * 1000
    for _ in range(4):
        lot = desk._lire(f"https://fapi.binance.com/fapi/v1/fundingRate?symbol={sym}&startTime={depart}&limit=1000")
        if not lot:
            break
        sortie += [(x["fundingTime"] // 1000, float(x["fundingRate"])) for x in lot]
        if len(lot) < 1000:
            break
        depart = lot[-1]["fundingTime"] + 1
    return sortie


# ---------------------------------------------------------------- mesures ---------------------------------------

def _mesures(courbe, operations=None, depart=10000.0):
    """courbe = [(t, valeur)] → gain, gain annualisé, pire recul, Sharpe (journalier annualisé)."""
    if len(courbe) < 2:
        return {}
    jours = {}
    for t, v in courbe:
        jours[t // 86400] = v
    vals = list(jours.values())
    r = [vals[i] / vals[i - 1] - 1 for i in range(1, len(vals))]
    sommet, recul = vals[0], 0.0
    for v in vals:
        sommet = max(sommet, v)
        recul = min(recul, v / sommet - 1)
    duree_ans = max(1e-9, (courbe[-1][0] - courbe[0][0]) / (365 * 86400))
    par_an = len(r) / duree_ans if r else 365
    gain = vals[-1] / depart - 1
    m = {"gain": round(gain, 4), "gain_annuel": round((1 + gain) ** (1 / duree_ans) - 1, 4) if gain > -1 else -1,
         "pire_recul": round(recul, 4),
         "sharpe": round(statistics.mean(r) / statistics.pstdev(r) * math.sqrt(par_an), 2) if len(r) > 2 and statistics.pstdev(r) else 0}
    if operations is not None:
        g = [o["gain"] for o in operations]
        m.update({"operations": len(g), "reussite": round(sum(x > 0 for x in g) / len(g), 3) if g else None,
                  "gain_moyen_R": round(statistics.mean(o["R"] for o in operations), 3) if g else None,
                  "frais": round(sum(o["frais"] for o in operations), 2),
                  "facteur_profit": round(sum(x for x in g if x > 0) / -sum(x for x in g if x < 0), 2) if any(x < 0 for x in g) else None})
    return m


def _moitie(courbe, operations, depart):
    """Les mêmes mesures sur la 1re et la 2e moitié : un résultat qui ne tient que sur une moitié est suspect."""
    milieu = courbe[len(courbe) // 2][0]
    a = [x for x in courbe if x[0] <= milieu]
    b = [x for x in courbe if x[0] >= milieu]
    oa = [o for o in operations if o["t"] <= milieu] if operations is not None else None
    ob = [o for o in operations if o["t"] > milieu] if operations is not None else None
    return {"1re_moitie": _mesures(a, oa, a[0][1]), "2e_moitie": _mesures(b, ob, b[0][1])}


# ---------------------------------------------------------------- cryptos : la stratégie actuelle (12 h) -------

def _poids(cal, cl="crypto", inversion=False):
    """Même règle que le desk (poids_effectifs), sans l'apprentissage en ligne. inversion=True : l'ancienne règle
    (un signal contredit par l'historique récent était lu à l'envers)."""
    brut = {}
    for k in desk.SIGNAUX[cl]:
        c, signe, force = cal.get(k), 1, 1.0
        if c and c["n"] >= 300:
            if c["ic"] >= desk._seuil_ic(c):
                force = 0.8 + min(1.6, c["ic"] * 25)
            elif c["ic"] <= -desk._seuil_ic(c):
                signe, force = (-1, 0.8 + min(1.6, -c["ic"] * 25)) if inversion else (1, 0.15)
            else:
                force = 0.5
        brut[k] = (signe, desk.POIDS_BASE[cl][k] * force)
    total = sum(p for _, p in brut.values())
    return {k: (s, p / total) for k, (s, p) in brut.items()}


def _signaux_crypto_h(d, i, taux):
    c = d["c"]
    r = [math.log(c[j] / c[j - 1]) for j in range(i - 167, i + 1)]
    sigma = statistics.pstdev(r) or 1e-9                       # volatilité d'1 h sur 7 jours
    ratio = sum(d["tb"][i - 1:i + 1]) / max(1e-12, sum(d["v"][i - 1:i + 1]))
    return {"flux": desk._borne((2 * ratio - 1) * 4),
            "volatilite": math.tanh(math.log(c[i] / c[i - 24]) / (sigma * math.sqrt(24)) / 1.5),
            "carnet": 0.0, "baleines": 0.0,
            "financement": 0.0 if taux is None else desk._borne(-math.tanh(taux / 0.0003))}, sigma


def _calibrer_crypto(donnees, fin, jours=90):
    """IC de rang flux / tendance 24 h → rendement 12 h, sur les `jours` avant l'heure `fin` (index commun)."""
    res = {"flux": ([], []), "volatilite": ([], [])}
    for d in donnees.values():
        c = d["c"]
        for i in range(max(200, fin - jours * 24), fin - 12, 2):
            s, _ = _signaux_crypto_h(d, i, None)
            avenir = math.log(c[i + 12] / c[i])
            for k in res:
                res[k][0].append(s[k]); res[k][1].append(avenir)
    return {k: {"ic": desk._ic(*v), "n": len(v[0]), "n_eff": len(v[0]) // 6} for k, v in res.items() if len(v[0]) > 50}


def crypto_actuelle(donnees, fin_taux, seuil=0.08, positions_max=3, risque=0.01, duree_h=24, sans_inversion=False, inversion=False):
    depart = eq = 10000.0
    n = min(len(d["c"]) for d in donnees.values())
    ouvertes, operations, courbe = [], [], []
    cal, prochaine_cal = {}, 0
    temps_taux = {s: [t for t, _ in fin_taux.get(s) or []] for s in donnees}
    for i in range(200, n - 1):
        if i >= prochaine_cal:                                  # recalibrage mensuel, passé seulement
            cal = {} if sans_inversion else _calibrer_crypto(donnees, i)
            prochaine_cal = i + 30 * 24
        poids = _poids(cal, inversion=inversion)
        # 1. sorties sur la bougie suivante (stop d'abord si les deux sont touchés : prudent)
        for p in list(ouvertes):
            d = donnees[p["sym"]]
            h, l, c = d["h"][i], d["l"][i], d["c"][i]
            sortie = None
            if p["sens"] > 0:
                sortie = p["sl"] if l <= p["sl"] else p["tp"] if h >= p["tp"] else None
            else:
                sortie = p["sl"] if h >= p["sl"] else p["tp"] if l <= p["tp"] else None
            if sortie is None and i - p["i"] >= duree_h:
                sortie = c
            if sortie is not None:
                brut = p["sens"] * (sortie / p["entree"] - 1) * p["notionnel"]
                fin_taux_sym = fin_taux.get(p["sym"], [])
                fin = sum(r for t, r in fin_taux_sym if p["t"] < t <= d["t"][i]) * p["notionnel"] * p["sens"]
                frais = 2 * FRAIS_C * p["notionnel"]
                gain = brut - frais - fin
                eq += gain
                operations.append({"t": d["t"][i], "sym": p["sym"], "gain": gain, "R": gain / p["risque"], "frais": frais})
                ouvertes.remove(p)
        # 2. une entrée au plus par heure, comme un tour de desk
        if len(ouvertes) < positions_max:
            cands = []
            for sym, d in donnees.items():
                if any(p["sym"] == sym for p in ouvertes):
                    continue
                ft = fin_taux.get(sym) or []
                k = bisect.bisect_right(temps_taux[sym], d["t"][i]) - 1
                taux = ft[k][1] if k >= 0 else None
                s, sigma = _signaux_crypto_h(d, i, taux)
                z = sum(poids[k][0] * poids[k][1] * s[k] for k in s)
                p_long = 1 / (1 + math.exp(-4 * z))
                if abs(p_long - 0.5) >= seuil:
                    cands.append((abs(p_long - 0.5), sym, 1 if p_long >= 0.5 else -1, sigma))
            if cands:
                _, sym, sens, sigma = max(cands)
                d = donnees[sym]
                entree = d["c"][i]
                sl = desk._borne(sigma * math.sqrt(12), 0.012, 0.08)
                notionnel = min(eq * risque / sl, eq * 1.0)
                ouvertes.append({"sym": sym, "sens": sens, "entree": entree, "i": i, "t": d["t"][i], "notionnel": notionnel,
                                 "sl": entree * (1 - sens * sl), "tp": entree * (1 + sens * 1.8 * sl), "risque": eq * risque})
        latent = sum(p["sens"] * (donnees[p["sym"]]["c"][i] / p["entree"] - 1) * p["notionnel"] for p in ouvertes)
        courbe.append((next(iter(donnees.values()))["t"][i], eq + latent))
    return courbe, operations, depart


# ---------------------------------------------------------------- cryptos : tendance sur plusieurs semaines -----

def crypto_tendance(donnees, fin_taux, jours=30, long_seul=False, vol_cible=0.4):
    """Chaque jour : position dans le sens de la tendance des `jours` derniers jours, taille inversement proportionnelle
    à la volatilité (chaque crypto pèse le même risque), frais sur ce qui change, financement payé."""
    depart = eq = 10000.0
    n = min(len(d["c"]) for d in donnees.values())
    syms = list(donnees)
    poids = {s: 0.0 for s in syms}
    courbe, operations = [], []
    debut = jours * 24 + 24
    for i in range(debut, n, 24):
        # résultat de la journée écoulée avec les poids d'hier
        if i > debut:
            jour = 0.0
            for s in syms:
                d = donnees[s]
                r = d["c"][i] / d["c"][i - 24] - 1
                fin = sum(x for t, x in fin_taux.get(s, []) if d["t"][i - 24] < t <= d["t"][i])
                jour += poids[s] * (r - (fin if poids[s] > 0 else -fin))
            eq *= 1 + jour
        nouveaux = {}
        for s in syms:
            c = donnees[s]["c"]
            tendance = math.log(c[i] / c[i - jours * 24])
            r = [math.log(c[j] / c[j - 24]) for j in range(i - 30 * 24 + 24, i + 1, 24) if j - 24 >= 0]
            vol_an = (statistics.pstdev(r) or 0.02) * math.sqrt(365)
            sens = 1 if tendance > 0 else (0 if long_seul else -1)
            nouveaux[s] = max(-0.5, min(0.5, sens * vol_cible / vol_an / len(syms)))
        rotation = sum(abs(nouveaux[s] - poids[s]) for s in syms)
        frais = rotation * FRAIS_C * eq
        eq -= frais
        if rotation > 1e-9:
            operations.append({"t": donnees[syms[0]]["t"][i], "gain": 0.0, "R": 0.0, "frais": frais})
        poids = nouveaux
        courbe.append((donnees[syms[0]]["t"][i], eq))
    return courbe, None, depart, sum(o["frais"] for o in operations)


def acheter_garder(donnees, syms):
    n = min(len(donnees[s]["c"]) for s in syms)
    t = donnees[syms[0]]["t"]
    return [(t[i], 10000 * sum(donnees[s]["c"][i] / donnees[s]["c"][0] for s in syms) / len(syms)) for i in range(0, n, 24)]


# ---------------------------------------------------------------- actions ----------------------------------------

def _calibrer_actions(series, fin, jours=600):
    res = {k: ([], []) for k in desk.SIGNAUX["action"]}
    for x in series.values():
        for i in range(max(260, fin - jours), fin - desk.HORIZON_ACTION, 2):
            s, _ = desk._signaux_action_jour(x, i)
            avenir = math.log(x["c"][i + desk.HORIZON_ACTION] / x["c"][i])
            for k, v in s.items():
                res[k][0].append(v); res[k][1].append(avenir)
    return {k: {"ic": desk._ic(*v), "n": len(v[0]), "n_eff": len(v[0]) // 5} for k, v in res.items() if len(v[0]) > 50}


def actions_actuelle(series, ouv, debut, seuil=0.08, positions_max=3, risque=0.01, duree_j=15):
    """Achat seul : signal au jour i, achat à l'ouverture du jour i+1, stop 2 ATR, objectif 1,8 stop, 15 jours max."""
    depart = eq = 10000.0
    n = min(len(x["c"]) for x in series.values())
    ouvertes, operations, courbe = [], [], []
    cal, prochaine = {}, 0
    for i in range(debut, n - 1):
        if i >= prochaine:
            cal, prochaine = _calibrer_actions(series, i), i + 21
        poids = _poids(cal, "action")
        for p in list(ouvertes):
            x = series[p["sym"]]
            sortie = p["sl"] if x["l"][i] <= p["sl"] else p["tp"] if x["h"][i] >= p["tp"] else None
            if sortie is None and i - p["i"] >= duree_j:
                sortie = x["c"][i]
            if sortie is not None:
                frais = 2 * FRAIS_A * p["notionnel"]
                gain = (sortie / p["entree"] - 1) * p["notionnel"] - frais
                eq += gain
                operations.append({"t": x["t"][i], "sym": p["sym"], "gain": gain, "R": gain / p["risque"], "frais": frais})
                ouvertes.remove(p)
        if len(ouvertes) < positions_max:
            cands = []
            for sym, x in series.items():
                if any(p["sym"] == sym for p in ouvertes):
                    continue
                s, _ = desk._signaux_action_jour(x, i)
                z = sum(poids[k][0] * poids[k][1] * s[k] for k in s)
                p_long = 1 / (1 + math.exp(-4 * z))
                if p_long - 0.5 >= seuil:
                    cands.append((p_long, sym))
            if cands:
                _, sym = max(cands)
                x = series[sym]
                entree = ouv[sym][i + 1]
                c = x["c"]
                atr = sum(max(x["h"][j], c[j - 1]) - min(x["l"][j], c[j - 1]) for j in range(i - 13, i + 1)) / 14 / c[i]
                sl = desk._borne(atr * 2, 0.015, 0.12)
                notionnel = min(eq * risque / sl, eq * 0.3)
                ouvertes.append({"sym": sym, "entree": entree, "i": i + 1, "notionnel": notionnel, "risque": eq * risque,
                                 "sl": entree * (1 - sl), "tp": entree * (1 + 1.8 * sl)})
        latent = sum((series[p["sym"]]["c"][i] / p["entree"] - 1) * p["notionnel"] for p in ouvertes)
        courbe.append((series[next(iter(series))]["t"][i], eq + latent))
    return courbe, operations, depart


def actions_momentum(series, debut, garder=3):
    """Momentum 12-1 classique : chaque mois, on détient à parts égales les `garder` actions au meilleur 12-1."""
    eq, depart = 10000.0, 10000.0
    n = min(len(x["c"]) for x in series.values())
    tenues, courbe, frais_total = [], [], 0.0
    for i in range(debut, n):
        if tenues:
            eq *= 1 + sum(series[s]["c"][i] / series[s]["c"][i - 1] - 1 for s in tenues) / len(tenues)
        if (i - debut) % 21 == 0:
            score = sorted(series, key=lambda s: series[s]["c"][i - 21] / series[s]["c"][i - 252], reverse=True)[:garder]
            change = len(set(score) ^ set(tenues)) / (2 * garder) if tenues else 1.0
            f = change * 2 * FRAIS_A * eq
            eq -= f
            frais_total += f
            tenues = score
        courbe.append((series[next(iter(series))]["t"][i], eq))
    return courbe, depart, frais_total


# ---------------------------------------------------------------- tout lancer ------------------------------------

def lancer(trace=print):
    resultat = {"t": time.time(), "cryptos": {}, "actions": {}}
    trace("Cryptos : téléchargement d'un an de bougies d'1 h…")
    donnees, taux = {}, {}
    for sym in desk.CRYPTOS:
        try:
            donnees[sym] = _klines_1h(sym, JOURS_CRYPTO)
            taux[sym] = _financements(sym, donnees[sym]["t"][0])
        except Exception as e:
            trace(f"  {sym} ignoré ({e})")
    n = min(len(d["c"]) for d in donnees.values())
    for d in donnees.values():                                  # même longueur, alignées sur la fin
        for k in d:
            d[k] = d[k][-n:]
    resultat["cryptos"]["periode"] = [donnees[next(iter(donnees))]["t"][0], donnees[next(iter(donnees))]["t"][-1]]

    def note(groupe, nom, courbe, ops, depart, extra=None):
        m = _mesures(courbe, ops, depart)
        m.update(_moitie(courbe, ops, depart))
        if extra:
            m.update(extra)
        resultat[groupe][nom] = m
        trace(f"  {nom:<44} gain {m['gain']:+.1%}  recul {m['pire_recul']:.1%}  Sharpe {m['sharpe']:+.2f}"
              + (f"  {m['operations']} op., réussite {m['reussite']:.0%}" if m.get("operations") else ""))

    trace("Cryptos — références :")
    note("cryptos", "acheter et garder BTC", acheter_garder(donnees, ["BTCUSDT"]), None, 10000)
    note("cryptos", "acheter et garder les 12 (parts égales)", acheter_garder(donnees, list(donnees)), None, 10000)
    trace("Cryptos — stratégie actuelle du desk (horizon 12 h, sans les IA) :")
    for nom, kw in (("actuelle (seuil 0,08)", {}), ("ancienne règle : signal contredit lu à l'envers", {"inversion": True}),
                    ("sans aucune calibration", {"sans_inversion": True}),
                    ("actuelle, seuil plus strict 0,15", {"seuil": 0.15})):
        c, o, dep = crypto_actuelle(donnees, taux, **kw)
        note("cryptos", nom, c, o, dep)
    trace("Cryptos — tendance sur plusieurs semaines (journalier, risque égal par crypto) :")
    for jours in (7, 14, 30, 60):
        for long_seul in (False, True):
            c, _, dep, frais = crypto_tendance(donnees, taux, jours, long_seul)
            note("cryptos", f"tendance {jours} j{' (achat seul)' if long_seul else ' (hausse et baisse)'}", c, None, dep,
                 {"frais": round(frais, 2)})

    trace("Actions : téléchargement de 10 ans de bougies jour…")
    spy = marche.bougies("SPY", "1d", 2600)
    series, ouv, temps = {}, {}, {}
    for sym in desk.ACTIONS_DEFAUT:
        try:
            b = marche.bougies(sym, "1d", 2600)
            if len(b["c"]) < 800:
                continue
            series[sym], ouv[sym] = desk._series_action(b, spy), b["o"]
            temps[sym] = b["t"]
        except Exception as e:
            trace(f"  {sym} ignoré ({e})")
    n = min(len(x["c"]) for x in series.values())
    for sym in series:                                          # alignées sur la fin
        x = series[sym]
        for k in x:
            x[k] = x[k][-n:]
        ouv[sym], temps[sym] = ouv[sym][-n:], temps[sym][-n:]
        x["t"] = temps[sym]
    debut = 600 + 260
    resultat["actions"]["periode"] = [temps[next(iter(temps))][debut], temps[next(iter(temps))][-1]]
    spy_c = spy["c"][-n:]
    trace("Actions — références :")
    note("actions", "acheter et garder le S&P 500 (SPY)",
         [(temps[next(iter(temps))][i], 10000 * spy_c[i] / spy_c[debut]) for i in range(debut, n)], None, 10000)
    note("actions", "acheter et garder les 12 (parts égales)",
         [(temps[next(iter(temps))][i], 10000 * sum(series[s]["c"][i] / series[s]["c"][debut] for s in series) / len(series))
          for i in range(debut, n)], None, 10000)
    trace("Actions — stratégie actuelle du desk (achat seul, sans les IA) :")
    for nom, kw in (("actuelle (seuil 0,08)", {}), ("actuelle, seuil plus strict 0,15", {"seuil": 0.15})):
        c, o, dep = actions_actuelle(series, ouv, debut, **kw)
        note("actions", nom, c, o, dep)
    trace("Actions — momentum 12-1 mensuel :")
    for garder in (3, 4):
        c, dep, frais = actions_momentum(series, debut, garder)
        note("actions", f"momentum 12-1, les {garder} meilleures", c, None, dep, {"frais": round(frais, 2)})
    SORTIE.write_text(json.dumps(resultat, ensure_ascii=False, indent=1), encoding="utf-8")
    trace(f"Résultats enregistrés : {SORTIE}")
    return resultat


# ---------------------------------------------------------------- ETF, forex, futures --------------------------
# La stratégie la plus documentée sur ces marchés : le « suivi de tendance multi-actifs » (time-series momentum,
# Moskowitz-Ooi-Pedersen 2012 ; c'est ce que font les fonds « managed futures »). Chaque actif est tenu dans le sens
# de sa tendance, taille inversement proportionnelle à sa volatilité. Données Yahoo (gratuites ; futures en contrat
# continu, sans coût de roulement ; le portage du forex et le coût d'emprunt des ventes à découvert sont ignorés).

MULTI = {
    "etf": ["SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "GLD", "SLV", "XLE", "VNQ", "DBC"],
    "forex": ["EURUSD=X", "GBPUSD=X", "USDJPY=X", "AUDUSD=X", "USDCHF=X", "USDCAD=X", "NZDUSD=X"],
    "futures": ["ES=F", "NQ=F", "YM=F", "GC=F", "SI=F", "CL=F", "NG=F", "HG=F", "ZN=F", "ZB=F", "ZC=F", "ZW=F"],
}
FRAIS_MULTI = {"etf": 0.0005, "forex": 0.0002, "futures": 0.0003}     # par unité échangée (écart + commission)


def _series_multi(trace=print):
    """Clôtures jour alignées sur le calendrier du S&P 500 (valeur de la veille si un marché était fermé)."""
    spy = marche.bougies("SPY", "1d", 2600)
    jours = [t // 86400 for t in spy["t"]]
    series, groupe = {}, {}
    for g, liste in MULTI.items():
        for sym in liste:
            try:
                b = marche.bougies(sym, "1d", 2600)
            except Exception as e:
                trace(f"  {sym} ignoré ({e})")
                continue
            par_jour = {t // 86400: c for t, c in zip(b["t"], b["c"]) if c}
            c, dernier = [], None
            for j in jours:
                dernier = par_jour.get(j, dernier)
                c.append(dernier)
            if any(x is not None and x <= 0 for x in c):
                trace(f"  {sym} écarté (prix négatif dans l'historique, ex. pétrole avril 2020)")
                continue
            if sum(x is not None for x in c) > 1500:
                premier = next(x for x in c if x is not None)
                series[sym] = [x if x is not None else premier for x in c]
                groupe[sym] = g
    return [j * 86400 for j in jours], series, groupe


def tendance_multi(temps, series, groupe, syms, longueurs=(60, 120, 250), vol_cible=0.10, levier_max=3.0,
                   long_seul=False, tous_les=5, debut=260):
    """Toutes les semaines : signe moyen de la tendance sur plusieurs durées × (vol cible / vol de l'actif) / N."""
    eq = depart = 10000.0
    n = len(temps)
    poids = {s: 0.0 for s in syms}
    courbe, frais_total = [], 0.0
    for i in range(debut, n):
        eq *= 1 + sum(poids[s] * (series[s][i] / series[s][i - 1] - 1) for s in syms)
        if (i - debut) % tous_les == 0:
            nouveaux = {}
            for s in syms:
                c = series[s]
                signe = sum(1 if c[i] > c[i - L] else -1 for L in longueurs) / len(longueurs)
                if long_seul:
                    signe = max(0.0, signe)
                r = [math.log(c[j] / c[j - 1]) for j in range(i - 59, i + 1) if c[j - 1]]
                vol = (statistics.pstdev(r) or 0.01) * math.sqrt(252)
                nouveaux[s] = signe * min(1.0, vol_cible / vol) / len(syms) * len(syms) ** 0.5
            brut = sum(abs(w) for w in nouveaux.values())
            if brut > levier_max:
                nouveaux = {s: w * levier_max / brut for s, w in nouveaux.items()}
            f = sum(abs(nouveaux[s] - poids[s]) * FRAIS_MULTI[groupe[s]] for s in syms) * eq
            eq -= f
            frais_total += f
            poids = nouveaux
        courbe.append((temps[i], eq))
    return courbe, depart, frais_total


def lancer_multi(trace=print):
    trace("ETF, forex, futures : téléchargement de 10 ans de bougies jour (Yahoo)…")
    temps, series, groupe = _series_multi(trace)
    debut = 260
    res = {"periode": [temps[debut], temps[-1]], "actifs": {g: [s for s in series if groupe[s] == g] for g in MULTI}}

    def note(nom, courbe, dep, extra=None):
        m = _mesures(courbe, None, dep)
        m.update(_moitie(courbe, None, dep))
        m.update(extra or {})
        res[nom] = m
        trace(f"  {nom:<52} {m['gain_annuel']:+.1%}/an  recul {m['pire_recul']:.1%}  Sharpe {m['sharpe']:+.2f}  "
              f"(1re moitié {m['1re_moitie']['sharpe']:+.2f}, 2e {m['2e_moitie']['sharpe']:+.2f})")

    spy, tlt = series["SPY"], series.get("TLT")
    trace("Références :")
    note("acheter et garder le S&P 500 (SPY)", [(temps[i], 10000 * spy[i] / spy[debut]) for i in range(debut, len(temps))], 10000)
    if tlt:
        eq, c = 10000.0, []
        for i in range(debut, len(temps)):
            if i > debut:
                eq *= 1 + 0.6 * (spy[i] / spy[i - 1] - 1) + 0.4 * (tlt[i] / tlt[i - 1] - 1)
            c.append((temps[i], eq))
        note("60 % actions / 40 % obligations", c, 10000)
    trace("Suivi de tendance (hausse et baisse, volatilité visée 10 %/an) :")
    tous = list(series)
    for nom, syms, kw in (("tout (ETF + forex + futures)", tous, {}),
                          ("ETF seulement", [s for s in tous if groupe[s] == "etf"], {}),
                          ("forex seulement", [s for s in tous if groupe[s] == "forex"], {}),
                          ("futures seulement", [s for s in tous if groupe[s] == "futures"], {}),
                          ("tout, tendance 250 j seule", tous, {"longueurs": (250,)}),
                          ("tout, tendance 60 j seule", tous, {"longueurs": (60,)}),
                          ("tout, rééquilibré chaque mois", tous, {"tous_les": 21}),
                          ("ETF en achat seul", [s for s in tous if groupe[s] == "etf"], {"long_seul": True})):
        if syms:
            c, dep, frais = tendance_multi(temps, series, groupe, syms, **kw)
            note(nom, c, dep, {"frais": round(frais, 2)})
    try:
        d = json.loads(SORTIE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    d["multi"] = res
    SORTIE.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


if __name__ == "__main__":
    import sys
    lancer_multi() if "--multi" in sys.argv else lancer()
