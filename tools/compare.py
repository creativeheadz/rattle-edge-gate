#!/usr/bin/env python3
"""Runs a gate and tools/oracle.py on the same requests, and reports any difference.

    tools/compare.py GATE [COUNT [SEED]]                compare the gate with the oracle
    tools/compare.py --antt FILE [COUNT [SEED]]         write the oracle's verdicts as theorems for antt
    tools/compare.py --antt-head FILE [COUNT [SEED]]    the same, for whole heads and `screen`
    tools/compare.py --antt-letters FILE [COUNT [SEED]] the same, for paths in code and `is_path`
    tools/compare.py --antt-mask FILE [COUNT [SEED]]    the same, for texts and the masker
    tools/compare.py --antt-pace FILE [COUNT [SEED]]    the same, for series of requests and the pace
    tools/compare.py --mask MASK [COUNT [SEED]]         compare the masker with the oracle

The requests are made by breaking good ones: a byte changed, added, dropped or doubled, a part
swapped for an odd one, the head cut short. So most are near the edge of the rule, where a mistake
would show. Rules are drawn at random too.

With --antt, each verdict becomes a theorem that the rule itself gives that answer, proved by `refl`.
So `antt` checks the oracle against the rule, and this program checks the gate against the oracle.
"""
import os
import random
import subprocess
import sys
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle  # noqa: E402

METHODS = [b"GET", b"POST", b"PUT", b"HEAD", b"DELETE", b"PATCH", b"OPTIONS", b"get", b"G3T", b"", b"GE T"]
GOOD_SEGMENTS = [b"api", b"v2", b"agent", b"health", b"checkin", b"a.b", b"x_y", b"~u", b"A-1", b"a%20b", b"%41",
                 b"my%2Bfile%3a1", b"%7Eu", b"x%40y%2c", b"caf%C3%A9", b"%e2%82%ac5", b"%F0%9F%98%80", b"%C8%9Bar%C4%83",
                 b"%EF%BC%8F", b"%ed%9f%bf%ee%80%80", b"%F4%8F%BF%BF", b"%C2%80%DF%BF%E0%A0%80"]
# Letters cut short, written in too many bytes, halves of a UTF-16 pair, past the last letter, and
# bytes that start nothing. `%C0%AF` and `%E0%80%AF` are a `/` to an application that reads loosely.
BAD_LETTERS = [b"%C3", b"caf%C3%A9%A9", b"%C3x", b"%C3/%A9", b"%A9", b"%C0%AF", b"%C1%81", b"%C0%AE%C0%AE",
               b"%E0%80%AF", b"%E0%9F%BF", b"%F0%80%80%AF", b"%F0%8F%BF%BF", b"%ED%A0%80", b"%ED%BF%BF",
               b"%F4%90%80%80", b"%F5%80%80%80", b"%FF", b"%FE", b"%F8%88%80%80%80", b"%E2%82", b"%E2%28%A1",
               b"%F0%9F%98", b"%C3%A9%C3", b"%c3%28", b"%e2%82%2e", b"%C3%2Fa", b"%80", b"%BF%BF"]
SEGMENTS = GOOD_SEGMENTS + BAD_LETTERS + [
    b"..", b".", b"", b"%2e%2e", b".%2E", b"%2f", b"a%2Fb", b"%25", b"%252e", b"x%5Cy", b"%00", b"%0a", b"%7F",
    b"%", b"%4", b"%zz", b"%4g", b"a%", b"%%41", b"\\", b"a b", b"\x00", b"caf\xc3\xa9", b"..;", b"a?b", b"#f",
    b"a%3Fb"]
QUERIES = [b"", b"", b"?", b"?id=7", b"?a=1&b=%20", b"?x=../..", b"?q=a b", b"?q=\x7f", b"??", b"?a#b"]
VERSIONS = [b"HTTP/1.1", b"HTTP/1.1", b"HTTP/1.0", b"HTTP/2.0", b"HTTP/1.1 ", b"http/1.1", b"HTTP/1.", b""]
ENDINGS = [b"\r\n", b"\r\n", b"\r\n", b"\n", b"\r", b"", b"\r\r\n", b"\n\r\n"]
TAILS = [b"", b"\r\n", b"Host: edge\r\n\r\n", b"Host: edge\r\nX: GET /health HTTP/1.1\r\n\r\n"]
RULES = [b"GET /health ", b"GET /health", b"POST /api/v2/agent/", b"GET /", b"GET ", b"", b"DELETE /api",
         b"POST /api/v2/agent/checkin ", b"GET /health HTTP/1.1\r", b"PUT /a.b/"]
ODD_BYTES = bytes([0, 9, 10, 13, 32, 34, 35, 37, 37, 46, 47, 63, 92, 127, 128, 255]) + b"AZaz09-_~!FGfg25CcEe8"


# The bytes on each side of every line that UTF-8 draws, and a few from the middle.
EDGES = [0x41, 0x7E, 0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0, 0xC1, 0xC2, 0xDF, 0xE0, 0xE1, 0xEC, 0xED, 0xEE,
         0xEF, 0xF0, 0xF1, 0xF3, 0xF4, 0xF5, 0xFF, 0x85, 0xA9, 0xB0]


def letters(rng):
    """A part of a path in code, of bytes near the edges of what UTF-8 allows. About one in three is
    made of whole letters."""
    if rng.randrange(3) == 0:
        text = "".join(chr(rng.choice([0x41, 0x80, 0xE9, 0x7FF, 0x800, 0x20AC, 0xD7FF, 0xE000, 0xFFFD, 0x10000,
                                       0x1F600, 0x10FFFF])) for _ in range(rng.randint(1, 3))).encode("utf-8")
    else:
        text = bytes(rng.choice(EDGES) for _ in range(rng.randint(1, 5)))
    return b"".join(b"%%%02X" % byte if rng.randrange(4) else b"%%%02x" % byte for byte in text)


def good(rng):
    method = rng.choice(METHODS[:7])
    path = b"/" + b"/".join(rng.choice(GOOD_SEGMENTS) for _ in range(rng.randint(0, 4)))
    if rng.randrange(3) == 0:
        path += (b"" if path.endswith(b"/") else b"/") + letters(rng)
    return method + b" " + path + rng.choice(QUERIES[:5]) + b" " + rng.choice(VERSIONS[:3]) + b"\r\n"


def any_line(rng):
    method = rng.choice(METHODS)
    path = rng.choice([b"/", b"/", b"", b"//", b"http://h/"]) + b"/".join(
        rng.choice(SEGMENTS) for _ in range(rng.randint(0, 5)))
    return (method + rng.choice([b" ", b" ", b"  ", b"\t", b""]) + path + rng.choice(QUERIES)
            + rng.choice([b" ", b" ", b"  ", b""]) + rng.choice(VERSIONS) + rng.choice(ENDINGS))


def broken(rng, line):
    data = bytearray(line)
    for _ in range(rng.randint(1, 3)):
        where = rng.randrange(len(data) + 1)
        kind = rng.randrange(5)
        if kind == 0 and data:
            data[min(where, len(data) - 1)] = rng.choice(ODD_BYTES)
        elif kind == 1:
            data.insert(where, rng.choice(ODD_BYTES))
        elif kind == 2 and data:
            del data[min(where, len(data) - 1)]
        elif kind == 3 and data:
            spot = min(where, len(data) - 1)
            data.insert(spot, data[spot])
        else:
            del data[where:]
    return bytes(data)


def case(rng):
    kind = rng.randrange(10)
    if kind < 3:
        line = good(rng)
    elif kind < 6:
        line = broken(rng, good(rng))
    else:
        line = any_line(rng)
    head = line + rng.choice(TAILS)
    rules = [rng.choice(RULES) for _ in range(rng.randint(0, 3))]
    if rng.randrange(4) == 0:
        rules.append(before_some(rng, line))
    return rules, head


HEADERS = [b"Host: edge", b"Content-Length: 5", b"content-length:0", b"Content-Length: 12345", b"Accept: */*",
           b"Transfer-Encoding: chunked", b"transfer-encoding:x", b"Connection: keep-alive", b"X-A_b: \t v",
           b"Content-Length: 5 ", b"Content-Length:  5", b"Content-Length: 0x5", b"Content-Length: -1",
           b"Content-Length: 99999999999", b"Content-Length: 999999999999", b"Content-Length: 100000000000",
           b"Content-Length: 1000000000000", b"Content-Length:", b"Bad Name: x", b": x", b"NoColon", b" Folded: x",
           b"Name : x", b"X: caf\xc3\xa9", b"X: a\x00b", b"X: a\rb", b"Upgrade: websocket", b"Content-Lengths: 5",
           b"Content-Lengt: 5", b"X:", b"Expect: 100-continue"]
HEADER_ENDINGS = [b"\r\n", b"\r\n", b"\r\n", b"\r\n", b"\n", b"\r", b"\r\r\n", b""]
HEAD_ENDINGS = [b"\r\n", b"\r\n", b"\r\n", b"\n", b"", b"\r\n\r\n", b"\r\nbody"]


def head_case(rng):
    """A whole head, for `screen`: mostly a good line with headers that are good, odd or broken."""
    line = good(rng) if rng.randrange(8) else any_line(rng)
    text = line
    for _ in range(rng.randint(0, 4)):
        header = rng.choice(HEADERS)
        if rng.randrange(6) == 0:
            header = broken(rng, header)
        text += header + rng.choice(HEADER_ENDINGS)
    text += rng.choice(HEAD_ENDINGS)
    if rng.randrange(10) == 0:
        text = broken(rng, text)
    rules = [rng.choice(RULES) for _ in range(rng.randint(0, 2))]
    rules.append(before_some(rng, line) if rng.randrange(3) else b"")
    return rules, text


def head_cases(count, seed):
    rng = random.Random(seed)
    return [head_case(rng) for _ in range(count)]


def before_some(rng, line):
    return line[: rng.randrange(len(line) + 1)]


def cases(count, seed):
    rng = random.Random(seed)
    return [case(rng) for _ in range(count)]


def usable(rules):
    """A program can't be given an argument with a zero byte in it."""
    return all(0 not in rule for rule in rules)


def run(gate, rules, head):
    done = subprocess.run([gate] + [os.fsdecode(rule) for rule in rules], input=head,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
    return done.returncode, done.stdout


def antt_list(data):
    return "[]" if not data else "[ " + ", ".join(str(byte) for byte in data) + " ]"


def write_antt(path, count, seed):
    lines = [
        "-- The oracle's verdicts on requests made at random, as theorems about the rule. tools/compare.py",
        f"-- wrote this, with --antt {count} {seed}. `refl` proves each by running the rule.",
        "",
        "from Prim.Native.Nat use ℕ",
        "from Rattle.rule.specs.Request use admits",
        "from std.Bool use false, true",
        "from std.List use List, [], ◌∷◌",
        "from std.Path use refl, ◌≡◌",
        "",
    ]
    admitted = 0
    for number, (rules, head) in enumerate(cases(count, seed)):
        verdict = oracle.admits(rules, head)
        admitted += verdict
        rule_list = "[]" if not rules else "[ " + ", ".join(antt_list(rule) for rule in rules) + " ]"
        lines += [
            f"case_{number} : admits {'(' + rule_list + ')' if rules else '[]'} {'(' + antt_list(head) + ')' if head else '[]'} ≡ {'true' if verdict else 'false'}",
            f"case_{number} = refl",
            "",
        ]
    with open(path, "w") as file:
        file.write("\n".join(lines))
    print(f"wrote {path}: {count} cases, {admitted} admitted")


def write_antt_head(path, count, seed):
    lines = [
        "-- The oracle's answers on whole heads made at random, as theorems about `screen`. tools/compare.py",
        f"-- wrote this, with --antt-head {count} {seed}. `refl` proves each by running the rule.",
        "",
        "from Prim.Native.Nat use ℕ",
        "from Rattle.rule.specs.Head use screen",
        "from std.List use List, [], ◌∷◌",
        "from std.Option use none, some",
        "from std.Path use refl, ◌≡◌",
        "",
    ]
    passed = 0
    for number, (rules, head) in enumerate(head_cases(count, seed)):
        got = oracle.screen(rules, head)
        passed += got is not None
        verdict = "none" if got is None else f"some ({got[0]}, {got[1]})"
        rule_list = "[]" if not rules else "(" + "[ " + ", ".join(antt_list(rule) for rule in rules) + " ]" + ")"
        head_list = "(" + antt_list(head) + ")" if head else "[]"
        lines += [f"case_{number} : screen {rule_list} {head_list} ≡ {verdict}", f"case_{number} = refl", ""]
    with open(path, "w") as file:
        file.write("\n".join(lines))
    print(f"wrote {path}: {count} heads, {passed} passed on")


def write_antt_letters(path, count, seed):
    """Paths whose last part is in code, near the edges of UTF-8. The oracle asks Python's decoder
    whether each is UTF-8, so this checks the rule's own reading of UTF-8 against Python's."""
    lines = [
        "-- The oracle's verdicts on paths in code, as theorems about `is_path`. tools/compare.py wrote this,",
        f"-- with --antt-letters {count} {seed}. `refl` proves each by running the rule.",
        "",
        "from Prim.Native.Nat use ℕ",
        "from Rattle.rule.specs.Request use is_path",
        "from std.Bool use false, true",
        "from std.List use List, [], ◌∷◌",
        "from std.Path use refl, ◌≡◌",
        "",
    ]
    rng = random.Random(seed)
    passed = 0
    for number in range(count):
        text = b"/" + rng.choice([b"", b"a/", b"caf%C3%A9/"]) + letters(rng) + rng.choice([b"", b"", b"/b", b"%41"])
        if rng.randrange(8) == 0:
            text = broken(rng, text)
        verdict = oracle.is_path(text)
        passed += verdict
        lines += [f"case_{number} : is_path {'(' + antt_list(text) + ')' if text else '[]'} ≡ {'true' if verdict else 'false'}",
                  f"case_{number} = refl", ""]
    with open(path, "w") as file:
        file.write("\n".join(lines))
    print(f"wrote {path}: {count} paths, {passed} are paths")


WORDS = [b"user", b"admin", b"password", b"hunter2", b"key-0123456789-abcdefghijklmnopqrstuvwxyz", b"x" * 15, b"y" * 16,
         b"z" * 17, b"2026-12-19T19:45:21Z", b"203.0.113.172", b"***", b"a*b", b"caf\xc3\xa9", b"\x00\x01", b"=",
         b"Bearer", b"eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.abc", b"-----BEGIN", b"KEY-----", b"p@ss w0rd", b""]
GAPS = [b" ", b" ", b" ", b"\n", b"\t", b"\r\n", b"  ", b""]


def mask_case(rng):
    """A text of words short and long, with every kind of gap, and a limit near their lengths."""
    text = b"".join(rng.choice(WORDS) + rng.choice(GAPS) for _ in range(rng.randint(0, 9)))
    if rng.randrange(6) == 0:
        text = broken(rng, text) if text else text
    most = rng.choice([0, 1, 2, 7, 14, 15, 16, 17, 20, 40, 1000])
    return most, text


def mask_cases(count, seed):
    rng = random.Random(seed)
    return [mask_case(rng) for _ in range(count)]


def write_antt_mask(path, count, seed):
    lines = [
        "-- The oracle's answers on texts made at random, as theorems about `masked`. tools/compare.py wrote",
        f"-- this, with --antt-mask {count} {seed}. `refl` proves each by running the definition.",
        "",
        "from Prim.Native.Nat use ℕ",
        "from Rattle.mask.specs.Mask use masked",
        "from std.List use List, [], ◌∷◌",
        "from std.Path use refl, ◌≡◌",
        "",
    ]
    hidden = 0
    for number, (most, text) in enumerate(mask_cases(count, seed)):
        got = oracle.masked(most, text)
        hidden += got != text
        lines += [f"case_{number} : masked {most} {'(' + antt_list(text) + ')' if text else '[]'} ≡ {'(' + antt_list(got) + ')' if got else '[]'}",
                  f"case_{number} = refl", ""]
    with open(path, "w") as file:
        file.write("\n".join(lines))
    print(f"wrote {path}: {count} texts, {hidden} with something hidden")


def pace_case(rng):
    """A pace, a time that is due, and a series of times: bursts, steady runs and long waits, with
    now and then a number near the limit."""
    interval = rng.choice([0, 1, 7, 100, 1000, 8571, 60000, oracle.PACE_MOST, oracle.PACE_MOST + 1])
    ahead = rng.choice([0, 1, 5, 20]) * min(interval, 60000) + rng.choice([0, 0, 0, 1, 999])
    if rng.randrange(12) == 0:
        ahead = rng.choice([oracle.PACE_MOST, oracle.PACE_MOST + 1])
    now = rng.choice([0, 0, 5, 1000, 123456, oracle.PACE_MOST - 3000])
    due = rng.choice([0, 0, now, now + interval, now + ahead, now + ahead + 1, 2**64 - 1])
    times = []
    for _ in range(rng.randint(0, 14)):
        now += rng.choice([0, 0, 0, 1, max(1, min(interval, 60000) // 2), min(interval, 60000), 3 * min(interval, 60000), 2500])
        times.append(now)
    if rng.randrange(8) == 0:
        rng.shuffle(times)
    return interval, ahead, due, times


def write_antt_pace(path, count, seed):
    lines = [
        "-- The oracle's counts on series of requests made at random, as theorems about the pace, and",
        f"-- its slots for keys made at random. tools/compare.py wrote this, with --antt-pace {count} {seed}.",
        "-- `refl` proves each by running the rule.",
        "",
        "from Prim.Native.Nat use ℕ",
        "from Rattle.limit.specs.Pace use admitted, slot_of",
        "from std.List use List, [], ◌∷◌",
        "from std.Path use refl, ◌≡◌",
        "",
    ]
    rng = random.Random(seed)
    let_in = 0
    for number in range(count):
        interval, ahead, due, times = pace_case(rng)
        got = oracle.admitted(interval, ahead, due, times)
        let_in += got
        # The theorem, tried on this series: `never_more` says that this can't fail.
        if times and oracle.PACE_MOST >= interval > 0:
            assert got * interval <= max(times) - min(times) + ahead, (interval, ahead, due, times)
        lines += [f"case_{number} : admitted {interval} {ahead} {due} {'(' + antt_list(times) + ')' if times else '[]'} ≡ {got}",
                  f"case_{number} = refl", ""]
        key = bytes(rng.randrange(256) for _ in range(rng.choice([0, 1, 4, 4, 8, 16, 40])))
        lines += [f"slot_{number} : slot_of {'(' + antt_list(key) + ')' if key else '[]'} ≡ {oracle.slot_of(key)}",
                  f"slot_{number} = refl", ""]
    with open(path, "w") as file:
        file.write("\n".join(lines))
    print(f"wrote {path}: {count} series with {let_in} requests admitted, and {count} slots")


def compare_mask(mask, count, seed):
    different = 0
    for number, (most, text) in enumerate(mask_cases(count, seed)):
        done = subprocess.run([mask, str(most)], input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        got, want = (done.returncode, done.stdout), (0, oracle.masked(most, text))
        if got != want:
            different += 1
            if different <= 10:
                print(f"case {number}: limit {most} text {text!r}\n  mask   {got!r}\n  oracle {want!r}")
    print(f"{count} texts, {different} different")
    return 1 if different else 0


def reads_badly(head):
    """What is wrong with an admitted head's path as Python's own decoder reads it, if anything.

    rule/specs/Lemmas/Codes.antt proves these of the rule's `decode`. This checks them of a decoder
    that an application would really use."""
    line = oracle.before(ord("\n"), head)
    target = oracle.before(ord(" "), oracle.after(ord(" "), line))
    path = oracle.before(ord("?"), target)
    once = urllib.parse.unquote_to_bytes(path)
    if once != oracle.said(path):
        return "it reads other bytes than the pieces say"
    if urllib.parse.unquote_to_bytes(once) != once:
        return "it reads something else the second time"
    if b".." in once or b"//" in once or b"\\" in once or any(byte < 32 or byte == 127 for byte in once):
        return "it reads a pair of dots or slashes, a backslash, or a byte that doesn't print"
    try:
        once.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        return "it reads bytes that aren't UTF-8"
    if once.split(b"/") != [urllib.parse.unquote_to_bytes(part) for part in path.split(b"/")]:
        return "its folders aren't the ones that the path writes"
    return None


def compare(gate, count, seed):
    different = skipped = admitted = 0
    for number, (rules, head) in enumerate(cases(count, seed)):
        if not usable(rules):
            skipped += 1
            continue
        want = (0, oracle.reply(rules, head))
        got = run(gate, rules, head)
        admitted += want[1] == oracle.ALLOWED
        if got[1] == oracle.ALLOWED and reads_badly(head):
            different += 1
            print(f"case {number}: head {head!r} is admitted, but {reads_badly(head)}")
        if got != want:
            different += 1
            if different <= 10:
                print(f"case {number}: rules {rules!r} head {head!r}\n  gate   {got!r}\n  oracle {want!r}")
    ran = count - skipped
    print(f"{ran} requests, {admitted} admitted, {ran - admitted} refused, {different} different")
    return 1 if different else 0


def main():
    arguments = sys.argv[1:]
    if not arguments:
        print(__doc__)
        return 2
    if arguments[0] in ("--antt-mask", "--mask"):
        count = int(arguments[2]) if len(arguments) > 2 else 300
        seed = int(arguments[3]) if len(arguments) > 3 else 1
        if arguments[0] == "--mask":
            return compare_mask(arguments[1], count, seed)
        write_antt_mask(arguments[1], count, seed)
        return 0
    if arguments[0] == "--antt-pace":
        count = int(arguments[2]) if len(arguments) > 2 else 300
        seed = int(arguments[3]) if len(arguments) > 3 else 1
        write_antt_pace(arguments[1], count, seed)
        return 0
    if arguments[0] == "--antt-letters":
        count = int(arguments[2]) if len(arguments) > 2 else 300
        seed = int(arguments[3]) if len(arguments) > 3 else 1
        write_antt_letters(arguments[1], count, seed)
        return 0
    if arguments[0] == "--antt-head":
        count = int(arguments[2]) if len(arguments) > 2 else 300
        seed = int(arguments[3]) if len(arguments) > 3 else 1
        write_antt_head(arguments[1], count, seed)
        return 0
    if arguments[0] == "--antt":
        path = arguments[1]
        count = int(arguments[2]) if len(arguments) > 2 else 300
        seed = int(arguments[3]) if len(arguments) > 3 else 1
        write_antt(path, count, seed)
        return 0
    count = int(arguments[1]) if len(arguments) > 1 else 2000
    seed = int(arguments[2]) if len(arguments) > 2 else 1
    return compare(arguments[0], count, seed)


if __name__ == "__main__":
    sys.exit(main())
