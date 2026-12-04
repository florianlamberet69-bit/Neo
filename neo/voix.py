"""La voix de Néo : transforme du texte en parole (voix Edge, ou voix Windows en secours)."""
import asyncio
import ctypes
import os
import queue
import re
import subprocess
import tempfile
import threading

import edge_tts

from neo import config, evenements


def _nettoyer(texte):
    """Retire ce qui se lit mal à voix haute : adresses web, symboles de mise en forme, puces."""
    texte = re.sub(r"https?://\S+", "", texte)
    texte = re.sub(r"[*_#`>|]", "", texte)
    texte = re.sub(r"^\s*[-•]\s+", "", texte, flags=re.MULTILINE)
    return texte.strip()


def _jouer_mp3(chemin):
    """Joue un fichier MP3 avec le lecteur intégré à Windows, et attend la fin."""
    winmm = ctypes.windll.winmm
    for commande in (f'open "{chemin}" type mpegvideo alias voix_neo',
                     "play voix_neo wait",
                     "close voix_neo"):
        erreur = winmm.mciSendStringW(commande, None, 0, None)
        if erreur:
            winmm.mciSendStringW("close voix_neo", None, 0, None)
            raise RuntimeError(f"lecture audio impossible (code {erreur})")


def _fabriquer_mp3(texte):
    """Fabrique l'audio d'une phrase avec Edge et renvoie le chemin du fichier MP3 temporaire."""
    fichier = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    fichier.close()
    try:
        asyncio.run(edge_tts.Communicate(texte, config.VOIX_EDGE, rate=config.VITESSE_VOIX).save(fichier.name))
    except Exception:
        os.remove(fichier.name)
        raise
    return fichier.name


def _parler_edge(texte):
    """Fabrique la voix avec Edge, la joue, puis supprime le fichier temporaire."""
    chemin = _fabriquer_mp3(texte)
    try:
        _jouer_mp3(chemin)
    finally:
        os.remove(chemin)


def _parler_windows(texte):
    """Fait parler la voix intégrée à Windows (fonctionne sans internet)."""
    script = (
        "[Console]::InputEncoding = [Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SelectVoice('{config.VOIX_SECOURS}'); "
        "$s.Speak([Console]::In.ReadToEnd())"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", script],
                   input=texte, text=True, encoding="utf-8", check=True)


def parler(texte):
    """Dit le texte à voix haute : voix Edge si possible, sinon voix Windows."""
    texte = _nettoyer(texte)
    if not texte:
        return
    try:
        _parler_edge(texte)
    except Exception as erreur:
        print(f"   (voix Edge indisponible : {erreur} → voix Windows)")
        try:
            _parler_windows(texte)
        except Exception as erreur_secours:
            print(f"   (voix Windows indisponible aussi : {erreur_secours})")


# --- Parole "à la chaîne" : une phrase est fabriquée pendant que la précédente est jouée ---

_a_fabriquer = queue.Queue()     # phrases en attente : texte → audio
_a_jouer = queue.Queue()         # audios prêts, dans l'ordre
_demarrage = threading.Lock()
_demarre = False


def _fabricant():
    """Ouvrier n°1 : transforme chaque phrase en audio, sans attendre que la précédente soit jouée."""
    while True:
        texte, sous_titre = _a_fabriquer.get()
        try:
            try:
                chemin = _fabriquer_mp3(texte)
            except Exception as erreur:
                print(f"   (voix Edge indisponible : {erreur} → voix Windows)")
                chemin = None                     # le lecteur utilisera la voix Windows
            _a_jouer.put((chemin, texte, sous_titre))
        finally:
            _a_fabriquer.task_done()


def _lecteur():
    """Ouvrier n°2 : joue les audios prêts, dans l'ordre, et annonce le sous-titre."""
    while True:
        chemin, texte, sous_titre = _a_jouer.get()
        try:
            evenements.emettre("etat", etat="parole")
            if sous_titre:
                evenements.emettre("parole_phrase", texte=texte)
            if chemin:
                try:
                    _jouer_mp3(chemin)
                finally:
                    os.remove(chemin)
            else:
                _parler_windows(texte)
        except Exception as erreur:
            print(f"   (lecture impossible : {erreur})")
        finally:
            _a_jouer.task_done()


def dire(phrase, sous_titre=True):
    """Ajoute une phrase à la chaîne. sous_titre=False : dite mais pas affichée (ex. "Je regarde ça.")."""
    global _demarre
    phrase = _nettoyer(phrase)
    if not phrase:
        return
    with _demarrage:
        if not _demarre:
            threading.Thread(target=_fabricant, daemon=True).start()
            threading.Thread(target=_lecteur, daemon=True).start()
            _demarre = True
    _a_fabriquer.put((phrase, sous_titre))


def attendre_fin():
    """Attend que toutes les phrases aient été fabriquées ET jouées."""
    _a_fabriquer.join()
    _a_jouer.join()
