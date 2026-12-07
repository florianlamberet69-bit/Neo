# Néo Trading : le code repris d'autres projets

Néo Trading reprend, adapte ou pilote du code libre. Merci à leurs auteurs.

| Projet | Licence | Ce que Néo en fait | Où |
|---|---|---|---|
| **TradingAgents** (Tauric Research), v0.5.2 | Apache 2.0 | Rôles et consignes de l'équipe IA, traduits en français et adaptés : analyste des actualités et du sentiment, chercheurs haussier et baissier, responsable de la recherche, trader, analystes du risque agressif, conservateur et neutre, gérant (« Portfolio Manager »), « Reflector » qui tire les leçons des décisions passées. Séparation IA rapide (débats) / IA forte (décisions). | `neo/trading/neo_trader.py`, `neo/trading/salle.py` |
| **LEAN** (QuantConnect) | Apache 2.0 | Logique des modèles EmaCrossAlphaModel, MacdAlphaModel (seuil de rebond), RsiAlphaModel (machine à états 30/70, rebond 35/65), TrailingStopRiskManagementModel, MaximumDrawdownPercentPortfolio, réécrite en Python pur. Le moteur LEAN lui-même tourne à part (image Docker `quantconnect/lean`). | `neo/trading/agents.py`, `neo/trading/capital.py`, `neo/trading/quant.py` |
| **FinRL** (AI4Finance Foundation) | MIT | Environnement de trading StockTradingEnv (action dans [-1, 1], récompense = variation du portefeuille, frais par transaction, liquidation au-delà du seuil de turbulence au quantile 99 %), indicateurs par défaut, indice de turbulence (distance de Mahalanobis, ramenée à un actif). L'entraînement par PPO est remplacé par des stratégies d'évolution (pas de PyTorch). | `neo/trading/agents.py`, `neo/trading/indicateurs.py` |
| **ta** (Darío López Padial) | MIT | Formules des indicateurs : RSI et ATR de Wilder, MACD, Bandes de Bollinger, ADX, Stochastique, CCI, MFI, OBV, portées en Python pur. | `neo/trading/indicateurs.py` |
| **Freqtrade** | GPL-3.0 | **Aucun code copié dans Néo.** Freqtrade tourne dans son conteneur et Néo lui envoie ses ordres par l'API REST. Seule la petite stratégie `NeoStrategie.py`, chargée par Freqtrade, est sous GPL-3.0. | `neo/trading/moteurs.py`, `trading-moteurs/` |
| **Hummingbot API** (Hummingbot Foundation) | MIT | Tourne dans ses conteneurs, installé avec son propre assistant ; Néo le pilote par son API. | `trading-moteurs/installer.ps1` |

Le texte complet des licences Apache 2.0 et MIT se trouve sur https://www.apache.org/licenses/LICENSE-2.0 et https://opensource.org/license/mit ;
les mentions de copyright d'origine : TradingAgents © Tauric Research ; LEAN © QuantConnect Corporation ;
FinRL © 2024 AI4Finance Foundation Inc. ; ta © 2020 Darío López Padial (Bukosabino) ; Hummingbot API © 2023 Hummingbot Foundation.
