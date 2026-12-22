"""L'outil « trading » de Néo : Florian peut demander, à voix haute ou par écrit, où en est le Desk IA de Néo Trading
(Claude Fable 5.2 décide, Claude Opus 5.5 vérifie), pourquoi il a acheté ou vendu, l'avis du moment sur un actif, le
bilan, les leçons… et le démarrer ou le mettre en pause."""
import time

from neo.trading import desk, extras

OUTIL = {
    "name": "trading",
    "description": "Néo Trading, le Desk IA de trading SIMULÉ (argent fictif, prix réels) : Claude Fable 5.2 décide, "
                   "Claude Opus 5.5 vérifie, sur 12 cryptos et des actions. Utilise cet outil dès que Florian parle de "
                   "son portefeuille, de trading, de ses agents, d'un achat/vente, de la Bourse ou d'une crypto. "
                   "Actions : « etat » (valeur, gains, positions, marche ou pause) ; « pourquoi » (pourquoi le desk a "
                   "acheté/vendu un actif) ; « avis » (les signaux et la probabilité du moment sur un actif) ; "
                   "« actualites » (titres récents en anglais : traduis-les) ; « bilan » (résultats et réglages) ; "
                   "« lecon » (les leçons tirées des dernières opérations) ; « autonome » (démarrer ou mettre en pause "
                   "le desk, seulement si Florian le demande clairement). Florian débute : explique simplement, sans "
                   "jargon, rappelle que c'est fictif si utile, et ne donne jamais de conseil d'investissement réel.",
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["etat", "pourquoi", "avis", "actualites", "bilan", "lecon", "autonome"]},
            "actif": {"type": "string", "description": "Nom ou symbole de l'actif (ex. « Sanofi », « bitcoin », « AAPL »)."},
            "activer": {"type": "boolean", "description": "Pour « autonome » : true = démarrer le desk, false = pause."},
        },
        "required": ["action"],
    },
}


def _date(t):
    return time.strftime("%d/%m à %H:%M", time.localtime(t))


def _symbole(actif):
    candidats = desk.CRYPTOS + desk.liste_actions()
    texte = actif.strip().upper()
    for s in candidats:
        if texte in (s, desk.court(s)):
            return s
    return extras.trouver_symbole(actif, candidats)


def _pourquoi(actif):
    s = _symbole(actif)
    e = desk.charger()
    ops = [p for p in e["positions"] if p["symbole"] == s] + [f for f in e["fills"] if f["symbole"] == s][-4:]
    if not ops:
        return f"Le desk n'a encore fait aucune opération sur {extras.nom(s)}."
    return f"{extras.nom(s)} :\n" + "\n".join(
        f"- {_date(o['ouvert_le'])} : {o['sens']} levier {o['levier']}"
        + (f", fermé ({o['motif']}, {o['gain']:+.2f} $)" if "gain" in o else ", toujours ouvert")
        + f" — {o.get('raison', '')}" for o in ops)


def _avis(actif):
    s = _symbole(actif)
    a = desk.analyser(s)
    sig = ", ".join(f"{k} {v:+.2f}" for k, v in a["signaux"].items())
    return (f"{a.get('nom') or s} : prix {a['prix']:.6g}. Probabilité de hausse {a['p_long']:.0%} ; Monte-Carlo : "
            f"{a['mc']['p']:.0%} de trajectoires gagnantes, Kelly {a['mc']['kelly']:+.3f}. Signaux : {sig}."
            + (f" {a.get('horaire')}." if a.get("horaire") else ""))


def _bilan():
    v = desk.vue()
    c, pc, o = v["compte"], v["compte"]["par_classe"], v["ombres"]
    t = (f"{desk.resume_texte()}\nCryptos : {pc['crypto']['gagnes']}/{pc['crypto']['n']} gagnantes ({pc['crypto']['total']:+.0f} $). "
         f"Actions : {pc['action']['gagnes']}/{pc['action']['n']} ({pc['action']['total']:+.0f} $). Pire recul {c['pire_recul']:.0f} $. "
         f"Coût des IA aujourd'hui : {v['appels']['cout']:.2f} $ pour {v['appels']['n']} décisions.")
    if o["n"]:
        t += f"\nOpérations refusées suivies en fantôme : {o['gagnes']}/{o['n']} auraient gagné ({o['total']:+.0f} $)."
    return t


def executer(entree, automatique=False):
    action = entree.get("action")
    actif = entree.get("actif") or ""
    if action in ("pourquoi", "avis", "actualites") and not actif.strip():
        return "Il faut préciser l'actif (champ « actif »).", True
    try:
        if action == "etat":
            return desk.resume_texte(), False
        if action == "pourquoi":
            return _pourquoi(actif), False
        if action == "avis":
            return _avis(actif), False
        if action == "actualites":
            s = _symbole(actif)
            titres = extras.actualites(s, 6)
            return (f"Actualités récentes sur {extras.nom(s)} (Yahoo Finance) :\n" +
                    "\n".join(f"- {t['titre']}" for t in titres)) if titres else "Pas d'actualités disponibles.", False
        if action == "bilan":
            return _bilan(), False
        if action == "lecon":
            l = desk.charger()["lecons"][-5:]
            return ("Leçons des dernières opérations :\n" + "\n".join(f"- {x['texte']}" for x in reversed(l))
                    if l else "Pas encore de leçon : elles s'écrivent après chaque opération close."), False
        if action == "autonome":
            if automatique:
                return "Interdit pendant une tâche automatique.", True
            if not isinstance(entree.get("activer"), bool):
                return "Précise activer true ou false.", True
            desk.modifier_reglages({"actif": entree["activer"]})
            return ("Desk démarré : Fable et Opus achètent et vendent seuls (argent fictif)." if entree["activer"]
                    else "Desk mis en pause."), False
    except Exception as e:
        return f"Néo Trading n'a pas pu répondre : {e}", True
    return "Action inconnue.", True
