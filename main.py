"""Point d'entrée de Néo.
    python main.py        → mode texte
    python main.py voix   → mode vocal
"""
import sys

if len(sys.argv) > 1 and sys.argv[1].lower() == "voix":
    from neo import mode_vocal
    mode_vocal.lancer()
else:
    from neo import mode_texte
    mode_texte.lancer()
