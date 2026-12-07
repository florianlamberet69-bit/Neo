# SPDX-License-Identifier: GPL-3.0-or-later
# (Ce fichier est chargé par Freqtrade, sous GPL-3.0 : il suit sa licence. Le reste de Néo ne contient aucun code
#  de Freqtrade et lui parle uniquement par son API REST.)
"""NeoStrategie : Freqtrade n'a pas d'avis propre, il exécute ce que décide Néo.

Les entrées et sorties viennent de Néo Trader IA via l'API (forceenter / forceexit), après passage par le
gestionnaire central du capital. Le stop suiveur et la perte maximale sont gérés par Néo ; ici, seul un filet de
sécurité très large reste actif au cas où Néo serait arrêté.
"""
from pandas import DataFrame

from freqtrade.strategy import IStrategy


class NeoStrategie(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    minimal_roi = {"0": 100}              # jamais de sortie automatique sur gain : c'est Néo qui décide
    stoploss = -0.25                      # filet de sécurité si Néo ne répond plus
    trailing_stop = False
    process_only_new_candles = True
    startup_candle_count = 0

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["enter_long"] = 0       # aucune entrée d'elle-même
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        dataframe["exit_long"] = 0
        return dataframe
