"""La radio interne de Néo : le cerveau annonce ce qui se passe,
et les écrans abonnés (le terminal, l'interface...) décident comment l'afficher."""

_abonnes = []


def abonner(fonction):
    """Inscrit une fonction qui sera appelée à chaque annonce, sous la forme fonction(nom, donnees)."""
    _abonnes.append(fonction)


def emettre(nom, **donnees):
    """Annonce un événement à tous les abonnés."""
    for fonction in _abonnes:
        fonction(nom, donnees)
