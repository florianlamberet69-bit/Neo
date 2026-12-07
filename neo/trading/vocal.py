"""L'outil « trading » de Néo : Florian peut demander, à voix haute ou par écrit, où en est son portefeuille,
pourquoi les agents ont acheté ou vendu, l'avis du moment sur un actif, le bilan, la leçon du jour…"""
import time

from neo.trading import autonome, capital, extras, service

OUTIL = {
    "name": "trading",
    "description": "Néo Trading, le portefeuille de trading SIMULÉ (argent fictif, prix réels) géré par les agents de "
                   "Florian. Utilise cet outil dès qu'il parle de son portefeuille, de trading, de ses agents, d'un "
                   "achat/vente, de la Bourse ou d'une crypto qu'ils suivent. Actions : « etat » (valeur, gains, "
                   "positions, ce que font les agents) ; « pourquoi » (pourquoi ils ont acheté/vendu un actif, avec "
                   "leur mémoire) ; « avis » (leur avis actuel sur un actif, quelques secondes) ; « actualites » "
                   "(titres récents en anglais : traduis-les) ; « bilan » (les 7 derniers jours) ; « lecon » (la leçon "
                   "de trading du jour) ; « autonome » (activer ou arrêter le mode autonome, seulement si Florian le "
                   "demande clairement). Florian débute : explique simplement, sans jargon, rappelle que c'est fictif "
                   "si utile, et ne donne jamais de conseil d'investissement réel.",
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["etat", "pourquoi", "avis", "actualites", "bilan", "lecon", "autonome"]},
            "actif": {"type": "string", "description": "Nom ou symbole de l'actif (ex. « Sanofi », « bitcoin », « AAPL »)."},
            "activer": {"type": "boolean", "description": "Pour « autonome » : true = activer, false = arrêter."},
        },
        "required": ["action"],
    },
}


def _date(t):
    return time.strftime("%d/%m à %H:%M", time.localtime(t))


def _etat():
    e = service.charger()
    pf, r = e["portefeuille"], e["reglages"]
    total = capital.valeur_totale(pf)
    pos = sorted(pf["positions"].items(), key=lambda x: -x[1]["qte"] * x[1]["prix"])
    lignes = [f"- {extras.nom(s)} : {p['qte'] * p['prix']:,.0f} ({p['prix'] / p['prix_moyen'] - 1:+.1%})" for s, p in pos]
    a = autonome.etat_autonome(e)
    mode = "mode autonome (les agents décident tout)" if a["actif"] else "pilote automatique" if r["pilote"] else "à l'arrêt"
    dernier = next((o for o in reversed(e["ordres"]) if o.get("statut") == "execute"), None)
    t = (f"Portefeuille simulé : {total:,.0f} {r['devise']} ({total / r['capital_initial'] - 1:+.2%} depuis le départ "
         f"de {r['capital_initial']:,.0f}), {pf['cash']:,.0f} disponibles. Fonctionnement : {mode}.\n"
         f"Positions :\n" + ("\n".join(lignes) or "- aucune"))
    if dernier:
        t += (f"\nDernière opération le {_date(dernier['date'])} : {dernier['sens']} de {dernier['montant']:,.0f} "
              f"sur {extras.nom(dernier['symbole'])} ({extras.raison_simple(dernier)}).")
    if pf.get("coupe_circuit"):
        t += "\nLe coupe-circuit est déclenché : tout a été vendu, les agents attendent Florian."
    if a["rapports"]:
        t += f"\nDernier rapport du jour ({_date(a['rapports'][-1]['date'])}) : {a['rapports'][-1]['texte'][:600]}"
    return t


def _pourquoi(actif):
    e = service.charger()
    s = extras.trouver_symbole(actif, e["reglages"]["liste"] + list(e["portefeuille"]["positions"]))
    ops = [o for o in e["ordres"] if o["symbole"] == s and o.get("statut") == "execute"][-4:]
    t = f"{extras.nom(s)} ({s}) :\n"
    t += "\n".join(f"- le {_date(o['date'])} : {o['sens']} de {o['montant']:,.0f} — {extras.raison_simple(o)}"
                   + (f" (résultat {o['gain']:+,.2f})" if "gain" in o else "") for o in ops) or "- aucune opération"
    avis = [a for a in e["analyses"].values() if a["symbole"] == s]
    if avis:
        a = max(avis, key=lambda x: x.get("date", 0))
        t += f"\nAvis le plus récent des agents ({_date(a['date'])}) : {a.get('decision_finale')} (score {a.get('score_final', 0):+.2f})."
    m = extras.memoire_texte(e, s)
    if m:
        t += f"\nMémoire : {m}"
    f = extras.fiabilite_texte(e, s)
    if f:
        t += f"\nFiabilité des agents sur cet actif : {f}"
    return t


def _avis(actif):
    e = service.charger()
    s = extras.trouver_symbole(actif, e["reglages"]["liste"])
    a = service.analyser(s, avec_graphique=False)
    pour = sum(x["signal"] > 0.1 for x in a["agents"])
    contre = sum(x["signal"] < -0.1 for x in a["agents"])
    ouvert, pourquoi = extras.ouvert(s)
    return (f"{extras.nom(s)} ({s}) : prix {a['prix']:.6g}, {a['variation_24h']:+.1%} sur 24 h. Décision des agents : "
            f"{a['decision_finale']} ; {pour} agents sur {len(a['agents'])} voient une hausse, {contre} une baisse ; "
            f"prudence liée au risque : {a['risque']['facteur']:.0%}. {pourquoi}."
            + (f" Débat IA du {_date(a['debat']['date'])} : {a['debat']['note_fr']}." if a.get("debat") else ""))


def _bilan():
    b = service.bilan(7)
    t = (f"Sur 7 jours : de {b['debut_valeur']:,.0f} à {b['fin_valeur']:,.0f} ({b['variation']:+.2%}), "
         f"{b['operations']} opérations.")
    if b["spy"] is not None:
        t += f" Sur la même période, le S&P 500 a fait {b['spy']:+.2%}."
    for a in b["actifs"][:6]:
        t += f"\n- {a['nom']} : {a['total']:+,.2f} ({a['operations']} opérations)" + (f" — {a['raisons'][0]}" if a["raisons"] else "")
    return t


def executer(entree, automatique=False):
    action = entree.get("action")
    actif = entree.get("actif") or ""
    if action in ("pourquoi", "avis", "actualites") and not actif.strip():
        return "Il faut préciser l'actif (champ « actif »).", True
    try:
        if action == "etat":
            return _etat(), False
        if action == "pourquoi":
            return _pourquoi(actif), False
        if action == "avis":
            return _avis(actif), False
        if action == "actualites":
            s = extras.trouver_symbole(actif, service.charger()["reglages"]["liste"])
            titres = extras.actualites(s, 6)
            return (f"Actualités récentes sur {extras.nom(s)} (Yahoo Finance) :\n" +
                    "\n".join(f"- {t['titre']}" for t in titres)) if titres else "Pas d'actualités disponibles.", False
        if action == "bilan":
            return _bilan(), False
        if action == "lecon":
            l = service.charger().get("apprendre") or []
            return (f"Leçon du {_date(l[-1]['date'])} : {l[-1]['titre']}\n{l[-1]['texte']}" if l
                    else "Pas encore de leçon du jour : elle s'écrit en fin de journée quand les agents travaillent."), False
        if action == "autonome":
            if automatique:
                return "Interdit pendant une tâche automatique.", True
            if not isinstance(entree.get("activer"), bool):
                return "Précise activer true ou false.", True
            v = service.autonome_activer(entree["activer"])
            return ("Mode autonome activé : les agents choisissent, achètent et vendent seuls (argent fictif)."
                    if v["actif"] else "Mode autonome arrêté."), False
    except Exception as e:
        return f"Néo Trading n'a pas pu répondre : {e}", True
    return "Action inconnue.", True
