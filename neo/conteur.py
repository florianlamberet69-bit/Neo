"""Le Conteur : Néo invente des histoires pour Ange, guidé par tes paramètres, à la manière de vrais écrivains.

- Paramètres (data/conteur.json) : longueur, catégorie, format, thème, ton, écrivain dont s'inspirer, histoire
  classique à revisiter, âge, personnages, morale, consignes libres.
- « ✨ Nouvelle histoire » : il l'écrit en arrière-plan et la range dans Bibliothèque › Histoires pour Ange.
- Mode auto : chaque jour à l'heure choisie, il en crée une lui-même (en variant écrivains et catégories,
  ou en continuant la série), et te prévient (ou la raconte à voix haute si tu le veux).
- Il imite le STYLE d'écrivains réels (procédés, rythme, ton) mais écrit toujours une histoire originale :
  jamais de texte recopié.
"""
import random
import re
import threading
import time
import traceback
from datetime import date, datetime

from neo import config, evenements, fiches, memoire

FICHIER = config.DOSSIER_DATA / "conteur.json"
_verrou = threading.Lock()
annonceur = None                    # fonction(texte) branchée par le serveur : Néo annonce (ou raconte) l'histoire

LONGUEURS = {
    "très courte": ("2 minutes à lire", 300),
    "courte": ("3 à 4 minutes à lire", 550),
    "moyenne": ("6 à 8 minutes à lire", 1000),
    "longue": ("10 à 15 minutes à lire", 1800),
    "très longue (chapitres)": ("20 minutes et plus, en 3 à 5 chapitres titrés", 3200),
}

# Toutes les grandes catégories d'histoires (pour enfants et pour toute la famille)
CATEGORIES = [
    "conte merveilleux (fées, magie, objets enchantés)", "conte traditionnel revisité", "fable avec une morale",
    "histoire d'animaux", "aventure et exploration", "quête héroïque", "enquête et mystère (sans peur)",
    "fantastique doux", "science-fiction et espace", "pirates et trésors", "chevaliers, châteaux et dragons gentils",
    "dinosaures et préhistoire", "sorcières et magiciens rigolos", "conte de randonnée (répétitions qui s'accumulent)",
    "conte des origines (« pourquoi le zèbre a des rayures »)", "légende et mythe (grecs, nordiques, d'ailleurs)",
    "conte d'Alsace et des Vosges", "conte d'Afrique", "conte d'Asie", "conte d'Amérique et des peuples premiers",
    "conte de sagesse et conte philosophique", "histoire du quotidien (l'école, la maison, la famille)",
    "histoire pour apprivoiser une émotion (peur, colère, tristesse, jalousie)", "histoire d'amitié",
    "humour et absurde", "histoire en rimes et comptine", "histoire de Noël et des fêtes", "histoire de saisons et de nature",
    "voyage dans le temps", "robots et inventions", "monde sous-marin", "histoire du soir pour s'endormir",
    "histoire dont tu es le héros (Ange choisit la suite)", "biographie racontée d'un personnage réel inspirant",
]

FORMATS = [
    "récit classique", "conte avec « Il était une fois »", "fable avec une morale à la fin", "histoire en rimes",
    "histoire en chapitres", "dialogue théâtral à plusieurs voix", "journal intime du héros", "lettre ou carnet de voyage",
    "histoire interactive (questions à Ange en route)", "conte de randonnée (structure répétitive)",
]

TONS = ["doux et apaisant (pour dormir)", "drôle et pétillant", "palpitant mais rassurant", "poétique et rêveur",
        "tendre et émouvant", "malicieux et espiègle"]

# Les écrivains dont il peut imiter le style : leurs procédés, pour que l'histoire soit vivante
AUTEURS = {
    "Roald Dahl": "humour espiègle, adultes ridicules, mots inventés et savoureux, enfants malins qui gagnent, "
                  "rebondissements inattendus, narrateur complice qui s'adresse au lecteur",
    "Antoine de Saint-Exupéry": "poésie simple et profonde, dialogues naïfs pleins de sagesse, phrases courtes, "
                                "apprivoisement, regard d'enfant sur les grandes personnes",
    "Charles Perrault": "conte classique français, « Il était une fois », merveilleux, rythme oral, morale en vers à la fin",
    "Hans Christian Andersen": "conte poétique et sensible, objets et animaux qui ressentent, mélancolie douce, "
                               "beauté des petites choses (fin heureuse pour les enfants)",
    "les frères Grimm": "conte populaire, forêt profonde, épreuves en trois temps, formules répétées, "
                        "magie simple (version adoucie pour les petits)",
    "Jean de La Fontaine": "fable animalière, vivacité, dialogues piquants, morale finale, parfois en vers libres",
    "Marcel Aymé": "Contes du chat perché : la ferme, deux petites filles et des animaux qui parlent, malice, "
                   "logique enfantine, tendresse et fantaisie à la campagne",
    "Tomi Ungerer": "Alsacien : humour noir très doux, méchants attendrissants qui deviennent gentils, audace, "
                    "tendresse cachée, chute surprenante",
    "Claude Ponti": "imaginaire foisonnant et absurde, mots inventés, poussins et créatures étranges, "
                    "voyages initiatiques, jeux de langage",
    "Beatrix Potter": "petits animaux habillés, campagne anglaise, détails concrets du quotidien, ton précis et "
                      "délicat, légère désobéissance puis retour au nid",
    "A. A. Milne": "Winnie l'ourson : amitié, philosophie tendre des petits riens, dialogues drôles et lents, "
                   "personnages aux caractères bien marqués",
    "Astrid Lindgren": "enfants libres et courageux, aventures du quotidien, humour, nature scandinave, "
                       "chaleur familiale",
    "Arnold Lobel": "Ranelot et Bufolet : courtes histoires d'amitié, humour tranquille, sentiments simples, "
                    "chute tendre",
    "Julia Donaldson": "rimes et rythme, structure en randonnée, refrains, malice du petit contre le grand "
                       "(comme Gruffalo)",
    "Tove Jansson": "les Moomins : vallée paisible, étrangeté poétique, tolérance, saisons, mélancolie lumineuse",
    "Kenneth Grahame": "Le Vent dans les saules : rivière, amitié entre animaux, descriptions de nature, "
                       "aventures et retour au confort du foyer",
    "Jules Verne": "voyages extraordinaires, sciences et inventions, cartes et chiffres, émerveillement, suspense",
    "Lewis Carroll": "logique absurde, jeux de mots, personnages loufoques, rêve, curiosité",
    "Rudyard Kipling": "Histoires comme ça : contes des origines, « ô mon enfant bien-aimé », répétitions, "
                       "exotisme et humour",
    "Geoffroy de Pennart": "contes classiques détournés, loups pas si méchants, humour et clins d'œil",
    "Mario Ramos": "loup ridicule qui se croit le plus fort, humour, chute inversée, courtes scènes",
    "Pef": "jeux de mots et contrepèteries, « Prince de Motordu », langage tordu et hilarant",
    "J.R.R. Tolkien": "quête épique à hauteur d'enfant (Le Hobbit), chansons, cartes, peuples fantastiques, "
                      "courage du petit héros",
    "C.S. Lewis": "passage vers un monde magique, animaux qui parlent, frères et sœurs, bien contre mal adouci",
    "Michael Ende": "imaginaire vaste, enfant lecteur qui entre dans l'histoire, philosophie et merveilleux",
    "Christian Jolibois": "La Petite Poule qui voulait voir la mer : humour, aventure, petite héroïne audacieuse",
}

CLASSIQUES = ["Le Petit Chaperon rouge", "Les Trois Petits Cochons", "Boucle d'or et les trois ours",
              "Le Vilain Petit Canard", "Pierre et le loup", "Le Petit Poucet", "Jack et le haricot magique",
              "Hansel et Gretel", "Le Chat botté", "Les Musiciens de Brême", "La Petite Sirène",
              "Le Lièvre et la Tortue", "Le Corbeau et le Renard", "La Cigale et la Fourmi", "Le Petit Prince",
              "Les Fables d'Ésope", "Aladdin", "Le Joueur de flûte de Hamelin", "Peter Pan", "Pinocchio",
              "Le Magicien d'Oz", "Le Livre de la jungle"]

DEFAUTS = {
    "longueur": "courte", "categorie": "histoire du soir pour s'endormir", "format": "conte avec « Il était une fois »",
    "ton": "doux et apaisant (pour dormir)", "auteur": "varier", "classique": "", "theme": "", "age": "",
    "personnages": "", "morale": "", "consignes": "", "serie": False,
    "infos": "",                                  # ce qu'il doit savoir sur Ange (âge, goûts, peurs, doudou…)
    "dossiers": ["Histoires du soir", "Aventures", "Favorites"], "dossier_cible": "",
    "auto": {"actif": False, "heure": "19:30", "lire": False, "varier": True},
    "dernier_auto": "", "historique_auteurs": [],
}


def charger():
    d = memoire._lire(FICHIER) if FICHIER.exists() else None
    d = d if isinstance(d, dict) else {}
    for k, v in DEFAUTS.items():
        d.setdefault(k, v if not isinstance(v, (dict, list)) else type(v)(v))
    for k, v in DEFAUTS["auto"].items():
        d["auto"].setdefault(k, v)
    return d


def _ecrire(d):
    memoire._ecrire(FICHIER, d)


def options():
    return {"longueurs": list(LONGUEURS), "categories": CATEGORIES, "formats": FORMATS, "tons": TONS,
            "auteurs": sorted(AUTEURS), "classiques": CLASSIQUES}


def modifier(champs):
    with _verrou:
        d = charger()
        for k in ("longueur", "categorie", "format", "ton", "auteur"):
            if isinstance(champs.get(k), str):
                d[k] = champs[k].strip()[:120]
        if isinstance(champs.get("dossier_cible"), str):
            d["dossier_cible"] = champs["dossier_cible"] if champs["dossier_cible"] in d["dossiers"] else ""
        for k in ("classique", "theme", "age", "personnages", "morale", "consignes", "infos"):
            if isinstance(champs.get(k), str):
                d[k] = champs[k].strip()[:1500]
        if "serie" in champs:
            d["serie"] = bool(champs["serie"])
        if isinstance(champs.get("auto"), dict):
            a = champs["auto"]
            for k in ("actif", "lire", "varier"):
                if k in a:
                    d["auto"][k] = bool(a[k])
            if isinstance(a.get("heure"), str) and re.fullmatch(r"\d\d:\d\d", a["heure"]):
                d["auto"]["heure"] = a["heure"]
        _ecrire(d)
        return d


def _infos_assistant():
    """« Ce qu'il doit savoir » sur Ange (rempli dans les paramètres de l'Inventeur d'histoires)."""
    return (charger().get("infos") or "").strip()


# ---------------------------------------------------------------- le répertoire : des dossiers pour classer -----

def histoires():
    try:
        return fiches.charger("biblio", "histoires")
    except Exception:
        return []


def _signaler():
    evenements.emettre("fiches_modifiees", section="biblio", categorie="histoires")


def dossier(action, nom="", nouveau=""):
    """Créer, renommer ou supprimer un dossier (ses histoires reviennent dans « Non classées »)."""
    nom, nouveau = " ".join(str(nom).split())[:60], " ".join(str(nouveau).split())[:60]
    with _verrou:
        d = charger()
        if action == "creer":
            if not nom or nom in d["dossiers"]:
                raise ValueError("Ce dossier existe déjà." if nom else "Donne un nom au dossier.")
            d["dossiers"].append(nom)
        elif action == "renommer":
            if nom not in d["dossiers"] or not nouveau or nouveau in d["dossiers"]:
                raise ValueError("Renommage impossible (nom vide ou déjà pris).")
            d["dossiers"][d["dossiers"].index(nom)] = nouveau
            if d["dossier_cible"] == nom:
                d["dossier_cible"] = nouveau
        elif action == "supprimer":
            if nom not in d["dossiers"]:
                raise ValueError("Dossier introuvable.")
            d["dossiers"].remove(nom)
            if d["dossier_cible"] == nom:
                d["dossier_cible"] = ""
        else:
            raise ValueError("Action inconnue.")
        _ecrire(d)
    if action in ("renommer", "supprimer"):
        for h in histoires():
            if h.get("dossier") == nom:
                fiches.modifier("biblio", "histoires", h["id"], {"dossier": nouveau if action == "renommer" else ""})
        _signaler()
    return charger()["dossiers"]


def classer(identifiant, nom_dossier):
    if nom_dossier and nom_dossier not in charger()["dossiers"]:
        raise ValueError("Dossier introuvable.")
    _, erreur = fiches.modifier("biblio", "histoires", identifiant, {"dossier": nom_dossier or ""})
    if erreur:
        raise ValueError(erreur)
    _signaler()


def _histoires_passees(n=12):
    try:
        h = fiches.charger("biblio", "histoires")
    except Exception:
        return []
    return h[:n]


def reglages_texte(d=None, auteur=None):
    """Les paramètres en clair, pour Claude (création en arrière-plan, ou le Conteur qui raconte à l'oral)."""
    d = d or charger()
    auteur = auteur or d["auteur"]
    duree, mots = LONGUEURS.get(d["longueur"], LONGUEURS["courte"])
    lignes = [f"Longueur : {d['longueur']} ({duree}, environ {mots} mots).",
              f"Catégorie : {d['categorie']}.", f"Format : {d['format']}.", f"Ton : {d['ton']}."]
    if auteur and auteur != "varier":
        lignes.append(f"Écris à la manière de {auteur} — {AUTEURS.get(auteur, 'reprends ses procédés reconnaissables')}. "
                      "Imite le style (rythme, procédés, ton), mais l'histoire est 100 % originale : ne recopie aucun texte.")
    if d.get("classique"):
        lignes.append(f"Inspire-toi de l'histoire classique « {d['classique']} » et revisite-la (nouvelle version, originale).")
    for cle, nom in (("theme", "Thème ou sujet"), ("age", "Âge de l'enfant"), ("personnages", "Personnages à utiliser"),
                     ("morale", "Valeur ou message à transmettre"), ("consignes", "Consignes de Florian")):
        if d.get(cle):
            lignes.append(f"{nom} : {d[cle]}.")
    if d.get("serie"):
        lignes.append("Série : continue les aventures des personnages des histoires précédentes (même univers).")
    infos = _infos_assistant()
    if infos:
        lignes.append(f"Ce qu'il faut savoir (donné par Florian) : {infos}")
    lignes.append(FIN_HISTOIRE)
    return "\n".join(lignes)


FIN_HISTOIRE = (
    "LA FIN (très important, elle ne doit jamais être brusque) : garde environ le dernier quart de l'histoire "
    "pour la conclure en douceur. Après le moment fort, ralentis : le problème se résout sans précipitation, on "
    "prend le temps de montrer ce que ressentent les personnages (soulagement, fierté, joie), puis le retour au calme "
    "(on rentre à la maison, on retrouve ceux qu'on aime, un câlin, un repas, le lit douillet). Termine par deux ou "
    "trois phrases lentes et chaleureuses, avec une image apaisante (la lune, un sourire, une lumière qui s'éteint) "
    "et une vraie formule de clôture (par ex. « Et c'est ainsi que… », « Depuis ce jour… », « Fin. »). Si c'est une "
    "histoire du soir, le rythme ralentit progressivement jusqu'au sommeil. Interdit : finir sur l'action, sur un "
    "résumé sec, ou sur une morale plaquée en une ligne ; la leçon se comprend à travers ce que vivent les personnages.")

CONSIGNE = (
    "Tu es un grand auteur d'histoires pour enfants, francophone. Tu écris pour Ange, l'enfant de Florian, une "
    "histoire ORIGINALE, vivante et soignée : un début qui accroche, des personnages attachants avec un prénom, "
    "des images concrètes, des sons, des dialogues, un rythme agréable à lire à voix haute, un peu de suspense, "
    "et une fin rassurante. Jamais de violence, ni de peur qui dure, ni de contenu inadapté. Quand on te demande "
    "le style d'un écrivain réel, tu reprends ses procédés et son ton de façon reconnaissable, sans jamais "
    "recopier ses phrases. " + FIN_HISTOIRE + " Réponds EXACTEMENT dans ce format :\n"
    "TITRE: <titre>\nPERSONNAGES: <les personnages, séparés par des virgules>\nRÉSUMÉ: <deux phrases>\n"
    "---\n<l'histoire complète, en paragraphes (titres de chapitres si demandé)>")


def _choisir_auteur(d):
    if d["auteur"] != "varier":
        return d["auteur"]
    recents = d.get("historique_auteurs", [])[-4:]
    return random.choice([a for a in AUTEURS if a not in recents])


def creer(demande="", d=None, auto=False):
    """Écrit une histoire et la range dans Bibliothèque › Histoires pour Ange. Renvoie la fiche créée."""
    from neo.trading import neo_trader                 # (l'appel à Claude, avec le suivi de consommation)
    d = dict(d or charger())
    if auto and d["auto"].get("varier"):
        d["categorie"] = random.choice(CATEGORIES)
        d["format"] = random.choice(FORMATS[:6])
        if random.random() < 0.3:
            d["classique"] = random.choice(CLASSIQUES)
    auteur = _choisir_auteur(d)
    passees = _histoires_passees()
    deja = "\n".join(f"- « {h.get('titre')} » ({h.get('date', '')}) : {h.get('resume') or ''} "
                     f"[personnages : {h.get('personnages') or '?'}]" for h in passees) or "aucune"
    message = (f"Paramètres :\n{reglages_texte(d, auteur)}\n\n"
               + (f"Demande précise de Florian : {demande}\n\n" if demande else "")
               + f"Histoires déjà écrites (ne les répète pas ; garde la continuité si c'est une série) :\n{deja}")
    _, mots = LONGUEURS.get(d["longueur"], LONGUEURS["courte"])
    texte = neo_trader._appeler(config.MODELE, CONSIGNE, message, jetons=max(16000, mots * 6), effort="medium")
    entete, _, corps = texte.partition("---")
    champ = lambda nom: (re.search(rf"^{nom}\s*:\s*(.+)$", entete, re.M | re.I) or [None, ""])[1].strip()
    titre = champ("TITRE") or "Une nouvelle histoire"
    fiche = {"titre": titre[:300], "date": date.today().isoformat(), "longueur": "longue" if mots >= 1800 else
             "moyenne" if mots >= 1000 else "courte", "personnages": champ("PERSONNAGES")[:300],
             "resume": f"{champ('RÉSUMÉ') or champ('RESUME')}\n(À la manière de {auteur} · {d['categorie']})",
             "contenu": (corps or texte).strip(), "racontee": False, "dossier": d.get("dossier_cible") or ""}
    _, erreur = fiches.ajouter("biblio", "histoires", fiche, auteur="neo")
    if erreur:
        raise ValueError(erreur)
    with _verrou:
        r = charger()
        r["historique_auteurs"] = (r.get("historique_auteurs", []) + [auteur])[-10:]
        if auto:
            r["dernier_auto"] = date.today().isoformat()
        _ecrire(r)
    evenements.emettre("fiches_modifiees", section="biblio", categorie="histoires")
    evenements.emettre("info", message=f"📖 Nouvelle histoire pour Ange : « {titre} » (à la manière de {auteur}). "
                                       "Rangée dans Bibliothèque › Histoires pour Ange.")
    return {**fiche, "auteur_style": auteur}


# --- en arrière-plan ---

_en_cours = threading.Event()


def creer_en_fond(demande=""):
    if _en_cours.is_set():
        return False
    _en_cours.set()

    def travail():
        try:
            creer(demande)
        except Exception as e:
            traceback.print_exc()
            evenements.emettre("erreur", message=f"Le Conteur n'a pas pu écrire l'histoire : {e}")
        finally:
            _en_cours.clear()
    threading.Thread(target=travail, daemon=True, name="conteur").start()
    return True


def etat():
    return {"reglages": charger(), "options": options(), "en_cours": _en_cours.is_set(), "histoires": histoires()}


def _boucle():
    while True:
        time.sleep(60)
        try:
            d = charger()
            a = d["auto"]
            if not a["actif"] or d.get("dernier_auto") == date.today().isoformat() or _en_cours.is_set():
                continue
            if datetime.now().strftime("%H:%M") < a["heure"]:
                continue
            _en_cours.set()
            try:
                h = creer(auto=True)
            finally:
                _en_cours.clear()
            if annonceur:
                annonceur(h["titre"], h["contenu"] if a.get("lire") else None)
        except Exception:
            traceback.print_exc()
            time.sleep(1800)                       # (on réessaiera plus tard)


def demarrer():
    threading.Thread(target=_boucle, daemon=True, name="conteur-auto").start()
