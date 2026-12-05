"""Réglages de Néo : tout ce qu'on peut vouloir changer facilement."""
from pathlib import Path

from dotenv import load_dotenv

# Lit le fichier .env et met ta clé API à disposition du programme
load_dotenv()

# Le modèle de Claude utilisé comme "cerveau"
MODELE = "claude-opus-5-5"

# Niveau de réflexion : "low" = rapide et économique, "high" = plus approfondi
EFFORT = "low"

# Longueur maximale d'une réponse (en "tokens", des morceaux de mots)
MAX_TOKENS = 16000

# Où ranger la mémoire de Néo (dossier "data" à côté de main.py)
DOSSIER_DATA = Path(__file__).parent.parent / "data"
FICHIER_HISTORIQUE = DOSSIER_DATA / "historique.json"
FICHIER_SOUVENIRS = DOSSIER_DATA / "souvenirs.json"
FICHIER_NOTES = DOSSIER_DATA / "notes.json"
FICHIER_AGENDA = DOSSIER_DATA / "agenda.json"

# Rappels de l'agenda : combien de minutes avant, et si Néo le dit à voix haute
RAPPEL_MINUTES = 15
RAPPEL_VOCAL = True

# Nombre de messages récents relus à chaque réponse (plus = meilleure mémoire, mais plus cher)
MAX_MESSAGES = 20

# Voix de Néo : voix neuronale Edge (fr-FR-YvesNeural = homme, fr-FR-YvetteNeural = femme)
VOIX_EDGE = "fr-FR-YvetteNeural"
# Vitesse de la voix Edge : "+0%" = normale, "+15%" = un peu plus rapide, "-10%" = plus lente
VITESSE_VOIX = "+15%"
# Écoute : combien de secondes de silence signifient "j'ai fini de parler"
# (plus grand = tu peux faire des pauses, mais Néo attend un peu plus avant de répondre)
SILENCE_FIN_PHRASE = 1.5
# Durée maximale d'une demande vocale, en secondes
DUREE_MAX_PHRASE = 60
# Voix de secours, intégrée à Windows, utilisée si Edge ne répond pas (pas d'internet...)
VOIX_SECOURS = "Microsoft Hortense Desktop"
