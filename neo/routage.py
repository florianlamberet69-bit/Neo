"""Le choix de l'IA : les petites demandes vont à l'IA rapide (Haiku), le reste à l'IA choisie dans l'interface."""
import re
import unicodedata

from neo import config

MOTS_MAX = 10     # au-delà, ce n'est plus une « petite » demande

# Débuts de phrase typiques d'une commande simple (comparés sans accents ni majuscules)
COMMANDES = re.compile(
    r"^(monte|baisse|augmente|diminue|remets?|coupe|mets?|lance|ouvre|ferme|joue|reprends?|arrete|stoppe"
    r"|passe|suivant|precedent|pause|verrouille|note|ajoute|rappelle[ -]moi|supprime|efface|montre"
    r"|quelle heure|quel jour|quelle date|on est (quel|le)|il est quelle heure|merci|salut|bonjour|bonsoir"
    r"|coucou|ca va|comment ca va|bonne nuit|a plus|ok|d'accord|super|parfait|genial|top)\b")
# Mots qui demandent de vraiment réfléchir, même dans une phrase courte
REFLEXION = re.compile(r"\b(pourquoi|comment faire|explique|analyse|compare|resume|redige|ecris|calcule"
                       r"|conseil|avis|traduis|corrige|lis|regarde|cherche|trouve)\b")


def _normaliser(texte):
    texte = unicodedata.normalize("NFD", texte.lower())
    texte = "".join(c for c in texte if unicodedata.category(c) != "Mn")
    texte = re.sub(r"\bn[e]o\b[\s,]*", "", texte)          # « Néo, monte le son » → « monte le son »
    return re.sub(r"[^\w' -]", " ", texte).strip()


def est_simple(question):
    """True si la demande est une petite commande ou une politesse (pas besoin de la plus grosse IA)."""
    if not config.ROUTAGE_RAPIDE or not isinstance(question, str):
        return False
    texte = _normaliser(question)
    if not texte or len(texte.split()) > MOTS_MAX:
        return False
    return bool(COMMANDES.match(texte)) and not REFLEXION.search(texte)


def modele_rapide(modele_choisi):
    """L'IA rapide, sauf si celle choisie est déjà la moins chère."""
    rapide = config.MODELE_RAPIDE
    if rapide not in config.MODELES or modele_choisi not in config.MODELES:
        return modele_choisi
    prix = lambda m: config.MODELES[m]["prix"][1]
    return rapide if prix(rapide) < prix(modele_choisi) else modele_choisi
