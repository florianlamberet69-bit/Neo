"""L'accès à distance : un mot de passe, puis chaque appareil (téléphone, tablette, PC) reçoit sa propre clé.

- Le mot de passe n'est jamais enregistré en clair : seulement son empreinte (scrypt, avec un sel).
- Chaque appareil connecté reçoit une clé secrète gardée dans un cookie. Ici, on ne garde que l'empreinte
  de cette clé : même si quelqu'un lisait data/acces.json, il ne pourrait pas se faire passer pour l'appareil.
- Un appareil peut être déconnecté à tout moment ; changer le mot de passe déconnecte tous les appareils.
- Après plusieurs mauvais mots de passe, les essais sont bloqués un moment (contre ceux qui devinent).
"""
import hashlib
import hmac
import json
import secrets
import threading
import time

from neo import config

FICHIER = config.DOSSIER_DATA / "acces.json"
LONGUEUR_MIN = 10                  # caractères minimum pour le mot de passe
ESSAIS_PAR_ADRESSE = 5             # mauvais mots de passe tolérés par adresse…
ESSAIS_EN_TOUT = 20                # … et toutes adresses confondues…
FENETRE_ESSAIS = 15 * 60           # … sur 15 minutes ; au-delà, on bloque jusqu'à la fin de la fenêtre
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}

_verrou = threading.Lock()
_echecs = []                       # [(heure, adresse)] des mauvais mots de passe récents


class AccesRefuse(Exception):
    """Mot de passe faux, essais bloqués, ou mot de passe pas encore choisi."""


def _charger():
    try:
        donnees = json.loads(FICHIER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        donnees = {}
    donnees.setdefault("mot_de_passe", None)
    donnees.setdefault("appareils", [])
    return donnees


def _sauver(donnees):
    FICHIER.parent.mkdir(parents=True, exist_ok=True)
    provisoire = FICHIER.with_suffix(".tmp")
    provisoire.write_text(json.dumps(donnees, ensure_ascii=False, indent=2), encoding="utf-8")
    provisoire.replace(FICHIER)


def _empreinte_mdp(mot_de_passe, sel):
    return hashlib.scrypt(mot_de_passe.encode("utf-8"), salt=sel, dklen=32, maxmem=64 * 1024 * 1024, **SCRYPT)


def _empreinte_cle(cle):
    return hashlib.sha256(cle.encode("utf-8")).hexdigest()


def mot_de_passe_defini():
    return bool(_charger()["mot_de_passe"])


def _mdp_correct(donnees, mot_de_passe):
    mdp = donnees["mot_de_passe"]
    if not mdp or not isinstance(mot_de_passe, str):
        return False
    attendu = bytes.fromhex(mdp["empreinte"])
    return hmac.compare_digest(_empreinte_mdp(mot_de_passe, bytes.fromhex(mdp["sel"])), attendu)


def definir_mot_de_passe(nouveau, actuel=None, garder=None):
    """Choisit (ou change) le mot de passe. S'il y en avait déjà un, il faut donner l'actuel.
    Tous les appareils sont déconnectés, sauf celui dont l'identifiant est « garder » (celui qui fait le changement)."""
    if not isinstance(nouveau, str) or len(nouveau) < LONGUEUR_MIN:
        raise ValueError(f"Le mot de passe doit faire au moins {LONGUEUR_MIN} caractères.")
    with _verrou:
        donnees = _charger()
        if donnees["mot_de_passe"] and not _mdp_correct(donnees, actuel):
            raise AccesRefuse("Le mot de passe actuel n'est pas le bon.")
        sel = secrets.token_bytes(16)
        donnees["mot_de_passe"] = {"sel": sel.hex(), "empreinte": _empreinte_mdp(nouveau, sel).hex(),
                                   "change_le": time.time()}
        donnees["appareils"] = [a for a in donnees["appareils"] if garder and a["id"] == garder]
        _sauver(donnees)


def _bloque(adresse, maintenant):
    """Renvoie le nombre de secondes d'attente si les essais sont bloqués, sinon 0."""
    _echecs[:] = [(h, a) for h, a in _echecs if maintenant - h < FENETRE_ESSAIS]
    pour_adresse = [h for h, a in _echecs if a == adresse]
    if len(pour_adresse) >= ESSAIS_PAR_ADRESSE:
        return int(FENETRE_ESSAIS - (maintenant - pour_adresse[0])) + 1
    if len(_echecs) >= ESSAIS_EN_TOUT:
        return int(FENETRE_ESSAIS - (maintenant - _echecs[0][0])) + 1
    return 0


def connecter(mot_de_passe, nom_appareil, adresse):
    """Vérifie le mot de passe et crée un appareil. Renvoie (clé secrète à mettre dans le cookie, appareil)."""
    with _verrou:
        maintenant = time.time()
        attente = _bloque(adresse, maintenant)
        if attente:
            raise AccesRefuse(f"Trop d'essais. Réessaie dans {max(1, attente // 60)} min.")
        donnees = _charger()
        if not donnees["mot_de_passe"]:
            raise AccesRefuse("Aucun mot de passe n'est encore choisi. Choisis-le d'abord sur le PC de Néo.")
        if not _mdp_correct(donnees, mot_de_passe):
            _echecs.append((maintenant, adresse))
            restant = ESSAIS_PAR_ADRESSE - sum(1 for _, a in _echecs if a == adresse)
            raise AccesRefuse("Mot de passe incorrect." + (f" Encore {restant} essai(s)." if restant <= 2 else ""))
        cle = secrets.token_urlsafe(32)
        appareil = {"id": secrets.token_hex(6), "nom": (str(nom_appareil or "").strip() or "Appareil")[:60],
                    "empreinte": _empreinte_cle(cle), "cree": maintenant, "vu": maintenant, "adresse": adresse}
        donnees["appareils"].append(appareil)
        _sauver(donnees)
    return cle, _public(appareil)


def appareil_pour(cle, adresse=None):
    """L'appareil à qui appartient cette clé, ou None. Note au passage quand il a été vu (au plus 1 fois/min)."""
    if not isinstance(cle, str) or not cle:
        return None
    empreinte = _empreinte_cle(cle)
    with _verrou:
        donnees = _charger()
        for appareil in donnees["appareils"]:
            if hmac.compare_digest(appareil["empreinte"], empreinte):
                if time.time() - appareil.get("vu", 0) > 60:
                    appareil["vu"] = time.time()
                    if adresse:
                        appareil["adresse"] = adresse
                    _sauver(donnees)
                return _public(appareil)
    return None


def _public(appareil):
    return {k: v for k, v in appareil.items() if k != "empreinte"}


def lister():
    return [_public(a) for a in _charger()["appareils"]]


def revoquer(identifiant):
    """Déconnecte un appareil. Renvoie True s'il existait."""
    with _verrou:
        donnees = _charger()
        avant = len(donnees["appareils"])
        donnees["appareils"] = [a for a in donnees["appareils"] if a["id"] != identifiant]
        _sauver(donnees)
        return len(donnees["appareils"]) < avant


def lancer_console():
    """python main.py acces : choisir le mot de passe et gérer les appareils depuis le PC (ou le serveur)."""
    import getpass
    print("Accès à distance de Néo")
    appareils = lister()
    print(f"Mot de passe : {'choisi' if mot_de_passe_defini() else 'pas encore choisi'}")
    for a in appareils:
        print(f"  [{a['id']}] {a['nom']}  (vu le {time.strftime('%d/%m/%Y %H:%M', time.localtime(a['vu']))})")
    choix = input("\n1 = choisir/changer le mot de passe, 2 = déconnecter un appareil, Entrée = quitter : ").strip()
    if choix == "1":
        nouveau = getpass.getpass("Nouveau mot de passe : ")
        if nouveau != getpass.getpass("Encore une fois : "):
            print("Les deux ne sont pas identiques.")
            return
        if len(nouveau) < LONGUEUR_MIN:
            print(f"Le mot de passe doit faire au moins {LONGUEUR_MIN} caractères.")
            return
        # Ici, on est sur la machine même : on remet le mot de passe à zéro (utile s'il est oublié)
        with _verrou:
            donnees = _charger()
            donnees["mot_de_passe"] = None
            _sauver(donnees)
        try:
            definir_mot_de_passe(nouveau)
            print("Mot de passe enregistré. Tous les appareils devront se reconnecter.")
        except ValueError as e:
            print(e)
    elif choix == "2":
        identifiant = input("Identifiant de l'appareil (entre crochets) : ").strip()
        print("Appareil déconnecté." if revoquer(identifiant) else "Aucun appareil avec cet identifiant.")
