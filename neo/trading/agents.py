"""Les agents spécialisés de Néo Trading : chacun lit le marché à sa façon et donne un signal entre -1 (vendre) et +1
(acheter). Le cerveau central (Néo Trader IA) les écoute tous et pondère chacun selon ses résultats passés.

D'où vient leur code (voir LICENCES-TRADING.md) :
- Tendance      ← LEAN EmaCrossAlphaModel (QuantConnect, Apache 2.0) + filtre ADX de « ta » (MIT)
- Momentum      ← LEAN MacdAlphaModel : signal MACD / prix, seuil de rebond (« bounce threshold »)
- Contrarien    ← LEAN RsiAlphaModel : machine à états TRIPPED_LOW / MIDDLE / TRIPPED_HIGH (30/70, rebond 35/65)
                  + %B des Bandes de Bollinger (ta)
- Cassure       ← canal de Donchian (« Turtle trading ») confirmé par le MFI et l'OBV (ta)
- Apprenti RL   ← l'environnement StockTradingEnv de FinRL (AI4Finance, MIT) : action dans [-1, 1], récompense =
                  variation du portefeuille × reward_scaling, frais par transaction, liquidation si turbulence ;
                  ses indicateurs par défaut (macd, boll_ub, boll_lb, rsi_30, cci_30, dx_30, close_30_sma,
                  close_60_sma). FinRL entraîne avec PPO (stable-baselines3) ; ici, sans PyTorch, la politique
                  (linéaire + tanh) est entraînée par stratégies d'évolution (Salimans et al., OpenAI 2017).
- Risque        ← indice de turbulence de FinRL + volatilité (ATR) : ne dit pas « acheter » ou « vendre »,
                  mais « combien exposer » (0 à 1).
L'agent Actualités (Claude + recherche web) est dans cerveau.py, avec les rôles repris de TradingAgents.
"""
import math
import random

from neo.trading import indicateurs as ind
from neo.trading.indicateurs import NAN, nan

FRAIS = 0.001                       # 0,1 % par transaction (comme FinRL et la plupart des exchanges)


def _clip(x, a=-1.0, b=1.0):
    return a if x < a else b if x > b else x


def _z(x):
    return 0.0 if nan(x) else x


# ---------------------------------------------------------------- les signaux ----------------------------------

def signal_tendance(b, p, cache):
    """LEAN EmaCrossAlphaModel : haussier tant que l'EMA rapide est au-dessus de la lente ; la force dépend de
    l'écart (en ATR) et de l'ADX (une tendance sans force vaut moins)."""
    c = b["c"]
    rapide = cache.get(("ema", p["rapide"])) or cache.setdefault(("ema", p["rapide"]), ind.ema(c, p["rapide"]))
    lente = cache.get(("ema", p["lente"])) or cache.setdefault(("ema", p["lente"]), ind.ema(c, p["lente"]))
    atr = cache.get("atr") or cache.setdefault("atr", ind.atr(b["h"], b["l"], c, 14))
    adx = cache.get("adx") or cache.setdefault("adx", ind.adx(b["h"], b["l"], c, 14)[0])
    sortie = []
    for f, s, a, x in zip(rapide, lente, atr, adx):
        if nan(f) or nan(s) or nan(a) or a == 0:
            sortie.append(0.0)
            continue
        force = 0.5 + 0.5 * min(1.0, _z(x) / 25)
        sortie.append(_clip((f - s) / (0.5 * a)) * force)
    return sortie


def signal_momentum(b, p, cache):
    """LEAN MacdAlphaModel : signal MACD normalisé par le prix ; au-delà du seuil de rebond → haut / bas, sinon plat.
    (Ici progressif : 1 seuil = ½, 2 seuils = plein signal.)"""
    c = b["c"]
    cle = ("macd", p["rapide"], p["lente"])
    ligne, sig, histo = cache.get(cle) or cache.setdefault(cle, ind.macd(c, p["rapide"], p["lente"], 9))
    sortie = []
    for prix, s, h in zip(c, sig, histo):
        if nan(s) or not prix:
            sortie.append(0.0)
            continue
        norm = s / prix
        if abs(norm) <= p["rebond"]:
            sortie.append(0.25 * _clip(h / (prix * p["rebond"])))    # zone plate : seul l'histogramme parle, doucement
        else:
            sortie.append(_clip(norm / (2 * p["rebond"])))
    return sortie


def signal_contrarien(b, p, cache):
    """LEAN RsiAlphaModel : RSI < bas → état TRIPPED_LOW (on achète le rebond) jusqu'à ce qu'il repasse bas+5 ;
    RSI > haut → TRIPPED_HIGH. Renforcé par le %B de Bollinger (hors des bandes = excès)."""
    c = b["c"]
    rsi = cache.get(("rsi", p["periode"])) or cache.setdefault(("rsi", p["periode"]), ind.rsi(c, p["periode"]))
    pb = cache.get("pb") or cache.setdefault("pb", ind.bollinger(c, 20, 2.0)[3])
    bas, haut = p["seuil"], 100 - p["seuil"]
    etat, direction, reste, sortie = "milieu", 0, 0, []
    for r, x in zip(rsi, pb):
        if nan(r):
            sortie.append(0.0)
            continue
        precedent = etat
        if r > haut:
            etat = "haut"
        elif r < bas:
            etat = "bas"
        elif etat == "bas" and r > bas + 5:
            etat = "milieu"
        elif etat == "haut" and r < haut - 5:
            etat = "milieu"
        if etat != precedent and etat != "milieu":                     # LEAN : un « insight » à chaque changement d'état
            direction, reste = (1 if etat == "bas" else -1), p["periode"]
        elif reste > 0:
            reste -= 1                                                 # … qui dure `periode` bougies
        s = direction * reste / p["periode"] if reste > 0 else 0.0
        if not nan(x):
            s += 0.5 * _clip((0.5 - x) * 2)                              # %B : sous la bande basse → +, au-dessus → -
        sortie.append(_clip(s))
    return sortie


def signal_cassure(b, p, cache):
    """Canal de Donchian : la clôture casse le plus haut des n dernières bougies (achat) ou le plus bas (vente),
    validé si l'argent suit (MFI) ; le signal s'éteint doucement ensuite."""
    c, n = b["c"], p["n"]
    haut, bas = cache.get(("don", n)) or cache.setdefault(("don", n), ind.donchian(b["h"], b["l"], n))
    mfi = cache.get("mfi") or cache.setdefault("mfi", ind.mfi(b["h"], b["l"], c, b["v"], 14))
    sortie, courant = [0.0], 0.0
    for i in range(1, len(c)):
        courant *= p["memoire"]
        if not nan(haut[i - 1]):
            confirme = 1.0 if nan(mfi[i]) else 0.5 + 0.5 * _clip((mfi[i] - 50) / 30, -1, 1) * (1 if c[i] > haut[i - 1] else -1)
            if c[i] > haut[i - 1]:
                courant = max(courant, confirme)
            elif c[i] < bas[i - 1]:
                courant = min(courant, -confirme)
        sortie.append(_clip(courant))
    return sortie


# ---------------------------------------------------------------- l'apprenti (FinRL) ---------------------------

def caracteristiques(b, cache):
    """Les indicateurs par défaut de FinRL (config.INDICATORS), rendus sans unité pour la politique."""
    if "carac" in cache:
        return cache["carac"]
    c = b["c"]
    _, _, histo = ind.macd(c)
    _, haut, bas, pb = ind.bollinger(c, 20, 2.0)
    rsi30, cci30 = ind.rsi(c, 30), ind.cci(b["h"], b["l"], c, 30)
    adx30, dip, din = ind.adx(b["h"], b["l"], c, 30)
    sma30, sma60 = ind.sma(c, 30), ind.sma(c, 60)
    atr = cache.get("atr") or cache.setdefault("atr", ind.atr(b["h"], b["l"], c, 14))
    r = ind.rendements(c)
    vol = ind.ecart_type(r, 30)
    lignes = []
    for i in range(len(c)):
        a = atr[i] if not nan(atr[i]) and atr[i] else c[i] * 0.01
        lignes.append([
            _clip(_z(histo[i]) / a, -3, 3),                                  # macd
            _clip((_z(pb[i]) - 0.5) * 2, -3, 3),                             # position dans les bandes (boll_ub / boll_lb)
            (_z(rsi30[i]) - 50) / 25 if not nan(rsi30[i]) else 0.0,         # rsi_30
            _clip(_z(cci30[i]) / 150, -3, 3),                                # cci_30
            (_z(adx30[i]) / 50) * (1 if _z(dip[i]) >= _z(din[i]) else -1),  # dx_30, avec son sens
            _clip((c[i] / sma30[i] - 1) / (a / c[i]) / 4, -3, 3) if not nan(sma30[i]) else 0.0,   # close_30_sma
            _clip((c[i] / sma60[i] - 1) / (a / c[i]) / 6, -3, 3) if not nan(sma60[i]) else 0.0,   # close_60_sma
            _clip(r[i] / (_z(vol[i]) or 0.01), -3, 3),                        # le dernier rendement, en écarts-types
            1.0,                                                             # biais
        ])
    cache["carac"] = lignes
    return lignes


def _politique(poids, x):
    return math.tanh(sum(w * v for w, v in zip(poids, x)))


def _episode(poids, carac, r, turb, debut, fin, seuil_turb):
    """Un épisode de l'environnement FinRL (long seulement, comme le trading spot) : l'action fixe l'exposition,
    la récompense est la variation du portefeuille moins les frais ; turbulence trop forte → tout est vendu."""
    valeur, expo = 1.0, 0.0
    for i in range(debut, fin - 1):
        action = _politique(poids, carac[i])
        cible = 0.0 if turb[i] > seuil_turb else max(0.0, action)
        valeur *= 1 - FRAIS * abs(cible - expo)
        expo = cible
        valeur *= 1 + expo * r[i + 1]
    return math.log(max(valeur, 1e-9))


def entrainer_apprenti(b, cache, debut, fin, generations=45, population=24, graine=7):
    """Stratégies d'évolution (OpenAI ES, échantillonnage en miroir) sur l'environnement FinRL."""
    alea = random.Random(graine)
    carac, r = caracteristiques(b, cache), ind.rendements(b["c"])
    turb = cache.get("turb") or cache.setdefault("turb", ind.turbulence(b["c"], min(250, max(60, (fin - debut) // 3))))
    seuil = _seuil_turbulence(turb[debut:fin])
    dim = len(carac[0])
    poids = [0.0] * dim
    sigma, pas = 0.12, 0.05
    historique = []
    for g in range(generations):
        bruits, scores = [], []
        for _ in range(population // 2):
            e = [alea.gauss(0, 1) for _ in range(dim)]
            for signe in (1, -1):
                essai = [w + signe * sigma * x for w, x in zip(poids, e)]
                bruits.append([signe * x for x in e])
                scores.append(_episode(essai, carac, r, turb, debut, fin, seuil))
        # rangs centrés (robuste aux valeurs extrêmes, comme dans l'article ES)
        ordre = sorted(range(len(scores)), key=lambda k: scores[k])
        rangs = [0.0] * len(scores)
        for k, idx in enumerate(ordre):
            rangs[idx] = k / (len(scores) - 1) - 0.5
        for d in range(dim):
            grad = sum(rangs[k] * bruits[k][d] for k in range(len(scores))) / (len(scores) * sigma)
            poids[d] += pas * grad - 0.002 * poids[d]
        historique.append(round(_episode(poids, carac, r, turb, debut, fin, seuil), 5))
    return {"poids": [round(w, 5) for w in poids], "seuil_turbulence": seuil, "courbe": historique}


def signal_apprenti(b, p, cache):
    if not p.get("poids"):
        return [0.0] * len(b["c"])
    carac = caracteristiques(b, cache)
    return [_politique(p["poids"], x) for x in carac]


# ---------------------------------------------------------------- le risque ------------------------------------

def _seuil_turbulence(turb):
    """FinRL prend le quantile 99 % de la turbulence de l'entraînement comme seuil."""
    valeurs = sorted(t for t in turb if t > 0)
    return valeurs[int(0.99 * (len(valeurs) - 1))] if valeurs else 25.0


def facteur_risque(b, cache, seuil_turb=None):
    """De 0 à 1 : la part de l'exposition voulue qu'il est raisonnable de prendre maintenant."""
    c = b["c"]
    atr = cache.get("atr") or cache.setdefault("atr", ind.atr(b["h"], b["l"], c, 14))
    turb = cache.get("turb") or cache.setdefault("turb", ind.turbulence(c, min(250, len(c) // 3)))
    seuil = seuil_turb or _seuil_turbulence(turb)
    atrp = [NAN if nan(a) else a / x for a, x in zip(atr, c)]
    connus = sorted(x for x in atrp if not nan(x))
    mediane = connus[len(connus) // 2] if connus else 0.01
    sortie = []
    for i in range(len(c)):
        f = 1.0
        if not nan(atrp[i]) and atrp[i] > 0:
            f = _clip(mediane / atrp[i], 0.25, 1.0)                         # volatilité au-dessus de la normale → moins
        if turb[i] > seuil:
            f = 0.0                                                        # FinRL : turbulence extrême → tout vendre
        elif turb[i] > seuil * 0.5:
            f *= 0.6
        sortie.append(round(f, 3))
    return sortie, seuil


# ---------------------------------------------------------------- le catalogue ---------------------------------

AGENTS = {
    "tendance": {
        "nom": "Tendance", "icone": "↗", "source": "LEAN · EmaCrossAlphaModel + ADX (ta)",
        "role": "Suit les grandes tendances : croisement de moyennes exponentielles, filtré par la force de la tendance.",
        "fonction": signal_tendance,
        "grille": [{"rapide": a, "lente": b} for a, b in ((8, 21), (12, 26), (20, 50), (50, 200))],
    },
    "momentum": {
        "nom": "Momentum", "icone": "⚡", "source": "LEAN · MacdAlphaModel",
        "role": "Mesure l'accélération du prix (MACD) : entre quand l'élan dépasse le seuil de rebond.",
        "fonction": signal_momentum,
        "grille": [{"rapide": a, "lente": b, "rebond": s} for a, b in ((12, 26), (8, 17)) for s in (0.001, 0.003, 0.01)],
    },
    "contrarien": {
        "nom": "Contrarien", "icone": "⇄", "source": "LEAN · RsiAlphaModel + Bollinger (ta)",
        "role": "Parie sur le retour à la normale après les excès : RSI en zone extrême, prix hors des bandes.",
        "fonction": signal_contrarien,
        "grille": [{"periode": n, "seuil": s} for n in (7, 14, 21) for s in (20, 25, 30)],
    },
    "cassure": {
        "nom": "Cassure", "icone": "⤒", "source": "Donchian (Turtle) + MFI (ta)",
        "role": "Guette les sorties de range : nouveau plus haut ou plus bas, confirmé par les flux d'argent.",
        "fonction": signal_cassure,
        "grille": [{"n": n, "memoire": m} for n in (20, 40, 55) for m in (0.9, 0.97)],
    },
    "apprenti": {
        "nom": "Apprenti RL", "icone": "◎", "source": "FinRL · StockTradingEnv (stratégies d'évolution)",
        "role": "Une IA qui apprend seule, par essais et erreurs, quelle exposition prendre selon les indicateurs FinRL.",
        "fonction": signal_apprenti,
        "grille": None,                                   # entraîné, pas cherché sur une grille
    },
}
ORDRE = list(AGENTS)


# ---------------------------------------------------------------- mesures ------------------------------------

def mesurer(signal, r, debut, fin):
    """Résultat d'un signal joué tel quel (long et court) de debut à fin : rendement, Sharpe, taux de réussite."""
    gains, reussis, tentes, expo = [], 0, 0, 0.0
    for i in range(debut, fin - 1):
        s = signal[i]
        g = s * r[i + 1] - FRAIS * abs(s - expo)
        expo = s
        gains.append(g)
        if abs(s) > 0.1:
            tentes += 1
            reussis += (s > 0) == (r[i + 1] > 0)
    if not gains:
        return {"rendement": 0.0, "sharpe": 0.0, "reussite": 0.0, "n": 0}
    m = sum(gains) / len(gains)
    et = math.sqrt(sum((x - m) ** 2 for x in gains) / len(gains)) or 1e-9
    total = 1.0
    for x in gains:
        total *= 1 + x
    return {"rendement": round(total - 1, 4), "sharpe": round(m / et * math.sqrt(len(gains)), 3),
            "reussite": round(reussis / tentes, 3) if tentes else 0.0, "n": tentes}


def poids_hedge(signaux, r, debut, fin, eta=None):
    """L'algorithme « Hedge » (poids multiplicatifs) : chaque agent gagne du poids quand il a vu juste.
    Récompense = signal × rendement suivant / volatilité ; mélangé à 20 % d'uniforme pour ne jamais faire taire
    complètement un agent (le marché change)."""
    noms = list(signaux)
    vol = ind.ecart_type(r, 30)
    cumul = {n: 0.0 for n in noms}
    pas = 0
    for i in range(debut, fin - 1):
        v = vol[i] if not nan(vol[i]) and vol[i] > 0 else None
        if v is None:
            continue
        pas += 1
        for n in noms:
            cumul[n] += _clip(signaux[n][i] * r[i + 1] / v, -3, 3)
    eta = eta or (1 / math.sqrt(max(pas, 1)))
    m = max(cumul.values()) if cumul else 0
    brut = {n: math.exp(eta * (cumul[n] - m)) for n in noms}
    total = sum(brut.values()) or 1
    return {n: round(0.8 * brut[n] / total + 0.2 / len(noms), 4) for n in noms}
