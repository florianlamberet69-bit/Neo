"""Les fichiers du PC : Néo peut chercher, lister, lire et ouvrir les documents de Florian.

Sécurité :
- seulement dans les dossiers autorisés (config.DOSSIERS_FICHIERS, ton dossier personnel par défaut) ;
- jamais les dossiers cachés ou sensibles (AppData, .ssh, fichiers .env, mots de passe...) ;
- Néo ne modifie, ne déplace et ne supprime rien : il lit et il ouvre, c'est tout ;
- il n'ouvre jamais un programme ou un script (.exe, .bat, .ps1...) : seulement des documents et des dossiers.
"""
import json
import logging
import os
import re
import subprocess
import threading
import time
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree

from neo import config, pc

logging.getLogger("pypdf").setLevel(logging.ERROR)   # pas de messages techniques des PDF un peu abîmés

ACTIONS = ("chercher", "lister", "lire", "ouvrir", "montrer", "creer", "creer_dossier", "renommer",
           "deplacer", "copier")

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
        import winreg                     # Windows seulement (ce module n'est pas utilisé sur le serveur en ligne)
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, cle)[0]))
    except (OSError, ImportError):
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


def _texte_pdf(chemin, pages_max=None):
    """Le texte d'un PDF, page par page ("" si le PDF n'a pas de texte : document scanné)."""
    from pypdf import PdfReader
    lecteur = PdfReader(chemin)
    pages = lecteur.pages if pages_max is None else lecteur.pages[:pages_max]
    morceaux = [f"--- Page {i} ---\n{(p.extract_text() or '').strip()}" for i, p in enumerate(pages, 1)]
    texte = "\n\n".join(morceaux)
    return texte if re.sub(r"--- Page \d+ ---|\s", "", texte) else ""


# --- Les images et les PDF scannés : envoyés tels quels à Claude, qui sait les lire ---

EXTENSIONS_IMAGE = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
                    ".webp": "image/webp", ".bmp": None, ".tif": None, ".tiff": None}
IMAGE_TAILLE_DIRECTE = 1_500_000     # au-delà (ou format non accepté), l'image est réduite avant l'envoi
IMAGE_COTE_MAX = 1600                # pixels : largement assez pour lire un document photographié
PDF_TAILLE_MAX = 20_000_000          # un PDF scanné plus gros est trop lourd à envoyer

_SCRIPT_REDUIRE = r"""
Add-Type -AssemblyName System.Drawing
$img = [System.Drawing.Image]::FromFile($env:NEO_SOURCE)
try {
  if ($img.PropertyIdList -contains 0x0112) {
    switch ($img.GetPropertyItem(0x0112).Value[0]) {
      3 { $img.RotateFlip('Rotate180FlipNone') } 6 { $img.RotateFlip('Rotate90FlipNone') } 8 { $img.RotateFlip('Rotate270FlipNone') }
    }
  }
  $r = [Math]::Min(1.0, [double]$env:NEO_COTE / [Math]::Max($img.Width, $img.Height))
  $l = [Math]::Max(1, [int]($img.Width * $r)); $h = [Math]::Max(1, [int]($img.Height * $r))
  $bmp = New-Object System.Drawing.Bitmap $l, $h
  $g = [System.Drawing.Graphics]::FromImage($bmp)
  $g.Clear([System.Drawing.Color]::White)
  $g.InterpolationMode = 'HighQualityBicubic'
  $g.DrawImage($img, 0, 0, $l, $h)
  $codec = [System.Drawing.Imaging.ImageCodecInfo]::GetImageEncoders() | Where-Object { $_.MimeType -eq 'image/jpeg' }
  $p = New-Object System.Drawing.Imaging.EncoderParameters 1
  $p.Param[0] = New-Object System.Drawing.Imaging.EncoderParameter([System.Drawing.Imaging.Encoder]::Quality, [long]85)
  $bmp.Save($env:NEO_DESTINATION, $codec, $p)
  $g.Dispose(); $bmp.Dispose()
} finally { $img.Dispose() }
"""


def _image_reduite(chemin):
    """Réduit une image (et la redresse) avec Windows. Renvoie les octets JPEG."""
    import tempfile
    sortie = tempfile.NamedTemporaryFile(suffix=".jpg", delete=False)
    sortie.close()
    try:
        env = {**os.environ, "NEO_SOURCE": str(chemin), "NEO_DESTINATION": sortie.name, "NEO_COTE": str(IMAGE_COTE_MAX)}
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT_REDUIRE],
                       env=env, check=True, capture_output=True, timeout=60)
        return Path(sortie.name).read_bytes()
    finally:
        os.remove(sortie.name)


def _bloc_image(chemin):
    """Le bloc « image » à envoyer à Claude."""
    import base64
    type_mime = EXTENSIONS_IMAGE[chemin.suffix.lower()]
    if type_mime and chemin.stat().st_size <= IMAGE_TAILLE_DIRECTE:
        donnees = chemin.read_bytes()
    else:
        donnees, type_mime = _image_reduite(chemin), "image/jpeg"
    return {"type": "image", "source": {"type": "base64", "media_type": type_mime,
                                        "data": base64.b64encode(donnees).decode("ascii")}}


def _bloc_pdf(chemin):
    import base64
    return {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                           "data": base64.b64encode(chemin.read_bytes()).decode("ascii")}}


def _extraire_texte(chemin):
    """Le texte d'un document selon son type (None si on ne sait pas le lire comme du texte)."""
    extension = chemin.suffix.lower()
    if extension == ".docx":
        return _texte_docx(chemin)
    if extension == ".pdf":
        return _texte_pdf(chemin)
    if extension == ".xlsx":
        return _texte_xlsx(chemin)
    if extension == ".odt":
        return _texte_odt(chemin)
    if extension in EXTENSIONS_TEXTE or chemin.stat().st_size < 2_000_000:
        brut = chemin.read_bytes()
        if b"\x00" in brut[:4096] and extension not in EXTENSIONS_TEXTE:
            return None
        for codage in ("utf-8-sig", "cp1252"):
            try:
                return brut.decode(codage)
            except UnicodeDecodeError:
                continue
        return brut.decode("utf-8", errors="replace")
    return None


def lire(fichier, debut=0):
    """Lit un document (txt, Word, PDF, Excel, LibreOffice...) ou le montre à Claude (image, PDF scanné)."""
    chemin, erreur = _verifier(fichier)
    if erreur:
        return None, erreur
    if chemin.is_dir():
        return lister(str(chemin))
    extension = chemin.suffix.lower()
    if extension in EXTENSIONS_INTERDITES:
        return None, "C'est un programme ou un raccourci, pas un document : je ne le lis pas."
    try:
        if extension in EXTENSIONS_IMAGE:
            return [{"type": "text", "text": f"Image {chemin} (modifiée le {_date(chemin.stat().st_mtime)}) :"},
                    _bloc_image(chemin)], None
        if extension in (".heic", ".heif"):
            return None, "Les photos HEIC (iPhone) ne sont pas lisibles ici : je peux l'ouvrir pour Florian."
        texte = _extraire_texte(chemin)
        if texte is None:
            return None, (f"Je ne sais pas lire ce type de fichier ({extension or 'sans extension'}). "
                          "Je peux l'ouvrir pour Florian avec l'action « ouvrir ».")
        if extension == ".pdf" and not texte:
            if chemin.stat().st_size > PDF_TAILLE_MAX:
                return None, "PDF scanné trop lourd pour être lu (plus de 20 Mo) : je peux l'ouvrir pour Florian."
            return [{"type": "text", "text": f"PDF scanné {chemin} (sans texte : lis les pages ci-dessous) :"},
                    _bloc_pdf(chemin)], None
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


# --- Chercher DANS le contenu des documents ---

EXTENSIONS_CONTENU = EXTENSIONS_TEXTE | {".docx", ".pdf", ".xlsx", ".odt"}
CONTENU_TAILLE_MAX = 15_000_000       # on ne fouille pas les fichiers plus gros
DUREE_CONTENU_MAX = 20                # secondes
FICHIER_INDEX = config.DOSSIER_DATA / "index_fichiers.json"   # le texte des documents, déjà lu (privé)
TEXTE_INDEX_MAX = 100_000             # caractères gardés par document
EN_LIGNE_SEULEMENT = 0x400000 | 0x1000   # fichiers OneDrive pas téléchargés : on ne les rapatrie pas pour chercher
_cache_contenu = {}                   # chemin → (date de modification, texte, texte sans accents)
_verrou_index = threading.RLock()
_index_charge = False


def _charger_index():
    global _index_charge
    with _verrou_index:
        if _index_charge:
            return
        _index_charge = True
        try:
            for chemin, (date, texte) in json.loads(FICHIER_INDEX.read_text(encoding="utf-8")).items():
                _cache_contenu[chemin] = (date, texte, _sans_accents(texte))
        except (OSError, ValueError, TypeError):
            pass


def _sauver_index():
    with _verrou_index:
        donnees = {c: [d, t] for c, (d, t, _s) in _cache_contenu.items()}
    try:
        FICHIER_INDEX.parent.mkdir(exist_ok=True)
        temporaire = FICHIER_INDEX.with_suffix(".tmp")
        temporaire.write_text(json.dumps(donnees, ensure_ascii=False), encoding="utf-8")
        os.replace(temporaire, FICHIER_INDEX)
    except OSError:
        pass


def _texte_cache(chemin, date):
    _charger_index()
    connu = _cache_contenu.get(chemin)
    if connu and connu[0] == date:
        return connu[1], connu[2]
    try:
        texte = _extraire_texte(Path(chemin)) or ""
    except Exception:
        texte = ""
    texte = texte[:TEXTE_INDEX_MAX]
    with _verrou_index:
        _cache_contenu[chemin] = (date, texte, _sans_accents(texte))
    return texte, _cache_contenu[chemin][2]


def _candidats(departs):
    """Les documents lisibles sous ces dossiers : [(date de modification, chemin)], les plus récents d'abord."""
    candidats = []
    for depart in departs:
        for e, est_dossier in _parcourir(depart):
            if not est_dossier and os.path.splitext(e.name)[1].lower() in EXTENSIONS_CONTENU:
                try:
                    info = e.stat()
                except OSError:
                    continue
                if info.st_size <= CONTENU_TAILLE_MAX and not getattr(info, "st_file_attributes", 0) & EN_LIGNE_SEULEMENT:
                    candidats.append((info.st_mtime, e.path))
    candidats.sort(reverse=True)
    return candidats


def indexer_en_fond():
    """Lit tous les documents tranquillement en arrière-plan : les recherches deviennent instantanées."""
    def travail():
        time.sleep(30)                    # on laisse Néo démarrer d'abord
        _charger_index()
        candidats = _candidats(_racines())
        existants = {c for _d, c in candidats}
        with _verrou_index:
            for chemin in [c for c in _cache_contenu if c not in existants]:
                del _cache_contenu[chemin]          # fichiers supprimés ou déplacés
        nouveaux = 0
        for date, chemin in candidats:
            connu = _cache_contenu.get(chemin)
            if connu and connu[0] == date:
                continue
            _texte_cache(chemin, date)
            nouveaux += 1
            if nouveaux % 100 == 0:
                _sauver_index()
            time.sleep(0.02)              # discret : ne ralentit pas le PC
        _sauver_index()
    threading.Thread(target=travail, daemon=True).start()


def chercher_contenu(recherche, dossier=None):
    """Les documents dont le TEXTE contient tous les mots demandés (les plus récents sont fouillés d'abord)."""
    mots = [m for m in re.split(r"\s+", _sans_accents(recherche or "")) if m]
    if not mots:
        return None, "Dis-moi quels mots chercher dans les documents."
    if dossier:
        depart, erreur = _verifier(dossier)
        if erreur:
            return None, erreur
        departs = [depart]
    else:
        departs = _racines()
    candidats = _candidats(departs)
    fin = time.monotonic() + DUREE_CONTENU_MAX
    trouves, fouilles = [], 0
    for date, chemin in candidats:
        if time.monotonic() > fin or len(trouves) >= RESULTATS_MAX:
            break
        texte, simple = _texte_cache(chemin, date)
        fouilles += 1
        if all(m in simple for m in mots):
            position = simple.find(mots[0])
            source = texte if len(texte) == len(simple) else simple
            extrait = re.sub(r"\s+", " ", source[max(0, position - 80):position + 160]).strip()
            trouves.append(f"{chemin}  (modifié le {_date(date)})\n    « …{extrait}… »")
    bilan = f"{fouilles} document(s) fouillé(s) sur {len(candidats)}"
    if fouilles < len(candidats):
        bilan += " (les plus récents d'abord ; précise le dossier pour aller plus loin)"
    if not trouves:
        return f"Aucun document ne contient « {recherche} ». {bilan}.", None
    return f"{len(trouves)} document(s) contiennent « {recherche} » ({bilan}) :\n" + "\n".join(trouves), None


# --- Ouvrir et montrer ---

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


# --- Ranger et créer : toujours avec la confirmation de Florian, jamais d'écrasement ni de suppression ---

DELAI_CONFIRMATION = 300               # secondes pour répondre « oui »
EXTENSIONS_CREABLES = {".txt", ".md", ".csv", ".docx"}
_DOSSIER_NEO = Path(__file__).resolve().parent.parent
_en_attente = None                     # (demande, numéro du message de Florian, moment)


def _proteges():
    """Les dossiers qu'on ne déplace et ne renomme jamais (dossiers racines, Bureau, Documents...)."""
    proteges = set(_racines()) | {Path.home().resolve(), (Path.home() / "OneDrive").resolve()}
    for nom in ("bureau", "documents", "images", "musique", "vidéos", "téléchargements"):
        connu = _dossier_connu(nom)
        if connu:
            proteges.add(connu.resolve())
    return proteges


def _nom_valide(nom, creation=False):
    if not isinstance(nom, str) or not nom.strip() or re.search(r'[<>:"/\\|?*\x00-\x1f]', nom) or nom.strip(" .") != nom.strip():
        return "Nom invalide (pas de / \\ : * ? \" < > |, ni de point au début ou à la fin)."
    if Path(nom).suffix.lower() in EXTENSIONS_INTERDITES or FICHIERS_INTERDITS.match(nom) or nom.startswith("."):
        return "Je ne crée ni ne renomme de fichier en programme, script ou fichier privé."
    if creation and Path(nom).suffix.lower() not in EXTENSIONS_CREABLES:
        return f"Je sais créer des fichiers {', '.join(sorted(EXTENSIONS_CREABLES))}."
    return None


def _source_deplacable(texte):
    chemin, erreur = _verifier(texte)
    if erreur:
        return None, erreur
    if chemin in _proteges():
        return None, f"{chemin} est un dossier principal : je ne le déplace pas."
    if chemin == _DOSSIER_NEO or chemin.is_relative_to(_DOSSIER_NEO):
        return None, "Ce sont les fichiers de Néo lui-même : je n'y touche pas."
    return chemin, None


def _dossier_cible(texte):
    dossier, erreur = _verifier(texte)
    if erreur:
        return None, erreur
    if not dossier.is_dir():
        return None, f"La destination doit être un dossier : {dossier}"
    if dossier == _DOSSIER_NEO or dossier.is_relative_to(_DOSSIER_NEO):
        return None, "Je ne range rien dans les fichiers de Néo."
    return dossier, None


def _preparer(demande):
    """Vérifie tout AVANT de demander la confirmation. Renvoie (liste d'opérations, description, erreur)."""
    action = demande["action"]
    if action == "creer_dossier" or action == "creer":
        dossier, erreur = _dossier_cible(demande.get("destination") or demande.get("chemin"))
        if erreur:
            return None, None, erreur
        nom = demande.get("nom") or ""
        if action == "creer" and nom and not Path(nom).suffix:
            nom += ".txt"
        erreur = _nom_valide(nom, creation=(action == "creer"))
        if erreur:
            return None, None, erreur
        cible = dossier / nom
        if cible.exists():
            return None, None, f"« {nom} » existe déjà dans {dossier} : choisis un autre nom."
        quoi = "le dossier" if action == "creer_dossier" else "le fichier"
        return [(action, None, cible)], f"créer {quoi} « {nom} » dans {dossier}.", None

    if action == "renommer":
        source, erreur = _source_deplacable(demande.get("chemin"))
        if erreur:
            return None, None, erreur
        nom = demande.get("nom") or ""
        if source.is_file() and nom and not Path(nom).suffix:
            nom += source.suffix                 # « renomme en Facture EDF » garde le .pdf
        erreur = _nom_valide(nom)
        if erreur:
            return None, None, erreur
        cible = source.with_name(nom)
        if cible.exists():
            return None, None, f"« {nom} » existe déjà à cet endroit."
        return [("deplacer", source, cible)], f"renommer « {source.name} » en « {nom} ».", None

    if action in ("deplacer", "copier"):
        chemins = demande.get("chemins") or ([demande["chemin"]] if demande.get("chemin") else [])
        if not chemins:
            return None, None, "Donne la liste des fichiers (« chemins ») et le dossier « destination »."
        dossier, erreur = _dossier_cible(demande.get("destination"))
        if erreur:
            return None, None, erreur
        operations, erreurs = [], []
        for texte in chemins[:200]:
            source, erreur = _source_deplacable(texte)
            if erreur:
                erreurs.append(f"{texte} : {erreur}")
                continue
            cible = dossier / source.name
            if source.parent == dossier:
                erreurs.append(f"{source.name} : déjà dans ce dossier.")
            elif cible.exists():
                erreurs.append(f"{source.name} : un fichier du même nom existe déjà dans la destination.")
            elif source.is_dir() and (dossier == source or dossier.is_relative_to(source)):
                erreurs.append(f"{source.name} : impossible de ranger un dossier dans lui-même.")
            else:
                operations.append((action, source, cible))
        if not operations:
            return None, None, "Rien à faire :\n" + "\n".join(erreurs)
        verbe = "déplacer" if action == "deplacer" else "copier"
        noms = ", ".join(o[1].name for o in operations[:8]) + (f" et {len(operations) - 8} autres" if len(operations) > 8 else "")
        description = f"{verbe} {len(operations)} élément(s) ({noms}) vers {dossier}."
        if erreurs:
            description += " Ignorés : " + " ; ".join(erreurs)
        return operations, description, None
    return None, None, f"Action inconnue : {action}."


def _docx(texte):
    """Un document Word minimal, un paragraphe par ligne."""
    from xml.sax.saxutils import escape
    import io
    paragraphes = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(ligne)}</w:t></w:r></w:p>'
                          for ligne in texte.split("\n"))
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-'
                   'officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                   'relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f'<w:body>{paragraphes}</w:body></w:document>')
    return tampon.getvalue()


def _realiser(operations, contenu):
    import shutil
    faits, ratés = [], []
    for action, source, cible in operations:
        try:
            if cible.exists():
                raise FileExistsError("existe déjà")
            if action == "creer_dossier":
                cible.mkdir()
            elif action == "creer":
                texte = contenu if isinstance(contenu, str) else ""
                if cible.suffix.lower() == ".docx":
                    cible.write_bytes(_docx(texte))
                else:
                    with open(cible, "x", encoding="utf-8", newline="\r\n") as f:
                        f.write(texte)
            elif action == "deplacer":
                shutil.move(str(source), str(cible))
            elif action == "copier":
                if source.is_dir():
                    shutil.copytree(source, cible)
                else:
                    shutil.copy2(source, cible)
            faits.append(cible)
        except Exception as erreur:
            ratés.append(f"{(source or cible).name} : {erreur}")
    texte = f"{len(faits)} opération(s) réussie(s)."
    if len(faits) == 1:
        texte = f"C'est fait : {faits[0]}"
    if ratés:
        texte += "\nÉchecs : " + " ; ".join(ratés)
    return texte


def ranger(demande, confirme):
    """Créer, renommer, déplacer, copier : on vérifie, on demande « Tu confirmes ? », puis on agit."""
    global _en_attente
    if confirme and _en_attente and _en_attente[0]["action"] == demande["action"]:
        attendue, tour, moment = _en_attente
        if tour < pc._tour and time.monotonic() - moment <= DELAI_CONFIRMATION:
            _en_attente = None
            operations, _description, erreur = _preparer(attendue)   # on revérifie : rien n'a changé ?
            if erreur:
                return None, erreur
            return _realiser(operations, attendue.get("contenu")), None
        if tour == pc._tour:
            return None, "Attends la réponse de Florian avant de confirmer."
    operations, description, erreur = _preparer(demande)
    if erreur:
        return None, erreur
    _en_attente = (demande, pc._tour, time.monotonic())
    return None, (f"Confirmation requise. Demande à Florian s'il veut {description} « Tu confirmes ? » "
                  "Puis, s'il dit oui, rappelle l'outil avec la même action et confirme=true.")


def executer(action, chemin=None, recherche=None, debut=0, dans_contenu=False, chemins=None, destination=None,
             nom=None, contenu=None, confirme=False):
    """Fait l'action demandée. Renvoie (compte rendu, erreur)."""
    if action == "chercher":
        return chercher_contenu(recherche, chemin) if dans_contenu else chercher(recherche, chemin)
    if action == "lister":
        return lister(chemin or "documents")
    if action == "lire":
        return lire(chemin, debut)
    if action == "ouvrir":
        return ouvrir(chemin)
    if action == "montrer":
        return montrer(chemin)
    if action in ("creer", "creer_dossier", "renommer", "deplacer", "copier"):
        return ranger({"action": action, "chemin": chemin, "chemins": chemins if isinstance(chemins, list) else None,
                       "destination": destination, "nom": nom, "contenu": contenu}, confirme)
    return None, f"Action inconnue : {action}. Possible : {', '.join(ACTIONS)}."
