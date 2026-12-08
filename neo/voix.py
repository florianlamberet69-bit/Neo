"""La voix de Néo : transforme du texte en parole (voix Edge, ou voix Windows en secours).

- Les phrases courtes sont gardées en mémoire (dossier data/voix_cache) : redites instantanément.
- Néo peut être interrompu à tout moment (interrompre()) : il se tait aussitôt.
"""
import array
import asyncio
import audioop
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
try:
    import sounddevice as sd
except OSError:                 # pas de carte son (serveur en ligne sous Linux)
    sd = None

from neo import config, deepgram, elevenlabs, evenements, memoire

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
BOUCHE_TROUS_QUESTION = ["Hmm, voyons.", "Laisse-moi réfléchir.", "Bonne question.", "Alors, voyons voir.",
                         "Attends, je réfléchis.", "Hmm, intéressant.", "Voyons ça.", "Je regarde ça."]
# Pour une demande d'action (« trouve-moi... », « regarde... », « organise... »)
BOUCHE_TROUS_ACTION = ["D'accord, je regarde.", "Je vais regarder ce que je peux faire.", "Laisse-moi voir ça.",
                       "Je m'en occupe, une seconde."]
# Pour une demande créative (« raconte-moi une histoire », « invente... », « écris un poème »)
BOUCHE_TROUS_CREATION = ["D'accord, je m'y mets.", "Je te prépare ça.", "Laisse-moi y penser.", "Je te prépare ça tout de suite.",
                         "Oh, j'ai une idée.", "Ça marche, je cherche l'inspiration.", "Volontiers !"]
BOUCHE_TROUS_DEBUT = BOUCHE_TROUS_QUESTION + BOUCHE_TROUS_ACTION + BOUCHE_TROUS_CREATION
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
    return _ponctuation_orale(texte.strip())


def _ponctuation_orale(texte):
    """Ponctuation adaptée à la voix : les « … » et tirets font de longs silences, les « !!! » sonnent faux."""
    texte = re.sub(r"(?:\.{3,}|…)+\s*$", ".", texte)                   # « … » final → point
    texte = re.sub(r"\s*(?:\.{3,}|…)+\s*(?=\S)", ", ", texte)          # « … » au milieu → virgule
    texte = re.sub(r"\s+[—–]\s+|\s+-\s+", ", ", texte)                  # tiret d'incise → virgule
    texte = re.sub(r"([!?])[!?.]+", r"\1", texte)                       # « !!! », « ?! », « !. » → un seul
    texte = re.sub(r",\s*([,.!?])", r"\1", texte)                      # « , . » → « . »
    texte = re.sub(r"^[,\s]+", "", texte)
    texte = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]\ufe0f?", "", texte)   # émojis
    return re.sub(r"[ \t]{2,}", " ", texte).strip()


# --- Interruption : chaque phrase porte un numéro de "génération" ; interrompre() passe à la suivante ---

_generation = 0
_en_cours = ""                # la phrase que Néo est en train de dire (pour reconnaître son propre écho)
_recents = collections.deque(maxlen=10)   # (moment, phrase) : ce qu'il vient de dire


# --- Où Néo parle : le haut-parleur du PC (None) ou un appareil (identifiant de sa page) ---
_cible = None
_lectures_finies = {}          # identifiant de lecture → Event, posé quand l'appareil a fini de jouer
page_vivante = lambda page: True   # branché par le serveur : la page est-elle encore ouverte ?


def choisir_cible(page):
    """Les prochaines phrases seront jouées sur cette page (None = haut-parleur du PC)."""
    global _cible
    _cible = page or None


def cible():
    return _cible


def lecture_finie(identifiant):
    """L'appareil prévient qu'il a fini (ou arrêté) de jouer ce son."""
    fin = _lectures_finies.get(identifiant)
    if fin:
        fin.set()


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


# Les voix au choix : nom → (moteur, identifiant, description)
VOIX = {
    "eleven":   ("elevenlabs", None, "ultra-humaine, au choix dans ta bibliothèque (ElevenLabs, abonnement)"),
    "agathe":   ("deepgram", "aura-2-agathe-fr", "femme, chaleureuse et enjouée (Deepgram)"),
    "hector":   ("deepgram", "aura-2-hector-fr", "homme, posé et empathique (Deepgram)"),
    "vivienne": ("edge", "fr-FR-VivienneMultilingualNeural", "femme, très naturelle (Microsoft, gratuite)"),
    "remy":     ("edge", "fr-FR-RemyMultilingualNeural", "homme, très naturel (Microsoft, gratuite)"),
    "yvette":   ("edge", "fr-FR-YvetteNeural", "femme, classique (Microsoft, gratuite)"),
    "denise":   ("edge", "fr-FR-DeniseNeural", "femme, claire (Microsoft, gratuite)"),
    "henri":    ("edge", "fr-FR-HenriNeural", "homme, classique (Microsoft, gratuite)"),
}


def voix_choisie():
    """Le nom de la voix de Néo (réglage gardé dans data/reglages.json, sinon config.VOIX)."""
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    nom = reglages.get("voix") if isinstance(reglages, dict) else None
    return nom if nom in VOIX else (config.VOIX if config.VOIX in VOIX else "yvette")


def choisir_voix(nom):
    """Change la voix de Néo pour de bon. Renvoie False si ce nom de voix n'existe pas."""
    nom = (nom or "").strip().lower().replace("é", "e")
    if nom not in VOIX:
        return False
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    reglages = reglages if isinstance(reglages, dict) else {}
    reglages["voix"] = nom
    memoire._ecrire(config.FICHIER_REGLAGES, reglages)
    return True


PHRASE_ESSAI = "Salut Florian ! C'est moi, Néo. Voilà ma voix… elle te plaît ?"

# Réglage fin des voix Microsoft (Deepgram ne le permet pas en français) :
# hauteur en Hz (négatif = plus grave, plus chaud), débit en % (ajouté à la vitesse générale), volume en %.
REGLAGE_NEUTRE = {"hauteur": 0, "debit": 0, "volume": 0}
REGLAGES_CONSEILLES = {
    # Vivienne : un peu plus grave pour la chaleur, un peu plus vive pour l'entrain
    "vivienne": {"hauteur": -4, "debit": 3, "volume": 5},
}
BORNES_REGLAGE = {"hauteur": (-20, 20), "debit": (-30, 30), "volume": (-30, 30)}


def reglage_voix(nom=None):
    """Hauteur / débit / volume d'une voix Microsoft (réglage de Florian, sinon celui conseillé)."""
    nom = nom or voix_choisie()
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    perso = reglages.get("reglages_voix", {}).get(nom) if isinstance(reglages, dict) else None
    resultat = dict(REGLAGE_NEUTRE)
    resultat.update(REGLAGES_CONSEILLES.get(nom, {}))
    if isinstance(perso, dict):
        for cle, (bas, haut) in BORNES_REGLAGE.items():
            if isinstance(perso.get(cle), (int, float)) and not isinstance(perso.get(cle), bool):
                resultat[cle] = int(max(bas, min(haut, perso[cle])))
    return resultat


def regler_voix(nom=None, hauteur=None, debit=None, volume=None, retour_conseil=False):
    """Change la hauteur / le débit / le volume d'une voix Microsoft. Renvoie le nouveau réglage, ou None."""
    nom = (nom or voix_choisie()).strip().lower().replace("é", "e")
    if VOIX.get(nom, ("",))[0] != "edge":
        return None
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    reglages = reglages if isinstance(reglages, dict) else {}
    tous = reglages.get("reglages_voix") if isinstance(reglages.get("reglages_voix"), dict) else {}
    if retour_conseil:
        tous.pop(nom, None)
    else:
        actuel = reglage_voix(nom)
        for cle, valeur in (("hauteur", hauteur), ("debit", debit), ("volume", volume)):
            if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
                bas, haut = BORNES_REGLAGE[cle]
                actuel[cle] = int(max(bas, min(haut, round(valeur))))
        tous[nom] = actuel
    reglages["reglages_voix"] = tous
    memoire._ecrire(config.FICHIER_REGLAGES, reglages)
    return reglage_voix(nom)


def _nom_de(identifiant):
    return next((nom for nom, (_m, i, _d) in VOIX.items() if i == identifiant), None)


def _prosodie(identifiant):
    """Les paramètres edge-tts (rate, pitch, volume) pour une voix Microsoft."""
    nom = _nom_de(identifiant)
    r = reglage_voix(nom) if nom else dict(REGLAGE_NEUTRE)
    base = vitesse()
    debit = max(-50, min(80, int(base[:-1]) + r["debit"]))
    return {"rate": f"{debit:+d}%", "pitch": f"{r['hauteur']:+d}Hz", "volume": f"{r['volume']:+d}%"}


def echantillon(nom):
    """Le MP3 d'essai d'une voix (fabriqué une seule fois, puis gardé). Renvoie son chemin, ou None."""
    if nom not in VOIX:
        return None
    moteur, identifiant, _ = VOIX[nom]
    if moteur == "deepgram" and not deepgram.cle():
        return None
    if moteur == "elevenlabs":
        identifiant = elevenlabs.voix_id() if elevenlabs.cle() else None
        if not identifiant:
            return None
        chemin = DOSSIER_CACHE / f"essai-eleven-{identifiant}.mp3"
    elif moteur == "edge":
        r = reglage_voix(nom)
        chemin = DOSSIER_CACHE / f"essai-{nom}_{r['hauteur']}_{r['debit']}_{r['volume']}_{vitesse()}.mp3"
    else:
        chemin = DOSSIER_CACHE / f"essai-{nom}.mp3"
    if not (chemin.exists() and chemin.stat().st_size > 0):
        DOSSIER_CACHE.mkdir(parents=True, exist_ok=True)
        _vers_mp3(PHRASE_ESSAI, str(chemin), moteur, identifiant)
    return chemin


def liste_voix():
    """Pour l'interface : les voix, laquelle est choisie, lesquelles sont disponibles."""
    actuelle = voix_choisie()
    return [{"id": nom, "nom": nom.capitalize().replace("Remy", "Rémy"), "description": desc,
             "moteur": moteur, "actif": nom == actuelle,
             "disponible": (bool(deepgram.cle()) if moteur == "deepgram"
                            else bool(elevenlabs.cle()) if moteur == "elevenlabs" else True),
             "reglable": moteur == "edge", "reglage": reglage_voix(nom) if moteur == "edge" else None,
             "conseil": {**REGLAGE_NEUTRE, **REGLAGES_CONSEILLES.get(nom, {})} if moteur == "edge" else None}
            for nom, (moteur, _i, desc) in VOIX.items()]


def _facteur_vitesse():
    """« +15% » → 1.15 (pour les voix Deepgram)."""
    try:
        return 1 + int(vitesse()[:-1]) / 100
    except (TypeError, ValueError):
        return 1.0


def _moteur():
    """(moteur, identifiant) de la voix à utiliser maintenant (Deepgram sans clé → la voix Microsoft de secours)."""
    moteur, identifiant, _ = VOIX[voix_choisie()]
    if moteur == "deepgram" and not deepgram.cle():
        return "edge", config.VOIX_EDGE
    if moteur == "elevenlabs":
        identifiant = elevenlabs.voix_id() if elevenlabs.actif() else None
        if not identifiant:
            return "edge", VOIX["vivienne"][1]      # pas de clé, panne ou aucune voix : Vivienne
    return moteur, identifiant


def _vers_mp3(texte, destination, moteur=None, identifiant=None):
    if moteur is None:
        moteur, identifiant = _moteur()
    if moteur == "deepgram":
        try:
            deepgram.parler(texte, identifiant, destination, _facteur_vitesse())
            return
        except RuntimeError as erreur:
            print(f"   ({erreur} → voix Microsoft)")
            identifiant = config.VOIX_EDGE   # Deepgram en panne : la voix de secours
    elif moteur == "elevenlabs":
        for essai in (1, 2):                 # un hoquet du réseau : on réessaie une fois, avec ta voix
            try:
                elevenlabs.parler(texte, identifiant, destination, _facteur_vitesse())
                return
            except RuntimeError as erreur:
                if essai == 1 and elevenlabs.actif():
                    continue
                print(f"   ({erreur} → voix Microsoft)")
                identifiant = VOIX["vivienne"][1]
    asyncio.run(edge_tts.Communicate(texte, identifiant, **_prosodie(identifiant)).save(destination))


def _chemin_cache(texte):
    """Le MP3 déjà fabriqué pour cette phrase (avec la voix et le réglage actuels), ou None."""
    if len(texte) > CACHE_LONGUEUR_MAX:
        return None
    moteur, identifiant = _moteur()
    reglage = _prosodie(identifiant) if moteur == "edge" else vitesse()
    chemin = DOSSIER_CACHE / (hashlib.sha1(f"{identifiant}|{reglage}|{texte}".encode("utf-8")).hexdigest() + ".mp3")
    return chemin if chemin.exists() and chemin.stat().st_size > 0 else None


# --- La voix en flux : la phrase est jouée pendant qu'elle arrive (ElevenLabs seulement) ---
# Utile pour la phrase qui doit partir tout de suite (la première d'une réponse) : on gagne le temps de
# fabrication complète du MP3. Les suivantes sont fabriquées pendant qu'elle est dite, comme avant.
FLUX = "<flux>"
PAS_FLUX = 240                     # 10 ms de son à 24 000 mesures/s : le pas de l'enveloppe envoyée à l'avatar


def _flux_possible(texte):
    """Jouer cette phrase en flux ? Seulement si elle doit partir tout de suite et qu'elle n'est pas en cache."""
    if not config.SUR_PC or _cible:
        return False
    if not getattr(config, "VOIX_EN_FLUX", False) or not texte or _en_cours or not _a_jouer.empty():
        return False
    moteur, identifiant = _moteur()
    return moteur == "elevenlabs" and bool(identifiant) and _chemin_cache(texte) is None


_sortie = None                     # la sortie audio du flux, gardée ouverte (l'ouvrir prend ~0,6 s)
_sortie_verrou = threading.Lock()


def _sortie_audio():
    """La sortie audio du flux, ouverte une fois pour toutes (au repos, elle ne joue que du silence)."""
    global _sortie
    with _sortie_verrou:
        if _sortie is None or not _sortie.active:
            if _sortie is not None:
                try:
                    _sortie.close()
                except Exception:
                    pass
            from neo import sortie_audio                     # l'enceinte choisie si elle est connectée
            _sortie = sd.RawOutputStream(samplerate=elevenlabs.TAUX_FLUX, channels=1, dtype="int16",
                                         device=sortie_audio.appareil())
            _sortie.start()
        return _sortie


def prechauffer():
    """Ouvre la sortie audio à l'avance (en arrière-plan), pour que la première phrase en flux parte sans délai."""
    if getattr(config, "VOIX_EN_FLUX", False) and config.SUR_PC:
        threading.Thread(target=lambda: _essayer(_sortie_audio), daemon=True).start()


def _essayer(fonction):
    try:
        fonction()
    except Exception as erreur:
        print(f"   (sortie audio du flux indisponible : {erreur})")


def _enveloppe(bloc):
    """Pour la bouche de l'avatar : volume et « clarté » (part des aigus) de chaque tranche de 10 ms."""
    volumes, clartes = [], []
    for debut in range(0, len(bloc), PAS_FLUX * 2):
        tranche = bloc[debut:debut + PAS_FLUX * 2]
        if len(tranche) < 4:
            break
        echantillons = array.array("h", tranche)
        total = sum(x * x for x in echantillons)
        aigus = sum((echantillons[i] - echantillons[i - 1]) ** 2 for i in range(1, len(echantillons)))
        volumes.append(round(audioop.rms(tranche, 2) / 32768, 4))
        clartes.append(round((aigus / total) ** 0.5, 3) if total > 0 else 0)
    return volumes, clartes


def _jouer_flux(texte, generation):
    """Joue la phrase pendant qu'ElevenLabs l'envoie. RuntimeError avant le premier son = repasser par le MP3."""
    _, identifiant = _moteur()
    morceaux = elevenlabs.flux(texte, identifiant, _facteur_vitesse())      # (lève RuntimeError si panne)
    lecture, annonce, en_pause_ici, reste = f"{time.time_ns():x}", False, False, b""
    try:
        sortie = _sortie_audio()
    except Exception as erreur:
        morceaux.close()
        raise RuntimeError(f"sortie audio indisponible : {erreur}") from erreur
    interrompu = False
    try:
        for morceau in morceaux:
            if _perime(generation):
                interrompu = True
                break
            donnees = reste + morceau
            coupe = len(donnees) - len(donnees) % (PAS_FLUX * 2)
            bloc, reste = donnees[:coupe], donnees[coupe:]
            if not bloc:
                continue
            if not annonce:
                evenements.emettre("voix_lecture", id=lecture, flux=True, texte=_en_cours)   # (le texte : la forme des lèvres)
                annonce = True
            volumes, clartes = _enveloppe(bloc)
            evenements.emettre("voix_enveloppe", id=lecture, env=volumes, clarte=clartes)
            while _pause_depuis is not None and not _perime(generation):
                if not en_pause_ici:
                    evenements.emettre("voix_pause", id=lecture)
                    en_pause_ici = True
                time.sleep(0.03)
            if en_pause_ici:
                evenements.emettre("voix_reprise", id=lecture)
                en_pause_ici = False
            sortie.write(bloc)                 # (attend qu'il y ait de la place : le rythme du son)
        if not interrompu and reste and len(reste) >= 2:
            sortie.write(reste[:len(reste) - len(reste) % 2])
    finally:
        morceaux.close()
        try:
            if interrompu or _perime(generation):
                sortie.abort()                 # coupé : on jette ce qui reste à jouer…
                sortie.start()                 # … et la sortie reste prête pour la suite
            else:
                time.sleep(sortie.latency)     # fini : on laisse jouer ce qui est encore dans le tampon
        except Exception:
            pass
        if annonce:
            evenements.emettre("voix_fin", id=lecture)


def _fabriquer_mp3(texte):
    """Fabrique l'audio d'une phrase. Renvoie (chemin du MP3, temporaire ?) : un fichier temporaire est à effacer."""
    global _ecritures
    if len(texte) <= CACHE_LONGUEUR_MAX:
        moteur, identifiant = _moteur()
        reglage = _prosodie(identifiant) if moteur == "edge" else vitesse()
        cle = hashlib.sha1(f"{identifiant}|{reglage}|{texte}".encode("utf-8")).hexdigest()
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

# Les derniers fichiers lus, gardés en mémoire : l'interface les relit pour synchroniser la bouche de l'avatar
_lectures = collections.OrderedDict()
_lectures_verrou = threading.Lock()


def _annoncer_lecture(chemin):
    """Garde une copie du son qui commence et prévient l'interface (événement « voix_lecture »)."""
    try:
        with open(chemin, "rb") as f:
            contenu = f.read()
    except OSError:
        return None
    identifiant = f"{time.time_ns():x}"
    with _lectures_verrou:
        _lectures[identifiant] = contenu
        while len(_lectures) > 6:
            _lectures.popitem(last=False)
    evenements.emettre("voix_lecture", id=identifiant, texte=_en_cours)
    return identifiant


def audio_lecture(identifiant):
    """Le son d'une lecture récente (ou None)."""
    with _lectures_verrou:
        return _lectures.get(identifiant)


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
        lecture = _annoncer_lecture(chemin)
        en_pause_ici = False
        while True:
            if _perime(generation):
                winmm.mciSendStringW(f"stop {alias}", None, 0, None)
                break
            if _pause_depuis is not None and not en_pause_ici:
                winmm.mciSendStringW(f"pause {alias}", None, 0, None)
                en_pause_ici = True
                evenements.emettre("voix_pause", id=lecture)
            elif _pause_depuis is None and en_pause_ici:
                winmm.mciSendStringW(f"resume {alias}", None, 0, None)
                en_pause_ici = False
                evenements.emettre("voix_reprise", id=lecture)
            winmm.mciSendStringW(f"status {alias} mode", etat, 32, None)
            if etat.value not in ("playing", "seeking", "not ready", "paused"):
                break                         # "stopped" : la phrase est finie
            time.sleep(0.03)
        evenements.emettre("voix_fin", id=lecture)
    finally:
        winmm.mciSendStringW(f"close {alias}", None, 0, None)


def _jouer_sur_appareil(texte, chemin, temporaire, generation):
    """Le son est envoyé à la page de l'appareil (événement « voix_jouer ») ; on attend qu'elle ait fini."""
    global _en_cours
    page = _cible
    if chemin == FLUX or not chemin:
        try:
            chemin, temporaire = _fabriquer_mp3(texte)
        except Exception as erreur:
            print(f"   (voix indisponible pour l'appareil : {erreur})")
            return
    _en_cours = texte
    try:
        lecture = _annoncer_lecture(chemin)
        if not lecture:
            return
        taille = len(audio_lecture(lecture) or b"")
        fin = _lectures_finies[lecture] = threading.Event()
        evenements.emettre("voix_jouer", id=lecture, page=page)
        limite = time.monotonic() + 6 + taille / 6000      # mp3 64 kbit/s = 8 ko/s : large marge si la page se tait
        en_pause_ici = False
        while not fin.wait(0.05):
            if _perime(generation) or time.monotonic() > limite or not page_vivante(page):
                evenements.emettre("voix_stop", id=lecture, page=page)
                break
            if _pause_depuis is not None and not en_pause_ici:
                en_pause_ici = True
                evenements.emettre("voix_pause", id=lecture, page=page)
            elif _pause_depuis is None and en_pause_ici:
                en_pause_ici = False
                evenements.emettre("voix_reprise", id=lecture, page=page)
        _lectures_finies.pop(lecture, None)
        evenements.emettre("voix_fin", id=lecture)
    finally:
        _en_cours = ""
        _recents.append((time.monotonic(), texte))     # (pour reconnaître son propre écho dans le micro)
        if temporaire:
            try:
                os.remove(chemin)
            except OSError:
                pass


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
    if _cible:                          # la demande vient d'un appareil : c'est lui qui joue le son
        _jouer_sur_appareil(texte, chemin, temporaire, generation)
        return
    if not config.SUR_PC:               # serveur en ligne : pas de haut-parleur ici
        return
    _en_cours = texte
    try:
        if chemin == FLUX:
            try:
                _jouer_flux(texte, generation)
            except RuntimeError as erreur:     # pas de flux (panne, sortie audio) : le MP3 classique
                print(f"   ({erreur} → MP3)")
                try:
                    chemin, temporaire = _fabriquer_mp3(texte)
                except Exception:
                    chemin, temporaire = None, False
                if _perime(generation):
                    pass
                elif chemin:
                    try:
                        _jouer_mp3(chemin, generation)
                    finally:
                        if temporaire:
                            os.remove(chemin)
                else:
                    _parler_windows(texte, generation)
        elif chemin:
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
    if not texte or not (config.SUR_PC or _cible):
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
            if _flux_possible(texte):
                _a_jouer.put((FLUX, False, texte, affiche, sous_titre, generation))   # joué pendant qu'il arrive
                continue
            if texte and (config.SUR_PC or _cible):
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
                if chemin and temporaire and chemin != FLUX:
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
            prechauffer()
            _demarre = True
    _a_fabriquer.put((phrase, affiche, sous_titre, _generation))


_FIN_PHRASE = re.compile(r"(?<=[.!?…»])\s+|\n+")


def dire_long(texte, sous_titre=False, taille=220):
    """Un long texte (une histoire…) : envoyé par groupes de quelques phrases, comme une réponse normale.
    D'un seul bloc, ElevenLabs échouait (trop long) et Néo passait sur la voix Microsoft de secours, ou se taisait."""
    morceau = ""
    for phrase in _FIN_PHRASE.split(texte or ""):
        phrase = phrase.strip()
        if not phrase:
            continue
        if morceau and len(morceau) + len(phrase) > taille:
            dire(morceau, sous_titre)
            morceau = ""
        morceau = f"{morceau} {phrase}".strip()
        while len(morceau) > taille * 2:          # une phrase interminable : coupée à une virgule ou un espace
            coupe = max(morceau.rfind(", ", 0, taille * 2), morceau.rfind(" ", 0, taille * 2))
            coupe = coupe if coupe > taille // 2 else taille * 2
            dire(morceau[:coupe + 1].strip(), sous_titre)
            morceau = morceau[coupe + 1:].strip()
    if morceau:
        dire(morceau, sous_titre)


def attendre_fin():
    """Attend que toutes les phrases aient été fabriquées ET jouées (ou jetées après une interruption)."""
    _a_fabriquer.join()
    _a_jouer.join()
