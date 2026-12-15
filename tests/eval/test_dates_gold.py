import json

import pandas as pd
import pytest

from eval import dates_gold
from eval.dates_gold import BOTH_DATES, CLOSED_FROM, GROUPS, NO_TERM, OTHER, PARTS

CHATS = ("italy_travelask_chat", "france_visa_chat", "spain_visa_chat")


def _message(text, number=1, chat=CHATS[0], date="2026-04-25", candidate=True):
    return {
        "source": "telegram", "chat": chat, "msg_id": number, "date": pd.Timestamp(date),
        "reply_to": float("nan"), "is_case_candidate": candidate, "text": text,
    }


def _pool(per_cell=40):
    rows = [
        _message(f"текст {date} {chat} {group} {number}", number, chat, date) | {"group": group}
        for date in ("2026-05-01", "2026-10-01") for chat in CHATS for group in GROUPS for number in range(per_cell)
    ]
    pool = pd.DataFrame(rows)
    pool["msg_id"] = range(len(pool))
    return pool


def test_candidates_groups_by_what_the_rule_found():
    messages = pd.DataFrame([
        _message("#статистика\nподача 12.03\nполучила паспорт 21.04", 1),
        _message("#статистика\nподача 12.03, вылет 01.06\nсегодня сменился статус", 2),
        _message("сдал документы, дали визу на 10 дней", 3),
        _message("всем привет", 4, candidate=False),
        _message("Кухня — Итоги дня\n#статистика\nподача 12.03\nполучила 21.04", 5),
        _message("#статистика\nподача 12.03\nполучила паспорт 21.04", 6),
        _message("#статистика\nподача 12.03\nполучила 21.04", 7, chat="shengen_chat"),
    ])
    pool = dates_gold.candidates(messages)
    assert dict(zip(pool.msg_id, pool.group)) == {1: BOTH_DATES, 2: NO_TERM, 3: OTHER}


def test_split_evenly_takes_the_shortage_from_others():
    assert dates_gold.split_evenly(9, {"a": 10, "b": 1, "c": 10}) == {"a": 4, "b": 1, "c": 4}
    with pytest.raises(ValueError):
        dates_gold.split_evenly(5, {"a": 4})


def test_draw_keeps_parts_apart_in_time_and_marks_rows_for_second_annotator():
    sample = dates_gold.draw(_pool())
    assert sample.item_id.is_unique and sample.msg_id.is_unique
    for part, counts in PARTS.items():
        assert sample[sample.part == part].group.value_counts().to_dict() == dict(zip(GROUPS, counts))
    closed = sample.part == "закрытая"
    assert (sample.date[closed] >= CLOSED_FROM).all() and (sample.date[~closed] < CLOSED_FROM).all()
    assert sample.second.sum() == dates_gold.SECOND_ANNOTATOR and not sample.second[~closed].any()
    assert set(sample.cell_size) == {40}


def test_page_hides_group_and_survives_script_tag_in_text():
    sample = dates_gold.draw(_pool())
    sample.loc[0, "text"] = "до </script> после"
    html = dates_gold.page(sample)
    assert html.count("</script>") == 1
    start = html.index("const ITEMS = ") + len("const ITEMS = ")
    items, _ = json.JSONDecoder().raw_decode(html[start:])
    assert items[0]["text"] == "до </script> после"
    assert set(items[0]) == {"id", "part", "date", "chat", "text"}
