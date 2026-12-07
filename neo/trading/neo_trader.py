"""Néo Trader IA : le cerveau central de Néo Trading.

Il écoute les agents quantitatifs (quant.py) et, pour une « analyse profonde », fait débattre une équipe d'IA dont les
rôles et les consignes sont repris de TradingAgents (Tauric Research, licence Apache 2.0, version 0.5.2 ; traduits en
français et adaptés — voir LICENCES-TRADING.md) :

  analyste des actualités (recherche web) → chercheur haussier ⇄ chercheur baissier → responsable de la recherche
  → trader → débat du risque (agressif, conservateur, neutre) → Néo Trader IA tranche, comme le « Portfolio Manager ».

Comme dans TradingAgents, les rôles de débat utilisent l'IA rapide (« quick thinking ») et les décideurs l'IA forte
(« deep thinking »). Après coup, le « Reflector » de TradingAgents relit chaque décision une fois le résultat connu et
en tire une leçon courte, réinjectée dans les décisions suivantes : c'est ainsi que l'équipe IA s'entraîne.
"""
import json
import re
import time

import anthropic

from neo import consommation

LANGUE = " Réponds en français."
SANS_OUTILS = " Tu n'as accès à aucun outil : appuie-toi uniquement sur les informations fournies."
NOTES = {"Buy": 1.0, "Overweight": 0.5, "Hold": 0.0, "Underweight": -0.5, "Sell": -1.0}
NOMS_NOTES = {"Buy": "Acheter", "Overweight": "Renforcer", "Hold": "Conserver", "Underweight": "Alléger", "Sell": "Vendre"}
RECHERCHE_WEB = {"type": "web_search_20250305", "name": "web_search", "max_uses": 3}


def _appeler(modele, consigne, message, recherche=False, jetons=1400, effort=None):
    """Un appel à Claude. Sur les modèles Claude 5, la réflexion (« thinking ») est toujours active et compte dans
    max_tokens : on laisse donc une large marge (la longueur de la réponse est fixée par la consigne), et on règle
    la profondeur avec l'effort — faible pour les rôles qui débattent, moyen pour ceux qui décident."""
    client = anthropic.Anthropic()
    parametres = {"model": modele, "max_tokens": max(16000, jetons), "system": consigne,
                  "messages": [{"role": "user", "content": message}],
                  "output_config": {"effort": effort or ("low" if jetons <= 900 else "medium")}}
    if recherche:
        parametres["tools"] = [RECHERCHE_WEB]
    reponse = client.messages.create(**parametres)
    consommation.enregistrer(modele, reponse.usage)
    if reponse.stop_reason == "refusal":
        return "(L'IA a refusé de répondre à cette demande.)"
    texte = "".join(b.text for b in reponse.content if getattr(b, "type", "") == "text").strip()
    return texte or "(réponse vide)"


def _contexte(symbole, type_actif):
    nature = "l'action" if type_actif in ("action", "etf") else "l'actif"
    return (f"L'instrument analysé est {symbole} ({type_actif}). Date : {time.strftime('%Y-%m-%d %H:%M')}. "
            f"Conserve exactement ce symbole dans tout ce que tu écris."), nature


# ---------------------------------------------------------------- les rôles (TradingAgents) ------------------

def analyste_actualites(symbole, type_actif, modele):
    """news_analyst + sentiment_analyst de TradingAgents, en un seul rôle (avec la recherche web d'Anthropic)."""
    contexte, _ = _contexte(symbole, type_actif)
    consigne = ("Tu es un chercheur d'actualités chargé d'analyser les nouvelles récentes et les tendances des 7 derniers "
                "jours. Écris un rapport complet sur l'état du monde utile au trading et à la macroéconomie, et sur le "
                "sentiment autour de l'instrument (réseaux sociaux, presse). Donne des analyses précises et exploitables, "
                "avec les faits et leurs dates ; ne cite aucun chiffre que tes recherches ne confirment pas. "
                "Rapporte ce que tes sources disent : un autre agent décide de l'opération. "
                "Termine par une ligne exactement de la forme « SENTIMENT: x » avec x entre -1 (très négatif) et 1 "
                "(très positif)." + LANGUE)
    texte = _appeler(modele, consigne, contexte + " Fais tes recherches et écris le rapport.", recherche=True, jetons=1800)
    m = re.search(r"SENTIMENT\s*:\s*(-?\d+(?:[.,]\d+)?)", texte)
    sentiment = max(-1.0, min(1.0, float(m.group(1).replace(",", ".")))) if m else 0.0
    return re.sub(r"\n?SENTIMENT\s*:.*$", "", texte).strip(), sentiment


def chercheur(camp, symbole, type_actif, rapports, historique, adversaire, modele):
    """bull_researcher / bear_researcher de TradingAgents."""
    contexte, nature = _contexte(symbole, type_actif)
    if camp == "haussier":
        role = (f"Tu es l'analyste haussier, qui plaide pour investir dans {nature}. Construis un argumentaire solide, "
                "fondé sur les faits, qui met en avant le potentiel de hausse, les avantages et les indicateurs positifs. "
                "Points clés : potentiel de croissance ; avantages compétitifs ; indicateurs positifs (tendances, "
                "actualités favorables) ; contre-arguments : analyse de façon critique l'argument baissier avec des "
                "données précises et montre pourquoi la position haussière est plus solide ; engagement : débats de "
                "façon conversationnelle, en répondant directement aux points de l'analyste baissier.")
    else:
        role = (f"Tu es l'analyste baissier, qui plaide contre l'investissement dans {nature}. Présente un argumentaire "
                "raisonné qui met en avant les risques, les difficultés et les indicateurs négatifs. Points clés : "
                "risques et défis ; faiblesses ; indicateurs négatifs (données, tendances, actualités défavorables) ; "
                "contre-arguments : analyse de façon critique l'argument haussier et expose ses faiblesses ou son "
                "optimisme excessif ; engagement : débats de façon conversationnelle, en répondant directement à "
                "l'analyste haussier.")
    message = (f"{contexte}\nRapport technique du marché :\n{rapports['technique']}\n\nRapport d'actualités et de "
               f"sentiment :\n{rapports['actualites'] or 'non disponible'}\n\nHistorique du débat :\n{historique or '(début)'}\n\n"
               f"Dernier argument de l'adversaire :\n{adversaire or '(aucun : ouvre le débat)'}\n\n"
               "Livre un argument convaincant en 200 mots au plus.")
    return _appeler(modele, role + SANS_OUTILS + LANGUE, message, jetons=700)


def responsable_recherche(symbole, type_actif, historique, modele):
    """research_manager de TradingAgents."""
    contexte, _ = _contexte(symbole, type_actif)
    consigne = ("En tant que responsable de la recherche et arbitre du débat, évalue de façon critique ce tour de débat "
                "et livre un plan d'investissement clair et exploitable pour le trader.\n"
                "Échelle (utilise exactement une note) : Buy (forte conviction haussière), Overweight (vue constructive, "
                "augmenter progressivement), Hold (vue équilibrée), Underweight (prudence, alléger), Sell (forte "
                "conviction baissière, sortir ou éviter).\n"
                "Le débat contient toujours des arguments opposés ; trancher est ton travail, donc le conflit seul n'est "
                "pas une raison de choisir Hold. Engage-toi du côté le plus solide, proportionnellement à la netteté de "
                "sa victoire. Choisis Hold seulement si les éléments restent équilibrés après cette pesée, ou trop minces. "
                "Juge les arguments sur le fond, quel que soit l'ordre de parole.\n"
                "Écris, dans cet ordre : « Recommandation : <note> » seule sur la première ligne ; la justification ; "
                "les actions stratégiques pour le trader." + SANS_OUTILS + LANGUE)
    return _appeler(modele, consigne, f"{contexte}\nHistorique du débat :\n{historique}", jetons=900, effort="medium")


def trader(symbole, type_actif, technique, plan, portefeuille, modele):
    """trader de TradingAgents."""
    contexte, _ = _contexte(symbole, type_actif)
    consigne = ("Tu es un agent de trading qui analyse les données du marché pour prendre des décisions d'investissement. "
                "Sur la base de ton analyse, donne une recommandation précise : acheter, vendre ou conserver. Fonde les "
                "niveaux de prix concrets (entrée, stop-loss, taille de position) sur la structure de prix du rapport "
                "technique — prix actuel, supports/résistances, ATR, volatilité — et utilise le plan de recherche pour "
                "la direction. Donne l'entrée et le stop-loss en niveaux de prix absolus, jamais en pourcentage."
                + SANS_OUTILS + LANGUE)
    message = (f"{contexte}\nRapport technique :\n{technique}\n\nPortefeuille :\n{portefeuille}\n\nPlan d'investissement "
               f"proposé :\n{plan}\n\nÉcris, dans cet ordre : « Action : Buy / Hold / Sell » seule sur la première ligne "
               "(Overweight compte comme Buy, Underweight comme Sell) ; le raisonnement ; Prix d'entrée, Stop-loss, "
               "Taille de position quand tu peux les chiffrer.")
    return _appeler(modele, consigne, message, jetons=700)


ROLES_RISQUE = {
    "agressif": "En tant qu'analyste du risque agressif, tu défends activement les opportunités à fort rendement et fort "
                "risque. Concentre-toi sur le potentiel de hausse, même avec un risque élevé ; réponds point par point "
                "aux analystes conservateur et neutre et montre où leur prudence fait manquer des opportunités.",
    "conservateur": "En tant qu'analyste du risque conservateur, ton objectif premier est de protéger le capital, de "
                    "limiter la volatilité et d'assurer une croissance régulière. Examine de façon critique les éléments "
                    "risqués de la décision du trader et contre les analystes agressif et neutre en montrant les menaces "
                    "qu'ils négligent.",
    "neutre": "En tant qu'analyste du risque neutre, apporte une perspective équilibrée en pesant les bénéfices et les "
              "risques de la décision du trader. Conteste les analystes agressif et conservateur là où chacun est trop "
              "optimiste ou trop prudent, et défends une stratégie modérée et durable.",
}


def analyste_risque(position, symbole, type_actif, technique, decision_trader, portefeuille, historique, modele):
    """aggressive_debator / conservative_debator / neutral_debator de TradingAgents."""
    contexte, _ = _contexte(symbole, type_actif)
    message = (f"Décision du trader :\n{decision_trader}\n\n{contexte}\nPortefeuille :\n{portefeuille}\n"
               f"Rapport technique :\n{technique}\n\nHistorique de la discussion :\n{historique or '(début)'}\n\n"
               "S'il n'y a encore aucune réponse des autres points de vue, présente ton propre argument. "
               "Débats et persuade, sans mise en forme particulière, en 150 mots au plus.")
    return _appeler(modele, ROLES_RISQUE[position] + SANS_OUTILS + LANGUE, message, jetons=500)


def decideur_final(symbole, type_actif, plan, proposition, historique_risque, portefeuille, lecons, quant_resume, modele):
    """portfolio_manager de TradingAgents : c'est le rôle de Néo Trader IA."""
    contexte, _ = _contexte(symbole, type_actif)
    lignes_lecons = ("Leçons tirées de tes décisions passées :\n" + "\n".join(f"- {l}" for l in lecons)) if lecons else ""
    consigne = ("Tu es Néo Trader IA, le gérant qui synthétise le débat des analystes du risque et rend la décision de "
                "trading finale.\nÉchelle (utilise exactement une note) : Buy (forte conviction d'entrer ou de renforcer), "
                "Overweight (perspective favorable, augmenter progressivement), Hold (garder la position, aucune "
                "action), Underweight (réduire l'exposition, prendre une partie des gains), Sell (sortir ou ne pas entrer).\n"
                "Fonde chaque conclusion sur des éléments précis des analystes. Le débat contient toujours des positions "
                "opposées ; trancher est ton travail, le conflit seul n'est pas une raison de choisir Hold. Choisis Hold "
                "seulement si les éléments restent équilibrés après la pesée, ou trop minces. Tiens compte aussi du "
                "consensus de tes agents quantitatifs, jugés sur des données qu'ils n'avaient jamais vues."
                + SANS_OUTILS + LANGUE)
    message = (f"{contexte}\n{portefeuille}\n\nConsensus des agents quantitatifs : {quant_resume}\n\n"
               f"Plan du responsable de la recherche :\n{plan}\n\nProposition du trader :\n{proposition}\n\n{lignes_lecons}\n\n"
               f"Débat des analystes du risque :\n{historique_risque}\n\n"
               "Écris, dans cet ordre : « Note : <Buy|Overweight|Hold|Underweight|Sell> » seule sur la première ligne ; "
                "« Confiance : <0 à 1> » sur la deuxième ; le résumé exécutif (la décision et comment l'appliquer) ; "
                "la thèse d'investissement (les éléments décisifs, et ce qui la ferait changer).")
    texte = _appeler(modele, consigne, message, jetons=1100)
    m = re.search(r"\b(Buy|Overweight|Hold|Underweight|Sell)\b", texte)
    note = m.group(1) if m else "Hold"
    c = re.search(r"Confiance\s*:\s*([01](?:[.,]\d+)?)", texte)
    confiance = float(c.group(1).replace(",", ".")) if c else 0.5
    return texte, note, max(0.0, min(1.0, confiance))


def reflechir(decision, rendement, alpha, jours, modele):
    """Le « Reflector » de TradingAgents : une décision, son résultat connu, et 2 à 4 phrases de leçon."""
    consigne = ("Tu es un analyste de trading qui relit sa propre décision passée maintenant que le résultat est connu.\n"
                f"Le résultat couvre {jours} jours après la date de l'analyse, ce qui peut être plus court que l'horizon "
                "pour lequel la décision avait été écrite.\nÉcris exactement 2 à 4 phrases en prose simple (pas de "
                "listes, pas de titres, pas de markdown).\nDans l'ordre : 1. ce que montre le rendement sur la justesse "
                "de la direction (cite le chiffre), et dis-le clairement si la fenêtre est trop courte pour juger ; "
                "2. quelle partie de la thèse cette période confirme ou contredit ; 3. une leçon concrète pour la "
                "prochaine analyse similaire.\nSois précis et bref : ta réponse sera relue telle quelle par les futurs "
                "analystes." + LANGUE)
    message = (f"Rendement brut sur {jours} jours : {rendement:+.1%}\nAlpha par rapport à la décision neutre : {alpha:+.1%}\n\n"
               f"Décision finale :\n{decision}")
    return _appeler(modele, consigne, message, jetons=300)


# ---------------------------------------------------------------- le déroulé complet -------------------------

def debat(analyse, rapport_technique, portefeuille, lecons, modele_rapide, modele_fort, etape=lambda texte, part: None):
    s, t = analyse["symbole"], analyse["type"]
    journal = []

    def noter(role, texte):
        journal.append({"role": role, "texte": texte})

    etape("L'analyste des actualités cherche sur le web", 0.05)
    try:
        actualites, sentiment = analyste_actualites(s, t, modele_rapide)
    except anthropic.APIError as e:
        actualites, sentiment = f"(recherche impossible : {e})", 0.0
    noter("Analyste des actualités", actualites)
    rapports = {"technique": rapport_technique, "actualites": actualites}
    etape("Le chercheur haussier ouvre le débat", 0.2)
    haussier = chercheur("haussier", s, t, rapports, "", "", modele_rapide)
    noter("Chercheur haussier", haussier)
    etape("Le chercheur baissier répond", 0.32)
    baissier = chercheur("baissier", s, t, rapports, "Haussier : " + haussier, haussier, modele_rapide)
    noter("Chercheur baissier", baissier)
    historique = f"Haussier : {haussier}\nBaissier : {baissier}"
    etape("Le responsable de la recherche tranche", 0.45)
    plan = responsable_recherche(s, t, historique, modele_fort)
    noter("Responsable de la recherche", plan)
    etape("Le trader prépare l'opération", 0.58)
    proposition = trader(s, t, rapport_technique, plan, portefeuille, modele_rapide)
    noter("Trader", proposition)
    risque_hist = ""
    for k, (position, nom) in enumerate((("agressif", "Analyste agressif"), ("conservateur", "Analyste conservateur"),
                                         ("neutre", "Analyste neutre"))):
        etape(f"Débat du risque : {nom.lower()}", 0.66 + 0.07 * k)
        texte = analyste_risque(position, s, t, rapport_technique, proposition, portefeuille, risque_hist, modele_rapide)
        risque_hist += f"\n{nom} : {texte}"
        noter(nom, texte)
    etape("Néo Trader IA rend la décision finale", 0.9)
    quant_resume = f"score {analyse['score']:+.3f} ({analyse['decision']}), facteur de risque {analyse['risque']['facteur']}"
    final, note, confiance = decideur_final(s, t, plan, proposition, risque_hist, portefeuille, lecons, quant_resume, modele_fort)
    noter("Néo Trader IA", final)
    etape("Terminé", 1.0)
    return {"date": time.time(), "symbole": s, "intervalle": analyse["intervalle"], "prix": analyse["prix"],
            "note": note, "note_fr": NOMS_NOTES[note], "score": NOTES[note], "confiance": confiance,
            "sentiment": sentiment, "journal": journal, "modeles": [modele_rapide, modele_fort]}


def score_final(analyse, debat_frais):
    """La décision de Néo Trader IA : le consensus quantitatif, et si un débat récent existe, la moitié vient de lui
    (pondérée par sa confiance)."""
    q = analyse["score"]
    if not debat_frais:
        return q, "quant"
    poids = 0.5 * debat_frais["confiance"] + 0.2
    return round((1 - poids) * q + poids * debat_frais["score"], 4), "quant+debat"
