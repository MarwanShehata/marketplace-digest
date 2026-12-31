"""Проверка текста модели: числа и артикулы сверяются с данными."""
import unittest

from src.insights import build_items
from src.rules import build_facts, detect_signals, read_rows
from src.summary import payload, validate


class TestValidation(unittest.TestCase):
    def setUp(self):
        rows, self.dates = read_rows("data/sales.csv")
        self.facts = build_facts(rows)
        items = build_items(self.facts, detect_signals(self.facts))
        self.data = payload(self.facts, items, self.dates)

    def test_clean_text_passes(self):
        text = ("Сводка за 08.10. LAMP-01: остатка на 2 дня, под риском 31 500 ₽/день. "
                "Заказать +468 шт. Итого 458 410 ₽ выручки, 33 860 ₽ рекламы.")
        self.assertEqual(validate(text, self.data), [])

    def test_invented_percentage_is_rejected(self):
        text = "Сводка за 08.10. LAMP-01: остатка на 2 дня, маржа упала на 47%."
        self.assertTrue(any("47" in p for p in validate(text, self.data)))

    def test_number_from_another_sku_is_rejected(self):
        text = "Сводка за 08.10. LAMP-01: остаток 900 шт., срочно заказывайте."
        self.assertTrue(any("900" in p for p in validate(text, self.data)))

    def test_unknown_sku_is_rejected(self):
        text = "Сводка за 08.10. LAMP-99: остатка на 2 дня."
        self.assertTrue(any("LAMP-99" in p for p in validate(text, self.data)))

    def test_long_text_is_rejected(self):
        self.assertTrue(validate("x" * 3600, self.data))


if __name__ == "__main__":
    unittest.main()
