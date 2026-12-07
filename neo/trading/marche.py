"""Les prix du marché : bougies (ouverture, haut, bas, clôture, volume), gratuites et sans clé.

- Crypto (symbole qui finit par USDT/USDC/EUR, ex. BTCUSDT) : API publique de Binance.
- Actions, ETF, forex, matières premières (AAPL, SPY, EURUSD=X, GC=F…) : l'API « chart » de Yahoo Finance.
"""
import json
import threading
import time
import urllib.parse
import urllib.request

INTERVALLES = ["15m", "1h", "4h", "1d"]
SECONDES = {"15m": 900, "1h": 3600, "4h": 14400, "1d": 86400}
SUGGESTIONS = [
    {"symbole": "BTCUSDT", "nom": "Bitcoin", "type": "crypto"},
    {"symbole": "ETHUSDT", "nom": "Ethereum", "type": "crypto"},
    {"symbole": "SOLUSDT", "nom": "Solana", "type": "crypto"},
    {"symbole": "BNBUSDT", "nom": "BNB", "type": "crypto"},
    {"symbole": "XRPUSDT", "nom": "XRP", "type": "crypto"},
    {"symbole": "AAPL", "nom": "Apple", "type": "action"},
    {"symbole": "NVDA", "nom": "Nvidia", "type": "action"},
    {"symbole": "TSLA", "nom": "Tesla", "type": "action"},
    {"symbole": "MSFT", "nom": "Microsoft", "type": "action"},
    {"symbole": "MC.PA", "nom": "LVMH", "type": "action"},
    {"symbole": "SPY", "nom": "S&P 500 (ETF)", "type": "etf"},
    {"symbole": "QQQ", "nom": "Nasdaq 100 (ETF)", "type": "etf"},
    {"symbole": "EURUSD=X", "nom": "Euro / Dollar", "type": "forex"},
    {"symbole": "GC=F", "nom": "Or", "type": "matiere"},
]
_cache, _verrou = {}, threading.Lock()
DUREE_CACHE = 45                                    # secondes


class ErreurMarche(Exception):
    pass


def est_crypto(symbole):
    return symbole.upper().endswith(("USDT", "USDC", "BUSD", "FDUSD")) or (symbole.upper().endswith("EUR") and "=" not in symbole)


def type_actif(symbole):
    for s in SUGGESTIONS:
        if s["symbole"] == symbole:
            return s["type"]
    return "crypto" if est_crypto(symbole) else "forex" if symbole.endswith("=X") else "action"


def _lire(url, entetes=None):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **(entetes or {})})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def _binance(symbole, intervalle, nombre):
    parametres = urllib.parse.urlencode({"symbol": symbole.upper(), "interval": intervalle, "limit": min(nombre, 1000)})
    derniere = None
    for hote in ("https://api.binance.com", "https://data-api.binance.vision"):
        try:
            brut = _lire(f"{hote}/api/v3/klines?{parametres}")
            break
        except Exception as e:                       # un hôte bloqué : on essaie le miroir public
            derniere = e
    else:
        raise ErreurMarche(f"Binance injoignable pour {symbole} : {derniere}")
    return {"t": [int(b[0]) // 1000 for b in brut], "o": [float(b[1]) for b in brut], "h": [float(b[2]) for b in brut],
            "l": [float(b[3]) for b in brut], "c": [float(b[4]) for b in brut], "v": [float(b[5]) for b in brut]}


def _yahoo(symbole, intervalle, nombre):
    yi, periode = {"15m": ("15m", "60d"), "1h": ("1h", "730d"), "4h": ("1h", "730d"), "1d": ("1d", "10y")}[intervalle]
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbole)}?interval={yi}&range={periode}"
    try:
        res = _lire(url)["chart"]["result"][0]
    except Exception as e:
        raise ErreurMarche(f"Yahoo Finance : symbole {symbole} introuvable ou injoignable ({e})")
    q = res["indicators"]["quote"][0]
    b = {k: [] for k in "tohlcv"}
    for i, t in enumerate(res.get("timestamp") or []):
        valeurs = [q["open"][i], q["high"][i], q["low"][i], q["close"][i]]
        if any(v is None for v in valeurs):
            continue
        for k, v in zip("ohlc", valeurs):
            b[k].append(float(v))
        b["t"].append(int(t))
        b["v"].append(float(q["volume"][i] or 0))
    if intervalle == "4h":                            # Yahoo n'a pas de 4 h : on regroupe les bougies d'1 h
        g = {k: [] for k in "tohlcv"}
        for i in range(0, len(b["t"]) - 3, 4):
            g["t"].append(b["t"][i]); g["o"].append(b["o"][i]); g["c"].append(b["c"][i + 3])
            g["h"].append(max(b["h"][i:i + 4])); g["l"].append(min(b["l"][i:i + 4])); g["v"].append(sum(b["v"][i:i + 4]))
        b = g
    return {k: v[-nombre:] for k, v in b.items()}


def bougies(symbole, intervalle="1h", nombre=1000):
    if intervalle not in INTERVALLES:
        raise ErreurMarche(f"intervalle inconnu : {intervalle}")
    cle = (symbole, intervalle, nombre)
    with _verrou:
        trouve = _cache.get(cle)
        if trouve and time.time() - trouve[0] < DUREE_CACHE:
            return trouve[1]
    donnees = _binance(symbole, intervalle, nombre) if est_crypto(symbole) else _yahoo(symbole, intervalle, nombre)
    if len(donnees["c"]) < 60:
        raise ErreurMarche(f"pas assez d'historique pour {symbole} ({len(donnees['c'])} bougies)")
    with _verrou:
        _cache[cle] = (time.time(), donnees)
    return donnees
