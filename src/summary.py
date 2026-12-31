"""Текст сводки и проверка того, что написала модель.

Шаблон работает без ключа и без интернета. Проверка нужна для варианта с LLM:
она сверяет текст с данными построчно.
"""
from __future__ import annotations

import json
import re

from .insights import Item, money_text
from .rules import THRESHOLDS, SkuFacts, fmt, plural, shop_totals

MAX_LEN = 3500
TOP_ITEMS = 3      # сколько пунктов идёт в "сначала это"
MAX_ITEMS = 10     # сколько товаров вообще попадает в сообщение

# Слова, похожие на артикул, но им не являющиеся.
NOT_A_SKU = {"SKU", "CSV", "AI", "LLM", "API", "HTML", "URL", "ДРР", "OK"}


def template_summary(facts: list[SkuFacts], items: list[Item], dates: list[str],
                     healthy: list[str]) -> str:
    """Детерминированная сводка: тот же порядок и те же цифры, что у модели."""
    totals = shop_totals(facts)
    top = items[:TOP_ITEMS]
    rest = items[TOP_ITEMS:MAX_ITEMS]

    lines = [f"Сводка за {dates[-1]}, данные за {len(dates)} дн.", ""]

    if top:
        lines.append("Сначала это:")
        for number, item in enumerate(top, start=1):
            lines.append(f"{number}. {item.sku} - {item.what}. {item.action.rstrip('.')}.")
    else:
        lines.append("Сначала это: ничего, все товары в норме.")

    if rest:
        lines.append("")
        lines.append("Дальше по списку:")
        for number, item in enumerate(rest, start=len(top) + 1):
            lines.append(f"{number}. {item.sku} - {item.what}. {item.action.rstrip('.')}.")

    if healthy:
        lines.append("")
        lines.append("В норме: " + ", ".join(healthy) + ".")

    hidden = len(items) - MAX_ITEMS
    lines.append("")
    lines.append(f"Итого {totals['skus']} товаров, {fmt(totals['orders'])} заказов, "
                 f"{fmt(totals['revenue'])} ₽ выручки, {fmt(totals['ads'])} ₽ рекламы.")
    tail = f"Товаров с проблемами: {len(items)}"
    if hidden > 0:
        tail += (f", ещё {hidden} {plural(hidden, 'не вошёл', 'не вошли', 'не вошли')} "
                 f"в сообщение.")
    else:
        tail += "."
    lines.append(tail)
    return "\n".join(lines)


def payload(facts: list[SkuFacts], items: list[Item], dates: list[str]) -> dict:
    """Что модель имеет право упоминать: только эти факты и эти артикулы."""
    return {
        "dates": dates,
        "shop": shop_totals(facts),
        "thresholds": {key: (round(value * 100) if isinstance(value, float) and value < 1 else value)
                       for key, value in THRESHOLDS.items()},
        "items": [
            {
                "sku": item.sku,
                "what": item.what,
                "action": item.action,
                "money": money_text(item),
                "rub": item.rub,
                "basis": item.basis,
            }
            for item in items
        ],
        "healthy": [f.sku for f in facts if f.sku not in {i.sku for i in items}],
    }


NUMBER_RE = re.compile(r"\d+(?:[ \u00a0]\d{3})*(?:[.,]\d+)?")
SKU_RE = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")
BASE_NUMBERS = {0.0, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 14.0, 15.0, 25.0, 30.0, 70.0, 100.0}


def _numbers(text: str) -> list[float]:
    out = []
    for raw in NUMBER_RE.findall(text):
        cleaned = raw.replace("\u00a0", "").replace(" ", "").replace(",", ".")
        try:
            out.append(float(cleaned))
        except ValueError:
            continue
    return out


def _add(target: set[float], value: float) -> None:
    value = float(value)
    target.update({value, round(value), round(value, 1), float(int(value))})


def _common_numbers(data: dict) -> set[float]:
    allowed = set(BASE_NUMBERS)
    for date in data["dates"]:
        for part in date.split("."):
            allowed.add(float(part))
    for value in data["thresholds"].values():
        _add(allowed, value)
    for value in data["shop"].values():
        _add(allowed, value)
    return allowed


def _item_numbers(data: dict, sku: str) -> set[float]:
    allowed: set[float] = set()
    for item in data["items"]:
        if item["sku"] == sku:
            for chunk in (item["what"], item["action"], item["money"]):
                for number in _numbers(chunk):
                    _add(allowed, number)
            _add(allowed, item["rub"])
    return allowed


def validate(text: str, data: dict) -> list[str]:
    """Проблемы в тексте модели. Пустой список - можно отправлять.

    Главная проверка: число в строке про товар должно быть из данных этого
    товара. Так ловится и выдуманный процент, и цифра, переставленная между
    артикулами.
    """
    problems: list[str] = []
    if len(text) > MAX_LEN:
        problems.append(f"длинный текст: {len(text)} символов при лимите {MAX_LEN}")

    known = {item["sku"] for item in data["items"]} | set(data["healthy"])
    for token in sorted(set(SKU_RE.findall(text))):
        if token not in NOT_A_SKU and token not in known:
            problems.append(f"неизвестный артикул: {token}")

    common = _common_numbers(data)
    for line in text.splitlines():
        if not line.strip():
            continue
        skus = [token for token in SKU_RE.findall(line) if token in known]
        allowed = set(common)
        for sku in skus:
            allowed |= _item_numbers(data, sku)
        for number in _numbers(SKU_RE.sub(" ", line)):
            if any(abs(number - candidate) < 0.51 for candidate in allowed):
                continue
            where = f" (строка про {', '.join(skus)})" if skus else ""
            problems.append(f"число {number:g} отсутствует в данных{where}")
    return problems


def parse_reply(reply: str) -> str:
    """Модель может вернуть JSON или просто текст - берём текст сводки."""
    stripped = reply.strip()
    if stripped.startswith("{"):
        try:
            data = json.loads(stripped)
            for key in ("summary", "text", "message"):
                if isinstance(data.get(key), str):
                    return data[key].strip()
        except json.JSONDecodeError:
            pass
    return stripped
