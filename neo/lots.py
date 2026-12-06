"""L'API Batch (lots) : les tâches automatiques non urgentes passent par l'API Message Batches d'Anthropic,
qui traite les demandes en différé (le plus souvent en moins d'une heure, 24 h au maximum) pour 50 % du prix.

Une demande = un lot d'une seule requête. On vérifie où il en est toutes les 20 secondes ; s'il n'est pas fini
après DELAI_MAX, on l'annule et l'appelant repasse par l'appel normal. Pas de flux (stream), pas de modèle de
secours (« fallbacks ») : l'API Batch ne les accepte pas.
"""
import time

FACTEUR_PRIX = 0.5            # l'API Batch coûte moitié moins cher
DELAI_MAX = 3 * 3600          # au-delà, on abandonne le lot (la tâche repasse en appel normal)
INTERVALLE = 20               # secondes entre deux vérifications


class LotEchoue(RuntimeError):
    """Le lot n'a pas abouti (erreur, expiré, annulé ou trop long) : refaire la demande normalement."""


def executer(client, parametres, nom="neo"):
    """Envoie une demande Messages (sans stream) en lot, attend le résultat et renvoie le message de Claude."""
    lot = client.messages.batches.create(requests=[{"custom_id": f"{nom}-{time.time_ns()}", "params": parametres}])
    debut = time.monotonic()
    while lot.processing_status != "ended":
        if time.monotonic() - debut > DELAI_MAX:
            try:
                client.messages.batches.cancel(lot.id)
            except Exception:
                pass
            raise LotEchoue("lot trop long, annulé")
        time.sleep(INTERVALLE)
        lot = client.messages.batches.retrieve(lot.id)
    for resultat in client.messages.batches.results(lot.id):
        r = resultat.result
        if r.type == "succeeded":
            return r.message
        detail = getattr(getattr(r, "error", None), "type", None) or r.type
        raise LotEchoue(f"lot {r.type} ({detail})")
    raise LotEchoue("lot sans résultat")
