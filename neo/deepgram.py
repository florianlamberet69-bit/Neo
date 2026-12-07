"""La transcription par Deepgram (modèle Nova-3, en français) : plus précise que le service gratuit de Google.

Il faut une clé dans le fichier .env : DEEPGRAM_API_KEY=... (créée sur deepgram.com).
Ton vocabulaire (Néo, Ange, Earine...) lui est donné à chaque phrase : il les reconnaît bien mieux.
Si Deepgram ne répond pas (pas de clé, pas de réseau, crédit épuisé), Néo repasse tout seul sur Google.
"""
import audioop
import collections
import http.client
import io
import json
import os
import queue
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

from datetime import date

from neo import config, journal_vocal, memoire, vocabulaire

ADRESSE = "https://api.deepgram.com/v1/listen"
MOTS_CLES_FIXES = ["Néo", "onglet", "bibliothèque"]   # toujours donnés à Deepgram
MOTS_CLES_MAX = 50                 # Deepgram conseille 20 à 50 mots-clés au maximum

_panne_jusqua = 0.0                # après une erreur, on laisse Deepgram tranquille un moment (Google prend le relais)
PAUSE_APRES_PANNE = 20             # secondes sur Google après une panne (on réessaie Deepgram ensuite)
_verrou = threading.Lock()
_connexions = threading.local()    # une connexion HTTPS gardée ouverte par fil : pas de nouvelle poignée de main à chaque phrase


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
    lieu = getattr(config, "LIEU", None)
    if isinstance(lieu, dict) and lieu.get("nom"):
        mots.append(lieu["nom"])                       # ta ville (« Munster », entendu « Minsters »)
    try:
        from neo import apprentissage_voix
        appris = apprentissage_voix.lexique()
    except Exception:
        appris = []
    for voulu in [c["voulu"] for c in vocabulaire.charger()] + appris:
        voulu = voulu.strip()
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
        _panne_jusqua = time.monotonic() + PAUSE_APRES_PANNE
    if premiere:
        journal_vocal.noter(f"DEEPGRAM indisponible ({message}) : Google prend le relais {PAUSE_APRES_PANNE} s")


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


# --- L'écoute en direct : Nova-3 en continu (websocket) ---
#
# Le son part pendant que tu parles ; Deepgram renvoie le texte au fil de l'eau (provisoire, puis définitif).
# « Finalize » à une pause ou à la fin : il termine tout de suite ce qu'il a reçu (≈ 0,3 s).

ADRESSE_DIRECT = "wss://api.deepgram.com/v1/listen"
_direct_panne_jusqua = 0.0


def direct_actif():
    return (getattr(config, "ECOUTE_EN_DIRECT", False) and actif()
            and time.monotonic() >= _direct_panne_jusqua)


def _direct_en_panne(message):
    global _direct_panne_jusqua
    _direct_panne_jusqua = time.monotonic() + 120
    journal_vocal.noter(f"ÉCOUTE EN DIRECT indisponible ({message}) : écoute classique pendant 2 minutes")


class Ecoute:
    """Une phrase écoutée en direct par Nova-3. envoyer(son) pendant que tu parles (16 kHz, 16 bits) ;
    vider() = « termine ce que tu as reçu » et renvoie (texte, confiance, []) ou None ; fermer() à la fin.
    sur_texte(texte) : le texte provisoire, à chaque nouveauté (pour l'afficher sous l'avatar)."""

    def __init__(self, sur_texte=None):
        from websockets.sync.client import connect
        self.taux = 8000 if (debit is not None and debit < 12) else 16000   # connexion lente : qualité téléphone
        parametres = [("model", config.DEEPGRAM_MODELE), ("language", "fr"), ("smart_format", "true"),
                      ("punctuate", "true"), ("interim_results", "true"), ("diarize", "true"),
                      ("encoding", "mulaw"), ("sample_rate", str(self.taux)), ("channels", "1")]
        parametres += [("keyterm", m) for m in _mots_cles()]
        self.sur_texte = sur_texte
        self._definitifs = []             # les morceaux terminés (alternatives Deepgram, avec les mots)
        self._provisoire = ""
        self._vide = threading.Event()    # réponse au dernier « Finalize » reçue
        self._fini = threading.Event()
        self._erreur = None
        self._etat_conversion = None
        self._secondes = 0.0
        self._envoi = threading.Lock()
        try:
            self._ws = connect(f"{ADRESSE_DIRECT}?{urllib.parse.urlencode(parametres)}",
                               additional_headers={"Authorization": f"Token {cle()}"},
                               open_timeout=3, close_timeout=1, max_size=2 ** 22)
        except Exception as e:
            _direct_en_panne(str(e)[:100])
            raise RuntimeError(str(e)) from e
        threading.Thread(target=self._recevoir, daemon=True, name="ecoute-directe").start()

    def _recevoir(self):
        try:
            for brut in self._ws:
                if not isinstance(brut, str):
                    continue
                try:
                    message = json.loads(brut)
                except ValueError:
                    continue
                if message.get("type") != "Results":
                    continue
                try:
                    alternative = message["channel"]["alternatives"][0]
                except (KeyError, IndexError, TypeError):
                    alternative = {}
                texte = (alternative.get("transcript") or "").strip()
                if message.get("is_final"):
                    if texte and self._definitifs:
                        alternative = self._sans_doublon(alternative)
                        texte = (alternative.get("transcript") or "").strip()
                    if texte:
                        self._definitifs.append(alternative)
                    self._provisoire = ""
                else:
                    self._provisoire = texte
                if texte and self.sur_texte:
                    try:
                        self.sur_texte(self.texte(provisoire=True))
                    except Exception:
                        pass
                if message.get("from_finalize"):
                    self._vide.set()
        except Exception as e:
            self._erreur = str(e)[:200]
        finally:
            self._fini.set()
            self._vide.set()

    def _sans_doublon(self, alternative):
        """Un « Finalize » en plein mot : ce mot revient au début du morceau suivant (« mettre mettre »)."""
        simple = lambda m: re.sub(r"\W", "", (m or "").lower())
        avant = (self._definitifs[-1].get("transcript") or "").split()
        mots = (alternative.get("transcript") or "").split()
        if avant and mots and simple(avant[-1]) and simple(avant[-1]) == simple(mots[0]):
            return {**alternative, "transcript": " ".join(mots[1:]), "words": (alternative.get("words") or [])[1:]}
        return alternative

    def texte(self, provisoire=False):
        morceaux = [a.get("transcript", "").strip() for a in self._definitifs]
        if provisoire and self._provisoire:
            morceaux.append(self._provisoire)
        return " ".join(m for m in morceaux if m)

    def envoyer(self, son):
        if self._fini.is_set():
            return
        self._secondes += len(son) / 32000
        if self.taux == 8000:
            son, self._etat_conversion = audioop.ratecv(son, 2, 1, 16000, 8000, self._etat_conversion)
        try:
            with self._envoi:
                self._ws.send(audioop.lin2ulaw(son, 2))
        except Exception as e:
            self._erreur = str(e)[:200]
            self._fini.set()

    def erreur(self):
        return self._erreur if (self._erreur or not self._fini.is_set()) else "connexion fermée"

    def vider(self, attente=2.0):
        """Deepgram termine tout de suite ce qu'il a reçu. Renvoie (texte, confiance, []) ou None."""
        if not self._fini.is_set():
            self._vide.clear()
            try:
                with self._envoi:
                    self._ws.send(json.dumps({"type": "Finalize"}))
                self._vide.wait(attente)
            except Exception as e:
                self._erreur = str(e)[:200]
        return self.resultat()

    def resultat(self):
        if not self._definitifs:
            return None
        mots = [m for a in self._definitifs for m in (a.get("words") or [])]
        notes = [a.get("confidence") for a in self._definitifs if isinstance(a.get("confidence"), (int, float))]
        texte = _sans_autres_voix({"words": mots}) or self.texte()
        return texte, (min(notes) if notes else None), []

    def fermer(self):
        try:
            with self._envoi:
                self._ws.send(json.dumps({"type": "CloseStream"}))
        except Exception:
            pass
        try:
            self._ws.close()
        except Exception:
            pass
        if self._secondes:
            _compter(secondes_flux=self._secondes, secondes_mots_cles=self._secondes if _mots_cles() else 0)
            self._secondes = 0.0


def _fermer():
    c = getattr(_connexions, "c", None)
    _connexions.c = None
    if c is not None:
        try:
            c.close()
        except Exception:
            pass


def _envoyer(chemin, corps, entetes, timeout):
    """Envoie la requête sur la connexion gardée ouverte (rouverte si Deepgram l'a fermée entre-temps)."""
    c = getattr(_connexions, "c", None)
    if c is None:
        c = _connexions.c = http.client.HTTPSConnection("api.deepgram.com", timeout=timeout)
    c.timeout = timeout
    if c.sock is not None:
        c.sock.settimeout(timeout)
    c.request("POST", chemin, body=corps, headers=entetes)
    r = c.getresponse()
    brut = r.read()
    if r.getheader("connection", "").lower() == "close":
        _fermer()
    return r.status, brut


debit = None                       # ko/s mesurés à l'envoi (moyenne glissante) : la transcription en direct s'y adapte


def _noter_debit(octets, secondes):
    global debit
    if secondes > 0 and octets > 20000:
        mesure = octets / 1000 / secondes
        debit = mesure if debit is None else debit * 0.7 + mesure * 0.3


def prechauffer():
    """Ouvre la connexion à l'avance (DNS + TLS), pour que la première phrase ne paie pas ce temps."""
    if not cle():
        return
    try:
        c = _connexions.c = http.client.HTTPSConnection("api.deepgram.com", timeout=5)
        c.connect()
    except OSError:
        _fermer()


def transcrire(donnees, taux, largeur=2, insister=False):
    """Envoie un morceau de son à Deepgram.
    Renvoie (texte, confiance, autres versions), None si rien n'a été dit, ou lève RuntimeError en cas de panne."""
    parametres = [("model", config.DEEPGRAM_MODELE), ("language", "fr"), ("smart_format", "true"),
                  ("punctuate", "true")]
    parametres += [("keyterm", m) for m in _mots_cles()]
    parametres += [("diarize", "true")]               # qui parle ? (pour retirer les autres voix de la maison)
    # Connexion lente (ou 2e tentative d'une longue phrase) : le son part en qualité téléphone (8 kHz),
    # deux fois plus léger encore — Deepgram le transcrit très bien, et la phrase arrive au lieu de se perdre.
    if taux > 8000 and ((debit is not None and debit < 12) or insister):
        donnees, _ = audioop.ratecv(donnees, largeur, 1, taux, 8000, None)
        taux = 8000
    # Le son part compressé en µ-law (8 bits) : 2 fois plus léger pour une transcription identique (vérifié) —
    # l'envoi vers internet est lent ici (2 à 4 s pour 4 s de son en WAV), c'est lui qui faisait tout échouer.
    corps = audioop.lin2ulaw(donnees, largeur)
    parametres += [("encoding", "mulaw"), ("sample_rate", str(taux)), ("channels", "1")]
    chemin = f"/v1/listen?{urllib.parse.urlencode(parametres)}"
    entetes = {"Authorization": f"Token {cle()}", "Content-Type": "application/octet-stream"}
    delai = max(8.0, len(corps) / 12000)              # une longue phrase a le temps de partir (≈ 12 ko/s au pire)
    if insister:
        delai += 10                                   # une longue phrase : on attend plus longtemps la réponse
    for essai in (1, 2):                              # un réseau qui hoquette : on réessaie tout de suite, une fois
        try:
            debut = time.monotonic()
            statut, brut = _envoyer(chemin, corps, entetes, timeout=delai)
            _noter_debit(len(corps), time.monotonic() - debut)
            break
        except (http.client.HTTPException, TimeoutError, OSError) as e:
            _fermer()
            if essai == 2 or (isinstance(e, TimeoutError) and not insister):   # délai dépassé : inutile d'insister
                _signaler_panne(str(e)[:80])
                raise RuntimeError(str(e)) from e
    if statut != 200:
        detail = {401: "clé refusée", 402: "crédit épuisé", 429: "trop de demandes"}.get(statut, f"erreur {statut}")
        _signaler_panne(detail)
        raise RuntimeError(detail)
    try:
        resultat = json.loads(brut.decode("utf-8"))
    except ValueError as e:
        _signaler_panne("réponse illisible")
        raise RuntimeError("réponse illisible") from e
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
    texte = _sans_autres_voix(meilleure) or meilleure["transcript"].strip()
    return texte, meilleure.get("confidence"), autres


_APPEL = re.compile(r"^[nl][ée]o\W*$", re.I)


def _sans_autres_voix(version):
    """Quelqu'un d'autre parle juste avant ou juste après toi (« Je lève la table. Néo, … ») : on ne garde que
    ta partie. Prudent : seulement le début et la fin de la phrase, jamais le milieu ; sinon None (rien à retirer)."""
    mots = version.get("words") or []
    if len(mots) < 4 or len({m.get("speaker") for m in mots}) < 2:
        return None
    appelant = next((m.get("speaker") for m in mots
                     if _APPEL.match(m.get("word") or "") or _APPEL.match(m.get("punctuated_word") or "")), None)
    principal = appelant if appelant is not None else collections.Counter(m.get("speaker") for m in mots).most_common(1)[0][0]
    indices = [i for i, m in enumerate(mots) if m.get("speaker") == principal]
    debut, fin = indices[0], indices[-1]
    if (debut == 0 and fin == len(mots) - 1) or fin - debut + 1 < 3:
        return None
    retires = [m.get("punctuated_word") or m.get("word") or "" for i, m in enumerate(mots) if i < debut or i > fin]
    journal_vocal.noter(f"AUTRE VOIX retirée ({len(retires)} mots) : « {' '.join(retires)[:120]} »")
    return " ".join(m.get("punctuated_word") or m.get("word") or "" for m in mots[debut:fin + 1]).strip()
