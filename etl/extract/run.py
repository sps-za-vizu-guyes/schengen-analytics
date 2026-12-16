"""Прогон извлечения по сообщениям чатов: отчёты складываются в таблицу cases.

Каждый ответ сохраняется сразу. Если закончился лимит запросов, запустите ту же команду позже:
готовые сообщения повторно не отправляются.
Запуск: python -m etl.extract.run --days 60
"""

import argparse
import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import openai
from openai import OpenAI
from pydantic import ValidationError

from etl import db, llm
from etl.extract import dates

MODEL = "qwen4-35b-a3b-noreason"
DB = Path("data/interim/messages.sqlite")
CASES_SQL = db.SCHEMA_DIR / "cases.sql"

CHATS = {"spain_visa_chat": "Испания", "france_visa_chat": "Франция", "italy_travelask_chat": "Италия"}

# Боты чатов раз в день цитируют чужие отчёты, те же случаи посчитались бы дважды.
DIGEST = re.compile(r"Итоги (?:дня|недели|месяца)")

INSERT = """
    INSERT INTO cases (
        source, chat, msg_id, model, prompt_version, is_report, country, city,
        submit, ready, event, delivered, refused, rejected, answer
    ) VALUES (
        :source, :chat, :msg_id, :model, :prompt_version, :is_report, :country, :city,
        :submit, :ready, :event, :delivered, :refused, :rejected, :answer
    )
"""


def load_messages(conn: sqlite3.Connection, days: int) -> list[sqlite3.Row]:
    """Похожие на отчёт сообщения за последние days дней, без сводок ботов и повторов текста."""
    marks = ", ".join("?" * len(CHATS))
    where = f"source = 'telegram' AND chat IN ({marks}) AND is_case_candidate = 1"

    # Считаем от последнего сообщения, а не от сегодня: чаты выгружаем вручную.
    last = conn.execute(f"SELECT max(date) FROM messages WHERE {where}", [*CHATS]).fetchone()[0]
    if last is None:
        return []
    since = datetime.fromisoformat(last).date() - timedelta(days=days)

    rows = conn.execute(
        f"SELECT source, chat, msg_id, date, text FROM messages WHERE {where} AND date >= ? ORDER BY date",
        [*CHATS, since.isoformat()],
    )

    messages, seen = [], set()
    for row in rows:
        if row["text"] in seen or DIGEST.search(row["text"]):
            continue
        seen.add(row["text"])
        messages.append(row)

    return messages


def load_done(conn: sqlite3.Connection, model: str) -> set[tuple[str, int]]:
    rows = conn.execute("SELECT chat, msg_id FROM cases WHERE model = ? AND prompt_version = ?",
                        [model, dates.PROMPT_VERSION])
    return {(row["chat"], row["msg_id"]) for row in rows}


def save(conn: sqlite3.Connection, row: sqlite3.Row, model: str, answer: dates.Answer, case: dates.Case) -> None:
    params = case.model_dump(mode="json")
    params["rejected"] = json.dumps(case.rejected, ensure_ascii=False)
    params["answer"] = answer.model_dump_json()
    params |= {"source": row["source"], "chat": row["chat"], "msg_id": row["msg_id"],
               "model": model, "prompt_version": dates.PROMPT_VERSION}

    with conn:
        conn.execute(INSERT, params)


def run(conn: sqlite3.Connection, client: OpenAI, model: str, messages: list[sqlite3.Row]) -> None:
    for number, row in enumerate(messages, start=1):
        start = time.perf_counter()
        item_id = f"{row['chat']}/{row['msg_id']}"
        posted, country = date.fromisoformat(row["date"][:10]), CHATS[row["chat"]]

        try:
            answer = dates.ask_model(client, model, row["text"], posted, country, item_id)
        except openai.RateLimitError:
            print("Лимит запросов. Запустите ту же команду позже, готовое сохранено.")
            break
        except openai.APIConnectionError:
            print("Нет связи с сервисом. Проверьте сеть и VPN, готовое сохранено.")
            break
        except ValidationError as e:
            print(f"{item_id}: ответ не по схеме, пропускаю ({e.error_count()} ошибок)")
            continue

        save(conn, row, model, answer, dates.check_answer(answer, row["text"], posted, country))
        if number % 10 == 0 or number == len(messages):
            print(f"{number} из {len(messages)}")
        time.sleep(max(0, llm.PAUSE - (time.perf_counter() - start)))


def show_summary(conn: sqlite3.Connection, model: str) -> None:
    rows = conn.execute("""
        SELECT country, count(*) AS reports, count(submit) AS submits, count(ready) AS readies,
               sum(submit IS NOT NULL AND ready IS NOT NULL) AS both, count(city) AS cities
        FROM cases WHERE model = ? AND prompt_version = ? AND is_report = 1
        GROUP BY country ORDER BY reports DESC
    """, [model, dates.PROMPT_VERSION])

    print("\nОтчёты в таблице cases:")
    for row in rows:
        print(f"  {row['country']}: {row['reports']}, с подачей {row['submits']}, с готовностью {row['readies']}, "
              f"с обеими датами {row['both']}, с городом {row['cities']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--limit", type=int, help="не больше стольких сообщений за запуск")
    parser.add_argument("--db", type=Path, default=DB)
    args = parser.parse_args()

    conn = db.connect(args.db)
    conn.row_factory = sqlite3.Row
    conn.executescript(CASES_SQL.read_text(encoding="utf-8"))

    messages = load_messages(conn, args.days)
    done = load_done(conn, args.model)
    waiting = [row for row in messages if (row["chat"], row["msg_id"]) not in done]
    print(f"Сообщений {len(messages)}, готово {len(messages) - len(waiting)}, осталось {len(waiting)}")

    if waiting:
        run(conn, llm.get_client(), args.model, waiting[:args.limit])
    show_summary(conn, args.model)


if __name__ == "__main__":
    main()
