"""Le mode vocal : Néo écoute en permanence et répond quand on l'appelle par son nom.

Après une réponse, il reste "en conversation" un moment : plus besoin de redire son nom.
"""
import difflib
import re
import time

import speech_recognition as sr

from neo import assistant, config, evenements, memoire, oreille, parole_directe, terminal, voix

# Le nom "Néo" et ce que Google entend à sa place.
# - Les déformations qui ne veulent rien dire d'autre (Neo, Néau, Neaud, Néhaut...) : acceptées partout.
_NEO = r"n[ée]h?[oô]s?|n[ée]h?aut?|neaud|n[ée]os|nez[ -]haut"
# - Les mots qui sonnent pareil mais existent (Léo, Théo, Méo, Néon, Nero...) : seulement quand tu
#   t'adresses à lui — en début de phrase, ou juste après « salut », « merci », « dis », « ok »...
_SOSIES = r"l[ée]o|l[ée]au|l[ée]os|th[ée]o|m[ée]o|r[ée]o|n[ée]ro|n[ée]lo|n[ée]on|l[ée]on|g[ée]o|b[ée]o|d[ée]o|joe?|nao"
_INTERPELLE = (r"dis|dites|hey|hé|eh|ok|okay|oui|ouais|non|si|bon|ben|allez|écoute|salut|bonjour|bonsoir"
               r"|coucou|merci|bravo|super|génial|parfait|alors|tiens|au fait|excuse-moi|pardon")
NOM = re.compile(
    rf"\b(?:{_NEO})\b"                                              # « Neo, ... » n'importe où
    rf"|^\s*(?:(?:{_INTERPELLE})[\s,]+)*(?:{_SOSIES})\b"            # « Léo, ... » / « dis Théo ... »
    rf"|\b(?:{_INTERPELLE})[\s,]+(?:{_SOSIES})\b"                    # « ... merci Léo c'est sympa »
    rf"|\bl[ée]o\s*[.!?]*\s*$",                                     # « ... quel temps demain Léo ? »
    re.IGNORECASE)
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
             "stoppe", "pause",
             # ce que Google écrit souvent quand « stop » ou « arrête » est mal entendu
             "top", "tops", "stopp", "stope", "stoppez", "stopper", "arrêt", "arret", "arête", "arrêtez", "arrêter",
             "chute", "chuuut", "attend", "silences"}
# « tais-toi » mal entendu : « t'es toi », « tes toi », « tête toi »...
TAIS_TOI = re.compile(r"\b(tais|tait|tai|t'es|t es|tes|tê?te|thé)[\s'-]*toi\b")
# Les vrais mots d'arrêt, pour reconnaître une déformation proche (« stob », « arrète »)
_STOP_REFERENCES = ("stop", "arrête", "silence", "suffit", "attends", "chut")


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
    if not 0 < len(mots) <= 6:
        return False
    if any(m in MOTS_STOP for m in mots) or TAIS_TOI.search(" ".join(mots)):
        return True
    return any(len(m) >= 4 and difflib.SequenceMatcher(None, m, ref).ratio() >= 0.75
               for m in mots for ref in _STOP_REFERENCES)


# « Stop » suivi d'une nouvelle demande : on garde la demande
_STOP_DEBUT = {"stop", "stoppe", "stopp", "arrête", "arrete", "attends", "attend", "chut"}
_ARTICLES = {"le", "la", "les", "l", "de", "du", "des", "d", "un", "une", "mon", "ma", "mes", "ton", "ta", "tes",
             "son", "sa", "ses", "ce", "cet", "cette", "ces", "tout", "toute", "tous", "toutes", "ça", "ca"}


def retirer_stop_debut(demande):
    """« Stop, est-ce que tu peux me dire... » → « est-ce que tu peux me dire... ».
    Mais « arrête la musique dans le salon » reste tel quel (c'est la demande elle-même)."""
    mots = (demande or "").split()
    if len(mots) < 4 or mots[0].lower().strip(",.!?") not in _STOP_DEBUT:
        return demande
    suivant = mots[1].lower().strip(",.!?").split("'")[0]
    if suivant in _ARTICLES and not mots[0].endswith(","):
        return demande
    return " ".join(mots[1:]).lstrip(" ,.!")


# --- Tu parles par-dessus Néo (sans casque) : le micro entend SA voix et la TIENNE, mélangées ---
# On compare chaque mot entendu à ce qu'il est en train de dire : les mots qui ne viennent pas de lui sont à toi.
_MOTS_OUTILS = {"le", "la", "les", "un", "une", "des", "de", "du", "et", "ou", "au", "aux", "en", "il", "elle",
                "ils", "elles", "on", "je", "tu", "ce", "ça", "ca", "est", "pas", "ne", "que", "qui", "se", "sa",
                "son", "ses", "mon", "ma", "mes", "ton", "ta", "tes", "y", "à", "a", "c", "d", "j", "l", "m", "n",
                "s", "t", "qu", "nous", "vous", "lui", "leur", "sur", "dans", "par", "pour", "avec", "plus"}
# Des mots qui, venant de toi, signalent presque toujours que tu veux autre chose
_SIGNAUX_COUPURE = {"quel", "quelle", "quels", "quelles", "comment", "pourquoi", "combien", "quand", "où",
                    "non", "attends", "attend", "plutôt", "plutot", "mais", "parle", "dis", "raconte", "change",
                    "explique", "montre", "cherche", "ouais", "ok", "okay", "bon", "merci", "autre", "arrête",
                    "stop", "écoute", "ecoute", "dismoi", "passe"}


def _son(mot):
    """Une écriture approximative du son (« œil » = « oeil », « phare » ≈ « fare »)."""
    return mot.replace("œ", "oe").replace("ph", "f").replace("qu", "k")


def _vient_de_neo(mot, mots_neo):
    """Ce mot a-t-il pu être prononcé par Néo (même mal transcrit : « pharafinit » pour « phare finit ») ?"""
    if mot in mots_neo:
        return True
    mot = _son(mot)
    mots_neo = {_son(m) for m in mots_neo}
    if mot in mots_neo:
        return True
    return len(mot) >= 4 and any(abs(len(mot) - len(m)) <= 4 and difflib.SequenceMatcher(None, mot, m).ratio() >= 0.75
                                 for m in mots_neo)


def paroles_par_dessus(phrase, deja_dit=""):
    """Pendant que Néo parle : True si, dans ce que le micro a entendu, il y a clairement des mots à TOI
    (pas juste sa propre voix mal transcrite)."""
    mots_neo = set(_mots(deja_dit))
    contenu = [m for m in _mots(phrase) if m not in _MOTS_OUTILS]
    a_toi = [m for m in contenu if not _vient_de_neo(m, mots_neo)]
    if len(a_toi) >= 3 and len(a_toi) >= 0.65 * len(contenu):
        return True
    # (« Tim ouais » : un « ouais » ou un « ok » glissé à quelqu'un d'autre ne suffit pas à couper Néo)
    vrais = [m for m in a_toi if m not in _APPROBATIONS]
    return len(vrais) >= 2 and any(m in _SIGNAUX_COUPURE for m in a_toi)


_APPROBATIONS = {"oui", "ouais", "ouai", "ok", "okay", "d", "accord", "voilà", "voila", "hmm", "hm", "mmh", "euh",
                 "heu", "ah", "oh", "merci", "super", "parfait", "bien", "ouf", "exactement", "tim"}


_AMORCES = {"non", "oui", "ouais", "ok", "okay", "bon", "mais", "euh", "hé", "eh", "oh", "attends", "attend", "stop",
            "arrête", "arrete", "chut", "pardon", "néo", "neo", "léo", "leo", "écoute", "ecoute", "dis", "alors"}


def demande_apres_stop(phrase, deja_dit=""):
    """« Non attends, parle-moi plutôt de la météo » → « parle-moi plutôt de la météo » : le « stop » sert juste
    à le couper, la vraie demande suit. Renvoie None si ce n'était qu'un « stop » (ou sa propre voix)."""
    morceaux = (phrase or "").split()
    while morceaux and (_mots(morceaux[0]) or [""])[0] in _AMORCES | MOTS_STOP:
        morceaux.pop(0)
    reste = " ".join(morceaux).strip(" ,.!?")
    mots_neo = set(_mots(deja_dit))
    a_toi = [m for m in _mots(reste) if m not in _MOTS_OUTILS and not _vient_de_neo(m, mots_neo)]
    return reste if len(a_toi) >= 2 else None


_ACQUIESCEMENTS = {"oui", "ouais", "ouai", "ok", "okay", "d", "accord", "voilà", "voila", "hmm", "hm", "mmh", "euh",
                   "heu", "bon", "ben", "bah", "ah", "oh", "merci", "super", "parfait", "exactement", "c", "est",
                   "ça", "ca", "ouf", "bien", "très", "tres", "vas", "y", "allez", "si", "non"}


def suite_valable(phrase, deja_dit="", mots_min=1):
    """Néo réfléchit encore et le micro entend quelque chose : est-ce vraiment la suite de ta phrase ?
    Renvoie la suite (sans les mots de Néo captés par le micro), ou "" : son propre mot d'attente
    (« Bonne question », même mal transcrit), ou juste un « oui », « d'accord », « hmm »."""
    mots_neo = set(_mots(deja_dit))
    gardes = [m for m in phrase.split()
              if not (mots_neo and _mots(m) and all(_vient_de_neo(x, mots_neo) for x in _mots(m)))]
    contenu = [m for m in _mots(" ".join(gardes)) if m not in _ACQUIESCEMENTS and m not in _MOTS_OUTILS]
    # mots_min=2 quand ta phrase avait l'air finie : un mot isolé (« Aimez. ») est plutôt un bruit qu'une suite
    return " ".join(gardes).strip() if len(contenu) >= mots_min else ""


def appel_pendant_parole(phrase, deja_dit=""):
    """Pendant que Néo parle : renvoie ce qui suit « Néo » si tu l'appelles ("" s'il n'y a que le nom),
    ou None si son nom n'a pas été prononcé par toi."""
    if any("neo" in m.replace("é", "e") for m in _mots(deja_dit)):
        return None                       # il dit lui-même son nom (ou « Néo Trading ») : on ne peut pas savoir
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


def version_avec_nom(phrase, alternatives):
    """Google hésite souvent sur le nom : si la meilleure version ne contient pas « Néo » mais qu'une
    des autres versions entendues le contient (« Sissi néo »), c'est que tu l'as appelé."""
    if extraire_demande(phrase) is not None:
        return phrase
    return next((v for v in (alternatives or [])[:4] if v and extraire_demande(v) is not None), phrase)


def extraire_demande(phrase):
    """Si la phrase contient "Néo", renvoie la demande ("" s'il n'y a que le nom). Sinon None."""
    trouve = NOM.search(phrase)
    if not trouve:
        return None
    apres = phrase[trouve.end():].strip(" ,.!?")
    avant = MOTS_APPEL.sub("", phrase[:trouve.start()]).strip(" ,.!?")
    return apres or avant   # "Néo, quel temps ?" ou "Quel temps demain, Néo ?"


# Fins de conversation « naturelles » (comparées sans ponctuation, en minuscules)
_POLI = r"(?:\s+(?:merci|merci beaucoup|néo|neo|léo|à toi|pour tout|c'est gentil))*"
_FIN_FORTE = re.compile(r"^(?:(?:bon|ben|bah|bon ben|allez|ok|okay|d'accord|super|parfait|top|nickel|génial)\s+)*(?:"
    r"(?:on|je) (?:arrête|s'arrête|a fini|ai fini|ai terminé|te laisse|vais te laisser|en reste)(?: là| ici)?"
    r"(?: pour (?:le moment|l'instant|aujourd'hui|ce soir|maintenant))?"
    r"|(?:je n'ai|j'ai|j'ai) plus besoin(?: de (?:toi|rien))?(?: pour (?:le moment|l'instant|aujourd'hui))?"
    r"|laisse[- ]moi(?: tranquille)?|tu peux (?:arrêter|t'arrêter|te reposer|te mettre en veille|aller dormir)"
    r"|à (?:plus|plus tard|tout à l'heure|tout de suite|demain|bientôt|la prochaine)"
    r"|bonne (?:soirée|journée|fin de journée|après-midi)|fin de (?:la )?conversation|on en reste là"
    r"|c'est fini(?: pour (?:le moment|aujourd'hui))?|ça suffit pour (?:le moment|aujourd'hui|maintenant)"
    r")" + _POLI + r"$")
# Fins plus ambiguës (« c'est bon », « non merci ») : pas quand Néo vient de poser une question
_FIN_SIMPLE = re.compile(r"^(?:(?:bon|ben|bah|ok|okay|d'accord|super|parfait|top|nickel|génial|non|oui|ah)\s+)*(?:"
    r"merci(?: beaucoup| bien)?|c'est (?:bon|tout|bien|ok|parfait|noté)|ça (?:ira|sera tout|suffit)|ce sera tout"
    r"|rien|non rien|laisse tomber|non merci"
    r")(?:\s+(?:merci|merci beaucoup|néo|neo|léo|c'est tout|ça ira|c'est bon|pour (?:le moment|l'instant|aujourd'hui)))*$")


def est_fin_conversation(phrase, question_en_attente=False):
    """True pour « c'est bon merci », « bon je te laisse », « à plus tard », « j'ai plus besoin de toi »...
    question_en_attente : Néo vient de poser une question (« Tu confirmes ? ») : « c'est bon » y répond."""
    commande = nettoyer_commande(phrase).replace("’", "'")
    if commande in FIN_CONVERSATION and not question_en_attente:
        return True
    if _FIN_FORTE.match(commande):
        return True
    return not question_en_attente and bool(_FIN_SIMPLE.match(commande))


# Une salutation seule (« bonjour », « salut ça va ? », « coucou, tu es là ? ») ouvre la conversation,
# même sans dire « Néo »
_SALUT = r"(?:bonjour|bonsoir|salut|coucou|hello|hey|hé|yo|rebonjour|re-bonjour|bonne journée|bonne soirée)"
_SALUT_SUITE = (r"(?:ça va|ca va|comment ça va|comment ca va|comment vas[- ]tu|comment tu vas|tu vas bien"
                r"|tu es là|t'es là|es[- ]tu là|t'es réveillé|tu m'entends|ça roule|quoi de neuf)")
SALUTATION = re.compile(rf"^(?:{_SALUT}[\s,!.]*)+(?:{_SALUT_SUITE})?[\s,!.?]*$", re.IGNORECASE)


def est_salutation(phrase):
    """True pour « bonjour », « salut ça va ? », « coucou tu es là »... (sans le nom de Néo)."""
    texte = re.sub(r"\s+", " ", (phrase or "").replace("’", "'")).strip()
    return len(texte.split()) <= 7 and bool(SALUTATION.match(texte))


def comprendre(phrase, en_conversation):
    """Renvoie la demande contenue dans la phrase, ou None si elle ne s'adresse pas à Néo.

    En conversation, toute phrase est pour Néo (son nom devient facultatif).
    Hors conversation, il faut son nom… ou une simple salutation (« bonjour », « salut ça va ? »).
    """
    demande = extraire_demande(phrase)
    if demande is None and (en_conversation or est_salutation(phrase)):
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
            if est_fin_conversation(demande):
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
