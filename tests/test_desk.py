"""Tests automatiques du desk de trading : lancés avant chaque mise en ligne (envoyer-vers-serveur.ps1).

Sans réseau et sans IA : l'état est un compte neuf dans un dossier temporaire, les prix sont fixés à la main.
Lancer :  .venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""
import json
import os
import pathlib
import shutil
import tempfile
import time
import unittest

from neo.trading import courtier, desk, extras


class Base(unittest.TestCase):
    def setUp(self):
        self.dossier = pathlib.Path(tempfile.mkdtemp(prefix="neo-test-"))
        self._vieux = (desk.FICHIER, desk.ARCHIVE, desk.SAUVEGARDES, courtier.FICHIER, desk._financement,
                       desk._tirer_lecon, desk._etat, courtier._etat)
        desk.FICHIER = self.dossier / "desk.json"
        desk.ARCHIVE = self.dossier / "operations.jsonl"
        desk.SAUVEGARDES = self.dossier / "sauvegardes"
        courtier.FICHIER = self.dossier / "courtier.json"
        desk._financement = lambda sym: 0.0001
        desk._tirer_lecon = lambda f: None
        desk._etat = None
        courtier._etat = None
        desk._gf.update(ordres=[], panne_depuis=None, anomalie=None)
        self.etat = desk.charger()
        self.capital = self.etat["reglages"]["capital_depart"]

    def tearDown(self):
        (desk.FICHIER, desk.ARCHIVE, desk.SAUVEGARDES, courtier.FICHIER, desk._financement,
         desk._tirer_lecon, desk._etat, courtier._etat) = self._vieux
        shutil.rmtree(self.dossier, ignore_errors=True)

    def invariant(self, tol=0.10):
        """La somme des résultats des desks doit être égale au gain du compte (à quelques centimes d'arrondi)."""
        res = desk._resultats_desks(self.etat)
        self.assertAlmostEqual(sum(res.values()), desk.valeur(self.etat) - self.capital, delta=tol, msg=str(res))

    def tendance(self, sym, notionnel, prix):
        desk._prix_vu[sym] = time.time()
        c = {"tendance": 0.1 if notionnel > 0 else -0.1, "vol": 0.6, "poids": 0.03}
        return desk._ouvrir_tendance(self.etat, sym, notionnel, prix, c)

    def momentum(self, sym, n, prix, tranche=0):
        pos = {"id": f"m{sym}{tranche}", "symbole": sym, "classe": "action", "nom": sym, "momentum": True, "sens": "long",
               "levier": 1, "entree": prix, "prix": prix, "marge": n, "notionnel": n, "frais_taux": desk._taux_frais(sym, "momentum"),
               "ouvert_le": time.time(), "tp": prix * 100, "sl": prix * 0.5, "liquidation": 0.0, "taux": 0.0, "tranche": tranche}
        self.etat["cash"] -= n * (1 + pos["frais_taux"])
        self.etat["positions"].append(pos)
        return pos


# ---------------------------------------------------------------- règles pures
class Regles(unittest.TestCase):
    def test_poids_tendance(self):
        hausse = [100 * 1.01 ** i for i in range(40)]
        baisse = list(reversed(hausse))
        self.assertGreater(desk.poids_tendance(hausse)["poids"], 0)
        self.assertLess(desk.poids_tendance(baisse)["poids"], 0)
        self.assertEqual(desk.poids_tendance(baisse, ventes=False)["poids"], 0.0)

    def test_score_momentum(self):
        self.assertIsNone(desk.score_momentum([1.0] * 100))
        c = [100 + i for i in range(300)]
        self.assertAlmostEqual(desk.score_momentum(c), c[-22] / c[-253] - 1, places=4)

    def test_frein(self):
        self.assertEqual(desk.niveau_frein(0.05, 0), 0)
        self.assertEqual(desk.niveau_frein(0.12, 0), 1)
        self.assertEqual(desk.niveau_frein(0.25, 1), 2)
        self.assertEqual(desk.niveau_frein(0.0, 2), 2)           # le niveau 2 attend une reprise humaine

    def test_expo_et_vol(self):
        self.assertEqual(desk.facteur_expo(0, 1000, 10000), 1.0)
        self.assertLess(desk.facteur_expo(4000, 3000, 10000), 1.0)
        self.assertEqual(desk.facteur_vol(0.05), 1.0)
        self.assertLess(desk.facteur_vol(desk.VOL_COMPTE_CIBLE * 2), 1.0)
        self.assertGreaterEqual(desk.facteur_vol(99), desk.VOL_FACTEUR_MIN)

    def test_interet(self):
        self.assertAlmostEqual(desk.interet_jour(36500, 4.0), 4.0, places=6)
        self.assertEqual(desk.interet_jour(-5, 4.0), 0.0)

    def test_certitude(self):
        self.assertIsNone(desk.certitude([0.001] * 5))
        x = desk.certitude([0.002, -0.001] * 100)
        self.assertGreater(x["proba"], 0.9)
        self.assertIn("mois_restants", x)

    def test_bourse_calme(self):
        import datetime as dt
        t = lambda h, m: dt.datetime(2026, 12, 23, h, m, tzinfo=dt.timezone.utc).timestamp()   # un mercredi
        self.assertFalse(extras.ouvert_calme("AAPL", t(14, 35))[0])
        self.assertTrue(extras.ouvert_calme("AAPL", t(16, 0))[0])
        self.assertFalse(extras.ouvert_calme("AAPL", t(20, 50))[0])
        self.assertTrue(extras.ouvert_calme("BTCUSDT", t(3, 0))[0])


# ---------------------------------------------------------------- comptabilité
class Comptabilite(Base):
    def test_compte_neuf(self):
        self.assertEqual(self.etat["version"], 8)
        self.invariant(0.001)

    def test_tendance_ouvrir_reduire_renforcer_fermer(self):
        p = self.tendance("BTCUSDT", 500, 50000)
        self.assertIsNotNone(p)
        p["prix"] = 51000
        self.invariant()
        desk._reduire(p, 0.4, 51000, "test")
        self.invariant()
        desk._renforcer(self.etat, p, 200, 52000)
        p["prix"] = 52000
        self.invariant()
        s = self.tendance("ETHUSDT", -300, 3000)
        s["prix"] = 2900
        self.invariant()
        desk._fermer(p, 49000, "test")
        desk._fermer(s, 3100, "test")
        self.invariant()
        self.assertTrue(desk.ARCHIVE.exists())
        self.assertGreaterEqual(len(desk.ARCHIVE.read_text(encoding="utf-8").splitlines()), 3)

    def test_momentum_tranches_migration(self):
        self.momentum("AAPL", 400, 200)
        for p in self.etat["positions"]:
            p.pop("tranche", None)
        desk._migrer_tranches(self.etat)
        mo = [p for p in self.etat["positions"] if p.get("momentum")]
        self.assertEqual(len(mo), desk.MOMENTUM_TRANCHES)
        self.assertEqual(sorted(p["tranche"] for p in mo), list(range(desk.MOMENTUM_TRANCHES)))
        self.assertAlmostEqual(sum(p["notionnel"] for p in mo), 400, delta=0.05)
        self.invariant()
        ts = [x["t"] for x in self.etat["momentum"]["tranches"].values()]
        self.assertEqual(len(set(ts)), desk.MOMENTUM_TRANCHES)          # tranches décalées

    def test_interets(self):
        self.etat["taux_monetaire"] = {"taux": 4.0}
        self.etat["interets_t"] = time.time() - 3600
        avant = self.etat["cash"]
        desk._interets(self.etat)
        self.assertGreater(self.etat["cash"], avant)
        self.invariant(0.01)
        self.etat["reglages"]["tresorerie"] = False
        self.etat["interets_t"] = time.time() - 3600
        avant = self.etat["cash"]
        desk._interets(self.etat)
        self.assertEqual(self.etat["cash"], avant)

    def test_migration_depuis_version_5(self):
        e = desk._neuf()
        e["version"] = 5
        e.pop("courbe_jour", None)
        e["reglages"]["budget_jour"] = 3.0
        e["fills"] = [{"id": "x", "symbole": "BTCUSDT", "classe": "crypto", "sens": "long", "entree": 1, "sortie": 2,
                       "notionnel": 10, "marge": 10, "gain": 9.9, "ferme_le": time.time(), "ouvert_le": time.time(),
                       "levier": 1, "frais_taux": 0.001}]
        desk.FICHIER.write_text(json.dumps(e), encoding="utf-8")
        desk.ARCHIVE.unlink(missing_ok=True)
        desk._etat = None
        e2 = desk.charger()
        self.assertEqual(e2["version"], 8)
        self.assertEqual(e2["reglages"]["budget_jour"], 1.0)
        self.assertIn("tranches", e2["momentum"])
        self.assertEqual(len(desk.ARCHIVE.read_text(encoding="utf-8").splitlines()), 1)
        self.assertIn("tresorerie", e2["cumul"])


# ---------------------------------------------------------------- sécurité
class Securite(Base):
    def test_garde_fous(self):
        self.assertIsNone(desk._garde_fou(self.etat))
        desk._gf["anomalie"] = {"symbole": "SOLUSDT", "saut": 0.4, "t": time.time()}
        self.assertIn("aberrant", desk._garde_fou(self.etat))
        desk._gf["anomalie"] = None
        desk._gf["ordres"] = [time.time()] * desk.ORDRES_HEURE_MAX
        self.assertIn("emballement", desk._garde_fou(self.etat))
        desk._gf["ordres"] = []
        self.assertIn("trop gros", desk._garde_fou(self.etat, "AAPL", self.capital))
        desk._prix_vu["ETHUSDT"] = time.time() - 3600
        self.assertIn("ancien", desk._garde_fou(self.etat, "ETHUSDT", 100))
        desk._gf["panne_depuis"] = time.time() - desk.PANNE_MAX - 5
        self.assertIn("indisponibles", desk._garde_fou(self.etat))

    def test_garde_fou_bloque_ouverture_tendance(self):
        desk._gf["anomalie"] = {"symbole": "SOLUSDT", "saut": 0.4, "t": time.time()}
        self.assertIsNone(self.tendance("BTCUSDT", 500, 50000))
        self.assertEqual(self.etat["cash"], self.capital)

    def test_frein_global(self):
        v = desk.valeur(self.etat)
        self.etat["frein"] = {"niveau": 0, "sommet": v / 0.88}
        self.assertEqual(desk._niveau_frein(self.etat), 1)
        self.assertEqual(desk._facteur_frein(self.etat), 0.5)
        self.etat["frein"]["sommet"] = v / 0.75
        self.assertEqual(desk._niveau_frein(self.etat), 2)
        self.etat["frein"]["sommet"] = v
        self.assertEqual(desk._niveau_frein(self.etat), 2)
        desk.reprendre_frein()
        self.assertEqual(desk._niveau_frein(self.etat), 0)

    def test_sauvegarde_et_export(self):
        p = self.tendance("BTCUSDT", 500, 50000)
        desk._fermer(p, 51000, "test")
        desk._sauvegarder_jour(self.etat)
        self.assertEqual(len(list(desk.SAUVEGARDES.glob("desk-*.json"))), 1)
        csv = desk.export_fiscal(int(time.strftime("%Y")))
        self.assertIn("crypto (formulaire 2086)", csv)
        self.assertIn("SIMULATION", csv)

    def test_vue_et_criteres(self):
        v = desk.vue()
        for k in ("garde_fou", "frein", "pret_reel", "certitude", "tresorerie", "references"):
            self.assertIn(k, v)
        self.assertFalse(v["pret_reel"]["pret"])                     # compte neuf : jamais « prêt »


# ---------------------------------------------------------------- courtiers de test (faux réseau)
class Regime(unittest.TestCase):
    """Le régime de marché : des cas construits à la main dont la réponse est évidente."""

    def serie(self, n, f):
        return [f(i) for i in range(n)]

    def test_efficacite(self):
        self.assertAlmostEqual(desk.efficacite(self.serie(40, lambda i: 100 + i)), 1.0)
        self.assertLess(desk.efficacite(self.serie(40, lambda i: 100 + (i % 2))), 0.1)
        self.assertIsNone(desk.efficacite([1, 2, 3]))
        self.assertEqual(desk.facteur_efficacite(0.9), 1.0)
        self.assertEqual(desk.facteur_efficacite(0.0), desk.ER_MIN)

    def test_hausse_calme(self):
        c = self.serie(300, lambda i: 100 * 1.001 ** i * (1 + 0.002 * (i % 3 - 1)))
        self.assertEqual(desk.regime_marche(c, 252)["nom"], "haussier calme")

    def test_allers_retours(self):
        c = self.serie(300, lambda i: 100 * (1 + 0.02 * (1 if i % 2 else -1)))
        self.assertEqual(desk.regime_marche(c, 252)["nom"], "sans direction")

    def test_krach(self):
        c = self.serie(260, lambda i: 100 + i * 0.1) + self.serie(40, lambda i: 120 * 0.985 ** i * (1 + 0.04 * (1 if i % 2 else -1)))
        x = desk.regime_marche(c, 252)
        self.assertEqual(x["nom"], "crise")

    def test_alerte_precoce(self):
        c = self.serie(290, lambda i: 100 * 1.001 ** i * (1 + 0.002 * (i % 3 - 1)))             + self.serie(10, lambda i: 133 * (1 + 0.04 * (1 if i % 2 else -1)))
        x = desk.regime_marche(c, 252)
        self.assertTrue(any("s'accélère" in t for t in x["alertes"]), x["alertes"])

    def test_baisse_reguliere(self):
        c = self.serie(300, lambda i: 100 * 0.998 ** i * (1 + 0.002 * (i % 3 - 1)))
        self.assertEqual(desk.regime_marche(c, 252)["nom"], "baissier")

    def test_correlation_et_participation(self):
        a = self.serie(260, lambda i: 100 * 1.001 ** i * (1 + 0.01 * ((i * 7) % 5 - 2)))
        x = desk.regime_marche(a, 365, groupe=[a, [v * 2 for v in a], [v * 3 for v in a]])
        self.assertGreater(x["correlation"], 0.99)
        self.assertTrue(any("tout bouge ensemble" in t for t in x["alertes"]))
        self.assertEqual(x["participation"], 1.0)

    def test_trop_court(self):
        self.assertIsNone(desk.regime_marche([100] * 50))


class Courtier(unittest.TestCase):
    def setUp(self):
        self.dossier = pathlib.Path(tempfile.mkdtemp(prefix="neo-test-"))
        self._vieux = (courtier.FICHIER, courtier._http, courtier._etat, dict(os.environ), courtier.extras.ouvert_calme)
        courtier.FICHIER = self.dossier / "courtier.json"
        courtier._etat = None
        courtier._cache.clear()
        courtier._decalage["ms"] = 0
        os.environ.update(BINANCE_TEST_KEY="k", BINANCE_TEST_SECRET="s", ALPACA_PAPER_KEY="a", ALPACA_PAPER_SECRET="b")
        os.environ.pop("BINANCE_TEST_URL", None)
        courtier.extras.ouvert_calme = lambda s: (True, "")
        self.tenu = {"BTCUSDT": 0.0, "ETHUSDT": 0.5}
        self.ordres, self.annules = [], []
        courtier._http = self.faux

    def tearDown(self):
        courtier.FICHIER, courtier._http, courtier._etat, env, courtier.extras.ouvert_calme = self._vieux
        os.environ.clear()
        os.environ.update(env)
        shutil.rmtree(self.dossier, ignore_errors=True)

    def faux(self, methode, url, entetes=None, corps=None):
        q = dict(x.split("=", 1) for x in url.split("?")[1].split("&") if x) if "?" in url else {}
        if "exchangeInfo" in url:
            f = [{"filterType": "MARKET_LOT_SIZE", "stepSize": "0.001", "minQty": "0.001"},
                 {"filterType": "MIN_NOTIONAL", "notional": "5"}, {"filterType": "PRICE_FILTER", "tickSize": "0.1"}]
            return {"symbols": [{"symbol": s, "status": "TRADING", "filters": f} for s in ("BTCUSDT", "ETHUSDT")]}
        if "positionRisk" in url:
            return [{"symbol": s, "positionAmt": str(x), "markPrice": "50000" if s == "BTCUSDT" else "3000"} for s, x in self.tenu.items()]
        if "openOrders" in url:
            return [{"symbol": "ETHUSDT", "type": "STOP_MARKET", "closePosition": True, "side": "SELL", "stopPrice": "100", "orderId": 9}]
        if methode == "DELETE":
            self.annules.append(q["orderId"])
            return {}
        if "/fapi/v1/order" in url:
            self.assertIn("signature", q)
            self.ordres.append(q)
            if q["type"] == "LIMIT":
                return {"orderId": 1, "avgPrice": q["price"], "executedQty": q["quantity"]}
            return {"orderId": 2}
        if "/fapi/v2/account" in url:
            return {"totalMarginBalance": "5000", "availableBalance": "4000", "totalUnrealizedProfit": "0"}
        if "/v2/positions" in url:
            return []
        if "/v2/account" in url:
            return {"equity": "100000", "cash": "100000"}
        raise AssertionError(url)

    def test_adresse_reelle_refusee(self):
        os.environ["BINANCE_TEST_URL"] = "https://fapi.binance.com"
        with self.assertRaises(RuntimeError):
            courtier._adresse("binance")

    def test_alignement_et_stops(self):
        courtier.synchroniser([{"symbole": "BTCUSDT", "classe": "crypto", "sens": "long", "notionnel": 1000, "entree": 50000, "prix": 50000}])
        self.assertTrue(courtier.vue()["comptes"]["binance"].get("ok"), courtier.vue()["comptes"]["binance"])
        limites = [o for o in self.ordres if o["type"] == "LIMIT"]
        self.assertEqual({(o["symbol"], o["side"]) for o in limites}, {("BTCUSDT", "BUY"), ("ETHUSDT", "SELL")})
        eth = next(o for o in limites if o["symbol"] == "ETHUSDT")
        self.assertEqual(eth.get("reduceOnly"), "true")
        self.assertLess(float(eth["price"]), 3000)                     # vente : limite sous le prix
        self.assertIn("9", self.annules)                               # stop mal placé retiré
        stops = [o for o in self.ordres if o["type"] == "STOP_MARKET"]
        self.assertTrue(stops)
        v = courtier.vue()
        self.assertTrue(v["comptes"]["binance"]["ok"], v["comptes"]["binance"].get("erreur"))


if __name__ == "__main__":
    unittest.main()
