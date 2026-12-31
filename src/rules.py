"""Правила разбора таблицы продаж.

Здесь вся бизнес-логика: какие товары требуют внимания и почему.
LLM сюда не допускается: цифры и сигналы считает только код.
Так сводку можно проверить руками и написать на неё тесты.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from statistics import mean

# Пороги в одном месте, чтобы менеджер мог поменять их без чтения кода.
THRESHOLDS = {
    "ad_share": 0.15,            # доля рекламы в выручке (ДРР), выше - сигнал
    "ad_share_hard": 0.25,       # выше - уже критично
    "days_stock_low": 7,         # остатков меньше, чем на 7 дней продаж
    "days_stock_critical": 3,    # меньше, чем на 3 дня
    "sales_drop": 0.70,          # последний день ниже 70% от среднего за предыдущие
    "min_orders_for_trend": 5,   # на малых числах проценты врут, тренд не считаем
    "dead_stock_days": 30,       # запас больше, чем на 30 дней
    "min_margin": 0.10,          # маржа после рекламы ниже 10%
    "restock_cover_days": 14,    # на сколько дней заказывать поставку
}

# Русские и английские заголовки, чтобы не падать на выгрузке в другом формате.
HEADER_ALIASES = {
    "date": "date", "дата": "date",
    "sku": "sku", "артикул": "sku",
    "orders": "orders", "заказы": "orders",
    "revenue": "revenue", "выручка": "revenue",
    "ads": "ads", "реклама": "ads",
    "stock": "stock", "остаток": "stock",
    "cost": "cost", "себестоимость": "cost",
}


def fmt(value: float, digits: int = 0) -> str:
    """Число в русском виде: 458 410 / 42,5 (для текста сводки)."""
    if digits and float(value) == int(value):
        digits = 0
    text = f"{value:,.{digits}f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", " ")


def plural(count: int, one: str, few: str, many: str) -> str:
    """1 день / 2 дня / 5 дней."""
    count = abs(int(count))
    if count % 10 == 1 and count % 100 != 11:
        return one
    if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14:
        return few
    return many


def floor_days(value: float) -> int:
    """Дни запаса округляем вниз: обещать менеджеру лишний день нельзя."""
    return max(0, int(value))



def to_number(value) -> float:
    """'31 500' / '31500' / '2,5' -> число."""
    text = str(value).strip().replace("\u00a0", "").replace(" ", "").replace(",", ".")
    if text in ("", "-"):
        return 0.0
    return float(text)


def parse_date(value: str) -> tuple[int, int]:
    """06.10 / 06.10.2026 / 2026-10-06 -> (день, месяц)."""
    text = str(value).strip()
    if "-" in text:
        parts = text.split("-")
        if len(parts[0]) == 4:
            return int(parts[2]), int(parts[1])
        return int(parts[0]), int(parts[1])
    parts = text.split(".")
    return int(parts[0]), int(parts[1])


def read_rows(path: str) -> tuple[list[dict], list[str]]:
    """Читает CSV, приводит заголовки и числа к общему виду.

    Возвращает строки и список дат в порядке появления (первая - самая ранняя).
    """
    import csv

    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=";")
        if reader.fieldnames and len(reader.fieldnames) == 1:
            handle.seek(0)
            reader = csv.DictReader(handle)
        raw_rows = list(reader)

    rows: list[dict] = []
    dates: list[tuple[int, int]] = []
    for raw in raw_rows:
        if not any((v or "").strip() for v in raw.values()):
            continue
        row: dict = {}
        for key, value in raw.items():
            if key is None:
                continue
            name = HEADER_ALIASES.get(key.strip().lower())
            if name is None:
                continue
            row[name] = value
        day, month = parse_date(row["date"])
        row["day"], row["month"] = day, month
        for field in ("orders", "revenue", "ads", "stock", "cost"):
            row[field] = to_number(row.get(field, 0))
        row["sku"] = str(row["sku"]).strip()
        if (day, month) not in dates:
            dates.append((day, month))
        rows.append(row)

    dates.sort()
    return rows, [f"{d:02d}.{m:02d}" for d, m in dates]


@dataclass
class SkuFacts:
    sku: str
    days: int
    orders_total: int
    revenue_total: float
    ads_total: float
    stock: int
    cost: float
    price: float
    ad_share: float
    margin: float
    profit_total: float
    avg_orders_day: float
    days_of_stock: float
    last_orders: int
    prev_avg_orders: float
    drop_ratio: float


def build_facts(rows: list[dict]) -> list[SkuFacts]:
    by_sku: dict[str, list[dict]] = {}
    for row in rows:
        by_sku.setdefault(row["sku"], []).append(row)

    facts: list[SkuFacts] = []
    for sku, sku_rows in by_sku.items():
        sku_rows.sort(key=lambda r: (r["month"], r["day"]))
        orders_total = sum(r["orders"] for r in sku_rows)
        revenue_total = sum(r["revenue"] for r in sku_rows)
        ads_total = sum(r["ads"] for r in sku_rows)
        days = len(sku_rows)
        price = revenue_total / orders_total if orders_total else 0.0
        cost = max((r["cost"] for r in sku_rows), default=0.0)
        profit_total = revenue_total - orders_total * cost - ads_total
        avg_orders_day = orders_total / days if days else 0.0
        stock = int(sku_rows[-1]["stock"])
        last_orders = int(sku_rows[-1]["orders"])
        prev = [r["orders"] for r in sku_rows[:-1]]
        prev_avg = mean(prev) if prev else float(last_orders)
        facts.append(
            SkuFacts(
                sku=sku,
                days=days,
                orders_total=int(orders_total),
                revenue_total=round(revenue_total, 2),
                ads_total=round(ads_total, 2),
                stock=stock,
                cost=round(cost, 2),
                price=round(price, 2),
                ad_share=round(ads_total / revenue_total, 4) if revenue_total else 0.0,
                margin=round(profit_total / revenue_total, 4) if revenue_total else 0.0,
                profit_total=round(profit_total, 2),
                avg_orders_day=round(avg_orders_day, 2),
                days_of_stock=round(stock / avg_orders_day, 1) if avg_orders_day else 0.0,
                last_orders=last_orders,
                prev_avg_orders=round(prev_avg, 2),
                drop_ratio=round(last_orders / prev_avg, 3) if prev_avg else 1.0,
            )
        )
    return facts


@dataclass
class Signal:
    """Один повод для внимания.

    rub и basis - главное: сколько денег на кону и в каком темпе.
    per_day - теряем каждый день, one_off - деньги уже заморожены.
    По этим числам сигналы и сортируются, никакой иерархии правил нет.
    """
    sku: str
    code: str
    what: str
    action: str
    rub: float
    basis: str  # "per_day" | "one_off"

    def as_dict(self) -> dict:
        return asdict(self)


def detect_signals(facts: list[SkuFacts]) -> list[Signal]:
    signals: list[Signal] = []
    t = THRESHOLDS

    for f in facts:
        revenue_day = f.revenue_total / f.days if f.days else 0.0
        ads_day = f.ads_total / f.days if f.days else 0.0

        # 1. Товар кончается. Деньги под риском - выручка, которую не получим,
        #    когда остаток закончится.
        if f.avg_orders_day and f.days_of_stock < t["days_stock_low"]:
            left = floor_days(f.days_of_stock)
            need = max(0, round(f.avg_orders_day * t["restock_cover_days"]) - f.stock)
            signals.append(Signal(
                sku=f.sku,
                code="LOW_STOCK",
                what=(f"остатка хватит на {left} {plural(left, 'день', 'дня', 'дней')} "
                      f"при продажах {fmt(f.avg_orders_day, 1)} шт./день, "
                      f"под риском {fmt(revenue_day)} ₽/день"),
                action=(f"заказать поставку на {t['restock_cover_days']} дней: "
                        f"+{fmt(need)} шт."),
                rub=round(revenue_day, 2),
                basis="per_day",
            ))

        # 2. Реклама дороже нормы. Деньги - переплата сверх порога каждый день.
        if f.ad_share > t["ad_share"]:
            over = ads_day - revenue_day * t["ad_share"]
            signals.append(Signal(
                sku=f.sku,
                code="ADS_TOO_HIGH",
                what=(f"реклама {fmt(f.ads_total)} ₽ - это {fmt(f.ad_share * 100)}% выручки "
                      f"при норме {fmt(t['ad_share'] * 100)}%, переплата {fmt(over)} ₽/день"),
                action=f"снизить ставку до ДРР {fmt(t['ad_share'] * 100)}% или выключить кампанию",
                rub=round(over, 2),
                basis="per_day",
            ))

        # 3. Реклама без продаж: деньги уходят в пустоту.
        if f.ads_total > 0 and f.orders_total == 0:
            signals.append(Signal(
                sku=f.sku,
                code="ADS_NO_SALES",
                what=(f"{fmt(f.ads_total)} ₽ на рекламу за {f.days} дн. и ни одного заказа, "
                      f"{fmt(ads_day)} ₽/день впустую"),
                action="выключить кампанию и проверить карточку: цену, фото, отзывы",
                rub=round(ads_day, 2),
                basis="per_day",
            ))

        # 4. Продажи просели: недопродажи в день.
        if (f.prev_avg_orders >= t["min_orders_for_trend"]
                and f.drop_ratio < t["sales_drop"]):
            lost = (f.prev_avg_orders - f.last_orders) * f.price
            signals.append(Signal(
                sku=f.sku,
                code="SALES_DROP",
                what=(f"заказы упали с {fmt(f.prev_avg_orders)} до {fmt(f.last_orders)} шт./день, "
                      f"недопродажи {fmt(lost)} ₽/день"),
                action="проверить цену и позицию в выдаче",
                rub=round(lost, 2),
                basis="per_day",
            ))

        # 5. Замороженные деньги: запас больше, чем на месяц.
        if f.avg_orders_day and f.days_of_stock > t["dead_stock_days"]:
            frozen = f.stock * f.cost
            signals.append(Signal(
                sku=f.sku,
                code="DEAD_STOCK",
                what=(f"запас на {fmt(f.days_of_stock)} дн. при продажах "
                      f"{fmt(f.avg_orders_day, 1)} шт./день, {fmt(frozen)} ₽ заморожено"),
                action="распродать остаток и не заказывать новую партию",
                rub=round(frozen, 2),
                basis="one_off",
            ))

        # 6. Маржа после рекламы и себестоимости.
        if f.revenue_total and f.margin < 0:
            signals.append(Signal(
                sku=f.sku,
                code="NEGATIVE_MARGIN",
                what=(f"после себестоимости и рекламы минус {fmt(abs(f.profit_total) / f.days)} ₽/день"),
                action="поднять цену или убрать рекламу: каждая продажа в убыток",
                rub=round(abs(f.profit_total) / f.days, 2),
                basis="per_day",
            ))
        elif f.revenue_total and f.margin < t["min_margin"]:
            gap = revenue_day * (t["min_margin"] - f.margin)
            signals.append(Signal(
                sku=f.sku,
                code="LOW_MARGIN",
                what=(f"маржа после рекламы {fmt(f.margin * 100)}% при норме "
                      f"{fmt(t['min_margin'] * 100)}%, недозаработок {fmt(gap)} ₽/день"),
                action="проверить закупочную цену и ставку рекламы",
                rub=round(gap, 2),
                basis="per_day",
            ))

    # Сортировка только по деньгам: сначала то, что течёт каждый день,
    # потом то, что уже заморожено.
    signals.sort(key=lambda s: (0 if s.basis == "per_day" else 1, -s.rub))
    return signals


def healthy_skus(facts: list[SkuFacts], signals: list[Signal]) -> list[str]:
    flagged = {s.sku for s in signals}
    return [f.sku for f in facts if f.sku not in flagged]


def shop_totals(facts: list[SkuFacts]) -> dict:
    return {
        "skus": len(facts),
        "revenue": round(sum(f.revenue_total for f in facts), 2),
        "ads": round(sum(f.ads_total for f in facts), 2),
        "orders": sum(f.orders_total for f in facts),
        "profit": round(sum(f.profit_total for f in facts), 2),
    }
