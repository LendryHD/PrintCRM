#!/usr/bin/env bash
# Called under the install.sh lock. No commands run on source.
switch_release() {
    ln -sfn "$1" /opt/printcrm/.next
    mv -Tf /opt/printcrm/.next /opt/printcrm/current
}

check_health() {
    local attempt
    for (( attempt=1; attempt<=25; attempt++ )); do
        if systemctl is-active --quiet printcrm.service &&
            curl --noproxy '*' -fsS --max-time 2 http://127.0.0.1:8787/health 2>/dev/null |
                grep -Fq "$1"; then
            return 0
        fi
        sleep 1
    done
    echo 'Не пройдена проверка запуска PrintCRM.' >&2
    return 1
}

rollback_printcrm() {
    trap - ERR INT TERM
    set +e
    echo 'Не удалось установить PrintCRM. Проверьте journalctl -u printcrm.' >&2
    systemctl stop printcrm.service
    if [[ -n "$previous" && -f "$backup/printcrm.sqlite3" ]]; then
        rm -f -- "$data/printcrm.sqlite3-wal" "$data/printcrm.sqlite3-shm"
        cp -a -- "$backup"/printcrm.sqlite3* "$data/"
        switch_release "$previous"
        install -m 0644 "$backup/printcrm.service" "$unit"
        systemctl daemon-reload
        systemctl start printcrm.service
        check_health "$(cat "$previous/REVISION")" && echo 'Предыдущая версия восстановлена.'
    else
        rm -f -- "$base/current"
        echo 'Данные оставлены на месте. После устранения ошибки повторите установку.' >&2
    fi
    exit 1
}

deploy() {
    local src=$1 revision=$2
    local base=/opt/printcrm data=/var/lib/printcrm unit=/etc/systemd/system/printcrm.service
    local previous='' envkey venv release backup
    release="$base/releases/$revision"
    backup="$base/backup"
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
        echo 'Требуется Python 3.10 или новее (Ubuntu 22.04+).' >&2
        exit 1
    fi
    if [[ ! -r /usr/share/fonts/truetype/dejavu/DejaVuSans.ttf ]]; then
        apt-get update
        apt-get install -y --no-install-recommends fonts-dejavu-core
    fi
    if ! id printcrm >/dev/null 2>&1; then
        useradd --system --user-group --home-dir "$data" --no-create-home --shell /usr/sbin/nologin printcrm
    fi
    install -d -m 0755 "$base" "$base/releases" "$base/venvs"
    install -d -m 0700 -o printcrm -g printcrm "$data"
    if [[ -L "$base/current" ]]; then
        previous=$(readlink -f "$base/current")
        [[ -s "$previous/REVISION" && -f "$data/printcrm.sqlite3" && -f "$data/master.key" ]] ||
            { echo 'Проверьте текущую версию, базу и master.key перед обновлением.' >&2; exit 1; }
    fi
    if [[ ! -e /etc/printcrm.env ]]; then
        install -m 0600 /dev/null /etc/printcrm.env
        printf 'PRINTCRM_SECURE=0\nPRINTCRM_MAX_MB=4096\n' > /etc/printcrm.env
    fi

    # Reuse an immutable virtual environment when Python and requirements are unchanged.
    envkey=$({ python3 -c 'import sys;print(sys.implementation.cache_tag)'; cat "$src/requirements.txt"; } | sha256sum | cut -d' ' -f1)
    venv="$base/venvs/$envkey"
    if [[ ! -f "$venv/.ready" ]]; then
        python3 -m venv --clear "$venv"
        "$venv/bin/python" -m pip install --disable-pip-version-check --no-cache-dir --no-compile --only-binary=:all: -r "$src/requirements.txt"
        "$venv/bin/python" -m pip check
        "$venv/bin/python" -m pip uninstall --disable-pip-version-check -y pip
        touch "$venv/.ready"
    fi
    if [[ "$release" == "$previous" ]]; then
        echo 'Некорректная метка текущей версии.' >&2
        exit 1
    fi
    rm -rf -- "$release"
    install -d -m 0755 "$release"
    cp -R "$src"/. "$release/"
    printf '%s\n' "$revision" > "$release/REVISION"
    ln -s "$venv" "$release/venv"
    chmod 0755 "$release/install.sh"
    cd "$release" || exit 1
    runuser -u printcrm -- "$venv/bin/python" -B -c 'import printcrm, gunicorn; printcrm.create_app()'
    if [[ -n "$previous" ]]; then
        echo 'Обновление PrintCRM. Сохраняю копию базы...'
        rm -rf -- "$base/backup-new"
        install -d -m 0700 "$base/backup-new"
        systemctl stop printcrm.service
        if ! cp -a -- "$data"/printcrm.sqlite3* "$data/master.key" "$unit" /etc/printcrm.env "$base/backup-new/"; then
            systemctl start printcrm.service
            exit 1
        fi
        rm -f -- "$base/backup-new/printcrm.sqlite3-shm"
        rm -rf -- "$backup"
        mv "$base/backup-new" "$backup"
    fi

    trap rollback_printcrm ERR INT TERM
    runuser -u printcrm -- env PRINTCRM_DATA="$data" "$venv/bin/python" -B -m printcrm init
    install -m 0644 "$release/printcrm.service" "$unit"
    install -m 0644 "$release"/printcrm/printcrm-backup.{service,timer} /etc/systemd/system/
    switch_release "$release"
    systemctl daemon-reload
    systemctl enable --now printcrm.service
    check_health "$revision"
    systemctl enable --now printcrm-backup.timer
    trap - ERR INT TERM
    ln -sfn "$base/current/install.sh" /usr/local/sbin/printcrm-update
    if [[ -n "$previous" ]]; then
        echo "PrintCRM обновлён до ${revision:0:12}. Копия базы: $backup"
    else
        echo "PrintCRM установлен (${revision:0:12})."
    fi
    echo 'Локальный адрес сервера: http://127.0.0.1:8787'
    echo 'Проверить обновления: sudo printcrm-update'
    # Keep one previous release and its environment alongside the live version.
    local dir
    for dir in "$base"/releases/*; do
        if [[ "$dir" != "$release" && "$dir" != "$previous" && -f "$dir/REVISION" &&
              "$(basename "$dir")" =~ ^[0-9a-f]{40}$ ]]; then
            rm -rf -- "$dir"
        fi
    done
    for dir in "$base"/venvs/*; do
        if [[ "$dir" != "$venv" && -f "$dir/.ready" && "$(basename "$dir")" =~ ^[0-9a-f]{64}$ ]] &&
            ! find "$base/releases" -type l -lname "$dir" -print -quit | grep -q .; then
            rm -rf -- "$dir"
        fi
    done
}
