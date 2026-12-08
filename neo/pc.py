"""La télécommande du PC : Néo ne peut faire QUE les actions de cette liste fermée."""
import ctypes
import os
import shutil
import subprocess
import time
try:
    from ctypes import wintypes
except (ImportError, ValueError):     # Linux (serveur en ligne) : ce module n'y sert pas, mais doit pouvoir être importé
    import types
    wintypes = types.SimpleNamespace(BOOL=ctypes.c_int, DWORD=ctypes.c_uint32, HANDLE=ctypes.c_void_p, LONG=ctypes.c_int32,
                                     UINT=ctypes.c_uint, WCHAR=ctypes.c_wchar, WORD=ctypes.c_uint16)

# Ce que Néo peut ouvrir (tu peux en ajouter : "nom affiché": "programme ou adresse")
OUVRABLES = {
    "bloc-notes": "notepad.exe",
    "calculatrice": "calc.exe",
    "explorateur": "explorer.exe",
    "paramètres": "ms-settings:",
    "spotify": "spotify:",
    "youtube": "https://www.youtube.com",
    "youtube musique": "https://music.youtube.com",
    "netflix": "https://www.netflix.com",
    "disney+": "https://www.disneyplus.com",
    "prime video": "https://www.primevideo.com",
    "google": "https://www.google.fr",
    "gmail": "https://mail.google.com",
    "météo-france": "https://meteofrance.com",
    "météo agricole": "https://www.lameteoagricole.net",
}

# Les touches spéciales du clavier (codes Windows) : Néo "appuie" dessus pour toi
TOUCHES = {
    "volume_plus": 0xAF, "volume_moins": 0xAE, "muet": 0xAD,
    "lecture_pause": 0xB3, "suivant": 0xB0, "precedent": 0xB1,
}
ACTIONS = ("ouvrir", *TOUCHES, "infos", "verrouiller", "veille", "eteindre", "redemarrer", "annuler_extinction")
SENSIBLES = {"veille": "mettre le PC en veille", "eteindre": "éteindre le PC", "redemarrer": "redémarrer le PC"}
DELAI_CONFIRMATION = 120        # secondes pour répondre « oui »
DELAI_EXTINCTION = 60           # Windows attend 60 s avant d'éteindre : on peut encore annuler

_tour = 0                       # numéro du message de Florian en cours
_en_attente = None              # (action, numéro du message, moment) d'une action sensible demandée


def nouveau_tour():
    """Appelé à chaque nouveau message de Florian."""
    global _tour
    _tour += 1


def _commande(arguments):
    """Lance une commande Windows précise (jamais une commande inventée par Néo)."""
    subprocess.run(arguments, check=False, capture_output=True)


def _touche(code, fois=1):
    for _ in range(fois):
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)        # appui
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)        # relâchement
        time.sleep(0.02)


class _Batterie(ctypes.Structure):
    _fields_ = [("secteur", ctypes.c_ubyte), ("etat", ctypes.c_ubyte), ("pourcentage", ctypes.c_ubyte),
                ("economie", ctypes.c_ubyte), ("restant", wintypes.DWORD), ("total", wintypes.DWORD)]


class _Memoire(ctypes.Structure):
    _fields_ = [("taille", wintypes.DWORD), ("charge", wintypes.DWORD),
                *((nom, ctypes.c_ulonglong) for nom in ("total", "libre", "f1", "f2", "f3", "f4", "f5"))]


class _Luid(ctypes.Structure):
    _fields_ = [("bas", wintypes.DWORD), ("haut", wintypes.LONG)]


class _Droit(ctypes.Structure):
    _fields_ = [("nombre", wintypes.DWORD), ("luid", _Luid), ("attributs", wintypes.DWORD)]


def _autoriser_arret():
    """Allume le droit « Arrêter le système » pour Néo seulement (exigé par Windows pour la veille).
    Renvoie 0 si c'est bon, sinon le code d'erreur de Windows."""
    advapi, kernel = ctypes.WinDLL("advapi32", use_last_error=True), ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    advapi.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    advapi.AdjustTokenPrivileges.argtypes = (wintypes.HANDLE, wintypes.BOOL, ctypes.c_void_p,
                                             wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    jeton = wintypes.HANDLE()
    if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), 0x0020 | 0x0008, ctypes.byref(jeton)):
        return ctypes.get_last_error()                 # 0x20 = modifier les droits, 0x8 = les lire
    try:
        droit = _Droit(nombre=1, attributs=0x2)        # 0x2 = « allumé »
        if not advapi.LookupPrivilegeValueW(None, "SeShutdownPrivilege", ctypes.byref(droit.luid)):
            return ctypes.get_last_error()
        advapi.AdjustTokenPrivileges(jeton, False, ctypes.byref(droit), 0, None, None)
        return ctypes.get_last_error()                 # 0 = réussi, 1300 = droit absent du compte
    finally:
        kernel.CloseHandle(jeton)


def infos():
    """Batterie, disque C: et mémoire vive : on lit seulement, on ne change rien."""
    lignes = []
    b = _Batterie()
    if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(b)):
        if b.etat == 128 or b.pourcentage == 255:
            lignes.append("Batterie : aucune (PC fixe, toujours sur secteur).")
        else:
            lignes.append(f"Batterie : {b.pourcentage} %, " + ("branchée sur secteur." if b.secteur == 1 else "sur batterie."))
    disque = shutil.disk_usage("C:\\")
    lignes.append(f"Disque C: : {disque.free / 1e9:.0f} Go libres sur {disque.total / 1e9:.0f} Go.")
    m = _Memoire(taille=ctypes.sizeof(_Memoire))
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
        libre, total = (f"{x / 1e9:.1f}".replace(".", ",") for x in (m.libre, m.total))
        lignes.append(f"Mémoire vive : {m.charge} % utilisée ({libre} Go libres sur {total} Go).")
    return "\n".join(lignes)


def _action_sensible(action, confirme):
    """Veille / extinction : il faut que Florian ait dit « oui » APRÈS la question de Néo."""
    global _en_attente
    if confirme and _en_attente and _en_attente[0] == action:
        _action, tour, moment = _en_attente
        if tour < _tour and time.monotonic() - moment <= DELAI_CONFIRMATION:
            _en_attente = None
            if action == "veille":
                erreur = _autoriser_arret()
                if erreur:
                    return None, f"Windows refuse le droit de mise en veille (erreur {erreur})."
                powrprof = ctypes.WinDLL("powrprof", use_last_error=True)
                if not powrprof.SetSuspendState(False, False, False):   # veille, pas veille prolongée
                    return None, f"La mise en veille a échoué (erreur Windows {ctypes.get_last_error()})."
                return "PC mis en veille.", None
            option = "/s" if action == "eteindre" else "/r"
            _commande(["shutdown", option, "/t", str(DELAI_EXTINCTION)])
            verbe = "s'éteint" if action == "eteindre" else "redémarre"
            return f"Le PC {verbe} dans {DELAI_EXTINCTION} secondes (dis « annule » pour l'arrêter).", None
        if tour == _tour:
            return None, "Attends la réponse de Florian avant de confirmer."
    _en_attente = (action, _tour, time.monotonic())
    return None, f"Confirmation requise : demande à Florian s'il veut vraiment {SENSIBLES[action]}, " \
                 "puis rappelle l'outil avec confirme=true s'il dit oui."


def executer(action, cible=None, crans=None, confirme=False):
    """Fait l'action demandée. Renvoie (compte rendu, erreur)."""
    global _en_attente
    if action not in ACTIONS:
        return None, f"Action inconnue : {action}."

    if action == "ouvrir":
        if cible not in OUVRABLES:
            return None, f"Je ne sais pas ouvrir « {cible} ». Possible : {', '.join(OUVRABLES)}."
        try:
            os.startfile(OUVRABLES[cible])
        except OSError:
            return None, f"Impossible d'ouvrir {cible} (pas installé ?)."
        return f"{cible} ouvert.", None

    if action in TOUCHES:
        fois = 1
        if action in ("volume_plus", "volume_moins"):
            fois = min(max(crans, 1), 25) if isinstance(crans, int) and not isinstance(crans, bool) else 5
        _touche(TOUCHES[action], fois)
        textes = {"volume_plus": f"Volume +{2 * fois} %.", "volume_moins": f"Volume -{2 * fois} %.",
                  "muet": "Son coupé ou remis.", "lecture_pause": "Lecture / pause.",
                  "suivant": "Morceau suivant.", "precedent": "Morceau précédent."}
        return textes[action], None

    if action == "infos":
        return infos(), None

    if action == "verrouiller":
        ctypes.windll.user32.LockWorkStation()
        return "Session verrouillée.", None

    if action == "annuler_extinction":
        _en_attente = None
        _commande(["shutdown", "/a"])
        return "Extinction ou redémarrage annulé.", None

    return _action_sensible(action, confirme)
