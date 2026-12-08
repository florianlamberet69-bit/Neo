"""Le cerveau de Néo : discute avec Claude et lui donne des outils (mémoire, recherche web)."""
import re
import threading
from datetime import datetime, timedelta

import anthropic

from neo import (agent_relais, telephone, agenda, agents, config, consommation, lots, orchestrateur, discussions, evenements, fiches, fichiers_pc, journal_vocal,
                 memoire, meteo, pc, personnalite, reponses_rapides, routage, vocabulaire, voix)

# La fiche "rubrique", commune aux outils memoriser et classer
_RUBRIQUE = {
    "type": "string",
    "description": "Une rubrique courte, en minuscules, en un ou deux mots : famille, amis, travail, "
                   "santé, goûts, loisirs, projets, maison, argent... "
                   "Réutilise une rubrique qui existe déjà quand c'est possible.",
}

# Les fiches communes aux outils de l'agenda
_CHAMPS_RDV = {
    "titre": {"type": "string", "description": "Ce qui est prévu, ex. « Garage », « Anniversaire de Thomas »."},
    "date": {"type": "string", "description": "La date au format AAAA-MM-JJ (calcule-la à partir de la date du jour)."},
    "heure": {"type": "string", "description": "Heure de début HH:MM (sur 24 h). Laisse vide pour toute la journée."},
    "fin": {"type": "string", "description": "Heure de fin HH:MM, si elle est connue."},
    "lieu": {"type": "string", "description": "Le lieu, s'il est connu."},
}
_ID_RDV = {"type": "string", "description": "L'identifiant du rendez-vous, entre crochets dans l'agenda (ex. a1b2c3d4)."}

# La "fiche" de l'outil : Claude la lit pour savoir que l'outil existe et quand s'en servir
OUTILS = [
    {
        "name": "memoriser",
        "description": (
            "Enregistre un fait durable et important sur Florian dans ta mémoire permanente "
            "(proches, goûts, projets, dates importantes, travail...). "
            "N'enregistre pas les détails passagers ni ce que tu sais déjà."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "fait": {
                    "type": "string",
                    "description": "Le fait en une phrase courte, ex. « Florian a un chat nommé Pixel ».",
                },
                "origine": {
                    "type": "string",
                    "enum": ["florian", "neo"],
                    "description": "« florian » si Florian t'a explicitement demandé de retenir ça, "
                                   "« neo » si c'est toi qui décides de le retenir.",
                },
                "rubrique": _RUBRIQUE,
            },
            "required": ["fait", "origine", "rubrique"],
        },
    },
    {
        "name": "oublier",
        "description": (
            "Supprime de ta mémoire permanente un souvenir sur Florian devenu faux ou dépassé, "
            "ou que Florian te demande d'oublier. "
            "Pour corriger un souvenir : oublie l'ancien, puis mémorise le nouveau."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "souvenir": {
                    "type": "string",
                    "description": "Le souvenir à supprimer, recopié exactement comme dans « Ce que tu sais "
                                   "sur Florian », sans l'étiquette [rubrique : ...].",
                }
            },
            "required": ["souvenir"],
        },
    },
    {
        "name": "classer",
        "description": (
            "Range un souvenir existant dans une rubrique, ou change sa rubrique. Utilise-le quand "
            "Florian te demande de ranger ou de réorganiser ses souvenirs, ou pour classer "
            "les souvenirs « non classé »."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "souvenir": {
                    "type": "string",
                    "description": "Le souvenir, recopié exactement comme dans « Ce que tu sais sur "
                                   "Florian », sans l'étiquette [rubrique : ...].",
                },
                "rubrique": _RUBRIQUE,
            },
            "required": ["souvenir", "rubrique"],
        },
    },
    {
        "name": "noter",
        "description": (
            "Ajoute une note dans le bloc-notes partagé avec Florian (courses, idée, chose à faire, "
            "info à garder sous la main). Utilise-le quand Florian te demande de noter quelque chose. "
            "Ce n'est pas ta mémoire : pour un fait durable sur Florian, utilise « memoriser »."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {"texte": {"type": "string", "description": "Le contenu de la note."}},
            "required": ["texte"],
        },
    },
    {
        "name": "supprimer_note",
        "description": "Supprime une note du bloc-notes, quand Florian te le demande.",
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string",
                       "description": "L'identifiant de la note, entre crochets dans le bloc-notes (ex. a1b2c3d4)."},
            },
            "required": ["id"],
        },
    },
    {
        "name": "lire_note",
        "description": ("Lit une note du bloc-notes en entier. Les notes longues ne sont montrées qu'en extrait "
                        "dans le bloc-notes : utilise cet outil quand tu as besoin de tout leur contenu."),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "id": {"type": "string",
                       "description": "L'identifiant de la note, entre crochets dans le bloc-notes (ex. a1b2c3d4)."},
            },
            "required": ["id"],
        },
    },
    {
        "name": "ajouter_evenement",
        "description": "Ajoute un rendez-vous ou un événement dans l'agenda de Florian.",
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": _CHAMPS_RDV, "required": ["titre", "date"]},
    },
    {
        "name": "modifier_evenement",
        "description": ("Modifie un rendez-vous existant (le déplacer, changer l'heure, le lieu...). "
                        "Ne remplis que les champs à changer ; une valeur vide efface le champ."),
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": {"id": _ID_RDV, **_CHAMPS_RDV}, "required": ["id"]},
    },
    {
        "name": "supprimer_evenement",
        "description": "Supprime un rendez-vous de l'agenda, quand Florian le demande.",
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": {"id": _ID_RDV}, "required": ["id"]},
    },
    {
        "name": "meteo",
        "description": (
            "Donne la météo précise (Météo-France quand c'est possible) : maintenant, les 8 prochains jours, "
            "ou un jour heure par heure avec gel, rosée, pluie en mm, vent, direction et rafales. "
            "Utilise-le pour toute question de météo, plutôt que la recherche web. "
            "Sans lieu, c'est la position actuelle de Florian."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "lieu": {"type": "string", "description": "Une ville, ex. « Lyon ». Vide = position actuelle de Florian."},
                "date": {"type": "string", "description": "Un jour AAAA-MM-JJ pour le détail heure par heure. "
                                                          "Vide = résumé des 8 prochains jours."},
            },
        },
    },
    {
        "name": "pc",
        "description": (
            "Contrôle le PC de Florian : ouvrir une appli ou un site, régler le son et la musique, "
            "lire les infos (batterie, disque, mémoire), verrouiller, mettre en veille, éteindre, redémarrer. "
            "Veille, éteindre et redémarrer demandent la confirmation de Florian : l'outil te le dira. "
            "N'ouvre une appli QUE si Florian le demande. « bloc-notes » ici = l'appli Notepad de Windows, "
            "pas ton bloc-notes partagé (pour celui-là : outils noter / lire_note)."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(pc.ACTIONS)},
                "cible": {"type": "string", "enum": list(pc.OUVRABLES),
                          "description": "Pour « ouvrir » : l'appli ou le site."},
                "crans": {"type": "integer", "minimum": 1, "maximum": 25,
                          "description": "Pour le volume : nombre de crans de 2 % (5 par défaut = 10 %)."},
                "confirme": {"type": "boolean",
                             "description": "true seulement si Florian vient de répondre oui à ta demande de confirmation."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "fichiers",
        "description": (
            "Les fichiers du PC de Florian (son dossier personnel : Bureau, Documents, Téléchargements, OneDrive...). "
            "chercher = trouver un fichier ou dossier par des mots de son nom (dans_contenu=true : par des mots "
            "écrits DANS les documents) ; lister = voir le contenu d'un dossier ; lire = lire un document (txt, "
            "Word, PDF, Excel, LibreOffice) et aussi voir une image ou un PDF scanné ; ouvrir = l'ouvrir à l'écran "
            "avec son application habituelle (ou un dossier dans l'explorateur) ; montrer = l'afficher sélectionné "
            "dans l'explorateur. Ranger (avec confirmation de Florian, l'outil te dira quand) : creer (fichier "
            ".txt/.md/.csv/.docx avec un contenu), creer_dossier, renommer, deplacer et copier (plusieurs fichiers "
            "d'un coup vers un dossier). Rien n'est jamais supprimé ni écrasé."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(fichiers_pc.ACTIONS)},
                "chemin": {"type": "string",
                           "description": ("Chemin complet du fichier ou dossier (tel que renvoyé par chercher/lister), "
                                           "ou un nom de dossier connu : bureau, documents, téléchargements, images, "
                                           "musique, vidéos, onedrive. Pour chercher : dossier où chercher (facultatif).")},
                "recherche": {"type": "string",
                              "description": "Pour chercher : un ou plusieurs mots du nom (ex. « facture edf »)."},
                "debut": {"type": "integer", "minimum": 0,
                          "description": "Pour lire la suite d'un long document : position indiquée par l'outil."},
                "dans_contenu": {"type": "boolean",
                                 "description": "Pour chercher : true = chercher les mots dans le texte des documents."},
                "chemins": {"type": "array", "items": {"type": "string"},
                            "description": "Pour deplacer/copier : les chemins complets des fichiers ou dossiers."},
                "destination": {"type": "string",
                                "description": "Pour deplacer/copier/creer/creer_dossier : le dossier d'arrivée."},
                "nom": {"type": "string",
                        "description": "Pour creer/creer_dossier/renommer : le nouveau nom (ex. « Résumé contrat.docx »)."},
                "contenu": {"type": "string", "description": "Pour creer : le texte du nouveau fichier."},
                "confirme": {"type": "boolean",
                             "description": "true seulement si Florian vient de répondre oui à ta demande de confirmation."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "vocabulaire",
        "description": ("Apprend une déformation de la reconnaissance vocale : ce que Google écrit (« en jeu ») et "
                        "le mot voulu (« Ange »). Elle sera corrigée automatiquement ensuite. À utiliser quand "
                        "Florian te l'apprend, ou quand tu constates qu'un mot à lui est déformé de la même façon "
                        "plusieurs fois (noms, lieux, mots qu'il emploie). lister / supprimer aussi."),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["ajouter", "lister", "supprimer"]},
                "entendu": {"type": "string", "description": "Ce que la transcription écrit à tort (1 à 4 mots)."},
                "voulu": {"type": "string", "description": "Le mot ou nom correct."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "bilan_ecoute",
        "description": ("Bilan du journal d'écoute vocale (phrases comprises, ignorées et pourquoi, « stop », "
                        "fausses alertes) sur les derniers jours. Sert à proposer à Florian des améliorations "
                        "concrètes : mots à ajouter au vocabulaire, réglages à revoir. Donne aussi ce que Néo a "
                        "appris de la voix de Florian (empreinte, rythme, mots-clés, corrections apprises tout seul). "
                        "apprendre=true lance tout de suite l'apprentissage automatique (sinon il a lieu une fois par jour)."),
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": {
            "jours": {"type": "integer", "description": "Nombre de jours à regarder (7 par défaut)."},
            "apprendre": {"type": "boolean", "description": "Relire maintenant les phrases entendues et apprendre."}}},
    },
    {
        "name": "pas_pour_moi",
        "description": ("La phrase entendue ne t'était pas adressée (Florian parle à Ange, à quelqu'un d'autre, "
                        "la télé...). Néo reste silencieux et continue d'écouter. N'écris RIEN d'autre."),
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "fin_conversation",
        "description": ("Termine la conversation vocale : Néo repasse en veille (il faudra redire « Néo »). "
                        "À utiliser quand Florian conclut naturellement (« bon je te laisse », « j'y vais », "
                        "« c'est tout pour aujourd'hui », « merci pour tout, à plus »). Réponds alors en quelques mots."),
        "eager_input_streaming": True,
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "voix",
        "description": (
            "Ta voix (synthèse vocale). vitesse = parler plus lentement ou plus vite (pour une histoire à un "
            "enfant : lente ou tres_lente), juste pour cette réponse ou pour toujours ; règle-la AVANT d'écrire "
            "ta réponse. lire = lire un texte à voix haute, même quand Florian écrit au clavier. "
            "choisir = changer de voix pour de bon (eleven : la plus humaine, ElevenLabs ; agathe : femme chaleureuse, hector : homme posé et "
            "empathique, vivienne / remy : très naturelles et gratuites, yvette / denise / henri : classiques). "
            "liste = les voix disponibles. regler = ajuster la voix Microsoft actuelle (vivienne, remy...) : "
            "hauteur en Hz (-20 à +20 ; négatif = plus grave et chaud), debit en % (-30 à +30, ajouté à la "
            "vitesse), volume en % (-30 à +30) ; conseil=true revient au réglage conseillé. Ne marche pas "
            "avec agathe / hector (Deepgram)."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["vitesse", "lire", "choisir", "liste", "regler"]},
                "hauteur": {"type": "integer", "description": "Pour regler : hauteur en Hz (-20 à +20)."},
                "debit": {"type": "integer", "description": "Pour regler : débit en % (-30 à +30)."},
                "volume": {"type": "integer", "description": "Pour regler : volume en % (-30 à +30)."},
                "conseil": {"type": "boolean", "description": "Pour regler : revenir au réglage conseillé."},
                "voix": {"type": "string", "enum": ["eleven", "agathe", "hector", "vivienne", "remy", "yvette", "denise",
                                                    "henri"], "description": "Pour choisir : la nouvelle voix."},
                "vitesse": {"type": "string", "enum": ["tres_lente", "lente", "normale", "rapide", "tres_rapide"]},
                "toujours": {"type": "boolean",
                             "description": "true = garder cette vitesse ensuite ; false (défaut) = cette réponse seulement."},
                "texte": {"type": "string", "description": "Pour lire : le texte à dire à voix haute."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "reponses_rapides",
        "description": (
            "Mémorise une réponse que Néo dira ensuite INSTANTANÉMENT (sans réfléchir) quand Florian pose "
            "la même question. Pour des informations fixes : un code, une adresse, un numéro, une habitude "
            "(« Quel est le code du portail ? » → « C'est 1234. »). Jamais pour ce qui change (météo, "
            "actualité, heure). ajouter = nouvelle réponse (remplace l'ancienne si la question existe) ; "
            "lister ; supprimer."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["ajouter", "lister", "supprimer"]},
                "questions": {"type": "array", "items": {"type": "string"},
                              "description": ("La question telle que Florian la pose, et 2 à 4 variantes "
                                              "naturelles (« c'est quoi le code du portail », ...).")},
                "reponse": {"type": "string", "description": "La réponse à dire, courte et naturelle, à l'oral."},
                "id": {"type": "string", "description": "Pour supprimer : l'identifiant donné par « lister »."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "fiches",
        "description": (
            "Gère l'Espace de travail (projets, heures, tâches, contacts, journal) et Life (dépenses, "
            "documents administratifs, abonnements, véhicule, santé) et la Bibliothèque (ressources = documents, "
            "liens & articles, livres, recettes = fiches & recettes) de Florian : lister, ajouter, modifier, "
            "supprimer une fiche. Pour une question (« combien d'heures cette semaine ? »), utilise « lister » "
            "avec les dates. Les champs de chaque sous-catégorie (* = obligatoire) :\n" + fiches.aide_champs()
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lister", "ajouter", "modifier", "supprimer"]},
                "categorie": {"type": "string", "enum": list(fiches.SECTION_DE)},
                "id": {"type": "string", "description": "Pour modifier / supprimer : l'identifiant entre crochets."},
                "champs": {"type": "object",
                           "description": "Pour ajouter / modifier : les champs, ex. {\"date\": \"2026-12-07\", "
                                          "\"debut\": \"08:00\"}. En modification, une valeur vide efface le champ."},
                "depuis": {"type": "string", "description": "Pour lister : date de début AAAA-MM-JJ (facultatif)."},
                "jusqua": {"type": "string", "description": "Pour lister : date de fin AAAA-MM-JJ (facultatif)."},
            },
            "required": ["action", "categorie"],
        },
    },
    {
        "name": "discussions",
        "description": (
            "Les discussions sauvegardées dans la Bibliothèque. « sauvegarder » range la conversation en cours "
            "(avec un titre et un classement : travail, perso, idées, recherches, administratif... ; une conversation "
            "déjà sauvegardée est mise à jour). « lister » donne les discussions, « lire » relit une ancienne discussion "
            "(pour retrouver ce qui s'est dit), « classer » change le titre ou le classement."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["sauvegarder", "lister", "lire", "classer"]},
                "id": {"type": "string", "description": "Pour lire / classer : l'identifiant entre crochets."},
                "titre": {"type": "string", "description": "Un titre court et clair."},
                "classement": {"type": "string", "description": "Un classement en un ou deux mots, en minuscules."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "agents",
        "description": (
            "Les agents de Néo. Assistants spécialisés : « activer_assistant » (quand Florian demande à parler "
            "à l'un d'eux, ex. « passe-moi le comptable ») et « revenir_a_neo ». Tâches automatiques (consignes que "
            "tu exécutes seul à heure fixe) : « creer_tache », « modifier_tache », « supprimer_tache ». "
            "« lister » donne les assistants et les tâches."
        ),
        "eager_input_streaming": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["lister", "activer_assistant", "revenir_a_neo",
                                                      "creer_tache", "modifier_tache", "supprimer_tache"]},
                "assistant": {"type": "string", "description": "Le nom de l'assistant (ou son identifiant). Pour une "
                                                               "tâche : l'assistant qui l'exécute (vide = Néo)."},
                "id": {"type": "string", "description": "Pour modifier / supprimer une tâche : son identifiant."},
                "nom": {"type": "string", "description": "Le nom court de la tâche."},
                "consigne": {"type": "string", "description": "Ce que tu devras faire à chaque exécution, écrit "
                                                              "comme une demande de Florian."},
                "frequence": {"type": "string", "enum": ["quotidien", "hebdomadaire", "mensuel"]},
                "jour": {"type": "integer", "description": "Hebdomadaire : 0 = lundi ... 6 = dimanche. "
                                                           "Mensuel : jour du mois, de 1 à 28."},
                "heure": {"type": "string", "description": "Heure HH:MM."},
                "actif": {"type": "boolean", "description": "true = la tâche tourne (par défaut à la création)."},
                "voix": {"type": "boolean", "description": "true = tu lis le résultat à voix haute."},
                "lot": {"type": "boolean", "description": "true = tâche non urgente traitée en différé par l'API "
                                                          "Batch (moitié prix, résultat en général en moins "
                                                          "d'une heure). Conseillé pour les veilles et résumés."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "orchestrateur",
        "description": "L'orchestrateur choisit pour chaque demande l'IA la moins chère qui fera bien le travail "
                       "(petites demandes → Haiku ; questions courantes → Sonnet à l'oral, Haiku conseillé par l'IA "
                       "choisie à l'écrit ; demandes exigeantes → l'IA choisie). Utilise cet outil quand Florian "
                       "demande quelle IA répond, veut forcer une IA (« passe sur Haiku », « utilise toujours "
                       "Sonnet », « coupe l'orchestrateur ») ou activer/couper le conseiller. action « etat » : "
                       "l'état et les chiffres ; « regler » : change le mode et/ou le conseiller (effet dès sa "
                       "prochaine demande). Pour changer l'IA choisie elle-même, c'est le clic sur sa carte.",
        "input_schema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["etat", "regler"]},
                "mode": {"type": "string", "enum": ["auto", "rapide", "courant", "choisie"],
                         "description": "auto = l'orchestrateur décide ; rapide = toujours Haiku ; courant = "
                                        "toujours Sonnet ; choisie = toujours l'IA choisie (orchestrateur coupé)."},
                "conseiller": {"type": "boolean", "description": "true = Haiku peut consulter l'IA choisie "
                                                                 "(outil advisor) ; false = jamais."},
                "vocal_haiku": {"type": "boolean", "description": "true = à l'oral aussi, les questions courantes "
                                                                  "vont à Haiku conseillé par l'IA choisie (moins "
                                                                  "cher ; quelques secondes de plus quand il "
                                                                  "consulte) ; false = Sonnet à l'oral."},
            },
            "required": ["action"],
        },
    },
]
OUTILS.append({
    "name": "telephone",
    "description": (
        "Agit sur le téléphone Android de Florian (appli Néo) : envoyer un SMS, passer un appel, préparer un mail, "
        "ouvrir n'importe quelle appli installée, ouvrir un lien (itinéraire Maps « geo:0,0?q=adresse », "
        "message WhatsApp « https://wa.me/33612345678?text=... », site…), lister les applis, chercher un contact. "
        "SMS et appel : l'outil te demandera la confirmation de Florian (relis-lui le destinataire et le message). "
        "Le destinataire peut être un nom de contact ou un numéro. Mail : il s'ouvre tout prêt, Florian appuie "
        "sur Envoyer. N'agis QUE si Florian le demande.\n"
        "MUSIQUE / VIDÉOS : « media » (commande lecture, pause, suivant, precedent, aleatoire, repeter, infos = ce "
        "qui joue) agit sur l'appli qui joue en ce moment ; « musique » lance directement une recherche "
        "(titre, artiste, album, playlist) dans une appli (YouTube Music par défaut).\n"
        "PILOTER N'IMPORTE QUELLE APPLI : « ecran » lit l'écran du téléphone (éléments numérotés) ; puis "
        "« toucher » / « appui_long » un élément, « ecrire » du texte (dans l'élément donné ou le champ actif, "
        "valider=true pour lancer la recherche), « defiler » (direction), « bouton » (retour, accueil, recents, "
        "notifications, reglages_rapides). Chaque action renvoie le nouvel écran : enchaîne jusqu'au bout "
        "(ex. ouvrir_appli YouTube Music → ecran → toucher « Bibliothèque » → toucher la playlist → toucher "
        "« Aléatoire »). Si l'élément voulu n'est pas visible, fais défiler. Avant toute action qui envoie un "
        "message, publie, achète, paie, supprime ou change un réglage important : demande d'abord à Florian."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(telephone.ACTIONS)},
            "destinataire": {"type": "string",
                             "description": "sms / appeler / contact : nom du contact ou numéro. mail : nom(s) ou adresse(s), séparés par des virgules."},
            "texte": {"type": "string", "description": "Le texte du SMS ou du mail."},
            "sujet": {"type": "string", "description": "Le sujet du mail."},
            "appli": {"type": "string", "description": "ouvrir_appli : le nom de l'appli (ex. « Spotify », « appareil photo »)."},
            "lien": {"type": "string", "description": "lien : l'adresse à ouvrir (https:, geo:, etc.)."},
            "commande": {"type": "string", "enum": list(telephone.MEDIA), "description": "Pour « media »."},
            "recherche": {"type": "string", "description": "musique : ce qu'il faut chercher et jouer."},
            "element": {"type": "integer", "minimum": 1,
                        "description": "toucher / appui_long / ecrire / defiler : le numéro de l'élément vu avec « ecran »."},
            "direction": {"type": "string", "enum": ["bas", "haut", "gauche", "droite"],
                          "description": "defiler : vers où aller dans la liste (bas = voir la suite)."},
            "valider": {"type": "boolean", "description": "ecrire : appuyer sur Entrée / Rechercher après."},
            "bouton": {"type": "string", "enum": list(telephone.BOUTONS), "description": "Pour « bouton »."},
            "confirme": {"type": "boolean",
                         "description": "true seulement si Florian vient de répondre oui à ta demande de confirmation."},
        },
        "required": ["action"],
    },
})
from neo.trading import vocal as trading_vocal
OUTILS.append(trading_vocal.OUTIL)                # Néo Trading : portefeuille, pourquoi, avis, bilan, leçon…
OUTILS_DU_PC = {"pc", "fichiers"}                 # en ligne : seulement si l'agent du PC est là (agent_relais)

# Une tâche automatique ne contrôle jamais le PC, ses fichiers ni les agents
OUTILS_INTERDITS_AUTO = {"pc", "fichiers", "telephone", "agents", "voix", "fin_conversation", "pas_pour_moi", "orchestrateur"}
_question_en_cours = None                    # la dernière question de Florian (pour sauvegarder la discussion)

# Outil "serveur" : la recherche web est faite directement chez Anthropic
RECHERCHE_WEB = {
    "type": "web_search_20260209",
    "name": "web_search",
    "max_uses": 5,   # au maximum 5 recherches par réponse (pour limiter le coût)
    "user_location": {"type": "approximate", "country": "FR", "timezone": "Europe/Paris"},
}

# Sécurité : nombre maximum d'allers-retours avec les outils pour une seule réponse
MAX_ETAPES = 6
MAX_ETAPES_TELEPHONE = 25       # piloter une appli du téléphone (lire l'écran, toucher, relire…) demande plus d'étapes

# « Stop ! » : Florian peut interrompre la réponse en cours (pas les tâches automatiques)
_interruption = threading.Event()


def interrompre():
    _interruption.set()


def _bilan_a_proposer():
    """Une fois par semaine au plus : le nombre de phrases ignorées, si ça vaut la peine d'en parler (sinon 0)."""
    reglages = memoire._lire(config.FICHIER_REGLAGES)
    reglages = reglages if isinstance(reglages, dict) else {}
    dernier = reglages.get("bilan_propose")
    try:
        if dernier and datetime.now() - datetime.fromisoformat(dernier) < timedelta(days=7):
            return 0
    except ValueError:
        pass
    ignores = journal_vocal.compter_ignores(7)
    if ignores < 3:
        return 0
    reglages["bilan_propose"] = datetime.now().isoformat(timespec="seconds")
    memoire._ecrire(config.FICHIER_REGLAGES, reglages)
    return ignores


def _attendre_porte(porte, annulation):
    """Réponse préparée en avance : attend le feu vert (ta phrase est bien finie). False si elle est annulée."""
    while not porte.wait(0.05):
        if (annulation is not None and annulation.is_set()) or _interruption.is_set():
            return False
    return not (annulation is not None and annulation.is_set())


def _lire_texte(bloc, champ):
    """Récupère un champ texte non vide dans la demande de Claude (ou None si invalide)."""
    valeur = bloc.input.get(champ) if isinstance(bloc.input, dict) else None
    if isinstance(valeur, str) and valeur.strip():
        return valeur.strip()
    return None


def _liste_souvenirs():
    """La liste exacte des souvenirs, renvoyée à Claude quand il n'a pas trouvé le bon."""
    actuels = memoire.charger_souvenirs()
    liste = "\n".join(f"- {s}" for s in actuels) if actuels else "(aucun souvenir)"
    return f"Souvenirs actuels :\n{liste}"


def _outil_agenda(bloc, resultat):
    """Exécute les 3 outils de l'agenda."""
    entree = bloc.input if isinstance(bloc.input, dict) else {}
    identifiant = str(entree.get("id", "")).strip("[] ")
    if bloc.name == "ajouter_evenement":
        rdv, erreur = agenda.ajouter(entree, "neo")
    elif bloc.name == "modifier_evenement":
        rdv, erreur = agenda.modifier(identifiant, entree)
    else:
        rdv = agenda.supprimer(identifiant)
        erreur = None if rdv else "Rendez-vous introuvable : vérifie l'identifiant entre crochets."
    if erreur:
        return {**resultat, "is_error": True, "content": erreur}
    action = {"ajouter_evenement": "ajoute", "modifier_evenement": "modifie", "supprimer_evenement": "supprime"}
    evenements.emettre("agenda_" + action[bloc.name], texte=agenda.decrire(rdv))
    return {**resultat, "content": f"C'est fait : {agenda.decrire(rdv)}"}


def _outil_meteo(bloc, resultat):
    """Exécute l'outil météo."""
    lieu, jour = _lire_texte(bloc, "lieu"), _lire_texte(bloc, "date")
    if jour and not agenda.FORMAT_DATE.match(jour):
        return {**resultat, "is_error": True, "content": "La date doit être au format AAAA-MM-JJ."}
    try:
        if lieu:
            trouve = meteo.trouver_lieu(lieu)
            if trouve is None:
                return {**resultat, "is_error": True, "content": f"Je ne trouve pas le lieu « {lieu} »."}
            lat, lon, nom = trouve
        elif meteo.position_actuelle:
            lat, lon, ville = meteo.position_actuelle
            nom = f"{ville or 'ville inconnue'} (position actuelle de Florian)"
        else:
            return {**resultat, "is_error": True,
                    "content": "La position de Florian est inconnue (fenêtre Météo fermée) : demande-lui sa ville."}
        texte = meteo.resume(lat, lon, nom, jour)
    except (OSError, ValueError, KeyError) as erreur:      # pas d'internet, réponse inattendue...
        return {**resultat, "is_error": True, "content": f"Météo indisponible : {erreur}"}
    if texte is None:
        return {**resultat, "is_error": True, "content": "Pas de prévision pour cette date (8 jours maximum)."}
    evenements.emettre("meteo_consultee", lieu=nom)
    return {**resultat, "content": texte}


def _outil_fiches(bloc, resultat):
    """Exécute l'outil des fiches (Espace de travail et Life)."""
    entree = bloc.input if isinstance(bloc.input, dict) else {}
    action, categorie = entree.get("action"), entree.get("categorie")
    section = fiches.SECTION_DE.get(categorie)
    if section is None or action not in ("lister", "ajouter", "modifier", "supprimer"):
        return {**resultat, "is_error": True, "content": f"Action ou sous-catégorie invalide : {entree!r}."}
    identifiant = str(entree.get("id", "")).strip("[] ")
    if action == "lister":
        depuis, jusqua = entree.get("depuis") or None, entree.get("jusqua") or None
        for d in (depuis, jusqua):
            if d is not None and (not isinstance(d, str) or not agenda.FORMAT_DATE.match(d)):
                return {**resultat, "is_error": True, "content": "Les dates doivent être au format AAAA-MM-JJ."}
        return {**resultat, "content": fiches.lister_texte(section, categorie, depuis, jusqua)}
    if action == "ajouter":
        fiche, erreur = fiches.ajouter(section, categorie, entree.get("champs"), "neo")
    elif action == "modifier":
        fiche, erreur = fiches.modifier(section, categorie, identifiant, entree.get("champs"))
    else:
        fiche = fiches.supprimer(section, categorie, identifiant)
        erreur = None if fiche else "Fiche introuvable : vérifie l'identifiant entre crochets (liste d'abord)."
    if erreur:
        return {**resultat, "is_error": True, "content": erreur}
    nom = fiches.SECTIONS[section]["categories"][categorie]["nom"]
    titre = fiche.get(fiches.SECTIONS[section]["categories"][categorie]["titre"]) or fiche.get("date", "")
    evenements.emettre("fiche_" + {"ajouter": "ajoutee", "modifier": "modifiee", "supprimer": "supprimee"}[action],
                       texte=f"{nom} : {titre}".strip(" :"))
    evenements.emettre("fiches_modifiees", section=section, categorie=categorie)
    return {**resultat, "content": f"C'est fait : {fiches.decrire(section, categorie, fiche)}"}


def _outil_discussions(bloc, resultat):
    """Exécute l'outil des discussions sauvegardées."""
    entree = bloc.input if isinstance(bloc.input, dict) else {}
    action, identifiant = entree.get("action"), str(entree.get("id", "")).strip("[] ")
    titre = entree.get("titre") if isinstance(entree.get("titre"), str) else None
    classement = entree.get("classement") if isinstance(entree.get("classement"), str) else None
    if action == "lister":
        return {**resultat, "content": discussions.lister_texte()}
    if action == "lire":
        texte = discussions.lire_texte(identifiant)
        if texte is None:
            return {**resultat, "is_error": True, "content": "Discussion introuvable (liste-les d'abord)."}
        return {**resultat, "content": texte}
    if action == "sauvegarder":
        messages = list(memoire.charger_historique())
        if _question_en_cours:
            messages.append({"role": "user", "content": _question_en_cours})
        d, erreur = discussions.sauvegarder(messages, titre, classement)
        if erreur:
            return {**resultat, "is_error": True, "content": erreur}
    elif action == "classer":
        d = discussions.modifier(identifiant, titre, classement)
        if d is None:
            return {**resultat, "is_error": True, "content": "Discussion introuvable (liste-les d'abord)."}
    else:
        return {**resultat, "is_error": True, "content": f"Action inconnue : {action!r}."}
    evenements.emettre("discussions_modifiees")
    evenements.emettre("discussion_rangee", texte=f"{d['titre']} ({d['classement']})")
    return {**resultat, "content": f"C'est rangé dans la Bibliothèque : « {d['titre']} », classement « {d['classement']} »."}


def _outil_agents(bloc, resultat):
    """Exécute l'outil des agents (assistants et tâches automatiques)."""
    entree = bloc.input if isinstance(bloc.input, dict) else {}
    action = entree.get("action")
    if action == "lister":
        return {**resultat, "content": agents.lister_texte()}
    if action in ("activer_assistant", "revenir_a_neo"):
        a, erreur = agents.activer(entree.get("assistant") if action == "activer_assistant" else None)
        if erreur:
            return {**resultat, "is_error": True, "content": f"{erreur}\n{agents.lister_texte()}"}
        evenements.emettre("assistant_change", assistant=a["nom"] if a else None)
        if a:
            return {**resultat, "content": f"L'assistant « {a['nom']} » est activé : à partir du prochain message, "
                                           f"tu suivras ses consignes. Présente-le en une phrase."}
        return {**resultat, "content": "Tu redeviens Néo, sans assistant spécialisé."}
    champs = {k: v for k, v in entree.items() if k in ("nom", "consigne", "frequence", "jour", "heure", "actif", "voix", "lot")}
    if "assistant" in entree:
        champs["agent"] = entree.get("assistant") or None
    identifiant = str(entree.get("id", "")).strip("[] ")
    if action == "creer_tache":
        champs.setdefault("actif", True)
        t, erreur = agents.ajouter_tache(champs)
    elif action == "modifier_tache":
        t, erreur = agents.modifier_tache(identifiant, champs)
    elif action == "supprimer_tache":
        t = agents.supprimer_tache(identifiant)
        erreur = None if t else "Tâche introuvable (liste-les d'abord)."
    else:
        return {**resultat, "is_error": True, "content": f"Action inconnue : {action!r}."}
    if erreur:
        return {**resultat, "is_error": True, "content": erreur}
    evenements.emettre("agents_modifies")
    mot = {"creer_tache": "créée", "modifier_tache": "modifiée", "supprimer_tache": "supprimée"}[action]
    evenements.emettre("tache_auto_rangee", texte=f"Tâche automatique {mot} : {t['nom']}")
    return {**resultat, "content": f"Tâche {mot} : {agents.decrire_tache(t)}"}


def _executer_outil(bloc, automatique=False):
    """Exécute l'outil demandé par Claude et prépare le compte rendu à lui renvoyer."""
    resultat = {"type": "tool_result", "tool_use_id": bloc.id}
    if automatique and bloc.name in OUTILS_INTERDITS_AUTO:     # double sécurité
        return {**resultat, "is_error": True, "content": "Outil interdit pendant une tâche automatique."}

    if bloc.name == "trading":
        texte, erreur = trading_vocal.executer(bloc.input if isinstance(bloc.input, dict) else {}, automatique)
        return {**resultat, "content": texte, **({"is_error": True} if erreur else {})}

    if bloc.name == "orchestrateur":
        entree = bloc.input if isinstance(bloc.input, dict) else {}
        if entree.get("action") == "regler":
            _, erreur = orchestrateur.regler(entree.get("mode"), entree.get("conseiller"), entree.get("vocal_haiku"))
            if erreur:
                return {**resultat, "is_error": True, "content": erreur}
            return {**resultat, "content": "C'est réglé (effet dès la prochaine demande). " + orchestrateur.decrire()}
        return {**resultat, "content": orchestrateur.decrire()}

    if bloc.name == "memoriser":
        fait = _lire_texte(bloc, "fait")
        if fait is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut un champ 'fait' avec du texte."}
        origine = bloc.input.get("origine")
        if origine not in ("florian", "neo"):
            origine = "neo"            # valeur absente ou bizarre : on considère que c'est Néo
        memoire.ajouter_souvenir(fait, origine, _lire_texte(bloc, "rubrique"))
        evenements.emettre("souvenir_ajoute", fait=fait, origine=origine)
        return {**resultat, "content": "C'est enregistré."}

    if bloc.name == "oublier":
        souvenir = _lire_texte(bloc, "souvenir")
        if souvenir is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut un champ 'souvenir' avec du texte."}
        if memoire.retirer_souvenir(souvenir):
            evenements.emettre("souvenir_oublie", souvenir=souvenir)
            return {**resultat, "content": "C'est oublié."}
        # Pas trouvé : on renvoie la liste exacte pour que Claude puisse réessayer
        return {**resultat, "is_error": True,
                "content": f"Souvenir introuvable, rien n'a été supprimé. {_liste_souvenirs()}"}

    if bloc.name == "classer":
        souvenir, rubrique = _lire_texte(bloc, "souvenir"), _lire_texte(bloc, "rubrique")
        if souvenir is None or rubrique is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut 'souvenir' et 'rubrique'."}
        nouvelle = memoire.classer_souvenir(souvenir, rubrique)
        if nouvelle:
            evenements.emettre("souvenir_classe", souvenir=souvenir, rubrique=nouvelle)
            return {**resultat, "content": f"C'est rangé dans « {nouvelle} »."}
        return {**resultat, "is_error": True,
                "content": f"Souvenir introuvable, rien n'a été rangé. {_liste_souvenirs()}"}

    if bloc.name == "noter":
        texte = _lire_texte(bloc, "texte")
        if texte is None:
            return {**resultat, "is_error": True,
                    "content": f"Entrée invalide : {bloc.input!r}. Il faut un champ 'texte'."}
        memoire.ajouter_note(texte, "neo")
        evenements.emettre("note_ajoutee", texte=texte)
        return {**resultat, "content": "C'est noté."}

    if bloc.name == "supprimer_note":
        identifiant = _lire_texte(bloc, "id")
        note = memoire.supprimer_note(identifiant.strip("[] ")) if identifiant else None
        if note is None:
            return {**resultat, "is_error": True,
                    "content": "Note introuvable : vérifie l'identifiant entre crochets dans le bloc-notes."}
        evenements.emettre("note_supprimee", texte=note["texte"])
        return {**resultat, "content": "Note supprimée."}

    if bloc.name == "lire_note":
        identifiant = (_lire_texte(bloc, "id") or "").strip("[] ")
        note = next((n for n in memoire.charger_notes() if n.get("id") == identifiant), None)
        if note is None:
            return {**resultat, "is_error": True,
                    "content": "Note introuvable : vérifie l'identifiant entre crochets dans le bloc-notes."}
        return {**resultat, "content": note["texte"]}

    if bloc.name in ("ajouter_evenement", "modifier_evenement", "supprimer_evenement"):
        return _outil_agenda(bloc, resultat)

    if bloc.name == "meteo":
        return _outil_meteo(bloc, resultat)

    if bloc.name == "fiches":
        return _outil_fiches(bloc, resultat)

    if bloc.name == "discussions":
        return _outil_discussions(bloc, resultat)

    if bloc.name == "agents":
        return _outil_agents(bloc, resultat)

    if bloc.name == "telephone":
        texte, erreur = telephone.executer(bloc.input)
        if erreur:
            return {**resultat, "is_error": True, "content": erreur}
        evenements.emettre("pc_action", texte="📱 " + texte.splitlines()[0])
        return {**resultat, "content": texte}

    if bloc.name == "pc":
        entree = bloc.input if isinstance(bloc.input, dict) else {}
        texte, erreur = agent_relais.executer("pc", entree)     # ici, ou sur le PC quand Néo est en ligne
        if erreur:
            return {**resultat, "is_error": True, "content": erreur}
        evenements.emettre("pc_action", texte=texte.splitlines()[0] if entree.get("action") != "infos" else "infos lues")
        return {**resultat, "content": texte}

    if bloc.name == "vocabulaire":
        entree = bloc.input if isinstance(bloc.input, dict) else {}
        action = entree.get("action")
        if action == "lister":
            return {**resultat, "content": vocabulaire.decrire()}
        if action == "supprimer":
            ok = vocabulaire.supprimer(entree.get("entendu"))
            return {**resultat, "content": "Correction retirée." if ok else "Introuvable. " + vocabulaire.decrire()}
        if action == "ajouter" and vocabulaire.ajouter(entree.get("entendu"), entree.get("voulu")):
            evenements.emettre("info", message=f"Vocabulaire appris : « {entree.get('entendu')} » → « {entree.get('voulu')} »")
            return {**resultat, "content": "C'est appris : ce sera corrigé automatiquement."}
        return {**resultat, "is_error": True, "content": "Il faut « entendu » et « voulu » (différents)."}

    if bloc.name == "bilan_ecoute":
        jours = bloc.input.get("jours") if isinstance(bloc.input, dict) else None
        jours = jours if isinstance(jours, int) and 1 <= jours <= 60 else 7
        texte = journal_vocal.bilan(jours)
        try:
            from neo import apprentissage_voix
            if isinstance(bloc.input, dict) and bloc.input.get("apprendre"):
                r = apprentissage_voix.analyser(force=True)
                texte += ("\n\nApprentissage lancé : " + (f"{r['phrases']} phrases relues, corrections "
                          f"{', '.join(r['corrections']) or 'aucune'}, nouveaux mots {', '.join(r['mots']) or 'aucun'}."
                          if r else "pas de nouvelles phrases à relire."))
            texte += "\n\nCe que Néo sait de ta voix :\n" + apprentissage_voix.decrire()
        except Exception as e:
            texte += f"\n\n(apprentissage de la voix indisponible : {e})"
        return {**resultat, "content": texte}

    if bloc.name == "pas_pour_moi":
        evenements.emettre("pas_pour_moi")
        return {**resultat, "content": "Ignoré. Ne réponds rien."}

    if bloc.name == "fin_conversation":
        evenements.emettre("fin_conversation")
        return {**resultat, "content": "La conversation se termine après ta réponse : dis au revoir en quelques mots."}

    if bloc.name == "voix" and isinstance(bloc.input, dict) and bloc.input.get("action") in ("choisir", "liste"):
        if bloc.input["action"] == "liste":
            return {**resultat, "content": "Voix disponibles (actuelle : " + voix.voix_choisie() + ") : " + " ; ".join(
                f"{nom} = {desc}" for nom, (_m, _i, desc) in voix.VOIX.items())}
        if not voix.choisir_voix(bloc.input.get("voix")):
            return {**resultat, "is_error": True, "content": "Voix inconnue."}
        evenements.emettre("info", message=f"Nouvelle voix : {bloc.input.get('voix')}")
        evenements.emettre("voix_modifiee")
        return {**resultat, "content": f"C'est fait : ta réponse sera déjà dite avec la voix {bloc.input.get('voix')}."}

    if bloc.name == "voix":
        entree = bloc.input if isinstance(bloc.input, dict) else {}
        if entree.get("action") == "vitesse":
            toujours = entree.get("toujours") is True
            valeur = voix.regler_vitesse(entree.get("vitesse"), pour_cette_reponse=not toujours)
            if valeur is None:
                return {**resultat, "is_error": True, "content": "Vitesse inconnue."}
            return {**resultat, "content": f"Vitesse de la voix : {entree.get('vitesse')} ({valeur})"
                                           + (", gardée ensuite." if toujours else ", pour cette réponse.")}
        if entree.get("action") == "lire":
            texte = _lire_texte(bloc, "texte")
            if texte is None:
                return {**resultat, "is_error": True, "content": "Il manque le texte à lire."}
            voix.dire(texte, sous_titre=False)
            return {**resultat, "content": "Le texte est lu à voix haute. Ne le recopie pas dans ta réponse."}
        if entree.get("action") == "regler":
            r = voix.regler_voix(None, entree.get("hauteur"), entree.get("debit"), entree.get("volume"),
                                 retour_conseil=entree.get("conseil") is True)
            if r is None:
                return {**resultat, "is_error": True,
                        "content": "La voix actuelle ne se règle pas (seules les voix Microsoft : vivienne, remy...)."}
            evenements.emettre("voix_modifiee")
            return {**resultat, "content": f"Voix réglée : hauteur {r['hauteur']:+d} Hz, débit {r['debit']:+d} %, "
                                           f"volume {r['volume']:+d} %. Ta réponse sera déjà dite comme ça."}
        return {**resultat, "is_error": True, "content": "Action inconnue : vitesse, lire ou regler."}

    if bloc.name == "reponses_rapides":
        entree = bloc.input if isinstance(bloc.input, dict) else {}
        action = entree.get("action")
        if action == "lister":
            return {**resultat, "content": reponses_rapides.decrire()}
        if action == "supprimer":
            if reponses_rapides.supprimer(str(entree.get("id", "")).strip("[] ")):
                return {**resultat, "content": "Réponse oubliée."}
            return {**resultat, "is_error": True, "content": "Identifiant introuvable. " + reponses_rapides.decrire()}
        if action == "ajouter":
            questions = entree.get("questions")
            fiche = reponses_rapides.ajouter(questions if isinstance(questions, list) else [], entree.get("reponse"))
            if fiche is None:
                return {**resultat, "is_error": True, "content": "Il faut au moins une question et une réponse."}
            evenements.emettre("info", message=f"Réponse instantanée mémorisée : « {fiche['questions'][0]} »")
            return {**resultat, "content": "C'est mémorisé : la prochaine fois, je répondrai instantanément."}
        return {**resultat, "is_error": True, "content": "Action inconnue : ajouter, lister ou supprimer."}

    if bloc.name == "fichiers":
        entree = bloc.input if isinstance(bloc.input, dict) else {}
        action = entree.get("action")
        texte, erreur = agent_relais.executer("fichiers", entree)   # ici, ou sur le PC quand Néo est en ligne
        if erreur:
            return {**resultat, "is_error": True, "content": erreur}
        if action in ("ouvrir", "montrer", "creer", "creer_dossier", "renommer", "deplacer", "copier"):
            evenements.emettre("pc_action", texte=texte.splitlines()[0])
        return {**resultat, "content": texte}

    return {**resultat, "is_error": True, "content": f"Outil inconnu : {bloc.name}"}


EXTRAIT_NOTE = 600   # au-delà, une note n'est montrée qu'en extrait (Néo la lit en entier avec « lire_note »)


def _extrait_note(texte):
    """Une note courte telle quelle ; une note longue coupée, pour ne pas alourdir chaque message."""
    if len(texte) <= EXTRAIT_NOTE:
        return texte
    return (texte[:EXTRAIT_NOTE].rstrip() + f"… [note longue de {len(texte)} caractères, "
            "outil « lire_note » pour la lire en entier]")


CHAMPS_RESUME = ("action", "lieu", "date", "recherche", "chemin", "titre", "cible", "texte", "fait", "id")


def _resume_outil(bloc):
    """« meteo (lieu=Paris, date=2026-12-06) » : la trace d'un outil utilisé, gardée dans l'historique."""
    entree = bloc.input if isinstance(bloc.input, dict) else {}
    details = ", ".join(f"{c}={str(entree[c])[:60]}" for c in CHAMPS_RESUME if entree.get(c) not in (None, ""))
    return f"{bloc.name} ({details})" if details else bloc.name


_HISTOIRE_ORALE = re.compile(r"\b(racont\w*|invent\w*|imagin\w*|dis[- ]moi|lis[- ]moi)\b.{0,30}"
                             r"\b(une|un|petite|nouvelle|autre)\s+(?:(?:petite|nouvelle|autre|belle)\s+)?(histoire|conte)", re.I)


def _ouverture_histoire(question):
    """Les deux premières phrases d'une histoire demandée à l'oral, écrites par l'IA la plus rapide (≈ 1 s).
    "" si ce n'est pas une demande d'histoire inventée, ou si l'IA rapide ne répond pas."""
    if not question or not _HISTOIRE_ORALE.search(question):
        return ""
    from neo import conteur
    from neo.trading import neo_trader
    consigne = ("Tu es Néo, un conteur qui parle à voix haute, en français. Florian te demande une histoire. "
                "Écris SEULEMENT ses deux premières phrases (35 mots au plus) : pas de titre, pas de guillemets, "
                "pas de préambule (« Bien sûr », « Voici »), juste le début de l'histoire, qui pose le décor et "
                "le personnage. « Pour Ange » veut dire que l'histoire est destinée à Ange (l'enfant qui l'écoute) : "
                "ne donne pas son nom à un personnage, sauf si c'est demandé. Réglages de ses histoires :\n" + conteur.reglages_texte() + "\n"
                "Si ce n'est PAS une demande d'histoire inventée (l'histoire vraie d'un pays ou d'une personne, "
                "lire une histoire déjà écrite, continuer une histoire en cours...), réponds seulement : NON")
    try:
        texte = neo_trader._appeler(config.MODELE_RAPIDE, consigne, question, jetons=600, effort="low").strip()
    except Exception:
        return ""
    texte = texte.strip("«»\"' \n")
    if not texte or texte.upper().startswith("NON") or texte.startswith("(") or len(texte) > 400:
        return ""
    return texte


def repondre(conversation, souvenirs, vocal=False, automatique=None, porte=None, annulation=None):
    """Envoie la conversation à Claude, exécute ses outils si besoin, et renvoie sa réponse.
    automatique = une tâche automatique (dict) : son IA, son assistant, et pas d'accès au PC.
    porte / annulation (anticipation) : Claude prépare sa réponse pendant que Florian finit sa phrase,
    mais rien n'est affiché, dit ni exécuté avant que « porte » soit ouverte ; « annulation » = brouillon jeté."""
    global _question_en_cours
    # Le "client" est l'objet qui sait parler à l'API Claude.
    # Il trouve tout seul ta clé (chargée depuis .env par config.py).
    client = anthropic.Anthropic()
    if automatique is None:
        pc.nouveau_tour()        # un nouveau message de Florian (sert aux confirmations)
        agent_relais.nouveau_tour()
        telephone.nouveau_tour()
        dernier = conversation[-1] if conversation else {}
        _question_en_cours = dernier.get("content") if isinstance(dernier.get("content"), str) else None
        assistant = agents.assistant_actif()
    else:
        assistant = agents.trouver_assistant(automatique["agent"]) if automatique.get("agent") else None

    # Les consignes sont rangées de la plus stable à la plus changeante, pour que Claude puisse les garder
    # en cache (prompt caching) : il répond plus vite et elles coûtent ~10 fois moins cher.
    #  1) la personnalité (ne change jamais)   2) ce que Néo sait (change de temps en temps)
    #  3) l'heure (change chaque minute) : à la toute fin, après la conversation
    maintenant = datetime.now()
    fixe = personnalite.SYSTEME
    if vocal:
        fixe += personnalite.CONSIGNES_VOCALES   # réponses adaptées à l'oral
    if automatique is not None:
        fixe += (f"\n\nTÂCHE AUTOMATIQUE « {automatique['nom']} » : Florian n'est peut-être pas devant l'écran. "
                 "Exécute la consigne directement, sans poser de question, et donne un résultat court et clair. "
                 "Tu ne peux pas contrôler le PC pendant une tâche automatique.")
    systeme = ""
    if souvenirs:
        systeme += "\n\nCe que tu sais sur Florian :\n" + "\n".join(
            f"- {s['texte']}  [rubrique : {s['rubrique']}]" + ("  (important pour Florian)" if s.get("important") else "")
            for s in souvenirs)
    notes = memoire.charger_notes()[-50:]   # les 50 notes les plus récentes
    if notes:
        systeme += "\n\nLe bloc-notes partagé avec Florian :\n" + "\n".join(
            f"- [{n['id']}] {_extrait_note(n['texte'])}" for n in notes)
    rdv = agenda.a_venir(60)
    if rdv:
        systeme += "\n\nL'agenda de Florian (60 prochains jours) :\n" + "\n".join(
            f"- [{e['id']}] {agenda.decrire(e)}" for e in rdv)
    projets = [p for p in fiches.charger("travail", "projets") if p.get("etat", "en cours") != "terminé"]
    if projets:
        systeme += "\n\nLes projets en cours de Florian (identifiant à utiliser dans le champ « projet ») :\n" + \
            "\n".join(f"- [{p['id']}] {p['nom']}" for p in projets)
    contacts = fiches.charger("travail", "contacts")[:40]
    if contacts:
        systeme += "\n\nSes contacts (identifiant pour le champ « client ») :\n" + \
            "\n".join(f"- [{c['id']}] {c['nom']}" for c in contacts)
    a_reprendre, suivis = fiches.suivis_a_reprendre()
    if suivis:
        systeme += "\n\nCe que tu suis dans la vie de Florian (fiches « suivi », pour lui en reparler) :\n" + "\n".join(
            f"- [{f['id']}] {f.get('sujet', '?')}" + (f" ({f['type']})" if f.get("type") else "")
            + (f" — dernier point : {str(f['point'])[:160]}" if f.get("point") else "")
            + (f" — à reprendre le {f['prochaine']}" if f.get("prochaine") else "") for f in suivis[:25])
    if a_reprendre:
        systeme += ("\n\nSUJETS À REPRENDRE MAINTENANT (leur date est arrivée) : glisse-en UN, naturellement, au bon "
                    "moment (pas au milieu d'une tâche ni d'une question pressée), comme un ami qui se souvient : "
                    + " ; ".join(f"[{f['id']}] {f.get('sujet', '?')}" for f in a_reprendre[:5])
                    + ". Après en avoir parlé, mets à jour sa fiche (dernier point, prochaine date ou état).")
    try:
        from neo.trading import autonome as trading_autonome, service as trading_service
        rapport = trading_autonome.pour_neo(trading_service.charger())
    except Exception:
        rapport = None
    if rapport:
        systeme += ("\n\nRAPPORT DU JOUR DE NÉO TRADING (équipe d'agents en mode "
                    + ("autonome" if rapport[1] else "manuel") + ", argent fictif) : " + rapport[0]
                    + "\nSi Florian ne l'a pas encore entendu dans cette conversation, résume-le-lui en 2 ou 3 phrases "
                      "au bon moment (début de conversation, ou s'il parle de trading) ; ne le répète pas.")
    bientot = fiches.echeances(30)
    if bientot:
        systeme += "\n\nÉchéances dans les 30 jours (signale-les à Florian au début d'une conversation, " \
                   "sans te répéter) :\n" + "\n".join(
                       f"- {e['date']} {e['texte']}" + (" (DÉPASSÉE)" if e["depasse"] else "") for e in bientot)
    if assistant:
        systeme += (f"\n\nRÔLE ACTUEL : tu es l'assistant spécialisé « {assistant['nom']} » de Florian "
                    f"(tu restes Néo, avec tous tes outils, mais tu suis ce rôle).\n{assistant['consignes']}")
        if (assistant.get("infos") or "").strip():
            systeme += ("\n\nCe que Florian veut que tu saches (à respecter et à utiliser) :\n"
                        + assistant["infos"].strip())
    derniere = conversation[-1].get("content") if conversation and isinstance(conversation[-1].get("content"), str) else ""
    if re.search(r"\b(histoire|conte|racont)", derniere, re.I):
        from neo import conteur
        systeme += ("\n\nPARAMÈTRES DE L'INVENTEUR D'HISTOIRES (réglés par Florian dans Agents › Inventeur d'histoires ; "
                    "à suivre pour toute histoire que tu racontes ou écris, sauf si sa demande dit autre chose) :\n"
                    + conteur.reglages_texte()
                    + "\nPour ranger une histoire : outil fiches, section biblio, catégorie « histoires », champ « dossier » "
                      "parmi : " + (", ".join(conteur.charger()["dossiers"]) or "aucun dossier (laisse vide)") + "."
                    + ("\nÉcrivain : choisis toi-même un écrivain réel dont tu imites le style, et nomme-le à la fin."
                       if conteur.charger()["auteur"] == "varier" else ""))
    if vocal and vocabulaire.charger():
        systeme += "\n\n" + vocabulaire.decrire() + " (pense aussi aux déformations proches)."
    if vocal and automatique is None:
        ignores = _bilan_a_proposer()
        if ignores:
            systeme += (f"\n\nCette semaine, l'écoute a ignoré {ignores} phrases de Florian. Propose-lui une seule "
                        "fois, brièvement et au bon moment, de faire le bilan de l'écoute (outil bilan_ecoute).")
    cache = {"type": "ephemeral"}
    blocs_systeme = [{"type": "text", "text": fixe, "cache_control": cache}]
    if systeme.strip():
        blocs_systeme.append({"type": "text", "text": systeme.strip(), "cache_control": cache})

    # Copie de la conversation : les étapes "outil" servent pendant cette réponse,
    # mais on ne les garde pas dans l'historique (seul le texte final est sauvegardé)
    messages = list(conversation)
    if messages and messages[-1].get("role") == "user":
        # Repère de cache sur ta dernière question : au tour suivant, toute la conversation est déjà en cache
        dernier = messages[-1]
        contenu = dernier["content"]
        if isinstance(contenu, str):
            contenu = [{"type": "text", "text": contenu}]
        if contenu and isinstance(contenu[-1], dict):
            contenu = list(contenu[:-1]) + [{**contenu[-1], "cache_control": cache}]
            messages[-1] = {**dernier, "content": contenu}
    # L'heure, en tout dernier (elle change chaque minute : avant, elle empêchait toute mise en cache)
    messages.append({"role": "system", "content":
                     f"Nous sommes le {agenda.JOURS[maintenant.weekday()]} {maintenant.strftime('%d/%m/%Y')}, "
                     f"il est {maintenant.strftime('%H:%M')}."})
    textes = []
    sources = {}   # les pages web citées par Néo (adresse → titre)

    # L'IA choisie dans l'interface, et ses réglages
    modele = automatique.get("modele") if automatique and automatique.get("modele") in config.MODELES \
        else consommation.modele_actuel()
    # L'orchestrateur : l'IA la moins chère qui fera bien le travail (jamais au-dessus de celle choisie)
    modele_choisi, niveau = modele, "expert"
    if automatique is None:
        modele, niveau, raison = orchestrateur.choisir(_question_en_cours, modele_choisi, vocal=vocal)
        if vocal:
            journal_vocal.noter(f"IA : {modele} ({raison})")
    ia_annoncee = automatique is not None       # (annoncée après le feu vert : rien ne sort avant, en anticipation)
    en_lot = automatique is not None and automatique.get("lot") is True   # tâche non urgente : API Batch
    outils = [o for o in OUTILS if (automatique is None or o["name"] not in OUTILS_INTERDITS_AUTO)
              and (o["name"] not in OUTILS_DU_PC or agent_relais.connecte())
              and (o["name"] != "telephone" or telephone.disponible())]
    reglages = {}
    recherche_web = RECHERCHE_WEB
    if modele == "claude-haiku-5-5":
        # Haiku : pas de modèle de secours, et seulement l'ancienne version de la recherche web
        recherche_web = {**RECHERCHE_WEB, "type": "web_search_20250305"}
    else:
        # Si Claude refuse une demande, un autre modèle prend le relais
        reglages = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    # Le conseiller (outil advisor) : l'IA économique fait le travail et consulte l'IA forte pour le plan
    # (tâches automatiques, questions courantes à l'écrit). Pas en lot : on reste sur ce qui est documenté.
    conseiller = None
    if (not en_lot and (automatique is not None or niveau != "rapide")
            and not (vocal and automatique is None and not orchestrateur.reglages()["vocal_haiku"])):
        conseiller = orchestrateur.conseiller(modele, consommation.modele_actuel())
    effort = config.EFFORT
    outils_serveur = [recherche_web]
    if conseiller:
        outils_serveur.append(orchestrateur.outil_conseiller(conseiller))
        reglages = {**reglages, "betas": reglages.get("betas", []) + [orchestrateur.BETA_CONSEILLER]}
        effort = orchestrateur.EFFORT_AVEC_CONSEILLER   # (en effort bas, l'IA économique ne consulte presque jamais)

    interruptible = automatique is None
    if interruptible:
        _interruption.clear()
    interrompu = False
    annule = False                              # brouillon d'anticipation jeté : on ne montre rien
    outils_utilises = []                        # gardés avec la réponse : Néo saura qu'il a vraiment vérifié

    # Une histoire à l'oral : l'IA la plus rapide en écrit le tout début, que Néo dit aussitôt pendant que l'IA
    # forte prépare la suite (elle reprend exactement là où ce début s'arrête)
    if (vocal and automatique is None and modele != config.MODELE_RAPIDE
            and getattr(config, "OUVERTURE_HISTOIRE_RAPIDE", False)):
        ouverture = _ouverture_histoire(_question_en_cours)
        if ouverture and (porte is None or porte.is_set() or _attendre_porte(porte, annulation)):
            journal_vocal.noter(f"OUVERTURE RAPIDE : « {ouverture[:120]} »")
            evenements.emettre("texte", morceau=ouverture + " ")
            textes.append(ouverture)
            messages[-1] = {**messages[-1], "content": messages[-1]["content"] + (
                f"\n\nTu as DÉJÀ commencé à raconter cette histoire à voix haute par : « {ouverture} »\n"
                "Continue-la exactement à partir de là (même ton, mêmes personnages), sans répéter ce début, "
                "sans le reformuler ni annoncer l'histoire : ta réponse commence par la phrase suivante.")}

    limite_etapes, etape = MAX_ETAPES, 0
    while etape < limite_etapes:
        etape += 1
        courant = []                            # le texte reçu pendant cette étape (gardé si on interrompt)
        facteur = 1.0
        if en_lot:
            # API Batch : la demande est traitée en différé, pour moitié prix (pas de flux ni de modèle de secours)
            try:
                reponse = lots.executer(client, {
                    "model": modele, "max_tokens": config.MAX_TOKENS, "output_config": {"effort": config.EFFORT},
                    "system": blocs_systeme, "tools": outils + [recherche_web], "messages": messages},
                    nom=f"tache-{automatique.get('id', 'auto')}")
                facteur = lots.FACTEUR_PRIX
            except (lots.LotEchoue, anthropic.APIError) as erreur:
                print(f"(Tâche en lot : {erreur} → appel normal)")
                en_lot = False                  # cette étape et les suivantes : appel normal
        if not en_lot:
            try:
                # "stream" = la réponse arrive morceau par morceau, comme quelqu'un qui tape
                with client.beta.messages.stream(
                    model=modele,
                    max_tokens=config.MAX_TOKENS,
                    output_config={"effort": effort},
                    system=blocs_systeme,              # la personnalité + les souvenirs (gardés en cache)
                    tools=outils + outils_serveur,     # nos outils + la recherche web (+ le conseiller)
                    messages=messages,
                    **reglages,
                ) as stream:
                    for evenement in stream:
                        # Anticipation : on attend le feu vert avant d'annoncer quoi que ce soit
                        if porte is not None and not porte.is_set() and not _attendre_porte(porte, annulation):
                            interrompu = annule = True
                            break
                        if annulation is not None and annulation.is_set():
                            interrompu = annule = True
                            break
                        if interruptible and _interruption.is_set():
                            interrompu = True           # quitter le « with » coupe la connexion : Claude s'arrête
                            break
                        # Un morceau de texte arrive → on l'annonce
                        if evenement.type == "text":
                            courant.append(evenement.text)
                            evenements.emettre("texte", morceau=evenement.text)
                        # Claude lance une recherche web → on l'annonce
                        # (on vérifie le nom : d'autres outils serveur peuvent tourner en coulisses)
                        elif (evenement.type == "content_block_start"
                              and evenement.content_block.type == "server_tool_use"
                              and getattr(evenement.content_block, "name", None) == "web_search"):
                            evenements.emettre("recherche_debut")
                    if not interrompu:
                        reponse = stream.get_final_message()
            except anthropic.BadRequestError as erreur:
                if not conseiller:
                    raise
                # L'API refuse le conseiller (bêta) : on continue sans lui, et on le met de côté pour la session
                orchestrateur.conseiller_en_panne(str(erreur))
                conseiller, outils_serveur, effort = None, [recherche_web], config.EFFORT
                reglages = {**reglages, "betas": [b for b in reglages.get("betas", []) if b != orchestrateur.BETA_CONSEILLER]}
                if not reglages["betas"]:
                    reglages.pop("betas")
                continue

        if interrompu:
            textes.append("".join(courant))
            break
        if porte is not None and not porte.is_set() and not _attendre_porte(porte, annulation):
            interrompu = annule = True          # (réponse arrivée d'un bloc, avant le feu vert)
            break
        if not ia_annoncee:
            orchestrateur.annoncer(modele, niveau, raison, _question_en_cours)
            ia_annoncee = True

        # On compte les tokens (au nom du modèle qui a vraiment répondu, en cas de relais)
        servi = getattr(reponse, "model", None)
        consommation.enregistrer(servi if servi in config.MODELES else modele, reponse.usage,
                                 **({"facteur": facteur} if facteur != 1.0 else {}))
        evenements.emettre("consommation")
        if automatique is None:
            orchestrateur.noter(servi if servi in config.MODELES else modele, niveau, modele_choisi, reponse.usage)

        morceaux = []
        for bloc in reponse.content:
            # On annonce ce que Néo a cherché sur le web (ex. "météo Paris demain")
            if bloc.type == "server_tool_use" and isinstance(bloc.input, dict) and bloc.input.get("query"):
                evenements.emettre("recherche", requete=bloc.input["query"])
                outils_utilises.append(f"recherche web « {bloc.input['query']} »")
            if bloc.type == "advisor_tool_result":      # l'IA économique a consulté le conseiller
                orchestrateur.compter_conseil(conseiller, getattr(getattr(bloc, "content", None), "type", ""))
                outils_utilises.append(f"conseil demandé à {config.MODELES.get(conseiller, {}).get('nom', conseiller)}")
            if bloc.type == "tool_use":
                outils_utilises.append(_resume_outil(bloc))
            if bloc.type == "text":
                morceaux.append(bloc.text)
                # On note les pages web citées dans ce morceau de texte
                for citation in getattr(bloc, "citations", None) or []:
                    url = getattr(citation, "url", None)
                    if url:
                        sources.setdefault(url, getattr(citation, "title", None) or url)
        textes.append("".join(morceaux))

        # La recherche a pris du temps : le serveur fait une pause, on le relance
        if reponse.stop_reason == "pause_turn":
            messages.append({"role": "assistant", "content": reponse.content})
            continue

        # Claude n'a pas demandé d'outil → sa réponse est terminée
        if reponse.stop_reason != "tool_use":
            break

        if interruptible and _interruption.is_set():
            interrompu = True
            break

        # Claude a demandé un outil : on lui rend sa demande + le résultat, et il continue
        messages.append({"role": "assistant", "content": reponse.content})
        if any(b.type == "tool_use" and b.name == "telephone" for b in reponse.content):
            limite_etapes = MAX_ETAPES_TELEPHONE
        messages.append({"role": "user", "content": [
            _executer_outil(bloc, automatique is not None) for bloc in reponse.content if bloc.type == "tool_use"
        ]})

    if annule:
        return "", outils_utilises              # brouillon jeté : rien n'a été montré ni fait
    evenements.emettre("fin_reponse")

    if interrompu:
        texte = "\n".join(t for t in textes if t.strip())
        # Rien dit avant la coupure : réponse vide (la question est retirée de l'historique)
        return (texte + " […] (interrompu par Florian)" if texte else ""), outils_utilises

    # On annonce les sources web (5 maximum)
    if sources:
        evenements.emettre("sources", liste=[(titre, url) for url, titre in list(sources.items())[:5]])

    if reponse.stop_reason == "refusal":
        evenements.emettre("avertissement", message="Néo a refusé de répondre à cette demande.")
    elif reponse.stop_reason == "max_tokens":
        evenements.emettre("avertissement", message="La réponse a été coupée car elle était trop longue.")

    return "\n".join(t for t in textes if t.strip()), outils_utilises
