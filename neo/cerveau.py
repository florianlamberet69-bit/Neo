"""Le cerveau de Néo : discute avec Claude et lui donne des outils (mémoire, recherche web)."""
from datetime import datetime

import anthropic

from neo import config, evenements, memoire, personnalite

# La fiche "rubrique", commune aux outils memoriser et classer
_RUBRIQUE = {
    "type": "string",
    "description": "Une rubrique courte, en minuscules, en un ou deux mots : famille, amis, travail, "
                   "santé, goûts, loisirs, projets, maison, argent... "
                   "Réutilise une rubrique qui existe déjà quand c'est possible.",
}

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

    return {**resultat, "is_error": True, "content": f"Outil inconnu : {bloc.name}"}


def repondre(conversation, souvenirs, vocal=False):
    """Envoie la conversation à Claude, exécute ses outils si besoin, et renvoie sa réponse."""
    # Le "client" est l'objet qui sait parler à l'API Claude.
    # Il trouve tout seul ta clé (chargée depuis .env par config.py).
    client = anthropic.Anthropic()

    # On ajoute à la personnalité la date du jour et ce que Néo sait sur Florian
    maintenant = datetime.now()
    systeme = personnalite.SYSTEME
    systeme += f"\n\nNous sommes le {maintenant.strftime('%d/%m/%Y')}, il est {maintenant.strftime('%H:%M')}."
    if souvenirs:
        systeme += "\n\nCe que tu sais sur Florian :\n" + "\n".join(
            f"- {s['texte']}  [rubrique : {s['rubrique']}]" for s in souvenirs)
    if vocal:
        systeme += personnalite.CONSIGNES_VOCALES   # réponses adaptées à l'oral

    # Copie de la conversation : les étapes "outil" servent pendant cette réponse,
    # mais on ne les garde pas dans l'historique (seul le texte final est sauvegardé)
    messages = list(conversation)
    textes = []
    sources = {}   # les pages web citées par Néo (adresse → titre)

    for _ in range(MAX_ETAPES):
        # "stream" = la réponse arrive morceau par morceau, comme quelqu'un qui tape
        with client.beta.messages.stream(
            model=config.MODELE,
            max_tokens=config.MAX_TOKENS,
            output_config={"effort": config.EFFORT},
            # Si Claude refuse une demande, un autre modèle prend le relais
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=systeme,                    # la personnalité + la date + les souvenirs
            tools=OUTILS + [RECHERCHE_WEB],    # nos outils + la recherche web
            messages=messages,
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
