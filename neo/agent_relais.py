"""Les outils « pc » et « fichiers » : exécutés ici sur le PC, ou relayés vers l'agent du PC quand Néo est en ligne.

Néo en ligne (serveur) n'a ni tes fichiers ni ton PC. Le petit « agent PC » (neo/agent_pc.py), lancé avec
l'appli Néo sur ton PC, demande régulièrement au serveur s'il a quelque chose à faire (GET /agent/attente),
fait l'action sur le PC et renvoie le résultat (POST /agent/resultat). Si le PC est éteint, Néo le sait :
ces deux outils disparaissent de sa liste.
"""
import itertools
import queue
import threading
import time

from neo import config

ATTENTE_MAX = 25            # s : une demande de l'agent reste ouverte au plus 25 s (puis il redemande)
ABSENT_APRES = 45           # s sans nouvelles de l'agent : le PC est considéré comme éteint
DELAI_RESULTAT = 90         # s : au-delà, l'action est abandonnée (fichier énorme, PC figé…)

_a_faire = queue.Queue()
_resultats = {}             # identifiant → [Event, (texte, erreur)]
_numeros = itertools.count(1)
_derniere_visite = 0.0
_tour = 0                   # numéro du message de Florian (les confirmations de l'agent en dépendent)


# --- Le même travail, ici ou sur l'agent ---

def executer_local(outil, entree, tour=None):
    """Exécute l'outil sur CE PC. Renvoie (texte, erreur)."""
    from neo import fichiers_pc, pc
    entree = entree if isinstance(entree, dict) else {}
    if tour is not None:
        while pc._tour < tour:          # l'agent suit les messages de Florian (pour « tu confirmes ? »)
            pc.nouveau_tour()
    if outil == "pc":
        return pc.executer(entree.get("action"), entree.get("cible"), entree.get("crans"), entree.get("confirme") is True)
    if outil == "fichiers":
        return fichiers_pc.executer(
            entree.get("action"), entree.get("chemin"), entree.get("recherche"), entree.get("debut"),
            dans_contenu=entree.get("dans_contenu") is True, chemins=entree.get("chemins"),
            destination=entree.get("destination"), nom=entree.get("nom"), contenu=entree.get("contenu"),
            confirme=entree.get("confirme") is True)
    return None, f"Outil inconnu : {outil}"


def executer(outil, entree):
    """Pour cerveau.py : sur le PC, tout de suite ; en ligne, par l'agent du PC."""
    if config.SUR_PC:
        return executer_local(outil, entree)
    if not connecte():
        return None, "Le PC de Florian est éteint ou l'agent Néo n'y tourne pas : impossible pour le moment."
    numero = str(next(_numeros))
    fin = threading.Event()
    _resultats[numero] = [fin, (None, "Le PC n'a pas répondu à temps.")]
    _a_faire.put({"id": numero, "outil": outil, "entree": entree, "tour": _tour})
    fin.wait(DELAI_RESULTAT)
    return _resultats.pop(numero)[1]


def nouveau_tour():
    global _tour
    _tour += 1


def connecte():
    return config.SUR_PC or time.monotonic() - _derniere_visite < ABSENT_APRES


# --- Côté serveur : ce que l'agent vient chercher et rapporter ---

def attendre_taches():
    """L'agent demande du travail : renvoie la liste des actions (vide après ATTENTE_MAX secondes)."""
    global _derniere_visite
    _derniere_visite = time.monotonic()
    taches = []
    try:
        taches.append(_a_faire.get(timeout=ATTENTE_MAX))
        while True:
            taches.append(_a_faire.get_nowait())
    except queue.Empty:
        pass
    _derniere_visite = time.monotonic()
    return taches


def rendre(numero, texte, erreur):
    """L'agent rapporte le résultat d'une action."""
    global _derniere_visite
    _derniere_visite = time.monotonic()
    attente = _resultats.get(str(numero))
    if attente:
        attente[1] = (texte if isinstance(texte, str) else None, erreur if isinstance(erreur, str) else None)
        attente[0].set()
