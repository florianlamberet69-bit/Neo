"""Point d'entrée de JARVIS.
    python main.py        → mode texte
    python main.py voix   → mode vocal
"""
import sys

if len(sys.argv) > 1 and sys.argv[1].lower() == "voix":
    from jarvis import mode_vocal
    mode_vocal.lancer()
else:
    from jarvis import mode_texte
    mode_texte.lancer()
