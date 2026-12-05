"""Fait parler Néo phrase par phrase, pendant que sa réponse s'écrit (au lieu d'attendre la fin)."""
import random
import re

from neo import evenements, voix

# Une fin de phrase : un . ! ou ? suivi d'un espace, ou un retour à la ligne (pas « … » : la phrase continue)
FIN_DE_PHRASE = re.compile(r"(?<=[.!?])\s+|\n+")
TAILLE_GROUPE = 100   # après la 1re phrase, on regroupe les phrases jusqu'à ~100 caractères
# Pour parler encore plus vite : le tout début de la réponse part dès la 1re virgule (pause naturelle à l'oral),
# sans attendre la fin de la 1re phrase. Pas trop court, sinon la voix sonne haché.
PAUSE_NATURELLE = re.compile(r"[,;:]\s+|\s+[—–-]\s+")
DEBUT_MIN = 40
# Le 1er morceau dit fait au moins PREMIER_MIN caractères : « Ça va bien ! » seul, puis « Merci, et toi ? »
# à part, laissait un blanc entre les deux (le temps de fabriquer le 2e morceau). Les phrases courtes du début
# sont donc dites ensemble ; une réponse plus courte que ça part d'un bloc à la fin (elle arrive très vite).
PREMIER_MIN = 40

_actif = False
_tampon = ""                  # le texte reçu qui ne forme pas encore une phrase complète
_recherche_annoncee = False   # "Je regarde ça." n'est dit qu'une fois par réponse
_premiere_dite = False        # la 1re phrase part tout de suite, seule
_groupe = ""                  # les phrases suivantes, en attente d'être assez longues


def activer(oui):
    """Allume ou éteint la parole directe (on l'allume seulement quand Néo doit parler)."""
    global _actif, _tampon, _recherche_annoncee, _premiere_dite, _groupe
    _actif, _tampon, _recherche_annoncee, _premiere_dite, _groupe = oui, "", False, False, ""


def _envoyer_phrase(phrase):
    """Le début part dès qu'il est assez long (pour parler vite), la suite est regroupée."""
    global _premiere_dite, _groupe
    _groupe = f"{_groupe} {phrase}".strip()
    if not _premiere_dite:
        if len(_groupe) >= PREMIER_MIN:
            voix.dire(_groupe)
            _groupe, _premiere_dite = "", True
        return
    if len(_groupe) >= TAILLE_GROUPE:
        voix.dire(_groupe)
        _groupe = ""


def _vider_tampon():
    """Dit tout ce qui attend encore (groupe + tampon, même sans point final), puis vide tout."""
    global _tampon, _groupe
    reste = f"{_groupe} {_tampon}".strip()
    if reste:
        voix.dire(reste)
    _tampon, _groupe = "", ""


def _ecouter_annonces(nom, d):
    global _tampon, _recherche_annoncee
    if not _actif:
        return
    if nom == "texte":
        _tampon += d["morceau"]
        # Tant qu'il y a une phrase complète dans le tampon, on l'envoie
        while (fin := FIN_DE_PHRASE.search(_tampon)):
            phrase, _tampon = _tampon[:fin.start()], _tampon[fin.end():]
            if phrase.strip():
                _envoyer_phrase(phrase.strip())
        if not _premiere_dite:
            # La 1re phrase est longue : on dit déjà son début, jusqu'à la 1re virgule
            pause = next((p for p in PAUSE_NATURELLE.finditer(_tampon) if len(_groupe) + p.start() >= DEBUT_MIN),
                         None)
            if pause:
                debut, _tampon = _tampon[:pause.start() + 1].strip(), _tampon[pause.end():]
                _envoyer_phrase(debut)
    elif nom == "recherche_debut":
        _vider_tampon()          # d'abord finir ce qui était en cours...
        if not _recherche_annoncee:
            voix.dire(random.choice(voix.BOUCHE_TROUS_RECHERCHE), sous_titre=False)
            _recherche_annoncee = True
    elif nom == "fin_reponse":
        _vider_tampon()          # le dernier morceau de la réponse


evenements.abonner(_ecouter_annonces)
