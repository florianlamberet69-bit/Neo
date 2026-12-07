"""L'agent développeur : il relit vos échanges vocaux et améliore Néo tout seul.

Chaque jour (ou quand tu cliques « Analyser maintenant »), il rassemble le journal d'écoute et les temps de
réponse, en discute avec Claude, puis :
  - ajuste lui-même quelques réglages de la conversation, toujours dans des limites sûres (silence de fin de
    phrase, délai avant un mot d'attente, longueur des phrases confiées à l'IA rapide...) ;
  - liste les bugs repérés et les corrections de code à faire (à confier à Claude Code : il ne modifie jamais
    le code lui-même).

Fichier data/developpeur.json (privé, jamais envoyé sur Git).
"""
import json
import re
import statistics
import threading
import time
import traceback
from datetime import datetime

from neo import config, evenements, journal_vocal, memoire

FICHIER = config.DOSSIER_DATA / "developpeur.json"
_verrou = threading.Lock()
_en_cours = threading.Event()

# Les réglages qu'il a le droit de toucher : (valeur de départ, minimum, maximum, explication)
PARAMETRES = {
    "silence_bonus": (0.0, -0.3, 0.8, "secondes ajoutées au silence qui termine une phrase qui a l'air finie "
                                      "(plus = Néo te coupe moins, moins = il répond plus vite)"),
    "delai_bouche_trou": (2.5, 1.5, 5.0, "secondes de silence avant que Néo dise un mot d'attente "
                                        "(« Voyons voir… »)"),
    "suite_max": (12.0, 6.0, 25.0, "secondes pendant lesquelles ce que tu dis encore est pris comme la suite "
                                  "de ta phrase (au-delà : ignoré)"),
    "mots_oral_max": (14, 6, 25, "longueur maximale (en mots) d'une phrase de conversation confiée à l'IA "
                                "la plus rapide à l'oral (au-delà : une IA plus forte, mais plus lente)"),
}


def _neuf():
    return {"reglages": {k: v[0] for k, v in PARAMETRES.items()}, "rapports": [], "derniere_analyse": 0}


def _charger():
    d = memoire._lire(FICHIER) if FICHIER.exists() else None
    if not isinstance(d, dict):
        d = _neuf()
    for k, v in _neuf().items():
        d.setdefault(k, v)
    for k, v in PARAMETRES.items():
        d["reglages"].setdefault(k, v[0])
    return d


_etat = _charger()


def _sauver():
    try:
        memoire._ecrire(FICHIER, _etat)
    except Exception:
        traceback.print_exc()


def valeur(cle):
    """La valeur actuelle d'un réglage (celle qu'il a apprise, sinon celle de départ)."""
    depart, mini, maxi, _ = PARAMETRES[cle]
    try:
        return max(mini, min(maxi, type(depart)(_etat["reglages"].get(cle, depart))))
    except (TypeError, ValueError):
        return depart


# ---------------------------------------------------------------- le dossier qu'il étudie ---------------

def _statistiques(lignes):
    types = {}
    for _, texte in lignes:
        cle = re.split(r"[ (:]", texte, maxsplit=1)[0]
        types[cle] = types.get(cle, 0) + 1
    try:
        lat = memoire._lire(config.DOSSIER_DATA / "latences.json") or []
    except Exception:
        lat = []
    lat = [x for x in lat if isinstance(x, dict) and x.get("vocal")][-80:]
    mesures = {}
    for k in ("total", "transcription", "reflexion", "attente"):
        v = [x[k] for x in lat if isinstance(x.get(k), (int, float))]
        if v:
            mesures[k] = {"mediane": round(statistics.median(v), 2), "pire": round(max(v), 2), "n": len(v)}
    return types, mesures


def _dossier():
    lignes = journal_vocal._lignes(4)
    types, mesures = _statistiques(lignes)
    extrait = "\n".join(f"{m:%d/%m %H:%M:%S}  {t}"[:260] for m, t in lignes[-320:])
    if len(extrait) > 30000:
        extrait = extrait[-30000:]
    from neo import apprentissage_voix
    reglages = "\n".join(f"- {k} = {valeur(k)} (entre {p[1]} et {p[2]}) : {p[3]}" for k, p in PARAMETRES.items())
    try:
        import subprocess
        commits = subprocess.run(["git", "log", "--since=7.days", "--pretty=%ad %s", "--date=short"],
                                 cwd=str(config.DOSSIER_DATA.parent), capture_output=True, text=True,
                                 encoding="utf-8", timeout=10).stdout.strip()[:4000] or "aucun"
    except Exception:
        commits = "inconnus"
    precedents = "\n".join(f"- {r['date']} : {'; '.join(r.get('changements') or []) or 'aucun changement'}"
                           for r in _etat["rapports"][-4:]) or "aucun"
    return (f"STATISTIQUES (4 derniers jours) : {json.dumps(types, ensure_ascii=False)}\n"
            f"TEMPS DE RÉPONSE VOCAUX (secondes ; transcription = ta voix → texte, reflexion = 1er mot de l'IA, "
            f"attente = 1er son, total = fin de ta phrase → 1er son) : {json.dumps(mesures, ensure_ascii=False)}\n\n"
            f"CE QUE NÉO SAIT DE LA VOIX DE FLORIAN :\n{apprentissage_voix.decrire()}\n\n"
            f"RÉGLAGES QUE TU PEUX CHANGER :\n{reglages}\n\nTES ANALYSES PRÉCÉDENTES :\n{precedents}\n\n"
            f"CORRECTIONS DÉJÀ FAITES CES 7 DERNIERS JOURS (commits ; ne les redemande pas, vérifie plutôt si le "
            f"journal récent montre qu'elles marchent) :\n{commits}\n\n"
            f"JOURNAL D'ÉCOUTE (le plus récent en bas) :\n{extrait}")


CONSIGNE = (
    "Tu es le développeur de Néo, un assistant vocal en français (micro → Deepgram → Claude → voix ElevenLabs). "
    "Tu étudies le journal d'écoute de ses conversations avec Florian pour rendre les échanges vocaux plus "
    "fluides, plus rapides et plus naturels. Lexique du journal : ENTENDU = phrase de Florian comprise ; "
    "ANTICIPATION/ÉBAUCHE = réponse préparée pendant ses pauses ; GUETTÉ = ce que le micro capte pendant que "
    "Néo réfléchit ou parle (souvent sa propre voix : écho) ; SUITE DE TA PHRASE = Florian n'avait pas fini et "
    "Néo l'avait coupé trop tôt ; IGNORÉ = phrase écartée (et pourquoi) ; COUPÉ = Néo interrompu ; BOUCHE-TROU = "
    "mot d'attente parce que la réponse tardait ; PERDU = phrase non transcrite ; DEEPGRAM/ELEVENLABS "
    "indisponible = panne réseau.\n"
    "Cherche les vrais problèmes (Florian coupé, phrases perdues ou ignorées à tort, réponses lentes, mots "
    "d'attente trop fréquents, écho pris pour Florian, autres voix de la maison...), avec des exemples précis. "
    "Ajuste les réglages seulement si le journal le justifie clairement, par petites touches (jamais hors des "
    "limites). Propose aussi des corrections de code concrètes (fichier ou mécanisme concerné, ce qu'il faut "
    "changer) que Florian confiera à Claude Code.\n"
    "Réponds UNIQUEMENT avec un objet JSON : {\"diagnostic\": [\"constat précis avec exemple\", ...], "
    "\"reglages\": {\"nom\": nouvelle_valeur, ...} (seulement ceux à changer), \"raisons\": {\"nom\": \"pourquoi\"}, "
    "\"suggestions\": [\"correction de code proposée\", ...], \"resume\": \"une phrase pour Florian\"}")


def _lire_json(texte):
    m = re.search(r"\{.*\}", texte or "", re.S)
    if not m:
        raise ValueError("réponse sans JSON")
    return json.loads(m.group(0))


def analyser():
    """Une analyse complète. Renvoie le rapport (et l'applique). Lève une exception si l'IA ne répond pas."""
    if _en_cours.is_set():
        return None
    _en_cours.set()
    evenements.emettre("developpeur", etat="analyse")
    try:
        from neo.trading import neo_trader
        reponse = neo_trader._appeler(config.MODELE, CONSIGNE, _dossier(), jetons=8000, effort="medium")
        d = _lire_json(reponse)
        changements = []
        with _verrou:
            for cle, nouveau in (d.get("reglages") or {}).items():
                if cle not in PARAMETRES:
                    continue
                depart, mini, maxi, _ = PARAMETRES[cle]
                try:
                    nouveau = max(mini, min(maxi, type(depart)(nouveau)))
                except (TypeError, ValueError):
                    continue
                ancien = valeur(cle)
                if nouveau != ancien:
                    _etat["reglages"][cle] = nouveau
                    raison = (d.get("raisons") or {}).get(cle, "")
                    changements.append(f"{cle} : {ancien} → {nouveau}" + (f" ({raison})" if raison else ""))
            rapport = {"date": datetime.now().strftime("%d/%m/%Y %H:%M"),
                       "resume": str(d.get("resume") or "")[:500],
                       "diagnostic": [str(x)[:600] for x in (d.get("diagnostic") or [])][:12],
                       "suggestions": [str(x)[:800] for x in (d.get("suggestions") or [])][:12],
                       "changements": changements}
            _etat["rapports"] = (_etat["rapports"] + [rapport])[-20:]
            _etat["derniere_analyse"] = time.time()
            _sauver()
        journal_vocal.noter("DÉVELOPPEUR : " + (rapport["resume"] or "analyse faite")
                            + (" ; réglages : " + " ; ".join(changements) if changements else ""))
        return rapport
    finally:
        _en_cours.clear()
        evenements.emettre("developpeur", etat="fini")


def analyser_en_fond():
    if _en_cours.is_set():
        return False

    def tache():
        try:
            analyser()
        except Exception:
            traceback.print_exc()
            evenements.emettre("developpeur", etat="erreur")
    threading.Thread(target=tache, daemon=True, name="developpeur").start()
    return True


def remettre(cle=None):
    """Remet un réglage (ou tous) à sa valeur de départ."""
    with _verrou:
        for k, p in PARAMETRES.items():
            if cle in (None, k):
                _etat["reglages"][k] = p[0]
        _sauver()


def etat():
    return {"en_cours": _en_cours.is_set(), "derniere_analyse": _etat["derniere_analyse"],
            "reglages": [{"cle": k, "valeur": valeur(k), "depart": p[0], "min": p[1], "max": p[2], "explication": p[3]}
                         for k, p in PARAMETRES.items()],
            "rapports": list(reversed(_etat["rapports"]))}


def _boucle():
    time.sleep(600)
    while True:
        try:
            # une fois par jour, s'il y a eu des conversations vocales depuis la dernière analyse
            if time.time() - _etat["derniere_analyse"] > 22 * 3600 and len(journal_vocal._lignes(1)) >= 30:
                analyser()
        except Exception:
            traceback.print_exc()
            with _verrou:
                _etat["derniere_analyse"] = time.time() - 18 * 3600   # on réessaiera dans quelques heures
                _sauver()
        time.sleep(3600)


def demarrer():
    threading.Thread(target=_boucle, daemon=True, name="developpeur-boucle").start()
