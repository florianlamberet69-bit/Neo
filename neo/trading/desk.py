"""Le Desk de Néo Trading : deux IA d'Anthropic qui doivent être d'accord avant qu'un seul dollar (fictif) ne bouge.

Inspiré d'un tableau de bord « dual-agent desk » vu en vidéo, refait pour Néo :
  1. le cœur calcule 5 signaux gratuits par actif :
     - 12 cryptos (Binance) : flux d'ordres, volatilité/tendance, carnet d'ordres, baleines, taux de financement ;
     - des actions (Yahoo Finance) : tendance, momentum, volume, force relative face au S&P 500, RSI ;
  2. chaque jour, il CALIBRE ces signaux sur l'historique récent : un signal qui a annoncé l'inverse de ce qui s'est
     passé est presque ignoré (le lire à l'envers a coûté cher au test sur l'historique), un signal sans effet compte peu ; puis les opérations closes (vraies et « fantômes »)
     ajustent encore les poids ;
  3. il les résume en un seul « état » |ψ⟩ = α|L⟩ + β|S⟩ (rien de quantique : P(long) = α², une probabilité) ;
  4. 80 tirages de Monte-Carlo estiment les chances d'atteindre l'objectif avant le stop, Kelly donne la mise ;
  5. Claude Fable 5.2 (le plus puissant d'Anthropic) décide ; Claude Opus 5.5 vérifie. L'ordre ne part que si les
     deux sont d'accord. Les opérations refusées sont suivies « en fantôme » pour savoir si le veto fait gagner.
  6. une fois l'opération lancée : stop remonté au prix d'entrée puis suiveur, coût du financement compté, et une
     leçon tirée par Claude Haiku à chaque clôture, relue par Fable avant les décisions suivantes.

Tout est en simulation (« paper trading ») : prix réels, argent fictif. Cryptos : long ou short avec levier ;
actions et ETF : achat seulement ; futures (indices, matières premières) : achat ou vente ; sans levier, marché ouvert. L'état est gardé dans data/desk.json.
"""
import json
import math
import random
import re
import statistics
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import date

import anthropic

from neo import config, consommation
from neo.trading import courtier, extras, marche, sources

FICHIER = config.DOSSIER_DATA / "desk.json"
ARCHIVE = config.DOSSIER_DATA / "desk_operations.jsonl"     # toutes les opérations closes, sans limite (impôts, audit)
SAUVEGARDES = config.DOSSIER_DATA / "sauvegardes"
DECIDEUR = "claude-fable-5-2"           # le plus puissant d'Anthropic
VERIFICATEUR = "claude-opus-5-5"
RAPIDE = "claude-haiku-5-5"             # les leçons après chaque opération
DOCUMENTALISTE = "claude-sonnet-5-5"    # cherche les actualités sur le web avant que Fable décide
NB_CANDIDATS = 5                        # Fable ne voit que les 5 meilleurs actifs selon le moteur
NB_VEILLE = 3                           # ... dont les 3 premiers sont recherchés sur le web
VEILLE_DUREE = 3 * 3600                 # une recherche reste valable 3 h
REVOIR_APRES = 3 * 3600                 # un actif déjà soumis à Fable ne redéclenche pas tout seul avant 3 h
PAUSE_OCCASION = 5 * 60                 # nouvelle occasion : on n'attend que 5 min depuis la dernière décision
CRYPTOS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "AVAXUSDT",
           "LINKUSDT", "SUIUSDT", "LTCUSDT", "BNBUSDT", "ADAUSDT", "ZECUSDT"]
PIECES = CRYPTOS                         # (ancien nom)
# Le desk BOURSE : actions et ETF (achat seulement), futures d'indices et de matières premières (achat ou vente à
# découvert : symboles Yahoo en « =F », cotés presque 24 h/24 la semaine). Tous sans levier.
ETF_DEFAUT = ["SPY", "QQQ", "IWM", "GLD", "SLV", "TLT", "XLE", "EEM"]
FUTURES_DEFAUT = ["ES=F", "NQ=F", "GC=F", "SI=F", "CL=F", "NG=F", "HG=F", "ZC=F", "ZW=F"]
ACTIONS_DEFAUT = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AMD", "AVGO", "MC.PA", "AIR.PA", "TTE.PA"]
SIGNAUX = {"crypto": ["flux", "volatilite", "carnet", "baleines", "financement"],
           "action": ["tendance", "momentum", "volume", "force", "rsi"]}
POIDS_BASE = {"crypto": {"flux": 0.25, "volatilite": 0.2, "carnet": 0.2, "baleines": 0.2, "financement": 0.15},
              "action": {"tendance": 0.2, "momentum": 0.2, "volume": 0.2, "force": 0.2, "rsi": 0.2}}
CALIBRABLES = {"crypto": ["flux", "volatilite"], "action": SIGNAUX["action"]}   # calculables sur l'historique
NB_TIRAGES = 80
FRAIS = {"crypto": 0.0005, "action": 0.001, "tendance": 0.0005, "momentum": 0.001}   # par sens : contrat perpétuel « taker » / courtier en ligne
# Glissement (par sens) : l'écart entre le prix affiché et le prix réellement obtenu par un ordre « au marché »
# (demi-écart achat/vente + mouvement pendant l'exécution). Ajouté aux frais, mémorisé sur chaque position (frais_taux)
# pour que le compte reste exact même si ces chiffres changent.
CRYPTOS_LIQUIDES = ("BTCUSDT", "ETHUSDT")
CRYPTOS_MOYENNES = ("SOLUSDT", "XRPUSDT", "BNBUSDT", "DOGEUSDT")


def _glissement(sym):
    if sym in CRYPTOS_LIQUIDES:
        return 0.0002
    if sym in CRYPTOS_MOYENNES:
        return 0.0004
    if sym.endswith("USDT"):
        return 0.0008                    # petites cryptos : carnet d'ordres plus mince
    if sym.endswith("=F"):
        return 0.0002
    return 0.0005 if "." in sym else 0.0003      # Europe / États-Unis


def _taux_frais(sym, cl):
    return FRAIS[cl] + _glissement(sym)


def _ft(p):
    return p.get("frais_taux", FRAIS[p.get("classe", "crypto")])


HORIZON_ACTION = 10                           # jours de Bourse simulés pour une action
REGLAGES = {
    "actif": False,          # le desk tourne-t-il tout seul ?
    "capital_depart": 10000.0,
    "levier_max": 5,
    "kelly_fraction": 0.5,   # demi-Kelly : la moitié de la mise « optimale », bien plus prudent
    "mise_max": 0.2,         # marge engagée au maximum par position (part du capital)
    "seuil_verif": 0.6,      # score minimal d'Opus pour accepter (il note ~0,65-0,7 une idée correcte ; 0,8 bloquait tout)
    "seuil_mc": 0.4,         # part minimale de trajectoires gagnantes (Monte-Carlo)
    "positions_max": 3,      # par desk (cryptos / actions) : 6 positions au plus en tout
    "appels_max_jour": 24,   # décisions de Fable au maximum par jour, les deux desks ensemble (c'est lui qui coûte)
    "pause_min": 60,         # minutes entre deux tours « de routine » (une nouvelle occasion n'attend que 5 min)
    "duree_max_h": 24,       # une position crypto est fermée au bout de ce temps
    "duree_max_jours_actions": 15,
    "stop_suiveur": True,    # stop remonté au prix d'entrée puis qui suit le prix
    "risque_par_operation": 0.01,   # perte maximale si le stop est touché : 1 % du compte (« règle du 1 % »)
    "recul_max": 0.15,       # les mises rétrécissent à mesure que le compte s'approche de -15 % depuis son sommet
    "actions_actives": True,
    "actions": list(ACTIONS_DEFAUT),
    "etf": list(ETF_DEFAUT),
    "futures": list(FUTURES_DEFAUT),
    "veille_web": True,      # recherche des actualités sur le web avant chaque décision
    "tendance_active": True, # desk TENDANCE : cryptos tenues plusieurs semaines dans le sens de la tendance (sans IA)
    "tendance_part": 0.3,    # part du compte confiée au desk tendance
    "conseil_actif": True,   # bilan du soir : Fable et Opus analysent leur journée
    "conseil_modifie": True, # ... et peuvent modifier les réglages (dans des limites étroites, annulable)
    "execution_test": True,
    "tresorerie": True,      # l'argent qui dort rapporte le taux monétaire (comme un fonds monétaire chez un courtier)
    "tendance_ventes": True,  # le desk tendance peut parier à la baisse (False : hausse seulement, si c'est interdit en réel)  # reproduire les positions sur les comptes de TEST Binance / Alpaca (si les clés sont dans .env)
    "budget_jour": 1.0,      # $ d'appels aux IA par jour (décisions, veille, leçons, bilan), étalés sur la journée
    "tri_haiku": True,       # Haiku trie les candidats avant d'appeler Fable (≈ 0,01 $ au lieu de ≈ 0,25 $)
    "momentum_active": True, # desk MOMENTUM : les 3 actions les plus fortes sur 12 mois (hors dernier mois), chaque mois
    "momentum_part": 0.2,    # part du compte confiée au desk momentum
    "role_ia": "auto",       # « trader » : les IA ouvrent leurs propres opérations ; « surcouche » : elles ne font
                             # qu'alléger les desks sans IA avant un risque ; « auto » : surcouche si, après 14 jours,
                             # leur desk fait moins bien que les deux desks sans IA
}
BORNES = {"capital_depart": (100, 10_000_000), "levier_max": (1, 20), "kelly_fraction": (0.1, 1),
          "mise_max": (0.02, 0.5), "seuil_verif": (0.5, 0.99), "seuil_mc": (0.3, 0.9), "positions_max": (1, 10),
          "appels_max_jour": (0, 200), "pause_min": (5, 720), "duree_max_h": (1, 168),
          "duree_max_jours_actions": (1, 90), "risque_par_operation": (0.002, 0.05), "recul_max": (0.05, 0.5), "tendance_part": (0.0, 0.6),
          "budget_jour": (0.0, 50.0), "momentum_part": (0.0, 0.5)}

# Le conseil du soir : ce que Fable et Opus peuvent changer eux-mêmes, et entre quelles limites (plus étroites que
# celles de l'utilisateur). Un changement ne passe que s'ils sont d'accord tous les deux ; au plus ±30 % de la valeur
# actuelle par bilan (±1 pour le levier et le nombre de positions), 3 changements au plus.
# Le desk TENDANCE : la seule stratégie crypto qui a gagné au test sur l'historique (banc_historique.py, un an :
# +36 à +57 % selon la durée de tendance, sur les deux moitiés de l'année, pire recul 12 à 23 %, quand garder les
# cryptos perdait 46 % et la stratégie 12 h perdait aussi). Chaque jour : chaque crypto est tenue dans le sens de sa
# tendance sur 30 jours (hausse → achat, baisse → vente à découvert), taille inversement proportionnelle à sa
# volatilité (chacune pèse le même risque). Systématique : aucune IA, aucun coût.
TENDANCE_JOURS = 30
TENDANCE_VOL_CIBLE = 0.4                 # volatilité annuelle visée pour l'ensemble, répartie sur les 12 cryptos
TENDANCE_STOP = 0.35                     # stop de catastrophe seulement : la tendance se juge chaque jour
TENDANCE_ECART = 0.35                    # on ne retouche une position que si la cible s'en écarte de plus de 35 %

# Le desk MOMENTUM (sans IA) : la stratégie actions la mieux notée au test sur l'historique (banc_historique.py,
# 2020-2026, les 12 actions suivies : Sharpe 1,58, gagnante sur les deux moitiés ; mais la liste d'actions a été
# choisie après coup, d'où une part modeste). Tous les ~21 jours de Bourse : on détient à parts égales les 3 actions
# dont la hausse sur 12 mois, hors dernier mois, est la plus forte. Les ordres attendent l'ouverture de leur Bourse.
MOMENTUM_GARDER = 8          # 8 plutôt que 5 : moins concentré (test 2019-2026 : top 5 Sharpe 0,98, top 10 0,88)
# Univers large (et pas seulement les actions suivies, choisies après coup) : au test 2019-2026 sur ces 55 valeurs,
# le top 5 a fait +32 %/an, Sharpe 0,98 (0,78 / 1,18 sur les deux moitiés), contre 0,83 pour les 55 à parts égales
# et 0,67 pour le S&P 500. Biais restant : ce sont les grandes valeurs D'AUJOURD'HUI.
# Momentum MIXTE : moitié actions (top MOMENTUM_GARDER), moitié fonds indiciels (top FONDS_GARDER, seulement s'ils
# montent : filtre absolu). Les fonds n'ont pas le biais « grandes valeurs d'aujourd'hui » des actions. Banc 2020-2026 :
# actions seules Sharpe 1,50 (gonflé par ce biais), fonds seuls 1,33, mixte 1,39.
FONDS_MOMENTUM = ["SPY", "QQQ", "IWM", "EFA", "EEM", "XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE",
                  "EWJ", "EWG", "EWU", "EWQ", "EWZ", "FXI", "INDA", "EWC", "EWA", "EWY", "EWT", "GLD", "SLV", "DBC", "TLT",
                  "IEF", "LQD", "HYG", "VNQ"]
FONDS_GARDER = 4
# Adaptation au régime de marché (testée au banc avant d'être activée) :
# Banc 2020-2026 : Sharpe 1,68 → 1,82, pire recul −10,5 % → −6,7 %, frais ÷ 2 (rendement 21,4 → 18,7 %/an). ACTIVÉ.
ER_ADAPTATIF = True                       # tendance plus petite quand la crypto fait des allers-retours
ER_PLEIN, ER_MIN = 0.3, 0.3
REGIME_ER_PLAT = 0.1                      # régime « sans direction » : efficacité 30 j sous ce seuil, prix près de sa moyenne 200 j
REGIME_PANIQUE_ACTIONS = 0.25             # volatilité 20 j du S&P 500 au-delà de laquelle on parle de panique
REGIME_PANIQUE_CRYPTO = 0.6               # idem pour le bitcoin (sa volatilité normale est ~50 %/an)
# Banc 2020-2026 : n'apporte rien (Sharpe 1,68 → 1,67). DÉSACTIVÉ.
CRISE_ADAPTATIF = False                   # momentum actions réduit en marché baissier agité
CRISE_MOMENTUM = 0.5
MOMENTUM_TRANCHES = 4                     # 4 sous-portefeuilles décalés d'une semaine : moins dépendant du jour choisi
TAUX_MONETAIRE = "^IRX"                   # taux des bons du Trésor US à 3 mois (Yahoo), en %/an
FONDS_PART = 0.5                          # part du budget momentum confiée aux fonds
UNIVERS_MOMENTUM = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "AVGO", "AMD", "JPM", "V", "MA", "UNH", "JNJ",
                    "XOM", "CVX", "PG", "KO", "PEP", "WMT", "COST", "HD", "LLY", "MRK", "ABBV", "ORCL", "CRM", "ADBE",
                    "NFLX", "INTC", "CSCO", "QCOM", "TXN", "IBM", "BA", "CAT", "GE", "DIS", "NKE", "MCD", "GS", "BAC",
                    "PFE", "T", "VZ", "MC.PA", "OR.PA", "TTE.PA", "AIR.PA", "SAN.PA", "BNP.PA", "SU.PA", "AI.PA",
                    "RMS.PA", "SAF.PA"]
MOMENTUM_TOUS_LES = 28 * 86400           # ≈ 21 jours de Bourse
MOMENTUM_STOP = 0.5                      # stop de catastrophe seulement

# Seuil d'écart P(long) − 0,5 pour soumettre un actif à Fable. Au test sur l'historique (un an de cryptos), 0,08
# perdait 22 % et 0,15 gagnait 79 % (positif sur les deux moitiés) ; pour les actions, 0,08 restait meilleur.
SEUIL_NET = {"crypto": 0.15, "action": 0.08}
RESERVE_BILAN = 0.5                      # $ gardés chaque jour pour le conseil du soir
# Les réglages ne bougent plus chaque soir (c'était ajuster le système sur le bruit de la veille) : le bilan PROPOSE,
# et la revue mensuelle n'applique que ce qui a été proposé au moins REVUE_MIN fois, toujours dans le même sens.
REVUE_JOURS = 30
REVUE_MIN = 3
# Frein de sécurité sur le compte ENTIER (depuis son sommet, ou depuis ta dernière reprise) :
FREIN_1 = 0.10                           # −10 % : toutes les mises et la taille des desks sans IA divisées par 2
FREIN_2 = 0.20                           # −20 % : plus aucune ouverture ni rééquilibrage jusqu'à ton accord
# Plafond de l'exposition NETTE aux cryptos, tous desks confondus (les 12 cryptos bougent presque ensemble :
# c'est en réalité un seul pari sur la direction du bitcoin).
EXPO_CRYPTO_NETTE = 0.5
# Volatilité du compte entier (corrélations comprises) : au-delà de la cible, les desks sans IA rétrécissent.
# Banc d'essai 2020-2026 (banc_desk.py) : une cible à 12-15 % RÉDUIT le résultat (Sharpe 1,50 → 1,28) ; à 20 %, elle
# ne joue qu'en agitation extrême et améliore très légèrement (1,53). C'est donc un coupe-circuit, pas un pilote.
VOL_COMPTE_CIBLE = 0.20
VOL_COMPTE_JOURS = 60
# Garde-fous techniques (protègent contre une panne ou un emballement du programme, pas contre le marché) :
PRIX_AGE_MAX = 180          # s : au-delà, le prix d'une crypto est jugé trop ancien pour ouvrir
SAUT_MAX = 0.25             # une crypto qui « bouge » de plus de 25 % en 15 s : donnée aberrante, ignorée
ANOMALIE_PAUSE = 900        # s sans ouverture après une donnée aberrante
PANNE_MAX = 600             # s de données de marché indisponibles avant de suspendre les ouvertures
ORDRES_HEURE_MAX = 80       # ordres par heure, tous desks (un rééquilibrage complet en fait ~50)
ORDRE_MAX_PART = 0.5        # un ordre ne dépasse jamais la moitié de la valeur du compte (exposition comprise)
SAUVEGARDES_GARDER = 30     # jours de sauvegardes de desk.json gardées sur le serveur
VOL_FACTEUR_MIN = 0.3
# Le responsable du risque (sans IA) regarde le compte ENTIER, tous desks confondus, avant chaque ouverture des IA :
EXPO_REDUITE = 0.4                       # au-delà de 40 % du compte parié dans le même sens sur une famille : mise ×0,5
EXPO_MAX = 0.6                           # au-delà de 60 % : refus

# Le tableau macro : indices, taux, dollar, matières premières, peur (VIX)… lus sur Yahoo Finance (gratuit, souvent
# 10 à 15 min de retard pour les futures), toutes les 5 min. Les IA le lisent avant chaque décision : c'est le
# « régime » du marché (un test sur 10 ans a montré qu'un desk qui TRADE ces marchés par suivi de tendance ne battait
# pas le S&P 500 : on s'en sert comme information, pas comme terrain de jeu).
MACRO = [("^GSPC", "S&P 500", "indices"), ("^NDX", "Nasdaq 100", "indices"), ("^STOXX50E", "Euro Stoxx 50", "indices"),
         ("^FCHI", "CAC 40", "indices"), ("^VIX", "VIX (peur)", "risque"), ("^TNX", "Taux US 10 ans", "taux"),
         ("TLT", "Obligations US 20 ans (ETF)", "taux"), ("HYG", "Obligations risquées (ETF)", "risque"),
         ("DX-Y.NYB", "Dollar (DXY)", "forex"), ("EURUSD=X", "EUR/USD", "forex"), ("USDJPY=X", "USD/JPY", "forex"),
         ("GC=F", "Or (future)", "matieres"), ("CL=F", "Pétrole WTI (future)", "matieres"),
         ("HG=F", "Cuivre (future)", "matieres"), ("ES=F", "Future S&P 500", "futures"), ("NQ=F", "Future Nasdaq", "futures")]
MACRO_TOUTES = 300

HEURE_BILAN = (21, 30)                  # UTC : Bourse de New York fermée (22 h 30 à Paris)
PARAMS_IA = {"seuil_verif": (0.5, 0.8), "seuil_mc": (0.35, 0.6), "kelly_fraction": (0.2, 0.7), "mise_max": (0.05, 0.3),
             "risque_par_operation": (0.003, 0.02), "levier_max": (1, 5), "positions_max": (1, 5),
             "pause_min": (20, 180), "duree_max_h": (6, 72), "duree_max_jours_actions": (5, 30),
             "tendance_part": (0.15, 0.5), "momentum_part": (0.0, 0.35)}
PARTS = ("tendance_part", "momentum_part")      # l'allocation du capital entre desks : ±0,1 par bilan, total ≤ 0,7
PARTS_TOTAL_MAX = 0.7
PAS_MAX = 0.3
CHANGEMENTS_MAX = 3
CONSIGNES_MAX = 5

_verrou = threading.RLock()
_etat = None
_analyse = {"crypto": False, "action": False, "pause": False, "calibration": False, "bilan": False, "tendance": False,
            "macro": False, "momentum": False, "pretest": False, "references": False, "banc": False, "regime": False}
_fil = threading.local()                 # quel desk (crypto / action) parle dans ce fil, pour la trace
NOMS_DESK = {"crypto": "CRYPTOS", "action": "BOURSE"}


def _occupe():
    return _analyse["crypto"] or _analyse["action"] or _analyse["pause"]


def classe(symbole):
    return "crypto" if marche.est_crypto(symbole) else "action"


def court(symbole):
    return symbole.replace("USDT", "")


# ---------------------------------------------------------------- l'état -----------------------------------

def _neuf(capital=None):
    capital = float(capital or REGLAGES["capital_depart"])
    return {"reglages": dict(REGLAGES, capital_depart=capital, actions=list(ACTIONS_DEFAUT)), "cash": capital,
            "positions": [], "fills": [], "courbe": [[int(time.time()), capital]], "trace": [], "pieces": {},
            "focus": "BTCUSDT", "sommet": capital, "pire_recul": 0.0, "appels": {"jour": "", "n": 0, "cout": 0.0},
            "derniere_decision": {"crypto": 0, "action": 0}, "balayage": {}, "derniere_analyse": 0, "derniere_analyse_actions": 0, "etat_global": None,
            "calibration": {"t": 0, "crypto": {}, "action": {}},
            "apprentissage": {"crypto": {}, "action": {}}, "ombres": [], "ombres_closes": [], "lecons": [], "veille": {}, "vus": {},
            "journal": [], "bilans": [], "consignes": [], "bilan_jour": "", "tendance": {"jour": "", "t": 0, "cibles": {}}, "macro": {"t": 0, "liste": []},
            "cumul": _cumul_vide(), "courbe_desks": [[int(time.time()), 0.0, 0.0]], "tendance_fond_rempli": True,
            "version": 8}


def charger():
    global _etat
    with _verrou:
        if _etat is None:
            try:
                _etat = json.loads(FICHIER.read_text(encoding="utf-8"))
                version = _etat.get("version", 1)              # lue avant que _neuf() n'ajoute « version »
                if "cumul" not in _etat:                         # comparaison IA / tendance : reconstruite d'après l'historique
                    _etat["cumul"] = _cumul_depuis_fills(_etat)
                    _etat["courbe_desks"] = _courbe_desks_depuis_fills(_etat)
                    res = _resultats_desks(_etat)
                    _etat["courbe_desks"].append([_etat["courbe_desks_debut"]] + [res[k] for k in FAMILLES])
                    _etat["tendance_fond_rempli"] = False
                for k, v in _neuf().items():
                    _etat.setdefault(k, v)
                for k, v in _cumul_vide().items():
                    _etat["cumul"].setdefault(k, v)
                for k, v in REGLAGES.items():
                    _etat["reglages"].setdefault(k, v)
                for p in _etat["positions"] + _etat["fills"]:
                    p.setdefault("classe", classe(p["symbole"]))
                if version < 3:              # 0,8 bloquait toutes les opérations
                    if _etat["reglages"].get("seuil_verif") == 0.8:
                        _etat["reglages"]["seuil_verif"] = 0.6
                    _etat["reglages"]["positions_max"] = max(4, _etat["reglages"].get("positions_max", 4))
                    _etat["version"] = 3
                if version < 4:                  # décisions sur occasion : 60 min entre deux tours « de routine »
                    if _etat["reglages"].get("pause_min") == 20:
                        _etat["reglages"]["pause_min"] = 60
                    _etat["version"] = 4
                if version < 5:                  # deux desks (cryptos / actions) en parallèle, compte commun
                    if not isinstance(_etat.get("derniere_decision"), dict):
                        t = _etat.get("derniere_decision") or 0
                        _etat["derniere_decision"] = {"crypto": t, "action": t}
                    if _etat["reglages"].get("positions_max") == 4:
                        _etat["reglages"]["positions_max"] = 3
                    _etat["version"] = 5
                if version < 6:                  # avis « trader expérimenté » du 23/12 : IA = recherche, 1 $/jour
                    if _etat["reglages"].get("budget_jour") == 3.0:
                        _etat["reglages"]["budget_jour"] = 1.0
                    _etat.setdefault("derniere_revue", time.time())
                    _etat["version"] = 6
                if version < 7:                  # archive complète des opérations (impôts) + courbe journalière
                    if not ARCHIVE.exists():
                        with ARCHIVE.open("a", encoding="utf-8") as fa:
                            for x in _etat["fills"]:
                                fa.write(json.dumps(x, ensure_ascii=False) + "\n")
                    _etat.setdefault("courbe_jour", [])
                    _etat["version"] = 7
                if version < 8:                  # momentum en 4 tranches : chaque position actuelle coupée en 4 (sans frais)
                    _migrer_tranches(_etat)
                    _etat["version"] = 8
            except (OSError, ValueError):
                _etat = _neuf()
        return _etat


def _sauver():
    with _verrou:
        provisoire = FICHIER.with_suffix(".tmp")
        provisoire.write_text(json.dumps(_etat, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        provisoire.replace(FICHIER)


def _tracer(qui, texte, remplacer=False):
    """remplacer=True : si la dernière ligne vient du même « qui », on la met à jour au lieu d'en ajouter une."""
    with _verrou:
        trace = charger()["trace"]
        ligne = {"t": time.time(), "qui": qui, "texte": texte}
        if getattr(_fil, "desk", None):
            ligne["desk"] = _fil.desk
        if remplacer and trace and trace[-1]["qui"] == qui and trace[-1].get("desk") == ligne.get("desk"):
            trace[-1] = ligne
            return
        trace.append(ligne)
        del _etat["trace"][:-600]                  # ≈ 2 à 3 jours : de quoi diagnostiquer après coup


def _esp(texte):
    """1,234,567 → 1 234 567 (sans toucher aux autres virgules)."""
    return re.sub(r"(?<=\d),(?=\d{3})", " ", texte)


def _borne(x, a=-1.0, b=1.0):
    return max(a, min(b, x))


def liste_actions():
    r = charger()["reglages"]
    if not r.get("actions_actives", True):
        return []
    return list(dict.fromkeys((r.get("actions") or []) + (r.get("etf") or []) + (r.get("futures") or [])))


def vente_possible(symbole):
    """Futures (indices, matières premières) : on peut aussi parier à la baisse. Actions et ETF : achat seulement."""
    return symbole.endswith("=F")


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
    """Bougies au format de l'interface : liste de {t, o, h, l, c, v}. Crypto : Binance ; action : Yahoo."""
    if classe(symbole) == "action":
        b = marche.bougies(symbole, intervalle if intervalle in marche.INTERVALLES else "1h", max(nombre, 60))
        return [{"t": b["t"][i], "o": b["o"][i], "h": b["h"][i], "l": b["l"][i], "c": b["c"][i], "v": b["v"][i]}
                for i in range(len(b["c"]))][-nombre:]
    brut = _spot("/api/v3/klines", symbol=symbole, interval=intervalle, limit=nombre)
    return [{"t": int(b[0]) // 1000, "o": float(b[1]), "h": float(b[2]), "l": float(b[3]), "c": float(b[4]),
             "v": float(b[5]), "achat": float(b[9])} for b in brut]


def _prix_cryptos():
    brut = _spot("/api/v3/ticker/24hr", symbols=json.dumps(CRYPTOS, separators=(",", ":")))
    return {d["symbol"]: {"prix": float(d["lastPrice"]), "var24": float(d["priceChangePercent"])} for d in brut}


def _prix_action(symbole):
    h = marche.bougies(symbole, "1h", 60)
    if extras.ouvert(symbole)[0] and time.time() - h["t"][-1] > 3 * 3600:
        raise RuntimeError(f"prix de {symbole} figé depuis {(time.time() - h['t'][-1]) / 3600:.0f} h alors que la Bourse est ouverte")
    _prix_vu[symbole] = time.time()
    return h["c"][-1]


def _financement(symbole):
    try:
        d = _lire(f"https://fapi.binance.com/fapi/v1/premiumIndex?symbol={symbole}")
        return float(d["lastFundingRate"])
    except Exception:
        return None


# ---------------------------------------------------------------- les poids (calibration + apprentissage) ---

def poids_effectifs(cl, etat=None):
    """{signal: (signe, poids)}, poids normalisés (somme 1). Le signe reste toujours +1 : le test sur l'historique
    (banc_historique.py, un an de cryptos) a montré que lire « à l'envers » un signal contredit ces dernières semaines
    faisait perdre 74 % au lieu de gagner 5 % — un effet passé contraire ne dure pas. Un tel signal est presque ignoré."""
    etat = etat or charger()
    cal = etat["calibration"].get(cl, {})
    appris = etat["apprentissage"].get(cl, {})
    brut = {}
    for k in SIGNAUX[cl]:
        c = cal.get(k)
        signe, force = 1, 1.0
        if c and c.get("n", 0) >= 300:
            ic = c["ic"]
            if ic >= _seuil_ic(c):                          # effet net, au-delà du hasard, dans le bon sens
                force = 0.8 + min(1.6, ic * 25)
            elif ic <= -_seuil_ic(c):                       # contredit par l'historique récent : presque ignoré
                force = 0.15
            else:
                force = 0.5                                  # effet dans la marge de bruit : il compte moins
        brut[k] = (signe, POIDS_BASE[cl][k] * force * appris.get(k, 1.0))
    total = sum(p for _, p in brut.values()) or 1
    return {k: (s, p / total) for k, (s, p) in brut.items()}


def _seuil_ic(c):
    """Corrélation à dépasser pour ne pas être du hasard (≈ 2 écarts-types) : les fenêtres qui se chevauchent
    comptent pour moins d'observations indépendantes (n_eff)."""
    return 2 / math.sqrt(max(30, c.get("n_eff") or c.get("n", 0) / 6))


def etat_quantique(s, cl, etat=None):
    """Les 5 signaux → un seul état α|L⟩ + β|S⟩ avec α² + β² = 1. P(long) = α²."""
    poids = poids_effectifs(cl, etat)
    z = sum(poids[k][0] * poids[k][1] * s[k] for k in SIGNAUX[cl])
    p_long = 1 / (1 + math.exp(-4 * z))
    return {"z": round(z, 4), "p_long": round(p_long, 4), "alpha": round(math.sqrt(p_long), 4),
            "beta": round(math.sqrt(1 - p_long), 4)}


def _apprendre(pos, gain):
    """Après une clôture (vraie ou fantôme) : les signaux qui avaient vu juste pèsent un peu plus, les autres moins."""
    sig = pos.get("signaux")
    if not sig:
        return
    cl = pos.get("classe", classe(pos["symbole"]))
    poids = poids_effectifs(cl)
    d = 1 if pos["sens"] == "long" else -1
    y = 1 if gain > 0 else -1
    appris = charger()["apprentissage"].setdefault(cl, {})
    for k, v in sig.items():
        if k in poids:
            appris[k] = round(_borne(appris.get(k, 1.0) * math.exp(0.15 * y * d * poids[k][0] * v), 0.3, 3.0), 4)


# ---------------------------------------------------------------- signaux crypto -----------------------------

def signaux_crypto(symbole):
    """Les 5 signaux d'une crypto, chacun entre -1 (pousse à la baisse) et +1 (pousse à la hausse), bruts."""
    b1 = bougies(symbole, "1m", 60)
    b5 = bougies(symbole, "5m", 288)
    s, details = {}, {}
    # 1. flux d'ordres : part des achats « agressifs » (au prix demandé) dans le volume des 30 dernières minutes
    vol = sum(b["v"] for b in b1[-30:]) or 1e-12
    achat = sum(b["achat"] for b in b1[-30:])
    s["flux"] = _borne((2 * achat / vol - 1) * 4)
    details["flux"] = f"{achat / vol:.0%} d'achats agressifs (30 min)"
    # 2. volatilité : rendement des dernières 24 h rapporté à la volatilité normale (sur ~80 jours, cette mesure a
    #    plutôt annoncé un retour en arrière : la calibration la met alors presque de côté)
    rendements = [math.log(b5[i]["c"] / b5[i - 1]["c"]) for i in range(1, len(b5))]
    sigma = (sum(r * r for r in rendements) / len(rendements)) ** 0.5 or 1e-9
    r24 = math.log(b5[-1]["c"] / b5[0]["c"])
    s["volatilite"] = math.tanh(r24 / (sigma * math.sqrt(len(b5) - 1)) / 1.5)
    details["volatilite"] = f"{r24:+.2%} en 24 h, volatilité {sigma * math.sqrt(288):.1%}/jour"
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
    # 5. financement : quand les acheteurs paient cher pour rester, la foule est déjà « longue » → à contre-courant
    taux = _financement(symbole)
    s["financement"] = 0.0 if taux is None else _borne(-math.tanh(taux / 0.0003))
    details["financement"] = "indisponible" if taux is None else f"{taux * 100:+.4f} % toutes les 8 h"
    try:
        oi = _lire(f"https://fapi.binance.com/futures/data/openInterestHist?symbol={symbole}&period=1h&limit=25")
        avant, apres = float(oi[0]["sumOpenInterestValue"]), float(oi[-1]["sumOpenInterestValue"])
        details["interet_ouvert"] = f"{apres / 1e6:,.0f} M$, {apres / avant - 1:+.1%} en 24 h"
    except Exception:
        pass
    return s, details, b5, sigma, taux


# ---------------------------------------------------------------- signaux actions -----------------------------

def _ema(valeurs, n):
    k, sortie, m = 2 / (n + 1), [], valeurs[0]
    for v in valeurs:
        m = v * k + m * (1 - k)
        sortie.append(m)
    return sortie


def _series_action(b, spy):
    """Prépare les séries d'une action (bougies jour) pour calculer les signaux à n'importe quel jour i."""
    c = b["c"]
    jour_spy = {t // 86400: v for t, v in zip(spy["t"], spy["c"])} if spy else {}
    spy_aligne, dernier = [], None
    for t in b["t"]:
        dernier = jour_spy.get(t // 86400, dernier)
        spy_aligne.append(dernier)
    hausses, baisses, rsi = [0.0], [0.0], [50.0]
    moy_h = moy_b = None
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        h, ba = max(d, 0), max(-d, 0)
        if i < 15:
            hausses.append(h); baisses.append(ba); rsi.append(50.0)
            if i == 14:
                moy_h, moy_b = sum(hausses[1:]) / 14, sum(baisses[1:]) / 14
            continue
        moy_h = (moy_h * 13 + h) / 14
        moy_b = (moy_b * 13 + ba) / 14
        rsi.append(100 - 100 / (1 + moy_h / moy_b) if moy_b else 100.0)
    return {"c": c, "v": b["v"], "h": b["h"], "l": b["l"], "ema50": _ema(c, 50), "ema200": _ema(c, 200),
            "spy": spy_aligne, "rsi": rsi}


def _signaux_action_jour(x, i):
    c, v = x["c"], x["v"]
    r = [math.log(c[j] / c[j - 1]) for j in range(i - 59, i + 1)]
    sigma = statistics.pstdev(r) or 1e-4
    s = {}
    ecart = (c[i] / x["ema50"][i] - 1) / (sigma * math.sqrt(20))
    s["tendance"] = _borne(0.6 * math.tanh(ecart) + 0.4 * (1 if x["ema50"][i] > x["ema200"][i] else -1))
    # momentum « 12-1 » : les 12 derniers mois sans le dernier (le dernier mois a plutôt tendance à se retourner)
    s["momentum"] = math.tanh(math.log(c[i - 21] / c[i - 252]) / (sigma * math.sqrt(231)) / 1.5)
    moy50 = sum(v[i - 49:i + 1]) / 50 or 1
    r5 = math.log(c[i] / c[i - 5])
    s["volume"] = _borne((sum(v[i - 4:i + 1]) / 5 / moy50 - 1) * (1 if r5 > 0 else -1) * 1.5)
    if x["spy"][i] and x["spy"][i - 20]:
        relatif = math.log(c[i] / c[i - 20]) - math.log(x["spy"][i] / x["spy"][i - 20])
        s["force"] = math.tanh(relatif / (sigma * math.sqrt(20)))
    else:
        s["force"] = 0.0
    s["rsi"] = _borne((50 - x["rsi"][i]) / 30)
    return s, sigma


_spy = {"t": 0, "b": None}


def _spy_jour():
    if not _spy["b"] or time.time() - _spy["t"] > 3600:
        _spy["b"], _spy["t"] = marche.bougies("SPY", "1d", 600), time.time()
    return _spy["b"]


def analyser_action(symbole):
    b = marche.bougies(symbole, "1d", 400)
    if len(b["c"]) < 270:
        raise RuntimeError("pas assez d'historique")
    x = _series_action(b, _spy_jour())
    i = len(b["c"]) - 1
    s, sigma = _signaux_action_jour(x, i)
    etat = etat_quantique(s, "action")
    c = b["c"]
    details = {"tendance": f"prix {c[i] / x['ema50'][i] - 1:+.1%} vs moyenne 50 j, "
                           f"{'au-dessus' if x['ema50'][i] > x['ema200'][i] else 'en dessous'} de la moyenne 200 j",
               "momentum": f"{c[i - 21] / c[i - 252] - 1:+.1%} sur 12 mois (hors dernier mois)",
               "volume": f"volume 5 j = {sum(x['v'][i - 4:i + 1]) / 5 / (sum(x['v'][i - 49:i + 1]) / 50 or 1):.2f}× la moyenne",
               "force": "face au S&P 500 sur 20 j" + (f" : {math.log(c[i] / c[i - 20]) - math.log(x['spy'][i] / x['spy'][i - 20]):+.1%}" if x['spy'][i] and x['spy'][i - 20] else ""),
               "rsi": f"RSI 14 j = {x['rsi'][i]:.0f}"}
    atr = sum(max(x["h"][j], c[j - 1]) - min(x["l"][j], c[j - 1]) for j in range(i - 13, i + 1)) / 14 / c[i]
    sl = _borne(atr * 2, 0.015, 0.12)
    tp = sl * 1.8
    sens = "short" if vente_possible(symbole) and etat["p_long"] < 0.5 else "long"
    p_dir = etat["p_long"] if sens == "long" else 1 - etat["p_long"]
    mc = monte_carlo(c[-251:], sens, p_dir, sigma, tp, sl, pas=HORIZON_ACTION, tous_les=1, frais=_taux_frais(symbole, "action"))
    try:
        horaire = marche.bougies(symbole, "1h", 100)
        prix, mini = horaire["c"][-1], [round(v, 6) for v in horaire["c"][-96:]]
    except Exception:
        prix, mini = c[-1], [round(v, 6) for v in c[-96:]]
    ouvert, texte_ouvert = extras.ouvert_calme(symbole)
    return {"symbole": symbole, "classe": "action", "nom": extras.nom(symbole), "signaux": {k: round(v, 3) for k, v in s.items()},
            "details": details, **etat, "sens": sens, "p_dir": round(p_dir, 4), "mc": mc, "prix": prix,
            "var24": round((prix / c[-2] - 1) * 100, 2), "t": time.time(), "mini": mini,
            "ouvert": ouvert, "horaire": texte_ouvert}


# ---------------------------------------------------------------- Monte-Carlo et analyse -----------------------

def monte_carlo(fermetures, sens, p_dir, sigma, tp, sl, pas=144, tous_les=6, frais=FRAIS["crypto"], tirages=NB_TIRAGES):
    """80 trajectoires en rééchantillonnant les rendements passés, avec une légère pente donnée par l'état
    (hypothèse : le signal a un peu raison). Cryptos : 12 h par pas de 5 min ; actions : 10 jours de Bourse."""
    rendements = [math.log(fermetures[i] / fermetures[i - 1]) for i in range(1, len(fermetures))]
    moyenne = sum(rendements) / len(rendements)
    centres = [r - moyenne for r in rendements]
    pente = (p_dir - 0.5) * 0.04 * sigma * math.sqrt(144 / pas)
    gains, pertes, chemins = [], [], []
    graine = random.Random(int(time.time()) // 60)
    haut, bas = math.log(1 + tp), math.log(1 - sl)
    for _ in range(tirages):
        x, chemin = 0.0, [0.0]
        for k in range(pas):
            x += graine.choice(centres) + pente if sens == "long" else -graine.choice(centres) + pente
            if k % tous_les == tous_les - 1:
                chemin.append(round(x, 5))
            if x >= haut or x <= bas:
                x = haut if x >= haut else bas
                chemin.append(round(x, 5))
                break
        resultat = math.exp(x) - 1 - 2 * frais            # sinon : fermée à la fin, au prix du moment
        (gains if resultat > 0 else pertes).append(resultat)
        chemins.append({"c": chemin, "g": resultat > 0})
    p = len(gains) / tirages
    gain_moyen = sum(gains) / len(gains) if gains else 0.0
    perte_moyenne = -sum(pertes) / len(pertes) if pertes else 1e-9
    b = gain_moyen / perte_moyenne if perte_moyenne > 0 else 0.0
    kelly = p - (1 - p) / b if b > 0 else -1.0             # f* = (p·b − q) / b
    return {"p": round(p, 3), "b": round(b, 2), "kelly": round(max(-1.0, kelly), 4), "chemins": chemins,
            "tp": round(tp, 4), "sl": round(sl, 4), "pas": pas}


def analyser_crypto(symbole):
    s, details, b5, sigma, taux = signaux_crypto(symbole)
    etat = etat_quantique(s, "crypto")
    sens = "long" if etat["p_long"] >= 0.5 else "short"
    p_dir = etat["p_long"] if sens == "long" else 1 - etat["p_long"]
    # stop ≈ 1 écart-type du mouvement attendu sur 12 h (σ 5 min × √144) : assez loin du bruit pour que les frais
    # (0,1 % l'aller-retour) ne mangent qu'une petite part du risque ; objectif 1,8 fois plus loin
    sl = _borne(sigma * 12, 0.012, 0.08)
    tp = sl * 1.8
    mc = monte_carlo([b["c"] for b in b5], sens, p_dir, sigma, tp, sl, frais=_taux_frais(symbole, "crypto"))
    return {"symbole": symbole, "classe": "crypto", "nom": court(symbole), "signaux": {k: round(v, 3) for k, v in s.items()},
            "details": details, **etat, "sens": sens, "p_dir": round(p_dir, 4), "mc": mc, "prix": b5[-1]["c"],
            "t": time.time(), "mini": [round(b["c"], 8) for b in b5[-96:]], "taux": taux, "ouvert": True,
            "sigma": sigma}


def analyser(symbole):
    return analyser_crypto(symbole) if classe(symbole) == "crypto" else analyser_action(symbole)


# ---------------------------------------------------------------- calibration quotidienne ------------------

def _rang(x):
    ordre = sorted(range(len(x)), key=lambda i: x[i])
    r = [0] * len(x)
    for k, i in enumerate(ordre):
        r[i] = k
    return r


def _ic(a, b):
    if len(a) < 50:
        return 0.0
    try:
        return statistics.correlation(_rang(a), _rang(b))
    except statistics.StatisticsError:
        return 0.0


def calibrer():
    """Mesure, sur l'historique récent, si chaque signal a annoncé la bonne direction (corrélation de rang entre le
    signal et le rendement qui a suivi). Cryptos : ~80 jours en bougies d'1 h, horizon 12 h. Actions : ~2 ans, 10 jours."""
    if _analyse["calibration"]:
        return
    _analyse["calibration"] = True
    try:
        res = {"flux": ([], []), "volatilite": ([], [])}
        for sym in CRYPTOS:
            try:
                b, fin = [], None
                for _ in range(2):
                    params = dict(symbol=sym, interval="1h", limit=1000)
                    if fin:
                        params["endTime"] = fin
                    lot = _spot("/api/v3/klines", **params)
                    b, fin = lot + b, lot[0][0] - 1
            except Exception:
                continue
            c = [float(x[4]) for x in b]
            v = [float(x[5]) for x in b]
            tb = [float(x[9]) for x in b]
            r = [math.log(c[i] / c[i - 1]) for i in range(1, len(c))]
            sig = statistics.pstdev(r) or 1e-9
            for i in range(30, len(c) - 12, 2):
                avenir = math.log(c[i + 12] / c[i])
                res["flux"][0].append(sum(tb[i - 1:i + 1]) / max(1e-12, sum(v[i - 1:i + 1])) - 0.5)
                res["flux"][1].append(avenir)
                res["volatilite"][0].append(math.log(c[i] / c[i - 24]) / sig)
                res["volatilite"][1].append(avenir)
        cal_crypto = {k: {"ic": round(_ic(*v), 4), "n": len(v[0]), "n_eff": len(v[0]) // 6} for k, v in res.items()}
        res_a = {k: ([], []) for k in SIGNAUX["action"]}
        spy = _spy_jour()
        for sym in liste_actions():
            try:
                b = marche.bougies(sym, "1d", 600)
                x = _series_action(b, spy)
            except Exception:
                continue
            for i in range(260, len(b["c"]) - HORIZON_ACTION, 2):
                s, _ = _signaux_action_jour(x, i)
                avenir = math.log(b["c"][i + HORIZON_ACTION] / b["c"][i])
                for k, val in s.items():
                    res_a[k][0].append(val)
                    res_a[k][1].append(avenir)
        cal_action = {k: {"ic": round(_ic(*v), 4), "n": len(v[0]), "n_eff": len(v[0]) // 5} for k, v in res_a.items()}
        with _verrou:
            etat = charger()
            etat["calibration"] = {"t": time.time(), "crypto": cal_crypto, "action": cal_action}
            inverses = [f"{k} ({c['ic']:+.3f})" for cl in (cal_crypto, cal_action) for k, c in cl.items()
                        if c["n"] >= 300 and c["ic"] <= -_seuil_ic(c)]
            _tracer("coeur", "calibration : " + (("contredits, presque ignorés → " + ", ".join(inverses)) if inverses
                                                 else "tous les signaux gardent leur sens"))
            _sauver()
    finally:
        _analyse["calibration"] = False


# ---------------------------------------------------------------- le compte (positions simulées) --------------

def _pnl(pos, prix):
    sens = 1 if pos["sens"] == "long" else -1
    return sens * (prix - pos["entree"]) / pos["entree"] * pos["notionnel"]


def _cout_financement(pos):
    if pos.get("classe") not in ("crypto", "tendance") or not pos.get("taux"):
        return 0.0
    heures = (time.time() - pos["ouvert_le"]) / 3600
    return pos["taux"] * pos["notionnel"] * heures / 8 * (1 if pos["sens"] == "long" else -1)


def valeur(etat=None):
    etat = etat or charger()
    return etat["cash"] + sum(p["marge"] + _pnl(p, p.get("prix", p["entree"])) - _cout_financement(p)
                              for p in etat["positions"])


def _fermer(pos, prix, motif):
    etat = charger()
    frais = pos["notionnel"] * _ft(pos)
    financement = _cout_financement(pos)
    gain = max(-pos["marge"], _pnl(pos, prix) - frais - financement)
    etat["cash"] += pos["marge"] + gain
    etat["positions"].remove(pos)
    fill = {**pos, "sortie": prix, "gain": round(gain, 2), "motif": motif, "ferme_le": time.time(),
            "financement": round(financement, 2)}
    fill.pop("prix", None)
    etat["fills"].append(fill)
    del etat["fills"][:-300]
    _compter_ordre()
    try:
        with ARCHIVE.open("a", encoding="utf-8") as fa:
            fa.write(json.dumps(fill, ensure_ascii=False) + "\n")
    except OSError:
        pass
    _compter(etat["cumul"], fill)
    if _famille(pos) in ("ia", "moi"):        # les IA apprennent aussi de TES opérations
        _apprendre(pos, gain)
        sources.noter(etat.setdefault("sources_notes", {}), pos, gain)
    if pos.get("proba_gain") is not None:                 # calibration : Fable et le Monte-Carlo avaient-ils raison ?
        y = 1.0 if gain > 0 else 0.0
        etat.setdefault("brier", []).append({"fable": round((pos["proba_gain"] - y) ** 2, 4),
                                             "mc": round((pos["mc"] - y) ** 2, 4)})
        del etat["brier"][:-200]
    _tracer("exec", _esp(f"{motif} {court(pos['symbole'])} {pos['sens']} {pos['levier']}x : "
                         f"{pos['entree']:.6g} → {prix:.6g}, {gain:+,.2f} $"))
    if _famille(pos) in ("ia", "moi"):
        threading.Thread(target=_tirer_lecon, args=(dict(fill),), daemon=True).start()
    return fill


def _nouvelle_position(analyse, decision, marge):
    prix = analyse["prix"]
    levier = int(decision["levier"])
    sens = 1 if decision["sens"] == "long" else -1
    sl = prix * (1 - sens * decision["sl_pct"] / 100)
    return {"id": uuid.uuid4().hex[:8], "symbole": analyse["symbole"], "classe": analyse["classe"],
            "nom": analyse.get("nom"), "sens": decision["sens"], "levier": levier, "entree": prix, "prix": prix,
            "marge": round(marge, 2), "notionnel": round(marge * levier, 2), "ouvert_le": time.time(),
            "tp": prix * (1 + sens * decision["tp_pct"] / 100), "sl": sl, "sl_initial": sl,
            "liquidation": prix * (1 - sens * 0.9 / levier) if levier > 1 else 0.0 if sens > 0 else prix * 10,
            "raison": decision["raison"], "p_long": analyse["p_long"], "p_dir": analyse["p_dir"],
            "mc": analyse["mc"]["p"], "kelly": analyse["mc"]["kelly"], "signaux": analyse["signaux"],
            "taux": analyse.get("taux"), "proba_gain": decision.get("proba_gain"),
            "regime": _regime_de(charger(), analyse["classe"]),
            "tendance_fond": _tendance_fond(analyse["symbole"]) if analyse["classe"] == "crypto" else None,
            "frais_taux": _taux_frais(analyse["symbole"], analyse["classe"]),
            "sources": sources.votes(analyse["symbole"], analyse["classe"],
                                     (charger()["pieces"].get(analyse["symbole"]) or {}).get("var24"))}


def _facteurs_prudence(etat, analyse, mc):
    """Réduction de mise : événement proche sur l'actif (résultats…), marché en crise (baisse + panique)."""
    facteur, notes = 1.0, []
    v = etat.get("veille", {}).get(analyse["symbole"])
    if v and v.get("risque") and time.time() - v.get("t", 0) < 86400:
        facteur *= 0.5
        notes.append("événement proche ×0.5")
    if _regime_de(etat, analyse["classe"]) == "crise":
        k = FACTEUR_CRISE["action" if analyse["classe"] == "action" else "crypto"]
        facteur *= k
        notes.append(f"marché en crise ×{k}")
    return facteur, notes


def _taille(etat, analyse, decision, mc):
    """La mise (marge engagée), en combinant quatre règles classiques de gestion du risque :
    1. Kelly fractionnel « rétréci » : f* = (p·b − q) / b, avec p = moyenne du Monte-Carlo et de l'estimation de Fable
       (deux avis valent mieux qu'un, et Kelly est très sensible à une probabilité surestimée), × la fraction choisie ;
    2. risque fixe par opération : si le stop est touché, on ne perd pas plus de X % du compte (souvent 1 %) ;
    3. contrôle du recul : plus le compte est loin de son sommet, plus les mises rétrécissent (au plus /4) ;
    4. corrélation : déjà 2 positions dans le même sens sur la même famille ? c'est presque le même pari → mise /2."""
    r, v = etat["reglages"], valeur(etat)
    p_fable = _borne(float(decision.get("proba_gain") or mc["p"]), 0.05, 0.95)
    p = (mc["p"] + p_fable) / 2
    kelly = p - (1 - p) / mc["b"] if mc["b"] > 0 else -1
    limite = r["mise_max"] if analyse["classe"] == "crypto" else min(0.5, r["mise_max"] * 1.5)
    mise_kelly = v * min(limite, r["kelly_fraction"] * max(0.0, kelly))
    mise_risque = v * r["risque_par_operation"] / (decision["sl_pct"] / 100) / decision["levier"]
    recul = max(0.0, 1 - v / etat["sommet"]) if etat["sommet"] else 0.0
    f_recul = max(0.25, 1 - recul / r["recul_max"])
    memes = sum(1 for x in etat["positions"] if x.get("classe") == analyse["classe"] and x["sens"] == decision["sens"])
    f_corr = 0.5 if memes >= 2 else 1.0
    f_prudence, notes = _facteurs_prudence(etat, analyse, mc)
    f_risque, notes_risque = _responsable_risque(etat, analyse, decision, v)
    notes += notes_risque
    mise = min(mise_kelly, mise_risque) * f_recul * f_corr * f_prudence * f_risque
    ff = _facteur_frein(etat)
    if ff < 1:
        mise *= ff
        notes.append("frein de sécurité ×" + str(ff).replace(".", ","))
    libre = _capital_ia_libre(etat)
    if mise > libre:
        notes.append(f"plafonnée à la part libre des IA ({libre:,.0f} $)")
        mise = libre
    detail = (f"Kelly {kelly:+.3f} (p {p:.2f}) → {mise_kelly:,.0f} $ ; règle des {r['risque_par_operation']:.1%} → "
              f"{mise_risque:,.0f} $ ; recul ×{f_recul:.2f} ; corrélation ×{f_corr:.1f}"
              + "".join(" ; " + n for n in notes))
    return mise, _esp(detail)


def _niveau_frein(etat, v=None):
    """0 : normal ; 1 : recul ≥ 10 % (tout divisé par 2) ; 2 : recul ≥ 20 % (tout s'arrête jusqu'à ta reprise)."""
    fr = etat.setdefault("frein", {"niveau": 0, "sommet": etat.get("sommet") or valeur(etat)})
    v = valeur(etat) if v is None else v
    fr["sommet"] = max(fr.get("sommet") or v, v)
    recul = 1 - v / fr["sommet"] if fr["sommet"] else 0.0
    avant = fr.get("niveau", 0)
    niveau = niveau_frein(recul, avant)
    if niveau != avant:
        fr.update(niveau=niveau, t=time.time())
        _tracer("coeur", {0: "frein de sécurité levé : le compte est revenu à moins de 10 % de son sommet",
                          1: f"⚠ FREIN DE SÉCURITÉ : le compte a reculé de {recul:.0%} depuis son sommet → toutes les mises "
                             "et la taille des desks sans IA sont divisées par 2",
                          2: f"⛔ FREIN DE SÉCURITÉ : recul de {recul:.0%} → plus aucune ouverture ni rééquilibrage jusqu'à "
                             "ton accord (bouton « Reprendre »)"}[niveau])
    fr["recul"] = round(recul, 4)
    return niveau


def _facteur_frein(etat):
    return {0: 1.0, 1: 0.5, 2: 0.0}[_niveau_frein(etat)]


def reprendre_frein():
    """Le propriétaire relance après un arrêt : le sommet de référence repart de la valeur actuelle."""
    with _verrou:
        etat = charger()
        v = valeur(etat)
        etat["frein"] = {"niveau": 0, "sommet": v, "t": time.time(), "reprise": time.time()}
        _tracer("coeur", f"frein de sécurité : reprise demandée par le propriétaire (référence {v:,.0f} $)")
        _sauver()
        return {"ok": True}


def _capital_ia_libre(etat):
    """Les IA n'engagent que LEUR part du compte (le reste revient aux desks tendance et momentum, et l'argent
    libre n'est pas à elles s'il sert à tes propres achats) : part IA × valeur − marges déjà engagées par les IA,
    sans dépasser l'argent réellement libre."""
    v = valeur(etat)
    engage = sum(p["marge"] for p in etat["positions"] if _famille(p) == "ia")
    return max(0.0, min(_parts(etat["reglages"])["ia"] * v - engage, etat["cash"]))


def _refus_risque(etat, cl):
    """Les sens que le responsable du risque refusera d'office (exposition nette > EXPO_MAX), pour le dire AVANT."""
    v = valeur(etat)
    nette = sum(p["notionnel"] * (1 if p["sens"] == "long" else -1) for p in etat["positions"]
                if classe(p["symbole"]) == cl) / max(v, 1)
    return [sens for sens, signe in (("long", 1), ("short", -1)) if nette * signe > EXPO_MAX], nette


def _responsable_risque(etat, analyse, decision, v):
    """Le responsable du risque (sans IA) regarde le compte ENTIER, tous desks confondus :
    - le même actif déjà tenu dans le même sens par un autre desk (tendance, momentum, toi) : c'est un pari en double → ×0,5 ;
    - l'exposition NETTE de la famille d'actifs dans ce sens : au-delà de 40 % du compte → ×0,5, au-delà de 60 % → refus."""
    f, notes = 1.0, []
    if any(p["symbole"] == analyse["symbole"] and p["sens"] == decision["sens"] and _famille(p) != "ia"
           for p in etat["positions"]):
        f *= 0.5
        notes.append("déjà tenu dans ce sens par un autre desk ×0,5")
    signe = 1 if decision["sens"] == "long" else -1
    nette = sum(p["notionnel"] * (1 if p["sens"] == "long" else -1) for p in etat["positions"]
                if classe(p["symbole"]) == analyse["classe"]) * signe / max(v, 1)
    if nette > EXPO_MAX:
        f = 0.0
        notes.append(f"exposition nette {analyse['classe']} {'hausse' if signe > 0 else 'baisse'} {nette:.0%} du compte : refus")
    elif nette > EXPO_REDUITE:
        f *= 0.5
        notes.append(f"exposition nette {nette:.0%} du compte ×0,5")
    return f, notes


def _ouvrir(analyse, decision, verif, mise):
    etat = charger()
    marge = round(min(mise, etat["cash"]), 2)
    if marge < 1:
        return None
    pos = _nouvelle_position(analyse, decision, marge)
    gf = _garde_fou(etat, analyse["symbole"], pos["notionnel"])
    if gf:
        _tracer("exec", f"⚠ garde-fou : ouverture de {court(analyse['symbole'])} annulée — {gf}")
        return None
    _compter_ordre()
    pos["verif"] = verif["score"]
    etat["cash"] -= marge + pos["notionnel"] * _ft(pos)
    etat["positions"].append(pos)
    _tracer("exec", _esp(f"OUVERT {court(analyse['symbole'])} {decision['sens']} {pos['levier']}x, mise "
                         f"{marge:,.0f} $, objectif {pos['tp']:.6g}, stop {pos['sl']:.6g}"))
    return pos


def _ombre(analyse, decision, mise, pourquoi):
    """Une opération refusée est suivie « en fantôme » (sans argent) : on saura si le refus a fait gagner."""
    pos = _nouvelle_position(analyse, decision, max(mise, 100))
    pos["pourquoi"] = pourquoi
    charger()["ombres"].append(pos)
    del _etat["ombres"][:-20]


def _resultat(pos, p):
    """'OBJECTIF' / 'STOP' / 'LIQUIDÉ' / 'DURÉE' ou None, et met à jour le stop suiveur."""
    long_ = pos["sens"] == "long"
    sens = 1 if long_ else -1
    if pos["levier"] > 1 and ((long_ and p <= pos["liquidation"]) or (not long_ and p >= pos["liquidation"])):
        return "LIQUIDÉ"
    if (long_ and p >= pos["tp"]) or (not long_ and p <= pos["tp"]):
        return "OBJECTIF"
    if (long_ and p <= pos["sl"]) or (not long_ and p >= pos["sl"]):
        return "STOP"
    if pos.get("tendance") or pos.get("manuel") or pos.get("momentum"):
        return None                       # desk tendance : revu chaque jour ; tes positions : seulement ton stop / objectif
    r = _etat["reglages"]
    duree = r["duree_max_h"] * 3600 if pos["classe"] == "crypto" else r["duree_max_jours_actions"] * 86400
    if time.time() - pos["ouvert_le"] > duree:
        return "DURÉE"
    if r.get("stop_suiveur", True):
        risque = abs(pos["entree"] - pos.get("sl_initial", pos["sl"]))
        avance = sens * (p - pos["entree"])
        nouveau = None
        if avance >= 1.5 * risque:
            nouveau = p - sens * risque                                     # suit le prix à 1 risque de distance
        elif avance >= risque:
            nouveau = pos["entree"] * (1 + sens * 2.5 * _ft(pos))   # au prix d'entrée, frais couverts
        if nouveau is not None and sens * (nouveau - pos["sl"]) > 0:
            pos["sl"] = nouveau
            pos["suiveur"] = True
    return None


def suivre_positions(avec_actions=False):
    """Toutes les 15 s : prix crypto, objectif / stop / liquidation / durée, stop suiveur, courbe du capital.
    Actions : toutes les minutes, et seulement Bourse ouverte."""
    prix = _prix_cryptos()
    actions = {}
    if avec_actions:
        with _verrou:
            a_suivre = {p["symbole"] for p in charger()["positions"] + _etat["ombres"] if p.get("classe") == "action"}
        for sym in a_suivre:
            if extras.ouvert(sym)[0]:
                try:
                    actions[sym] = _prix_action(sym)
                except Exception:
                    pass
    with _verrou:
        etat = charger()
        for sym, d in list(prix.items()):
            avant = etat["pieces"].get(sym, {}).get("prix")
            if avant and abs(d["prix"] / avant - 1) > SAUT_MAX:
                _gf["anomalie"] = {"symbole": sym, "saut": d["prix"] / avant - 1, "t": time.time()}
                _tracer("coeur", _esp(f"⚠ garde-fou : prix aberrant pour {court(sym)} ({avant:.6g} → {d['prix']:.6g}, "
                                      f"{d['prix'] / avant - 1:+.0%} en 15 s) : ignoré, pas d'ouverture pendant 15 min"))
                del prix[sym]
                continue
            _prix_vu[sym] = time.time()
            etat["pieces"].setdefault(sym, {}).update(prix=d["prix"], var24=d["var24"])
        for sym, p in actions.items():
            etat["pieces"].setdefault(sym, {})["prix"] = p
        tous = {**{s: d["prix"] for s, d in prix.items()}, **actions}
        for pos in list(etat["positions"]):
            p = tous.get(pos["symbole"])
            if not p:
                continue
            pos["prix"] = p
            motif = _resultat(pos, p)
            if motif:
                _fermer(pos, pos["liquidation"] if motif == "LIQUIDÉ" else p, motif)
        for pos in list(etat["ombres"]):
            p = tous.get(pos["symbole"])
            if not p:
                continue
            pos["prix"] = p
            motif = _resultat(pos, p)
            if motif:
                frais = pos["notionnel"] * _ft(pos) * 2
                gain = round(max(-pos["marge"], _pnl(pos, p) - frais), 2)
                etat["ombres"].remove(pos)
                etat["ombres_closes"].append({k: pos[k] for k in ("symbole", "classe", "sens", "levier", "entree",
                                                                   "marge", "pourquoi", "ouvert_le")}
                                             | {"sortie": p, "gain": gain, "motif": motif, "ferme_le": time.time()})
                del etat["ombres_closes"][:-200]
                _apprendre(pos, gain)
                sources.noter(etat.setdefault("sources_notes", {}), pos, gain)
                _tracer("coeur", _esp(f"fantôme {court(pos['symbole'])} {pos['sens']} ({pos['pourquoi']}) : {motif}, "
                                      f"{gain:+,.2f} $ — le refus {'a évité une perte' if gain < 0 else 'a coûté un gain'}"))
        v = valeur(etat)
        etat["sommet"] = max(etat["sommet"], v)
        _niveau_frein(etat, v)
        etat["pire_recul"] = min(etat["pire_recul"], v - etat["sommet"])
        if time.time() - etat["courbe"][-1][0] >= 60:
            etat["courbe"].append([int(time.time()), round(v, 2)])
            del etat["courbe"][:-3000]
        _interets(etat)
        jour = time.strftime("%Y-%m-%d", time.gmtime())
        cj = etat.setdefault("courbe_jour", [])
        if not cj or cj[-1][0] != jour:
            res_j = _resultats_desks(etat)
            cj.append([jour, round(v, 2)] + [res_j[k] for k in FAMILLES])
        else:
            cj[-1][1] = round(v, 2)
            res_j = _resultats_desks(etat)
            cj[-1][2:] = [res_j[k] for k in FAMILLES]
        if time.time() - etat["courbe_desks"][-1][0] >= COURBE_DESKS_PAS:
            res = _resultats_desks(etat)
            etat["courbe_desks"].append([int(time.time())] + [res[k] for k in FAMILLES])
            del etat["courbe_desks"][:-3000]
        _sauver()


# ---------------------------------------------------------------- les IA -------------------------------------

SCHEMA_DECISION = {"type": "object", "additionalProperties": False,
                   "required": ["action", "symbole", "sens", "levier", "tp_pct", "sl_pct", "confiance", "proba_gain",
                                "part", "raison"],
                   "properties": {"action": {"type": "string", "enum": ["ouvrir", "attendre", "fermer_proprietaire"]},
                                  "part": {"type": "number"},
                                  "symbole": {"type": "string"}, "sens": {"type": "string", "enum": ["long", "short"]},
                                  "levier": {"type": "integer"}, "tp_pct": {"type": "number"},
                                  "sl_pct": {"type": "number"}, "confiance": {"type": "number"},
                                  "proba_gain": {"type": "number"}, "raison": {"type": "string"}}}
SCHEMA_VERIF = {"type": "object", "additionalProperties": False, "required": ["accord", "score", "critique"],
                "properties": {"accord": {"type": "boolean"}, "score": {"type": "number"},
                               "critique": {"type": "string"}}}


def _cout(modele, u):
    prix = config.MODELES.get(modele, config.MODELES[DECIDEUR])["prix"]
    outils = getattr(u, "server_tool_use", None)
    recherches = (getattr(outils, "web_search_requests", 0) or 0) if outils else 0
    return ((u.input_tokens or 0) * prix[0] + (u.output_tokens or 0) * prix[1]
            + (getattr(u, "cache_read_input_tokens", 0) or 0) * prix[2]
            + (getattr(u, "cache_creation_input_tokens", 0) or 0) * prix[0] * 2) / 1e6 + recherches * 0.01


def _ajouter_cout(cout):
    with _verrou:
        etat = charger()
        _jour(etat)
        etat["appels"]["cout"] = round(etat["appels"]["cout"] + cout, 4)


def _erreur_credit(e):
    t = str(e).lower()
    return "credit balance" in t or "billing" in t or "insufficient_quota" in t


def _signaler_credit(e):
    with _verrou:
        etat = charger()
        etat["alerte_api"] = {"t": time.time(), "jusqua": time.time() + 3600,
                              "texte": "crédit de l'API Anthropic épuisé : recharger le compte (console.anthropic.com)"}
        _sauver()
    _tracer("coeur", "⚠ crédit de l'API Anthropic épuisé : les IA se mettent en pause 1 h (les desks sans IA continuent)",
            remplacer=True)


def _appeler(modele, consigne, message, schema, effort):
    client = anthropic.Anthropic()
    reponse = client.beta.messages.create(
        model=modele, max_tokens=16000, messages=[{"role": "user", "content": message}],
        system=[{"type": "text", "text": consigne, "cache_control": {"type": "ephemeral", "ttl": "1h"}}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    servi = reponse.model if reponse.model in config.MODELES else modele
    consommation.enregistrer(servi, reponse.usage)
    cout = _cout(servi, reponse.usage)
    _ajouter_cout(cout)
    _fil.cout = getattr(_fil, "cout", 0.0) + cout
    if reponse.stop_reason == "refusal":
        raise RuntimeError("l'IA a refusé de répondre")
    texte = next(b.text for b in reponse.content if getattr(b, "type", "") == "text")
    return json.loads(texte), reponse.model


SCHEMA_VEILLE = {"type": "object", "additionalProperties": False, "required": ["actifs", "macro"],
                 "properties": {"actifs": {"type": "array", "items": {
                     "type": "object", "additionalProperties": False,
                     "required": ["symbole", "actualite", "prochain_evenement", "risque_evenement"],
                     "properties": {"symbole": {"type": "string"}, "actualite": {"type": "string"},
                                    "prochain_evenement": {"type": "string"}, "risque_evenement": {"type": "boolean"}}}},
                     "macro": {"type": "string"}}}
CONSIGNE_VEILLE = (
    "Tu es le documentaliste d'un desk de trading. Utilise OBLIGATOIREMENT l'outil web_search (au moins une recherche par actif, plus une pour le calendrier macro) ; ne réponds jamais de mémoire. Pour chaque actif demandé, cherche : 1) les nouvelles "
    "des 72 dernières heures qui peuvent faire bouger son prix (résultats, prévisions, rachats, procès, régulateur, "
    "piratage, ETF, déblocage de jetons, mise à jour du réseau…) ; 2) la date du prochain événement important "
    "(publication de résultats pour une action ; déblocage, vote ou mise à jour pour une crypto). Puis, dans « macro », "
    "les annonces économiques des 48 prochaines heures (inflation, emploi, Fed, BCE) et leur heure. Sois factuel et "
    "daté, 2 phrases maximum par actif, en français. Ne rapporte AUCUN cours ni variation de prix (les articles sont souvent en retard sur le marché ; le desk a déjà les prix en direct) : seulement les faits et les événements. risque_evenement = true si un événement majeur tombe dans les "
    "3 prochains jours. N'invente rien : si tu ne trouves rien, écris « rien de notable ». Recopie le symbole exact.")


def _veille(etat, candidats):
    """Sonnet cherche les actualités des meilleurs candidats (et le calendrier macro), gardées 3 h."""
    maintenant = time.time()
    veille = etat.setdefault("veille", {})
    a_chercher = [a for a in candidats[:NB_VEILLE]
                  if maintenant - veille.get(a["symbole"], {}).get("t", 0) > VEILLE_DUREE]
    macro_vieille = maintenant - veille.get("_macro", {}).get("t", 0) > VEILLE_DUREE
    if not a_chercher and not macro_vieille:
        return
    noms = "\n".join(f"- {a['symbole']} ({a.get('nom') or court(a['symbole'])}, "
                     f"{'crypto' if a['classe'] == 'crypto' else 'action'})" for a in a_chercher) or "- aucun (macro seulement)"
    message = [{"role": "user", "content": f"Date : {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}.\nActifs :\n{noms}"}]
    client = anthropic.Anthropic(timeout=240)
    _tracer("veille", "recherche les actualités : " + (", ".join(court(a["symbole"]) for a in a_chercher) or "calendrier macro"))
    for _ in range(4):                                   # « pause_turn » : la recherche continue côté serveur
        reponse = client.messages.create(
            model=DOCUMENTALISTE, max_tokens=8000, system=CONSIGNE_VEILLE, messages=message,
            tools=[{"type": "web_search_20260209", "name": "web_search", "max_uses": 14}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA_VEILLE}})
        consommation.enregistrer(DOCUMENTALISTE, reponse.usage)
        _ajouter_cout(_cout(DOCUMENTALISTE, reponse.usage))
        if reponse.stop_reason != "pause_turn":
            break
        message = message[:1] + [{"role": "assistant", "content": reponse.content}]
    texte = "".join(b.text for b in reponse.content if getattr(b, "type", "") == "text")
    try:
        trouve = json.loads(texte[texte.index("{"):texte.rindex("}") + 1])
    except ValueError:
        _tracer("veille", "réponse illisible, on décide sans les actualités")
        return
    with _verrou:
        for x in trouve.get("actifs", []):
            sym = next((a["symbole"] for a in a_chercher
                        if x["symbole"].upper().replace("/", "") in (a["symbole"], court(a["symbole"]))), None)
            if sym:
                veille[sym] = {"t": maintenant, "actualite": x["actualite"], "evenement": x["prochain_evenement"],
                               "risque": bool(x["risque_evenement"])}
                _tracer("veille", f"{court(sym)}{' ⚠' if x['risque_evenement'] else ''} : {x['actualite']} "
                                  f"· prochain événement : {x['prochain_evenement']}")
        if trouve.get("macro"):
            veille["_macro"] = {"t": maintenant, "texte": trouve["macro"]}
            _tracer("veille", f"macro : {trouve['macro']}")
        for k in [k for k, v in veille.items() if maintenant - v.get("t", 0) > 86400]:
            del veille[k]


def _veille_texte(etat, candidats):
    v = etat.get("veille", {})
    lignes = []
    for a in candidats:
        x = v.get(a["symbole"])
        if x:
            lignes.append(f"- {a['symbole']}{' [ÉVÉNEMENT PROCHE]' if x['risque'] else ''} (il y a "
                          f"{(time.time() - x['t']) / 3600:.1f} h) : {x['actualite']} Prochain événement : {x['evenement']}")
    if v.get("_macro"):
        lignes.append(f"- Macro (48 h) : {v['_macro']['texte']}")
    return "\n".join(lignes)


def _tirer_lecon(fill):
    """Claude Haiku tire une leçon courte de l'opération close ; Fable les relit avant de décider."""
    try:
        sig = ", ".join(f"{k} {v:+.2f}" for k, v in (fill.get("signaux") or {}).items())
        message = (f"Opération simulée close : {fill['sens']} {fill['symbole']} levier {fill['levier']}, entrée "
                   f"{fill['entree']:.6g}, sortie {fill['sortie']:.6g}, motif {fill['motif']}, résultat {fill['gain']:+.2f} $, "
                   f"durée {(fill['ferme_le'] - fill['ouvert_le']) / 3600:.1f} h. Signaux à l'entrée : {sig}. "
                   f"P(direction) {fill.get('p_dir') or 0:.2f}, Monte-Carlo {fill.get('mc') or 0:.0%}. Raison donnée : {fill.get('raison', '')}")
        if fill.get('manuel'):
            message = "Position prise À LA MAIN par le propriétaire du compte (pas par les IA). " + message
        tf = fill.get("tendance_fond")
        if tf is not None:
            message += (f" Tendance de fond sur {TENDANCE_JOURS} jours à l'entrée : {tf:+.1%} → opération "
                        f"{'DANS LE SENS de' if (tf > 0) == (fill['sens'] == 'long') else 'CONTRE'} cette tendance "
                        "(le desk tendance, sans IA, suit toujours ce sens).")
        client = anthropic.Anthropic()
        reponse = client.messages.create(
            model=RAPIDE, max_tokens=2000, output_config={"effort": "low"},
            system="Tu tires UNE leçon de trading concrète et réutilisable (une phrase, 25 mots maximum, en français) "
                   "d'une opération close. Pas de banalité ; ne cite que les chiffres fournis.",
            messages=[{"role": "user", "content": message}])
        consommation.enregistrer(RAPIDE, reponse.usage)
        _ajouter_cout(_cout(RAPIDE, reponse.usage))
        texte = "".join(b.text for b in reponse.content if getattr(b, "type", "") == "text").strip()
        if texte:
            with _verrou:
                charger()["lecons"].append({"t": time.time(), "symbole": fill["symbole"], "gain": fill["gain"], "texte": texte})
                del _etat["lecons"][:-30]
                _sauver()
    except Exception:
        pass


def _ligne(a):
    s = a["signaux"]
    sig = " ".join(f"{k} {v:+.2f}" for k, v in s.items())
    extra = ""
    if a["classe"] == "crypto":
        d = a.get("details", {})
        extra = (f" (financement réel {d.get('financement', '?')}"
                 + (f", intérêt ouvert {d['interet_ouvert']}" if d.get("interet_ouvert") else "") + ")")
    else:
        extra = f" [{a.get('nom')}, {a.get('horaire', '')}]"
    mc = a["mc"]
    esperance = mc["p"] * mc["b"] - (1 - mc["p"])            # en unités de perte moyenne, frais compris
    return (f"- {a['symbole']}{extra} prix {a['prix']:.6g} | {sig} | P(long)={a['p_long']:.2f} | Monte-Carlo "
            f"({a['sens']}) : {mc['p']:.0%} de trajectoires gagnantes, objectif +{mc['tp']:.2%} / stop -{mc['sl']:.2%}, "
            f"gain moyen / perte moyenne RÉELS b={mc['b']:.2f} (beaucoup de trajectoires finissent sans toucher "
            f"l'objectif), espérance E={esperance:+.2f}, Kelly {mc['kelly']:+.3f}")


def _fiabilite(etat):
    """Quand l'état annonçait telle probabilité, combien d'opérations ont vraiment gagné ?"""
    lignes = []
    for bas, haut in ((0.5, 0.6), (0.6, 0.7), (0.7, 1.01)):
        f = [x for x in etat["fills"] if bas <= x.get("p_dir", 0) < haut]
        if len(f) >= 3:
            lignes.append(f"P {bas:.1f}-{min(haut, 1):.1f} : {sum(x['gain'] > 0 for x in f)}/{len(f)} gagnantes")
    b = etat.get("brier") or []
    if len(b) >= 3:
        lignes.append(f"score de Brier (plus bas = mieux calibré, 0,25 = pile ou face) : décideur "
                      f"{sum(x['fable'] for x in b) / len(b):.3f}, Monte-Carlo {sum(x['mc'] for x in b) / len(b):.3f} "
                      f"sur {len(b)} opérations")
    o = etat["ombres_closes"]
    if o:
        lignes.append(f"opérations refusées suivies en fantôme : {sum(x['gain'] > 0 for x in o)}/{len(o)} auraient gagné, "
                      f"total {sum(x['gain'] for x in o):+.0f} $")
    return "; ".join(lignes) or "pas encore assez d'opérations"


def _poids_texte(cl, etat):
    poids = poids_effectifs(cl, etat)
    cal = etat["calibration"].get(cl, {})
    morceaux = []
    for k, (signe, p) in poids.items():
        ic = cal.get(k, {}).get("ic")
        net = ic is not None and abs(ic) >= _seuil_ic(cal[k])
        morceaux.append(f"{k} poids {p:.2f}"
                        + (f" (corrélation historique {ic:+.3f}, {('effet contraire récent : presque ignoré' if ic < 0 else 'effet net') if net else 'dans le bruit'})"
                           if ic is not None else ""))
    return "; ".join(morceaux)


def _exposition(etat):
    """Combien d'argent est engagé à la hausse et à la baisse, par famille (pour voir les paris en double)."""
    morceaux = []
    groupe = lambda p: p["classe"] if _famille(p) == "ia" else _famille(p)
    for cl in ("crypto", "action", "tendance", "momentum", "moi"):
        hausse = sum(p["notionnel"] for p in etat["positions"] if groupe(p) == cl and p["sens"] == "long")
        baisse = sum(p["notionnel"] for p in etat["positions"] if groupe(p) == cl and p["sens"] == "short")
        if hausse or baisse:
            morceaux.append(f"{cl} : {hausse:,.0f} $ à la hausse, {baisse:,.0f} $ à la baisse")
    return "; ".join(morceaux) or "rien d'engagé"


def _contexte(etat, pieces, candidats=None):
    r = etat["reglages"]
    etiquette = lambda p: {"tendance": "[desk tendance, systématique] ", "ia": "",
                           "momentum": "[desk momentum actions, systématique] ",
                           "moi": "[position du PROPRIÉTAIRE, verrouillée : hors de ton ressort] " if p.get("verrou") else
                           "[position du PROPRIÉTAIRE, NON verrouillée : tu peux proposer de la fermer (fermer_proprietaire)] "}[_famille(p)]
    pos = "\n".join(f"- {etiquette(p)}{p['symbole']} {p['sens']} {p['levier']}x entrée {p['entree']:.6g}, actuel {p.get('prix', 0):.6g}, "
                    f"résultat {_pnl(p, p.get('prix', p['entree'])):+.2f} $" for p in etat["positions"]) or "aucune"
    histo = "\n".join(f"- {f['symbole']} {f['sens']} {f['levier']}x : {f['motif']}, {f['gain']:+.2f} $"
                      for f in etat["fills"][-10:]) or "aucune"
    lecons = "\n".join(f"- {l['texte']}" for l in etat["lecons"][-6:]) or "aucune"
    gagnes = sum(f["gain"] > 0 for f in etat["fills"])
    btc = next((a for a in pieces if a["symbole"] == "BTCUSDT"), None)
    montres = candidats[:NB_CANDIDATS] if candidats else pieces
    cryptos = [a for a in montres if a["classe"] == "crypto"]
    actions = [a for a in montres if a["classe"] == "action"]
    ecartes = [court(a["symbole"]) for a in pieces if a not in montres]
    regime = (f"Signal court terme du bitcoin : P(long)={btc['p_long']:.2f}, {btc['details'].get('volatilite', '')}. "
              "Les autres cryptos suivent souvent le bitcoin.\n") if btc else ""
    rg_txt = _regime_texte(etat)
    if rg_txt:
        regime += rg_txt + "\n"
    texte = (f"Date : {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}. Compte simulé : {valeur(etat):,.2f} $ "
             f"(départ {r['capital_depart']:,.0f} $), {len(etat['fills'])} opérations closes dont {gagnes} gagnantes.\n"
             f"Règles : cryptos long ou short, levier 1 à {r['levier_max']} ; actions et ETF : ACHAT SEULEMENT (sens long) ; "
             "futures (symboles en =F : indices, or, argent, pétrole, gaz, cuivre, céréales) : long OU short ; Bourse : "
             f"levier 1, et seulement si leur Bourse est ouverte ; au plus {r['positions_max']} positions par desk, une seule par actif.\n"
             f"Positions ouvertes :\n{pos}\nExposition : {_exposition(etat)}\nDernières opérations :\n{histo}\n"
             f"Fiabilité constatée : {_fiabilite(etat)}\nLeçons des opérations passées :\n{lecons}\n"
             + (("Consignes du dernier bilan (Fable et Opus les ont tirées de leurs propres erreurs) :\n"
                 + "\n".join(f"- {c}" for c in etat.get("consignes") or []) + "\n") if etat.get("consignes") else "")
             + "\n"
             + "Chaque signal brut est entre -1 et +1 ; P(long) les combine avec des poids CALIBRÉS sur l'historique "
             "(un signal contredit par l'historique récent est presque ignoré : le lire à l'envers ne tient pas dans la durée).\n"
             f"Poids crypto : {_poids_texte('crypto', etat)}\nPoids actions : {_poids_texte('action', etat)}\n"
             f"{regime}")
    if ecartes:
        texte += (f"\nLe moteur a présélectionné les {len(montres)} meilleurs actifs sur {len(pieces)} ; écartés (signaux "
                  f"trop faibles, déjà en position ou Bourse fermée) : {', '.join(ecartes)}.\n")
    if cryptos:
        texte += "\nCRYPTOS (horizon 12 h) :\n" + "\n".join(_ligne(a) for a in cryptos)
    if actions:
        texte += "\n\nBOURSE — actions, ETF, futures (horizon 10 jours de Bourse) :\n" + "\n".join(_ligne(a) for a in actions)
    fond = _fond_texte(etat)
    if fond and cryptos:
        texte += "\n\n" + fond
    face = _face_texte(etat)
    if face:
        texte += "\n\n" + face + "\n"
    try:
        from neo.trading import previsions          # (import ici : previsions importe desk)
        long_terme = previsions.pour_desk([a["symbole"] for a in montres])
    except Exception:
        long_terme = ""
    if long_terme:
        texte += "\n" + long_terme + "\n"
    macro = _macro_texte(etat)
    if macro:
        texte += "\n" + macro + "\n"
    src = sources.texte(montres, etat.get("sources_notes"), etat.get("sources_pretest"))
    if src:
        texte += "\n" + src + "\n"
    for cl_ in ("crypto", "action"):
        interdits, nette = _refus_risque(etat, cl_)
        if interdits:
            texte += (f"\nRESPONSABLE DU RISQUE : exposition nette {'cryptos' if cl_ == 'crypto' else 'Bourse'} "
                      f"{nette:+.0%} du compte → tout nouveau pari {' / '.join(interdits)} sur cette famille sera REFUSÉ.\n")
    for d_, m_ in (etat.get("manques") or {}).items():
        texte += (f"\nDESK {d_.upper()} À COURT D'ARGENT : il lui manque {m_['manque']:,.0f} $ sur {m_['budget']:,.0f} $ "
                  f"visés (argent engagé par : {m_['qui']}).\n")
    texte += (f"\nCapital encore disponible pour vos deux desks (leur part du compte moins les mises engagées) : "
              f"{_capital_ia_libre(etat):,.0f} $.\n")
    infos = _veille_texte(etat, montres)
    if infos:
        texte += ("\n\nACTUALITÉS ET CALENDRIER (recherche web ; les PRIX DU MOTEUR ci-dessus sont en direct et font "
                  "foi — un prix lu sur le web peut dater de plusieurs jours, ce n'est pas une incohérence des données) :\n" + infos)
    return _esp(texte)


METHODE = """MÉTHODE DE RAISONNEMENT (formules du trading quantitatif actuel) :
1. Espérance après coûts, en unités de risque R (R = distance au stop) : E = p·b − (1 − p) − coûts/R, où p = probabilité
   de gain, b = gain moyen / perte moyenne. Sans E > 0 nettement, on n'ouvre pas.
2. Probabilité : pars du taux de base (le Monte-Carlo, et la fiabilité constatée du desk), puis ajuste avec les signaux
   — modestement : en marché liquide, un avantage réel dépasse rarement 55-60 %. Une probabilité annoncée trop haute
   fausse Kelly ; ton estimation est notée ensuite (score de Brier) et comparée au Monte-Carlo.
3. Horizon et régime : sur les cryptos, à quelques heures, les mouvements récents ont plutôt eu tendance à se
   retourner (retour à la moyenne, mesuré par la calibration) ; la tendance compte davantage sur plusieurs semaines.
   Les autres cryptos suivent souvent le bitcoin : ne prends pas une alt contre le régime du BTC sans raison forte.
   FAIT MESURÉ (un an de données horaires, 12 cryptos, frais et glissement du desk compris) : AUCUN signal à court
   terme (24 h ou moins : élan, retour en arrière, flux d'achats, volume) ne rapporte après frais — l'effet de retour
   en arrière existe mais il est 2 à 3 fois plus petit que les frais, et le jouer systématiquement a perdu 36 à 53 %.
   Les seuls avantages durables jouent sur PLUSIEURS JOURS ou semaines : la tendance de fond, et plus faiblement un
   financement extrême lu à contre-courant sur ~3 jours. Donc : peu d'opérations, un horizon de plusieurs jours, et
   une raison qui dépasse le bruit de quelques heures (actualité forte, événement, tendance de fond).
   La tendance de fond sur 30 jours de chaque crypto est fournie (c'est elle que suit le desk tendance, sans IA) :
   aller contre est permis, mais dis-le dans « raison » et justifie-le, au vu de ton bilan constaté dans le sens /
   contre cette tendance.
   Sur les actions : momentum 12 mois hors dernier mois (Jegadeesh-Titman), retournement à 1 mois (RSI), force
   relative face au S&P 500.
4. Positionnement (crypto) : un taux de financement extrême et un intérêt ouvert en forte hausse signalent une foule
   déjà engagée d'un côté — risque de retournement brutal (liquidations). Le financement est aussi un coût : environ
   taux × levier × (heures / 8) pour la marge.
5. Taille : le moteur applique Kelly fractionnel f* = (p·b − q)/b × fraction, plafonné par la règle du risque fixe
   (perte au stop ≤ un % du compte), réduit en cas de recul du compte et si plusieurs positions font le même pari.
   Le levier n'améliore pas l'espérance : il ne fait que rapprocher la liquidation. Stop au-delà du bruit normal
   (≈ 2 à 4 fois l'amplitude moyenne), objectif d'au moins 1,5 R.
6. Événements : une publication de résultats de L'ENTREPRISE sous 3 jours peut faire sauter son prix au-delà du stop
   (écart d'ouverture) : n'achète pas l'action juste avant, sauf si c'est le pari. Une annonce macro (inflation, Fed)
   n'est PAS une raison d'attendre à elle seule — il y en a presque chaque semaine : le moteur réduit déjà la taille
   quand un événement est signalé. Une nouvelle déjà connue est en général déjà dans le prix.
7. Pré-mortem : avant de conclure, imagine la raison la plus probable pour laquelle l'opération échouerait."""

CONSIGNE_DECIDEUR = (
    "Tu es le décideur d'un desk de trading : cryptos (long ou short, levier possible), actions et ETF (achat seulement, "
    "sans levier), futures d'indices et de matières premières (long ou short, sans levier). Les prix sont réels ; décide EXACTEMENT comme si l'argent du compte était le tien, de l'argent réel "
    "que tu ne veux pas perdre : chaque ordre doit se défendre comme un vrai placement. Un moteur calcule 5 signaux par actif, les combine avec des "
    "poids calibrés sur l'historique en P(long), puis 80 tirages de Monte-Carlo estiment les chances de toucher "
    "l'objectif avant le stop. Le but est de faire croître le compte sur la durée, pas de trader souvent : choisis au "
    "plus UNE opération, celle dont l'espérance après coûts est la meilleure, ou « attendre » si aucune n'a un vrai "
    "avantage.\n\n" + METHODE + "\n\nContraintes : n'ouvre jamais un actif déjà en position ; pour une action ou un ETF, sens long ; "
    "pour tout actif de Bourse (action, ETF, future), levier 1 et marché ouvert obligatoirement. Propose objectif (tp_pct) et stop (sl_pct) en % du prix en partant de "
    "ceux du moteur ; levier modeste sauf conviction forte ; confiance entre 0 et 1 ; proba_gain = TA probabilité que "
    "l'opération finisse gagnante (entre 0 et 1, honnête). Le symbole doit être exactement celui de la liste. Écris "
    "« raison » en français, en 2 ou 3 phrases simples qu'un débutant comprend, en citant l'espérance estimée. Un second "
    "modèle vérifiera ta décision avant tout ordre. « part » ne sert qu'à l'action fermer_proprietaire (mets 1 sinon).\n\n"
    "POSITIONS DU PROPRIÉTAIRE : il achète aussi lui-même. Une position marquée « verrouillée » est hors de ton ressort. "
    "Une position NON verrouillée, il te la confie : au lieu d'ouvrir, tu peux proposer action = « fermer_proprietaire » "
    "(symbole = cet actif, part = la fraction à fermer, de 0.25 à 1) — seulement si c'est nettement mieux pour le compte "
    "(retournement probable, risque devenu excessif, objectif manifestement atteint). Elle peut être un placement de long "
    "terme : ne la ferme pas pour une simple secousse. Le vérificateur devra être d'accord.")
CONSIGNE_VERIF = (
    "Tu es le vérificateur d'un desk de trading (cryptos et actions). Juge comme si l'argent était réel et le tien. Un premier modèle propose une "
    "opération ; contre-vérifie-la avec les mêmes données et la même méthode :\n\n" + METHODE + "\n\nVérifie en "
    "particulier : l'espérance après coûts (financement compris) est-elle vraiment positive ? sa probabilité est-elle "
    "réaliste face au Monte-Carlo et à la fiabilité constatée ? le pari va-t-il contre le régime du bitcoin ou contre la "
    "tendance de fond 30 jours de la crypto sans justification, ou double-t-il "
    "une position déjà ouverte ? le stop est-il hors du bruit, le levier raisonnable ? Note sur 1 : 0,5 = défendable "
    "mais sans avantage clair, 0,6-0,7 = espérance positive et risque maîtrisé, 0,8 et plus = avantage net et cohérent. "
    "accord = true si l'espérance est positive et le risque maîtrisé (tu laisserais passer l'ordre). Critique en "
    "français, 1 ou 2 phrases simples, avec le principal risque (pré-mortem).")


def _noter(cl, decision, issue, **extra):
    """Chaque décision de Fable (et l'avis d'Opus) va au journal : c'est la matière du bilan du soir."""
    with _verrou:
        j = charger().setdefault("journal", [])
        j.append({"t": time.time(), "desk": cl, "issue": issue, "symbole": decision.get("symbole"),
                  "sens": decision.get("sens"), "levier": decision.get("levier"), "proba": decision.get("proba_gain"),
                  "raison": decision.get("raison", "")} | extra)
        del j[:-400]


def _jour(etat):
    jour = time.strftime("%Y-%m-%d", time.gmtime())
    if etat["appels"]["jour"] != jour:
        if etat["appels"].get("jour"):
            cj = etat.setdefault("couts_jours", {})
            cj[etat["appels"]["jour"]] = {k: etat["appels"].get(k, 0) for k in ("n", "cout", "tri", "tri_non")}
            for k in sorted(cj)[:-60]:
                del cj[k]
        etat["appels"] = {"jour": jour, "n": 0, "cout": 0.0, "tri": 0, "tri_non": 0}


def _budget_permis(r):
    """Le budget du jour est étalé : à chaque instant on peut avoir dépensé la part écoulée de la journée (+ 1 h
    d'avance), hors réserve pour le bilan du soir. Ainsi le quota ne s'épuise plus à 15 h en laissant le desk aveugle."""
    t = time.gmtime()
    minutes = t.tm_hour * 60 + t.tm_min
    utile = max(0.0, r.get("budget_jour", 3.0) - RESERVE_BILAN)
    return round(utile * min(1.0, (minutes + 60) / 1440), 3)


SCHEMA_TRI = {"type": "object", "additionalProperties": False, "required": ["appeler", "symbole", "raison"],
              "properties": {"appeler": {"type": "boolean"}, "symbole": {"type": "string"}, "raison": {"type": "string"}}}
CONSIGNE_TRI = (
    "Tu es l'assistant d'un desk de trading (simulation, mais on décide comme si l'argent était réel). Le gérant "
    "principal, un modèle coûteux, ne doit être dérangé que si une ouverture a de vraies chances d'être rentable APRÈS "
    "frais. À partir du dossier ci-dessous (signaux, probabilités, Monte-Carlo, tendance de fond, positions, leçons), "
    "réponds appeler=true seulement si au moins un candidat présente un avantage net et cohérent : signaux qui vont "
    "dans le même sens, Monte-Carlo favorable, pas à contre-courant de la tendance de fond sans raison forte, pas de "
    "pari en double avec une position déjà ouverte. Dans le doute sur un signal moyen, réponds false : attendre ne coûte "
    "rien. Donne le symbole le plus prometteur et une raison courte (20 mots maximum, en français).")


def _score(a):
    if a["classe"] == "action" and (not a.get("ouvert") or (a["p_long"] < 0.5 and not vente_possible(a["symbole"]))):
        return -1
    return abs(a["p_long"] - 0.5) + max(0, a["mc"]["kelly"])


def _net(a):
    return _score(a) > 0 and a["mc"]["kelly"] > 0 and abs(a["p_long"] - 0.5) >= SEUIL_NET.get(a["classe"], 0.08)


def _classer(etat, pieces):
    """Trie tous les actifs, note pourquoi chacun est (ou n'est pas) soumis à Fable ; gardé pour l'écran."""
    ouvertes = {p["symbole"] for p in etat["positions"] if _famille(p) == "ia"}
    vus = etat.get("vus", {})
    candidats = sorted((a for a in pieces if a["symbole"] not in ouvertes), key=_score, reverse=True)
    classement = []
    for a in sorted(pieces, key=lambda a: (a["symbole"] in ouvertes, _score(a)), reverse=True):
        sym = a["symbole"]
        if sym in ouvertes:
            statut, code = "en position", "position"
        elif a["classe"] == "action" and not a.get("ouvert"):
            statut, code = "Bourse fermée", "ferme"
        elif a["classe"] == "action" and a["p_long"] < 0.5 and not vente_possible(sym):
            statut, code = "orientée à la baisse (achat seul)", "faible"
        elif not _net(a):
            statut, code = "signal trop faible", "faible"
        elif time.time() - vus.get(sym, 0) < REVOIR_APRES:
            statut, code = f"étudié il y a {(time.time() - vus[sym]) / 60:.0f} min", "vu"
        else:
            statut, code = "à soumettre à Fable", "occasion"
        classement.append({"symbole": sym, "nom": a.get("nom") or court(sym), "classe": a["classe"], "sens": a["sens"],
                           "mc": round(a["mc"]["p"], 3), "kelly": round(a["mc"]["kelly"], 3),
                           "p_long": round(a["p_long"], 3), "statut": statut, "code": code})
    etat["classement"] = {"t": time.time(), "liste": classement}
    if candidats:
        etat["focus"] = candidats[0]["symbole"]
    return candidats


def _toutes_pieces(etat):
    return [dict(etat["pieces"][s], symbole=s) for s in CRYPTOS + liste_actions()
            if etat["pieces"].get(s, {}).get("mc") and etat["pieces"][s].get("p_long") is not None]


def _tracer_balayage(cl, pieces, duree, suite):
    """L'état de chaque desk, affiché au-dessus du classement (pas dans la trace, pour ne pas la noyer)."""
    tete = [c for c in charger()["classement"]["liste"] if c["code"] != "position" and c["classe"] == cl][:3]
    charger().setdefault("balayage", {})[cl] = {
        "t": time.time(), "texte": f"{len(pieces)} vérifiées en {duree:.0f} s · en tête : "
        + (", ".join(f"{court(c['symbole'])} {'▲' if c['sens'] == 'long' else '▼'} {c['mc']:.0%}" for c in tete) or "—")
        + f" · {suite}"}


def _analyser_tout(actions_aussi, cryptos_aussi=True):
    pieces = []
    for sym in (CRYPTOS if cryptos_aussi else []):
        try:
            pieces.append(analyser_crypto(sym))
        except Exception as e:
            _tracer("coeur", f"{court(sym)} : données indisponibles ({e})")
    with _verrou:
        etat = charger()
        anciennes = [etat["pieces"][s] for s in liste_actions() if etat["pieces"].get(s, {}).get("p_long") is not None]
    if actions_aussi:
        nouvelles = []
        for sym in liste_actions():
            try:
                nouvelles.append(analyser_action(sym))
            except Exception as e:
                _tracer("coeur", f"{sym} : données indisponibles ({e})")
        actions = nouvelles
    else:
        actions = anciennes
        for a in actions:
            a["ouvert"], a["horaire"] = extras.ouvert_calme(a["symbole"])
    with _verrou:
        etat = charger()
        for a in pieces + (actions if actions_aussi else []):
            etat["pieces"].setdefault(a["symbole"], {}).update(a)
        if actions_aussi:
            etat["derniere_analyse_actions"] = time.time()
        etat["derniere_analyse"] = time.time()
        if pieces and cryptos_aussi:
            p = sum(a["p_long"] for a in pieces) / len(pieces)
            etat["etat_global"] = {"alpha": round(math.sqrt(p), 3), "beta": round(math.sqrt(1 - p), 3), "p_long": round(p, 3)}
    return pieces + actions


def decider(force=False, cl="crypto"):
    """Un tour d'UN desk (cryptos ou actions) : analyse de ses actifs puis, si un candidat est assez net, Fable décide
    et Opus vérifie. Les deux desks tournent en parallèle sur le même compte, avec un quota de décisions commun."""
    with _verrou:
        if _analyse[cl]:
            return {"ok": False, "message": "Une analyse est déjà en cours."}
        _analyse[cl] = True
    _fil.desk = cl
    try:
        etat = charger()
        debut = time.time()
        if cl == "crypto":
            pieces = [a for a in _analyser_tout(False) if a["classe"] == "crypto"]
        else:
            if not liste_actions():
                return {"ok": True, "message": "Aucune action suivie."}
            rafraichir = time.time() - etat.get("derniere_analyse_actions", 0) > 300
            pieces = [a for a in _analyser_tout(rafraichir, cryptos_aussi=False) if a["classe"] == "action"]
        duree = time.time() - debut
        if not pieces:
            return {"ok": False, "message": "Données de marché injoignables."}
        try:
            sources.calendrier()                       # en cache 6 h
        except Exception:
            pass
        with _verrou:
            role, _ = _role_ia(charger())
        if role == "surcouche":
            return surveiller(cl, pieces, duree, force)
        with _verrou:
            etat = charger()
            dans_ce_desk = {a["symbole"] for a in pieces}
            candidats = [a for a in _classer(etat, _toutes_pieces(etat)) if a["symbole"] in dans_ce_desk]
            candidats = [next(b for b in pieces if b["symbole"] == a["symbole"]) for a in candidats]
            r = etat["reglages"]
            _jour(etat)
            if not isinstance(etat.get("derniere_decision"), dict):
                etat["derniere_decision"] = {"crypto": 0, "action": 0}
            nets = [a for a in candidats if _net(a)]
            vus = etat.setdefault("vus", {})
            nouvelles = [a for a in nets[:NB_CANDIDATS] if time.time() - vus.get(a["symbole"], 0) > REVOIR_APRES]
            depuis = time.time() - etat["derniere_decision"].get(cl, 0)
            mes_positions = [p for p in etat["positions"] if p.get("classe") == cl and _famille(p) == "ia"]
            if not force:
                motif = ("nombre maximal de positions atteint pour ce desk" if len(mes_positions) >= r["positions_max"] else
                         "Bourses fermées" if cl == "action" and not any(a.get("ouvert") for a in pieces) else
                         "rien d'assez net : on attend" if not nets else
                         "plus de capital libre pour les IA (leur part du compte est engagée)" if _capital_ia_libre(etat) < 10 else
                         "⛔ frein de sécurité : le compte a trop reculé, plus aucune ouverture jusqu'à ton accord"
                         if _niveau_frein(etat) == 2 else
                         ("⚠ garde-fou : " + gf) if (gf := _garde_fou(etat)) else
                         (f"crédit de l'API Anthropic épuisé : les IA sont en pause jusqu'à "
                          f"{time.strftime('%H:%M UTC', time.gmtime(etat['alerte_api']['jusqua']))}")
                         if (etat.get("alerte_api") or {}).get("jusqua", 0) > time.time() else
                         (f"annonce économique majeure ({ev['pays']} {ev['titre']}, "
                          f"{time.strftime('%H:%M UTC', time.gmtime(ev['t']))}) : on n'ouvre rien autour")
                         if (ev := sources.evenement_bloquant(cache_seul=True)) else
                         "quota de décisions du jour atteint (commun aux deux desks)" if etat["appels"]["n"] >= r["appels_max_jour"] else
                         (f"budget IA du moment atteint ({etat['appels']['cout']:.2f} $ dépensés, {_budget_permis(r):.2f} $ "
                          f"permis à cette heure sur {r.get('budget_jour', 3.0):.2f} $/jour)")
                         if etat["appels"]["cout"] >= _budget_permis(r) else
                         None if nouvelles and depuis >= PAUSE_OCCASION else
                         None if depuis >= r["pause_min"] * 60 else
                         (f"nouvelle occasion ({', '.join(court(a['symbole']) for a in nouvelles)}) : Fable dans "
                          f"{(PAUSE_OCCASION - depuis) / 60:.0f} min" if nouvelles else
                          f"les meilleurs ont déjà été étudiés : Fable est rappelé dès qu'un autre actif devient "
                          f"intéressant, sinon dans {(r['pause_min'] * 60 - depuis) / 60:.0f} min"))
                if motif:
                    _tracer_balayage(cl, pieces, duree, motif)
                    _sauver()
                    return {"ok": True, "message": motif}
            _tracer_balayage(cl, pieces, duree, "appel de Fable" + (" (nouvelle occasion : " + ", ".join(
                court(a["symbole"]) for a in nouvelles) + ")" if nouvelles and not force else ""))
            etat["appels"]["n"] += 1
            etat["derniere_decision"][cl] = time.time()
            choix = (nets + [a for a in candidats if _score(a) > 0 and a not in nets])[:NB_CANDIDATS] or candidats[:NB_CANDIDATS]
            for a in choix:
                vus[a["symbole"]] = time.time()
            for k in [k for k, t in vus.items() if time.time() - t > 86400]:
                del vus[k]
            _sauver()
        try:
            sources.rafraichir(choix)                  # gratuit, en cache 15 min
        except Exception as e:
            _tracer("coeur", f"sources complémentaires indisponibles ({e})")
        if not force and r.get("tri_haiku", True):
            try:
                with _verrou:
                    dossier = _contexte(charger(), pieces, choix)
                tri, _ = _appeler(RAPIDE, CONSIGNE_TRI, dossier, SCHEMA_TRI, "low")
            except Exception as e:
                if _erreur_credit(e):
                    raise
                tri = {"appeler": True, "symbole": "", "raison": f"tri impossible ({e})"}
            with _verrou:
                ap = charger()["appels"]
                ap["tri"] = ap.get("tri", 0) + 1
                if not tri["appeler"]:
                    ap["n"] -= 1                       # Fable n'a pas été appelé
                    ap["tri_non"] = ap.get("tri_non", 0) + 1
            if not tri["appeler"]:
                _tracer("tri", f"Haiku : pas la peine d'appeler Fable — {tri['raison']}")
                _noter(cl, {"action": "attendre", "raison": "tri Haiku : " + tri["raison"]}, "attendre",
                       candidats=[court(a["symbole"]) for a in choix])
                with _verrou:
                    _sauver()
                return {"ok": True, "message": "tri : on attend"}
            _tracer("tri", f"Haiku : à étudier ({court(tri['symbole']) if tri['symbole'] else '?'}) — {tri['raison']}")
        if r.get("veille_web", True):
            try:
                _veille(etat, choix)
            except Exception as e:
                _tracer("veille", f"recherche impossible ({e}) : on décide sans")
        with _verrou:
            contexte = (f"CE TOUR CONCERNE LE DESK {NOMS_DESK[cl]} : choisis seulement parmi les "
                        f"{'cryptos' if cl == 'crypto' else 'actifs de Bourse (actions, ETF, futures)'} ci-dessous. L'autre desk "
                        f"({NOMS_DESK['action' if cl == 'crypto' else 'crypto']}) décide en parallèle sur le même compte : "
                        "tiens compte de l'exposition totale.\n\n" + _contexte(charger(), pieces, choix))
            _sauver()
        _tracer("fable", f"étudie les {len(choix)} meilleurs actifs sur {len(pieces)}…")
        decision, modele_d = _appeler(DECIDEUR, CONSIGNE_DECIDEUR, contexte, SCHEMA_DECISION, "medium")
        nom_d = config.MODELES.get(modele_d, {}).get("nom", modele_d)
        if decision["action"] == "fermer_proprietaire":
            return _fermer_proprietaire(cl, decision, contexte)
        if decision["action"] != "ouvrir":
            _tracer("fable", f"attendre — {decision['raison']}")
            _noter(cl, decision, "attendre", candidats=[court(a["symbole"]) for a in choix])
            with _verrou:
                _sauver()
            return {"ok": True, "decision": decision}
        sym = decision["symbole"].upper().replace("/", "").strip()
        analyse = next((a for a in pieces if a["symbole"] == sym or a["symbole"] == sym + "USDT"), None)
        if analyse is None:
            _tracer("fable", f"actif inconnu proposé : {decision['symbole']}")
            return {"ok": False}
        sym = analyse["symbole"]
        with _verrou:
            r = charger()["reglages"]
            if (any(p["symbole"] == sym and _famille(p) == "ia" for p in _etat["positions"]) or analyse["classe"] != cl
                    or sum(p.get("classe") == cl and _famille(p) == "ia" for p in _etat["positions"]) >= r["positions_max"]):
                _tracer("coeur", f"refusé : {court(sym)} déjà en position, hors de ce desk ou trop de positions")
                return {"ok": False}
        if analyse["classe"] == "action":
            if (decision["sens"] != "long" and not vente_possible(sym)) or not extras.ouvert(sym)[0]:
                _tracer("coeur", f"refusé : {sym} — vente à découvert d'une action ou d'un ETF, ou marché fermé")
                return {"ok": False}
            if (t_res := sources.resultats_proches(sym)):
                _tracer("coeur", f"refusé : {sym} publie ses résultats le "
                                 f"{time.strftime('%d/%m', time.gmtime(t_res))} — trop risqué à si court terme")
                _noter(cl, decision, "refus", motif="résultats trop proches")
                return {"ok": False}
            decision["levier"] = 1
            decision["tp_pct"] = _borne(float(decision["tp_pct"]), 1, 40)
            decision["sl_pct"] = _borne(float(decision["sl_pct"]), 1, 20)
        else:
            decision["levier"] = int(_borne(decision["levier"], 1, r["levier_max"]))
            decision["tp_pct"] = _borne(float(decision["tp_pct"]), 0.2, 30)
            decision["sl_pct"] = _borne(float(decision["sl_pct"]), 0.2, min(15, 80 / decision["levier"]))
        _tracer("fable", f"signal {decision['sens']} {court(sym)} {decision['levier']}x "
                         f"(confiance {decision['confiance']:.2f}{'' if modele_d == DECIDEUR else ', via ' + nom_d}) — {decision['raison']}")
        p_dir = analyse["p_long"] if decision["sens"] == "long" else 1 - analyse["p_long"]
        if analyse["classe"] == "crypto":
            mc = monte_carlo([b["c"] for b in bougies(sym, "5m", 288)], decision["sens"], p_dir, analyse["sigma"],
                             decision["tp_pct"] / 100, decision["sl_pct"] / 100, frais=_taux_frais(sym, "crypto"))
        else:
            jours = marche.bougies(sym, "1d", 260)["c"]
            sigma = statistics.pstdev([math.log(jours[i] / jours[i - 1]) for i in range(len(jours) - 60, len(jours))])
            mc = monte_carlo(jours, decision["sens"], p_dir, sigma, decision["tp_pct"] / 100, decision["sl_pct"] / 100,
                             pas=HORIZON_ACTION, tous_les=1, frais=_taux_frais(sym, "action"))
        analyse = dict(analyse, mc=mc, p_dir=round(p_dir, 4))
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
            mise, detail_mise = _taille(etat, analyse, decision, mc)
            refus = None
            if not verif["accord"] or verif["score"] < r["seuil_verif"]:
                refus = f"veto d'Opus ({verif['score']:.2f})"
            elif mc["p"] < r["seuil_mc"] or mc["kelly"] <= 0:
                refus = f"Monte-Carlo défavorable ({mc['p']:.0%}, Kelly {mc['kelly']:+.3f})"
            if refus:
                _tracer("coeur", f"{refus} : aucun ordre — suivi en fantôme pour apprendre")
                _ombre(analyse, decision, mise or valeur(etat) * 0.05, refus)
                _noter(cl, decision, "refus", motif=refus, opus=verif["score"], critique=verif["critique"], mc=mc["p"])
                _sauver()
                return {"ok": True, "decision": decision, "verif": verif, "ordre": None}
            if mise < 10:
                pourquoi = ("refus du responsable du risque" if "refus" in detail_mise else
                            "plus de capital libre pour les IA" if "part libre" in detail_mise else "mise trop petite")
                _tracer("coeur", f"{pourquoi} ({mise:.0f} $) : aucun ordre — {detail_mise}")
                _noter(cl, decision, "mise trop petite", motif=pourquoi, opus=verif["score"], critique=verif["critique"], mc=mc["p"])
                _sauver()
                return {"ok": True, "decision": decision, "verif": verif, "ordre": None}
            _tracer("coeur", _esp(f"état effondré → {decision['sens']} {court(sym)} {decision['levier']}x, mise "
                                  f"{mise:,.0f} $ — {detail_mise}"))
            pos = _ouvrir(analyse, decision, verif, mise)
            _noter(cl, decision, "ordre", opus=verif["score"], critique=verif["critique"], mc=mc["p"], mise=round(mise, 2))
            _sauver()
            return {"ok": True, "decision": decision, "verif": verif, "ordre": pos}
    except Exception as e:
        if _erreur_credit(e):
            _signaler_credit(e)
            with _verrou:
                charger()["appels"]["n"] = max(0, charger()["appels"]["n"] - 1)   # aucune décision n'a eu lieu
            return {"ok": False, "message": "crédit de l'API épuisé"}
        _tracer("coeur", f"erreur : {e}")
        with _verrou:
            _sauver()
        return {"ok": False, "message": str(e)}
    finally:
        _analyse[cl] = False
        _fil.desk = None


def _fermer_proprietaire(cl, decision, contexte):
    """Fable propose de fermer (ou réduire) une position NON verrouillée du propriétaire ; Opus doit être d'accord."""
    sym = decision["symbole"].upper().replace("/", "").strip()
    with _verrou:
        pos = next((p for p in charger()["positions"] if _famille(p) == "moi" and not p.get("verrou")
                    and p["classe"] == cl and p["symbole"] in (sym, sym + "USDT")), None)
    if not pos:
        _tracer("coeur", f"refusé : pas de position non verrouillée du propriétaire sur {court(sym)}")
        return {"ok": False}
    part = _borne(float(decision.get("part") or 1), 0.25, 1)
    prix = pos.get("prix", pos["entree"])
    _tracer("fable", f"propose de fermer {part:.0%} de TA position {court(pos['symbole'])} — {decision['raison']}")
    message = (contexte + f"\n\nPROPOSITION DU DÉCIDEUR : FERMER {part:.0%} de la position NON verrouillée du propriétaire "
               f"{pos['symbole']} ({pos['sens']}, entrée {pos['entree']:.6g}, prix {prix:.6g}, résultat "
               f"{_pnl(pos, prix):+.2f} $, ouverte depuis {(time.time() - pos['ouvert_le']) / 86400:.1f} j ; sa raison : "
               f"{pos.get('raison', '')}). Raison du décideur : {decision['raison']}\nIci tu ne juges pas une ouverture mais "
               "une FERMETURE : accord seulement si fermer protège ou améliore nettement le compte ; une simple secousse "
               "sur un placement de long terme ne suffit pas.")
    _tracer("opus", "contre-vérifie la fermeture…")
    verif, _ = _appeler(VERIFICATEUR, CONSIGNE_VERIF, message, SCHEMA_VERIF, "medium")
    verif["score"] = round(_borne(float(verif["score"]), 0, 1), 2)
    _tracer("opus", f"score {verif['score']:.2f} — {verif['critique']}")
    with _verrou:
        etat = charger()
        pos = next((p for p in etat["positions"] if p["id"] == pos["id"] and not p.get("verrou")), None)
        if not pos or not verif["accord"] or verif["score"] < etat["reglages"]["seuil_verif"]:
            _tracer("coeur", f"ta position {court(sym)} est gardée (veto d'Opus, ou verrouillée entre-temps)")
            _noter(cl, decision, "refus", motif="fermeture refusée", opus=verif["score"], critique=verif["critique"])
            _sauver()
            return {"ok": True, "decision": decision, "verif": verif, "ordre": None}
        fill = _reduire(pos, part, pos.get("prix", pos["entree"]), "FERMÉE PAR LES IA")
        _tracer("exec", _esp(f"les IA ont fermé {part:.0%} de ta position {court(pos['symbole'])} : {fill['gain']:+,.2f} $"))
        _noter(cl, decision, "fermeture", opus=verif["score"], critique=verif["critique"])
        _sauver()
        return {"ok": True, "decision": decision, "verif": verif, "fermeture": fill}


def _reduire(pos, part, prix, motif):
    """Ferme une fraction d'une position (tout si part ≥ 0,95)."""
    if part >= 0.95:
        return _fermer(pos, prix, motif)
    morceau = dict(pos, id=uuid.uuid4().hex[:8], notionnel=round(pos["notionnel"] * part, 2),
                   marge=round(pos["marge"] * part, 2))
    pos["notionnel"] = round(pos["notionnel"] - morceau["notionnel"], 2)
    pos["marge"] = round(pos["marge"] - morceau["marge"], 2)
    charger()["positions"].append(morceau)
    return _fermer(morceau, prix, motif)


# ---------------------------------------------------------------- le tableau macro -------------------------

def _macro_un(sym):
    d = _lire(f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=6mo")
    res = d["chart"]["result"][0]
    c = [x for x in res["indicators"]["quote"][0]["close"] if x is not None]
    prix = res["meta"].get("regularMarketPrice") or c[-1]
    if len(c) < 55:
        raise ValueError("historique trop court")
    var = lambda n: prix / c[-1 - n] - 1                 # c[-1] = la séance en cours (ou la dernière)
    moy50 = sum(c[-50:]) / 50
    return {"prix": round(prix, 4), "j1": round(var(1), 4), "j5": round(var(5), 4), "j20": round(var(20), 4),
            "moy50": round(prix / moy50 - 1, 4), "t": res["meta"].get("regularMarketTime") or int(time.time())}


def maj_macro():
    if _analyse["macro"]:
        return
    _analyse["macro"] = True
    try:
        liste = []
        for sym, nom, groupe in MACRO:
            try:
                liste.append({"symbole": sym, "nom": nom, "groupe": groupe, **_macro_un(sym)})
            except Exception:
                continue
        if liste:
            with _verrou:
                charger()["macro"] = {"t": time.time(), "liste": liste}
    finally:
        _analyse["macro"] = False


def _macro_texte(etat):
    m = etat.get("macro") or {}
    if not m.get("liste") or time.time() - m.get("t", 0) > 6 * 3600:
        return ""
    pct = lambda x: f"{x * 100:+.1f} %"
    lignes = []
    for x in m["liste"]:
        px = x["prix"]
        valeur_ = (f"{px:.2f} %" if x["symbole"] == "^TNX" else f"{px:,.0f}".replace(",", " ") if px >= 1000
                   else f"{px:.2f}" if px >= 10 else f"{px:.4f}")
        lignes.append(f"- {x['nom']} {valeur_} : 1 j {pct(x['j1'])}, 5 j {pct(x['j5'])}, 20 j {pct(x['j20'])}, "
                      f"{'au-dessus' if x['moy50'] >= 0 else 'en dessous'} de sa moyenne 50 j ({pct(x['moy50'])})")
    return ("CONTEXTE DES MARCHÉS (Yahoo Finance, jusqu'à 15 min de retard ; à lire comme le régime général : appétit "
            "pour le risque, dollar, taux — pas comme un signal d'achat à lui seul) :\n" + "\n".join(lignes))


# ---------------------------------------------------------------- le desk tendance (sans IA) --------------

# ---------------------------------------------------------------- règles pures (desk en direct ET banc d'essai)
# Ces fonctions ne lisent ni l'heure, ni le réseau, ni l'état : le banc d'essai (banc_desk.py) les rejoue telles quelles
# sur l'historique. Toute règle de taille ou de choix doit passer par elles.

def poids_tendance(c, n=None, ventes=True):
    """c : clôtures journalières CLOSES d'une crypto (la plus récente à la fin) → tendance, volatilité, poids visé.
    ventes=False : desk « à la hausse seulement » (quand la vente à découvert n'est pas permise) — poids nul en baisse."""
    n = n or len(CRYPTOS)
    tend = math.log(c[-1] / c[-1 - TENDANCE_JOURS])
    r = [math.log(c[i] / c[i - 1]) for i in range(len(c) - 30, len(c))]
    vol = (statistics.pstdev(r) or 0.02) * math.sqrt(365)
    poids = (1 if tend > 0 else -1) * min(0.5, TENDANCE_VOL_CIBLE / vol / n)
    if not ventes:
        poids = max(0.0, poids)
    er = efficacite(c)
    poids *= facteur_efficacite(er)                 # moins de tendance quand le prix fait des allers-retours
    return {"tendance": round(tend, 4), "vol": round(vol, 3), "poids": round(poids, 4),
            "efficacite": round(er, 3) if er is not None else None}


def efficacite(c, n=30):
    """Efficacité de Kaufman sur n jours : 1 = le prix va en ligne droite (vraie tendance), proche de 0 = il fait des
    allers-retours (marché sans direction, où suivre la tendance coûte des frais pour rien)."""
    if len(c) < n + 1:
        return None
    mouv = sum(abs(c[i] - c[i - 1]) for i in range(len(c) - n, len(c)))
    return abs(c[-1] - c[-1 - n]) / mouv if mouv else 0.0


def facteur_efficacite(er):
    if er is None or not ER_ADAPTATIF:
        return 1.0
    return round(min(1.0, max(ER_MIN, er / ER_PLEIN)), 3)


def actions_en_crise(spy):
    """Marché actions baissier ET agité (S&P 500 sous sa moyenne 200 jours, volatilité 20 j > 25 %/an) : c'est là que
    le momentum subit ses pires krachs (les perdants d'hier rebondissent violemment)."""
    if len(spy) < 201:
        return False
    r = [math.log(spy[i] / spy[i - 1]) for i in range(len(spy) - 20, len(spy))]
    return spy[-1] < statistics.mean(spy[-200:]) and statistics.pstdev(r) * math.sqrt(252) > 0.25


def facteur_crise_momentum(spy):
    return CRISE_MOMENTUM if CRISE_ADAPTATIF and actions_en_crise(spy) else 1.0


def _vol(c, n, an=365):
    if len(c) < n + 1:
        return None
    r = [math.log(c[i] / c[i - 1]) for i in range(len(c) - n, len(c)) if c[i - 1] > 0 and c[i] > 0]
    return statistics.pstdev(r) * math.sqrt(an) if len(r) > 2 else None


def _correlation_moyenne(series, n=30):
    """Corrélation moyenne des rendements journaliers (n jours) entre toutes les paires : proche de 1 = tout bouge
    ensemble, la diversification n'existe plus."""
    rets = []
    for c in series:
        if len(c) >= n + 1:
            rets.append([c[i] / c[i - 1] - 1 for i in range(len(c) - n, len(c))])
    cors = []
    for i in range(len(rets)):
        for j in range(i + 1, len(rets)):
            a, b = rets[i], rets[j]
            ma, mb = statistics.mean(a), statistics.mean(b)
            sa, sb = statistics.pstdev(a), statistics.pstdev(b)
            if sa and sb:
                cors.append(statistics.mean([(x - ma) * (y - mb) for x, y in zip(a, b)]) / sa / sb)
    return round(statistics.mean(cors), 3) if cors else None


def _croise(c, n, jours=3):
    """+1 si le prix vient de passer AU-DESSUS de sa moyenne n jours (dans les `jours` derniers jours), -1 en dessous."""
    if len(c) < n + jours + 1:
        return 0
    avant = c[-1 - jours] > statistics.mean(c[-1 - jours - n:-1 - jours])
    apres = c[-1] > statistics.mean(c[-n:])
    return 0 if avant == apres else (1 if apres else -1)


def _classer(c, an, vix):
    m50, m200 = statistics.mean(c[-50:]), statistics.mean(c[-200:])
    er = efficacite(c, 30)
    v20 = _vol(c, 20, an) or 0
    histo = [x for x in (_vol(c[:len(c) - k], 20, an) for k in range(0, min(len(c) - 21, an), 5)) if x]
    rang = sum(x <= v20 for x in histo) / len(histo) if histo else 0.5
    vx = vix[-1] if vix else None
    if an == 252:     # Bourse : panique = VIX > 30, ou volatilité > 25 %/an confirmée par le VIX (> 20) quand on l'a
        panique = (vx or 0) > 30 or (v20 > REGIME_PANIQUE_ACTIONS and (vx is None or vx > 20))
        agite = rang > 0.7 or (vx or 0) > 22
    else:                                           # cryptos : volatilité dans les 15 % les plus hautes de l'année
        panique, agite = rang > 0.85 and v20 > REGIME_PANIQUE_CRYPTO, rang > 0.7
    if c[-1] < m200 and panique:
        return "crise", m50, m200, er, v20, rang
    if er is not None and er < REGIME_ER_PLAT and abs(c[-1] / m200 - 1) < 0.1:
        return "sans direction", m50, m200, er, v20, rang
    if c[-1] < m200:
        return "baissier", m50, m200, er, v20, rang
    if c[-1] < m50 or agite:
        return "haussier agité", m50, m200, er, v20, rang
    return "haussier calme", m50, m200, er, v20, rang


def regime_marche(c, an=365, vix=None, groupe=None, er_groupe=None):
    """Lit le régime d'un marché à partir de ses clôtures journalières (BTC pour les cryptos, S&P 500 pour la Bourse).
    Mesures objectives : position face aux moyennes 50 et 200 jours, efficacité de Kaufman (tendance nette ou
    allers-retours), volatilité 20 jours et son rang sur l'année, volatilité qui s'accélère (10 j / 60 j),
    corrélation et participation du groupe (cryptos ou secteurs), VIX (peur implicite des options).
    Renvoie le régime (haussier calme / haussier agité / sans direction / baissier / crise) et les alertes précoces."""
    if len(c) < 206:
        return None
    # le régime retenu est le plus fréquent des 5 derniers jours : un seul jour agité ne fait pas changer de régime
    noms = [_classer(c[:len(c) - k], an, vix[:len(vix) - k] if vix and len(vix) > k else vix)[0] for k in range(4, 0, -1)]
    nom, m50, m200, er, v20, rang = _classer(c, an, vix)
    noms.append(nom)
    nom = max(dict.fromkeys(noms[::-1]), key=noms.count)        # à égalité : le plus récent
    v10, v60 = _vol(c, 10, an), _vol(c, 60, an)
    corr = _correlation_moyenne(groupe) if groupe else None
    part = None
    if groupe:
        g = [x for x in groupe if len(x) >= 200]
        part = round(sum(x[-1] > statistics.mean(x[-200:]) for x in g) / len(g), 2) if g else None
    alertes = []
    if v10 and v60 and v10 / v60 > 1.5:
        alertes.append(f"la volatilité s'accélère (10 jours {v10:.0%} contre {v60:.0%} sur 60 jours)")
    if corr is not None and corr > 0.85:
        alertes.append(f"tout bouge ensemble (corrélation moyenne {corr:.2f}) : la diversification ne protège plus")
    if part is not None and c[-1] > m200 and part < 0.4:
        alertes.append(f"hausse étroite : seulement {part:.0%} du groupe au-dessus de sa moyenne 200 jours (fragile)")
    for n_ in (50, 200):
        x = _croise(c, n_)
        if x:
            alertes.append(f"vient de passer {'au-dessus' if x > 0 else 'sous'} sa moyenne {n_} jours")
    if vix is not None and len(vix) >= 6 and min(vix[-6:-1]) > 0 and vix[-1] / min(vix[-6:-1]) > 1.3:
        alertes.append(f"saut de la peur : VIX {vix[-1]:.1f} (+{vix[-1] / min(vix[-6:-1]) - 1:.0%} en 5 jours)")
    if er_groupe is not None and er_groupe < 0.15 and nom != "sans direction":
        alertes.append(f"la plupart des actifs du groupe font des allers-retours (efficacité moyenne {er_groupe:.2f})")
    return {"nom": nom, "prix": round(c[-1], 6), "m50": round(m50, 6), "m200": round(m200, 6),
            "efficacite": round(er, 3) if er is not None else None, "vol20": round(v20, 3) if v20 else None,
            "rang_vol": round(rang, 2), "acceleration": round(v10 / v60, 2) if v10 and v60 else None,
            "correlation": corr, "participation": part, "vix": round(vix[-1], 2) if vix else None,
            "efficacite_groupe": er_groupe, "alertes": alertes}


def interet_jour(cash, taux_pct):
    """Intérêts d'une journée sur l'argent qui dort, placé au taux des bons du Trésor à 3 mois (en %/an)."""
    return cash * max(0.0, taux_pct) / 100 / 365 if cash > 0 else 0.0


def score_momentum(c):
    """Hausse entre il y a 12 mois et il y a 1 mois (clôtures de Bourse) ; None si l'historique est trop court."""
    if len(c) >= 253 and c[-253] > 0:
        return round(c[-22] / c[-253] - 1, 4)
    return None


def niveau_frein(recul, avant):
    """0 normal, 1 dès FREIN_1 de recul, 2 dès FREIN_2 (le niveau 2 reste jusqu'à une reprise humaine)."""
    return 2 if avant == 2 or recul >= FREIN_2 else 1 if recul >= FREIN_1 else 0


def facteur_expo(autres_net, net_tendance, v):
    """Réduction du desk tendance pour que l'exposition nette crypto (tous desks) reste sous EXPO_CRYPTO_NETTE."""
    if not net_tendance:
        return 1.0
    s = 1 if net_tendance > 0 else -1
    permis = max(0.0, EXPO_CRYPTO_NETTE * v - s * autres_net)
    return round(min(1.0, permis / abs(net_tendance)), 3)


def vol_compte(expos, rendements, v):
    """Volatilité annuelle estimée du compte : expos = {actif: exposition signée $}, rendements = {actif: {jour:
    rendement}} (jours calendaires ; une action ne bouge pas le week-end). Corrélations comprises."""
    syms = [s_ for s_ in expos if expos[s_] and rendements.get(s_)]
    if not syms or v <= 0:
        return 0.0
    jours = sorted(set().union(*(rendements[s_] for s_ in syms)))[-VOL_COMPTE_JOURS:]
    pnl = [sum(expos[s_] * rendements[s_].get(j, 0.0) for s_ in syms) for j in jours]
    return statistics.pstdev(pnl) / v * math.sqrt(365) if len(pnl) > 10 else 0.0


def facteur_vol(vol):
    """Taille des desks sans IA selon l'agitation du compte : on réduit si la volatilité estimée dépasse la cible
    (jamais d'effet de levier pour « rattraper » un marché calme)."""
    if not VOL_COMPTE_CIBLE or vol <= VOL_COMPTE_CIBLE:
        return 1.0
    return round(max(VOL_FACTEUR_MIN, VOL_COMPTE_CIBLE / vol), 3)


def _maj_vol_compte(etat_photo):
    """Hors verrou : volatilité estimée du compte (positions actuelles, tendance et momentum ramenés à leur taille
    « avant réduction ») et facteur à appliquer aux desks sans IA."""
    avant = (etat_photo.get("vol_compte") or {}).get("facteur", 1.0) or 1.0
    expos = {}
    for p in etat_photo["positions"]:
        e = p["notionnel"] * (1 if p["sens"] == "long" else -1)
        if p.get("tendance") or p.get("momentum"):
            e /= avant
        expos[p["symbole"]] = expos.get(p["symbole"], 0.0) + e
    rend = {}
    for sym in expos:
        try:
            b = marche.bougies(sym, "1d", 120)
        except Exception:
            continue
        rend[sym] = {b["t"][i] // 86400: math.log(b["c"][i] / b["c"][i - 1]) for i in range(1, len(b["c"])) if b["c"][i - 1] > 0}
    vol = vol_compte(expos, rend, valeur(etat_photo))
    return {"vol": round(vol, 4), "facteur": facteur_vol(vol), "cible": VOL_COMPTE_CIBLE, "t": time.time(),
            "actifs": len(rend)}


def _facteur_expo_crypto(etat, cibles, budget):
    """Réduit le desk tendance si, avec les autres positions crypto (IA, toi), l'exposition nette dépasse le plafond."""
    autres = sum(p["notionnel"] * (1 if p["sens"] == "long" else -1) for p in etat["positions"]
                 if classe(p["symbole"]) == "crypto" and not p.get("tendance"))
    return facteur_expo(autres, sum(c["poids"] * budget for c in cibles.values()), valeur(etat))


def _cibles_tendance(ventes=True):
    """Pour chaque crypto : tendance sur TENDANCE_JOURS jours (bougies jour closes), volatilité annuelle, poids visé
    dans le budget du desk (signé : + achat, − vente à découvert)."""
    cibles = {}
    for sym in CRYPTOS:
        try:
            k = _spot("/api/v3/klines", symbol=sym, interval="1d", limit=max(TENDANCE_JOURS, 30) + 2)
        except Exception:
            continue
        c = [float(x[4]) for x in k[:-1]]                      # la dernière bougie n'est pas finie
        if len(c) < max(TENDANCE_JOURS, 30) + 1:
            continue
        cibles[sym] = poids_tendance(c, ventes=ventes)
    return cibles


def _ouvrir_tendance(etat, sym, notionnel, prix, c, manque=None):
    sens = 1 if notionnel > 0 else -1
    taux_f = _taux_frais(sym, "tendance")
    n = round(min(abs(notionnel), etat["cash"] / (1 + taux_f)), 2)
    if manque is not None and abs(notionnel) >= 20:
        manque.append(abs(notionnel) - (n if n >= 20 else 0))
    if n < 20:
        return None
    gf = _garde_fou(etat, sym, n)
    if gf:
        _tracer("tendance", f"⚠ garde-fou : {court(sym)} non ouverte — {gf}")
        return None
    _compter_ordre()
    taux = _financement(sym)
    pos = {"id": uuid.uuid4().hex[:8], "symbole": sym, "classe": "tendance", "nom": court(sym), "tendance": True,
           "sens": "long" if sens > 0 else "short", "levier": 1, "entree": prix, "prix": prix, "marge": n,
           "notionnel": n, "ouvert_le": time.time(), "tp": prix * 100 if sens > 0 else 0.0, "frais_taux": taux_f,
           "sl": prix * (1 - sens * TENDANCE_STOP), "liquidation": 0.0 if sens > 0 else prix * 100,
           "taux": taux, "raison": f"tendance {TENDANCE_JOURS} j {c['tendance']:+.1%}, volatilité {c['vol']:.0%}/an "
                                   f"→ {abs(c['poids']):.1%} du budget"}
    pos["sl_initial"] = pos["sl"]
    etat["cash"] -= n * (1 + taux_f)
    etat["positions"].append(pos)
    return pos


def reequilibrer_tendance():
    """Une fois par jour : chaque crypto dans le sens de sa tendance, à la taille visée (frais seulement si la cible
    s'écarte nettement de la position)."""
    if _analyse["tendance"]:
        return
    _analyse["tendance"] = True
    _fil.desk = None
    try:
        cibles = _cibles_tendance(ventes=charger()["reglages"].get("tendance_ventes", True))
        with _verrou:
            photo = json.loads(json.dumps(charger()))
        vc = _maj_vol_compte(photo)
        if len(cibles) < len(CRYPTOS) // 2:
            _tracer("tendance", "desk tendance : données Binance incomplètes, on réessaiera")
            return
        with _verrou:
            etat = charger()
            r = etat["reglages"]
            if _niveau_frein(etat) == 2:
                etat["tendance"]["jour"] = time.strftime("%Y-%m-%d", time.gmtime())
                _tracer("tendance", "desk tendance : frein de sécurité, pas de rééquilibrage aujourd'hui")
                _sauver()
                return
            gf = _garde_fou(etat)
            if gf:
                _tracer("tendance", f"desk tendance : rééquilibrage reporté — garde-fou : {gf}", remplacer=True)
                return
            if vc["facteur"] != (etat.get("vol_compte") or {}).get("facteur", 1.0):
                _tracer("tendance", f"agitation du compte : volatilité estimée {vc['vol']:.0%}/an (coupe-circuit à "
                                    f"{VOL_COMPTE_CIBLE:.0%}) → desks sans IA ×{vc['facteur']:.2f}")
            etat["vol_compte"] = vc
            budget = r["tendance_part"] * valeur(etat) * _facteur_frein(etat) * vc["facteur"]
            f_expo = _facteur_expo_crypto(etat, cibles, budget)
            if f_expo < 1:
                _tracer("tendance", f"desk tendance : exposition nette aux cryptos plafonnée à {EXPO_CRYPTO_NETTE:.0%} du "
                                    f"compte (tous desks confondus) → tailles ×{f_expo:.2f}")
            prix = {s: etat["pieces"].get(s, {}).get("prix") for s in cibles}
            ouverts, fermes, gardes, manque = [], [], 0, []
            fiche = []                                         # le détail, crypto par crypto, pour l'onglet Long terme
            for sym, c in cibles.items():
                px = prix.get(sym)
                if not px:
                    continue
                voulu = c["poids"] * budget * f_expo
                ligne = {"symbole": sym, "tendance": c["tendance"], "vol": c["vol"], "poids": c["poids"],
                         "voulu": round(voulu, 2), "prix": px, "avant": 0.0, "apres": 0.0, "gain": None, "frais": 0.0,
                         "latent": None}
                pos = next((p for p in etat["positions"] if p.get("tendance") and p["symbole"] == sym), None)
                if _allege_actif(etat, sym, "tendance"):
                    gardes += 1
                    ligne.update(action="allégée par les IA", apres=round(pos["notionnel"] * (1 if pos["sens"] == "long" else -1), 2)
                                 if pos else 0.0)
                    fiche.append(ligne)
                    continue
                if pos:
                    actuel = pos["notionnel"] * (1 if pos["sens"] == "long" else -1)
                    ligne["avant"] = round(actuel, 2)
                    if actuel * voulu > 0 and abs(voulu - actuel) <= TENDANCE_ECART * abs(actuel):
                        gardes += 1
                        ligne.update(action="gardée", apres=round(actuel, 2), latent=round(_pnl(pos, px), 2),
                                     ecart=round(abs(voulu - actuel) / abs(actuel), 3))
                        fiche.append(ligne)
                        continue
                    retournee = actuel * voulu <= 0
                    if not retournee and abs(voulu) >= 20:        # même sens : on n'échange que l'écart (banc : −400 $ de frais)
                        if abs(voulu) < abs(actuel):
                            fill = _reduire(pos, 1 - abs(voulu) / abs(actuel), px, "RÉÉQUILIBRAGE")
                            fill["tendance"] = True
                            fermes.append(f"{court(sym)} {fill['gain']:+.0f} $")
                            ligne.update(gain=fill["gain"], frais=round(fill["notionnel"] * _ft(fill), 2), action="réduite")
                        else:
                            ajout = round(min(abs(voulu) - abs(actuel), etat["cash"] / (1 + _ft(pos))), 2)
                            manque.append(abs(voulu) - abs(actuel) - (ajout if ajout >= 20 else 0))
                            if ajout < 20:
                                gardes += 1
                                ligne.update(action="gardée", apres=round(actuel, 2), latent=round(_pnl(pos, px), 2))
                                fiche.append(ligne)
                                continue
                            _renforcer(etat, pos, ajout, px)
                            ligne.update(frais=round(ajout * _ft(pos), 2), action="renforcée")
                        ouverts.append(f"{court(sym)} ajustée")
                        ligne["apres"] = round(pos["notionnel"] * (1 if pos["sens"] == "long" else -1), 2)
                        fiche.append(ligne)
                        continue
                    fill = _fermer(pos, px, "TENDANCE RETOURNÉE" if retournee else "RÉÉQUILIBRAGE")
                    fill["tendance"] = True
                    fermes.append(f"{court(sym)} {fill['gain']:+.0f} $")
                    ligne.update(gain=fill["gain"], frais=round(fill["notionnel"] * _ft(fill), 2),
                                 action="retournée" if retournee else "ajustée", duree=round(time.time() - pos["ouvert_le"]))
                nouvelle = _ouvrir_tendance(etat, sym, voulu, px, c, manque)
                if nouvelle:
                    ouverts.append(f"{court(sym)} {'▲' if voulu > 0 else '▼'}")
                    ligne["apres"] = round(nouvelle["notionnel"] * (1 if nouvelle["sens"] == "long" else -1), 2)
                    ligne["frais"] = round(ligne["frais"] + nouvelle["notionnel"] * _ft(nouvelle), 2)
                    ligne.setdefault("action", "ouverte")
                else:
                    ligne.setdefault("action", "trop petite")
                    if pos:
                        ligne["action"] = "fermée"
                fiche.append(ligne)
            _noter_manque(etat, "tendance", sum(manque), budget)
            etat.setdefault("reequilibrages", []).append({
                "t": time.time(), "budget": round(budget, 2), "valeur": round(valeur(etat), 2), "part": r["tendance_part"],
                "frais": round(sum(x["frais"] for x in fiche), 2), "realise": round(sum(x["gain"] or 0 for x in fiche), 2),
                "lignes": fiche})
            del etat["reequilibrages"][:-90]
            etat["tendance"] = {"jour": time.strftime("%Y-%m-%d", time.gmtime()), "t": time.time(), "cibles": cibles,
                                "budget": round(budget, 2)}
            _tracer("tendance", _esp(f"desk tendance rééquilibré (budget {budget:,.0f} $) : "
                                     + (f"ouvert {', '.join(ouverts)}" if ouverts else "rien d'ouvert")
                                     + (f" ; fermé {', '.join(fermes)}" if fermes else "")
                                     + (f" ; {gardes} gardée(s) telles quelles" if gardes else "")))
            _sauver()
    except Exception as e:
        _tracer("tendance", f"desk tendance : erreur ({e})")
    finally:
        _analyse["tendance"] = False


def _fermer_tendance(motif="DESK TENDANCE ARRÊTÉ"):
    with _verrou:
        etat = charger()
        for pos in [p for p in etat["positions"] if p.get("tendance")]:
            _fermer(pos, pos.get("prix", pos["entree"]), motif)["tendance"] = True
        etat["tendance"]["jour"] = ""
        _sauver()


# ---------------------------------------------------------------- le desk momentum (sans IA) ---------------

def _classement_momentum(r, univers=None):
    """Score 12-1 de chaque action suivie : hausse entre il y a 12 mois et il y a 1 mois (le dernier mois, souvent
    un retour en arrière, est exclu)."""
    scores = {}
    univers = univers or list(dict.fromkeys(UNIVERS_MOMENTUM + [x for x in r.get("actions") or []
                                                                if not x.endswith("=F") and x not in FONDS_MOMENTUM]))
    for sym in univers:
        try:
            c = marche.bougies(sym, "1d", 400)["c"]
        except Exception:
            continue
        sc = score_momentum(c)
        if sc is not None:
            scores[sym] = sc
    return sorted(scores.items(), key=lambda x: -x[1])


def _migrer_tranches(etat):
    m = etat.setdefault("momentum", {})
    for p in [p for p in etat["positions"] if p.get("momentum") and "tranche" not in p]:
        etat["positions"].remove(p)
        reste_n, reste_m = p["notionnel"], p["marge"]
        for k in range(MOMENTUM_TRANCHES):
            dernier = k == MOMENTUM_TRANCHES - 1          # la dernière part prend le reste exact (pas d'écart d'arrondi)
            n = reste_n if dernier else round(p["notionnel"] / MOMENTUM_TRANCHES, 2)
            mg = reste_m if dernier else round(p["marge"] / MOMENTUM_TRANCHES, 2)
            reste_n, reste_m = reste_n - n, reste_m - mg
            etat["positions"].append(dict(p, id=uuid.uuid4().hex[:8], tranche=k, notionnel=n, marge=mg))
    base = m.get("t") or time.time()
    m["tranches"] = {str(k): {"t": base - k * 7 * 86400, "en_attente": []} for k in range(MOMENTUM_TRANCHES)}


def _tranche_due(etat):
    """La tranche à revoir maintenant (la plus en retard), ou None."""
    m = etat.get("momentum") or {}
    tr = m.get("tranches") or {}
    dues = []
    for k in range(MOMENTUM_TRANCHES):
        x = tr.get(str(k)) or {"t": 0, "en_attente": []}
        vide = not any(p.get("momentum") and p.get("tranche", 0) == k for p in etat["positions"])
        if time.time() - x["t"] > MOMENTUM_TOUS_LES or x.get("en_attente") or vide:
            dues.append((x["t"], k))
    return min(dues)[1] if dues else None


def reequilibrer_momentum(tranche=None):
    """Le desk est coupé en 4 tranches décalées d'une semaine (moins dépendant du jour choisi) : chaque tranche, tous
    les ~21 jours de Bourse, vend ce qui est sorti du podium et achète ce qui y entre (à parts égales).
    Un ordre dont la Bourse est fermée attend : le desk réessaie toutes les 30 min jusqu'à ce que tout soit fait."""
    if _analyse["momentum"]:
        return
    _analyse["momentum"] = True
    _fil.desk = None
    try:
        with _verrou:
            r = dict(charger()["reglages"])
            _etat.setdefault("momentum", {})["essai"] = time.time()
            if "tranches" not in _etat["momentum"]:
                _migrer_tranches(_etat)
            k_tr = tranche if tranche is not None else _tranche_due(_etat)
        if k_tr is None:
            return
        m0 = charger().get("momentum") or {}
        if m0.get("classement") and m0.get("classement_fonds") is not None and time.time() - m0.get("classement_t", 0) < 86400:
            classement = [tuple(x) for x in m0["classement"]]          # (le réessai d'un ordre en attente le réutilise)
            classement_f = [tuple(x) for x in m0["classement_fonds"]]
        else:
            classement = _classement_momentum(r)
            classement_f = _classement_momentum(r, FONDS_MOMENTUM)
        if len(classement) < MOMENTUM_GARDER + 2:
            _tracer("momentum", "desk momentum : historique des actions incomplet, on réessaiera")
            return
        fonds = [s for s, x in classement_f if x > 0][:FONDS_GARDER] if len(classement_f) >= FONDS_GARDER + 2 else []
        part_fonds = FONDS_PART if fonds else 0.0
        podium = [s for s, _ in classement[:MOMENTUM_GARDER]] + fonds
        tous_scores = dict(classement) | dict(classement_f)
        tenues = {p["symbole"] for p in charger()["positions"] if p.get("momentum") and p.get("tranche", 0) == k_tr}
        prix, ouvert = {}, {}
        for sym in set(podium) | tenues:
            ouvert[sym] = extras.ouvert_calme(sym)[0]
            if ouvert[sym]:
                try:
                    prix[sym] = _prix_action(sym)
                except Exception:
                    ouvert[sym] = False
        with _verrou:
            etat = charger()
            m = etat.setdefault("momentum", {})
            if _niveau_frein(etat) == 2:
                _tracer("momentum", "desk momentum : frein de sécurité, pas de rééquilibrage")
                _sauver()
                return
            gf = _garde_fou(etat)
            if gf:
                _tracer("momentum", f"desk momentum : rééquilibrage reporté — garde-fou : {gf}", remplacer=True)
                return
            budget = (r["momentum_part"] * valeur(etat) * _facteur_frein(etat)
                      * (etat.get("vol_compte") or {}).get("facteur", 1.0)) / MOMENTUM_TRANCHES
            cible = {s_: budget * (1 - part_fonds) / MOMENTUM_GARDER for s_ in podium[:MOMENTUM_GARDER]}
            cible.update({s_: budget * part_fonds / FONDS_GARDER for s_ in fonds})
            lignes, attente, manque = [], [], []
            for pos in [p for p in etat["positions"] if p.get("momentum") and p.get("tranche", 0) == k_tr]:
                sym = pos["symbole"]
                if _allege_actif(etat, sym, "momentum"):
                    continue
                voulu = cible.get(sym, 0.0)
                garder = sym in podium and abs(pos["notionnel"] - voulu) <= TENDANCE_ECART * pos["notionnel"]
                if garder:
                    lignes.append({"symbole": sym, "action": "gardée", "score": tous_scores.get(sym),
                                   "latent": round(_pnl(pos, pos.get("prix", pos["entree"])), 2)})
                elif ouvert.get(sym) and sym in prix:
                    if sym not in podium:
                        fill = _fermer(pos, prix[sym], "MOMENTUM : SORTIE DU PODIUM")
                        lignes.append({"symbole": sym, "action": "vendue", "score": tous_scores.get(sym),
                                       "gain": fill["gain"]})
                    elif pos["notionnel"] > voulu:            # on ne vend que le surplus (pas tout pour racheter)
                        fill = _reduire(pos, 1 - voulu / pos["notionnel"], prix[sym], "MOMENTUM : RÉÉQUILIBRAGE")
                        lignes.append({"symbole": sym, "action": "réduite", "score": tous_scores.get(sym),
                                       "gain": fill["gain"], "montant": pos["notionnel"]})
                    else:                                     # on complète la position existante
                        ajout = round(min(voulu - pos["notionnel"], etat["cash"] / (1 + _ft(pos))), 2)
                        manque.append(voulu - pos["notionnel"] - (ajout if ajout >= 20 else 0))
                        if ajout >= 20:
                            _renforcer(etat, pos, ajout, prix[sym])
                            lignes.append({"symbole": sym, "action": "renforcée", "score": tous_scores.get(sym),
                                           "montant": pos["notionnel"]})
                else:
                    attente.append(sym)
            for sym in podium:
                if (any(p.get("momentum") and p["symbole"] == sym and p.get("tranche", 0) == k_tr for p in etat["positions"])
                        or _allege_actif(etat, sym, "momentum")):
                    continue
                if not (ouvert.get(sym) and sym in prix):
                    attente.append(sym)
                    continue
                taux_f = _taux_frais(sym, "momentum")
                voulu = cible[sym]
                n = round(min(voulu, etat["cash"] / (1 + taux_f)), 2)
                manque.append(voulu - (n if n >= 20 else 0))
                if n < 20 or _garde_fou(etat, sym, n):
                    continue
                _compter_ordre()
                px = prix[sym]
                pos = {"id": uuid.uuid4().hex[:8], "symbole": sym, "classe": "action", "nom": extras.nom(sym),
                       "momentum": True, "sens": "long", "levier": 1, "entree": px, "prix": px, "marge": n, "notionnel": n,
                       "frais_taux": taux_f,
                       "ouvert_le": time.time(), "tp": px * 100, "sl": px * (1 - MOMENTUM_STOP), "liquidation": 0.0,
                       "taux": 0.0, "fonds": sym in fonds, "tranche": k_tr,
                       "raison": (f"momentum 12-1 {tous_scores[sym]:+.0%}, "
                                  + (f"fonds n° {fonds.index(sym) + 1} sur {len(classement_f)}" if sym in fonds
                                     else f"n° {podium.index(sym) + 1} sur {len(classement)}") + f" → {n:,.0f} $")}
                pos["sl_initial"] = pos["sl"]
                etat["cash"] -= n * (1 + taux_f)
                etat["positions"].append(pos)
                lignes.append({"symbole": sym, "action": "achetée", "score": tous_scores[sym], "montant": n})
            if m.get("classement") != [list(x) for x in classement]:
                m["classement_t"] = time.time()
            tr = m.setdefault("tranches", {}).setdefault(str(k_tr), {"t": 0, "en_attente": []})
            tr["en_attente"] = sorted(set(attente))
            if not attente:
                tr["t"] = time.time()                  # tranche complète : la prochaine revue dans ~4 semaines
            m.update(classement=[list(x) for x in classement], classement_fonds=[list(x) for x in classement_f],
                     fonds=fonds, budget=round(budget * MOMENTUM_TRANCHES, 2),
                     en_attente=sorted({s_ for x in m["tranches"].values() for s_ in x.get("en_attente") or []}),
                     prochain=min(x["t"] for x in m["tranches"].values()) + MOMENTUM_TOUS_LES)
            for a in etat.get("allegements") or []:
                if a["famille"] == "momentum" and a["fin"] <= time.time():
                    a["retabli"] = True
            if not attente:
                m["t"] = time.time()
            _noter_manque(etat, "momentum", sum(manque), budget)
            if lignes:
                etat.setdefault("reequilibrages_momentum", []).append(
                    {"t": time.time(), "budget": round(budget, 2), "tranche": k_tr + 1, "podium": podium, "lignes": lignes,
                     "en_attente": sorted(set(attente))})
                del etat["reequilibrages_momentum"][:-60]
            fait = [f"{x['action']} {x['symbole']}" for x in lignes if x["action"] != "gardée"]
            _tracer("momentum", _esp(f"desk momentum, tranche {k_tr + 1}/{MOMENTUM_TRANCHES} (budget {budget:,.0f} $), "
                                     f"podium {', '.join(podium)} : "
                                     + (", ".join(fait) if fait else "rien à changer")
                                     + (f" ; en attente d'ouverture de Bourse : {', '.join(sorted(set(attente)))}" if attente else "")))
            _sauver()
    except Exception as e:
        _tracer("momentum", f"desk momentum : erreur ({e})")
    finally:
        _analyse["momentum"] = False


def pretester_sources():
    """Chaque semaine : les sources complémentaires testées sur l'historique récent (gratuit, ~1 min)."""
    if _analyse["pretest"]:
        return
    _analyse["pretest"] = True
    try:
        p = sources.pretester(CRYPTOS, trace=lambda t: None)
        with _verrou:
            charger()["sources_pretest"] = p
            _sauver()
        _tracer("sources", "sources testées sur l'historique : " + ", ".join(
            f"{k} {x['verdict']}" for k, x in p["resultats"].items()))
    except Exception as e:
        with _verrou:
            charger().setdefault("sources_pretest", {})["t"] = time.time() - sources.PRETEST_TOUS_LES + 3600
        _tracer("sources", f"test des sources impossible ({e}) : nouvel essai dans 1 h")
    finally:
        _analyse["pretest"] = False


def _renforcer(etat, pos, ajout, px):
    """Ajoute `ajout` $ à une position longue au prix px : le prix d'entrée devient la moyenne pondérée par les
    quantités (le résultat latent est inchangé au moment de l'ajout ; seuls les frais de l'ajout sont payés)."""
    _compter_ordre()
    unites = pos["notionnel"] / pos["entree"] + ajout / px
    pos["notionnel"] = round(pos["notionnel"] + ajout, 2)
    pos["marge"] = round(pos["marge"] + ajout, 2)
    pos["entree"] = pos["notionnel"] / unites
    pos["prix"] = px
    etat["cash"] -= ajout * (1 + _ft(pos))


def _noter_manque(etat, desk, manque, budget):
    """Un desk sans IA n'a pas pu atteindre la taille visée faute d'argent libre : on le dit (trace, tableau de bord,
    dossier des IA), en précisant qui tient l'argent."""
    manques = etat.setdefault("manques", {})
    if manque < max(20.0, 0.05 * budget):
        manques.pop(desk, None)
        return
    tenu = {}
    for p in etat["positions"]:
        tenu[_famille(p)] = tenu.get(_famille(p), 0) + p["marge"]
    noms = {"ia": "les IA", "moi": "toi", "tendance": "le desk tendance", "momentum": "le desk momentum"}
    qui = ", ".join(f"{noms[k]} {v:,.0f} $" for k, v in sorted(tenu.items(), key=lambda x: -x[1]) if k != desk and v > 0)
    manques[desk] = {"t": time.time(), "manque": round(manque, 2), "budget": round(budget, 2), "qui": qui,
                     "cash": round(etat["cash"], 2)}
    _tracer(desk, _esp(f"⚠ desk {desk} : il manque {manque:,.0f} $ d'argent libre pour atteindre sa taille visée "
                       f"({budget:,.0f} $). L'argent est engagé par : {qui}."))


# ---------------------------------------------------------------- les IA en surcouche ------------------------
# Constat de l'étude du 23/12 : aucun signal crypto à court terme ne bat les frais ; les avantages mesurés sont ceux des
# desks systématiques (tendance, momentum). Si le desk des IA fait durablement moins bien qu'eux, leur meilleur usage
# n'est plus d'inventer des paris mais de PROTÉGER ces desks : alléger une position avant un risque précis (annonce,
# résultats, nouvelle grave), pour une durée limitée. Chaque allègement est ensuite NOTÉ : a-t-il évité une perte ?

ROLE_JOURS = 60
ROLE_ECART = 1.0                       # $ pour 100 $ confiés : en dessous, l'écart n'est que du bruit
ALLEGEMENT_DUREE = (12, 120)           # heures
SCHEMA_SURCOUCHE = {"type": "object", "additionalProperties": False,
                    "required": ["action", "symbole", "part", "duree_h", "raison"],
                    "properties": {"action": {"type": "string", "enum": ["rien", "alleger"]},
                                   "symbole": {"type": "string"}, "part": {"type": "number"},
                                   "duree_h": {"type": "number"}, "raison": {"type": "string"}}}
CONSIGNE_SURCOUCHE = (
    "Tu es Fable, gérant d'un compte de trading (simulation, mais l'argent doit être traité comme réel). Ton rôle a "
    "changé : les mesures ont montré que tes propres paris faisaient moins bien que les desks SANS IA (desk tendance : "
    "chaque crypto dans le sens de sa tendance de 30 jours ; desk momentum : les actions les plus fortes sur 12 mois). "
    "Tu n'ouvres donc plus de positions. Tu les PROTÈGES : tu peux proposer d'ALLÉGER une de leurs positions (part 0,5 "
    "ou 1 = tout) pendant une durée limitée (12 à 120 h), seulement face à un risque PRÉCIS, daté et sérieux qui "
    "touche cet actif dans le sens défavorable : annonce économique majeure, résultats de l'entreprise, nouvelle grave "
    "(piratage, procès, régulateur, déblocage massif de jetons…). La tendance elle-même n'est PAS une raison : ces "
    "desks gagnent justement en la suivant sans s'en mêler, et chaque allègement coûte des frais et sera noté (a-t-il "
    "évité une perte ?). Dans le doute, réponds « rien ». Raison en français, 40 mots au plus, avec le fait précis.")


def _role_ia(etat):
    """(« trader » | « surcouche », raison)."""
    r = etat["reglages"]
    choix = r.get("role_ia", "auto")
    if choix in ("trader", "surcouche"):
        return choix, "choisi dans les réglages"
    fixe = etat.get("role_ia")
    if fixe and fixe.get("mode") == "surcouche":
        return "surcouche", fixe.get("raison", "")
    rq = _risque_desks(etat)
    if rq["ia"]["jours"] < ROLE_JOURS:
        return "trader", f"période d'essai ({rq['ia']['jours']}/{ROLE_JOURS} jours mesurés)"
    debut = time.time() - ROLE_JOURS * 86400
    avant = _valeur_desks_a(etat, debut)
    if not avant:
        return "trader", "pas assez d'historique"
    parts = _parts(r)
    res = _resultats_desks(etat)
    pour100 = {k: (res[k] - avant[k]) / (r["capital_depart"] * parts[k]) * 100 for k in ("ia", "tendance", "momentum")
               if parts.get(k)}
    autres = [k for k in ("tendance", "momentum") if k in pour100]
    if "ia" in pour100 and autres and all(pour100["ia"] < pour100[k] - ROLE_ECART for k in autres):
        raison = (f"sur {ROLE_JOURS} jours, desk IA {pour100['ia']:+.2f} $ pour 100 $ contre "
                  + ", ".join(f"{k} {pour100[k]:+.2f} $" for k in autres))
        etat["role_ia"] = {"mode": "surcouche", "depuis": time.time(), "raison": raison}
        _tracer("coeur", f"les IA passent en SURCOUCHE : {raison}")
        return "surcouche", raison
    return "trader", "le desk IA tient la comparaison"


def _allege_actif(etat, sym, famille=None):
    return any(a["symbole"] == sym and a["fin"] > time.time() and (famille is None or a["famille"] == famille)
               for a in etat.get("allegements") or [])


def _noter_allegements(etat):
    """À la fin de chaque allègement : valeur ajoutée = perte évitée (ou gain manqué) − frais de l'aller-retour."""
    for a in etat.get("allegements") or []:
        if a.get("valeur") is not None or a["fin"] > time.time():
            continue
        px = (etat["pieces"].get(a["symbole"]) or {}).get("prix") or next(
            (p.get("prix") for p in etat["positions"] if p["symbole"] == a["symbole"] and p.get("prix")), None)
        if not px:
            continue
        sens = 1 if a["sens"] == "long" else -1
        a["prix_fin"] = px
        a["valeur"] = round(-sens * (px / a["prix"] - 1) * a["notionnel"] - 2 * a["notionnel"] * a["frais_taux"], 2)
        _tracer("coeur", _esp(f"allègement de {court(a['symbole'])} ({a['famille']}) terminé : "
                              + (f"perte évitée, {a['valeur']:+,.2f} $" if a["valeur"] > 0 else f"a coûté {a['valeur']:+,.2f} $")))


def _surcouche_texte(etat):
    al = [a for a in etat.get("allegements") or [] if a.get("valeur") is not None]
    if not al:
        return "Aucun allègement noté pour l'instant."
    return (f"{len(al)} allègement(s) notés, valeur ajoutée totale {sum(a['valeur'] for a in al):+,.2f} $ "
            f"({sum(a['valeur'] > 0 for a in al)} utile(s)).")


def surveiller(cl, pieces, duree, force=False):
    """Un tour des IA en surcouche : protéger les positions du desk sans IA de cette famille (tendance pour les cryptos,
    momentum pour la Bourse)."""
    famille = "tendance" if cl == "crypto" else "momentum"
    with _verrou:
        etat = charger()
        r = etat["reglages"]
        _jour(etat)
        tenues = [p for p in etat["positions"] if _famille(p) == famille]
        depuis = time.time() - (etat.get("derniere_decision") or {}).get(cl, 0)
        motif = ("aucune position du desk " + famille + " à protéger" if not tenues else
                 None if force else
                 (f"crédit de l'API Anthropic épuisé : pause" if (etat.get("alerte_api") or {}).get("jusqua", 0) > time.time() else
                  f"budget IA du moment atteint" if etat["appels"]["cout"] >= _budget_permis(r) else
                  f"surcouche : prochain passage dans {(r['pause_min'] * 60 - depuis) / 60:.0f} min"
                  if depuis < r["pause_min"] * 60 else None))
        if motif:
            _tracer_balayage(cl, pieces, duree, motif)
            _sauver()
            return {"ok": True, "message": motif}
        etat["derniere_decision"][cl] = time.time()
        _tracer_balayage(cl, pieces, duree, f"surcouche : les IA surveillent le desk {famille}")
        choix = sorted(tenues, key=lambda p: -p["notionnel"])
        syms = [p["symbole"] for p in choix]
        cand = [a for a in pieces if a["symbole"] in syms] or pieces[:NB_CANDIDATS]
        _sauver()
    try:
        sources.rafraichir(cand)
    except Exception:
        pass
    with _verrou:
        dossier = (f"TU SURVEILLES LE DESK {famille.upper()} (sans IA). Ses positions sont étiquetées ci-dessous. "
                   f"Bilan de tes allègements passés : {_surcouche_texte(charger())}\n\n"
                   + _contexte(charger(), pieces, cand))
    if not force and r.get("tri_haiku", True):
        tri, _ = _appeler(RAPIDE, CONSIGNE_TRI.replace("une ouverture a de vraies chances d'être rentable APRÈS frais",
                                                       "une position du desk sans IA est menacée par un risque précis et daté"),
                          dossier, SCHEMA_TRI, "low")
        with _verrou:
            ap = charger()["appels"]
            ap["tri"] = ap.get("tri", 0) + 1
            ap["tri_non"] = ap.get("tri_non", 0) + (not tri["appeler"])
        if not tri["appeler"]:
            _tracer("tri", f"Haiku : rien à protéger — {tri['raison']}")
            with _verrou:
                _sauver()
            return {"ok": True, "message": "surcouche : rien à protéger"}
    if r.get("veille_web", True):
        try:
            _veille(charger(), [a for a in pieces if a["symbole"] in syms][:NB_VEILLE] or cand[:NB_VEILLE])
            with _verrou:
                dossier = dossier.split("\n\n", 1)[0] + "\n\n" + _contexte(charger(), pieces, cand)
        except Exception as e:
            _tracer("veille", f"recherche impossible ({e})")
    with _verrou:
        charger()["appels"]["n"] += 1
    _tracer("fable", f"surcouche : examine les {len(choix)} positions du desk {famille}…")
    d, _ = _appeler(DECIDEUR, CONSIGNE_SURCOUCHE, dossier, SCHEMA_SURCOUCHE, "medium")
    if d["action"] != "alleger":
        _tracer("fable", f"surcouche : rien à alléger — {d['raison']}")
        _noter(cl, {"action": "attendre", "raison": "surcouche : " + d["raison"]}, "attendre")
        with _verrou:
            _sauver()
        return {"ok": True, "decision": d}
    sym = d["symbole"].upper().replace("/", "").strip()
    with _verrou:
        pos = next((p for p in charger()["positions"] if _famille(p) == famille and p["symbole"] in (sym, sym + "USDT")), None)
    if not pos:
        _tracer("coeur", f"surcouche : {sym} n'est pas une position du desk {famille}")
        return {"ok": False}
    part = 1.0 if float(d.get("part") or 0.5) > 0.75 else 0.5
    duree_h = _borne(float(d.get("duree_h") or 48), *ALLEGEMENT_DUREE)
    message = (dossier + f"\n\nPROPOSITION DU DÉCIDEUR : ALLÉGER de {part:.0%} la position {pos['sens']} {pos['symbole']} "
               f"du desk {famille} pendant {duree_h:.0f} h. Raison : {d['raison']}\nTu juges une PROTECTION, pas une "
               "ouverture : accord seulement si le risque est précis, daté, sérieux et dans le sens défavorable à la "
               "position ; la simple volatilité ou la tendance ne suffisent pas (le desk gagne en la suivant).")
    _tracer("opus", "contre-vérifie l'allègement…")
    verif, _ = _appeler(VERIFICATEUR, CONSIGNE_VERIF, message, SCHEMA_VERIF, "medium")
    verif["score"] = round(_borne(float(verif["score"]), 0, 1), 2)
    with _verrou:
        etat = charger()
        pos = next((p for p in etat["positions"] if p["id"] == pos["id"]), None)
        if not pos or not verif["accord"] or verif["score"] < etat["reglages"]["seuil_verif"]:
            _tracer("coeur", f"allègement de {court(sym)} refusé par Opus ({verif['score']:.2f}) — {verif['critique']}")
            _noter(cl, {"action": "alleger", "symbole": sym, "raison": d["raison"]}, "refus", motif="allègement refusé",
                   opus=verif["score"], critique=verif["critique"])
            _sauver()
            return {"ok": True, "verif": verif}
        px = pos.get("prix", pos["entree"])
        notionnel = round(pos["notionnel"] * part, 2)
        fill = _reduire(pos, part, px, "ALLÉGÉE PAR LES IA")
        if famille == "tendance":
            fill["tendance"] = True
        etat.setdefault("allegements", []).append({
            "t": time.time(), "fin": time.time() + duree_h * 3600, "symbole": pos["symbole"], "famille": famille,
            "sens": pos["sens"], "part": part, "notionnel": notionnel, "prix": px, "frais_taux": _ft(pos),
            "raison": d["raison"], "opus": verif["score"], "valeur": None})
        del etat["allegements"][:-100]
        _tracer("coeur", _esp(f"🛡 {court(pos['symbole'])} ({famille}) allégée de {part:.0%} pendant {duree_h:.0f} h — {d['raison']}"))
        _noter(cl, {"action": "alleger", "symbole": sym, "raison": d["raison"]}, "ordre", opus=verif["score"],
               critique=verif["critique"], motif="allègement")
        _sauver()
        return {"ok": True, "decision": d, "verif": verif}


REFERENCES = {"bitcoin": "BTCUSDT", "sp500": "SPY", "obligations": "IEF"}


def maj_references():
    """Le vrai juge : aurait-il mieux valu garder simplement du bitcoin, un fonds S&P 500 ou un 60/40 ?"""
    if _analyse["references"]:
        return
    _analyse["references"] = True
    try:
        with _verrou:
            etat = charger()
            t0 = etat["courbe"][0][0]
            v0 = etat["reglages"]["capital_depart"]
        series = {k: marche.bougies(sym, "1d", 400) for k, sym in REFERENCES.items()}
        for cle, sym in (("taux_monetaire", TAUX_MONETAIRE), ("eurusd", "EURUSD=X")):
            try:
                b = marche.bougies(sym, "1d", 70)
                with _verrou:
                    e_ = charger()
                    x = e_.setdefault(cle, {})
                    x.update(taux=round(b["c"][-1], 5), t=time.time())
                    if cle == "eurusd":
                        x.setdefault("depart", next((c for t_, c in zip(reversed(b["t"]), reversed(b["c"]))
                                                     if t_ <= e_["courbe"][0][0]), b["c"][-1]))
            except Exception:
                pass

        def rendement(b, depuis):
            base = next((c for t, c in zip(reversed(b["t"]), reversed(b["c"])) if t <= depuis), b["c"][0])
            return b["c"][-1] / base - 1

        sortie = {}
        for nom, depuis in (("depuis", t0), ("semaine", time.time() - 7 * 86400), ("mois", time.time() - 30 * 86400)):
            if depuis < t0:
                depuis = t0
            x = {k: rendement(b, depuis) for k, b in series.items()}
            x["60_40"] = 0.6 * x["sp500"] + 0.4 * x["obligations"]
            with _verrou:
                e = charger()
                vd = next((v for t, v in reversed(e["courbe"]) if t <= depuis), v0) if depuis > t0 else v0
                x["compte"] = valeur(e) / vd - 1
            sortie[nom] = {k: round(v, 4) for k, v in x.items()}
        with _verrou:
            charger()["references"] = {"t": time.time(), **sortie}
            _sauver()
    except Exception as e:
        with _verrou:
            charger().setdefault("references", {})["t"] = time.time() - 3000      # nouvel essai dans 10 min
        _tracer("coeur", f"références (bitcoin, S&P 500) indisponibles : {e}", remplacer=True)
    finally:
        _analyse["references"] = False


# Ce qui a SUIVI chaque régime, mesuré sur 2019-2026 (20 jours suivants, moyennes ; banc du 23/12/2026) : le régime
# annonce surtout le RISQUE à venir (volatilité, reculs), très peu la direction (une « crise » boursière a même été
# suivie de rebonds en moyenne). D'où : on réduit les mises quand le risque monte, on ne vend pas par panique.
EFFETS_REGIME = {
    "haussier calme": "historiquement le plus sûr (S&P 500 : volatilité 12 %, pire recul −3 % sur 20 j) ; mises normales",
    "haussier agité": "hausse fragile (S&P 500 : rendement 20 j ≈ 0, volatilité 18 %) ; stops plus larges, mises plus petites",
    "sans direction": "allers-retours : les paris en tendance perdent en frais ; le desk tendance réduit déjà ses positions",
    "baissier": "volatilité plus forte (S&P 500 : 23 %, recul −6 % sur 20 j) mais pas de baisse garantie ensuite : "
                "exiger des preuves, pas de vente par principe",
    "crise": "risque doublé (S&P 500 : volatilité 26 %, bitcoin 61 %) mais rebonds fréquents : mises des IA réduites "
             "(×0,6 Bourse, ×0,85 crypto), surtout pas de vente de panique",
}
FACTEUR_CRISE = {"action": 0.6, "crypto": 0.85}     # ≈ volatilité normale / volatilité mesurée en crise


def depuis_quand(c, an=365, vix=None, nom=None, maxi=365):
    """Nombre de jours depuis lesquels le régime actuel dure (relu sur l'historique, au plus `maxi` jours)."""
    nom = nom or (regime_marche(c, an, vix) or {}).get("nom")
    k = 0
    while k < maxi and len(c) - k - 1 >= 206:
        x = regime_marche(c[:len(c) - k - 1], an, vix[:len(vix) - k - 1] if vix and len(vix) > k + 1 else None)
        if not x or x["nom"] != nom:
            break
        k += 1
    return k


def maj_regime():
    """Chaque heure : régime des cryptos (bitcoin + les 12 cryptos du desk) et de la Bourse (S&P 500, VIX, secteurs)."""
    if _analyse["regime"]:
        return
    _analyse["regime"] = True
    try:
        clot = lambda sym: [x for x in marche.bougies(sym, "1d", 400)["c"][:-1] if x]
        crypto = {}
        for sym in CRYPTOS:
            try:
                crypto[sym] = clot(sym)
            except Exception:
                pass
        ers = [e for e in (efficacite(c) for c in crypto.values()) if e is not None]
        sortie, series = {}, {}
        if crypto.get("BTCUSDT"):
            series["crypto"] = (crypto["BTCUSDT"], 365, None)
            sortie["crypto"] = regime_marche(crypto["BTCUSDT"], 365, groupe=list(crypto.values()),
                                             er_groupe=round(statistics.mean(ers), 3) if ers else None)
        try:
            spy = clot("SPY")
            try:
                vix = clot("^VIX")
            except Exception:
                vix = None
            secteurs = []
            for sym in ("XLK", "XLF", "XLE", "XLV", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE", "XLC", "IWM"):
                try:
                    secteurs.append(clot(sym))
                except Exception:
                    pass
            sortie["action"] = regime_marche(spy, 252, vix=vix, groupe=secteurs or None)
            series["action"] = (spy, 252, vix)
        except Exception:
            pass
        with _verrou:
            avants = {cl: ((charger().get("regime") or {}).get(cl) or {}) for cl in sortie}
        for cl, x in sortie.items():                   # première lecture : depuis quand ce régime dure-t-il vraiment ?
            if x and not avants[cl].get("nom"):
                c_, an_, vx_ = series[cl]
                x["depuis"] = time.time() - depuis_quand(c_, an_, vx_, x["nom"]) * 86400
        with _verrou:
            etat = charger()
            rg = etat.setdefault("regime", {})
            for cl, x in sortie.items():
                if not x:
                    continue
                avant = rg.get(cl) or {}
                if avant.get("nom"):
                    x["depuis"] = avant.get("depuis") if avant["nom"] == x["nom"] else time.time()
                if avant.get("nom") and avant["nom"] != x["nom"]:
                    rg.setdefault("historique", []).append({"t": time.time(), "classe": cl, "de": avant["nom"], "vers": x["nom"]})
                    del rg["historique"][:-60]
                    _tracer("coeur", f"régime {'crypto' if cl == 'crypto' else 'Bourse'} : {avant['nom']} → {x['nom']}")
                rg[cl] = x
            rg["t"] = time.time()
            _sauver()
    except Exception as e:
        with _verrou:
            charger().setdefault("regime", {})["t"] = time.time() - 3000
        _tracer("coeur", f"régime de marché illisible : {e}", remplacer=True)
    finally:
        _analyse["regime"] = False


def _regime_de(etat, cl):
    return ((etat.get("regime") or {}).get("action" if cl == "action" else "crypto") or {}).get("nom")


def _par_regime(etat):
    """Résultats des opérations des IA, rangés selon le régime de marché au moment de l'ouverture."""
    out = {}
    for f_ in etat["fills"]:
        if _famille(f_) != "ia" or not f_.get("regime"):
            continue
        k = ("crypto" if f_.get("classe") == "crypto" else "Bourse") + " " + f_["regime"]
        x = out.setdefault(k, {"n": 0, "gagnes": 0, "total": 0.0})
        x["n"] += 1
        x["gagnes"] += f_["gain"] > 0
        x["total"] = round(x["total"] + f_["gain"], 2)
    return out


def _regime_texte(etat):
    rg = etat.get("regime") or {}
    lignes = []
    for cl, nom in (("crypto", "CRYPTOS (bitcoin)"), ("action", "BOURSE (S&P 500)")):
        x = rg.get(cl)
        if not x:
            continue
        mesures = [f"efficacité 30 j {x['efficacite']:.2f}" if x.get("efficacite") is not None else "",
                   f"volatilité 20 j {x['vol20']:.0%} (rang sur l'année {x['rang_vol']:.0%})" if x.get("vol20") else "",
                   f"corrélation moyenne {x['correlation']:.2f}" if x.get("correlation") is not None else "",
                   f"participation {x['participation']:.0%}" if x.get("participation") is not None else "",
                   f"VIX {x['vix']:.1f}" if x.get("vix") else ""]
        jours = (time.time() - (x.get("depuis") or time.time())) / 86400
        lignes.append(_esp(f"- {nom} : {x['nom'].upper()} depuis {jours:.0f} j ; prix {'au-dessus' if x['prix'] > x['m200'] else 'sous'} "
                           f"sa moyenne 200 j, {'au-dessus' if x['prix'] > x['m50'] else 'sous'} sa moyenne 50 j ; "
                           + ", ".join(m for m in mesures if m) + f". Conséquence : {EFFETS_REGIME[x['nom']]}."))
        lignes += [f"  ⚠ signal précoce : {a}" for a in x.get("alertes") or []]
    if not lignes:
        return ""
    pr = _par_regime(etat)
    if pr:
        lignes.append("Vos résultats passés selon le régime à l'ouverture : " + " ; ".join(
            _esp(f"{k} : {x['n']} op., {x['gagnes']} gagnantes, {x['total']:+,.2f} $") for k, x in pr.items())
            + ". Adaptez-vous : réduisez ce qui perd dans le régime actuel.")
    return ("RÉGIME DE MARCHÉ (mesures objectives, mises à jour chaque heure ; un régime change la façon de trader : "
            "ce qui marche en tendance calme perd souvent en allers-retours ou en panique) :\n" + "\n".join(lignes))


def _references_texte(etat):
    x = (etat.get("references") or {}).get("depuis")
    if not x:
        return ""
    return (f"FACE AUX RÉFÉRENCES SIMPLES (depuis le départ du compte) : le compte {x['compte']:+.2%} ; garder du bitcoin "
            f"{x['bitcoin']:+.2%} ; fonds S&P 500 {x['sp500']:+.2%} ; portefeuille 60 % actions / 40 % obligations "
            f"{x['60_40']:+.2%}. Si le compte ne bat pas durablement ces placements passifs, sa complexité ne sert à rien.")


# ---------------------------------------------------------------- garde-fous techniques
_gf = {"ordres": [], "panne_depuis": None, "panne_texte": "", "anomalie": None, "battement": None}
_prix_vu = {}


def _interets(etat):
    """L'argent libre (pas les marges engagées) rapporte le taux des bons du Trésor à 3 mois, au fil du temps."""
    t = time.time()
    avant = etat.get("interets_t") or t
    etat["interets_t"] = t
    taux = (etat.get("taux_monetaire") or {}).get("taux", 0.0)
    if not etat["reglages"].get("tresorerie", True) or etat["cash"] <= 0 or not taux:
        return
    g = interet_jour(etat["cash"], taux) * min(t - avant, 3600) / 86400
    etat["cash"] += g
    etat["cumul"]["tresorerie"]["gain"] = etat["cumul"]["tresorerie"]["gain"] + g
    an = time.strftime("%Y", time.localtime(t))
    ia_ = etat.setdefault("interets_annee", {})
    ia_[an] = ia_.get(an, 0.0) + g


def _euros(etat):
    """Le compte vu depuis l'euro : valeur, gain, et la part du gain (ou de la perte) qui vient seulement du dollar."""
    fx = etat.get("eurusd") or {}
    if not fx.get("taux") or not fx.get("depart"):
        return None
    v, cap = valeur(etat), etat["reglages"]["capital_depart"]
    return {"valeur": round(v / fx["taux"], 2), "depart": round(cap / fx["depart"], 2),
            "gain": round(v / fx["taux"] - cap / fx["depart"], 2),
            "effet_dollar": round(cap / fx["taux"] - cap / fx["depart"], 2), "eurusd": fx["taux"], "eurusd_depart": fx["depart"]}


def _compter_ordre():
    t = time.time()
    _gf["ordres"] = [x for x in _gf["ordres"] if t - x < 3600] + [t]


def _garde_fou(etat, sym=None, notionnel=0.0):
    """Motif qui interdit d'OUVRIR (jamais de fermer : les stops doivent toujours pouvoir jouer), ou None."""
    t = time.time()
    if _gf["panne_depuis"] and t - _gf["panne_depuis"] > PANNE_MAX:
        return f"données de marché indisponibles depuis {(t - _gf['panne_depuis']) / 60:.0f} min ({_gf['panne_texte'][:80]})"
    a = _gf["anomalie"]
    if a and t - a["t"] < ANOMALIE_PAUSE:
        return f"prix aberrant sur {court(a['symbole'])} ({a['saut']:+.0%} en 15 s) : pause de sécurité"
    n = sum(1 for x in _gf["ordres"] if t - x < 3600)
    if n >= ORDRES_HEURE_MAX:
        return f"{n} ordres en une heure : pause (protection contre un emballement du programme)"
    if sym and classe(sym) == "crypto" and t - _prix_vu.get(sym, 0) > PRIX_AGE_MAX:
        return f"prix de {court(sym)} trop ancien"
    if notionnel and notionnel > ORDRE_MAX_PART * valeur(etat):
        return f"ordre trop gros ({notionnel:,.0f} $ > {ORDRE_MAX_PART:.0%} du compte)"
    return None


def _lancer_banc():
    if _analyse["banc"]:
        return
    _analyse["banc"] = True
    try:
        from neo.trading import banc_desk
        res = banc_desk.lancer(trace=lambda *a: None)
        m = next(iter(res["variantes"].values()))
        _tracer("coeur", f"banc d'essai 2020-aujourd'hui (règles actuelles, sans IA) : {m['gain_annuel']:+.1%}/an, "
                         f"pire recul {m['pire_recul']:.1%}, Sharpe {m['sharpe']:.2f} ({m['1re_moitie']:.2f} / {m['2e_moitie']:.2f})")
    except Exception as e:
        _tracer("coeur", f"banc d'essai : erreur ({e})")
    finally:
        _analyse["banc"] = False


def _sauvegarder_jour(etat):
    """Une copie par jour de desk.json (et de l'état des courtiers de test) ; les 30 dernières sont gardées."""
    jour = time.strftime("%Y-%m-%d", time.gmtime())
    try:
        SAUVEGARDES.mkdir(parents=True, exist_ok=True)
        with _verrou:
            etat["sauvegarde_jour"] = jour
            _sauver()
            (SAUVEGARDES / f"desk-{jour}.json").write_text(FICHIER.read_text(encoding="utf-8"), encoding="utf-8")
        if courtier.FICHIER.exists():
            (SAUVEGARDES / f"courtier-{jour}.json").write_text(courtier.FICHIER.read_text(encoding="utf-8"), encoding="utf-8")
        for prefixe in ("desk-", "courtier-"):
            for vieux in sorted(SAUVEGARDES.glob(prefixe + "*.json"))[:-SAUVEGARDES_GARDER]:
                vieux.unlink()
    except OSError as e:
        _tracer("coeur", f"sauvegarde du jour impossible : {e}")


# ---------------------------------------------------------------- talent ou chance ?
def certitude(rendements):
    """rendements journaliers → probabilité que la moyenne soit vraiment positive (test t, loi normale) et nombre de
    mois qu'il faudrait encore, au même rythme, pour en être sûr à 95 %."""
    n = len(rendements)
    if n < 10:
        return None
    m, e = statistics.mean(rendements), statistics.pstdev(rendements)
    if not e:
        return None
    tstat = m / e * math.sqrt(n)
    proba = 0.5 * (1 + math.erf(tstat / math.sqrt(2)))
    out = {"jours": n, "proba": round(proba, 3), "sharpe": round(m / e * math.sqrt(365), 2),
           "rendement_an": round(m * 365, 4)}
    if m > 0:
        besoin = (1.645 * e / m) ** 2
        out["mois_restants"] = round(max(0.0, besoin - n) / 30.4, 1)
    return out


def certitudes(etat):
    cj = etat.get("courbe_jour") or []
    sortie = {}
    if len(cj) >= 2:
        sortie["compte"] = certitude([cj[i][1] / cj[i - 1][1] - 1 for i in range(1, len(cj)) if cj[i - 1][1]])
        parts = _parts(etat["reglages"])
        capital = etat["reglages"]["capital_depart"]
        for i, k in enumerate(FAMILLES):
            confie = capital * parts.get(k, 0) if k in parts else None
            if confie:
                sortie[k] = certitude([(cj[j][2 + i] - cj[j - 1][2 + i]) / confie for j in range(1, len(cj))
                                       if len(cj[j]) > 2 + i and len(cj[j - 1]) > 2 + i])
    return {k: v for k, v in sortie.items() if v}


# ---------------------------------------------------------------- prêt pour l'argent réel ?
def pret_pour_le_reel(etat):
    """Les conditions à remplir TOUTES avant de mettre de l'argent réel. Calculées, pas déclarées."""
    jours = (time.time() - etat["courbe"][0][0]) / 86400 if etat.get("courbe") else 0
    ref = (etat.get("references") or {}).get("depuis") or {}
    recul_max = 0.0
    s_ = 0
    for x in etat.get("courbe_jour") or []:
        s_ = max(s_, x[1])
        recul_max = min(recul_max, x[1] / s_ - 1)
    ce = (certitudes(etat).get("compte") or {})
    kv = courtier.vue()["comptes"]
    mes = [c for c in kv.values() if c.get("ecart_mesures")]
    ecart = (sum(c["ecart_moyen_pb"] * c["ecart_mesures"] for c in mes) / sum(c["ecart_mesures"] for c in mes)) if mes else None
    try:
        banc = json.loads((config.DOSSIER_DATA / "banc_desk.json").read_text(encoding="utf-8"))
        b = next(iter(banc["variantes"].values()))
    except (OSError, ValueError, StopIteration, KeyError):
        b = None
    criteres = [
        {"nom": "Au moins 90 jours de simulation", "ok": jours >= 90, "detail": f"{jours:.0f} jours"},
        {"nom": "Le compte bat le portefeuille 60/40", "ok": bool(ref) and ref.get("compte", 0) > ref.get("60_40", 0),
         "detail": f"{ref.get('compte', 0):+.1%} contre {ref.get('60_40', 0):+.1%}" if ref else "pas encore mesuré"},
        {"nom": "Pire recul plus petit que 15 %", "ok": recul_max > -0.15 and jours >= 30, "detail": f"{recul_max:.1%}"},
        {"nom": "Avantage probable à 80 % au moins (talent, pas chance)", "ok": ce.get("proba", 0) >= 0.8,
         "detail": f"{ce['proba']:.0%}" if ce else "pas assez de jours"},
        {"nom": "Exécution réelle mesurée (≥ 30 ordres en test, écart ≤ 10 pb)",
         "ok": bool(mes) and sum(c["ecart_mesures"] for c in mes) >= 30 and ecart is not None and ecart <= 10,
         "detail": f"{sum(c['ecart_mesures'] for c in mes)} ordres, écart {ecart:+.1f} pb" if mes else "comptes de test non branchés"},
        {"nom": "Frein jamais à l'arrêt complet", "ok": not (etat.get("frein") or {}).get("reprise") and (etat.get("frein") or {}).get("niveau", 0) < 2,
         "detail": "jamais déclenché" if not (etat.get("frein") or {}).get("reprise") else "déjà déclenché"},
        {"nom": "Test sur l'historique solide (chaque moitié > 0,5, avantage probable à 95 % même corrigé du nombre d'essais)",
         "ok": bool(b) and min(b.get("1re_moitie") or 0, b.get("2e_moitie") or 0) > 0.5 and (b.get("corrige") or {}).get("proba", 0) >= 0.95,
         "detail": (f"{b['1re_moitie']:.2f} / {b['2e_moitie']:.2f}, corrigé de {b['corrige']['essais']} essais : "
                    f"{b['corrige']['proba']:.0%}") if b and b.get("corrige") else "banc pas encore lancé"},
    ]
    return {"pret": all(c["ok"] for c in criteres), "criteres": criteres}


# ---------------------------------------------------------------- export pour les impôts
def export_fiscal(annee):
    """CSV des opérations closes de l'année (cessions), par catégorie fiscale. SIMULATION : rien à déclarer tant
    que l'argent est fictif ; le fichier montre ce qu'il faudra déclarer en réel."""
    vus, lignes = set(), []
    try:
        brut = ARCHIVE.read_text(encoding="utf-8").splitlines()
    except OSError:
        brut = []
    with _verrou:
        brut += [json.dumps(x) for x in charger()["fills"]]
    for l in brut:
        try:
            x = json.loads(l)
        except ValueError:
            continue
        cle = (x.get("id"), x.get("ferme_le"))
        if cle in vus or time.strftime("%Y", time.localtime(x["ferme_le"])) != str(annee):
            continue
        vus.add(cle)
        lignes.append(x)
    lignes.sort(key=lambda x: x["ferme_le"])
    out = ["date de cession;actif;catégorie fiscale;desk;sens;quantité;prix d'achat;prix de cession;"
           "montant de la cession ($);frais ($);plus ou moins-value ($)"]
    totaux = {}
    for x in lignes:
        cat = "crypto (formulaire 2086)" if classe(x["symbole"]) == "crypto" else "valeurs mobilières (2074)"
        q = x["notionnel"] / x["entree"] if x.get("entree") else 0
        frais = x["notionnel"] * _ft(x) * 2
        totaux[cat] = totaux.get(cat, 0.0) + x["gain"]
        out.append(";".join([time.strftime("%d/%m/%Y %H:%M", time.localtime(x["ferme_le"])), x["symbole"], cat,
                             NOMS_FAMILLES.get(_famille(x), _famille(x)), "achat puis vente" if x["sens"] == "long" else "vente à découvert",
                             f"{q:.8g}", f"{x['entree']:.8g}", f"{x['sortie']:.8g}", f"{q * x['sortie']:.2f}",
                             f"{frais:.2f}", f"{x['gain']:.2f}"]).replace(".", ","))
    with _verrou:
        interets = (charger().get("interets_annee") or {}).get(str(annee), 0.0)
    if interets:
        totaux["intérêts (revenus de capitaux mobiliers)"] = interets
    out.append("")
    for cat, g in totaux.items():
        out.append(f"TOTAL {cat};;;;;;;;;;{g:.2f}".replace(".", ","))
        if g > 0:
            out.append(f"impôt estimé (flat tax 30 %) {cat};;;;;;;;;;{g * 0.3:.2f}".replace(".", ","))
    out.append("SIMULATION — argent fictif : rien à déclarer. En réel, les pertes crypto ne compensent que des gains crypto ;"
               " montants en dollars à convertir en euros au cours du jour de chaque cession ; un compte ouvert à"
               " l'étranger (Binance, Alpaca) se déclare aussi (formulaire 3916-bis).")
    return "\ufeff" + "\n".join(out)


def _momentum_du(etat):
    r, m = etat["reglages"], etat.get("momentum") or {}
    if not (r.get("momentum_active", True) and r.get("momentum_part", 0) > 0):
        return False
    if time.time() - m.get("essai", 0) < 1800:
        return False
    fini = any(a["famille"] == "momentum" and a["fin"] <= time.time() and not a.get("retabli")
               for a in etat.get("allegements") or [])
    return fini or m.get("classement_fonds") is None or _tranche_due(etat) is not None


def _fermer_momentum(motif="DESK MOMENTUM ARRÊTÉ"):
    with _verrou:
        etat = charger()
        for pos in [p for p in etat["positions"] if p.get("momentum")]:
            _fermer(pos, pos.get("prix", pos["entree"]), motif)
        etat.setdefault("momentum", {}).update(t=0, en_attente=[])
        _sauver()


def maj_fond():
    """Desk tendance arrêté : on calcule quand même la tendance de fond chaque jour, pour que les IA la voient."""
    if _analyse["tendance"]:
        return
    _analyse["tendance"] = True
    try:
        cibles = _cibles_tendance()
        if len(cibles) >= len(CRYPTOS) // 2:
            with _verrou:
                charger()["tendance"].update(cibles=cibles, t=time.time())
                _sauver()
    except Exception as e:
        _tracer("tendance", f"tendance de fond : erreur ({e})")
    finally:
        _analyse["tendance"] = False


# ---------------------------------------------------------------- les IA face au desk tendance ---------------
# Le desk tendance sert de RÉFÉRENCE sans IA (même marché, même compte). Chaque famille a son résultat cumulé — frais
# d'entrée et de sortie et financement compris, si bien que IA + tendance = gain du compte — et une courbe ; chaque
# opération crypto des IA est notée « dans le sens » ou « contre » la tendance de fond 30 jours à son ouverture.

COURBE_DESKS_PAS = 600
FAMILLES = ("ia", "tendance", "moi", "momentum", "tresorerie")      # courbe_desks : [t, ia, tendance, moi, momentum]                   # un point toutes les 10 min : 3000 points ≈ 3 semaines


def _cumul_vide():
    return {k: {"gain": 0.0, "n": 0, "gagnes": 0} for k in FAMILLES}


def _famille(p):
    return ("tendance" if p.get("tendance") else "moi" if p.get("manuel") else "momentum" if p.get("momentum")
            else "ia")


def _frais_entree(p):
    return p["notionnel"] * _ft(p)


def _compter(cumul, fill):
    c = cumul[_famille(fill)]
    c["gain"] = round(c["gain"] + fill["gain"] - _frais_entree(fill), 2)
    c["n"] += 1
    c["gagnes"] += fill["gain"] > 0


def _cumul_depuis_fills(etat):
    cumul = _cumul_vide()
    for f in etat.get("fills") or []:
        _compter(cumul, f)
    return cumul


def _courbe_desks_depuis_fills(etat):
    """Compte plus ancien que ce suivi : seul le point de départ (0, 0) est sûr — les gains en cours d'alors sont
    inconnus. Entre ce départ et le début du suivi (courbe_desks_debut), une période n'a pas de point de comparaison."""
    etat["courbe_desks_debut"] = int(time.time())
    return [[(etat.get("courbe") or [[int(time.time())]])[0][0], 0.0, 0.0]]


def _resultats_desks(etat):
    """Gain total de chaque famille depuis le départ : réalisé + en cours (moins frais d'entrée et financement)."""
    res = {k: etat["cumul"][k]["gain"] for k in FAMILLES}
    for p in etat["positions"]:
        res[_famille(p)] += _pnl(p, p.get("prix", p["entree"])) - _cout_financement(p) - _frais_entree(p)
    return {k: round(v, 2) for k, v in res.items()}


def _valeur_desks_a(etat, t):
    """Résultat de chaque famille à l'instant t (None : avant le début du suivi, inconnu)."""
    pts = etat["courbe_desks"]
    if t <= pts[0][0]:
        return dict.fromkeys(FAMILLES, 0.0)
    if t < etat.get("courbe_desks_debut", 0):
        return None
    avant = pts[0]
    for p in pts:
        if p[0] > t:
            break
        avant = p
    return {k: (avant[i + 1] if len(avant) > i + 1 else 0.0) for i, k in enumerate(FAMILLES)}


def _ecart(etat, maintenant, t):
    a = _valeur_desks_a(etat, t)
    return {k: round(maintenant[k] - a[k], 2) for k in FAMILLES} if a else None


def _tendance_fond(sym):
    """Tendance de la crypto sur TENDANCE_JOURS jours (log du rapport des prix), si elle a moins de 2 jours."""
    t = charger().get("tendance") or {}
    c = (t.get("cibles") or {}).get(sym)
    return c["tendance"] if c and time.time() - t.get("t", 0) < 2 * 86400 else None


def _dans_le_sens(f):
    return (f["tendance_fond"] > 0) == (f["sens"] == "long")


def _avec_contre(fills):
    s = {k: {"n": 0, "gagnes": 0, "gain": 0.0} for k in ("avec", "contre")}
    for f in fills:
        if _famille(f) != "ia" or f.get("classe") != "crypto" or f.get("tendance_fond") is None:
            continue
        x = s["avec" if _dans_le_sens(f) else "contre"]
        x["n"] += 1
        x["gagnes"] += f["gain"] > 0
        x["gain"] = round(x["gain"] + f["gain"] - _frais_entree(f), 2)
    return s


def _parts(r):
    t = r.get("tendance_part", 0) if r.get("tendance_active", True) else 0
    m = r.get("momentum_part", 0) if r.get("momentum_active", True) else 0
    return {"ia": max(0.0, 1 - t - m), "tendance": t, "momentum": m}


def _risque_desks(etat):
    """Pour chaque desk, d'après sa courbe de résultat (un point toutes les 10 min, frais compris) : le pire recul
    (en $ et en part de l'argent qui lui est confié), la régularité (Sharpe journalier annualisé, dès 7 jours) et le
    rapport gain / pire recul. C'est ce qui permet de juger un desk sur autre chose que la chance d'une journée."""
    debut = etat.get("courbe_desks_debut", 0)
    pts = [p for p in etat["courbe_desks"] if p[0] >= debut]
    maintenant = _resultats_desks(etat)
    pts = pts + [[time.time()] + [maintenant[k] for k in FAMILLES]]
    capital = etat["reglages"]["capital_depart"]
    parts = _parts(etat["reglages"])
    sortie = {}
    for i, k in enumerate(FAMILLES):
        v = [p[i + 1] if len(p) > i + 1 else 0.0 for p in pts]
        sommet, recul = v[0], 0.0
        for x in v:
            sommet = max(sommet, x)
            recul = min(recul, x - sommet)
        jours = {}
        for p, x in zip(pts, v):
            jours[int(p[0] // 86400)] = x
        j = list(jours.values())
        d = [j[n] - j[n - 1] for n in range(1, len(j))]
        confie = capital * parts.get(k, 0) if k in parts else None
        sharpe = (round(statistics.mean(d) / statistics.pstdev(d) * math.sqrt(365), 2)
                  if len(d) >= 7 and statistics.pstdev(d) > 0 else None)
        gain = maintenant[k] - v[0]
        sortie[k] = {"recul": round(recul, 2), "recul_pct": round(recul / confie, 4) if confie else None,
                     "sharpe": sharpe, "jours": len(d), "gain_sur_recul": round(gain / -recul, 2) if recul < -1 else None,
                     "confie": round(confie, 2) if confie else None}
    return sortie


def _risque_texte(etat):
    noms = {"ia": "vos deux desks", "tendance": "desk tendance", "momentum": "desk momentum", "moi": "propriétaire"}
    morceaux = []
    for k, x in _risque_desks(etat).items():
        if k == "moi" and not x["recul"]:
            continue
        morceaux.append(f"{noms[k]} : pire recul {x['recul']:+,.0f} $"
                        + (f" ({x['recul_pct']:+.1%} de sa part)" if x["recul_pct"] is not None else "")
                        + (f", gain/recul {x['gain_sur_recul']:.2f}" if x["gain_sur_recul"] is not None else "")
                        + (f", régularité (Sharpe) {x['sharpe']:+.2f} sur {x['jours']} j" if x["sharpe"] is not None
                           else f", régularité : pas encore assez de jours ({x['jours']}/7)"))
    return ("RISQUE PAR DESK (depuis le début du suivi ; c'est sur ces chiffres, pas sur le gain d'une journée, que "
            "doit se juger l'allocation) : " + " ; ".join(morceaux)) if morceaux else ""


def comparaison(etat=None):
    etat = etat or charger()
    r = etat["reglages"]
    maintenant, t = _resultats_desks(etat), time.time()
    periodes = [{"nom": nom, **(_ecart(etat, maintenant, t - duree) or dict.fromkeys(FAMILLES))}
                for nom, duree in (("24 h", 86400), ("7 jours", 7 * 86400))]
    periodes.append({"nom": "depuis le début", **maintenant})
    part = r.get("tendance_part", 0) if r.get("tendance_active", True) else 0
    part_m = r.get("momentum_part", 0) if r.get("momentum_active", True) else 0
    dernier = next((b for b in reversed(etat.get("bilans") or []) if b["synthese"].get("face_a_la_tendance")), None)
    return {"periodes": periodes, "part": part, "part_momentum": part_m,
            "confie": {"ia": round(r["capital_depart"] * (1 - part - part_m), 2),
                       "tendance": round(r["capital_depart"] * part, 2), "momentum": round(r["capital_depart"] * part_m, 2)},
            "operations": {k: dict(etat["cumul"][k]) for k in FAMILLES}, "sens": _avec_contre(etat["fills"]),
            "risque": _risque_desks(etat),
            "conclusion": {"t": dernier["t"], "texte": dernier["synthese"]["face_a_la_tendance"]} if dernier else None,
            "jours": TENDANCE_JOURS}


def _sens_texte(s):
    morceau = lambda x: (f"{x['n']} ({x['gagnes']} gagnante{'s' if x['gagnes'] > 1 else ''}, {x['gain']:+,.2f} $)"
                         if x["n"] else "aucune")
    return (f"tes opérations crypto DANS le sens de la tendance {TENDANCE_JOURS} j : {morceau(s['avec'])} ; "
            f"CONTRE elle : {morceau(s['contre'])}")


def _face_texte(etat, depuis=None):
    """La comparaison, telle que les IA la lisent (avant chaque décision, et au bilan avec la période du bilan)."""
    cp = comparaison(etat)
    if not cp["part"] and not cp["operations"]["tendance"]["n"]:
        return ""
    fin = cp["periodes"][-1]                 # une période plus longue que la vie du compte = « depuis le début »
    per = [p for p in cp["periodes"][:-1] if p["ia"] is not None
           and (p["ia"], p["tendance"]) != (fin["ia"], fin["tendance"])] + [fin]
    if depuis and (e := _ecart(etat, cp["periodes"][-1], depuis)):
        per.insert(0, {"nom": "depuis le dernier bilan", **e})
    lignes = [f"FACE AU DESK TENDANCE (référence SANS IA sur le même compte : chaque crypto tenue dans le sens de sa "
              f"tendance {TENDANCE_JOURS} j ; il gère {cp['part']:.0%} du compte, vous le reste ; frais compris) :",
              " ; ".join(f"{p['nom']} : vous {p['ia']:+,.2f} $, desk tendance {p['tendance']:+,.2f} $"
                         + (f", desk momentum actions {p.get('momentum') or 0:+,.2f} $" if cp["part_momentum"]
                            or cp["operations"]["momentum"]["n"] else "") for p in per),
              (f"Desk MOMENTUM (sans IA, {cp['part_momentum']:.0%} du compte) : chaque mois, les {MOMENTUM_GARDER} actions "
               f"les plus fortes sur 12 mois (hors dernier mois) parmi {len(UNIVERS_MOMENTUM)} grandes valeurs, à parts égales."
               if cp["part_momentum"] else ""),
              "Constaté : " + _sens_texte(cp["sens"]) + "."]
    rq = _risque_texte(etat)
    if rq:
        lignes.append(rq)
    rf = _references_texte(etat)
    if rf:
        lignes.append(rf)
    ct = courtier.texte()
    if ct:
        lignes.append(ct)
    ce = certitudes(etat)
    if ce.get("compte"):
        x = ce["compte"]
        lignes.append(f"TALENT OU CHANCE ? Sur {x['jours']} jours, probabilité que le compte ait un vrai avantage "
                      f"(et pas seulement de la chance) : {x['proba']:.0%}"
                      + (f" ; au rythme actuel, il faudrait encore ~{x['mois_restants']:.0f} mois pour en être sûr à 95 %"
                         if x.get("mois_restants") else "") + ". Ne tirez pas de conclusion forte avant.")
    if cp["conclusion"]:
        lignes.append(f"Votre conclusion du bilan du {time.strftime('%d/%m', time.gmtime(cp['conclusion']['t']))} : "
                      f"{cp['conclusion']['texte'][:400]}")
    return _esp("\n".join(lignes))


def _fond_texte(etat):
    t = etat.get("tendance") or {}
    cibles = t.get("cibles") or {}
    if not cibles or time.time() - t.get("t", 0) > 2 * 86400:
        return ""
    tri = sorted(cibles.items(), key=lambda x: -abs(x[1]["tendance"]))
    return ("TENDANCE DE FOND DES CRYPTOS (" + str(TENDANCE_JOURS) + " jours, bougies journalières closes) : "
            + ", ".join(f"{court(s)} {'▲' if c['tendance'] > 0 else '▼'}{math.expm1(c['tendance']):+.0%}" for s, c in tri))


def completer_tendance_fond():
    """Une fois : retrouve la tendance de fond qu'avaient les cryptos à l'ouverture des opérations déjà closes."""
    with _verrou:
        etat = charger()
        if etat.get("tendance_fond_rempli"):
            return
        manque = [f for f in etat["fills"] if f.get("classe") == "crypto" and _famille(f) == "ia"
                  and "tendance_fond" not in f]
    bougies = {}
    for sym in {f["symbole"] for f in manque}:
        try:
            bougies[sym] = [(int(x[6]) / 1000, float(x[4])) for x in
                            _spot("/api/v3/klines", symbol=sym, interval="1d", limit=1000)]
        except Exception:
            return                                       # on réessaiera au prochain démarrage
    with _verrou:
        for f in manque:
            closes = [c for fin, c in bougies.get(f["symbole"], []) if fin < f["ouvert_le"]]
            f["tendance_fond"] = (round(math.log(closes[-1] / closes[-1 - TENDANCE_JOURS]), 4)
                                  if len(closes) > TENDANCE_JOURS else None)
        _etat["tendance_fond_rempli"] = True
        _sauver()


# ---------------------------------------------------------------- le conseil du soir ---------------------
# Fable fait son auto-analyse, Opus la critique et fait la sienne, Fable conclut : changements de réglages (seulement
# ceux qu'ils approuvent tous les deux, dans des limites étroites) et consignes lues avant chaque décision dès le
# lendemain. Chaque bilan relit les précédents : un changement qui n'a pas marché peut être défait.

_PROPOSITION = {"type": "object", "additionalProperties": False, "required": ["parametre", "valeur", "raison"],
                "properties": {"parametre": {"type": "string", "enum": list(PARAMS_IA)}, "valeur": {"type": "number"},
                               "raison": {"type": "string"}}}
_LISTE = {"type": "array", "items": {"type": "string"}}
SCHEMA_AUTO = {"type": "object", "additionalProperties": False,
               "required": ["positifs", "erreurs", "analyse", "propositions"],
               "properties": {"positifs": _LISTE, "erreurs": _LISTE, "analyse": {"type": "string"},
                              "propositions": {"type": "array", "items": _PROPOSITION}}}
SCHEMA_CRITIQUE = {"type": "object", "additionalProperties": False,
                   "required": ["reponse", "positifs", "erreurs", "avis"],
                   "properties": {"reponse": {"type": "string"}, "positifs": _LISTE, "erreurs": _LISTE,
                                  "avis": {"type": "array", "items": {
                                      "type": "object", "additionalProperties": False,
                                      "required": ["parametre", "position", "valeur", "raison"],
                                      "properties": {"parametre": {"type": "string", "enum": list(PARAMS_IA)},
                                                     "position": {"type": "string", "enum": ["pour", "contre", "autre valeur"]},
                                                     "valeur": {"type": "number"}, "raison": {"type": "string"}}}}}}
SCHEMA_SYNTHESE = {"type": "object", "additionalProperties": False,
                   "required": ["resume", "face_a_la_tendance", "changements", "consignes", "a_surveiller", "pour_l_utilisateur"],
                   "properties": {"resume": {"type": "string"}, "face_a_la_tendance": {"type": "string"},
                                  "changements": {"type": "array", "items": _PROPOSITION},
                                  "pour_l_utilisateur": {"type": "string"},
                                  "consignes": _LISTE, "a_surveiller": {"type": "string"}}}

_REGLES_BILAN = (
    "Règles d'un bon bilan : distingue la MALCHANCE (bonne décision, mauvais résultat) de l'ERREUR (mauvaise décision) ; "
    "une seule journée prouve peu — ne change un réglage que si plusieurs faits vont dans le même sens, jamais pour "
    "courir après une seule perte ou un seul gain ; une attente peut être une erreur aussi (les fantômes et les "
    "occasions laissées passer le montrent) ; relis les bilans précédents : un changement qui n'a pas amélioré les "
    "choses peut être défait. Écris en français simple, phrases courtes, chiffres du dossier seulement. "
    "Limites des réglages modifiables (valeur actuelle → bornes ; au plus ±30 % par bilan, ±1 pour le levier et le "
    "nombre de positions) : voir le dossier. "
    "Le desk TENDANCE (sans IA, même compte) est votre étalon : comparez-vous à lui sur la période et depuis le début, "
    "expliquez l'écart (marché en tendance nette ? trop d'opérations contre la tendance de fond ? frais ?) et regardez "
    "le constat « dans le sens / contre la tendance » : s'il montre une règle nette sur assez d'opérations, faites-en "
    "une consigne ; sur trop peu d'opérations, dites-le.")
CONSIGNE_BILAN_FABLE = (
    "Tu es Fable, le décideur d'un desk de trading (deux desks, cryptos et actions, sur un compte commun ; les prix "
    "sont réels et l'argent doit être traité comme le tien). C'est le bilan du soir. Analyse honnêtement TA journée : "
    "points positifs (ce qui a marché et pourquoi, à garder) ; erreurs (ordres imprudents, attentes inutiles, "
    "probabilités mal estimées, risques ignorés) avec leur cause ; puis 0 à 3 propositions de changement de réglage, "
    "chacune justifiée par des faits du dossier. Opus lira ton analyse et te répondra. Tu pilotes aussi l'ALLOCATION "
    "du capital entre desks (tendance_part, momentum_part ; le reste vous revient) : donne plus aux desks qui font "
    "mieux SUR PLUSIEURS JOURS, ajusté du risque (gain rapporté au recul), jamais sur une seule journée ni sur moins "
    "d'une dizaine d'opérations ; dans le doute, ne change pas l'allocation.\n\n" + _REGLES_BILAN + "\n\n" + METHODE)
CONSIGNE_BILAN_OPUS = (
    "Tu es Opus, le vérificateur d'un desk de trading (cryptos et actions, compte commun, argent à traiter comme réel). "
    "C'est le bilan du soir. Lis l'auto-analyse de Fable, le décideur : dans « reponse », dis-lui ce qu'il a bien vu, "
    "ce qu'il a oublié ou enjolivé (2 à 5 phrases). Puis fais TON auto-critique de vérificateur : tes vetos ont-ils "
    "protégé le compte ou coûté des gains (les fantômes le montrent) ? tes notes étaient-elles trop sévères, trop "
    "indulgentes ? Donne ton avis sur CHAQUE proposition de Fable (pour / contre / autre valeur) et ajoute les tiennes "
    "(position « pour »). Un changement ne sera appliqué que si vous êtes d'accord tous les deux. Vérifie aussi son "
    "explication de l'écart avec le desk tendance : est-elle honnête, ou cherche-t-elle une excuse ? Sur l'ALLOCATION "
    "(tendance_part, momentum_part), refuse tout mouvement qui court après une seule journée.\n\n" + _REGLES_BILAN
    + "\n\n" + METHODE)
CONSIGNE_BILAN_SYNTHESE = (
    "Tu es Fable. Tu as fait ton auto-analyse et Opus t'a répondu. Arrête le bilan du jour : « resume » en 3 à 5 phrases "
    "(ce que vous retenez tous les deux) ; « face_a_la_tendance » : 2 ou 3 phrases simples — avez-vous fait mieux ou "
    "moins bien que le desk tendance, pourquoi, et la leçon que vous en tirez (« pas encore assez d'opérations pour "
    "conclure » si c'est le cas) ; elle sera relue avant chaque décision ; « changements » : les réglages finalement retenus, avec la valeur convenue — "
    "seuls ceux qu'Opus a approuvés (pour, ou autre valeur) seront appliqués, ne garde donc que les vrais accords ; "
    "« consignes » : 0 à 5 règles courtes, concrètes et vérifiables que les deux desks liront avant CHAQUE décision dès "
    "demain (elles remplacent les précédentes : garde celles qui restent utiles, retire celles que les faits ont "
    "démenties) ; « a_surveiller » : ce que le prochain bilan devra vérifier pour savoir si ces changements ont marché ; « pour_l_utilisateur » : ce que vous demandez au propriétaire du compte et que vous ne pouvez pas changer vous-mêmes (autres réglages, liste d'actions, règle du moteur) — chaîne vide s'il n'y a rien.\n\n"
    + _REGLES_BILAN)


def _banc_texte():
    """Le résumé du test sur l'historique (neo/trading/banc_historique.py), s'il a été lancé."""
    try:
        f = config.DOSSIER_DATA / "banc_historique.json"
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    lignes = []
    for groupe in ("cryptos", "actions", "multi"):
        for nom, m in (d.get(groupe) or {}).items():
            if isinstance(m, dict) and "gain" in m:
                lignes.append(f"- {'ETF/forex/futures (10 ans)' if groupe == 'multi' else groupe} · {nom} : gain {m['gain']:+.1%}, pire recul {m['pire_recul']:.1%}, Sharpe "
                              f"{m['sharpe']:+.2f}" + (f", {m['operations']} opérations" if m.get("operations") else ""))
    return ("TEST SUR L'HISTORIQUE (stratégie du moteur rejouée sans les IA, frais compris) :\n" + "\n".join(lignes)) if lignes else ""


def _dossier_bilan(etat):
    r = etat["reglages"]
    bilans = etat.get("bilans") or []
    depuis = max(bilans[-1]["t"] if bilans else 0, time.time() - 3 * 86400) if bilans else time.time() - 86400
    heure_ = lambda t: time.strftime("%d/%m %H:%M", time.gmtime(t))
    fills = [f for f in etat["fills"] if f["ferme_le"] > depuis and _famille(f) == "ia"]
    tendance = [f for f in etat["fills"] if f["ferme_le"] > depuis and f.get("tendance")]
    journal = [j for j in etat.get("journal") or [] if j["t"] > depuis]
    ombres = [o for o in etat["ombres_closes"] if o["ferme_le"] > depuis]
    v = valeur(etat)
    lignes = [f"BILAN DU {time.strftime('%Y-%m-%d', time.gmtime())} (période depuis {heure_(depuis)} UTC)",
              _esp(f"Compte : {v:,.2f} $ (départ {r['capital_depart']:,.0f} $"
                   + (f", {v - bilans[-1]['valeur']:+,.2f} $ depuis le dernier bilan" if bilans else "")
                   + f"), sommet {etat['sommet']:,.2f} $, pire recul {etat['pire_recul']:,.2f} $. Coût des IA aujourd'hui "
                   f"{etat['appels']['cout']:.2f} $ pour {etat['appels']['n']} décisions."),
              "", f"OPÉRATIONS CLOSES SUR LA PÉRIODE ({len(fills)}) :"]
    for f in fills:
        lignes.append(_esp(f"- {heure_(f['ferme_le'])} {court(f['symbole'])} {f['sens']} {f['levier']}x : {f['motif']}, "
                           f"{f['gain']:+,.2f} $ en {(f['ferme_le'] - f['ouvert_le']) / 3600:.1f} h ; stop initial à "
                           f"{abs(f.get('sl_initial', f['sl']) / f['entree'] - 1):.2%}, objectif à {abs(f['tp'] / f['entree'] - 1):.2%} ; à l'entrée : ta proba "
                           f"{f.get('proba_gain') or 0:.2f}, Monte-Carlo {f.get('mc') or 0:.0%}, note d'Opus {f.get('verif') or 0:.2f}. "
                           f"Raison : {(f.get('raison') or '')[:220]}"))
    if not fills:
        lignes.append("- aucune")
    moi = [f for f in etat["fills"] if f["ferme_le"] > depuis and _famille(f) == "moi"]
    if moi:                                  # le propriétaire trade aussi : ses opérations sont une source d'apprentissage
        lignes += ["", f"OPÉRATIONS DU PROPRIÉTAIRE (prises à la main ; apprenez-en, mais elles ne sont pas les vôtres) ({len(moi)}) :"]
        lignes += [_esp(f"- {court(f['symbole'])} {f['sens']} : {f['motif']}, {f['gain']:+,.2f} $ en "
                        f"{(f['ferme_le'] - f['ouvert_le']) / 86400:.1f} j. Sa raison : {(f.get('raison') or '')[:200]}") for f in moi]
    if tendance:
        lignes.append(_esp(f"(Desk tendance, systématique et sans IA : {len(tendance)} ajustements, "
                           f"{sum(f['gain'] for f in tendance):+,.2f} $ — vous ne le pilotez pas : c'est votre référence.)"))
    face = _face_texte(etat, depuis)
    if face:
        lignes += ["", face]
    lignes += ["", "POSITIONS ENCORE OUVERTES :"] + [
        _esp(f"- {court(x['symbole'])} {x['sens']} {x['levier']}x depuis {(time.time() - x['ouvert_le']) / 3600:.0f} h, "
             f"résultat latent {_pnl(x, x.get('prix', x['entree'])):+,.2f} $") for x in etat["positions"]] + (
        [] if etat["positions"] else ["- aucune"])
    lignes += ["", f"DÉCISIONS DE LA PÉRIODE ({len(journal)}) :"]
    for j in journal:
        detail = f" — Opus {j['opus']:.2f} : {(j.get('critique') or '')[:160]}" if j.get("opus") is not None else ""
        cible = f"{j.get('sens', '')} {court(j.get('symbole') or '')}" if j["issue"] != "attendre" else \
            "parmi " + ", ".join(j.get("candidats") or [])
        lignes.append(f"- {heure_(j['t'])} desk {j['desk']} · {j['issue'].upper()} {cible} : {(j.get('raison') or '')[:220]}{detail}"
                      + (f" ({j['motif']})" if j.get("motif") else ""))
    if not journal:
        lignes.append("- aucune")
    lignes += ["", f"OPÉRATIONS REFUSÉES SUIVIES EN FANTÔME, CLOSES SUR LA PÉRIODE ({len(ombres)}) :"] + [
        _esp(f"- {court(o['symbole'])} {o['sens']} ({o['pourquoi']}) : {o['motif']}, aurait fait {o['gain']:+,.2f} $")
        for o in ombres] + ([] if ombres else ["- aucune"])
    lignes += ["", "SOURCES COMPLÉMENTAIRES (foule, acheteurs, intérêt ouvert, peur & avidité) : "
               + sources.notes_texte(etat.get("sources_notes") or {}), sources.pretest_texte(etat.get("sources_pretest"))]
    rg_txt = _regime_texte(etat)
    if rg_txt:
        lignes += ["", rg_txt]
        hist = [h for h in (etat.get("regime") or {}).get("historique") or [] if h["t"] > depuis]
        lignes += [f"- changement {heure_(h['t'])} : {'crypto' if h['classe'] == 'crypto' else 'Bourse'} {h['de']} → {h['vers']}"
                   for h in hist]
    lignes += ["", f"FIABILITÉ GLOBALE : {_fiabilite(etat)}",
               f"POIDS DES SIGNAUX : cryptos — {_poids_texte('crypto', etat)} ; actions — {_poids_texte('action', etat)}",
               "", "RÉGLAGES MODIFIABLES (valeur actuelle → bornes) :"]
    lignes += [f"- {k} = {r[k]} → entre {a} et {b}" for k, (a, b) in PARAMS_IA.items()]
    nb = len([p for p in etat.get("propositions") or [] if p["t"] > etat.get("derniere_revue", 0)])
    lignes += [f"RYTHME DES CHANGEMENTS : vos propositions ne sont PLUS appliquées le soir même. La revue mensuelle "
               f"(prochaine le {time.strftime('%d/%m', time.gmtime(etat.get('derniere_revue', time.time()) + REVUE_JOURS * 86400))}) "
               f"n'applique que ce qui a été proposé au moins {REVUE_MIN} fois dans le mois, toujours dans le même sens "
               f"({nb} proposition(s) en attente). Ne proposez donc que ce qui reste vrai d'un soir à l'autre."]
    lignes += [f"ALLOCATION DU CAPITAL : tendance_part {r.get('tendance_part', 0)} (desk tendance cryptos, sans IA), "
               f"momentum_part {r.get('momentum_part', 0)} (desk momentum actions, sans IA), le reste à vos deux desks. "
               f"Chaque part bouge d'au plus 0,1 par bilan, total des deux ≤ {PARTS_TOTAL_MAX}."]
    ap = etat["appels"]
    role, pourquoi = _role_ia(etat)
    lignes += [f"RÔLE DES IA : {role} ({pourquoi})" + (f". Allègements : {_surcouche_texte(etat)}" if role == "surcouche" else "")]
    lignes += [f"BUDGET IA : {ap['cout']:.2f} $ dépensés aujourd'hui sur {r.get('budget_jour', 3.0):.2f} $/jour "
               f"({ap['n']} décisions de Fable ; Haiku a trié {ap.get('tri', 0)} fois et écarté {ap.get('tri_non', 0)} "
               "candidats sans déranger Fable)."]
    lignes += [f"Autres réglages (non modifiables par vous) : appels_max_jour {r['appels_max_jour']}, recul_max {r['recul_max']}, "
               f"budget_jour {r.get('budget_jour', 3.0)}, stop_suiveur {r['stop_suiveur']}."]
    if etat.get("consignes"):
        lignes += ["", "CONSIGNES EN VIGUEUR :"] + [f"- {c}" for c in etat["consignes"]]
    if bilans:
        lignes += ["", "BILANS PRÉCÉDENTS ET EFFET DE LEURS CHANGEMENTS :"]
        for b in bilans[-3:]:
            apres = [f for f in etat["fills"] if f["ferme_le"] > b["t"]]
            ch = "; ".join(f"{c['parametre']} {c['avant']} → {c['apres']}" for c in b.get("changements", [])
                           if c.get("statut") == "appliqué" and not c.get("annule")) or "aucun changement"
            lignes.append(_esp(f"- {time.strftime('%d/%m', time.gmtime(b['t']))} : {b['synthese']['resume'][:400]} "
                               f"[changements : {ch} ; depuis : {len(apres)} opérations, "
                               f"{sum(f['gain'] for f in apres):+,.2f} $ ; à surveiller : {b['synthese']['a_surveiller'][:200]}]"))
    banc = _banc_texte()
    if banc:
        lignes += ["", banc]
    stats = {"operations": len(fills), "gain": round(sum(f["gain"] for f in fills), 2), "decisions": len(journal),
             "ordres": sum(j["issue"] == "ordre" for j in journal), "attentes": sum(j["issue"] == "attendre" for j in journal),
             "refus": sum(j["issue"] in ("refus", "mise trop petite") for j in journal), "fantomes": len(ombres),
             "fantomes_gain": round(sum(o["gain"] for o in ombres), 2)}
    stats["face"] = _ecart(etat, _resultats_desks(etat), depuis)
    return "\n".join(lignes), stats


def _appliquer(r, changements, avis):
    """Garde-fous : seulement les réglages de PARAMS_IA, approuvés par Opus, bornés, au plus ±30 % par bilan."""
    accords = {a["parametre"] for a in avis if a["position"] in ("pour", "autre valeur")}
    sortie, faits = [], set()
    for c in changements:
        k = c["parametre"]
        if k not in PARAMS_IA or k in faits:
            continue
        a, b = PARAMS_IA[k]
        avant = r[k]
        entier = isinstance(REGLAGES[k], int)
        if k in ("levier_max", "positions_max"):
            bas, haut = avant - 1, avant + 1
        elif k in PARTS:
            autres = sum(r.get(p, 0) for p in PARTS if p != k)
            total_max = 0.9 if _role_ia(charger())[0] == "surcouche" else PARTS_TOTAL_MAX
            bas, haut = avant - 0.1, min(avant + 0.1, total_max - autres)
        else:
            bas, haut = avant * (1 - PAS_MAX), avant * (1 + PAS_MAX)
        bas, haut = max(min(a, avant), bas), min(max(b, avant), haut)   # hors bornes : on peut y revenir pas à pas
        try:
            voulu = float(c["valeur"])
        except (TypeError, ValueError):
            continue
        ligne = {"parametre": k, "avant": avant, "voulu": voulu, "raison": c.get("raison", "")}
        if bas > haut:
            sortie.append(ligne | {"apres": avant, "statut": "hors limites"})
            continue
        apres = _borne(voulu, bas, haut)
        apres = int(round(apres)) if entier else round(apres, 4)
        if apres == avant:
            continue
        faits.add(k)
        if k not in accords:
            statut = "refusé par Opus"
        elif not r.get("conseil_modifie", True):
            statut = "proposé (modifications désactivées)"
        elif sum(x["statut"] == "appliqué" for x in sortie) >= CHANGEMENTS_MAX:
            statut = "au-delà de 3 changements"
        else:
            statut = "appliqué"
            r[k] = apres
        sortie.append(ligne | {"apres": apres, "statut": statut, "limite": apres != voulu})
    return sortie


def revue_mensuelle(force=False):
    """Tous les 30 jours : n'applique que les changements proposés au moins REVUE_MIN fois par les bilans du mois,
    tous dans le même sens (valeur : la médiane des propositions, toujours bornée à ±30 % et 3 changements)."""
    with _verrou:
        etat = charger()
        debut = etat.get("derniere_revue", 0)
        props = [p for p in etat.get("propositions") or [] if p["t"] > debut]
        r = etat["reglages"]
        par = {}
        for p in props:
            par.setdefault(p["parametre"], []).append(p)
        retenus, ecartes = [], []
        for k, lst in par.items():
            sens = {1 if p["apres"] > p["avant"] else -1 for p in lst}
            if len(lst) >= REVUE_MIN and len(sens) == 1:
                retenus.append({"parametre": k, "valeur": statistics.median(p["apres"] for p in lst),
                                "raison": f"proposé {len(lst)} fois ce mois-ci : " + lst[-1]["raison"]})
            else:
                ecartes.append(f"{k} ({len(lst)} proposition(s){', sens contraires' if len(sens) > 1 else ''})")
        changements = _appliquer(r, retenus, [{"parametre": c["parametre"], "position": "pour"} for c in retenus])
        etat.setdefault("revues", []).append({"t": time.time(), "depuis": debut, "propositions": len(props),
                                              "changements": changements, "ecartes": ecartes})
        del etat["revues"][:-24]
        etat["derniere_revue"] = time.time()
        faits = [f"{c['parametre']} {c['avant']} → {c['apres']}" for c in changements if c["statut"] == "appliqué"]
        _tracer("conseil", "revue mensuelle des réglages : " + (", ".join(faits) if faits else "aucun changement")
                + (f" ; écartés (pas assez constants) : {', '.join(ecartes)}" if ecartes else ""))
        _sauver()
        return {"ok": True, "changements": changements, "ecartes": ecartes}


def faire_bilan(force=False):
    """Le bilan du soir (ou à la demande). ≈ 3 appels : Fable, Opus, Fable."""
    with _verrou:
        if _analyse["bilan"]:
            return {"ok": False, "message": "Un bilan est déjà en cours."}
        _analyse["bilan"] = True
    _fil.desk, _fil.cout = None, 0.0
    debut = time.time()
    try:
        with _verrou:
            etat = charger()
            etat["bilan_jour"] = time.strftime("%Y-%m-%d", time.gmtime())
            dossier, stats = _dossier_bilan(etat)
            if not force and not stats["decisions"] and not stats["operations"]:
                _sauver()
                return {"ok": True, "message": "Rien à analyser aujourd'hui."}
            _tracer("conseil", "bilan du jour : Fable fait son auto-analyse…")
            _sauver()
        auto, _ = _appeler(DECIDEUR, CONSIGNE_BILAN_FABLE, dossier, SCHEMA_AUTO, "medium")
        _tracer("conseil", "bilan du jour : Opus critique et fait la sienne…", remplacer=True)
        texte_auto = (f"AUTO-ANALYSE DE FABLE :\n{auto['analyse']}\nPoints positifs : " + " | ".join(auto["positifs"])
                      + "\nErreurs : " + " | ".join(auto["erreurs"]) + "\nPropositions : "
                      + ("; ".join(f"{x['parametre']} → {x['valeur']} ({x['raison']})" for x in auto["propositions"]) or "aucune"))
        critique, _ = _appeler(VERIFICATEUR, CONSIGNE_BILAN_OPUS, dossier + "\n\n" + texte_auto, SCHEMA_CRITIQUE, "medium")
        _tracer("conseil", "bilan du jour : Fable conclut…", remplacer=True)
        texte_opus = (f"RÉPONSE D'OPUS :\n{critique['reponse']}\nSon auto-critique — positifs : " + " | ".join(critique["positifs"])
                      + " ; erreurs : " + " | ".join(critique["erreurs"]) + "\nSes avis : "
                      + ("; ".join(f"{x['parametre']} : {x['position']} ({x['valeur']}) — {x['raison']}" for x in critique["avis"]) or "aucun"))
        synthese, _ = _appeler(DECIDEUR, CONSIGNE_BILAN_SYNTHESE, dossier + "\n\n" + texte_auto + "\n\n" + texte_opus,
                               SCHEMA_SYNTHESE, "medium")
        with _verrou:
            etat = charger()
            essai = dict(etat["reglages"])                     # on calcule ce qui serait appliqué… sans l'appliquer
            changements = _appliquer(essai, synthese["changements"], critique["avis"])
            for c in changements:
                if c["statut"] == "appliqué":
                    c["statut"] = "proposé (revue mensuelle)"
                    etat.setdefault("propositions", []).append({"t": time.time(), "parametre": c["parametre"],
                                                                "avant": c["avant"], "apres": c["apres"],
                                                                "raison": c.get("raison", "")})
            del etat.setdefault("propositions", [])[:-200]
            etat["consignes"] = [c.strip()[:240] for c in synthese["consignes"] if c.strip()][:CONSIGNES_MAX]
            bilan = {"t": time.time(), "valeur": round(valeur(etat), 2), "stats": stats, "duree": round(time.time() - debut),
                     "cout": round(_fil.cout, 3), "auto": auto, "critique": critique, "synthese": synthese,
                     "changements": changements, "consignes": list(etat["consignes"])}
            etat.setdefault("bilans", []).append(bilan)
            del etat["bilans"][:-60]
            faits = [f"{c['parametre']} {c['avant']} → {c['apres']}" for c in changements if c["statut"] == "appliqué"]
            _tracer("conseil", "bilan du jour fait : " + (("réglages changés — " + ", ".join(faits)) if faits else
                                                         "aucun réglage changé") + f" ; {len(etat['consignes'])} consigne(s)",
                    remplacer=True)
            _sauver()
        return {"ok": True, "bilan": bilan}
    except Exception as e:
        if _erreur_credit(e):
            _signaler_credit(e)
            with _verrou:
                charger()["bilan_jour"] = ""           # le bilan sera refait quand le crédit sera rechargé
        _tracer("conseil", f"bilan impossible : {e}", remplacer=True)
        with _verrou:
            _sauver()
        return {"ok": False, "message": str(e)}
    finally:
        _analyse["bilan"] = False


def lancer_bilan():
    if _analyse["bilan"]:
        return False
    threading.Thread(target=faire_bilan, kwargs={"force": True}, daemon=True).start()
    return True


RAPPORT_JOUR = 0            # lundi (UTC)
NOMS_FAMILLES = {"ia": "Desks IA (Fable + Opus)", "tendance": "Desk tendance", "momentum": "Desk momentum", "moi": "Tes positions",
                 "tresorerie": "Trésorerie (intérêts)"}


def faire_rapport(force=False):
    """Le rapport de la semaine : résultat et risque de chaque desk, coût des IA, sources, décisions. Sans IA."""
    with _verrou:
        etat = charger()
        _jour(etat)
        maintenant = time.time()
        debut = maintenant - 7 * 86400
        res = _resultats_desks(etat)
        avant = _valeur_desks_a(etat, debut)
        parts = _parts(etat["reglages"])
        capital = etat["reglages"]["capital_depart"]
        pts = [p for p in etat["courbe_desks"] if p[0] >= max(debut, etat.get("courbe_desks_debut", 0))]
        desks = {}
        for i, k in enumerate(FAMILLES):
            gain = round(res[k] - avant[k], 2) if avant else None
            serie = [p[i + 1] if len(p) > i + 1 else 0.0 for p in pts] + [res[k]]
            sommet, recul = serie[0], 0.0
            for x in serie:
                sommet = max(sommet, x)
                recul = min(recul, x - sommet)
            fills = [x for x in etat["fills"] if x["ferme_le"] >= debut and _famille(x) == k]
            confie = capital * parts.get(k, 0) if k in parts else None
            desks[k] = {"nom": NOMS_FAMILLES[k], "gain": gain, "pour100": round(gain / confie * 100, 2) if gain is not None and confie else None,
                        "recul": round(recul, 2), "operations": len(fills), "gagnees": sum(x["gain"] > 0 for x in fills),
                        "ouvertes": sum(_famille(p) == k for p in etat["positions"])}
        jours = [(j, c) for j, c in (etat.get("couts_jours") or {}).items()
                 if j >= time.strftime("%Y-%m-%d", time.gmtime(debut))]
        jours.append((etat["appels"]["jour"], etat["appels"]))
        cout = {"total": round(sum(c.get("cout", 0) for _, c in jours), 2), "decisions": sum(c.get("n", 0) for _, c in jours),
                "tri": sum(c.get("tri", 0) for _, c in jours), "tri_non": sum(c.get("tri_non", 0) for _, c in jours),
                "jours": len(jours), "budget_jour": etat["reglages"].get("budget_jour", 1.0)}
        try:
            from neo.trading import previsions
            cout["previsions"] = round(sum(x.get("cout", 0) for x in previsions.charger().get("series", [])
                                           if x.get("t", 0) >= debut), 2)
        except Exception:
            cout["previsions"] = None
        journal = [j for j in etat.get("journal") or [] if j["t"] >= debut]
        issues = {}
        for j in journal:
            issues[j["issue"]] = issues.get(j["issue"], 0) + 1
        fills = sorted([x for x in etat["fills"] if x["ferme_le"] >= debut], key=lambda x: x["gain"])
        v = valeur(etat)
        courbe = [p for p in etat["courbe"] if p[0] >= debut]
        rapport = {
            "t": maintenant, "debut": debut, "valeur": round(v, 2),
            "valeur_debut": courbe[0][1] if courbe else None,
            "desks": desks, "cout": cout, "decisions": issues,
            "meilleures": [{k: x.get(k) for k in ("symbole", "sens", "gain", "motif")} | {"famille": _famille(x)} for x in fills[::-1][:3] if x["gain"] > 0],
            "pires": [{k: x.get(k) for k in ("symbole", "sens", "gain", "motif")} | {"famille": _famille(x)} for x in fills[:3] if x["gain"] < 0],
            "allocation": [c for b in etat.get("bilans") or [] if b["t"] >= debut for c in b.get("changements", [])
                           if c["parametre"] in PARTS and c.get("statut") == "appliqué"],
            "parts": {k: round(x, 3) for k, x in parts.items()},
            "sources": {k: x["verdict"] for k, x in ((etat.get("sources_pretest") or {}).get("resultats") or {}).items()},
            "manques": etat.get("manques") or {}, "consignes": len(etat.get("consignes") or []),
            "references": (etat.get("references") or {}).get("semaine"),
        }
        tri = sorted([(k, x) for k, x in desks.items() if x["pour100"] is not None and parts.get(k)], key=lambda x: -x[1]["pour100"])
        rapport["meilleur"] = tri[0][0] if tri and tri[0][1]["pour100"] != (tri[-1][1]["pour100"] if len(tri) > 1 else None) else None
        etat.setdefault("rapports", []).append(rapport)
        del etat["rapports"][:-12]
        etat["rapport_semaine"] = time.strftime("%G-%V", time.gmtime())
        _tracer("conseil", _esp(f"rapport de la semaine : compte {v:,.0f} $"
                                + (f" ({v - rapport['valeur_debut']:+,.0f} $)" if rapport["valeur_debut"] else "")
                                + f", coût des IA {cout['total']:.2f} $"))
        _sauver()
        return rapport


def _rapport_du(etat):
    g = time.gmtime()
    return (g.tm_wday == RAPPORT_JOUR and g.tm_hour * 60 + g.tm_min >= 30
            and etat.get("rapport_semaine") != time.strftime("%G-%V", g))


def conseil():
    with _verrou:
        etat = charger()
        return {"bilans": (etat.get("bilans") or [])[-20:][::-1], "consignes": etat.get("consignes") or [],
                "rapports": (etat.get("rapports") or [])[-6:][::-1],
                "en_cours": _analyse["bilan"], "params": {k: list(v) for k, v in PARAMS_IA.items()},
                "heure": list(HEURE_BILAN), "reglages": {k: etat["reglages"].get(k) for k in ("conseil_actif", "conseil_modifie")}}


def annuler_changement(t, i):
    """L'utilisateur défait un changement du conseil : l'ancienne valeur revient."""
    with _verrou:
        etat = charger()
        b = next((x for x in etat.get("bilans") or [] if abs(x["t"] - float(t)) < 1e-3), None)
        if not b or not (0 <= int(i) < len(b["changements"])):
            return False
        c = b["changements"][int(i)]
        if c["statut"] != "appliqué" or c.get("annule"):
            return False
        etat["reglages"][c["parametre"]] = c["avant"]
        c["annule"] = True
        _tracer("conseil", f"changement annulé à la main : {c['parametre']} revient à {c['avant']}")
        _sauver()
        return True


def retirer_consigne(i):
    with _verrou:
        etat = charger()
        c = etat.get("consignes") or []
        if not (0 <= int(i) < len(c)):
            return False
        retiree = c.pop(int(i))
        _tracer("conseil", f"consigne retirée à la main : {retiree[:80]}")
        _sauver()
        return True


def _heure_du_bilan():
    t = time.gmtime()
    return (t.tm_hour, t.tm_min) >= HEURE_BILAN


# ---------------------------------------------------------------- pour l'interface ------------------------

_CHAMPS = ("symbole", "classe", "nom", "prix", "var24", "signaux", "details", "p_long", "alpha", "beta", "sens",
           "p_dir", "mc", "t", "mini", "ouvert", "horaire")


def vue():
    with _verrou:
        etat = charger()
        r = etat["reglages"]
        fills = etat["fills"]
        gagnes = sum(f["gain"] > 0 for f in fills)
        v = valeur(etat)
        ouvert = sum(_pnl(p, p.get("prix", p["entree"])) for p in etat["positions"])
        _jour(etat)
        pieces = []
        for sym in CRYPTOS + liste_actions():
            d = etat["pieces"].get(sym, {})
            pieces.append({k: d.get(k) for k in _CHAMPS} | {"symbole": sym, "classe": classe(sym),
                                                            "nom": d.get("nom") or (court(sym) if classe(sym) == "crypto" else extras.nom(sym))})
        for p in pieces:
            if p["classe"] == "action":
                p["ouvert"], p["horaire"] = extras.ouvert(p["symbole"])
        o = etat["ombres_closes"]
        poids = {cl: {k: {"signe": s, "poids": round(w, 3), "ic": etat["calibration"].get(cl, {}).get(k, {}).get("ic"),
                          "appris": etat["apprentissage"].get(cl, {}).get(k, 1.0),
                          "net": (lambda c: c.get("ic") is not None and abs(c["ic"]) >= _seuil_ic(c))(
                              etat["calibration"].get(cl, {}).get(k, {}))}
                      for k, (s, w) in poids_effectifs(cl, etat).items()} for cl in SIGNAUX}
        par_classe = {}
        groupe = lambda x: x.get("classe", "crypto") if _famille(x) == "ia" else _famille(x)
        for cl in ("crypto", "action", "tendance", "momentum", "moi"):
            f = [x for x in fills if groupe(x) == cl]
            par_classe[cl] = {"n": len(f), "gagnes": sum(x["gain"] > 0 for x in f), "total": round(sum(x["gain"] for x in f), 2)}
        return {"reglages": r, "modeles": {"decideur": {"id": DECIDEUR, "nom": config.MODELES[DECIDEUR]["nom"],
                                                        "prix": config.MODELES[DECIDEUR]["prix"]},
                                           "verificateur": {"id": VERIFICATEUR, "nom": config.MODELES[VERIFICATEUR]["nom"],
                                                            "prix": config.MODELES[VERIFICATEUR]["prix"]}},
                "compte": {"valeur": round(v, 2), "depart": r["capital_depart"], "cash": round(etat["cash"], 2),
                           "ouvert": round(ouvert, 2), "operations": len(fills), "gagnes": gagnes,
                           "perdus": len(fills) - gagnes, "reussite": round(gagnes / len(fills), 3) if fills else None,
                           "pire_recul": round(etat["pire_recul"], 2), "sommet": round(etat["sommet"], 2),
                           "par_classe": par_classe, "frais_financement": round(sum(x.get("financement", 0) for x in fills), 2)},
                "courbe": etat["courbe"][-1500:], "pieces": pieces, "focus": etat["focus"],
                "positions": etat["positions"], "fills": fills[-40:][::-1], "trace": etat["trace"][-100:],
                "etat_global": etat["etat_global"], "en_cours": _analyse["crypto"] or _analyse["action"],
                "desks": {cl: {"en_cours": _analyse[cl], "balayage": etat.get("balayage", {}).get(cl),
                               "positions": sum(p.get("classe") == cl and _famille(p) == "ia" for p in etat["positions"]),
                               "derniere_decision": (etat["derniere_decision"] or {}).get(cl, 0)} for cl in ("crypto", "action")},
                "derniere_analyse": etat["derniere_analyse"], "derniere_decision": max((etat["derniere_decision"] or {}).values(), default=0),
                "appels": etat["appels"], "budget": {"jour": r.get("budget_jour", 3.0), "permis": _budget_permis(r),
                                                     "reserve": RESERVE_BILAN},
                "momentum": {**(etat.get("momentum") or {}), "garder": MOMENTUM_GARDER, "en_cours": _analyse["momentum"],
                             "journal": (etat.get("reequilibrages_momentum") or [])[-6:][::-1]},
                "alerte_api": etat.get("alerte_api") if (etat.get("alerte_api") or {}).get("t", 0) > time.time() - 6 * 3600 else None,
                "manques": etat.get("manques") or {},
                "references": etat.get("references") or {},
                "regime": {**(etat.get("regime") or {}), "effets": EFFETS_REGIME, "par_regime": _par_regime(etat),
                           "historique": ((etat.get("regime") or {}).get("historique") or [])[-8:][::-1]},
                "courtier": courtier.vue(),
                "garde_fou": {"motif": _garde_fou(etat), "ordres_heure": sum(1 for x in _gf["ordres"] if time.time() - x < 3600),
                              "max": ORDRES_HEURE_MAX, "battement": round(time.time() - _gf["battement"]) if _gf["battement"] else None,
                              "sauvegarde": etat.get("sauvegarde_jour")},
                "certitude": certitudes(etat),
                "vol_compte": etat.get("vol_compte"),
                "euros": _euros(etat),
                "tresorerie": {"gain": round(etat["cumul"]["tresorerie"]["gain"], 2),
                               "taux": (etat.get("taux_monetaire") or {}).get("taux")},
                "pret_reel": pret_pour_le_reel(etat),
                "frein": {**(etat.get("frein") or {"niveau": 0}), "seuils": [FREIN_1, FREIN_2]},
                "revue": {"derniere": etat.get("derniere_revue"), "jours": REVUE_JOURS, "min": REVUE_MIN,
                          "en_attente": [p for p in etat.get("propositions") or [] if p["t"] > etat.get("derniere_revue", 0)][-12:],
                          "dernieres": (etat.get("revues") or [])[-3:][::-1]},
                "role_ia": (lambda x: {"mode": x[0], "raison": x[1], "jours": ROLE_JOURS,
                                       "allegements": (etat.get("allegements") or [])[-10:][::-1],
                                       "valeur": round(sum(a.get("valeur") or 0 for a in etat.get("allegements") or []), 2)})(_role_ia(etat)),
                "sources": sources.vue(etat.get("sources_notes") or {}, etat.get("sources_pretest")),
                "signaux": SIGNAUX, "poids": poids, "tirages": NB_TIRAGES,
                "calibration_t": etat["calibration"].get("t", 0), "lecons": etat["lecons"][-12:][::-1],
                "ombres": {"en_cours": len(etat["ombres"]), "n": len(o), "gagnes": sum(x["gain"] > 0 for x in o),
                           "total": round(sum(x["gain"] for x in o), 2), "dernieres": o[-8:][::-1]},
                "bourses": {"newyork": extras.ouvert("AAPL"), "paris": extras.ouvert("MC.PA")},
                "veille": etat.get("veille", {}), "classement": etat.get("classement"),
                "tendance": etat.get("tendance") or {}, "tendance_jours": TENDANCE_JOURS, "macro": etat.get("macro") or {},
                "comparaison": comparaison(etat), "courbe_desks": etat["courbe_desks"][-1500:],
                "conseil": {"en_cours": _analyse["bilan"], "consignes": etat.get("consignes") or [],
                            "dernier": (etat.get("bilans") or [{}])[-1].get("t", 0), "n": len(etat.get("bilans") or [])},
                "brier": ({"n": len(b), "fable": round(sum(x["fable"] for x in b) / len(b), 3),
                           "mc": round(sum(x["mc"] for x in b) / len(b), 3)} if (b := etat.get("brier")) else None)}


def modifier_reglages(d):
    with _verrou:
        r = charger()["reglages"]
        for k, v in d.items():
            if k == "actif":
                r["actif"] = bool(v)
                _tracer("coeur", "desk démarré" if v else "desk en pause")
            elif k in ("stop_suiveur", "actions_actives", "veille_web", "conseil_actif", "conseil_modifie", "tendance_active",
                       "momentum_active", "tri_haiku", "execution_test", "tresorerie", "tendance_ventes"):
                r[k] = bool(v)
                if k == "tendance_active" and not v:
                    threading.Thread(target=_fermer_tendance, daemon=True).start()
                if k == "momentum_active" and not v:
                    threading.Thread(target=_fermer_momentum, daemon=True).start()
            elif k == "role_ia" and v in ("auto", "trader", "surcouche"):
                r[k] = v
                if v != "surcouche":
                    _etat.pop("role_ia", None)            # « auto » repart d'une évaluation neuve
                _tracer("coeur", f"rôle des IA : {v}")
            elif k in ("actions", "etf", "futures"):
                liste = [s.strip().upper() for s in (v.split(",") if isinstance(v, str) else v or [])]
                liste = [s for s in dict.fromkeys(liste) if s and len(s) <= 12 and all(c.isalnum() or c in ".-^=" for c in s)
                         and not marche.est_crypto(s)][:20]
                if k == "futures":
                    liste = [s if s.endswith("=F") else s + "=F" for s in liste]
                r[k] = liste
                _etat["derniere_analyse_actions"] = 0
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
        ancien = charger()
        reglages, calibration, appris = ancien["reglages"], ancien["calibration"], ancien["apprentissage"]
        _etat = _neuf(capital or reglages["capital_depart"])
        _etat["reglages"].update({k: v for k, v in reglages.items() if k != "capital_depart"}, actif=False)
        _etat["calibration"], _etat["apprentissage"] = calibration, appris   # ce qui a été appris est gardé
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


def acheter_moi(d):
    """Une position prise À LA MAIN, verrouillée : les IA la voient mais n'y touchent jamais (pas de durée maximale,
    pas de stop suiveur, pas comptée dans leurs limites). Elle ne se ferme que par TON stop / TON objectif (facultatifs)
    ou par ton clic. Levier 1. Vente à découvert possible sur les cryptos et les futures seulement."""
    sym = str(d.get("symbole") or "").upper().strip()
    sens = "short" if d.get("sens") == "short" else "long"
    try:
        montant = float(d.get("montant") or 0)
        stop = float(d["stop_pct"]) if d.get("stop_pct") not in (None, "") else None
        objectif = float(d["objectif_pct"]) if d.get("objectif_pct") not in (None, "") else None
    except (TypeError, ValueError):
        return {"ok": False, "message": "Montant, stop ou objectif illisible."}
    if sym not in CRYPTOS + liste_actions():
        return {"ok": False, "message": f"{sym or 'Actif'} n'est pas suivi par le desk."}
    cl = classe(sym)
    if sens == "short" and cl == "action" and not sym.endswith("=F"):
        return {"ok": False, "message": "La vente à découvert n'est possible que sur les cryptos et les futures."}
    if cl == "action" and not extras.ouvert(sym)[0]:
        return {"ok": False, "message": "Sa Bourse est fermée : réessaie à l'ouverture."}
    if stop is not None and not 0.5 <= stop <= 90:
        return {"ok": False, "message": "Le stop doit être entre 0,5 et 90 %."}
    if objectif is not None and not 0.5 <= objectif <= 1000:
        return {"ok": False, "message": "L'objectif doit être entre 0,5 et 1000 %."}
    try:
        prix = _prix_cryptos()[sym]["prix"] if cl == "crypto" else _prix_action(sym)
    except Exception as e:
        return {"ok": False, "message": f"Prix introuvable : {e}"}
    with _verrou:
        etat = charger()
        taux_f = _taux_frais(sym, cl)
        if montant < 10 or montant * (1 + taux_f) > etat["cash"]:
            return {"ok": False, "message": f"Montant entre 10 $ et l'argent libre ({etat['cash']:,.0f} $).".replace(",", " ")}
        s = 1 if sens == "long" else -1
        pos = {"id": uuid.uuid4().hex[:8], "symbole": sym, "classe": cl, "nom": court(sym) if cl == "crypto" else extras.nom(sym),
               "manuel": True, "verrou": d.get("verrou", True) is not False, "sens": sens, "levier": 1, "entree": prix, "prix": prix,
               "marge": round(montant, 2), "notionnel": round(montant, 2), "ouvert_le": time.time(),
               "tp": prix * (1 + s * objectif / 100) if objectif else (prix * 1000 if s > 0 else 0.0),
               "sl": prix * (1 - s * stop / 100) if stop else (0.0 if s > 0 else prix * 1000),
               "liquidation": 0.0 if s > 0 else prix * 100, "taux": _financement(sym) if cl == "crypto" else None,
               "frais_taux": taux_f,
               "raison": str(d.get("note") or "").strip()[:300] or "achat à la main", "stop_pct": stop, "objectif_pct": objectif,
               "tendance_fond": _tendance_fond(sym) if cl == "crypto" else None,
               "signaux": dict(etat["pieces"].get(sym, {}).get("signaux") or {}), "p_dir": etat["pieces"].get(sym, {}).get("p_dir"),
               "mc": (etat["pieces"].get(sym, {}).get("mc") or {}).get("p")}
        pos["sl_initial"] = pos["sl"]
        etat["cash"] -= montant * (1 + taux_f)
        etat["positions"].append(pos)
        _tracer("exec", _esp(f"{'🔒' if pos['verrou'] else '🔓'} TOI : {'achat' if s > 0 else 'vente à découvert'} "
                             f"{court(sym)} {montant:,.0f} $ à {prix:.6g} — "
                             + ("verrouillé : les IA n'y touchent pas" if pos["verrou"]
                                else "non verrouillé : les IA peuvent proposer de la fermer")))
        _sauver()
        return {"ok": True, "position": pos}


def regler_moi(ident, d):
    """Changer le stop / l'objectif d'une de TES positions (vide = aucun)."""
    with _verrou:
        pos = next((p for p in charger()["positions"] if p["id"] == ident and p.get("manuel")), None)
        if not pos:
            return {"ok": False, "message": "Position introuvable."}
        s = 1 if pos["sens"] == "long" else -1
        try:
            stop = float(d["stop_pct"]) if d.get("stop_pct") not in (None, "") else None
            objectif = float(d["objectif_pct"]) if d.get("objectif_pct") not in (None, "") else None
        except (TypeError, ValueError):
            return {"ok": False, "message": "Valeur illisible."}
        ref = pos.get("prix", pos["entree"])                    # en % du prix ACTUEL
        if "stop_pct" in d:
            pos["sl"] = ref * (1 - s * stop / 100) if stop else (0.0 if s > 0 else pos["entree"] * 1000)
            pos["stop_pct"] = stop
        if "objectif_pct" in d:
            pos["tp"] = ref * (1 + s * objectif / 100) if objectif else (pos["entree"] * 1000 if s > 0 else 0.0)
            pos["objectif_pct"] = objectif
        if "verrou" in d:
            pos["verrou"] = bool(d["verrou"])
        _sauver()
        return {"ok": True, "position": pos}


def historique_actif(sym):
    """Tout ce qui concerne un actif : positions en cours, opérations closes, fantômes, décisions des IA, desk tendance."""
    with _verrou:
        etat = charger()
        avec_famille = lambda x: {**x, "famille": _famille(x)}
        positions = [avec_famille(p) | {"resultat": round(_pnl(p, p.get("prix", p["entree"])) - _cout_financement(p), 2),
                                        "financement": round(_cout_financement(p), 2)}
                     for p in etat["positions"] if p["symbole"] == sym]
        fills = [avec_famille(f) for f in etat["fills"] if f["symbole"] == sym][::-1]
        ombres = [o for o in etat["ombres_closes"] if o["symbole"] == sym][::-1][:20]
        journal = [{k: j.get(k) for k in ("t", "desk", "issue", "sens", "raison", "opus", "critique", "motif")}
                   for j in etat.get("journal") or [] if j.get("symbole") == sym][::-1][:20]
        reeq = [{"t": r["t"], **x} for r in etat.get("reequilibrages") or [] for x in r["lignes"] if x["symbole"] == sym][::-1][:30]
        par = {}
        for f in fills:
            g = par.setdefault(f["famille"], {"n": 0, "gagnes": 0, "gain": 0.0})
            g["n"] += 1
            g["gagnes"] += f["gain"] > 0
            g["gain"] = round(g["gain"] + f["gain"], 2)
        return {"symbole": sym, "positions": positions, "fills": fills, "ombres": ombres, "journal": journal,
                "reequilibrages": reeq, "par_famille": par, "cash": round(etat["cash"], 2),
                "tendance_fond": _tendance_fond(sym), "frais": _taux_frais(sym, classe(sym)),
                "vente_possible": classe(sym) == "crypto" or sym.endswith("=F"),
                "ouvert": extras.ouvert(sym)[0] if classe(sym) == "action" else True}


def lancer_analyse(force=True):
    """Le bouton « Décider » : les deux desks font un tour tout de suite (les actions seulement si une Bourse est ouverte)."""
    lances = False
    for cl in ("crypto", "action"):
        if _analyse[cl] or (cl == "action" and not liste_actions()):
            continue
        threading.Thread(target=decider, kwargs={"force": force and (cl == "crypto" or _bourse_ouverte()), "cl": cl},
                         daemon=True).start()
        lances = True
    return lances


def _bourse_ouverte():
    return any(extras.ouvert(s)[0] for s in liste_actions())


def resume_texte():
    """Pour l'outil vocal de Néo."""
    v = vue()
    c = v["compte"]
    pos = "; ".join(f"{p.get('nom') or court(p['symbole'])} {p['sens']} {p['levier']}x ({_pnl(p, p.get('prix', p['entree'])):+.0f} $)"
                    for p in v["positions"]) or "aucune position ouverte"
    return _esp(f"Desk IA (Fable 5.2 décide, Opus 5.5 vérifie, argent fictif) : {c['valeur']:,.2f} $ pour un départ de "
                f"{c['depart']:,.0f} $, {c['operations']} opérations closes dont {c['gagnes']} gagnantes ; {pos}. "
                f"Desk {'en marche' if v['reglages']['actif'] else 'en pause'}.")


def boucle():
    """Fil de fond : prix et positions toutes les 15 s ; signaux recalculés chaque minute quand le desk tourne
    (gratuit) ; les IA ne sont appelées que pour une nouvelle occasion (5 min après la dernière décision au plus tôt)
    ou toutes les « pause_min » minutes si des candidats restent nets ; calibration une fois par jour."""
    dernier_scan = {"crypto": 0, "action": 0}
    dernier_actions = 0
    tendance_fond_lance = False
    while True:
        _gf["battement"] = time.time()
        try:
            (config.DOSSIER_DATA / "battement").write_text(str(int(time.time())), encoding="utf-8")   # chien de garde
        except OSError:
            pass
        try:
            avec_actions = time.time() - dernier_actions > 60
            if avec_actions:
                dernier_actions = time.time()
            try:
                suivre_positions(avec_actions)
                if _gf["panne_depuis"]:
                    _tracer("coeur", f"données de marché revenues après {(time.time() - _gf['panne_depuis']) / 60:.0f} min")
                _gf["panne_depuis"] = None
            except Exception as e:
                _gf["panne_depuis"] = _gf["panne_depuis"] or time.time()
                _gf["panne_texte"] = str(e)[:200]
                raise
            etat = charger()
            if (etat.get("sauvegarde_jour") != time.strftime("%Y-%m-%d", time.gmtime())):
                _sauvegarder_jour(etat)
            r = etat["reglages"]
            if time.time() - etat["calibration"].get("t", 0) > 86400 and not _analyse["calibration"]:
                threading.Thread(target=calibrer, daemon=True).start()
            if time.time() - (etat.get("macro") or {}).get("t", 0) > MACRO_TOUTES and not _analyse["macro"]:
                threading.Thread(target=maj_macro, daemon=True).start()            # tableau macro, toutes les 5 min
            if (r.get("tendance_active", True) and r.get("tendance_part", 0) > 0 and not _analyse["tendance"]
                    and etat.get("tendance", {}).get("jour") != time.strftime("%Y-%m-%d", time.gmtime())
                    and time.gmtime().tm_hour * 60 + time.gmtime().tm_min >= 5 and etat["pieces"].get("BTCUSDT", {}).get("prix")):
                threading.Thread(target=reequilibrer_tendance, daemon=True).start()   # une fois par jour, après 00 h 05 UTC
            elif (not (r.get("tendance_active", True) and r.get("tendance_part", 0) > 0) and not _analyse["tendance"]
                  and time.time() - (etat.get("tendance") or {}).get("t", 0) > 86400):
                threading.Thread(target=maj_fond, daemon=True).start()     # desk arrêté : la tendance de fond reste lue
            if not _analyse["pretest"] and time.time() - (etat.get("sources_pretest") or {}).get("t", 0) > sources.PRETEST_TOUS_LES:
                threading.Thread(target=pretester_sources, daemon=True).start()       # chaque semaine
            if any(a.get("valeur") is None and a["fin"] <= time.time() for a in etat.get("allegements") or []):
                with _verrou:
                    _noter_allegements(etat)
                    _sauver()
            if not _analyse["references"] and time.time() - (etat.get("references") or {}).get("t", 0) > 3600:
                threading.Thread(target=maj_references, daemon=True).start()          # chaque heure (gratuit)
            if not _analyse["regime"] and time.time() - (etat.get("regime") or {}).get("t", 0) > 3600:
                threading.Thread(target=maj_regime, daemon=True).start()              # chaque heure (gratuit)
            if time.time() - etat.get("derniere_revue", time.time()) > REVUE_JOURS * 86400 and not _analyse["bilan"]:
                revue_mensuelle()                                                   # tous les 30 jours
            fb = config.DOSSIER_DATA / "banc_desk.json"
            if not _analyse["banc"] and (not fb.exists() or time.time() - fb.stat().st_mtime > 30 * 86400):
                threading.Thread(target=_lancer_banc, daemon=True).start()              # chaque mois (gratuit, sans IA)
            if r.get("execution_test", True) and courtier.du():
                with _verrou:
                    photo = [{"symbole": p["symbole"], "classe": p.get("classe") or classe(p["symbole"]), "sens": p["sens"],
                              "notionnel": p["notionnel"], "entree": p["entree"], "prix": p.get("prix")}
                             for p in etat["positions"]]
                threading.Thread(target=courtier.synchroniser, args=(photo,), daemon=True).start()   # toutes les 2 min
            if _rapport_du(etat):
                faire_rapport()                                   # chaque lundi vers 00 h 30 UTC (gratuit)
            if not _analyse["momentum"] and _momentum_du(etat):
                threading.Thread(target=reequilibrer_momentum, daemon=True).start()   # chaque mois, Bourse ouverte
            try:
                from neo.trading import previsions
                previsions.tic()                       # prévisions à plusieurs mois : notation chaque jour, série chaque semaine
            except Exception as e:
                _tracer("previsions", f"prévisions : {e}", remplacer=True)
            if not etat.get("tendance_fond_rempli") and not tendance_fond_lance:
                tendance_fond_lance = True
                threading.Thread(target=completer_tendance_fond, daemon=True).start()
            if (r.get("conseil_actif", True) and _heure_du_bilan() and not _analyse["bilan"]
                    and (etat.get("alerte_api") or {}).get("jusqua", 0) < time.time()
                    and etat.get("bilan_jour") != time.strftime("%Y-%m-%d", time.gmtime())):
                threading.Thread(target=faire_bilan, daemon=True).start()          # le conseil du soir
            for cl in ("crypto", "action"):            # deux desks en parallèle
                if r["actif"] and time.time() - dernier_scan[cl] > 60 and not _analyse[cl] and not _analyse["pause"]:
                    dernier_scan[cl] = time.time()
                    threading.Thread(target=decider, kwargs={"cl": cl}, daemon=True).start()
            if not r["actif"] and time.time() - etat["derniere_analyse"] > 600 and not _occupe():
                threading.Thread(target=_analyser_sans_ia, daemon=True).start()   # l'écran reste vivant, gratuitement
        except Exception as e:
            _tracer("coeur", f"suivi : {e}")
        time.sleep(15)


def _analyser_sans_ia():
    if _occupe():
        return
    _analyse["pause"] = True
    try:
        etat = charger()
        actions_aussi = bool(liste_actions()) and time.time() - etat.get("derniere_analyse_actions", 0) > 1800
        pieces = _analyser_tout(actions_aussi)
        with _verrou:
            if pieces:
                _classer(_etat, _toutes_pieces(_etat))
                for cl in ("crypto", "action"):
                    _etat.setdefault("balayage", {})[cl] = {"t": time.time(), "texte": "desk en pause (pas d'appel aux IA)"}
            _sauver()
    finally:
        _analyse["pause"] = False
