#!/usr/bin/env bash
# Выкладка и откат чата. Работает на сервере как /usr/local/bin/sps-za-vizu-release от пользователя deploy.
# Ключ GitHub может запустить только этот скрипт, команда приходит по SSH:
#   deploy <коммит> < release.tar.gz    выложить, при неудаче вернуть прошлую версию
#   rollback                            поменять местами текущую и прошлую версии
#   status                              показать обе
# Сам себя скрипт не обновляет: после правки его надо установить заново, как — в README.
set -euo pipefail
umask 022

APP=/opt/sps-za-vizu  # здесь .env и база, у deploy нет прав их менять
ROOT=$APP/deploy
HEALTH=http://127.0.0.1:8000/api/health

die() { echo "Ошибка: $*" >&2; exit 1; }

version_of() { cat "$1/VERSION"; }

point() {  # ссылка $1 меняется за один шаг, без момента, когда её нет
    ln -sfn "$2" "$ROOT/$1.new"
    mv -T "$ROOT/$1.new" "$ROOT/$1"
}

switch_to() {
    point current "$1"
    sudo systemctl restart sps-za-vizu
}

wait_healthy() {
    for _ in {1..30}; do
        if curl -fs -m 5 "$HEALTH" | grep -qF "$(version_of "$1")"; then return 0; fi
        sleep 1
    done
    return 1
}

make_venv() {  # окружение общее у версий с одинаковыми requirements
    local requirements=("$1/api/requirements.txt" "$1/etl/extract/requirements.txt") key venv
    key=$({ python3 --version; cat "${requirements[@]}"; } | sha256sum | cut -c1-12)
    venv=$ROOT/venvs/$key
    if [[ ! -e $venv/.ready ]]; then
        rm -rf "$venv"
        python3 -m venv "$venv"
        "$venv/bin/pip" install --quiet --no-cache-dir --only-binary :all: \
            -r "${requirements[0]}" -r "${requirements[1]}"
        touch "$venv/.ready"
    fi
    ln -s "$venv" "$1/.venv"
}

prune() {  # остаются текущая и прошлая версии и их окружения
    local current previous dir used
    current=$(readlink "$ROOT/current") previous=$(readlink "$ROOT/previous")
    for dir in "$ROOT"/releases/*; do
        [[ $dir == "$current" || $dir == "$previous" ]] || rm -rf "$dir"
    done
    used=$(readlink "$current/.venv" "$previous/.venv")
    for dir in "$ROOT"/venvs/*; do
        grep -qxF "$dir" <<< "$used" || rm -rf "$dir"
    done
}

undo_deploy() {  # любой выход до конца выкладки
    if [[ $(readlink "$ROOT/current") == "$release" ]]; then
        switch_to "$old"
        wait_healthy "$old" || echo "Прошлая версия тоже не отвечает, нужна проверка на сервере" >&2
    fi
    rm -rf "$release"
    echo "Выкладка не удалась, на сайте прошлая версия: $(version_of "$old")" >&2
}

deploy() {
    [[ $1 =~ ^[0-9a-f]{40}$ ]] || die "нужен полный номер коммита"
    old=$(readlink "$ROOT/current")
    release=$ROOT/releases/$(date -u +%Y%m%d-%H%M%S)-${1:0:7}
    trap undo_deploy EXIT

    mkdir "$release"
    tar -xz -C "$release"
    for file in app/dist/index.html data/processed/kb/centers.json data/processed/slots/weekly.csv; do
        [[ -s $release/$file ]] || die "в архиве нет $file"
    done
    echo "$1" > "$release/VERSION"
    ln -s "$APP/.env" "$release/.env"
    ln -s "$APP/data/interim" "$release/data/interim"
    make_venv "$release"
    "$release/.venv/bin/python" -m compileall -q "$release/api" "$release/etl"

    switch_to "$release"
    wait_healthy "$release" || die "новая версия не прошла проверку $HEALTH"
    point previous "$old"
    trap - EXIT
    prune
    echo "Выложено: $1"
}

rollback() {
    local from to
    from=$(readlink "$ROOT/current")
    to=$(readlink "$ROOT/previous") || die "прошлой версии нет"
    switch_to "$to"
    if ! wait_healthy "$to"; then
        switch_to "$from"
        die "прошлая версия не прошла проверку, оставили $(version_of "$from")"
    fi
    point previous "$from"
    echo "Откатили на $(version_of "$to"), было $(version_of "$from")"
}

status() {
    local name
    for name in current previous; do
        if [[ -e $ROOT/$name ]]; then echo "$name: $(version_of "$ROOT/$name")"; fi
    done
}

exec 9> "$ROOT/.lock"
flock -w 300 9 || die "идёт другая выкладка"

read -r action version <<< "${SSH_ORIGINAL_COMMAND:-$*}"
case $action in
    deploy) deploy "$version" ;;
    rollback) rollback ;;
    status) status ;;
    *) die "есть команды deploy, rollback и status" ;;
esac
