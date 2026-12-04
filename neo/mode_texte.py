"""Le mode texte : tu tapes, Néo répond dans le terminal."""
from neo import assistant, evenements, memoire, terminal


def lancer():
    # Le terminal s'abonne aux annonces de Néo pour les afficher
    evenements.abonner(terminal.afficher)

    # On recharge les conversations passées depuis le disque
    historique = memoire.charger_historique()

    print("Néo : Salut Florian ! Qu'est-ce que je peux faire pour toi ?")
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
            print("\nNéo : À plus, Florian !")
            break                 # → on sort de la boucle, le programme s'arrête

        if question.lower().startswith("/souviens-toi"):
            fait = question[len("/souviens-toi"):].strip()
            if fait:
                memoire.ajouter_souvenir(fait)
                print(f"Néo : C'est noté, Florian : « {fait} »")
            else:
                print("Néo : Dis-moi quoi retenir, par exemple : /souviens-toi j'adore la raclette")
            continue

        if question.lower() == "/souvenirs":
            souvenirs = memoire.charger_souvenirs()
            if souvenirs:
                print("Néo : Voici ce que je sais sur toi :")
                for s in souvenirs:
                    print(f"  - {s}")
            else:
                print("Néo : Je n'ai encore aucun souvenir sur toi.")
            continue

        if question.lower() == "/oublie":
            if input("Néo : Sûr ? J'efface TOUS les souvenirs et l'historique (o/n) : ").strip().lower() == "o":
                memoire.tout_oublier()
                historique = []
                print("Néo : Voilà, page blanche. On se connaît ?")
            else:
                print("Néo : Ouf, rien d'effacé.")
            continue

        # On envoie la question à Néo (l'historique est mis à jour et sauvegardé)
        print("Néo : ", end="")
        texte, erreur = assistant.demander(historique, question)
        if erreur:
            print(f"\nErreur : {erreur}")
