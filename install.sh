#!/usr/bin/env bash
# Stable bootstrap. Deployment logic comes from the same commit as the application.
set -Eeuo pipefail

main() {
    if (( EUID != 0 )); then
        echo 'Запустите установщик с sudo.' >&2
        exit 1
    fi
    if [[ ! -d /run/systemd/system ]]; then
        echo 'Нужен сервер Ubuntu с systemd.' >&2
        exit 1
    fi
    umask 022
    export DEBIAN_FRONTEND=noninteractive GIT_TERMINAL_PROMPT=0
    exec 9>/run/lock/printcrm-install.lock
    flock -n 9 || { echo 'Установщик уже запущен.' >&2; exit 1; }

    local repo=https://github.com/LendryHD/PrintCRM.git
    local root=/opt/printcrm revision head
    if ! command -v git >/dev/null || ! command -v curl >/dev/null ||
        ! dpkg-query -W -f='${Status}' python3-venv 2>/dev/null | grep 'install ok installed' >/dev/null; then
        apt-get update
        apt-get install -y --no-install-recommends git ca-certificates curl python3 python3-venv
    fi
    head=$(git ls-remote --exit-code "$repo" refs/heads/main)
    revision=${head%%[[:space:]]*}
    [[ "$revision" =~ ^[0-9a-f]{40}$ ]] || { echo 'Не удалось определить версию GitHub.' >&2; exit 1; }
    if [[ -f "$root/current/REVISION" && "$(cat "$root/current/REVISION")" == "$revision" ]]; then
        echo "У вас установлена актуальная версия PrintCRM (${revision:0:12})."
        exit 0
    fi

    echo "Получение PrintCRM ${revision:0:12}..."
    temp=$(mktemp -d)
    trap 'rm -rf -- "$temp"' EXIT
    git init --quiet "$temp/source"
    git -C "$temp/source" fetch --quiet --depth=1 --no-tags "$repo" refs/heads/main
    if [[ "$(git -C "$temp/source" rev-parse FETCH_HEAD)" != "$revision" ]]; then
        echo 'Ветка изменилась во время загрузки. Повторите запуск.' >&2
        exit 1
    fi
    mkdir "$temp/app"
    git -C "$temp/source" archive FETCH_HEAD printcrm requirements.txt install.sh deploy.sh printcrm.service |
        tar -x -C "$temp/app"
    # shellcheck source=deploy.sh
    source "$temp/app/deploy.sh"
    deploy "$temp/app" "$revision"
}

main "$@"
