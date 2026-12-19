#!/bin/bash
# Checks deploy/'s units with this user's own systemd, without installing anything for good.
#
#   demo/systemd-check.sh [GATE]
#
# It copies the two units to the manager's run-time folder under other names, with the socket in a
# temporary folder and without the lines that only the system's manager can apply (the users and the
# fences). Then it asks the gate two things through the socket, and removes the copies.
set -euo pipefail
cd "$(dirname "$0")/.."

gate=$(realpath "${1:-bazel-bin/gate/gate}")
units=${XDG_RUNTIME_DIR:?}/systemd/user
run=$(mktemp -d)
mkdir -p "$units"

stop() {
  systemctl --user stop edge-gate-probe.socket 2> /dev/null || true
  rm -f "$units/edge-gate-probe.socket" "$units/edge-gate-probe@.service"
  systemctl --user daemon-reload
  systemctl --user reset-failed 'edge-gate-probe*' 2> /dev/null || true
  rm -rf "$run"
}
trap stop EXIT

sed -E "s|^ListenStream=.*|ListenStream=$run/gate.sock|; /^Socket(User|Group)=/d" \
  deploy/edge-gate.socket > "$units/edge-gate-probe.socket"
sed -E "s|^ExecStart=/usr/local/bin/edge-gate|ExecStart=$gate|
  /^(DynamicUser|NoNewPrivileges|Private|Protect|Restrict|LockPersonality|MemoryMax)/d" \
  'deploy/edge-gate@.service' > "$units/edge-gate-probe@.service"
systemctl --user daemon-reload
systemctl --user start edge-gate-probe.socket

failed=0
ask() { # ask WANTED LINE
  local got
  got=$(printf '%s\r\nHost: edge\r\n\r\n' "$2" | socat -t 5 - "UNIX-CONNECT:$run/gate.sock" | head -n 1 | tr -d '\r')
  if [ "$got" = "$1" ]; then mark=ok; else mark=WRONG; failed=1; fi
  printf '%-5s %-28s %s\n' "$mark" "$got" "$2"
}
ask 'HTTP/1.1 204 No Content' 'GET /health HTTP/1.1'
ask 'HTTP/1.1 403 Forbidden' 'GET /admin HTTP/1.1'
exit $failed
