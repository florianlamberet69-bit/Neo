"""L'écoute sur un appareil (téléphone, tablette, ou le PC quand Néo est en ligne).

Le micro est capté par la page elle-même. Elle envoie le son (µ-law, 16 kHz) par petits paquets toutes les
~250 ms ; ici, chaque page a sa « séance » : une connexion en direct à Deepgram Nova-3 (avec ton vocabulaire
appris). La clé Deepgram reste sur le serveur : elle ne va jamais sur l'appareil.

Fin de phrase : comme pour le micro du PC, on attend un silence plus court si la phrase a l'air finie
(ponctuation de Deepgram : SILENCE_FIN_RAPIDE) et plus long sinon (SILENCE_FIN_LONGUE), pour ne pas te
couper quand tu hésites.
"""
import json
import re
import threading
import time
import urllib.parse

from neo import config, deepgram, evenements, journal_vocal

TAUX = 16000
SANS_SON_MAX = 45            # s sans aucun paquet : la page a disparu → séance fermée
_seances = {}
_verrou = threading.Lock()
sur_phrase = None            # fonction(page, texte, confiance) : branchée par le serveur

_PHRASE_FINIE = re.compile(r"[.!?…]\s*$")


class Seance:
    def __init__(self, page):
        from websockets.sync.client import connect
        self.page = page
        parametres = [("model", config.DEEPGRAM_MODELE), ("language", "fr"), ("smart_format", "true"),
                      ("punctuate", "true"), ("interim_results", "true"), ("endpointing", "300"),
                      ("encoding", "mulaw"), ("sample_rate", str(TAUX)), ("channels", "1")]
        parametres += [("keyterm", m) for m in deepgram._mots_cles()]
        self._definitifs = []
        self._confiances = []
        self._provisoire = ""
        self._activite = time.monotonic()   # dernier mot entendu (définitif ou provisoire)
        self._dernier_paquet = time.monotonic()
        self._secondes = 0.0
        self._envoi = threading.Lock()
        self.ferme = threading.Event()
        self._ws = connect(f"{deepgram.ADRESSE_DIRECT}?{urllib.parse.urlencode(parametres)}",
                           additional_headers={"Authorization": f"Token {deepgram.cle()}"},
                           open_timeout=10, close_timeout=1, max_size=2 ** 22)
        threading.Thread(target=self._recevoir, daemon=True, name=f"ecoute-{page}").start()
        threading.Thread(target=self._surveiller, daemon=True, name=f"fin-phrase-{page}").start()

    # --- Ce que Deepgram renvoie ---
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
                    continue
                texte = (alternative.get("transcript") or "").strip()
                if message.get("is_final"):
                    if texte:
                        self._definitifs.append(texte)
                        if isinstance(alternative.get("confidence"), (int, float)):
                            self._confiances.append(alternative["confidence"])
                    self._provisoire = ""
                else:
                    self._provisoire = texte
                if texte:
                    self._activite = time.monotonic()
                    evenements.emettre("transcription_direct", texte=self.texte(True), page=self.page)
        except Exception as e:
            if not self.ferme.is_set():
                journal_vocal.noter(f"APPAREIL : écoute interrompue ({str(e)[:100]})")
        finally:
            self.ferme.set()

    def texte(self, provisoire=False):
        morceaux = self._definitifs + ([self._provisoire] if provisoire and self._provisoire else [])
        return " ".join(m for m in morceaux if m)

    # --- Fin de phrase, garde la connexion ouverte, ferme si la page a disparu ---
    def _surveiller(self):
        dernier_keepalive = time.monotonic()
        while not self.ferme.wait(0.1):
            maintenant = time.monotonic()
            if self._definitifs and not self._provisoire:
                texte = self.texte()
                limite = config.SILENCE_FIN_RAPIDE if _PHRASE_FINIE.search(texte) else config.SILENCE_FIN_LONGUE
                if maintenant - self._activite >= limite:
                    confiance = min(self._confiances) if self._confiances else None
                    self._definitifs, self._confiances = [], []
                    evenements.emettre("transcription_direct", texte="", page=self.page)
                    journal_vocal.noter(f"APPAREIL entendu : {texte}")
                    if sur_phrase:
                        threading.Thread(target=sur_phrase, args=(self.page, texte, confiance), daemon=True).start()
            if maintenant - self._dernier_paquet > SANS_SON_MAX:
                fermer(self.page)
                return
            if maintenant - dernier_keepalive > 5:      # Deepgram ferme après 10 s sans rien recevoir
                dernier_keepalive = maintenant
                self._envoyer(json.dumps({"type": "KeepAlive"}))

    def _envoyer(self, donnees):
        try:
            with self._envoi:
                self._ws.send(donnees)
        except Exception:
            self.ferme.set()

    def envoyer(self, son):
        self._dernier_paquet = time.monotonic()
        self._secondes += len(son) / TAUX
        self._envoyer(son)

    def fermer(self):
        self.ferme.set()
        self._envoyer(json.dumps({"type": "CloseStream"}))
        try:
            self._ws.close()
        except Exception:
            pass
        if self._secondes:
            deepgram._compter(secondes_flux=self._secondes,
                              secondes_mots_cles=self._secondes if deepgram._mots_cles() else 0)
            self._secondes = 0.0


def recevoir(page, son):
    """Un paquet de son (µ-law 16 kHz) venant de la page. Ouvre la séance au premier paquet."""
    with _verrou:
        seance = _seances.get(page)
        if seance is None or seance.ferme.is_set():
            if not deepgram.cle():
                raise RuntimeError("Pas de clé Deepgram : l'écoute sur l'appareil est impossible.")
            try:
                seance = Seance(page)
            except Exception:                       # réseau lent : un 2e essai avant d'abandonner
                seance = Seance(page)
            _seances[page] = seance
            journal_vocal.noter(f"APPAREIL : écoute ouverte ({page})")
    seance.envoyer(son)


def fermer(page):
    with _verrou:
        seance = _seances.pop(page, None)
    if seance:
        seance.fermer()
        journal_vocal.noter(f"APPAREIL : écoute fermée ({page})")


def actives():
    """Les pages qui écoutent en ce moment."""
    with _verrou:
        return [p for p, s in _seances.items() if not s.ferme.is_set()]
