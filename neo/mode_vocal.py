"""Le mode vocal : Néo écoute en permanence et répond quand on l'appelle par son nom.

Après une réponse, il reste "en conversation" un moment : plus besoin de redire son nom.
"""
import re
import time

import speech_recognition as sr

from neo import assistant, config, evenements, memoire, oreille, parole_directe, terminal, voix

# Le nom "Néo", avec ou sans accent (Néo, Neo, NÉO...)
NOM = re.compile(r"\bn[ée]o\b", re.IGNORECASE)
# Petits mots d'appel à ignorer devant le nom ("Dis Néo", "Hey Néo"...)
MOTS_APPEL = re.compile(r"^(dis|hey|hé|eh|ok)\b[\s,]*", re.IGNORECASE)

# Commandes spéciales : la demande doit être exactement l'une de ces expressions
PAUSE = {"pause", "fais une pause", "mets-toi en pause"}
QUITTER = {"au revoir", "bonne nuit", "éteins-toi", "stop"}
# Pour clore une conversation (Néo repasse en veille : il faudra redire son nom)
FIN_CONVERSATION = {"c'est bon merci", "c'est bon", "merci c'est bon", "merci c'est tout", "c'est tout",
                    "c'est tout merci", "ok merci", "d'accord merci", "merci beaucoup", "ça ira merci", "ça ira",
                    "laisse tomber", "non merci", "fin de la conversation", "à plus", "merci"}


# « Stop » : pour interrompre Néo pendant qu'il parle (phrase courte contenant l'un de ces mots)
MOTS_STOP = {"stop", "arrête", "arrete", "arrêtes", "tais", "taistoi", "chut", "suffit", "silence", "attends",
             "stoppe", "pause"}


def _mots(phrase):
    return re.findall(r"[a-zàâäçéèêëîïôöûùüÿœ]+", (phrase or "").lower().replace("-", ""))


def _sans_echo(phrase, deja_dit):
    """Les mots entendus, moins ceux que Néo vient de prononcer (sa voix captée par le micro)."""
    dits = set(_mots(deja_dit))
    return [m for m in _mots(phrase) if m not in dits]


def est_stop(phrase, deja_dit=""):
    """True pour « stop », « tais-toi », « arrête Néo », « ça suffit »...

    deja_dit : ce que Néo est en train de dire. Le micro entend souvent sa voix ET la tienne
    (« il fera beau demain stop ») : on retire ses mots, et on regarde ce qui reste.
    """
    mots = _sans_echo(phrase, deja_dit)
    return 0 < len(mots) <= 5 and any(m in MOTS_STOP for m in mots)


def appel_pendant_parole(phrase, deja_dit=""):
    """Pendant que Néo parle : renvoie ce qui suit « Néo » si tu l'appelles ("" s'il n'y a que le nom),
    ou None si son nom n'a pas été prononcé par toi."""
    if "neo" in {m.replace("é", "e") for m in _mots(deja_dit)}:
        return None                       # il dit lui-même son nom : on ne peut pas savoir
    trouve = NOM.search(phrase)
    if not trouve:
        return None
    return phrase[trouve.end():].strip(" ,.!?")


def prochaine_fin_conversation():
    """Heure jusqu'à laquelle Néo reste en conversation après une réponse (inf = illimité, 0 = jamais)."""
    duree = config.DUREE_CONVERSATION
    if duree is None:
        return float("inf")
    return time.time() + duree if duree > 0 else 0


def extraire_demande(phrase):
    """Si la phrase contient "Néo", renvoie la demande ("" s'il n'y a que le nom). Sinon None."""
    trouve = NOM.search(phrase)
    if not trouve:
        return None
    apres = phrase[trouve.end():].strip(" ,.!?")
    avant = MOTS_APPEL.sub("", phrase[:trouve.start()]).strip(" ,.!?")
    return apres or avant   # "Néo, quel temps ?" ou "Quel temps demain, Néo ?"


def comprendre(phrase, en_conversation):
    """Renvoie la demande contenue dans la phrase, ou None si elle ne s'adresse pas à Néo.

    En conversation, toute phrase est pour Néo (son nom devient facultatif).
    """
    demande = extraire_demande(phrase)
    if demande is None and en_conversation:
        demande = phrase.strip(" ,")
    return demande


def nettoyer_commande(demande):
    """« Merci, c'est tout ! » → « merci c'est tout » (pour comparer aux commandes spéciales)."""
    return re.sub(r"\s+", " ", re.sub(r"[.!?,…]", " ", demande.lower())).strip()


def _ecouter(delai=None):
    """Écoute une phrase. Si Google ne répond pas, on prévient et on renvoie None."""
    try:
        return oreille.ecouter(delai=delai)
    except sr.RequestError:
        print("   (Google ne répond pas, je réessaie dans 5 secondes...)")
        time.sleep(5)
        return None


def lancer():
    # Le terminal s'abonne aux annonces de Néo pour les afficher
    evenements.abonner(terminal.afficher)

    historique = memoire.charger_historique()

    print("Calibrage du micro : reste silencieux 1 seconde...")
    oreille.calibrer()
    print("🎤 J'écoute ! Dis « Néo » suivi de ta demande.  (Ctrl+C pour arrêter)")
    def dire(texte):
        voix.parler(texte)
        oreille.vider()      # le micro reste ouvert : on oublie sa propre voix captée pendant qu'il parlait

    dire("Je t'écoute, Florian.")

    fin_conversation = 0   # heure jusqu'à laquelle on peut parler à Néo sans dire son nom
    try:
        while True:
            en_conversation = time.time() < fin_conversation
            phrase = _ecouter(delai=3 if en_conversation else None)
            if not phrase:
                continue
            demande = comprendre(phrase, en_conversation)
            if demande is None:
                continue   # on ne m'a pas appelé : j'ignore

            print(f"\nToi : {phrase}")
            if not demande:   # juste "Néo" : on attend la suite
                dire("Oui ?")
                demande = _ecouter(delai=8)
                if not demande:
                    print("   (rien entendu, je retourne en veille)")
                    continue
                print(f"Toi : {demande}")

            commande = nettoyer_commande(demande)
            if commande in FIN_CONVERSATION:
                fin_conversation = 0
                dire("D'accord.")
                continue
            if commande in QUITTER:
                dire("À plus, Florian !")
                break
            if commande in PAUSE:
                voix.parler("Je fais une pause. Appuie sur Entrée pour me réveiller.")
                oreille.fermer()
                input("   ⏸️  En pause, micro coupé. Appuie sur Entrée pour reprendre...")
                dire("Me revoilà !")
                continue

            print("Néo : ", end="")
            parole_directe.activer(True)
            texte, erreur = assistant.demander(historique, demande, vocal=True)
            if erreur:
                print(f"\nErreur : {erreur}")
                voix.dire(erreur, sous_titre=False)
            voix.attendre_fin()          # le micro reste coupé tant que Néo parle
            parole_directe.activer(False)
            voix.fin_reponse()           # la vitesse « pour cette réponse » revient à la normale
            time.sleep(0.3)              # laisse s'éteindre l'écho de sa propre voix
            oreille.vider()
            fin_conversation = prochaine_fin_conversation()
    except KeyboardInterrupt:
        print("\nNéo : À plus, Florian !")
    finally:
        oreille.fermer()
