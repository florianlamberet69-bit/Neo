"""L'oreille de Néo : écoute le micro et transforme ta voix en texte (grâce à Google).

Le micro reste ouvert en continu et tout le son est mis en réserve : pendant que Google transcrit
une phrase, la suite est gardée, rien n'est perdu (avant, on fermait et rouvrait le micro).
"""
import audioop
import collections
import itertools
import math
import threading
import time

try:
    import sounddevice as sd
except OSError:                 # pas de carte son (serveur en ligne sous Linux)
    sd = None
import speech_recognition as sr

from neo import apprentissage_voix, config, deepgram, evenements

# Adresse sécurisée (https) : ta voix voyage chiffrée jusqu'à Google
ADRESSE_GOOGLE = "https://www.google.com/speech-api/v2/recognize"

TAUX = 16000          # 16 000 mesures du son par seconde : largement assez pour la voix
PAQUET = 1024         # le micro livre le son par paquets de 1024 mesures (64 ms)
RESERVE_MAX = 470     # ~30 secondes de son en réserve au maximum (les plus anciennes sont oubliées)


class _Flux:
    """Le micro, ouvert une seule fois : le son arrive en continu dans une réserve."""

    def __init__(self):
        self._micro = None
        self._paquets = collections.deque(maxlen=RESERVE_MAX)
        self._reste = b""
        self._signal = threading.Condition()

    def _recu(self, donnees, _mesures, _temps, _statut):
        donnees = bytes(donnees)
        with self._signal:
            self._paquets.append(donnees)
            self._signal.notify()
        if surveillant is not None:
            try:
                surveillant(audioop.rms(donnees, 2))
            except Exception:
                pass

    def demarrer(self):
        if self._micro is None:
            self._micro = sd.RawInputStream(samplerate=TAUX, channels=1, dtype="int16",
                                            blocksize=PAQUET, callback=self._recu)
            self._micro.start()

    def arreter(self):
        if self._micro is not None:
            try:
                self._micro.stop()
                self._micro.close()
            finally:
                self._micro = None
        self.vider()

    def vider(self):
        """Oublie le son en réserve (ex. la voix de Néo captée pendant qu'il parlait)."""
        with self._signal:
            self._paquets.clear()
            self._reste = b""

    def lire(self, mesures):
        """Renvoie exactement « mesures » mesures de son (attend qu'elles arrivent)."""
        voulu = mesures * 2
        with self._signal:
            while len(self._reste) < voulu:
                if not self._paquets and not self._signal.wait(timeout=3):
                    raise OSError("le micro ne renvoie plus de son (débranché ?)")
                while self._paquets:
                    self._reste += self._paquets.popleft()
            donnees, self._reste = self._reste[:voulu], self._reste[voulu:]
        return donnees


_flux = _Flux()
surveillant = None    # fonction appelée avec le niveau sonore de chaque paquet (64 ms) : détecte ta voix


class _Micro(sr.AudioSource):
    """Adaptateur : relie la réserve du micro à SpeechRecognition."""
    SAMPLE_RATE = TAUX
    SAMPLE_WIDTH = 2      # chaque mesure tient sur 2 octets
    CHUNK = PAQUET

    def __init__(self):
        self.stream = None

    def __enter__(self):
        _flux.demarrer()
        self.stream = self
        return self

    def read(self, taille):
        return _flux.lire(taille)

    def __exit__(self, *details):
        self.stream = None   # le micro reste ouvert : la suite de ce que tu dis est gardée


def vider():
    """Oublie le son en réserve : à appeler après que Néo a parlé (sinon il entendrait sa propre voix)."""
    _flux.vider()


def fermer():
    """Coupe vraiment le micro (quand on éteint l'écoute)."""
    _flux.arreter()


_reconnaisseur = sr.Recognizer()
_reconnaisseur.pause_threshold = config.SILENCE_FIN_PHRASE   # secondes de silence = fin de ta phrase
_reconnaisseur.operation_timeout = 10   # Google a 10 s pour répondre, sinon on passe à la suite (jamais bloqué)


def calibrer():
    """Mesure le bruit de fond de la pièce pendant 1 seconde (à faire au démarrage, en silence)."""
    with _Micro() as micro:
        _flux.vider()
        _reconnaisseur.adjust_for_ambient_noise(micro, duration=1)


# Le « guetteur » : écoute pendant que Néo parle, pour entendre « stop ». Il a son propre seuil
# (la voix de Néo dans les haut-parleurs ne doit pas dérégler l'oreille principale).
_guetteur = sr.Recognizer()
_guetteur.pause_threshold = 0.4
_guetteur.non_speaking_duration = 0.3
_guetteur.operation_timeout = 5


derniere_confiance = None   # 0 à 1 : à quel point Google est sûr de la dernière phrase (None = il ne l'a pas dit)
dernieres_alternatives = []  # les autres transcriptions possibles de la dernière phrase (pour les mots mal entendus)
derniere_force = None        # le volume de la voix dans la dernière phrase (pour reconnaître la tienne)
derniere_hauteur = None      # la hauteur de la voix (Hz) dans la dernière phrase (l'empreinte de ta voix)
derniere_phrase = ""         # ta dernière phrase entendue par l'écoute principale


def _force(donnees):
    """Volume « de la voix » d'une phrase : le niveau typique de ses passages les plus forts.
    (On ne regarde que le 1/5 le plus fort : le silence avant ou après la phrase ne compte pas,
    même s'il est long — avant, une phrase courte paraissait bien plus faible qu'elle ne l'était.)"""
    taille = PAQUET * 2
    niveaux = sorted((audioop.rms(donnees[i:i + taille], 2) for i in range(0, len(donnees) - taille + 1, taille)),
                     reverse=True)
    if not niveaux:
        return None
    forts = niveaux[:max(3, len(niveaux) // 5)]
    return forts[len(forts) // 2]


def _mesurer(donnees):
    """Le volume et la hauteur de la voix d'une phrase (pour reconnaître la tienne)."""
    global derniere_force, derniere_hauteur
    derniere_force = _force(donnees)
    try:
        derniere_hauteur = apprentissage_voix.hauteur(donnees, TAUX)
    except Exception:
        derniere_hauteur = None


def _transcrire(reconnaisseur, delai, duree_max):
    global derniere_confiance, dernieres_alternatives, derniere_force, derniere_hauteur
    derniere_confiance, dernieres_alternatives, derniere_force, derniere_hauteur = None, [], None, None
    try:
        with _Micro() as micro:
            audio = reconnaisseur.listen(micro, timeout=delai, phrase_time_limit=duree_max)
    except sr.WaitTimeoutError:
        return None   # personne n'a parlé à temps
    _mesurer(audio.frame_data)
    resultat = _reconnaitre(reconnaisseur, audio.frame_data)
    if resultat is None:
        return None
    texte, derniere_confiance, dernieres_alternatives = resultat
    return texte


def _reconnaitre(reconnaisseur, donnees, principal=False):
    """Transcrit un morceau de son (Deepgram si possible, sinon Google).
    Renvoie (texte, confiance, autres versions), ou None si rien compris.
    principal : ta phrase (pas une ébauche) — si elle est perdue, c'est noté et tu es prévenu."""
    panne = False
    secondes = len(donnees) / (TAUX * 2)
    longue = principal and secondes > 12
    # Une longue phrase mérite Deepgram, même juste après une panne (Google ne sait pas la transcrire d'un bloc)
    if deepgram.actif() or (longue and deepgram.cle() and config.TRANSCRIPTION == "deepgram"):
        for essai in range(2 if longue else 1):
            try:
                return deepgram.transcrire(donnees, TAUX, insister=longue)
            except RuntimeError:
                panne = True           # Deepgram en panne : Google prend le relais (noté dans le journal)
    try:
        if secondes > 12:              # Google n'accepte que de courts morceaux : on découpe aux silences
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(4) as groupe:              # les morceaux partent en même temps
                morceaux = list(groupe.map(lambda m: _reconnaitre_google(reconnaisseur, m), _decouper(donnees)))
            textes = [m[0] for m in morceaux if m]
            resultat = (" ".join(textes), min((m[1] for m in morceaux if m and m[1] is not None), default=None), []) \
                if textes else None
        else:
            resultat = _reconnaitre_google(reconnaisseur, donnees)
    except sr.RequestError:
        resultat, panne = None, True
    if resultat is None and principal and len(donnees) / (TAUX * 2) >= 1.2 and (panne or not deepgram.actif()):
        from neo import journal_vocal
        journal_vocal.noter(f"PERDU : ta phrase ({len(donnees) / (TAUX * 2):.1f} s de son) n'a pas pu être transcrite "
                            f"(connexion trop lente ou coupée)")
        evenements.emettre("avertissement", message="Je n'ai pas réussi à t'entendre (connexion internet lente) : "
                                                    "tu peux répéter ?")
    return resultat


def _decouper(donnees, max_s=11, min_s=6):
    """Coupe un long son en morceaux de 6 à 11 s, chacun à l'endroit le plus calme (entre deux mots)."""
    octets_s, pas = TAUX * 2, PAQUET * 2
    morceaux = []
    while len(donnees) > max_s * octets_s:
        debut, fin = min_s * octets_s, max_s * octets_s
        coupe = min(range(debut, fin - pas, pas), key=lambda i: audioop.rms(donnees[i:i + pas], 2))
        morceaux.append(donnees[:coupe + pas // 2])
        donnees = donnees[coupe + pas // 2:]
    return morceaux + [donnees]


def _reconnaitre_google(reconnaisseur, donnees):
    audio = sr.AudioData(donnees, TAUX, 2)
    try:
        resultat = reconnaisseur.recognize_google(audio, language="fr-FR", endpoint=ADRESSE_GOOGLE, show_all=True)
    except sr.UnknownValueError:
        return None   # Google n'a rien compris (bruit, toux...)
    if not isinstance(resultat, dict) or not resultat.get("alternative"):
        return None
    meilleure = resultat["alternative"][0]
    if not meilleure.get("transcript"):
        return None
    alternatives = [a["transcript"] for a in resultat["alternative"][1:6] if a.get("transcript")]
    return meilleure["transcript"], meilleure.get("confidence"), alternatives


class _Ebauche:
    """Ce que tu as dit jusqu'à ta dernière petite pause, transcrit en avance (pendant que tu te tais)."""

    def __init__(self, donnees, sur_pause, sur_reprise, ecoute=None):
        self.valide = True            # passe à False dès que tu reprends la parole
        self.resultat = None
        self.ecoute = ecoute          # l'écoute en direct (deepgram.Ecoute), s'il y en a une
        self.force = _force(donnees)
        self._fil = threading.Thread(target=self._transcrire, args=(donnees, sur_pause, sur_reprise), daemon=True)
        self._fil.start()

    def _transcrire(self, donnees, sur_pause, sur_reprise):
        try:
            if self.ecoute is not None and not self.ecoute.erreur():
                self.resultat = self.ecoute.vider(2.0)
            if self.resultat is None:
                self.resultat = _reconnaitre(_reconnaisseur, donnees)
        except Exception:             # Google injoignable : on refera la transcription à la fin
            self.resultat = None
        if self.valide and self.resultat and sur_pause:
            try:
                sur_pause(*self.resultat, self.force)  # Néo commence à réfléchir (sans rien dire ni faire)
                if not self.valide and sur_reprise:
                    sur_reprise()     # tu as repris la parole pendant ce temps : on jette tout de suite
            except Exception:
                pass

    def attendre(self):
        self._fil.join(timeout=12)
        return self.resultat


# Pour le chronomètre de latence (neo/chrono.py) : quand ta dernière phrase s'est vraiment terminée (dernier son
# de ta voix) et quand sa transcription a été prête (horloge time.monotonic)
fin_voix = None
transcrit_a = None
_numeros = itertools.count(1)


class _Direct:
    """La transcription en direct : pendant que tu parles, ce que tu as déjà dit part régulièrement chez Deepgram
    et s'affiche sous l'avatar (événement « transcription_direct »). Une seule demande à la fois."""

    def __init__(self):
        self.actif, self.en_cours, self.dernier, self.texte = True, False, 0.0, ""
        self.attente = config.TRANSCRIPTION_DIRECTE_PAS

    def proposer(self, paquets, duree):
        if (not config.TRANSCRIPTION_DIRECTE or self.en_cours or not deepgram.actif()
                or duree - self.dernier < (config.TRANSCRIPTION_DIRECTE_PAS if duree < 20 else 3) or duree > 120):
            return
        if deepgram.debit is not None and deepgram.debit < 40 and duree - self.dernier < self.attente:
            return                             # connexion lente : on espace (la phrase finale passe avant)
        self.dernier, self.en_cours = duree, True
        threading.Thread(target=self._transcrire, args=(b"".join(paquets),), daemon=True).start()

    def _transcrire(self, donnees):
        debut = time.monotonic()
        try:
            resultat = deepgram.transcrire(donnees, TAUX)
        except RuntimeError:
            resultat = None
        finally:
            self.en_cours = False
            self.attente = max(config.TRANSCRIPTION_DIRECTE_PAS, 2 * (time.monotonic() - debut))
        if self.actif and resultat and resultat[0] != self.texte:
            self.texte = resultat[0]
            evenements.emettre("transcription_direct", texte=resultat[0])

    def fermer(self, effacer=False):
        self.actif = False
        if effacer and self.texte:
            evenements.emettre("transcription_direct", texte="")


def _limite_silence(ebauche, paquets_pause, duree_paquet):
    """Combien de paquets de silence terminent ta phrase. Avec Deepgram (qui ponctue), on regarde l'ébauche :
    une phrase qui a l'air finie se termine plus vite, une phrase inachevée te laisse plus de temps."""
    if ebauche is None or ebauche.resultat is None or not deepgram.actif():
        return paquets_pause
    texte = ebauche.resultat[0].strip()
    if texte.endswith(("?", ".", "!")) and not phrase_inachevee(texte):
        return int(math.ceil(apprentissage_voix.silence_fin_rapide() / duree_paquet))   # adapté à ton rythme
    return int(math.ceil(config.SILENCE_FIN_LONGUE / duree_paquet))


def _ecouter_phrase(delai, duree_max, sur_pause=None, sur_reprise=None, reveil=None):
    """Comme reconnaisseur.listen + Google, mais en surveillant tes petites pauses.

    À chaque pause d'au moins config.SILENCE_ANTICIPATION seconde, ce que tu as déjà dit part chez Google
    (et sur_pause(texte, confiance, autres versions, volume) est appelé) ; si tu reprends la parole, sur_reprise() est appelé et l'ébauche
    est jetée. Si ta phrase s'arrête vraiment à cette pause, sa transcription est réutilisée : pas besoin
    de rappeler Google, on gagne du temps.
    """
    global derniere_confiance, dernieres_alternatives, derniere_force, derniere_hauteur, fin_voix, transcrit_a
    derniere_confiance, dernieres_alternatives, derniere_force, derniere_hauteur = None, [], None, None
    r = _reconnaisseur
    duree_paquet = PAQUET / TAUX
    paquets_pause = int(math.ceil(r.pause_threshold / duree_paquet))
    paquets_phrase = int(math.ceil(r.phrase_threshold / duree_paquet))
    paquets_bord = int(math.ceil(r.non_speaking_duration / duree_paquet))
    paquets_ebauche = int(math.ceil(config.SILENCE_ANTICIPATION / duree_paquet))

    def ajuster(energie):
        if r.dynamic_energy_threshold:
            amorti = r.dynamic_energy_adjustment_damping ** duree_paquet
            r.energy_threshold = r.energy_threshold * amorti + energie * r.dynamic_energy_ratio * (1 - amorti)

    _flux.demarrer()
    ecoule = 0.0
    while True:
        # 1) On attend que tu commences à parler (en gardant un petit bout de silence avant)
        paquets = collections.deque()
        while True:
            ecoule += duree_paquet
            if delai and ecoule > delai:
                return None
            if reveil is not None and reveil.is_set():
                return None                    # (raccourci clavier : on arrête d'attendre)
            bloc = _flux.lire(PAQUET)
            paquets.append(bloc)
            if len(paquets) > paquets_bord:
                paquets.popleft()
            energie = audioop.rms(bloc, 2)
            if energie > r.energy_threshold:
                break
            ajuster(energie)
        paquets = list(paquets)

        # 2 bis) Flux (Deepgram) : la fin de ta phrase est décidée au sens de ce que tu dis
        if deepgram.flux_actif():
            try:
                return _ecouter_flux(paquets, duree_max, sur_pause, sur_reprise)
            except RuntimeError:
                pass                           # Flux injoignable : écoute classique, avec le son déjà reçu

        # 2) On enregistre jusqu'à un vrai silence, en préparant une ébauche à chaque petite pause
        debut, en_pause, compte, ebauche = ecoule, 0, 0, None
        voix_forte = []                        # le volume de ta voix dans cette phrase
        direct = _Direct()
        ecoute = None
        if deepgram.direct_actif():
            def afficher(texte, _vu=[""]):
                if texte != _vu[0] and direct.actif:
                    _vu[0] = direct.texte = texte
                    evenements.emettre("transcription_direct", texte=texte)
            try:
                ecoute = deepgram.Ecoute(sur_texte=afficher)
                ecoute.envoyer(b"".join(paquets))        # le début de ta phrase, déjà enregistré
            except RuntimeError:
                ecoute = None
        while True:
            ecoule += duree_paquet
            if duree_max and ecoule - debut > duree_max:
                break
            bloc = _flux.lire(PAQUET)
            paquets.append(bloc)
            compte += 1
            if ecoute is not None:
                ecoute.envoyer(bloc)
            energie = audioop.rms(bloc, 2)
            # Le silence se juge aussi par rapport à ta voix : un bruit de fond bien plus faible que toi
            # (télé, ventilateur) ne doit pas empêcher ta phrase de se terminer
            seuil = r.energy_threshold
            if len(voix_forte) >= 5:
                tries = sorted(voix_forte)
                seuil = max(seuil, tries[len(tries) * 7 // 10] * config.SILENCE_RELATIF)
            if energie > seuil:
                voix_forte.append(energie)
                if en_pause and compte - en_pause >= paquets_phrase:     # tu reprends après une pause : ton rythme
                    finie = (ebauche is not None and ebauche.resultat is not None
                             and ebauche.resultat[0].strip().endswith(("?", ".", "!")))
                    apprentissage_voix.noter_pause(en_pause * duree_paquet, apres_fin_apparente=finie)
                en_pause = 0
                if ebauche is not None:        # tu reprends : l'ébauche ne vaut plus rien
                    ebauche.valide = False
                    ebauche = None
                    if sur_reprise:
                        sur_reprise()
            else:
                en_pause += 1
            if en_pause > _limite_silence(ebauche, paquets_pause, duree_paquet):
                break
            if en_pause == 0 and ecoute is None:
                direct.proposer(paquets, compte * duree_paquet)
            ajuster(energie)
            if (config.ANTICIPATION and ebauche is None and en_pause == paquets_ebauche
                    and compte - en_pause >= paquets_phrase * 2):
                garder = len(paquets) - max(0, en_pause - paquets_bord)
                ebauche = _Ebauche(b"".join(paquets[:garder]), sur_pause, sur_reprise, ecoute)
        if compte - en_pause >= paquets_phrase:
            direct.fermer()
            break                              # assez long pour être une phrase (sinon : un clic, on recommence)
        direct.fermer(effacer=True)
        if ecoute is not None:
            ecoute.fermer()
        if ebauche is not None:
            ebauche.valide = False
            if sur_reprise:
                sur_reprise()

    fin_voix = time.monotonic() - en_pause * duree_paquet
    for _ in range(max(0, en_pause - paquets_bord)):
        paquets.pop()                          # on retire le long silence de la fin
    donnees = b"".join(paquets)
    _mesurer(donnees)
    resultat = ebauche.attendre() if ebauche is not None else None
    if resultat is None and ecoute is not None:   # l'écoute en direct : le texte est déjà presque prêt
        erreur = ecoute.erreur()
        resultat = None if erreur else ecoute.vider(1.5)
        if erreur and erreur != "connexion fermée":
            deepgram._direct_en_panne(erreur[:100])
    if ecoute is not None:
        ecoute.fermer()
    if resultat is None:                       # pas d'ébauche (ou elle a échoué) : transcription normale
        resultat = _reconnaitre(r, donnees, principal=True)
    transcrit_a = time.monotonic()
    if resultat is None:
        return None
    texte, derniere_confiance, dernieres_alternatives = resultat
    return texte


def _ecouter_flux(paquets, duree_max, sur_pause, sur_reprise):
    """Ta phrase écoutée en direct par Flux (voir deepgram.Tour). Renvoie le texte, ou None (bruit, toux...)."""
    global derniere_confiance, dernieres_alternatives, derniere_force
    duree_paquet = PAQUET / TAUX
    tout = list(paquets)

    def ebauche(texte, confiance):
        if sur_pause and config.ANTICIPATION:
            threading.Thread(target=sur_pause, args=(texte, confiance, [], _force(b"".join(tout))),
                             daemon=True).start()

    tour = deepgram.Tour(ebauche, sur_reprise)
    try:
        tour.envoyer(b"".join(paquets))         # le début de ta phrase, déjà enregistré
        ecoule, silence = 0.0, 0.0
        seuil = _reconnaisseur.energy_threshold
        while not tour.fini.is_set():
            bloc = _flux.lire(PAQUET)
            tout.append(bloc)
            tour.envoyer(bloc)
            ecoule += duree_paquet
            silence = 0.0 if audioop.rms(bloc, 2) > seuil else silence + duree_paquet
            if duree_max and ecoule > duree_max:
                break
            if not tour.commence.is_set() and silence > 2.5:
                break                          # un bruit, pas une phrase : Flux n'a rien entendu
            if silence > 8:
                break                          # sécurité : Flux aurait dû conclure depuis longtemps
        tour.fini.wait(1.5)                    # la dernière réponse de Flux
    finally:
        tour.fermer()
    if tour.erreur() and not tour.texte:
        deepgram._flux_en_panne(tour.erreur())
        raise RuntimeError(tour.erreur())
    global fin_voix
    fin_voix = time.monotonic() - silence
    _mesurer(b"".join(tout))
    derniere_confiance, dernieres_alternatives = tour.confiance, []
    return tour.texte or None


def ecouter(delai=None, duree_max=config.DUREE_MAX_PHRASE, sur_pause=None, sur_reprise=None, reveil=None):
    """Attend que tu parles, enregistre ta phrase et renvoie le texte (ou None si rien compris).

    delai     : secondes d'attente maximum avant que tu commences à parler (None = sans limite)
    duree_max : durée maximum d'une phrase, en secondes

    Si la phrase semble inachevée (« je voudrais que tu... euh »), on attend la suite et on recolle.
    sur_pause / sur_reprise : voir _ecouter_phrase (Néo réfléchit pendant tes petites pauses).
    """
    global derniere_confiance, dernieres_alternatives, derniere_force, derniere_hauteur
    texte = _ecouter_phrase(delai, duree_max, sur_pause, sur_reprise, reveil)
    confiance, alternatives, force, hauteur = derniere_confiance, dernieres_alternatives, derniere_force, derniere_hauteur
    for _ in range(5):                   # 5 reprises au maximum
        if not texte or not phrase_inachevee(texte):
            break
        if sur_reprise:
            sur_reprise()                # la phrase continue : une éventuelle ébauche ne vaut plus rien
        suite = _transcrire(_reconnaisseur, config.DELAI_SUITE_PHRASE, duree_max)
        if not suite:
            break                        # tu n'as pas repris : on garde ce qu'on a
        alternatives = [f"{a} {suite}" for a in alternatives] + [f"{texte} {a}" for a in dernieres_alternatives]
        texte = f"{texte} {suite}"
        if confiance is not None and derniere_confiance is not None:
            confiance = min(confiance, derniere_confiance)
    derniere_confiance, dernieres_alternatives = confiance, alternatives[:5]
    derniere_force = max(f for f in (force, derniere_force) if f) if (force or derniere_force) else None
    derniere_hauteur = hauteur or derniere_hauteur
    global derniere_phrase
    derniere_phrase = texte or derniere_phrase
    return texte


# Mots qui, en fin de phrase, montrent qu'elle n'est pas finie (tu réfléchis)
MOTS_DE_SUITE = {
    "et", "ou", "mais", "donc", "car", "puis", "alors", "parce", "comme", "si", "que", "qu", "qui", "dont",
    "de", "du", "des", "d", "le", "la", "les", "l", "un", "une", "au", "aux", "à", "en", "pour", "par", "avec",
    "sans", "sur", "sous", "dans", "chez", "vers", "entre", "mon", "ma", "mes", "ton", "ta", "tes", "son", "sa",
    "ses", "notre", "nos", "votre", "vos", "leur", "leurs", "ce", "cet", "cette", "ces", "je", "j", "tu", "il",
    "elle", "on", "nous", "vous", "ils", "elles", "me", "m", "te", "t", "se", "s", "y", "euh", "heu", "hum",
    "hmm", "ben", "bah", "bref", "genre", "enfin", "aussi", "très", "plus", "moins", "quand", "lorsque",
    "est-ce", "quel", "quelle", "quels", "quelles", "faut", "veux", "voudrais", "aimerais", "peux", "pourrais",
}


def phrase_inachevee(texte):
    mots = texte.lower().replace("’", "'").replace("'", " ").split()
    return bool(mots) and mots[-1].strip(" ,.!?…") in MOTS_DE_SUITE


def guetter(neo_parle=True):
    """Écoute un court instant pendant que Néo parle ou réfléchit (pour « stop », « Néo, ... »).
    Quand Néo se tait (il réfléchit), on écoute aussi finement que d'habitude : tu continues peut-être ta phrase."""
    if neo_parle and not config.CASQUE:   # (avec un casque, le micro n'entend pas sa voix)
        _guetteur.energy_threshold = max(_guetteur.energy_threshold, _reconnaisseur.energy_threshold * 1.3)
    else:
        _guetteur.energy_threshold = _reconnaisseur.energy_threshold
    # Tranches courtes : ton « stop » n'est pas noyé dans une longue phrase de Néo
    return _transcrire(_guetteur, 1.5, 1.8 if neo_parle else 2.5)


def toutes_les_versions(texte):
    """La meilleure transcription de la dernière phrase, puis les autres possibilités de Google."""
    return [texte] + [a for a in dernieres_alternatives if a and a != texte]
