#!/bin/sh
# Runs the built `up` against real processes, every case at once. Takes about 10 seconds.
# Usage: tests/e2e.sh [path to up]
set -u
UP=$(cd "$(dirname "${1:-./up}")" && pwd)/$(basename "${1:-./up}")
ROOT=$(mktemp -d "${TMPDIR:-/tmp}/up-e2e.XXXXXX")
export XDG_STATE_HOME="$ROOT/state"
trap 'rm -rf "$ROOT"' EXIT

ok() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; sed 's/^/     /' "$T/out" | head -20; fi; }
# begin CONFIG: starts up in the background with this up.toml and a 20s limit. Sets $pid.
begin() {
  printf '%s\n' "$1" > "$T/up.toml"
  "$UP" --yes "$T" > "$T/out" 2>&1 & pid=$!
  (sleep 20; kill -INT "$pid"; sleep 1; kill -INT "$pid") > /dev/null 2>&1 & guard=$!
}
finish() { wait "$pid"; code=$?; { pkill -P "$guard"; kill "$guard"; wait "$guard"; } 2>/dev/null; }
stop() { kill -INT "$pid"; finish; }
now() { date +%s; }
gone() { ! pgrep -f "sleep $mark" > /dev/null; }

case_output() {
  begin '[services.a]
run = "echo from-a; echo to-stderr >&2; printf unfinished"
[services.long]
run = "echo from-long"'
  finish
  ok "labels output from both streams" 'grep -q "^a    │ from-a" "$T/out" && grep -q "^a    │ to-stderr" "$T/out"'
  ok "keeps a last line with no newline" 'grep -q "│ unfinished" "$T/out"'
  ok "exits 0 when everything finishes" '[ "$code" = 0 ]'
}
case_restart() {
  begin '[services.x]
run = "echo try; exit 3"'
  sleep 2.6; stop
  ok "restarts a crash, waiting longer each time" '[ "$(grep -c "│ try" "$T/out")" = 2 ] && grep -q "Restarting in 2s" "$T/out"'
}
case_missing() {
  begin '[services.x]
run = "definitely-not-a-command"'
  finish
  ok "gives up on a missing command" '[ "$code" = 1 ] && grep -q "command wasn.t found" "$T/out"'
  begin '[services.x]
run = "true"
dir = "missing"'
  finish
  ok "reports a missing folder" '[ "$code" = 1 ] && grep -q "couldn.t start" "$T/out"'
}
case_children() {
  begin "[services.x]
run = \"sleep $mark & sleep $mark & echo up; wait\""
  sleep 1; stop
  ok "Ctrl-C stops programs and what they started" '[ "$code" = 0 ] && gone'
  begin "[services.x]
run = \"sleep $mark & echo done\""
  finish
  ok "cleans up what a finished program left running" gone
}
case_stubborn() {
  begin "[services.x]
run = \"trap '' INT TERM; echo stubborn; while :; do sleep 1; done\""
  sleep 1; child=$(pgrep -P "$pid" | head -1); before=$(now); stop; took=$(($(now) - before))
  ok "kills a program that ignores Ctrl-C after 5s" '[ "$took" -ge 4 ] && [ "$took" -le 8 ] && ! kill -0 "$child" 2>/dev/null'
}
case_deaf() {
  begin "[services.x]
run = \"trap '' INT; echo deaf; while :; do sleep 0.2; done\""
  sleep 1; before=$(now); stop; took=$(($(now) - before))
  ok "a program deaf to Ctrl-C is asked another way" '[ "$took" -le 4 ] && ! grep -q "were killed" "$T/out"'
}
case_twice() {
  begin "[services.x]
run = \"trap '' INT TERM; while :; do sleep 1; done\""
  sleep 1; before=$(now); kill -INT "$pid"; sleep 0.5; stop; took=$(($(now) - before))
  ok "a second Ctrl-C stops at once" '[ "$took" -le 3 ]'
}
case_closed() {
  # up notices a closed pipe the next time it prints, so this program keeps talking.
  printf '[services.x]\nrun = "sleep %s & while :; do echo tick; sleep 0.1; done"\n' "$mark" > "$T/up.toml"
  ("$UP" --yes "$T" 2>/dev/null; echo ended > "$T/ended") | head -2 > "$T/out"
  sleep 3
  ok "stops everything when its output is closed" '[ -f "$T/ended" ] && gone'
  pkill -INT -f "$UP --yes $T" 2>/dev/null
}
case_port() {
  port=$((20000 + $$ % 20000))
  python3 -m http.server "$port" --bind 127.0.0.1 > /dev/null 2>&1 & holder=$!
  sleep 1
  begin "[services.web]
run = \"echo 'Error: listen EADDRINUSE: address already in use :::$port'; exit 1\""
  finish
  ok "names the program holding a taken port and doesn't retry" '[ "$code" = 1 ] && grep -q "To stop it: kill $holder" "$T/out" && ! grep -q Restarting "$T/out"'
  begin "[services.web]
run = \"echo http://localhost:$port/; echo npm error fake; sleep $mark\""
  sleep 2; stop
  ok "warns when another program shares its port" 'grep -q "port $port is also used by" "$T/out" && grep -q "npm error" "$T/out"'
  kill "$holder"
}
case_load() {
  begin '[services.x]
run = "i=0; while [ $i -lt 20000 ]; do echo line-$i; i=$((i+1)); done"'
  finish
  ok "loses no lines under load" '[ "$(grep -c "│ line-" "$T/out")" = 20000 ]'
}

n=0; jobs=""
for c in output restart missing children stubborn deaf twice closed port load; do
  n=$((n + 1))
  # A sleep length unique to this case, so leftovers can be found by command line.
  ( T="$ROOT/$c"; mkdir "$T"; mark="7$n$$"; "case_$c" > "$ROOT/$c.log" 2>&1 ) & jobs="$jobs $!"
done
for j in $jobs; do wait "$j"; done
cat "$ROOT"/*.log
if grep -q '^FAIL' "$ROOT"/*.log || [ "$(cat "$ROOT"/*.log | grep -c '^ok')" != 15 ]; then echo "some cases failed"; exit 1; fi
echo "all 15 passed"
