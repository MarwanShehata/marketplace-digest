"""Правила на маленьких таблицах: по одному случаю на каждый сигнал."""
import unittest

from src.rules import build_facts, detect_signals, read_rows, to_number


def codes(signals):
    return [s.code for s in signals]


class TestParsing(unittest.TestCase):
    def test_numbers_with_spaces(self):
        self.assertEqual(to_number("31 500"), 31500)
        self.assertEqual(to_number("2,5"), 2.5)
        self.assertEqual(to_number(""), 0)

    def test_csv_reads_semicolon_and_headers(self):
        rows, dates = read_rows("data/sales.csv")
        self.assertEqual(len(dates), 3)
        self.assertEqual({r["sku"] for r in rows}.__len__(), 13)


class TestSignals(unittest.TestCase):
    def rows(self, sku, per_day, price=1000, cost=500):
        return [
            {"sku": sku, "day": 6 + i, "month": 10, "orders": orders,
             "revenue": orders * price, "ads": ads, "stock": stock, "cost": cost}
            for i, (orders, ads, stock) in enumerate(per_day)
        ]

    def signals(self, *args, **kwargs):
        return detect_signals(build_facts(self.rows(*args, **kwargs)))

    def test_low_stock_counts_money_at_risk(self):
        low = [s for s in self.signals("A-1", [(40, 100, 120), (40, 100, 100), (40, 100, 60)])
               if s.code == "LOW_STOCK"][0]
        self.assertEqual(low.basis, "per_day")
        self.assertEqual(low.rub, 40000)       # 40 шт. * 1000 ₽ = выручка в день
        self.assertIn("+500", low.action)      # 40 * 14 - 60

    def test_ads_over_threshold_counts_overpay(self):
        over = [s for s in self.signals("B-2", [(20, 5000, 300)] * 3)
                if s.code == "ADS_TOO_HIGH"][0]
        self.assertEqual(over.rub, 2000)       # 5000 - 20000 * 0.15

    def test_ads_without_orders(self):
        self.assertIn("ADS_NO_SALES", codes(self.signals("C-3", [(0, 500, 40)] * 3)))

    def test_sales_drop_ignores_small_numbers(self):
        self.assertNotIn("SALES_DROP", codes(self.signals("D-4", [(2, 100, 500), (2, 100, 500), (1, 100, 500)])))
        self.assertIn("SALES_DROP", codes(self.signals("E-5", [(20, 100, 500), (20, 100, 500), (8, 100, 500)])))

    def test_dead_stock_is_one_off_money(self):
        dead = [s for s in self.signals("F-6", [(5, 100, 900)] * 3) if s.code == "DEAD_STOCK"][0]
        self.assertEqual(dead.basis, "one_off")
        self.assertEqual(dead.rub, 900 * 500)

    def test_negative_margin(self):
        self.assertIn("NEGATIVE_MARGIN",
                      codes(self.signals("G-7", [(5, 900, 50)] * 3, price=1000, cost=900)))

    def test_healthy_product_has_no_signals(self):
        self.assertEqual(codes(self.signals("H-8", [(30, 500, 600)] * 3)), [])

    def test_daily_money_goes_before_frozen_money(self):
        signals = self.signals("I-9", [(5, 100, 900), (5, 100, 900), (5, 100, 900)])
        signals += self.signals("J-10", [(40, 100, 60), (40, 100, 60), (40, 100, 60)])
        signals.sort(key=lambda s: (0 if s.basis == "per_day" else 1, -s.rub))
        self.assertEqual(signals[0].basis, "per_day")


if __name__ == "__main__":
    unittest.main()
