"""La transcription par Deepgram (modèle Nova-3, en français) : plus précise que le service gratuit de Google.

Il faut une clé dans le fichier .env : DEEPGRAM_API_KEY=... (créée sur deepgram.com).
Ton vocabulaire (Néo, Ange, Earine...) lui est donné à chaque phrase : il les reconnaît bien mieux.
Si Deepgram ne répond pas (pas de clé, pas de réseau, crédit épuisé), Néo repasse tout seul sur Google.
"""
import io
import json
import os
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

from datetime import date

from neo import config, journal_vocal, memoire, vocabulaire

ADRESSE = "https://api.deepgram.com/v1/listen"
MOTS_CLES_FIXES = ["Néo"]          # toujours donnés à Deepgram
MOTS_CLES_MAX = 50                 # Deepgram conseille 20 à 50 mots-clés au maximum

_panne_jusqua = 0.0                # après une erreur, on laisse Deepgram tranquille un moment (Google prend le relais)
_verrou = threading.Lock()


# --- Le compteur : ce qui est envoyé à Deepgram, ce mois-ci et depuis le début ---

FICHIER_COMPTEUR = config.DOSSIER_DATA / "consommation_deepgram.json"
_verrou_compteur = threading.Lock()


def _compter(**ajouts):
    """Ajoute au compteur (secondes de son transcrites, caractères dits par une voix Deepgram...)."""
    mois = date.today().strftime("%Y-%m")
    with _verrou_compteur:
        compteur = memoire._lire(FICHIER_COMPTEUR)
        compteur = compteur if isinstance(compteur, dict) else {}
        if compteur.get("mois") != mois:
            compteur["mois"], compteur["ce_mois"] = mois, {}
        for periode in ("ce_mois", "total"):
            totaux = compteur.setdefault(periode, {})
            for nom, valeur in ajouts.items():
                totaux[nom] = round(totaux.get(nom, 0) + valeur, 2)
        memoire._ecrire(FICHIER_COMPTEUR, compteur)


def _dollars(t):
    prix = config.PRIX_DEEPGRAM
    return (t.get("secondes_transcrites", 0) / 60 * prix["transcription_min"]
            + t.get("secondes_mots_cles", 0) / 60 * prix["mots_cles_min"]
            + t.get("secondes_flux", 0) / 60 * prix["flux_min"]
            + t.get("caracteres_voix", 0) / 1000 * prix["voix_1000_car"])


def resume():
    """Pour l'interface : minutes transcrites, caractères dits, coût du mois, crédit offert restant (estimé)."""
    compteur = memoire._lire(FICHIER_COMPTEUR)
    compteur = compteur if isinstance(compteur, dict) else {}
    mois = compteur.get("ce_mois", {}) if compteur.get("mois") == date.today().strftime("%Y-%m") else {}
    total = compteur.get("total", {})
    return {
        "active": bool(cle()) and config.TRANSCRIPTION == "deepgram",
        "minutes": round((mois.get("secondes_transcrites", 0) + mois.get("secondes_flux", 0)) / 60, 1),
        "caracteres": int(mois.get("caracteres_voix", 0)),
        "dollars_mois": round(_dollars(mois), 4),
        "credit_restant": round(max(0.0, config.CREDIT_DEEPGRAM - _dollars(total)), 2),
    }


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


def parler(texte, modele, destination, vitesse=1.0):
    """Fabrique le MP3 d'une phrase avec une voix Deepgram (Aura-2). Lève RuntimeError en cas de panne."""
    # (les voix françaises Aura-2 n'acceptent pas de réglage de vitesse : « vitesse » est ignorée)
    parametres = {"model": modele, "encoding": "mp3", "bit_rate": "48000"}
    requete = urllib.request.Request(
        f"https://api.deepgram.com/v1/speak?{urllib.parse.urlencode(parametres)}",
        data=json.dumps({"text": texte[:2000]}).encode("utf-8"), method="POST",
        headers={"Authorization": f"Token {cle()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete, timeout=15) as reponse:
            audio = reponse.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"voix Deepgram : erreur {e.code} {e.read()[:200]!r}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise RuntimeError(f"voix Deepgram : {e}") from e
    if not audio:
        raise RuntimeError("voix Deepgram : audio vide")
    _compter(caracteres_voix=len(texte[:2000]))
    with open(destination, "wb") as f:
        f.write(audio)


# --- Flux : la fin de ta phrase est décidée par le SENS de ce que tu dis, pas seulement par un silence ---
#
# « Est-ce que l'homme deviendra... » n'est pas finie, même après une pause ; « Quelle heure est-il ? » l'est
# tout de suite. Le son n'est envoyé à Deepgram que pendant que tu parles (facturé à la seconde).

ADRESSE_FLUX = "wss://api.deepgram.com/v2/listen"
_flux_panne_jusqua = 0.0


def flux_actif():
    return (config.TRANSCRIPTION == "deepgram" and config.FLUX and bool(cle())
            and time.monotonic() >= _flux_panne_jusqua)


def _flux_en_panne(message):
    global _flux_panne_jusqua
    _flux_panne_jusqua = time.monotonic() + 120
    journal_vocal.noter(f"FLUX indisponible ({message}) : écoute classique pendant 2 minutes")


class Tour:
    """Une phrase écoutée en direct par Flux.

    envoyer(son) pendant que tu parles ; les événements arrivent tout seuls :
    - sur_ebauche(texte, confiance) : Flux pense que tu as fini (Néo peut commencer à préparer sa réponse)
    - sur_reprise() : finalement tu continues
    fini (Event) passe à True à la vraie fin de ta phrase ; texte / confiance contiennent alors le résultat.
    """

    def __init__(self, sur_ebauche=None, sur_reprise=None):
        from websockets.sync.client import connect
        parametres = [("model", config.FLUX_MODELE), ("encoding", "linear16"), ("sample_rate", "16000"),
                      ("language_hint", "fr"), ("eot_threshold", str(config.FLUX_FIN)),
                      ("eager_eot_threshold", str(config.FLUX_EBAUCHE)), ("eot_timeout_ms", "5000")]
        parametres += [("keyterm", m) for m in _mots_cles()]
        self.sur_ebauche, self.sur_reprise = sur_ebauche, sur_reprise
        self.commence = threading.Event()        # Flux a entendu le début de ta phrase
        self.fini = threading.Event()
        self.texte, self.confiance = "", None
        self._erreur = None
        self._octets = 0                         # pour le compteur
        try:
            self._ws = connect(f"{ADRESSE_FLUX}?{urllib.parse.urlencode(parametres)}",
                               additional_headers={"Authorization": f"Token {cle()}"},
                               open_timeout=4, close_timeout=1, max_size=2 ** 22)
        except Exception as e:                   # pas de réseau, clé refusée...
            _flux_en_panne(str(e)[:100])
            raise RuntimeError(str(e)) from e
        self._fil = threading.Thread(target=self._recevoir, daemon=True)
        self._fil.start()

    @staticmethod
    def _lire(message):
        mots = message.get("words") or []
        notes = [m.get("confidence") for m in mots if isinstance(m, dict) and isinstance(m.get("confidence"), (int, float))]
        return (message.get("transcript") or "").strip(), (sum(notes) / len(notes) if notes else None)

    def _recevoir(self):
        try:
            for brut in self._ws:
                if not isinstance(brut, str):
                    continue
                try:
                    message = json.loads(brut)
                except ValueError:
                    continue
                if message.get("type") == "Error" or message.get("type") == "error":
                    self._erreur = str(message)[:200]
                    break
                if message.get("type") != "TurnInfo":
                    continue
                evenement = message.get("event")
                texte, confiance = self._lire(message)
                if evenement == "StartOfTurn":
                    self.commence.set()
                elif evenement == "Update" and texte:
                    self.commence.set()
                    self.texte, self.confiance = texte, confiance
                elif evenement == "EagerEndOfTurn" and texte:
                    self.texte, self.confiance = texte, confiance
                    if self.sur_ebauche:
                        self.sur_ebauche(texte, confiance)
                elif evenement == "TurnResumed":
                    if self.sur_reprise:
                        self.sur_reprise()
                elif evenement == "EndOfTurn":
                    self.texte, self.confiance = texte or self.texte, confiance or self.confiance
                    break
        except Exception as e:
            self._erreur = str(e)[:200]
        finally:
            self.fini.set()

    def envoyer(self, son):
        if self.fini.is_set():
            return
        try:
            self._ws.send(son)
            self._octets += len(son)
        except Exception as e:
            self._erreur = str(e)[:200]
            self.fini.set()

    def erreur(self):
        return self._erreur

    def fermer(self):
        try:
            self._ws.close()
        except Exception:
            pass
        if self._octets:
            _compter(secondes_flux=self._octets / 32000)
            self._octets = 0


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
    secondes = len(donnees) / (taux * largeur)
    _compter(secondes_transcrites=secondes, secondes_mots_cles=secondes if _mots_cles() else 0)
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
