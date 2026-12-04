"""Le cerveau de JARVIS : envoie la conversation à Claude et affiche la réponse."""
import anthropic

from jarvis import config, personnalite


def repondre(conversation, souvenirs):
    """Envoie la conversation (et les souvenirs) à Claude, affiche la réponse en direct et la renvoie."""
    # Le "client" est l'objet qui sait parler à l'API Claude.
    # Il trouve tout seul ta clé (chargée depuis .env par config.py).
    client = anthropic.Anthropic()

    # On ajoute à la personnalité ce que JARVIS sait sur Florian
    systeme = personnalite.SYSTEME
    if souvenirs:
        systeme += "\n\nCe que tu sais sur Florian :\n" + "\n".join(f"- {s}" for s in souvenirs)

    # "stream" = la réponse arrive morceau par morceau, comme quelqu'un qui tape
    with client.beta.messages.stream(
        model=config.MODELE,
        max_tokens=config.MAX_TOKENS,
        output_config={"effort": config.EFFORT},
        # Si Claude refuse une demande, un autre modèle prend le relais
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        system=systeme,           # la personnalité + les souvenirs
        messages=conversation,    # les messages récents
    ) as stream:
        for morceau in stream.text_stream:
            print(morceau, end="", flush=True)
        reponse = stream.get_final_message()

    print()  # retour à la ligne à la fin de la réponse

    if reponse.stop_reason == "refusal":
        print("(JARVIS a refusé de répondre à cette demande.)")

    # On rassemble tous les morceaux de texte de la réponse en un seul texte
    return "".join(bloc.text for bloc in reponse.content if bloc.type == "text")
