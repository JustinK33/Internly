#!/bin/bash
# Runs pytest, ruff and mypy for every Python service, each in its own environment made from the
# same Python that ships inside the app. Usage: Scripts/pytest.sh [service...] (default: all).
# Extra pytest arguments go in PYTEST_ARGS. Needs the network the first time.
set -euo pipefail
. "$(dirname "$0")/service-common.sh"

python="$root/build/python/python/bin/python3.13"
if [ ! -x "$python" ]; then
    tarball="$(fetch_python)"
    mkdir -p "$root/build/python"
    tar -xzf "$tarball" -C "$root/build/python"
fi

services=("$@")
if [ ${#services[@]} -eq 0 ]; then
    for dir in "$root"/services/*/; do
        [ -f "$dir/pyproject.toml" ] && services+=("$(basename "$dir")")
    done
fi

for name in "${services[@]}"; do
    dir="$root/services/$name"
    venv="$root/build/venvs/$name"
    echo "== $name"
    # Installed again only when the dependencies change.
    stamp="$venv/.installed"
    if [ ! -f "$stamp" ] || [ "$dir/pyproject.toml" -nt "$stamp" ]; then
        "$python" -m venv "$venv"
        local_deps=()
        if [ "$name" != common ] && [ -d "$root/services/common" ]; then
            local_deps=(-e "$root/services/common")
        fi
        "$venv/bin/pip" install --quiet --disable-pip-version-check \
            ${local_deps[@]+"${local_deps[@]}"} -e "$dir[dev]"
        touch "$stamp"
    fi
    (
        cd "$dir"
        # shellcheck disable=SC2086
        "$venv/bin/pytest" -q -p no:cacheprovider ${PYTEST_ARGS:-}
        "$venv/bin/ruff" check --quiet .
        "$venv/bin/ruff" format --check --quiet .
        "$venv/bin/mypy"
    )
done
