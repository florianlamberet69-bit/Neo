"""L'orchestrateur : pour chaque demande, il choisit l'IA la moins chère qui fera bien le travail.

Trois niveaux (jamais au-dessus de l'IA choisie dans l'interface) :
  - rapide  : commandes, politesses, bavardage court      → Haiku
  - courant : questions et conversation de tous les jours  → Sonnet
  - expert  : analyser, rédiger, coder, comparer, planifier, longues demandes, « réfléchis bien »
                                                           → l'IA choisie (Opus, Fable…)

Le cache compte : chaque IA garde son propre cache des consignes (~16 000 tokens, valable 5 minutes).
Changer d'IA oblige à le réécrire chez la nouvelle (1,25 × le prix d'envoi). L'orchestrateur ne descend donc
d'un niveau que si c'est vraiment moins cher, cache compris (voir _vaut_le_coup).
Chaque décision est annoncée (événement « orchestration ») et comptée dans data/orchestrateur.json.
"""
import collections
import re
import threading
import time
import unicodedata
from datetime import datetime

from neo import config, consommation, evenements, memoire, routage

FICHIER = config.DOSSIER_DATA / "orchestrateur.json"
MODELE_COURANT = "claude-sonnet-5-5"
DUREE_CACHE = 300                 # secondes : un cache non relu pendant 5 minutes disparaît
SORTIE_ESTIMEE = 450              # tokens de réponse typiques (texte + réflexion)

# Ce qui demande la meilleure IA (comparé sans accents ni majuscules)
EXPERT = re.compile(
    r"\b(analyse|analyser|compare|comparer|redige|rediger|ecris|ecrire|code|coder|programme|script|debug"
    r"|bug|corrige|corriger|planifie|planifier|strategie|plan d|demontre|prouve|resous|calcule|calculer"
    r"|traduis|traduire|resume|resumer|synthese|explique en detail|en detail|reflechis|reflechir|approfondi"
    r"|argumente|dissertation|lettre|mail|courrier|contrat|juridique|medical|fiscal|impots|investissement"
    r"|optimise|architecture|algorithme|equation|mathemat|histoire complete|raconte une histoire)\b")
MOTS_EXPERT = 45                  # une demande très longue mérite la meilleure IA

_verrou = threading.Lock()
_derniere_utilisation = {}        # modèle → moment de son dernier appel (son cache est-il encore chaud ?)
_taille_prefixe = 18000           # tokens du début de la demande (consignes + conversation), mis à jour à chaque réponse


def _normaliser(texte):
    texte = unicodedata.normalize("NFD", (texte or "").lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


# À l'oral, une phrase de conversation (sans vraie tâche) va directement à l'IA la plus rapide : la réponse
# commence en 1 à 2 s au lieu de 5. Une vraie tâche (recherche, création, calcul, agenda...) va à une IA plus forte.
TACHE_LOURDE = re.compile(
    r"\b(cherch|recherch|internet|web|actualit|nouvelles|informations|infos?\b|meteo|temps qu|bourse|trading|"
    r"action|cours|calcul|analys|expliqu|resum|histoire|conte\b|racont|invent|ecri|redige|code|programm|compar|"
    r"pourquoi|comment (faire|fonctionne|marche)|plan\b|strateg|conseil|agenda|rendez|rappel|note|fiche|"
    r"souvenir|enregistr|cree|ajoute|modifie|supprime|envoie|traduis|prix|combien)")


def conversation_orale(question):
    """True si c'est une phrase de conversation (pas une tâche) : l'IA la plus rapide suffit."""
    from neo import developpeur
    texte = _normaliser(question)
    return 0 < len(texte.split()) <= developpeur.valeur("mots_oral_max") and not TACHE_LOURDE.search(texte)


def niveau(question):
    """« rapide », « courant » ou « expert »."""
    if routage.est_simple(question):
        return "rapide"
    texte = _normaliser(question)
    if len(texte.split()) > MOTS_EXPERT or EXPERT.search(texte):
        return "expert"
    return "courant"


def _prix(modele):
    return config.MODELES[modele]["prix"]       # (envoi, réception, cache lu) en $ par million de tokens


def _cache_chaud(modele, maintenant):
    return maintenant - _derniere_utilisation.get(modele, -1e9) < DUREE_CACHE


def _cout(modele, chaud):
    """Coût estimé d'une réponse : relire (ou réécrire) le début de la demande, puis écrire la réponse."""
    envoi, reception, cache = _prix(modele)
    prefixe = _taille_prefixe * (cache if chaud else envoi * 1.25)
    return (prefixe + SORTIE_ESTIMEE * reception) / 1e6


def _vaut_le_coup(cible, actuel, maintenant):
    """Passer de l'IA « actuel » (cache chaud) à « cible » est-il moins cher, réécriture du cache comprise ?"""
    return _cout(cible, _cache_chaud(cible, maintenant)) < _cout(actuel, True)


def _plus_cher(a, b):
    return _prix(a)[1] > _prix(b)[1]


# Le conseiller (outil advisor, bêta) : une IA économique (l'exécutant) fait le travail et consulte, quand elle
# le juge utile, une IA plus forte qui lit toute la conversation et lui donne un plan. Ça ne vaut le coup que si
# l'écart entre les deux est grand (Haiku conseillé par Sonnet / Opus / Fable) ; Sonnet et Opus sont trop proches.
BETA_CONSEILLER = "advisor-tool-2026-03-01"
EFFORT_AVEC_CONSEILLER = "medium"
CONSEILS_MAX = 2                  # consultations au maximum par demande
# Exécutant → conseillers acceptés par l'API (tableau officiel, limité aux IA de Néo)
PAIRES_CONSEILLER = {
    "claude-haiku-5-5": {"claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5"},
    "claude-sonnet-5-5": {"claude-fable-5-2", "claude-opus-5-5"},
    "claude-opus-5-5": {"claude-fable-5-2"},
}
ECART_MIN = 5                     # le conseiller doit coûter au moins 5 fois plus cher (sinon, pas la peine)


_panne_conseiller = None          # l'API a refusé le conseiller : on s'en passe jusqu'au redémarrage


def conseiller_en_panne(raison):
    global _panne_conseiller
    _panne_conseiller = raison[:200]
    print(f"(Conseiller désactivé pour cette session : {_panne_conseiller})")
    evenements.emettre("avertissement", message="Le conseiller (outil advisor) a été refusé par l'API : "
                                                 "Néo continue sans lui pour cette session.")


# ---------- Les réglages (panneau « Orchestrateur » de l'interface, ou en le demandant à Néo) ----------
# mode : « auto » (l'orchestrateur décide), « rapide » (toujours Haiku), « courant » (toujours Sonnet),
#        « choisie » (toujours l'IA choisie : orchestrateur coupé). conseiller : True / False.
MODES = {"auto": "automatique", "rapide": "toujours Haiku", "courant": "toujours Sonnet",
         "choisie": "toujours l'IA choisie"}
_decisions = collections.deque(maxlen=30)   # les dernières décisions (pour le panneau)


def reglages():
    r = memoire._lire(config.FICHIER_REGLAGES)
    o = (r if isinstance(r, dict) else {}).get("orchestrateur") or {}
    mode = o.get("mode") if o.get("mode") in MODES else "auto"
    return {"mode": mode, "conseiller": o.get("conseiller", True) is not False,
            "vocal_haiku": o.get("vocal_haiku") is True}


def regler(mode=None, conseiller=None, vocal_haiku=None):
    """Change le mode et/ou le conseiller. Renvoie (réglages, erreur)."""
    if mode is not None and mode not in MODES:
        return None, "Mode inconnu : auto, rapide, courant ou choisie."
    with _verrou:
        r = memoire._lire(config.FICHIER_REGLAGES)
        r = r if isinstance(r, dict) else {}
        o = dict(r.get("orchestrateur") or {})
        if mode is not None:
            o["mode"] = mode
        if conseiller is not None:
            o["conseiller"] = bool(conseiller)
        if vocal_haiku is not None:
            o["vocal_haiku"] = bool(vocal_haiku)
        r["orchestrateur"] = o
        memoire._ecrire(config.FICHIER_REGLAGES, r)
    evenements.emettre("orchestrateur_modifie")
    return reglages(), None


def decrire():
    """L'état en une phrase (pour Néo)."""
    r, s = reglages(), resume()
    n = s.get("niveaux", {})
    texte = (f"Mode : {MODES[r['mode']]} ; conseiller {'activé' if r['conseiller'] else 'désactivé'} ; "
             f"à l'oral, questions courantes : {'Haiku + conseiller' if r['vocal_haiku'] else 'Sonnet'}"
             + (f" (refusé par l'API pour cette session : {_panne_conseiller})" if _panne_conseiller else "") + ". "
             f"Depuis le début : {n.get('rapide', 0)} petites demandes, {n.get('courant', 0)} courantes, "
             f"{n.get('expert', 0)} exigeantes ; {s.get('conseils', 0)} consultations du conseiller ; "
             f"économie estimée {s['economie_pourcent']} %.")
    if _decisions:
        d = _decisions[-1]
        texte += f" Dernière décision : {d['ia']} ({d['raison']})."
    return texte


def conseiller(executant, modele_fort):
    """L'IA à consulter pour cette demande, ou None (désactivé, paire refusée par l'API, écart trop faible)."""
    if _panne_conseiller or not reglages()["conseiller"] or not getattr(config, "CONSEILLER", True) or executant not in config.MODELES or modele_fort not in config.MODELES:
        return None
    if modele_fort not in PAIRES_CONSEILLER.get(executant, set()):
        return None
    return modele_fort if _prix(modele_fort)[1] >= ECART_MIN * _prix(executant)[1] else None


def outil_conseiller(modele):
    return {"type": "advisor_20260301", "name": "advisor", "model": modele, "max_uses": CONSEILS_MAX,
            "max_tokens": 2000, "caching": {"type": "ephemeral", "ttl": "5m"}}


def compter_conseil(modele, resultat):
    """Compte les consultations (pour savoir si l'IA économique consulte vraiment)."""
    with _verrou:
        stats = memoire._lire(FICHIER)
        stats = stats if isinstance(stats, dict) else {}
        cle = "conseils_echoues" if resultat == "advisor_tool_result_error" else "conseils"
        stats[cle] = stats.get(cle, 0) + 1
        memoire._ecrire(FICHIER, stats)
        if _decisions:
            _decisions[-1]["conseils"] = _decisions[-1].get("conseils", 0) + 1
    evenements.emettre("orchestrateur_modifie")


def choisir(question, modele_choisi, vocal=False):
    """Renvoie (modèle, niveau, raison). À l'écrit, une question courante va à Haiku conseillé par l'IA choisie
    (si l'écart le justifie) ; à l'oral, à Sonnet (une consultation ajouterait plusieurs secondes d'attente)."""
    mode = reglages()["mode"]
    if not getattr(config, "ORCHESTRATEUR", True) or modele_choisi not in config.MODELES or mode == "choisie":
        return modele_choisi, niveau(question), "orchestrateur coupé : toujours l'IA choisie"
    n = niveau(question)
    if mode in ("rapide", "courant"):                 # mode imposé (sans dépasser l'IA choisie)
        impose = config.MODELE_RAPIDE if mode == "rapide" else MODELE_COURANT
        if impose not in config.MODELES or _plus_cher(impose, modele_choisi):
            impose = modele_choisi
        raison = f"mode « {MODES[mode]} »"
        if impose == config.MODELE_RAPIDE and n != "rapide" and conseiller(impose, modele_choisi):
            raison += f", conseillé au besoin par {config.MODELES[modele_choisi]['nom']}"
        return impose, n, raison
    cible = {"rapide": config.MODELE_RAPIDE, "courant": MODELE_COURANT, "expert": modele_choisi}[n]
    if n == "courant" and (not vocal or reglages()["vocal_haiku"]) and conseiller(config.MODELE_RAPIDE, modele_choisi):
        cible = config.MODELE_RAPIDE
    if cible not in config.MODELES or _plus_cher(cible, modele_choisi):
        cible = modele_choisi                       # jamais au-dessus de l'IA choisie
    raison = {"rapide": "petite demande", "courant": "question courante", "expert": "demande exigeante"}[n]
    if cible == config.MODELE_RAPIDE and n == "courant":
        raison += f", conseillée au besoin par {config.MODELES[modele_choisi]['nom']}"
    if vocal and n == "courant" and conversation_orale(question) and not _plus_cher(config.MODELE_RAPIDE, modele_choisi):
        cible, raison = config.MODELE_RAPIDE, "conversation à l'oral : l'IA la plus rapide"
    maintenant = time.monotonic()
    with _verrou:
        # Le cache de l'IA du tour précédent est encore chaud : on n'en change que si ça coûte moins cher
        recent = max(_derniere_utilisation, key=_derniere_utilisation.get, default=None)
        # (seulement pour éviter de descendre : jamais on ne garde une IA moins forte que celle visée)
        # (jamais à l'oral : là, chaque seconde compte plus que quelques centimes)
        if (not vocal and recent and recent != cible and recent in config.MODELES and _cache_chaud(recent, maintenant)
                and _plus_cher(recent, cible) and not _plus_cher(recent, modele_choisi)
                and not _vaut_le_coup(cible, recent, maintenant)):
            cible, raison = recent, raison + " — on garde l'IA dont le cache est chaud (moins cher)"
    return cible, n, raison


def noter(modele, niveau_choisi, modele_choisi, usage):
    """Après la réponse : le cache de ce modèle est chaud, la taille du début de demande, et les économies."""
    global _taille_prefixe
    with _verrou:
        _derniere_utilisation[modele] = time.monotonic()
        if usage is not None:
            lu = (getattr(usage, "cache_read_input_tokens", 0) or 0) + (getattr(usage, "cache_creation_input_tokens", 0) or 0)
            total = lu + (getattr(usage, "input_tokens", 0) or 0)
            if total > 1000:
                _taille_prefixe = total
        if usage is None or modele not in config.MODELES or modele_choisi not in config.MODELES:
            return
        t = {"envoyes": getattr(usage, "input_tokens", 0) or 0, "recus": getattr(usage, "output_tokens", 0) or 0,
             "cache_lu": getattr(usage, "cache_read_input_tokens", 0) or 0,
             "cache_ecrit": getattr(usage, "cache_creation_input_tokens", 0) or 0}
        reel = consommation._cout_dollars(modele, t)
        sans = consommation._cout_dollars(modele_choisi, t)   # (approximation : même usage avec l'IA choisie)
        stats = memoire._lire(FICHIER)
        stats = stats if isinstance(stats, dict) else {}
        par_niveau = stats.setdefault("niveaux", {})
        par_niveau[niveau_choisi] = par_niveau.get(niveau_choisi, 0) + 1
        stats["cout_reel"] = round(stats.get("cout_reel", 0) + reel, 6)
        stats["cout_sans_orchestrateur"] = round(stats.get("cout_sans_orchestrateur", 0) + sans, 6)
        memoire._ecrire(FICHIER, stats)


def etat_complet():
    """Pour le panneau : réglages, chiffres, dernières décisions."""
    return {"reglages": reglages(), "modes": MODES, "resume": resume(), "decisions": list(_decisions)[::-1],
            "panne_conseiller": _panne_conseiller}


def resume():
    stats = memoire._lire(FICHIER)
    stats = stats if isinstance(stats, dict) else {}
    reel, sans = stats.get("cout_reel", 0), stats.get("cout_sans_orchestrateur", 0)
    return {**stats, "economie_dollars": round(sans - reel, 4),
            "economie_pourcent": round(100 * (sans - reel) / sans, 1) if sans else 0}


def annoncer(modele, niveau_choisi, raison, question=None):
    _decisions.append({"quand": datetime.now().strftime("%H:%M"), "ia": config.MODELES.get(modele, {}).get("nom", modele),
                       "modele": modele, "niveau": niveau_choisi, "raison": raison,
                       "question": (question or "")[:90], "conseils": 0})
    evenements.emettre("orchestration", modele=modele, ia=config.MODELES.get(modele, {}).get("nom", modele),
                       niveau=niveau_choisi, raison=raison)
