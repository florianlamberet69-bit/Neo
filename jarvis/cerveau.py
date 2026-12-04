"""Le cerveau de JARVIS : discute avec Claude et lui donne des outils (ici : la mémoire)."""
import anthropic

from jarvis import config, memoire, personnalite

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
                }
            },
            "required": ["fait"],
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
                    "description": "Le souvenir à supprimer, recopié exactement comme dans « Ce que tu sais sur Florian ».",
                }
            },
            "required": ["souvenir"],
        },
    },
]

# Sécurité : nombre maximum d'allers-retours avec les outils pour une seule réponse
MAX_ETAPES = 5


def _lire_texte(bloc, champ):
    """Récupère un champ texte non vide dans la demande de Claude (ou None si invalide)."""
    valeur = bloc.input.get(champ) if isinstance(bloc.input, dict) else None
    if isinstance(valeur, str) and valeur.strip():
        return valeur.strip()
    return None


def _executer_outil(bloc):
    """Exécute l'outil demandé par Claude et prépare le compte rendu à lui renvoyer."""
    resultat = {"type": "tool_result", "tool_use_id": bloc.id}

    if bloc.name == "memoriser":
        fait = _lire_texte(bloc, "fait")
        if fait is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut un champ 'fait' avec du texte."}
        memoire.ajouter_souvenir(fait)
        print(f"\n   (💾 retenu : {fait})")
        return {**resultat, "content": "C'est enregistré."}

    if bloc.name == "oublier":
        souvenir = _lire_texte(bloc, "souvenir")
        if souvenir is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut un champ 'souvenir' avec du texte."}
        if memoire.retirer_souvenir(souvenir):
            print(f"\n   (🗑️ oublié : {souvenir})")
            return {**resultat, "content": "C'est oublié."}
        # Pas trouvé : on renvoie la liste exacte pour que Claude puisse réessayer
        actuels = memoire.charger_souvenirs()
        liste = "\n".join(f"- {s}" for s in actuels) if actuels else "(aucun souvenir)"
        return {**resultat, "is_error": True,
                "content": f"Souvenir introuvable, rien n'a été supprimé. Souvenirs actuels :\n{liste}"}

    return {**resultat, "is_error": True, "content": f"Outil inconnu : {bloc.name}"}


def repondre(conversation, souvenirs):
    """Envoie la conversation à Claude, exécute ses outils si besoin, et renvoie sa réponse."""
    # Le "client" est l'objet qui sait parler à l'API Claude.
    # Il trouve tout seul ta clé (chargée depuis .env par config.py).
    client = anthropic.Anthropic()

    # On ajoute à la personnalité ce que JARVIS sait sur Florian
    systeme = personnalite.SYSTEME
    if souvenirs:
        systeme += "\n\nCe que tu sais sur Florian :\n" + "\n".join(f"- {s}" for s in souvenirs)

    # Copie de la conversation : les étapes "outil" servent pendant cette réponse,
    # mais on ne les garde pas dans l'historique (seul le texte final est sauvegardé)
    messages = list(conversation)
    textes = []

    for _ in range(MAX_ETAPES):
        # "stream" = la réponse arrive morceau par morceau, comme quelqu'un qui tape
        with client.beta.messages.stream(
            model=config.MODELE,
            max_tokens=config.MAX_TOKENS,
            output_config={"effort": config.EFFORT},
            # Si Claude refuse une demande, un autre modèle prend le relais
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=systeme,           # la personnalité + les souvenirs
            tools=OUTILS,             # on montre l'outil à Claude
            messages=messages,
        ) as stream:
            for morceau in stream.text_stream:
                print(morceau, end="", flush=True)
            reponse = stream.get_final_message()

        textes.extend(bloc.text for bloc in reponse.content if bloc.type == "text")

        # Claude n'a pas demandé d'outil → sa réponse est terminée
        if reponse.stop_reason != "tool_use":
            break

        # Claude a demandé un outil : on lui rend sa demande + le résultat, et il continue
        messages.append({"role": "assistant", "content": reponse.content})
        messages.append({"role": "user", "content": [
            _executer_outil(bloc) for bloc in reponse.content if bloc.type == "tool_use"
        ]})

    print()  # retour à la ligne à la fin de la réponse

    if reponse.stop_reason == "refusal":
        print("(JARVIS a refusé de répondre à cette demande.)")
    elif reponse.stop_reason == "max_tokens":
        print("(La réponse a été coupée car elle était trop longue.)")

    return "\n".join(t for t in textes if t.strip())
