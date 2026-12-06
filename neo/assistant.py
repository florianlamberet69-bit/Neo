"""Ce que les modes texte et voix ont en commun : poser une question à Néo et gérer l'historique."""
from datetime import datetime

import anthropic

from neo import cerveau, evenements, memoire, reponses_rapides


def _appeler(conversation, vocal=False, automatique=None, porte=None, annulation=None):
    """Appelle le cerveau. Renvoie (texte de la réponse, outils utilisés, message d'erreur ou None)."""
    try:
        texte, outils = cerveau.repondre(conversation, memoire.charger_souvenirs_details(),
                                         vocal=vocal, automatique=automatique,
                                         porte=porte, annulation=annulation)
        return texte, outils, None
    except anthropic.AuthenticationError:
        return "", [], "Ma clé API est absente ou invalide. Vérifie le fichier .env."
    except anthropic.RateLimitError:
        return "", [], "Trop de demandes ou crédit épuisé. Attends un peu ou vérifie ton crédit."
    except anthropic.APIConnectionError:
        return "", [], "Impossible de joindre Claude. Vérifie ta connexion internet."
    except anthropic.APIStatusError as e:
        return "", [], f"Erreur de l'API Claude ({e.status_code}) : {e.message}"
    except ValueError:
        return "", [], "La réponse de Claude était mal formée. Réessaie."


def _reponse(texte, outils):
    """Le message de Néo à garder dans l'historique, avec la liste des outils qu'il a vraiment utilisés."""
    message = {"role": "assistant", "content": texte, "moment": datetime.now().isoformat(timespec="seconds")}
    if outils:
        message["outils"] = outils
    return message


def demander(historique, question, vocal=False, note=None, porte=None, annulation=None):
    """Pose la question à Néo. Renvoie (texte de la réponse, message d'erreur ou None).
    note : détail de la transcription vocale (autres versions entendues), lu par Claude seulement.
    porte / annulation : réponse préparée en avance (voir cerveau.repondre)."""
    historique.append({"role": "user", "content": question, "moment": datetime.now().isoformat(timespec="seconds"),
                       **({"transcription": note} if note else {})})
    # Une réponse instantanée (commande simple, heure, réponse mémorisée) : pas besoin d'appeler Claude
    # (jamais en anticipation : elle pourrait faire une action avant la fin de ta phrase)
    rapide = reponses_rapides.trouver(question) if porte is None else None
    if rapide:
        evenements.emettre("texte", morceau=rapide)
        evenements.emettre("fin_reponse")
        historique.append({"role": "assistant", "content": rapide})
        memoire.sauver_historique(historique)
        return rapide, None
    texte, outils, erreur = _appeler(memoire.messages_pour_claude(historique), vocal=vocal,
                                     porte=porte, annulation=annulation)
    if annulation is not None and annulation.is_set():
        historique.pop()   # brouillon jeté : la question n'a jamais été posée
        return "", None
    if "pas_pour_moi" in outils:
        historique.pop()   # ce n'était pas pour Néo : on oublie la phrase
        return "", None
    if texte:
        historique.append(_reponse(texte, outils))
        memoire.sauver_historique(historique)
    else:
        historique.pop()   # pas de réponse : on retire la question pour garder un historique propre
    return texte, erreur


def executer_tache(historique, tache, verrou=None):
    """Exécute une tâche automatique. Le résultat rejoint la conversation (pour pouvoir en reparler).
    verrou : (tâches en lot) pris seulement pour ajouter le résultat, pas pendant la longue attente.
    Renvoie (texte, erreur)."""
    demande = f"[Tâche automatique « {tache['nom']} »] {tache['consigne']}"
    texte, outils, erreur = _appeler(memoire.messages_pour_claude(list(historique)) + [{"role": "user", "content": demande}],
                                     automatique=tache)
    if texte:
        if verrou is not None and not verrou.acquire(timeout=600):
            return texte, erreur                 # Néo est resté occupé : le résultat est noté dans la tâche
        try:
            historique.extend([{"role": "user", "content": demande}, _reponse(texte, outils)])
            memoire.sauver_historique(historique)
        finally:
            if verrou is not None:
                verrou.release()
    return texte, erreur
