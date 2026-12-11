"""Разметка «кейс или нет»: отбор сообщений, файлы для разметчиков и подсчёт по возвращённым файлам.

Разметчик видит номер строки, дату, текст и сообщение, на которое это ответ.
Откуда строка и сработал ли на ней предфильтр, записано в key.csv и подставляется обратно по номеру.
Все файлы с текстами лежат в data/interim/ и в git не попадают.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

LABELS = ("да", "нет", "не уверен")
KEY_COLUMNS = ["item_id", "layer", "source", "chat", "msg_id", "date", "is_case_candidate"]
SHEET, RULES_SHEET = "Разметка", "Правила"
# Столбцы файла разметчика: имя в таблице отбора -> заголовок и ширина.
COLUMNS = {
    "item_id": ("№", 9),
    "date": ("дата", 12),
    "context": ("ответ на сообщение", 45),
    "text": ("текст", 90),
    "label": ("кейс", 12),
    "comment": ("комментарий", 30),
}
CONTEXT_CHARS = 600


def load_messages(db: Path) -> pd.DataFrame:
    """Сообщения общей базы с отметкой предфильтра «похоже на кейс»."""
    query = "SELECT source, chat, msg_id, date, reply_to, is_case_candidate, text FROM messages"
    with closing(sqlite3.connect(db)) as con:
        frame = pd.read_sql(query, con)
    frame["date"] = pd.to_datetime(frame["date"])
    frame["is_case_candidate"] = frame["is_case_candidate"].astype(bool)
    return frame


def draw_sample(
    messages: pd.DataFrame, layers: dict[str, tuple[pd.Series, int]], seed: int, prefix: str
) -> pd.DataFrame:
    """Случайный отбор по слоям: имя слоя -> (условие, сколько взять).

    Слои берутся по порядку, сообщение из более раннего слоя в следующий не попадает.
    Строки перемешиваются и получают номера, по которым разметка потом соединяется с ключом.
    """
    taken = pd.Series(False, index=messages.index)
    parts = []
    for number, (name, (mask, count)) in enumerate(layers.items()):
        available = messages[mask & ~taken]
        picked = available.sample(min(count, len(available)), random_state=seed + number)
        taken[picked.index] = True
        parts.append(picked.assign(layer=name))
    sample = pd.concat(parts).sample(frac=1, random_state=seed)
    sample.insert(0, "item_id", [f"{prefix}{number:03d}" for number in range(1, len(sample) + 1)])
    parents = messages[["source", "chat", "msg_id", "text"]].rename(columns={"msg_id": "reply_to", "text": "context"})
    sample = sample.merge(parents, on=["source", "chat", "reply_to"], how="left")
    sample["context"] = sample["context"].str.slice(0, CONTEXT_CHARS)
    return sample


def assign(item_ids: pd.Series, annotators: list[str], per_item: int, seed: int) -> pd.DataFrame:
    """Раздаёт каждую строку per_item разным разметчикам по кругу, чтобы нагрузка вышла равной."""
    if not 1 <= per_item <= len(annotators):
        raise ValueError(f"на строку нужно от 1 до {len(annotators)} разметчиков, задано {per_item}")
    order = item_ids.sample(frac=1, random_state=seed)
    rows = [
        (item_id, annotators[(position + shift) % len(annotators)])
        for position, item_id in enumerate(order)
        for shift in range(per_item)
    ]
    return pd.DataFrame(rows, columns=["item_id", "annotator"])


def export(sample: pd.DataFrame, assignment: pd.DataFrame, folder: Path, rules: str) -> list[Path]:
    """Пишет key.csv, assignment.csv и по файлу xlsx на разметчика.

    Папка должна быть новой: готовую выгрузку функция не перезаписывает.
    """
    folder.mkdir(parents=True, exist_ok=False)
    sample[KEY_COLUMNS].to_csv(folder / "key.csv", index=False)
    assignment.to_csv(folder / "assignment.csv", index=False)
    paths = []
    for number, (annotator, items) in enumerate(assignment.groupby("annotator")):
        rows = sample[sample["item_id"].isin(items["item_id"])].sample(frac=1, random_state=number)
        path = folder / f"{annotator}.xlsx"
        _write_workbook(path, annotator, rows, rules)
        paths.append(path)
    return paths


def _write_workbook(path: Path, annotator: str, rows: pd.DataFrame, rules: str) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = SHEET
    sheet.append([title for title, _ in COLUMNS.values()])
    for row in rows.itertuples(index=False):
        context = None if pd.isna(row.context) else row.context
        values = [row.item_id, f"{row.date:%d.%m.%Y}", context, row.text, None, None]
        sheet.append([_plain(value) for value in values])
    for cells in sheet.iter_rows(min_row=2):
        for cell in cells:
            # Текст, который начинается с «=», Excel иначе примет за формулу.
            cell.data_type = "s" if cell.value is not None else cell.data_type
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for letter, (_, width) in zip("ABCDEF", COLUMNS.values()):
        sheet.column_dimensions[letter].width = width
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    sheet.freeze_panes = "A2"
    choice = DataValidation(type="list", formula1=f'"{",".join(LABELS)}"', allow_blank=True)
    sheet.add_data_validation(choice)
    choice.add(f"E2:E{sheet.max_row}")

    info = book.create_sheet(RULES_SHEET)
    info.append(["Разметчик", annotator])
    for line in rules.strip().splitlines():
        info.append([line])
    info.column_dimensions["A"].width = 120
    book.save(path)


def _plain(value: str | None) -> str | None:
    return ILLEGAL_CHARACTERS_RE.sub("", value) if isinstance(value, str) else value


def read_labels(folder: Path) -> pd.DataFrame:
    """Заполненные файлы из папки -> строки (item_id, annotator, label). Пустые ячейки пропускаются.

    Разметчик берётся из листа «Правила», поэтому переименованный файл читается верно.
    """
    frames = []
    for path in sorted(folder.glob("*.xlsx")):
        if path.name.startswith("~$"):  # временный файл открытой книги Excel
            continue
        annotator = pd.read_excel(path, sheet_name=RULES_SHEET, header=None).iat[0, 1]
        rows = pd.read_excel(path, sheet_name=SHEET, dtype=str)
        label = rows[COLUMNS["label"][0]].str.strip().str.lower()
        frames.append(pd.DataFrame({"item_id": rows[COLUMNS["item_id"][0]], "annotator": annotator, "label": label}))
    if not frames:
        return pd.DataFrame(columns=["item_id", "annotator", "label"])
    labels = pd.concat(frames, ignore_index=True).dropna(subset="label")
    unknown = sorted(set(labels["label"]) - set(LABELS))
    if unknown:
        raise ValueError(f"в столбце «кейс» есть значения вне списка {LABELS}: {unknown}")
    return labels.drop_duplicates(["item_id", "annotator"], keep="last")


def progress(assignment: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """Сколько строк выдано каждому разметчику и сколько из них уже размечено."""
    done = assignment.merge(labels, on=["item_id", "annotator"], how="left")
    table = done.groupby("annotator")["label"].agg(выдано="size", размечено="count")
    return table.rename_axis("разметчик")


def verdicts(labels: pd.DataFrame) -> pd.DataFrame:
    """Строка на сообщение: голоса и итог.

    Итог «да» или «нет» — все голоса одинаковы. «спорно» — голоса разошлись или кто-то не уверен.
    """
    votes = labels.sort_values("annotator").groupby("item_id")["label"].agg(list).rename("votes")
    verdict = votes.map(lambda given: given[0] if len(set(given)) == 1 and given[0] != "не уверен" else "спорно")
    return pd.DataFrame({"votes": votes, "verdict": verdict}).reset_index()


def summary(key: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """Слой × сработал ли предфильтр: сколько кейсов, не кейсов, спорных и неразмеченных.

    Доля кейсов считается среди строк с итогом «да» или «нет».
    Строки с отметкой предфильтра показывают его точность,
    строки случайных слоёв без отметки — сколько кейсов он пропускает.
    """
    table = key.merge(verdicts(labels), on="item_id", how="left")
    table["verdict"] = table["verdict"].fillna("не размечено")
    flag = table["is_case_candidate"].map({True: "да", False: "нет"})
    counts = pd.crosstab([table["layer"], flag], table["verdict"])
    counts = counts.reindex(columns=["да", "нет", "спорно", "не размечено"], fill_value=0)
    counts.insert(0, "строк", counts.sum(axis=1))
    counts["доля кейсов"] = counts["да"] / (counts["да"] + counts["нет"])
    counts = counts.rename(columns={"да": "кейс", "нет": "не кейс"})
    return counts.rename_axis(index=["слой", "предфильтр сработал"], columns=None)


def agreement(labels: pd.DataFrame) -> dict[str, float]:
    """Согласие разметчиков на сообщениях с двумя голосами: доля совпадений и каппа Коэна.

    Если разметчиков больше двух, пары разных людей считаются вместе.
    """
    from sklearn.metrics import cohen_kappa_score

    pairs = labels.sort_values("annotator").groupby("item_id")["label"].agg(list)
    pairs = pairs[pairs.map(len) == 2]
    if pairs.empty:
        return {"сообщений с двумя голосами": 0, "совпало": float("nan"), "каппа": float("nan")}
    first, second = pairs.str[0], pairs.str[1]
    return {
        "сообщений с двумя голосами": len(pairs),
        "совпало": float((first == second).mean()),
        "каппа": float(cohen_kappa_score(first, second, labels=list(LABELS))),
    }
