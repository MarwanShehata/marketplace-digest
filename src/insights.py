"""Склейка сигналов в выводы и порядок по деньгам.

Один товар - один вывод. Если у товара две проблемы, которые объясняют друг
друга (кончается и реклама гонит на него трафик), менеджеру нужен один совет,
а не два рядом.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

from .rules import SkuFacts, Signal, THRESHOLDS, fmt, floor_days, plural


@dataclass
class Item:
    sku: str
    codes: list[str]
    what: str
    action: str
    rub: float
    basis: str  # per_day | one_off

    def as_dict(self) -> dict:
        return asdict(self)


def _need(f: SkuFacts) -> int:
    return max(0, round(f.avg_orders_day * THRESHOLDS["restock_cover_days"]) - f.stock)


def _over(f: SkuFacts) -> float:
    return f.ads_total / f.days - (f.revenue_total / f.days) * THRESHOLDS["ad_share"]


def build_items(facts: list[SkuFacts], signals: list[Signal]) -> list[Item]:
    by_sku: dict[str, dict[str, Signal]] = {}
    for signal in signals:
        by_sku.setdefault(signal.sku, {})[signal.code] = signal

    items: list[Item] = []
    for f in facts:
        codes = by_sku.get(f.sku)
        if not codes:
            continue

        left = floor_days(f.days_of_stock)
        left_word = f"{left} {plural(left, 'день', 'дня', 'дней')}"
        ads_pct = fmt(f.ad_share * 100)

        if "LOW_STOCK" in codes and "ADS_TOO_HIGH" in codes:
            what = (f"остатка на {left_word}, а реклама {ads_pct}% выручки: трафик идёт "
                    f"на товар, который скоро кончится")
            action = (f"снизить ставку - переплата {fmt(_over(f))} ₽/день уходит сразу, "
                      f"и заказать +{fmt(_need(f))} шт. на {THRESHOLDS['restock_cover_days']} дней")
            used = ["LOW_STOCK", "ADS_TOO_HIGH"]
        elif "ADS_TOO_HIGH" in codes and "LOW_MARGIN" in codes:
            what = (f"реклама {ads_pct}% выручки при марже {fmt(f.margin * 100)}%: "
                    f"товар продаётся почти в ноль")
            action = (f"снизить ставку до ДРР {fmt(THRESHOLDS['ad_share'] * 100)}%, "
                      f"иначе объём не приносит прибыли")
            used = ["ADS_TOO_HIGH", "LOW_MARGIN"]
        elif "ADS_TOO_HIGH" in codes and "SALES_DROP" in codes:
            what = (f"заказы упали с {fmt(f.prev_avg_orders)} до {fmt(f.last_orders)} шт./день, "
                    f"а реклама осталась {ads_pct}% выручки: платите за падающий спрос")
            action = "снизить ставку и проверить цену и позицию в выдаче"
            used = ["ADS_TOO_HIGH", "SALES_DROP"]
        elif "DEAD_STOCK" in codes and "ADS_TOO_HIGH" in codes:
            what = (f"запас на {fmt(f.days_of_stock)} дн. и реклама {ads_pct}% выручки: "
                    f"реклама продажи не разгоняет, а деньги лежат на складе")
            action = "снизить ставку и распродать остаток, новую партию не заказывать"
            used = ["DEAD_STOCK", "ADS_TOO_HIGH"]
        elif "LOW_STOCK" in codes and "SALES_DROP" in codes:
            what = (f"заказы упали с {fmt(f.prev_avg_orders)} до {fmt(f.last_orders)} шт./день, "
                    f"но остатка всё равно на {left_word}: похоже, поставка уже сорвана")
            action = f"проверить поставку и заказать +{fmt(_need(f))} шт. на 14 дней"
            used = ["LOW_STOCK", "SALES_DROP"]
        else:
            used = [max(codes.values(), key=lambda s: s.rub).code]

        chosen = [codes[code] for code in used]
        if len(used) == 1:
            what, action = chosen[0].what, chosen[0].action

        # Что осталось за скобками - одной строкой, без второго совета.
        extra = [s for code, s in codes.items() if code not in used]
        if extra:
            extra.sort(key=lambda s: -s.rub)
            what = f"{what}; ещё: {extra[0].what}"

        # В приоритет идёт только то, ради чего товар попал в список:
        # иначе замороженный склад перевешивает ежедневную потерю.
        rub = max(s.rub for s in chosen)
        basis = "per_day" if any(s.basis == "per_day" for s in chosen) else "one_off"
        action = action[0].upper() + action[1:]
        items.append(Item(sku=f.sku, codes=[s.code for s in chosen] + [s.code for s in extra],
                          what=what, action=action, rub=round(rub, 2), basis=basis))

    items.sort(key=lambda i: (0 if i.basis == "per_day" else 1, -i.rub))
    return items


def money_text(item: Item) -> str:
    if item.basis == "per_day":
        return f"{fmt(item.rub)} ₽/день"
    return f"{fmt(item.rub)} ₽ заморожено"
