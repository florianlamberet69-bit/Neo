"""L'oreille de Néo : écoute le micro et transforme ta voix en texte (grâce à Google)."""
import sounddevice as sd
import speech_recognition as sr

from neo import config

# Adresse sécurisée (https) : ta voix voyage chiffrée jusqu'à Google
ADRESSE_GOOGLE = "https://www.google.com/speech-api/v2/recognize"


class _Micro(sr.AudioSource):
    """Adaptateur : relie le micro (lu par sounddevice) à SpeechRecognition."""
    SAMPLE_RATE = 16000   # 16 000 mesures du son par seconde : largement assez pour la voix
    SAMPLE_WIDTH = 2      # chaque mesure tient sur 2 octets
    CHUNK = 1024          # on lit le son par petits paquets de 1024 mesures

    def __init__(self):
        self.stream = None

    def __enter__(self):
        # On ouvre le micro seulement pendant l'écoute
        self._flux = sd.RawInputStream(samplerate=self.SAMPLE_RATE, channels=1,
                                       dtype="int16", blocksize=self.CHUNK)
        self._flux.start()
        self.stream = self
        return self

    def read(self, taille):
        donnees, _debordement = self._flux.read(taille)
        return bytes(donnees)

    def __exit__(self, *details):
        # On referme le micro dès que l'écoute est finie
        self._flux.stop()
        self._flux.close()
        self.stream = None


_reconnaisseur = sr.Recognizer()
_reconnaisseur.pause_threshold = config.SILENCE_FIN_PHRASE   # secondes de silence = fin de ta phrase
_reconnaisseur.operation_timeout = 10   # Google a 10 s pour répondre, sinon on passe à la suite (jamais bloqué)


def calibrer():
    """Mesure le bruit de fond de la pièce pendant 1 seconde (à faire au démarrage, en silence)."""
    with _Micro() as micro:
        _reconnaisseur.adjust_for_ambient_noise(micro, duration=1)


def ecouter(delai=None, duree_max=config.DUREE_MAX_PHRASE):
    """Attend que tu parles, enregistre ta phrase et renvoie le texte (ou None si rien compris).

    delai     : secondes d'attente maximum avant que tu commences à parler (None = sans limite)
    duree_max : durée maximum d'une phrase, en secondes
    """
    try:
        with _Micro() as micro:
            audio = _reconnaisseur.listen(micro, timeout=delai, phrase_time_limit=duree_max)
    except sr.WaitTimeoutError:
        return None   # personne n'a parlé à temps

    try:
        return _reconnaisseur.recognize_google(audio, language="fr-FR", endpoint=ADRESSE_GOOGLE)
    except sr.UnknownValueError:
        return None   # Google n'a rien compris (bruit, toux...)
