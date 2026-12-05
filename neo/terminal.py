"""Affiche dans le terminal ce que Néo annonce (utilisé par les modes texte et voix)."""


def afficher(nom, d):
    if nom == "texte":
        print(d["morceau"], end="", flush=True)
    elif nom == "recherche_debut":
        print("\n   (🔎 recherche sur le web...)", flush=True)
    elif nom == "souvenir_ajoute":
        print(f"\n   (💾 retenu : {d['fait']})")
    elif nom == "souvenir_oublie":
        print(f"\n   (🗑️ oublié : {d['souvenir']})")
    elif nom == "souvenir_classe":
        print(f"\n   (🗂️ rangé dans « {d['rubrique']} » : {d['souvenir']})")
    elif nom == "note_ajoutee":
        print(f"\n   (📝 note ajoutée : {d['texte']})")
    elif nom == "note_supprimee":
        print(f"\n   (🗑️ note supprimée : {d['texte']})")
    elif nom in ("agenda_ajoute", "agenda_modifie", "agenda_supprime"):
        action = {"agenda_ajoute": "ajouté", "agenda_modifie": "modifié", "agenda_supprime": "supprimé"}[nom]
        print(f"\n   (📅 agenda, {action} : {d['texte']})")
    elif nom == "rappel":
        print(f"\n   (⏰ RAPPEL : {d['texte']})")
    elif nom == "meteo_consultee":
        print(f"\n   (🌦️ météo consultée : {d['lieu']})")
    elif nom == "pc_action":
        print(f"\n   (🖥️ PC : {d['texte']})")
    elif nom == "discussion_rangee":
        print(f"\n   (📚 discussion rangée : {d['texte']})")
    elif nom == "tache_auto_rangee":
        print(f"\n   (⏰ {d['texte']})")
    elif nom == "assistant_change":
        print(f"\n   (🤖 {'assistant actif : ' + d['assistant'] if d['assistant'] else 'retour à Néo'})")
    elif nom in ("fiche_ajoutee", "fiche_modifiee", "fiche_supprimee"):
        action = {"fiche_ajoutee": "ajouté", "fiche_modifiee": "modifié", "fiche_supprimee": "supprimé"}[nom]
        print(f"\n   (🗂️ {action} : {d['texte']})")
    elif nom == "fin_reponse":
        print()
    elif nom == "sources":
        print("\n   Sources :")
        for titre, url in d["liste"]:
            print(f"   - {titre} : {url}")
    elif nom == "avertissement":
        print(f"({d['message']})")
