#!/usr/bin/env python3
"""Plants one bug at a time in the source, and checks that the proofs then fail.

    tools/plant-bugs.py

A proof that still passed with one of these in place would be a proof of too little. Each bug is one
edit. It is made, the crate's proofs are tried (`bazel run //CRATE:CRATE.dev`), and the file is put
back as it was, whatever happens. Don't edit the sources while this runs.
"""
import pathlib
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parent.parent

# (crate to try, file, the text to change, what to put there, what the bug is)
BUGS = [
    ("rule", "rule/src/lib.rt", "        || byte == b'~'\n}", "        || byte == b'~'\n        || byte == b'%'\n}",
     "a path may write `%` as it is"),
    ("rule", "rule/src/lib.rt", "                if doubles(last, byte) {\n                    return false;\n                }\n", "",
     "`..` and `//` in a path go unnoticed"),
    ("rule", "rule/src/lib.rt", "            if !may_be_coded(said) {\n                return false;\n            }\n", "",
     "a code may say any byte, such as a dot or a slash"),
    ("rule", "rule/src/lib.rt", "        && !(byte == b'%' || byte == b'.' || byte == b'/' || byte == b'\\\\')",
     "        && !(byte == b'.' || byte == b'/' || byte == b'\\\\')",
     "a code may say `%`, so a path can be in code twice"),
    ("rule", "rule/src/lib.rt", "    left == 0\n}", "    true\n}",
     "a code that the path's end cuts short is let through"),
    ("rule", "rule/src/lib.rt", "        byte - 55\n", "        byte - 54\n",
     "a hex letter is worth one too many"),
    ("rule", "rule/src/lib.rt", "            last = said;\n", "",
     "a code is forgotten when the next byte is looked at"),
    ("rule", "rule/src/lib.rt", "        if index == text.len() {\n            return false;\n        }\n        if text[index] != wanted {",
     "        if text[index] != wanted {",
     "`is_prefix` reads past the end of its text"),
    ("rule", "rule/src/lib.rt", "    0 < text.len() && all_upper(text)", "    all_upper(text)",
     "an empty method is let through"),
    ("rule", "rule/src/lib.rt", "        if named(b\"transfer-encoding\", name_of(line)) {\n            return None;\n        }\n", "",
     "a body in chunks is passed on"),
    ("rule", "rule/src/lib.rt", "            if seen {\n                return None;\n            }\n", "",
     "a second `Content-Length` is taken"),
    ("rule", "rule/src/lib.rt", "        if value > MOST {\n            return None;\n        }\n", "",
     "a length can overflow"),
    ("rule", "rule/src/lib.rt", "    if admits(rules, head) { allowed } else { refused }", "    if admits(rules, head) { allowed } else { allowed }",
     "the answer is always yes"),
    ("gate", "gate/src/main.rt", "    let answer = rule::reply(rules, head.as_slice());",
     "    let answer: &[u8] = b\"HTTP/1.1 204 No Content\\r\\nConnection: close\\r\\n\\r\\n\";",
     "the gate says yes without asking the rule"),
    ("gate", "gate/src/main.rt", "        let count = io::read(INPUT, &mut buffer)?;", "        let count = io::read(3, &mut buffer)?;",
     "the gate reads another descriptor"),
    ("gate", "gate/src/main.rt", "    match io::write_all(OUTPUT, answer) {", "    match io::write_all(2, answer) {",
     "the gate writes to another descriptor"),
    ("mask", "mask/src/main.rt", "            if length > most {", "            if length > most && length < 40 {",
     "a very long word is shown"),
    ("mask", "mask/src/main.rt", "        out.push(b'*');", "        out.push(b'*');\n        out.push(b'*');",
     "a hidden word gets two stars for each byte"),
    ("mask", "mask/src/main.rt", "    match io::write_all(OUTPUT, hidden.as_slice()) {", "    match io::write_all(OUTPUT, text.as_slice()) {",
     "the masker writes the text as it came"),
    ("proxy", "proxy/src/main.rt", "        return client.write_all(REFUSED);\n    };",
     "        return forward(client, settings.upstream, Pass { head: text.as_slice(), rest: &[], body_length: 0 });\n    };",
     "the proxy makes its own pass for a refused request"),
    ("rule", "rule/src/lib.rt", "    is_prefix(b\"/\", text) && clean(0, text) && lettered(text)",
     "    is_prefix(b\"/\", text) && clean(0, text)",
     "bytes past `~` aren't checked to be letters"),
    ("rule", "rule/src/lib.rt", "    if first == 224 {\n        160\n", "    if first == 224 {\n        128\n",
     "a slash in three bytes is taken for a letter"),
    ("rule", "rule/src/lib.rt", "    if 194 <= first && first <= 223 {", "    if 192 <= first && first <= 223 {",
     "a slash in two bytes is taken for a letter"),
    ("rule", "rule/src/lib.rt", "    if first == 237 {\n        159\n", "    if first == 237 {\n        191\n",
     "half of a UTF-16 pair is taken for a letter"),
    ("rule", "rule/src/lib.rt", "    more == 0\n}", "    true\n}",
     "a letter that the path's end cuts short is let through"),
    ("limit", "limit/src/lib.rt", "    if ahead > MOST {\n        return None;\n    }\n", "",
     "the pace's sums can overflow"),
    ("limit", "limit/src/lib.rt", "    let later = if due <= now { now } else { due };", "    let later = now;",
     "what a client has used up is forgotten"),
    ("limit", "limit/src/lib.rt", "    if later + interval > now + ahead {", "    if later > now + ahead {",
     "one request more than the allowance gets through"),
    ("limit", "limit/src/lib.rt", "        slot = (slot * 257 + byte as usize) % SLOTS;", "        slot = slot * 257 + byte as usize;",
     "a slot can be outside the table"),
    ("limit", "limit/src/lib.rt", "            table[slot] = next;\n", "",
     "an admitted request isn't counted"),
    ("limit", "limit/src/lib.rt", "    let slot = slot_of(key);", "    let slot = slot_of(key) / 2;",
     "a client's request is counted against another slot"),
]


def tried(crate):
    done = subprocess.run(["bazel", "run", f"//{crate}:{crate}.dev"], cwd=root, capture_output=True, text=True)
    lines = [line for line in (done.stdout + done.stderr).replace("\r", "\n").split("\n")
             if line.startswith("error") or "passes its trial" in line]
    return done.returncode, (lines[0] if lines else "no error line")


def main():
    caught = 0
    for crate, name, old, new, what in BUGS:
        path = root / name
        text = path.read_text()
        if text.count(old) != 1:
            print(f"SKIPPED  {what}: the text to change is there {text.count(old)} times")
            continue
        try:
            path.write_text(text.replace(old, new))
            status, line = tried(crate)
        finally:
            path.write_text(text)
        refused = status != 0 and "passes its trial" not in line
        caught += refused
        print(f"{'refused ' if refused else 'PASSED  '} {what}\n           {line[:150]}")
    for crate in sorted({bug[0] for bug in BUGS}):
        status, line = tried(crate)
        print(f"{'ok      ' if status == 0 else 'BROKEN  '} {crate}, with its source put back: {line[:80]}")
    print(f"{caught} of {len(BUGS)} planted bugs were refused")
    return 0 if caught == len(BUGS) else 1


if __name__ == "__main__":
    sys.exit(main())
