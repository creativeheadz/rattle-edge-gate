#!/bin/bash
# Checks the rule and the theorems about it with antt alone, from nothing.
#
#   tools/check-theory.sh [COUNT]
#
# It needs no Rattle compiler, only antt, which the first ten minutes of Rattle's bootstrap build.
# COUNT is how many requests made at random the oracle's verdicts are checked on (default 400).
set -euo pipefail
cd "$(dirname "$0")/.."

antt=${ANTT:-$(realpath ../upstream/rattle/build/cargo/release/antt)}
theory/sync.py
tools/examples.py > /dev/null
tools/compare.py --antt theory/src/rule/crate/proofs/Fuzz.antt "${1:-400}" 1
tools/compare.py --antt-head theory/src/rule/crate/proofs/FuzzHead.antt "${1:-400}" 1
tools/compare.py --antt-letters theory/src/rule/crate/proofs/FuzzLetters.antt "${1:-400}" 1
mkdir -p theory/src/mask/crate/proofs
tools/compare.py --antt-mask theory/src/mask/crate/proofs/Fuzz.antt "${1:-400}" 1
mkdir -p theory/src/limit/crate/proofs
tools/compare.py --antt-pace theory/src/limit/crate/proofs/Fuzz.antt "${1:-400}" 1
cd theory
"$antt" check --no-cache src 2>&1 | grep -v ': warning: ' | sed -E 's/; native code enabled.*//'
exit "${PIPESTATUS[0]}"
