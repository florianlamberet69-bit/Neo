"""Le vocabulaire de Florian : les mots que la transcription déforme, et ce qu'ils veulent vraiment dire.

Ex. « en jeu » → « Ange », « et rien » → « Earine ». Appris par Néo (outil « vocabulaire ») ou demandé par
Florian (« quand tu entends "en jeu", c'est Ange »). La version corrigée est proposée à Néo comme une piste
(« en jeu » peut aussi vraiment vouloir dire « en jeu ») : il choisit selon le sens de la phrase.
"""
import re
import threading

from neo import config, memoire

FICHIER = config.DOSSIER_DATA / "vocabulaire.json"
_verrou = threading.Lock()


def charger():
    liste = memoire._lire(FICHIER)
    return [c for c in liste if isinstance(c, dict) and c.get("entendu") and c.get("voulu")]


def ajouter(entendu, voulu):
    entendu, voulu = (entendu or "").strip().lower(), (voulu or "").strip()
    if not entendu or not voulu or entendu == voulu.lower() or len(entendu) < 2:
        return False
    with _verrou:
        liste = [c for c in charger() if c["entendu"] != entendu]
        liste.append({"entendu": entendu, "voulu": voulu})
        memoire._ecrire(FICHIER, liste)
    return True


def supprimer(entendu):
    entendu = (entendu or "").strip().lower()
    with _verrou:
        liste = charger()
        reste = [c for c in liste if c["entendu"] != entendu]
        if len(reste) == len(liste):
            return False
        memoire._ecrire(FICHIER, reste)
        return True


def corriger(texte):
    """Remplace les déformations connues dans une phrase transcrite (mots entiers seulement)."""
    if not texte:
        return texte
    for c in sorted(charger(), key=lambda c: -len(c["entendu"])):   # les plus longues d'abord
        texte = re.sub(rf"(?<![\w']){re.escape(c['entendu'])}(?![\w'])", c["voulu"], texte, flags=re.IGNORECASE)
    return texte


def decrire():
    liste = charger()
    if not liste:
        return "Aucune correction de vocabulaire."
    return "Corrections de transcription connues : " + " ; ".join(
        f"« {c['entendu']} » → « {c['voulu']} »" for c in liste)
