"""Les moteurs d'exécution et de test, pilotés par Néo depuis l'extérieur (chacun tourne dans son conteneur Docker).

- Freqtrade (GPL-3.0) : exécute les ordres crypto décidés par Néo (mode dry-run = argent fictif, sur les vrais prix).
  Néo ne contient aucun code de Freqtrade : il lui parle par son API REST (http://127.0.0.1:8080).
- Hummingbot (Apache 2.0) : la tenue de marché (market making). Néo lui confie une poche de capital, via
  l'API Hummingbot (http://127.0.0.1:8000).
- LEAN (QuantConnect, Apache 2.0) : le banc d'essai professionnel (backtests), image Docker quantconnect/lean.
Identifiants dans .env : FREQTRADE_API_USER / FREQTRADE_API_PASS, HUMMINGBOT_API_USER / HUMMINGBOT_API_PASS.
"""
import base64
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request

FREQTRADE = os.environ.get("FREQTRADE_URL", "http://127.0.0.1:8080")
HUMMINGBOT = os.environ.get("HUMMINGBOT_URL", "http://127.0.0.1:8000")
_jeton = {"valeur": None, "date": 0}


class ErreurMoteur(Exception):
    pass


def _requete(url, methode="GET", corps=None, entetes=None, delai=6):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=donnees, method=methode,
                                 headers={"Content-Type": "application/json", **(entetes or {})})
    try:
        with urllib.request.urlopen(req, timeout=delai) as r:
            texte = r.read().decode("utf-8")
            return json.loads(texte) if texte else {}
    except urllib.error.HTTPError as e:
        raise ErreurMoteur(f"{url} : erreur {e.code} {e.read()[:200]!r}")
    except (urllib.error.URLError, OSError) as e:
        raise ErreurMoteur(f"{url} injoignable ({e})")


def _basique(utilisateur, mot_de_passe):
    return {"Authorization": "Basic " + base64.b64encode(f"{utilisateur}:{mot_de_passe}".encode()).decode()}


def docker_present():
    if not shutil.which("docker"):
        return False, "Docker n'est pas installé"
    try:
        r = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=8)
        return (True, f"Docker {r.stdout.strip()}") if r.returncode == 0 else (False, "Docker Desktop n'est pas démarré")
    except (OSError, subprocess.TimeoutExpired):
        return False, "Docker ne répond pas"


# ---------------------------------------------------------------- Freqtrade --------------------------------

def _freqtrade_entetes():
    if not _jeton["valeur"] or time.time() - _jeton["date"] > 600:
        r = _requete(f"{FREQTRADE}/api/v1/token/login", "POST", {}, _basique(
            os.environ.get("FREQTRADE_API_USER", "neo"), os.environ.get("FREQTRADE_API_PASS", "")))
        _jeton.update(valeur=r["access_token"], date=time.time())
    return {"Authorization": f"Bearer {_jeton['valeur']}"}


def freqtrade(chemin, methode="GET", corps=None):
    return _requete(f"{FREQTRADE}/api/v1/{chemin}", methode, corps, _freqtrade_entetes())


def paire(symbole):
    for q in ("USDT", "USDC", "FDUSD", "EUR"):
        if symbole.endswith(q):
            return f"{symbole[:-len(q)]}/{q}"
    return symbole


def freqtrade_ordre(ordre):
    """Transmet un ordre de Néo à Freqtrade (forceenter / forceexit)."""
    if ordre["sens"] == "achat":
        r = freqtrade("forceenter", "POST", {"pair": paire(ordre["symbole"]), "side": "long",
                                              "stakeamount": ordre["montant"], "entry_tag": "neo"})
        return {"trade_id": r.get("trade_id"), "reponse": r}
    ouverts = [t for t in freqtrade("status") if t.get("pair") == paire(ordre["symbole"])]
    if not ouverts:
        raise ErreurMoteur("Freqtrade n'a aucune position ouverte sur cette paire")
    reponses = []
    for t in ouverts:
        valeur = t.get("stake_amount", 0) or 0
        corps = {"tradeid": str(t["trade_id"]), "ordertype": "market"}
        if valeur and ordre["montant"] < valeur * 0.98:
            corps["amount"] = t["amount"] * ordre["montant"] / valeur          # sortie partielle
        reponses.append(freqtrade("forceexit", "POST", corps))
    return {"reponse": reponses}


# ---------------------------------------------------------------- l'état des trois -------------------------

def statut():
    docker, detail_docker = docker_present()
    etats = {"docker": {"ok": docker, "detail": detail_docker}}
    try:
        _requete(f"{FREQTRADE}/api/v1/ping", delai=2)
        try:
            cfg = freqtrade("show_config")
            etats["freqtrade"] = {"ok": True, "detail": f"{'dry-run (argent fictif)' if cfg.get('dry_run') else 'RÉEL'} · "
                                                         f"{cfg.get('exchange', '?')} · {cfg.get('state', '')}",
                                  "dry_run": cfg.get("dry_run", True)}
        except ErreurMoteur as e:
            etats["freqtrade"] = {"ok": False, "detail": f"démarré mais connexion refusée ({e})"}
    except ErreurMoteur:
        etats["freqtrade"] = {"ok": False, "detail": "non démarré"}
    try:
        _requete(f"{HUMMINGBOT}/", delai=2, entetes=_basique(os.environ.get("HUMMINGBOT_API_USER", "admin"),
                                                             os.environ.get("HUMMINGBOT_API_PASS", "admin")))
        etats["hummingbot"] = {"ok": True, "detail": "API joignable"}
    except ErreurMoteur:
        etats["hummingbot"] = {"ok": False, "detail": "non démarré"}
    lean = False
    if docker:
        try:
            lean = subprocess.run(["docker", "image", "inspect", "quantconnect/lean"], capture_output=True,
                                  timeout=8).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            pass
    etats["lean"] = {"ok": lean, "detail": "image prête" if lean else "image non téléchargée"}
    return etats


def actifs():
    """Les moteurs qui peuvent recevoir des ordres maintenant."""
    try:
        _requete(f"{FREQTRADE}/api/v1/ping", delai=2)
        return {"freqtrade"}
    except ErreurMoteur:
        return set()
