"""L'appli Néo sur le PC : une vraie fenêtre (icône sur le bureau et dans le menu Démarrer), sans console.

    python main.py appli            → ouvre la fenêtre Néo (et démarre Néo s'il ne tourne pas déjà)
    python main.py appli --fond     → démarre Néo sans fenêtre (au démarrage de Windows)
    python main.py relier <adresse> → relie ce PC au Néo en ligne (mot de passe demandé une fois)
    python main.py relier local     → revient au Néo de ce PC

Deux façons de marcher (réglage dans data/appli_pc.json) :
- Néo sur ce PC (par défaut) : le serveur tourne ici, la fenêtre l'affiche.
- Néo en ligne : la fenêtre affiche le serveur en ligne, et « l'agent PC » tourne ici en arrière-plan.
  Il fait pour le Néo en ligne ce que seul ce PC peut faire : chercher/ouvrir tes fichiers, piloter le PC.
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

from neo import config

FICHIER = config.DOSSIER_DATA / "appli_pc.json"
JOURNAL = config.DOSSIER_DATA / "appli_pc.log"
PORT_VERROU = 5099                  # une seule appli (agent) à la fois : ce port sert de verrou
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def charger():
    try:
        return json.loads(FICHIER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _sauver(reglages):
    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    FICHIER.write_text(json.dumps(reglages, ensure_ascii=False, indent=2), encoding="utf-8")


def _sans_console():
    """Lancé par pythonw (sans fenêtre noire) : ce qui s'affiche d'habitude va dans data/appli_pc.log."""
    if sys.stdout is None or sys.stderr is None:
        JOURNAL.parent.mkdir(parents=True, exist_ok=True)
        if JOURNAL.exists() and JOURNAL.stat().st_size > 2_000_000:
            JOURNAL.replace(JOURNAL.with_suffix(".ancien.log"))
        sortie = open(JOURNAL, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stderr = sortie
        print(f"\n--- {time.strftime('%d/%m/%Y %H:%M:%S')} : démarrage de l'appli Néo ---")


def ouvrir_fenetre(adresse):
    """La fenêtre Néo : Edge en mode « application » (sans onglets ni barre d'adresse)."""
    try:
        subprocess.Popen([EDGE if os.path.exists(EDGE) else "msedge", f"--app={adresse}"],
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        webbrowser.open(adresse)


def _neo_local_tourne():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{config.PORT}/connexion", timeout=2):
            return True
    except urllib.error.HTTPError:
        return True                 # il répond (même par un refus) : il tourne
    except OSError:
        return False


def lancer(fond=False):
    _sans_console()
    reglages = charger()
    if reglages.get("adresse"):                          # Néo en ligne : la fenêtre + l'agent PC
        if not fond:
            ouvrir_fenetre(reglages["adresse"])
        verrou = socket.socket()
        try:
            verrou.bind(("127.0.0.1", PORT_VERROU))     # l'agent tourne déjà : la fenêtre suffit
        except OSError:
            return
        boucle_agent(reglages)
        return
    if _neo_local_tourne():                             # Néo tourne déjà sur ce PC : juste la fenêtre
        if not fond:
            ouvrir_fenetre(f"http://127.0.0.1:{config.PORT}")
        return
    from neo import serveur
    serveur.lancer(ouvrir_fenetre=not fond)


# --- L'agent PC : relié au Néo en ligne ---

def _requete(reglages, chemin, donnees=None, delai=40):
    requete = urllib.request.Request(
        reglages["adresse"].rstrip("/") + chemin, method="POST" if donnees is not None else "GET",
        data=json.dumps(donnees).encode("utf-8") if donnees is not None else None,
        headers={"Authorization": f"Bearer {reglages['cle']}", "Content-Type": "application/json"})
    with urllib.request.urlopen(requete, timeout=delai) as reponse:
        return json.load(reponse)


def boucle_agent(reglages, arret=None):
    """Demande du travail au Néo en ligne, le fait sur ce PC, rend le résultat. Ne s'arrête jamais
    (sauf si la clé n'est plus valable : l'appareil a été déconnecté depuis le bouton 🔐)."""
    from neo import agent_relais
    print(f"Agent PC relié à {reglages['adresse']}")
    attente = 2
    while not (arret and arret.is_set()):
        try:
            for tache in _requete(reglages, "/agent/attente").get("taches", []):
                print(f"[{time.strftime('%H:%M:%S')}] {tache.get('outil')} : {tache.get('entree')}")
                try:
                    texte, erreur = agent_relais.executer_local(tache.get("outil"), tache.get("entree"), tache.get("tour"))
                except Exception as e:                  # une action qui plante ne doit pas arrêter l'agent
                    texte, erreur = None, f"Erreur sur le PC : {str(e)[:200]}"
                _requete(reglages, "/agent/resultat", {"id": tache.get("id"), "texte": texte, "erreur": erreur})
            attente = 2
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                print("Clé refusée par le Néo en ligne : relie de nouveau ce PC (python main.py relier <adresse>).")
                return
            print(f"Néo en ligne : erreur {e.code}, nouvel essai dans {attente} s")
            time.sleep(attente)
            attente = min(attente * 2, 60)
        except (OSError, ValueError) as e:              # pas de réseau, serveur redémarré…
            print(f"Néo en ligne injoignable ({str(e)[:80]}), nouvel essai dans {attente} s")
            time.sleep(attente)
            attente = min(attente * 2, 60)


def relier(adresse):
    """Relie ce PC au Néo en ligne (ou « local » pour revenir au Néo de ce PC)."""
    import getpass
    if adresse in ("local", "", None):
        _sauver({})
        print("Ce PC utilise de nouveau son propre Néo.")
        return
    adresse = adresse.rstrip("/")
    if not adresse.startswith("https://"):
        print("L'adresse doit commencer par https:// (exemple : https://neo.tail1234.ts.net).")
        return
    mot_de_passe = getpass.getpass(f"Mot de passe de Néo ({adresse}) : ")
    requete = urllib.request.Request(
        adresse + "/connexion", method="POST",
        data=json.dumps({"mot_de_passe": mot_de_passe, "appareil": f"PC {socket.gethostname()} (agent)"}).encode("utf-8"),
        headers={"Content-Type": "application/json", "Origin": adresse})
    try:
        with urllib.request.urlopen(requete, timeout=20) as reponse:
            cookie = reponse.headers.get("Set-Cookie", "")
    except urllib.error.HTTPError as e:
        print("Refusé :", json.loads(e.read() or b"{}").get("erreur", e.code))
        return
    except OSError as e:
        print("Néo en ligne injoignable :", e)
        return
    cle = cookie.split("neo_appareil=", 1)[1].split(";", 1)[0] if "neo_appareil=" in cookie else ""
    if not cle:
        print("Réponse inattendue du serveur (pas de clé).")
        return
    _sauver({"adresse": adresse, "cle": cle})
    print("Ce PC est relié au Néo en ligne. Relance l'appli Néo.")
