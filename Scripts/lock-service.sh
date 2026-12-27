#!/bin/bash
# Works out which packages each service needs at run time, and pins each one with its hash.
# Needs the network. Rerun after changing the dependencies in a service's pyproject.toml or the
# bundled Python in Scripts/service-runtime.env, and commit the result.
#
# The services share one interpreter in the app, so they must agree on versions: what any lock
# already pins is kept, unless UPGRADE=1.
set -euo pipefail
. "$(dirname "$0")/service-common.sh"

tarball="$(fetch_python)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
tar -xzf "$tarball" -C "$work"
python="$work/python/bin/python3.13"

: > "$work/constraints.txt"
if [ "${UPGRADE:-0}" != 1 ]; then
    cat "$root"/services/*/requirements.lock 2>/dev/null \
        | grep '==' | sed 's/ *\\$//' | sort -u > "$work/constraints.txt" || true
fi

for dir in "$root"/services/*/; do
    name="$(basename "$dir")"
    [ "$name" = common ] && continue

    # Resolve with the very interpreter that will ship, in a throwaway environment.
    "$python" -m venv "$work/venv-$name"
    pip="$work/venv-$name/bin/pip"
    "$pip" install --quiet -c "$work/constraints.txt" "$root/services/common" "$dir"
    "$pip" freeze --exclude internly-common --exclude "internly-$name" > "$work/pins-$name.txt"
    # The next service must agree with this one.
    cat "$work/pins-$name.txt" >> "$work/constraints.txt"
    sort -u -o "$work/constraints.txt" "$work/constraints.txt"

    # Fetch the exact wheels, so the hashes are of real files, and refuse anything that needs
    # building.
    mkdir "$work/wheels-$name"
    "$pip" download --quiet --only-binary=:all: --no-deps \
        -r "$work/pins-$name.txt" -d "$work/wheels-$name"

    "$python" "$root/Scripts/make_lock.py" "$work/wheels-$name" > "$dir/requirements.lock"
    echo "Wrote services/$name/requirements.lock ($(grep -c '==' "$dir/requirements.lock") packages)"
done
