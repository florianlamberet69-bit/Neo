"""Les agents de Néo : des assistants spécialisés, et des tâches automatiques programmées.

data/agents.json contient :
- "assistants" : les personnalités spécialisées (nom, description, consignes, couleur) ;
- "actif" : l'assistant qui parle en ce moment (None = Néo normal) ;
- "taches" : les tâches automatiques (consigne, fréquence, heure, IA...) ;
- "journal" : les derniers résultats des tâches.
"""
import threading
import time
import uuid
from datetime import datetime, timedelta

from neo import config, memoire
from neo.agenda import FORMAT_HEURE

COULEURS = ["violet", "orange", "bleu", "rose", "turquoise", "ambre", "lime", "ciel", "menthe", "cuivre"]
FREQUENCES = ["quotidien", "hebdomadaire", "mensuel"]
JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MODELE_TACHES = "claude-haiku-5-5"       # l'IA la moins chère, par défaut pour les tâches automatiques
RATTRAPAGE = timedelta(hours=12)         # une tâche manquée (PC éteint) est rattrapée si le retard est < 12 h
TAILLE_JOURNAL = 50
_verrou = threading.Lock()

CONSIGNES_CONTEUR = "Tu es le Conteur de Florian : tu inventes des histoires pour son enfant, Ange, et pour toute la famille. Histoires courtes (2 à 3 minutes à lire) ou longues (10 minutes et plus, en chapitres si on te le demande), selon ce que Florian veut. Tu soignes : un début qui accroche, des personnages attachants avec un prénom, des sons et des répétitions que les enfants aiment, un petit suspense, et une fin douce et rassurante (surtout le soir, pour s'endormir). Vocabulaire simple, phrases vivantes, jamais de violence ni de peur durable. Tu gardes la continuité : avant d'inventer une suite, relis les histoires déjà rangées (outil fiches, Bibliothèque › Histoires pour Ange, catégorie « histoires ») pour retrouver les personnages (ex. Pixou, le petit renard) et ce qui leur est arrivé. Quand Florian aime une histoire ou te demande de la garder, range-la dans cette catégorie : titre, date du jour, longueur, personnages, un résumé de deux phrases et le texte complet. Tu peux proposer des idées d'histoires, des suites, et adapter une histoire à un thème (les animaux, l'espace, une émotion à apprivoiser, un moment de la journée d'Ange). À l'oral, raconte avec rythme et chaleur, sans titres ni listes."

ASSISTANTS_DEPART = [
    {"nom": "Comptable", "couleur": "lime",
     "description": "Dépenses, abonnements, budget",
     "consignes": "Tu es le comptable personnel de Florian. Tu analyses ses dépenses et ses abonnements "
                  "(outil fiches : depenses, abonnements), tu fais des totaux par mois et par catégorie, tu repères "
                  "ce qui augmente ou ce qui coûte cher, et tu proposes des économies concrètes. "
                  "Tu donnes des chiffres précis, en euros, et tu restes simple et rassurant."},
    {"nom": "Chef de chantier", "couleur": "orange",
     "description": "Projets, heures, tâches, clients",
     "consignes": "Tu es le chef de chantier de Florian. Tu suis ses projets, ses heures et ses tâches "
                  "(outil fiches : projets, heures, taches, contacts, journal). Tu fais des bilans par projet et "
                  "par client, tu signales les tâches en retard, tu aides à organiser la semaine et à préparer "
                  "devis et factures. Tu es direct, concret et organisé."},
    {"nom": "Secrétaire", "couleur": "ciel",
     "description": "Documents, agenda, courriers",
     "consignes": "Tu es le secrétaire de Florian. Tu surveilles ses documents administratifs qui expirent, "
                  "son agenda et ses échéances, tu l'aides à rédiger des courriers, des mails et des démarches "
                  "administratives (formules de politesse, ton adapté). Tu es précis et soigné."},
    {"nom": "Conteur", "couleur": "rose",
     "description": "Invente des histoires courtes ou longues pour Ange",
     "consignes": CONSIGNES_CONTEUR, "infos": ""},
    {"nom": "Bibliothécaire", "couleur": "violet",
     "description": "Liens, livres, recettes, discussions",
     "consignes": "Tu es le bibliothécaire de Florian. Tu ranges et retrouves ses documents, liens, livres, "
                  "recettes et discussions sauvegardées (outils fiches et discussions). Tu proposes des lectures "
                  "selon ses goûts, tu résumes des articles et tu l'aides à garder une bibliothèque bien classée."},
]

TACHES_DEPART = [
    {"nom": "Briefing du matin", "frequence": "quotidien", "heure": "08:00",
     "consigne": "Fais-moi le briefing du matin, en quelques lignes : la météo du jour, mes rendez-vous du jour, "
                 "mes tâches à faire et les échéances proches. Termine par une phrase motivante."},
    {"nom": "Bilan de la semaine", "frequence": "hebdomadaire", "jour": 4, "heure": "18:00",
     "consigne": "Fais le bilan de ma semaine (du lundi à aujourd'hui) : heures travaillées par projet, "
                 "tâches terminées et restantes, dépenses de la semaine. Reste court et clair."},
    {"nom": "Point du mois", "frequence": "mensuel", "jour": 1, "heure": "09:00",
     "consigne": "Fais le point du mois qui vient de se terminer : total des dépenses par catégorie, coût des "
                 "abonnements, heures travaillées, et les documents ou échéances à surveiller ce mois-ci."},
]


# --- Lecture / écriture ---

def _nouvel_id():
    return uuid.uuid4().hex[:8]


def _tout():
    donnees = memoire._lire(config.FICHIER_AGENTS)
    if not isinstance(donnees, dict) or "assistants" not in donnees:
        # Premier lancement : on prépare les assistants et les tâches de départ (tâches désactivées)
        donnees = {
            "assistants": [{"id": _nouvel_id(), **a} for a in ASSISTANTS_DEPART],
            "actif": None,
            "taches": [{"id": _nouvel_id(), "agent": None, "modele": MODELE_TACHES, "voix": False,
                        "actif": False, **t} for t in TACHES_DEPART],
            "journal": [],
        }
        memoire._ecrire(config.FICHIER_AGENTS, donnees)
    for cle, defaut in (("actif", None), ("taches", []), ("journal", [])):
        donnees.setdefault(cle, defaut)
    return donnees


def _ecrire(donnees):
    memoire._ecrire(config.FICHIER_AGENTS, donnees)


def charger():
    donnees = _tout()
    maintenant = datetime.now()
    taches = [{**t, "prochaine": prochain_creneau(t, maintenant).strftime("%Y-%m-%d %H:%M")} for t in donnees["taches"]]
    return {"assistants": donnees["assistants"], "actif": donnees["actif"], "taches": taches,
            "journal": donnees["journal"], "couleurs": COULEURS, "frequences": FREQUENCES,
            "modeles": {m: d["nom"] for m, d in config.MODELES.items()}}


# --- Les assistants ---

def _texte(valeur, taille):   # taille None = pas de limite
    return valeur.strip()[:taille] if isinstance(valeur, str) and valeur.strip() else None


def trouver_assistant(nom_ou_id, donnees=None):
    """Par identifiant ou par nom (sans tenir compte des majuscules)."""
    donnees = donnees or _tout()
    cible = str(nom_ou_id or "").strip().strip("[]").casefold()
    for a in donnees["assistants"]:
        if a["id"] == cible or a["nom"].casefold() == cible:
            return a
    return None


def assistant_actif():
    donnees = _tout()
    return next((a for a in donnees["assistants"] if a["id"] == donnees["actif"]), None)


def activer(identifiant):
    """Active un assistant (None = retour à Néo normal). Renvoie (assistant ou None, erreur)."""
    with _verrou:
        donnees = _tout()
        if identifiant is None:
            donnees["actif"] = None
            _ecrire(donnees)
            return None, None
        a = trouver_assistant(identifiant, donnees)
        if a is None:
            return None, "Assistant introuvable."
        donnees["actif"] = a["id"]
        _ecrire(donnees)
        return a, None


def _verifier_assistant(champs, complet):
    if not isinstance(champs, dict):
        return None, "Données invalides."
    propres = {}
    for cle, taille, obligatoire in (("nom", 40, True), ("description", 120, False), ("consignes", None, True),
                                     ("infos", None, False)):
        if cle in champs or complet:
            v = _texte(champs.get(cle), taille)
            if v is None and obligatoire:
                return None, f"Le champ « {cle} » est obligatoire."
            propres[cle] = v or ""
    if "couleur" in champs or complet:
        propres["couleur"] = champs.get("couleur") if champs.get("couleur") in COULEURS else "violet"
    return propres, None


def ajouter_assistant(champs):
    propres, erreur = _verifier_assistant(champs, True)
    if erreur:
        return None, erreur
    with _verrou:
        donnees = _tout()
        if trouver_assistant(propres["nom"], donnees):
            return None, "Un assistant porte déjà ce nom."
        a = {"id": _nouvel_id(), **propres}
        donnees["assistants"].append(a)
        _ecrire(donnees)
    return a, None


def modifier_assistant(identifiant, champs):
    propres, erreur = _verifier_assistant(champs, False)
    if erreur:
        return None, erreur
    with _verrou:
        donnees = _tout()
        for a in donnees["assistants"]:
            if a["id"] == identifiant:
                a.update(propres)
                _ecrire(donnees)
                return a, None
    return None, "Assistant introuvable."


def supprimer_assistant(identifiant):
    with _verrou:
        donnees = _tout()
        for a in donnees["assistants"]:
            if a["id"] == identifiant:
                donnees["assistants"].remove(a)
                if donnees["actif"] == identifiant:
                    donnees["actif"] = None
                for t in donnees["taches"]:          # les tâches confiées à cet assistant reviennent à Néo
                    if t.get("agent") == identifiant:
                        t["agent"] = None
                _ecrire(donnees)
                return a
    return None


# --- Les tâches automatiques ---

def dernier_creneau(t, maintenant):
    """La dernière date/heure prévue pour cette tâche, au plus tard maintenant."""
    h, m = map(int, t["heure"].split(":"))
    jour = maintenant.replace(hour=h, minute=m, second=0, microsecond=0)
    if t["frequence"] == "quotidien":
        return jour if jour <= maintenant else jour - timedelta(days=1)
    if t["frequence"] == "hebdomadaire":
        jour -= timedelta(days=(jour.weekday() - t.get("jour", 0)) % 7)
        return jour if jour <= maintenant else jour - timedelta(days=7)
    # mensuel (jour 1 à 28, pour qu'il existe chaque mois)
    creneau = jour.replace(day=t.get("jour", 1))
    if creneau > maintenant:
        creneau = _decaler_mois(creneau, -1)
    return creneau


def _decaler_mois(d, n):
    mois = d.month - 1 + n
    return d.replace(year=d.year + mois // 12, month=mois % 12 + 1)


def prochain_creneau(t, maintenant):
    """La prochaine exécution prévue (pour l'affichage)."""
    creneau = dernier_creneau(t, maintenant)
    if t["frequence"] == "quotidien":
        return creneau + timedelta(days=1)
    if t["frequence"] == "hebdomadaire":
        return creneau + timedelta(days=7)
    return _decaler_mois(creneau, 1)


def a_lancer(maintenant=None):
    """Les tâches actives dont l'heure est passée et qui n'ont pas encore tourné (retard < 12 h)."""
    maintenant = maintenant or datetime.now()
    resultat = []
    for t in _tout()["taches"]:
        if not t.get("actif"):
            continue
        creneau = dernier_creneau(t, maintenant)
        derniere = datetime.strptime(t["derniere"], "%Y-%m-%d %H:%M") if t.get("derniere") else None
        if (derniere is None or derniere < creneau) and maintenant - creneau <= RATTRAPAGE:
            resultat.append(t)
    return resultat


def _verifier_tache(champs, complet):
    if not isinstance(champs, dict):
        return None, "Données invalides."
    donnees = _tout()
    propres = {}
    for cle, taille in (("nom", 60), ("consigne", None)):
        if cle in champs or complet:
            v = _texte(champs.get(cle), taille)
            if v is None:
                return None, f"Le champ « {cle} » est obligatoire."
            propres[cle] = v
    if "frequence" in champs or complet:
        if champs.get("frequence") not in FREQUENCES:
            return None, "La fréquence doit être : quotidien, hebdomadaire ou mensuel."
        propres["frequence"] = champs["frequence"]
    if "heure" in champs or complet:
        if not isinstance(champs.get("heure"), str) or not FORMAT_HEURE.match(champs["heure"]):
            return None, "L'heure doit être au format HH:MM."
        propres["heure"] = champs["heure"]
    if "jour" in champs and champs["jour"] not in (None, ""):
        try:
            jour = int(champs["jour"])
        except (TypeError, ValueError):
            return None, "Le jour doit être un nombre."
        propres["jour"] = jour
    if "agent" in champs:
        agent = champs.get("agent") or None
        if agent is not None:
            a = trouver_assistant(agent, donnees)
            if a is None:
                return None, "Assistant introuvable."
            agent = a["id"]
        propres["agent"] = agent
    if "modele" in champs or complet:
        modele = champs.get("modele") or MODELE_TACHES
        if modele not in config.MODELES:
            return None, "IA inconnue."
        propres["modele"] = modele
    for cle in ("voix", "actif", "lot"):
        if cle in champs or complet:
            propres[cle] = champs.get(cle) is True
    return propres, None


def _jour_valide(t):
    if t["frequence"] == "hebdomadaire":
        return 0 <= t.get("jour", 0) <= 6
    if t["frequence"] == "mensuel":
        return 1 <= t.get("jour", 1) <= 28
    return True


def _maintenant():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def ajouter_tache(champs):
    propres, erreur = _verifier_tache(champs, True)
    if erreur:
        return None, erreur
    t = {"id": _nouvel_id(), "agent": None, **propres}
    t.setdefault("jour", {"hebdomadaire": 0, "mensuel": 1}.get(t["frequence"]))
    if not _jour_valide(t):
        return None, "Jour invalide (0 = lundi à 6 = dimanche, ou du 1 au 28 pour un mois)."
    if t["actif"]:
        t["derniere"] = _maintenant()      # pas d'exécution immédiate d'un créneau déjà passé
    with _verrou:
        donnees = _tout()
        donnees["taches"].append(t)
        _ecrire(donnees)
    return t, None


def modifier_tache(identifiant, champs):
    propres, erreur = _verifier_tache(champs, False)
    if erreur:
        return None, erreur
    with _verrou:
        donnees = _tout()
        for t in donnees["taches"]:
            if t["id"] == identifiant:
                ancien = dict(t)
                if propres.get("actif") and not t.get("actif"):
                    t["derniere"] = _maintenant()   # réactivée : on attend le prochain créneau
                t.update(propres)
                if "frequence" in propres and "jour" not in propres:
                    t["jour"] = {"hebdomadaire": 0, "mensuel": 1}.get(t["frequence"])
                if not _jour_valide(t):
                    t.clear()
                    t.update(ancien)
                    return None, "Jour invalide (0 = lundi à 6 = dimanche, ou du 1 au 28 pour un mois)."
                _ecrire(donnees)
                return t, None
    return None, "Tâche introuvable."


def supprimer_tache(identifiant):
    with _verrou:
        donnees = _tout()
        for t in donnees["taches"]:
            if t["id"] == identifiant:
                donnees["taches"].remove(t)
                _ecrire(donnees)
                return t
    return None


def trouver_tache(identifiant):
    return next((t for t in _tout()["taches"] if t["id"] == identifiant), None)


def marquer_lancee(identifiant):
    with _verrou:
        donnees = _tout()
        for t in donnees["taches"]:
            if t["id"] == identifiant:
                t["derniere"] = _maintenant()
                _ecrire(donnees)


def noter_resultat(tache, texte, erreur=None):
    """Garde le résultat dans le journal (les 50 derniers)."""
    with _verrou:
        donnees = _tout()
        donnees["journal"].insert(0, {"id": _nouvel_id(), "tache": tache["id"], "nom": tache["nom"],
                                      "date": _maintenant(), "texte": texte or "", "erreur": erreur})
        del donnees["journal"][TAILLE_JOURNAL:]
        _ecrire(donnees)


def vider_journal():
    with _verrou:
        donnees = _tout()
        donnees["journal"] = []
        _ecrire(donnees)


def decrire_tache(t):
    if t["frequence"] == "hebdomadaire":
        quand = f"chaque {JOURS_SEMAINE[t.get('jour') or 0]}"
    elif t["frequence"] == "mensuel":
        quand = f"le {t.get('jour') or 1} de chaque mois"
    else:
        quand = "chaque jour"
    agent = trouver_assistant(t["agent"]) if t.get("agent") else None
    return (f"[{t['id']}] {t['nom']} · {quand} à {t['heure']} · {'active' if t.get('actif') else 'désactivée'}"
            + (f" · confiée à {agent['nom']}" if agent else "") + f" · consigne : {t['consigne']}")


def lister_texte():
    donnees = _tout()
    lignes = ["Assistants :"] + [f"- [{a['id']}] {a['nom']} : {a['description']}" for a in donnees["assistants"]]
    lignes += ["Tâches automatiques :"] + ([f"- {decrire_tache(t)}" for t in donnees["taches"]] or ["(aucune)"])
    return "\n".join(lignes)


def boucle(executer):
    """Tourne en arrière-plan : vérifie toutes les 30 secondes s'il y a une tâche à lancer."""
    while True:
        try:
            for t in a_lancer():
                marquer_lancee(t["id"])
                executer(t)
        except Exception as erreur:          # une tâche qui plante ne doit pas arrêter la surveillance
            print(f"(Tâche automatique : erreur {erreur})")
        time.sleep(30)
