"""La voix ElevenLabs : la plus humaine (respirations, vraies intonations). Abonnement, clé dans .env.

Mets ta clé dans le fichier .env : ELEVENLABS_API_KEY=...  (jamais dans le code ni dans la conversation).
Sans clé, ou si ElevenLabs est en panne, Néo reprend la voix Microsoft (Vivienne) tout seul.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from neo import config, journal_vocal, memoire

ADRESSE = "https://api.elevenlabs.io"
_panne_jusqua = 0.0
_verrou = threading.Lock()
_precedent = (0.0, "")            # (moment, texte) : la phrase d'avant, pour garder la même intonation
_abonnement = (0.0, None)         # (moment, réponse) : gardé une minute
_liste = (0.0, None)              # (moment, voix) : gardé dix minutes
_echec_liste = (0.0, "")          # (moment, message) : un échec est gardé une minute (pas de nouvel essai à chaque phrase)
_FORMAT_ID = re.compile(r"^[A-Za-z0-9]{10,40}$")


def cle():
    return (os.environ.get("ELEVENLABS_API_KEY") or "").strip()


def actif():
    return bool(cle()) and time.monotonic() >= _panne_jusqua and not quota_epuise()


RESERVE_QUOTA = 300   # caractères gardés en réserve : en dessous, Néo reprend Vivienne jusqu'au renouvellement


def quota_epuise():
    """True si le quota du mois est (presque) épuisé. Inconnu (pas la permission, panne) → False."""
    a = abonnement()
    return bool(a and a.get("quota")) and a["quota"] - a.get("utilises", 0) < RESERVE_QUOTA


def _en_panne(message):
    global _panne_jusqua
    _panne_jusqua = time.monotonic() + 60
    journal_vocal.noter(f"ELEVENLABS indisponible ({message}) : voix Microsoft pendant 1 minute")


def _permission_manquante(erreur):
    """Le nom lisible de la permission qui manque à ta clé (erreur 401 « missing_permissions »), sinon None."""
    if not isinstance(erreur, urllib.error.HTTPError) or erreur.code != 401:
        return None
    try:
        corps = erreur.read().decode("utf-8", "replace")
    except OSError:
        return None
    noms = {"voices_read": "Voices → Read", "user_read": "User → Read", "text_to_speech": "Text to Speech"}
    return next((lisible for brut, lisible in noms.items() if brut in corps), None)


def _appel(chemin, donnees=None, parametres=None, delai=15):
    adresse = f"{ADRESSE}{chemin}" + (f"?{urllib.parse.urlencode(parametres, doseq=True)}" if parametres else "")
    requete = urllib.request.Request(
        adresse, method="POST" if donnees is not None else "GET",
        data=json.dumps(donnees).encode("utf-8") if donnees is not None else None,
        headers={"xi-api-key": cle(), "Content-Type": "application/json"})
    with urllib.request.urlopen(requete, timeout=delai) as reponse:
        return reponse.read()


# --- Le choix de la voix (parmi celles de ta bibliothèque ElevenLabs) ---

def voix_id():
    """L'identifiant de la voix ElevenLabs choisie (sinon la 1re voix française de ta bibliothèque)."""
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    choisi = reglages.get("eleven_voix") if isinstance(reglages, dict) else None
    if isinstance(choisi, str) and _FORMAT_ID.match(choisi):
        return choisi
    try:
        voix = liste_voix()
    except RuntimeError:
        return None
    return voix[0]["id"] if voix else None


def choisir(identifiant):
    if not isinstance(identifiant, str) or not _FORMAT_ID.match(identifiant):
        return False
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    reglages = reglages if isinstance(reglages, dict) else {}
    reglages["eleven_voix"] = identifiant
    memoire._ecrire(config.FICHIER_REGLAGES, reglages)
    return True


def _francaise(v):
    etiquettes = v.get("labels") or {}
    langues = [l.get("language") for l in v.get("verified_languages") or [] if isinstance(l, dict)]
    return etiquettes.get("language") == "fr" or "fr" in langues or "french" in str(etiquettes.get("accent", "")).lower()


def liste_voix():
    """Les voix de ta bibliothèque ElevenLabs, les françaises d'abord. Lève RuntimeError en cas de panne."""
    global _liste, _echec_liste
    if _liste[1] is not None and time.monotonic() - _liste[0] < 600:
        return _liste[1]
    if not cle():
        return []
    if _echec_liste[1] and time.monotonic() - _echec_liste[0] < 60:
        raise RuntimeError(_echec_liste[1])
    try:
        brut = json.loads(_appel("/v2/voices", parametres={"page_size": 100, "sort": "name"}, delai=10))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        permission = _permission_manquante(e)
        message = (f"ta clé n'a pas la permission « {permission} » : ajoute-la sur elevenlabs.io "
                   "(Developers → API Keys → modifier la clé)" if permission else f"liste des voix ElevenLabs : {e}")
        _echec_liste = (time.monotonic(), message)
        raise RuntimeError(message) from e
    voix = []
    for v in brut.get("voices") or []:
        if not isinstance(v, dict) or not _FORMAT_ID.match(str(v.get("voice_id", ""))):
            continue
        etiquettes = v.get("labels") or {}
        details = [etiquettes.get(c) for c in ("gender", "age", "accent", "descriptive") if etiquettes.get(c)]
        voix.append({"id": v["voice_id"], "nom": str(v.get("name", "?"))[:60], "francaise": _francaise(v),
                     "description": ", ".join(str(d) for d in details)[:80],
                     "extrait": v.get("preview_url") if str(v.get("preview_url", "")).startswith("https://") else None})
    voix.sort(key=lambda v: (not v["francaise"], v["nom"].lower()))
    _liste = (time.monotonic(), voix)
    return voix


# --- La parole ---

def parler(texte, identifiant, destination, vitesse=1.0):
    """Fabrique le MP3 d'une phrase. Lève RuntimeError en cas de panne (Néo prend alors la voix Microsoft)."""
    global _precedent
    texte = texte[:3000]
    corps = {
        "text": texte,
        "model_id": config.ELEVEN_MODELE,
        "language_code": "fr",
        "voice_settings": {**config.ELEVEN_REGLAGES, "speed": round(max(0.7, min(1.2, vitesse)), 2)},
    }
    with _verrou:
        moment, avant = _precedent
    if avant and time.monotonic() - moment < 8:
        corps["previous_text"] = avant[-300:]          # la suite de la même réponse : intonation continue
    parametres = {"output_format": "mp3_44100_64"}
    try:
        try:
            audio = _appel(f"/v1/text-to-speech/{urllib.parse.quote(identifiant)}", corps, parametres)
        except urllib.error.HTTPError as e:
            if e.code not in (400, 422):
                raise
            # Modèle ou réglage refusé : on réessaie avec le modèle de secours, sans les options
            corps.update(model_id=config.ELEVEN_MODELE_SECOURS)
            corps.pop("language_code", None)
            corps.pop("previous_text", None)
            audio = _appel(f"/v1/text-to-speech/{urllib.parse.quote(identifiant)}", corps, parametres)
    except urllib.error.HTTPError as e:
        message = f"erreur {e.code} {e.read()[:200]!r}"
        if e.code in (401, 402, 429) or e.code >= 500:
            _en_panne(message)
        raise RuntimeError(f"voix ElevenLabs : {message}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        _en_panne(str(e)[:100])
        raise RuntimeError(f"voix ElevenLabs : {e}") from e
    if not audio:
        raise RuntimeError("voix ElevenLabs : audio vide")
    with _verrou:
        _precedent = (time.monotonic(), texte)
    with open(destination, "wb") as f:
        f.write(audio)


def abonnement():
    """Pour l'interface : caractères utilisés / quota du mois (None si indisponible)."""
    global _abonnement
    if not cle():
        return None
    if time.monotonic() - _abonnement[0] < 60:
        return _abonnement[1]
    try:
        brut = json.loads(_appel("/v1/user/subscription", delai=6))
        resultat = {"utilises": int(brut.get("character_count") or 0), "quota": int(brut.get("character_limit") or 0),
                    "renouvellement": brut.get("next_character_count_reset_unix"), "formule": brut.get("tier")}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError) as e:
        permission = _permission_manquante(e)
        resultat = {"erreur": f"quota invisible : ta clé n'a pas la permission « {permission} »"} if permission else None
    _abonnement = (time.monotonic(), resultat)
    return resultat
