"""L'interface de Néo : un mini-site web local, affiché dans une fenêtre Edge."""
import base64
import binascii
import json
import queue
import re
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

import speech_recognition as sr
from flask import Flask, Response, abort, jsonify, request, send_from_directory

from neo import (agenda, agents, assistant, cerveau, config, consommation, discussions, evenements, fiches,
                 fichiers_pc, memoire, meteo, oreille, parole_directe, recherche,
                 reponses_rapides, voix)
from neo.mode_vocal import (FIN_CONVERSATION, PAUSE, QUITTER, appel_pendant_parole, comprendre, est_stop,
                            extraire_demande, nettoyer_commande, prochaine_fin_conversation)

HOTE, PORT = "127.0.0.1", 5000          # 127.0.0.1 = ton PC uniquement
ADRESSE = f"http://{HOTE}:{PORT}"
DOSSIER_WEB = Path(__file__).parent / "web"

app = Flask(__name__, static_folder=None)
app.json.sort_keys = False               # garde l'ordre des sous-onglets et des totaux
app.config["MAX_CONTENT_LENGTH"] = 21 * 1024 * 1024   # un fichier de 15 Mo fait ~20 Mo une fois encodé
_pages = []                              # une "boîte aux lettres" par fenêtre ouverte
_pages_verrou = threading.Lock()
_occupe = threading.Lock()               # Néo ne traite qu'une demande à la fois
_historique = memoire.charger_historique()
_micro_actif = threading.Event()         # un "interrupteur" partagé entre les fils d'exécution
_micro_fil = None


# --- Les annonces de Néo sont transmises à toutes les fenêtres ouvertes ---

def _diffuser(nom, donnees):
    message = f"data: {json.dumps({'type': nom, **donnees}, ensure_ascii=False)}\n\n"
    with _pages_verrou:
        for boite in _pages:
            boite.put(message)


evenements.abonner(_diffuser)


# --- Sécurité : vérifiée avant chaque demande ---

# L'adresse du tunnel privé Tailscale, ex. « ton-pc.tail1234.ts.net ». Elle n'est joignable que par
# tes propres appareils, et Tailscale la relaie vers 127.0.0.1 : Néo reste fermé au reste du réseau.
ADRESSE_TAILSCALE = re.compile(r"^[a-z0-9-]+\.[a-z0-9-]+\.ts\.net$")


@app.before_request
def _securite():
    # La demande doit viser exactement notre adresse (protège contre le "DNS rebinding")
    if request.host == f"{HOTE}:{PORT}":
        origine = ADRESSE
    elif ADRESSE_TAILSCALE.match(request.host):
        origine = f"https://{request.host}"
    else:
        abort(403)
    # Un envoi de message doit venir de NOTRE page, et être au format JSON
    if request.method == "POST":
        if request.headers.get("Origin") != origine or not request.is_json:
            abort(403)


# --- Les pages et les données ---

@app.get("/")
def accueil():
    return send_from_directory(DOSSIER_WEB, "index.html")


@app.get("/<path:fichier>")
def fichiers(fichier):
    return send_from_directory(DOSSIER_WEB, fichier)   # refuse tout fichier hors du dossier web


@app.get("/souvenirs")
def souvenirs():
    return jsonify(memoire.charger_souvenirs_details())


def _donnees_souvenir():
    """Le texte et la rubrique envoyés par la page (texte None s'il est vide)."""
    donnees = request.get_json(silent=True) or {}
    texte = donnees.get("texte")
    texte = texte.strip() if isinstance(texte, str) and texte.strip() else None
    rubrique = donnees.get("rubrique")
    return donnees, texte, rubrique if isinstance(rubrique, str) else None


@app.post("/souvenirs")
def ajouter_souvenir():
    _, texte, rubrique = _donnees_souvenir()
    if texte is None:
        return jsonify(erreur="Souvenir vide."), 400
    nouveau = memoire.ajouter_souvenir(texte, "florian", rubrique)
    evenements.emettre("souvenir_ajoute", fait=texte, origine="florian")
    return jsonify(nouveau)


@app.post("/souvenirs/<identifiant>")
def modifier_souvenir(identifiant):
    donnees, texte, rubrique = _donnees_souvenir()
    if "texte" in donnees and texte is None:
        return jsonify(erreur="Souvenir vide."), 400
    important = donnees.get("important")
    s = memoire.modifier_souvenir(identifiant, texte, rubrique,
                                  important if isinstance(important, bool) else None)
    if s is None:
        return jsonify(erreur="Souvenir introuvable."), 404
    evenements.emettre("souvenir_modifie", souvenir=s["texte"])
    return jsonify(s)


@app.post("/souvenirs/<identifiant>/supprimer")
def supprimer_souvenir(identifiant):
    s = memoire.supprimer_souvenir(identifiant)
    if s is None:
        return jsonify(erreur="Souvenir introuvable."), 404
    evenements.emettre("souvenir_oublie", souvenir=s["texte"])
    return jsonify(ok=True)


@app.post("/souvenirs/<identifiant>/lier")
def lier_souvenirs(identifiant):
    autre = (request.get_json(silent=True) or {}).get("autre")
    relies = memoire.basculer_lien(identifiant, autre) if isinstance(autre, str) else None
    if relies is None:
        return jsonify(erreur="Souvenir introuvable."), 404
    evenements.emettre("souvenir_modifie", souvenir="")
    return jsonify(relies=relies)


@app.post("/souvenirs/<identifiant>/lire")
def lire_souvenir(identifiant):
    s = next((x for x in memoire.charger_souvenirs_details() if x["id"] == identifiant), None)
    if s is None:
        return jsonify(erreur="Souvenir introuvable."), 404
    voix.dire(s["texte"], sous_titre=False)    # Néo le lit à voix haute
    return jsonify(ok=True)


# --- Le bloc-notes ---

def _texte_note():
    """Récupère le texte envoyé par la page (ou None s'il est vide)."""
    texte = (request.get_json(silent=True) or {}).get("texte")
    if not isinstance(texte, str) or not texte.strip():
        return None
    return texte.strip()


@app.get("/notes")
def notes():
    return jsonify(memoire.charger_notes())


@app.post("/notes")
def ajouter_note():
    texte = _texte_note()
    if texte is None:
        return jsonify(erreur="Note vide."), 400
    memoire.ajouter_note(texte, "florian")
    evenements.emettre("notes_modifiees")
    return jsonify(ok=True)


@app.post("/notes/<identifiant>")
def modifier_note(identifiant):
    texte = _texte_note()
    if texte is None:
        return jsonify(erreur="Note vide."), 400
    if not memoire.modifier_note(identifiant, texte):
        return jsonify(erreur="Note introuvable."), 404
    evenements.emettre("notes_modifiees")
    return jsonify(ok=True)


@app.post("/notes/<identifiant>/supprimer")
def supprimer_note(identifiant):
    if memoire.supprimer_note(identifiant) is None:
        return jsonify(erreur="Note introuvable."), 404
    evenements.emettre("notes_modifiees")
    return jsonify(ok=True)


# --- L'agenda ---

@app.get("/agenda")
def lire_agenda():
    return jsonify(agenda.charger())


@app.post("/agenda")
def ajouter_rdv():
    donnees = request.get_json(silent=True)
    rdv, erreur = agenda.ajouter(donnees if isinstance(donnees, dict) else {}, "florian")
    if erreur:
        return jsonify(erreur=erreur), 400
    evenements.emettre("agenda_change")
    return jsonify(ok=True)


@app.post("/agenda/<identifiant>/supprimer")
def supprimer_rdv(identifiant):
    if agenda.supprimer(identifiant) is None:
        return jsonify(erreur="Rendez-vous introuvable."), 404
    evenements.emettre("agenda_change")
    return jsonify(ok=True)


# --- Espace de travail et Life (les fiches) ---

def _verifier_categorie(section, categorie):
    if fiches._categorie(section, categorie) is None:
        abort(404)


@app.get("/fiches/schema")
def schema_fiches():
    return jsonify(fiches.schema())


@app.get("/fiches/<section>/<categorie>")
def lire_fiches(section, categorie):
    _verifier_categorie(section, categorie)
    reponse = {"fiches": fiches.charger(section, categorie),
               "stats": fiches.statistiques(section, categorie),
               "echeances": [e for e in fiches.echeances() if e["section"] == section]}
    if (section, categorie) == ("travail", "projets"):
        reponse["details"] = fiches.details_projets()
    return jsonify(reponse)


def _champs_envoyes():
    d = request.get_json(silent=True)
    return d if isinstance(d, dict) else {}


@app.post("/fiches/<section>/<categorie>")
def ajouter_fiche(section, categorie):
    _verifier_categorie(section, categorie)
    _fiche, erreur = fiches.ajouter(section, categorie, _champs_envoyes(), "florian")
    if erreur:
        return jsonify(erreur=erreur), 400
    evenements.emettre("fiches_modifiees", section=section, categorie=categorie)
    return jsonify(ok=True)


@app.post("/fiches/<section>/<categorie>/<identifiant>")
def modifier_fiche(section, categorie, identifiant):
    _verifier_categorie(section, categorie)
    _fiche, erreur = fiches.modifier(section, categorie, identifiant, _champs_envoyes())
    if erreur:
        return jsonify(erreur=erreur), 400
    evenements.emettre("fiches_modifiees", section=section, categorie=categorie)
    return jsonify(ok=True)


@app.post("/fiches/<section>/<categorie>/<identifiant>/supprimer")
def supprimer_fiche(section, categorie, identifiant):
    _verifier_categorie(section, categorie)
    if fiches.supprimer(section, categorie, identifiant) is None:
        return jsonify(erreur="Fiche introuvable."), 404
    evenements.emettre("fiches_modifiees", section=section, categorie=categorie)
    return jsonify(ok=True)


@app.post("/piece-jointe")
def envoyer_piece():
    """Reçoit un fichier (scan, PDF, photo…) envoyé par l'interface, encodé en base64."""
    d = _champs_envoyes()
    nom, contenu = d.get("nom"), d.get("contenu")
    if not isinstance(nom, str) or not nom.strip() or not isinstance(contenu, str):
        return jsonify(erreur="Fichier invalide."), 400
    try:
        octets = base64.b64decode(contenu, validate=True)
    except (binascii.Error, ValueError):
        return jsonify(erreur="Fichier illisible."), 400
    if not octets or len(octets) > fiches.TAILLE_FICHIER:
        return jsonify(erreur="Fichier vide ou trop gros (15 Mo maximum)."), 400
    return jsonify(fichier=fiches.enregistrer_fichier(nom, octets))


@app.get("/piece-jointe/<nom>")
def lire_piece(nom):
    """Ouvre un fichier joint. « sandbox » : même une page piégée ne pourrait rien faire dans Néo."""
    if not fiches.NOM_FICHIER.match(nom):
        abort(404)
    reponse = send_from_directory(config.DOSSIER_FICHIERS, nom)
    reponse.headers["Content-Security-Policy"] = "sandbox"
    reponse.headers["X-Content-Type-Options"] = "nosniff"
    return reponse


@app.get("/fiches/<section>/<categorie>/export.csv")
def exporter_fiches(section, categorie):
    """Télécharge la sous-catégorie en fichier CSV (s'ouvre avec Excel)."""
    _verifier_categorie(section, categorie)
    nom = f"neo-{section}-{categorie}-{time.strftime('%Y-%m-%d')}.csv"
    return Response(fiches.exporter_csv(section, categorie), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nom}"'})


# --- Les discussions sauvegardées (Bibliothèque › Discussions) ---

@app.get("/recherche")
def rechercher():
    """La recherche globale (Ctrl+K) : notes, souvenirs, fiches et discussions."""
    return jsonify(recherche.chercher(request.args.get("q", "")))


@app.get("/discussions")
def lire_discussions():
    return jsonify(discussions.charger())


@app.get("/discussions/<identifiant>")
def lire_discussion(identifiant):
    d = discussions.lire(identifiant)
    return jsonify(d) if d else (jsonify(erreur="Discussion introuvable."), 404)


@app.post("/discussions/sauvegarder")
def sauvegarder_discussion():
    d = _champs_envoyes()
    titre = d.get("titre") if isinstance(d.get("titre"), str) else None
    classement = d.get("classement") if isinstance(d.get("classement"), str) else None
    discussion, erreur = discussions.sauvegarder(_historique, titre, classement)
    if erreur:
        return jsonify(erreur=erreur), 400
    evenements.emettre("discussions_modifiees")
    return jsonify(titre=discussion["titre"], classement=discussion["classement"])


def _ranger_conversation():
    """Sauvegarde la conversation en cours (si elle n'est pas vide) avant de la remplacer."""
    if _historique:
        discussions.sauvegarder(_historique)


@app.post("/discussions/effacer")
def effacer_conversation():
    """Vide la fenêtre Communication. La conversation est d'abord rangée dans la Bibliothèque."""
    if not _occupe.acquire(blocking=False):
        return jsonify(erreur="Néo réfléchit, attends la fin de sa réponse."), 409
    try:
        _ranger_conversation()
        _historique.clear()
        memoire.sauver_historique(_historique)
        discussions.nouvelle_conversation()
    finally:
        _occupe.release()
    evenements.emettre("conversation_effacee")
    evenements.emettre("discussions_modifiees")
    return jsonify(ok=True)


@app.post("/discussions/<identifiant>/reprendre")
def reprendre_discussion(identifiant):
    """Une ancienne discussion revient dans la fenêtre Communication (la conversation actuelle est rangée)."""
    if not _occupe.acquire(blocking=False):
        return jsonify(erreur="Néo réfléchit, attends la fin de sa réponse."), 409
    try:
        if discussions.lire(identifiant) is None:
            return jsonify(erreur="Discussion introuvable."), 404
        _ranger_conversation()
        _historique[:] = discussions.reprendre(identifiant)
        memoire.sauver_historique(_historique)
    finally:
        _occupe.release()
    evenements.emettre("conversation_reprise")
    evenements.emettre("discussions_modifiees")
    return jsonify(ok=True)


@app.post("/discussions/<identifiant>")
def modifier_discussion(identifiant):
    d = _champs_envoyes()
    if discussions.modifier(identifiant, d.get("titre"), d.get("classement")) is None:
        return jsonify(erreur="Discussion introuvable."), 404
    evenements.emettre("discussions_modifiees")
    return jsonify(ok=True)


@app.post("/discussions/<identifiant>/supprimer")
def supprimer_discussion(identifiant):
    if discussions.supprimer(identifiant) is None:
        return jsonify(erreur="Discussion introuvable."), 404
    evenements.emettre("discussions_modifiees")
    return jsonify(ok=True)


# --- Les agents : assistants spécialisés et tâches automatiques ---

def _reponse_agents(objet, erreur):
    if erreur:
        return jsonify(erreur=erreur), 400
    evenements.emettre("agents_modifies")
    return jsonify(ok=True)


@app.get("/agents")
def lire_agents():
    return jsonify(agents.charger())


@app.post("/agents/actif")
def activer_assistant():
    identifiant = _champs_envoyes().get("id")
    a, erreur = agents.activer(identifiant if isinstance(identifiant, str) else None)
    if erreur:
        return jsonify(erreur=erreur), 400
    evenements.emettre("assistant_change", assistant=a["nom"] if a else None)
    evenements.emettre("agents_modifies")
    return jsonify(ok=True)


@app.post("/agents/assistants")
def ajouter_assistant():
    return _reponse_agents(*agents.ajouter_assistant(_champs_envoyes()))


@app.post("/agents/assistants/<identifiant>")
def modifier_assistant(identifiant):
    return _reponse_agents(*agents.modifier_assistant(identifiant, _champs_envoyes()))


@app.post("/agents/assistants/<identifiant>/supprimer")
def supprimer_assistant(identifiant):
    if agents.supprimer_assistant(identifiant) is None:
        return jsonify(erreur="Assistant introuvable."), 404
    evenements.emettre("agents_modifies")
    evenements.emettre("assistant_change", assistant=(agents.assistant_actif() or {}).get("nom"))
    return jsonify(ok=True)


@app.post("/agents/taches")
def ajouter_tache():
    return _reponse_agents(*agents.ajouter_tache(_champs_envoyes()))


@app.post("/agents/taches/<identifiant>")
def modifier_tache(identifiant):
    return _reponse_agents(*agents.modifier_tache(identifiant, _champs_envoyes()))


@app.post("/agents/taches/<identifiant>/supprimer")
def supprimer_tache(identifiant):
    if agents.supprimer_tache(identifiant) is None:
        return jsonify(erreur="Tâche introuvable."), 404
    evenements.emettre("agents_modifies")
    return jsonify(ok=True)


@app.post("/agents/taches/<identifiant>/lancer")
def lancer_tache(identifiant):
    """Bouton « Lancer maintenant » : pour essayer une tâche sans attendre son heure."""
    t = agents.trouver_tache(identifiant)
    if t is None:
        return jsonify(erreur="Tâche introuvable."), 404
    if _occupe.locked():
        return jsonify(erreur="Néo réfléchit déjà, réessaie dans un instant."), 409
    threading.Thread(target=_executer_tache, args=(t,), daemon=True).start()
    return jsonify(ok=True)


@app.post("/agents/journal/vider")
def vider_journal():
    agents.vider_journal()
    evenements.emettre("agents_modifies")
    return jsonify(ok=True)


def _executer_tache(tache):
    """Néo exécute une tâche automatique (il attend jusqu'à 5 minutes s'il est occupé)."""
    if not _occupe.acquire(timeout=300):
        agents.noter_resultat(tache, "", "Néo était occupé : tâche non exécutée.")
        evenements.emettre("agents_modifies")
        return
    try:
        evenements.emettre("tache_auto_debut", tache=tache["nom"])
        evenements.emettre("etat", etat="reflexion")
        texte, erreur = assistant.executer_tache(_historique, tache)
        agents.noter_resultat(tache, texte, erreur)
        evenements.emettre("agents_modifies")
        if erreur:
            evenements.emettre("erreur", message=f"Tâche « {tache['nom']} » : {erreur}")
        elif tache.get("voix") and texte:
            voix.dire(texte, sous_titre=False)
            voix.attendre_fin()
    finally:
        evenements.emettre("etat", etat="ecoute" if _micro_actif.is_set() else "veille")
        _occupe.release()


@app.post("/position")
def position():
    """La fenêtre Météo prête ta position à Néo (gardée en mémoire seulement)."""
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    lat, lon, ville = d.get("lat"), d.get("lon"), d.get("ville")
    if not all(isinstance(x, (int, float)) for x in (lat, lon)) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify(erreur="Position invalide."), 400
    meteo.position_actuelle = (round(lat, 2), round(lon, 2), ville[:80] if isinstance(ville, str) else "")
    return jsonify(ok=True)


@app.get("/consommation")
def lire_consommation():
    return jsonify(consommation.resume())


@app.post("/modele")
def changer_modele():
    """Un clic sur une carte de l'interface : Néo passe sur cette IA."""
    d = request.get_json(silent=True)
    modele = d.get("modele") if isinstance(d, dict) else None
    if not isinstance(modele, str) or not consommation.choisir_modele(modele):
        return jsonify(erreur="IA inconnue."), 400
    evenements.emettre("consommation")
    return jsonify(ok=True)


def _annoncer_rappel(rdv):
    """Néo dit le rappel à voix haute (il attend d'avoir fini de parler, 1 minute maximum)."""
    if not config.RAPPEL_VOCAL or not _occupe.acquire(timeout=60):
        return
    try:
        voix.dire(agenda.phrase_rappel(rdv), sous_titre=False)
        voix.attendre_fin()
    finally:
        evenements.emettre("etat", etat="ecoute" if _micro_actif.is_set() else "veille")
        _occupe.release()


@app.get("/historique")
def historique():
    return jsonify(memoire.messages_recents(_historique))


@app.get("/flux")
def flux():
    """Canal ouvert en permanence : le serveur y envoie les annonces dès qu'elles arrivent."""
    boite = queue.Queue()
    with _pages_verrou:
        _pages.append(boite)

    def envoyer():
        try:
            while True:
                try:
                    yield boite.get(timeout=15)
                except queue.Empty:
                    yield ": ping\n\n"    # petit signe de vie pour garder le canal ouvert
        finally:
            with _pages_verrou:
                _pages.remove(boite)

    return Response(envoyer(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/message")
def message():
    texte = (request.get_json(silent=True) or {}).get("texte")
    if not isinstance(texte, str) or not texte.strip():
        return jsonify(erreur="Message vide."), 400
    if not _occupe.acquire(blocking=False):
        return jsonify(erreur="Néo réfléchit déjà, patiente un instant."), 409
    threading.Thread(target=_traiter, args=(texte.strip(),), daemon=True).start()
    return jsonify(ok=True)


_a_commence = threading.Event()          # Néo a commencé à répondre (texte, voix ou recherche)


def _surveiller_debut(nom, _donnees):
    if nom in ("texte", "parole_phrase", "recherche_debut", "pc_action"):
        _a_commence.set()


evenements.abonner(_surveiller_debut)


def _traiter(texte, vocal=None):
    """Fait répondre Néo en arrière-plan. Il parle si on le lui demande, ou si le micro est allumé."""
    if vocal is None:
        vocal = _micro_actif.is_set()
    try:
        evenements.emettre("message_utilisateur", texte=texte, vocal=vocal)
        evenements.emettre("etat", etat="reflexion")
        _a_commence.clear()
        parole_directe.activer(vocal)
        _reponse, erreur = assistant.demander(_historique, texte, vocal=vocal)
        if erreur:
            evenements.emettre("erreur", message=erreur)
            if vocal:
                voix.dire(erreur, sous_titre=False)
        voix.attendre_fin()
    finally:
        parole_directe.activer(False)
        voix.fin_reponse()                  # la vitesse « pour cette réponse » revient à la normale
        evenements.emettre("etat", etat="ecoute" if _micro_actif.is_set() else "veille")
        _occupe.release()


# --- Le micro ---

@app.get("/micro")
def etat_micro():
    return jsonify(actif=_micro_actif.is_set())


@app.post("/micro")
def changer_micro():
    global _micro_fil
    actif = (request.get_json(silent=True) or {}).get("actif")
    if not isinstance(actif, bool):
        return jsonify(erreur="Valeur invalide."), 400
    if actif:
        _micro_actif.set()
        if _micro_fil is None or not _micro_fil.is_alive():
            _micro_fil = threading.Thread(target=_boucle_ecoute, daemon=True)
            _micro_fil.start()
    else:
        _micro_actif.clear()
    evenements.emettre("micro", actif=actif)
    return jsonify(ok=True)


def interrompre(annonce=True):
    """« Stop » : Néo arrête de réfléchir et de parler, tout de suite."""
    cerveau.interrompre()
    parole_directe.activer(False)
    voix.interrompre()
    if annonce:
        evenements.emettre("interruption")


@app.post("/interrompre")
def route_interrompre():
    if _occupe.locked() or voix.parle():
        interrompre()
    return jsonify(ok=True)


def _guetter():
    """Pendant que Néo réfléchit ou parle : écoute « stop » ou « Néo, ... ».

    Renvoie None, ("appel", demande) si Florian l'interrompt pour autre chose ("" = juste « Néo »),
    ou ("suite", phrase) s'il continuait sa phrase alors que Néo n'avait pas encore répondu.
    """
    parle = voix.parle()
    try:
        phrase = oreille.guetter(neo_parle=parle)
    except sr.RequestError:
        time.sleep(0.5)
        return None
    if not phrase or not _occupe.locked():
        return None
    if not parle and not _a_commence.is_set():
        # Néo réfléchit encore, sans avoir rien dit : tu n'avais pas fini ta phrase → on recommence avec tout
        if est_stop(phrase):
            interrompre()
            return None
        interrompre(annonce=False)
        evenements.emettre("suite_phrase")
        return ("suite", phrase)
    dit = voix.texte_recent()               # sa propre voix, captée par le micro, est retirée
    appel = appel_pendant_parole(phrase, dit)
    if appel is not None and not est_stop(appel, dit):
        interrompre()
        return ("appel", appel)             # « Néo, plutôt la météo de demain » : on enchaîne
    if est_stop(phrase, dit) or appel is not None:
        interrompre()
    return None


def _boucle_ecoute():
    """Tourne en arrière-plan tant que le micro est allumé.

    Après chaque réponse vocale, Néo reste "en conversation" (illimité par défaut, voir config.DUREE_CONVERSATION) :
    on peut enchaîner sans redire son nom. « C'est bon merci » le remet en veille.
    Pendant qu'il répond, on peut l'interrompre : « stop », « tais-toi », ou « Néo, ... » pour une autre demande.
    Le micro reste ouvert en continu (rien n'est perdu entre deux phrases) ; on oublie seulement le son
    capté pendant que Néo parlait.
    """
    fin_conversation = 0      # heure jusqu'à laquelle le nom de Néo est facultatif
    reponse_lancee = False    # une réponse vocale lancée par cette boucle est en cours
    suivante = None           # une demande faite en interrompant Néo ("" = il a juste dit « Néo »)
    est_une_suite = False     # « suivante » = ta phrase précédente + sa suite
    derniere_demande = ""

    def dire(texte):
        voix.parler(texte)
        oreille.vider()                     # on ne garde pas sa propre voix

    try:
        evenements.emettre("etat", etat="calibrage")
        oreille.calibrer()
        while _micro_actif.is_set():
            if _occupe.locked():            # Néo répond : on guette « stop », son nom, ou la suite de ta phrase
                guette = _guetter()
                if guette and guette[0] == "suite":
                    base = suivante if est_une_suite and suivante else derniere_demande
                    suivante, est_une_suite = f"{base} {guette[1]}".strip(), True
                elif guette:
                    suivante, est_une_suite = guette[1], False
                continue
            if reponse_lancee:
                reponse_lancee = False
                time.sleep(0.3)             # laisse s'éteindre l'écho de sa propre voix
                if suivante is None:
                    oreille.vider()         # (si tu l'as interrompu, on garde la suite de ta phrase)
                fin_conversation = prochaine_fin_conversation()
            en_conversation = time.time() < fin_conversation
            if suivante is not None:
                demande, suivante = suivante, None
                if est_une_suite:
                    est_une_suite = False
                    try:
                        reste = oreille.ecouter(delai=0.8)   # la fin de ta phrase, si tu parlais encore
                    except sr.RequestError:
                        reste = None
                    if reste:
                        demande = f"{demande} {reste}"
            else:
                # Rappelé à chaque tour : une fenêtre ouverte (ou rechargée) entre-temps est vite à jour
                evenements.emettre("etat", etat="conversation" if en_conversation else "ecoute")
                try:
                    phrase = oreille.ecouter(delai=3)   # 3 s max, pour vérifier souvent l'interrupteur
                except sr.RequestError:
                    evenements.emettre("avertissement", message="Google ne répond pas, nouvel essai dans 5 s.")
                    time.sleep(5)
                    continue
                if not phrase or not _micro_actif.is_set() or _occupe.locked():
                    continue
                confiance = oreille.derniere_confiance
                demande = comprendre(phrase, en_conversation)
                if demande is None:
                    continue                    # on n'a pas appelé Néo
                if (en_conversation and extraire_demande(phrase) is None and confiance is not None
                        and confiance < config.CONFIANCE_MIN_CONVERSATION):
                    # Google n'est pas sûr, et on n'a pas dit « Néo » : sans doute la télé ou une discussion à côté
                    evenements.emettre("entendu_ignore", texte=phrase)
                    continue
            if not demande:                     # juste "Néo" : on attend la suite
                dire("Oui ?")
                try:
                    demande = oreille.ecouter(delai=8)
                except sr.RequestError:
                    demande = None
                if not demande:
                    continue
            commande = nettoyer_commande(demande)
            if commande in FIN_CONVERSATION:
                fin_conversation = 0
                dire("D'accord.")
                continue
            if commande in PAUSE | QUITTER:
                voix.parler("Je coupe le micro.")
                break
            if est_stop(demande):
                continue                        # « stop » alors qu'il ne disait rien : on ignore
            if _occupe.acquire(blocking=False):
                derniere_demande = demande
                threading.Thread(target=_traiter, args=(demande, True), daemon=True).start()
                reponse_lancee = True
    except Exception as erreur:             # micro débranché, introuvable...
        evenements.emettre("erreur", message=f"Micro indisponible : {erreur}")
    finally:
        _micro_actif.clear()
        oreille.fermer()
        evenements.emettre("micro", actif=False)
        if not _occupe.locked():
            evenements.emettre("etat", etat="veille")


# --- Démarrage ---

def _ouvrir_fenetre():
    """Ouvre Edge en mode "application" (sans barre d'adresse), sinon le navigateur par défaut."""
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "msedge", f"--app={ADRESSE}"])
    except OSError:
        webbrowser.open(ADRESSE)


def lancer():
    print(f"Interface de Néo : {ADRESSE}   (Ctrl+C ici pour arrêter)")
    fiches.nettoyer_fichiers()                      # fichiers envoyés mais jamais rattachés à une fiche
    reponses_rapides.preparer_voix()                # le vocabulaire de Néo est prêt à être dit sans délai
    fichiers_pc.indexer_en_fond()                   # lit les documents en arrière-plan (recherche rapide)
    threading.Timer(1.0, _ouvrir_fenetre).start()   # on laisse 1 seconde au serveur pour démarrer
    # La surveillance des rappels de l'agenda tourne en arrière-plan
    threading.Thread(target=agenda.boucle_rappels, args=(_annoncer_rappel,), daemon=True).start()
    # Les tâches automatiques : chacune s'exécute dans son propre fil, pour ne pas bloquer la surveillance
    threading.Thread(target=agents.boucle, daemon=True, args=(
        lambda t: threading.Thread(target=_executer_tache, args=(t,), daemon=True).start(),)).start()
    app.run(host=HOTE, port=PORT, threaded=True)
