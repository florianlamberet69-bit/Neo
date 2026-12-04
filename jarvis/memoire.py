"""La mémoire de JARVIS : enregistre et relit l'historique et les souvenirs sur le disque."""
import json

from jarvis import config


def _lire(fichier):
    """Lit une liste dans un fichier JSON. Renvoie une liste vide si le fichier n'existe pas."""
    if not fichier.exists():
        return []
    try:
        return json.loads(fichier.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        print(f"(Attention : le fichier {fichier.name} est abîmé, je repars de zéro.)")
        return []


def _ecrire(fichier, donnees):
    """Écrit une liste dans un fichier JSON (et crée le dossier data/ si besoin)."""
    fichier.parent.mkdir(exist_ok=True)
    texte = json.dumps(donnees, ensure_ascii=False, indent=2)
    fichier.write_text(texte, encoding="utf-8")


# --- Historique des conversations ---

def charger_historique():
    return _lire(config.FICHIER_HISTORIQUE)


def sauver_historique(historique):
    _ecrire(config.FICHIER_HISTORIQUE, historique)


def messages_recents(historique):
    """Garde seulement les derniers messages, en commençant toujours par un message de Florian."""
    recents = historique[-config.MAX_MESSAGES:]
    while recents and recents[0]["role"] != "user":
        recents = recents[1:]
    return recents


# --- Souvenirs durables ---

def charger_souvenirs():
    return _lire(config.FICHIER_SOUVENIRS)


def ajouter_souvenir(fait):
    souvenirs = charger_souvenirs()
    souvenirs.append(fait)
    _ecrire(config.FICHIER_SOUVENIRS, souvenirs)


def retirer_souvenir(souvenir):
    """Retire un souvenir. Renvoie True s'il a été trouvé et supprimé, False sinon."""
    souvenirs = charger_souvenirs()
    cible = souvenir.strip().casefold()
    for s in souvenirs:
        if s.strip().casefold() == cible:
            souvenirs.remove(s)
            _ecrire(config.FICHIER_SOUVENIRS, souvenirs)
            return True
    return False


def tout_oublier():
    _ecrire(config.FICHIER_HISTORIQUE, [])
    _ecrire(config.FICHIER_SOUVENIRS, [])
