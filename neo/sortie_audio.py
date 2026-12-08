"""Où sort la voix de Néo : l'enceinte choisie (config.SORTIE_AUDIO, ex. « EMBERTON ») si elle est connectée,
sinon la sortie par défaut de Windows.

La bibliothèque audio (PortAudio) ne voit que les appareils présents au démarrage de Néo. Une surveillance
regarde donc toutes les 4 s, directement auprès de Windows, si une sortie apparaît, disparaît ou si la sortie
par défaut change. Dans ce cas, entre deux phrases, elle rafraîchit PortAudio et rouvre le micro et la sortie.
"""
import ctypes
import threading
import time
try:
    from ctypes import wintypes
except (ImportError, ValueError):     # Linux (serveur en ligne) : ce module n'y sert pas, mais doit pouvoir être importé
    import types
    wintypes = types.SimpleNamespace(BOOL=ctypes.c_int, DWORD=ctypes.c_uint32, HANDLE=ctypes.c_void_p, LONG=ctypes.c_int32,
                                     UINT=ctypes.c_uint, WCHAR=ctypes.c_wchar, WORD=ctypes.c_uint16)

try:
    import sounddevice as sd
except OSError:                 # pas de carte son (serveur en ligne sous Linux)
    sd = None

from neo import config

_winmm = ctypes.windll.winmm if hasattr(ctypes, "windll") else None   # Windows seulement
DRVM_MAPPER_PREFERRED_GET = 0x2015
WAVE_MAPPER = 0xFFFFFFFF


class _CapsSortie(ctypes.Structure):
    _fields_ = [("wMid", wintypes.WORD), ("wPid", wintypes.WORD), ("vDriverVersion", wintypes.UINT),
                ("szPname", wintypes.WCHAR * 32), ("dwFormats", wintypes.DWORD), ("wChannels", wintypes.WORD),
                ("wReserved1", wintypes.WORD), ("dwSupport", wintypes.DWORD)]


def sorties_windows():
    """Les noms des sorties audio que Windows voit en ce moment (lu en direct, sans PortAudio)."""
    noms = []
    for i in range(_winmm.waveOutGetNumDevs()):
        caps = _CapsSortie()
        if _winmm.waveOutGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            noms.append(caps.szPname)
    return noms


def sortie_par_defaut_windows():
    """Le numéro (dans sorties_windows) de la sortie par défaut de Windows, ou None."""
    ident, drapeaux = wintypes.DWORD(), wintypes.DWORD()
    r = _winmm.waveOutMessage(WAVE_MAPPER, DRVM_MAPPER_PREFERRED_GET, ctypes.byref(ident), ctypes.byref(drapeaux))
    return ident.value if r == 0 else None


def preferee():
    return (getattr(config, "SORTIE_AUDIO", None) or "").strip()


def appareil():
    """L'appareil PortAudio pour la voix : l'enceinte choisie si elle est là (via MME, qui accepte toutes les
    fréquences), sinon None = la sortie par défaut."""
    nom = preferee().lower()
    if not nom:
        return None
    try:
        apis = sd.query_hostapis()
        for i, d in enumerate(sd.query_devices()):
            if d["max_output_channels"] > 0 and nom in d["name"].lower() and apis[d["hostapi"]]["name"] == "MME":
                return i
    except Exception:
        pass
    return None


def decrire():
    sorties = sorties_windows()
    defaut = sortie_par_defaut_windows()
    actuel = appareil()
    try:
        nom_actuel = sd.query_devices(actuel)["name"] if actuel is not None else "sortie par défaut de Windows"
    except Exception:
        nom_actuel = "?"
    return {"preferee": preferee() or None, "utilisee": nom_actuel, "sorties": sorties,
            "defaut_windows": sorties[defaut] if defaut is not None and defaut < len(sorties) else None}


def rafraichir():
    """Recharge la liste des appareils de PortAudio, en fermant puis rouvrant le micro et la sortie de la voix."""
    from neo import oreille, voix
    with voix._sortie_verrou:
        if voix._sortie is not None:
            try:
                voix._sortie.close()
            except Exception:
                pass
            voix._sortie = None
        micro = oreille._flux._micro is not None
        if micro:
            try:
                oreille._flux.arreter()
            except Exception:
                pass
        sd._terminate()
        sd._initialize()
        if micro:
            try:
                oreille._flux.demarrer()
            except Exception as e:
                print("   (micro impossible à rouvrir après le changement de sortie :", e, ")")
    voix.prechauffer()


def _signature():
    return tuple(sorties_windows()), sortie_par_defaut_windows()


def _surveiller():
    from neo import voix
    derniere = _signature()
    while True:
        time.sleep(4)
        try:
            actuelle = _signature()
            if actuelle == derniere or voix.parle():
                continue                      # rien de neuf, ou Néo parle : on attend la fin de la phrase
            avant = set(derniere[0])
            derniere = actuelle
            rafraichir()
            nouvelles = [n for n in actuelle[0] if n not in avant]
            print(f"🔊 Sorties audio modifiées{(' : ' + ', '.join(nouvelles) + ' connecté') if nouvelles else ''}. "
                  f"Voix de Néo sur : {decrire()['utilisee']}")
        except Exception as e:
            print("   (surveillance des sorties audio :", e, ")")


def demarrer_surveillance():
    threading.Thread(target=_surveiller, daemon=True, name="sortie-audio").start()
