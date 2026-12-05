"""Les fichiers du PC : Néo peut chercher, lister, lire et ouvrir les documents de Florian.

Sécurité :
- seulement dans les dossiers autorisés (config.DOSSIERS_FICHIERS, ton dossier personnel par défaut) ;
- jamais les dossiers cachés ou sensibles (AppData, .ssh, fichiers .env, mots de passe...) ;
- Néo ne modifie, ne déplace et ne supprime rien : il lit et il ouvre, c'est tout ;
- il n'ouvre jamais un programme ou un script (.exe, .bat, .ps1...) : seulement des documents et des dossiers.
"""
import os
import re
import subprocess
import time
import unicodedata
import winreg
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

from neo import config

ACTIONS = ("chercher", "lister", "lire", "ouvrir", "montrer")

# Dossiers et fichiers que Néo ne regarde jamais (comparés en minuscules)
DOSSIERS_INTERDITS = {"appdata", "application data", "local settings", "cookies", "recent", "sendto",
                      "menu démarrer", "voisinage d'impression", "voisinage réseau", "modèles", "$recycle.bin",
                      ".ssh", ".gnupg", ".aws", ".azure", ".docker", ".kube", ".git", ".venv", "venv",
                      "node_modules", "__pycache__", "personal vault"}
FICHIERS_INTERDITS = re.compile(
    r"^(\.env.*|ntuser.*|desktop\.ini|thumbs\.db|.*\.(pem|key|kdbx|pfx|p12|ppk)"
    r"|.*(cl[ée]s?[ _-]?api|api[ _-]?key|mot[s]?[ _-]?de[ _-]?passe|mdp|password|passwd|secret|token|identifiants?"
    r"|credentials?|codes?[ _-]?(pin|secret|acc[èe]s)).*)$",
    re.IGNORECASE)
# Ce que Néo n'ouvre jamais : tout ce qui lance un programme
EXTENSIONS_INTERDITES = {".exe", ".bat", ".cmd", ".com", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
                         ".wsh", ".msi", ".msp", ".scr", ".pif", ".reg", ".lnk", ".url", ".hta", ".cpl", ".jar",
                         ".py", ".pyw", ".appref-ms", ".application", ".msc", ".sys", ".dll", ".inf", ".scf"}
EXTENSIONS_TEXTE = {".txt", ".md", ".csv", ".json", ".log", ".xml", ".html", ".htm", ".ini", ".yaml", ".yml",
                    ".rtf", ".tsv", ".srt"}

LECTURE_MAX = 30000          # caractères renvoyés à la fois (on peut demander la suite avec « debut »)
RESULTATS_MAX = 30           # résultats d'une recherche
DUREE_RECHERCHE_MAX = 8      # secondes de recherche au maximum
ELEMENTS_LISTE_MAX = 200     # éléments affichés pour un dossier

# Noms usuels → dossiers Windows (lus dans le registre : ils peuvent être dans OneDrive)
_NOMS_REGISTRE = {
    "bureau": "Desktop", "documents": "Personal", "mes documents": "Personal",
    "images": "My Pictures", "photos": "My Pictures", "musique": "My Music", "vidéos": "My Video",
    "videos": "My Video", "téléchargements": "{374DE290-123F-4565-9164-39C4925E467B}",
    "telechargements": "{374DE290-123F-4565-9164-39C4925E467B}",
}


def _sans_accents(texte):
    texte = unicodedata.normalize("NFD", texte.lower())
    return "".join(c for c in texte if unicodedata.category(c) != "Mn")


def _racines():
    """Les dossiers autorisés, sous forme de chemins complets."""
    racines = []
    for dossier in config.DOSSIERS_FICHIERS:
        try:
            racines.append(Path(os.path.expandvars(os.path.expanduser(str(dossier)))).resolve())
        except OSError:
            pass
    return racines


_DATA_NEO = config.DOSSIER_DATA.resolve()


def _dossier_connu(nom):
    """« bureau », « documents », « téléchargements »... → le vrai dossier (ou None)."""
    cle = _NOMS_REGISTRE.get(nom.lower().strip())
    if cle is None:
        return {"onedrive": Path.home() / "OneDrive", "dossier personnel": Path.home(),
                "accueil": Path.home()}.get(nom.lower().strip())
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, cle)[0]))
    except OSError:
        return None


def _interdit(chemin):
    """True si le chemin passe par un dossier sensible, caché, ou si c'est un fichier secret."""
    for partie in chemin.parts[1:]:
        if partie.lower() in DOSSIERS_INTERDITS or (partie.startswith(".") and partie != "."):
            return True
    if chemin.is_relative_to(_DATA_NEO):     # la mémoire de Néo a déjà ses propres outils
        return True
    return bool(FICHIERS_INTERDITS.match(chemin.name))


def _verifier(chemin_demande):
    """Transforme ce que Néo demande en chemin sûr. Renvoie (chemin, erreur)."""
    if not isinstance(chemin_demande, str) or not chemin_demande.strip():
        return None, "Il manque le chemin (ou utilise « chercher » pour trouver le fichier)."
    texte = chemin_demande.strip().strip('"')
    chemin = _dossier_connu(texte) or Path(os.path.expandvars(os.path.expanduser(texte)))
    if not chemin.is_absolute():
        return None, "Donne le chemin complet, tel que renvoyé par « chercher » ou « lister »."
    try:
        chemin = chemin.resolve()        # suit les raccourcis de dossiers : on vérifie la vraie destination
    except OSError:
        return None, f"Chemin invalide : {texte}"
    if not any(chemin == r or chemin.is_relative_to(r) for r in _racines()):
        autorises = ", ".join(str(r) for r in _racines())
        return None, f"Ce dossier n'est pas autorisé. Dossiers autorisés : {autorises}."
    if _interdit(chemin):
        return None, "Ce fichier ou dossier est privé (système, mots de passe, clés) : je n'y touche pas."
    if not chemin.exists():
        return None, f"Introuvable : {chemin}"
    return chemin, None


def _taille(octets):
    for unite in ("o", "Ko", "Mo", "Go"):
        if octets < 1024 or unite == "Go":
            return f"{octets:.0f} {unite}" if unite == "o" else f"{octets:.1f} {unite}".replace(".", ",")
        octets /= 1024


def _date(secondes):
    return datetime.fromtimestamp(secondes).strftime("%d/%m/%Y %H:%M")


def _parcourir(depart):
    """Tous les fichiers et dossiers sous « depart », sans entrer dans les dossiers interdits ni les raccourcis."""
    a_voir = [depart]
    while a_voir:
        dossier = a_voir.pop()
        try:
            with os.scandir(dossier) as elements:
                for e in elements:
                    nom = e.name
                    if nom.startswith(".") or nom.startswith("~$"):
                        continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if nom.lower() in DOSSIERS_INTERDITS or e.is_junction() or Path(e.path) == _DATA_NEO:
                                continue
                            a_voir.append(e.path)
                            yield e, True
                        elif not FICHIERS_INTERDITS.match(nom):
                            yield e, False
                    except OSError:
                        continue
        except OSError:
            continue


def chercher(recherche, dossier=None):
    """Cherche des fichiers ou dossiers dont le nom contient tous les mots demandés (accents ignorés)."""
    mots = [m for m in re.split(r"[\s_\-.]+", _sans_accents(recherche or "")) if m]
    if not mots:
        return None, "Dis-moi quoi chercher (un mot du nom du fichier)."
    if dossier:
        depart, erreur = _verifier(dossier)
        if erreur:
            return None, erreur
        departs = [depart]
    else:
        departs = _racines()
    trouves, fin = [], time.monotonic() + DUREE_RECHERCHE_MAX
    coupe = False
    for depart in departs:
        for e, est_dossier in _parcourir(depart):
            if time.monotonic() > fin:
                coupe = True
                break
            nom = _sans_accents(e.name)
            if all(m in nom for m in mots):
                try:
                    trouves.append((e.stat().st_mtime, e.path, est_dossier))
                except OSError:
                    pass
        if coupe:
            break
    if not trouves:
        return f"Aucun fichier ne contient « {recherche} » dans son nom." + \
            (" (Recherche arrêtée au bout de 8 s : précise le dossier.)" if coupe else ""), None
    trouves.sort(reverse=True)            # les plus récents d'abord
    lignes = [f"{'[dossier] ' if d else ''}{p}  (modifié le {_date(t)})" for t, p, d in trouves[:RESULTATS_MAX]]
    entete = f"{len(trouves)} résultat(s)" + (f", voici les {RESULTATS_MAX} plus récents" if len(trouves) > RESULTATS_MAX else "")
    if coupe:
        entete += " (recherche arrêtée au bout de 8 s : il y en a peut-être d'autres)"
    return entete + " :\n" + "\n".join(lignes), None


def lister(dossier):
    """Le contenu d'un dossier : sous-dossiers puis fichiers, avec taille et date."""
    chemin, erreur = _verifier(dossier)
    if erreur:
        return None, erreur
    if not chemin.is_dir():
        return None, f"Ce n'est pas un dossier : {chemin}"
    dossiers, fichiers = [], []
    try:
        for e in os.scandir(chemin):
            if e.name.startswith((".", "~$")) or e.name.lower() in DOSSIERS_INTERDITS or FICHIERS_INTERDITS.match(e.name):
                continue
            try:
                info = e.stat()
                if e.is_dir():
                    dossiers.append(f"[dossier] {e.name}")
                else:
                    fichiers.append((info.st_mtime, f"{e.name}  ({_taille(info.st_size)}, modifié le {_date(info.st_mtime)})"))
            except OSError:
                continue
    except OSError as erreur_systeme:
        return None, f"Impossible de lire ce dossier : {erreur_systeme}"
    fichiers.sort(reverse=True)
    elements = sorted(dossiers, key=str.lower) + [f for _t, f in fichiers]
    if not elements:
        return f"{chemin} est vide.", None
    texte = f"Contenu de {chemin} ({len(dossiers)} dossier(s), {len(fichiers)} fichier(s), les plus récents d'abord) :\n"
    texte += "\n".join(elements[:ELEMENTS_LISTE_MAX])
    if len(elements) > ELEMENTS_LISTE_MAX:
        texte += f"\n… et {len(elements) - ELEMENTS_LISTE_MAX} autres (utilise « chercher » pour filtrer)."
    return texte, None


def _partie_principale(z, par_defaut):
    """Le nom du contenu principal d'un fichier Office (souvent word/document.xml, parfois document2.xml)."""
    try:
        for rel in ElementTree.fromstring(z.read("_rels/.rels")):
            if rel.get("Type", "").endswith("/officeDocument"):
                return rel.get("Target", par_defaut).lstrip("/")
    except (KeyError, ElementTree.ParseError):
        pass
    return par_defaut


def _local(balise):
    """« {espace de noms}t » → « t » (Word existe en plusieurs variantes d'espaces de noms)."""
    return balise.rsplit("}", 1)[-1]


def _texte_docx(chemin):
    """Le texte d'un document Word (.docx), paragraphe par paragraphe."""
    with zipfile.ZipFile(chemin) as z:
        racine = ElementTree.fromstring(z.read(_partie_principale(z, "word/document.xml")))
    paragraphes = []
    for p in racine.iter():
        if _local(p.tag) != "p":
            continue
        morceaux = []
        for n in p.iter():
            nom = _local(n.tag)
            if nom == "t" and n.text:
                morceaux.append(n.text)
            elif nom == "tab":
                morceaux.append("\t")
            elif nom in ("br", "cr"):
                morceaux.append("\n")
        paragraphes.append("".join(morceaux))
    return "\n".join(paragraphes)


def _texte_odt(chemin):
    """Le texte d'un document LibreOffice (.odt)."""
    with zipfile.ZipFile(chemin) as z:
        racine = ElementTree.fromstring(z.read("content.xml"))
    ns = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    return "\n".join("".join(p.itertext()) for p in racine.iter() if p.tag in (f"{ns}p", f"{ns}h"))


def _texte_xlsx(chemin):
    """Les cellules d'un tableur Excel (.xlsx), feuille par feuille, séparées par des tabulations."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(chemin) as z:
        partages = []
        if "xl/sharedStrings.xml" in z.namelist():
            partages = ["".join(si.itertext()) for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{ns}si")]
        feuilles = sorted((n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                          key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        sorties = []
        for numero, nom in enumerate(feuilles, 1):
            lignes = []
            for ligne in ElementTree.fromstring(z.read(nom)).iter(f"{ns}row"):
                cellules = []
                for c in ligne.iter(f"{ns}c"):
                    v = c.find(f"{ns}v")
                    if c.get("t") == "s" and v is not None:
                        cellules.append(partages[int(v.text)] if int(v.text) < len(partages) else "")
                    elif c.get("t") == "inlineStr":
                        cellules.append("".join(c.itertext()))
                    else:
                        cellules.append(v.text if v is not None and v.text else "")
                lignes.append("\t".join(cellules))
            sorties.append(f"--- Feuille {numero} ---\n" + "\n".join(lignes))
    return "\n\n".join(sorties)


def _texte_pdf(chemin):
    from pypdf import PdfReader
    lecteur = PdfReader(chemin)
    pages = [f"--- Page {i} ---\n{(p.extract_text() or '').strip()}" for i, p in enumerate(lecteur.pages, 1)]
    texte = "\n\n".join(pages)
    if not re.sub(r"--- Page \d+ ---|\s", "", texte):
        return "(Ce PDF ne contient pas de texte lisible : c'est sans doute un document scanné. Ouvre-le pour le voir.)"
    return texte


def lire(fichier, debut=0):
    """Le texte d'un document (txt, Word, PDF, Excel, LibreOffice...), par morceaux de 30 000 caractères."""
    chemin, erreur = _verifier(fichier)
    if erreur:
        return None, erreur
    if chemin.is_dir():
        return lister(str(chemin))
    extension = chemin.suffix.lower()
    if extension in EXTENSIONS_INTERDITES:
        return None, "C'est un programme ou un raccourci, pas un document : je ne le lis pas."
    try:
        if extension == ".docx":
            texte = _texte_docx(chemin)
        elif extension == ".pdf":
            texte = _texte_pdf(chemin)
        elif extension == ".xlsx":
            texte = _texte_xlsx(chemin)
        elif extension == ".odt":
            texte = _texte_odt(chemin)
        elif extension in EXTENSIONS_TEXTE or chemin.stat().st_size < 2_000_000:
            brut = chemin.read_bytes()
            if b"\x00" in brut[:4096] and extension not in EXTENSIONS_TEXTE:
                return None, (f"Je ne sais pas lire ce type de fichier ({extension or 'sans extension'}). "
                              "Je peux l'ouvrir pour Florian avec l'action « ouvrir ».")
            for codage in ("utf-8-sig", "cp1252"):
                try:
                    texte = brut.decode(codage)
                    break
                except UnicodeDecodeError:
                    continue
        else:
            return None, f"Fichier trop gros ou format inconnu ({extension}). Je peux l'ouvrir avec « ouvrir »."
    except Exception as erreur_lecture:
        return None, f"Lecture impossible ({type(erreur_lecture).__name__}) : le fichier est peut-être protégé ou abîmé."
    debut = debut if isinstance(debut, int) and not isinstance(debut, bool) and debut > 0 else 0
    morceau = texte[debut:debut + LECTURE_MAX]
    entete = f"Document {chemin} ({len(texte)} caractères"
    if debut or len(texte) > debut + LECTURE_MAX:
        entete += f", ici de {debut} à {debut + len(morceau)}"
    entete += ") :\n"
    suite = ""
    if len(texte) > debut + LECTURE_MAX:
        suite = f"\n[… suite disponible : relis avec debut={debut + LECTURE_MAX}]"
    return entete + (morceau or "(document vide)") + suite, None


def ouvrir(cible):
    """Ouvre un document avec son application habituelle, ou un dossier dans l'explorateur."""
    chemin, erreur = _verifier(cible)
    if erreur:
        return None, erreur
    if chemin.is_file() and chemin.suffix.lower() in EXTENSIONS_INTERDITES:
        return None, ("Je n'ouvre pas les programmes ni les scripts (sécurité). "
                      "Je peux montrer le fichier dans l'explorateur avec l'action « montrer ».")
    try:
        os.startfile(str(chemin))
    except OSError as erreur_systeme:
        return None, f"Impossible d'ouvrir : {erreur_systeme}"
    return f"Ouvert : {chemin.name}", None


def montrer(cible):
    """Ouvre l'explorateur sur le dossier, avec le fichier sélectionné."""
    chemin, erreur = _verifier(cible)
    if erreur:
        return None, erreur
    subprocess.Popen(["explorer", f"/select,{chemin}"] if chemin.is_file() else ["explorer", str(chemin)])
    return f"Montré dans l'explorateur : {chemin.name}", None


def executer(action, chemin=None, recherche=None, debut=0):
    """Fait l'action demandée. Renvoie (compte rendu, erreur)."""
    if action == "chercher":
        return chercher(recherche, chemin)
    if action == "lister":
        return lister(chemin or "documents")
    if action == "lire":
        return lire(chemin, debut)
    if action == "ouvrir":
        return ouvrir(chemin)
    if action == "montrer":
        return montrer(chemin)
    return None, f"Action inconnue : {action}. Possible : {', '.join(ACTIONS)}."
