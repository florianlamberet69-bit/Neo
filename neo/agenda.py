"""L'agenda de Néo : tes rendez-vous (rangés dans data/agenda.json) et leurs rappels."""
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta

from neo import config, evenements, memoire

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
CHAMPS = ("titre", "date", "heure", "fin", "lieu")          # ce qu'un rendez-vous peut contenir
FORMAT_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")            # AAAA-MM-JJ, ex. 2026-12-07
FORMAT_HEURE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")     # HH:MM, de 00:00 à 23:59
_verrou = threading.Lock()                                  # une seule modification du fichier à la fois
_rappels_faits = set()                                      # les rendez-vous déjà annoncés


def charger():
    """Tous les rendez-vous, triés par date puis par heure."""
    rdv = memoire._lire(config.FICHIER_AGENDA)   # (on réutilise la lecture JSON de memoire.py)
    return sorted(rdv, key=lambda e: (e["date"], e.get("heure", "")))


def verifier(champs):
    """Vérifie et nettoie un rendez-vous. Renvoie (rendez-vous, None) ou (None, message d'erreur)."""
    propre = {}
    for cle in CHAMPS:
        valeur = champs.get(cle)
        if valeur is None:
            continue
        if not isinstance(valeur, str) or len(valeur) > 200:
            return None, f"Le champ « {cle} » est invalide."
        if valeur.strip():                # un champ vide = pas de valeur (ex. pas d'heure)
            propre[cle] = valeur.strip()
    if "titre" not in propre:
        return None, "Il faut un titre."
    if not FORMAT_DATE.match(propre.get("date", "")):
        return None, "La date doit être au format AAAA-MM-JJ."
    try:
        date.fromisoformat(propre["date"])
    except ValueError:
        return None, "Cette date n'existe pas."
    for cle in ("heure", "fin"):
        if cle in propre and not FORMAT_HEURE.match(propre[cle]):
            return None, f"« {cle} » doit être une heure au format HH:MM."
    return propre, None


def ajouter(champs, auteur):
    propre, erreur = verifier(champs)
    if erreur:
        return None, erreur
    with _verrou:
        rdv = memoire._lire(config.FICHIER_AGENDA)
        nouveau = {"id": uuid.uuid4().hex[:8], **propre, "auteur": auteur}
        rdv.append(nouveau)
        memoire._ecrire(config.FICHIER_AGENDA, rdv)
    return nouveau, None


def modifier(identifiant, champs):
    """Change seulement les champs donnés (un champ vide l'efface). Renvoie (rendez-vous, erreur)."""
    with _verrou:
        rdv = memoire._lire(config.FICHIER_AGENDA)
        for i, e in enumerate(rdv):
            if e["id"] == identifiant:
                fusion = {**{c: e[c] for c in CHAMPS if c in e},
                          **{c: champs[c] for c in CHAMPS if champs.get(c) is not None}}
                propre, erreur = verifier(fusion)
                if erreur:
                    return None, erreur
                rdv[i] = {"id": e["id"], **propre, "auteur": e.get("auteur", "florian")}
                memoire._ecrire(config.FICHIER_AGENDA, rdv)
                _rappels_faits.discard(e["id"])     # nouvelle heure = nouveau rappel
                return rdv[i], None
    return None, "Rendez-vous introuvable : vérifie l'identifiant entre crochets."


def supprimer(identifiant):
    """Supprime un rendez-vous. Renvoie celui qui a été supprimé, ou None."""
    with _verrou:
        rdv = memoire._lire(config.FICHIER_AGENDA)
        for e in rdv:
            if e["id"] == identifiant:
                rdv.remove(e)
                memoire._ecrire(config.FICHIER_AGENDA, rdv)
                return e
    return None


def a_venir(jours=60):
    """Les rendez-vous d'aujourd'hui jusqu'à dans `jours` jours."""
    debut, fin = date.today().isoformat(), (date.today() + timedelta(days=jours)).isoformat()
    return [e for e in charger() if debut <= e["date"] <= fin]


def decrire(e):
    """Une ligne lisible, ex. « lundi 07/12/2026 14:00-15:00 : Garage (Lyon) »."""
    jour = date.fromisoformat(e["date"])
    horaire = e.get("heure", "toute la journée") + (f"-{e['fin']}" if e.get("fin") else "")
    texte = f"{JOURS[jour.weekday()]} {jour.strftime('%d/%m/%Y')} {horaire} : {e['titre']}"
    return texte + (f" ({e['lieu']})" if e.get("lieu") else "")


def phrase_rappel(e):
    """Ce que Néo dit à voix haute, ex. « Rappel : Garage, à 14 heures 30. »"""
    h, m = e["heure"].split(":")
    heure = f"{int(h)} heure{'s' if int(h) > 1 else ''}" + (f" {m}" if m != "00" else "")
    return f"Rappel : {e['titre']}, à {heure}."


def boucle_rappels(annoncer):
    """Tourne en arrière-plan : prévient RAPPEL_MINUTES avant chaque rendez-vous qui a une heure."""
    while True:
        try:
            maintenant = datetime.now()
            for e in charger():
                if not e.get("heure") or e["id"] in _rappels_faits:
                    continue
                debut = datetime.fromisoformat(f"{e['date']}T{e['heure']}")
                if 0 <= (debut - maintenant).total_seconds() / 60 <= config.RAPPEL_MINUTES:
                    _rappels_faits.add(e["id"])
                    evenements.emettre("rappel", texte=decrire(e))
                    annoncer(e)
        except Exception as erreur:          # fichier abîmé... : on réessaiera au prochain tour
            print(f"(Rappels : {erreur})")
        time.sleep(30)                       # on vérifie toutes les 30 secondes
