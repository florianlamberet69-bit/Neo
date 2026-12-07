"""Entraîner les agents sur l'historique, puis lire le marché d'aujourd'hui avec ce qu'ils ont appris.

Entraînement honnête (« walk-forward ») : chaque agent cherche ses réglages sur les 70 % les plus anciens de
l'historique, puis on le juge sur les 30 % qu'il n'a jamais vus. Les poids de Néo Trader IA (algorithme Hedge)
sont appris sur la même partie d'entraînement, et la stratégie complète est rejouée sur la validation, frais
compris, face à « acheter et garder ».
"""
import math
import time

from neo.trading import agents as ag
from neo.trading import indicateurs as ind
from neo.trading import marche
from neo.trading.indicateurs import nan

ECHAUFFEMENT = 210                 # bougies nécessaires aux indicateurs les plus lents (EMA 200, turbulence)
PART_ENTRAINEMENT = 0.7
FENETRE_LIVE = 300                 # les poids continuent d'apprendre sur les 300 dernières bougies


def conviction(score):
    """Du score de consensus (-1…1) à l'exposition voulue (0…1, long seulement)."""
    return max(0.0, min(1.0, (score - 0.05) / 0.35))


def decision(score):
    if score >= 0.4:
        return "ACHAT FORT"
    if score >= 0.12:
        return "ACHAT"
    if score <= -0.25:
        return "VENTE"
    if score <= -0.08:
        return "ALLÉGER"
    return "CONSERVER"


def _signaux(b, parametres, cache):
    return {n: ag.AGENTS[n]["fonction"](b, parametres.get(n) or {}, cache) for n in ag.ORDRE}


def simuler(signaux, poids, risque, r, debut, fin, stop_suiveur=0.08):
    """Rejoue la décision de Néo Trader IA bougie après bougie (long seulement, frais compris), avec le stop suiveur
    de LEAN (TrailingStopRiskManagementModel) : une position qui perd plus de 8 % depuis son plus haut est coupée."""
    valeur, expo, sommet_pos, courbe, trades = 1.0, 0.0, None, [], 0
    for i in range(debut, fin - 1):
        score = sum(poids[n] * signaux[n][i] for n in poids)
        cible = conviction(score) * risque[i]
        if expo > 0 and sommet_pos is not None and valeur < sommet_pos * (1 - stop_suiveur * expo):
            cible = 0.0                                           # stop suiveur
        if abs(cible - expo) > 0.05:
            valeur *= 1 - ag.FRAIS * abs(cible - expo)
            trades += 1
            expo = cible
        if expo > 0:
            sommet_pos = valeur if sommet_pos is None else max(sommet_pos, valeur)
        else:
            sommet_pos = None
        valeur *= 1 + expo * r[i + 1]
        courbe.append(round(valeur, 5))
    return courbe, trades


def statistiques(courbe, par_an):
    if len(courbe) < 2:
        return {"rendement": 0.0, "drawdown": 0.0, "sharpe": 0.0}
    r = [courbe[i] / courbe[i - 1] - 1 for i in range(1, len(courbe))]
    m = sum(r) / len(r)
    et = math.sqrt(sum((x - m) ** 2 for x in r) / len(r)) or 1e-9
    sommet, pire = courbe[0], 0.0
    for v in courbe:
        sommet = max(sommet, v)
        pire = min(pire, v / sommet - 1)
    return {"rendement": round(courbe[-1] / courbe[0] - 1, 4), "drawdown": round(pire, 4),
            "sharpe": round(m / et * math.sqrt(par_an), 2)}


def entrainer(symbole, intervalle, progression=lambda texte, part: None):
    progression("Lecture de l'historique", 0.02)
    b = marche.bougies(symbole, intervalle, 1000)
    n = len(b["c"])
    if n < ECHAUFFEMENT + 150:
        raise marche.ErreurMarche(f"historique trop court pour s'entraîner ({n} bougies)")
    debut, coupe = ECHAUFFEMENT, ECHAUFFEMENT + int(PART_ENTRAINEMENT * (n - ECHAUFFEMENT))
    r = ind.rendements(b["c"])
    cache, parametres, stats = {}, {}, {}
    for k, nom in enumerate(ag.ORDRE):
        a = ag.AGENTS[nom]
        progression(f"Entraînement : {a['nom']}", 0.05 + 0.7 * k / len(ag.ORDRE))
        if nom == "apprenti":
            appris = ag.entrainer_apprenti(b, cache, debut, coupe)
            parametres[nom] = {"poids": appris["poids"], "seuil_turbulence": appris["seuil_turbulence"]}
            essais = [{"parametres": "politique linéaire, 9 entrées", "courbe": appris["courbe"]}]
        else:
            essais = []
            for p in a["grille"]:
                s = a["fonction"](b, p, cache)
                essais.append({"parametres": p, "mesure": ag.mesurer(s, r, debut, coupe)})
            meilleur = max(essais, key=lambda e: e["mesure"]["sharpe"])
            parametres[nom] = meilleur["parametres"]
        signal = a["fonction"](b, parametres[nom], cache)
        stats[nom] = {"entrainement": ag.mesurer(signal, r, debut, coupe),
                      "validation": ag.mesurer(signal, r, coupe, n),
                      "essais": len(essais), "courbe_apprentissage": essais[0].get("courbe") if nom == "apprenti" else None}
    progression("Néo Trader IA apprend à pondérer les agents", 0.8)
    signaux = _signaux(b, parametres, cache)
    poids = ag.poids_hedge(signaux, r, debut, coupe)
    risque, seuil = ag.facteur_risque(b, cache, parametres["apprenti"]["seuil_turbulence"])
    progression("Validation sur des données jamais vues", 0.9)
    courbe, trades = simuler(signaux, poids, risque, r, coupe, n)
    garder = [round(b["c"][i] / b["c"][coupe], 5) for i in range(coupe + 1, n)]
    par_an = 365 * 86400 / marche.SECONDES[intervalle] if marche.est_crypto(symbole) else 252 * (
        1 if intervalle == "1d" else 6.5 * 3600 / marche.SECONDES[intervalle])
    progression("Terminé", 1.0)
    return {
        "symbole": symbole, "intervalle": intervalle, "date": time.time(), "bougies": n,
        "periode": {"debut": b["t"][debut], "coupe": b["t"][coupe], "fin": b["t"][-1]},
        "parametres": parametres, "stats": stats, "poids": poids, "seuil_turbulence": seuil,
        "validation": {"temps": b["t"][coupe + 1:n], "neo": courbe, "garder": garder, "trades": trades,
                       "neo_stats": statistiques(courbe, par_an), "garder_stats": statistiques(garder, par_an)},
    }


def analyser(symbole, intervalle, modele, nombre_affiche=240):
    """Ce que disent les agents maintenant, avec des poids qui continuent d'apprendre (Hedge sur les dernières
    bougies, mélangé à moitié avec les poids de l'entraînement)."""
    b = marche.bougies(symbole, intervalle, 1000)
    n = len(b["c"])
    cache = {}
    parametres = modele["parametres"]
    signaux = _signaux(b, parametres, cache)
    r = ind.rendements(b["c"])
    recents = ag.poids_hedge(signaux, r, max(ECHAUFFEMENT, n - FENETRE_LIVE), n)
    poids = {k: round(0.5 * modele["poids"][k] + 0.5 * recents[k], 4) for k in ag.ORDRE}
    risque, _ = ag.facteur_risque(b, cache, modele.get("seuil_turbulence"))
    i = n - 1
    score = sum(poids[k] * signaux[k][i] for k in ag.ORDRE)
    rapide = ind.ema(b["c"], 20)
    lente = ind.ema(b["c"], 50)
    milieu, haut, bas, _ = ind.bollinger(b["c"])
    rsi = ind.rsi(b["c"])
    atr = cache.get("atr") or ind.atr(b["h"], b["l"], b["c"])
    adx = cache.get("adx") or ind.adx(b["h"], b["l"], b["c"])[0]
    turb = cache.get("turb") or ind.turbulence(b["c"], min(250, n // 3))
    pas_par_jour = max(1, round(86400 / marche.SECONDES[intervalle]))
    debut = max(0, n - nombre_affiche)
    arrondi = lambda liste: [None if nan(x) else round(x, 6) for x in liste[debut:]]
    historique_score = [round(sum(poids[k] * signaux[k][j] for k in ag.ORDRE), 4) for j in range(debut, n)]
    return {
        "symbole": symbole, "intervalle": intervalle, "type": marche.type_actif(symbole), "date": time.time(),
        "prix": b["c"][-1], "variation_24h": round(b["c"][-1] / b["c"][max(0, n - 1 - pas_par_jour)] - 1, 4),
        "agents": [{"id": k, "nom": ag.AGENTS[k]["nom"], "icone": ag.AGENTS[k]["icone"], "source": ag.AGENTS[k]["source"],
                    "role": ag.AGENTS[k]["role"], "signal": round(signaux[k][i], 3), "poids": poids[k],
                    "historique": [round(x, 3) for x in signaux[k][debut:]],
                    "validation": modele["stats"][k]["validation"]} for k in ag.ORDRE],
        "risque": {"facteur": risque[i], "atr_pct": round(atr[i] / b["c"][i], 4) if not nan(atr[i]) else None,
                   "turbulence": round(turb[i], 2), "seuil_turbulence": modele.get("seuil_turbulence"),
                   "historique": risque[debut:]},
        "score": round(score, 4), "conviction": round(conviction(score) * risque[i], 3), "decision": decision(score),
        "indicateurs": {"rsi": round(rsi[i], 1) if not nan(rsi[i]) else None, "adx": round(adx[i], 1) if not nan(adx[i]) else None,
                        "ema20": round(rapide[i], 6), "ema50": round(lente[i], 6),
                        "boll_bas": None if nan(bas[i]) else round(bas[i], 6), "boll_haut": None if nan(haut[i]) else round(haut[i], 6)},
        "graphique": {"t": b["t"][debut:], "o": b["o"][debut:], "h": b["h"][debut:], "l": b["l"][debut:], "c": b["c"][debut:],
                      "v": b["v"][debut:], "ema20": arrondi(rapide), "ema50": arrondi(lente),
                      "boll_haut": arrondi(haut), "boll_bas": arrondi(bas), "score": historique_score},
    }


def rapport_technique(a):
    """Le « Market Report » de TradingAgents, écrit à partir des chiffres (pas besoin d'IA pour ça)."""
    g = a["indicateurs"]
    lignes = [f"Actif : {a['symbole']} ({a['type']}), bougies de {a['intervalle']}. Prix : {a['prix']:.6g} "
              f"({a['variation_24h']:+.2%} sur 24 h).",
              f"EMA20 = {g['ema20']}, EMA50 = {g['ema50']}, Bollinger [{g['boll_bas']} ; {g['boll_haut']}], "
              f"RSI14 = {g['rsi']}, ADX14 = {g['adx']}, "
              f"ATR = {(a['risque']['atr_pct'] or 0):.2%} du prix, turbulence = {a['risque']['turbulence']} "
              f"(seuil {a['risque']['seuil_turbulence']}).",
              "Signaux des agents quantitatifs (-1 vente … +1 achat), poids appris, et résultat en validation :"]
    for x in a["agents"]:
        v = x["validation"]
        lignes.append(f"- {x['nom']} ({x['source']}) : {x['signal']:+.2f}, poids {x['poids']:.0%}, "
                      f"réussite {v['reussite']:.0%}, Sharpe {v['sharpe']}")
    lignes.append(f"Consensus pondéré : {a['score']:+.3f} → {a['decision']} ; facteur de risque {a['risque']['facteur']}.")
    return "\n".join(lignes)
