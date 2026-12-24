#!/usr/bin/env bash
# Smoke test of the image. Usage: tests/smoke.sh <image>
# Needs no network beyond Docker itself; Open Food Facts is switched off.
set -euo pipefail

IMAGE=${1:?usage: smoke.sh <image>}
WORK=$(mktemp -d)
NAME=buybutler-smoke-$$
# Use the caller's IDs so the test can edit and clean up what the container
# writes; abc must not be root.
PUID=$(id -u); PGID=$(id -g)
[[ $PUID != 0 ]] || { PUID=1000; PGID=1000; }
PASSWORD="smoke test password"

cleanup() {
    docker rm -fv "$NAME" >/dev/null 2>&1 || true
    docker run --rm --entrypoint sh -v "$WORK:/w" "$IMAGE" -c 'rm -rf /w/* /w/.[!.]*' >/dev/null 2>&1 || true
    rm -rf "$WORK"
}
trap cleanup EXIT

fail() { echo "FAIL: $*" >&2; docker logs "$NAME" >&2 2>&1 || true; exit 1; }

# With pipefail, `docker logs | grep -q` fails at random (SIGPIPE).
in_log() { local out; out=$(docker logs "$NAME" 2>&1); grep -qE -- "$1" <<<"$out"; }

wait_healthy() {
    for _ in $(seq 1 60); do
        [[ $(docker inspect -f '{{.State.Health.Status}}' "$NAME") == healthy ]] && return 0
        sleep 2
    done
    fail "container did not become healthy"
}

start() {
    docker rm -fv "$NAME" >/dev/null 2>&1 || true
    docker run -d --name "$NAME" -e PUID="$PUID" -e PGID="$PGID" -e TZ=Europe/Berlin \
        -e BUYBUTLER_OFF_LOOKUP=false -e BUYBUTLER_EXPORT_SECONDS=10 -v "$WORK/config:/config" "$IMAGE" >/dev/null
    wait_healthy
}

wait_for_exit() {
    for _ in $(seq 1 30); do
        [[ $(docker inspect -f '{{.State.Status}}' "$NAME") == running ]] || return 0
        sleep 1
    done
    return 1
}

# An HTTP request from inside the container, with a cookie jar, so the test
# needs no published port. Prints the status, then the body.
http() { # method path [json]
    docker exec -i "$NAME" python3 - "$@" <<'EOF'
import http.cookiejar, json, os, sys, urllib.request
method, path = sys.argv[1], sys.argv[2]
body = sys.argv[3].encode() if len(sys.argv) > 3 else None
jar = http.cookiejar.MozillaCookieJar("/tmp/smoke-cookies")
if os.path.exists(jar.filename):
    jar.load(ignore_discard=True)
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
req = urllib.request.Request("http://127.0.0.1:8080" + path, data=body, method=method,
                             headers={"X-Buybutler": "1", "Content-Type": "application/json"})
try:
    with opener.open(req, timeout=10) as r:
        status, kind, data = r.status, r.headers.get("Content-Type", ""), r.read()
except urllib.error.HTTPError as e:
    status, kind, data = e.code, e.headers.get("Content-Type", ""), e.read()
# Binary files (fonts, wasm) only need their status.
text = data.decode() if kind.startswith(("text/", "application/json")) else f"<{len(data)} bytes {kind}>"
jar.save(ignore_discard=True)
print(status)
print(text)
EOF
}

status_of() { head -n1 <<<"$1"; }

for bad in "BUYBUTLER_PORT=eighty" "BUYBUTLER_OFF_LOOKUP=maybe" "BUYBUTLER_SESSION_DAYS=0" "BUYBUTLER_CURRENCY=EURO" \
           "BUYBUTLER_EXPORT=sometimes" "BUYBUTLER_EXPORT_SECONDS=5" "BUYBUTLER_TRASH_DAYS=many" \
           "BUYBUTLER_PUBLIC_URL=http://buybutler.example.com"; do
    echo "== $bad stops the container"
    docker rm -fv "$NAME" >/dev/null 2>&1 || true
    docker run -d --name "$NAME" -e "$bad" "$IMAGE" >/dev/null
    wait_for_exit || fail "kept running with $bad"
    in_log "ERROR: ${bad%%=*} must be" || fail "no message about ${bad%%=*}"
done

echo "== start"
mkdir -p "$WORK/config"
start
in_log 'BASED ON IMAGES FROM LINUXSERVER\.IO' || fail "no start banner"
in_log '"event":"starting","version":"[0-9]+\.[0-9]+\.[0-9]+"' || fail "no starting line with the version"
in_log '"event":"no_user_yet"' || fail "no hint to create a user"
[[ $(stat -c %u "$WORK/config") == "$PUID" ]] || fail "/config not owned by PUID"
[[ -f $WORK/config/buybutler.sqlite3 ]] || fail "no database"
[[ $(stat -c %u "$WORK/config/buybutler.sqlite3") == "$PUID" ]] || fail "database not owned by PUID"

PS=$(docker exec "$NAME" ps -eo user,args)
USERS=$(awk '/python3 -m buybutler run/ && !/awk/ {print $1}' <<<"$PS")
[[ -n $USERS ]] || fail "service not running"
[[ $USERS != *root* ]] || fail "service runs as root: $USERS"
[[ $PS != *"busybox crond"* ]] || fail "crond runs although the app needs no cron"

# pgrep -o (the oldest): `pgrep | head -n1` fails at random under pipefail.
PID=$(docker exec "$NAME" pgrep -o -f 'python3 -m buybutler run')
ENVIRON=$(docker exec --user abc "$NAME" sh -c "tr '\\0' '\\n' </proc/$PID/environ")
grep -qx 'HOME=/config' <<<"$ENVIRON" || fail "the service's HOME is not /config"
[[ $(docker exec "$NAME" date +%Z) == CE*T ]] || fail "TZ not applied"
in_log '"ts":"[0-9T:.-]+\+0[12]:00","level":"INFO","event":"starting"' || fail "log time not local with its offset"

echo "== interface and API"
R=$(http GET /); [[ $(status_of "$R") == 200 ]] || fail "/ returned $(status_of "$R")"
for f in /static/app.js /static/css/tokens.css /static/css/fonts/Anton-Regular-latin.woff2 /static/css/fonts/Anton-Regular-latin-ext.woff2 /static/css/fonts/Archivo-Variable-latin-ext.woff2 \
         /static/vendor/zxing/reader.js /static/vendor/zxing/zxing_reader.wasm \
         /static/vendor/zxing/writer.js /static/vendor/zxing/zxing_writer.wasm /manifest.webmanifest \
         /sw.js; do
    R=$(http GET "$f"); [[ $(status_of "$R") == 200 ]] || fail "$f returned $(status_of "$R")"
done
R=$(http GET /api/products); [[ $(status_of "$R") == 401 ]] || fail "API answered without login"

echo "== user, login, a rating"
OUT=$(printf '%s\n' "$PASSWORD" | docker exec -i "$NAME" buybutler user add smoke --password-stdin)
grep -q "Added smoke (admin)" <<<"$OUT" || fail "user add: $OUT"
R=$(http POST /api/session "{\"username\":\"smoke\",\"password\":\"wrong password!\"}")
[[ $(status_of "$R") == 401 ]] || fail "wrong password accepted"
R=$(http POST /api/session "{\"username\":\"smoke\",\"password\":\"$PASSWORD\"}")
[[ $(status_of "$R") == 200 ]] || fail "login failed: $R"
R=$(http POST /api/products '{"name":"Smoke bread","barcode":"4000000000001"}')
[[ $(status_of "$R") == 201 ]] || fail "product not created: $R"
R=$(http POST /api/products/1/ratings '{"buy_again":false,"stars":2,"reason":"Too dry","store":"Corner shop"}')
[[ $(status_of "$R") == 201 ]] || fail "rating not created: $R"
grep -q '"created_at":"20[0-9-]*T' <<<"$R" || fail "rating has no time stamp"
R=$(http POST /api/products/1/ratings '{"buy_again":true,"client_id":"0f8fad5b-d9cb-469f-a165-70867728950e"}')
[[ $(status_of "$R") == 200 || $(status_of "$R") == 201 ]] || fail "rating with client_id not created: $R"
R=$(http POST /api/products/1/ratings '{"buy_again":true,"client_id":"0f8fad5b-d9cb-469f-a165-70867728950e"}')
[[ $(status_of "$R") == 200 ]] || fail "repeated request was not answered with the first rating: $R"
R=$(http POST /api/products/1/prices '{"amount_cents":249,"quantity":500,"unit":"g","on_offer":true}')
[[ $(status_of "$R") == 201 ]] || fail "price not created: $R"
grep -q '"unit_price":{"amount_cents":498,"per":"kg"}' <<<"$R" || fail "no unit price: $R"
[[ -z $(find "$WORK/config" -user 0 -print -quit) ]] || fail "files in /config owned by root"
if grep -rq "$PASSWORD" "$WORK/config" 2>/dev/null; then fail "password stored in clear text"; fi

echo "== shopping list"
R=$(http POST /api/shopping '{"product_id":1,"quantity":"2x"}')
[[ $(status_of "$R") == 201 ]] || fail "shopping item not added: $R"
ITEM=$(sed -n 2p <<<"$R" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
R=$(http PATCH "/api/shopping/$ITEM" '{"checked":true}')
grep -q '"checked":true' <<<"$R" || fail "shopping item not ticked: $R"

echo "== two-factor login"
R=$(http POST /api/account/totp "{\"password\":\"$PASSWORD\"}")
[[ $(status_of "$R") == 200 ]] || fail "authenticator setup failed: $R"
grep -q '"uri":"otpauth://totp/' <<<"$R" || fail "no otpauth address: $R"
R=$(http POST /api/session/passkey/options '{}')
[[ $(status_of "$R") == 404 ]] || fail "passkeys on without BUYBUTLER_PUBLIC_URL: $R"
OUT=$(docker exec "$NAME" buybutler user reset-2fa smoke)
grep -q "Two-factor login of smoke removed" <<<"$OUT" || fail "reset-2fa: $OUT"
in_log '"event":"login_succeeded"' || fail "no login line"
if in_log '"smoke"'; then fail "user name in the log"; fi

echo "== backup through the wrapper"
docker exec "$NAME" buybutler backup >/dev/null || fail "backup failed"
BACKUP=$(find "$WORK/config/backups" -name 'buybutler-*.sqlite3' | head -n1)
[[ -n $BACKUP ]] || fail "no backup file"
[[ $(stat -c %u "$BACKUP") == "$PUID" ]] || fail "backup not owned by PUID"

echo "== the readable copy"
OUT=$(docker exec "$NAME" buybutler export) || fail "export failed"
grep -q "Readable copy in /config/export" <<<"$OUT" || fail "export: $OUT"
COPY=$WORK/config/export/1-home/products/1-smoke-bread/product.md
[[ -f $COPY ]] || fail "no product.md in the readable copy"
grep -q '^barcode: "4000000000001"$' "$COPY" || fail "barcode not in the copy"
grep -q 'reason: "Too dry"' "$COPY" || fail "rating not in the copy"
grep -q 'amount: 2.49, quantity: 500, unit: "g", offer: true' "$COPY" || fail "price not in the copy"
[[ -f $WORK/config/export/FORMAT.md && -f $WORK/config/export/1-home/list.md ]] || fail "FORMAT.md or list.md missing"
[[ -z $(find "$WORK/config/export" ! -user "$PUID" -print -quit) ]] || fail "readable copy not owned by PUID"

echo "== restart and re-create keep the data"
docker restart "$NAME" >/dev/null
wait_healthy
R=$(http GET /api/products?verdict=all)
[[ $(status_of "$R") == 200 ]] || fail "session lost after restart: $R"
grep -q 'Smoke bread' <<<"$R" || fail "product lost after restart"
docker rm -fv "$NAME" >/dev/null
start
R=$(http POST /api/session "{\"username\":\"smoke\",\"password\":\"$PASSWORD\"}")
[[ $(status_of "$R") == 200 ]] || fail "login failed after re-create"
R=$(http GET /api/products/1)
grep -q 'Too dry' <<<"$R" || fail "rating lost after re-create"
grep -q '"amount_cents":249' <<<"$R" || fail "price lost after re-create"

echo "== a changed PUID takes the files over"
docker rm -fv "$NAME" >/dev/null
OLD_PUID=$PUID
PUID=$((OLD_PUID + 1))
start
[[ $(stat -c %u "$WORK/config/buybutler.sqlite3") == "$PUID" ]] || fail "database not handed to the new PUID"
[[ -z $(find "$WORK/config" ! -user "$PUID" -print -quit) ]] || fail "files still owned by the old PUID"
R=$(http POST /api/session "{\"username\":\"smoke\",\"password\":\"$PASSWORD\"}")
[[ $(status_of "$R") == 200 ]] || fail "login failed after the PUID change"
R=$(http POST /api/products '{"name":"After the PUID change"}')
[[ $(status_of "$R") == 201 ]] || fail "no write after the PUID change: $R"

echo "== the copy is written on its own, as the new PUID"
COPY=$WORK/config/export/1-home/products/2-after-the-puid-change/product.md
for _ in $(seq 1 30); do [[ -f $COPY ]] && break; sleep 1; done
[[ -f $COPY ]] || fail "the readable copy was not written within 30 s of a change"
[[ $(stat -c %u "$COPY") == "$PUID" ]] || fail "readable copy not owned by the new PUID"
in_log '"event":"export_written"' || fail "no export line in the log"
if in_log 'After the PUID change'; then fail "product name in the log"; fi

echo "== a deleted product goes to the trash, the export can be switched off"
R=$(http DELETE /api/products/2); [[ $(status_of "$R") == 204 ]] || fail "product not deleted: $R"
for _ in $(seq 1 30); do [[ ! -e $COPY ]] && break; sleep 1; done
[[ ! -e $COPY ]] || fail "deleted product still in the readable copy"
[[ -n $(find "$WORK/config/trash" -maxdepth 1 -name '2-after-the-puid-change-*' -print -quit) ]] || fail "deleted product not in the trash"
docker rm -fv "$NAME" >/dev/null
docker run -d --name "$NAME" -e PUID="$PUID" -e PGID="$PGID" -e BUYBUTLER_OFF_LOOKUP=false -e BUYBUTLER_EXPORT=false \
    -v "$WORK/config:/config" "$IMAGE" >/dev/null
wait_healthy
in_log '"event":"export_disabled"' || fail "no line saying the export is off"

echo "== ordered stop"
docker stop -t 20 "$NAME" >/dev/null
[[ $(docker inspect -f '{{.State.ExitCode}}' "$NAME") == 0 ]] || fail "exit code not 0"
in_log '"event":"shutting down"' || fail "no shutdown line"

echo "OK"
