#!/bin/bash
# Runs the REAL built app against scratch data and checks how it treats its scraper service.
# It never touches your own Internly: the build goes to a scratch folder, the data folder is
# INTERNLY_DATA inside that folder, and only processes started here are ever stopped.
set -eu
cd "$(dirname "$0")/.."
root="$(pwd)"
scratch="$(mktemp -d "${TMPDIR:-/tmp}/internly-app-e2e.XXXXXX")"
scratch="$(cd "$scratch" && pwd -P)"
data="$scratch/data"
mkdir -p "$data"
case "$data" in "$scratch"/*) ;; *) echo "refusing: the data folder is not inside the scratch folder" >&2; exit 1 ;; esac
real="$HOME/Library/Application Support/Internly/state.json"
realdb="$HOME/Library/Application Support/Internly/scraper.db"
sum() { [ -f "$1" ] && shasum -a 256 "$1" || echo none; }
before="$(sum "$real")"
beforeDb="$(sum "$realdb")"

pids=""
cleanup() {
    for p in $pids; do kill "$p" 2>/dev/null || true; done
    [ -n "${keep:-}" ] || rm -rf "$scratch"
}
trap cleanup EXIT
ok() { echo "ok   $1"; }
fail() { echo "FAIL $1" >&2; keep=1; echo "scratch kept: $scratch" >&2; exit 1; }
alive() { kill -0 "$1" 2>/dev/null; }
child() { pgrep -P "$1" -f "scraper.serve" | head -1 || true; }
wait_for() { # seconds, description, command...
    local limit="$1" what="$2"; shift 2
    local end=$((SECONDS + limit))
    while ! "$@"; do
        [ $SECONDS -lt $end ] || fail "$what (waited ${limit}s)"
        sleep 0.3
    done
}

echo "== build into $scratch/build"
INTERNLY_BUILD_DIR="$scratch/build" ./build.sh > "$scratch/build.log" 2>&1 || { cat "$scratch/build.log" >&2; fail "build"; }
app="$scratch/build/Internly.app"
ok "built $(du -sh "$app" | cut -f1)"

echo "== launch"
INTERNLY_DATA="$data" "$app/Contents/MacOS/Internly" > "$scratch/app.log" 2>&1 &
appPid=$!; pids="$appPid"
has_child() { [ -n "$(child "$appPid")" ]; }
wait_for 15 "the app did not start its service" has_child
svc="$(child "$appPid")"
ok "service $svc runs under the app"

report_done() { python3 -c "
import json,sys
d=json.load(open('$data/state.json'))
r=d.get('lastReport','')
sys.exit(0 if 'postings checked' in r and 'built-in' not in r else 1)" 2>/dev/null; }
wait_for 180 "no scan report from the service" report_done
ok "scan done: $(python3 -c "import json;print(json.load(open('$data/state.json'))['lastReport'][:90])")"

# The service reads the Simplify list when it starts, long before the 47 second board scan ends,
# so its postings come with that first scan.
python3 -c "
import json,sys
d=json.load(open('$data/state.json'))
sys.exit(0 if any(j.get('source')=='simplify:summer2027' for j in d['jobs']) else 1)" || fail "no Simplify listings in the app after the first scan"
ok "Simplify listings reached the app"

echo "== the service is restarted when it dies"
kill "$svc"
restarted() { n="$(child "$appPid")"; [ -n "$n" ] && [ "$n" != "$svc" ]; }
wait_for 20 "the app did not restart its service" restarted
svc="$(child "$appPid")"
ok "restarted as $svc"

echo "== a second copy cannot share the data"
INTERNLY_DATA="$data" "$app/Contents/MacOS/Internly" > "$scratch/app2.log" 2>&1 &
second=$!; pids="$pids $second"
sleep 6
[ -z "$(child "$second")" ] || fail "the second copy has a running service of its own"
ok "the second copy has no service"
# It may already have left by itself. That is fine, a crash is not.
if alive "$second"; then
    kill "$second"; wait "$second" 2>/dev/null || true
else
    status=0; wait "$second" || status=$?
    [ "$status" -eq 0 ] || fail "the second copy crashed (status $status)"
fi

echo "== force quit leaves no service behind"
kill -9 "$appPid"; wait "$appPid" 2>/dev/null || true
gone() { ! alive "$svc"; }
wait_for 4 "the service outlived the app" gone
ok "service gone within 4 seconds"

echo "== the other services start from the bundle and leave with their parent"
python="$app/Contents/Resources/service/python/bin/python3.13"
for name in ats apply; do
    # A pipe that stays open for 3 seconds, then closes, which is what the app quitting does.
    ready="$( (python3 -c 'print("t" * 43, flush=True); import time; time.sleep(3)') \
        | env -i HOME="$scratch" APPLY_DB="$data/e2e-apply.db" "$python" -B -I -m "$name.serve" \
            2>"$scratch/$name.log" | head -1)"
    case "$ready" in *'"event": "ready"'*) ;; *) cat "$scratch/$name.log" >&2; fail "$name did not start" ;; esac
    sleep 1
    [ -z "$(pgrep -f "$python -B -I -m $name.serve" || true)" ] || fail "$name outlived its parent"
    ok "$name starts and leaves"
done

echo "== the signed bundle is intact"
codesign --verify --deep --strict "$app" 2> "$scratch/codesign.log" || { cat "$scratch/codesign.log" >&2; fail "signature broken by running"; }
ok "signature valid after running"

# Your own running Internly saves to its data now and then, so a change there only counts
# when no other Internly is running. The scraper database has no such writer except a service.
others="$(pgrep -f "Contents/MacOS/Internly" | grep -vx -e "$appPid" -e "$second" || true)"
[ "$beforeDb" = "$(sum "$realdb")" ] || [ -n "$others" ] || fail "your real scraper.db changed"
if [ "$before" = "$(sum "$real")" ]; then ok "your real data is untouched"
elif [ -n "$others" ]; then echo "note your own Internly is running and saved its data meanwhile"
else fail "your real state.json changed"; fi
echo "All app checks passed"
