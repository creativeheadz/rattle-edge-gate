#!/usr/bin/env python3
"""Sends requests through a proxy, and compares what reaches the application with what should.

    tools/compare-proxy.py PROXY [COUNT [SEED]]

PROXY is the program to try: the real proxy, or tools/oracle_proxy.py. This starts an application
that answers each request with a copy of every byte that it was sent. So one look at the answer shows
whether the proxy passed the request on, and exactly what it passed. tools/oracle.py says what that
should be: nothing at all and a `403` for a request that the rule refuses, and otherwise the head
without the headers about the connection, and as much of the body as the head states.

The requests are tools/compare.py's whole heads, made at random and mostly near the edge of the rule,
with bodies that are short, right or too long.
"""
import importlib.util
import os
import random
import socket
import subprocess
import sys
import threading
import time

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
import oracle  # noqa: E402

spec = importlib.util.spec_from_file_location("compare", os.path.join(here, "compare.py"))
compare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)

RULE_SETS = [
    [b"GET /health ", b"POST /api/v2/agent/"],
    [b"GET /", b"POST /", b"PUT /a.b/", b"DELETE /api"],
    [b""],
    [],
]
MARK = b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def read_all(connection):
    parts = []
    while True:
        try:
            got = connection.recv(65536)
        except OSError:
            break
        if not got:
            break
        parts.append(got)
    return b"".join(parts)


def echo_one(connection):
    """Answers with every byte that it gets, once the request is whole or the sender has stopped."""
    with connection:
        connection.settimeout(10)
        got = b""
        while b"\r\n\r\n" not in got:
            try:
                more = connection.recv(65536)
            except OSError:
                more = b""
            if not more:
                break
            got += more
        head, separator, body = got.partition(b"\r\n\r\n")
        length = 0
        for line in head.split(b"\r\n")[1:]:
            name, _, value = line.partition(b":")
            if name.lower() == b"content-length":
                length = int(value)
        while separator and len(body) < length:
            try:
                more = connection.recv(65536)
            except OSError:
                more = b""
            if not more:
                break
            body += more
        try:
            connection.sendall(MARK + head + separator + body)
        except OSError:
            pass


def echo_server(listener):
    while True:
        try:
            connection, _ = listener.accept()
        except OSError:
            return
        threading.Thread(target=echo_one, args=(connection,), daemon=True).start()


def ask(port, sent):
    with socket.create_connection(("127.0.0.1", port), timeout=10) as client:
        client.settimeout(10)
        try:
            client.sendall(sent)
            client.shutdown(socket.SHUT_WR)
        except OSError:
            pass
        return read_all(client)


def expected(rules, sent):
    passed = oracle.screen(rules, sent)
    if passed is None:
        return oracle.REFUSED
    head_length, body_length = passed
    return MARK + oracle.outgoing(sent[:head_length]) + sent[head_length:][:body_length]


GOOD_HEADERS = [b"Host: edge", b"User-Agent: curl/8.5.0", b"Accept: */*", b"X-Forwarded-For: 203.0.113.7",
                b"Connection: keep-alive", b"connection: close", b"Keep-Alive: timeout=5", b"Upgrade: h2c",
                b"Proxy-Connection: keep-alive", b"Cookie: a=1; b=\"2\"", b"X-Empty:", b"Content-Type: text/plain"]
SIZES = [0, 1, 5, 2047, 2048, 2049, 8192, 16384, 16385, 70000]


def good_case(rng):
    """A request that some rule set here passes on, with a body that is short, right or too long."""
    line = compare.good(rng)
    headers = [rng.choice(GOOD_HEADERS) for _ in range(rng.randint(0, 5))]
    size = rng.choice(SIZES)
    if size or rng.randrange(2):
        headers.insert(rng.randint(0, len(headers)), b"Content-Length: " + str(size).encode())
    head = line + b"".join(header + b"\r\n" for header in headers) + b"\r\n"
    body = bytes(rng.randrange(256) for _ in range(min(size, 64))) * (size // 64 + 1)
    sent = rng.choice([size, size, size, size // 2, size + 7, size + 40])
    tail = rng.choice([b"", b"", b"GET /admin HTTP/1.1\r\nHost: edge\r\n\r\n"])
    return head + (body + tail)[:sent] if sent <= size else head + body[:size] + (tail or b"extra..")


def cases(count, seed):
    rng = random.Random(seed)
    made = []
    for _ in range(count):
        if rng.randrange(2):
            made.append(good_case(rng))
            continue
        _, head = compare.head_case(rng)
        body = rng.choice([b"", b"", b"hello", b"x" * 12, b"GET /admin HTTP/1.1\r\n\r\n", b"x" * 20000])
        made.append(head + body)
    return made


def main():
    arguments = sys.argv[1:]
    if not arguments:
        print(__doc__)
        return 2
    proxy = arguments[0]
    count = int(arguments[1]) if len(arguments) > 1 else 400
    seed = int(arguments[2]) if len(arguments) > 2 else 1

    upstream = socket.socket()
    upstream.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    upstream.bind(("127.0.0.1", 0))
    upstream.listen(128)
    threading.Thread(target=echo_server, args=(upstream,), daemon=True).start()
    upstream_port = upstream.getsockname()[1]

    different = passed_on = asked = 0
    share = max(1, count // len(RULE_SETS))
    for number, rules in enumerate(RULE_SETS):
        port = free_port()
        command = [proxy, f"127.0.0.1:{port}", f"127.0.0.1:{upstream_port}"] + [os.fsdecode(rule) for rule in rules]
        process = subprocess.Popen(command, stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=1).close()
                    break
                except OSError:
                    time.sleep(0.05)
            for sent in cases(share, seed + number):
                want = expected(rules, sent)
                got = ask(port, sent)
                asked += 1
                passed_on += want != oracle.REFUSED
                if got != want:
                    different += 1
                    if different <= 8:
                        print(f"rules {rules!r}\n  sent   {sent[:300]!r}\n  got    {got[:300]!r}\n  wanted {want[:300]!r}")
            if process.poll() is not None:
                print(f"the proxy ended by itself, with status {process.returncode}")
                different += 1
        finally:
            process.kill()
            process.wait()
    print(f"{asked} requests, {passed_on} passed on, {asked - passed_on} refused, {different} different")
    return 1 if different else 0


if __name__ == "__main__":
    sys.exit(main())
