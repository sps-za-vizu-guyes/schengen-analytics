"""Собирает слайды в одну страницу, чтобы посмотреть их в браузере без публикации.

Запуск из корня репозитория: python docs/presentation/checkpoint-2/preview.py
С ключом --notes под каждым слайдом видны заметки докладчика.
"""

import json
import re
import sys
from pathlib import Path

DECK = Path(__file__).parent
OUT = DECK.parents[2] / "tmp" / "checkpoint-2.html"

# Эти стили обычно добавляет программа показа слайдов
BASE = """
body { margin: 0; background: #999; }
section { box-sizing: border-box; width: 1920px; height: 1080px; position: relative; overflow: hidden; }
table { border-collapse: collapse; }
td, th { border-bottom: 2px solid #C9D0CD; }
x-connector { height: 2px; background: #17211F; flex: none; }
aside { display: none; }
.notes { width: 1664px; padding: 40px 128px 80px; font: 30px/1.5 sans-serif; white-space: pre-line; background: #fff; }
"""

deck = json.loads((DECK / "deck.json").read_text(encoding="utf-8"))
css = (DECK / "deck.css").read_text(encoding="utf-8")
font = deck["faces"]["onest"]["href"]

page = f'<meta charset="utf-8"><link rel="stylesheet" href="{font}"><style>{BASE}{css}</style>\n'
for name in deck["order"]:
    slide = (DECK / "slides" / f"{name}.html").read_text(encoding="utf-8")
    # В опубликованной презентации картинка лежит на сервере, здесь берём свою копию
    slide = re.sub(r"/_blob/[0-9a-f]+", (DECK / "demo.png").as_uri(), slide)
    page += slide
    if "--notes" in sys.argv:
        notes = re.search(r"<aside>(.*?)</aside>", slide, re.S)
        page += f'<div class="notes">{notes.group(1)}</div>\n'

OUT.parent.mkdir(exist_ok=True)
OUT.write_text(page, encoding="utf-8")
print(f"Слайдов: {len(deck['order'])}. Откройте в браузере: {OUT}")
