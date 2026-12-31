"""Отброшенный вариант: отдать модели сырой CSV и попросить посчитать самой.

Скрипт нужен, чтобы проверить этот путь честно, а не на словах: он отправляет
модели таблицу целиком, просит посчитать долю рекламы и дни запаса, потом
сравнивает ответ с тем, что посчитал код.

    LLM_API_KEY=... python -m experiments.llm_reads_csv

Цифры в таблице выдуманы, ничего приватного в запрос не уходит.
"""
import json
import os
import re
import sys
from pathlib import Path

from src.rules import build_facts, read_rows
from src.llm import call_model

PROMPT = """Ты аналитик маркетплейса. Ниже CSV с продажами магазина за три дня.
Посчитай по каждому артикулу: долю рекламы в выручке в процентах и на сколько
дней хватит остатка при средних продажах. Верни JSON-массив объектов
{"sku": ..., "ad_share_pct": ..., "days_of_stock": ...}. Считай сам, по данным."""


def main() -> None:
    csv_text = Path("data/sales.csv").read_text(encoding="utf-8")
    facts = build_facts(read_rows("data/sales.csv")[0])
    truth = {f.sku: (round(f.ad_share * 100), round(f.days_of_stock, 1)) for f in facts}

    data = {"dates": ["06.10", "07.10", "08.10"], "csv": csv_text}
    answer = call_model(PROMPT, data)
    match = re.search(r"\[.*\]", answer, re.S)
    if not match:
        print("модель не вернула массив, вот её ответ:")
        print(answer)
        return

    rows = json.loads(match.group(0))
    print(f"{'SKU':<18}{'ДРР модель':>12}{'ДРР код':>9}{'дни модель':>12}{'дни код':>9}")
    wrong = 0
    for row in rows:
        sku = row.get("sku")
        if sku not in truth:
            continue
        real_pct, real_days = truth[sku]
        model_pct = row.get("ad_share_pct")
        model_days = row.get("days_of_stock")
        flag = ""
        if model_pct is None or abs(float(model_pct) - real_pct) > 1:
            flag += " ДРР"
        if model_days is None or abs(float(model_days) - real_days) > 0.5:
            flag += " дни"
        if flag:
            wrong += 1
        print(f"{sku:<18}{str(model_pct):>12}{real_pct:>9}{str(model_days):>12}{real_days:>9}{flag}")
    print(f"\nрасхождений: {wrong} из {len(rows)}")


if __name__ == "__main__":
    sys.exit(main())
