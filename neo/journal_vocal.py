"""Le journal d'écoute : ce que Néo entend et décide, pour comprendre (et corriger) les ratés.

Fichier data/journal_vocal.txt (privé, jamais envoyé sur Git). Il est remis à zéro quand il devient gros.
"""
import threading
from datetime import datetime

from neo import config

FICHIER = config.DOSSIER_DATA / "journal_vocal.txt"
TAILLE_MAX = 1_000_000
_verrou = threading.Lock()


def noter(texte):
    ligne = f"{datetime.now().strftime('%d/%m %H:%M:%S.%f')[:-3]}  {texte}\n"
    with _verrou:
        try:
            FICHIER.parent.mkdir(exist_ok=True)
            if FICHIER.exists() and FICHIER.stat().st_size > TAILLE_MAX:
                ancien = FICHIER.with_suffix(".ancien.txt")
                ancien.unlink(missing_ok=True)
                FICHIER.rename(ancien)
            with open(FICHIER, "a", encoding="utf-8") as f:
                f.write(ligne)
        except OSError:
            pass
