#!/usr/bin/env python3
"""Loads a proxy: many clients at once, one large upload, and one slow answer.

    tools/stress-proxy.py PROXY [CLIENTS [REQUESTS]]

It starts an application of its own behind the proxy, and checks every answer. It prints how many
requests a second went through, and how much memory the proxy held at its fullest.
"""
import hashlib
import os
import socket
import subprocess
import sys
import threading
import time

RULES = ["GET /health ", "POST /api/v2/agent/", "GET /slow "]


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def serve_one(connection):
    """Answers with the size and the SHA-256 of the body, or slowly for /slow."""
    with connection:
        connection.settimeout(60)
        got = b""
        while b"\r\n\r\n" not in got:
            more = connection.recv(65536)
            if not more:
                return
            got += more
        head, _, body = got.partition(b"\r\n\r\n")
        length = 0
        for line in head.split(b"\r\n")[1:]:
            name, _, value = line.partition(b":")
            if name.lower() == b"content-length":
                length = int(value)
        digest, seen = hashlib.sha256(body), len(body)
        while seen < length:
            more = connection.recv(1 << 20)
            if not more:
                break
            digest.update(more)
            seen += len(more)
        if head.startswith(b"GET /slow "):
            connection.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n")
            for number in range(5):
                connection.sendall(b"data: %d\n\n" % number)
                time.sleep(0.2)
            return
        answer = b"%d %s" % (seen, digest.hexdigest().encode())
        connection.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\nContent-Length: %d\r\n\r\n%s" % (len(answer), answer))


def application(listener):
    while True:
        try:
            connection, _ = listener.accept()
        except OSError:
            return
        threading.Thread(target=serve_one, args=(connection,), daemon=True).start()


def ask(port, request, chunks=()):
    with socket.create_connection(("127.0.0.1", port), timeout=120) as client:
        client.sendall(request)
        for chunk in chunks:
            client.sendall(chunk)
        parts = []
        while True:
            got = client.recv(65536)
            if not got:
                break
            parts.append(got)
        return b"".join(parts)


def memory_of(pid):
    with open(f"/proc/{pid}/status") as status:
        for line in status:
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    return 0


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    proxy = sys.argv[1]
    clients = int(sys.argv[2]) if len(sys.argv) > 2 else 64
    requests = int(sys.argv[3]) if len(sys.argv) > 3 else 200

    listener = socket.socket()
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1024)
    threading.Thread(target=application, args=(listener,), daemon=True).start()
    port = free_port()
    process = subprocess.Popen([proxy, f"127.0.0.1:{port}", f"127.0.0.1:{listener.getsockname()[1]}"] + RULES)
    failed = []
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.05)

        # Many clients at once: half of the requests are admitted, and half are refused.
        body = b"x" * 300
        good = b"POST /api/v2/agent/checkin HTTP/1.1\r\nHost: edge\r\nContent-Length: 300\r\n\r\n" + body
        want_good = b"300 " + hashlib.sha256(body).hexdigest().encode()
        bad = b"GET /admin HTTP/1.1\r\nHost: edge\r\n\r\n"

        def client(number):
            for turn in range(requests):
                try:
                    if (number + turn) % 2:
                        if not ask(port, good).endswith(want_good):
                            failed.append("a good request got a wrong answer")
                    elif not ask(port, bad).startswith(b"HTTP/1.1 403 "):
                        failed.append("a bad request wasn't refused")
                except OSError as error:
                    failed.append(f"{type(error).__name__}: {error}")

        start = time.time()
        threads = [threading.Thread(target=client, args=(number,)) for number in range(clients)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        took = time.time() - start
        print(f"{clients} clients at once: {clients * requests} requests in {took:.1f} s, "
              f"{clients * requests / took:.0f} a second, {len(failed)} wrong")

        # One large upload, sent in pieces. The application counts and hashes what arrives.
        size, piece = 256 << 20, os.urandom(1 << 20)
        digest = hashlib.sha256()
        for _ in range(size >> 20):
            digest.update(piece)
        head = b"POST /api/v2/agent/eventlog-upload HTTP/1.1\r\nHost: edge\r\nContent-Length: %d\r\n\r\n" % size
        start = time.time()
        answer = ask(port, head, (piece for _ in range(size >> 20)))
        took = time.time() - start
        right = answer.endswith(b"%d %s" % (size, digest.hexdigest().encode()))
        print(f"an upload of {size >> 20} MiB: {'arrived whole' if right else 'WRONG'}, "
              f"in {took:.1f} s, {(size >> 20) / took:.0f} MiB a second")
        if not right:
            failed.append("the upload")

        # An answer that comes a piece at a time has to arrive a piece at a time.
        with socket.create_connection(("127.0.0.1", port), timeout=30) as slow:
            slow.sendall(b"GET /slow HTTP/1.1\r\nHost: edge\r\n\r\n")
            start, firsts = time.time(), []
            while True:
                got = slow.recv(65536)
                if not got:
                    break
                firsts.append(time.time() - start)
        spread = firsts[-1] - firsts[0] if firsts else 0
        streamed = len(firsts) >= 4 and spread > 0.5
        print(f"a slow answer: {len(firsts)} pieces over {spread:.1f} s, {'as they came' if streamed else 'NOT as they came'}")
        if not streamed:
            failed.append("the slow answer")

        print(f"the proxy held at most {memory_of(process.pid) / 1024:.0f} MiB")
        if process.poll() is not None:
            failed.append(f"the proxy ended by itself, with status {process.returncode}")
    finally:
        process.kill()
        process.wait()
    for line in sorted(set(failed))[:5]:
        print("wrong:", line)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
