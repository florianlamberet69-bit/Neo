"""Ce que les modes texte et voix ont en commun : poser une question à JARVIS et gérer l'historique."""
import anthropic

from jarvis import cerveau, memoire


def demander(historique, question, vocal=False):
    """Pose la question à JARVIS. Renvoie (texte de la réponse, message d'erreur ou None)."""
    historique.append({"role": "user", "content": question})
    texte, erreur = "", None

    try:
        texte = cerveau.repondre(memoire.messages_recents(historique),
                                 memoire.charger_souvenirs(), vocal=vocal)
    except anthropic.AuthenticationError:
        erreur = "Ma clé API est absente ou invalide. Vérifie le fichier .env."
    except anthropic.RateLimitError:
        erreur = "Trop de demandes ou crédit épuisé. Attends un peu ou vérifie ton crédit."
    except anthropic.APIConnectionError:
        erreur = "Impossible de joindre Claude. Vérifie ta connexion internet."
    except anthropic.APIStatusError as e:
        erreur = f"Erreur de l'API Claude ({e.status_code}) : {e.message}"
    except ValueError:
        erreur = "La réponse de Claude était mal formée. Réessaie."

    if texte:
        historique.append({"role": "assistant", "content": texte})
        memoire.sauver_historique(historique)
    else:
        historique.pop()   # pas de réponse : on retire la question pour garder un historique propre
    return texte, erreur
