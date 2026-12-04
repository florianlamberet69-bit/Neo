"""Réglages de JARVIS : tout ce qu'on peut vouloir changer facilement."""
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

# Où ranger la mémoire de JARVIS (dossier "data" à côté de main.py)
DOSSIER_DATA = Path(__file__).parent.parent / "data"
FICHIER_HISTORIQUE = DOSSIER_DATA / "historique.json"
FICHIER_SOUVENIRS = DOSSIER_DATA / "souvenirs.json"

# Nombre de messages récents relus à chaque réponse (plus = meilleure mémoire, mais plus cher)
MAX_MESSAGES = 20

# Voix de JARVIS : voix neuronale Edge (fr-FR-YvesNeural = homme, fr-FR-YvetteNeural = femme)
VOIX_EDGE = "fr-FR-YvetteNeural"
# Voix de secours, intégrée à Windows, utilisée si Edge ne répond pas (pas d'internet...)
VOIX_SECOURS = "Microsoft Hortense Desktop"
