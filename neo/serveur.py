"""L'interface de Néo : un mini-site web local, affiché dans une fenêtre Edge."""
import json
import queue
import subprocess
import threading
import webbrowser
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_from_directory

from neo import assistant, evenements, memoire

HOTE, PORT = "127.0.0.1", 5000          # 127.0.0.1 = ton PC uniquement
ADRESSE = f"http://{HOTE}:{PORT}"
DOSSIER_WEB = Path(__file__).parent / "web"
TAILLE_MAX = 4000                        # longueur maximale d'un message

app = Flask(__name__, static_folder=None)
_pages = []                              # une "boîte aux lettres" par fenêtre ouverte
_pages_verrou = threading.Lock()
_occupe = threading.Lock()               # Néo ne traite qu'une demande à la fois
_historique = memoire.charger_historique()


# --- Les annonces de Néo sont transmises à toutes les fenêtres ouvertes ---

def _diffuser(nom, donnees):
    message = f"data: {json.dumps({'type': nom, **donnees}, ensure_ascii=False)}\n\n"
    with _pages_verrou:
        for boite in _pages:
            boite.put(message)


evenements.abonner(_diffuser)


# --- Sécurité : vérifiée avant chaque demande ---

@app.before_request
def _securite():
    # La demande doit viser exactement notre adresse (protège contre le "DNS rebinding")
    if request.host != f"{HOTE}:{PORT}":
        abort(403)
    # Un envoi de message doit venir de NOTRE page, et être au format JSON
    if request.method == "POST":
        if request.headers.get("Origin") != ADRESSE or not request.is_json:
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
    return jsonify(memoire.charger_souvenirs())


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
    if not isinstance(texte, str) or not texte.strip() or len(texte) > TAILLE_MAX:
        return jsonify(erreur="Message vide ou trop long."), 400
    if not _occupe.acquire(blocking=False):
        return jsonify(erreur="Néo réfléchit déjà, patiente un instant."), 409
    threading.Thread(target=_traiter, args=(texte.strip(),), daemon=True).start()
    return jsonify(ok=True)


def _traiter(texte):
    """Fait répondre Néo en arrière-plan (la page reçoit la réponse par le canal /flux)."""
    try:
        evenements.emettre("message_utilisateur", texte=texte)
        evenements.emettre("etat", etat="reflexion")
        _reponse, erreur = assistant.demander(_historique, texte)
        if erreur:
            evenements.emettre("erreur", message=erreur)
    finally:
        evenements.emettre("etat", etat="veille")
        _occupe.release()


# --- Démarrage ---

def _ouvrir_fenetre():
    """Ouvre Edge en mode "application" (sans barre d'adresse), sinon le navigateur par défaut."""
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "msedge", f"--app={ADRESSE}"])
    except OSError:
        webbrowser.open(ADRESSE)


def lancer():
    print(f"Interface de Néo : {ADRESSE}   (Ctrl+C ici pour arrêter)")
    threading.Timer(1.0, _ouvrir_fenetre).start()   # on laisse 1 seconde au serveur pour démarrer
    app.run(host=HOTE, port=PORT, threaded=True)
