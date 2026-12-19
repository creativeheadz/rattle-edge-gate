#!/usr/bin/env python3
"""Sends requests through a proxy that keeps a pace, and checks what it lets through.

    tools/pace-proxy.py PROXY

PROXY is the real proxy. The proofs say that the code in `limit` is the pace, and that the pace lets
no client have more than `(span + ahead) / interval` requests in any stretch of `span`. This checks
the parts that no proof covers: the clock, the table, the client's address, and the arguments.

Each check starts a proxy of its own, so that its clients are new. The counts that have to be exact
are of requests sent well inside one interval, or well after one has gone by.
"""
import os
import socket
import subprocess
import sys
import threading
import time

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)
import oracle  # noqa: E402

GOOD = b"GET /health HTTP/1.1\r\nHost: edge\r\n%s\r\n"
BAD = b"GET /admin HTTP/1.1\r\nHost: edge\r\n\r\n"
RULES = ["GET /health "]
ANSWER = b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: 2\r\n\r\nok"


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Application:
    """Answers every request with `ok`, and counts them."""

    def __init__(self):
        self.count = 0
        self.lock = threading.Lock()
        self.listener = socket.socket()
        self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(512)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self.one, args=(connection,), daemon=True).start()

    def one(self, connection):
        with connection:
            connection.settimeout(10)
            got = b""
            try:
                while b"\r\n\r\n" not in got:
                    more = connection.recv(65536)
                    if not more:
                        break
                    got += more
                with self.lock:
                    self.count += 1
                connection.sendall(ANSWER)
            except OSError:
                pass


class Proxy:
    def __init__(self, program, application, settings, bind="127.0.0.1"):
        self.port = free_port()
        self.bind = bind
        host = f"[{bind}]" if ":" in bind else bind
        command = [program] + settings + [f"{host}:{self.port}", f"127.0.0.1:{application.port}"] + RULES
        self.process = subprocess.Popen(command, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection((bind, self.port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)

    def ask(self, request, source=None):
        """The status of the answer, and its headers."""
        family = socket.AF_INET6 if ":" in self.bind else socket.AF_INET
        with socket.socket(family) as client:
            client.settimeout(10)
            if source:
                client.bind((source, 0))
            client.connect((self.bind, self.port))
            client.sendall(request)
            got = b""
            while True:
                more = client.recv(65536)
                if not more:
                    break
                got += more
        head = got.split(b"\r\n\r\n")[0].split(b"\r\n")
        return int(head[0].split()[1]), head[1:]

    def statuses(self, count, header=b"", source=None):
        return [self.ask(GOOD % header, source)[0] for _ in range(count)]

    def stop(self):
        self.process.kill()
        self.process.wait()


failures = []


def check(what, got, want):
    if got == want:
        print(f"  ok       {what}")
    else:
        print(f"  WRONG    {what}: got {got!r}, wanted {want!r}")
        failures.append(what)


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    program = sys.argv[1]
    application = Application()

    print("one request each second, five at once  (--pace 60 5)")
    proxy = Proxy(program, application, ["--pace", "60", "5"])
    try:
        before = application.count
        first = proxy.statuses(12)
        check("twelve at once: five pass, and seven get 429", first, [200] * 5 + [429] * 7)
        check("the application saw only the five", application.count - before, 5)
        status, headers = proxy.ask(GOOD % b"")
        check("a 429 says how long one interval is", (status, b"Retry-After: 1" in headers), (429, True))
        check("requests that the rule refuses get 403 whatever the pace",
              [proxy.ask(BAD)[0] for _ in range(4)], [403] * 4)
        time.sleep(2.2)
        check("after two seconds and a bit: two more pass", proxy.statuses(5), [200] * 2 + [429] * 3)
        check("another address has its own five", proxy.statuses(7, source="127.0.0.2"), [200] * 5 + [429] * 2)
    finally:
        proxy.stop()

    print("refused requests don't count  (--pace 60 5)")
    proxy = Proxy(program, application, ["--pace", "60", "5"])
    try:
        check("thirty that the rule refuses", [proxy.ask(BAD)[0] for _ in range(30)], [403] * 30)
        check("then five still pass", proxy.statuses(6), [200] * 5 + [429])
    finally:
        proxy.stop()

    print("clients named by a header  (--pace 60 3 --client x-real-ip)")
    proxy = Proxy(program, application, ["--pace", "60", "3", "--client", "x-real-ip"])
    try:
        check("one client: three pass", proxy.statuses(5, b"X-Real-IP: 203.0.113.7\r\n"), [200] * 3 + [429] * 2)
        check("another client has its own three", proxy.statuses(5, b"x-real-ip: 203.0.113.8\r\n"),
              [200] * 3 + [429] * 2)
        check("the first is still out", proxy.statuses(2, b"X-REAL-IP:203.0.113.7\r\n"), [429] * 2)
        check("requests with no such header share one allowance", proxy.statuses(5), [200] * 3 + [429] * 2)
        check("a second header of the name isn't looked at",
              proxy.statuses(2, b"X-Real-IP: 203.0.113.7\r\nX-Real-IP: 198.51.100.1\r\n"), [429] * 2)
    finally:
        proxy.stop()

    print("a flood, against the theorem  (--pace 600 10: one each 100 ms, ten at once)")
    proxy = Proxy(program, application, ["--pace", "600", "10"])
    try:
        interval, ahead = 100, 1000
        before = application.count
        started = time.monotonic()
        passed, results, lock = [], [], threading.Lock()

        def flood():
            while time.monotonic() - started < 4.0:
                status = proxy.ask(GOOD % b"")[0]
                with lock:
                    results.append(status)
                    if status == 200:
                        passed.append(time.monotonic())

        threads = [threading.Thread(target=flood) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        span = (time.monotonic() - started) * 1000
        bound = int((span + ahead) // interval)
        print(f"  {len(results)} requests in {span:.0f} ms, {len(passed)} passed; the theorem allows {bound}")
        check("no more passed than the theorem allows", len(passed) <= bound, True)
        check("nearly as many passed as the pace offers", len(passed) >= bound - 3, True)
        check("the application saw what passed, and no more", application.count - before, len(passed))
        check("every other one got 429", sorted(set(results)), [200, 429])
        worst = max(count_in(passed, start, 1.0) for start in passed)
        check("no second had more than the theorem allows: twenty", worst <= (1000 + ahead) // interval, True)
        print(f"  the busiest second had {worst}")
    finally:
        proxy.stop()

    print("with no pace, nothing is turned away")
    proxy = Proxy(program, application, [])
    try:
        check("two hundred at once", set(proxy.statuses(200)), {200})
    finally:
        proxy.stop()

    print("arguments that aren't as the usage says")
    for settings in (["--pace", "0", "5"], ["--pace", "60", "0"], ["--pace", "60001", "5"], ["--pace", "60"],
                     ["--pace", "x", "5"], ["--client", "X-Real-IP"], ["--client", ""], ["--pace", "60", "1000001"],
                     ["--client"]):
        done = subprocess.run([program] + settings + ["127.0.0.1:1", "127.0.0.1:2"], stderr=subprocess.PIPE, timeout=5)
        check(" ".join(settings), (done.returncode, done.stderr.startswith(b"usage:")), (2, True))

    print()
    if failures:
        print(f"{len(failures)} wrong")
        return 1
    print("all as they should be")
    return 0


def count_in(times, start, length):
    return sum(1 for time_passed in times if start <= time_passed <= start + length)


if __name__ == "__main__":
    sys.exit(main())
