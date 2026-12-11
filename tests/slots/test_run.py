import itertools
import json
import shutil
from pathlib import Path

import pytest

from etl.slots import run
from pages import message, page

OUTPUTS = ("observations.csv", "daily.csv", "weekly.csv", "summary.json")
TEXTS = {
    "vfsradar": [
        "⚡️ Новые места в Москве!\nТип: Short Stay\nДаты:\n- 03/12/2026",
        "⚡️ Новые места в Санкт-Петербурге!\nТип: Short Stay\nДаты:\n- 05/12/2026",
        "⚡️ Новые места в Москве!\nТип: PRIME TIME (65 euros ) Short Stay\nДаты:\n- 04/12/2026",
    ],
    "LeafVisaNotifications": [
        "⚪️ Раздача завершена\n🇫🇷 Франция — Moscow, Normal\n\nРаздача длилась 5 мин (18:00–18:05 мск).\nВсего 1 дата: 02.12",
        "⚪️ Раздача завершена\n🇫🇷 Франция — St. Petersburg, Normal\n\nРаздача длилась меньше минуты (19:34–19:34 мск).\nБлижайшая дата была 03.12",
        "🇫🇷 Слоты Франция\n🔵 Kaliningrad — 🌍 PRIME TIME (66 euros ) Short Stay\n\n🗓 Свободные даты: 24.12\nобновлено в 19:01 мск",
    ],
    "LeafVisaSpain": [
        "⚪️ Раздача завершена\n🇪🇸 Испания — Kazan, Normal (Schengen Visa)\n\nРаздача длилась 1 ч 10 мин (19:34–20:45 мск).\nВсего 2 даты: 24.11, 25.11",
        "⚪️ Раздача завершена\n🇪🇸 Испания — Samara, Normal (Schengen Visa)\n\nРаздача длилась 13 мин (19:34–19:47 мск).\nВсего 4 даты: 24.11, 25.11, 26.11, 30.11",
        "⚪️ Раздача завершена\n🇪🇸 Испания — Moscow, Normal (Schengen Visa)\n\nРаздача длилась меньше минуты (19:34–19:34 мск).\nВсего 1 дата: 30.11",
    ],
    "almaviva_it": [
        "Визовый центр Almaviva\nНаличие слотов на 30.11.2026 18:30\n\nМОСКВА\nдекабрь — 17",
        "Визовый центр Almaviva\nНаличие слотов на 30.11.2026 18:30\n\nМОСКВА\nдекабрь — 17\n\nКАЗАНЬ\nдекабрь — 22 23",
        "Визовый центр Almaviva\nНаличие слотов на 30.11.2026 18:30\n\nКАЗАНЬ\nдекабрь — 22",
    ],
    "LeafVisaItaly": [
        "🇮🇹 Слоты Италия · VMS\n📍 Москва (Толмачевский) — Turismo\n\n🗓 Свободные даты: 08.12, 09.12 и ещё 3 (до 30.12) — 229 слотов\nобновлено в 18:56 мск",
        "⚪️ Раздача завершена\n🇮🇹 Италия · Альмавива — Krasnodar, Tourism - C · Premium\n\nСлоты закончились. Раздача длилась 1 ч 33 мин (16:48–18:22 мск).\nВсего 10 слотов на 1 дату: 10.12",
        "🇮🇹 Слоты Италия · Альмавива\n📍 Санкт-Петербург — Turismo\n\n🗓 Свободные даты: 01.12 — 6 слотов\nобновлено в 19:16 мск",
    ],
}
ADS = {channel: f"Реклама канала {channel}" for channel in TEXTS}


class World:
    """Четыре канала, в каждом свежая страница с несколькими постами, постарше — с рекламой, дальше пусто."""

    def __init__(self, texts=TEXTS, ads=ADS, fresh_ids=(11, 12, 13)):
        self.texts, self.ads, self.fresh_ids, self.urls = texts, ads, fresh_ids, []

    def get(self, url: str) -> str:
        self.urls.append(url)
        channel, _, older = url.removeprefix("https://t.me/s/").partition("?before=")
        if not older:
            texts = itertools.cycle(self.texts[channel])
            posts = [message(channel, n, text.replace("\n", "<br/>")) for n, text in zip(self.fresh_ids, texts)]
            return page(*posts, before=min(self.fresh_ids))
        if older == str(min(self.fresh_ids)):
            return page(message(channel, 10, self.ads[channel]), before=10)
        return page()


class HiddenClient:
    def get(self, url: str) -> str:
        return page(message("vfsradar", 5, hidden=True), before=5)


def outputs(root: Path) -> dict[str, bytes]:
    return {name: (root / "data/processed/slots" / name).read_bytes() for name in OUTPUTS}


def summary(root: Path) -> dict:
    return json.loads(outputs(root)["summary.json"])


def test_first_run_reads_every_page_and_builds_tables(tmp_path):
    world = World()
    assert run.main(["--root", str(tmp_path)], client=world) == 0
    assert len(world.urls) == 15  # по три страницы на канал

    report = summary(tmp_path)
    assert {name: info["posts"] for name, info in report["channels"].items()} == {
        "LeafVisaItaly": 3, "LeafVisaNotifications": 3, "LeafVisaSpain": 3, "almaviva_it": 3, "vfsradar": 3,
    }
    assert report["channels"]["almaviva_it"]["cities"] == ["Казань", "Москва"]
    assert {row["city"] for row in report["latest"]} == {
        "Москва", "Санкт-Петербург", "Калининград", "Казань", "Самара", "Краснодар",
    }
    lines = outputs(tmp_path)["observations.csv"].decode("utf-8").splitlines()
    assert len(lines) == 1 + 3 + 3 + 3 + 3 + 4 and lines[0].startswith("channel,post_id,kind")
    assert (tmp_path / "data/processed/slots/weekly.csv").read_text("utf-8").splitlines()[1].count(",") == 12
    # Реклама не разобралась и лежит для вычитки, а сырые посты — в накопителе
    unparsed = tmp_path / "data/interim/slots/unparsed"
    assert sorted(path.name for path in unparsed.iterdir()) == [f"{channel}.txt" for channel in sorted(TEXTS)]
    assert "Реклама канала vfsradar" in (unparsed / "vfsradar.txt").read_text("utf-8")
    assert len((tmp_path / "data/raw/slots/vfsradar.jsonl").read_text("utf-8").splitlines()) == 4


def test_refresh_without_new_posts_changes_nothing(tmp_path):
    world = World()
    run.main(["--root", str(tmp_path)], client=world)
    before = outputs(tmp_path)
    assert run.main(["--root", str(tmp_path)], client=world) == 0
    assert len(world.urls) == 20  # по одной странице на канал
    assert outputs(tmp_path) == before


def test_offline_rebuild_from_local_posts_is_identical(tmp_path):
    world = World()
    run.main(["--root", str(tmp_path)], client=world)
    before, requests = outputs(tmp_path), len(world.urls)
    assert run.main(["--root", str(tmp_path), "--offline"], client=world) == 0
    assert len(world.urls) == requests and outputs(tmp_path) == before


def test_offline_keeps_observations_of_channels_missing_locally(tmp_path):
    run.main(["--root", str(tmp_path)], client=World())
    # На другой машине сырых постов нет: таблица с наблюдениями должна остаться, а не опустеть
    other = tmp_path / "other-machine"
    shutil.copytree(tmp_path / "data/processed", other / "data/processed")
    assert run.main(["--root", str(other), "--offline"], client=World()) == 0
    assert outputs(other) == outputs(tmp_path)


def test_new_post_extends_the_tables(tmp_path):
    world = World()
    run.main(["--root", str(tmp_path)], client=world)
    # Пост 11 ушёл на страницу старше, в конце появился новый — из Перми
    world.fresh_ids = (12, 13, 14)
    world.texts = {**TEXTS, "vfsradar": [*TEXTS["vfsradar"][1:], "⚡️ Новые места в Перми!\nТип: Short Stay\nДаты:\n- 03/12/2026"]}
    requests = len(world.urls)
    assert run.main(["--root", str(tmp_path), "--channel", "vfsradar"], client=world) == 0
    assert len(world.urls) == requests + 1  # свежая страница дошла до известного поста: дальше читать нечего
    after = summary(tmp_path)["channels"]["vfsradar"]
    assert (after["posts"], after["cities"]) == (4, ["Москва", "Пермь", "Санкт-Петербург"])


def test_fresh_clone_reads_one_page_per_channel(tmp_path):
    # На свежем клоне есть таблица наблюдений, а накопителя нет
    run.main(["--root", str(tmp_path)], client=World())
    fresh = tmp_path / "fresh-clone"
    shutil.copytree(tmp_path / "data/processed", fresh / "data/processed")
    world = World()
    assert run.main(["--root", str(fresh), "--max-pages", "2"], client=world) == 0
    assert len(world.urls) == 5  # по одной странице на канал: дальше идут уже известные посты
    assert outputs(fresh) == outputs(tmp_path)


def test_changed_template_fails_the_run(tmp_path):
    vfsradar = [f"Незнакомый шаблон {n}" for n in range(5)]
    world = World({**TEXTS, "vfsradar": vfsradar}, {**ADS, "vfsradar": "Незнакомый шаблон 6"}, fresh_ids=range(11, 16))
    assert run.main(["--root", str(tmp_path), "--channel", "vfsradar"], client=world) == 1
    assert len(world.urls) == 3  # канал прочитан целиком: ошибка в разборе, а не в чтении


def test_hidden_channel_fails_and_is_not_stored(tmp_path):
    assert run.main(["--root", str(tmp_path), "--channel", "vfsradar"], client=HiddenClient()) == 1
    assert not (tmp_path / "data/raw/slots/vfsradar.jsonl").exists()
    assert summary(tmp_path)["channels"] == {}


def test_single_channel_with_since(tmp_path):
    world = World()
    assert run.main(["--root", str(tmp_path), "--channel", "almaviva_it", "--since", "2026-11-30"], client=world) == 0
    assert all("almaviva_it" in url for url in world.urls)
    store = (tmp_path / "data/raw/slots/almaviva_it.jsonl").read_text("utf-8").splitlines()
    assert [json.loads(line)["id"] for line in store] == [10, 11, 12, 13]
    assert set(summary(tmp_path)["channels"]) == {"almaviva_it"}


def test_unknown_channel_is_reported(tmp_path):
    with pytest.raises(SystemExit, match="Нет в каталоге: nope"):
        run.main(["--root", str(tmp_path), "--channel", "nope"], client=World())
