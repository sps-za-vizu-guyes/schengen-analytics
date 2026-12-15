"""Эталон дат: отбор 300 сообщений из чатов и страница, на которой человек выписывает поля отчёта.

Решения 27–32 в docs/product/plan.md. Запуск из корня репозитория:

    python -m eval.dates_gold

Всё складывается в data/interim/labeling/dates1/ и в git не попадает: key.csv — откуда строка,
page.html — страница разметки, открывается двойным щелчком, ответы хранит браузер.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from eval import labeling
from notebooks import datalook

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "data/interim/labeling/dates1"
TEMPLATE = Path(__file__).with_name("dates_page.html")
PLACEHOLDER = "/*ITEMS*/[]"

YEAR, CLOSED_FROM = 2026, pd.Timestamp("2026-09-01")
BOTH_DATES, NO_TERM, OTHER = "обе даты", "без срока", "прочие"
GROUPS = (BOTH_DATES, NO_TERM, OTHER)
# Часть -> сколько строк взять из каждой группы, в порядке GROUPS.
PARTS = {"настройка": (33, 33, 34), "закрытая": (66, 67, 67)}
PREFIX = {"настройка": "tune-", "закрытая": "test-"}
SECOND_ANNOTATOR = 100  # строк закрытой части, отмеченных для второго разметчика
SEED = 16

# Боты чатов раз в день цитируют чужие отчёты: те же кейсы попали бы в выборку дважды.
_DIGEST = r"Итоги (?:дня|недели|месяца)"


def candidates(messages: pd.DataFrame) -> pd.DataFrame:
    """Сообщения трёх чатов, похожие на отчёт, с группой: что на них дало правило."""
    pool = messages[messages.chat.isin(datalook.CHAT_COUNTRY) & (messages.date.dt.year == YEAR)]
    pool = pool[~pool.text.str.contains(_DIGEST)].drop_duplicates("text")
    reports = datalook.parse_chat_reports(pool)
    group = pd.Series(OTHER, index=pool.index).where(pool.is_case_candidate)
    group[reports.index] = NO_TERM
    group[reports.index[reports.days.notna()]] = BOTH_DATES
    return pool.assign(group=group)[group.notna()]


def split_evenly(total: int, available: dict[str, int]) -> dict[str, int]:
    """Делит total поровну; чего не хватило у одних, добирает у остальных."""
    if total > sum(available.values()):
        raise ValueError(f"нужно {total} строк, есть только {sum(available.values())}")
    taken = dict.fromkeys(available, 0)
    while total:
        for name in available:
            if total and taken[name] < available[name]:
                taken[name] += 1
                total -= 1
    return taken


def draw(pool: pd.DataFrame, seed: int = SEED) -> pd.DataFrame:
    """Строки обеих частей с номером, частью, группой и размером ячейки, из которой они взяты.

    Ячейка — часть, группа и чат. Её размер нужен, чтобы пересчитать метрику по настоящим долям.
    """
    closed = pool.date >= CLOSED_FROM
    samples = []
    for shift, (part, counts) in enumerate(PARTS.items()):
        rows = pool[closed if part == "закрытая" else ~closed]
        sizes = rows.groupby(["group", "chat"]).size()
        layers = {}
        for group, count in zip(GROUPS, counts):
            for chat, take in split_evenly(count, sizes[group].to_dict()).items():
                layers[f"{group}, {chat}"] = ((rows.group == group) & (rows.chat == chat), take)
        sample = labeling.draw_sample(rows, layers, seed=seed + 100 * shift, prefix=PREFIX[part])
        samples.append(sample.assign(
            part=part, cell_size=[sizes[cell] for cell in zip(sample.group, sample.chat)]
        ))
    result = pd.concat(samples, ignore_index=True)
    # Номера уже случайны, поэтому первые строки закрытой части — случайная её половина.
    result["second"] = result.item_id.isin(result.item_id[result.part == "закрытая"].head(SECOND_ANNOTATOR))
    return result


def page(sample: pd.DataFrame) -> str:
    """Страница разметки одним файлом. Группу строки разметчику не показываем: это подсказка."""
    items = [
        {
            "id": row.item_id,
            "part": row.part,
            "date": f"{row.date:%Y-%m-%d}",
            "chat": datalook.COUNTRY_NAME[datalook.CHAT_COUNTRY[row.chat]],
            "text": row.text,
        }
        for row in sample.itertuples()
    ]
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(PLACEHOLDER) != 1:
        raise ValueError(f"в {TEMPLATE.name} должно быть ровно одно место для сообщений: {PLACEHOLDER}")
    # «</» внутри сообщения закрыло бы тег script раньше времени.
    return template.replace(PLACEHOLDER, json.dumps(items, ensure_ascii=False).replace("</", "<\\/"))


def main() -> None:
    sample = draw(candidates(labeling.load_messages(datalook.DB)))
    html = page(sample)
    FOLDER.mkdir(parents=True, exist_ok=False)  # готовую выборку не перезаписываем
    columns = ["item_id", "part", "group", "cell_size", "second", "source", "chat", "msg_id", "date"]
    sample[columns].to_csv(FOLDER / "key.csv", index=False)
    (FOLDER / "page.html").write_text(html, encoding="utf-8")
    print(sample.groupby(["part", "group", "chat"], sort=False).size().unstack())
    print((FOLDER / "page.html").relative_to(ROOT))


if __name__ == "__main__":
    main()
