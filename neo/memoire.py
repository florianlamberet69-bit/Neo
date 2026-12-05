"""La mémoire de Néo : enregistre et relit l'historique et les souvenirs sur le disque."""
import json
import re
import threading
import uuid
from datetime import datetime, timedelta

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


def _lire_moment(texte):
    try:
        return datetime.fromisoformat(texte) if texte else None
    except (TypeError, ValueError):
        return None


def _duree(ecart):
    minutes = int(ecart.total_seconds() // 60)
    if minutes < 60:
        return f"{minutes} minutes"
    heures = minutes // 60
    if heures < 24:
        return f"{heures} h {minutes % 60:02d}"
    return f"{heures // 24} jour(s)"


def messages_pour_claude(historique):
    """Les messages récents tels qu'envoyés à Claude : rôle et texte, plus la trace des outils utilisés."""
    # Pour Claude : seulement le rôle et le texte, plus la trace des outils utilisés pour chaque réponse
    # (sans elle, Néo croyait avoir inventé ses réponses passées et s'en excusait sans cesse)
    messages = []
    precedent = None                         # le moment du message précédent (pour repérer les pauses)
    for m in messages_recents(historique):
        contenu = m["content"]
        moment = _lire_moment(m.get("moment"))
        if m["role"] == "user" and moment and precedent and moment - precedent >= timedelta(minutes=15):
            # Florian revient après une pause : « on en était où ? » porte sur le sujet d'avant
            contenu = f"[Florian revient après {_duree(moment - precedent)} sans parler]\n{contenu}"
        precedent = moment or precedent
        if m["role"] == "user" and m.get("transcription"):
            contenu += f"\n\n[{m['transcription']}]"
        if m["role"] == "assistant" and m.get("outils"):
            contenu += "\n\n[Trace interne, invisible pour Florian — outils réellement utilisés pour cette réponse : " \
                       + " ; ".join(m["outils"]) + "]"
        messages.append({"role": m["role"], "content": contenu})
    return messages


# --- Souvenirs durables ---
# Un souvenir : { id, texte, origine, rubrique, date, important, liens }
# (les anciens n'ont pas de date ; id, important et liens sont ajoutés tout seuls)

_verrou_souvenirs = threading.RLock()   # une seule modification du fichier à la fois


def _normaliser(s):
    """Les anciens souvenirs : origine "inconnue" ; sans rubrique : "non classé"."""
    if isinstance(s, str):
        s = {"texte": s, "origine": "inconnue"}
    s.setdefault("rubrique", RUBRIQUE_PAR_DEFAUT)
    s.setdefault("important", False)
    s.setdefault("liens", [])
    s.setdefault("date", None)
    return s


def nettoyer_rubrique(rubrique):
    """« Famille » et «  famille » deviennent « famille » (pour éviter les doublons)."""
    rubrique = (rubrique or "").strip().lower()[:30]
    return rubrique or RUBRIQUE_PAR_DEFAUT


def charger_souvenirs_details():
    """Les souvenirs avec leur origine : "florian" (tu l'as demandé) ou "neo" (il l'a décidé seul)."""
    with _verrou_souvenirs:
        souvenirs = [_normaliser(s) for s in _lire(config.FICHIER_SOUVENIRS)]
        manquants = [s for s in souvenirs if not s.get("id")]
        for s in manquants:                       # chaque souvenir reçoit un identifiant, une fois pour toutes
            s["id"] = uuid.uuid4().hex[:8]
        if manquants:
            _ecrire(config.FICHIER_SOUVENIRS, souvenirs)
        return souvenirs


def charger_souvenirs():
    """Juste les textes des souvenirs (c'est ce que lit Claude)."""
    return [s["texte"] for s in charger_souvenirs_details()]


def ajouter_souvenir(fait, origine="florian", rubrique=None):
    with _verrou_souvenirs:
        souvenirs = charger_souvenirs_details()
        nouveau = {"id": uuid.uuid4().hex[:8], "texte": fait, "origine": origine,
                   "rubrique": nettoyer_rubrique(rubrique), "date": datetime.now().isoformat(timespec="minutes"),
                   "important": False, "liens": []}
        souvenirs.append(nouveau)
        _ecrire(config.FICHIER_SOUVENIRS, souvenirs)
        return nouveau


def _trouver(souvenirs, texte):
    """Cherche un souvenir par son texte (sans tenir compte des majuscules)."""
    # Au cas où Claude recopie aussi l'étiquette « [rubrique : ...] », on l'enlève
    cible = re.sub(r"\s*\[rubrique\s*:[^\]]*\]\s*$", "", texte).strip().casefold()
    for s in souvenirs:
        if s["texte"].strip().casefold() == cible:
            return s
    return None


def _par_id(souvenirs, identifiant):
    return next((s for s in souvenirs if s["id"] == identifiant), None)


def _supprimer(souvenirs, s):
    """Retire un souvenir et les liens qui menaient à lui."""
    souvenirs.remove(s)
    for autre in souvenirs:
        if s["id"] in autre["liens"]:
            autre["liens"].remove(s["id"])
    _ecrire(config.FICHIER_SOUVENIRS, souvenirs)


def retirer_souvenir(souvenir):
    """Retire un souvenir. Renvoie True s'il a été trouvé et supprimé, False sinon."""
    with _verrou_souvenirs:
        souvenirs = charger_souvenirs_details()
        s = _trouver(souvenirs, souvenir)
        if s is None:
            return False
        _supprimer(souvenirs, s)
        return True


def supprimer_souvenir(identifiant):
    """Supprime un souvenir par son identifiant. Renvoie le souvenir supprimé, ou None."""
    with _verrou_souvenirs:
        souvenirs = charger_souvenirs_details()
        s = _par_id(souvenirs, identifiant)
        if s is not None:
            _supprimer(souvenirs, s)
        return s


def modifier_souvenir(identifiant, texte=None, rubrique=None, important=None):
    """Change le texte, la rubrique ou l'importance d'un souvenir. Renvoie le souvenir, ou None."""
    with _verrou_souvenirs:
        souvenirs = charger_souvenirs_details()
        s = _par_id(souvenirs, identifiant)
        if s is None:
            return None
        if texte is not None:
            s["texte"] = texte
        if rubrique is not None:
            s["rubrique"] = nettoyer_rubrique(rubrique)
        if important is not None:
            s["important"] = bool(important)
        _ecrire(config.FICHIER_SOUVENIRS, souvenirs)
        return s


def basculer_lien(identifiant, autre):
    """Relie deux souvenirs (ou les délie s'ils l'étaient). Renvoie True = reliés, False = déliés, None = introuvable."""
    with _verrou_souvenirs:
        souvenirs = charger_souvenirs_details()
        a, b = _par_id(souvenirs, identifiant), _par_id(souvenirs, autre)
        if a is None or b is None or a is b:
            return None
        relies = b["id"] not in a["liens"] and a["id"] not in b["liens"]
        for x, y in ((a, b), (b, a)):
            if relies:
                x["liens"].append(y["id"])
            elif y["id"] in x["liens"]:
                x["liens"].remove(y["id"])
        _ecrire(config.FICHIER_SOUVENIRS, souvenirs)
        return relies


def classer_souvenir(souvenir, rubrique):
    """Range un souvenir dans une rubrique. Renvoie la rubrique, ou None si introuvable."""
    with _verrou_souvenirs:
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
    with _verrou_souvenirs:
        _ecrire(config.FICHIER_SOUVENIRS, [])
    _ecrire(config.FICHIER_HISTORIQUE, [])
