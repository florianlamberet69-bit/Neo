"""Le chronomètre de latence : combien de temps entre la fin de ta phrase et le moment où Néo te répond.

Il écoute la radio interne (evenements) : rien à brancher ailleurs. Pour chaque demande vocale, il note
  - transcription : de ton dernier son jusqu'au texte prêt (le silence d'attente de fin de phrase compris) ;
  - réflexion     : jusqu'au premier mot de la réponse de Claude ;
  - attente       : jusqu'au premier son (un éventuel « Hmm, voyons… » compris) ;
  - total         : jusqu'au premier son de la vraie réponse — ce que tu ressens.
Chaque mesure est annoncée (événement « latence », affichée sous l'avatar) et gardée dans data/latences.json
(les 200 dernières) pour en tirer des moyennes.
"""
import statistics
import threading
import time
from datetime import datetime

from neo import config, evenements, memoire, oreille

FICHIER = config.DOSSIER_DATA / "latences.json"
GARDER = 200
_verrou = threading.Lock()
_tour = None            # la mesure en cours : {"debut", "vocal", "transcrit", "premier_mot", "premier_son", "phrase"}


def _secondes(a, b):
    return round(b - a, 2) if a is not None and b is not None else None


def _commencer(vocal):
    global _tour
    maintenant = time.monotonic()
    debut, transcrit = maintenant, None
    if vocal and oreille.fin_voix is not None and maintenant - oreille.fin_voix < 30:
        debut, transcrit = oreille.fin_voix, oreille.transcrit_a
    _tour = {"debut": debut, "vocal": bool(vocal), "transcrit": transcrit,
             "premier_mot": None, "premier_son": None, "phrase": False}


def _terminer(fin):
    global _tour
    t, _tour = _tour, None
    mesure = {
        "quand": datetime.now().isoformat(timespec="seconds"),
        "vocal": t["vocal"],
        "transcription": _secondes(t["debut"], t["transcrit"]),
        "reflexion": _secondes(t["debut"], t["premier_mot"]),
        "attente": _secondes(t["debut"], t["premier_son"]),
        "total": _secondes(t["debut"], fin),
    }
    with _verrou:
        liste = memoire._lire(FICHIER)
        liste = liste if isinstance(liste, list) else []
        liste.append(mesure)
        memoire._ecrire(FICHIER, liste[-GARDER:])
    evenements.emettre("latence", **mesure, moyenne=resume().get("mediane"))
    if mesure["vocal"]:
        try:
            from neo import journal_vocal
            journal_vocal.noter("TEMPS : " + ", ".join(f"{k} {mesure[k]} s" for k in
                                                       ("transcription", "reflexion", "attente", "total")
                                                       if mesure[k] is not None))
        except Exception:
            pass


def _ecouter(nom, d):
    global _tour
    if nom == "message_utilisateur":
        _commencer(d.get("vocal"))
        return
    t = _tour
    if t is None:
        return
    maintenant = time.monotonic()
    if nom == "texte" and t["premier_mot"] is None:
        t["premier_mot"] = maintenant
        if not t["vocal"]:
            _terminer(maintenant)                 # à l'écrit, la réponse commence au premier mot
    elif nom == "parole_phrase":
        t["phrase"] = True                         # la vraie réponse va être dite (pas un mot d'attente)
    elif nom == "voix_lecture":
        if t["premier_son"] is None:
            t["premier_son"] = maintenant
        if t["phrase"]:
            _terminer(maintenant)
    elif nom in ("interruption", "pas_pour_moi", "suite_phrase", "conversation_effacee"):
        _tour = None                               # mesure faussée : on l'oublie


evenements.abonner(_ecouter)


def resume(nombre=50):
    """Les chiffres des dernières réponses vocales : médiane, meilleure, pire, et le détail moyen."""
    liste = memoire._lire(FICHIER)
    liste = [m for m in (liste if isinstance(liste, list) else []) if m.get("vocal") and m.get("total")][-nombre:]
    if not liste:
        return {"nombre": 0}
    totaux = [m["total"] for m in liste]

    def mediane(cle):
        valeurs = [m[cle] for m in liste if m.get(cle) is not None]
        return round(statistics.median(valeurs), 2) if valeurs else None

    return {"nombre": len(liste), "mediane": round(statistics.median(totaux), 2), "meilleure": min(totaux),
            "pire": max(totaux), "transcription": mediane("transcription"), "reflexion": mediane("reflexion"),
            "attente": mediane("attente"), "derniere": liste[-1]}
