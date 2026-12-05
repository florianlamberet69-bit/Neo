"""L'oreille de Néo : écoute le micro et transforme ta voix en texte (grâce à Google).

Le micro reste ouvert en continu et tout le son est mis en réserve : pendant que Google transcrit
une phrase, la suite est gardée, rien n'est perdu (avant, on fermait et rouvrait le micro).
"""
import collections
import threading

import sounddevice as sd
import speech_recognition as sr

from neo import config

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
        with self._signal:
            self._paquets.append(bytes(donnees))
            self._signal.notify()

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


def _transcrire(reconnaisseur, delai, duree_max):
    global derniere_confiance
    derniere_confiance = None
    try:
        with _Micro() as micro:
            audio = reconnaisseur.listen(micro, timeout=delai, phrase_time_limit=duree_max)
    except sr.WaitTimeoutError:
        return None   # personne n'a parlé à temps

    try:
        resultat = reconnaisseur.recognize_google(audio, language="fr-FR", endpoint=ADRESSE_GOOGLE, show_all=True)
    except sr.UnknownValueError:
        return None   # Google n'a rien compris (bruit, toux...)
    if not isinstance(resultat, dict) or not resultat.get("alternative"):
        return None
    meilleure = resultat["alternative"][0]
    derniere_confiance = meilleure.get("confidence")
    return meilleure.get("transcript") or None


def ecouter(delai=None, duree_max=config.DUREE_MAX_PHRASE):
    """Attend que tu parles, enregistre ta phrase et renvoie le texte (ou None si rien compris).

    delai     : secondes d'attente maximum avant que tu commences à parler (None = sans limite)
    duree_max : durée maximum d'une phrase, en secondes

    Si la phrase semble inachevée (« je voudrais que tu... euh »), on attend la suite et on recolle.
    """
    global derniere_confiance
    texte = _transcrire(_reconnaisseur, delai, duree_max)
    confiance = derniere_confiance
    for _ in range(5):                   # 5 reprises au maximum
        if not texte or not phrase_inachevee(texte):
            break
        suite = _transcrire(_reconnaisseur, config.DELAI_SUITE_PHRASE, duree_max)
        if not suite:
            break                        # tu n'as pas repris : on garde ce qu'on a
        texte = f"{texte} {suite}"
        if confiance is not None and derniere_confiance is not None:
            confiance = min(confiance, derniere_confiance)
    derniere_confiance = confiance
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
    if neo_parle:
        _guetteur.energy_threshold = max(_guetteur.energy_threshold, _reconnaisseur.energy_threshold * 1.3)
    else:
        _guetteur.energy_threshold = _reconnaisseur.energy_threshold
    return _transcrire(_guetteur, 1.5, 2.5)
