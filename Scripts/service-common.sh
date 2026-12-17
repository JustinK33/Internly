#!/bin/bash
# Shared by bundle-service.sh and lock-service.sh. Source it, do not run it.

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=service-runtime.env
. "$root/Scripts/service-runtime.env"
cache="$root/build/cache"

# Prints the path of the pinned interpreter archive, downloading it first if it is not cached.
# Stops the build if the checksum does not match, so a changed or corrupted file never gets in.
fetch_python() {
    local file="$cache/$PBS_ASSET"
    mkdir -p "$cache"
    if [ ! -f "$file" ]; then
        local name="${PBS_ASSET//+/%2B}"
        local url="https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_RELEASE/$name"
        echo "Downloading $PBS_ASSET" >&2
        if ! curl -fL --retry 3 --silent --show-error -o "$file.part" "$url"; then
            rm -f "$file.part"
            echo "Cannot download the bundled Python and none is cached in $cache." >&2
            echo "Connect to the internet once, or build with INTERNLY_SKIP_SERVICE=1." >&2
            return 1
        fi
        mv "$file.part" "$file"
    fi
    local actual
    actual="$(shasum -a 256 "$file" | cut -d' ' -f1)"
    if [ "$actual" != "$PBS_SHA256" ]; then
        rm -f "$file"
        echo "Checksum mismatch for $PBS_ASSET." >&2
        echo "  expected $PBS_SHA256" >&2
        echo "  got      $actual" >&2
        return 1
    fi
    echo "$file"
}
