"""Néo apprend ta voix et ta façon de parler — et s'améliore tout seul.

1. L'empreinte de ta voix : la hauteur habituelle (en Hz), apprise chaque fois que tu dis « Néo ». En conversation,
   sans son nom, une voix nettement plus aiguë ou plus grave (un enfant, la télé) n'est pas prise pour la tienne.
2. Ton rythme : la longueur de tes pauses au milieu d'une phrase. Néo attend juste ce qu'il faut à la fin de tes
   phrases : moins si tu parles d'un trait, jamais moins que tes hésitations habituelles.
3. Ton vocabulaire et ton accent : une fois par jour, une IA relit ce que Néo a entendu, repère les mots mal
   transcrits (« anglais néotrading » → « onglet Néo Trading ») et les mots qui te sont propres. Les corrections
   vont dans le vocabulaire appris, les mots dans les mots-clés donnés à Deepgram.
"""
import audioop
import collections
import json
import re
import statistics
import threading
import time
import traceback

from neo import config, journal_vocal, memoire, vocabulaire

FICHIER = config.DOSSIER_DATA / "apprentissage_voix.json"
_verrou = threading.Lock()


def _neuf():
    return {"hauteurs": [], "pauses": [], "reprises": [], "lexique": [], "derniere_analyse": 0,
            "analyses": [], "ignorees_autre_voix": 0, "coupes": []}


def _charger():
    d = memoire._lire(FICHIER) if FICHIER.exists() else None
    if not isinstance(d, dict):
        d = _neuf()
    for k, v in _neuf().items():
        d.setdefault(k, v)
    return d


_etat = _charger()


def _sauver():
    try:
        memoire._ecrire(FICHIER, _etat)
    except Exception:
        pass


# ---------------------------------------------------------------- 1. l'empreinte de ta voix -------------

def hauteur(donnees, taux=16000):
    """La hauteur médiane de la voix d'une phrase (Hz), ou None (trop court, pas assez de voix).
    Autocorrélation calculée par audioop (en C) : quelques dizaines de millisecondes par phrase."""
    if not donnees or len(donnees) < taux * 2 * 0.3:
        return None
    try:
        d8, _ = audioop.ratecv(donnees, 2, 1, taux, 8000, None)
    except audioop.error:
        return None
    trame, pas, fenetre = 256, 128, 150              # 32 ms, toutes les 16 ms ; comparaison sur 150 échantillons
    trames = [d8[i * 2:(i + trame) * 2] for i in range(0, len(d8) // 2 - trame, pas)]
    if not trames:
        return None
    niveaux = [audioop.rms(t, 2) for t in trames]
    haut = sorted(niveaux)[int(len(niveaux) * 0.9)]
    voisees = [t for t, n in zip(trames, niveaux) if n >= max(250, haut * 0.35)][:90]
    f0 = []
    for t in voisees:
        a = t[:fenetre * 2]
        ra = audioop.rms(a, 2)
        if not ra:
            continue
        scores = {}
        for lag in range(20, 101):                   # 400 Hz … 80 Hz
            b = t[lag * 2:(lag + fenetre) * 2]
            rb = audioop.rms(b, 2)
            if rb:
                scores[lag] = audioop.findfactor(a, b) * rb / ra
        if not scores:
            continue
        meilleur = max(scores.values())
        if meilleur < 0.6:
            continue
        lag = min(l for l, s in scores.items() if s >= meilleur * 0.92)   # évite de prendre l'octave du dessous
        f0.append(8000 / lag)
    return round(statistics.median(f0), 1) if len(f0) >= 5 else None


def apprendre_hauteur(f0):
    """Une phrase sûrement de toi (tu as dit « Néo ») : on retient la hauteur de ta voix."""
    if not f0:
        return
    with _verrou:
        _etat["hauteurs"] = (_etat["hauteurs"] + [f0])[-60:]
        _sauver()


def hauteur_reference():
    h = _etat["hauteurs"]
    return statistics.median(h) if len(h) >= 6 else None


def autre_voix(f0, indulgent=False):
    """True si cette voix est clairement plus aiguë ou plus grave que la tienne d'habitude."""
    ref = hauteur_reference()
    if not getattr(config, "EMPREINTE_VOIX", True) or not f0:
        return False
    if not ref:                           # empreinte pas encore faite : seules les voix très aiguës sont écartées
        return f0 > (280 if indulgent else 250)
    rapport = f0 / ref
    haut, bas = (1.75, 0.5) if indulgent else (1.5, 0.6)
    return rapport > haut or rapport < bas


def noter_autre_voix():
    with _verrou:
        _etat["ignorees_autre_voix"] += 1
        _sauver()


# ---------------------------------------------------------------- 2. ton rythme ---------------------------

def noter_pause(secondes, apres_fin_apparente=False):
    """Une pause au milieu de ta phrase (tu as repris la parole ensuite). apres_fin_apparente : la phrase
    semblait finie (ponctuée) et tu as quand même continué — c'est la pause à ne jamais couper."""
    if secondes < 0.25:
        return
    with _verrou:
        _etat["pauses"] = (_etat["pauses"] + [round(secondes, 2)])[-300:]
        if apres_fin_apparente:
            _etat["reprises"] = (_etat["reprises"] + [round(secondes, 2)])[-30:]
        if len(_etat["pauses"]) % 10 == 0:
            _sauver()


def noter_coupe():
    """Néo t'a coupé : tu continuais ta phrase alors qu'il commençait à répondre. Chaque coupe de la semaine
    allonge un peu le silence qu'il attend (+0,1 s, jusqu'à +0,6 s) ; elles s'oublient au bout de 7 jours."""
    with _verrou:
        _etat["coupes"] = (_etat.get("coupes", []) + [time.time()])[-50:]
        _sauver()


def _bonus_coupes():
    return min(0.6, 0.1 * sum(1 for t in _etat.get("coupes", []) if time.time() - t < 7 * 86400))


def silence_fin_rapide():
    """Le silence qui termine une phrase qui a l'air finie, adapté à ton rythme (entre 0,9 et 2 s) : tes pauses
    habituelles, les fois où il t'a coupé, et l'ajustement de l'agent développeur."""
    from neo import developpeur
    defaut = config.SILENCE_FIN_RAPIDE
    p = sorted(_etat["pauses"])
    base = defaut
    if getattr(config, "RYTHME_ADAPTATIF", True) and len(p) >= 60:
        p95 = p[int(len(p) * 0.95) - 1]
        reprises = _etat["reprises"][-20:]
        voulu = max(p95 + 0.3, (max(reprises) + 0.25) if reprises else 0)
        base = min(defaut, max(0.9, voulu))
    return round(min(2.0, max(0.9, base + _bonus_coupes() + developpeur.valeur("silence_bonus"))), 2)


# ---------------------------------------------------------------- 3. vocabulaire et accent --------------

def lexique():
    return list(_etat["lexique"])


def _entendu_recent(depuis):
    """Les phrases entendues depuis la date donnée (lues dans le journal vocal)."""
    try:
        lignes = journal_vocal.FICHIER.read_text(encoding="utf-8").splitlines()
    except (OSError, AttributeError):
        return []
    annee = time.localtime().tm_year
    phrases = []
    for l in lignes:
        m = re.match(r"(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d)\.\d+\s+ENTENDU \([^)]*\) : (.+)$", l)
        if not m:
            continue
        j, mo, h, mi, s, texte = m.groups()
        try:
            t = time.mktime((annee, int(mo), int(j), int(h), int(mi), int(s), 0, 0, -1))
        except (OverflowError, ValueError):
            continue
        if t > depuis:
            phrases.append(texte.strip())
    return phrases


def _contexte_noms():
    noms = set()
    try:
        from neo import fiches
        noms |= {c.get("nom", "") for c in fiches.charger("travail", "contacts")}
    except Exception:
        pass
    try:
        from neo.trading import extras
        noms |= set(extras.NOMS.values())
    except Exception:
        pass
    noms |= {c["voulu"] for c in vocabulaire.charger()}
    return sorted(n for n in noms if n)[:120]


CONSIGNE = (
    "Tu améliores la reconnaissance vocale de Néo, l'assistant de Florian (francophone). Tu reçois les phrases "
    "que Néo a ENTENDUES ces derniers temps (transcription automatique, parfois déformée par l'accent, la vitesse "
    "ou le bruit). Repère : (1) les DÉFORMATIONS sûres — un mot ou groupe de mots mal transcrit dont tu es "
    "certain du vrai sens grâce au contexte (ex. « anglais néotrading » → « onglet Néo Trading », « en jeu » → "
    "« Ange » si c'est clairement un prénom) ; (2) les MOTS PROPRES à Florian qu'il emploie et qu'il faut bien "
    "reconnaître (prénoms, noms de projets, marques, jargon) — écrits correctement. N'invente rien : en cas de "
    "doute, ne propose pas. Pas de mots courants. JAMAIS de correction dont « entendu » est un mot courant du "
    "français pris seul (« orange », « en jeu », « léon »…) : la correction serait appliquée partout, même quand "
    "Florian dit vraiment ce mot — préfère alors un groupe de 2-3 mots qui n'a de sens que déformé. "
    "Réponds UNIQUEMENT en JSON : "
    '{"corrections": [{"entendu": "...", "voulu": "...", "pourquoi": "..."}], "mots": ["..."], '
    '"remarque": "une phrase sur la façon de parler de Florian ou les erreurs fréquentes"}')


def analyser(force=False):
    """L'analyse quotidienne : corrections et mots appris tout seuls. Renvoie un résumé, ou None."""
    depuis = _etat["derniere_analyse"] or time.time() - 3 * 86400
    phrases = _entendu_recent(depuis)
    if len(phrases) < (1 if force else 10):
        return None
    from neo.trading import neo_trader                 # (l'appel à Claude, avec le suivi de consommation)
    deja = [f"{c['entendu']} → {c['voulu']}" for c in vocabulaire.charger()]
    message = ("Phrases entendues (dans l'ordre) :\n" + "\n".join(f"- {p}" for p in phrases[-200:]) +
               "\n\nCorrections déjà connues : " + (", ".join(deja) or "aucune") +
               "\nMots-clés déjà connus : " + (", ".join(_etat["lexique"]) or "aucun") +
               "\nNoms que Florian utilise (fiches, projets, actifs suivis) : " + ", ".join(_contexte_noms()))
    texte = neo_trader._appeler(config.MODELE_RAPIDE, CONSIGNE, message, jetons=1500, effort="low")
    m = re.search(r"\{.*\}", texte, re.S)
    if not m:
        raise ValueError("réponse sans JSON")
    d = json.loads(m.group(0))
    corrections = []
    for c in d.get("corrections") or []:
        entendu, voulu = str(c.get("entendu", "")).strip(), str(c.get("voulu", "")).strip()
        if 2 <= len(entendu) <= 60 and voulu and len(voulu) <= 60 and vocabulaire.ajouter(entendu, voulu):
            corrections.append(f"« {entendu} » → « {voulu} »")
    nouveaux = []
    with _verrou:
        for mot in d.get("mots") or []:
            mot = str(mot).strip()
            if (2 <= len(mot) <= 40 and mot.lower() not in {x.lower() for x in _etat["lexique"]}
                    and mot.lower() not in ("néo", "neo")):
                _etat["lexique"].append(mot)
                nouveaux.append(mot)
        _etat["lexique"] = _etat["lexique"][-40:]
        _etat["derniere_analyse"] = time.time()
        resume = {"date": time.time(), "phrases": len(phrases), "corrections": corrections, "mots": nouveaux,
                  "remarque": str(d.get("remarque", ""))[:400]}
        _etat["analyses"] = (_etat["analyses"] + [resume])[-30:]
        _sauver()
    journal_vocal.noter(f"APPRENTISSAGE : {len(phrases)} phrases relues ; corrections : {', '.join(corrections) or 'aucune'} ; "
                        f"nouveaux mots-clés : {', '.join(nouveaux) or 'aucun'}")
    return resume


def _boucle():
    time.sleep(120)
    while True:
        try:
            if time.time() - _etat["derniere_analyse"] > 20 * 3600:
                analyser()
        except Exception:
            traceback.print_exc()
            with _verrou:                              # on réessaiera dans quelques heures
                _etat["derniere_analyse"] = time.time() - 16 * 3600
                _sauver()
        time.sleep(3600)


def demarrer():
    threading.Thread(target=_boucle, daemon=True, name="apprentissage-voix").start()


def decrire():
    """Ce que Néo sait de ta voix (pour l'outil bilan_ecoute)."""
    ref = hauteur_reference()
    p = _etat["pauses"]
    derniere = _etat["analyses"][-1] if _etat["analyses"] else None
    lignes = [
        f"Empreinte de ta voix : {'hauteur habituelle ' + str(round(ref)) + ' Hz (' + str(len(_etat['hauteurs'])) + ' exemples)' if ref else 'pas encore assez d’exemples (dis « Néo » quelques fois)'} ;"
        f" {_etat['ignorees_autre_voix']} phrase(s) d'une autre voix ignorée(s).",
        f"Ton rythme : {len(p)} pauses mesurées ; fin de phrase attendue après {silence_fin_rapide()} s de silence "
        f"(réglage de base {config.SILENCE_FIN_RAPIDE} s).",
        f"Mots-clés appris tout seuls : {', '.join(_etat['lexique']) or 'aucun encore'}.",
    ]
    if derniere:
        lignes.append(f"Dernier apprentissage ({time.strftime('%d/%m %H:%M', time.localtime(derniere['date']))}) : "
                      f"corrections {', '.join(derniere['corrections']) or 'aucune'} ; {derniere['remarque']}")
    return "\n".join(lignes)
