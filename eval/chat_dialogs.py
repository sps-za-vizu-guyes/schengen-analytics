"""Помнит ли чат разговор: прогон коротких диалогов и сравнение полей после каждой реплики.

Диалоги в chat_dialogs.json придуманы. В следующую реплику идёт то, что чат понял сам, а не правильный ответ,
поэтому ошибка тянется дальше, как у живого человека.
Запуск: python -m eval.chat_dialogs
"""

import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from openai import OpenAI

from api.question import ASIDE, Known, add_known, get_memory, parse_question
from etl import llm
from etl.slots import cities

DIALOGS = Path(__file__).with_name("chat_dialogs.json")
WORKERS = 5


def clean(known: Known) -> dict:
    """Поля без пустых, город в каноническом написании. У посторонней реплики важна только тема,
    у справки — ещё страна."""
    if known.topic in ASIDE:
        return {"topic": known.topic}
    if known.topic in ("города", "о чате"):
        return known.model_dump(include={"topic", "country"}, exclude_none=True)
    fields = known.model_dump(exclude_none=True)
    if "city" in fields:
        fields["city"] = cities.normalize(fields["city"]) or fields["city"]
    return fields


def play(client: OpenAI, dialog: dict) -> list[dict]:
    known, turns = None, []
    for text, expected in dialog["turns"]:
        start = time.perf_counter()
        found = add_known(parse_question(client, text, known), known)
        turns.append({"dialog": dialog["name"], "text": text, "expected": expected, "found": clean(found)})
        known = get_memory(found, known) or known  # так же поступает интерфейс
        llm.wait(start)
    return turns


def main() -> None:
    dialogs = json.loads(DIALOGS.read_text(encoding="utf-8"))
    client = llm.get_client()
    workers = 1 if llm.get_provider()[1].pause else WORKERS  # при лимите запросов идём по одному
    with ThreadPoolExecutor(workers) as pool:
        played = list(pool.map(lambda dialog: play(client, dialog), dialogs))

    def right(turns: list[dict]) -> int:
        return sum(turn["found"] == turn["expected"] for turn in turns)

    first = [turns[0] for turns in played]
    later = [turn for turns in played for turn in turns[1:]]
    print(f"Первая реплика понята верно: {right(first)} из {len(first)}")
    print(f"Продолжения: {right(later)} из {len(later)}")
    print(f"Диалоги без ошибок: {sum(right(turns) == len(turns) for turns in played)} из {len(played)}")
    for turn in first + later:
        if turn["found"] != turn["expected"]:
            print(f"\n{turn['dialog']}: «{turn['text']}»\n  ждали  {turn['expected']}\n  поняли {turn['found']}")


if __name__ == "__main__":
    main()
