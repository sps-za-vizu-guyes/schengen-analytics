import json

import pandas as pd
import pytest

from eval.dates_score import compare, leaderboard, load_gold, metrics, show_leaderboard, verdict


@pytest.mark.parametrize("expected, got, result", [
    ("2026-05-01", "2026-05-01", "верно"),
    (None, None, "верно пусто"),
    ("2026-05-01", None, "пропуск"),
    (None, "2026-05-01", "лишняя"),
    ("2026-05-01", "2026-05-02", "не та"),
])
def test_verdict(expected, got, result):
    assert verdict(expected, got) == result


def test_load_gold_takes_last_file_without_closed_rows(tmp_path):
    (tmp_path / "done").mkdir()
    old = [{"item_id": "tune-001", "label": "нет"}]
    new = [{"item_id": "tune-001", "label": "да"}, {"item_id": "test-001", "label": "да"}]
    (tmp_path / "done/a_2026-12-16.json").write_text(json.dumps(old), encoding="utf-8")
    (tmp_path / "done/a_2026-12-16_v2.json").write_text(json.dumps(new), encoding="utf-8")

    assert load_gold(tmp_path) == {"tune-001": {"item_id": "tune-001", "label": "да"}}


def test_load_gold_takes_closed_rows_without_unsure(tmp_path):
    (tmp_path / "done").mkdir()
    rows = [{"item_id": "tune-001", "label": "да"}, {"item_id": "test-001", "label": "да"},
            {"item_id": "test-002", "label": "не уверен"}]
    (tmp_path / "done/a.json").write_text(json.dumps(rows), encoding="utf-8")

    assert set(load_gold(tmp_path, "test")) == {"test-001"}


def test_compare_not_a_report_is_all_empty():
    gold = {"tune-001": {"item_id": "tune-001", "label": "нет", "comment": ""}}
    case = {"is_report": False, "submit": None, "ready": None, "delivered": None, "city": None, "event": None,
            "rejected": []}
    result = compare(gold, {"tune-001": case})

    assert set(result.verdict) == {"верно", "верно пусто"}


def test_leaderboard_puts_best_prompt_first(tmp_path, capsys):
    gold = {
        "tune-001": {"label": "да", "submit": "2026-05-01", "ready": "2026-05-20"},
        "tune-002": {"label": "да", "submit": "2026-05-01", "ready": None},  # ещё ждёт, в «обе даты» не входит
    }
    text = "Подал 1.05, вклеили 18.05, смс 20.05"
    items = {item_id: {"text": text, "date": "2026-05-21", "chat": "Испания"} for item_id in gold}

    def answer(ready):
        events = [{"type": "готов к выдаче", "text": ready, "quote": ready}] if ready else []
        return {"is_report": True, "submit": {"text": "1.05", "quote": "Подал 1.05"}, "events": events,
                "city": None, "other_country": None, "refused": False}

    bad = {"tune-001": answer("18.05"), "tune-002": answer(None)}
    good = {"tune-001": answer("20.05"), "tune-002": answer(None)}
    (tmp_path / "qwen_v1_aaaa.json").write_text(json.dumps(bad), encoding="utf-8")
    (tmp_path / "qwen_v2_bbbb.json").write_text(json.dumps(good), encoding="utf-8")

    table = leaderboard(gold, items, tmp_path)

    assert table["промпт"].tolist() == ["v2", "v1"]
    assert table["обе даты"].tolist() == ["1/1", "0/1"]
    assert table["неверных дат"].tolist() == [0, 1]
    assert table["submit верно"].tolist() == ["2/2", "2/2"]
    assert table["ready precision"].tolist() == [1.0, 0.0]
    assert table["ready recall"].tolist() == [1.0, 0.0]

    show_leaderboard(table)
    printed = capsys.readouterr().out
    assert printed.index("v2") < printed.index("v1")
    assert "Дата готовности паспорта" in printed


def make_result(*verdicts):
    return pd.DataFrame([{"field": "ready", "verdict": v} for v in verdicts])


def test_metrics():
    # Выдали 4 даты, из них 2 верные. В разметке 5 дат, из них нашли 2.
    result = make_result("верно", "верно", "не та", "лишняя", "пропуск", "пропуск", "верно пусто")
    assert metrics(result, "ready") == {"precision": 0.5, "recall": 0.4, "F1": 0.44}


def test_metrics_without_dates():
    assert metrics(make_result("пропуск"), "ready") == {"precision": 0, "recall": 0, "F1": 0}
    assert metrics(make_result("верно пусто"), "ready") == {"precision": 0, "recall": 0, "F1": 0}


def test_compare_event_uses_label_names():
    gold = {"tune-001": {"label": "да", "event": "статус"}}
    case = {"is_report": True, "submit": None, "ready": None, "delivered": None, "city": None,
            "event": "корзинка или EES", "rejected": []}
    result = compare(gold, {"tune-001": case})

    assert result[result.field == "event"].verdict.tolist() == ["верно"]
