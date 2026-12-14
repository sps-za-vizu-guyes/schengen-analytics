import pandas as pd
import pytest
from openpyxl import load_workbook

from eval import labeling

RULES = "Кейс — рассказ о своей подаче.\nВопрос — не кейс."


def _messages(count=80):
    return pd.DataFrame({
        "source": "telegram",
        "chat": "chat",
        "msg_id": range(1, count + 1),
        "date": pd.Timestamp("2026-03-01") + pd.to_timedelta(range(count), unit="D"),
        "reply_to": [None, 1.0] + [None] * (count - 2),
        "is_case_candidate": [number % 4 == 0 for number in range(1, count + 1)],
        "text": [f"=текст {number}" for number in range(1, count + 1)],
    })


def _sample(messages):
    everything = pd.Series(True, index=messages.index)
    layers = {"случайные": (everything, 10), "предфильтр": (messages.is_case_candidate, 6)}
    return labeling.draw_sample(messages, layers, seed=1, prefix="t-")


def _fill(path, answers):
    book = load_workbook(path)
    sheet = book[labeling.SHEET]
    for row in sheet.iter_rows(min_row=2):
        row[4].value = answers.get(row[0].value)
    book.save(path)


def test_sample_keeps_layers_apart_and_is_repeatable():
    messages = _messages()
    sample = _sample(messages)

    assert sample.layer.value_counts().to_dict() == {"случайные": 10, "предфильтр": 6}
    assert sample.msg_id.is_unique and sample.item_id.is_unique
    assert sample[sample.layer == "предфильтр"].is_case_candidate.all()
    assert sample.item_id.tolist() == _sample(messages).item_id.tolist()
    assert sample.msg_id.tolist() == _sample(messages).msg_id.tolist()


def test_sample_takes_what_is_available_and_adds_reply_context():
    messages = _messages(count=8)
    replies = messages.reply_to.notna()
    sample = labeling.draw_sample(messages, {"ответы": (replies, 5)}, seed=0, prefix="t-")

    assert len(sample) == 1
    assert sample.context.iloc[0] == "=текст 1"


def test_assign_gives_each_item_two_different_people_and_equal_load():
    items = pd.Series([f"t-{number:03d}" for number in range(1, 13)])
    assignment = labeling.assign(items, ["a", "b", "c"], per_item=2, seed=0)

    assert assignment.groupby("item_id").annotator.nunique().eq(2).all()
    assert assignment.annotator.value_counts().to_dict() == {"a": 8, "b": 8, "c": 8}
    with pytest.raises(ValueError):
        labeling.assign(items, ["a"], per_item=2, seed=0)


def test_export_hides_origin_and_refuses_to_overwrite(tmp_path):
    sample = _sample(_messages())
    assignment = labeling.assign(sample.item_id, ["a", "b"], per_item=2, seed=0)
    paths = labeling.export(sample, assignment, tmp_path / "r1", RULES)

    sheet = load_workbook(paths[0])[labeling.SHEET]
    header = [cell.value for cell in sheet[1]]
    assert header == ["№", "дата", "ответ на сообщение", "текст", "кейс", "комментарий"]
    assert sheet.max_row == len(sample) + 1
    assert sheet["D2"].data_type == "s" and sheet["D2"].value.startswith("=текст")
    key = pd.read_csv(tmp_path / "r1" / "key.csv")
    assert "text" not in key.columns and set(key.item_id) == set(sample.item_id)
    with pytest.raises(FileExistsError):
        labeling.export(sample, assignment, tmp_path / "r1", RULES)


def test_labels_roundtrip_and_summary(tmp_path):
    sample = _sample(_messages())
    assignment = labeling.assign(sample.item_id, ["a", "b"], per_item=2, seed=0)
    path_a, path_b = labeling.export(sample, assignment, tmp_path / "r1", RULES)
    flagged = sample.set_index("item_id").is_case_candidate
    truth = {item_id: "да" if is_flagged else "нет" for item_id, is_flagged in flagged.items()}
    disputed, skipped = sample.item_id.iloc[0], sample.item_id.iloc[1]
    _fill(path_a, truth)
    _fill(path_b, truth | {disputed: "не уверен", skipped: None})
    # Файл вернулся под другим именем: разметчик берётся из листа «Правила».
    path_b.rename(tmp_path / "r1" / "от Маши.xlsx")

    labels = labeling.read_labels(tmp_path / "r1")
    key = pd.read_csv(tmp_path / "r1" / "key.csv")
    table = labeling.summary(key, labels)
    agreed = labeling.agreement(labels)

    assert labeling.progress(assignment, labels).to_dict("index") == {
        "a": {"выдано": 16, "размечено": 16},
        "b": {"выдано": 16, "размечено": 15},
    }
    assert table["строк"].sum() == 16 and table["спорно"].sum() == 1
    assert table["кейс"].sum() + table["не кейс"].sum() == 15
    assert table.loc[("предфильтр", "да"), "строк"] == 6
    counted = table[table["кейс"] + table["не кейс"] > 0]
    assert set(counted["доля кейсов"]) <= {0.0, 1.0}
    assert agreed["сообщений с двумя голосами"] == 15
    assert agreed["совпало"] == pytest.approx(14 / 15)


def test_unknown_label_is_reported(tmp_path):
    sample = _sample(_messages())
    assignment = labeling.assign(sample.item_id, ["a"], per_item=1, seed=0)
    (path,) = labeling.export(sample, assignment, tmp_path / "r1", RULES)
    _fill(path, {sample.item_id.iloc[0]: "наверное"})

    with pytest.raises(ValueError, match="наверное"):
        labeling.read_labels(tmp_path / "r1")


def test_no_files_gives_empty_labels(tmp_path):
    labels = labeling.read_labels(tmp_path)

    assert labels.empty
    assert labeling.agreement(labels)["сообщений с двумя голосами"] == 0


def _votes(**by_annotator):
    """{"человек": ["да", "нет"]} -> строки разметки по сообщениям m1, m2, ..."""
    return pd.DataFrame([
        {"item_id": f"m{number}", "annotator": annotator, "label": label}
        for annotator, given in by_annotator.items()
        for number, label in enumerate(given, start=1)
    ])


def test_model_labels_are_read_from_named_columns(tmp_path):
    path = tmp_path / "models.xlsx"
    pd.DataFrame({
        "№": ["t-001", "t-002"],
        "текст": ["подался 3 мая, одобрили", "кто подавался в Казани?"],
        "кейс_alpha": ["да", " Нет "],
        "кейс_beta": ["да", "не уверен"],
        "комментарий_alpha": [None, "это вопрос"],
    }).to_excel(path, index=False)

    labels = labeling.read_model_labels(path)

    assert labels.to_dict("records") == [
        {"item_id": "t-001", "annotator": "alpha", "label": "да", "comment": ""},
        {"item_id": "t-002", "annotator": "alpha", "label": "нет", "comment": "это вопрос"},
        {"item_id": "t-001", "annotator": "beta", "label": "да", "comment": ""},
        {"item_id": "t-002", "annotator": "beta", "label": "не уверен", "comment": ""},
    ]


def test_model_file_without_label_columns_is_reported(tmp_path):
    path = tmp_path / "models.xlsx"
    pd.DataFrame({"№": ["t-001"], "кейс": ["да"]}).to_excel(path, index=False)

    with pytest.raises(ValueError, match="кейс_"):
        labeling.read_model_labels(path)


def test_majority_needs_more_than_half_of_votes():
    votes = _votes(a=["да", "да", "да", "нет"], b=["да", "нет", "нет", "нет"], c=["да", "да", "не уверен", "нет"])

    result = labeling.majority(votes).set_index("item_id")["label"].to_dict()

    assert result == {"m1": "да", "m2": "да", "m3": "не уверен", "m4": "нет"}
    assert set(labeling.majority(votes).annotator) == {labeling.MAJORITY}


def test_compare_counts_agreement_and_quality_of_yes():
    votes = _votes(
        человек=["да", "да", "да", "нет", "нет", "не уверен"],
        модель=["да", "да", "нет", "да", "нет", "не уверен"],
    )

    row = labeling.compare(votes, "человек").loc["модель"]

    assert row["строк"] == 6 and row["не уверен"] == 1
    assert row["совпало"] == pytest.approx(4 / 6)
    assert row["точность «да»"] == pytest.approx(2 / 3)
    assert row["полнота «да»"] == pytest.approx(2 / 3)
    assert row["F1 «да»"] == pytest.approx(2 / 3)
    assert 0 < row["каппа"] < 1
