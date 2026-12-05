"""La transcription par Deepgram (modèle Nova-3, en français) : plus précise que le service gratuit de Google.

Il faut une clé dans le fichier .env : DEEPGRAM_API_KEY=... (créée sur deepgram.com).
Ton vocabulaire (Néo, Ange, Earine...) lui est donné à chaque phrase : il les reconnaît bien mieux.
Si Deepgram ne répond pas (pas de clé, pas de réseau, crédit épuisé), Néo repasse tout seul sur Google.
"""
import io
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

from neo import config, journal_vocal, vocabulaire

ADRESSE = "https://api.deepgram.com/v1/listen"
MOTS_CLES_FIXES = ["Néo"]          # toujours donnés à Deepgram
MOTS_CLES_MAX = 50                 # Deepgram conseille 20 à 50 mots-clés au maximum

_panne_jusqua = 0.0                # après une erreur, on laisse Deepgram tranquille un moment (Google prend le relais)
_verrou = threading.Lock()


def cle():
    return (os.environ.get("DEEPGRAM_API_KEY") or "").strip()


def actif():
    """True si Néo doit utiliser Deepgram (activé, une clé, et pas en panne récente)."""
    return config.TRANSCRIPTION == "deepgram" and bool(cle()) and time.monotonic() >= _panne_jusqua


def _mots_cles():
    """Les mots à bien reconnaître : son nom et ton vocabulaire appris (sans doublons)."""
    mots = list(MOTS_CLES_FIXES)
    for correction in vocabulaire.charger():
        voulu = correction["voulu"].strip()
        if voulu and voulu.lower() not in {m.lower() for m in mots}:
            mots.append(voulu)
    return mots[:MOTS_CLES_MAX]


def _wav(donnees, taux, largeur):
    """Le son brut du micro, emballé en fichier WAV (en mémoire, rien n'est écrit sur le disque)."""
    tampon = io.BytesIO()
    with wave.open(tampon, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(largeur)
        f.setframerate(taux)
        f.writeframes(donnees)
    return tampon.getvalue()


def _signaler_panne(message):
    global _panne_jusqua
    with _verrou:
        premiere = time.monotonic() >= _panne_jusqua
        _panne_jusqua = time.monotonic() + 60       # on réessaie dans une minute
    if premiere:
        journal_vocal.noter(f"DEEPGRAM indisponible ({message}) : Google prend le relais pendant 1 minute")


def transcrire(donnees, taux, largeur=2):
    """Envoie un morceau de son à Deepgram.
    Renvoie (texte, confiance, autres versions), None si rien n'a été dit, ou lève RuntimeError en cas de panne."""
    parametres = [("model", config.DEEPGRAM_MODELE), ("language", "fr"), ("smart_format", "true"),
                  ("punctuate", "true")]
    parametres += [("keyterm", m) for m in _mots_cles()]
    requete = urllib.request.Request(
        f"{ADRESSE}?{urllib.parse.urlencode(parametres)}", data=_wav(donnees, taux, largeur), method="POST",
        headers={"Authorization": f"Token {cle()}", "Content-Type": "audio/wav"})
    try:
        with urllib.request.urlopen(requete, timeout=10) as reponse:
            resultat = json.loads(reponse.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detail = {401: "clé refusée", 402: "crédit épuisé", 429: "trop de demandes"}.get(e.code, f"erreur {e.code}")
        _signaler_panne(detail)
        raise RuntimeError(detail) from e
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        _signaler_panne(str(e)[:80])
        raise RuntimeError(str(e)) from e
    try:
        versions = resultat["results"]["channels"][0]["alternatives"]
    except (KeyError, IndexError, TypeError):
        return None
    versions = [v for v in versions if isinstance(v, dict) and (v.get("transcript") or "").strip()]
    if not versions:
        return None                                   # silence ou bruit : rien de dit
    meilleure = versions[0]
    autres = [v["transcript"].strip() for v in versions[1:6]]
    return meilleure["transcript"].strip(), meilleure.get("confidence"), autres
