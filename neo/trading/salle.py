"""La salle des agents : un salon où les agents de Néo Trading parlent entre eux, et avec toi.

Tu écris un message (tu peux interpeller un agent avec @nom, ex. « @baissier tu exagères ») : les agents concernés
répondent chacun à leur tour en lisant toute la conversation, les chiffres du marché et tes paramètres. Tu peux aussi
les laisser discuter seuls quelques tours. Néo Trader IA anime et conclut ; s'il juge qu'il faut agir, il propose un
ordre qui part au gestionnaire du capital… et attend toujours ta validation.

Les paramètres de la salle (horizon, appétit pour le risque, budget, consignes…) servent aussi à l'analyse profonde.
"""
import re
import time
import uuid

from neo.trading import capital, marche, neo_trader, quant

PARTICIPANTS = {
    "neo": {"nom": "Néo Trader IA", "couleur": "#a98bff", "fort": True,
            "role": "Tu es Néo Trader IA, le cerveau central de Néo Trading : tu animes la salle, tu écoutes chaque agent, "
                    "tu réponds à l'utilisateur et tu tranches. Si (et seulement si) une opération te paraît justifiée "
                    "maintenant, termine par une ligne exactement « ORDRE: achat <montant> » ou « ORDRE: vente <montant> » "
                    "(montant dans la devise du portefeuille, 0 pour tout vendre) ; elle sera soumise à l'utilisateur."},
    "quant": {"nom": "Agents quantitatifs", "couleur": "#5fd8ff",
              "role": "Tu es le porte-parole des cinq agents quantitatifs (Tendance, Momentum, Contrarien, Cassure, "
                      "Apprenti RL). Tu ne donnes que ce que disent leurs chiffres : signaux, poids appris, résultats en "
                      "validation, et où ils sont en désaccord. Pas d'opinion au-delà des données."},
    "haussier": {"nom": "Chercheur haussier", "couleur": "#2fd18b",
                 "role": "Tu es le chercheur haussier (repris de TradingAgents) : tu défends le scénario de hausse avec des "
                         "faits, et tu réponds directement aux arguments baissiers."},
    "baissier": {"nom": "Chercheur baissier", "couleur": "#ff5c7a",
                 "role": "Tu es le chercheur baissier (repris de TradingAgents) : tu mets en avant les risques, les "
                         "faiblesses et les signaux négatifs, et tu réponds directement aux arguments haussiers."},
    "actualites": {"nom": "Analyste actualités", "couleur": "#ffc65c", "web": True,
                   "role": "Tu es l'analyste des actualités et du sentiment (repris de TradingAgents) : tu cherches les "
                           "nouvelles récentes qui comptent pour l'actif et tu dis comment le marché les perçoit."},
    "risque": {"nom": "Analyste du risque", "couleur": "#ff9a4d",
               "role": "Tu es l'analyste du risque : volatilité, turbulence, taille de position, stop-loss, scénario du pire. "
                       "Tu rappelles les limites du gestionnaire du capital et tu contestes ce qui est trop risqué."},
    "capital": {"nom": "Gestionnaire du capital", "couleur": "#c9c6ff",
                "role": "Tu es le gestionnaire central du capital : tu connais le portefeuille, les liquidités et les règles "
                        "(part maximale par actif, réserve, stop suiveur, perte maximale). Tu dis combien il est raisonnable "
                        "d'engager et pourquoi, sans jamais dépasser les règles."},
}
ORDRE_DEFAUT = ["quant", "haussier", "baissier", "risque", "capital", "neo"]
for _a in PARTICIPANTS.values():
    _a["defaut"] = _a["nom"]                         # (le nom d'origine, si Florian renomme l'agent)

PARAMETRES = {
    "symbole": "BTCUSDT",
    "horizon": "swing",                        # intraday / swing / long
    "appetit": "equilibre",                    # prudent / equilibre / audacieux
    "budget": 1000.0,                          # le montant maximal à engager sur une idée
    "participants": ["quant", "haussier", "baissier", "risque", "capital", "neo"],
    "tours": 1,                                # tours de discussion quand les agents parlent entre eux
    "longueur": "court",                       # court / detaille
    "recherche_web": False,                    # l'analyste actualités cherche sur le web (coûte un peu plus)
    "consignes": "",                           # tes consignes libres, lues par tous les agents
}
HORIZONS = {"intraday": "dans la journée", "swing": "de quelques jours à quelques semaines", "long": "plusieurs mois"}
APPETITS = {"prudent": "prudent : préserver le capital passe avant tout",
            "equilibre": "équilibré : rendement et risque pesés à parts égales",
            "audacieux": "audacieux : accepte plus de volatilité pour plus de rendement"}


def parametres_propres(brut, actuels):
    p = dict(actuels)
    if isinstance(brut.get("symbole"), str) and re.fullmatch(r"[A-Z0-9.=^-]{1,20}", brut["symbole"].strip().upper()):
        p["symbole"] = brut["symbole"].strip().upper()
    if brut.get("horizon") in HORIZONS:
        p["horizon"] = brut["horizon"]
    if brut.get("appetit") in APPETITS:
        p["appetit"] = brut["appetit"]
    if "budget" in brut:
        try:
            p["budget"] = max(0.0, float(brut["budget"]))
        except (TypeError, ValueError):
            pass
    if isinstance(brut.get("participants"), list):
        p["participants"] = [x for x in ORDRE_DEFAUT + ["actualites"] if x in brut["participants"]] or ["neo"]
    if "tours" in brut:
        try:
            p["tours"] = min(3, max(1, int(brut["tours"])))
        except (TypeError, ValueError):
            pass
    if brut.get("longueur") in ("court", "detaille"):
        p["longueur"] = brut["longueur"]
    if "recherche_web" in brut:
        p["recherche_web"] = bool(brut["recherche_web"])
    if isinstance(brut.get("consignes"), str):
        p["consignes"] = brut["consignes"][:4000]
    return p


def contexte_parametres(p):
    """Le résumé des paramètres, lu par tous les agents (et par l'analyse profonde)."""
    lignes = [f"Paramètres fixés par l'utilisateur : horizon {HORIZONS[p['horizon']]} ; profil {APPETITS[p['appetit']]} ; "
              f"budget maximal pour une idée : {p['budget']:,.0f}."]
    if p.get("consignes", "").strip():
        lignes.append(f"Consignes de l'utilisateur (à respecter) : {p['consignes'].strip()}")
    return "\n".join(lignes)


def mentions(texte):
    trouves = []
    for mot in re.findall(r"@([a-zéèêàç]+)", texte.lower()):
        for cle, a in PARTICIPANTS.items():
            if mot in (cle, a["nom"].split()[0].lower(), a["nom"].split()[-1].lower()) or (len(mot) >= 4 and cle.startswith(mot[:4])):
                if cle not in trouves:
                    trouves.append(cle)
    if re.search(r"@(tous|all|everyone)", texte.lower()):
        return list(ORDRE_DEFAUT)
    return trouves


def _fil(messages, n=24):
    lignes = []
    for m in messages[-n:]:
        qui = "Utilisateur (Florian)" if m["auteur"] == "toi" else PARTICIPANTS.get(m["auteur"], {}).get("nom", m["auteur"])
        lignes.append(f"[{qui}] {m['texte']}")
    return "\n\n".join(lignes)


def repondre(agent, messages, p, rapport, portefeuille, modele_rapide, modele_fort, consigne_tour=""):
    a = PARTICIPANTS[agent]
    taille = "en 120 mots au plus" if p["longueur"] == "court" else "en 300 mots au plus"
    prenom = (f"Ton nom est « {a['nom']} » (rôle : {a['defaut']}) : c'est ainsi qu'on t'appelle et que tu te "
              "présentes.\n") if a["nom"] != a.get("defaut", a["nom"]) else ""
    consigne = (prenom + a["role"] + "\nTu es dans la salle des agents de Néo Trading, une discussion de groupe entre agents "
                "et avec l'utilisateur. Parle en ton nom, de façon conversationnelle ; adresse-toi aux autres par leur rôle "
                "quand tu leur réponds. Ne répète pas ce qui a déjà été dit. Réponds " + taille + ", sans titres. "
                "Ne réponds qu'en ton nom : n'écris jamais à la place d'un autre agent." + neo_trader.LANGUE)
    message = (f"{contexte_parametres(p)}\n\nDonnées du marché (calculées par Néo) :\n{rapport}\n\n{portefeuille}\n\n"
               f"Conversation jusqu'ici :\n{_fil(messages) or '(la salle est vide)'}\n\n"
               f"{consigne_tour or 'À toi de parler.'}")
    web = bool(a.get("web")) and p["recherche_web"]
    return neo_trader._appeler(modele_fort if a.get("fort") else modele_rapide, consigne, message, recherche=web,
                               jetons=900 if p["longueur"] == "detaille" else 450,
                               effort="medium" if a.get("fort") else "low")


def lire_ordre(texte, symbole, prix, budget, devise_total):
    """Néo Trader IA a-t-il proposé un ordre ? (« ORDRE: achat 500 »)"""
    m = re.search(r"ORDRE\s*:\s*(achat|vente)\s+([\d\s.,]+)", texte, re.IGNORECASE)
    if not m:
        return None, texte
    sens = m.group(1).lower()
    try:
        montant = float(m.group(2).replace(" ", "").replace(",", "."))
    except ValueError:
        return None, texte
    if sens == "achat":
        montant = min(montant, budget, devise_total)
    nettoye = texte[:m.start()].rstrip()
    if montant <= 0 and sens == "achat":
        return None, nettoye
    return {"id": uuid.uuid4().hex[:10], "date": time.time(), "symbole": symbole, "sens": sens, "montant": round(montant, 2),
            "prix": prix, "raison": "Proposé par Néo Trader IA dans la salle des agents", "moteur": "simulation",
            "statut": "en_attente"}, nettoye
