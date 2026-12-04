"""Le mode texte : tu tapes, JARVIS répond dans le terminal."""
from jarvis import assistant, memoire


def lancer():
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

        # On envoie la question à JARVIS (l'historique est mis à jour et sauvegardé)
        print("JARVIS : ", end="")
        texte, erreur = assistant.demander(historique, question)
        if erreur:
            print(f"\nErreur : {erreur}")
