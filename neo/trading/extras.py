"""Néo Trading : ce qui rend les agents plus sages et l'appli plus parlante.

- horaires   : la Bourse est-elle ouverte ? (Paris, New York, forex, or ; jours fériés principaux ; heure d'été)
- corrélation: ne pas empiler des actifs qui montent et baissent ensemble
- fiabilité  : chaque agent est noté sur ses vrais avis (a-t-il eu raison 24 h plus tard ?)
- mémoire    : ce qui s'est passé sur chaque actif (opérations, gains, leçons de clôture)
- actualités : les titres récents (Yahoo Finance, gratuit, sans clé)
- comparaison: les agents face au S&P 500 et à un livret à 3 %
- bilan      : la semaine en chiffres simples
- apprendre  : la leçon du jour, tirée de ce que les agents ont vraiment fait
- alertes    : Néo prévient quand le portefeuille ou un actif bouge fort
"""
import datetime as dt
import math
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from neo.trading import marche

# ---------------------------------------------------------------- noms en clair (aussi pour la voix) ------
NOMS = {
    "BTCUSDT": "Bitcoin", "ETHUSDT": "Ethereum", "SOLUSDT": "Solana", "BNBUSDT": "BNB", "XRPUSDT": "XRP",
    "ADAUSDT": "Cardano", "DOGEUSDT": "Dogecoin", "AVAXUSDT": "Avalanche", "LINKUSDT": "Chainlink",
    "AAPL": "Apple", "NVDA": "Nvidia", "MSFT": "Microsoft", "AMZN": "Amazon", "GOOGL": "Google", "META": "Meta",
    "TSLA": "Tesla", "AMD": "AMD", "AVGO": "Broadcom", "NFLX": "Netflix", "JPM": "JPMorgan", "ASML": "ASML",
    "MC.PA": "LVMH", "AIR.PA": "Airbus", "TTE.PA": "TotalEnergies", "SAN.PA": "Sanofi",
    "SPY": "S&P 500", "QQQ": "Nasdaq 100", "IWM": "Russell 2000", "GLD": "Or (fonds)", "TLT": "Obligations US",
    "GC=F": "Or", "EURUSD=X": "Euro / dollar",
    "SLV": "Argent (fonds)", "XLE": "Énergie US (fonds)", "EEM": "Pays émergents (fonds)",
    "ES=F": "Future S&P 500", "NQ=F": "Future Nasdaq", "SI=F": "Argent", "CL=F": "Pétrole WTI", "NG=F": "Gaz naturel",
    "HG=F": "Cuivre", "ZC=F": "Maïs", "ZW=F": "Blé",
}


def nom(symbole):
    return NOMS.get(symbole) or next((s["nom"] for s in marche.SUGGESTIONS if s["symbole"] == symbole), None) \
        or symbole.replace("USDT", "")


def trouver_symbole(texte, candidats=()):
    """« sanofi », « le bitcoin », « SAN.PA » → le symbole."""
    t = (texte or "").strip().lower()
    if not t:
        return None
    for s in list(candidats) + list(NOMS):
        if t == s.lower() or t == nom(s).lower():
            return s
    for s in list(candidats) + list(NOMS):
        n = nom(s).lower()
        if n in t or t in n or s.lower().replace("usdt", "") == t:
            return s
    return texte.strip().upper()


def raison_simple(o):
    r = o.get("raison", "")
    if r.startswith("Stop suiveur"):
        return "filet de sécurité : le prix avait trop reculé depuis son plus haut"
    if r.startswith("Coupe-circuit"):
        return "coupe-circuit : le portefeuille avait trop perdu"
    if "retiré de la liste" in r:
        return "le Stratège ne voulait plus suivre cet actif"
    if "salle des agents" in r:
        return "décidé par Néo Trader IA pendant une discussion entre agents"
    if r.startswith("Ordre manuel"):
        return "ordre passé par Florian"
    m = re.search(r"score ([+-]?\d+[.,]\d+)", r)
    if m:
        s = float(m.group(1).replace(",", "."))
        if o.get("sens") == "achat":
            return "les agents pensaient que ça allait monter" + (" (avis fort)" if s >= 0.4 else "")
        return "les agents voyaient une baisse arriver" if s < 0 else "l'avis des agents avait faibli, risque réduit"
    return r


# ---------------------------------------------------------------- horaires des marchés ---------------------

def _paques(annee):
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois = (h + l - 7 * m + 114) // 31
    jour = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(annee, mois, jour)


def _nieme(annee, mois, jour_semaine, n):
    """Le n-ième jour_semaine (0 = lundi) du mois ; n = -1 pour le dernier."""
    if n > 0:
        d = dt.date(annee, mois, 1)
        d += dt.timedelta(days=(jour_semaine - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    d = dt.date(annee + (mois == 12), mois % 12 + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - jour_semaine) % 7)


def _observe(d):                                     # jour férié US tombant le week-end
    return d - dt.timedelta(days=1) if d.weekday() == 5 else d + dt.timedelta(days=1) if d.weekday() == 6 else d


def feries(place, annee):
    p = _paques(annee)
    if place == "paris":
        return {dt.date(annee, 1, 1), p - dt.timedelta(days=2), p + dt.timedelta(days=1), dt.date(annee, 5, 1),
                dt.date(annee, 12, 25), dt.date(annee, 12, 26)}
    return {_observe(dt.date(annee, 1, 1)), _nieme(annee, 1, 0, 3), _nieme(annee, 2, 0, 3), p - dt.timedelta(days=2),
            _nieme(annee, 5, 0, -1), _observe(dt.date(annee, 6, 19)), _observe(dt.date(annee, 7, 4)),
            _nieme(annee, 9, 0, 1), _nieme(annee, 11, 3, 4), _observe(dt.date(annee, 12, 25))}


def _decalage(place, utc):
    """Heure locale de la place (heure d'été comprise), sans base de fuseaux."""
    a = utc.year
    if place == "paris":
        debut = dt.datetime.combine(_nieme(a, 3, 6, -1), dt.time(1))
        fin = dt.datetime.combine(_nieme(a, 10, 6, -1), dt.time(1))
        return dt.timedelta(hours=2 if debut <= utc < fin else 1)
    debut = dt.datetime.combine(_nieme(a, 3, 6, 2), dt.time(7))
    fin = dt.datetime.combine(_nieme(a, 11, 6, 1), dt.time(6))
    return dt.timedelta(hours=-4 if debut <= utc < fin else -5)


def place(symbole):
    if marche.est_crypto(symbole):
        return "crypto"
    if symbole.endswith(("=X", "=F")):
        return "continu"
    if re.search(r"\.(PA|DE|AS|MI|MC|BR|L)$", symbole):
        return "paris"
    return "newyork"


def ouvert(symbole, maintenant=None):
    """(ouvert ?, explication courte)."""
    utc = dt.datetime.fromtimestamp(maintenant or time.time(), dt.timezone.utc).replace(tzinfo=None)
    p = place(symbole)
    if p == "crypto":
        return True, "ouvert 24 h/24"
    if p == "continu":                               # forex et matières premières : du dimanche soir au vendredi soir
        j, h = utc.weekday(), utc.hour
        ferme = j == 5 or (j == 6 and h < 22) or (j == 4 and h >= 22)
        return (not ferme), ("fermé le week-end" if ferme else "ouvert en continu la semaine")
    local = utc + _decalage(p, utc)
    if local.weekday() >= 5:
        return False, "Bourse fermée le week-end"
    if local.date() in feries(p, local.year):
        return False, "Bourse fermée (jour férié)"
    debut, fin = (dt.time(9, 0), dt.time(17, 30)) if p == "paris" else (dt.time(9, 30), dt.time(16, 0))
    if debut <= local.time() < fin:
        return True, "Bourse ouverte"
    return False, f"Bourse fermée (ouvre à {debut.strftime('%H:%M')} heure de {'Paris' if p == 'paris' else 'New York'})"


MINUTES_AGITEES = 15


def ouvert_calme(symbole, maintenant=None):
    """Comme ouvert(), mais une Bourse est considérée « pas encore prête » pendant ses 15 premières et 15 dernières
    minutes : les écarts entre prix d'achat et de vente y sont les plus grands (les ordres y coûtent le plus)."""
    ok, texte = ouvert(symbole, maintenant)
    p = place(symbole)
    if not ok or p not in ("paris", "newyork"):
        return ok, texte
    utc = dt.datetime.fromtimestamp(maintenant or time.time(), dt.timezone.utc).replace(tzinfo=None)
    local = utc + _decalage(p, utc)
    debut, fin = (dt.time(9, 0), dt.time(17, 30)) if p == "paris" else (dt.time(9, 30), dt.time(16, 0))
    m = local.hour * 60 + local.minute
    if m < debut.hour * 60 + debut.minute + MINUTES_AGITEES:
        return False, "ouverture de Bourse agitée : on attend 15 min"
    if m >= fin.hour * 60 + fin.minute - MINUTES_AGITEES:
        return False, "clôture de Bourse agitée : on attend demain"
    return True, texte


# ---------------------------------------------------------------- corrélation ------------------------------
_cache_corr = {}


def _rendements_jour(symbole):
    b = marche.bougies(symbole, "1d", 100)
    return {t // 86400: b["c"][i] / b["c"][i - 1] - 1 for i, t in enumerate(b["t"]) if i}


def correlation(a, b):
    cle = tuple(sorted((a, b)))
    trouve = _cache_corr.get(cle)
    if trouve and time.time() - trouve[0] < 6 * 3600:
        return trouve[1]
    ra, rb = _rendements_jour(a), _rendements_jour(b)
    jours = sorted(set(ra) & set(rb))[-60:]
    if len(jours) < 20:
        return 0.0
    x, y = [ra[j] for j in jours], [rb[j] for j in jours]
    mx, my = sum(x) / len(x), sum(y) / len(y)
    cov = sum((u - mx) * (v - my) for u, v in zip(x, y))
    vx, vy = math.sqrt(sum((u - mx) ** 2 for u in x)), math.sqrt(sum((v - my) ** 2 for v in y))
    c = cov / (vx * vy) if vx and vy else 0.0
    _cache_corr[cle] = (time.time(), c)
    return c


def frein_correlation(symbole, portefeuille):
    """Facteur (0,4…1) qui réduit un achat si l'actif ressemble trop à ce qu'on a déjà, et l'explication."""
    pire, avec = 0.0, None
    for s in portefeuille["positions"]:
        if s == symbole:
            continue
        try:
            c = correlation(symbole, s)
        except Exception:
            continue
        if c > pire:
            pire, avec = c, s
    if pire >= 0.8:
        return 0.4, f"évolue presque comme {nom(avec)} déjà détenu (corrélation {pire:.2f}) : achat très réduit"
    if pire >= 0.65:
        return 0.7, f"ressemble à {nom(avec)} déjà détenu (corrélation {pire:.2f}) : achat réduit"
    return 1.0, None


# ---------------------------------------------------------------- fiabilité des agents ---------------------

def noter_avis(etat, analyse):
    """Garde une photo des avis des agents (au plus une par heure et par actif) pour les juger 24 h plus tard."""
    suivi = etat.setdefault("suivi_agents", [])
    s = analyse["symbole"]
    if any(x["s"] == s and time.time() - x["t"] < 3600 for x in suivi[-60:]):
        return
    suivi.append({"t": int(time.time()), "s": s, "prix": analyse["prix"],
                  "sig": {a["id"]: a["signal"] for a in analyse["agents"]}, "juge": False})
    del suivi[:-3000]


def juger_avis(etat):
    """Les avis de plus de 24 h sont comparés au prix actuel : l'agent avait-il raison ?"""
    prix = {}
    for a in etat["analyses"].values():
        if time.time() - a.get("date", 0) < 6 * 3600:
            prix[a["symbole"]] = a["prix"]
    fiab = etat.setdefault("fiabilite", {})
    juges = 0
    for x in etat.get("suivi_agents", []):
        if x["juge"] or time.time() - x["t"] < 86400 or x["s"] not in prix:
            continue
        x["juge"] = True
        r = prix[x["s"]] / x["prix"] - 1
        if abs(r) < 0.002:
            continue
        for agent, v in x["sig"].items():
            if abs(v) < 0.1:
                continue
            f = fiab.setdefault(x["s"], {}).setdefault(agent, [0, 0])
            f[0] += (v > 0) == (r > 0)
            f[1] += 1
            g = fiab.setdefault("*", {}).setdefault(agent, [0, 0])
            g[0] += (v > 0) == (r > 0)
            g[1] += 1
        juges += 1
    return juges


def fiabilite_texte(etat, symbole=None):
    f = etat.get("fiabilite", {}).get(symbole or "*", {})
    morceaux = [f"{a} {j / n:.0%} ({n} avis)" for a, (j, n) in sorted(f.items(), key=lambda x: -x[1][1]) if n >= 5]
    return ", ".join(morceaux)


# ---------------------------------------------------------------- mémoire par actif ------------------------

def memoriser_ordre(etat, ordre, cloture=True):
    if ordre.get("statut") != "execute":
        return
    m = etat.setdefault("memoire_actifs", {}).setdefault(ordre["symbole"], {"achats": 0, "ventes": 0, "gagnantes": 0,
                                                                           "gain": 0.0, "dernier": None})
    m["achats" if ordre["sens"] == "achat" else "ventes"] += 1
    if ordre["sens"] == "vente" and "gain" in ordre:
        m["gain"] = round(m["gain"] + ordre["gain"], 2)
        m["gagnantes"] += ordre["gain"] > 0
    m["dernier"] = {"date": ordre["date"], "sens": ordre["sens"], "raison": raison_simple(ordre)}
    if cloture and ordre["sens"] == "vente" and ordre["symbole"] not in etat["portefeuille"]["positions"]:
        ouverture = next((o for o in reversed(etat["ordres"]) if o["symbole"] == ordre["symbole"] and o["sens"] == "achat"
                          and o.get("statut") == "execute"), None)
        etat.setdefault("clotures", []).append({"symbole": ordre["symbole"], "date": time.time(), "gain": ordre.get("gain", 0),
                                                "ouverture": ouverture and {"date": ouverture["date"], "raison": raison_simple(ouverture)},
                                                "fermeture": raison_simple(ordre), "faite": False})
        del etat["clotures"][:-50]


def memoire_texte(etat, symbole):
    m = etat.get("memoire_actifs", {}).get(symbole)
    lecons = [l["texte"][:220] for l in etat.get("lecons", []) if l["symbole"] == symbole][-2:]
    if not m and not lecons:
        return ""
    t = ""
    if m:
        t = (f"{m['achats']} achat(s), {m['ventes']} vente(s)"
             + (f", {m['gagnantes']}/{m['ventes']} ventes gagnantes, gain réalisé {m['gain']:+,.0f}" if m["ventes"] else ""))
    if lecons:
        t += (" ; " if t else "") + "leçons : " + " | ".join(lecons)
    return t


# ---------------------------------------------------------------- actualités -------------------------------
_cache_actu = {}
_verrou_actu = threading.Lock()


def _symbole_yahoo(symbole):
    if marche.est_crypto(symbole):
        return re.sub(r"(USDT|USDC|BUSD|FDUSD)$", "", symbole) + "-USD"
    return symbole


def actualites(symbole, nombre=5):
    with _verrou_actu:
        trouve = _cache_actu.get(symbole)
        if trouve and time.time() - trouve[0] < 1800:
            return trouve[1][:nombre]
    url = ("https://feeds.finance.yahoo.com/rss/2.0/headline?" +
           urllib.parse.urlencode({"s": _symbole_yahoo(symbole), "region": "US", "lang": "en-US"}))
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        racine = ET.fromstring(urllib.request.urlopen(req, timeout=12).read())
    except Exception:
        return []
    liste = []
    for it in racine.findall(".//item")[:10]:
        date_txt = it.findtext("pubDate") or ""
        try:
            t = dt.datetime.strptime(date_txt[:25], "%a, %d %b %Y %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()
        except ValueError:
            t = None
        liste.append({"titre": (it.findtext("title") or "").strip(), "lien": it.findtext("link") or "", "date": t})
    with _verrou_actu:
        _cache_actu[symbole] = (time.time(), liste)
    return liste[:nombre]


# ---------------------------------------------------------------- comparaison ------------------------------

def comparaison(etat):
    """Les prix du S&P 500 depuis le début du portefeuille, pour tracer « si tout était sur le S&P 500 »."""
    debut = etat["portefeuille"].get("debut") or time.time()
    try:
        b = marche.bougies("SPY", "1h", 1000)
        spy = [[t, c] for t, c in zip(b["t"], b["c"]) if t >= debut - 7 * 86400]
    except Exception:
        spy = []
    return {"debut": debut, "capital_initial": etat["reglages"]["capital_initial"], "livret": 0.03, "spy": spy}


# ---------------------------------------------------------------- bilan de la semaine -------------------------

def bilan(etat, jours=7):
    from neo.trading import capital
    depuis = time.time() - jours * 86400
    pf = etat["portefeuille"]
    total = capital.valeur_totale(pf)
    avant = next((v for t, v in etat["courbe"] if t >= depuis), None)
    if avant is None or (pf.get("debut") or 0) > depuis:
        avant = etat["reglages"]["capital_initial"]
    actifs = {}
    for o in etat["ordres"]:
        if o.get("date", 0) < depuis or o.get("statut") != "execute":
            continue
        a = actifs.setdefault(o["symbole"], {"symbole": o["symbole"], "nom": nom(o["symbole"]), "operations": 0,
                                             "realise": 0.0, "latent": 0.0, "raisons": []})
        a["operations"] += 1
        a["realise"] += o.get("gain", 0) if o["sens"] == "vente" else 0
        if len(a["raisons"]) < 3:
            a["raisons"].append(f"{'achat' if o['sens'] == 'achat' else 'vente'} : {raison_simple(o)}")
    for s, p in pf["positions"].items():
        a = actifs.setdefault(s, {"symbole": s, "nom": nom(s), "operations": 0, "realise": 0.0, "latent": 0.0, "raisons": []})
        a["latent"] = round(p["qte"] * (p["prix"] - p["prix_moyen"]), 2)
    for a in actifs.values():
        a["total"] = round(a["realise"] + a["latent"], 2)
        a["realise"] = round(a["realise"], 2)
    liste = sorted(actifs.values(), key=lambda a: -a["total"])
    spy = None
    try:
        b = marche.bougies("SPY", "1h", 1000)
        ref = next((c for t, c in zip(b["t"], b["c"]) if t >= max(depuis, pf.get("debut") or depuis)), None)
        spy = b["c"][-1] / ref - 1 if ref else None
    except Exception:
        pass
    return {"jours": jours, "debut_valeur": round(avant, 2), "fin_valeur": round(total, 2),
            "variation": total / avant - 1 if avant else 0, "spy": spy, "actifs": liste,
            "operations": sum(a["operations"] for a in liste),
            "meilleur": liste[0] if liste and liste[0]["total"] > 0 else None,
            "pire": liste[-1] if liste and liste[-1]["total"] < 0 else None}


# ---------------------------------------------------------------- alertes ----------------------------------

def _pct(v):
    return f"{v:+.1%}".replace(".", ",").replace("%", " %")


def _somme(v, devise):
    return f"{v:,.0f}".replace(",", " ") + (" $" if devise == "USD" else f" {devise}")

SEUILS_ALERTES = {"actif": True, "portefeuille": 0.03, "marche": 0.08, "voix": True}


def alertes_a_lancer(etat):
    """Les messages d'alerte à envoyer maintenant (et note qu'ils ont été envoyés)."""
    r = etat["reglages"].setdefault("alertes", dict(SEUILS_ALERTES))
    for k, v in SEUILS_ALERTES.items():
        r.setdefault(k, v)
    if not r["actif"]:
        return []
    from neo.trading import capital
    deja = etat.setdefault("alertes_envoyees", {})
    messages = []
    total = capital.valeur_totale(etat["portefeuille"])
    il_y_a_24h = next((v for t, v in etat["courbe"] if t >= time.time() - 86400), None)
    if il_y_a_24h and time.time() - deja.get("portefeuille", 0) > 6 * 3600:
        var = total / il_y_a_24h - 1
        if abs(var) >= r["portefeuille"]:
            deja["portefeuille"] = time.time()
            messages.append(f"Ton portefeuille de trading a {'pris' if var > 0 else 'perdu'} {_pct(abs(var))[1:]} en 24 heures "
                            f"(il vaut maintenant {_somme(total, etat['reglages']['devise'])}, argent fictif).")
    for a in etat["analyses"].values():
        s = a["symbole"]
        if s not in etat["reglages"]["liste"] or time.time() - a.get("date", 0) > 3 * 3600:
            continue
        v = a.get("variation_24h") or 0
        if abs(v) >= r["marche"] and time.time() - deja.get(s, 0) > 12 * 3600:
            deja[s] = time.time()
            detenu = " Les agents en détiennent." if s in etat["portefeuille"]["positions"] else ""
            messages.append(f"{nom(s)} {'s’envole' if v > 0 else 'chute'} : {_pct(v)} en 24 heures.{detenu}")
    return messages


# ---------------------------------------------------------------- la leçon du jour ------------------------

def lecon_du_jour(etat, appeler, modele):
    depuis = time.time() - 86400
    ops = [o for o in etat["ordres"] if o.get("date", 0) > depuis and o.get("statut") == "execute"][-12:]
    deja = [x["titre"] for x in etat.get("apprendre", [])[-15:]]
    lignes = "\n".join(f"- {'achat' if o['sens'] == 'achat' else 'vente'} de {o['montant']:,.0f} sur {nom(o['symbole'])} : "
                       f"{raison_simple(o)}" for o in ops) or "- aucune opération aujourd'hui"
    avis = "\n".join(f"- {nom(a['symbole'])} : {a.get('decision_finale')} (variation du prix sur 24 h {a.get('variation_24h', 0):+.1%})"
                     for a in list(etat["analyses"].values())[-8:])
    devise = "dollars" if etat["reglages"]["devise"] == "USD" else etat["reglages"]["devise"]
    pos = "\n".join(f"- {nom(x)} : acheté {p['qte'] * p['prix_moyen']:,.0f} au prix moyen {p['prix_moyen']:.4g}, vaut "
                     f"{p['qte'] * p['prix']:,.0f} aujourd'hui (résultat réel depuis l'achat : {p['prix'] / p['prix_moyen'] - 1:+.2%})"
                     for x, p in etat["portefeuille"]["positions"].items()) or "- aucune"
    texte = appeler(
        modele,
        "Tu es le professeur de trading de Florian, un débutant. Écris LA LEÇON DU JOUR : une seule notion de trading, "
        "expliquée simplement à partir de ce que ses agents ont vraiment fait aujourd'hui (exemples concrets avec les "
        "vrais noms et chiffres). Première ligne : un titre court (sans « Titre : »). Puis 5 à 8 phrases simples, "
        "chaleureuses, sans jargon non expliqué, sans liste. Termine par une petite question pour vérifier qu'il a "
        "compris. Ne donne jamais de conseil d'investissement réel. N'INVENTE AUCUN CHIFFRE : n'utilise que ceux "
        "fournis, sans faire de calcul hasardeux (la variation sur 24 h d'un prix n'est PAS le résultat d'un achat fait "
        "aujourd'hui : utilise le « résultat réel depuis l'achat »). La monnaie est le " + devise + ". "
        "Évite les notions déjà vues : "
        + (", ".join(deja) or "aucune") + ". Réponds en français.",
        f"Opérations des agents sur 24 h (argent fictif, en {devise}) :\n{lignes}\n\nPositions détenues :\n{pos}\n\n"
        f"Avis actuels des agents :\n{avis}",
        jetons=700, effort="low")
    titre, _, corps = texte.strip().partition("\n")
    return {"date": time.time(), "titre": titre.strip("# *").strip()[:120], "texte": corps.strip() or texte}
