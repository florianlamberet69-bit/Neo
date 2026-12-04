"""La voix de JARVIS : transforme du texte en parole (voix Edge, ou voix Windows en secours)."""
import asyncio
import ctypes
import os
import re
import subprocess
import tempfile

import edge_tts

from jarvis import config


def _nettoyer(texte):
    """Retire ce qui se lit mal à voix haute : adresses web, symboles de mise en forme, puces."""
    texte = re.sub(r"https?://\S+", "", texte)
    texte = re.sub(r"[*_#`>|]", "", texte)
    texte = re.sub(r"^\s*[-•]\s+", "", texte, flags=re.MULTILINE)
    return texte.strip()


def _jouer_mp3(chemin):
    """Joue un fichier MP3 avec le lecteur intégré à Windows, et attend la fin."""
    winmm = ctypes.windll.winmm
    for commande in (f'open "{chemin}" type mpegvideo alias voix_jarvis',
                     "play voix_jarvis wait",
                     "close voix_jarvis"):
        erreur = winmm.mciSendStringW(commande, None, 0, None)
        if erreur:
            winmm.mciSendStringW("close voix_jarvis", None, 0, None)
            raise RuntimeError(f"lecture audio impossible (code {erreur})")


def _parler_edge(texte):
    """Fabrique la voix avec Edge dans un fichier MP3 temporaire, la joue, puis supprime le fichier."""
    fichier = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    fichier.close()
    try:
        asyncio.run(edge_tts.Communicate(texte, config.VOIX_EDGE).save(fichier.name))
        _jouer_mp3(fichier.name)
    finally:
        os.remove(fichier.name)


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
