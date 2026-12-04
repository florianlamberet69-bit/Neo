"""Point d'entrée de Néo.
    python main.py             → mode texte
    python main.py voix        → mode vocal
    python main.py interface   → interface graphique
"""
import sys

mode = sys.argv[1].lower() if len(sys.argv) > 1 else "texte"

if mode == "voix":
    from neo import mode_vocal
    mode_vocal.lancer()
elif mode == "interface":
    from neo import serveur
    serveur.lancer()
else:
    from neo import mode_texte
    mode_texte.lancer()
