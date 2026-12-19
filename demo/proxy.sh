#!/bin/bash
# Runs the proxy in front of a stand-in application, and asks it a few things: first straight, and
# then through a real nginx, as at an edge that ends TLS.
#
#   demo/proxy.sh [PROXY]
#
# PROXY is the program to run, by default the proved build's. tools/oracle_proxy.py stands in for it
# too. It needs docker (for nginx), python3 and curl, and ports 18080 to 18083.
set -euo pipefail
cd "$(dirname "$0")/.."

proxy=$(realpath "${1:-bazel-bin/proxy/proxy}")
run=$(mktemp -d)

stop() {
  docker rm -f edge-gate-demo-nginx > /dev/null 2>&1 || true
  kill "${backend:-}" "${running:-}" "${paced:-}" 2> /dev/null || true
  rm -rf "$run"
}
trap stop EXIT

python3 demo/backend.py 18081 &
backend=$!
"$proxy" 127.0.0.1:18082 127.0.0.1:18081 'GET /health ' 'POST /api/v2/agent/' 2> "$run/proxy.log" &
running=$!
docker run --detach --rm --name edge-gate-demo-nginx --network host \
  --volume "$PWD/demo/nginx-proxy.conf:/etc/nginx/nginx.conf:ro" nginx:alpine > /dev/null
for port in 18081 18082 18080; do
  for _ in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:$port/" && break; sleep 0.1; done
done

failed=0
ask() { # ask PORT WANTED METHOD TARGET WHY [CURL OPTION...]
  local got
  got=$(curl -s -o "$run/body" -w '%{http_code}' --path-as-is -X "$3" "${@:6}" "http://127.0.0.1:$1$4")
  if [ "$got" = "$2" ]; then mark=ok; else mark=WRONG; failed=1; fi
  printf '%-5s %s  %-6s %-44s %s\n' "$mark" "$got" "$3" "$4" "$5"
}

for port in 18082 18080; do
  [ $port = 18082 ] && echo "straight to the proxy" || echo "through nginx"
  ask $port 200 GET    /health                              "an exact path"
  ask $port 200 POST   '/api/v2/agent/checkin?id=7&x=a%20b' "under a rule, with a query and a body" --data 'hello=world'
  ask $port 403 GET    /healthz                             "the rule's space keeps this out"
  ask $port 403 GET    /admin                               "no rule starts it"
  ask $port 403 DELETE /api/v2/agent/7                      "a rule names its method"
  ask $port 403 POST   /api/v2/agent/../../admin            "climbs out of its rule"
  ask $port 403 POST   /api/v2/agent/%2e%2e/admin           "the same, in code"
  ask $port 403 POST   /api/v2/agent//x                     "an empty part of a path"
  ask $port 200 POST   /api/v2/agent/my%20file              "a space in code"
  ask $port 200 POST   /api/v2/agent/caf%C3%A9              "a letter outside ASCII, in code"
  ask $port 403 POST   /api/v2/agent/a%2Fb                  "a slash in code"
  ask $port 403 POST   /api/v2/agent/..%C0%AF..%C0%AFadmin  "a slash in two bytes, which isn't UTF-8"
  ask $port 403 POST   /api/v2/agent/%252e%252e/admin       "dots in code twice"
done

# What nginx would never send: a second request hidden behind the first. The application must see
# one request, and nothing of the second.
hidden=$(printf 'POST /api/v2/agent/a HTTP/1.1\r\nHost: edge\r\nContent-Length: 2\r\n\r\nhiGET /admin HTTP/1.1\r\nHost: edge\r\n\r\n' |
  python3 -c 'import socket,sys; s=socket.create_connection(("127.0.0.1",18082)); s.sendall(sys.stdin.buffer.read()); s.shutdown(1); print(s.makefile("rb").read().decode("latin-1"))')
seen=$(grep -c 'backend saw' <<< "$hidden" || true)
if [ "$seen" = 1 ] && ! grep -q admin <<< "$hidden"; then mark=ok; else mark=WRONG; failed=1; fi
printf '%-5s %s request reached the application from two sent on one connection\n' "$mark" "$seen"

# A body in chunks could hide the same thing, so it is refused outright.
chunked=$(printf 'POST /api/v2/agent/a HTTP/1.1\r\nHost: edge\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n' |
  python3 -c 'import socket,sys; s=socket.create_connection(("127.0.0.1",18082)); s.sendall(sys.stdin.buffer.read()); s.shutdown(1); print(s.makefile("rb").read().decode("latin-1").split("\r\n")[0])')
if [ "$chunked" = 'HTTP/1.1 403 Forbidden' ]; then mark=ok; else mark=WRONG; failed=1; fi
printf '%-5s %-28s a body in chunks\n' "$mark" "$chunked"

# A second proxy that keeps a pace: one request each second for each client, and three at once.
"$proxy" --pace 60 3 127.0.0.1:18083 127.0.0.1:18081 'GET /health ' 2>> "$run/proxy.log" &
paced=$!
for _ in $(seq 50); do curl -s -o /dev/null "http://127.0.0.1:18083/" && break; sleep 0.1; done
echo "with a pace of one each second, and three at once"
got=$(for _ in 1 2 3 4 5; do curl -s -o /dev/null -w '%{http_code} ' "http://127.0.0.1:18083/health"; done)
if [ "$got" = '200 200 200 429 429 ' ]; then mark=ok; else mark=WRONG; failed=1; fi
printf '%-5s %s five requests at once\n' "$mark" "$got"
sleep 1.2
got=$(for _ in 1 2; do curl -s -o /dev/null -w '%{http_code} ' "http://127.0.0.1:18083/health"; done)
if [ "$got" = '200 429 ' ]; then mark=ok; else mark=WRONG; failed=1; fi
printf '%-5s %s         two more, a second later\n' "$mark" "$got"
kill "$paced" 2> /dev/null || true
exit $failed
