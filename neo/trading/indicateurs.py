"""Les indicateurs techniques, en Python pur (pas de pandas ni numpy).

Formules reprises de la bibliothèque « ta » de Darío López Padial (licence MIT, voir LICENCES-TRADING.md) :
RSI et ATR en lissage de Wilder (ewm alpha = 1/n, adjust=False), MACD, Bandes de Bollinger, ADX, Stochastique,
CCI (constante 0,015), MFI, OBV. L'indice de turbulence vient de FinRL (AI4Finance, licence MIT), ramené à un
seul actif : la distance de Mahalanobis du rendement du jour à la fenêtre passée.

Chaque fonction reçoit des listes et rend une liste de même longueur ; NAN tant que la fenêtre n'est pas remplie.
"""
import math

NAN = float("nan")


def nan(x):
    return x != x


def sma(valeurs, n):
    sortie, somme = [NAN] * len(valeurs), 0.0
    for i, v in enumerate(valeurs):
        somme += v
        if i >= n:
            somme -= valeurs[i - n]
        if i >= n - 1:
            sortie[i] = somme / n
    return sortie


def ewm(valeurs, alpha, min_periodes=1):
    """Moyenne exponentielle « adjust=False » de pandas (comme dans ta), en ignorant les NAN de tête."""
    sortie, m, vus = [NAN] * len(valeurs), None, 0
    for i, v in enumerate(valeurs):
        if nan(v):
            continue
        m = v if m is None else alpha * v + (1 - alpha) * m
        vus += 1
        if vus >= min_periodes:
            sortie[i] = m
    return sortie


def ema(valeurs, n):
    return ewm(valeurs, 2 / (n + 1), n)


def ecart_type(valeurs, n):
    """Écart-type glissant (population, ddof=0, comme les Bandes de Bollinger de ta)."""
    sortie = [NAN] * len(valeurs)
    for i in range(n - 1, len(valeurs)):
        f = valeurs[i - n + 1:i + 1]
        m = sum(f) / n
        sortie[i] = math.sqrt(sum((x - m) ** 2 for x in f) / n)
    return sortie


def rsi(close, n=14):
    """RSI de Wilder (ta.momentum.RSIIndicator)."""
    haut = [0.0] + [max(close[i] - close[i - 1], 0.0) for i in range(1, len(close))]
    bas = [0.0] + [max(close[i - 1] - close[i], 0.0) for i in range(1, len(close))]
    mh, mb = ewm(haut[1:], 1 / n, n), ewm(bas[1:], 1 / n, n)
    sortie = [NAN]
    for h, b in zip(mh, mb):
        sortie.append(NAN if nan(h) else 100.0 if b == 0 else 100 - 100 / (1 + h / b))
    return sortie


def macd(close, rapide=12, lente=26, signal=9):
    """ta.trend.MACD : ligne, signal, histogramme."""
    r, l = ema(close, rapide), ema(close, lente)
    ligne = [NAN if nan(a) or nan(b) else a - b for a, b in zip(r, l)]
    sig = ewm(ligne, 2 / (signal + 1), signal)
    histo = [NAN if nan(a) or nan(b) else a - b for a, b in zip(ligne, sig)]
    return ligne, sig, histo


def bollinger(close, n=20, k=2.0):
    """ta.volatility.BollingerBands : milieu, haut, bas, %B."""
    milieu, et = sma(close, n), ecart_type(close, n)
    haut = [m + k * e for m, e in zip(milieu, et)]
    bas = [m - k * e for m, e in zip(milieu, et)]
    pb = [NAN if nan(h) or h == b else (c - b) / (h - b) for c, h, b in zip(close, haut, bas)]
    return milieu, haut, bas, pb


def vrai_range(high, low, close):
    tr = [high[0] - low[0]]
    for i in range(1, len(close)):
        tr.append(max(high[i], close[i - 1]) - min(low[i], close[i - 1]))
    return tr


def atr(high, low, close, n=14):
    """ta.volatility.AverageTrueRange : moyenne de Wilder du vrai range."""
    tr = vrai_range(high, low, close)
    sortie = [NAN] * len(close)
    if len(close) < n:
        return sortie
    a = sum(tr[:n]) / n
    sortie[n - 1] = a
    for i in range(n, len(close)):
        a = (a * (n - 1) + tr[i]) / n
        sortie[i] = a
    return sortie


def adx(high, low, close, n=14):
    """ta.trend.ADXIndicator : ADX, +DI, -DI (sommes lissées de Wilder)."""
    t = len(close)
    tr = vrai_range(high, low, close)
    pos, neg = [0.0] * t, [0.0] * t
    for i in range(1, t):
        monte, baisse = high[i] - high[i - 1], low[i - 1] - low[i]
        pos[i] = monte if monte > baisse and monte > 0 else 0.0
        neg[i] = baisse if baisse > monte and baisse > 0 else 0.0
    adx_, dip, din = [NAN] * t, [NAN] * t, [NAN] * t
    if t <= 2 * n:
        return adx_, dip, din
    s_tr, s_p, s_n = sum(tr[1:n + 1]), sum(pos[1:n + 1]), sum(neg[1:n + 1])
    dx = []
    for i in range(n, t):
        if i > n:
            s_tr += tr[i] - s_tr / n
            s_p += pos[i] - s_p / n
            s_n += neg[i] - s_n / n
        p, m = (100 * s_p / s_tr, 100 * s_n / s_tr) if s_tr else (0.0, 0.0)
        dip[i], din[i] = p, m
        dx.append(100 * abs(p - m) / (p + m) if p + m else 0.0)
        if len(dx) == n:
            adx_[i] = sum(dx) / n
        elif len(dx) > n:
            adx_[i] = (adx_[i - 1] * (n - 1) + dx[-1]) / n
    return adx_, dip, din


def stochastique(high, low, close, n=14, lissage=3):
    """ta.momentum.StochasticOscillator : %K et %D."""
    k = [NAN] * len(close)
    for i in range(n - 1, len(close)):
        bas, haut = min(low[i - n + 1:i + 1]), max(high[i - n + 1:i + 1])
        k[i] = 50.0 if haut == bas else 100 * (close[i] - bas) / (haut - bas)
    return k, sma([50.0 if nan(x) else x for x in k], lissage)


def cci(high, low, close, n=20, constante=0.015):
    """ta.trend.CCIIndicator."""
    tp = [(h + l + c) / 3 for h, l, c in zip(high, low, close)]
    sortie = [NAN] * len(tp)
    for i in range(n - 1, len(tp)):
        f = tp[i - n + 1:i + 1]
        m = sum(f) / n
        mad = sum(abs(x - m) for x in f) / n
        sortie[i] = 0.0 if mad == 0 else (tp[i] - m) / (constante * mad)
    return sortie


def mfi(high, low, close, volume, n=14):
    """ta.volume.MFIIndicator : l'argent qui entre et qui sort."""
    tp = [(h + l + c) / 3 for h, l, c in zip(high, low, close)]
    flux = [0.0] + [tp[i] * volume[i] * ((tp[i] > tp[i - 1]) - (tp[i] < tp[i - 1])) for i in range(1, len(tp))]
    sortie = [NAN] * len(tp)
    for i in range(n, len(tp)):
        f = flux[i - n + 1:i + 1]
        p, m = sum(x for x in f if x >= 0), -sum(x for x in f if x < 0)
        sortie[i] = 100.0 if m == 0 else 100 - 100 / (1 + p / m)
    return sortie


def obv(close, volume):
    """ta.volume.OnBalanceVolumeIndicator."""
    sortie, total = [0.0], 0.0
    for i in range(1, len(close)):
        total += volume[i] if close[i] > close[i - 1] else -volume[i] if close[i] < close[i - 1] else 0.0
        sortie.append(total)
    return sortie


def donchian(high, low, n=20):
    haut, bas = [NAN] * len(high), [NAN] * len(low)
    for i in range(n - 1, len(high)):
        haut[i], bas[i] = max(high[i - n + 1:i + 1]), min(low[i - n + 1:i + 1])
    return haut, bas


def rendements(close):
    return [0.0] + [close[i] / close[i - 1] - 1 if close[i - 1] else 0.0 for i in range(1, len(close))]


def turbulence(close, fenetre=250):
    """Indice de turbulence de FinRL (preprocessors.calculate_turbulence), pour un seul actif :
    (r - moyenne)² / variance des rendements de la fenêtre précédente. Au-dessus d'un seuil, FinRL liquide tout."""
    r = rendements(close)
    sortie = [0.0] * len(r)
    for i in range(fenetre, len(r)):
        f = r[i - fenetre:i]
        m = sum(f) / fenetre
        v = sum((x - m) ** 2 for x in f) / (fenetre - 1)
        sortie[i] = (r[i] - m) ** 2 / v if v > 0 else 0.0
    return sortie
