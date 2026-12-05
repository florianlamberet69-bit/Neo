"""Les discussions avec Néo, sauvegardées et classées (Bibliothèque › Discussions).

data/discussions.json contient :
- "liste" : les discussions sauvegardées (titre, classement, dates, messages) ;
- "courante" : l'identifiant de la discussion en cours si elle a déjà été sauvegardée
  (une nouvelle sauvegarde la met à jour au lieu de créer un doublon).
"""
import threading
import uuid
from datetime import datetime

from neo import config, memoire

CLASSEMENTS = ["travail", "perso", "idées", "recherches", "administratif", "non classé"]
_verrou = threading.Lock()


def _tout():
    donnees = memoire._lire(config.FICHIER_DISCUSSIONS)
    if not isinstance(donnees, dict):
        donnees = {}
    donnees.setdefault("liste", [])
    donnees.setdefault("courante", None)
    return donnees


def _ecrire(donnees):
    memoire._ecrire(config.FICHIER_DISCUSSIONS, donnees)


def _maintenant():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def titre_auto(messages):
    """Le début du premier message de Florian, ex. « Combien d'heures cette semaine ? »."""
    for m in messages:
        if m.get("role") == "user" and isinstance(m.get("content"), str) and m["content"].strip():
            texte = " ".join(m["content"].split())
            return texte if len(texte) <= 60 else texte[:57].rstrip() + "…"
    return "Discussion du " + datetime.now().strftime("%d/%m/%Y")


def _resume(d):
    """Une discussion sans ses messages (pour la liste)."""
    return {k: v for k, v in d.items() if k != "messages"} | {"nb_messages": len(d.get("messages", []))}


def charger():
    """Les discussions, les plus récentes d'abord, sans leurs messages."""
    donnees = _tout()
    liste = sorted(donnees["liste"], key=lambda d: d.get("modifiee", ""), reverse=True)
    return {"discussions": [_resume(d) for d in liste], "courante": donnees["courante"],
            "classements": classements(donnees)}


def classements(donnees=None):
    donnees = donnees or _tout()
    utilises = {d.get("classement", "non classé") for d in donnees["liste"]}
    return CLASSEMENTS + sorted(utilises - set(CLASSEMENTS))


def lire(identifiant):
    for d in _tout()["liste"]:
        if d["id"] == identifiant:
            return d
    return None


def sauvegarder(messages, titre=None, classement=None):
    """Range la conversation en cours. Si elle était déjà sauvegardée, on met à jour la même fiche.
    Renvoie (discussion, erreur)."""
    messages = [m for m in messages if isinstance(m.get("content"), str)]
    if not messages:
        return None, "La conversation est vide : rien à sauvegarder."
    with _verrou:
        donnees = _tout()
        d = next((x for x in donnees["liste"] if x["id"] == donnees["courante"]), None)
        if d is None:
            d = {"id": uuid.uuid4().hex[:8], "titre": titre_auto(messages), "classement": "non classé",
                 "creee": _maintenant()}
            donnees["liste"].append(d)
            donnees["courante"] = d["id"]
        d["messages"] = list(messages)
        d["modifiee"] = _maintenant()
        if titre and titre.strip():
            d["titre"] = titre.strip()[:120]
        if classement and classement.strip():
            d["classement"] = memoire.nettoyer_rubrique(classement)
        _ecrire(donnees)
    return d, None


def nouvelle_conversation():
    """La prochaine sauvegarde créera une nouvelle discussion."""
    with _verrou:
        donnees = _tout()
        donnees["courante"] = None
        _ecrire(donnees)


def reprendre(identifiant):
    """La discussion choisie redevient la conversation en cours. Renvoie ses messages, ou None."""
    with _verrou:
        donnees = _tout()
        d = next((x for x in donnees["liste"] if x["id"] == identifiant), None)
        if d is None:
            return None
        donnees["courante"] = d["id"]
        _ecrire(donnees)
    return list(d.get("messages", []))


def modifier(identifiant, titre=None, classement=None):
    with _verrou:
        donnees = _tout()
        for d in donnees["liste"]:
            if d["id"] == identifiant:
                if isinstance(titre, str) and titre.strip():
                    d["titre"] = titre.strip()[:120]
                if isinstance(classement, str) and classement.strip():
                    d["classement"] = memoire.nettoyer_rubrique(classement)
                _ecrire(donnees)
                return d
    return None


def supprimer(identifiant):
    with _verrou:
        donnees = _tout()
        for d in donnees["liste"]:
            if d["id"] == identifiant:
                donnees["liste"].remove(d)
                if donnees["courante"] == identifiant:
                    donnees["courante"] = None
                _ecrire(donnees)
                return d
    return None


# --- Ce que lit Néo ---

def lister_texte():
    liste = charger()["discussions"]
    if not liste:
        return "Aucune discussion sauvegardée."
    return "Discussions sauvegardées :\n" + "\n".join(
        f"- [{d['id']}] {d['titre']} · classement : {d.get('classement', 'non classé')} · "
        f"{d.get('modifiee', '')} · {d['nb_messages']} messages" for d in liste[:80])


def lire_texte(identifiant, limite=12000):
    d = lire(identifiant)
    if d is None:
        return None
    lignes = [f"Discussion « {d['titre']} » ({d.get('classement')}, {d.get('creee')})"]
    for m in d.get("messages", []):
        lignes.append(("Florian : " if m["role"] == "user" else "Néo : ") + m["content"])
    texte = "\n".join(lignes)
    return texte if len(texte) <= limite else "(début coupé)\n" + texte[-limite:]
