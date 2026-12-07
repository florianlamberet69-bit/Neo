"""Les fiches de Néo : l'Espace de travail et Life, rangés par sous-catégories.

Chaque sous-catégorie est décrite par ses champs (nom, type, obligatoire ou non).
Le même code sert à tout : ajouter, modifier, supprimer, lister, faire les totaux.
"""
import csv
import io
import re
import threading
import time
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

from neo import config, memoire
from neo.agenda import FORMAT_DATE, FORMAT_HEURE, JOURS

# Chaque champ : (clé, libellé, type, obligatoire, options)
# Types : texte, long, date, heure, minutes, nombre, euros, choix, case, projet, contact
SECTIONS = {
    "travail": {
        "nom": "Espace de travail",
        "categories": {
            "projets": {"nom": "Projets", "titre": "nom", "champs": [
                ("nom", "Nom", "texte", True, None),
                ("client", "Client", "contact", False, None),
                ("etat", "État", "choix", False, ["en cours", "en pause", "terminé"]),
                ("debut", "Début", "date", False, None),
                ("fin", "Fin", "date", False, None),
                ("description", "Description", "long", False, None),
            ]},
            "heures": {"nom": "Heures", "titre": "description", "champs": [
                ("date", "Date", "date", True, None),
                ("debut", "Début", "heure", True, None),
                ("fin", "Fin", "heure", True, None),
                ("pause", "Pause (min)", "minutes", False, None),
                ("projet", "Projet", "projet", False, None),
                ("description", "Travail fait", "texte", False, None),
            ]},
            "taches": {"nom": "Tâches", "titre": "titre", "champs": [
                ("titre", "Tâche", "texte", True, None),
                ("projet", "Projet", "projet", False, None),
                ("priorite", "Priorité", "choix", False, ["haute", "moyenne", "basse"]),
                ("echeance", "Échéance", "date", False, None),
                ("faite", "Faite", "case", False, None),
            ]},
            "contacts": {"nom": "Contacts", "titre": "nom", "champs": [
                ("nom", "Nom", "texte", True, None),
                ("entreprise", "Entreprise", "texte", False, None),
                ("telephone", "Téléphone", "texte", False, None),
                ("email", "E-mail", "texte", False, None),
                ("notes", "Notes", "long", False, None),
            ]},
            "journal": {"nom": "Journal", "titre": "texte", "champs": [
                ("date", "Date", "date", True, None),
                ("texte", "Ce qui s'est passé", "long", True, None),
                ("projet", "Projet", "projet", False, None),
            ]},
        },
    },
    "life": {
        "nom": "Life",
        "categories": {
            "depenses": {"nom": "Dépenses", "titre": "libelle", "champs": [
                ("date", "Date", "date", True, None),
                ("montant", "Montant (€)", "euros", True, None),
                ("categorie", "Catégorie", "choix", False,
                 ["courses", "carburant", "logement", "factures", "transport", "loisirs", "santé",
                  "vêtements", "cadeaux", "travail", "autre"]),
                ("libelle", "Libellé", "texte", False, None),
                ("paiement", "Paiement", "choix", False, ["carte", "espèces", "virement", "prélèvement", "chèque"]),
                ("pro", "Pro", "case", False, None),
            ]},
            "documents": {"nom": "Documents", "titre": "nom", "champs": [
                ("nom", "Document", "texte", True, None),
                ("type", "Type", "choix", False,
                 ["identité", "véhicule", "logement", "impôts", "banque", "assurance", "santé", "travail", "autre"]),
                ("numero", "Numéro", "texte", False, None),
                ("expiration", "Expire le", "date", False, None),
                ("rangement", "Rangé où", "texte", False, None),
                ("fichier", "Fichier (scan, PDF…)", "fichier", False, None),
                ("notes", "Notes", "long", False, None),
            ]},
            "abonnements": {"nom": "Abonnements", "titre": "nom", "champs": [
                ("nom", "Abonnement", "texte", True, None),
                ("montant", "Montant (€)", "euros", False, None),
                ("frequence", "Fréquence", "choix", False, ["mensuel", "annuel", "trimestriel", "hebdomadaire"]),
                ("prochaine", "Prochaine échéance", "date", False, None),
                ("actif", "Actif", "case", False, None),
            ]},
            "vehicule": {"nom": "Véhicule", "titre": "objet", "champs": [
                ("objet", "Intervention", "texte", True, None),
                ("date", "Date", "date", False, None),
                ("kilometrage", "Kilométrage", "nombre", False, None),
                ("montant", "Montant (€)", "euros", False, None),
                ("prochaine", "Prochaine fois", "date", False, None),
                ("notes", "Notes", "long", False, None),
            ]},
            "sante": {"nom": "Santé", "titre": "objet", "champs": [
                ("objet", "Objet", "texte", True, None),
                ("type", "Type", "choix", False, ["rendez-vous", "traitement", "vaccin", "analyse", "autre"]),
                ("date", "Date", "date", False, None),
                ("praticien", "Praticien", "texte", False, None),
                ("prochaine", "Prochaine fois", "date", False, None),
                ("notes", "Notes", "long", False, None),
            ]},
            # Le suivi de sa vie : ce que Néo suit pour en reparler au bon moment (projets, objectifs, événements…)
            "suivi": {"nom": "Suivi de vie", "titre": "sujet", "champs": [
                ("sujet", "Sujet", "texte", True, None),
                ("type", "Type", "choix", False,
                 ["projet", "objectif", "événement", "habitude", "santé", "souci", "envie", "proche", "autre"]),
                ("etat", "État", "choix", False, ["en cours", "terminé", "abandonné"]),
                ("depuis", "Depuis le", "date", False, None),
                ("prochaine", "À reprendre le", "date", False, None),
                ("point", "Dernier point", "long", False, None),
                ("notes", "Notes", "long", False, None),
            ]},
        },
    },
    "biblio": {
        "nom": "Bibliothèque",
        "categories": {
            "ressources": {"nom": "Documents", "titre": "titre", "champs": [
                ("titre", "Titre", "texte", True, None),
                ("fichier", "Fichier", "fichier", False, None),
                ("type", "Type", "choix", False,
                 ["cours", "manuel", "notice", "contrat", "facture", "plan", "photo", "autre"]),
                ("date", "Date", "date", False, None),
                ("notes", "Notes", "long", False, None),
            ]},
            "liens": {"nom": "Liens & articles", "titre": "titre", "champs": [
                ("titre", "Titre", "texte", True, None),
                ("url", "Adresse", "url", True, None),
                ("theme", "Thème", "texte", False, None),
                ("resume", "Résumé", "long", False, None),
                ("lu", "Lu", "case", False, None),
                ("date", "Ajouté le", "date", False, None),
            ]},
            "livres": {"nom": "Livres", "titre": "titre", "champs": [
                ("titre", "Titre", "texte", True, None),
                ("ecrivain", "Auteur", "texte", False, None),
                ("etat", "État", "choix", False, ["à lire", "en cours", "lu"]),
                ("genre", "Genre", "texte", False, None),
                ("note", "Note (sur 5)", "choix", False, ["1", "2", "3", "4", "5"]),
                ("avis", "Mon avis", "long", False, None),
            ]},
            "histoires": {"nom": "Histoires pour Ange", "titre": "titre", "champs": [
                ("titre", "Titre", "texte", True, None),
                ("date", "Date", "date", False, None),
                ("longueur", "Longueur", "choix", False, ["courte", "moyenne", "longue"]),
                ("personnages", "Personnages", "texte", False, None),
                ("resume", "Résumé", "long", False, None),
                ("contenu", "L'histoire", "long", True, None),
                ("racontee", "Déjà racontée", "case", False, None),
                ("dossier", "Dossier", "texte", False, None),
            ]},
            "recettes": {"nom": "Fiches & recettes", "titre": "titre", "champs": [
                ("titre", "Titre", "texte", True, None),
                ("type", "Type", "choix", False, ["recette", "fiche pratique", "mémo", "autre"]),
                ("ingredients", "Ingrédients / matériel", "long", False, None),
                ("contenu", "Contenu", "long", True, None),
                ("fichier", "Fichier", "fichier", False, None),
                ("tags", "Mots-clés", "texte", False, None),
            ]},
        },
    },
}

# Les dates qui comptent comme "échéances" (Néo te prévient quand elles approchent)
ECHEANCES = {
    ("travail", "taches"): "echeance", ("life", "documents"): "expiration", ("life", "abonnements"): "prochaine",
    ("life", "vehicule"): "prochaine", ("life", "sante"): "prochaine",
}
TAILLES = {"texte": 300, "url": 2000}           # le texte long ("long") n'a pas de limite
TAILLE_FICHIER = 15 * 1024 * 1024        # 15 Mo maximum par fichier joint
NOM_FICHIER = re.compile(r"^[0-9a-f]{8}-[\w.\- ()]{1,80}$")   # ex. « a1b2c3d4-carte grise.pdf »
_verrou = threading.Lock()

# Chaque sous-catégorie → sa section (ex. "heures" → "travail")
SECTION_DE = {c: s for s, d in SECTIONS.items() for c in d["categories"]}


def aide_champs():
    """La liste des champs de chaque sous-catégorie, expliquée à Néo dans la fiche de son outil."""
    formats = {"date": "AAAA-MM-JJ", "heure": "HH:MM", "minutes": "minutes", "euros": "nombre",
               "nombre": "nombre", "case": "true/false", "projet": "id d'un projet", "contact": "id d'un contact",
               "url": "adresse http(s)", "fichier": "joint par Florian depuis l'interface, ne le remplis pas"}
    lignes = []
    for categorie, section in SECTION_DE.items():
        morceaux = []
        for cle, _lib, type_, obligatoire, options in SECTIONS[section]["categories"][categorie]["champs"]:
            detail = " | ".join(options) if options else formats.get(type_)
            morceaux.append(cle + ("*" if obligatoire else "") + (f" ({detail})" if detail else ""))
        lignes.append(f"- {categorie} : " + ", ".join(morceaux))
    return "\n".join(lignes)


# --- Lecture / écriture ---

def _tout():
    donnees = memoire._lire(config.FICHIER_FICHES)
    return donnees if isinstance(donnees, dict) else {}


def _categorie(section, categorie):
    """La description d'une sous-catégorie, ou None si elle n'existe pas."""
    return SECTIONS.get(section, {}).get("categories", {}).get(categorie)


def _liste(donnees, section, categorie):
    return donnees.setdefault(section, {}).setdefault(categorie, [])


def charger(section, categorie):
    liste = _tout().get(section, {}).get(categorie, [])
    if (section, categorie) == ("travail", "taches"):   # à faire d'abord, l'échéance la plus proche en haut
        return sorted(liste, key=lambda f: (bool(f.get("faite")), f.get("echeance") or "9999"))
    cle_tri = next((c[0] for c in _categorie(section, categorie)["champs"] if c[2] == "date"), None)
    if cle_tri:   # les plus récentes d'abord (et les heures de début dans l'ordre)
        liste = sorted(liste, key=lambda f: (f.get(cle_tri, ""), f.get("debut", "")), reverse=True)
    return liste


# --- Vérification des champs ---

def _nombre(valeur, decimal):
    if isinstance(valeur, bool):
        raise ValueError
    if isinstance(valeur, (int, float)):
        n = valeur
    else:
        n = float(str(valeur).replace(",", ".").replace("€", "").replace(" ", ""))
    if n < 0 or n > 10_000_000:
        raise ValueError
    return round(n, 2) if decimal else int(n)


def verifier(section, categorie, champs, complet=True):
    """Nettoie les champs envoyés. Renvoie (champs propres, erreur).
    complet=False : modification (on ne vérifie que les champs fournis, "" efface un champ)."""
    description = _categorie(section, categorie)
    if description is None:
        return None, f"Sous-catégorie inconnue : {section}/{categorie}."
    if not isinstance(champs, dict):
        return None, "Les champs doivent être un objet."
    propres = {}
    donnees = _tout()
    for cle, libelle, type_, obligatoire, options in description["champs"]:
        if cle not in champs:
            if complet and obligatoire:
                return None, f"Le champ « {libelle} » est obligatoire."
            continue
        valeur = champs[cle]
        if valeur is None or (isinstance(valeur, str) and not valeur.strip()):
            if obligatoire:
                return None, f"Le champ « {libelle} » est obligatoire."
            propres[cle] = None                       # effacé
            continue
        try:
            if type_ == "case":
                propres[cle] = valeur is True or str(valeur).lower() in ("true", "oui", "1")
            elif type_ in ("euros", "nombre", "minutes"):
                propres[cle] = _nombre(valeur, type_ == "euros")
            else:
                valeur = str(valeur).strip()
                if type_ == "date":
                    datetime.strptime(valeur, "%Y-%m-%d")
                    if not FORMAT_DATE.match(valeur):
                        raise ValueError
                elif type_ == "heure":
                    if not FORMAT_HEURE.match(valeur):
                        raise ValueError
                elif type_ == "choix":
                    valeur = valeur.lower()
                    if valeur not in options:
                        return None, f"« {libelle} » doit être : {', '.join(options)}."
                elif type_ == "url":
                    if not re.match(r"^https?://[^\s]+$", valeur, re.I):
                        return None, f"« {libelle} » doit commencer par http:// ou https://."
                    if len(valeur) > TAILLES["url"]:
                        return None, f"« {libelle} » est trop long."
                elif type_ == "fichier":
                    if not NOM_FICHIER.match(valeur) or not (config.DOSSIER_FICHIERS / valeur).is_file():
                        return None, f"« {libelle} » : fichier introuvable."
                elif type_ in ("projet", "contact"):
                    cible = "projets" if type_ == "projet" else "contacts"
                    valeur = valeur.strip("[] ")
                    if not any(f["id"] == valeur for f in donnees.get("travail", {}).get(cible, [])):
                        return None, f"« {libelle} » : identifiant introuvable ({valeur})."
                elif type_ != "long" and len(valeur) > TAILLES.get(type_, 300):
                    return None, f"« {libelle} » est trop long."
                propres[cle] = valeur
        except (ValueError, TypeError):
            formats = {"date": "AAAA-MM-JJ", "heure": "HH:MM", "euros": "un montant", "nombre": "un nombre",
                       "minutes": "un nombre de minutes"}
            return None, f"« {libelle} » doit être {formats.get(type_, 'valide')}."
    if not complet and not propres:
        return None, "Aucun champ à modifier."
    return propres, None


# --- Ajouter, modifier, supprimer ---

def ajouter(section, categorie, champs, auteur="florian"):
    propres, erreur = verifier(section, categorie, champs)
    if erreur:
        return None, erreur
    with _verrou:
        donnees = _tout()
        fiche = {"id": uuid.uuid4().hex[:8], **{k: v for k, v in propres.items() if v is not None},
                 "auteur": auteur, "cree": date.today().isoformat()}
        _liste(donnees, section, categorie).append(fiche)
        memoire._ecrire(config.FICHIER_FICHES, donnees)
    return fiche, None


def modifier(section, categorie, identifiant, champs):
    propres, erreur = verifier(section, categorie, champs, complet=False)
    if erreur:
        return None, erreur
    with _verrou:
        donnees = _tout()
        for fiche in _liste(donnees, section, categorie):
            if fiche["id"] == identifiant:
                anciens = _fichiers_de(section, categorie, fiche)
                for cle, valeur in propres.items():
                    if valeur is None:
                        fiche.pop(cle, None)
                    else:
                        fiche[cle] = valeur
                memoire._ecrire(config.FICHIER_FICHES, donnees)
                _effacer_orphelins(anciens, donnees)
                return fiche, None
    return None, "Fiche introuvable : vérifie l'identifiant."


def supprimer(section, categorie, identifiant):
    if _categorie(section, categorie) is None:
        return None
    with _verrou:
        donnees = _tout()
        liste = _liste(donnees, section, categorie)
        for fiche in liste:
            if fiche["id"] == identifiant:
                liste.remove(fiche)
                memoire._ecrire(config.FICHIER_FICHES, donnees)
                _effacer_orphelins(_fichiers_de(section, categorie, fiche), donnees)
                return fiche
    return None


# --- Les fichiers joints (rangés dans data/fichiers/) ---

def enregistrer_fichier(nom, octets):
    """Range un fichier envoyé par l'interface. Renvoie son nom de stockage (ex. « a1b2c3d4-scan.pdf »)."""
    propre = re.sub(r"[^\w.\- ()]", "_", Path(str(nom)).name)[-80:].strip(" .") or "fichier"
    nom_stocke = f"{uuid.uuid4().hex[:8]}-{propre}"
    config.DOSSIER_FICHIERS.mkdir(parents=True, exist_ok=True)
    (config.DOSSIER_FICHIERS / nom_stocke).write_bytes(octets)
    return nom_stocke


def nom_affiche(nom_stocke):
    """« a1b2c3d4-scan.pdf » → « scan.pdf »."""
    return nom_stocke[9:] if nom_stocke and NOM_FICHIER.match(nom_stocke) else nom_stocke


def _fichiers_de(section, categorie, fiche):
    return [fiche.get(c[0]) for c in _categorie(section, categorie)["champs"] if c[2] == "fichier" and fiche.get(c[0])]


def _references(donnees):
    """Tous les fichiers utilisés par au moins une fiche."""
    refs = set()
    for section, d in SECTIONS.items():
        for categorie in d["categories"]:
            for f in donnees.get(section, {}).get(categorie, []):
                refs.update(_fichiers_de(section, categorie, f))
    return refs


def _effacer_orphelins(noms, donnees):
    refs = _references(donnees)
    for nom in noms:
        if nom not in refs and NOM_FICHIER.match(nom):
            try:
                (config.DOSSIER_FICHIERS / nom).unlink(missing_ok=True)
            except OSError:          # fichier ouvert ailleurs : il sera effacé au prochain démarrage
                pass


def nettoyer_fichiers():
    """Au démarrage : efface les fichiers envoyés depuis plus d'un jour mais jamais rattachés à une fiche."""
    if not config.DOSSIER_FICHIERS.is_dir():
        return
    refs = _references(_tout())
    for chemin in config.DOSSIER_FICHIERS.iterdir():
        if chemin.is_file() and chemin.name not in refs and time.time() - chemin.stat().st_mtime > 86400:
            try:
                chemin.unlink(missing_ok=True)
            except OSError:
                pass


# --- Les calculs ---

def duree_minutes(f):
    """Durée d'une fiche d'heures, pause déduite (gère le travail qui passe minuit)."""
    try:
        debut = datetime.strptime(f["debut"], "%H:%M")
        fin = datetime.strptime(f["fin"], "%H:%M")
    except (KeyError, ValueError):
        return 0
    minutes = (fin - debut).seconds // 60        # .seconds : toujours positif, même après minuit
    return max(0, minutes - int(f.get("pause") or 0))


def heures_texte(minutes):
    return f"{minutes // 60}h{minutes % 60:02d}"


def statistiques(section, categorie, aujourdhui=None):
    """Les totaux affichés en haut de chaque sous-catégorie."""
    aujourdhui = aujourdhui or date.today()
    liste = charger(section, categorie)
    if (section, categorie) == ("travail", "heures"):
        lundi = aujourdhui - timedelta(days=aujourdhui.weekday())
        jour = semaine = mois = 0
        for f in liste:
            m, d = duree_minutes(f), f.get("date", "")
            jour += m if d == aujourdhui.isoformat() else 0
            semaine += m if lundi.isoformat() <= d <= aujourdhui.isoformat() else 0
            mois += m if d[:7] == aujourdhui.isoformat()[:7] else 0
        return {"Aujourd'hui": heures_texte(jour), "Cette semaine": heures_texte(semaine),
                "Ce mois": heures_texte(mois)}
    if (section, categorie) == ("life", "depenses"):
        ce_mois = [f for f in liste if f.get("date", "")[:7] == aujourdhui.isoformat()[:7]]
        total = sum(f.get("montant", 0) for f in ce_mois)
        par_cat = {}
        for f in ce_mois:
            par_cat[f.get("categorie", "autre")] = par_cat.get(f.get("categorie", "autre"), 0) + f.get("montant", 0)
        stats = {"Ce mois": euros(total)}
        for cat, montant in sorted(par_cat.items(), key=lambda x: -x[1])[:3]:
            stats[cat.capitalize()] = euros(montant)
        return stats
    if (section, categorie) == ("life", "abonnements"):
        par_mois = {"mensuel": 1, "annuel": 1 / 12, "trimestriel": 1 / 3, "hebdomadaire": 52 / 12}
        total = sum(f.get("montant", 0) * par_mois.get(f.get("frequence", "mensuel"), 1)
                    for f in liste if f.get("actif", True))
        return {"Coût par mois": euros(total), "Coût par an": euros(total * 12)}
    if (section, categorie) == ("travail", "taches"):
        restantes = [f for f in liste if not f.get("faite")]
        retard = [f for f in restantes if f.get("echeance") and f["echeance"] < aujourdhui.isoformat()]
        return {"À faire": str(len(restantes)), "En retard": str(len(retard))}
    if (section, categorie) == ("travail", "projets"):
        return {"En cours": str(sum(1 for f in liste if f.get("etat", "en cours") == "en cours"))}
    if (section, categorie) == ("biblio", "livres"):
        return {e.capitalize(): str(sum(1 for f in liste if f.get("etat", "à lire") == e))
                for e in ("à lire", "en cours", "lu")}
    if (section, categorie) == ("biblio", "liens"):
        return {"Liens": str(len(liste)), "Non lus": str(sum(1 for f in liste if not f.get("lu")))}
    return {"Fiches": str(len(liste))}


def details_projets():
    """Pour chaque projet : heures passées et tâches restantes."""
    heures = charger("travail", "heures")
    taches = charger("travail", "taches")
    return {p["id"]: {"heures": heures_texte(sum(duree_minutes(h) for h in heures if h.get("projet") == p["id"])),
                      "taches": sum(1 for t in taches if t.get("projet") == p["id"] and not t.get("faite"))}
            for p in charger("travail", "projets")}


def euros(montant):
    return f"{montant:,.2f} €".replace(",", " ").replace(".", ",")


def suivis_a_reprendre(aujourdhui=None):
    """Le suivi de vie : (sujets dont la date « à reprendre » est arrivée, sujets suivis en cours)."""
    aujourdhui = (aujourdhui or date.today()).isoformat()
    en_cours = [f for f in charger("life", "suivi") if f.get("etat", "en cours") == "en cours"]
    dus = [f for f in en_cours if f.get("prochaine") and f["prochaine"] <= aujourdhui]
    return sorted(dus, key=lambda f: f["prochaine"]), en_cours


def echeances(jours=30, aujourdhui=None):
    """Ce qui arrive bientôt (ou est déjà dépassé) : documents, abonnements, véhicule, santé, tâches."""
    aujourdhui = aujourdhui or date.today()
    limite = (aujourdhui + timedelta(days=jours)).isoformat()
    resultat = []
    for (section, categorie), cle in ECHEANCES.items():
        titre = _categorie(section, categorie)["titre"]
        for f in charger(section, categorie):
            quand = f.get(cle)
            if not quand or quand > limite or f.get("faite") or f.get("actif") is False:
                continue
            resultat.append({"date": quand, "texte": f"{_categorie(section, categorie)['nom']} : {f.get(titre, '?')}",
                             "depasse": quand < aujourdhui.isoformat(), "section": section, "categorie": categorie})
    return sorted(resultat, key=lambda e: e["date"])


# --- Textes pour Néo et export ---

def _nom_lie(type_, identifiant, donnees):
    cible = "projets" if type_ == "projet" else "contacts"
    for f in donnees.get("travail", {}).get(cible, []):
        if f["id"] == identifiant:
            return f.get("nom", identifiant)
    return identifiant


def decrire(section, categorie, f, donnees=None):
    """Une fiche en une ligne lisible, ex. « [a1b2c3d4] lundi 07/12/2026 · 08:00-12:00 (4h00) · Projet : X »."""
    donnees = donnees if donnees is not None else _tout()
    morceaux = []
    for cle, libelle, type_, _obl, _opt in _categorie(section, categorie)["champs"]:
        v = f.get(cle)
        if v is None or v == "":
            continue
        if type_ == "date":
            d = date.fromisoformat(v)
            v = f"{JOURS[d.weekday()]} {d.strftime('%d/%m/%Y')}"
        elif type_ == "euros":
            v = euros(v)
        elif type_ == "case":
            v = "oui" if v else "non"
        elif type_ in ("projet", "contact"):
            v = _nom_lie(type_, v, donnees)
        elif type_ == "fichier":
            v = nom_affiche(v)
        morceaux.append(f"{libelle} : {v}")
    if (section, categorie) == ("travail", "heures"):
        morceaux.append(f"Durée : {heures_texte(duree_minutes(f))}")
    return f"[{f['id']}] " + " · ".join(morceaux)


def lister_texte(section, categorie, depuis=None, jusqua=None, limite=60):
    """Ce que Néo lit quand il consulte une sous-catégorie."""
    description = _categorie(section, categorie)
    cle_date = next((c[0] for c in description["champs"] if c[2] == "date"), None)
    liste = charger(section, categorie)
    if cle_date and (depuis or jusqua):
        liste = [f for f in liste if (not depuis or f.get(cle_date, "") >= depuis)
                 and (not jusqua or f.get(cle_date, "9999") <= jusqua)]
    donnees = _tout()
    lignes = [decrire(section, categorie, f, donnees) for f in liste[:limite]]
    entete = f"{SECTIONS[section]['nom']} › {description['nom']} : {len(liste)} fiche(s)"
    if (section, categorie) == ("travail", "heures") and liste:
        entete += f", total {heures_texte(sum(duree_minutes(f) for f in liste))}"
    if (section, categorie) == ("life", "depenses") and liste:
        entete += f", total {euros(sum(f.get('montant', 0) for f in liste))}"
    totaux = " · ".join(f"{k} : {v}" for k, v in statistiques(section, categorie).items())
    return "\n".join([entete, totaux] + (lignes or ["(aucune fiche)"]))


def exporter_csv(section, categorie):
    """Un fichier CSV lisible par Excel (séparateur ;, accents conservés)."""
    description = _categorie(section, categorie)
    donnees = _tout()
    sortie = io.StringIO()
    ecrivain = csv.writer(sortie, delimiter=";")
    colonnes = [c for c in description["champs"]]
    entetes = [c[1] for c in colonnes] + (["Durée (h)"] if (section, categorie) == ("travail", "heures") else [])
    ecrivain.writerow(entetes)
    for f in charger(section, categorie):
        ligne = []
        for cle, _lib, type_, _o, _opt in colonnes:
            v = f.get(cle, "")
            if type_ in ("projet", "contact") and v:
                v = _nom_lie(type_, v, donnees)
            elif type_ == "euros" and v != "":
                v = f"{v:.2f}".replace(".", ",")
            elif type_ == "case":
                v = "oui" if v else "non"
            elif type_ == "fichier" and v:
                v = nom_affiche(v)
            ligne.append(v)
        if (section, categorie) == ("travail", "heures"):
            ligne.append(f"{duree_minutes(f) / 60:.2f}".replace(".", ","))
        ecrivain.writerow(ligne)
    return "﻿" + sortie.getvalue()          # le BOM au début : Excel reconnaît les accents


def schema():
    """La description de toutes les sections, pour que l'interface fabrique ses formulaires."""
    return {s: {"nom": d["nom"], "categories": {
        c: {"nom": cd["nom"], "titre": cd["titre"],
            "champs": [{"cle": k, "libelle": l, "type": t, "obligatoire": o, "options": opt}
                       for k, l, t, o, opt in cd["champs"]]}
        for c, cd in d["categories"].items()}} for s, d in SECTIONS.items()}
