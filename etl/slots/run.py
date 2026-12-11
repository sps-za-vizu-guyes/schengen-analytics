"""Слот-трекеры: новые посты каналов -> наблюдения о слотах -> срок до слота по городу.

Запуск: python -m etl.slots.run [--since ГГГГ-ММ-ДД] [--channel имя,...] [--max-pages N] [--offline]

Обычный запуск читает новые посты каждого канала — это одна страница на канал — и пересобирает
таблицы из накопителей. С --since добирает историю с даты: страницы по 20 постов с паузой 3 с,
три месяца самого частого канала — это около сотни страниц и пять минут. С --offline в сеть
не ходит: пересобирает таблицы из уже прочитанного.
"""

import argparse
import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, time
from pathlib import Path

from etl.slots import http, metrics, parse, preview, store, trackers

log = logging.getLogger("etl.slots.run")
ROOT = Path(__file__).resolve().parent.parent.parent
RAW = Path("data/raw/slots")  # сырые посты, в git не попадают
UNPARSED = Path("data/interim/slots/unparsed")  # посты не по шаблону, для вычитки глазами
PROCESSED = Path("data/processed/slots")
# Доля разобранных постов в свежей порции, ниже которой считаем, что бот сменил шаблон
_MIN_PARSED_SHARE = 0.5
# Меньше такой порции не проверяем: один рекламный пост ещё не смена шаблона
_MIN_FRESH = 5


@dataclass(slots=True)
class ChannelStats:
    posts: int  # постов с текстом в накопителе
    parsed: int
    blank: int  # без текста: например, одно фото в начале раздачи
    unparsed: int
    fresh: int  # прочитано за этот прогон
    fresh_parsed: int


def rebuild(
    tracker: trackers.Tracker, posts: dict[int, preview.Post], rows: dict, fresh: set[int], unparsed_dir: Path
) -> ChannelStats:
    """Разбирает все посты канала из накопителя и вливает наблюдения в таблицу.

    Разбирается всё, что прочитано, а не только новое: так правка парсера действует
    и на прежние посты, не выходя в сеть.
    """
    observations, unparsed = [], []
    stats = ChannelStats(0, 0, 0, 0, 0, 0)
    # Порядок дня и месяца в датах vfsradar виден не в каждом посте: решается по постам месяца
    orders = parse.vfsradar_day_first_by_month(posts.values()) if tracker.parser == "vfsradar" else {}
    for post_id in sorted(posts):
        post = posts[post_id]
        if post_id in fresh:
            stats.fresh += 1
        if not post.text:
            stats.blank += 1
            continue
        month = post.posted_at.astimezone(parse.MSK).strftime("%Y-%m")
        found = parse.parse_post(post, tracker, orders.get(month))
        stats.posts += 1
        if found:
            observations += found
            stats.parsed += 1
        else:
            unparsed.append(post)
            stats.unparsed += 1
        stats.fresh_parsed += post_id in fresh and bool(found)
    store.merge(rows, observations)

    unparsed_dir.mkdir(parents=True, exist_ok=True)
    path = unparsed_dir / f"{tracker.channel}.txt"
    if unparsed:
        path.write_text(
            "".join(f"=== {post.post_id} | {post.posted_at.isoformat()}\n{post.text}\n\n" for post in unparsed),
            encoding="utf-8", newline="\n",
        )
    else:
        path.unlink(missing_ok=True)
    return stats


def write_outputs(root: Path, rows: dict) -> None:
    """Пишет наблюдения и производные от них таблицы в фиксированном порядке."""
    out = root / PROCESSED
    observations = sorted(rows.values(), key=lambda o: (o.channel, o.post_id, o.city_raw))
    store.save(out / "observations.csv", rows)
    days = metrics.daily(observations)
    store.write_table(out / "daily.csv", metrics.DAILY_COLUMNS, ([row[c] for c in metrics.DAILY_COLUMNS] for row in days))
    store.write_table(
        out / "weekly.csv", metrics.WEEKLY_COLUMNS,
        ([row[c] for c in metrics.WEEKLY_COLUMNS] for row in metrics.weekly(days)),
    )
    summary = {"channels": metrics.coverage(observations), "latest": metrics.latest(observations)}
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def _split(value: str | None) -> set[str]:
    return {part.strip() for part in value.split(",") if part.strip()} if value else set()


def main(argv: list[str] | None = None, client: http.HttpClient | None = None) -> int:
    """Возвращает 1, если какой-то канал не прочитан, его тексты скрыты или бот сменил шаблон."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--since", type=date.fromisoformat, help="добрать историю с даты, ГГГГ-ММ-ДД")
    parser.add_argument("--channel", help="только эти каналы, через запятую")
    parser.add_argument(
        "--max-pages", type=int, default=20,
        help="не больше страниц на канал за прогон, по 20 постов на страницу (по умолчанию 20)",
    )
    parser.add_argument("--delay", type=float, default=3.0, help="пауза между запросами в секундах")
    parser.add_argument("--offline", action="store_true", help="не ходить в сеть: пересобрать таблицы из прочитанного")
    parser.add_argument("--root", type=Path, default=ROOT, help="корень репозитория")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    problems = trackers.errors()
    if problems:
        raise SystemExit("Ошибки в каталоге трекеров:\n" + "\n".join(f"- {problem}" for problem in problems))
    names = _split(args.channel)
    if names - set(trackers.TRACKERS):
        raise SystemExit(f"Нет в каталоге: {', '.join(sorted(names - set(trackers.TRACKERS)))}")
    selected = [trackers.TRACKERS[name] for name in sorted(names or trackers.TRACKERS)]
    # День в постах считается по Москве, поэтому и дата отсечки — московская полночь
    since = datetime.combine(args.since, time.min, tzinfo=parse.MSK) if args.since else None

    client = client if client is not None else http.HttpClient(delay=args.delay)
    rows = store.load(args.root / PROCESSED / "observations.csv")
    failed = False
    for tracker in selected:
        path = preview.store_path(args.root / RAW, tracker.channel)
        posts = preview.load_store(path, tracker.channel)
        # Известными считаются посты не только из накопителя, но и из таблицы наблюдений: на свежем
        # клоне накопителя нет, и без этого первый запуск читал бы весь лимит страниц. Смена шаблона
        # тоже проверяется по действительно новым постам, а не по первой странице на чужом клоне
        known = {key[1] for key in rows if key[0] == tracker.channel} | set(posts)
        if not args.offline:
            try:
                report = preview.fetch_new(
                    client, tracker.channel, posts, lambda: preview.save_store(path, posts),
                    since=since, max_pages=args.max_pages, known_ids=known,
                )
                failed |= report.hidden
            except (http.HttpError, ValueError) as e:
                log.error("%s: %s", tracker.channel, e)
                failed = True
        stats = rebuild(tracker, posts, rows, set(posts) - known, args.root / UNPARSED)
        log.info(
            "%s: постов %d, разобрано %d, без текста %d, не разобрано %d; за прогон %d, из них разобрано %d",
            tracker.channel, stats.posts, stats.parsed, stats.blank, stats.unparsed, stats.fresh, stats.fresh_parsed,
        )
        if stats.fresh >= _MIN_FRESH and stats.fresh_parsed < stats.fresh * _MIN_PARSED_SHARE:
            log.error(
                "%s: из %d новых постов разобралось %d — похоже, бот сменил шаблон. "
                "Тексты не разобранных постов — в %s",
                tracker.channel, stats.fresh, stats.fresh_parsed, args.root / UNPARSED,
            )
            failed = True
    write_outputs(args.root, rows)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
