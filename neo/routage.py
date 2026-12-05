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
# Le bavardage (« je vais bien merci », « c'est sympa », « ouais carrément ») : l'IA rapide répond aussi bien,
# et presque instantanément
BAVARDAGE = re.compile(
    r"^(?:(?:oui|ouais|non|ok|okay|bon|ben|ah|oh|eh bien|super|genial|top|parfait|cool|magnifique|excellent"
    r"|merci|d'accord|si si|bien sur|carrement|exactement|tout a fait|pas mal|haha|ahah|mdr|trop bien|nickel"
    r"|je vais bien|ca va|moi aussi|toi aussi|bonne soiree|bonne journee|bonne nuit|a demain|a plus|bravo"
    r"|c'est (?:sympa|gentil|cool|top|super|genial|parfait|pas mal|bien|vrai|drole|marrant|note|bon|beau"
    r"|magnifique|interessant|dommage|nul))\b[\s,!.]*)+")
QUESTION = re.compile(r"\b(quel|quelle|quels|quelles|quoi|comment|pourquoi|combien|ou|qui|est-ce|peux|pourrais"
                      r"|sais|connais|dis-moi|explique)\b")
POLITESSE = re.compile(r"^(merci|salut|bonjour|bonsoir|coucou|ok|d'accord|super|parfait|genial|top)\b")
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
    if REFLEXION.search(texte):
        return False
    if COMMANDES.match(texte):
        # « super, et quel temps demain ? » : la politesse du début ne suffit pas, il y a une vraie question
        sans_ca_va = re.sub(r"comment (ca va|vas[ -]?tu|tu vas|ca se passe)", "", texte)
        return not (POLITESSE.match(texte) and QUESTION.search(sans_ca_va))
    # Bavardage court, sans vraie question (« merci Léo c'est sympa », « ouais je veux bien »)
    return len(texte.split()) <= 8 and bool(BAVARDAGE.match(texte)) and not QUESTION.search(texte)


def modele_rapide(modele_choisi):
    """L'IA rapide, sauf si celle choisie est déjà la moins chère."""
    rapide = config.MODELE_RAPIDE
    if rapide not in config.MODELES or modele_choisi not in config.MODELES:
        return modele_choisi
    prix = lambda m: config.MODELES[m]["prix"][1]
    return rapide if prix(rapide) < prix(modele_choisi) else modele_choisi
