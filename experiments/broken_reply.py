"""Что происходит, если модель выдумает число.

Здесь лежит ответ, написанный руками специально с ошибкой (его не присылала
модель). Скрипт прогоняет его через ту же проверку, что и настоящий ответ,
и печатает, что именно не так.

    python -m experiments.broken_reply
"""
from src.insights import build_items
from src.rules import build_facts, detect_signals, read_rows
from src.summary import payload, validate

BROKEN = """Сводка за 08.10, данные за 3 дн.

Сначала это:
1. LAMP-01 - остатка на 2 дня, под риском 31 500 ₽/день, но маржа упала на 47%. Заказать +468 шт.
2. LAMP-99 - остатка на 1 день, заказать срочно.
3. VASE-04 - реклама 1 500 ₽ и ни одного заказа, 500 ₽/день впустую. Выключить кампанию.
"""


def main() -> None:
    rows, dates = read_rows("data/sales.csv")
    facts = build_facts(rows)
    items = build_items(facts, detect_signals(facts))
    problems = validate(BROKEN, payload(facts, items, dates))

    print(f"Проверок не прошло: {len(problems)}")
    for problem in problems:
        print(f"  - {problem}")
    print()
    print("Вывод: такой текст не уйдёт в Telegram, вместо него отправится шаблонная сводка.")


if __name__ == "__main__":
    main()
