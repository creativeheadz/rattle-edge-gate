#!/bin/bash
# Runs the gate behind a real nginx and asks it a few things.
#
#   demo/gate.sh [GATE]
#
# GATE is the program to run, by default the proved build's. tools/oracle.py stands in for it too.
# It needs docker (for nginx), systemd-socket-activate, python3 and curl, and ports 18080 and 18081.
set -euo pipefail
cd "$(dirname "$0")/.."

gate=$(realpath "${1:-bazel-bin/gate/gate}")
run=$(mktemp -d)
mkdir "$run/socket"
chmod 755 "$run" "$run/socket"

stop() {
  docker rm -f edge-gate-demo-nginx > /dev/null 2>&1 || true
  kill "${backend:-}" "${listener:-}" 2> /dev/null || true
  rm -rf "$run"
}
trap stop EXIT

python3 demo/backend.py 18081 &
backend=$!

# One gate for each connection, with the connection as its input and output. A real edge has systemd
# do this, with deploy/edge-gate.socket.
systemd-socket-activate --accept --inetd --listen "$run/socket/gate.sock" \
  "$gate" 'GET /health ' 'POST /api/v2/agent/' 2> "$run/listener.log" &
listener=$!
for _ in $(seq 50); do [ -S "$run/socket/gate.sock" ] && break; sleep 0.1; done
chmod 666 "$run/socket/gate.sock"

docker run --detach --rm --name edge-gate-demo-nginx --network host \
  --volume "$PWD/demo/nginx-gate.conf:/etc/nginx/nginx.conf:ro" \
  --volume "$run/socket:/run/edge-gate" nginx:alpine > /dev/null
for _ in $(seq 50); do curl -s -o /dev/null http://127.0.0.1:18080/ && break; sleep 0.1; done

failed=0
ask() { # ask WANTED METHOD TARGET WHY
  local got
  got=$(curl -s -o "$run/body" -w '%{http_code}' --path-as-is -X "$2" "http://127.0.0.1:18080$3")
  if [ "$got" = "$1" ]; then mark=ok; else mark=WRONG; failed=1; fi
  printf '%-5s %s  %-6s %-44s %s\n' "$mark" "$got" "$2" "$3" "$4"
}

echo "rules: 'GET /health ' and 'POST /api/v2/agent/'"
ask 200 GET    /health                              "an exact path"
ask 200 POST   '/api/v2/agent/checkin?id=7&x=a%20b' "under a rule, with a query"
ask 403 GET    /healthz                             "the rule's space keeps this out"
ask 403 GET    /admin                               "no rule starts it"
ask 403 DELETE /api/v2/agent/7                      "a rule names its method"
ask 403 POST   /api/v2/agent/../../admin            "climbs out of its rule"
ask 403 POST   /api/v2/agent/%2e%2e/admin           "the same, in code"
ask 403 POST   /api/v2/agent//x                     "an empty part of a path"
ask 200 POST   /api/v2/agent/my%20file              "a space in code"
ask 200 POST   /api/v2/agent/caf%C3%A9              "a letter outside ASCII, in code"
ask 403 POST   /api/v2/agent/a%2Fb                  "a slash in code"
ask 403 POST   /api/v2/agent/..%C0%AF..%C0%AFadmin  "a slash in two bytes, which isn't UTF-8"
ask 403 POST   /api/v2/agent/%252e%252e/admin       "dots in code twice"
ask 403 POST   '/api/v2/agent/..\admin'             "a backslash"
ask 403 GET    '/health?'                           "the rule wants a space after the path"
exit $failed
