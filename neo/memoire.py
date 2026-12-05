"""La mémoire de Néo : enregistre et relit l'historique et les souvenirs sur le disque."""
import json
import re
import threading
import uuid
from datetime import datetime

from neo import config

RUBRIQUE_PAR_DEFAUT = "non classé"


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

def _normaliser(s):
    """Les anciens souvenirs : origine "inconnue" ; sans rubrique : "non classé"."""
    if isinstance(s, str):
        s = {"texte": s, "origine": "inconnue"}
    s.setdefault("rubrique", RUBRIQUE_PAR_DEFAUT)
    return s


def nettoyer_rubrique(rubrique):
    """« Famille » et «  famille » deviennent « famille » (pour éviter les doublons)."""
    rubrique = (rubrique or "").strip().lower()[:30]
    return rubrique or RUBRIQUE_PAR_DEFAUT


def charger_souvenirs_details():
    """Les souvenirs avec leur origine : "florian" (tu l'as demandé) ou "neo" (il l'a décidé seul)."""
    return [_normaliser(s) for s in _lire(config.FICHIER_SOUVENIRS)]


def charger_souvenirs():
    """Juste les textes des souvenirs (c'est ce que lit Claude)."""
    return [s["texte"] for s in charger_souvenirs_details()]


def ajouter_souvenir(fait, origine="florian", rubrique=None):
    souvenirs = charger_souvenirs_details()
    souvenirs.append({"texte": fait, "origine": origine, "rubrique": nettoyer_rubrique(rubrique)})
    _ecrire(config.FICHIER_SOUVENIRS, souvenirs)


def _trouver(souvenirs, texte):
    """Cherche un souvenir par son texte (sans tenir compte des majuscules)."""
    # Au cas où Claude recopie aussi l'étiquette « [rubrique : ...] », on l'enlève
    cible = re.sub(r"\s*\[rubrique\s*:[^\]]*\]\s*$", "", texte).strip().casefold()
    for s in souvenirs:
        if s["texte"].strip().casefold() == cible:
            return s
    return None


def retirer_souvenir(souvenir):
    """Retire un souvenir. Renvoie True s'il a été trouvé et supprimé, False sinon."""
    souvenirs = charger_souvenirs_details()
    s = _trouver(souvenirs, souvenir)
    if s is None:
        return False
    souvenirs.remove(s)
    _ecrire(config.FICHIER_SOUVENIRS, souvenirs)
    return True


def classer_souvenir(souvenir, rubrique):
    """Range un souvenir dans une rubrique. Renvoie la rubrique, ou None si introuvable."""
    souvenirs = charger_souvenirs_details()
    s = _trouver(souvenirs, souvenir)
    if s is None:
        return None
    s["rubrique"] = nettoyer_rubrique(rubrique)
    _ecrire(config.FICHIER_SOUVENIRS, souvenirs)
    return s["rubrique"]


# --- Bloc-notes (partagé entre Florian et Néo) ---

_verrou_notes = threading.Lock()   # une seule modification du fichier à la fois


def charger_notes():
    return _lire(config.FICHIER_NOTES)


def ajouter_note(texte, auteur="florian"):
    with _verrou_notes:
        notes = charger_notes()
        note = {"id": uuid.uuid4().hex[:8], "texte": texte, "auteur": auteur,
                "date": datetime.now().isoformat(timespec="minutes")}
        notes.append(note)
        _ecrire(config.FICHIER_NOTES, notes)
        return note


def modifier_note(identifiant, texte):
    """Change le texte d'une note. Renvoie True si elle a été trouvée."""
    with _verrou_notes:
        notes = charger_notes()
        for n in notes:
            if n["id"] == identifiant:
                n["texte"] = texte
                _ecrire(config.FICHIER_NOTES, notes)
                return True
        return False


def supprimer_note(identifiant):
    """Supprime une note. Renvoie la note supprimée, ou None si introuvable."""
    with _verrou_notes:
        notes = charger_notes()
        for n in notes:
            if n["id"] == identifiant:
                notes.remove(n)
                _ecrire(config.FICHIER_NOTES, notes)
                return n
        return None


def tout_oublier():
    _ecrire(config.FICHIER_HISTORIQUE, [])
    _ecrire(config.FICHIER_SOUVENIRS, [])
