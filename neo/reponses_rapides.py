"""Les réponses instantanées : Néo répond tout de suite, sans interroger Claude.

1. Les commandes simples du PC (« monte le son », « morceau suivant »...) et l'heure, la date, les politesses.
2. Les réponses mémorisées : Florian (ou Néo) enregistre une question et sa réponse,
   ex. « Quel est le code du portail ? » → « 1234 ». La prochaine fois, la réponse est immédiate.
"""
import difflib
import re
import threading
import unicodedata
import uuid
from datetime import datetime

from neo import agenda, config, evenements, memoire, pc, voix

FICHIER = config.DOSSIER_DATA / "reponses_rapides.json"
RESSEMBLANCE_MIN = 0.88      # 1 = phrase identique ; 0.88 tolère une petite différence (« est-ce que »...)
_verrou = threading.Lock()

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
        "novembre", "décembre"]


def normaliser(texte):
    """« Néo, quelle heure est-il ? » → « quelle heure est il » (sans accents, ponctuation ni politesse)."""
    texte = unicodedata.normalize("NFD", (texte or "").lower())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    texte = re.sub(r"[^\w']+", " ", texte)
    texte = re.sub(r"\b(neo|s'il te plait|s'il te plaît|stp|dis moi|dis|hey|eh|ok)\b", " ", texte)
    return re.sub(r"\s+", " ", texte).strip()


def _phrases(*liste):
    return {normaliser(p) for p in liste}


# --- 1. Ce que Néo sait faire seul ---

_PC = [
    (_phrases("monte le son", "augmente le son", "monte le volume", "augmente le volume", "plus fort",
              "un peu plus fort", "mets plus fort"), "volume_plus", "Je monte le son."),
    (_phrases("baisse le son", "diminue le son", "baisse le volume", "diminue le volume", "moins fort",
              "un peu moins fort", "mets moins fort"), "volume_moins", "Je baisse le son."),
    (_phrases("coupe le son", "mets en muet", "mets le son en muet", "mode muet", "mute"), "muet", "Le son est coupé."),
    (_phrases("remets le son", "réactive le son", "enlève le muet"), "muet", "Le son est remis."),
    (_phrases("mets pause", "mets en pause", "mets la musique en pause", "pause la musique", "pause musique"),
     "lecture_pause", "Pause."),
    (_phrases("reprends la musique", "relance la musique", "remets la musique", "reprends la lecture",
              "relance la lecture"), "lecture_pause", "Je relance la musique."),
    (_phrases("suivant", "morceau suivant", "chanson suivante", "musique suivante", "passe au suivant",
              "titre suivant", "next"), "suivant", "Morceau suivant."),
    (_phrases("précédent", "morceau précédent", "chanson précédente", "musique précédente", "titre précédent",
              "reviens au précédent"), "precedent", "Morceau précédent."),
    (_phrases("verrouille", "verrouille le pc", "verrouille l'ordinateur", "verrouille la session"),
     "verrouiller", "Session verrouillée."),
]
_HEURE = _phrases("quelle heure est-il", "il est quelle heure", "quelle heure il est", "t'as l'heure",
                  "tu as l'heure", "quelle heure", "l'heure")
_DATE = _phrases("on est quel jour", "quel jour on est", "quel jour sommes-nous", "quelle est la date",
                 "quelle date on est", "on est le combien", "c'est quel jour aujourd'hui", "quel jour est-on",
                 "quel jour", "quelle date", "la date", "on est quel jour aujourd'hui", "quelle est la date du jour")
_BONJOUR = _phrases("bonjour", "salut", "coucou", "bonsoir", "hello", "yo")
_CA_VA = _phrases("ça va", "comment ça va", "comment vas-tu", "tu vas bien", "ça va toi", "la forme")


def _heure():
    m = datetime.now()
    if m.minute == 0:
        return f"Il est {m.hour} heures pile." if m.hour not in (0, 12) else ("Il est minuit." if m.hour == 0 else "Il est midi.")
    return f"Il est {m.hour} heures {m.minute}."


def _date():
    m = datetime.now()
    return f"Nous sommes le {agenda.JOURS[m.weekday()]} {1 if m.day == 1 else m.day}{'er' if m.day == 1 else ''} " \
           f"{MOIS[m.month - 1]} {m.year}."


def _salut():
    h = datetime.now().hour
    return "Bonsoir Florian !" if h >= 18 or h < 4 else "Bonjour Florian !"


# --- 2. Les réponses mémorisées ---

def charger():
    return memoire._lire(FICHIER)


def ajouter(questions, reponse):
    """Mémorise une réponse. questions = la question et ses variantes. Renvoie la fiche, ou None si invalide."""
    questions = [q.strip() for q in questions if isinstance(q, str) and normaliser(q)]
    if not questions or not isinstance(reponse, str) or not reponse.strip():
        return None
    with _verrou:
        liste = charger()
        cles = {normaliser(q) for q in questions}
        # Même question déjà connue : on remplace l'ancienne réponse
        liste = [r for r in liste if not cles & {normaliser(q) for q in r["questions"]}]
        fiche = {"id": uuid.uuid4().hex[:8], "questions": questions, "reponse": reponse.strip(),
                 "cree": datetime.now().isoformat(timespec="seconds")}
        liste.append(fiche)
        memoire._ecrire(FICHIER, liste)
    voix.preparer([fiche["reponse"]])          # l'audio est prêt : elle sera dite sans délai
    return fiche


def supprimer(identifiant):
    with _verrou:
        liste = charger()
        reste = [r for r in liste if r["id"] != identifiant]
        if len(reste) == len(liste):
            return False
        memoire._ecrire(FICHIER, reste)
        return True


def decrire():
    liste = charger()
    if not liste:
        return "Aucune réponse mémorisée."
    return "Réponses mémorisées :\n" + "\n".join(
        f"- [{r['id']}] « {' / '.join(r['questions'])} » → {r['reponse']}" for r in liste)


def _memorisee(cle):
    meilleure, score = None, 0
    for r in charger():
        for q in r["questions"]:
            n = normaliser(q)
            s = 1.0 if n == cle else difflib.SequenceMatcher(None, n, cle).ratio()
            if s > score:
                meilleure, score = r, s
    return meilleure["reponse"] if meilleure and score >= RESSEMBLANCE_MIN else None


# --- La recherche d'une réponse instantanée ---

def trouver(question, executer=True):
    """Renvoie la réponse instantanée à cette question (en faisant l'action s'il y en a une), ou None.
    executer=False : vérifie seulement s'il y en a une, sans rien faire."""
    cle = normaliser(question)
    if not cle or len(cle.split()) > 12:
        return None
    for phrases, action, reponse in _PC:
        if cle in phrases:
            if not executer:
                return reponse
            _texte, erreur = pc.executer(action, crans=5)
            if erreur:
                return None                    # on laisse Claude gérer
            evenements.emettre("pc_action", texte=reponse)
            return reponse
    if cle in _HEURE:
        return _heure()
    if cle in _DATE:
        return _date()
    if cle in _BONJOUR:
        return _salut()
    if cle in _CA_VA:
        return "Ça va bien, merci ! Et toi ?"
    return _memorisee(cle)


def preparer_voix():
    """Prépare l'audio du vocabulaire et des réponses mémorisées (au démarrage)."""
    voix.preparer(voix.VOCABULAIRE + [r["reponse"] for r in charger()])
