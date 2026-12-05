"""Ta voix en priorité : Néo apprend la force habituelle de ta voix dans le micro.

Chaque fois que tu l'appelles « Néo », il note le volume de ta phrase (c'est forcément toi).
En conversation, sans son nom, une voix nettement plus faible (télé, quelqu'un plus loin dans la pièce)
est ignorée. Dès que tu dis « Néo », il t'écoute toujours.
"""
import collections
import json
import threading

from neo import config

FICHIER = config.DOSSIER_DATA / "profil_voix.json"
EXEMPLES_MIN = 3          # il faut quelques exemples avant de filtrer quoi que ce soit
_verrou = threading.Lock()
_niveaux = collections.deque(maxlen=30)

try:
    _niveaux.extend(int(n) for n in json.loads(FICHIER.read_text(encoding="utf-8")))
except (OSError, ValueError, TypeError):
    pass


def _sauver():
    try:
        FICHIER.parent.mkdir(exist_ok=True)
        FICHIER.write_text(json.dumps(list(_niveaux)), encoding="utf-8")
    except OSError:
        pass


def apprendre(niveau):
    """Une phrase qui est sûrement de toi (tu as dit « Néo ») : on retient son volume."""
    if not niveau:
        return
    with _verrou:
        _niveaux.append(int(niveau))
        _sauver()


def reference():
    """Le volume habituel de ta voix (None tant qu'il n'y a pas assez d'exemples)."""
    with _verrou:
        if len(_niveaux) < EXEMPLES_MIN:
            return None
        tries = sorted(_niveaux)
        return tries[len(tries) // 2]


def trop_lointaine(niveau, indulgent=False):
    """True si cette voix est nettement plus faible que la tienne d'habitude (sans doute pas toi).
    indulgent : Néo vient de te poser une question, on n'écarte que les sons vraiment très faibles."""
    ref = reference()
    if not config.VOIX_PRIORITAIRE or ref is None or not niveau:
        return False
    return niveau < ref * (0.12 if indulgent else config.VOIX_RATIO_MIN)
