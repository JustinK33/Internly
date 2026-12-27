#!/bin/bash
# Puts the Python services, with their own Python, inside an Internly.app.
# Usage: Scripts/bundle-service.sh <path to Internly.app>
# Run by build.sh before the app is signed. Needs the network the first time, then uses a cache.
set -euo pipefail
. "$(dirname "$0")/service-common.sh"

app="${1:?usage: bundle-service.sh <path to Internly.app>}"
identity="${SIGN_IDENTITY:--}"
dest="$app/Contents/Resources/service"
tarball="$(fetch_python)"

rm -rf "$dest"
mkdir -p "$dest"
tar -xzf "$tarball" -C "$dest"
python="$dest/python/bin/python3.13"
lib="$dest/python/lib/python3.13"
site="$lib/site-packages"

# Each service's packages, exactly as pinned and hash-checked, then the services themselves.
for dir in "$root"/services/*/; do
    name="$(basename "$dir")"
    if [ -f "$dir/requirements.lock" ]; then
        "$python" -m pip install --quiet --no-deps --no-compile --disable-pip-version-check \
            --require-hashes -r "$dir/requirements.lock"
    fi
    for package in "$dir"src/*/; do
        case "$package" in *.egg-info/) continue ;; esac
        cp -R "${package%/}" "$site/"
    done
done

# Leave out what the service never uses.
"$python" -m pip uninstall --quiet --yes pip setuptools 2>/dev/null || true
rm -rf "$site"/pip* "$site"/setuptools* "$site"/_distutils_hack "$site"/pkg_resources
rm -rf "$lib"/test "$lib"/idlelib "$lib"/tkinter "$lib"/turtledemo "$lib"/ensurepip "$lib"/lib2to3
rm -f "$lib"/lib-dynload/_tkinter*.so "$lib"/lib-dynload/_test*.so
rm -rf "$dest"/python/include "$dest"/python/share
rm -f "$dest"/python/bin/pip* "$dest"/python/bin/idle* "$dest"/python/bin/pydoc*
rm -f "$dest"/python/lib/libtcl* "$dest"/python/lib/libtk* "$dest"/python/lib/libtcl*
rm -rf "$dest"/python/lib/tcl* "$dest"/python/lib/tk* "$dest"/python/lib/itcl* "$dest"/python/lib/thread*
find "$dest" -name __pycache__ -type d -prune -exec rm -rf {} +

# Compile every module now. The app is signed, so nothing may be written inside it later, and the
# compiled files are trusted without checking timestamps, which copying would change.
"$python" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$lib" > /dev/null

# Sign every piece of machine code, inner files first, then the interpreter.
macho() { file -b "$1" | grep -q "Mach-O"; }
while IFS= read -r -d '' f; do
    if macho "$f" && [ "$f" != "$python" ] && [ "$(readlink "$f" || true)" = "" ]; then
        codesign --force --sign "$identity" --timestamp=none "$f" 2>/dev/null
    fi
done < <(find "$dest" -type f \( -name '*.so' -o -name '*.dylib' \) -print0)
# The Node program that drives the browser for Playwright.
node="$site/playwright/driver/node"
[ -x "$node" ] || { echo "Playwright's driver is missing." >&2; exit 1; }
codesign --force --sign "$identity" --timestamp=none "$node" 2>/dev/null
codesign --force --sign "$identity" --timestamp=none "$(readlink -f "$python")" 2>/dev/null

# Nothing may still point at this machine: Homebrew, /usr/local, or the build folder.
bad=0
while IFS= read -r -d '' f; do
    if macho "$f"; then
        # Only indented lines are dependencies, a universal binary has a header per architecture.
        outside="$(otool -L "$f" | grep '^[[:space:]]' | awk '{print $1}' \
            | grep -vE '^(/usr/lib/|/System/|@(rpath|loader_path|executable_path)/)' || true)"
        if [ -n "$outside" ]; then
            echo "$f links outside the app:" >&2
            echo "$outside" >&2
            bad=1
        fi
    fi
done < <(find "$dest" -type f -print0)
[ "$bad" = 0 ] || { echo "The bundled Python is not self-contained." >&2; exit 1; }

# The finished copy must start and import the service with nothing from this machine's environment.
env -i "$python" -B -I -c "import scraper.serve, ats.serve, apply.serve, playwright.async_api, pypdf" \
    || { echo "The bundled Python cannot import the services." >&2; exit 1; }

env -i "$node" --version > /dev/null || { echo "Playwright's driver does not run." >&2; exit 1; }

echo "Bundled the service: $(du -sh "$dest" | cut -f1)"
