"""Le mode autonome de Néo Trading : les agents font tout eux-mêmes (en simulation, argent fictif).

  toutes les 6 h   → le Stratège parcourt le marché (classement chiffré d'une trentaine d'actifs), choisit la liste
                     à suivre et règle la stratégie (intervalle, rythme, tailles, stop) DANS LES BORNES fixées par Florian ;
  en continu       → le pilote achète et vend tout seul, sans validation ; un actif retiré de la liste est vendu ;
  une fois par jour → réunion dans la salle des agents (bilan, leçons, décisions — Néo Trader IA peut passer des
                     ordres directement), réentraînement des agents, débat complet sur les actifs principaux,
                     puis rapport du jour (dans la salle, et transmis à Néo pour qu'il en parle à Florian).

Ce qu'ils ne touchent JAMAIS : la perte maximale (coupe-circuit) et le mode (simulation). Si le coupe-circuit
se déclenche, le mode autonome s'arrête et attend Florian.
"""
import json
import math
import re
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from neo.trading import indicateurs as ind
from neo.trading import extras, marche, neo_trader, salle

FREQUENCE_STRATEGIE = 6 * 3600
FREQUENCE_REUNION = 24 * 3600
NB_DEBATS = 3                                        # débats complets par réunion (les actifs qui comptent le plus)

BORNES = {                                           # Florian les règle ; les agents restent dedans
    "max_actifs": 10,
    "part_max": 0.35,                                # part maximale d'un actif que les agents peuvent s'autoriser
    "reserve_mini": 0.10,                            # réserve de liquidités en dessous de laquelle ils ne descendent pas
    "debat_continu": False,                          # autoriser le débat IA à chaque tour (plus cher)
}
DEFAUT = {"actif": False, "bornes": dict(BORNES), "dernier_choix": 0, "derniere_reunion": 0,
          "choix": None, "rapports": []}

# L'univers que le Stratège parcourt : les suggestions, quelques grandes valeurs, et les cryptos les plus échangées.
BOURSE = ["AAPL", "NVDA", "MSFT", "AMZN", "GOOGL", "META", "TSLA", "AMD", "AVGO", "NFLX", "JPM",
          "MC.PA", "AIR.PA", "TTE.PA", "SAN.PA", "ASML", "SPY", "QQQ", "IWM", "GLD", "TLT", "GC=F", "EURUSD=X"]
CRYPTO_BASE = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "DOGEUSDT", "AVAXUSDT", "LINKUSDT"]
STABLES = ("USDC", "FDUSD", "TUSD", "USDP", "DAI", "EUR", "BUSD", "USDE", "PYUSD", "XUSD")


def etat_autonome(etat):
    a = etat.setdefault("autonome", {})
    for k, v in DEFAUT.items():
        a.setdefault(k, json.loads(json.dumps(v)))
    for k, v in BORNES.items():
        a["bornes"].setdefault(k, v)
    return a


# ---------------------------------------------------------------- l'univers et son classement ---------------

def _cryptos_actives(n=12):
    """Les cryptos (en USDT) les plus échangées sur 24 h, hors stablecoins."""
    try:
        tous = marche._lire("https://data-api.binance.vision/api/v3/ticker/24hr")
    except Exception:
        return []
    paires = [t for t in tous if t["symbol"].endswith("USDT") and not _stable(t["symbol"][:-4])
              and not any(x in t["symbol"] for x in ("UP", "DOWN", "BULL", "BEAR"))]
    paires.sort(key=lambda t: float(t.get("quoteVolume") or 0), reverse=True)
    return [t["symbol"] for t in paires[:n]]


def _stable(base):
    """Les jetons qui imitent une monnaie (USDC, USD1, RLUSD, EURI…) : ils ne bougent pas, inutile de les classer."""
    return base.endswith(STABLES) or "USD" in base or base.startswith(("EUR", "PAXG", "XAUT")) or base in ("DAI", "USDS")


def univers(liste_actuelle):
    vus = []
    for s in [x["symbole"] for x in marche.SUGGESTIONS] + CRYPTO_BASE + _cryptos_actives() + BOURSE + list(liste_actuelle):
        if s not in vus:
            vus.append(s)
    return vus


def mesurer(symbole):
    """Chiffres simples sur ~4 mois de bougies journalières : rendements, volatilité, tendance, RSI."""
    b = marche.bougies(symbole, "1d", 160)
    c = b["c"]
    if len(c) < 100:
        raise marche.ErreurMarche("historique trop court")
    par_an = 365 if marche.est_crypto(symbole) else 252
    r = [c[i] / c[i - 1] - 1 for i in range(1, len(c))][-60:]
    moy = sum(r) / len(r)
    vol = math.sqrt(sum((x - moy) ** 2 for x in r) / len(r) * par_an)
    ema50 = ind.ema(c, 50)[-1]
    rsi = ind.rsi(c, 14)[-1]
    r30, r90 = c[-1] / c[-31] - 1, c[-1] / c[-91] - 1
    score = (0.6 * r30 + 0.4 * r90) / max(vol, 0.08) + (0.15 if c[-1] > ema50 else -0.15) - (0.3 if rsi > 80 else 0)
    return {"symbole": symbole, "type": marche.type_actif(symbole), "prix": c[-1], "r7": round(c[-1] / c[-8] - 1, 4),
            "r30": round(r30, 4), "r90": round(r90, 4), "volatilite": round(vol, 3),
            "tendance": "haussière" if c[-1] > ema50 else "baissière", "rsi": round(rsi, 1), "score": round(score, 3)}


def classement(liste_actuelle):
    def essayer(s):
        try:
            return mesurer(s)
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=8) as groupe:           # les mesures en parallèle (≈ 6 s chacune sinon)
        lignes = [x for x in groupe.map(essayer, univers(liste_actuelle)) if x]
    lignes = [x for x in lignes if x["volatilite"] >= 0.03]      # un actif qui ne bouge pas n'apporte rien
    lignes.sort(key=lambda x: x["score"], reverse=True)
    return lignes


# ---------------------------------------------------------------- le Stratège -------------------------------

CONSIGNE_STRATEGE = (
    "Tu es le Stratège de Néo Trading, l'équipe d'agents qui gère SEULE un portefeuille simulé (argent fictif, prix "
    "réels). Tu choisis les actifs à suivre et tu règles la stratégie que le pilote automatique appliquera jusqu'à ton "
    "prochain passage (dans 6 h). Diversifie (pas que des cryptos très corrélées), évite ce qui est trop volatil pour "
    "le profil, garde les actifs détenus qui vont bien, retire ceux qui n'ont plus de raison d'être (ils seront vendus). "
    "Tiens compte des leçons passées. Réponds UNIQUEMENT par un objet JSON, sans texte autour, de la forme : "
    '{"liste": ["BTCUSDT", ...], "intervalle": "15m|1h|4h|1d", "periode_min": 15, "max_par_actif": 0.2, '
    '"reserve_min": 0.2, "stop_suiveur": 0.08, "profondeur_auto": "quant|debat", "horizon": "intraday|swing|long", '
    '"appetit": "prudent|equilibre|audacieux", "explication": "3 à 6 phrases en français pour Florian"}'
    + neo_trader.LANGUE)


def _json(texte):
    m = re.search(r"\{.*\}", texte, re.S)
    if not m:
        raise ValueError("le Stratège n'a pas répondu en JSON")
    return json.loads(m.group(0))


def _borner(x, mini, maxi, defaut):
    try:
        return min(maxi, max(mini, float(x)))
    except (TypeError, ValueError):
        return defaut


def appliquer_choix(etat, choix, candidats):
    """Applique la proposition du Stratège en la ramenant dans les bornes. Renvoie (liste retirée, résumé)."""
    r, a = etat["reglages"], etat_autonome(etat)
    bornes = a["bornes"]
    connus = {c["symbole"] for c in candidats} | set(r["liste"])
    liste = []
    for s in choix.get("liste") or []:
        s = str(s).strip().upper()
        if s in connus and s not in liste:
            liste.append(s)
    liste = liste[:int(bornes["max_actifs"])] or r["liste"]
    retires = [s for s in r["liste"] if s not in liste]
    r["liste"] = liste
    if choix.get("intervalle") in marche.INTERVALLES:
        r["intervalle"] = choix["intervalle"]
    r["periode_min"] = _borner(choix.get("periode_min"), 5, 240, r["periode_min"])
    r["max_par_actif"] = _borner(choix.get("max_par_actif"), 0.03, bornes["part_max"], min(r["max_par_actif"], bornes["part_max"]))
    r["reserve_min"] = _borner(choix.get("reserve_min"), bornes["reserve_mini"], 0.8, max(r["reserve_min"], bornes["reserve_mini"]))
    r["stop_suiveur"] = _borner(choix.get("stop_suiveur"), 0.03, 0.25, r["stop_suiveur"])
    r["profondeur_auto"] = "debat" if choix.get("profondeur_auto") == "debat" and bornes["debat_continu"] else "quant"
    p = etat["salle"]["parametres"]
    p.update(salle.parametres_propres({k: choix[k] for k in ("horizon", "appetit") if k in choix}, p))
    a["choix"] = {"date": time.time(), "explication": str(choix.get("explication", ""))[:2000], "liste": liste,
                  "retires": retires, "reglages": {k: r[k] for k in ("intervalle", "periode_min", "max_par_actif",
                                                                     "reserve_min", "stop_suiveur", "profondeur_auto")},
                  "horizon": p["horizon"], "appetit": p["appetit"], "top": candidats[:12]}
    resume = (f"liste {', '.join(liste)} ; bougies {r['intervalle']}, un tour toutes les {r['periode_min']:.0f} min, "
              f"{r['max_par_actif']:.0%} max par actif, réserve {r['reserve_min']:.0%}, stop {r['stop_suiveur']:.0%}")
    return retires, resume


def choisir(service, etape=lambda texte, part: None):
    """Le Stratège parcourt le marché, choisit la liste et règle la stratégie."""
    etat = service.charger()
    r = etat["reglages"]
    etape("Le Stratège parcourt le marché", 0.05)
    candidats = classement(r["liste"] + list(etat["portefeuille"]["positions"]))
    if not candidats:
        raise marche.ErreurMarche("aucune donnée de marché disponible")
    etape("Le Stratège réfléchit", 0.6)
    pf = etat["portefeuille"]
    from neo.trading import capital
    total = capital.valeur_totale(pf)
    positions = "\n".join(f"- {s} : {p['qte'] * p['prix']:,.0f} ({p['prix'] / p['prix_moyen'] - 1:+.1%})"
                          for s, p in pf["positions"].items()) or "- aucune"
    table = "\n".join(f"{c['symbole']} ({c['type']}) : 7 j {c['r7']:+.1%}, 30 j {c['r30']:+.1%}, 90 j {c['r90']:+.1%}, "
                      f"volatilité {c['volatilite']:.0%}/an, tendance {c['tendance']}, RSI {c['rsi']}, score {c['score']:+.2f}"
                      for c in candidats[:40])
    lecons = "\n".join(f"- {l['symbole']} : {l['texte'][:300]}" for l in etat["lecons"][-6:]) or "- aucune encore"
    etape("Le Stratège lit les actualités", 0.4)
    a_lire = [c["symbole"] for c in candidats[:14]] + [x for x in pf["positions"] if x not in [c["symbole"] for c in candidats[:14]]]
    with ThreadPoolExecutor(max_workers=6) as groupe:
        titres = dict(zip(a_lire, groupe.map(lambda x: extras.actualites(x, 3), a_lire)))
    actus = "\n".join(f"- {x} : " + " | ".join(t["titre"] for t in titres[x]) for x in a_lire if titres.get(x)) or "- indisponibles"
    memoires = "\n".join(f"- {x} : {extras.memoire_texte(etat, x)}" for x in a_lire if extras.memoire_texte(etat, x)) or "- rien encore"
    fiab = extras.fiabilite_texte(etat) or "pas encore assez d'avis jugés"
    horaires = ", ".join(f"{x} {'ouvert' if extras.ouvert(x)[0] else 'fermé'}" for x in a_lire)
    a = etat_autonome(etat)
    bornes = a["bornes"]
    precedent = a["choix"]["explication"] if a.get("choix") else "aucun (premier passage)"
    message = (f"Portefeuille simulé : {total:,.0f} {r['devise']} (départ {r['capital_initial']:,.0f}), "
               f"liquidités {pf['cash']:,.0f}.\nPositions :\n{positions}\n\n"
               f"Réglages actuels : liste {', '.join(r['liste'])} ; intervalle {r['intervalle']} ; tour toutes les "
               f"{r['periode_min']:.0f} min ; part max {r['max_par_actif']:.0%} ; réserve {r['reserve_min']:.0%} ; "
               f"stop suiveur {r['stop_suiveur']:.0%}.\n\n"
               f"Tes limites (imposées par Florian) : au plus {bornes['max_actifs']} actifs ; part max par actif "
               f"≤ {bornes['part_max']:.0%} ; réserve ≥ {bornes['reserve_mini']:.0%} ; débat IA à chaque tour "
               f"{'autorisé' if bornes['debat_continu'] else 'interdit (quant seulement)'} ; perte maximale du "
               f"portefeuille {r['drawdown_max']:.0%} (coupe-circuit, tu ne la changes pas).\n\n"
               f"{salle.contexte_parametres(etat['salle']['parametres'])}\n\n"
               f"{service.objectif_texte(etat) or 'Pas d’objectif chiffré fixé par Florian.'}\n\n"
               f"Ton dernier choix : {precedent}\n\nLeçons récentes :\n{lecons}\n\n"
               f"Mémoire de Néo par actif (opérations passées) :\n{memoires}\n\n"
               f"Fiabilité réelle des agents (avis jugés 24 h plus tard, tous actifs) : {fiab}\n\n"
               f"Marchés en ce moment : {horaires}. Une action ne s'échange que Bourse ouverte ; le pilote attend "
               f"l'ouverture pour passer ses ordres.\n\n"
               f"Titres d'actualité récents (en anglais, Yahoo Finance) — repère les annonces importantes "
               f"(résultats d'entreprise, procès, rachats…) :\n{actus}\n\n"
               f"Évite d'empiler des actifs qui évoluent ensemble : le gestionnaire du capital réduira de toute façon "
               f"les achats trop corrélés à ce qui est déjà détenu.\n\n"
               f"Classement du marché (score = rendement corrigé du risque et de la tendance) :\n{table}")
    texte = neo_trader._appeler(r["modele_fort"], CONSIGNE_STRATEGE, message, jetons=1500, effort="medium")
    choix = _json(texte)
    with service._verrou:
        etat = service.charger()
        retires, resume = appliquer_choix(etat, choix, candidats)
        etat_autonome(etat)["dernier_choix"] = time.time()
        service._journal(etat, f"Autonome — le Stratège a choisi : {resume}.")
        service._ecrire(etat)
    for s in retires:
        _vendre_retire(service, s)
    service._salle_ajouter("neo", "🧭 Nouveau choix du Stratège : " + resume + ".\n\n"
                           + str(choix.get("explication", "")).strip(), autonome=True)
    return choix


def _vendre_retire(service, symbole):
    etat = service.charger()
    if symbole in etat["portefeuille"]["positions"]:
        try:
            service.ordre_manuel(symbole, "vente", 0, raison="Autonome : actif retiré de la liste par le Stratège")
        except Exception as e:
            with service._verrou:
                e2 = service.charger()
                service._journal(e2, f"Autonome : vente de {symbole} impossible ({e})", "alerte")
                service._ecrire(e2)


# ---------------------------------------------------------------- réunion et rapport --------------------------

def _resume_24h(etat):
    depuis = time.time() - 86400
    ordres = [o for o in etat["ordres"] if o.get("date", 0) > depuis and o.get("statut") == "execute"]
    lignes = [f"- {o['sens']} {o['symbole']} {o['montant']:,.0f} ({o.get('raison', '')[:90]})"
              + (f", gain {o['gain']:+,.2f}" if "gain" in o else "") for o in ordres[-25:]]
    courbe = [v for t, v in etat["courbe"] if t > depuis]
    from neo.trading import capital
    total = capital.valeur_totale(etat["portefeuille"])
    evolution = f"{total / courbe[0] - 1:+.2%}" if courbe else "n/d"
    return (f"Sur 24 h : {len(ordres)} ordres exécutés, portefeuille {evolution} (total {total:,.0f}, "
            f"depuis le départ {total / etat['reglages']['capital_initial'] - 1:+.2%}).\n" + ("\n".join(lignes) or "- aucun ordre"))


def reunion(service, etape=lambda texte, part: None):
    """La réunion quotidienne : bilan en salle, réentraînement, débats complets, puis rapport du jour."""
    etat = service.charger()
    r = etat["reglages"]
    pf = etat["portefeuille"]
    principaux = sorted(pf["positions"], key=lambda s: -pf["positions"][s]["qte"] * pf["positions"][s]["prix"])
    principaux = [s for s in principaux if s in r["liste"]] + [s for s in r["liste"] if s not in principaux]
    sujet = principaux[0] if principaux else r["liste"][0]
    bilan = _resume_24h(etat)

    etape("Réentraînement des agents", 0.05)
    for k, s in enumerate(r["liste"]):
        try:
            m = etat["modeles"].get(service._cle(s, r["intervalle"]))
            if not m or time.time() - m["date"] > 86400:
                service._entrainer(s, r["intervalle"], lambda *x: None)
        except Exception as e:
            print("Autonome — entraînement impossible :", s, e)
        etape("Réentraînement des agents", 0.05 + 0.25 * (k + 1) / len(r["liste"]))

    for k, s in enumerate(principaux[:NB_DEBATS]):
        etape(f"Débat complet sur {s}", 0.3 + 0.3 * k / NB_DEBATS)
        try:
            if not service._debat_frais(service.charger(), s, r["intervalle"]):
                service._debattre(s, r["intervalle"], lambda *x: None)
        except Exception as e:
            print("Autonome — débat impossible :", s, e)

    etape("Réunion dans la salle des agents", 0.65)
    for candidat in principaux + [sujet]:                  # le sujet doit être lisible (réseau, marché fermé…)
        try:
            service.analyser(candidat, r["intervalle"], avec_graphique=False)
            sujet = candidat
            break
        except Exception as e:
            print("Autonome — sujet de réunion illisible :", candidat, e)
    else:
        raise marche.ErreurMarche("aucun actif lisible pour la réunion (réseau ?)")
    service._salle_ajouter("systeme", f"📋 Réunion quotidienne de l'équipe autonome — sujet principal : {sujet}.\n{bilan}",
                           autonome=True)
    intervenants = ["quant", "haussier", "baissier", "risque", "capital", "neo"]
    service._salle_tour(intervenants, lambda texte, part: etape(f"Réunion : {texte}", 0.65 + 0.25 * part),
                        "RÉUNION QUOTIDIENNE de l'équipe qui gère seule le portefeuille. À partir du bilan des dernières "
                        "24 h (dans la conversation), dis ce qui a marché, ce qui a raté et ce qu'il faut changer, selon "
                        "ton rôle. Néo Trader IA conclut par 2 ou 3 décisions concrètes ; un ordre éventuel sera exécuté "
                        "directement (mode autonome).", symbole=sujet)

    etape("Rapport du jour", 0.92)
    etat = service.charger()
    conclusion = next((m["texte"] for m in reversed(etat["salle"]["messages"]) if m["auteur"] == "neo"), "")
    choix = etat_autonome(etat).get("choix") or {}
    texte = neo_trader._appeler(
        r["modele_rapide"],
        "Tu écris le rapport du jour de Néo Trading pour Florian : 6 à 10 phrases simples, chaleureuses et honnêtes, "
        "sans titres ni listes : performance, ce que l'équipe a acheté/vendu et pourquoi, ce qu'elle a appris, ce "
        "qu'elle prévoit. Rappelle que c'est de l'argent fictif si c'est utile. Ne promets jamais de gains."
        + neo_trader.SANS_OUTILS + neo_trader.LANGUE,
        f"{bilan}\n\nDernier choix du Stratège : {choix.get('explication', 'aucun')}\n\n"
        f"Conclusion de la réunion par Néo Trader IA : {conclusion}\n\nLeçons récentes : "
        + " | ".join(l["texte"][:200] for l in etat["lecons"][-3:]), jetons=700, effort="low")
    with service._verrou:
        etat = service.charger()
        a = etat_autonome(etat)
        a["rapports"].append({"date": time.time(), "texte": texte})
        del a["rapports"][:-30]
        a["derniere_reunion"] = time.time()
        service._journal(etat, "Autonome — réunion quotidienne faite, rapport du jour écrit.")
        service._ecrire(etat)
    service._salle_ajouter("neo", "📰 Rapport du jour\n\n" + texte, autonome=True, rapport=True)
    return texte


# ---------------------------------------------------------------- le cycle et les commandes --------------------

def activer(service, actif, bornes=None):
    with service._verrou:
        etat = service.charger()
        a, r = etat_autonome(etat), etat["reglages"]
        if bornes:
            b = a["bornes"]
            if "max_actifs" in bornes:
                b["max_actifs"] = int(_borner(bornes["max_actifs"], 1, 20, b["max_actifs"]))
            if "part_max" in bornes:
                b["part_max"] = _borner(bornes["part_max"], 0.05, 1, b["part_max"])
            if "reserve_mini" in bornes:
                b["reserve_mini"] = _borner(bornes["reserve_mini"], 0, 0.9, b["reserve_mini"])
            if "debat_continu" in bornes:
                b["debat_continu"] = bool(bornes["debat_continu"])
            r["max_par_actif"] = min(r["max_par_actif"], b["part_max"])
            r["reserve_min"] = max(r["reserve_min"], b["reserve_mini"])
        if actif is not None:
            if actif and etat["portefeuille"].get("coupe_circuit"):
                raise ValueError("Le coupe-circuit est déclenché : réarme-le d'abord (réglages), puis relance le mode autonome.")
            a["actif"] = bool(actif)
            if actif:
                r["pilote"], r["validation"] = True, False
                a["dernier_choix"] = 0                       # premier choix du Stratège tout de suite
                service._journal(etat, "Mode autonome activé : les agents choisissent, achètent et vendent seuls.")
            else:
                service._journal(etat, "Mode autonome arrêté (le pilote auto reste dans l'état choisi).")
        service._ecrire(etat)
        return vue(etat)


def cycle(service):
    """Appelé par la boucle de fond toutes les 30 s."""
    etat = service.charger()
    a = etat_autonome(etat)
    if not a["actif"]:
        return
    if etat["portefeuille"].get("coupe_circuit"):
        with service._verrou:
            e2 = service.charger()
            etat_autonome(e2)["actif"] = False
            service._journal(e2, "Mode autonome arrêté : le coupe-circuit s'est déclenché. Il attend ta décision.", "alerte")
            service._ecrire(e2)
        return
    if not etat["reglages"]["pilote"] or etat["reglages"]["validation"]:
        with service._verrou:
            e2 = service.charger()
            e2["reglages"]["pilote"], e2["reglages"]["validation"] = True, False
            service._ecrire(e2)
    if time.time() - a["dernier_choix"] >= FREQUENCE_STRATEGIE:
        maintenant(service, "choix")
    elif time.time() - a["derniere_reunion"] >= FREQUENCE_REUNION:
        maintenant(service, "reunion")


def maintenant(service, quoi):
    """Lance tout de suite le choix du Stratège ou la réunion, en tâche de fond (une seule à la fois)."""
    for t in service.taches_en_cours():
        if t["type"] in ("autonome-choix", "autonome-reunion"):
            return t["id"]
    fonction, cle, report = ((choisir, "dernier_choix", FREQUENCE_STRATEGIE - 1800) if quoi == "choix"
                             else (reunion, "derniere_reunion", FREQUENCE_REUNION - 3600))

    def securise(etape):
        try:
            return fonction(service, etape)
        except Exception as e:
            traceback.print_exc()
            with service._verrou:                       # on retente plus tard plutôt qu'en boucle
                e2 = service.charger()
                etat_autonome(e2)[cle] = time.time() - report
                service._journal(e2, f"Autonome : {'choix du Stratège' if quoi == 'choix' else 'réunion'} reporté ({e})", "alerte")
                service._ecrire(e2)
            raise
    return service._lancer("autonome-" + quoi, "", securise)


def vue(etat):
    a = etat_autonome(etat)
    return {"actif": a["actif"], "bornes": a["bornes"], "choix": a["choix"], "dernier_choix": a["dernier_choix"],
            "derniere_reunion": a["derniere_reunion"],
            "prochain_choix": a["dernier_choix"] + FREQUENCE_STRATEGIE if a["actif"] else None,
            "prochaine_reunion": a["derniere_reunion"] + FREQUENCE_REUNION if a["actif"] else None,
            "rapport": a["rapports"][-1] if a["rapports"] else None}


def pour_neo(etat):
    """Le rapport du jour (moins de 20 h), pour que Néo puisse en parler à Florian."""
    a = etat_autonome(etat)
    if not a["rapports"]:
        return None
    dernier = a["rapports"][-1]
    if time.time() - dernier["date"] > 20 * 3600:
        return None
    return dernier["texte"], a["actif"]
