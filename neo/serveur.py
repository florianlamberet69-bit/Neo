"""L'interface de Néo : un mini-site web local, affiché dans une fenêtre Edge."""
import base64
import collections
import binascii
import json
import queue
import random
import re
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

import speech_recognition as sr
from flask import Flask, Response, abort, jsonify, redirect, request, send_from_directory

from neo import acces, agent_relais, telephone, apprentissage_voix, conteur, ecoute_appareil, developpeur, mode_vocal, sortie_audio
from neo import (agenda, agents, assistant, cerveau, chrono, config, orchestrateur, consommation, deepgram, discussions, elevenlabs, evenements, fiches,
                 fichiers_pc, journal_vocal, memoire, profil_voix, vocabulaire, meteo, oreille, parole_directe, recherche,
                 reponses_rapides, voix)
from neo.trading import previsions as trading_previsions
from neo.trading import desk as trading_desk, marche as trading_marche, moteurs as trading_moteurs_mod, service as trading
from neo.mode_vocal import (PAUSE, QUITTER, appel_pendant_parole, comprendre, est_fin_conversation, est_stop,
                            demande_apres_stop, est_salutation, extraire_demande, nettoyer_commande,
                            paroles_par_dessus,
                            prochaine_fin_conversation, retirer_stop_debut,
                            version_avec_nom)

HOTE, PORT = config.HOTE, config.PORT   # 127.0.0.1 = joignable seulement depuis la machine même
ADRESSE = f"http://127.0.0.1:{PORT}"
DOSSIER_WEB = Path(__file__).parent / "web"

app = Flask(__name__, static_folder=None)
app.json.sort_keys = False               # garde l'ordre des sous-onglets et des totaux
app.config["MAX_CONTENT_LENGTH"] = 21 * 1024 * 1024   # un fichier de 15 Mo fait ~20 Mo une fois encodé
_pages = []                              # une "boîte aux lettres" par fenêtre ouverte
_pages_ouvertes = collections.Counter()  # identifiant de page → nombre de canaux /flux ouverts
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
# tes propres appareils, et Tailscale la relaie vers 127.0.0.1.
ADRESSE_TAILSCALE = re.compile(r"^[a-z0-9-]+\.[a-z0-9-]+\.ts\.net$")
COOKIE = "neo_appareil"
LIBRES = {"/connexion", "/connexion.html", "/icone.svg", "/icone-180.png", "/icone-192.png", "/icone-512.png",
          "/manifest.json", "/sw.js", "/hors-ligne.html"}   # accessibles sans être connecté (rien de personnel)
if config.DERRIERE_RELAIS:
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


def _hote_autorise(hote):
    """L'adresse visée par la demande (protège contre le « DNS rebinding »). Renvoie l'origine attendue ou None."""
    if config.MODE == "pc" and hote == f"127.0.0.1:{PORT}":
        return ADRESSE
    if ADRESSE_TAILSCALE.match(hote) or (config.ADRESSE_PUBLIQUE and hote == config.ADRESSE_PUBLIQUE):
        return f"https://{hote}"
    return None


def _depuis_le_pc():
    """La demande vient du PC de Néo lui-même : pas besoin de mot de passe (comme avant)."""
    return (config.MODE == "pc" and request.host == f"127.0.0.1:{PORT}"
            and request.remote_addr in ("127.0.0.1", "::1"))


def _appareil():
    """L'appareil connecté qui fait la demande (cookie de la page, ou clé « Bearer » d'un programme), ou None."""
    entete = request.headers.get("Authorization", "")
    cle = entete[7:].strip() if entete.startswith("Bearer ") else request.cookies.get(COOKIE)
    return acces.appareil_pour(cle, request.remote_addr)


@app.before_request
def _securite():
    origine = _hote_autorise(request.host)
    if origine is None:
        abort(403)
    request.neo_appareil = None
    if not _depuis_le_pc() and request.path not in LIBRES:
        request.neo_appareil = _appareil()
        if request.neo_appareil is None:
            if request.method == "GET" and (request.path == "/" or request.path.endswith(".html")):
                return redirect("/connexion")
            return jsonify(erreur="Connexion nécessaire.", connexion=True), 401
    # Un envoi doit venir de NOTRE page (contre les sites qui voudraient agir à ta place), au format JSON.
    # Un programme qui utilise sa clé « Bearer » (l'agent du PC) n'a pas de page : pas d'en-tête Origin.
    if request.method == "POST":
        par_cle = request.headers.get("Authorization", "").startswith("Bearer ")
        if (not par_cle and request.headers.get("Origin") != origine) or not request.is_json:
            abort(403)


@app.after_request
def _entetes_securite(reponse):
    reponse.headers.setdefault("X-Content-Type-Options", "nosniff")
    reponse.headers.setdefault("Referrer-Policy", "same-origin")
    reponse.headers.setdefault("X-Frame-Options", "DENY")
    return reponse


@app.get("/connexion")
def page_connexion():
    if _depuis_le_pc() or _appareil():
        return redirect("/")
    return send_from_directory(DOSSIER_WEB, "connexion.html")


@app.post("/connexion")
def se_connecter():
    d = request.get_json(silent=True) or {}
    try:
        cle, appareil = acces.connecter(d.get("mot_de_passe"), d.get("appareil"), request.remote_addr)
    except acces.AccesRefuse as e:
        time.sleep(0.6)                   # ralentit ceux qui essaient beaucoup de mots de passe
        return jsonify(erreur=str(e)), 401
    reponse = jsonify(ok=True, appareil=appareil)
    reponse.set_cookie(COOKIE, cle, max_age=400 * 24 * 3600, httponly=True, samesite="Strict",
                       secure=not _depuis_le_pc())
    return reponse


@app.post("/deconnexion")
def se_deconnecter():
    if request.neo_appareil:
        acces.revoquer(request.neo_appareil["id"])
    reponse = jsonify(ok=True)
    reponse.delete_cookie(COOKIE)
    return reponse


@app.get("/acces")
def acces_etat():
    actuel = request.neo_appareil
    return jsonify(mot_de_passe=acces.mot_de_passe_defini(), appareils=acces.lister(),
                   actuel=actuel["id"] if actuel else None, depuis_le_pc=_depuis_le_pc(), mode=config.MODE)


@app.post("/acces/mot-de-passe")
def acces_mot_de_passe():
    d = request.get_json(silent=True) or {}
    actuel = request.neo_appareil
    try:
        acces.definir_mot_de_passe(d.get("nouveau"), d.get("actuel"), garder=actuel["id"] if actuel else None)
    except (ValueError, acces.AccesRefuse) as e:
        return jsonify(erreur=str(e)), 400
    return acces_etat()


@app.post("/acces/deconnecter")
def acces_deconnecter():
    identifiant = (request.get_json(silent=True) or {}).get("id")
    if not acces.revoquer(str(identifiant or "")):
        return jsonify(erreur="Appareil introuvable."), 404
    return acces_etat()


# --- Les pages et les données ---

@app.get("/")
def accueil():
    return send_from_directory(DOSSIER_WEB, "index.html")


@app.get("/Neo.apk")
def appli_android():
    """L'appli Android de Néo (fabriquée sur le serveur par android/construire.sh), pour la télécharger."""
    if not (config.DOSSIER_DATA / "Neo.apk").exists():
        abort(404)
    return send_from_directory(config.DOSSIER_DATA, "Neo.apk", as_attachment=True,
                               mimetype="application/vnd.android.package-archive")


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


def _executer_tache_en_lot(tache):
    """Une tâche « en lot » (API Batch, moitié prix) : traitée en différé, sans bloquer Néo pendant l'attente.
    Seul l'ajout du résultat à la conversation attend que Néo soit libre."""
    evenements.emettre("tache_auto_debut", tache=tache["nom"] + " (en lot, résultat en différé)")
    texte, erreur = assistant.executer_tache(_historique, tache, verrou=_occupe)
    agents.noter_resultat(tache, texte, erreur)
    evenements.emettre("agents_modifies")
    if erreur:
        evenements.emettre("erreur", message=f"Tâche « {tache['nom']} » : {erreur}")
    elif tache.get("voix") and texte and _occupe.acquire(timeout=300):
        try:
            voix.dire(texte, sous_titre=False)
            voix.attendre_fin()
        finally:
            _occupe.release()


def _executer_tache(tache):
    """Néo exécute une tâche automatique (il attend jusqu'à 5 minutes s'il est occupé)."""
    if tache.get("lot"):
        return _executer_tache_en_lot(tache)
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
    if meteo.lieu_fixe():
        return jsonify(ok=True, ignore="lieu fixé dans config.LIEU")
    meteo.position_actuelle = (round(lat, 2), round(lon, 2), ville[:80] if isinstance(ville, str) else "")
    return jsonify(ok=True)


@app.get("/meteo/lieu")
def meteo_lieu():
    """Le lieu fixé dans les réglages (config.LIEU), s'il y en a un : la fenêtre Météo l'utilise à la place de Windows."""
    l = meteo.lieu_fixe()
    return jsonify(lieu={"lat": l[0], "lon": l[1], "nom": l[2]} if l else None)


@app.get("/consommation")
def lire_consommation():
    return jsonify(consommation.resume())


@app.get("/voix")
def lire_voix():
    """La rubrique « voix » de l'interface : les voix au choix et le compteur Deepgram."""
    return jsonify(voix=voix.liste_voix(), deepgram=deepgram.resume(), taux=consommation.taux_euro())


@app.post("/voix")
def changer_voix():
    d = request.get_json(silent=True)
    nom = d.get("voix") if isinstance(d, dict) else None
    if not isinstance(nom, str) or not voix.choisir_voix(nom):
        return jsonify(erreur="Voix inconnue."), 400
    evenements.emettre("voix_modifiee")
    return jsonify(ok=True)


@app.get("/voix/eleven")
def voix_eleven():
    """Les voix françaises d'ElevenLabs (filtres : genre, usage, recherche, page), celle choisie, et le quota."""
    if not elevenlabs.cle():
        return jsonify(active=False, voix=[], encore=False, choisie=None, abonnement=None)
    genre = request.args.get("genre") if request.args.get("genre") in ("female", "male") else None
    usage = "conversation" if request.args.get("usage") == "conversation" else None
    recherche = (request.args.get("recherche") or "").strip()[:60] or None
    try:
        page = max(0, min(50, int(request.args.get("page", 0))))
    except ValueError:
        page = 0
    try:
        resultat, erreur = elevenlabs.voix_francaises(genre, usage, recherche, page), None
    except RuntimeError as e:
        resultat, erreur = {"voix": [], "encore": False}, str(e)[:200]
    return jsonify(active=True, voix=resultat["voix"], encore=resultat["encore"], erreur=erreur,
                   choisie=elevenlabs.voix_id(), choisie_infos=elevenlabs.voix_choisie_infos(),
                   abonnement=elevenlabs.abonnement())


@app.post("/voix/eleven")
def choisir_voix_eleven():
    d = request.get_json(silent=True)
    if not isinstance(d, dict) or not elevenlabs.choisir(d.get("id"), d.get("nom"), d.get("details")):
        return jsonify(erreur="Voix inconnue."), 400
    voix.choisir_voix("eleven")
    evenements.emettre("voix_modifiee")
    return jsonify(ok=True)


@app.post("/voix/reglage")
def regler_voix():
    """Hauteur / débit / volume d'une voix Microsoft (ou retour au réglage conseillé)."""
    d = request.get_json(silent=True)
    d = d if isinstance(d, dict) else {}
    nom = d.get("voix")
    if not isinstance(nom, str):
        return jsonify(erreur="Voix inconnue."), 400
    r = voix.regler_voix(nom, d.get("hauteur"), d.get("debit"), d.get("volume"),
                         retour_conseil=d.get("conseil") is True)
    if r is None:
        return jsonify(erreur="Cette voix ne se règle pas."), 400
    evenements.emettre("voix_modifiee")
    return jsonify(ok=True, reglage=r)


@app.get("/voix/essai/<nom>")
def essai_voix(nom):
    """Le petit extrait audio d'une voix, pour l'écouter avant de la choisir."""
    try:
        chemin = voix.echantillon(nom)
    except Exception:
        chemin = None
    if chemin is None:
        return jsonify(erreur="Extrait indisponible."), 404
    return send_from_directory(chemin.parent, chemin.name, mimetype="audio/mpeg")


@app.get("/latences")
def latences():
    """Le chronomètre : le temps de réponse de Néo sur ses dernières réponses vocales."""
    return jsonify(chrono.resume())


@app.get("/orchestrateur")
def orchestration():
    """L'orchestrateur : réglages, chiffres (demandes par niveau, économie) et dernières décisions."""
    return jsonify(orchestrateur.etat_complet())


@app.post("/orchestrateur")
def regler_orchestration():
    """Change le mode de l'orchestrateur et/ou le conseiller (panneau de l'interface)."""
    d = request.get_json(silent=True) or {}
    reglages, erreur = orchestrateur.regler(d.get("mode"), d.get("conseiller"), d.get("vocal_haiku"))
    if erreur:
        return jsonify(erreur=erreur), 400
    return jsonify(reglages)


@app.get("/voix/lecture/<identifiant>")
def lecture_voix(identifiant):
    """Le son que Néo est en train de dire : l'avatar en lit le volume pour bouger la bouche."""
    contenu = voix.audio_lecture(identifiant)
    if contenu is None:
        return jsonify(erreur="Lecture inconnue."), 404
    return Response(contenu, mimetype="audio/mpeg", headers={"Cache-Control": "no-store"})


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


def _annoncer_alerte_trading(texte):
    """Néo dit une alerte de Néo Trading (seulement s'il ne parle pas déjà ; 1 minute d'attente au plus)."""
    if not _occupe.acquire(timeout=60):
        return
    try:
        voix.dire("Alerte trading : " + texte, sous_titre=False)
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
    page = _page(request.args.get("page"))
    with _pages_verrou:
        _pages.append(boite)
        if page:
            _pages_ouvertes[page] += 1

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
                if page:
                    _pages_ouvertes[page] -= 1
                    if _pages_ouvertes[page] <= 0:
                        del _pages_ouvertes[page]
                        telephone.partie(page)
            if page:
                ecoute_appareil.fermer(page)

    return Response(envoyer(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.post("/message")
def message():
    texte = (request.get_json(silent=True) or {}).get("texte")
    if not isinstance(texte, str) or not texte.strip():
        return jsonify(erreur="Message vide."), 400
    if not _occupe.acquire(blocking=False):
        return jsonify(erreur="Néo réfléchit déjà, patiente un instant."), 409
    # Il répond à voix haute même si tu écris (config.REPONDRE_A_VOIX_ECRIT), sauf en mode discret
    vocal = (_micro_actif.is_set() or config.REPONDRE_A_VOIX_ECRIT) and not _discret.is_set()
    threading.Thread(target=_traiter_pour, args=(_cible_demande(), texte.strip(), vocal), daemon=True).start()
    return jsonify(ok=True)


# --- La voix et le micro des appareils (téléphone, tablette, ou le PC quand Néo est en ligne) ---

_FORMAT_PAGE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_derniere_page = None                # serveur en ligne : la dernière page qui a parlé à Néo (pour ses annonces)


def _page(valeur=None):
    """L'identifiant de la page qui fait la demande (en-tête X-Neo-Page), s'il est valable."""
    valeur = valeur if valeur is not None else request.headers.get("X-Neo-Page", "")
    return valeur if _FORMAT_PAGE.match(valeur or "") else None


def _page_ouverte(page):
    with _pages_verrou:
        return page in _pages_ouvertes


voix.page_vivante = _page_ouverte


def _cible_demande():
    """Où répondre à voix haute : le haut-parleur du PC si la demande vient du PC lui-même, sinon l'appareil."""
    global _derniere_page
    if _depuis_le_pc():
        return None
    page = _page()
    if page:
        _derniere_page = page
    return page


def _cible_par_defaut():
    """Entre deux demandes (rappels, alertes, histoires…) : le PC, ou en ligne la dernière page encore ouverte."""
    if config.SUR_PC:
        return None
    return _derniere_page if _derniere_page and _page_ouverte(_derniere_page) else None


def _traiter_pour(page, *args, **kwargs):
    """_traiter, avec la voix jouée sur la page qui a fait la demande (None = haut-parleur du PC)."""
    voix.choisir_cible(page)
    telephone.page_en_cours = page
    try:
        _traiter(*args, **kwargs)
    finally:
        voix.choisir_cible(_cible_par_defaut())


@app.post("/ecoute/son")
def ecoute_son():
    """Un paquet de son du micro de l'appareil (µ-law 16 kHz, en base64), environ toutes les 250 ms."""
    global _derniere_page
    page = _page()
    son = (request.get_json(silent=True) or {}).get("son")
    if not page or not isinstance(son, str) or len(son) > 200_000:
        return jsonify(erreur="Paquet invalide."), 400
    try:
        donnees = base64.b64decode(son, validate=True)
    except (binascii.Error, ValueError):
        return jsonify(erreur="Paquet invalide."), 400
    _derniere_page = page
    if page not in ecoute_appareil.actives():
        _reveil_par_micro(page)               # micro allumé : Néo se réveille tout de suite
    try:
        ecoute_appareil.recevoir(page, donnees)
    except Exception as e:
        return jsonify(erreur=f"Écoute impossible : {str(e)[:150]}"), 503
    return jsonify(ok=True)


@app.post("/ecoute/fin")
def ecoute_fin():
    page = _page()
    if page:
        ecoute_appareil.fermer(page)
    return jsonify(ok=True)


@app.post("/voix/fini")
def voix_fini():
    identifiant = (request.get_json(silent=True) or {}).get("id")
    if isinstance(identifiant, str):
        voix.lecture_finie(identifiant)
    return jsonify(ok=True)


def _phrase_appareil(page, texte, confiance):
    """Une phrase entendue par le micro d'un appareil. Pendant que Néo parle, seul « stop » (ou une vraie
    phrase à toi, pas l'écho de sa voix) le coupe ; « c'est bon merci » coupe le micro de l'appareil."""
    deja_dit = voix.texte_recent()
    if voix.parle() or _occupe.locked():
        if est_stop(texte, deja_dit):
            interrompre()
            texte = demande_apres_stop(texte, deja_dit)
            if not texte:
                return
        elif paroles_par_dessus(texte, deja_dit):
            interrompre()
            evenements.emettre("avertissement", message="✋ Je t'écoute.")
        else:
            journal_vocal.noter(f"APPAREIL ignoré (écho probable) : {texte}")
            return
        fin = time.monotonic() + 4
        while (voix.parle() or _occupe.locked()) and time.monotonic() < fin:
            time.sleep(0.05)
    if est_fin_conversation(texte):
        evenements.emettre("ecoute_appareil_fin", page=page)
        evenements.emettre("message_utilisateur", texte=texte, vocal=True)
        if _occupe.acquire(timeout=3):
            try:
                voix.choisir_cible(page)
                voix.dire(random.choice(["D'accord, à plus tard !", "Ça marche, à tout à l'heure !",
                                         "Très bien, je reste dans le coin."]))
                voix.attendre_fin()
            finally:
                voix.choisir_cible(_cible_par_defaut())
                evenements.emettre("etat", etat="ecoute" if _micro_actif.is_set() else "veille")
                _occupe.release()
        return
    if not _occupe.acquire(timeout=3):
        evenements.emettre("avertissement", message="Néo réfléchit déjà, patiente un instant.")
        return
    note = None
    if confiance is not None and confiance < config.CONFIANCE_MIN_CONVERSATION:
        note = "[Transcription vocale peu sûre : si la demande semble bizarre, demande de reformuler.]"
    _traiter_pour(page, texte, True, note)


ecoute_appareil.sur_phrase = _phrase_appareil


# --- Le téléphone (appli Android de Néo) : SMS, appels, mails, applis ---
telephone.emettre = evenements.emettre


@app.post("/telephone/present")
def telephone_present():
    """L'appli Android annonce sa page : Néo peut alors agir sur le téléphone."""
    page = _page()
    if not page or not _page_ouverte(page):
        return jsonify(erreur="Page inconnue."), 400
    telephone.presente(page)
    return jsonify(ok=True)


@app.post("/telephone/resultat")
def telephone_resultat():
    d = request.get_json(silent=True) or {}
    telephone.rendre(d.get("id"), d.get("texte"), d.get("erreur"))
    return jsonify(ok=True)


# --- L'agent du PC (quand Néo est en ligne) : il vient chercher les actions « pc » / « fichiers » ---

def _par_cle():
    return request.headers.get("Authorization", "").startswith("Bearer ") and request.neo_appareil is not None


@app.get("/agent/attente")
def agent_attente():
    if not _par_cle():
        return jsonify(erreur="Réservé à l'agent du PC (clé Bearer)."), 403
    return jsonify(taches=agent_relais.attendre_taches())


@app.post("/agent/resultat")
def agent_resultat():
    if not _par_cle():
        return jsonify(erreur="Réservé à l'agent du PC (clé Bearer)."), 403
    d = request.get_json(silent=True) or {}
    agent_relais.rendre(d.get("id"), d.get("texte"), d.get("erreur"))
    return jsonify(ok=True)


@app.post("/arreter")
def arreter_neo():
    """Bouton ⏻ : arrête Néo (seulement depuis le PC lui-même ; utile quand il tourne sans console)."""
    if not _depuis_le_pc():
        abort(403)
    evenements.emettre("avertissement", message="⏻ Néo s'arrête.")
    threading.Timer(0.8, lambda: __import__("os")._exit(0)).start()
    return jsonify(ok=True)


# --- Le réveil : Néo te salue, micro coupé ---

_reveil_a = 0.0                     # quand Néo a été réveillé (ta réponse n'a pas besoin de « Néo » juste après)


_SALUTATIONS = {
    "matin": ["Bonjour Florian ! Bien dormi ?", "Salut Florian, bonne matinée ! Comment ça va ce matin ?",
              "Bonjour ! Prêt pour la journée ? Comment tu te sens ?"],
    "jour": ["Rebonjour Florian ! Comment se passe ta journée ?", "Coucou Florian ! Ça va comment ?",
             "Salut ! Comment tu vas cet après-midi ?"],
    "soir": ["Bonsoir Florian ! Ta journée s'est bien passée ?", "Bonsoir ! Comment tu vas ce soir ?",
             "Coucou Florian, bonne soirée ! Tout va bien ?"],
    "nuit": ["Encore debout, Florian ? Comment ça va ?", "Bonsoir Florian, il est tard ! Tout va bien ?"],
}
_INFOS = ["Tu veux que je te donne les dernières informations ?", "Je te fais un petit point sur les nouvelles ?",
          "Tu veux les nouvelles du jour ?", "Je te résume ce qui s'est passé ?"]
_dernieres_salutations = collections.deque(maxlen=4)


_REVOILA = ["Rebonjour Florian !", "Te revoilà, Florian !", "Ah, te revoilà !", "Re-coucou ! Content de te revoir.",
            "Rebonjour ! Je suis là si tu as besoin.", "Te revoilà ! Qu'est-ce que je peux faire pour toi ?",
            "Re ! Je t'écoute, Florian."]
_ENCORE_LA = ["Je t'écoute, Florian.", "Oui, je suis là.", "Je t'écoute.", "Me revoilà !"]
FICHIER_REVEIL = config.DOSSIER_DATA / "reveil.json"


def _choisir(liste):
    choix = [s for s in liste if s not in _dernieres_salutations] or liste
    salut = random.choice(choix)
    _dernieres_salutations.append(salut)
    return salut


def _salutation():
    """Renvoie (texte, premier). Le premier réveil de la journée : une salutation selon l'heure, comment tu vas
    et la proposition des nouvelles. Les suivants : « Rebonjour Florian ! », « Te revoilà ! »... (et juste
    « Je t'écoute » s'il s'est endormi il y a moins de 10 minutes)."""
    maintenant = time.time()
    jour = time.strftime("%Y-%m-%d")
    try:
        avant = memoire._lire(FICHIER_REVEIL) if FICHIER_REVEIL.exists() else {}
    except Exception:
        avant = {}
    avant = avant if isinstance(avant, dict) else {}
    premier = avant.get("jour") != jour
    try:
        memoire._ecrire(FICHIER_REVEIL, {"jour": jour, "dernier": maintenant})
    except Exception:
        pass
    if premier:
        heure = time.localtime().tm_hour
        moment = "matin" if 5 <= heure < 11 else "jour" if heure < 18 else "soir" if heure < 23 else "nuit"
        return f"{_choisir(_SALUTATIONS[moment])} {random.choice(_INFOS)}", True
    if maintenant - float(avant.get("dernier") or 0) < 600:
        return _choisir(_ENCORE_LA), False
    return _choisir(_REVOILA), False


def reveiller():
    """Néo se réveille sans allumer le micro : il te salue, demande comment tu vas et si tu veux les dernières
    informations. Tu réponds en écrivant, ou en allumant le micro (pas besoin de redire « Néo »)."""
    global _reveil_a
    if not _occupe.acquire(timeout=30):
        return False
    try:
        texte, premier = _salutation()
        consigne = ("[Réveil] Florian vient de te réveiller (première fois aujourd'hui). S'il veut les dernières "
                    "informations, donne-lui en bref : son agenda du jour, la météo, les actualités importantes "
                    "et Néo Trading en deux mots." if premier else
                    "[Réveil] Florian vient de te réveiller à nouveau (vous vous êtes déjà parlé aujourd'hui) : "
                    "réponds simplement à ce qu'il va te demander.")
        _historique.extend([
            {"role": "user", "content": consigne,
             "moment": time.strftime("%Y-%m-%dT%H:%M:%S")},
            {"role": "assistant", "content": texte}])
        memoire.sauver_historique(_historique)
        evenements.emettre("reveil", texte=texte)
        journal_vocal.noter(f"RÉVEIL : {texte}")
        if not _discret.is_set():
            voix.dire(texte, sous_titre=False)
            voix.attendre_fin()
        _reveil_a = time.time()
        return True
    finally:
        evenements.emettre("etat", etat="ecoute" if _micro_actif.is_set() else "veille")
        _occupe.release()


_eveille = False                    # réveillé (bouton ou micro) et pas encore rendormi


def _reveil_par_micro(page=None):
    """Allumer le micro réveille Néo s'il dormait (comme le bouton Réveiller) : il te salue et t'écoute
    directement, sans qu'il faille dire « Néo ». Renvoie True s'il vient d'être réveillé."""
    global _eveille
    if _eveille:
        return False
    _eveille = True
    evenements.emettre("eveil", eveille=True)

    def reveil():
        if page:
            voix.choisir_cible(page)        # la salutation est dite sur l'appareil qui a allumé son micro
        try:
            reveiller()
        finally:
            if page:
                voix.choisir_cible(_cible_par_defaut())
    threading.Thread(target=reveil, daemon=True).start()
    return True


def endormir():
    """Le bouton « Endormir » : Néo se tait, coupe le micro, te dit au revoir et repasse en veille."""
    global _reveil_a
    _reveil_a = 0.0
    if _occupe.locked() or voix.parle():
        interrompre(annonce=False)
    if _micro_actif.is_set():
        _micro_actif.clear()
        evenements.emettre("micro", actif=False)
    for page in ecoute_appareil.actives():       # et le micro des appareils (téléphone…)
        evenements.emettre("ecoute_appareil_fin", page=page)
    if not _occupe.acquire(timeout=10):
        return
    try:
        texte = "D'accord, je me mets en veille. À plus tard, Florian !"
        evenements.emettre("reveil", texte=texte)
        journal_vocal.noter("ENDORMI (bouton)")
        if not _discret.is_set():
            voix.dire(texte, sous_titre=False)
            voix.attendre_fin()
    finally:
        evenements.emettre("etat", etat="veille")
        _occupe.release()


@app.get("/reveil")
def etat_reveil():
    return jsonify(eveille=_eveille)


@app.post("/reveil")
def route_reveil():
    """{"eveille": true} réveille Néo (bonjour…), {"eveille": false} l'endort."""
    global _eveille
    voulu = (request.get_json(silent=True) or {}).get("eveille", True)
    _eveille = bool(voulu)
    threading.Thread(target=reveiller if _eveille else endormir, daemon=True).start()
    evenements.emettre("eveil", eveille=_eveille)
    return jsonify(ok=True, eveille=_eveille)


_a_commence = threading.Event()          # Néo a commencé à répondre (texte, voix ou recherche)
_fin_demandee = threading.Event()        # Néo a compris que Florian terminait la conversation


def _question_en_attente():
    """True si la dernière réponse de Néo est une question (« Tu confirmes ? ») : « c'est bon » y répond."""
    dernier = _historique[-1] if _historique else {}
    return dernier.get("role") == "assistant" and str(dernier.get("content", "")).rstrip().endswith("?")


def _surveiller_debut(nom, _donnees):
    if nom in ("texte", "parole_phrase", "recherche_debut", "pc_action"):
        _a_commence.set()
    elif nom == "fin_conversation":
        _fin_demandee.set()


evenements.abonner(_surveiller_debut)


def _note_transcription(confiance, alternatives, sans_nom=False):
    """Pour Claude : si Google n'était pas sûr, les autres versions entendues (il devinera le bon sens) ;
    et si Florian n'a pas dit « Néo », la phrase ne lui était peut-être pas adressée."""
    morceaux = []
    if confiance is not None and confiance < 0.85:
        morceaux.append(f"Transcription vocale incertaine (Google sûr à {round(confiance * 100)} %, "
                        "ou un mot de son vocabulaire déformé)")
        if alternatives:
            morceaux.append("autres versions entendues : " + " ; ".join(f"« {a} »" for a in alternatives[:4]))
    if sans_nom:
        morceaux.append("dit sans t'appeler « Néo », en conversation : si ça ne t'est visiblement pas adressé "
                        "(il parle à Ange, à quelqu'un d'autre, la télé), utilise l'outil pas_pour_moi")
    return " ; ".join(morceaux) or None


# Bavardage (« ça va ? », « merci c'est gentil », « ouais je veux bien ») : un mot d'attente n'aurait pas de sens
_BAVARDAGE = re.compile(r"\b(bonjour|bonsoir|salut|coucou|ça va|ca va|comment vas|merci|gentil|ouais|oui|non"
                        r"|d'accord|ok|okay|cool|super|génial|parfait|top|bonne nuit|à plus|bisous)\b", re.IGNORECASE)
_CREATION = re.compile(r"\b(raconte|invente|imagine|histoire|conte|poème|poeme|chanson|blague|devinette|écris[- ]moi"
                       r"|compose)", re.IGNORECASE)
_QUESTION = re.compile(r"^\s*(pourquoi|comment|combien|quand|où|ou est|quel|quelle|quels|quelles|qui|que|qu'est|est-ce"
                       r"|tu sais|tu connais|c'est quoi|dis-moi)\b", re.IGNORECASE)
_ACTION = re.compile(r"\b(cherche|trouve|regarde|vérifie|ouvre|lance|organise|range|crée|écris|rédige|prépare"
                     r"|calcule|compare|résume|traduis|lis|montre|envoie|ajoute|note|planifie)", re.IGNORECASE)


def _mots_d_attente(question):
    """Les mots d'attente qui vont avec cette demande, ou None si mieux vaut rester naturel (bavardage)."""
    texte = re.sub(r"\b(n[ée]o|l[ée]o)\b[ ,]*", "", question or "", flags=re.IGNORECASE).strip()
    if len(texte.split()) <= 4 or _BAVARDAGE.search(texte) and len(texte.split()) <= 10:
        return None
    if _CREATION.search(texte):
        return voix.BOUCHE_TROUS_CREATION
    if _ACTION.search(texte):
        return voix.BOUCHE_TROUS_ACTION
    if texte.rstrip().endswith("?") or _QUESTION.search(texte):
        return voix.BOUCHE_TROUS_QUESTION
    return [m for m in voix.BOUCHE_TROUS_QUESTION if m != "Bonne question."]   # (pas une question : pas de « bonne question »)


_mots_attente_recents = collections.deque(maxlen=5)


def _boucher_les_trous(fini, question=""):
    """Pendant une réponse vocale : si Néo reste silencieux trop longtemps, il dit un petit mot d'attente
    (adapté à la demande ; jamais pour du simple bavardage comme « ça va ? »)."""
    premiers = _mots_d_attente(question)
    debut = time.monotonic()
    dernier_bruit = debut                       # dernier moment où Néo parlait
    dits, precedent = 0, None
    while not fini.wait(0.15):
        if voix.parle() or voix.en_pause():
            dernier_bruit = time.monotonic()
            continue
        silence = time.monotonic() - dernier_bruit
        debut_reponse = dits == 0 and not _a_commence.is_set()
        if debut_reponse and premiers is None and silence < 6:
            continue                            # bavardage : on attend simplement (sauf si ça dure vraiment)
        attente = developpeur.valeur("delai_bouche_trou") if debut_reponse else 8.0
        if silence >= attente and dits < 2:     # deux au plus : au-delà, ça devient pesant
            liste = (premiers or ["Une seconde."]) if debut_reponse else voix.BOUCHE_TROUS_SUITE
            # jamais deux fois de suite le même : on évite les derniers mots d'attente employés
            frais = [m for m in liste if m != precedent and m not in _mots_attente_recents]
            mot = random.choice(frais or [m for m in liste if m != precedent] or liste)
            _mots_attente_recents.append(mot)
            voix.dire(mot, sous_titre=False)
            journal_vocal.noter(f"BOUCHE-TROU après {silence:.1f} s : {mot}")
            dits, precedent, dernier_bruit = dits + 1, mot, time.monotonic()


def _traiter(texte, vocal=None, note=None, feu_vert=None, annulation=None):
    """Fait répondre Néo en arrière-plan. Il parle si on le lui demande, ou si le micro est allumé.

    feu_vert / annulation (anticipation) : la réponse est préparée pendant que Florian finit sa phrase.
    Rien ne s'affiche, ne se dit ni ne s'exécute avant feu_vert ; si « annulation » arrive, tout est oublié.
    """
    if vocal is None:
        vocal = _micro_actif.is_set()
    fini = threading.Event()                # arrête les mots d'attente dès que la réponse est terminée
    demarre = threading.Event()             # la demande est officielle (affichée, mots d'attente...)
    porte = None

    def demarrer():
        evenements.emettre("message_utilisateur", texte=texte, vocal=vocal)
        evenements.emettre("etat", etat="reflexion")
        _a_commence.clear()
        parole_directe.activer(vocal)
        if vocal and config.BOUCHE_TROU:
            threading.Thread(target=_boucher_les_trous, args=(fini, texte), daemon=True).start()
        demarre.set()

    def attendre_feu_vert():
        while not feu_vert.wait(0.05):
            if annulation.is_set():
                return
        if not annulation.is_set():
            demarrer()
            porte.set()                     # Claude peut maintenant montrer et dire sa réponse

    try:
        if feu_vert is None:
            demarrer()
        else:
            porte = threading.Event()
            threading.Thread(target=attendre_feu_vert, daemon=True).start()
        _reponse, erreur = assistant.demander(_historique, texte, vocal=vocal, note=note,
                                              porte=porte, annulation=annulation)
        if feu_vert is not None:
            # (une erreur peut arriver avant la fin de ta phrase : on attend de savoir si elle compte)
            while not demarre.wait(0.05):
                if annulation.is_set():
                    return                  # brouillon jeté : rien à montrer
        if erreur:
            evenements.emettre("erreur", message=erreur)
            if vocal:
                voix.dire(erreur, sous_titre=False)
        voix.attendre_fin()
    finally:
        fini.set()
        if demarre.is_set():
            parole_directe.activer(False)
            voix.fin_reponse()              # la vitesse « pour cette réponse » revient à la normale
            evenements.emettre("etat", etat="ecoute" if (_micro_actif.is_set() or ecoute_appareil.actives())
                               else "veille")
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
        if not _reveil_par_micro(_cible_demande()):
            _appel_clavier.set()            # déjà réveillé : il écoute ta demande sans attendre « Néo »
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


class _DetecteurVoix:
    """Pendant que Néo parle, le micro entend sa voix (l'écho) : si le son monte nettement au-dessus de cet écho
    pendant ~0,25 s, c'est sans doute toi qui parles → Néo se met en pause pour t'écouter."""

    def __init__(self):
        self.ecoute = collections.deque(maxlen=47)     # ~3 s de niveaux sonores de sa voix
        self.au_dessus = 0
        self.plancher = 0          # relevé après chaque fausse alerte (sa propre voix prise pour la tienne)
        self.declencheur = 0       # le niveau qui a provoqué la dernière pause

    def __call__(self, niveau):
        if not config.PAUSE_SI_VOIX or not voix.parle_a_voix_haute():
            self.ecoute.clear()
            self.au_dessus = 0
            return
        bruit = oreille._reconnaisseur.energy_threshold
        if config.CASQUE:
            echo, seuil = 0, bruit * 1.5                # casque : le micro n'entend pas sa voix
        else:
            # On n'apprend que quand sa voix sort vraiment des haut-parleurs (pas le silence avant le son)
            if niveau > bruit:
                self.ecoute.append(niveau)
            if len(self.ecoute) < 16:                   # ~1 s de sa vraie voix avant de juger quoi que ce soit
                self.au_dessus = 0
                return
            tries = sorted(self.ecoute)
            echo = tries[len(tries) * 3 // 4]           # ses passages forts, pas la moyenne
            seuil = max(echo * config.FACTEUR_VOIX, bruit * 1.5, self.plancher)
        self.au_dessus = self.au_dessus + 1 if niveau > seuil else 0
        if self.au_dessus >= 6:                         # ~0,4 s au-dessus : quelqu'un parle par-dessus
            voix.mettre_en_pause()
            evenements.emettre("etat", etat="ecoute")
            journal_vocal.noter(f"PAUSE : ta voix détectée (niveau {niveau}, écho {echo}, seuil {int(seuil)})")
            self.declencheur = niveau
            self.au_dessus = 0

    def fausse_alerte(self):
        """La pause venait de sa propre voix : on se méfie davantage de ce niveau sonore."""
        self.plancher = max(self.plancher, int(self.declencheur * 1.2))
        journal_vocal.noter(f"FAUSSE ALERTE : c'était ma propre voix, seuil minimum relevé à {self.plancher}")


_detecteur = _DetecteurVoix()
oreille.surveillant = _detecteur


SUITE_MAX_SECONDES = 12           # au-delà, ce qu'on entend n'est plus la suite de ta phrase


def _echo_de_neo(phrase):
    """True si ce que le micro vient d'entendre est sa propre voix (une phrase qu'il vient de dire, ou un de ses
    mots d'attente), même mal transcrite : « Bonne question » entendu « Bon, une question »."""
    import difflib
    simple = lambda t: re.sub(r"[^\w ]", " ", (t or "").lower()).split()
    mots = simple(phrase)
    if not mots:
        return False
    recent = voix.texte_recent(15)
    deja = set(simple(recent))
    if len(mots) >= 2 and sum(m in deja for m in mots) >= 0.7 * len(mots):
        return True
    phrases = re.split(r"(?<=[.!?…])\s+", recent) + voix.BOUCHE_TROUS_DEBUT + voix.BOUCHE_TROUS_SUITE \
        + voix.BOUCHE_TROUS_RECHERCHE
    entendu = " ".join(mots)
    return any(difflib.SequenceMatcher(None, entendu, " ".join(simple(p))).ratio() >= 0.6
               for p in phrases if p.strip())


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
    en_pause = voix.en_pause()
    if not phrase:
        if en_pause and voix.duree_pause() > 2.5:     # tu n'as rien dit : il reprend où il en était
            journal_vocal.noter("REPRISE : rien entendu pendant la pause")
            voix.reprendre()
            evenements.emettre("etat", etat="parole")
        return None
    if not _occupe.locked():
        return None
    versions = oreille.toutes_les_versions(phrase)   # le « stop » est parfois seulement dans une autre version
    versions += [c for c in (vocabulaire.corriger(v) for v in versions) if c not in versions]
    journal_vocal.noter(f"GUETTÉ ({'pause' if en_pause else 'parle' if parle else 'réfléchit'}) : "
                        + " | ".join(versions[:4]))
    dit = voix.texte_recent()               # sa propre voix, captée par le micro, est retirée
    if not _a_commence.is_set():
        # Néo réfléchit encore (au plus un mot d'attente) : tu n'avais pas fini ta phrase → on recommence avec tout
        if any(est_stop(v, dit) for v in versions):
            interrompre()
            return None
        # On retire l'écho de son mot d'attente (« Bonne question », même mal transcrit, même s'il a fini
        # de le dire quand on a commencé à écouter), puis on ignore un simple « oui », « hmm »...
        avant = (oreille.derniere_phrase or "").strip()
        finie = avant.endswith(("?", ".", "!")) and not oreille.phrase_inachevee(avant)
        suite = mode_vocal.suite_valable(phrase, dit, mots_min=2 if finie else 1)
        if not suite:
            if phrase.strip():
                journal_vocal.noter(f"IGNORÉ (écho ou acquiescement, pas une suite) : « {phrase} »")
            return None
        if _echo_de_neo(suite):
            journal_vocal.noter(f"IGNORÉ (écho de sa propre voix) : « {suite} »")
            return None
        reference = max(oreille.fin_voix or 0, oreille.transcrit_a or 0)
        if reference and time.monotonic() - reference > developpeur.valeur("suite_max"):
            journal_vocal.noter(f"IGNORÉ (trop tard pour être la suite de ta phrase) : « {suite} »")
            return None
        if apprentissage_voix.autre_voix(oreille.derniere_hauteur):
            apprentissage_voix.noter_autre_voix()
            journal_vocal.noter(f"IGNORÉ (une autre voix que la tienne, {oreille.derniere_hauteur} Hz) : « {suite} »")
            return None
        journal_vocal.noter(f"SUITE DE TA PHRASE : « {suite} »")
        apprentissage_voix.noter_coupe()          # il t'a coupé trop tôt : la prochaine fois, il attendra un peu plus
        interrompre(annonce=False)
        evenements.emettre("suite_phrase")
        return ("suite", suite)
    appel = next((a for a in (appel_pendant_parole(v, dit) for v in versions) if a is not None), None)
    if appel is not None and not est_stop(appel, dit) and appel and _echo_de_neo(versions[0]):
        journal_vocal.noter(f"IGNORÉ (écho de sa propre voix, « Néo » compris) : « {versions[0]} »")
        return None
    if appel is not None and not est_stop(appel, dit):
        journal_vocal.noter(f"COUPÉ : appel « Néo, {appel} »")
        interrompre()
        return ("appel", appel)             # « Néo, plutôt la météo de demain » : on enchaîne
    if appel is not None or any(est_stop(v, dit) for v in versions):
        demande = demande_apres_stop(versions[0], dit) if appel is None else None
        if demande:                         # « non attends, parle-moi plutôt de la météo »
            journal_vocal.noter(f"COUPÉ : stop, puis « {demande} »")
            interrompre(annonce=False)
            return ("coupe", demande)
        journal_vocal.noter("COUPÉ : stop")
        interrompre()
        return None
    # « C'est bon merci » pendant qu'il réfléchit : fin de la conversation. Pas pendant qu'il parle : le micro
    # entend sa propre voix (un « Salut, bonjour » dans une histoire mettait fin à la conversation sans prévenir).
    # Pour l'arrêter pendant qu'il parle : « stop », puis « c'est bon merci ».
    for v in ([] if parle or en_pause else versions):
        reste = mode_vocal.suite_valable(v, dit)
        if (reste and est_fin_conversation(reste, question_en_attente=False)
                and not apprentissage_voix.autre_voix(oreille.derniere_hauteur)):
            journal_vocal.noter(f"FIN DE CONVERSATION demandée : « {v} »")
            interrompre(annonce=False)
            return ("fin", "")
    autre = apprentissage_voix.autre_voix(oreille.derniere_hauteur)   # un enfant, la télé : il ne se coupe pas
    if autre and (paroles_par_dessus(versions[0], dit) or en_pause):
        apprentissage_voix.noter_autre_voix()
        journal_vocal.noter(f"PAS COUPÉ : une autre voix que la tienne ({oreille.derniere_hauteur} Hz) : « {versions[0]} »")
        if en_pause:
            voix.reprendre()
            evenements.emettre("etat", etat="parole")
        return None
    if parle and not en_pause and paroles_par_dessus(versions[0], dit) and _echo_de_neo(versions[0]):
        journal_vocal.noter(f"PAS COUPÉ : écho de sa propre voix (« {versions[0]} »)")
        return None
    if parle and not en_pause and paroles_par_dessus(versions[0], dit):
        # Tu lui parles par-dessus (« non, plutôt la météo de demain ») : il se tait et passe à ta demande
        journal_vocal.noter(f"COUPÉ : tu as parlé par-dessus Néo (« {versions[0]} »)")
        interrompre(annonce=False)
        return ("coupe", versions[0])
    if en_pause:
        # Il s'est arrêté parce que tu parlais : s'il reste des mots qui ne sont pas les siens, c'était toi
        reste = " ".join(m for m in versions[0].split() if m.lower().strip(".,!?") not in dit.lower())
        if len(reste.split()) >= 2:
            journal_vocal.noter(f"COUPÉ : tu as parlé pendant la pause (« {versions[0]} »)")
            interrompre(annonce=False)
            return ("coupe", versions[0])   # il passe directement à ce que tu viens de dire
        if len(reste.split()) < 2:
            # Il n'a entendu (presque) que ses propres mots : fausse alerte, il reprend tout de suite
            _detecteur.fausse_alerte()
            voix.reprendre()
            evenements.emettre("etat", etat="parole")
            return None
        if voix.duree_pause() > 2.5:
            journal_vocal.noter("REPRISE : rien de clair pendant la pause")
            voix.reprendre()
            evenements.emettre("etat", etat="parole")
    return None


def _analyser_ebauche(phrase, confiance, alternatives, force, en_conversation):
    """Une ébauche de phrase (dite avant une petite pause) : Néo peut-il commencer à y réfléchir ?
    Mêmes filtres que l'écoute normale, sans rien faire. Renvoie (demande, note) ou None."""
    alternatives = list(alternatives or [])
    corrigee = vocabulaire.corriger(phrase)
    if corrigee != phrase:
        alternatives.insert(0, corrigee)
        confiance = min(confiance or 1, 0.84)
    phrase = version_avec_nom(phrase, alternatives)
    sans_nom = extraire_demande(phrase) is None
    if sans_nom and profil_voix.trop_lointaine(force, indulgent=_question_en_attente()):
        return None
    demande = retirer_stop_debut(comprendre(phrase, en_conversation))
    if not demande:
        return None                         # pas pour Néo, ou juste « Néo »
    if MODE_DISCRET.search(demande) or MODE_NORMAL.search(demande):
        return None
    if sans_nom and confiance is not None and confiance < config.CONFIANCE_MIN_CONVERSATION:
        return None
    if (oreille.phrase_inachevee(phrase) or est_fin_conversation(demande, _question_en_attente())
            or nettoyer_commande(demande) in PAUSE | QUITTER or est_stop(demande)
            or reponses_rapides.trouver(demande, executer=False)):
        return None                         # cas particuliers : traités normalement, à la fin de ta phrase
    return demande, _note_transcription(confiance, alternatives, sans_nom=en_conversation and sans_nom)


class _Anticipation:
    """Néo réfléchit pendant tes petites pauses.

    À une pause, ce que tu as dit est transcrit et Néo commence à préparer sa réponse (en silence).
    Si c'était la fin de ta phrase, la réponse est confirmée et arrive plus vite ; si tu as continué,
    le brouillon est jeté sans laisser de trace (rien d'affiché, de dit, ni d'exécuté).
    """

    def __init__(self):
        self._verrou = threading.Lock()
        self._en_conversation = False
        self._fil = self._feu = self._annule = None
        self._jetes = []
        self.texte = self.demande = None

    def rappels(self, en_conversation):
        """Les fonctions à donner à oreille.ecouter."""
        self._en_conversation = en_conversation
        return {"sur_pause": self._sur_pause, "sur_reprise": self._abandonner}

    def _sur_pause(self, texte, confiance, alternatives, force):
        evenements.emettre("hochement")     # signe discret à l'écran : « je t'écoute, continue »
        if not config.ANTICIPATION:
            return
        with self._verrou:
            if self._fil is not None or not _micro_actif.is_set():
                return
            analyse = _analyser_ebauche(texte, confiance, alternatives, force, self._en_conversation)
            if analyse is None or not _occupe.acquire(blocking=False):
                journal_vocal.noter(f"ÉBAUCHE non anticipée (cas particulier ou occupé) : « {texte} »")
                return
            self.texte, (self.demande, note) = texte, analyse
            self._feu, self._annule = threading.Event(), threading.Event()
            self._fil = threading.Thread(target=_traiter, args=(self.demande, not _discret.is_set(), note),
                                         kwargs={"feu_vert": self._feu, "annulation": self._annule}, daemon=True)
            self._fil.start()
        journal_vocal.noter(f"ANTICIPATION : je prépare déjà la réponse à « {texte} »")

    def _abandonner(self):
        """Tu as repris la parole : le brouillon est jeté (sans attendre qu'il s'arrête)."""
        with self._verrou:
            if self._fil is None:
                return
            self._annule.set()
            self._jetes.append(self._fil)
            self._fil = None
        journal_vocal.noter("ANTICIPATION : tu continues ta phrase, brouillon jeté")

    def confirmer(self, phrase):
        """Fin de ta phrase : si c'est exactement celle que Néo préparait, il répond tout de suite."""
        with self._verrou:
            if self._fil is None or phrase != self.texte:
                return False
            self._feu.set()
            self._fil = None
            return True

    def annuler(self):
        """Jette le brouillon éventuel et attend qu'il soit vraiment arrêté (Néo redevient libre)."""
        self._abandonner()
        while self._jetes:
            self._jetes.pop().join(timeout=20)


# Mode discret (« Néo, mode discret ») : il répond par écrit au lieu de parler
_discret = threading.Event()
MODE_DISCRET = re.compile(r"\b(mode (discret|silencieux|texte|écrit)|réponds?(-moi)? par écrit|écris[- ]moi plutôt"
                          r"|arrête de parler à voix haute|ne parle plus à voix haute)\b")
MODE_NORMAL = re.compile(r"\b(mode (normal|vocal|voix)|tu peux (re)?parler|reparle|réponds?(-moi)? à voix haute"
                         r"|parle[- ]moi (à nouveau|de nouveau))\b")

# Ctrl+Alt+N : Néo t'écoute tout de suite (ou se tait s'il parlait)
_appel_clavier = threading.Event()


def _raccourci_presse():
    if _occupe.locked() or voix.parle():
        interrompre()                       # il parlait : le raccourci le coupe
    _appel_clavier.set()
    journal_vocal.noter("RACCOURCI : Ctrl+Alt+N")
    if not _micro_actif.is_set():           # micro éteint : on l'allume
        global _micro_fil
        _micro_actif.set()
        if _micro_fil is None or not _micro_fil.is_alive():
            _micro_fil = threading.Thread(target=_boucle_ecoute, daemon=True)
            _micro_fil.start()
        evenements.emettre("micro", actif=True)


def _surveiller_raccourci():
    """Enregistre Ctrl+Alt+N auprès de Windows et attend qu'on l'utilise (fonctionne même fenêtre cachée)."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, WM_HOTKEY = 0x0001, 0x0002, 0x4000, 0x0312
    if not user32.RegisterHotKey(None, 1, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("N")):
        print("   (raccourci Ctrl+Alt+N indisponible : déjà utilisé par un autre programme)")
        return
    message = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        if message.message == WM_HOTKEY:
            try:
                _raccourci_presse()
            except Exception as erreur:
                print(f"   (raccourci : {erreur})")


def _boucle_ecoute():
    """Tourne en arrière-plan tant que le micro est allumé.

    Après chaque réponse vocale, Néo reste "en conversation" (illimité par défaut, voir config.DUREE_CONVERSATION) :
    on peut enchaîner sans redire son nom. « C'est bon merci » le remet en veille.
    Pendant qu'il répond, on peut l'interrompre : « stop », « tais-toi », ou « Néo, ... » pour une autre demande.
    Le micro reste ouvert en continu (rien n'est perdu entre deux phrases) ; on oublie seulement le son
    capté pendant que Néo parlait.
    """
    # heure jusqu'à laquelle le nom de Néo est facultatif (dès le clic sur le micro si CONVERSATION_AU_MICRO)
    fin_conversation = prochaine_fin_conversation() if getattr(config, "CONVERSATION_AU_MICRO", False) else 0
    reponse_lancee = False    # une réponse vocale lancée par cette boucle est en cours
    suivante = None           # une demande faite en interrompant Néo ("" = il a juste dit « Néo »)
    est_une_suite = False     # « suivante » = ta phrase précédente + sa suite
    note_coupure = None       # tu l'as coupé en parlant par-dessus : prévenir Claude
    derniere_demande = ""

    anticipation = _Anticipation()          # Néo réfléchit pendant tes petites pauses

    def dire(texte):
        if _discret.is_set():               # mode discret : il l'écrit au lieu de le dire
            evenements.emettre("info", message=texte)
            return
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
                elif guette and guette[0] == "coupe":
                    # Ta phrase est peut-être plus longue que le petit morceau entendu : on écoute la suite
                    suivante, est_une_suite = guette[1], True
                    note_coupure = ("Florian t'a coupé la parole pendant ta réponse pour dire ça (le micro a pu "
                                    "capter au début quelques mots de ta propre voix : ignore-les). Ne reprends pas "
                                    "ta réponse interrompue : réponds directement à ce qu'il vient de dire")
                elif guette and guette[0] == "fin":
                    _fin_demandee.set()     # appliqué dès qu'il a fini de se taire
                    evenements.emettre("info", message="Conversation terminée : " + (
                        "clique sur le micro pour me reparler." if getattr(config, "CONVERSATION_AU_MICRO", False)
                        else "redis « Néo » pour me parler."))
                elif guette:
                    suivante, est_une_suite = guette[1], False
                continue
            if reponse_lancee:
                reponse_lancee = False
                time.sleep(0.3)             # laisse s'éteindre l'écho de sa propre voix
                if suivante is None:
                    oreille.vider()         # (si tu l'as interrompu, on garde la suite de ta phrase)
                fin_conversation = prochaine_fin_conversation()
                if _fin_demandee.is_set():  # « bon, je te laisse » : Néo repasse en veille
                    _fin_demandee.clear()
                    fin_conversation = 0
                    if getattr(config, "CONVERSATION_AU_MICRO", False):
                        break                   # (conversation au micro : on coupe simplement le micro)
            if _appel_clavier.is_set() and suivante is None:
                _appel_clavier.clear()      # Ctrl+Alt+N : comme si tu avais dit « Néo »
                suivante, est_une_suite = "", False
                fin_conversation = prochaine_fin_conversation()
            # (juste après le réveil, tu peux répondre sans dire « Néo »)
            en_conversation = time.time() < fin_conversation or time.time() - _reveil_a < 180
            phrase_entendue = False         # la demande vient-elle directement de l'écoute principale ?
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
                    # 3 s max, pour vérifier souvent l'interrupteur
                    phrase = oreille.ecouter(delai=3, reveil=_appel_clavier,
                                             **anticipation.rappels(en_conversation))
                except sr.RequestError:
                    anticipation.annuler()
                    evenements.emettre("avertissement", message="Google ne répond pas, nouvel essai dans 5 s.")
                    time.sleep(5)
                    continue
                if (phrase and _micro_actif.is_set()
                        and not (extraire_demande(phrase) is None
                                 and apprentissage_voix.autre_voix(oreille.derniere_hauteur, indulgent=_question_en_attente()))
                        and anticipation.confirmer(phrase)):
                    # Néo avait déjà commencé à y réfléchir pendant ta dernière pause : il répond aussitôt
                    journal_vocal.noter(f"ENTENDU (préparé en avance, confiance {oreille.derniere_confiance}, "
                                        f"volume {oreille.derniere_force}) : {phrase}")
                    if extraire_demande(phrase) is not None:
                        profil_voix.apprendre(oreille.derniere_force)
                        apprentissage_voix.apprendre_hauteur(oreille.derniere_hauteur)
                    derniere_demande = anticipation.demande
                    reponse_lancee = True
                    continue
                anticipation.annuler()          # brouillon éventuel jeté : on traite la phrase normalement
                if not phrase or not _micro_actif.is_set() or _occupe.locked():
                    continue
                phrase_entendue = True
                force = oreille.derniere_force
                corrigee = vocabulaire.corriger(phrase)       # « en jeu » → « Ange »...
                hauteur = oreille.derniere_hauteur
                journal_vocal.noter(f"ENTENDU (confiance {oreille.derniere_confiance}, volume {force}, "
                                    f"ta voix ~{profil_voix.reference()}, hauteur {hauteur} Hz) : {phrase}"
                                    + (f"  → avec ton vocabulaire : {corrigee}" if corrigee != phrase else ""))
                confiance = oreille.derniere_confiance
                alternatives = list(oreille.dernieres_alternatives)
                if corrigee != phrase:
                    # Piste, pas remplacement : « en jeu » peut être « Ange »… ou vraiment « en jeu »
                    alternatives.insert(0, corrigee)
                    confiance = min(confiance or 1, 0.84)
                avec_nom = version_avec_nom(phrase, alternatives)
                if avec_nom != phrase:
                    journal_vocal.noter(f"NOM : tu as dit « Néo » (entendu dans une autre version : {avec_nom})")
                    phrase = avec_nom
                if extraire_demande(phrase) is not None:
                    profil_voix.apprendre(force)  # tu as dit « Néo » : c'est ta voix, on retient son volume
                    apprentissage_voix.apprendre_hauteur(hauteur)          # … et sa hauteur (l'empreinte de ta voix)
                elif ((en_conversation or est_salutation(phrase))
                      and apprentissage_voix.autre_voix(hauteur, indulgent=_question_en_attente())):
                    # Une voix bien plus aiguë ou plus grave que la tienne (un enfant, la télé) et sans « Néo »
                    apprentissage_voix.noter_autre_voix()
                    evenements.emettre("entendu_ignore", texte=phrase)
                    journal_vocal.noter(f"IGNORÉ : une autre voix que la tienne ({hauteur} Hz, "
                                        f"la tienne ~{round(apprentissage_voix.hauteur_reference() or 0)} Hz)")
                    continue
                elif ((en_conversation or est_salutation(phrase))
                      and profil_voix.trop_lointaine(force, indulgent=_question_en_attente())):
                    # (plus indulgent quand Néo vient de te poser une question : c'est sûrement ta réponse)
                    # Voix bien plus faible que la tienne : la télé, ou quelqu'un plus loin dans la pièce
                    evenements.emettre("entendu_ignore", texte=phrase)
                    journal_vocal.noter("IGNORÉ : voix plus faible que la tienne")
                    continue
                if (en_conversation and extraire_demande(phrase) is None and hauteur and 80 <= hauteur <= 200
                        and (confiance or 0) >= 0.95 and not apprentissage_voix.autre_voix(hauteur)):
                    apprentissage_voix.apprendre_hauteur(hauteur)   # une phrase nette, voix grave : c'est toi
                demande = comprendre(phrase, en_conversation)
                if demande is None:
                    journal_vocal.noter("IGNORÉ : hors conversation et sans « Néo »")
                    continue                    # on n'a pas appelé Néo
                sans_stop = retirer_stop_debut(demande)
                if sans_stop != demande:
                    journal_vocal.noter(f"« stop » retiré du début : {sans_stop}")
                    demande = sans_stop
                if (extraire_demande(phrase) is None and confiance is not None
                        and confiance < config.CONFIANCE_MIN_CONVERSATION):
                    # Google n'est pas sûr, et on n'a pas dit « Néo » : sans doute la télé ou une discussion à côté
                    evenements.emettre("entendu_ignore", texte=phrase)
                    journal_vocal.noter("IGNORÉ : confiance trop basse")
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
            if MODE_DISCRET.search(commande):
                _discret.set()
                fin_conversation = prochaine_fin_conversation()
                evenements.emettre("info", message="🤫 Mode discret : je te réponds par écrit. "
                                                   "Dis « mode normal » pour que je reparle.")
                continue
            if MODE_NORMAL.search(commande) and _discret.is_set():
                _discret.clear()
                dire("D'accord, je reparle.")
                continue
            if est_fin_conversation(demande, _question_en_attente()):
                fin_conversation = 0
                if getattr(config, "CONVERSATION_AU_MICRO", False):
                    dire("D'accord, je coupe le micro. Clique dessus quand tu veux me reparler.")
                    break
                dire("D'accord.")
                continue
            if commande in PAUSE | QUITTER:
                voix.parler("Je coupe le micro.")
                break
            if est_stop(demande):
                continue                        # « stop » alors qu'il ne disait rien : on ignore
            if _occupe.acquire(blocking=False):
                derniere_demande = demande
                note = _note_transcription(confiance, alternatives,
                                           sans_nom=en_conversation and extraire_demande(phrase) is None) \
                    if phrase_entendue else note_coupure
                note_coupure = None
                threading.Thread(target=_traiter, args=(demande, not _discret.is_set(), note),
                                 daemon=True).start()
                reponse_lancee = True
    except Exception as erreur:             # micro débranché, introuvable...
        evenements.emettre("erreur", message=f"Micro indisponible : {erreur}")
    finally:
        anticipation.annuler()
        _micro_actif.clear()
        oreille.fermer()
        evenements.emettre("micro", actif=False)
        if not _occupe.locked():
            evenements.emettre("etat", etat="veille")


# --- Démarrage ---

# --- Néo Trading (fenêtre trading.html) ---

def _symbole(valeur):
    s = str(valeur or "").strip().upper()
    if not s or len(s) > 20 or not all(c.isalnum() or c in ".=-^" for c in s):
        abort(400)
    return s


@app.get("/trading/etat")
def trading_etat():
    return jsonify(trading.vue())


@app.get("/trading/moteurs")
def trading_moteurs():
    return jsonify(trading_moteurs_mod.statut())


@app.get("/trading/analyse/<symbole>")
def trading_analyse(symbole):
    try:
        return jsonify(trading.analyser(_symbole(symbole), request.args.get("intervalle")))
    except trading_marche.ErreurMarche as e:
        return jsonify(erreur=str(e)), 400


@app.get("/trading/modele/<symbole>")
def trading_modele(symbole):
    m = trading.modele(_symbole(symbole), request.args.get("intervalle") or trading.charger()["reglages"]["intervalle"])
    return jsonify(m or {})


@app.get("/trading/debat/<symbole>")
def trading_debat(symbole):
    return jsonify(trading.debat(_symbole(symbole), request.args.get("intervalle")) or {})


@app.post("/trading/entrainer")
def trading_entrainer():
    d = request.get_json(silent=True) or {}
    return jsonify(tache=trading.entrainer(_symbole(d.get("symbole")), d.get("intervalle")))


@app.post("/trading/debattre")
def trading_debattre():
    d = request.get_json(silent=True) or {}
    return jsonify(tache=trading.debattre(_symbole(d.get("symbole")), d.get("intervalle")))


@app.get("/trading/tache/<ident>")
def trading_tache(ident):
    t = trading.tache(ident)
    return jsonify(t) if t else (jsonify(erreur="Tâche inconnue."), 404)


@app.post("/trading/decider")
def trading_decider():
    d = request.get_json(silent=True) or {}
    try:
        r = trading.decider(_symbole(d.get("symbole")), d.get("intervalle"))
    except trading_marche.ErreurMarche as e:
        return jsonify(erreur=str(e)), 400
    return jsonify(ordre=r["ordre"], decision=r["analyse"]["decision_finale"], score=r["analyse"]["score_final"])


@app.post("/trading/ordre")
def trading_ordre():
    d = request.get_json(silent=True) or {}
    sens = d.get("sens")
    try:
        montant = float(d.get("montant") or 0)
    except (TypeError, ValueError):
        montant = -1
    if sens not in ("achat", "vente") or montant < 0 or (sens == "achat" and montant <= 0):
        return jsonify(erreur="Ordre invalide."), 400
    return jsonify(trading.ordre_manuel(_symbole(d.get("symbole")), sens, montant))


@app.post("/trading/valider/<ident>")
def trading_valider(ident):
    d = request.get_json(silent=True) or {}
    o = trading.valider(ident, bool(d.get("accepter")))
    return jsonify(o) if o else (jsonify(erreur="Ordre introuvable ou déjà traité."), 404)


@app.get("/trading/actualites/<symbole>")
def trading_actualites(symbole):
    return jsonify(trading.actualites(_symbole(symbole)))


@app.get("/trading/comparaison")
def trading_comparaison():
    return jsonify(trading.comparaison())


@app.get("/trading/bilan")
def trading_bilan():
    try:
        jours = min(90, max(1, int(request.args.get("jours", 7))))
    except ValueError:
        jours = 7
    return jsonify(trading.bilan(jours))


@app.post("/trading/autonome")
def trading_autonome():
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(trading.autonome_activer(d.get("actif"), d.get("bornes")))
    except ValueError as e:
        return jsonify(erreur=str(e)), 400


@app.post("/trading/autonome/maintenant")
def trading_autonome_maintenant():
    d = request.get_json(silent=True) or {}
    return jsonify(tache=trading.autonome_maintenant(d.get("quoi")))


@app.post("/trading/reglages")
def trading_reglages():
    try:
        return jsonify(trading.modifier_reglages(request.get_json(silent=True) or {}))
    except ValueError as e:
        return jsonify(erreur=str(e)), 400


# --- Le Desk : Claude Fable 5.2 décide, Claude Opus 5.5 vérifie (neo/trading/desk.py) ---

@app.get("/trading/desk")
def trading_desk_vue():
    return jsonify(trading_desk.vue())


@app.post("/trading/desk/reglages")
def trading_desk_reglages():
    return jsonify(trading_desk.modifier_reglages(request.get_json(silent=True) or {}))


@app.post("/trading/desk/maintenant")
def trading_desk_maintenant():
    return jsonify(lance=trading_desk.lancer_analyse(force=True))


@app.post("/trading/desk/zero")
def trading_desk_zero():
    d = request.get_json(silent=True) or {}
    try:
        capital = float(d.get("capital") or 0) or None
    except (TypeError, ValueError):
        capital = None
    trading_desk.remettre_a_zero(capital)
    return jsonify(ok=True)


@app.get("/trading/desk/conseil")
def trading_desk_conseil():
    return jsonify(trading_desk.conseil())


@app.post("/trading/desk/conseil/bilan")
def trading_desk_bilan():
    return jsonify(lance=trading_desk.lancer_bilan())


@app.get("/trading/desk/export/fiscal")
def trading_desk_export_fiscal():
    try:
        annee = int(request.args.get("annee") or time.strftime("%Y"))
    except ValueError:
        abort(400)
    return Response(trading_desk.export_fiscal(annee), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="neo-operations-{annee}.csv"'})


@app.post("/trading/desk/frein/reprendre")
def trading_desk_frein_reprendre():
    return jsonify(trading_desk.reprendre_frein())


@app.post("/trading/desk/conseil/rapport")
def trading_desk_rapport():
    return jsonify(rapport=trading_desk.faire_rapport(force=True))


@app.post("/trading/desk/conseil/annuler")
def trading_desk_annuler():
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=trading_desk.annuler_changement(float(d.get("t")), int(d.get("i"))))
    except (TypeError, ValueError):
        return jsonify(ok=False), 400


@app.post("/trading/desk/conseil/retirer")
def trading_desk_retirer():
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(ok=trading_desk.retirer_consigne(int(d.get("i"))))
    except (TypeError, ValueError):
        return jsonify(ok=False), 400


@app.post("/trading/desk/fermer/<ident>")
def trading_desk_fermer(ident):
    return jsonify(fill=trading_desk.fermer_position(ident))


@app.get("/trading/desk/actif/<symbole>")
def trading_desk_actif(symbole):
    s = _symbole(symbole)
    if s not in trading_desk.CRYPTOS + trading_desk.liste_actions():
        abort(404)
    return jsonify(trading_desk.historique_actif(s))


@app.post("/trading/desk/acheter")
def trading_desk_acheter():
    return jsonify(trading_desk.acheter_moi(request.get_json(silent=True) or {}))


@app.post("/trading/desk/moi/<ident>")
def trading_desk_regler_moi(ident):
    return jsonify(trading_desk.regler_moi(ident, request.get_json(silent=True) or {}))


@app.get("/trading/desk/longterme")
def trading_desk_longterme():
    return jsonify(trading_previsions.vue())


@app.post("/trading/desk/longterme/prevoir")
def trading_desk_prevoir():
    return jsonify(lance=trading_previsions.lancer())


@app.post("/trading/desk/longterme/reglages")
def trading_desk_longterme_reglages():
    return jsonify(trading_previsions.modifier(request.get_json(silent=True) or {}))


@app.get("/trading/desk/bougies/<symbole>")
def trading_desk_bougies(symbole):
    s = _symbole(symbole)
    if s not in trading_desk.CRYPTOS + trading_desk.liste_actions():
        abort(404)
    iv = request.args.get("i", "5m")
    if iv not in ("5m", "15m", "1h", "4h", "1d"):
        abort(400)
    if iv == "5m" and s not in trading_desk.CRYPTOS:
        iv = "15m"                                   # Yahoo n'a pas de bougies de 5 min sur longue durée
    try:
        return jsonify(trading_desk.bougies(s, iv, 300))
    except Exception as e:
        return jsonify(erreur=str(e)), 502


# --- Le Conteur : paramètres des histoires, création, mode auto ---

@app.get("/conteur")
def conteur_etat():
    return jsonify(conteur.etat())


@app.post("/conteur/reglages")
def conteur_reglages():
    return jsonify(reglages=conteur.modifier(request.get_json(silent=True) or {}))


@app.get("/developpeur")
def developpeur_etat():
    return jsonify(developpeur.etat())


@app.post("/developpeur/analyser")
def developpeur_analyser():
    if not developpeur.analyser_en_fond():
        return jsonify(erreur="Une analyse est déjà en cours."), 409
    return jsonify(ok=True)


@app.post("/developpeur/remettre")
def developpeur_remettre():
    cle = (request.get_json(silent=True) or {}).get("cle")
    developpeur.remettre(cle if cle in developpeur.PARAMETRES else None)
    return jsonify(developpeur.etat())


@app.post("/conteur/dossier")
def conteur_dossier():
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(dossiers=conteur.dossier(d.get("action"), d.get("nom", ""), d.get("nouveau", "")))
    except ValueError as e:
        return jsonify(erreur=str(e)), 400


@app.post("/conteur/classer")
def conteur_classer():
    d = request.get_json(silent=True) or {}
    try:
        conteur.classer(str(d.get("id", "")), str(d.get("dossier") or ""))
        return jsonify(ok=True)
    except ValueError as e:
        return jsonify(erreur=str(e)), 400


@app.post("/conteur/lire/<identifiant>")
def conteur_lire(identifiant):
    """Néo lit l'histoire à voix haute (le bouton ■ STOP l'arrête via /interrompre)."""
    h = next((x for x in conteur.histoires() if x.get("id") == identifiant), None)
    if h is None:
        return jsonify(erreur="Histoire introuvable."), 404
    if voix.parle():
        voix.interrompre()
    voix.dire_long(f"{h.get('titre') or ''}.\n\n{h.get('contenu') or ''}")

    def _fin():
        voix.attendre_fin()
        evenements.emettre("lecture_histoire_fin", id=identifiant)
    threading.Thread(target=_fin, daemon=True).start()
    if not h.get("racontee"):
        fiches.modifier("biblio", "histoires", identifiant, {"racontee": True})
        evenements.emettre("fiches_modifiees", section="biblio", categorie="histoires")
    return jsonify(ok=True)


@app.post("/conteur/creer")
def conteur_creer():
    demande = (request.get_json(silent=True) or {}).get("demande") or ""
    if not conteur.creer_en_fond(str(demande)[:1500]):
        return jsonify(erreur="Le Conteur écrit déjà une histoire, patiente un instant."), 409
    return jsonify(ok=True)


def _annoncer_histoire(titre, texte=None):
    """Mode auto : Néo annonce la nouvelle histoire (ou la raconte, si tu l'as demandé)."""
    if _discret.is_set() or not _occupe.acquire(timeout=120):
        return
    try:
        voix.dire(f"J'ai écrit une nouvelle histoire pour Ange : {titre}." + ("" if texte else
                  " Elle t'attend dans la bibliothèque."), sous_titre=False)
        if texte:
            voix.dire_long(texte)
        voix.attendre_fin()
    finally:
        evenements.emettre("etat", etat="ecoute" if _micro_actif.is_set() else "veille")
        _occupe.release()


@app.post("/trading/agents/nom")
def trading_renommer_agent():
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(equipe=trading.personnaliser_agent(d.get("id"), d))
    except ValueError as e:
        return jsonify(erreur=str(e)), 400


@app.get("/trading/salle")
def trading_salle():
    try:
        depuis = float(request.args.get("depuis") or 0)
    except ValueError:
        depuis = 0
    return jsonify(trading.salle_vue(depuis))


@app.post("/trading/salle/message")
def trading_salle_message():
    texte = (request.get_json(silent=True) or {}).get("texte")
    if not isinstance(texte, str) or not texte.strip():
        return jsonify(erreur="Message vide."), 400
    return jsonify(tache=trading.salle_message(texte.strip()[:6000]))


@app.post("/trading/salle/discuter")
def trading_salle_discuter():
    return jsonify(tache=trading.salle_discuter())


@app.post("/trading/salle/parametres")
def trading_salle_parametres():
    return jsonify(trading.salle_parametres(request.get_json(silent=True) or {}))


@app.post("/trading/salle/vider")
def trading_salle_vider():
    trading.salle_vider()
    return jsonify(ok=True)


def _ouvrir_fenetre():
    """Ouvre Edge en mode "application" (sans barre d'adresse), sinon le navigateur par défaut."""
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "msedge", f"--app={ADRESSE}"])
    except OSError:
        webbrowser.open(ADRESSE)


def lancer(ouvrir_fenetre=True):
    print(f"Interface de Néo : {ADRESSE if config.MODE == 'pc' else f'http://{HOTE}:{PORT}'}"
          f"   (mode {config.MODE} ; Ctrl+C ici pour arrêter)")
    if config.MODE != "pc" and not acces.mot_de_passe_defini():
        print("ATTENTION : aucun mot de passe choisi, personne ne pourra se connecter. "
              "Lance d'abord : python main.py acces")
    fiches.nettoyer_fichiers()                      # fichiers envoyés mais jamais rattachés à une fiche
    if config.SUR_PC:                               # ce qui ne concerne que le PC : fichiers, raccourci, fenêtre, enceinte
        reponses_rapides.preparer_voix()            # le vocabulaire de Néo est prêt à être dit sans délai
        fichiers_pc.indexer_en_fond()               # lit les documents en arrière-plan (recherche rapide)
        if config.RACCOURCI_APPEL:
            threading.Thread(target=_surveiller_raccourci, daemon=True).start()   # Ctrl+Alt+N
        if ouvrir_fenetre:
            threading.Timer(1.0, _ouvrir_fenetre).start()   # on laisse 1 seconde au serveur pour démarrer
        voix.prechauffer()                    # la sortie audio de la voix en flux, ouverte à l'avance
        sortie_audio.demarrer_surveillance()  # l'enceinte se connecte / se déconnecte : la voix suit
    # La surveillance des rappels de l'agenda tourne en arrière-plan
    threading.Thread(target=agenda.boucle_rappels, args=(_annoncer_rappel,), daemon=True).start()
    threading.Thread(target=deepgram.prechauffer, daemon=True).start()   # connexion à Deepgram ouverte à l'avance
    apprentissage_voix.demarrer()         # une fois par jour : Néo relit ce qu'il a entendu et apprend tout seul
    developpeur.demarrer()                # l'agent développeur : il relit vos échanges vocaux et améliore Néo
    conteur.annonceur = _annoncer_histoire
    conteur.demarrer()                    # mode auto du Conteur : une histoire par jour à l'heure choisie
    # Les tâches automatiques : chacune s'exécute dans son propre fil, pour ne pas bloquer la surveillance
    threading.Thread(target=agents.boucle, daemon=True, args=(
        lambda t: threading.Thread(target=_executer_tache, args=(t,), daemon=True).start(),)).start()
    trading.annonceur = _annoncer_alerte_trading
    # L'ancien pilote de Néo Trading (trading.boucle) n'est plus lancé : le Desk IA le remplace (décembre 2026).
    threading.Thread(target=trading_desk.boucle, daemon=True).start()   # le Desk : prix, positions, Fable × Opus
    app.run(host=HOTE, port=PORT, threaded=True)
