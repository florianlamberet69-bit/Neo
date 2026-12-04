"""Le mode vocal : Néo écoute en permanence et répond quand on l'appelle par son nom."""
import re
import time

import speech_recognition as sr

from neo import assistant, evenements, memoire, oreille, parole_directe, terminal, voix

# Le nom "Néo", avec ou sans accent (Néo, Neo, NÉO...)
NOM = re.compile(r"\bn[ée]o\b", re.IGNORECASE)
# Petits mots d'appel à ignorer devant le nom ("Dis Néo", "Hey Néo"...)
MOTS_APPEL = re.compile(r"^(dis|hey|hé|eh|ok)\b[\s,]*", re.IGNORECASE)

# Commandes spéciales : la demande doit être exactement l'une de ces expressions
PAUSE = {"pause", "fais une pause", "mets-toi en pause"}
QUITTER = {"au revoir", "bonne nuit", "éteins-toi", "stop"}


def extraire_demande(phrase):
    """Si la phrase contient "Néo", renvoie la demande ("" s'il n'y a que le nom). Sinon None."""
    trouve = NOM.search(phrase)
    if not trouve:
        return None
    apres = phrase[trouve.end():].strip(" ,.!?")
    avant = MOTS_APPEL.sub("", phrase[:trouve.start()]).strip(" ,.!?")
    return apres or avant   # "Néo, quel temps ?" ou "Quel temps demain, Néo ?"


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

    try:
        while True:
            phrase = _ecouter()
            if not phrase:
                continue
            demande = extraire_demande(phrase)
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

            commande = demande.lower().strip(" .!?")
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
    except KeyboardInterrupt:
        print("\nNéo : À plus, Florian !")
