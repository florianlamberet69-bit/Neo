"""Le Desk de Néo Trading : deux IA d'Anthropic qui doivent être d'accord avant qu'un seul dollar (fictif) ne bouge.

Inspiré d'un tableau de bord « dual-agent desk » vu en vidéo, refait pour Néo :
  1. le cœur calcule, pour 12 cryptos, 5 signaux gratuits de Binance : flux d'ordres, volatilité (tendance propre),
     carnet d'ordres, baleines, taux de financement des contrats perpétuels ;
  2. il les résume en un seul « état » |ψ⟩ = α|L⟩ + β|S⟩ (rien de quantique : P(long) = α², une simple probabilité) ;
  3. 80 tirages de Monte-Carlo (rendements passés rééchantillonnés) estiment les chances d'atteindre l'objectif avant
     le stop, et la formule de Kelly f* = (p·b − q) / b donne la mise ;
  4. Claude Fable 5.2 (le modèle le plus puissant d'Anthropic) décide ; Claude Opus 5.5 vérifie chaque décision.
     L'ordre ne part que si les deux sont d'accord (score de vérification ≥ seuil).

Tout est en simulation (« paper trading ») : prix réels, argent fictif, positions longues ou courtes avec effet de
levier, frais compris. L'état est gardé dans data/desk.json.
"""
import json
import math
import random
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import date

import anthropic

from neo import config, consommation

FICHIER = config.DOSSIER_DATA / "desk.json"
DECIDEUR = "claude-fable-5-2"           # le plus puissant d'Anthropic
VERIFICATEUR = "claude-opus-5-5"
PIECES = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "AVAXUSDT",
          "LINKUSDT", "SUIUSDT", "LTCUSDT", "BNBUSDT", "ADAUSDT", "ZECUSDT"]
SIGNAUX = ["flux", "volatilite", "carnet", "baleines", "financement"]
POIDS = {"flux": 0.25, "volatilite": 0.2, "carnet": 0.2, "baleines": 0.2, "financement": 0.15}
NB_TIRAGES = 80
FRAIS = 0.0005                           # frais « taker » d'un contrat perpétuel, à l'ouverture et à la fermeture
REGLAGES = {
    "actif": False,          # le desk tourne-t-il tout seul ?
    "capital_depart": 10000.0,
    "levier_max": 5,
    "kelly_fraction": 0.5,   # demi-Kelly : la moitié de la mise « optimale », bien plus prudent
    "mise_max": 0.2,         # marge engagée au maximum par position (part du capital)
    "seuil_verif": 0.8,      # score minimal d'Opus pour accepter
    "seuil_mc": 0.4,         # part minimale de trajectoires gagnantes (Monte-Carlo)
    "positions_max": 3,
    "appels_max_jour": 24,   # décisions de Fable au maximum par jour (c'est lui qui coûte)
    "pause_min": 20,         # minutes au moins entre deux décisions automatiques
    "duree_max_h": 24,       # une position est fermée au bout de ce temps
}
BORNES = {"capital_depart": (100, 10_000_000), "levier_max": (1, 20), "kelly_fraction": (0.1, 1),
          "mise_max": (0.02, 0.5), "seuil_verif": (0.5, 0.99), "seuil_mc": (0.3, 0.9), "positions_max": (1, 8),
          "appels_max_jour": (0, 200), "pause_min": (5, 720), "duree_max_h": (1, 168)}

_verrou = threading.RLock()
_etat = None
_analyse = {"en_cours": False}


# ---------------------------------------------------------------- l'état -----------------------------------

def _neuf(capital=None):
    capital = float(capital or REGLAGES["capital_depart"])
    return {"reglages": dict(REGLAGES, capital_depart=capital), "cash": capital, "positions": [], "fills": [],
            "courbe": [[int(time.time()), capital]], "trace": [], "pieces": {}, "focus": "BTCUSDT",
            "sommet": capital, "pire_recul": 0.0, "appels": {"jour": "", "n": 0, "cout": 0.0},
            "derniere_decision": 0, "derniere_analyse": 0, "etat_global": None}


def charger():
    global _etat
    with _verrou:
        if _etat is None:
            try:
                _etat = json.loads(FICHIER.read_text(encoding="utf-8"))
                for k, v in _neuf().items():
                    _etat.setdefault(k, v)
                for k, v in REGLAGES.items():
                    _etat["reglages"].setdefault(k, v)
            except (OSError, ValueError):
                _etat = _neuf()
        return _etat


def _sauver():
    with _verrou:
        provisoire = FICHIER.with_suffix(".tmp")
        provisoire.write_text(json.dumps(_etat, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        provisoire.replace(FICHIER)


def _tracer(qui, texte):
    with _verrou:
        charger()["trace"].append({"t": time.time(), "qui": qui, "texte": texte})
        del _etat["trace"][:-80]


# ---------------------------------------------------------------- Binance (public, sans clé) ----------------

def _lire(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return json.loads(r.read().decode("utf-8"))


def _spot(chemin, **params):
    requete = f"{chemin}?{urllib.parse.urlencode(params)}"
    derniere = None
    for hote in ("https://api.binance.com", "https://data-api.binance.vision"):
        try:
            return _lire(hote + requete)
        except Exception as e:
            derniere = e
    raise RuntimeError(f"Binance injoignable : {derniere}")


def bougies(symbole, intervalle="5m", nombre=200):
    brut = _spot("/api/v3/klines", symbol=symbole, interval=intervalle, limit=nombre)
    return [{"t": int(b[0]) // 1000, "o": float(b[1]), "h": float(b[2]), "l": float(b[3]), "c": float(b[4]),
             "v": float(b[5]), "achat": float(b[9])} for b in brut]


def _prix_tous():
    brut = _spot("/api/v3/ticker/24hr", symbols=json.dumps(PIECES, separators=(",", ":")))
    return {d["symbol"]: {"prix": float(d["lastPrice"]), "var24": float(d["priceChangePercent"])} for d in brut}


def _financement(symbole):
    try:
        d = _lire(f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={symbole}")
        return float(d["lastFundingRate"])
    except Exception:
        return None


# ---------------------------------------------------------------- les 5 signaux -----------------------------

def _esp(texte):
    """1,234,567 → 1 234 567 (sans toucher aux autres virgules)."""
    return re.sub(r"(?<=\d),(?=\d{3})", " ", texte)


def _borne(x, a=-1.0, b=1.0):
    return max(a, min(b, x))


def signaux(symbole):
    """Les 5 signaux d'une pièce, chacun entre -1 (pousse à vendre à découvert) et +1 (pousse à acheter)."""
    b1 = bougies(symbole, "1m", 60)
    b5 = bougies(symbole, "5m", 288)
    s, details = {}, {}
    # 1. flux d'ordres : part des achats « agressifs » (au prix demandé) dans le volume des 30 dernières minutes
    vol = sum(b["v"] for b in b1[-30:]) or 1e-12
    achat = sum(b["achat"] for b in b1[-30:])
    s["flux"] = _borne((2 * achat / vol - 1) * 4)
    details["flux"] = f"{achat / vol:.0%} d'achats agressifs (30 min)"
    # 2. volatilité : rendement des 4 dernières heures rapporté à la volatilité normale (une tendance « propre »)
    rendements = [math.log(b5[i]["c"] / b5[i - 1]["c"]) for i in range(1, len(b5))]
    sigma = (sum(r * r for r in rendements) / len(rendements)) ** 0.5 or 1e-9
    r4h = math.log(b5[-1]["c"] / b5[-49]["c"])
    s["volatilite"] = math.tanh(r4h / (sigma * math.sqrt(48)) / 1.5)
    details["volatilite"] = f"{r4h:+.2%} en 4 h, volatilité {sigma * math.sqrt(288):.1%}/jour"
    # 3. carnet d'ordres : déséquilibre acheteurs / vendeurs à moins de 0,5 % du prix
    carnet = _spot("/api/v3/depth", symbol=symbole, limit=500)
    milieu = (float(carnet["bids"][0][0]) + float(carnet["asks"][0][0])) / 2
    acheteurs = sum(float(p) * float(q) for p, q in carnet["bids"] if float(p) >= milieu * 0.995)
    vendeurs = sum(float(p) * float(q) for p, q in carnet["asks"] if float(p) <= milieu * 1.005)
    s["carnet"] = _borne((acheteurs - vendeurs) / ((acheteurs + vendeurs) or 1) * 1.5)
    details["carnet"] = _esp(f"{acheteurs / 1000:,.0f} k$ à l'achat / {vendeurs / 1000:,.0f} k$ à la vente")
    # 4. baleines : sens des 2 % plus grosses transactions récentes
    echanges = _spot("/api/v3/aggTrades", symbol=symbole, limit=1000)
    montants = sorted(float(e["p"]) * float(e["q"]) for e in echanges)
    seuil = montants[int(len(montants) * 0.98)] if montants else 0
    gros_achat = sum(float(e["p"]) * float(e["q"]) for e in echanges if float(e["p"]) * float(e["q"]) >= seuil and not e["m"])
    gros_vente = sum(float(e["p"]) * float(e["q"]) for e in echanges if float(e["p"]) * float(e["q"]) >= seuil and e["m"])
    s["baleines"] = _borne((gros_achat - gros_vente) / ((gros_achat + gros_vente) or 1))
    details["baleines"] = _esp(f"grosses transactions ≥ {seuil:,.0f} $ : {gros_achat / 1000:,.0f} k$ achat / {gros_vente / 1000:,.0f} k$ vente")
    # 5. financement : quand les acheteurs paient cher pour rester (taux positif élevé), la foule est déjà « longue »
    #    → signal à contre-courant
    taux = _financement(symbole)
    s["financement"] = 0.0 if taux is None else _borne(-math.tanh(taux / 0.0003))
    details["financement"] = "indisponible" if taux is None else f"{taux * 100:+.4f} % toutes les 8 h"
    return s, details, b5, sigma


def etat_quantique(s):
    """Les 5 signaux → un seul état α|L⟩ + β|S⟩ avec α² + β² = 1. P(long) = α²."""
    z = sum(POIDS[k] * s[k] for k in SIGNAUX)
    p_long = 1 / (1 + math.exp(-4 * z))
    return {"z": round(z, 4), "p_long": round(p_long, 4), "alpha": round(math.sqrt(p_long), 4),
            "beta": round(math.sqrt(1 - p_long), 4)}


def monte_carlo(b5, sens, p_dir, sigma, tp, sl, pas=144, tirages=NB_TIRAGES):
    """80 trajectoires de 12 h (pas de 5 min) en rééchantillonnant les rendements passés, avec une légère pente donnée
    par l'état (hypothèse : le signal a un peu raison). On compte combien touchent l'objectif avant le stop."""
    rendements = [math.log(b5[i]["c"] / b5[i - 1]["c"]) for i in range(1, len(b5))]
    moyenne = sum(rendements) / len(rendements)
    centres = [r - moyenne for r in rendements]
    pente = (p_dir - 0.5) * 0.04 * sigma
    gains, pertes, chemins = [], [], []
    graine = random.Random(int(time.time()) // 60)
    haut, bas = math.log(1 + tp), math.log(1 - sl)
    for n in range(tirages):
        x, chemin = 0.0, [0.0]
        for k in range(pas):
            x += graine.choice(centres) + pente if sens == "long" else -graine.choice(centres) + pente
            if k % 6 == 5:
                chemin.append(round(x, 5))
            if x >= haut or x <= bas:
                x = haut if x >= haut else bas
                chemin.append(round(x, 5))
                break
        resultat = math.exp(x) - 1 - 2 * FRAIS            # sinon : fermée au bout des 12 h, au prix du moment
        (gains if resultat > 0 else pertes).append(resultat)
        chemins.append({"c": chemin, "g": resultat > 0})
    p = len(gains) / tirages
    gain_moyen = sum(gains) / len(gains) if gains else 0.0
    perte_moyenne = -sum(pertes) / len(pertes) if pertes else 1e-9
    b = gain_moyen / perte_moyenne if perte_moyenne > 0 else 0.0
    kelly = p - (1 - p) / b if b > 0 else -1.0             # f* = (p·b − q) / b
    return {"p": round(p, 3), "b": round(b, 2), "kelly": round(max(-1.0, kelly), 4), "chemins": chemins,
            "tp": round(tp, 4), "sl": round(sl, 4)}


def analyser_piece(symbole):
    s, details, b5, sigma = signaux(symbole)
    etat = etat_quantique(s)
    sens = "long" if etat["p_long"] >= 0.5 else "short"
    p_dir = etat["p_long"] if sens == "long" else 1 - etat["p_long"]
    tr = sum(max(b["h"], c["c"]) - min(b["l"], c["c"]) for b, c in zip(b5[-48:], b5[-49:-1])) / 48 / b5[-1]["c"]
    sl = max(0.004, tr * 4)            # stop ≈ 4 « vraies amplitudes » de 5 min
    tp = sl * 1.8                      # objectif 1,8 fois plus loin que le stop
    mc = monte_carlo(b5, sens, p_dir, sigma, tp, sl)
    return {"symbole": symbole, "signaux": {k: round(v, 3) for k, v in s.items()}, "details": details, **etat,
            "sens": sens, "p_dir": round(p_dir, 4), "mc": mc, "prix": b5[-1]["c"], "t": time.time(),
            "mini": [round(b["c"], 8) for b in b5[-96:]]}


# ---------------------------------------------------------------- le compte (positions simulées) --------------

def _pnl(pos, prix):
    sens = 1 if pos["sens"] == "long" else -1
    return sens * (prix - pos["entree"]) / pos["entree"] * pos["notionnel"]


def valeur(etat=None):
    etat = etat or charger()
    return etat["cash"] + sum(p["marge"] + _pnl(p, p.get("prix", p["entree"])) for p in etat["positions"])


def _fermer(pos, prix, motif):
    etat = charger()
    brut = _pnl(pos, prix)
    frais = pos["notionnel"] * FRAIS
    gain = max(-pos["marge"], brut - frais)
    etat["cash"] += pos["marge"] + gain
    etat["positions"].remove(pos)
    fill = {**pos, "sortie": prix, "gain": round(gain, 2), "motif": motif, "ferme_le": time.time()}
    fill.pop("prix", None)
    etat["fills"].append(fill)
    del etat["fills"][:-200]
    _tracer("exec", _esp(f"{motif} {pos['symbole'].replace('USDT', '')} {pos['sens']} {pos['levier']}x : "
                         f"{pos['entree']:.6g} → {prix:.6g}, {gain:+,.2f} $"))
    return fill


def _ouvrir(analyse, decision, verif, mise):
    etat = charger()
    marge = round(min(mise, etat["cash"]), 2)
    if marge < 1:
        return None
    levier = int(decision["levier"])
    notionnel = marge * levier
    etat["cash"] -= marge + notionnel * FRAIS
    prix = analyse["prix"]
    sens = 1 if decision["sens"] == "long" else -1
    pos = {"id": uuid.uuid4().hex[:8], "symbole": analyse["symbole"], "sens": decision["sens"], "levier": levier,
           "entree": prix, "prix": prix, "marge": marge, "notionnel": notionnel, "ouvert_le": time.time(),
           "tp": prix * (1 + sens * decision["tp_pct"] / 100), "sl": prix * (1 - sens * decision["sl_pct"] / 100),
           "liquidation": prix * (1 - sens * 0.9 / levier), "raison": decision["raison"],
           "verif": verif["score"], "p_long": analyse["p_long"], "mc": analyse["mc"]["p"], "kelly": analyse["mc"]["kelly"]}
    etat["positions"].append(pos)
    _tracer("exec", _esp(f"OUVERT {analyse['symbole'].replace('USDT', '')} {decision['sens']} {levier}x, marge "
                         f"{marge:,.0f} $, objectif {pos['tp']:.6g}, stop {pos['sl']:.6g}"))
    return pos


def suivre_positions():
    """Toutes les 15 s : nouveaux prix, objectif / stop / liquidation / durée, courbe du capital."""
    prix = _prix_tous()
    with _verrou:
        etat = charger()
        for sym, d in prix.items():
            etat["pieces"].setdefault(sym, {}).update(prix=d["prix"], var24=d["var24"])
        for pos in list(etat["positions"]):
            p = prix.get(pos["symbole"], {}).get("prix")
            if not p:
                continue
            pos["prix"] = p
            long_ = pos["sens"] == "long"
            if (long_ and p <= pos["liquidation"]) or (not long_ and p >= pos["liquidation"]):
                _fermer(pos, pos["liquidation"], "LIQUIDÉ")
            elif (long_ and p >= pos["tp"]) or (not long_ and p <= pos["tp"]):
                _fermer(pos, p, "OBJECTIF")
            elif (long_ and p <= pos["sl"]) or (not long_ and p >= pos["sl"]):
                _fermer(pos, p, "STOP")
            elif time.time() - pos["ouvert_le"] > etat["reglages"]["duree_max_h"] * 3600:
                _fermer(pos, p, "DURÉE")
        v = valeur(etat)
        etat["sommet"] = max(etat["sommet"], v)
        etat["pire_recul"] = min(etat["pire_recul"], v - etat["sommet"])
        if time.time() - etat["courbe"][-1][0] >= 60:
            etat["courbe"].append([int(time.time()), round(v, 2)])
            del etat["courbe"][:-3000]
        _sauver()


# ---------------------------------------------------------------- les deux IA -------------------------------

SCHEMA_DECISION = {"type": "object", "additionalProperties": False,
                   "required": ["action", "symbole", "sens", "levier", "tp_pct", "sl_pct", "confiance", "raison"],
                   "properties": {"action": {"type": "string", "enum": ["ouvrir", "attendre"]},
                                  "symbole": {"type": "string"}, "sens": {"type": "string", "enum": ["long", "short"]},
                                  "levier": {"type": "integer"}, "tp_pct": {"type": "number"},
                                  "sl_pct": {"type": "number"}, "confiance": {"type": "number"},
                                  "raison": {"type": "string"}}}
SCHEMA_VERIF = {"type": "object", "additionalProperties": False, "required": ["accord", "score", "critique"],
                "properties": {"accord": {"type": "boolean"}, "score": {"type": "number"},
                               "critique": {"type": "string"}}}


def _appeler(modele, consigne, message, schema, effort):
    client = anthropic.Anthropic()
    reponse = client.beta.messages.create(
        model=modele, max_tokens=16000, system=consigne, messages=[{"role": "user", "content": message}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    consommation.enregistrer(reponse.model if reponse.model in config.MODELES else modele, reponse.usage)
    prix = config.MODELES.get(reponse.model, config.MODELES[modele])["prix"]
    u = reponse.usage
    cout = ((u.input_tokens or 0) * prix[0] + (u.output_tokens or 0) * prix[1]
            + (getattr(u, "cache_read_input_tokens", 0) or 0) * prix[2]) / 1e6
    with _verrou:
        etat = charger()
        etat["appels"]["cout"] = round(etat["appels"]["cout"] + cout, 4)
    if reponse.stop_reason == "refusal":
        raise RuntimeError("l'IA a refusé de répondre")
    texte = next(b.text for b in reponse.content if getattr(b, "type", "") == "text")
    return json.loads(texte), reponse.model


def _tableau(pieces):
    lignes = []
    for a in pieces:
        s = a["signaux"]
        lignes.append(f"- {a['symbole']} prix {a['prix']:.6g} | flux {s['flux']:+.2f} vol {s['volatilite']:+.2f} "
                      f"carnet {s['carnet']:+.2f} baleines {s['baleines']:+.2f} financement {s['financement']:+.2f} "
                      f"(taux réel {a.get('details', {}).get('financement', '?')}) | "
                      f"P(long)={a['p_long']:.2f} | Monte-Carlo ({a['sens']}) : {a['mc']['p']:.0%} de toucher "
                      f"+{a['mc']['tp']:.2%} avant -{a['mc']['sl']:.2%}, Kelly {a['mc']['kelly']:+.3f}")
    return "\n".join(lignes)


def _contexte(etat, pieces):
    r = etat["reglages"]
    pos = "\n".join(f"- {p['symbole']} {p['sens']} {p['levier']}x entrée {p['entree']:.6g}, actuel {p.get('prix', 0):.6g}, "
                    f"résultat {_pnl(p, p.get('prix', p['entree'])):+.2f} $" for p in etat["positions"]) or "aucune"
    derniers = etat["fills"][-10:]
    histo = "\n".join(f"- {f['symbole']} {f['sens']} {f['levier']}x : {f['motif']}, {f['gain']:+.2f} $" for f in derniers) or "aucune"
    gagnes = sum(f["gain"] > 0 for f in etat["fills"])
    return _esp(f"Date : {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}. Compte simulé : {valeur(etat):,.2f} $ "
            f"(départ {r['capital_depart']:,.0f} $), {len(etat['fills'])} opérations closes dont {gagnes} gagnantes.\n"
            f"Règles : levier 1 à {r['levier_max']}, au plus {r['positions_max']} positions, une seule par pièce.\n"
            f"Positions ouvertes :\n{pos}\nDernières opérations :\n{histo}\n\n"
            f"Les 12 pièces. Chaque signal est déjà orienté entre -1 (pousse à la baisse) et +1 (pousse à la hausse) ; "
            f"le signal financement est à contre-courant : positif quand le taux réel est négatif (trop de vendeurs à "
            f"découvert), négatif quand le taux réel est élevé (trop d'acheteurs).\n{_tableau(pieces)}")


CONSIGNE_DECIDEUR = (
    "Tu es le décideur d'un desk de trading crypto en simulation (argent fictif, prix réels). Un moteur calcule 5 "
    "signaux par pièce (flux d'ordres, volatilité/tendance, carnet d'ordres, baleines, taux de financement à "
    "contre-courant), les résume en P(long), puis 80 tirages de Monte-Carlo estiment les chances de toucher l'objectif "
    "avant le stop, et Kelly la mise. Choisis au plus UNE opération : la meilleure, ou « attendre » si rien n'est "
    "assez net — attendre est souvent la bonne réponse. N'ouvre jamais une pièce déjà en position. Propose objectif "
    "(tp_pct) et stop (sl_pct) en pourcentage du prix, en partant de ceux du moteur ; un levier modeste sauf "
    "conviction forte ; confiance entre 0 et 1. Écris « raison » en français, en 2 phrases simples qu'un débutant "
    "comprend. Un second modèle vérifiera ta décision avant tout ordre.")
CONSIGNE_VERIF = (
    "Tu es le vérificateur d'un desk de trading crypto en simulation. Un premier modèle propose une opération ; ton "
    "rôle est de la contre-vérifier avec les mêmes données : signaux cohérents entre eux ? Monte-Carlo et Kelly "
    "favorables ? levier, objectif et stop raisonnables vu la volatilité ? Donne un score entre 0 (à rejeter) et 1 "
    "(parfaitement justifiée), accord = true seulement si tu laisserais passer l'ordre, et une critique en français, "
    "1 ou 2 phrases simples.")


def _compter_appel(etat):
    jour = date.today().isoformat()
    if etat["appels"]["jour"] != jour:
        etat["appels"] = {"jour": jour, "n": 0, "cout": 0.0}
    etat["appels"]["n"] += 1


def decider(force=False):
    """Un tour complet : analyse des 12 pièces, puis (si un candidat est assez net) Fable décide et Opus vérifie."""
    with _verrou:
        if _analyse["en_cours"]:
            return {"ok": False, "message": "Une analyse est déjà en cours."}
        _analyse["en_cours"] = True
    try:
        pieces = []
        for sym in PIECES:
            try:
                pieces.append(analyser_piece(sym))
            except Exception as e:
                _tracer("coeur", f"{sym} : données indisponibles ({e})")
        if not pieces:
            return {"ok": False, "message": "Binance est injoignable."}
        with _verrou:
            etat = charger()
            for a in pieces:
                etat["pieces"].setdefault(a["symbole"], {}).update(a)
            ouvertes = {p["symbole"] for p in etat["positions"]}
            candidats = sorted((a for a in pieces if a["symbole"] not in ouvertes),
                               key=lambda a: abs(a["p_long"] - 0.5) + max(0, a["mc"]["kelly"]), reverse=True)
            meilleur = candidats[0] if candidats else pieces[0]
            etat["focus"] = meilleur["symbole"]
            etat["derniere_analyse"] = time.time()
            p = sum(a["p_long"] for a in pieces) / len(pieces)
            etat["etat_global"] = {"alpha": round(math.sqrt(p), 3), "beta": round(math.sqrt(1 - p), 3), "p_long": round(p, 3)}
            _tracer("coeur", f"état {meilleur['symbole'].replace('USDT', '')} : {meilleur['alpha']:.2f}|L⟩ + "
                             f"{meilleur['beta']:.2f}|S⟩ · Monte-Carlo {meilleur['mc']['p']:.0%} · Kelly {meilleur['mc']['kelly']:+.3f}")
            r = etat["reglages"]
            _compter_appel(etat); etat["appels"]["n"] -= 1          # remet le compteur du jour à zéro si besoin
            assez_net = any(abs(a["p_long"] - 0.5) >= 0.08 and a["mc"]["kelly"] > 0 for a in candidats)
            if not force:
                if len(etat["positions"]) >= r["positions_max"]:
                    return {"ok": True, "message": "Nombre maximal de positions atteint."}
                if not assez_net:
                    return {"ok": True, "message": "Rien d'assez net : on attend."}
                if etat["appels"]["n"] >= r["appels_max_jour"]:
                    return {"ok": True, "message": "Quota de décisions du jour atteint."}
                if time.time() - etat["derniere_decision"] < r["pause_min"] * 60:
                    return {"ok": True, "message": "Pause entre deux décisions."}
            _compter_appel(etat)
            etat["derniere_decision"] = time.time()
            contexte = _contexte(etat, pieces)
            _sauver()
        _tracer("fable", "analyse les 12 pièces…")
        decision, modele_d = _appeler(DECIDEUR, CONSIGNE_DECIDEUR, contexte, SCHEMA_DECISION, "medium")
        nom_d = config.MODELES.get(modele_d, {}).get("nom", modele_d)
        if decision["action"] != "ouvrir":
            _tracer("fable", f"attendre — {decision['raison']}")
            with _verrou:
                _sauver()
            return {"ok": True, "decision": decision}
        sym = decision["symbole"].upper().replace("/", "")
        sym = sym if sym.endswith("USDT") else sym + "USDT"
        analyse = next((a for a in pieces if a["symbole"] == sym), None)
        if analyse is None:
            _tracer("fable", f"pièce inconnue proposée : {decision['symbole']}")
            return {"ok": False}
        with _verrou:
            r = charger()["reglages"]
            if any(p["symbole"] == sym for p in _etat["positions"]) or len(_etat["positions"]) >= r["positions_max"]:
                _tracer("coeur", f"refusé : {sym} déjà en position ou trop de positions")
                return {"ok": False}
        decision["levier"] = int(_borne(decision["levier"], 1, r["levier_max"]))
        decision["tp_pct"] = _borne(float(decision["tp_pct"]), 0.2, 30)
        decision["sl_pct"] = _borne(float(decision["sl_pct"]), 0.2, min(15, 80 / decision["levier"]))
        _tracer("fable", f"signal {decision['sens']} {sym.replace('USDT', '')} {decision['levier']}x "
                         f"(confiance {decision['confiance']:.2f}{'' if modele_d == DECIDEUR else ', via ' + nom_d}) — {decision['raison']}")
        mc = monte_carlo(bougies(sym, "5m", 288), decision["sens"],
                         analyse["p_long"] if decision["sens"] == "long" else 1 - analyse["p_long"],
                         _sigma(analyse), decision["tp_pct"] / 100, decision["sl_pct"] / 100)
        message = (contexte + f"\n\nPROPOSITION DU DÉCIDEUR : {decision['sens']} {sym}, levier {decision['levier']}, "
                   f"objectif +{decision['tp_pct']:.2f} %, stop -{decision['sl_pct']:.2f} %, confiance "
                   f"{decision['confiance']:.2f}. Raison : {decision['raison']}\nMonte-Carlo recalculé pour ces niveaux : "
                   f"{mc['p']:.0%} de réussite, gain/perte {mc['b']}, Kelly {mc['kelly']:+.3f}.")
        _tracer("opus", "contre-vérifie la décision…")
        verif, _ = _appeler(VERIFICATEUR, CONSIGNE_VERIF, message, SCHEMA_VERIF, "medium")
        verif["score"] = round(_borne(float(verif["score"]), 0, 1), 2)
        _tracer("opus", f"score {verif['score']:.2f} — {verif['critique']}")
        with _verrou:
            etat = charger()
            r = etat["reglages"]
            if not verif["accord"] or verif["score"] < r["seuil_verif"]:
                _tracer("coeur", f"pas d'accord (score {verif['score']:.2f} < {r['seuil_verif']}) : aucun ordre")
                _sauver()
                return {"ok": True, "decision": decision, "verif": verif, "ordre": None}
            if mc["p"] < r["seuil_mc"] or mc["kelly"] <= 0:
                _tracer("coeur", f"Monte-Carlo défavorable ({mc['p']:.0%}, Kelly {mc['kelly']:+.3f}) : aucun ordre")
                _sauver()
                return {"ok": True, "decision": decision, "verif": verif, "ordre": None}
            analyse = dict(analyse, mc=mc)
            mise = valeur(etat) * min(r["mise_max"], r["kelly_fraction"] * mc["kelly"])
            _tracer("coeur", _esp(f"état effondré → {decision['sens']} {sym.replace('USDT', '')} {decision['levier']}x, "
                                  f"Kelly {mc['kelly']:.3f} × {r['kelly_fraction']} → marge {mise:,.0f} $"))
            pos = _ouvrir(analyse, decision, verif, mise)
            _sauver()
            return {"ok": True, "decision": decision, "verif": verif, "ordre": pos}
    except Exception as e:
        _tracer("coeur", f"erreur : {e}")
        with _verrou:
            _sauver()
        return {"ok": False, "message": str(e)}
    finally:
        _analyse["en_cours"] = False


def _sigma(analyse):
    m = analyse["mini"]
    r = [math.log(m[i] / m[i - 1]) for i in range(1, len(m)) if m[i - 1]]
    return (sum(x * x for x in r) / max(1, len(r))) ** 0.5 or 1e-4


# ---------------------------------------------------------------- pour l'interface ------------------------

def vue():
    with _verrou:
        etat = charger()
        r = etat["reglages"]
        fills = etat["fills"]
        gagnes = sum(f["gain"] > 0 for f in fills)
        v = valeur(etat)
        ouvert = sum(_pnl(p, p.get("prix", p["entree"])) for p in etat["positions"])
        jour = date.today().isoformat()
        appels = etat["appels"] if etat["appels"]["jour"] == jour else {"jour": jour, "n": 0, "cout": 0.0}
        pieces = []
        for sym in PIECES:
            d = etat["pieces"].get(sym, {})
            pieces.append({k: d.get(k) for k in ("symbole", "prix", "var24", "signaux", "details", "p_long", "alpha",
                                                 "beta", "sens", "p_dir", "mc", "t", "mini")} | {"symbole": sym})
        return {"reglages": r, "modeles": {"decideur": {"id": DECIDEUR, "nom": config.MODELES[DECIDEUR]["nom"],
                                                        "prix": config.MODELES[DECIDEUR]["prix"]},
                                           "verificateur": {"id": VERIFICATEUR, "nom": config.MODELES[VERIFICATEUR]["nom"],
                                                            "prix": config.MODELES[VERIFICATEUR]["prix"]}},
                "compte": {"valeur": round(v, 2), "depart": r["capital_depart"], "cash": round(etat["cash"], 2),
                           "ouvert": round(ouvert, 2), "operations": len(fills), "gagnes": gagnes,
                           "perdus": len(fills) - gagnes, "reussite": round(gagnes / len(fills), 3) if fills else None,
                           "pire_recul": round(etat["pire_recul"], 2), "sommet": round(etat["sommet"], 2)},
                "courbe": etat["courbe"][-1500:], "pieces": pieces, "focus": etat["focus"],
                "positions": etat["positions"], "fills": fills[-30:][::-1], "trace": etat["trace"][-40:],
                "etat_global": etat["etat_global"], "en_cours": _analyse["en_cours"],
                "derniere_analyse": etat["derniere_analyse"], "derniere_decision": etat["derniere_decision"],
                "appels": appels, "signaux": SIGNAUX, "poids": POIDS, "tirages": NB_TIRAGES}


def modifier_reglages(d):
    with _verrou:
        r = charger()["reglages"]
        for k, v in d.items():
            if k == "actif":
                r["actif"] = bool(v)
                _tracer("coeur", "desk démarré" if v else "desk en pause")
            elif k in BORNES:
                a, b = BORNES[k]
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    continue
                r[k] = int(_borne(v, a, b)) if isinstance(REGLAGES[k], int) else _borne(v, a, b)
        _sauver()
        return r


def remettre_a_zero(capital=None):
    global _etat
    with _verrou:
        ancien = charger()["reglages"]
        _etat = _neuf(capital or ancien["capital_depart"])
        _etat["reglages"].update({k: v for k, v in ancien.items() if k != "capital_depart"}, actif=False)
        _tracer("coeur", _esp(f"compte remis à zéro : {_etat['cash']:,.0f} $"))
        _sauver()


def fermer_position(ident):
    with _verrou:
        etat = charger()
        pos = next((p for p in etat["positions"] if p["id"] == ident), None)
        if not pos:
            return None
        fill = _fermer(pos, pos.get("prix", pos["entree"]), "MANUEL")
        _sauver()
        return fill


def lancer_analyse(force=True):
    if _analyse["en_cours"]:
        return False
    threading.Thread(target=decider, kwargs={"force": force}, daemon=True).start()
    return True


def boucle():
    """Fil de fond : prix et positions toutes les 15 s ; analyse des 12 pièces toutes les 2 min quand le desk tourne
    (les signaux seuls ne coûtent rien ; les IA ne sont appelées que si un candidat est assez net)."""
    dernier_scan = 0
    while True:
        try:
            suivre_positions()
            r = charger()["reglages"]
            if r["actif"] and time.time() - dernier_scan > 120 and not _analyse["en_cours"]:
                dernier_scan = time.time()
                threading.Thread(target=decider, daemon=True).start()
            elif not r["actif"] and time.time() - charger()["derniere_analyse"] > 600 and not _analyse["en_cours"]:
                threading.Thread(target=_analyser_sans_ia, daemon=True).start()   # l'écran reste vivant, gratuitement
        except Exception as e:
            _tracer("coeur", f"suivi : {e}")
        time.sleep(15)


def _analyser_sans_ia():
    if _analyse["en_cours"]:
        return
    _analyse["en_cours"] = True
    try:
        for sym in PIECES:
            try:
                a = analyser_piece(sym)
                with _verrou:
                    charger()["pieces"].setdefault(sym, {}).update(a)
            except Exception:
                pass
        with _verrou:
            etat = charger()
            etat["derniere_analyse"] = time.time()
            ps = [etat["pieces"][s]["p_long"] for s in PIECES if "p_long" in etat["pieces"].get(s, {})]
            if ps:
                p = sum(ps) / len(ps)
                etat["etat_global"] = {"alpha": round(math.sqrt(p), 3), "beta": round(math.sqrt(1 - p), 3), "p_long": round(p, 3)}
                meilleur = max((etat["pieces"][s] for s in PIECES if "p_long" in etat["pieces"].get(s, {})),
                               key=lambda a: abs(a["p_long"] - 0.5) + max(0, a["mc"]["kelly"]))
                etat["focus"] = meilleur["symbole"]
            _sauver()
    finally:
        _analyse["en_cours"] = False
