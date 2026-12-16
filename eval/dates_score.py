"""Прогон извлечения дат на размеченных строках и сравнение с разметкой.

По умолчанию берёт часть «настройка». Закрытые строки (--part test) прогоняем один раз готовым промптом
и по их ошибкам промпт не правим (решение 28).
Сырые ответы модели сохраняются в runs/, поэтому готовые строки повторно не запускаются.
Запуск: python -m eval.dates_score --model qwen4-35b-a3b-noreason
"""

import argparse
import json
import time
from datetime import date
from pathlib import Path

import openai
import pandas as pd
from pydantic import ValidationError
from rich import box
from rich.console import Console
from rich.table import Table

from etl import llm
from etl.extract import dates
from eval.dates_gold import FOLDER

MODEL = "qwen4-35b-a3b-noreason"
DATE_FIELDS = ["submit", "ready", "delivered"]

# Модель различает события подробнее, чем разметка. Здесь — как они называются в разметке.
EVENT_LABELS = {
    "готов к выдаче": "СМС, готов к выдаче",
    "статус визового центра": "статус",
    "корзинка или EES": "статус",
    "вклеена или решение": "вклеена",
    "отказ": "другое",
}

# Разделы лидерборда: подпись в таблице и колонка, откуда берём число.
LEADERBOARD_ROWS = {
    "Прогон": {"модель": "модель", "версия промпта": "версия", "сообщений": "сообщений"},
    "Итог": {"обе даты верны": "обе даты", "неверных дат": "неверных дат", "отчёт или нет": "отчёт или нет"},
    "Дата подачи": {"верно": "submit верно", "precision": "submit precision", "recall": "submit recall",
                    "F1": "submit F1"},
    "Дата готовности паспорта": {"верно": "ready верно", "precision": "ready precision", "recall": "ready recall",
                                 "F1": "ready F1"},
}


def load_gold(folder: Path, part: str = "tune") -> dict[str, dict]:
    """Последний файл разметки, одна часть. Строки «не уверен» не считаем: правильного ответа у них нет."""
    path = sorted((folder / "done").glob("*.json"))[-1]
    rows = json.loads(path.read_text(encoding="utf-8"))
    return {row["item_id"]: row for row in rows
            if row["item_id"].startswith(f"{part}-") and row["label"] != "не уверен"}


def run(items: list[dict], model: str, path: Path) -> dict[str, dict]:
    """Прогоняет сообщения через модель. После каждого сохраняет файл, чтобы лимит не обнулил работу."""
    done = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    client = llm.get_client()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix(".txt").write_text(dates.PROMPT, encoding="utf-8")

    for item in items:
        if item["id"] in done:
            continue

        start = time.perf_counter()
        try:
            answer = dates.ask_model(client, model, item["text"], date.fromisoformat(item["date"]), item["chat"], item["id"])
        except openai.RateLimitError:
            print(f"Лимит запросов, остановились на {item['id']}. Запустите позже, готовые строки сохранены.")
            break
        except openai.APIConnectionError:
            print(f"Нет связи с сервисом, остановились на {item['id']}. Проверьте сеть и VPN, готовые строки сохранены.")
            break
        except ValidationError as e:
            print(f"{item['id']}: ответ не по схеме, пропускаю ({e.error_count()} ошибок)")
            continue

        done[item["id"]] = answer.model_dump()
        path.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
        time.sleep(max(0, llm.PAUSE - (time.perf_counter() - start)))

    return done


def check(answers: dict[str, dict], items: dict[str, dict]) -> dict[str, dict]:
    cases = {}

    for item_id, raw in answers.items():
        item = items[item_id]
        answer = dates.Answer.model_validate(raw)
        case = dates.check_answer(answer, item["text"], date.fromisoformat(item["date"]), item["chat"])
        cases[item_id] = case.model_dump(mode="json")

    return cases


def verdict(expected: str | None, got: str | None) -> str:
    if expected == got:
        return "верно" if expected else "верно пусто"
    if not got:
        return "пропуск"
    if not expected:
        return "лишняя"
    return "не та"


def compare(gold: dict[str, dict], cases: dict[str, dict]) -> pd.DataFrame:
    """По строке на каждое поле каждого сообщения."""
    rows = []

    for item_id, case in cases.items():
        expected = gold[item_id]
        is_report = "да" if case["is_report"] else "нет"
        rows.append({"item_id": item_id, "field": "is_report", "expected": expected["label"], "got": is_report,
                     "verdict": "верно" if expected["label"] == is_report else "не та"})

        for field in DATE_FIELDS:
            rows.append({"item_id": item_id, "field": field, "expected": expected.get(field), "got": case[field],
                         "verdict": verdict(expected.get(field), case[field]), "rejected": "; ".join(case["rejected"])})

        event = EVENT_LABELS.get(case["event"], case["event"])
        for field, got in [("city", case["city"]), ("event", event)]:
            want = expected.get(field) or None
            rows.append({"item_id": item_id, "field": field, "expected": want, "got": got,
                         "verdict": verdict(want, got)})

    return pd.DataFrame(rows)


def metrics(result: pd.DataFrame, field: str) -> dict[str, float]:
    """Precision, recall и F1 по одному полю. «Верно пусто» в них не входит."""
    counts = result[result.field == field].verdict.value_counts()
    correct = counts.get("верно", 0)
    wrong = counts.get("не та", 0)

    given = correct + wrong + counts.get("лишняя", 0)      # сколько дат выдали
    expected = correct + wrong + counts.get("пропуск", 0)  # сколько дат в разметке

    precision = correct / given if given else 0.0
    recall = correct / expected if expected else 0.0
    f1 = 2 * precision * recall / (precision + recall) if correct else 0.0

    return {"precision": round(precision, 2), "recall": round(recall, 2), "F1": round(f1, 2)}


def share(result: pd.DataFrame, field: str) -> str:
    """Сколько верных из тех строк, где в разметке есть ответ."""
    filled = result[(result.field == field) & result.expected.notna()]
    return f"{(filled.verdict == 'верно').sum()}/{len(filled)}"


def leaderboard(gold: dict[str, dict], items: dict[str, dict], folder: Path) -> pd.DataFrame:
    """По строке на каждый сохранённый прогон, лучшие сверху."""
    rows = []

    for path in folder.glob("*.json"):
        model, prompt, version = path.stem.rsplit("_", 2)
        cases = check(json.loads(path.read_text(encoding="utf-8")), items)
        result = compare(gold, cases)

        both, both_correct = 0, 0
        for item_id, case in cases.items():
            expected = gold[item_id]
            if not (expected.get("submit") and expected.get("ready")):
                continue
            both += 1
            if case["submit"] == expected["submit"] and case["ready"] == expected["ready"]:
                both_correct += 1

        wrong = result.field.isin(DATE_FIELDS) & result.verdict.isin(["не та", "лишняя"])
        row = {
            "промпт": prompt, "версия": version, "модель": model, "сообщений": len(cases),
            "обе даты": f"{both_correct}/{both}", "неверных дат": wrong.sum(),
            "отчёт или нет": share(result, "is_report"),
            "доля": both_correct / both if both else 0,
        }
        for field in ["submit", "ready"]:
            row[f"{field} верно"] = share(result, field)
            for name, value in metrics(result, field).items():
                row[f"{field} {name}"] = value

        rows.append(row)

    return pd.DataFrame(rows).sort_values(["доля", "неверных дат"], ascending=[False, True])


def show_leaderboard(table: pd.DataFrame) -> None:
    view = Table(title="Лидерборд, лучший промпт слева", box=box.ROUNDED)
    view.add_column("", no_wrap=True)
    for prompt in table["промпт"]:
        view.add_column(prompt, justify="right", overflow="fold")  # длинные имена моделей переносим, а не режем

    for title, lines in LEADERBOARD_ROWS.items():
        view.add_section()
        view.add_row(f"[bold]{title}[/bold]")
        for label, column in lines.items():
            values = [f"{v:.2f}" if isinstance(v, float) else str(v) for v in table[column]]
            view.add_row(f"  {label}", *values)

    Console().print(view)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--part", choices=["tune", "test"], default="tune")
    args = parser.parse_args()
    model = args.model

    gold = load_gold(FOLDER, args.part)
    runs = FOLDER / "runs" if args.part == "tune" else FOLDER / "runs" / args.part
    items = json.loads((FOLDER / "artifact/items.json").read_text(encoding="utf-8"))
    items = {item["id"]: item for item in items if item["id"] in gold}

    name = f"{model}_{dates.PROMPT_NAME}_{dates.PROMPT_VERSION}"
    answers = run(list(items.values()), model, runs / f"{name}.json")
    if not answers:
        return

    cases = check(answers, items)

    result = compare(gold, cases)
    print(f"\n{model}, промпт {dates.PROMPT_NAME} ({dates.PROMPT_VERSION}), строк {len(cases)} из {len(items)}\n")
    print(result.groupby(["field", "verdict"]).size().unstack(fill_value=0).to_string())

    scores = pd.DataFrame({field: metrics(result, field) for field in DATE_FIELDS}).T
    print("\nМетрики по датам:\n" + scores.to_string())

    mistakes = result[~result.verdict.isin(["верно", "верно пусто"])]
    print("\nРасхождения:\n" + mistakes.fillna("").to_string(index=False))

    print()
    show_leaderboard(leaderboard(gold, items, runs))


if __name__ == "__main__":
    main()
