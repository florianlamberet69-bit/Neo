"""Néo Trading, côté serveur : l'état (data/trading.json), les tâches longues en arrière-plan et le pilote automatique.

Organisation :
  agents spécialisés (agents.py)  ─┐
  équipe de débat IA (neo_trader) ─┼─→ Néo Trader IA (cerveau central) ─→ gestionnaire du capital ─→ moteurs
  actualités (recherche web)      ─┘                                       (capital.py)              (simulation,
                                                                                                    Freqtrade,
                                                                                                    Hummingbot, LEAN)
"""
import copy
import json
import sys
import threading
import time
import traceback
import uuid

from neo import config, memoire
from neo.trading import agents as ag
from neo.trading import autonome as autonome_mod
from neo.trading import capital, extras, marche, moteurs, neo_trader, quant, salle

FICHIER = config.DOSSIER_DATA / "trading.json"
_verrou = threading.RLock()
_taches = {}                               # id → {type, symbole, etape, part, statut, resultat, erreur}
DUREE_DEBAT = 6 * 3600                     # un débat reste « frais » 6 h
AGE_MAX_MODELE = 7 * 86400                 # au-delà, le pilote ré-entraîne les agents

REGLAGES = {
    "capital_initial": 10000.0, "devise": "USD", "intervalle": "1h",
    "liste": ["BTCUSDT", "ETHUSDT", "SOLUSDT", "AAPL", "NVDA", "SPY"],
    "pilote": False, "periode_min": 15, "profondeur_auto": "quant",
    "max_par_actif": 0.25, "reserve_min": 0.2, "stop_suiveur": 0.08, "drawdown_max": 0.15,
    "validation": False, "mode": "simulation",
    "modele_rapide": "claude-haiku-5-5", "modele_fort": "claude-sonnet-5-5",
    "moteurs": {"freqtrade": True, "hummingbot": False, "lean": False},
    "poches": {"neo": 0.8, "hummingbot": 0.0, "reserve": 0.2},
    "alertes": dict(extras.SEUILS_ALERTES),
    "objectif": None,                      # ex. {"pct": 0.05, "mois": 3, "debut": …, "depart": …}
}
annonceur = None                           # fonction(texte) branchée par le serveur : Néo dit les alertes


def _neuf():
    return {"reglages": copy.deepcopy(REGLAGES),
            "portefeuille": {"cash": REGLAGES["capital_initial"], "positions": {}, "sommet": REGLAGES["capital_initial"],
                             "coupe_circuit": False, "debut": time.time()},
            "ordres": [], "courbe": [], "modeles": {}, "analyses": {}, "debats": {}, "decisions": [], "lecons": [],
            "journal": [], "dernier_tour": 0,
            "salle": {"messages": [], "parametres": copy.deepcopy(salle.PARAMETRES)}}


def charger():
    with _verrou:
        etat = memoire._lire(FICHIER) if FICHIER.exists() else None
        if not isinstance(etat, dict):
            etat = _neuf()
        for cle, valeur in _neuf().items():
            etat.setdefault(cle, valeur)
        for cle, valeur in REGLAGES.items():
            etat["reglages"].setdefault(cle, copy.deepcopy(valeur))
        for cle, valeur in salle.PARAMETRES.items():
            etat["salle"]["parametres"].setdefault(cle, copy.deepcopy(valeur))
        _appliquer_noms(etat.get("perso_agents") or {})
        return etat


# ---------------------------------------------------------------- tes agents : nom, avatar, couleur ----------

NOMS_DEFAUT = {**{k: a["nom"] for k, a in ag.AGENTS.items()}, **{k: a["nom"] for k, a in salle.PARTICIPANTS.items()}}
ICONES_DEFAUT = {k: a["icone"] for k, a in ag.AGENTS.items()}
COULEURS_DEFAUT = {k: a["couleur"] for k, a in salle.PARTICIPANTS.items()}


def _appliquer_noms(perso):
    for k, a in ag.AGENTS.items():
        p = perso.get(k) or {}
        a["nom"] = p.get("nom") or NOMS_DEFAUT[k]
        a["icone"] = p.get("icone") or ICONES_DEFAUT[k]
        a["couleur"] = p.get("couleur") or None
    for k, a in salle.PARTICIPANTS.items():
        p = perso.get(k) or {}
        a["nom"] = p.get("nom") or NOMS_DEFAUT[k]
        a["icone"] = p.get("icone") or None
        a["couleur"] = p.get("couleur") or COULEURS_DEFAUT[k]


def equipe():
    """Tous les agents, pour l'onglet « Mes agents » : nom choisi, nom d'origine, avatar, couleur, ce qu'ils font."""
    return ([{"id": k, "groupe": "calcul", "nom": a["nom"], "defaut": NOMS_DEFAUT[k], "icone": a["icone"],
              "icone_defaut": ICONES_DEFAUT[k], "couleur": a.get("couleur"), "role": a["role"]} for k, a in ag.AGENTS.items()] +
            [{"id": k, "groupe": "salle", "nom": a["nom"], "defaut": NOMS_DEFAUT[k], "icone": a.get("icone"),
              "couleur": a["couleur"], "couleur_defaut": COULEURS_DEFAUT[k], "role": ROLES_SIMPLES.get(k, "")}
             for k, a in salle.PARTICIPANTS.items()])


def personnaliser_agent(ident, champs):
    """Change le nom, l'avatar (un emoji) ou la couleur d'un agent ("" = celui d'origine)."""
    if ident not in NOMS_DEFAUT:
        raise ValueError("Agent inconnu.")
    with _verrou:
        etat = charger()
        perso = etat.setdefault("perso_agents", {})
        p = dict(perso.get(ident) or {})
        if "nom" in champs:
            nom = " ".join(str(champs["nom"] or "").split())[:30]
            p["nom"] = nom if nom and nom != NOMS_DEFAUT[ident] else None
        if "icone" in champs:
            p["icone"] = str(champs["icone"] or "").strip()[:4] or None
        if "couleur" in champs:
            c = str(champs["couleur"] or "").strip()
            p["couleur"] = c if len(c) == 7 and c.startswith("#") else None
        p = {k: v for k, v in p.items() if v}
        if p:
            perso[ident] = p
        else:
            perso.pop(ident, None)
        _ecrire(etat)
        _appliquer_noms(perso)
    return equipe()


# ---------------------------------------------------------------- ton objectif ----------------------------------

def objectif_etat(etat):
    """Où en est ton objectif (ex. +5 % en 3 mois), ou None s'il n'y en a pas."""
    o = etat["reglages"].get("objectif")
    if not o:
        return None
    total = capital.valeur_totale(etat["portefeuille"])
    duree = o["mois"] * 30.44 * 86400
    ecoule = min(1.0, max(0.0, (time.time() - o["debut"]) / duree))
    realise = total / o["depart"] - 1 if o["depart"] else 0
    attendu = o["pct"] * ecoule
    return {**o, "realise": realise, "attendu": attendu, "ecoule": ecoule, "fin": o["debut"] + duree,
            "progression": max(0.0, realise / o["pct"]) if o["pct"] else 0,
            "rythme": "atteint" if realise >= o["pct"] else "avance" if realise >= attendu else "retard"}


def objectif_texte(etat):
    e = objectif_etat(etat)
    if not e:
        return ""
    conseil = {"atteint": "L'objectif est déjà atteint : priorité à protéger les gains.",
               "avance": "Vous êtes en avance : inutile de prendre plus de risques, protégez l'avance.",
               "retard": "Vous êtes en retard : cherchez de meilleures occasions, mais sans jamais dépasser les limites "
                         "ni prendre de risques déraisonnables pour rattraper."}[e["rythme"]]
    return (f"Objectif fixé par Florian : {e['pct']:+.1%} en {e['mois']} mois (départ {e['depart']:,.0f}). "
            f"Réalisé : {e['realise']:+.2%} ; au rythme prévu il faudrait {e['attendu']:+.2%} à ce jour. {conseil}")


ROLES_SIMPLES = {
    "neo": "Le chef d'équipe : il écoute chaque agent, te répond et prend la décision finale.",
    "quant": "Le porte-parole des 5 agents de calcul : il donne leurs chiffres, sans opinion.",
    "haussier": "Défend le scénario où le prix monte, avec des faits.",
    "baissier": "Met en avant les risques et les raisons pour lesquelles le prix pourrait baisser.",
    "actualites": "Cherche les dernières nouvelles sur internet et dit comment le marché les prend.",
    "risque": "Surveille les dangers : variations brutales, taille des achats, pire scénario.",
    "capital": "Gère ton argent : dit combien on peut investir sans dépasser tes limites.",
}


def renommer_agent(ident, nom):
    """Change le nom d'un agent ("" = son nom d'origine)."""
    if ident not in NOMS_DEFAUT:
        raise ValueError("Agent inconnu.")
    nom = " ".join(str(nom or "").split())[:30]
    with _verrou:
        etat = charger()
        noms = etat.setdefault("noms_agents", {})
        if nom and nom != NOMS_DEFAUT[ident]:
            noms[ident] = nom
        else:
            noms.pop(ident, None)
        _ecrire(etat)
        _appliquer_noms(noms)
    return equipe()


def _ecrire(etat):
    FICHIER.parent.mkdir(exist_ok=True)
    provisoire = FICHIER.with_suffix(".tmp")
    provisoire.write_text(json.dumps(etat, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    provisoire.replace(FICHIER)                    # écriture d'un bloc : jamais de fichier à moitié écrit


def _journal(etat, texte, niveau="info"):
    etat["journal"].append({"date": time.time(), "texte": texte, "niveau": niveau})
    del etat["journal"][:-300]


def _cle(symbole, intervalle):
    return f"{symbole}|{intervalle}"


def _point_courbe(etat):
    v = capital.valeur_totale(etat["portefeuille"])
    etat["courbe"].append([int(time.time()), round(v, 2)])
    del etat["courbe"][:-3000]


# ---------------------------------------------------------------- tâches en arrière-plan -------------------

def _lancer(type_, symbole, fonction):
    with _verrou:
        for t in _taches.values():
            if t["type"] == type_ and t["symbole"] == symbole and t["statut"] == "en_cours":
                return t["id"]
        ident = uuid.uuid4().hex[:8]
        _taches[ident] = {"id": ident, "type": type_, "symbole": symbole, "etape": "Démarrage", "part": 0.0,
                          "statut": "en_cours", "debut": time.time()}

    def etape(texte, part):
        _taches[ident].update(etape=texte, part=part)

    def fil():
        try:
            _taches[ident]["resultat"] = fonction(etape)
            _taches[ident]["statut"] = "fini"
        except Exception as e:                                  # l'erreur est montrée dans l'interface
            traceback.print_exc()
            _taches[ident].update(statut="erreur", erreur=str(e))
    threading.Thread(target=fil, daemon=True).start()
    return ident


def tache(ident):
    t = _taches.get(ident)
    return {k: v for k, v in t.items() if k != "resultat"} if t else None


def taches_en_cours():
    return [tache(i) for i, t in _taches.items() if t["statut"] == "en_cours"]


# ---------------------------------------------------------------- entraînement et analyse -----------------

def _entrainer(symbole, intervalle, etape):
    modele = quant.entrainer(symbole, intervalle, etape)
    with _verrou:
        etat = charger()
        etat["modeles"][_cle(symbole, intervalle)] = modele
        v = modele["validation"]
        _journal(etat, f"Agents entraînés sur {symbole} ({intervalle}) : validation Néo {v['neo_stats']['rendement']:+.1%} "
                       f"contre {v['garder_stats']['rendement']:+.1%} en gardant simplement.")
        _ecrire(etat)
    return modele


def entrainer(symbole, intervalle=None):
    intervalle = intervalle or charger()["reglages"]["intervalle"]
    return _lancer("entrainement", symbole, lambda etape: _entrainer(symbole, intervalle, etape))


def modele(symbole, intervalle):
    return charger()["modeles"].get(_cle(symbole, intervalle))


def _debat_frais(etat, symbole, intervalle):
    d = etat["debats"].get(_cle(symbole, intervalle))
    return d if d and time.time() - d["date"] < DUREE_DEBAT else None


def analyser(symbole, intervalle=None, avec_graphique=True):
    """Analyse immédiate (entraîne d'abord les agents s'ils ne l'ont jamais été — quelques secondes)."""
    etat = charger()
    intervalle = intervalle or etat["reglages"]["intervalle"]
    m = etat["modeles"].get(_cle(symbole, intervalle)) or _entrainer(symbole, intervalle, lambda *a: None)
    a = quant.analyser(symbole, intervalle, m)
    with _verrou:
        etat = charger()
        d = _debat_frais(etat, symbole, intervalle)
        a["score_final"], a["origine"] = neo_trader.score_final(a, d)
        a["decision_finale"] = quant.decision(a["score_final"])
        a["conviction_finale"] = round(quant.conviction(a["score_final"]) * a["risque"]["facteur"], 3)
        a["debat"] = {k: d[k] for k in ("date", "note", "note_fr", "confiance", "sentiment")} if d else None
        a["modele"] = {"date": m["date"], "validation": m["validation"], "poids_entrainement": m["poids"],
                       "parametres": m["parametres"], "stats": m["stats"], "periode": m["periode"]}
        capital.mettre_a_jour_prix(etat["portefeuille"], symbole, a["prix"])
        etat["analyses"][_cle(symbole, intervalle)] = {k: v for k, v in a.items() if k not in ("graphique", "modele")}
        for x in etat["analyses"][_cle(symbole, intervalle)]["agents"]:
            x.pop("historique", None)
        etat["analyses"][_cle(symbole, intervalle)]["risque"] = {k: v for k, v in a["risque"].items() if k != "historique"}
        extras.noter_avis(etat, a)
        _ecrire(etat)
    if not avec_graphique:
        a.pop("graphique", None)
    return a


def _portefeuille_texte(etat, symbole):
    pf = etat["portefeuille"]
    total = capital.valeur_totale(pf)
    pos = pf["positions"].get(symbole)
    detail = (f"position {pos['qte']:.6g} unités à {pos['prix_moyen']:.6g} de prix moyen "
              f"({pos['qte'] * pos['prix'] / total:.0%} du capital)") if pos else "aucune position"
    texte = (f"Portefeuille simulé : {total:,.0f} {etat['reglages']['devise']} au total, {pf['cash']:,.0f} en liquidités ; "
             f"sur {symbole} : {detail}. Part maximale par actif : {etat['reglages']['max_par_actif']:.0%}.")
    memoire = extras.memoire_texte(etat, symbole)
    if memoire:
        texte += f"\nMémoire de Néo sur {symbole} : {memoire}"
    fiab = extras.fiabilite_texte(etat, symbole)
    if fiab:
        texte += f"\nFiabilité réelle des agents sur {symbole} (avis jugés 24 h plus tard) : {fiab}"
    ouvert, pourquoi = extras.ouvert(symbole)
    if not ouvert:
        texte += f"\nAttention : {pourquoi} pour {symbole} en ce moment."
    objectif = objectif_texte(etat)
    if objectif:
        texte += "\n" + objectif
    return texte


def _debattre(symbole, intervalle, etape):
    etape("Lecture du marché par les agents quantitatifs", 0.02)
    a = analyser(symbole, intervalle, avec_graphique=False)
    etat = charger()
    r = etat["reglages"]
    lecons = [l["texte"] for l in etat["lecons"] if l["symbole"] == symbole][-3:] + \
             [l["texte"] for l in etat["lecons"] if l["symbole"] != symbole][-2:]
    contexte = _portefeuille_texte(etat, symbole) + "\n" + salle.contexte_parametres(etat["salle"]["parametres"])
    d = neo_trader.debat(a, quant.rapport_technique(a), contexte, lecons,
                         r["modele_rapide"], r["modele_fort"], etape)
    with _verrou:
        etat = charger()
        etat["debats"][_cle(symbole, intervalle)] = d
        etat["decisions"].append({"id": uuid.uuid4().hex[:8], "date": d["date"], "symbole": symbole, "intervalle": intervalle,
                                  "prix": d["prix"], "note": d["note"], "score": d["score"],
                                  "resume": d["journal"][-1]["texte"][:1500], "lecon": None})
        del etat["decisions"][:-200]
        _journal(etat, f"Débat sur {symbole} : Néo Trader IA décide « {d['note_fr']} » (confiance {d['confiance']:.0%}).")
        _ecrire(etat)
    return d


def debattre(symbole, intervalle=None):
    intervalle = intervalle or charger()["reglages"]["intervalle"]
    return _lancer("debat", symbole, lambda etape: _debattre(symbole, intervalle, etape))


def debat(symbole, intervalle=None):
    etat = charger()
    return etat["debats"].get(_cle(symbole, intervalle or etat["reglages"]["intervalle"]))


# ---------------------------------------------------------------- les leçons (Reflector) -------------------

def reflechir_decisions():
    """Relit les décisions vieilles d'au moins un jour (crypto) ou trois jours (bourse) et en tire une leçon."""
    etat = charger()
    a_faire = [d for d in etat["decisions"] if not d.get("lecon")
               and time.time() - d["date"] > (86400 if marche.est_crypto(d["symbole"]) else 3 * 86400)]
    for d in a_faire[:3]:
        try:
            prix = marche.bougies(d["symbole"], "1h", 200)["c"][-1]
            rendement = prix / d["prix"] - 1
            jours = max(1, round((time.time() - d["date"]) / 86400))
            sens = 1 if d["score"] > 0 else -1 if d["score"] < 0 else 0
            alpha = sens * rendement if sens else -abs(rendement)      # « conserver » : rater un grand mouvement coûte
            texte = neo_trader.reflechir(d["resume"], rendement, alpha, jours, etat["reglages"]["modele_rapide"])
        except Exception as e:
            print("Néo Trading — réflexion impossible :", e)
            continue
        with _verrou:
            etat = charger()
            for x in etat["decisions"]:
                if x["id"] == d["id"]:
                    x["lecon"] = texte
                    x["rendement"] = round(rendement, 4)
            etat["lecons"].append({"date": time.time(), "symbole": d["symbole"], "texte": texte, "rendement": round(rendement, 4)})
            del etat["lecons"][:-60]
            _journal(etat, f"Leçon tirée sur {d['symbole']} ({rendement:+.1%}) : {texte[:140]}…")
            _ecrire(etat)


# ---------------------------------------------------------------- les ordres ---------------------------------

def _executer(etat, ordre):
    if ordre["moteur"] == "freqtrade":
        try:
            ordre["freqtrade"] = moteurs.freqtrade_ordre(ordre)
        except moteurs.ErreurMoteur as e:
            ordre["moteur"] = "simulation"
            ordre["remarque"] = f"Freqtrade indisponible, exécuté en simulation : {e}"
    capital.executer_simulation(etat, ordre)          # le registre du gestionnaire du capital suit toujours
    extras.memoriser_ordre(etat, ordre)
    if ordre["statut"] == "execute":
        _journal(etat, f"{ordre['sens'].capitalize()} {ordre['symbole']} : {ordre['montant']:,.2f} à {ordre['prix_execute']:.6g} "
                       f"({ordre['moteur']}). {ordre['raison']}")
    else:
        _journal(etat, f"Ordre refusé sur {ordre['symbole']} : {ordre.get('erreur')}", "alerte")


def decider(symbole, intervalle=None, forcer_validation=False):
    """Néo Trader IA décide, le gestionnaire du capital dimensionne, l'ordre part (ou attend ta validation)."""
    a = analyser(symbole, intervalle, avec_graphique=False)
    ouvert, pourquoi = extras.ouvert(symbole)
    if not ouvert:                                     # pas d'ordre quand la Bourse est fermée : le prix n'est pas réel
        a["ferme"] = pourquoi
        return {"analyse": a, "ordre": None}
    frein, explication = (1.0, None)
    if a["score_final"] > 0:
        try:
            frein, explication = extras.frein_correlation(symbole, charger()["portefeuille"])
        except Exception:
            pass
    if frein < 1:
        a["risque"]["facteur"] = round(a["risque"]["facteur"] * frein, 3)
        a["frein"] = explication
    with _verrou:
        etat = charger()
        actifs = moteurs.actifs() if etat["reglages"]["moteurs"].get("freqtrade") else set()
        if capital.verifier_drawdown(etat):
            _journal(etat, "COUPE-CIRCUIT : le portefeuille a perdu plus que la limite. Tout est vendu, pilote arrêté.", "alerte")
        ordre = capital.proposer(etat, a, a["score_final"], a["origine"], actifs)
        if ordre and explication and ordre["sens"] == "achat":
            ordre["raison"] += f" ; {explication}"
        if ordre:
            if etat["reglages"]["validation"] or etat["reglages"]["mode"] != "simulation" or forcer_validation:
                ordre["statut"] = "en_attente"
                _journal(etat, f"Ordre en attente de ta validation : {ordre['sens']} {ordre['symbole']} {ordre['montant']:,.2f}.")
            else:
                _executer(etat, ordre)
            etat["ordres"].append(ordre)
            del etat["ordres"][:-500]
        _point_courbe(etat)
        _ecrire(etat)
    return {"analyse": a, "ordre": ordre}


def valider(ident, accepter):
    with _verrou:
        etat = charger()
        ordre = next((o for o in etat["ordres"] if o["id"] == ident and o["statut"] == "en_attente"), None)
        if not ordre:
            return None
        if accepter:
            ordre["prix"] = marche.bougies(ordre["symbole"], etat["reglages"]["intervalle"])["c"][-1]
            _executer(etat, ordre)
        else:
            ordre["statut"] = "refuse"
            ordre["erreur"] = "refusé par toi"
            _journal(etat, f"Tu as refusé l'ordre {ordre['sens']} {ordre['symbole']}.")
        _point_courbe(etat)
        _ecrire(etat)
        return ordre


def ordre_manuel(symbole, sens, montant, raison="Ordre manuel"):
    a = analyser(symbole, avec_graphique=False)
    with _verrou:
        etat = charger()
        ordre = {"id": uuid.uuid4().hex[:10], "date": time.time(), "symbole": symbole, "sens": sens,
                 "montant": round(float(montant), 2), "prix": a["prix"], "raison": raison, "moteur": "simulation",
                 "statut": "propose", "mode": etat["reglages"]["mode"]}
        if sens == "vente" and montant <= 0:
            pos = etat["portefeuille"]["positions"].get(symbole)
            ordre["montant"] = round(pos["qte"] * a["prix"], 2) if pos else 0
        _executer(etat, ordre)
        etat["ordres"].append(ordre)
        _point_courbe(etat)
        _ecrire(etat)
        return ordre


# ---------------------------------------------------------------- réglages et vue d'ensemble -------------

def modifier_reglages(champs):
    with _verrou:
        etat = charger()
        r = etat["reglages"]
        for cle in ("pilote", "validation"):
            if cle in champs:
                r[cle] = bool(champs[cle])
        for cle, (mini, maxi) in {"max_par_actif": (0.01, 1), "reserve_min": (0, 0.95), "stop_suiveur": (0.01, 0.5),
                                  "drawdown_max": (0.02, 0.8), "periode_min": (1, 1440)}.items():
            if cle in champs:
                r[cle] = min(maxi, max(mini, float(champs[cle])))
        if champs.get("intervalle") in marche.INTERVALLES:
            r["intervalle"] = champs["intervalle"]
        if champs.get("profondeur_auto") in ("quant", "debat"):
            r["profondeur_auto"] = champs["profondeur_auto"]
        for cle in ("modele_rapide", "modele_fort"):
            if champs.get(cle) in config.MODELES:
                r[cle] = champs[cle]
        if isinstance(champs.get("liste"), list):
            r["liste"] = [str(s).strip().upper() for s in champs["liste"] if str(s).strip()][:30]
        if isinstance(champs.get("moteurs"), dict):
            for k in r["moteurs"]:
                if k in champs["moteurs"]:
                    r["moteurs"][k] = bool(champs["moteurs"][k])
        if isinstance(champs.get("alertes"), dict):
            al = r.setdefault("alertes", dict(extras.SEUILS_ALERTES))
            for k in ("actif", "voix"):
                if k in champs["alertes"]:
                    al[k] = bool(champs["alertes"][k])
            for k, (mini, maxi) in {"portefeuille": (0.005, 0.5), "marche": (0.01, 0.9)}.items():
                if k in champs["alertes"]:
                    al[k] = min(maxi, max(mini, float(champs["alertes"][k])))
        if "objectif" in champs:
            o = champs["objectif"]
            if not o:
                r["objectif"] = None
            else:
                pct = min(100.0, max(0.5, float(o.get("pct", 5)))) / 100
                mois = int(min(36, max(1, float(o.get("mois", 3)))))
                r["objectif"] = {"pct": pct, "mois": mois, "debut": time.time(),
                                 "depart": capital.valeur_totale(etat["portefeuille"])}
        if champs.get("mode") == "reel":
            raise ValueError("Le mode réel n'est pas encore branché : il faudra connecter un exchange (clés API) "
                             "et chaque ordre demandera ta validation.")
        if champs.get("rearmer"):
            etat["portefeuille"]["coupe_circuit"] = False
            etat["portefeuille"]["sommet"] = capital.valeur_totale(etat["portefeuille"])
            _journal(etat, "Coupe-circuit réarmé.")
        if champs.get("reinitialiser"):
            capital_initial = float(champs.get("capital_initial") or r["capital_initial"])
            r["capital_initial"] = capital_initial
            etat["portefeuille"] = {"cash": capital_initial, "positions": {}, "sommet": capital_initial,
                                    "coupe_circuit": False, "debut": time.time()}
            etat["ordres"], etat["courbe"] = [], []
            _journal(etat, f"Portefeuille simulé remis à zéro avec {capital_initial:,.0f} {r['devise']}.")
        _ecrire(etat)
        return r


def vue():
    etat = charger()
    pf = etat["portefeuille"]
    total = capital.valeur_totale(pf)
    positions = [{"symbole": s, **p, "valeur": p["qte"] * p["prix"], "gain": p["qte"] * (p["prix"] - p["prix_moyen"]),
                  "gain_pct": p["prix"] / p["prix_moyen"] - 1, "part": p["qte"] * p["prix"] / total if total else 0}
                 for s, p in pf["positions"].items()]
    return {
        "reglages": etat["reglages"], "modeles_ia": {m: d["nom"] for m, d in config.MODELES.items()},
        "portefeuille": {"total": total, "cash": pf["cash"], "positions": positions, "sommet": pf.get("sommet", total),
                         "coupe_circuit": pf.get("coupe_circuit", False), "debut": pf.get("debut"),
                         "rendement": total / etat["reglages"]["capital_initial"] - 1},
        "ordres": etat["ordres"][-80:][::-1], "en_attente": [o for o in etat["ordres"] if o["statut"] == "en_attente"],
        "courbe": etat["courbe"][-1500:], "analyses": list(etat["analyses"].values()),
        "modeles": {k: {"date": m["date"], "neo": m["validation"]["neo_stats"], "garder": m["validation"]["garder_stats"]}
                    for k, m in etat["modeles"].items()},
        "decisions": etat["decisions"][-30:][::-1], "lecons": etat["lecons"][-20:][::-1],
        "journal": etat["journal"][-80:][::-1], "taches": taches_en_cours(), "dernier_tour": etat["dernier_tour"],
        "agents": [{"id": k, "nom": a["nom"], "icone": a["icone"], "source": a["source"], "role": a["role"]}
                   for k, a in ag.AGENTS.items()],
        "equipe": equipe(), "noms_defaut": NOMS_DEFAUT, "objectif": objectif_etat(etat),
        "suggestions": marche.SUGGESTIONS, "intervalles": marche.INTERVALLES,
        "autonome": autonome_mod.vue(etat),
        "fiabilite": etat.get("fiabilite", {}), "memoire_actifs": etat.get("memoire_actifs", {}),
        "horaires": {s: extras.ouvert(s) for s in set(etat["reglages"]["liste"]) | set(pf["positions"])},
        "apprendre": etat.get("apprendre", [])[-10:][::-1],
    }


def actualites(symbole):
    return extras.actualites(symbole, 6)


def comparaison():
    return extras.comparaison(charger())


def bilan(jours=7):
    return extras.bilan(charger(), jours)


def _lecon_cloture(c, modele):
    o = c.get("ouverture") or {}
    duree = (c["date"] - o["date"]) / 86400 if o.get("date") else None
    return neo_trader._appeler(
        modele, "Tu tires une leçon courte (2 à 3 phrases, en français simple) d'une position qui vient d'être fermée "
                "par les agents de trading (argent fictif) : ce qui a marché ou non, et ce qu'il faudra refaire ou "
                "éviter la prochaine fois sur cet actif." + neo_trader.SANS_OUTILS,
        f"Actif : {extras.nom(c['symbole'])} ({c['symbole']}). Gain ou perte : {c['gain']:+,.2f}. "
        + (f"Durée : {duree:.1f} jours. " if duree is not None else "")
        + f"Ouverte parce que : {o.get('raison', 'inconnu')}. Fermée parce que : {c['fermeture']}.",
        jetons=500, effort="low")


def taches_du_jour():
    """Toutes les heures : juger les avis des agents, tirer les leçons des positions fermées, la leçon du jour."""
    with _verrou:
        etat = charger()
        if "memoire_actifs" not in etat:                # première fois : reconstruite depuis l'historique
            etat["memoire_actifs"] = {}
            for o in etat["ordres"]:
                extras.memoriser_ordre(etat, o, cloture=False)
        extras.juger_avis(etat)
        _ecrire(etat)
    etat = charger()
    for c in [c for c in etat.get("clotures", []) if not c["faite"]][:2]:
        try:
            texte = _lecon_cloture(c, etat["reglages"]["modele_rapide"])
        except Exception as e:
            print("Néo Trading — leçon de clôture impossible :", e)
            continue
        with _verrou:
            e2 = charger()
            for x in e2.get("clotures", []):
                if x["symbole"] == c["symbole"] and x["date"] == c["date"]:
                    x["faite"] = True
            e2["lecons"].append({"date": time.time(), "symbole": c["symbole"], "texte": texte,
                                 "rendement": None, "type": "cloture"})
            del e2["lecons"][:-60]
            _ecrire(e2)
    etat = charger()
    derniere = (etat.get("apprendre") or [{"date": 0}])[-1]["date"]
    actif = etat["reglages"]["pilote"] or autonome_mod.etat_autonome(etat)["actif"]
    if actif and time.time() - derniere > 20 * 3600 and time.localtime().tm_hour >= 17:
        try:
            l = extras.lecon_du_jour(etat, neo_trader._appeler, etat["reglages"]["modele_rapide"])
        except Exception as e:
            print("Néo Trading — leçon du jour impossible :", e)
            return
        with _verrou:
            e2 = charger()
            e2.setdefault("apprendre", []).append(l)
            del e2["apprendre"][:-60]
            _journal(e2, f"Leçon du jour : {l['titre']}")
            _ecrire(e2)


def verifier_alertes():
    with _verrou:
        etat = charger()
        messages = extras.alertes_a_lancer(etat)
        if messages:
            for m in messages:
                _journal(etat, "Alerte : " + m, "alerte")
            _ecrire(etat)
    if messages:
        from neo import evenements
        voix = etat["reglages"]["alertes"].get("voix")
        for m in messages:
            evenements.emettre("info", message="📈 Néo Trading : " + m)
            if voix and annonceur:
                threading.Thread(target=annonceur, args=(m,), daemon=True).start()


# ---------------------------------------------------------------- le mode autonome -------------------------

def autonome_activer(actif=None, bornes=None):
    return autonome_mod.activer(sys.modules[__name__], actif, bornes)


def autonome_maintenant(quoi):
    return autonome_mod.maintenant(sys.modules[__name__], "choix" if quoi == "choix" else "reunion")


# ---------------------------------------------------------------- la salle des agents ----------------------

def salle_vue(depuis=0):
    etat = charger()
    return {"messages": [m for m in etat["salle"]["messages"] if m["date"] > depuis],
            "parametres": etat["salle"]["parametres"],
            "participants": {k: {"nom": a["nom"], "couleur": a["couleur"], "icone": a.get("icone")}
                             for k, a in salle.PARTICIPANTS.items()},
            "en_cours": [t for t in taches_en_cours() if t["type"] == "salle"]}


def salle_parametres(brut):
    with _verrou:
        etat = charger()
        etat["salle"]["parametres"] = salle.parametres_propres(brut, etat["salle"]["parametres"])
        _ecrire(etat)
        return etat["salle"]["parametres"]


def salle_vider():
    with _verrou:
        etat = charger()
        etat["salle"]["messages"] = []
        _ecrire(etat)


def _salle_ajouter(auteur, texte, **extra):
    with _verrou:
        etat = charger()
        m = {"id": uuid.uuid4().hex[:8], "date": time.time(), "auteur": auteur, "texte": texte, **extra}
        etat["salle"]["messages"].append(m)
        del etat["salle"]["messages"][:-400]
        _ecrire(etat)
        return m


def _salle_tour(intervenants, etape, consigne_tour="", symbole=None):
    etat = charger()
    p = dict(etat["salle"]["parametres"])
    if symbole:
        p["symbole"] = symbole
    r = etat["reglages"]
    autonome = autonome_mod.etat_autonome(etat)["actif"]
    a = analyser(p["symbole"], r["intervalle"], avec_graphique=False)
    rapport = quant.rapport_technique(a)
    for k, agent in enumerate(intervenants):
        etape(f"{salle.PARTICIPANTS[agent]['nom']} parle", (k + 0.5) / len(intervenants))
        _taches_courante_parle(agent)
        etat = charger()
        try:
            texte = salle.repondre(agent, etat["salle"]["messages"], p, rapport, _portefeuille_texte(etat, p["symbole"]),
                                   r["modele_rapide"], r["modele_fort"], consigne_tour)
        except Exception as e:
            _salle_ajouter("systeme", f"{salle.PARTICIPANTS[agent]['nom']} n'a pas pu répondre : {e}")
            continue
        ordre = None
        if agent == "neo":
            total = capital.valeur_totale(etat["portefeuille"])
            ordre, texte = salle.lire_ordre(texte, p["symbole"], a["prix"], p["budget"], etat["portefeuille"]["cash"])
            if ordre:
                pos = etat["portefeuille"]["positions"].get(p["symbole"])
                if ordre["sens"] == "vente":
                    valeur = pos["qte"] * a["prix"] if pos else 0
                    ordre["montant"] = round(valeur if ordre["montant"] <= 0 else min(ordre["montant"], valeur), 2)
                if ordre["montant"] < 1:
                    ordre = None
                else:
                    ordre["mode"] = r["mode"]
                    ordre["montant"] = min(ordre["montant"], r["max_par_actif"] * total)
                    with _verrou:
                        e2 = charger()
                        if autonome and not e2["portefeuille"].get("coupe_circuit"):
                            ordre["statut"] = "propose"           # mode autonome : il agit sans attendre
                            ordre["raison"] = "Décidé par Néo Trader IA dans la salle des agents (mode autonome)"
                            _executer(e2, ordre)
                            _point_courbe(e2)
                        else:
                            _journal(e2, f"Salle des agents : Néo Trader IA propose {ordre['sens']} {ordre['symbole']} "
                                         f"{ordre['montant']:,.2f} — en attente de ta validation.")
                        e2["ordres"].append(ordre)
                        _ecrire(e2)
        _salle_ajouter(agent, texte, ordre=ordre["id"] if ordre else None,
                       ordre_resume=f"{ordre['sens']} {ordre['symbole']} {ordre['montant']:,.2f}" if ordre else None)


def _taches_courante_parle(agent):
    for t in _taches.values():
        if t["type"] == "salle" and t["statut"] == "en_cours":
            t["parle"] = agent


def salle_message(texte):
    etat = charger()
    p = etat["salle"]["parametres"]
    cibles = salle.mentions(texte)
    intervenants = cibles or [x for x in salle.ORDRE_DEFAUT if x in p["participants"]] or ["neo"]
    if "actualites" in p["participants"] and not cibles:
        intervenants.insert(0, "actualites")
    _salle_ajouter("toi", texte)
    return _lancer("salle", p["symbole"], lambda etape: _salle_tour(intervenants, etape))


def salle_discuter():
    """Les agents parlent entre eux, sans toi, pendant le nombre de tours choisi."""
    etat = charger()
    p = etat["salle"]["parametres"]
    intervenants = [x for x in salle.ORDRE_DEFAUT if x in p["participants"]] or ["neo"]
    if "actualites" in p["participants"]:
        intervenants.insert(0, "actualites")

    def tours(etape):
        for t in range(p["tours"]):
            _salle_tour(intervenants, lambda texte, part: etape(f"Tour {t + 1}/{p['tours']} · {texte}", (t + part) / p["tours"]),
                        "Discussion entre agents : réagis à ce que viennent de dire les autres, contredis-les si besoin, "
                        "et fais avancer la réflexion vers une décision." if t or charger()["salle"]["messages"] else
                        "Ouvre la discussion entre agents sur l'actif, selon ton rôle.")
    return _lancer("salle", p["symbole"], tours)


# ---------------------------------------------------------------- le pilote automatique -------------------

def tour_complet():
    """Un tour du pilote : pour chaque actif suivi, ré-entraîner si besoin, débattre si demandé, décider."""
    etat = charger()
    r = etat["reglages"]
    for symbole in r["liste"]:
        if not charger()["reglages"]["pilote"]:
            break
        try:
            m = etat["modeles"].get(_cle(symbole, r["intervalle"]))
            if not m or time.time() - m["date"] > AGE_MAX_MODELE:
                _entrainer(symbole, r["intervalle"], lambda *a: None)
            if r["profondeur_auto"] == "debat" and not _debat_frais(charger(), symbole, r["intervalle"]):
                _debattre(symbole, r["intervalle"], lambda *a: None)
            decider(symbole, r["intervalle"])
        except Exception as e:
            with _verrou:
                e2 = charger()
                _journal(e2, f"Pilote : {symbole} ignoré ce tour-ci ({e})", "alerte")
                _ecrire(e2)
    with _verrou:
        etat = charger()
        etat["dernier_tour"] = time.time()
        _ecrire(etat)


def boucle():
    """Tourne en fond pendant que Néo est lancé."""
    derniere_reflexion = derniere_heure = 0
    while True:
        try:
            verifier_alertes()
            if time.time() - derniere_heure > 3600:
                derniere_heure = time.time()
                taches_du_jour()
            etat = charger()
            r = etat["reglages"]
            autonome_mod.cycle(sys.modules[__name__])
            etat = charger()
            r = etat["reglages"]
            if r["pilote"] and time.time() - etat.get("dernier_tour", 0) >= r["periode_min"] * 60:
                tour_complet()
            if time.time() - derniere_reflexion > 3600:
                derniere_reflexion = time.time()
                reflechir_decisions()
        except Exception:
            traceback.print_exc()
        time.sleep(30)
