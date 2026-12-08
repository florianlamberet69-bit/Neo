"""Réglages de Néo : tout ce qu'on peut vouloir changer facilement."""
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Lit le fichier .env et met ta clé API à disposition du programme
load_dotenv()

# --- Où tourne Néo ---
# "pc"      : sur ton PC Windows (micro, enceinte, fichiers, raccourci clavier). Depuis le PC lui-même,
#             pas besoin de mot de passe ; depuis un autre appareil (Tailscale), si.
# "serveur" : sur un serveur en ligne (Linux). Tout appareil doit se connecter avec le mot de passe ;
#             les fonctions propres au PC (fichiers, enceinte, raccourci) sont coupées.
MODE = os.getenv("NEO_MODE", "pc").strip().lower()
SUR_PC = MODE == "pc" and sys.platform == "win32"
HOTE = os.getenv("NEO_HOTE", "127.0.0.1")        # 127.0.0.1 = joignable seulement depuis la machine même
PORT = int(os.getenv("NEO_PORT", "5000"))
# Le nom public du serveur, ex. « neo.mondomaine.fr » (seulement en mode serveur, derrière HTTPS)
ADRESSE_PUBLIQUE = os.getenv("NEO_ADRESSE_PUBLIQUE", "").strip().lower()
# Néo est derrière un relais HTTPS (Caddy) sur la même machine : on lui fait confiance pour l'adresse du client
DERRIERE_RELAIS = os.getenv("NEO_DERRIERE_RELAIS", "1" if MODE == "serveur" else "0") == "1"

# Le modèle de Claude utilisé comme "cerveau" au premier démarrage
# (ensuite, ton choix fait dans l'interface est retenu dans data/reglages.json)
MODELE = "claude-opus-5-5"

# Les IA entre lesquelles tu peux choisir, avec leurs prix officiels en dollars par million de tokens
# (envoyés, reçus, relus depuis le cache). Haiku : prix valable jusqu'à 100 000 tokens par demande.
MODELES = {
    "claude-haiku-5-5":  {"nom": "Haiku 5.5",  "role": "rapide, éco",  "prix": (0.10, 0.50, 0.01)},
    "claude-sonnet-5-5": {"nom": "Sonnet 5.5", "role": "équilibré",    "prix": (2, 10, 0.10)},
    "claude-opus-5-5":   {"nom": "Opus 5.5",   "role": "polyvalent",   "prix": (4, 20, 0.20)},
    "claude-fable-5-2":  {"nom": "Fable 5.2",  "role": "le plus fort", "prix": (8, 40, 0.20)},
}
PRIX_RECHERCHE_WEB = 10 / 1000       # 10 $ pour 1 000 recherches
TAUX_EURO_SECOURS = 0.93             # 1 $ en euros, si le taux du jour est introuvable

# Les petites demandes (« monte le son », « ouvre Spotify », « bonjour »...) vont à l'IA rapide,
# qui répond plus vite et coûte moins cher. False = toujours l'IA choisie dans l'interface
ROUTAGE_RAPIDE = True
MODELE_RAPIDE = "claude-haiku-5-5"
# L'orchestrateur (neo/orchestrateur.py) : petites demandes → Haiku, questions courantes → Sonnet, demandes
# exigeantes → l'IA choisie ; il tient compte du cache pour ne changer d'IA que si c'est moins cher.
# False = toujours l'IA choisie (sauf les petites demandes, si ROUTAGE_RAPIDE)
ORCHESTRATEUR = True
# Le conseiller (outil advisor) : Haiku fait le travail et consulte l'IA choisie pour le plan, dans les tâches
# automatiques et les questions courantes à l'écrit. False = pas de conseiller.
CONSEILLER = True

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
FICHIER_CONSOMMATION = DOSSIER_DATA / "consommation.json"
FICHIER_REGLAGES = DOSSIER_DATA / "reglages.json"
FICHIER_FICHES = DOSSIER_DATA / "fiches.json"          # Espace de travail, Life et Bibliothèque
DOSSIER_FICHIERS = DOSSIER_DATA / "fichiers"           # les fichiers joints aux fiches
FICHIER_DISCUSSIONS = DOSSIER_DATA / "discussions.json"  # les conversations sauvegardées
FICHIER_AGENTS = DOSSIER_DATA / "agents.json"          # les assistants et les tâches automatiques

# Les dossiers du PC où Néo peut chercher, lire et ouvrir des fichiers (sous-dossiers compris).
# Par défaut : ton dossier personnel (Bureau, Documents, Téléchargements, OneDrive...).
# Pour ajouter un autre disque : DOSSIERS_FICHIERS = [Path.home(), Path("D:/")]
DOSSIERS_FICHIERS = [Path.home()]

# Rappels de l'agenda : combien de minutes avant, et si Néo le dit à voix haute
RAPPEL_MINUTES = 15
RAPPEL_VOCAL = True

# Nombre de messages récents relus à chaque réponse (plus = meilleure mémoire, mais plus cher)
MAX_MESSAGES = 20

# Voix de Néo : voix neuronale Edge (fr-FR-YvesNeural = homme, fr-FR-YvetteNeural = femme)
VOIX_EDGE = "fr-FR-YvetteNeural"
# La voix choisie par défaut (Florian peut en changer à la voix : « prends la voix d'Hector »).
# Les voix Deepgram ont besoin de la clé DEEPGRAM_API_KEY ; en cas de souci, Néo reprend VOIX_EDGE.
VOIX = "yvette"
# Vitesse de la voix Edge : "+0%" = normale, "+15%" = un peu plus rapide, "-10%" = plus lente
VITESSE_VOIX = "+15%"
# Écoute : combien de secondes de silence signifient "j'ai fini de parler"
# (plus grand = tu peux faire des pauses, mais Néo attend un peu plus avant de répondre)
# (Néo prépare déjà sa réponse dès ta première petite pause : attendre plus longtemps ne le ralentit presque pas)
SILENCE_FIN_PHRASE = 2.0
# Pendant ta phrase, un son plus faible que SILENCE_RELATIF × le volume de ta voix compte comme du silence
# (le bruit de la pièce, la télé au loin) : sinon, avec du bruit de fond, ta phrase ne finissait jamais.
SILENCE_RELATIF = 0.25
# Fin de phrase « au sens » (avec Deepgram, qui ponctue) : pendant ta première petite pause, le début de ta
# phrase est déjà transcrit. S'il a l'air fini (« Quelle heure est-il à Tokyo ? », « Merci, c'est sympa. »),
# SILENCE_FIN_RAPIDE secondes suffisent ; s'il a l'air inachevé (« si l'homme deviendra »), Néo attend
# SILENCE_FIN_LONGUE secondes pour te laisser réfléchir.
SILENCE_FIN_RAPIDE = 1.3
SILENCE_FIN_LONGUE = 3.0
# Anticipation : dès que tu marques une petite pause (SILENCE_ANTICIPATION secondes), Néo transcrit ce que
# tu as dit et commence à préparer sa réponse, sans rien dire ni rien faire. Si c'était bien la fin de ta
# phrase, il répond aussitôt ; si tu reprends la parole, il jette ce brouillon.
ANTICIPATION = True
# Qui transcrit ta voix : "deepgram" (plus précis, payant après 200 $ offerts ; clé DEEPGRAM_API_KEY dans .env)
# ou "google" (gratuit). Sans clé Deepgram, ou s'il ne répond pas, Néo utilise Google automatiquement.
TRANSCRIPTION = "deepgram"
DEEPGRAM_MODELE = "nova-3"
# Prix Deepgram (pay-as-you-go, décembre 2026) et crédit offert à l'inscription, pour le compteur de l'interface
# ElevenLabs (voix la plus humaine, abonnement) : clé ELEVENLABS_API_KEY dans .env, voix « eleven ».
# eleven_v4_turbo : très rapide (~0,1 s) et expressif. Si ElevenLabs le refuse, le modèle de secours est pris.
ELEVEN_MODELE = "eleven_v4_turbo"
ELEVEN_MODELE_SECOURS = "eleven_flash_v2_5"
# Voix en flux (ElevenLabs) : la première phrase d'une réponse est jouée pendant qu'elle arrive, au lieu
# d'attendre le fichier complet (~0,5 s gagnée). False = toujours le MP3 complet.
VOIX_EN_FLUX = True
# stability : plus bas = plus expressif et vivant (mais moins régulier) ; style : un peu de caractère en plus
ELEVEN_REGLAGES = {"stability": 0.4, "similarity_boost": 0.8, "style": 0.25, "use_speaker_boost": True}
PRIX_DEEPGRAM = {"transcription_min": 0.0043, "mots_cles_min": 0.0013, "voix_1000_car": 0.030, "flux_min": 0.0078}
CREDIT_DEEPGRAM = 200
# Flux (Deepgram) : la fin de ta phrase est reconnue au sens (« est-ce que l'homme deviendra... » n'est pas
# finie, même après une pause). FLUX_FIN : certitude demandée pour finir (0.5 à 1 ; plus haut = plus patient).
# FLUX_EBAUCHE : certitude à partir de laquelle Néo commence déjà à préparer sa réponse.
# (Désactivé : essayé le 05/12/2026, Flux reconnaît moins bien le français que Nova-3 et coupe quand même
# pendant une hésitation. La fin de phrase « au sens » est faite autrement : voir SILENCE_FIN_RAPIDE.)
FLUX = False
FLUX_MODELE = "flux-general-multi"
FLUX_FIN = 0.7
FLUX_EBAUCHE = 0.5
# Tu utilises un casque (ou des écouteurs) : le micro n'entend plus la voix de Néo, il peut donc t'entendre
# beaucoup mieux pendant qu'il parle (« stop », te couper la parole). True = casque, False = haut-parleurs.
CASQUE = False
# L'enceinte où sort la voix de Néo (un morceau de son nom, ex. « EMBERTON »). Si elle n'est pas connectée,
# la voix sort sur la sortie par défaut de Windows. None = toujours la sortie par défaut.
SORTIE_AUDIO = "EMBERTON"

# Ton lieu pour la météo. La localisation de Windows se trompe (elle te place à Ostwald, d'après ta connexion
# internet) : ce lieu fixe la remplace. None = on revient à la position donnée par Windows.
LIEU = {"nom": "Munster", "lat": 48.0405, "lon": 7.1393}      # Munster (Haut-Rhin)
# Raccourci clavier global Ctrl+Alt+N : Néo t'écoute tout de suite (même fenêtre cachée), sans dire son nom.
# Pendant qu'il parle, le même raccourci le coupe.
RACCOURCI_APPEL = SUR_PC
SILENCE_ANTICIPATION = 0.45
# Transcription en direct : pendant que tu parles, ce que tu as déjà dit est transcrit toutes les
# TRANSCRIPTION_DIRECTE_PAS secondes et s'affiche sous l'avatar (avec Deepgram seulement : un peu de
# consommation en plus). False = désactivée.
TRANSCRIPTION_DIRECTE = True
TRANSCRIPTION_DIRECTE_PAS = 1.2
# Écoute en direct (Deepgram Nova-3 en continu) : ta voix part chez Deepgram PENDANT que tu parles, au lieu
# d'être envoyée d'un bloc à la fin (puis renvoyée en entier toutes les 1,2 s pour le texte sous l'avatar).
# À la fin de ta phrase, le texte est prêt presque tout de suite. En panne : écoute classique, rien n'est perdu.
# (un peu plus cher à la minute : ~0,0077 $ au lieu de 0,0043 $). False = écoute classique.
ECOUTE_EN_DIRECT = True
# Une histoire demandée à l'oral : l'IA la plus rapide en écrit les premières phrases, que Néo dit aussitôt,
# pendant que l'IA forte prépare la suite. False = Néo attend l'IA forte.
OUVERTURE_HISTOIRE_RAPIDE = True
# Si ta phrase s'arrête sur un mot qui annonce une suite (« et », « de », « parce que », « euh »...),
# Néo attend que tu reprennes, jusqu'à ce nombre de secondes, puis recolle les morceaux
DELAI_SUITE_PHRASE = 4
# Mode conversation : après une réponse, Néo continue d'écouter sans qu'on redise son nom,
# jusqu'à ce que tu dises « c'est bon merci » (None = illimité, 30 = 30 s de silence max, 0 = désactivé)
DUREE_CONVERSATION = None
# Un clic sur le micro ouvre directement la conversation : pas besoin de dire « Néo » pour commencer.
# « C'est bon merci » coupe alors le micro (re-clique dessus pour reparler).
CONVERSATION_AU_MICRO = True

# Quand tu lui écris (sans le micro), Néo répond aussi à voix haute (sauf en mode discret)
REPONDRE_A_VOIX_ECRIT = True
# En conversation (sans dire « Néo »), une phrase dont Google est peu sûr (0 à 1) est ignorée :
# ça évite de répondre à la télé ou à une discussion à côté. 0 = tout accepter
CONFIANCE_MIN_CONVERSATION = 0.5
# Pendant que Néo parle : s'il entend ta voix par-dessus la sienne, il se met en pause pour t'écouter
# (comme quelqu'un qu'on interrompt). FACTEUR = combien ta voix doit dépasser l'écho de la sienne
# (plus grand = moins sensible). False = désactivé
PAUSE_SI_VOIX = True
FACTEUR_VOIX = 2.2
# Ta voix en priorité : en conversation (sans dire « Néo »), une voix bien plus faible que la tienne
# d'habitude (télé, quelqu'un plus loin) est ignorée. RATIO : 0.45 = moins de 45 % de ton volume habituel
VOIX_PRIORITAIRE = True
VOIX_RATIO_MIN = 0.3
# Combler les silences : si sa réponse tarde, Néo dit un petit mot (« Laisse-moi réfléchir. »)
# au bout de DELAI_BOUCHE_TROU secondes, puis « Je cherche encore. » si ça dure encore
BOUCHE_TROU = True
DELAI_BOUCHE_TROU = 2.5
# Durée maximale d'une demande vocale, en secondes
DUREE_MAX_PHRASE = 120
# Voix de secours, intégrée à Windows, utilisée si Edge ne répond pas (pas d'internet...)
VOIX_SECOURS = "Microsoft Hortense Desktop"
