#!/bin/bash
# Builds the three programs with no proofs, from a compiler that the bootstrap has already made.
#
#   tools/early-build.sh COMPILER LIBRARY OUTPUT
#
# COMPILER is a stage's compiler, such as build/stage1/bootstrap, and LIBRARY is a folder that has
# the standard library as a stage built it, such as build/stage2. Nothing is guaranteed of the
# programs that this makes, not even that an index stays in its text: it is for trying the code out
# while the real compiler is still building.
set -euo pipefail
cd "$(dirname "$0")/.."

compiler=$(realpath "$1") library=$(realpath "$2") output=$3
crates=core,os,access,heap,global,alloc,std
mkdir -p "$output"
output=$(realpath "$output")

below() { # below CRATE...: the options that name those crates' interfaces
  local crate folder
  for crate; do
    [ "$crate" = rule ] && folder=$output || folder=$library
    printf -- '--interface %s --codegen-interface %s ' "$folder/$crate.interface" "$folder/$crate.codegen-interface"
  done
}

step() { # step STEP CRATE OPTION...
  "$compiler" "$1" --library-crates $crates --crate-name "$2" --output "$output/$2.$1" "${@:3}"
}

program() { # program NAME OWN_CRATE...: a program, and the crates of this project that it uses
  local name=$1 uses=("${@:2}") objects=() crate
  for crate in "${uses[@]}"; do objects+=("$output/$crate.object"); done
  step object "$name" $(below core std "${uses[@]}") --baseline "$name/src/main.rt" &&
    step link "$name" --unproved "$output/$name.object" "${objects[@]}" \
      "$library"/{core,os,access,heap,global,alloc,std}.object &&
    mv --no-target-directory "$output/$name.link" "$output/$name" &&
    chmod +x "$output/$name" &&
    echo "built $output/$name, with no proofs"
}

library() { # library NAME: a crate of this project that the programs use
  step interface "$1" $(below core std) "$1/src/lib.rt" &&
    step codegen-interface "$1" $(below core std) "$1/src/lib.rt" &&
    step object "$1" $(below core std) --baseline "$1/src/lib.rt"
}

# Each one is tried even if another fails, so that one mistake doesn't hide the rest.
failed=0
program mask || failed=1
if library rule; then
  program gate rule || failed=1
  program proxy rule || failed=1
else
  failed=1
fi
exit $failed
