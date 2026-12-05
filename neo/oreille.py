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


# Le « guetteur » : écoute pendant que Néo parle, pour entendre « stop ». Il a son propre seuil
# (la voix de Néo dans les haut-parleurs ne doit pas dérégler l'oreille principale).
_guetteur = sr.Recognizer()
_guetteur.pause_threshold = 0.5
_guetteur.non_speaking_duration = 0.3
_guetteur.operation_timeout = 5


def _transcrire(reconnaisseur, delai, duree_max):
    try:
        with _Micro() as micro:
            audio = reconnaisseur.listen(micro, timeout=delai, phrase_time_limit=duree_max)
    except sr.WaitTimeoutError:
        return None   # personne n'a parlé à temps

    try:
        return reconnaisseur.recognize_google(audio, language="fr-FR", endpoint=ADRESSE_GOOGLE)
    except sr.UnknownValueError:
        return None   # Google n'a rien compris (bruit, toux...)


def ecouter(delai=None, duree_max=config.DUREE_MAX_PHRASE):
    """Attend que tu parles, enregistre ta phrase et renvoie le texte (ou None si rien compris).

    delai     : secondes d'attente maximum avant que tu commences à parler (None = sans limite)
    duree_max : durée maximum d'une phrase, en secondes

    Si la phrase semble inachevée (« je voudrais que tu... euh »), on attend la suite et on recolle.
    """
    texte = _transcrire(_reconnaisseur, delai, duree_max)
    for _ in range(5):                   # 5 reprises au maximum
        if not texte or not phrase_inachevee(texte):
            break
        suite = _transcrire(_reconnaisseur, config.DELAI_SUITE_PHRASE, duree_max)
        if not suite:
            break                        # tu n'as pas repris : on garde ce qu'on a
        texte = f"{texte} {suite}"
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


def guetter():
    """Écoute un court instant pendant que Néo parle ou réfléchit (pour « stop », « Néo, ... »)."""
    _guetteur.energy_threshold = max(_guetteur.energy_threshold, _reconnaisseur.energy_threshold * 1.3)
    return _transcrire(_guetteur, 1.5, 4)
