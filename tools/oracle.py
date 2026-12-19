#!/usr/bin/env python3
"""The gate's rule again, in Python, as a second opinion.

This is a copy of rule/specs/Request.antt and Head.antt, written without looking at the Rattle code.
A path is the one part that it reads another way: where the rule walks a path one byte at a time,
this takes it apart into pieces, as rule/specs/Shape.antt describes it, and asks Python's own
decoder whether what they say is UTF-8.
tools/compare.py runs the real gate and this on the same requests and reports any difference. The
proofs say that the gate's MIR follows the rule. This checks the parts that no proof covers: the step
from source to MIR, and the reading and writing around the rule.

Run as a program, it behaves as the gate does: the rules are its arguments, a request's head is its
standard input, and the answer is its standard output.
"""
import os
import sys

ALLOWED = b"HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n"
REFUSED = b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n"
LIMIT = 8192


def is_upper(byte):
    return ord("A") <= byte <= ord("Z")


def is_lower(byte):
    return ord("a") <= byte <= ord("z")


def is_digit(byte):
    return ord("0") <= byte <= ord("9")


def is_path_byte(byte):
    return is_upper(byte) or is_lower(byte) or is_digit(byte) or byte in b"-./_~"


def is_visible(byte):
    return ord("!") <= byte <= ord("~")


def doubles(previous, byte):
    return byte == previous and byte in b"./"


def index_of(mark, text):
    for index, byte in enumerate(text):
        if byte == mark:
            return index
    return len(text)


def before(mark, text):
    return text[: index_of(mark, text)]


def after(mark, text):
    return text[index_of(mark, text) + 1 :]


def since(mark, text):
    return text[index_of(mark, text) :]


def is_hex(byte):
    return byte in b"0123456789ABCDEFabcdef"


def may_be_coded(byte):
    return (ord(" ") <= byte <= ord("~") and byte not in b"%./\\") or 128 <= byte


def is_utf8(text):
    try:
        text.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return False
    return True


def said(text):
    """What a path says, or None if it isn't written in right pieces: bytes that a path may write as
    they are, and codes of a `%` and two hex digits for bytes that a code may say."""
    out, at = bytearray(), 0
    while at < len(text):
        if text[at] == ord("%"):
            digits = text[at + 1 : at + 3]
            if len(digits) < 2 or not all(is_hex(digit) for digit in digits):
                return None
            byte = int(digits, 16)
            if not may_be_coded(byte):
                return None
            out.append(byte)
            at += 3
        elif is_path_byte(text[at]):
            out.append(text[at])
            at += 1
        else:
            return None
    return bytes(out)


def clean(previous, text):
    words = said(text)
    return words is not None and not any(doubles(*pair) for pair in zip(bytes([previous]) + words, words))


def is_method(text):
    return 0 < len(text) and all(is_upper(byte) for byte in text)


def is_path(text):
    return text.startswith(b"/") and clean(0, text) and is_utf8(said(text))


def is_version(text):
    return text in (b"HTTP/1.1\r", b"HTTP/1.0\r")


def well_formed(line):
    space = ord(" ")
    rest = after(space, line)
    target = before(space, rest)
    return (
        is_version(after(space, rest))
        and is_method(before(space, line))
        and is_path(before(ord("?"), target))
        and all(is_visible(byte) for byte in since(ord("?"), target))
    )


def admits(rules, head):
    feed = ord("\n")
    line = before(feed, head)
    return (
        index_of(feed, head) < len(head)
        and well_formed(line)
        and any(line.startswith(rule) for rule in rules)
    )


def reply(rules, head):
    return ALLOWED if admits(rules, head) else REFUSED


# ---- rule/specs/Head.antt

MOST = 99_999_999_999


def is_name_byte(byte):
    return is_upper(byte) or is_lower(byte) or is_digit(byte) or byte in b"-_"


def is_value_byte(byte):
    return is_visible(byte) or byte in b" \t"


def lower(byte):
    return byte + 32 if is_upper(byte) else byte


def named(wanted, name):
    return len(name) == len(wanted) and all(lower(byte) == letter for byte, letter in zip(name, wanted))


def is_header(line):
    carriage, colon = ord("\r"), ord(":")
    text = before(carriage, line)
    return (
        since(carriage, line) == b"\r"
        and index_of(colon, text) < len(text)
        and 0 < index_of(colon, text)
        and all(is_name_byte(byte) for byte in before(colon, text))
        and all(is_value_byte(byte) for byte in after(colon, text))
    )


def name_of(line):
    return before(ord(":"), before(ord("\r"), line))


def number(so_far, digits):
    for byte in digits:
        if not (is_digit(byte) and so_far <= MOST):
            return None
        so_far = so_far * 10 + (byte - ord("0"))
    return so_far


def digits_of(line):
    value = after(ord(":"), before(ord("\r"), line))
    return value[1:] if value.startswith(b" ") else value


def stated(line):
    digits = digits_of(line)
    return number(0, digits) if 0 < len(digits) else None


def frame(seen, so_far, at, text):
    feed = ord("\n")
    while True:
        if not index_of(feed, text) < len(text):
            return None
        line = before(feed, text)
        at += index_of(feed, text) + 1
        text = after(feed, text)
        if line == b"\r":
            return (at, so_far)
        if not is_header(line):
            return None
        if named(b"transfer-encoding", name_of(line)):
            return None
        if named(b"content-length", name_of(line)):
            if seen:
                return None
            length = stated(line)
            if length is None:
                return None
            seen, so_far = True, length


def screen(rules, text):
    """Where the head ends and how long the body is, or None if it may not be passed on."""
    if not admits(rules, text):
        return None
    feed = ord("\n")
    return frame(False, 0, index_of(feed, text) + 1, after(feed, text))


def is_hop(line):
    name = name_of(line)
    return any(named(wanted, name) for wanted in (b"connection", b"keep-alive", b"proxy-connection", b"upgrade"))


def outgoing(head):
    """The head to pass on: no headers about this connection, and one that asks to close."""
    feed, out, rest, is_first = ord("\n"), b"", head, True
    while True:
        end = index_of(feed, rest)
        if end == len(rest):
            return out
        line, rest = rest[:end], rest[end + 1 :]
        if line == b"\r":
            return out + b"Connection: close\r\n\r\n"
        if is_first or not is_hop(line):
            out += line + b"\n"
        is_first = False


def is_complete(head):
    line_is_empty = False
    for byte in head:
        if byte == ord("\n"):
            if line_is_empty:
                return True
            line_is_empty = True
        elif byte != ord("\r"):
            line_is_empty = False
    return False


# ---- mask/specs/Mask.antt

HIGHEST = 99_999_999


def is_gap(byte):
    return byte in b" \t\n\r"


def word_length(text):
    for index, byte in enumerate(text):
        if is_gap(byte):
            return index
    return len(text)


def masked(most, text):
    """Each word that is longer than `most` as stars, and every other byte as it is."""
    out, rest = bytearray(), text
    while rest:
        length = word_length(rest)
        if length == 0:
            out.append(rest[0])
            rest = rest[1:]
        else:
            out += b"*" * length if length > most else rest[:length]
            rest = rest[length:]
    return bytes(out)


def mask_number(so_far, digits):
    for byte in digits:
        if not (is_digit(byte) and so_far <= HIGHEST):
            return None
        so_far = so_far * 10 + (byte - ord("0"))
    return so_far


def limit_of(arguments):
    limit = mask_number(0, arguments[1] if len(arguments) > 1 else b"")
    return limit if limit is not None and len(arguments) > 1 else 0


# ---- limit/specs/Pace.antt

PACE_MOST = 2**61
SLOTS = 65_521


def arrive(interval, ahead, due, now):
    """When the next request is due after one at `now`, or None if that one is refused."""
    if now > PACE_MOST or interval > PACE_MOST or ahead > PACE_MOST:
        return None
    following = max(due, now) + interval
    return following if following <= now + ahead else None


def admitted(interval, ahead, due, times):
    count = 0
    for now in times:
        following = arrive(interval, ahead, due, now)
        if following is not None:
            count, due = count + 1, following
    return count


def slot_of(key):
    slot = 0
    for byte in key:
        slot = (slot * 257 + byte) % SLOTS
    return slot


def read_head(descriptor):
    head = b""
    while len(head) < LIMIT:
        got = os.read(descriptor, 1024)
        if not got:
            break
        head += got
        if is_complete(head):
            break
    return head


def main():
    rules = [os.fsencode(argument) for argument in sys.argv[1:]]
    try:
        head = read_head(0)
        answer = reply(rules, head)
        while answer:
            answer = answer[os.write(1, answer) :]
    except OSError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
