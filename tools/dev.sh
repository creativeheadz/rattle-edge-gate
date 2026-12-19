#!/bin/bash
# Rechecks one crate's proofs as they are being written, and prints what is still open.
#
#   tools/dev.sh CRATE [OPTION...]      such as: tools/dev.sh rule --only frame
#
# It uses build/rattle if the bootstrap has finished, and else the newest compiler that has been
# copied into compilers/. It gives no verdict: only `bazel build` does.
#
# Bazel runs one command at a time. With DEV_BASE set to a folder, this uses a second Bazel there,
# so that it can run while a long build does.
set -uo pipefail
cd "$(dirname "$0")/.."

crate=$1
shift
flags=()
if [ ! -x ../upstream/rattle/build/rattle ]; then
  newest=$(ls compilers/stage* 2> /dev/null | sort | tail -n 1)
  [ "$newest" ] || { echo "there is no compiler yet" >&2; exit 2; }
  flags=("--@rattle//bazel:rattle=//compilers:$(basename "$newest").rattle")
fi
bazel ${DEV_BASE:+--output_base="$DEV_BASE"} run "${flags[@]}" "//$crate:$crate.dev" -- "$@" 2>&1 | tr '\r' '\n' |
  grep -v -E '^\[|^INFO|^Loading|^Analyzing|^Computing|^Target |^  bazel-bin|^$'
exit "${PIPESTATUS[0]}"
