#!/bin/bash
# Works out which packages the service needs at run time, and pins each one with its hash.
# Needs the network. Rerun after changing the dependencies in services/scraper/pyproject.toml
# or the bundled Python in Scripts/service-runtime.env, and commit the result.
set -euo pipefail
. "$(dirname "$0")/service-common.sh"

tarball="$(fetch_python)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
tar -xzf "$tarball" -C "$work"
python="$work/python/bin/python3.13"

# Resolve with the very interpreter that will ship, in a throwaway environment.
"$python" -m venv "$work/venv"
"$work/venv/bin/pip" install --quiet "$root/services/scraper"
"$work/venv/bin/pip" freeze --exclude internly-scraper > "$work/pins.txt"

# Fetch the exact wheels, so the hashes are of real files, and refuse anything that needs building.
mkdir "$work/wheels"
"$work/venv/bin/pip" download --quiet --only-binary=:all: --no-deps \
    -r "$work/pins.txt" -d "$work/wheels"

"$python" "$root/Scripts/make_lock.py" "$work/wheels" > "$root/services/scraper/requirements.lock"
echo "Wrote services/scraper/requirements.lock ($(grep -c '==' "$root/services/scraper/requirements.lock") packages)"
