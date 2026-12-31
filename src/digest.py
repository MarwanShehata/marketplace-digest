#!/usr/bin/env python3
"""Утренняя сводка по магазину на маркетплейсе.

    python -m src.digest              # сводка в консоль, ключи не нужны
    python -m src.digest --send       # то же самое в Telegram

Путь: CSV -> агрегаты по SKU -> сигналы -> склейка выводов -> текст -> Telegram.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from .insights import build_items
from .llm import make_summary
from .rules import build_facts, detect_signals, read_rows, shop_totals
from .telegram import send_message

ROOT = Path(__file__).resolve().parent.parent


def load_env(path: Path) -> None:
    """Мини-замена python-dotenv: ключи из .env остаются вне репозитория."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Сводка по магазину на маркетплейсе")
    parser.add_argument("--csv", default=str(ROOT / "data" / "sales.csv"), help="таблица продаж")
    parser.add_argument("--send", action="store_true", help="отправить сводку в Telegram")
    parser.add_argument("--out-dir", default=str(ROOT / "out"), help="куда класть артефакты прогона")
    args = parser.parse_args(argv)

    started = time.perf_counter()
    load_env(ROOT / ".env")
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows, dates = read_rows(args.csv)
    if not rows:
        print(f"в {args.csv} нет строк", file=sys.stderr)
        return 2

    facts = build_facts(rows)
    signals = detect_signals(facts)
    items = build_items(facts, signals)
    print(f"[data] {len(facts)} товаров, {len(dates)} дн.: {', '.join(dates)}")
    print(f"[rules] сигналов {len(signals)}, выводов {len(items)}")

    text, source = make_summary(facts, items, dates)
    print(f"[summary] источник текста: {source}")

    (out_dir / "summary.txt").write_text(text, encoding="utf-8")
    (out_dir / "signals.json").write_text(
        json.dumps(
            {
                "dates": dates,
                "totals": shop_totals(facts),
                "signals": [s.as_dict() for s in signals],
                "items": [i.as_dict() for i in items],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    if args.send:
        try:
            response = send_message(text)
        except RuntimeError as error:
            print(f"[telegram] не отправлено: {error}. Проверьте .env или запустите без --send",
                  file=sys.stderr)
            return 1
        except Exception as error:  # сеть, 401 от Telegram, неверный chat_id
            print(f"[telegram] ошибка отправки: {error}", file=sys.stderr)
            return 1
        print(f"[telegram] отправлено, message_id={response.get('result', {}).get('message_id')}")
    else:
        print("-" * 62)
        print(text)
        print("-" * 62)

    elapsed = time.perf_counter() - started
    print(f"[time] {elapsed * 1000:.0f} мс" if elapsed < 1 else f"[time] {elapsed:.2f} с")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
