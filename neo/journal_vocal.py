"""Le journal d'écoute : ce que Néo entend et décide, pour comprendre (et corriger) les ratés.

Fichier data/journal_vocal.txt (privé, jamais envoyé sur Git). Il est remis à zéro quand il devient gros.
"""
import re
import threading
from datetime import datetime, timedelta

from neo import config

FICHIER = config.DOSSIER_DATA / "journal_vocal.txt"
TAILLE_MAX = 1_000_000
_verrou = threading.Lock()


_LIGNE = re.compile(r"^(\d\d)/(\d\d) (\d\d):(\d\d):(\d\d)\.\d+  (.*)$")


def _lignes(jours):
    """Les lignes du journal des derniers jours : (moment, texte)."""
    maintenant = datetime.now()
    limite = maintenant - timedelta(days=jours)
    resultat = []
    for fichier in (FICHIER.with_suffix(".ancien.txt"), FICHIER):
        try:
            contenu = fichier.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for ligne in contenu:
            m = _LIGNE.match(ligne)
            if not m:
                continue
            jour, mois, h, mi, se, texte = m.groups()
            try:
                moment = datetime(maintenant.year, int(mois), int(jour), int(h), int(mi), int(se))
            except ValueError:
                continue
            if moment > maintenant + timedelta(days=1):      # fin décembre lue en janvier
                moment = moment.replace(year=maintenant.year - 1)
            if moment >= limite:
                resultat.append((moment, texte))
    return resultat


def compter_ignores(jours=7):
    return sum(1 for _m, t in _lignes(jours) if t.startswith("IGNORÉ"))


def bilan(jours=7):
    """Résumé de l'écoute : ce qui a été compris, ignoré, coupé... pour proposer des améliorations."""
    lignes = _lignes(jours)
    if not lignes:
        return f"Aucune écoute enregistrée ces {jours} derniers jours."
    entendus = sum(1 for _m, t in lignes if t.startswith("ENTENDU"))
    anticipes = sum(1 for _m, t in lignes if t.startswith("ENTENDU (préparé en avance"))
    raisons, ignores = {}, []
    dernier_entendu = ""
    for _m, t in lignes:
        if t.startswith("ENTENDU"):
            dernier_entendu = t.split(") : ", 1)[-1].split("  → ")[0]
        elif t.startswith("IGNORÉ"):
            raison = t.split(":", 1)[-1].strip()
            raisons[raison] = raisons.get(raison, 0) + 1
            if dernier_entendu:
                ignores.append(f"« {dernier_entendu} » ({raison})")
    compte = lambda debut: sum(1 for _m, t in lignes if t.startswith(debut))
    morceaux = [
        f"Écoute des {jours} derniers jours : {entendus} phrases comprises, dont {anticipes} préparées en avance.",
        f"Phrases ignorées : {sum(raisons.values())}" + (" (" + ", ".join(f"{n} × {r}" for r, n in raisons.items()) + ")"
                                                       if raisons else "") + ".",
        f"Coupures par « stop » : {compte('COUPÉ : stop')} ; interruptions « Néo, ... » : {compte('COUPÉ : appel')}.",
        f"Pauses quand tu parlais : {compte('PAUSE')} (dont {compte('FAUSSE ALERTE')} fausses alertes sur ma propre voix).",
        f"Suites de phrase recollées : {compte('SUITE DE TA PHRASE')} ; nom reconnu dans une autre version : {compte('NOM')}.",
    ]
    if ignores:
        morceaux.append("Dernières phrases ignorées : " + " ; ".join(ignores[-10:]))
    return "\n".join(morceaux)


def noter(texte):
    ligne = f"{datetime.now().strftime('%d/%m %H:%M:%S.%f')[:-3]}  {texte}\n"
    with _verrou:
        try:
            FICHIER.parent.mkdir(exist_ok=True)
            if FICHIER.exists() and FICHIER.stat().st_size > TAILLE_MAX:
                ancien = FICHIER.with_suffix(".ancien.txt")
                ancien.unlink(missing_ok=True)
                FICHIER.rename(ancien)
            with open(FICHIER, "a", encoding="utf-8") as f:
                f.write(ligne)
        except OSError:
            pass
