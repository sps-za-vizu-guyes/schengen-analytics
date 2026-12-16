"""Настройки из окружения или из файла .env в корне репозитория."""

import os
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


def read(name: str, env_file: Path = ENV_FILE) -> str | None:
    """Значение переменной: сначала окружение, потом .env. Нет нигде или пусто — None."""
    value = os.environ.get(name)
    if not value and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, _, raw = line.partition("=")
            if key.strip() == name:
                value = raw.strip().strip("'\"")
    return value or None
