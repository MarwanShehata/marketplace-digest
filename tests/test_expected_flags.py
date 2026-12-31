"""Ожидание против факта: таблица из README проверяется этим тестом.

Если правила изменятся и разбор поедет, тест упадёт - таблица в README
не разойдётся с кодом.
"""
import unittest

from src.rules import build_facts, detect_signals, read_rows

EXPECTED = {
    "LAMP-01": {"LOW_STOCK"},
    "MUG-12": {"ADS_TOO_HIGH"},
    "TOWEL-03": set(),
    "CANDLE-07": {"SALES_DROP", "ADS_TOO_HIGH", "DEAD_STOCK"},
    "VASE-04": {"ADS_NO_SALES"},
    "CUTTING-BOARD-02": set(),
    "PILLOW-05": {"LOW_STOCK"},
    "PLANT-POT-08": {"LOW_STOCK"},
    "STORAGE-BOX-06": {"DEAD_STOCK"},
    "TEAPOT-09": {"LOW_STOCK", "LOW_MARGIN"},
    "BLANKET-10": {"ADS_TOO_HIGH"},
    "MIRROR-11": set(),
    "HOOKS-13": set(),
}


class TestExpectedFlags(unittest.TestCase):
    def test_flags_match_expectations(self):
        rows, _ = read_rows("data/sales.csv")
        actual: dict[str, set[str]] = {sku: set() for sku in EXPECTED}
        for signal in detect_signals(build_facts(rows)):
            actual[signal.sku].add(signal.code)
        self.assertEqual(actual, EXPECTED)


if __name__ == "__main__":
    unittest.main()
