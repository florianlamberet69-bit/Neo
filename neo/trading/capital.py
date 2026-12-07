"""Le gestionnaire central du capital : c'est lui, et lui seul, qui transforme les décisions de Néo Trader IA en ordres.

Ses règles (reprises des modèles de risque de LEAN, QuantConnect, Apache 2.0) :
- taille de position : conviction × part maximale par actif (ex. 25 %), jamais au-delà de la réserve de liquidités ;
- TrailingStopRiskManagementModel : une position qui recule de X % depuis son plus haut est soldée ;
- MaximumDrawdownPercentPortfolio (mode « trailing ») : si le portefeuille perd Y % depuis son sommet, tout est
  vendu et le pilote automatique s'arrête (coupe-circuit) jusqu'à ce que tu le réarmes ;
- un écart de moins de 1 % du capital ne déclenche pas d'ordre (on évite de payer des frais pour rien).
Chaque ordre est routé vers un moteur : la simulation interne, ou Freqtrade (crypto) quand il est branché. Avec la
validation activée (toujours en mode réel), l'ordre attend ton accord dans l'interface.
"""
import time
import uuid

FRAIS = 0.001
GLISSEMENT = 0.0005
SEUIL_ORDRE = 0.01


def valeur_totale(pf):
    return pf["cash"] + sum(p["qte"] * p["prix"] for p in pf["positions"].values())


def mettre_a_jour_prix(pf, symbole, prix):
    p = pf["positions"].get(symbole)
    if p:
        p["prix"] = prix
        p["sommet"] = max(p.get("sommet", prix), prix)


def verifier_drawdown(etat):
    """MaximumDrawdownPercentPortfolio (trailing) : renvoie True si le coupe-circuit vient de se déclencher."""
    pf, r = etat["portefeuille"], etat["reglages"]
    v = valeur_totale(pf)
    pf["sommet"] = max(pf.get("sommet", v), v)
    if not pf.get("coupe_circuit") and v < pf["sommet"] * (1 - r["drawdown_max"]):
        pf["coupe_circuit"] = True
        r["pilote"] = False
        return True
    return False


def proposer(etat, analyse, score, origine, moteurs_actifs):
    """Calcule l'ordre à passer (ou None) pour amener la position à sa cible."""
    from neo.trading.quant import conviction
    pf, r = etat["portefeuille"], etat["reglages"]
    s, prix = analyse["symbole"], analyse["prix"]
    mettre_a_jour_prix(pf, s, prix)
    total = valeur_totale(pf)
    pos = pf["positions"].get(s)
    actuelle = pos["qte"] * prix if pos else 0.0
    raison = f"Néo Trader IA : score {score:+.3f} ({origine}), risque ×{analyse['risque']['facteur']}"
    cible = conviction(score) * analyse["risque"]["facteur"] * r["max_par_actif"] * total
    if pf.get("coupe_circuit"):
        cible, raison = 0.0, "Coupe-circuit : perte maximale du portefeuille atteinte"
    elif pos and prix < pos["sommet"] * (1 - r["stop_suiveur"]):
        cible, raison = 0.0, f"Stop suiveur : -{r['stop_suiveur']:.0%} depuis le plus haut ({pos['sommet']:.6g})"
    investi_ailleurs = sum(p["qte"] * p["prix"] for k, p in pf["positions"].items() if k != s)
    plafond = max(0.0, total * (1 - r["reserve_min"]) - investi_ailleurs)
    cible = min(cible, plafond)
    ecart = cible - actuelle
    if abs(ecart) < SEUIL_ORDRE * total or (ecart > 0 and pf["cash"] < SEUIL_ORDRE * total):
        return None
    if ecart > 0:
        ecart = min(ecart, pf["cash"] / (1 + FRAIS + GLISSEMENT))
    moteur = "freqtrade" if analyse["type"] == "crypto" and "freqtrade" in moteurs_actifs else "simulation"
    return {"id": uuid.uuid4().hex[:10], "date": time.time(), "symbole": s, "sens": "achat" if ecart > 0 else "vente",
            "montant": round(abs(ecart), 2), "prix": prix, "raison": raison, "moteur": moteur, "statut": "propose",
            "mode": r["mode"]}


def executer_simulation(etat, ordre):
    """Exécute un ordre dans le portefeuille simulé (prix du marché, glissement et frais compris)."""
    pf = etat["portefeuille"]
    s = ordre["symbole"]
    pos = pf["positions"].get(s)
    if ordre["sens"] == "achat":
        prix = ordre["prix"] * (1 + GLISSEMENT)
        montant = min(ordre["montant"], pf["cash"] / (1 + FRAIS))
        if montant <= 0:
            ordre["statut"] = "refuse"
            ordre["erreur"] = "liquidités insuffisantes"
            return ordre
        qte = montant / prix
        pf["cash"] -= montant * (1 + FRAIS)
        if pos:
            pos["prix_moyen"] = (pos["qte"] * pos["prix_moyen"] + qte * prix) / (pos["qte"] + qte)
            pos["qte"] += qte
        else:
            pf["positions"][s] = pos = {"qte": qte, "prix_moyen": prix, "prix": ordre["prix"], "sommet": ordre["prix"],
                                        "ouverture": time.time()}
    else:
        if not pos:
            ordre["statut"] = "refuse"
            ordre["erreur"] = "aucune position"
            return ordre
        prix = ordre["prix"] * (1 - GLISSEMENT)
        qte = min(pos["qte"], ordre["montant"] / ordre["prix"])
        if pos["qte"] - qte < 1e-12 or (pos["qte"] - qte) * prix < 1:
            qte = pos["qte"]                                         # on solde le reste minuscule
        pf["cash"] += qte * prix * (1 - FRAIS)
        ordre["gain"] = round(qte * (prix * (1 - FRAIS) - pos["prix_moyen"]), 2)
        pos["qte"] -= qte
        if pos["qte"] <= 1e-12:
            del pf["positions"][s]
    ordre.update({"qte": qte, "prix_execute": prix, "frais": round(qte * prix * FRAIS, 4), "statut": "execute",
                  "execute_le": time.time()})
    return ordre
