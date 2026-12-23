"""Les sources d'information complémentaires du desk, toutes gratuites et sans clé :

- marchés à terme crypto (Binance) : la FOULE (part des comptes pariant à la hausse), les ACHETEURS (achats « au
  marché » contre ventes, 4 dernières heures) et l'INTÉRÊT OUVERT (l'argent engagé dans les contrats, sur 24 h) ;
- l'indice PEUR & AVIDITÉ des cryptos (alternative.me, une valeur par jour) ;
- le CALENDRIER ÉCONOMIQUE de la semaine (annonces à fort impact : inflation, emploi, banques centrales) ;
- les dates de RÉSULTATS des entreprises (Yahoo Finance).

Chaque source donne un « vote » : +1 penche à la hausse, −1 à la baisse, 0 neutre. Le vote est mémorisé à l'ouverture
de chaque opération (réelle ou fantôme) ; à la clôture on note si la source avait raison. Une source n'est déclarée
« fiable » qu'après SOURCES_PREUVE opérations avec un écart net de réussite ; jusque-là elle n'est qu'une indication.
Ces lectures ne coûtent rien : elles sont mises en cache et ne passent jamais par une IA."""
import http.cookiejar
import json
import math
import statistics
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime

_verrou = threading.Lock()
_cache = {}                     # clé → (t, valeur)
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
SOURCES = {"foule": "foule (part des comptes à la hausse, à contre-courant)",
           "acheteurs": "acheteurs au marché contre vendeurs (4 h)",
           "interet": "intérêt ouvert 24 h (argent frais qui confirme le mouvement)",
           "peur": "indice peur & avidité (à contre-courant)"}
SOURCES_PREUVE = 20             # opérations notées avant de juger une source
ECART_PREUVE = 0.15             # écart de réussite « d'accord » / « contre » pour la déclarer fiable
EVENEMENT_AVANT = 3600          # pas d'ouverture dans l'heure qui précède une annonce majeure…
EVENEMENT_APRES = 1800          # … ni dans la demi-heure qui suit
RESULTATS_JOURS = 3             # pas d'ouverture d'une action à moins de 3 jours de ses résultats


def _lire(url, opener=None):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with (opener.open(req, timeout=12) if opener else urllib.request.urlopen(req, timeout=12)) as r:
        return json.loads(r.read().decode("utf-8"))


def _memo(cle, duree, calcul):
    with _verrou:
        x = _cache.get(cle)
        if x and time.time() - x[0] < duree:
            return x[1]
    try:
        v = calcul()
    except Exception:
        v = x[1] if x else None              # en cas de panne : la dernière valeur connue
        duree_echec = min(duree, 600)
        with _verrou:
            _cache[cle] = (time.time() - duree + duree_echec, v)
        return v
    with _verrou:
        _cache[cle] = (time.time(), v)
    return v


def _en_cache(cle):
    x = _cache.get(cle)
    return x[1] if x else None


# ---------------------------------------------------------------- cryptos ----------------------------------

def _derives(sym):
    base = "https://fapi.binance.com/futures/data/"
    ls = _lire(f"{base}globalLongShortAccountRatio?symbol={sym}&period=1h&limit=1")[-1]
    tk = _lire(f"{base}takerlongshortRatio?symbol={sym}&period=1h&limit=4")
    oi = _lire(f"{base}openInterestHist?symbol={sym}&period=1h&limit=25")
    achat = sum(float(x["buyVol"]) for x in tk)
    vente = sum(float(x["sellVol"]) for x in tk) or 1
    v0, v1 = float(oi[0]["sumOpenInterestValue"]), float(oi[-1]["sumOpenInterestValue"])
    return {"long_part": round(float(ls["longAccount"]), 3), "achat_vente": round(achat / vente, 3),
            "oi_24h": round(v1 / v0 - 1, 4) if v0 else 0.0}


def derives(sym):
    return _memo(("derives", sym), 900, lambda: _derives(sym))


def peur_avidite():
    def calcul():
        d = _lire("https://api.alternative.me/fng/?limit=2")["data"]
        return {"valeur": int(d[0]["value"]), "texte": d[0]["value_classification"], "veille": int(d[1]["value"])}
    return _memo("peur", 3600, calcul)


def votes(sym, classe, var24=None):
    """Le vote de chaque source pour cet actif (+1 hausse, −1 baisse, 0 neutre), d'après le cache seulement."""
    if classe != "crypto":
        return {}
    v = {}
    d = _en_cache(("derives", sym))
    if d:
        v["foule"] = -1 if d["long_part"] >= 0.68 else 1 if d["long_part"] <= 0.45 else 0
        v["acheteurs"] = 1 if d["achat_vente"] >= 1.1 else -1 if d["achat_vente"] <= 0.9 else 0
        v["interet"] = (1 if var24 > 0 else -1) if d["oi_24h"] >= 0.03 and var24 else 0
    f = _en_cache("peur")
    if f:
        v["peur"] = 1 if f["valeur"] <= 20 else -1 if f["valeur"] >= 80 else 0
    return v


# ---------------------------------------------------------------- calendrier -------------------------------

def calendrier():
    """Annonces à fort impact de la semaine (États-Unis, zone euro), triées par heure."""
    def calcul():
        brut = _lire("https://nfs.faireconomy.media/ff_calendar_thisweek.json")
        sortie = []
        for x in brut:
            if x.get("impact") != "High" or x.get("country") not in ("USD", "EUR"):
                continue
            try:
                t = datetime.fromisoformat(x["date"]).timestamp()
            except Exception:
                continue
            sortie.append({"t": t, "pays": x["country"], "titre": x["title"], "prevu": x.get("forecast") or "",
                           "precedent": x.get("previous") or ""})
        return sorted(sortie, key=lambda e: e["t"])
    return _memo("calendrier", 6 * 3600, calcul) or []


def _cal():
    return _en_cache("calendrier") or []


def evenement_bloquant(maintenant=None, cache_seul=False):
    """Une annonce majeure dans l'heure qui vient (ou la demi-heure passée) : on n'ouvre rien."""
    t = maintenant or time.time()
    return next((e for e in (_cal() if cache_seul else calendrier()) if -EVENEMENT_APRES <= e["t"] - t <= EVENEMENT_AVANT), None)


_yahoo = {"opener": None, "crumb": None, "t": 0}


def _yahoo_session():
    if _yahoo["crumb"] and time.time() - _yahoo["t"] < 6 * 3600:
        return _yahoo["opener"], _yahoo["crumb"]
    cj = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    try:
        op.open(urllib.request.Request("https://fc.yahoo.com", headers={"User-Agent": UA}), timeout=10)
    except Exception:
        pass                                   # répond 404 mais pose le cookie
    req = urllib.request.Request("https://query2.finance.yahoo.com/v1/test/getcrumb", headers={"User-Agent": UA})
    crumb = op.open(req, timeout=10).read().decode().strip()
    _yahoo.update(opener=op, crumb=crumb, t=time.time())
    return op, crumb


def resultats(sym):
    """Prochaine publication de résultats d'une action (horodatage), None pour un ETF, un future ou si inconnue."""
    if sym.endswith("=F"):
        return None

    def calcul():
        op, crumb = _yahoo_session()
        try:
            d = _lire(f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{sym}?modules=calendarEvents&crumb={crumb}", op)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {"t": None}            # ETF : pas de résultats
            if e.code in (401, 403):
                _yahoo["crumb"] = None        # jeton expiré : nouvelle session au prochain essai
            raise
        dates = d["quoteSummary"]["result"][0]["calendarEvents"]["earnings"].get("earningsDate") or []
        futures = [x["raw"] for x in dates if x.get("raw") and x["raw"] > time.time() - 86400]
        return {"t": min(futures) if futures else None}
    r = _memo(("resultats", sym), 24 * 3600, calcul)
    return (r or {}).get("t")


def resultats_proches(sym, maintenant=None, cache_seul=False):
    t = (_en_cache(("resultats", sym)) or {}).get("t") if cache_seul else resultats(sym)
    return t if t and -86400 <= t - (maintenant or time.time()) <= RESULTATS_JOURS * 86400 else None


# ---------------------------------------------------------------- rafraîchir et écrire ----------------------

def rafraichir(candidats):
    """Avant un tour de décision (hors verrou du desk) : remplit le cache pour les candidats."""
    peur_avidite()
    calendrier()
    for a in candidats:
        if a["classe"] == "crypto":
            derives(a["symbole"])
        else:
            resultats(a["symbole"])


def _h(t):
    return time.strftime("%a %d/%m %H:%M UTC", time.gmtime(t))


def texte(candidats, notes=None, pretest=None):
    """Ce que Fable, Opus et Haiku lisent : lectures du moment + fiabilité constatée de chaque source."""
    lignes = []
    f = _en_cache("peur")
    if f:
        lignes.append(f"Indice peur & avidité crypto : {f['valeur']}/100 ({f['texte']}, hier {f['veille']}).")
    for a in candidats:
        if a["classe"] == "crypto":
            d = _en_cache(("derives", a["symbole"]))
            if d:
                lignes.append(f"- {a['symbole']} : {d['long_part']:.0%} des comptes à la hausse ; achats/ventes au marché "
                              f"4 h {d['achat_vente']:.2f} ; intérêt ouvert 24 h {d['oi_24h']:+.1%}.")
        else:
            t = (_en_cache(("resultats", a["symbole"])) or {}).get("t")
            if t and t - time.time() < 30 * 86400:
                lignes.append(f"- {a['symbole']} : résultats le {_h(t)}"
                              + (" — TROP PROCHE : ouverture interdite" if resultats_proches(a["symbole"], cache_seul=True) else ""))
    evts = [e for e in _cal() if 0 <= e["t"] - time.time() <= 48 * 3600]
    if evts:
        lignes.append("Annonces économiques majeures (48 h) : " + " ; ".join(
            f"{_h(e['t'])} {e['pays']} {e['titre']}" + (f" (prévu {e['prevu']})" if e["prevu"] else "") for e in evts[:6]))
    if pretest:
        lignes.append(pretest_texte(pretest))
    if notes:
        lignes.append("FIABILITÉ CONSTATÉE DES SOURCES (opérations réelles et fantômes) : " + notes_texte(notes))
    return ("SOURCES COMPLÉMENTAIRES (gratuites, données brutes) :\n" + "\n".join(lignes)) if lignes else ""


# ---------------------------------------------------------------- noter les sources --------------------------

def noter(notes, pos, gain):
    """À la clôture : la source qui avait voté dans le sens de l'opération avait-elle raison ?"""
    sens = 1 if pos["sens"] == "long" else -1
    for k, v in (pos.get("sources") or {}).items():
        if not v:
            continue
        x = notes.setdefault(k, {"accord": {"n": 0, "gagnes": 0}, "contre": {"n": 0, "gagnes": 0}})
        c = x["accord" if v == sens else "contre"]
        c["n"] += 1
        c["gagnes"] += gain > 0


def verdict(x):
    a, c = x["accord"], x["contre"]
    n = a["n"] + c["n"]
    if n < SOURCES_PREUVE or not a["n"] or not c["n"]:
        return "à l'essai", None
    ecart = a["gagnes"] / a["n"] - c["gagnes"] / c["n"]
    return ("fiable" if ecart >= ECART_PREUVE else "à ignorer" if ecart <= 0 else "faible"), round(ecart, 3)


def notes_texte(notes):
    morceaux = []
    for k, nom in SOURCES.items():
        x = notes.get(k)
        if not x:
            continue
        v, e = verdict(x)
        a, c = x["accord"], x["contre"]
        morceaux.append(f"{nom} : {v}" + (f" (écart {e:+.0%})" if e is not None else "")
                        + f" — d'accord avec l'opération {a['gagnes']}/{a['n']} gagnantes, contre {c['gagnes']}/{c['n']}")
    return " ; ".join(morceaux) or "aucune opération notée pour l'instant"


def vue(notes, pretest=None):
    return {"pretest": pretest,"peur": _en_cache("peur"), "calendrier": [e for e in _cal() if e["t"] - time.time() >= -3600][:8],
            "bloquant": evenement_bloquant(cache_seul=True),
            "notes": {k: {**notes[k], "verdict": verdict(notes[k])[0], "ecart": verdict(notes[k])[1], "nom": SOURCES[k]}
                      for k in SOURCES if k in notes},
            "noms": SOURCES, "preuve": SOURCES_PREUVE}


# ---------------------------------------------------------------- test sur l'historique ----------------------
# Sans attendre 20 opérations : Binance garde ~30 jours d'historique horaire de la foule, des acheteurs et de
# l'intérêt ouvert, et l'indice peur & avidité existe depuis 2018. Pour chaque crypto, toutes les 12 h (pas de
# chevauchement), on regarde le vote de la source et le mouvement des 12 h suivantes (24 h pour l'indice, journalier).
# « fiable » : dans le sens du vote, le gain moyen dépasse l'aller-retour de frais (≈ 0,2 %) avec t ≥ 2.
PRETEST_TOUS_LES = 7 * 86400
PRETEST_FRAIS = 0.002
HORIZON_H = 12


def _vote_foule(x):
    return -1 if x >= 0.68 else 1 if x <= 0.45 else 0


def _vote_acheteurs(x):
    return 1 if x >= 1.1 else -1 if x <= 0.9 else 0


def _vote_peur(x):
    return 1 if x <= 20 else -1 if x >= 80 else 0


def _juger(gains):
    n = len(gains)
    if n < 30:
        return {"n": n, "verdict": "pas assez de données"}
    moy, et = statistics.mean(gains), statistics.pstdev(gains) or 1e-9
    t = moy / et * math.sqrt(n)
    reussite = sum(g > 0 for g in gains) / n
    verdict = ("fiable" if moy > PRETEST_FRAIS and t >= 2 else "à ignorer" if moy <= 0 else "faible")
    return {"n": n, "gain_moyen": round(moy, 5), "t": round(t, 2), "reussite": round(reussite, 3), "verdict": verdict}


def pretester(cryptos, trace=print):
    base = "https://fapi.binance.com/futures/data/"
    gains = {"foule": [], "acheteurs": [], "interet": [], "peur": []}
    debut, fin = None, None
    for sym in cryptos:
        try:
            k = _lire(f"https://fapi.binance.com/fapi/v1/klines?symbol={sym}&interval=1h&limit=800")
            prix = {int(x[0]) // 3600000: float(x[4]) for x in k}          # clôture de l'heure qui commence à x[0]
            ls = {int(x["timestamp"]) // 3600000: float(x["longAccount"])
                  for x in _lire(f"{base}globalLongShortAccountRatio?symbol={sym}&period=1h&limit=500")}
            tk = {int(x["timestamp"]) // 3600000: (float(x["buyVol"]), float(x["sellVol"]))
                  for x in _lire(f"{base}takerlongshortRatio?symbol={sym}&period=1h&limit=500")}
            oi = {int(x["timestamp"]) // 3600000: float(x["sumOpenInterestValue"])
                  for x in _lire(f"{base}openInterestHist?symbol={sym}&period=1h&limit=500")}
        except Exception as e:
            trace(f"  {sym} ignoré ({e})")
            continue
        heures = sorted(h for h in ls if h in prix and h + HORIZON_H in prix and h - 24 in prix)
        if not heures:
            continue
        debut = min(debut or heures[0], heures[0])
        fin = max(fin or heures[-1], heures[-1])
        for h in heures[::HORIZON_H]:
            r = prix[h + HORIZON_H] / prix[h] - 1
            v = _vote_foule(ls[h])
            if v:
                gains["foule"].append(v * r)
            if all(h - i in tk for i in range(4)):
                a = sum(tk[h - i][0] for i in range(4))
                b = sum(tk[h - i][1] for i in range(4)) or 1
                v = _vote_acheteurs(a / b)
                if v:
                    gains["acheteurs"].append(v * r)
            if h in oi and h - 24 in oi and oi[h - 24]:
                var24 = prix[h] / prix[h - 24] - 1
                if oi[h] / oi[h - 24] - 1 >= 0.03 and var24:
                    gains["interet"].append((1 if var24 > 0 else -1) * r)
    try:
        fng = {int(x["timestamp"]) // 86400: int(x["value"]) for x in _lire("https://api.alternative.me/fng/?limit=1000")["data"]}
        for sym in cryptos:
            j = _lire(f"https://api.binance.com/api/v3/klines?symbol={sym}&interval=1d&limit=1000")
            c = {int(x[0]) // 86400000: float(x[4]) for x in j}
            for d, val in fng.items():
                if d in c and d + 1 in c:
                    v = _vote_peur(val)
                    if v:
                        gains["peur"].append(v * (c[d + 1] / c[d] - 1))
    except Exception as e:
        trace(f"  peur & avidité ignoré ({e})")
    return {"t": time.time(), "periode": [debut * 3600 if debut else None, fin * 3600 if fin else None],
            "horizon_h": HORIZON_H, "resultats": {k: _juger(g) for k, g in gains.items()}}


def pretest_texte(p):
    if not p or not p.get("resultats"):
        return ""
    morceaux = []
    for k, x in p["resultats"].items():
        if "gain_moyen" in x:
            morceaux.append(f"{k} : {x['verdict']} (dans le sens du vote, {x['gain_moyen']:+.2%} en moyenne, "
                            f"{x['reussite']:.0%} de réussite, t = {x['t']:+.1f}, {x['n']} cas)")
        else:
            morceaux.append(f"{k} : {x['verdict']}")
    return ("TEST DES SOURCES SUR L'HISTORIQUE RÉCENT (foule, acheteurs, intérêt : ~3 semaines, horizon 12 h ; peur : "
            "~3 ans, horizon 24 h ; « fiable » = gain moyen au-dessus des frais avec t ≥ 2) : " + " ; ".join(morceaux))
