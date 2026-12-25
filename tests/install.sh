#!/bin/sh
# Tests install.sh with the built `up` and a pretend release. Usage: tests/install.sh [path to up]
set -u
UP=${1:-./up}
T=$(mktemp -d "${TMPDIR:-/tmp}/up-install.XXXXXX"); trap 'kill $server 2>/dev/null; rm -rf "$T"' EXIT
fail=0; ok() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; cat "$T/out"; fail=1; fi; }
mkdir "$T/release" "$T/home"
cp "$UP" "$T/release/up"
(cd "$T/release" && for s in macos-arm64 macos-x86_64 linux-x86_64 linux-arm64; do tar -czf up-$s.tar.gz up; done
 if command -v sha256sum >/dev/null; then sha256sum *.gz; else shasum -a 256 *.gz; fi > SHA256SUMS)
port=$((20000 + $$ % 20000))
python3 -m http.server "$port" --bind 127.0.0.1 --directory "$T/release" >/dev/null 2>&1 & server=$!
for _ in 1 2 3 4 5 6 7 8 9 10; do curl -fs "http://127.0.0.1:$port/" >/dev/null && break; sleep 0.3; done
run() { env -i HOME="$T/home" SHELL=/bin/zsh PATH="$1/usr/bin:/bin:/usr/sbin:/sbin" UP_DOWNLOAD_URL="http://127.0.0.1:$port$2" sh < install.sh > "$T/out" 2>&1; code=$?; }
bin=$T/home/.local/bin
run "" ""; ok "installs a working program" '[ $code = 0 ] && "$bin/up" --version | grep -q "^up "'
ok "says how to finish" 'grep -q "echo .export PATH=.*zshrc" "$T/out"'
run "$bin:" ""; ok "updates, and sees it is on PATH" '[ $code = 0 ] && grep -q "type: up" "$T/out"'
ok "leaves nothing else behind" '[ "$(ls -A "$bin")" = up ] && [ "$(ls -A "$T/home")" = .local ]'
rm "$bin/up"
run "" /missing; ok "a missing download installs nothing" '[ $code = 1 ] && [ -z "$(ls -A "$bin")" ]'
for f in "$T"/release/*.gz; do echo x >> "$f"; done
run "" ""; ok "a damaged download installs nothing" '[ $code = 1 ] && grep -q checksum "$T/out" && [ -z "$(ls -A "$bin")" ]'
exit $fail
