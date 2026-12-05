"""Ce que les modes texte et voix ont en commun : poser une question à Néo et gérer l'historique."""
import anthropic

from neo import cerveau, evenements, memoire, reponses_rapides


def _appeler(conversation, vocal=False, automatique=None):
    """Appelle le cerveau. Renvoie (texte de la réponse, message d'erreur ou None)."""
    try:
        return cerveau.repondre(conversation, memoire.charger_souvenirs_details(),
                                vocal=vocal, automatique=automatique), None
    except anthropic.AuthenticationError:
        return "", "Ma clé API est absente ou invalide. Vérifie le fichier .env."
    except anthropic.RateLimitError:
        return "", "Trop de demandes ou crédit épuisé. Attends un peu ou vérifie ton crédit."
    except anthropic.APIConnectionError:
        return "", "Impossible de joindre Claude. Vérifie ta connexion internet."
    except anthropic.APIStatusError as e:
        return "", f"Erreur de l'API Claude ({e.status_code}) : {e.message}"
    except ValueError:
        return "", "La réponse de Claude était mal formée. Réessaie."


def demander(historique, question, vocal=False):
    """Pose la question à Néo. Renvoie (texte de la réponse, message d'erreur ou None)."""
    historique.append({"role": "user", "content": question})
    # Une réponse instantanée (commande simple, heure, réponse mémorisée) : pas besoin d'appeler Claude
    rapide = reponses_rapides.trouver(question)
    if rapide:
        evenements.emettre("texte", morceau=rapide)
        evenements.emettre("fin_reponse")
        historique.append({"role": "assistant", "content": rapide})
        memoire.sauver_historique(historique)
        return rapide, None
    texte, erreur = _appeler(memoire.messages_recents(historique), vocal=vocal)
    if texte:
        historique.append({"role": "assistant", "content": texte})
        memoire.sauver_historique(historique)
    else:
        historique.pop()   # pas de réponse : on retire la question pour garder un historique propre
    return texte, erreur


def executer_tache(historique, tache):
    """Exécute une tâche automatique. Le résultat rejoint la conversation (pour pouvoir en reparler).
    Renvoie (texte, erreur)."""
    demande = f"[Tâche automatique « {tache['nom']} »] {tache['consigne']}"
    texte, erreur = _appeler(memoire.messages_recents(historique) + [{"role": "user", "content": demande}],
                             automatique=tache)
    if texte:
        historique.extend([{"role": "user", "content": demande}, {"role": "assistant", "content": texte}])
        memoire.sauver_historique(historique)
    return texte, erreur
