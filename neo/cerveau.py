"""Le cerveau de Néo : discute avec Claude et lui donne des outils (mémoire, recherche web)."""
from datetime import datetime

import anthropic

from neo import agenda, config, consommation, evenements, fiches, memoire, meteo, pc, personnalite

# La fiche "rubrique", commune aux outils memoriser et classer
_RUBRIQUE = {
    "type": "string",
    "description": "Une rubrique courte, en minuscules, en un ou deux mots : famille, amis, travail, "
                   "santé, goûts, loisirs, projets, maison, argent... "
                   "Réutilise une rubrique qui existe déjà quand c'est possible.",
}

# Les fiches communes aux outils de l'agenda
_CHAMPS_RDV = {
    "titre": {"type": "string", "description": "Ce qui est prévu, ex. « Garage », « Anniversaire de Thomas »."},
    "date": {"type": "string", "description": "La date au format AAAA-MM-JJ (calcule-la à partir de la date du jour)."},
    "heure": {"type": "string", "description": "Heure de début HH:MM (sur 24 h). Laisse vide pour toute la journée."},
    "fin": {"type": "string", "description": "Heure de fin HH:MM, si elle est connue."},
    "lieu": {"type": "string", "description": "Le lieu, s'il est connu."},
}
_ID_RDV = {"type": "string", "description": "L'identifiant du rendez-vous, entre crochets dans l'agenda (ex. a1b2c3d4)."}

# La "fiche" de l'outil : Claude la lit pour savoir que l'outil existe et quand s'en servir
OUTILS = [
    {
        "name": "memoriser",
        "description": (
            "Enregistre un fait durable et important sur Florian dans ta mémoire permanente "
            "(proches, goûts, projets, dates importantes, travail...). "
            "N'enregistre pas les détails passagers ni ce que tu sais déjà."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "fait": {
                    "type": "string",
                    "description": "Le fait en une phrase courte, ex. « Florian a un chat nommé Pixel ».",
                },
                "origine": {
                    "type": "string",
                    "enum": ["florian", "neo"],
                    "description": "« florian » si Florian t'a explicitement demandé de retenir ça, "
                                   "« neo » si c'est toi qui décides de le retenir.",
                },
                "rubrique": _RUBRIQUE,
            },
            "required": ["fait", "origine", "rubrique"],
        },
    },
    {
        "name": "oublier",
        "description": (
            "Supprime de ta mémoire permanente un souvenir sur Florian devenu faux ou dépassé, "
            "ou que Florian te demande d'oublier. "
            "Pour corriger un souvenir : oublie l'ancien, puis mémorise le nouveau."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "souvenir": {
                    "type": "string",
                    "description": "Le souvenir à supprimer, recopié exactement comme dans « Ce que tu sais "
                                   "sur Florian », sans l'étiquette [rubrique : ...].",
                }
            },
            "required": ["souvenir"],
        },
    },
    {
        "name": "classer",
        "description": (
            "Range un souvenir existant dans une rubrique, ou change sa rubrique. Utilise-le quand "
            "Florian te demande de ranger ou de réorganiser ses souvenirs, ou pour classer "
            "les souvenirs « non classé »."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "souvenir": {
                    "type": "string",
                    "description": "Le souvenir, recopié exactement comme dans « Ce que tu sais sur "
                                   "Florian », sans l'étiquette [rubrique : ...].",
                },
                "rubrique": _RUBRIQUE,
            },
            "required": ["souvenir", "rubrique"],
        },
    },
    {
        "name": "noter",
        "description": (
            "Ajoute une note dans le bloc-notes partagé avec Florian (courses, idée, chose à faire, "
            "info à garder sous la main). Utilise-le quand Florian te demande de noter quelque chose. "
            "Ce n'est pas ta mémoire : pour un fait durable sur Florian, utilise « memoriser »."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {"texte": {"type": "string", "description": "Le contenu de la note."}},
            "required": ["texte"],
        },
    },
    {
        "name": "supprimer_note",
        "description": "Supprime une note du bloc-notes, quand Florian te le demande.",
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string",
                       "description": "L'identifiant de la note, entre crochets dans le bloc-notes (ex. a1b2c3d4)."},
            },
            "required": ["id"],
        },
    },
    {
        "name": "ajouter_evenement",
        "description": "Ajoute un rendez-vous ou un événement dans l'agenda de Florian.",
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": _CHAMPS_RDV, "required": ["titre", "date"]},
    },
    {
        "name": "modifier_evenement",
        "description": ("Modifie un rendez-vous existant (le déplacer, changer l'heure, le lieu...). "
                        "Ne remplis que les champs à changer ; une valeur vide efface le champ."),
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": {"id": _ID_RDV, **_CHAMPS_RDV}, "required": ["id"]},
    },
    {
        "name": "supprimer_evenement",
        "description": "Supprime un rendez-vous de l'agenda, quand Florian le demande.",
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": {"id": _ID_RDV}, "required": ["id"]},
    },
    {
        "name": "meteo",
        "description": (
            "Donne la météo précise (Météo-France quand c'est possible) : maintenant, les 8 prochains jours, "
            "ou un jour heure par heure avec gel, rosée, pluie en mm, vent, direction et rafales. "
            "Utilise-le pour toute question de météo, plutôt que la recherche web. "
            "Sans lieu, c'est la position actuelle de Florian."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "lieu": {"type": "string", "description": "Une ville, ex. « Lyon ». Vide = position actuelle de Florian."},
                "date": {"type": "string", "description": "Un jour AAAA-MM-JJ pour le détail heure par heure. "
                                                          "Vide = résumé des 8 prochains jours."},
            },
        },
    },
    {
        "name": "pc",
        "description": (
            "Contrôle le PC de Florian : ouvrir une appli ou un site, régler le son et la musique, "
            "lire les infos (batterie, disque, mémoire), verrouiller, mettre en veille, éteindre, redémarrer. "
            "Veille, éteindre et redémarrer demandent la confirmation de Florian : l'outil te le dira."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(pc.ACTIONS)},
                "cible": {"type": "string", "enum": list(pc.OUVRABLES),
                          "description": "Pour « ouvrir » : l'appli ou le site."},
                "crans": {"type": "integer", "minimum": 1, "maximum": 25,
                          "description": "Pour le volume : nombre de crans de 2 % (5 par défaut = 10 %)."},
                "confirme": {"type": "boolean",
                             "description": "true seulement si Florian vient de répondre oui à ta demande de confirmation."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "fiches",
        "description": (
            "Gère l'Espace de travail (projets, heures, tâches, contacts, journal) et Life (dépenses, "
            "documents administratifs, abonnements, véhicule, santé) et la Bibliothèque (ressources = documents, "
            "liens & articles, livres, recettes = fiches & recettes) de Florian : lister, ajouter, modifier, "
            "supprimer une fiche. Pour une question (« combien d'heures cette semaine ? »), utilise « lister » "
            "avec les dates. Les champs de chaque sous-catégorie (* = obligatoire) :\n" + fiches.aide_champs()
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lister", "ajouter", "modifier", "supprimer"]},
                "categorie": {"type": "string", "enum": list(fiches.SECTION_DE)},
                "id": {"type": "string", "description": "Pour modifier / supprimer : l'identifiant entre crochets."},
                "champs": {"type": "object",
                           "description": "Pour ajouter / modifier : les champs, ex. {\"date\": \"2026-12-07\", "
                                          "\"debut\": \"08:00\"}. En modification, une valeur vide efface le champ."},
                "depuis": {"type": "string", "description": "Pour lister : date de début AAAA-MM-JJ (facultatif)."},
                "jusqua": {"type": "string", "description": "Pour lister : date de fin AAAA-MM-JJ (facultatif)."},
            },
            "required": ["action", "categorie"],
        },
    },
]

# Outil "serveur" : la recherche web est faite directement chez Anthropic
RECHERCHE_WEB = {
    "type": "web_search_20260209",
    "name": "web_search",
    "max_uses": 5,   # au maximum 5 recherches par réponse (pour limiter le coût)
    "user_location": {"type": "approximate", "country": "FR", "timezone": "Europe/Paris"},
}

# Sécurité : nombre maximum d'allers-retours avec les outils pour une seule réponse
MAX_ETAPES = 5


def _lire_texte(bloc, champ):
    """Récupère un champ texte non vide dans la demande de Claude (ou None si invalide)."""
    valeur = bloc.input.get(champ) if isinstance(bloc.input, dict) else None
    if isinstance(valeur, str) and valeur.strip():
        return valeur.strip()
    return None


def _liste_souvenirs():
    """La liste exacte des souvenirs, renvoyée à Claude quand il n'a pas trouvé le bon."""
    actuels = memoire.charger_souvenirs()
    liste = "\n".join(f"- {s}" for s in actuels) if actuels else "(aucun souvenir)"
    return f"Souvenirs actuels :\n{liste}"


def _outil_agenda(bloc, resultat):
    """Exécute les 3 outils de l'agenda."""
    entree = bloc.input if isinstance(bloc.input, dict) else {}
    identifiant = str(entree.get("id", "")).strip("[] ")
    if bloc.name == "ajouter_evenement":
        rdv, erreur = agenda.ajouter(entree, "neo")
    elif bloc.name == "modifier_evenement":
        rdv, erreur = agenda.modifier(identifiant, entree)
    else:
        rdv = agenda.supprimer(identifiant)
        erreur = None if rdv else "Rendez-vous introuvable : vérifie l'identifiant entre crochets."
    if erreur:
        return {**resultat, "is_error": True, "content": erreur}
    action = {"ajouter_evenement": "ajoute", "modifier_evenement": "modifie", "supprimer_evenement": "supprime"}
    evenements.emettre("agenda_" + action[bloc.name], texte=agenda.decrire(rdv))
    return {**resultat, "content": f"C'est fait : {agenda.decrire(rdv)}"}


def _outil_meteo(bloc, resultat):
    """Exécute l'outil météo."""
    lieu, jour = _lire_texte(bloc, "lieu"), _lire_texte(bloc, "date")
    if jour and not agenda.FORMAT_DATE.match(jour):
        return {**resultat, "is_error": True, "content": "La date doit être au format AAAA-MM-JJ."}
    try:
        if lieu:
            trouve = meteo.trouver_lieu(lieu)
            if trouve is None:
                return {**resultat, "is_error": True, "content": f"Je ne trouve pas le lieu « {lieu} »."}
            lat, lon, nom = trouve
        elif meteo.position_actuelle:
            lat, lon, ville = meteo.position_actuelle
            nom = f"{ville or 'ville inconnue'} (position actuelle de Florian)"
        else:
            return {**resultat, "is_error": True,
                    "content": "La position de Florian est inconnue (fenêtre Météo fermée) : demande-lui sa ville."}
        texte = meteo.resume(lat, lon, nom, jour)
    except (OSError, ValueError, KeyError) as erreur:      # pas d'internet, réponse inattendue...
        return {**resultat, "is_error": True, "content": f"Météo indisponible : {erreur}"}
    if texte is None:
        return {**resultat, "is_error": True, "content": "Pas de prévision pour cette date (8 jours maximum)."}
    evenements.emettre("meteo_consultee", lieu=nom)
    return {**resultat, "content": texte}


def _outil_fiches(bloc, resultat):
    """Exécute l'outil des fiches (Espace de travail et Life)."""
    entree = bloc.input if isinstance(bloc.input, dict) else {}
    action, categorie = entree.get("action"), entree.get("categorie")
    section = fiches.SECTION_DE.get(categorie)
    if section is None or action not in ("lister", "ajouter", "modifier", "supprimer"):
        return {**resultat, "is_error": True, "content": f"Action ou sous-catégorie invalide : {entree!r}."}
    identifiant = str(entree.get("id", "")).strip("[] ")
    if action == "lister":
        depuis, jusqua = entree.get("depuis") or None, entree.get("jusqua") or None
        for d in (depuis, jusqua):
            if d is not None and (not isinstance(d, str) or not agenda.FORMAT_DATE.match(d)):
                return {**resultat, "is_error": True, "content": "Les dates doivent être au format AAAA-MM-JJ."}
        return {**resultat, "content": fiches.lister_texte(section, categorie, depuis, jusqua)}
    if action == "ajouter":
        fiche, erreur = fiches.ajouter(section, categorie, entree.get("champs"), "neo")
    elif action == "modifier":
        fiche, erreur = fiches.modifier(section, categorie, identifiant, entree.get("champs"))
    else:
        fiche = fiches.supprimer(section, categorie, identifiant)
        erreur = None if fiche else "Fiche introuvable : vérifie l'identifiant entre crochets (liste d'abord)."
    if erreur:
        return {**resultat, "is_error": True, "content": erreur}
    nom = fiches.SECTIONS[section]["categories"][categorie]["nom"]
    titre = fiche.get(fiches.SECTIONS[section]["categories"][categorie]["titre"]) or fiche.get("date", "")
    evenements.emettre("fiche_" + {"ajouter": "ajoutee", "modifier": "modifiee", "supprimer": "supprimee"}[action],
                       texte=f"{nom} : {titre}".strip(" :"))
    evenements.emettre("fiches_modifiees", section=section, categorie=categorie)
    return {**resultat, "content": f"C'est fait : {fiches.decrire(section, categorie, fiche)}"}


def _executer_outil(bloc):
    """Exécute l'outil demandé par Claude et prépare le compte rendu à lui renvoyer."""
    resultat = {"type": "tool_result", "tool_use_id": bloc.id}

    if bloc.name == "memoriser":
        fait = _lire_texte(bloc, "fait")
        if fait is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut un champ 'fait' avec du texte."}
        origine = bloc.input.get("origine")
        if origine not in ("florian", "neo"):
            origine = "neo"            # valeur absente ou bizarre : on considère que c'est Néo
        memoire.ajouter_souvenir(fait, origine, _lire_texte(bloc, "rubrique"))
        evenements.emettre("souvenir_ajoute", fait=fait, origine=origine)
        return {**resultat, "content": "C'est enregistré."}

    if bloc.name == "oublier":
        souvenir = _lire_texte(bloc, "souvenir")
        if souvenir is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut un champ 'souvenir' avec du texte."}
        if memoire.retirer_souvenir(souvenir):
            evenements.emettre("souvenir_oublie", souvenir=souvenir)
            return {**resultat, "content": "C'est oublié."}
        # Pas trouvé : on renvoie la liste exacte pour que Claude puisse réessayer
        return {**resultat, "is_error": True,
                "content": f"Souvenir introuvable, rien n'a été supprimé. {_liste_souvenirs()}"}

    if bloc.name == "classer":
        souvenir, rubrique = _lire_texte(bloc, "souvenir"), _lire_texte(bloc, "rubrique")
        if souvenir is None or rubrique is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut 'souvenir' et 'rubrique'."}
        nouvelle = memoire.classer_souvenir(souvenir, rubrique)
        if nouvelle:
            evenements.emettre("souvenir_classe", souvenir=souvenir, rubrique=nouvelle)
            return {**resultat, "content": f"C'est rangé dans « {nouvelle} »."}
        return {**resultat, "is_error": True,
                "content": f"Souvenir introuvable, rien n'a été rangé. {_liste_souvenirs()}"}

    if bloc.name == "noter":
        texte = _lire_texte(bloc, "texte")
        if texte is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut un champ 'texte'."}
        memoire.ajouter_note(texte, "neo")
        evenements.emettre("note_ajoutee", texte=texte)
        return {**resultat, "content": "C'est noté."}

    if bloc.name == "supprimer_note":
        identifiant = _lire_texte(bloc, "id")
        note = memoire.supprimer_note(identifiant.strip("[] ")) if identifiant else None
        if note is None:
            return {**resultat, "is_error": True,
                    "content": "Note introuvable : vérifie l'identifiant entre crochets dans le bloc-notes."}
        evenements.emettre("note_supprimee", texte=note["texte"])
        return {**resultat, "content": "Note supprimée."}

    if bloc.name in ("ajouter_evenement", "modifier_evenement", "supprimer_evenement"):
        return _outil_agenda(bloc, resultat)

    if bloc.name == "meteo":
        return _outil_meteo(bloc, resultat)

    if bloc.name == "fiches":
        return _outil_fiches(bloc, resultat)

    if bloc.name == "pc":
        entree = bloc.input if isinstance(bloc.input, dict) else {}
        texte, erreur = pc.executer(entree.get("action"), entree.get("cible"),
                                    entree.get("crans"), entree.get("confirme") is True)
        if erreur:
            return {**resultat, "is_error": True, "content": erreur}
        evenements.emettre("pc_action", texte=texte.splitlines()[0] if entree.get("action") != "infos" else "infos lues")
        return {**resultat, "content": texte}

    return {**resultat, "is_error": True, "content": f"Outil inconnu : {bloc.name}"}


def repondre(conversation, souvenirs, vocal=False):
    """Envoie la conversation à Claude, exécute ses outils si besoin, et renvoie sa réponse."""
    # Le "client" est l'objet qui sait parler à l'API Claude.
    # Il trouve tout seul ta clé (chargée depuis .env par config.py).
    client = anthropic.Anthropic()
    pc.nouveau_tour()            # un nouveau message de Florian (sert aux confirmations)

    # On ajoute à la personnalité la date du jour et ce que Néo sait sur Florian
    maintenant = datetime.now()
    systeme = personnalite.SYSTEME
    systeme += (f"\n\nNous sommes le {agenda.JOURS[maintenant.weekday()]} {maintenant.strftime('%d/%m/%Y')}, "
                f"il est {maintenant.strftime('%H:%M')}.")
    if souvenirs:
        systeme += "\n\nCe que tu sais sur Florian :\n" + "\n".join(
            f"- {s['texte']}  [rubrique : {s['rubrique']}]" for s in souvenirs)
    notes = memoire.charger_notes()[-50:]   # les 50 notes les plus récentes
    if notes:
        systeme += "\n\nLe bloc-notes partagé avec Florian :\n" + "\n".join(
            f"- [{n['id']}] {n['texte']}" for n in notes)
    rdv = agenda.a_venir(60)
    if rdv:
        systeme += "\n\nL'agenda de Florian (60 prochains jours) :\n" + "\n".join(
            f"- [{e['id']}] {agenda.decrire(e)}" for e in rdv)
    projets = [p for p in fiches.charger("travail", "projets") if p.get("etat", "en cours") != "terminé"]
    if projets:
        systeme += "\n\nLes projets en cours de Florian (identifiant à utiliser dans le champ « projet ») :\n" + \
            "\n".join(f"- [{p['id']}] {p['nom']}" for p in projets)
    contacts = fiches.charger("travail", "contacts")[:40]
    if contacts:
        systeme += "\n\nSes contacts (identifiant pour le champ « client ») :\n" + \
            "\n".join(f"- [{c['id']}] {c['nom']}" for c in contacts)
    bientot = fiches.echeances(30)
    if bientot:
        systeme += "\n\nÉchéances dans les 30 jours (signale-les à Florian au début d'une conversation, " \
                   "sans te répéter) :\n" + "\n".join(
                       f"- {e['date']} {e['texte']}" + (" (DÉPASSÉE)" if e["depasse"] else "") for e in bientot)
    if vocal:
        systeme += personnalite.CONSIGNES_VOCALES   # réponses adaptées à l'oral

    # Copie de la conversation : les étapes "outil" servent pendant cette réponse,
    # mais on ne les garde pas dans l'historique (seul le texte final est sauvegardé)
    messages = list(conversation)
    textes = []
    sources = {}   # les pages web citées par Néo (adresse → titre)

    # L'IA choisie dans l'interface, et ses réglages
    modele = consommation.modele_actuel()
    reglages = {}
    recherche_web = RECHERCHE_WEB
    if modele == "claude-haiku-5-5":
        # Haiku : pas de modèle de secours, et seulement l'ancienne version de la recherche web
        recherche_web = {**RECHERCHE_WEB, "type": "web_search_20250305"}
    else:
        # Si Claude refuse une demande, un autre modèle prend le relais
        reglages = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}

    for _ in range(MAX_ETAPES):
        # "stream" = la réponse arrive morceau par morceau, comme quelqu'un qui tape
        with client.beta.messages.stream(
            model=modele,
            max_tokens=config.MAX_TOKENS,
            output_config={"effort": config.EFFORT},
            system=systeme,                    # la personnalité + la date + les souvenirs
            tools=OUTILS + [recherche_web],    # nos outils + la recherche web
            messages=messages,
            **reglages,
        ) as stream:
            for evenement in stream:
                # Un morceau de texte arrive → on l'annonce
                if evenement.type == "text":
                    evenements.emettre("texte", morceau=evenement.text)
                # Claude lance une recherche web → on l'annonce
                # (on vérifie le nom : d'autres outils serveur peuvent tourner en coulisses)
                elif (evenement.type == "content_block_start"
                      and evenement.content_block.type == "server_tool_use"
                      and getattr(evenement.content_block, "name", None) == "web_search"):
                    evenements.emettre("recherche_debut")
            reponse = stream.get_final_message()

        # On compte les tokens (au nom du modèle qui a vraiment répondu, en cas de relais)
        servi = getattr(reponse, "model", None)
        consommation.enregistrer(servi if servi in config.MODELES else modele, reponse.usage)
        evenements.emettre("consommation")

        morceaux = []
        for bloc in reponse.content:
            # On annonce ce que Néo a cherché sur le web (ex. "météo Paris demain")
            if bloc.type == "server_tool_use" and isinstance(bloc.input, dict) and bloc.input.get("query"):
                evenements.emettre("recherche", requete=bloc.input["query"])
            if bloc.type == "text":
                morceaux.append(bloc.text)
                # On note les pages web citées dans ce morceau de texte
                for citation in getattr(bloc, "citations", None) or []:
                    url = getattr(citation, "url", None)
                    if url:
                        sources.setdefault(url, getattr(citation, "title", None) or url)
        textes.append("".join(morceaux))

        # La recherche a pris du temps : le serveur fait une pause, on le relance
        if reponse.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": reponse.content})
            continue

        # Claude n'a pas demandé d'outil → sa réponse est terminée
        if reponse.stop_reason != "tool_use":
            break

        # Claude a demandé un outil : on lui rend sa demande + le résultat, et il continue
        messages.append({"role": "assistant", "content": reponse.content})
        messages.append({"role": "user", "content": [
            _executer_outil(bloc) for bloc in reponse.content if bloc.type == "tool_use"
        ]})

    evenements.emettre("fin_reponse")

    # On annonce les sources web (5 maximum)
    if sources:
        evenements.emettre("sources", liste=[(titre, url) for url, titre in list(sources.items())[:5]])

    if reponse.stop_reason == "refusal":
        evenements.emettre("avertissement", message="Néo a refusé de répondre à cette demande.")
    elif reponse.stop_reason == "max_tokens":
        evenements.emettre("avertissement", message="La réponse a été coupée car elle était trop longue.")

    return "\n".join(t for t in textes if t.strip())
