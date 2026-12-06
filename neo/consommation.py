"""Le compteur de Néo : tokens utilisés et coût estimé par IA, et l'IA choisie."""
import json
import threading
import urllib.request
from datetime import date

from neo import config, memoire

ADRESSE_TAUX = "https://api.frankfurter.dev/v1/latest?from=USD&to=EUR"   # taux de la Banque centrale européenne
_verrou = threading.Lock()
_taux = {"valeur": None, "jour": None}


def _lire_dict(fichier):
    donnees = memoire._lire(fichier)
    return donnees if isinstance(donnees, dict) else {}


# --- L'IA choisie ---

def modele_actuel():
    modele = _lire_dict(config.FICHIER_REGLAGES).get("modele")
    return modele if modele in config.MODELES else config.MODELE


def choisir_modele(modele):
    if modele not in config.MODELES:
        return False
    with _verrou:
        reglages = _lire_dict(config.FICHIER_REGLAGES)
        reglages["modele"] = modele
        memoire._ecrire(config.FICHIER_REGLAGES, reglages)
    return True


# --- Le compteur ---

def _valeur(objet, nom):
    v = getattr(objet, nom, None)
    return v if isinstance(v, int) else 0


def enregistrer(modele, usage, facteur=1.0):
    """Ajoute la consommation d'une réponse de Claude au compteur du mois.
    facteur : 0,5 pour l'API Batch (moitié prix) — les tokens sont comptés à leur coût réel."""
    if modele not in config.MODELES or usage is None:
        return
    outils = getattr(usage, "server_tool_use", None)
    ajout = {
        "envoyes": _valeur(usage, "input_tokens"),
        "recus": _valeur(usage, "output_tokens"),
        "cache_lu": _valeur(usage, "cache_read_input_tokens"),
        "cache_ecrit": _valeur(usage, "cache_creation_input_tokens"),
        "recherches": _valeur(outils, "web_search_requests"),
    }
    if facteur != 1.0:
        ajout = {cle: (n if cle == "recherches" else round(n * facteur)) for cle, n in ajout.items()}
    mois = date.today().strftime("%Y-%m")
    with _verrou:
        compteur = _lire_dict(config.FICHIER_CONSOMMATION)
        if compteur.get("mois") != mois:             # nouveau mois : on repart de zéro
            compteur = {"mois": mois, "modeles": {}}
        totaux = compteur["modeles"].setdefault(modele, {})
        for cle, n in ajout.items():
            totaux[cle] = totaux.get(cle, 0) + n
        memoire._ecrire(config.FICHIER_CONSOMMATION, compteur)


def _cout_dollars(modele, t):
    envoi, reception, cache = config.MODELES[modele]["prix"]
    return (t.get("envoyes", 0) * envoi + t.get("cache_ecrit", 0) * envoi * 1.25
            + t.get("cache_lu", 0) * cache + t.get("recus", 0) * reception) / 1e6 \
        + t.get("recherches", 0) * config.PRIX_RECHERCHE_WEB


def taux_euro():
    """Combien vaut 1 $ en euros (taux du jour, retenu jusqu'au lendemain)."""
    aujourdhui = date.today()
    if _taux["jour"] != aujourdhui:
        try:
            with urllib.request.urlopen(ADRESSE_TAUX, timeout=5) as reponse:
                valeur = json.load(reponse)["rates"]["EUR"]
            if isinstance(valeur, (int, float)) and 0.3 < valeur < 3:
                _taux.update(valeur=valeur, jour=aujourdhui)
        except (OSError, ValueError, KeyError):
            _taux["jour"] = None                     # on réessaiera plus tard
    return _taux["valeur"] or config.TAUX_EURO_SECOURS


def resume():
    """Ce que l'interface affiche : chaque IA, ses tokens et son coût en euros ce mois-ci."""
    compteur = _lire_dict(config.FICHIER_CONSOMMATION)
    if compteur.get("mois") != date.today().strftime("%Y-%m"):
        compteur = {"modeles": {}}
    taux, actuel = taux_euro(), modele_actuel()
    modeles = []
    for modele, infos in config.MODELES.items():
        t = compteur["modeles"].get(modele, {})
        modeles.append({
            "id": modele, "nom": infos["nom"], "role": infos["role"], "actif": modele == actuel,
            "tokens": sum(t.get(c, 0) for c in ("envoyes", "recus", "cache_lu", "cache_ecrit")),
            "euros": round(_cout_dollars(modele, t) * taux, 4),
        })
    return {"modeles": modeles, "taux": taux}
