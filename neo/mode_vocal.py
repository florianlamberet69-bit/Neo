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


def est_stop(phrase):
    """True pour « stop », « tais-toi », « arrête Néo », « ça suffit »... (phrase de 4 mots au plus)."""
    mots = _mots(phrase)
    return 0 < len(mots) <= 4 and any(m in MOTS_STOP for m in mots)


def est_echo(phrase, en_train_de_dire):
    """True si le micro a sans doute entendu Néo lui-même (ses mots d'arrêt sont dans ce qu'il dit)."""
    dits = set(_mots(en_train_de_dire))
    entendus = _mots(phrase)
    if not dits or not entendus:
        return False
    if any(m in MOTS_STOP and m in dits for m in entendus):
        return True
    return sum(m in dits for m in entendus) / len(entendus) >= 0.8 and len(entendus) >= 3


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
    voix.parler("Je t'écoute, Florian.")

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
                voix.parler("Oui ?")
                demande = _ecouter(delai=8)
                if not demande:
                    print("   (rien entendu, je retourne en veille)")
                    continue
                print(f"Toi : {demande}")

            commande = nettoyer_commande(demande)
            if commande in FIN_CONVERSATION:
                fin_conversation = 0
                voix.parler("D'accord.")
                continue
            if commande in QUITTER:
                voix.parler("À plus, Florian !")
                break
            if commande in PAUSE:
                voix.parler("Je fais une pause. Appuie sur Entrée pour me réveiller.")
                input("   ⏸️  En pause, micro coupé. Appuie sur Entrée pour reprendre...")
                voix.parler("Me revoilà !")
                continue

            print("Néo : ", end="")
            parole_directe.activer(True)
            texte, erreur = assistant.demander(historique, demande, vocal=True)
            if erreur:
                print(f"\nErreur : {erreur}")
                voix.dire(erreur, sous_titre=False)
            voix.attendre_fin()          # le micro reste coupé tant que Néo parle
            parole_directe.activer(False)
            time.sleep(0.3)              # laisse s'éteindre l'écho de sa propre voix
            fin_conversation = prochaine_fin_conversation()
    except KeyboardInterrupt:
        print("\nNéo : À plus, Florian !")
