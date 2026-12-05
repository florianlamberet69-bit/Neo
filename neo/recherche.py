"""Recherche globale : un mot cherché à la fois dans les notes, les souvenirs, les fiches et les discussions.

Sans tenir compte des majuscules ni des accents (« reunion » trouve « Réunion »).
Tous les mots doivent être présents (« facture edf » trouve les textes qui contiennent les deux).
"""
import unicodedata

from neo import discussions, fiches, memoire

MAX_RESULTATS = 80
TAILLE_EXTRAIT = 160


def _simplifier(texte):
    """« Réunion » → « reunion » : en minuscules, sans accents (même longueur que le texte d'origine)."""
    return "".join(c for c in unicodedata.normalize("NFD", str(texte).lower())
                   if unicodedata.category(c) != "Mn")


def _trouve(texte, mots):
    simple = _simplifier(texte)
    return all(m in simple for m in mots)


def _extrait(texte, mots):
    """Un morceau du texte autour du premier mot trouvé."""
    texte = " ".join(str(texte).split())
    simple = _simplifier(texte)
    position = simple.find(mots[0]) if mots else -1
    if len(simple) != len(texte) or position < 0:      # (accents décomposés : on prend le début)
        position = 0
    debut = max(0, position - TAILLE_EXTRAIT // 3)
    morceau = texte[debut:debut + TAILLE_EXTRAIT]
    return ("…" if debut else "") + morceau + ("…" if debut + TAILLE_EXTRAIT < len(texte) else "")


def chercher(question):
    mots = [_simplifier(m) for m in str(question or "").split() if m.strip()]
    if not mots:
        return []
    resultats = []

    for n in reversed(memoire.charger_notes()):
        if _trouve(n.get("texte", ""), mots):
            resultats.append({"type": "note", "id": n["id"], "titre": "Note", "date": n.get("date"),
                              "extrait": _extrait(n["texte"], mots), "texte": n["texte"]})

    for s in memoire.charger_souvenirs_details():
        if _trouve(s.get("texte", "") + " " + s.get("rubrique", ""), mots):
            resultats.append({"type": "souvenir", "id": s["id"], "titre": "Souvenir · " + s.get("rubrique", ""),
                              "extrait": _extrait(s["texte"], mots), "texte": s["texte"]})

    donnees = fiches._tout()
    for section, description_section in fiches.SECTIONS.items():
        for categorie, cat in description_section["categories"].items():
            for f in donnees.get(section, {}).get(categorie, []):
                lignes = fiches.decrire(section, categorie, f, donnees).split(" · ")
                lignes[0] = lignes[0].split("] ", 1)[-1]          # sans l'identifiant [a1b2c3d4]
                texte = "\n".join(lignes)
                if not _trouve(texte, mots):
                    continue
                titre = f.get(cat["titre"]) or cat["nom"]
                resultats.append({
                    "type": "fiche", "id": f["id"], "section": section, "categorie": categorie,
                    "titre": f"{cat['nom']} · {titre}", "extrait": _extrait(texte, mots), "texte": texte,
                    "longs": [{"cle": c[0], "libelle": c[1], "valeur": f.get(c[0], "")}
                              for c in cat["champs"] if c[2] == "long"],
                })

    for d in discussions._tout()["liste"]:
        messages = d.get("messages", [])
        contenu = "\n".join(m["content"] for m in messages if isinstance(m.get("content"), str))
        if _trouve(d.get("titre", "") + "\n" + contenu, mots):
            resultats.append({"type": "discussion", "id": d["id"], "titre": "Discussion · " + d.get("titre", ""),
                              "date": d.get("modifiee"), "extrait": _extrait(contenu or d.get("titre", ""), mots)})

    return resultats[:MAX_RESULTATS]
