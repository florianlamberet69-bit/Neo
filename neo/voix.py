"""La voix de Néo : transforme du texte en parole (voix Edge, ou voix Windows en secours).

- Les phrases courtes sont gardées en mémoire (dossier data/voix_cache) : redites instantanément.
- Néo peut être interrompu à tout moment (interrompre()) : il se tait aussitôt.
"""
import asyncio
import collections
import ctypes
import hashlib
import os
import queue
import re
import subprocess
import tempfile
import threading
import time

import edge_tts

from neo import config, evenements, memoire

DOSSIER_CACHE = config.DOSSIER_DATA / "voix_cache"
CACHE_LONGUEUR_MAX = 160      # au-delà, la phrase n'est pas gardée (les longues réponses changent toujours)
CACHE_FICHIERS_MAX = 600      # au-delà, on efface les plus anciens

# Le « vocabulaire » de Néo : préparé au démarrage pour être dit sans aucun délai
VOCABULAIRE = [
    "Oui ?", "D'accord.", "C'est fait.", "C'est noté.", "Tout de suite.", "Je m'en occupe.", "Voilà.",
    "Je regarde ça.", "Je cherche.", "Un instant.", "Tu confirmes ?", "Avec plaisir !", "Pas de souci.",
    "Je coupe le micro.", "Je t'écoute, Florian.", "Me revoilà !", "À plus, Florian !", "Bonne nuit, Florian !",
    "Je t'écoute.", "Je me tais.", "Pardon, je t'écoute.", "Je n'ai pas compris, tu peux répéter ?",
    "Le son est coupé.", "Le son est remis.", "Je monte le son.", "Je baisse le son.",
    "Morceau suivant.", "Morceau précédent.", "Pause.", "Je relance la musique.", "Session verrouillée.",
    "Bonjour Florian !", "Salut Florian !", "Bonsoir Florian !", "De rien !", "Ça va bien, merci ! Et toi ?",
]
# Les petits mots pour combler un silence pendant qu'il réfléchit (dits instantanément : préparés à l'avance)
# Pour une vraie question (« pourquoi... », « est-ce que tu peux me dire... »)
BOUCHE_TROUS_QUESTION = ["Hmm, voyons.", "Laisse-moi réfléchir.", "Bonne question.", "Alors, voyons voir."]
# Pour une demande d'action (« trouve-moi... », « regarde... », « organise... »)
BOUCHE_TROUS_ACTION = ["D'accord, je regarde.", "Je vais regarder ce que je peux faire.", "Laisse-moi voir ça.",
                       "Je m'en occupe, une seconde."]
BOUCHE_TROUS_DEBUT = BOUCHE_TROUS_QUESTION + BOUCHE_TROUS_ACTION
BOUCHE_TROUS_SUITE = ["Je cherche encore.", "J'y suis presque.", "Encore un petit instant.", "Ça arrive.",
                      "Je vérifie encore un détail.", "Je rassemble tout ça.", "Je termine de regarder."]
# Quand il lance une recherche sur internet
BOUCHE_TROUS_RECHERCHE = ["Je vais me renseigner.", "Je vais chercher des sources.", "Je regarde sur internet.",
                          "Je vais vérifier ça en ligne.", "Je vais trouver des infos fiables."]
VOCABULAIRE += BOUCHE_TROUS_DEBUT + BOUCHE_TROUS_SUITE + BOUCHE_TROUS_RECHERCHE


# --- La vitesse de la voix : réglage durable (gardé dans data/reglages.json) ou juste pour une réponse ---

VITESSES = {"tres_lente": "-35%", "lente": "-20%", "normale": None, "rapide": "+30%", "tres_rapide": "+45%"}
_FORMAT_VITESSE = re.compile(r"^[+-]\d{1,2}%$")
_vitesse_temporaire = None


def _vitesse_durable():
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    valeur = reglages.get("vitesse_voix") if isinstance(reglages, dict) else None
    return valeur if isinstance(valeur, str) and _FORMAT_VITESSE.match(valeur) else config.VITESSE_VOIX


_vitesse_reglee = _vitesse_durable()


def vitesse():
    return _vitesse_temporaire or _vitesse_reglee


def regler_vitesse(choix, pour_cette_reponse=True):
    """choix : « lente », « normale », « rapide »... ou un pourcentage (« -25% »). Renvoie la vitesse, ou None."""
    global _vitesse_temporaire, _vitesse_reglee
    valeur = VITESSES.get(choix, choix) if choix in VITESSES else choix
    if valeur is None:
        valeur = config.VITESSE_VOIX
    if not isinstance(valeur, str) or not _FORMAT_VITESSE.match(valeur) or not -50 <= int(valeur[:-1]) <= 50:
        return None
    if pour_cette_reponse:
        _vitesse_temporaire = valeur
    else:
        _vitesse_temporaire = None
        _vitesse_reglee = valeur
        reglages = memoire._lire(config.FICHIER_REGLAGES)
        reglages = reglages if isinstance(reglages, dict) else {}
        reglages["vitesse_voix"] = valeur
        memoire._ecrire(config.FICHIER_REGLAGES, reglages)
    return valeur


def fin_reponse():
    """La vitesse « juste pour cette réponse » revient à la normale."""
    global _vitesse_temporaire
    _vitesse_temporaire = None


def _nettoyer(texte):
    """Retire ce qui se lit mal à voix haute : adresses web, symboles de mise en forme, puces."""
    texte = re.sub(r"\[([^\]]+)\]\(https?://[^)\s]+\)", r"\1", texte)   # [titre](adresse) → titre
    texte = re.sub(r"https?://\S+", "", texte)
    texte = re.sub(r"[*_#`>|]", "", texte)
    texte = re.sub(r"^\s*[-•]\s+", "", texte, flags=re.MULTILINE)
    return texte.strip()


# --- Interruption : chaque phrase porte un numéro de "génération" ; interrompre() passe à la suivante ---

_generation = 0
_en_cours = ""                # la phrase que Néo est en train de dire (pour reconnaître son propre écho)
_recents = collections.deque(maxlen=10)   # (moment, phrase) : ce qu'il vient de dire


def interrompre():
    """Néo se tait tout de suite : la phrase en cours s'arrête et celles en attente sont jetées."""
    global _generation, _pause_depuis
    _generation += 1
    _pause_depuis = None


# --- Pause : Néo s'arrête au milieu d'une phrase pour t'écouter, puis reprend (ou se tait) ---
_pause_depuis = None          # moment où il s'est mis en pause (None = pas en pause)


def mettre_en_pause():
    global _pause_depuis
    if _pause_depuis is None and _en_cours:
        _pause_depuis = time.monotonic()


def reprendre():
    global _pause_depuis
    _pause_depuis = None


def en_pause():
    return _pause_depuis is not None


def duree_pause():
    return 0 if _pause_depuis is None else time.monotonic() - _pause_depuis


def parle_a_voix_haute():
    """True si on entend Néo en ce moment (il parle et n'est pas en pause)."""
    return bool(_en_cours) and _pause_depuis is None


def _perime(generation):
    return generation != _generation


def texte_en_cours():
    return _en_cours


def texte_recent(secondes=8):
    """Ce que Néo dit ou vient de dire : le micro a pu capter ces mots dans les haut-parleurs."""
    maintenant = time.monotonic()
    return " ".join([t for m, t in _recents if maintenant - m <= secondes] + [_en_cours])


def parle():
    """True si Néo est en train de parler ou a encore des phrases à dire."""
    return bool(_en_cours) or _a_fabriquer.unfinished_tasks > 0 or _a_jouer.unfinished_tasks > 0


# --- Fabrication de l'audio (avec cache) ---

_ecritures = 0


def _ranger_cache():
    """Garde le cache à une taille raisonnable : on efface les fichiers les moins récemment utilisés."""
    try:
        fichiers = sorted(DOSSIER_CACHE.glob("*.mp3"), key=lambda f: f.stat().st_mtime)
        for f in fichiers[:max(0, len(fichiers) - CACHE_FICHIERS_MAX)]:
            f.unlink(missing_ok=True)
    except OSError:
        pass


def _vers_mp3(texte, destination):
    asyncio.run(edge_tts.Communicate(texte, config.VOIX_EDGE, rate=vitesse()).save(destination))


def _fabriquer_mp3(texte):
    """Fabrique l'audio d'une phrase. Renvoie (chemin du MP3, temporaire ?) : un fichier temporaire est à effacer."""
    global _ecritures
    if len(texte) <= CACHE_LONGUEUR_MAX:
        cle = hashlib.sha1(f"{config.VOIX_EDGE}|{vitesse()}|{texte}".encode("utf-8")).hexdigest()
        chemin = DOSSIER_CACHE / f"{cle}.mp3"
        if chemin.exists() and chemin.stat().st_size > 0:
            try:
                os.utime(chemin)              # « utilisé récemment » : il ne sera pas effacé
            except OSError:
                pass
            return str(chemin), False
    fichier = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    fichier.close()
    try:
        _vers_mp3(texte, fichier.name)
    except Exception:
        os.remove(fichier.name)
        raise
    if len(texte) <= CACHE_LONGUEUR_MAX:
        try:
            DOSSIER_CACHE.mkdir(parents=True, exist_ok=True)
            os.replace(fichier.name, chemin)
            _ecritures += 1
            if _ecritures % 50 == 0:
                _ranger_cache()
            return str(chemin), False
        except OSError:
            pass                              # fichier occupé : on garde la version temporaire
    return fichier.name, True


def preparer(phrases):
    """Fabrique à l'avance l'audio de ces phrases (en arrière-plan), pour les dire sans délai."""
    def travail():
        for phrase in phrases:
            phrase = _nettoyer(phrase)
            if phrase and len(phrase) <= CACHE_LONGUEUR_MAX:
                try:
                    _fabriquer_mp3(phrase)
                except Exception:
                    return                    # pas d'internet : on réessaiera une autre fois
    threading.Thread(target=travail, daemon=True).start()


# --- Lecture (interruptible) ---

def _jouer_mp3(chemin, generation):
    """Joue un fichier MP3 avec le lecteur intégré à Windows, jusqu'à la fin ou jusqu'à une interruption."""
    winmm = ctypes.windll.winmm
    alias = f"voix_neo_{threading.get_ident()}"
    etat = ctypes.create_unicode_buffer(32)
    erreur = winmm.mciSendStringW(f'open "{chemin}" type mpegvideo alias {alias}', None, 0, None)
    if erreur:
        raise RuntimeError(f"lecture audio impossible (code {erreur})")
    try:
        erreur = winmm.mciSendStringW(f"play {alias}", None, 0, None)
        if erreur:
            raise RuntimeError(f"lecture audio impossible (code {erreur})")
        en_pause_ici = False
        while True:
            if _perime(generation):
                winmm.mciSendStringW(f"stop {alias}", None, 0, None)
                break
            if _pause_depuis is not None and not en_pause_ici:
                winmm.mciSendStringW(f"pause {alias}", None, 0, None)
                en_pause_ici = True
            elif _pause_depuis is None and en_pause_ici:
                winmm.mciSendStringW(f"resume {alias}", None, 0, None)
                en_pause_ici = False
            winmm.mciSendStringW(f"status {alias} mode", etat, 32, None)
            if etat.value not in ("playing", "seeking", "not ready", "paused"):
                break                         # "stopped" : la phrase est finie
            time.sleep(0.03)
    finally:
        winmm.mciSendStringW(f"close {alias}", None, 0, None)


def _parler_windows(texte, generation):
    """Fait parler la voix intégrée à Windows (fonctionne sans internet)."""
    script = (
        "[Console]::InputEncoding = [Text.Encoding]::UTF8; "
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SelectVoice('{config.VOIX_SECOURS}'); "
        "$s.Speak([Console]::In.ReadToEnd())"
    )
    processus = subprocess.Popen(["powershell", "-NoProfile", "-Command", script],
                                 stdin=subprocess.PIPE, text=True, encoding="utf-8")
    processus.stdin.write(texte)
    processus.stdin.close()
    while processus.poll() is None:
        if _perime(generation):
            processus.kill()
            break
        time.sleep(0.05)


def _dire_maintenant(texte, chemin, temporaire, generation):
    """Joue une phrase déjà fabriquée (ou la voix Windows si chemin est None)."""
    global _en_cours
    _en_cours = texte
    try:
        if chemin:
            try:
                _jouer_mp3(chemin, generation)
            finally:
                if temporaire:
                    os.remove(chemin)
        else:
            _parler_windows(texte, generation)
    finally:
        _en_cours = ""
        _recents.append((time.monotonic(), texte))


def parler(texte):
    """Dit le texte à voix haute tout de suite (et attend la fin) : voix Edge si possible, sinon Windows."""
    texte = _nettoyer(texte)
    if not texte:
        return
    generation = _generation
    try:
        chemin, temporaire = _fabriquer_mp3(texte)
    except Exception as erreur:
        print(f"   (voix Edge indisponible : {erreur} → voix Windows)")
        chemin, temporaire = None, False
    try:
        _dire_maintenant(texte, chemin, temporaire, generation)
    except Exception as erreur:
        print(f"   (lecture impossible : {erreur})")


# --- Parole "à la chaîne" : une phrase est fabriquée pendant que la précédente est jouée ---

_a_fabriquer = queue.Queue()     # phrases en attente : texte → audio
_a_jouer = queue.Queue()         # audios prêts, dans l'ordre
_demarrage = threading.Lock()
_demarre = False


def _fabricant():
    """Ouvrier n°1 : transforme chaque phrase en audio, sans attendre que la précédente soit jouée."""
    while True:
        texte, affiche, sous_titre, generation = _a_fabriquer.get()
        try:
            if _perime(generation):
                continue                          # Néo a été interrompu : on jette la phrase
            chemin, temporaire = None, False
            if texte:
                try:
                    chemin, temporaire = _fabriquer_mp3(texte)
                except Exception as erreur:
                    print(f"   (voix Edge indisponible : {erreur} → voix Windows)")
                    # chemin None : le lecteur utilisera la voix Windows
            _a_jouer.put((chemin, temporaire, texte, affiche, sous_titre, generation))
        finally:
            _a_fabriquer.task_done()


def _lecteur():
    """Ouvrier n°2 : joue les audios prêts, dans l'ordre, et annonce le sous-titre."""
    while True:
        chemin, temporaire, texte, affiche, sous_titre, generation = _a_jouer.get()
        try:
            if _perime(generation):
                if chemin and temporaire:
                    os.remove(chemin)
                continue
            while _pause_depuis is not None and not _perime(generation):
                time.sleep(0.03)              # Néo est en pause : la phrase suivante attend
            if _perime(generation):
                if chemin and temporaire:
                    os.remove(chemin)
                continue
            evenements.emettre("etat", etat="parole")
            if sous_titre:
                # Le sous-titre garde les liens (cliquables), même s'ils ne sont pas lus à voix haute
                evenements.emettre("parole_phrase", texte=affiche)
            if texte:
                _dire_maintenant(texte, chemin, temporaire, generation)
        except Exception as erreur:
            print(f"   (lecture impossible : {erreur})")
        finally:
            _a_jouer.task_done()


def dire(phrase, sous_titre=True):
    """Ajoute une phrase à la chaîne. sous_titre=False : dite mais pas affichée (ex. "Je regarde ça.")."""
    global _demarre
    affiche = (phrase or "").strip()
    phrase = _nettoyer(affiche)
    if not phrase and not (sous_titre and affiche):
        return
    with _demarrage:
        if not _demarre:
            threading.Thread(target=_fabricant, daemon=True).start()
            threading.Thread(target=_lecteur, daemon=True).start()
            _demarre = True
    _a_fabriquer.put((phrase, affiche, sous_titre, _generation))


def attendre_fin():
    """Attend que toutes les phrases aient été fabriquées ET jouées (ou jetées après une interruption)."""
    _a_fabriquer.join()
    _a_jouer.join()
