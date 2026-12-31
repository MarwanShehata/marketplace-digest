"""Запрос к LLM. Модель только формулирует: цифры и выводы приходят готовыми."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path

from .insights import Item
from .rules import SkuFacts
from .summary import parse_reply, payload, validate

PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "summary_prompt.md"


def load_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def request_body(prompt: str, data: dict, strict: bool = False) -> dict:
    """Тело запроса. Вынесено отдельно, чтобы считать токены в тестах и замерах."""
    user = "Данные для сводки (JSON):\n" + json.dumps(data, ensure_ascii=False, indent=1)
    if strict:
        user += ("\n\nВАЖНО: в прошлом ответе были числа или артикулы, которых нет в данных. "
                 "Бери только числа из JSON, ничего не считай.")
    return {
        "model": os.environ.get("LLM_MODEL", "gpt-4o-mini"),
        "temperature": 0.2,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": user},
        ],
    }


def call_model(prompt: str, data: dict, *, strict: bool = False, timeout: int = 60) -> str:
    base_url = os.environ.get("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    api_key = os.environ.get("LLM_API_KEY", "")
    if not api_key:
        raise RuntimeError("LLM_API_KEY не задан")

    body = request_body(prompt, data, strict=strict)
    request = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        answer = json.loads(response.read().decode("utf-8"))
    return parse_reply(answer["choices"][0]["message"]["content"])


def make_summary(facts: list[SkuFacts], items: list[Item], dates: list[str],
                 log=print) -> tuple[str, str]:
    """(текст, источник). Источник: 'llm' или 'template'.

    Модель получает готовые цифры, её текст проверяется. Не прошёл проверку -
    один повтор со строгой инструкцией. Не прошёл снова - уходит шаблон,
    чтобы сводка дошла до менеджера в любом случае.
    """
    from .summary import template_summary

    data = payload(facts, items, dates)
    healthy = data["healthy"]

    if os.environ.get("LLM_API_KEY"):
        for attempt in (1, 2):
            try:
                text = call_model(load_prompt(), data, strict=(attempt == 2))
            except (urllib.error.URLError, urllib.error.HTTPError, KeyError, RuntimeError) as error:
                log(f"[llm] попытка {attempt} не удалась: {error}")
                break
            problems = validate(text, data)
            if not problems:
                log(f"[llm] попытка {attempt}: текст прошёл проверку")
                return text, "llm"
            log(f"[llm] попытка {attempt}: отклонено - " + "; ".join(problems[:5]))
        log("[llm] отправляю шаблон, чтобы сводка не ждала модель")
    else:
        log("[llm] ключа нет, собираю сводку шаблоном")

    return template_summary(facts, items, dates, healthy), "template"
