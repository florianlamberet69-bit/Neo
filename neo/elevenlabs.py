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


_echecs = 0                      # échecs d'affilée : un seul hoquet du réseau ne fait pas changer de voix


def _en_panne(message):
    global _panne_jusqua, _echecs
    grave = any(code in message for code in ("401", "402"))      # clé refusée, crédit épuisé
    _echecs += 1
    if not grave and _echecs < 2:
        journal_vocal.noter(f"ELEVENLABS hoquet ({message}) : on réessaie avec la même voix")
        return
    _panne_jusqua = time.monotonic() + (60 if grave else 20)
    journal_vocal.noter(f"ELEVENLABS indisponible ({message}) : voix Microsoft pendant {60 if grave else 20} s")


def _reussi():
    global _echecs
    _echecs = 0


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


# --- Le choix de la voix ---

def voix_id():
    """L'identifiant de la voix ElevenLabs choisie (sinon la voix française de conversation la plus en vogue)."""
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    choisi = reglages.get("eleven_voix") if isinstance(reglages, dict) else None
    if isinstance(choisi, str) and _FORMAT_ID.match(choisi):
        return choisi
    try:
        voix = voix_francaises(usage="conversation")["voix"]
    except RuntimeError:
        return None
    return voix[0]["id"] if voix else None


def voix_choisie_infos():
    """Nom et détails de la voix choisie (gardés au moment du choix), pour l'interface."""
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    infos = reglages.get("eleven_voix_infos") if isinstance(reglages, dict) else None
    return infos if isinstance(infos, dict) and infos.get("id") == voix_id() else None


def choisir(identifiant, nom=None, details=None):
    if not isinstance(identifiant, str) or not _FORMAT_ID.match(identifiant):
        return False
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    reglages = reglages if isinstance(reglages, dict) else {}
    reglages["eleven_voix"] = identifiant
    reglages["eleven_voix_infos"] = {"id": identifiant, "nom": str(nom or "Voix choisie à la main")[:40],
                                     "details": str(details or "")[:120]}
    memoire._ecrire(config.FICHIER_REGLAGES, reglages)
    return True


# --- Les voix françaises de la bibliothèque partagée d'ElevenLabs (utilisables directement, sans les ajouter) ---

_GENRES = {"female": "Femme", "male": "Homme", "neutral": "Neutre"}
_AGES = {"young": "jeune", "middle_aged": "adulte", "old": ("âgé", "âgée")}
_ACCENTS = {"standard": "accent standard", "parisian": "accent parisien", "quebecois": "accent québécois",
            "canadian": "accent québécois", "belgian": "accent belge", "swiss": "accent suisse",
            "southern": "accent du Sud", "african": "accent africain", "marseille": "accent marseillais"}
_USAGES = {"conversational": "conversation", "narrative_story": "narration", "social_media": "réseaux sociaux",
           "entertainment_tv": "divertissement", "advertisement": "publicité", "characters_animation": "personnages",
           "informative_educational": "pédagogie", "meditation": "méditation"}
# (masculin, féminin) : accordé au genre de la voix
_STYLES = {"warm": ("chaleureux", "chaleureuse"), "calm": "calme", "deep": "grave", "wise": ("posé", "posée"),
           "casual": ("décontracté", "décontractée"), "pleasant": "agréable", "professional": "pro",
           "soft": ("doux", "douce"), "upbeat": ("enjoué", "enjouée"), "confident": ("assuré", "assurée"),
           "cute": ("mignon", "mignonne"), "energetic": "dynamique", "playful": ("joueur", "joueuse"),
           "friendly": ("amical", "amicale"), "smooth": ("velouté", "veloutée"), "crisp": ("net", "nette"),
           "husky": ("voilé", "voilée"), "sassy": ("piquant", "piquante"), "chill": ("détendu", "détendue"),
           "seductive": ("séduisant", "séduisante"), "mature": "mature", "intense": "intense"}
_MOTS_VIDES = {"et", "ou", "de", "du", "des", "la", "le", "les", "un", "une", "avec", "voix", "qui", "est", "a", "en"}


def _accord(valeur, genre):
    if isinstance(valeur, tuple):
        return valeur[1] if genre == "female" else valeur[0]
    return valeur
# La recherche d'ElevenLabs comprend l'anglais : on traduit les mots courants
_RECHERCHE = {"chaleureuse": "warm", "chaleureux": "warm", "calme": "calm", "jeune": "young", "grave": "deep",
              "douce": "soft", "doux": "soft", "drole": "funny", "drôle": "funny", "dynamique": "energetic",
              "joyeuse": "cheerful", "joyeux": "cheerful", "naturelle": "natural", "naturel": "natural",
              "amicale": "friendly", "amical": "friendly", "rieuse": "cheerful", "enjouée": "upbeat",
              "posée": "calm", "posé": "calm", "sensuelle": "seductive", "conteur": "storyteller",
              "conteuse": "storyteller", "parisienne": "parisian", "parisien": "parisian", "québécoise": "quebecois"}
_cache_fr = {}


def _vers_anglais(recherche):
    mots = re.findall(r"[\wÀ-ÿ'-]+", (recherche or "").lower())[:8]
    return " ".join(_RECHERCHE.get(m, m) for m in mots if m not in _MOTS_VIDES)


def voix_francaises(genre=None, usage=None, recherche=None, page=0):
    """Une page de voix françaises (prix normal seulement). Lève RuntimeError en cas de panne."""
    global _echec_liste
    cle_cache = (genre, usage, recherche, page)
    if cle_cache in _cache_fr and time.monotonic() - _cache_fr[cle_cache][0] < 600:
        return _cache_fr[cle_cache][1]
    if _echec_liste[1] and time.monotonic() - _echec_liste[0] < 60:
        raise RuntimeError(_echec_liste[1])
    parametres = {"language": "fr", "page_size": 30, "page": int(page), "sort": "trending"}
    if genre in ("female", "male"):
        parametres["gender"] = genre
    if usage == "conversation":
        parametres["use_cases"] = "conversational"
    if recherche:
        parametres["search"] = _vers_anglais(recherche)
    try:
        brut = json.loads(_appel("/v1/shared-voices", parametres=parametres, delai=10))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        permission = _permission_manquante(e)
        message = (f"ta clé n'a pas la permission « {permission} »" if permission
                   else f"voix françaises ElevenLabs : {e}")
        _echec_liste = (time.monotonic(), message)
        raise RuntimeError(message) from e
    voix = []
    for v in brut.get("voices") or []:
        if not isinstance(v, dict) or not _FORMAT_ID.match(str(v.get("voice_id", ""))):
            continue
        if (v.get("rate") or 1) > 1:
            continue                         # voix facturée 2 ou 3 fois plus cher : on l'écarte
        nom, _, sous_titre = str(v.get("name", "?")).replace("–", "-").replace("—", "-").partition(" - ")
        g = v.get("gender")
        details = [_GENRES.get(g), _accord(_AGES.get(v.get("age")), g),
                   _ACCENTS.get(v.get("accent"), v.get("accent") if v.get("accent") else None),
                   _accord(_STYLES.get(v.get("descriptive")), g), _USAGES.get(v.get("use_case"))]
        voix.append({"id": v["voice_id"], "nom": nom.strip()[:30], "sous_titre": sous_titre.strip()[:60],
                     "details": " · ".join(d for d in details if d),
                     "populaire": int(v.get("cloned_by_count") or 0),
                     "extrait": v.get("preview_url") if str(v.get("preview_url", "")).startswith("https://") else None})
    resultat = {"voix": voix, "encore": bool(brut.get("has_more"))}
    if len(_cache_fr) > 50:
        _cache_fr.clear()
    _cache_fr[cle_cache] = (time.monotonic(), resultat)
    return resultat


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
    _reussi()
    with _verrou:
        _precedent = (time.monotonic(), texte)
    with open(destination, "wb") as f:
        f.write(audio)


TAUX_FLUX = 24000                 # son brut (PCM 16 bits mono) reçu en flux : 24 000 mesures par seconde


def flux(texte, identifiant, vitesse=1.0):
    """La voix en flux : renvoie un générateur de morceaux de son brut (PCM 16 bits, mono, TAUX_FLUX), joués
    pendant que la suite arrive. La connexion est ouverte AVANT de rendre la main : une panne lève RuntimeError
    tout de suite (Néo repasse alors par le MP3 classique)."""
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
        corps["previous_text"] = avant[-300:]
    adresse = (f"{ADRESSE}/v1/text-to-speech/{urllib.parse.quote(identifiant)}/stream?"
               + urllib.parse.urlencode({"output_format": f"pcm_{TAUX_FLUX}"}))
    requete = urllib.request.Request(adresse, method="POST", data=json.dumps(corps).encode("utf-8"),
                                     headers={"xi-api-key": cle(), "Content-Type": "application/json"})
    try:
        reponse = urllib.request.urlopen(requete, timeout=15)
    except urllib.error.HTTPError as e:
        message = f"erreur {e.code} {e.read()[:200]!r}"
        if e.code in (401, 402, 429) or e.code >= 500:
            _en_panne(message)
        raise RuntimeError(f"voix ElevenLabs en flux : {message}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError(f"voix ElevenLabs en flux : {e}") from e
    _reussi()
    with _verrou:
        _precedent = (time.monotonic(), texte)

    def morceaux():
        with reponse:
            while True:
                morceau = reponse.read1(4800) if hasattr(reponse, "read1") else reponse.read(4800)
                if not morceau:
                    return
                yield morceau
    return morceaux()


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
