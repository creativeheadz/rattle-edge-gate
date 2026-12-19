#!/usr/bin/env python3
"""The proxy again, in Python: a stand-in for proxy/src/main.rt, with the same arguments.

    tools/oracle_proxy.py LISTEN UPSTREAM RULE...

It takes its verdicts from tools/oracle.py, the second copy of the rule. tools/compare-proxy.py runs
it or the real proxy against the same requests, and the demo scripts can use it before the real one
is built.
"""
import os
import socket
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle  # noqa: E402

LIMIT = 8192
REFUSED = b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
UNREACHED = b"HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"


def address(text):
    host, _, port = text.rpartition(":")
    return host, int(port)


def read_head(client):
    text = b""
    while len(text) < LIMIT and not oracle.is_complete(text):
        got = client.recv(2048)
        if not got:
            break
        text += got
    return text


def forward(client, upstream, text, head_length, body_length):
    try:
        server = socket.create_connection(upstream, timeout=15)
    except OSError:
        client.sendall(UNREACHED)
        return
    with server:
        server.settimeout(600)
        client.settimeout(600)
        server.sendall(oracle.outgoing(text[:head_length]))
        early = text[head_length:][:body_length]
        server.sendall(early)
        left = body_length - len(early)
        while left > 0:
            got = client.recv(16384)
            if not got:
                break
            part = got[:left]
            server.sendall(part)
            left -= len(part)
        if left > 0:
            server.shutdown(socket.SHUT_WR)
        while True:
            got = server.recv(16384)
            if not got:
                break
            client.sendall(got)


def serve(client, upstream, rules):
    with client:
        try:
            client.settimeout(15)
            text = read_head(client)
            passed = oracle.screen(rules, text)
            if passed is None:
                client.sendall(REFUSED)
            else:
                forward(client, upstream, text, passed[0], passed[1])
        except OSError:
            pass


def main():
    if len(sys.argv) < 3:
        sys.stderr.write("usage: oracle_proxy.py LISTEN UPSTREAM RULE...\n")
        return 2
    listen, upstream = address(sys.argv[1]), address(sys.argv[2])
    rules = [os.fsencode(argument) for argument in sys.argv[3:]]
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(listen)
        listener.listen(128)
        while True:
            client, _ = listener.accept()
            threading.Thread(target=serve, args=(client, upstream, rules), daemon=True).start()


if __name__ == "__main__":
    sys.exit(main())
