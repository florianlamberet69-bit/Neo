"""Point d'entrée : lance JARVIS avec  python main.py"""
import anthropic

from jarvis import cerveau, memoire

# On recharge les conversations passées depuis le disque
historique = memoire.charger_historique()

print("JARVIS : Salut Florian ! Qu'est-ce que je peux faire pour toi ?")
print("         (commandes : /souviens-toi ..., /souvenirs, /oublie, /quitter)")

# "while True" = on recommence encore et encore, jusqu'à un "break"
while True:
    try:
        question = input("\nToi : ").strip()
    except (KeyboardInterrupt, EOFError):   # Ctrl+C pour quitter aussi
        question = "/quitter"

    if not question:          # tu as appuyé sur Entrée sans rien écrire
        continue              # → on repose la question

    if question.lower() == "/quitter":
        print("\nJARVIS : À plus, Florian !")
        break                 # → on sort de la boucle, le programme s'arrête

    if question.lower().startswith("/souviens-toi"):
        fait = question[len("/souviens-toi"):].strip()
        if fait:
            memoire.ajouter_souvenir(fait)
            print(f"JARVIS : C'est noté, Florian : « {fait} »")
        else:
            print("JARVIS : Dis-moi quoi retenir, par exemple : /souviens-toi j'adore la raclette")
        continue

    if question.lower() == "/souvenirs":
        souvenirs = memoire.charger_souvenirs()
        if souvenirs:
            print("JARVIS : Voici ce que je sais sur toi :")
            for s in souvenirs:
                print(f"  - {s}")
        else:
            print("JARVIS : Je n'ai encore aucun souvenir sur toi.")
        continue

    if question.lower() == "/oublie":
        if input("JARVIS : Sûr ? J'efface TOUS les souvenirs et l'historique (o/n) : ").strip().lower() == "o":
            memoire.tout_oublier()
            historique = []
            print("JARVIS : Voilà, page blanche. On se connaît ?")
        else:
            print("JARVIS : Ouf, rien d'effacé.")
        continue

    # On ajoute ta question à l'historique, puis on envoie les messages récents à Claude
    historique.append({"role": "user", "content": question})
    print("JARVIS : ", end="")

    try:
        texte = cerveau.repondre(memoire.messages_recents(historique), memoire.charger_souvenirs())
    except anthropic.AuthenticationError:
        texte = ""
        print("\nErreur : ta clé API est absente ou invalide. Vérifie le fichier .env.")
    except anthropic.RateLimitError:
        texte = ""
        print("\nErreur : trop de demandes ou crédit épuisé. Attends un peu ou vérifie ton crédit.")
    except anthropic.APIConnectionError:
        texte = ""
        print("\nErreur : impossible de joindre Claude. Vérifie ta connexion internet.")
    except anthropic.APIStatusError as erreur:
        texte = ""
        print(f"\nErreur de l'API Claude ({erreur.status_code}) : {erreur.message}")
    except ValueError:
        texte = ""
        print("\nErreur : la réponse de Claude était mal formée. Réessaie.")

    if texte:
        # Tout s'est bien passé : on garde la réponse de JARVIS et on sauvegarde sur le disque
        historique.append({"role": "assistant", "content": texte})
        memoire.sauver_historique(historique)
    else:
        # Pas de réponse (erreur ou refus) : on retire ta question pour garder un historique propre
        historique.pop()
