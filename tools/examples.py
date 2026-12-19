#!/usr/bin/env python3
"""Writes rule/proofs/Examples.antt and HeadExamples.antt: verdicts that the proof checker computes.

Each example is a theorem that `admits rules head` is `true` or `false`, or that `screen rules head`
gives some end of the head and length of the body, or nothing. `refl` proves each, which means by
running the rule. Edit the tables below and run this again to change them.
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import oracle  # noqa: E402

RULES = [b"GET /health ", b"POST /api/v2/agent/"]

# (name, what it shows, the head, whether it is admitted)
EXAMPLES = [
    ("health", "An exact path, since the rule ends with a space.",
     b"GET /health HTTP/1.1\r\nHost: edge\r\n\r\n", True),
    ("checkin", "A path under a rule, with a query.",
     b"POST /api/v2/agent/checkin?id=7&name=a%20b HTTP/1.1\r\nHost: edge\r\n\r\n", True),
    ("old_version", "HTTP/1.0 is a version too.",
     b"GET /health HTTP/1.0\r\n\r\n", True),
    ("no_rule", "A clean request that no rule starts.",
     b"GET /admin HTTP/1.1\r\n\r\n", False),
    ("longer_path", "The rule's space keeps `/healthz` out.",
     b"GET /healthz HTTP/1.1\r\n\r\n", False),
    ("other_method", "A rule names its method.",
     b"DELETE /api/v2/agent/7 HTTP/1.1\r\n\r\n", False),
    ("dot_dot", "A path that climbs out of its rule.",
     b"POST /api/v2/agent/../../admin HTTP/1.1\r\n\r\n", False),
    ("coded_dots", "The same in code. A code may not say a dot.",
     b"POST /api/v2/agent/%2e%2e/admin HTTP/1.1\r\n\r\n", False),
    ("half_coded_dots", "One dot as it is and one in code.",
     b"POST /api/v2/agent/.%2E/admin HTTP/1.1\r\n\r\n", False),
    ("coded_space", "A space in code, which a path may say.",
     b"POST /api/v2/agent/my%20file HTTP/1.1\r\n\r\n", True),
    ("coded_signs", "Other bytes that print, in code with capital or small hex digits.",
     b"POST /api/v2/agent/a%2Bb%3a%40%7e HTTP/1.1\r\n\r\n", True),
    ("coded_rule", "A rule is matched on the bytes as they are written, so its own part isn't in code.",
     b"GET /%68ealth HTTP/1.1\r\n\r\n", False),
    ("coded_slash", "A slash in code, which one application reads as a slash and another doesn't.",
     b"POST /api/v2/agent/a%2Fb HTTP/1.1\r\n\r\n", False),
    ("coded_percent", "A `%` in code, which would be a code again if it were read twice.",
     b"POST /api/v2/agent/%252e%252e/admin HTTP/1.1\r\n\r\n", False),
    ("coded_backslash", "A backslash in code.",
     b"POST /api/v2/agent/..%5Cadmin HTTP/1.1\r\n\r\n", False),
    ("coded_zero", "A zero byte in code.",
     b"POST /api/v2/agent/a%00b HTTP/1.1\r\n\r\n", False),
    ("coded_feed", "A line feed in code.",
     b"POST /api/v2/agent/a%0d%0aX: y HTTP/1.1\r\n\r\n", False),
    ("coded_letter", "A letter outside ASCII, in code as UTF-8 writes it.",
     b"POST /api/v2/agent/caf%C3%A9 HTTP/1.1\r\n\r\n", True),
    ("coded_letters", "Letters of two, three and four bytes.",
     b"POST /api/v2/agent/%C8%9Bar%C4%83/%E2%82%AC/%F0%9F%98%80 HTTP/1.1\r\n\r\n", True),
    ("bare_letter", "The same letter as it is. A path writes a byte past `~` in code.",
     b"POST /api/v2/agent/caf\xc3\xa9 HTTP/1.1\r\n\r\n", False),
    ("half_letter", "A letter that the path's end cuts short.",
     b"POST /api/v2/agent/caf%C3 HTTP/1.1\r\n\r\n", False),
    ("split_letter", "A letter with a slash between its bytes.",
     b"POST /api/v2/agent/caf%C3/%A9 HTTP/1.1\r\n\r\n", False),
    ("long_slash", "A slash in two bytes, which UTF-8 doesn't allow and a loose reader takes.",
     b"POST /api/v2/agent/..%C0%AF..%C0%AFadmin HTTP/1.1\r\n\r\n", False),
    ("long_dots", "Dots in two bytes each.",
     b"POST /api/v2/agent/%C0%AE%C0%AE/admin HTTP/1.1\r\n\r\n", False),
    ("longer_slash", "A slash in three bytes.",
     b"POST /api/v2/agent/a%E0%80%AFb HTTP/1.1\r\n\r\n", False),
    ("longest_slash", "A slash in four bytes.",
     b"POST /api/v2/agent/a%F0%80%80%AFb HTTP/1.1\r\n\r\n", False),
    ("half_pair", "Half of a pair that UTF-16 uses, which is no letter.",
     b"POST /api/v2/agent/%ED%A0%80 HTTP/1.1\r\n\r\n", False),
    ("past_last", "A number past the last letter that there is.",
     b"POST /api/v2/agent/%F4%90%80%80 HTTP/1.1\r\n\r\n", False),
    ("stray_byte", "A byte that only goes on a letter, with no letter to go on.",
     b"POST /api/v2/agent/a%80b HTTP/1.1\r\n\r\n", False),
    ("half_code", "A `%` with one hex digit.",
     b"POST /api/v2/agent/a%4 HTTP/1.1\r\n\r\n", False),
    ("no_code", "A `%` with something else after it.",
     b"POST /api/v2/agent/100%zz HTTP/1.1\r\n\r\n", False),
    ("bare_percent", "A `%` that ends the path.",
     b"POST /api/v2/agent/100% HTTP/1.1\r\n\r\n", False),
    ("two_slashes", "An empty part of a path.",
     b"POST /api/v2/agent//x HTTP/1.1\r\n\r\n", False),
    ("backslash", "A backslash, which some servers read as a slash.",
     b"POST /api/v2/agent/..\\admin HTTP/1.1\r\n\r\n", False),
    ("zero_byte", "A zero byte in the path.",
     b"POST /api/v2/agent/a\x00b HTTP/1.1\r\n\r\n", False),
    ("two_spaces", "A second space before the target.",
     b"GET  /health HTTP/1.1\r\n\r\n", False),
    ("extra_part", "A fourth part of the line.",
     b"GET /health /admin HTTP/1.1\r\n\r\n", False),
    ("tab", "A tab in place of a space.",
     b"GET\t/health HTTP/1.1\r\n\r\n", False),
    ("lower_case", "A method in small letters.",
     b"get /health HTTP/1.1\r\n\r\n", False),
    ("whole_address", "A target that names a host.",
     b"GET http://inside/health HTTP/1.1\r\n\r\n", False),
    ("other_version", "A version that isn't 1.0 or 1.1.",
     b"GET /health HTTP/2.0\r\n\r\n", False),
    ("bare_line_feed", "A line that ends with no carriage return.",
     b"GET /health HTTP/1.1\n\n", False),
    ("unfinished", "A line that hasn't ended.",
     b"GET /health HTTP/1.1", False),
    ("nothing", "No bytes at all.",
     b"", False),
]


# (name, what it shows, the head). The oracle says what `screen` gives, and antt checks that it is so.
HEADS = [
    ("plain", "No body: the head ends after its empty line.",
     b"GET /health HTTP/1.1\r\nHost: edge\r\n\r\n"),
    ("with_body", "A stated length. What follows the empty line isn't looked at.",
     b"POST /api/v2/agent/checkin HTTP/1.1\r\nHost: edge\r\nContent-Length: 5\r\n\r\nhello"),
    ("no_headers", "A request line and an empty line.",
     b"GET /health HTTP/1.0\r\n\r\n"),
    ("any_case", "A header's name in any case.",
     b"POST /api/v2/agent/x HTTP/1.1\r\ncontent-LENGTH:12\r\n\r\n"),
    ("refused_line", "A first line that the rule refuses.",
     b"GET /admin HTTP/1.1\r\nHost: edge\r\n\r\n"),
    ("chunked", "A body in chunks, which would have to be counted another way.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n"),
    ("chunked_any_case", "The same, in other letters.",
     b"POST /api/v2/agent/x HTTP/1.1\r\ntransfer-ENCODING: chunked\r\n\r\n"),
    ("two_lengths", "Two lengths, even the same one twice.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nContent-Length: 5\r\nContent-Length: 5\r\n\r\n"),
    ("signed_length", "A length with a sign.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nContent-Length: +5\r\n\r\n"),
    ("huge_length", "A length past the limit.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nContent-Length: 999999999999999999999\r\n\r\n"),
    ("folded", "A line that starts with a space, which old proxies join to the line before.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nHost: edge\r\n Transfer-Encoding: chunked\r\n\r\n"),
    ("space_before_colon", "A space between a name and its colon.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nTransfer-Encoding : chunked\r\n\r\n"),
    ("bare_feed", "A header that ends with no carriage return.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nHost: edge\n\r\n"),
    ("stray_return", "A carriage return inside a value.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nHost: ed\rge\r\n\r\n"),
    ("zero_in_value", "A zero byte inside a value.",
     b"POST /api/v2/agent/x HTTP/1.1\r\nHost: ed\x00ge\r\n\r\n"),
    ("unfinished_head", "A head with no empty line yet.",
     b"GET /health HTTP/1.1\r\nHost: edge\r\n"),
]


def antt_list(data: bytes, indent: str = "    ") -> str:
    if not data:
        return "[]"
    words = [str(byte) + "," for byte in data]
    words[-1] = words[-1][:-1]
    lines, line = [], "[ " + words[0]
    for word in words[1:]:
        if len(indent) + len(line) + 1 + len(word) > 98:
            lines.append(line)
            line = indent + word
        else:
            line += " " + word
    lines.append(line + " ]")
    return "\n".join(lines)


def show(data: bytes) -> str:
    text = data.decode("latin-1").encode("unicode_escape").decode("ascii")
    return text.replace("`", "\\x60")


out = [
    "-- Requests whose verdicts the checker computes. `refl` proves each one by running the rule, so this",
    "-- file fails to check if the rule ever gives another answer.",
    "--",
    "-- tools/examples.py writes this file. Edit its table, and run it again.",
    "",
    "from Prim.Native.Nat use ℕ",
    "from Rattle.rule.specs.Request use admits",
    "from std.Bool use false, true",
    "from std.List use List, [], ◌∷◌",
    "from std.Path use refl, ◌≡◌",
    "",
]
for index, rule in enumerate(RULES):
    out += [f"-- `{show(rule)}`", f"abbrev rule_{index} : List ℕ", f"rule_{index} = {antt_list(rule)}", ""]
out += ["abbrev pub rules : List (List ℕ)",
        "rules = [ " + ", ".join(f"rule_{i}" for i in range(len(RULES))) + " ]", ""]
for name, why, head, admitted in EXAMPLES:
    verdict = "true" if admitted else "false"
    out += [
        f"-- {why}",
        f"-- `{show(head)}`",
        f"abbrev {name}-head : List ℕ",
        f"{name}-head = {antt_list(head)}",
        "",
        f"pub {name} : admits rules {name}-head ≡ {verdict}",
        f"{name} = refl",
        "",
    ]
path = pathlib.Path(__file__).resolve().parent.parent / "rule" / "proofs" / "Examples.antt"
path.write_text("\n".join(out))
print(f"wrote {path}: {len(EXAMPLES)} examples")

out = [
    "-- Whole heads, and what `screen` makes of each: where the head ends and how long its body is, or",
    "-- nothing if it may not be passed on. `refl` proves each one by running the rule.",
    "--",
    "-- tools/examples.py writes this file. Edit its table, and run it again.",
    "",
    "from Prim.Native.Nat use ℕ",
    "from Rattle.rule.crate.proofs.Examples use rules",
    "from Rattle.rule.specs.Head use screen",
    "from std.List use List, [], ◌∷◌",
    "from std.Option use none, some",
    "from std.Path use refl, ◌≡◌",
    "",
]
for name, why, head in HEADS:
    got = oracle.screen(RULES, head)
    verdict = "none" if got is None else f"some ({got[0]}, {got[1]})"
    out += [
        f"-- {why}",
        f"-- `{show(head)}`",
        f"abbrev {name}-head : List ℕ",
        f"{name}-head = {antt_list(head)}",
        "",
        f"pub {name} : screen rules {name}-head ≡ {verdict}",
        f"{name} = refl",
        "",
    ]
path = path.parent / "HeadExamples.antt"
path.write_text("\n".join(out))
print(f"wrote {path}: {len(HEADS)} examples")
