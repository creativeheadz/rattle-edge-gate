#!/usr/bin/env python3
"""The masker again, in Python: a stand-in for mask/src/main.rt, with the same argument.

    some-command | tools/oracle_mask.py 15

It takes what it does from tools/oracle.py, the second copy of mask/specs/Mask.antt.
`tools/compare.py --mask` runs it or the real masker on the same texts.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oracle  # noqa: E402


def main():
    most = oracle.limit_of([os.fsencode(argument) for argument in sys.argv])
    try:
        text = sys.stdin.buffer.read()
        out = oracle.masked(most, text)
        while out:
            out = out[os.write(1, out):]
    except OSError:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
