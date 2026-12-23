"""Prévisions à plusieurs mois (1, 3 et 6 mois) — onglet ⑥ Long terme du Desk.

Une fois par semaine (et à la demande) :
  1. Sonnet cherche sur le web ce qui peut compter dans les prochains mois (calendrier des banques centrales,
     résultats, déblocages de jetons, régulation, cycles…), une recherche par famille d'actifs ;
  2. Fable prévoit, pour chaque actif, la probabilité d'être plus haut à 1, 3 et 6 mois et une fourchette
     (10 % de chances de finir plus bas / médiane / 10 % de chances de finir plus haut), à partir de chiffres
     calculés ici (variations, agitation, moyennes 50/200 jours, recul depuis le plus haut, tendance 30 jours).

Chaque prévision est NOTÉE à son échéance : score de Brier (0 = parfait, 0,25 = pile ou face) et fourchette tenue
ou non (elle devrait l'être 8 fois sur 10). Elle est comparée à deux références sans IA : pile ou face, et la règle
« la tendance des 30 derniers jours continue » (55 % dans son sens).

MODE OBSERVATION : les desks ne lisent un horizon qu'une fois qu'il est PROUVÉ — au moins PREUVE_MIN prévisions
échues, et un score meilleur que les deux références. Les prévisions à plusieurs mois sont les plus difficiles à
réussir : on ne leur fait confiance que sur pièces. Réglage « dans_decisions » : auto (défaut) / toujours / jamais.
"""
import json
import math
import statistics
import threading
import time

import anthropic

from neo import config, consommation
from neo.trading import desk, marche

FICHIER = config.DOSSIER_DATA / "previsions.json"
PREVISIONNISTE = desk.DECIDEUR                     # Fable 5.2
DOCUMENTALISTE = desk.DOCUMENTALISTE               # Sonnet 5.5, avec la recherche web
HORIZONS = {"1m": 30, "3m": 91, "6m": 182}         # en jours de calendrier
NOMS_H = {"1m": "1 mois", "3m": "3 mois", "6m": "6 mois"}
PREUVE_MIN = 20                                    # prévisions échues avant de juger un horizon
P_TENDANCE = 0.55                                  # la référence « la tendance 30 j continue »
TOUS_LES = 7 * 86400                               # une série par semaine…
HEURE_MIN = 2                                      # … après 2 h UTC
SERIES_MAX = 60
NOTES_MAX = 4000
REGLAGES = {"actif": True, "dans_decisions": "auto"}

_verrou = threading.RLock()
_etat = None
_en_cours = {"prevoir": False, "noter": False, "etape": ""}


# ---------------------------------------------------------------- état ---------------------------------------

def charger():
    global _etat
    with _verrou:
        if _etat is None:
            try:
                _etat = json.loads(FICHIER.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                _etat = {}
            _etat.setdefault("series", [])
            _etat.setdefault("notes", [])
            _etat.setdefault("note_jour", "")
            _etat["reglages"] = {**REGLAGES, **(_etat.get("reglages") or {})}
        return _etat


def _sauver():
    with _verrou:
        provisoire = FICHIER.with_suffix(".tmp")
        provisoire.write_text(json.dumps(_etat, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        provisoire.replace(FICHIER)


def univers():
    return [("crypto", s) for s in desk.CRYPTOS] + [("bourse", s) for s in desk.liste_actions()]


# ---------------------------------------------------------------- chiffres (gratuits) ------------------------

def _a_date(t, c, quand):
    """Clôture de la dernière bougie journalière commencée avant « quand »."""
    i = None
    for k, x in enumerate(t):
        if x > quand:
            break
        i = k
    return c[i] if i is not None else None


def chiffres(sym):
    b = marche.bougies(sym, "1d", 400)
    t, c = b["t"], b["c"]
    prix, maintenant = c[-1], t[-1]
    var = lambda j: (prix / x - 1) if (x := _a_date(t, c, maintenant - j * 86400)) else None
    r = [math.log(c[i] / c[i - 1]) for i in range(max(1, len(c) - 60), len(c))]
    par_an = 365 if desk.classe(sym) == "crypto" else 252
    moy = lambda n: sum(c[-n:]) / n if len(c) >= n else None
    m50, m200 = moy(50), moy(200)
    haut = max(c[-min(len(c), 260 if par_an == 252 else 365):])
    t30 = _a_date(t, c, maintenant - 30 * 86400)
    return {"prix": prix, "m1": var(30), "m3": var(91), "m6": var(182), "a1": var(365),
            "vol": statistics.pstdev(r) * math.sqrt(par_an) if len(r) > 5 else None,
            "m50": prix / m50 - 1 if m50 else None, "m200": prix / m200 - 1 if m200 else None,
            "recul": prix / haut - 1, "tendance30": math.log(prix / t30) if t30 else None}


def _pc(x, dec=0):
    return "?" if x is None else f"{x * 100:+.{dec}f} %"


def _ligne(sym, ch):
    nom = desk.court(sym) if desk.classe(sym) == "crypto" else f"{sym} ({desk.extras.nom(sym)})"
    return (f"- {sym} — {nom} : prix {ch['prix']:.6g} ; 1 mois {_pc(ch['m1'])}, 3 mois {_pc(ch['m3'])}, 6 mois "
            f"{_pc(ch['m6'])}, 1 an {_pc(ch['a1'])} ; agitation {(ch['vol'] or 0) * 100:.0f} %/an ; face aux moyennes 50 j "
            f"{_pc(ch['m50'])} et 200 j {_pc(ch['m200'])} ; {_pc(ch['recul'])} depuis le plus haut d'un an ; tendance "
            f"30 j {_pc(math.expm1(ch['tendance30']) if ch['tendance30'] is not None else None)}")


# ---------------------------------------------------------------- les IA ------------------------------------

SCHEMA_CONTEXTE = {"type": "object", "additionalProperties": False, "required": ["general", "actifs"],
                   "properties": {"general": {"type": "string"}, "actifs": {"type": "array", "items": {
                       "type": "object", "additionalProperties": False, "required": ["symbole", "faits"],
                       "properties": {"symbole": {"type": "string"}, "faits": {"type": "string"}}}}}}
CONSIGNE_CONTEXTE = (
    "Tu es le documentaliste d'un desk qui fait des prévisions à 1, 3 et 6 mois. Utilise OBLIGATOIREMENT l'outil "
    "web_search ; ne réponds jamais de mémoire. Dans « general » : le calendrier des 6 prochains mois qui peut faire "
    "bouger toute la famille d'actifs (réunions et orientation de la Fed et de la BCE, inflation, élections, régulation, "
    "flux des ETF pour les cryptos, saison des résultats…) et le régime actuel (appétit pour le risque, taux, dollar). "
    "Puis, pour les actifs les plus importants de la liste (pas forcément tous), les faits datés qui comptent à "
    "plusieurs mois : prochains résultats et attentes, déblocages de jetons, mises à jour de réseau, procès, produits, "
    "offre et demande pour les matières premières. Factuel, daté, en français, 2 phrases par actif au plus. Ne rapporte "
    "AUCUN cours ni variation (le desk a déjà les prix). N'invente rien. Recopie le symbole exact.")

_H = {"type": "object", "additionalProperties": False, "required": ["p_hausse", "bas", "mediane", "haut"],
      "properties": {"p_hausse": {"type": "number"}, "bas": {"type": "number"}, "mediane": {"type": "number"},
                     "haut": {"type": "number"}}}
SCHEMA_PREVISIONS = {
    "type": "object", "additionalProperties": False, "required": ["regime", "actifs"],
    "properties": {
        "regime": {"type": "object", "additionalProperties": False, "required": ["etat", "texte"],
                   "properties": {"etat": {"type": "string", "enum": ["haussier", "baissier", "sans direction"]},
                                  "texte": {"type": "string"}}},
        "actifs": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["symbole", "1m", "3m", "6m", "scenario", "catalyseurs", "risque"],
            "properties": {"symbole": {"type": "string"}, "1m": _H, "3m": _H, "6m": _H, "scenario": {"type": "string"},
                           "catalyseurs": {"type": "string"}, "risque": {"type": "string"}}}}}}
CONSIGNE_PREVISIONS = (
    "Tu es le prévisionniste d'un desk de trading. Pour CHAQUE actif de la liste, prévois l'horizon 1 mois, 3 mois et "
    "6 mois : p_hausse = probabilité que le prix soit PLUS HAUT qu'aujourd'hui à l'échéance (entre 0 et 1) ; bas, "
    "mediane, haut = variations en % du prix actuel (ex. -12.5) telles qu'il y ait 10 % de chances de finir sous "
    "« bas », 50 % sous « mediane », 90 % sous « haut ».\n\n"
    "Tes prévisions seront NOTÉES à l'échéance (score de Brier, fourchette tenue ou non) et comparées à pile ou face et "
    "à la règle « la tendance des 30 derniers jours continue ». Les desks ne s'en serviront que si tu bats ces deux "
    "références. Donc :\n"
    "1. Pars du TAUX DE BASE : une action ou un indice finit plus haut à 1 mois environ 55 % du temps, une crypto "
    "environ 50 % ; une probabilité au-delà de 0,65 ou en deçà de 0,35 demande une raison très forte et datée.\n"
    "2. La fourchette suit l'agitation : écart type ≈ agitation annuelle × √(jours/365). Une fourchette 10-90 % vaut "
    "environ ±1,28 écart type autour de la médiane ; plus large si un événement majeur tombe avant l'échéance. Ne la "
    "resserre pas pour paraître sûr de toi : elle doit être tenue 8 fois sur 10.\n"
    "3. Ce qui compte à plusieurs mois : le momentum sur 3 à 12 mois (il a tendance à continuer), la position face à la "
    "moyenne 200 jours, le régime (taux, dollar, appétit pour le risque), les événements datés du contexte. À 1 mois, "
    "un mouvement très violent a tendance à se calmer.\n"
    "4. Reste cohérent : p_hausse > 0,5 ⇔ médiane > 0 ; bas < médiane < haut ; la fourchette s'élargit avec l'horizon.\n"
    "5. scenario = 1 ou 2 phrases simples qu'un débutant comprend (le plus probable et pourquoi) ; catalyseurs = les "
    "événements datés qui peuvent le faire bouger ; risque = ce qui ferait échouer ta prévision.\n"
    "Dans « regime » : l'état général de la famille d'actifs pour les mois à venir, et 2 phrases d'explication. "
    "N'utilise que les chiffres et faits fournis. Recopie le symbole exact. Réponds en français.")


def _cout(modele, u):
    return desk._cout(modele, u)


def _contexte_web(famille, syms):
    client = anthropic.Anthropic(timeout=300)
    noms = "\n".join(f"- {s} ({desk.court(s) if desk.classe(s) == 'crypto' else desk.extras.nom(s)})" for s in syms)
    message = [{"role": "user", "content": f"Date : {time.strftime('%Y-%m-%d', time.gmtime())}. Famille : "
                                           f"{'cryptomonnaies' if famille == 'crypto' else 'Bourse (actions, ETF, futures)'}.\nActifs :\n{noms}"}]
    cout = 0.0
    for _ in range(4):                                     # « pause_turn » : la recherche continue côté serveur
        reponse = client.messages.create(
            model=DOCUMENTALISTE, max_tokens=10000, system=CONSIGNE_CONTEXTE, messages=message,
            tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 20}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA_CONTEXTE}})
        consommation.enregistrer(DOCUMENTALISTE, reponse.usage)
        cout += _cout(DOCUMENTALISTE, reponse.usage)
        if reponse.stop_reason != "pause_turn":
            break
        message = message[:1] + [{"role": "assistant", "content": reponse.content}]
    texte = "".join(b.text for b in reponse.content if getattr(b, "type", "") == "text")
    try:
        return json.loads(texte[texte.index("{"):texte.rindex("}") + 1]), cout
    except ValueError:
        return {"general": "", "actifs": []}, cout


def _propre(h, p_tendance=None):
    """Garde-fous : bornes, ordre bas < médiane < haut, cohérence probabilité / médiane."""
    p = min(0.95, max(0.05, float(h["p_hausse"])))
    bas, med, haut = sorted(float(h[k]) for k in ("bas", "mediane", "haut"))
    bas, haut = max(bas, -99.0), max(haut, med + 0.1)
    return {"p": round(p, 3), "bas": round(bas, 2), "med": round(med, 2), "haut": round(haut, 2)}


def _prevoir_famille(famille, syms, macro):
    ch, lignes = {}, []
    for s in syms:
        try:
            ch[s] = chiffres(s)
            lignes.append(_ligne(s, ch[s]))
        except Exception:
            continue
    if not ch:
        return None, 0.0
    _en_cours["etape"] = f"{famille} : recherche du contexte (Sonnet, web)…"
    contexte, cout = _contexte_web(famille, list(ch))
    faits = "\n".join(f"- {x['symbole']} : {x['faits']}" for x in contexte.get("actifs", []))
    message = (f"Date : {time.strftime('%Y-%m-%d', time.gmtime())}.\n\nCHIFFRES (bougies journalières) :\n"
               + "\n".join(lignes)
               + (f"\n\nCONTEXTE DES MOIS À VENIR (recherche web) :\n{contexte.get('general', '')}\n{faits}" if contexte else "")
               + (f"\n\n{macro}" if macro else "") + _palmares_texte())
    _en_cours["etape"] = f"{famille} : Fable prévoit {len(ch)} actifs…"
    client = anthropic.Anthropic(timeout=600)
    reponse = client.beta.messages.create(
        model=PREVISIONNISTE, max_tokens=32000, messages=[{"role": "user", "content": message}],
        system=[{"type": "text", "text": CONSIGNE_PREVISIONS}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA_PREVISIONS}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    servi = reponse.model if reponse.model in config.MODELES else PREVISIONNISTE
    consommation.enregistrer(servi, reponse.usage)
    cout += _cout(servi, reponse.usage)
    if reponse.stop_reason == "refusal":
        raise RuntimeError("l'IA a refusé de répondre")
    sortie = json.loads(next(b.text for b in reponse.content if getattr(b, "type", "") == "text"))
    prev = {}
    for x in sortie["actifs"]:
        sym = next((s for s in ch if x["symbole"].upper().replace("/", "") in (s, desk.court(s))), None)
        if not sym:
            continue
        prev[sym] = {"prix": ch[sym]["prix"], "tendance30": ch[sym]["tendance30"], "vol": ch[sym]["vol"],
                     "chiffres": {k: (round(v, 4) if v is not None else None) for k, v in ch[sym].items()},
                     "h": {k: _propre(x[k]) for k in HORIZONS}, "scenario": x["scenario"],
                     "catalyseurs": x["catalyseurs"], "risque": x["risque"]}
    return {"regime": sortie["regime"], "contexte": contexte.get("general", ""), "previsions": prev}, cout


def prevoir():
    """Une série complète (≈ 2 appels Sonnet + 2 appels Fable). Dure quelques minutes."""
    with _verrou:
        if _en_cours["prevoir"]:
            return {"ok": False, "message": "Des prévisions sont déjà en cours."}
        _en_cours["prevoir"] = True
    debut, cout = time.time(), 0.0
    try:
        macro = desk._macro_texte(desk.charger())
        serie = {"t": time.time(), "regimes": {}, "contextes": {}, "previsions": {}}
        familles = {}
        for fam, s in univers():
            familles.setdefault(fam, []).append(s)
        for fam, syms in familles.items():
            try:
                r, c = _prevoir_famille(fam, syms, macro)
            except Exception as e:
                desk._tracer("previsions", f"prévisions {fam} impossibles : {e}")
                continue
            cout += c
            if r:
                serie["regimes"][fam] = r["regime"]
                serie["contextes"][fam] = r["contexte"]
                serie["previsions"].update(r["previsions"])
        if not serie["previsions"]:
            return {"ok": False, "message": "Aucune prévision obtenue (voir le fil)."}
        serie["cout"], serie["duree"] = round(cout, 3), round(time.time() - debut)
        with _verrou:
            e = charger()
            e["series"].append(serie)
            del e["series"][:-SERIES_MAX]
            _sauver()
        # coût hebdomadaire suivi à part (serie["cout"]) : il ne mange pas le budget quotidien des décisions
        desk._tracer("previsions", f"prévisions à 1, 3 et 6 mois faites pour {len(serie['previsions'])} actifs "
                                   f"({cout:.2f} $)")
        return {"ok": True}
    finally:
        _en_cours["prevoir"] = False
        _en_cours["etape"] = ""


def lancer():
    if _en_cours["prevoir"]:
        return False
    threading.Thread(target=prevoir, daemon=True).start()
    return True


# ---------------------------------------------------------------- notation à l'échéance ---------------------

def noter():
    """Note toutes les prévisions arrivées à échéance (une fois par jour, gratuit)."""
    if _en_cours["noter"]:
        return
    _en_cours["noter"] = True
    try:
        with _verrou:
            e = charger()
            faites = {(n["t"], n["sym"], n["h"]) for n in e["notes"]}
            a_noter = [(s["t"], sym, h, p) for s in e["series"] for sym, p in s["previsions"].items()
                       for h, j in HORIZONS.items()
                       if s["t"] + j * 86400 <= time.time() and (s["t"], sym, h) not in faites]
        cache, nouvelles = {}, []
        for t, sym, h, p in a_noter:
            if sym not in cache:
                try:
                    b = marche.bougies(sym, "1d", 400)
                    cache[sym] = (b["t"], b["c"])
                except Exception:
                    cache[sym] = None
            if not cache[sym]:
                continue
            arrivee = _a_date(*cache[sym], t + HORIZONS[h] * 86400)
            if not arrivee:
                continue
            x, ret = p["h"][h], arrivee / p["prix"] - 1
            y = 1.0 if ret > 0 else 0.0
            pt = None if p.get("tendance30") is None else (P_TENDANCE if p["tendance30"] > 0 else 1 - P_TENDANCE)
            nouvelles.append({"t": t, "sym": sym, "h": h, "famille": "crypto" if desk.classe(sym) == "crypto" else "bourse",
                              "p": x["p"], "bas": x["bas"], "med": x["med"], "haut": x["haut"], "depart": p["prix"],
                              "arrivee": arrivee, "ret": round(ret * 100, 2), "hausse": bool(y),
                              "brier": round((x["p"] - y) ** 2, 4),
                              "brier_tendance": round((pt - y) ** 2, 4) if pt is not None else None,
                              "dans_fourchette": x["bas"] <= ret * 100 <= x["haut"]})
        with _verrou:
            e = charger()
            e["notes"] += nouvelles
            del e["notes"][:-NOTES_MAX]
            e["note_jour"] = time.strftime("%Y-%m-%d", time.gmtime())
            _sauver()
        if nouvelles:
            desk._tracer("previsions", f"{len(nouvelles)} prévision(s) arrivée(s) à échéance et notée(s)")
    finally:
        _en_cours["noter"] = False


def palmares(notes=None):
    notes = charger()["notes"] if notes is None else notes
    sortie = {}
    for h in HORIZONS:
        n = [x for x in notes if x["h"] == h]
        bt = [x["brier_tendance"] for x in n if x["brier_tendance"] is not None]
        tranches = []
        for a, b in ((0, 0.35), (0.35, 0.45), (0.45, 0.55), (0.55, 0.65), (0.65, 1.01)):
            dans = [x for x in n if a <= x["p"] < b]
            if dans:
                tranches.append({"de": a, "a": min(b, 1), "n": len(dans), "p": round(sum(x["p"] for x in dans) / len(dans), 3),
                                 "reel": round(sum(x["hausse"] for x in dans) / len(dans), 3)})
        tranchees = [x for x in n if x["p"] != 0.5]
        s = {"n": len(n), "brier": round(sum(x["brier"] for x in n) / len(n), 4) if n else None,
             "brier_tendance": round(sum(bt) / len(bt), 4) if bt else None,
             "bon_sens": round(sum((x["p"] > 0.5) == x["hausse"] for x in tranchees) / len(tranchees), 3) if tranchees else None,
             "fourchette": round(sum(x["dans_fourchette"] for x in n) / len(n), 3) if n else None,
             "calibration": tranches}
        s["prouve"] = bool(n) and len(n) >= PREUVE_MIN and s["brier"] < 0.25 and (s["brier_tendance"] is None or s["brier"] < s["brier_tendance"])
        s["statut"] = ("prouvé" if s["prouve"] else f"en observation ({len(n)}/{PREUVE_MIN})" if len(n) < PREUVE_MIN
                       else "pas meilleur que les références")
        sortie[h] = s
    return sortie


def _palmares_texte():
    p = palmares()
    if not any(x["n"] for x in p.values()):
        return ""
    return ("\n\nTES PRÉVISIONS PASSÉES, NOTÉES À L'ÉCHÉANCE : " + " ; ".join(
        f"{NOMS_H[h]} : {x['n']} notées, Brier {x['brier']:.3f} (pile ou face 0,250, tendance {x['brier_tendance'] or 0:.3f}), "
        f"bon sens {(x['bon_sens'] or 0) * 100:.0f} %, fourchette tenue {(x['fourchette'] or 0) * 100:.0f} % (visé 80 %)"
        for h, x in p.items() if x["n"]) + ". Corrige-toi en conséquence (trop sûr ? fourchettes trop étroites ?).")


# ---------------------------------------------------------------- pour les desks ----------------------------

def pour_desk(symboles):
    """Le texte ajouté au contexte de décision : seulement les horizons prouvés (ou tous si « toujours »)."""
    e = charger()
    mode = e["reglages"].get("dans_decisions", "auto")
    if mode == "jamais" or not e["series"]:
        return ""
    serie, p = e["series"][-1], palmares()
    horizons = list(HORIZONS) if mode == "toujours" else [h for h in HORIZONS if p[h]["prouve"]]
    lignes = [f"- {desk.court(s)} : " + " ; ".join(
        f"{NOMS_H[h]} P(hausse) {x['h'][h]['p']:.2f}, médiane {x['h'][h]['med']:+.1f} %, fourchette "
        f"{x['h'][h]['bas']:+.0f} / {x['h'][h]['haut']:+.0f} %" for h in horizons)
        for s in symboles if (x := serie["previsions"].get(s))]
    if not horizons or not lignes:
        return ""
    preuve = " ; ".join(f"{NOMS_H[h]} : {p[h]['statut']}, Brier {p[h]['brier'] if p[h]['brier'] is not None else '—'}"
                        for h in horizons)
    return (f"PRÉVISIONS À PLUSIEURS MOIS (Fable, série du {time.strftime('%d/%m', time.gmtime(serie['t']))} ; {preuve}) — "
            "une toile de fond, PAS un signal pour quelques heures : à prendre en compte surtout pour ne pas aller "
            "contre une prévision nette, et pour les positions de Bourse tenues plusieurs jours :\n" + "\n".join(lignes))


# ---------------------------------------------------------------- planning et vue ---------------------------

def tic():
    """Appelé par la boucle du desk toutes les 15 s : notation quotidienne, série hebdomadaire."""
    e = charger()
    jour = time.strftime("%Y-%m-%d", time.gmtime())
    if e["series"] and e.get("note_jour") != jour and not _en_cours["noter"]:
        threading.Thread(target=noter, daemon=True).start()
    derniere = e["series"][-1]["t"] if e["series"] else 0
    if (e["reglages"].get("actif") and not _en_cours["prevoir"] and time.time() - derniere >= TOUS_LES
            and time.gmtime().tm_hour >= HEURE_MIN and time.time() - e.get("essai", 0) > 6 * 3600):
        e["essai"] = time.time()                       # un échec ne relance pas en boucle
        lancer()


def modifier(d):
    with _verrou:
        r = charger()["reglages"]
        if d.get("dans_decisions") in ("auto", "toujours", "jamais"):
            r["dans_decisions"] = d["dans_decisions"]
        if "actif" in d:
            r["actif"] = bool(d["actif"])
        _sauver()
        return dict(r)


def vue():
    e = charger()
    d = desk.charger()
    series = e["series"]
    derniere = series[-1] if series else None
    precedente = series[-2] if len(series) > 1 else None
    prochaine_echeance = min((s["t"] + j * 86400 for s in series for j in HORIZONS.values()
                              if s["t"] + j * 86400 > time.time()), default=None)
    return {"derniere": derniere, "precedente": {"t": precedente["t"], "previsions": {
                s: {"h": p["h"]} for s, p in precedente["previsions"].items()}} if precedente else None,
            "palmares": palmares(), "notes": e["notes"][-60:][::-1], "reglages": e["reglages"],
            "en_cours": _en_cours["prevoir"], "etape": _en_cours["etape"],
            "prochaine": (derniere["t"] + TOUS_LES) if derniere else None, "prochaine_echeance": prochaine_echeance,
            "horizons": HORIZONS, "preuve_min": PREUVE_MIN, "p_tendance": P_TENDANCE,
            "tendance": d.get("tendance") or {}, "tendance_jours": desk.TENDANCE_JOURS,
            "reequilibrages": (d.get("reequilibrages") or [])[-40:][::-1],
            "noms": {s: (desk.court(s) if desk.classe(s) == "crypto" else desk.extras.nom(s)) for _, s in univers()}}
