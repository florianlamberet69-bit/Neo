"""L'outil « telephone » : SMS, appels, mails et applis du téléphone de Florian (appli Android de Néo).

Néo (sur le serveur) n'a pas le téléphone en main. Quand il veut agir, il envoie l'action à l'appli Néo du
téléphone par le canal d'annonces (événement « telephone_action », réservé à cette page) ; l'appli la fait
(window.NeoAndroid.agir) et renvoie le résultat par POST /telephone/resultat.

Sécurité : un SMS ou un appel ne part qu'après un « oui » de Florian, dit APRÈS que Néo lui a relu le
destinataire et le message (même principe que l'extinction du PC). Un mail s'ouvre tout prêt dans l'appli de
mail : c'est Florian qui appuie sur « Envoyer ».
"""
import itertools
import re
import threading
import time

DELAI_RESULTAT = 60          # s : le temps de répondre à une demande d'autorisation Android
DELAI_CONFIRMATION = 120     # s pour répondre « oui »
ACTIONS = ("sms", "appeler", "mail", "ouvrir_appli", "lien", "applis", "contact",
           "media", "musique", "ecran", "toucher", "appui_long", "ecrire", "defiler", "bouton")
MEDIA = ("lecture", "pause", "suivant", "precedent", "aleatoire", "repeter", "infos")
BOUTONS = ("retour", "accueil", "recents", "notifications", "reglages_rapides")

_pages_android = {}          # page ouverte dans l'appli Android → moment où elle s'est présentée
_verrou = threading.Lock()
_resultats = {}              # identifiant → [Event, (texte, erreur)]
_numeros = itertools.count(1)
_tour = 0
_en_attente = None           # (action, numéro, texte, tour, moment) : SMS ou appel en attente du « oui »
page_en_cours = None         # la page qui a fait la demande en cours (réglée par le serveur)
emettre = None               # evenements.emettre (branché par le serveur)

_NUMERO = re.compile(r"^\+?[\d\s.\-()]{3,20}$")


# --- Les pages de l'appli Android ---

def presente(page):
    with _verrou:
        _pages_android[page] = time.monotonic()


def partie(page):
    with _verrou:
        _pages_android.pop(page, None)


def disponible():
    with _verrou:
        return bool(_pages_android)


def _page_cible():
    with _verrou:
        if page_en_cours in _pages_android:
            return page_en_cours
        return max(_pages_android, key=_pages_android.get) if _pages_android else None


def nouveau_tour():
    global _tour
    _tour += 1


# --- L'aller-retour avec l'appli ---

def _demander(action, **donnees):
    """Envoie une action à l'appli du téléphone et attend son résultat. Renvoie (texte, erreur)."""
    page = _page_cible()
    if not page:
        return None, "L'appli Néo n'est pas ouverte sur le téléphone de Florian (elle doit tourner, même en arrière-plan)."
    numero = str(next(_numeros))
    fin = threading.Event()
    _resultats[numero] = [fin, (None, "Le téléphone n'a pas répondu à temps (autorisation en attente ?).")]
    emettre("telephone_action", page=page, id=numero, action=action, **donnees)
    fin.wait(DELAI_RESULTAT)
    return _resultats.pop(numero)[1]


def rendre(numero, texte, erreur):
    attente = _resultats.get(str(numero))
    if attente:
        attente[1] = (texte if isinstance(texte, str) else None, erreur if isinstance(erreur, str) else None)
        attente[0].set()


# --- L'outil de Néo ---

def _trouver(destinataire, genre):
    """Un nom de contact → (nom affiché, numéro ou adresse), ou (None, message d'erreur à renvoyer à Néo)."""
    destinataire = (destinataire or "").strip()
    if not destinataire:
        return None, "Il manque le destinataire."
    if genre == "tel" and _NUMERO.match(destinataire):
        return destinataire, re.sub(r"[^\d+]", "", destinataire)
    if genre == "mail" and "@" in destinataire:
        return destinataire, destinataire
    texte, erreur = _demander("contact", qui=destinataire, genre=genre)
    if erreur:
        return None, erreur
    lignes = [l for l in (texte or "").splitlines() if "\t" in l]
    if not lignes:
        quoi = "numéro" if genre == "tel" else "adresse mail"
        return None, f"Aucun contact « {destinataire} » avec un {quoi} dans le téléphone. Demande à Florian le bon nom ou le {quoi}."
    if len(lignes) > 1:
        choix = "\n".join(f"- {l.replace(chr(9), ' : ')}" for l in lignes[:10])
        return None, f"Plusieurs possibilités pour « {destinataire} » :\n{choix}\nDemande à Florian lequel, puis rappelle l'outil avec le {('numéro' if genre == 'tel' else 'adresse')} exact."
    nom, valeur = lignes[0].split("\t", 1)
    return nom, valeur


def executer(entree):
    """Pour cerveau.py. Renvoie (texte, erreur)."""
    global _en_attente
    entree = entree if isinstance(entree, dict) else {}
    action = entree.get("action")
    if action not in ACTIONS:
        return None, f"Action inconnue : {action!r}."
    texte = entree.get("texte") if isinstance(entree.get("texte"), str) else ""
    dest = entree.get("destinataire") if isinstance(entree.get("destinataire"), str) else ""

    if action == "applis":
        return _demander("applis")

    # --- La musique et les vidéos (l'appli qui joue en ce moment) ---
    if action == "media":
        commande = entree.get("commande")
        if commande not in MEDIA:
            return None, f"Commande média inconnue : {commande!r} (possibles : {', '.join(MEDIA)})."
        return _demander("media", commande=commande)
    if action == "musique":
        recherche = entree.get("recherche") if isinstance(entree.get("recherche"), str) else ""
        appli = entree.get("appli") if isinstance(entree.get("appli"), str) else ""
        if not recherche.strip():
            return None, "Il manque ce qu'il faut chercher (titre, artiste, playlist…)."
        return _demander("musique", recherche=recherche.strip(), appli=appli.strip() or "YouTube Music")

    # --- Piloter l'écran (service d'accessibilité de l'appli Néo) ---
    if action == "ecran":
        return _demander("ecran")
    if action in ("toucher", "appui_long", "ecrire", "defiler"):
        element = entree.get("element")
        if element is not None and (not isinstance(element, int) or element < 1):
            return None, "« element » doit être un numéro de la liste donnée par l'action « ecran »."
        if action in ("toucher", "appui_long") and element is None:
            return None, "Il faut le numéro de l'élément (lis d'abord l'écran avec l'action « ecran »)."
        if action == "ecrire" and not texte:
            return None, "Il manque le texte à écrire."
        direction = entree.get("direction") if entree.get("direction") in ("haut", "bas", "gauche", "droite") else "bas"
        return _demander(action, element=element, texte=texte, valider=entree.get("valider") is True,
                         direction=direction)
    if action == "bouton":
        bouton = entree.get("bouton")
        if bouton not in BOUTONS:
            return None, f"Bouton inconnu : {bouton!r} (possibles : {', '.join(BOUTONS)})."
        return _demander("bouton", bouton=bouton)
    if action == "contact":
        return _demander("contact", qui=dest, genre="tel")
    if action == "ouvrir_appli":
        nom = entree.get("appli") if isinstance(entree.get("appli"), str) else ""
        return _demander("ouvrir", appli=nom) if nom.strip() else (None, "Il manque le nom de l'appli.")
    if action == "lien":
        lien = entree.get("lien") if isinstance(entree.get("lien"), str) else ""
        return _demander("lien", lien=lien.strip()) if lien.strip() else (None, "Il manque le lien.")
    if action == "mail":
        adresses = []
        for morceau in filter(None, (m.strip() for m in re.split(r"[,;]", dest))):
            nom, adresse = _trouver(morceau, "mail")
            if nom is None:
                return None, adresse
            adresses.append(adresse)
        sujet = entree.get("sujet") if isinstance(entree.get("sujet"), str) else ""
        resultat, erreur = _demander("mail", adresses=adresses, sujet=sujet, texte=texte)
        if erreur:
            return None, erreur
        return resultat + " (C'est Florian qui appuie sur « Envoyer » dans son appli de mail.)", None

    # SMS et appel : il faut le « oui » de Florian après relecture
    if action == "sms" and not texte.strip():
        return None, "Il manque le texte du SMS."
    nom, numero = _trouver(dest, "tel")
    if nom is None:
        return None, numero
    cle = (action, numero, texte.strip())
    if entree.get("confirme") is True and _en_attente and _en_attente[:3] == cle:
        tour, moment = _en_attente[3:]
        if tour < _tour and time.monotonic() - moment <= DELAI_CONFIRMATION:
            _en_attente = None
            if action == "sms":
                return _demander("sms", numero=numero, texte=texte.strip(), qui=nom)
            return _demander("appeler", numero=numero, qui=nom)
        if tour == _tour:
            return None, "Attends la réponse de Florian avant de confirmer."
    _en_attente = (*cle, _tour, time.monotonic())
    qui = nom if nom == numero else f"{nom} ({numero})"
    if action == "sms":
        return None, (f"Confirmation requise : relis à Florian le SMS pour {qui} : « {texte.strip()} », demande-lui "
                      "si tu l'envoies, puis rappelle l'outil à l'identique avec confirme=true s'il dit oui.")
    return None, (f"Confirmation requise : demande à Florian s'il veut bien appeler {qui}, "
                  "puis rappelle l'outil à l'identique avec confirme=true s'il dit oui.")
