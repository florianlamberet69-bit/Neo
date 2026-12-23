"""Étape 2 : de vrais ordres chez de vrais courtiers, en MODE TEST seulement (aucun argent réel).

Le desk reste la référence : il décide et tient sa comptabilité simulée. Toutes les 2 minutes, ce module aligne les
comptes de test sur ce que le desk détient (quantité nette par actif, tous desks confondus), envoie la différence en
ordre au marché, puis note le prix réellement obtenu face au prix simulé. On mesure ainsi ce que la simulation ne voit
pas : glissement réel, ordres refusés, actifs indisponibles, écarts de positions.

- Binance Futures « démo » pour les 12 cryptos (paris à la hausse et à la baisse) ;
- Alpaca « paper » pour les actions américaines (les actions de Paris et les futures restent simulés).

Sécurité : seules les adresses de TEST sont acceptées (liste fixe ci-dessous) ; une adresse réelle est refusée même
si on la met dans .env. Les clés se mettent dans .env (jamais dans le code) :
BINANCE_TEST_KEY / BINANCE_TEST_SECRET, ALPACA_PAPER_KEY / ALPACA_PAPER_SECRET.
"""
import hashlib
import hmac
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from neo import config
from neo.trading import extras

FICHIER = config.DOSSIER_DATA / "courtier.json"
ADRESSES_TEST = {"binance": ("https://demo-fapi.binance.com", "https://testnet.binancefuture.com"),
                 "alpaca": ("https://paper-api.alpaca.markets",)}
TOUTES_LES = 120                 # s entre deux alignements
TOLERANCE = 10.0                 # $ : en dessous, un écart de position n'est pas corrigé (bruit d'arrondi)
STOP_SECOURS = 0.25             # stop « catastrophe » posé CHEZ le courtier : protège même si notre serveur est en panne
LIMITE = 0.003                   # ordres à prix limite 0,3 % au-delà du prix : exécutés tout de suite en temps normal,
                                 # mais jamais à un prix absurde si le carnet d'ordres est vide (protection)
NOMS = {"binance": "Binance (démo, cryptos)", "alpaca": "Alpaca (paper, actions US)"}

_verrou = threading.RLock()
_en_cours = threading.Lock()
_etat = None
_cache = {}


# ---------------------------------------------------------------- état
def charger():
    global _etat
    with _verrou:
        if _etat is None:
            try:
                _etat = json.loads(FICHIER.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                _etat = {}
            _etat.setdefault("executions", [])
            _etat.setdefault("comptes", {})
            _etat.setdefault("attente", [])
            _etat.setdefault("t", 0)
        return _etat


def _sauver():
    with _verrou:
        tmp = FICHIER.with_suffix(".tmp")
        tmp.write_text(json.dumps(_etat, ensure_ascii=False), encoding="utf-8")
        tmp.replace(FICHIER)


def _cles(nom):
    if nom == "binance":
        return os.getenv("BINANCE_TEST_KEY", "").strip(), os.getenv("BINANCE_TEST_SECRET", "").strip()
    return os.getenv("ALPACA_PAPER_KEY", "").strip(), os.getenv("ALPACA_PAPER_SECRET", "").strip()


def _adresse(nom):
    defaut = ADRESSES_TEST[nom][0]
    a = os.getenv("BINANCE_TEST_URL" if nom == "binance" else "ALPACA_PAPER_URL", defaut).strip().rstrip("/") or defaut
    if a not in ADRESSES_TEST[nom]:
        raise RuntimeError(f"adresse refusée ({a}) : seuls les comptes de TEST sont autorisés")
    return a


def configures():
    return [n for n in ("binance", "alpaca") if all(_cles(n))]


# ---------------------------------------------------------------- HTTP
class ErreurCourtier(Exception):
    pass


def _http(methode, url, entetes=None, corps=None):
    req = urllib.request.Request(url, method=methode, headers={"User-Agent": "neo-desk", **(entetes or {})},
                                 data=corps.encode() if corps is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            txt = r.read().decode()
            return json.loads(txt) if txt else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise ErreurCourtier(f"HTTP {e.code} : {detail}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ErreurCourtier(f"réseau : {e}") from None


# -- Binance Futures (démo)
_decalage = {"ms": None}


def _binance(methode, chemin, params=None, signe=True):
    base = _adresse("binance")
    p = dict(params or {})
    entetes = {}
    if signe:
        cle, secret = _cles("binance")
        if _decalage["ms"] is None:
            _decalage["ms"] = _http("GET", base + "/fapi/v1/time")["serverTime"] - int(time.time() * 1000)
        p.update(timestamp=int(time.time() * 1000) + _decalage["ms"], recvWindow=10000)
        q = urllib.parse.urlencode(p)
        q += "&signature=" + hmac.new(secret.encode(), q.encode(), hashlib.sha256).hexdigest()
        entetes["X-MBX-APIKEY"] = cle
    else:
        q = urllib.parse.urlencode(p)
    try:
        return _http(methode, f"{base}{chemin}?{q}", entetes)
    except ErreurCourtier as e:
        if "-1021" in str(e):                         # horloge décalée : on recalcule une fois
            _decalage["ms"] = None
        raise


def _regles_binance():
    c = _cache.get("binance_regles")
    if c and time.time() - c[0] < 86400:
        return c[1]
    regles = {}
    for s in _binance("GET", "/fapi/v1/exchangeInfo", signe=False)["symbols"]:
        if s.get("status") != "TRADING":
            continue
        f = {x["filterType"]: x for x in s["filters"]}
        lot = f.get("MARKET_LOT_SIZE") or f.get("LOT_SIZE") or {}
        regles[s["symbol"]] = {"pas": float(lot.get("stepSize", 0.001)), "min": float(lot.get("minQty", 0)),
                               "tick": float((f.get("PRICE_FILTER") or {}).get("tickSize", 0.01)),
                               "notionnel_min": float((f.get("MIN_NOTIONAL") or {}).get("notional", 5))}
    _cache["binance_regles"] = (time.time(), regles)
    return regles


# -- Alpaca (paper)
def _alpaca(methode, chemin, corps=None):
    cle, secret = _cles("alpaca")
    return _http(methode, _adresse("alpaca") + chemin,
                 {"APCA-API-KEY-ID": cle, "APCA-API-SECRET-KEY": secret, "Content-Type": "application/json"},
                 json.dumps(corps) if corps is not None else None)


def _actif_alpaca(sym):
    c = _cache.get(("alpaca", sym))
    if c and time.time() - c[0] < 86400:
        return c[1]
    try:
        a = _alpaca("GET", "/v2/assets/" + urllib.parse.quote(sym))
        info = {"ok": bool(a.get("tradable")), "fraction": bool(a.get("fractionable")), "vente": bool(a.get("shortable"))}
    except ErreurCourtier:
        info = {"ok": False, "fraction": False, "vente": False}
    _cache[("alpaca", sym)] = (time.time(), info)
    return info


def courtier_de(sym, classe):
    if classe == "crypto":
        return "binance"
    if re.fullmatch(r"[A-Z]{1,5}", sym):             # action ou ETF américain (pas .PA, pas de futures =F)
        return "alpaca"
    return None


# ---------------------------------------------------------------- alignement
def _arrondi(q, pas):
    return math.floor(abs(q) / pas + 1e-9) * pas * (1 if q >= 0 else -1)


def _noter(nom, sym, cote, qte, prix_reel, prix_sim, ident=None):
    ex = {"t": time.time(), "courtier": nom, "symbole": sym, "cote": cote, "qte": qte,
          "prix": prix_reel, "prix_sim": prix_sim, "id": ident}
    if prix_reel and prix_sim:
        ex["ecart_pb"] = round((prix_reel / prix_sim - 1) * 1e4 * (1 if cote == "achat" else -1), 1)
    e = charger()
    e["executions"].append(ex)
    del e["executions"][:-300]
    return ex


def _aligner_binance(voulu, prix, compte):
    regles = _regles_binance()
    brut = _binance("GET", "/fapi/v2/positionRisk")
    pos = {p["symbol"]: float(p["positionAmt"]) for p in brut}
    for p in brut:                                     # actif tenu chez le courtier mais plus par le desk : son prix
        if float(p["positionAmt"]) and float(p.get("markPrice") or 0):
            prix.setdefault(p["symbol"], float(p["markPrice"]))
    ecarts = []
    for sym in sorted(set(voulu) | {s for s, q in pos.items() if q}):
        px = prix.get(sym)
        if sym not in regles:
            if abs(voulu.get(sym, 0)) * (px or 0) > TOLERANCE:
                ecarts.append({"symbole": sym, "voulu": voulu.get(sym, 0), "tenu": 0, "raison": "indisponible chez ce courtier"})
            continue
        if not px:
            continue
        rg, a, b = regles[sym], voulu.get(sym, 0.0), pos.get(sym, 0.0)
        d = _arrondi(a - b, rg["pas"])
        if abs(d) * px < TOLERANCE or abs(d) < rg["min"]:
            continue
        reduit = abs(a) < abs(b) and (a == 0 or a * b > 0)             # on se rapproche de zéro sans changer de côté
        if not reduit and abs(d) * px < rg["notionnel_min"]:
            ecarts.append({"symbole": sym, "voulu": a, "tenu": b, "raison": f"sous le minimum du courtier ({rg['notionnel_min']:.0f} $)"})
            continue
        limite = math.floor(px * (1 + LIMITE) / rg["tick"]) * rg["tick"] if d > 0 else math.ceil(px * (1 - LIMITE) / rg["tick"]) * rg["tick"]
        p = {"symbol": sym, "side": "BUY" if d > 0 else "SELL", "type": "LIMIT", "timeInForce": "IOC",
             "price": f"{limite:.10f}".rstrip("0").rstrip("."),
             "quantity": f"{abs(d):.8f}".rstrip("0").rstrip("."), "newOrderRespType": "RESULT"}
        if reduit:
            p["reduceOnly"] = "true"
        try:
            r = _binance("POST", "/fapi/v1/order", p)
            fait = float(r.get("executedQty") or 0)
            if fait:
                _noter("binance", sym, "achat" if d > 0 else "vente", fait, float(r.get("avgPrice") or 0) or None, px, r.get("orderId"))
            else:
                ecarts.append({"symbole": sym, "voulu": a, "tenu": b, "raison": "non exécuté au prix limite (marché trop mobile) : nouvel essai dans 2 min"})
        except ErreurCourtier as e:
            ecarts.append({"symbole": sym, "voulu": a, "tenu": b, "raison": "ordre refusé : " + str(e)[:160]})
    try:
        _stops_binance(regles, ecarts)
    except ErreurCourtier as e:
        ecarts.append({"symbole": "—", "voulu": 0, "tenu": 0, "raison": "stops de secours : " + str(e)[:160]})
    try:
        c = _binance("GET", "/fapi/v2/account")
        compte.update(valeur=round(float(c["totalMarginBalance"]), 2), cash=round(float(c["availableBalance"]), 2),
                      latent=round(float(c["totalUnrealizedProfit"]), 2))
    except (ErreurCourtier, KeyError, ValueError):
        pass
    return ecarts


def _stops_binance(regles, ecarts):
    """Un stop de secours par position nette, chez Binance (ordre STOP_MARKET « fermer la position »), à 25 % du prix :
    si notre serveur tombe un week-end, une chute brutale ne peut pas tout emporter. Repositionné si le prix a bougé."""
    pos = {p["symbol"]: (float(p["positionAmt"]), float(p.get("markPrice") or 0)) for p in _binance("GET", "/fapi/v2/positionRisk")}
    ordres = [o for o in _binance("GET", "/fapi/v1/openOrders") if o.get("type") == "STOP_MARKET" and o.get("closePosition")]
    for o in ordres:                                    # stops devenus inutiles ou mal placés : on les retire
        q, mark = pos.get(o["symbol"], (0.0, 0.0))
        voulu = mark * (1 - STOP_SECOURS) if q > 0 else mark * (1 + STOP_SECOURS)
        bon_cote = (q > 0 and o["side"] == "SELL") or (q < 0 and o["side"] == "BUY")
        if not q or not bon_cote or abs(float(o["stopPrice"]) / voulu - 1) > 0.05:
            _binance("DELETE", "/fapi/v1/order", {"symbol": o["symbol"], "orderId": o["orderId"]})
            ordres = [x for x in ordres if x is not o]
    for sym, (q, mark) in pos.items():
        if not q or not mark or any(o["symbol"] == sym for o in ordres) or sym not in regles:
            continue
        tick = regles[sym]["tick"]
        stop = math.floor(mark * (1 - STOP_SECOURS) / tick) * tick if q > 0 else math.ceil(mark * (1 + STOP_SECOURS) / tick) * tick
        try:
            _binance("POST", "/fapi/v1/order", {"symbol": sym, "side": "SELL" if q > 0 else "BUY", "type": "STOP_MARKET",
                                                "stopPrice": f"{stop:.10f}".rstrip("0").rstrip("."), "closePosition": "true",
                                                "workingType": "MARK_PRICE"})
        except ErreurCourtier as e:
            ecarts.append({"symbole": sym, "voulu": q, "tenu": q, "raison": "stop de secours refusé : " + str(e)[:120]})


def _aligner_alpaca(voulu, prix, compte):
    brut = _alpaca("GET", "/v2/positions")
    pos = {p["symbol"]: float(p["qty"]) for p in brut}
    for p in brut:
        if float(p.get("current_price") or 0):
            prix.setdefault(p["symbol"], float(p["current_price"]))
    ecarts = []
    # prix réels des ordres passés au tour précédent (Alpaca remplit après coup)
    e = charger()
    for ex in [x for x in e["executions"] if x["courtier"] == "alpaca" and x.get("prix") is None and x.get("id")][-20:]:
        try:
            o = _alpaca("GET", "/v2/orders/" + ex["id"])
            if o.get("filled_avg_price"):
                ex["prix"] = float(o["filled_avg_price"])
                ex["ecart_pb"] = round((ex["prix"] / ex["prix_sim"] - 1) * 1e4 * (1 if ex["cote"] == "achat" else -1), 1)
            elif o.get("status") in ("canceled", "expired", "rejected"):
                ex["prix"], ex["statut"] = 0, o["status"]
        except ErreurCourtier:
            pass
    for sym in sorted(set(voulu) | {s for s, q in pos.items() if q}):
        px = prix.get(sym)
        if not px or not extras.ouvert_calme(sym)[0]:
            continue
        info = _actif_alpaca(sym)
        a, b = voulu.get(sym, 0.0), pos.get(sym, 0.0)
        if not info["ok"]:
            if abs(a) * px > TOLERANCE:
                ecarts.append({"symbole": sym, "voulu": a, "tenu": b, "raison": "indisponible chez ce courtier"})
            continue
        d = a - b
        fraction = info["fraction"] and a >= 0 and b >= 0
        d = round(d, 4) if fraction else float(int(d))                  # vente à découvert : actions entières
        if abs(d) * px < TOLERANCE or d == 0:
            continue
        if a < 0 and not info["vente"]:
            ecarts.append({"symbole": sym, "voulu": a, "tenu": b, "raison": "vente à découvert impossible chez ce courtier"})
            continue
        try:
            lim = px * (1 + LIMITE) if d > 0 else px * (1 - LIMITE)
            o = _alpaca("POST", "/v2/orders", {"symbol": sym, "qty": str(abs(d)), "side": "buy" if d > 0 else "sell",
                                               "type": "limit", "limit_price": f"{lim:.2f}" if lim >= 1 else f"{lim:.4f}",
                                               "time_in_force": "day"})
            _noter("alpaca", sym, "achat" if d > 0 else "vente", abs(d),
                   float(o["filled_avg_price"]) if o.get("filled_avg_price") else None, px, o.get("id"))
        except ErreurCourtier as e:
            ecarts.append({"symbole": sym, "voulu": a, "tenu": b, "raison": "ordre refusé : " + str(e)[:160]})
    try:
        c = _alpaca("GET", "/v2/account")
        compte.update(valeur=round(float(c["equity"]), 2), cash=round(float(c["cash"]), 2))
    except (ErreurCourtier, KeyError, ValueError):
        pass
    return ecarts


def synchroniser(positions):
    """positions : [{symbole, classe, sens, notionnel, entree, prix}] — une photo des positions du desk."""
    if not _en_cours.acquire(blocking=False):
        return
    try:
        voulu, prix = {"binance": {}, "alpaca": {}}, {}
        for p in positions:
            nom = courtier_de(p["symbole"], p["classe"])
            if not nom or not p.get("entree"):
                continue
            q = p["notionnel"] / p["entree"] * (1 if p["sens"] == "long" else -1)
            voulu[nom][p["symbole"]] = voulu[nom].get(p["symbole"], 0.0) + q
            prix[p["symbole"]] = p.get("prix") or p["entree"]
        e = charger()
        for nom in configures():
            compte = dict(e["comptes"].get(nom) or {})
            try:
                f = _aligner_binance if nom == "binance" else _aligner_alpaca
                compte["ecarts"] = f(voulu[nom], prix, compte)
                compte.update(ok=True, erreur=None, t=time.time())
            except (ErreurCourtier, RuntimeError, KeyError, ValueError) as err:
                compte.update(ok=False, erreur=str(err)[:300], t=time.time())
            with _verrou:
                e["comptes"][nom] = compte
        e["t"] = time.time()
        _sauver()
    finally:
        _en_cours.release()


def du():
    return bool(configures()) and time.time() - charger()["t"] > TOUTES_LES and not _en_cours.locked()


# ---------------------------------------------------------------- ce que voit l'interface
def vue():
    e = charger()
    sortie = {"configures": configures(), "comptes": {}, "dernieres": e["executions"][-12:][::-1]}
    for nom in ("binance", "alpaca"):
        ex = [x for x in e["executions"] if x["courtier"] == nom and x.get("ecart_pb") is not None]
        c = e["comptes"].get(nom) or {}
        sortie["comptes"][nom] = {
            "nom": NOMS[nom], "configure": nom in sortie["configures"], **c,
            "executions": len([x for x in e["executions"] if x["courtier"] == nom]),
            "ecart_moyen_pb": round(sum(x["ecart_pb"] for x in ex) / len(ex), 1) if ex else None,
            "ecart_mesures": len(ex)}
    return sortie


def texte():
    """Pour le dossier du bilan : ce que l'exécution réelle apprend sur la simulation."""
    v = vue()
    lignes = []
    for nom, c in v["comptes"].items():
        if not c["configure"] or not c.get("t"):
            continue
        s = f"{c['nom']} : {c['executions']} ordre(s) réel(s) en test"
        if c["ecart_moyen_pb"] is not None:
            s += f", écart moyen prix obtenu / prix simulé {c['ecart_moyen_pb']:+.1f} pb (positif = moins bien que la simulation)"
        if c.get("ecarts"):
            s += f", {len(c['ecarts'])} position(s) non reproduite(s)"
        if not c.get("ok"):
            s += f", ERREUR : {c.get('erreur')}"
        lignes.append(s)
    return ("EXÉCUTION RÉELLE (comptes de test, sans argent) : " + " ; ".join(lignes)) if lignes else ""
