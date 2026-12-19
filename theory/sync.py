#!/usr/bin/env python3
"""Remakes theory/src, a stand-in project that lets `antt` alone check the crates' AnTT files.

In a crate, `specs/Lib.antt` is the module `Rattle.CRATE.specs`, and a file of `proofs/` is
`Rattle.CRATE.crate.proofs.NAME`. This lays out links under those names, in a project that is itself
called `Rattle`. A file that cites the compiler's goals (it names `ThisTarget`) is left out, since
only the Rattle compiler can check it.

Two files can't be links. std's `System/Io.antt` names children that need types which only the
compiler writes, so it is copied without those `mod` lines. Nothing that these proofs use is in the
children, and the real build checks the same proofs against the real file.
"""
import os
import pathlib
import shutil

here = pathlib.Path(__file__).resolve().parent
project = here.parent
source = here / "src"
std = project.parent / "upstream" / "rattle" / "library" / "std" / "specs"
CRATES = ["rule", "gate", "proxy", "mask", "limit"]


def link(target: pathlib.Path, at: pathlib.Path):
    at.parent.mkdir(parents=True, exist_ok=True)
    at.symlink_to(os.path.relpath(target, at.parent))


def write(at: pathlib.Path, text: str):
    at.parent.mkdir(parents=True, exist_ok=True)
    at.write_text(text)


def lay_out_tree(folder: pathlib.Path, at: pathlib.Path):
    """Links every .antt file below a folder, keeping its place."""
    for file in sorted(folder.rglob("*.antt")):
        link(file, at / file.relative_to(folder))


def main():
    generated = [path for path in source.rglob("Fuzz*.antt")]
    kept = {path.relative_to(source): path.read_text() for path in generated}
    if source.exists():
        shutil.rmtree(source)

    crates = [name for name in CRATES if (project / name / "specs" / "Lib.antt").exists()]
    write(source / "Lib.antt",
          "-- theory/sync.py writes this folder. See its first lines for what it is.\n"
          + "".join(f"pub mod {name}\n" for name in crates) + "pub mod std\n")
    for name in crates:
        crate = project / name
        write(source / f"{name}.antt", "pub mod specs\npub mod crate\n")
        link(crate / "specs" / "Lib.antt", source / name / "specs.antt")
        for file in sorted((crate / "specs").rglob("*.antt")):
            if file.name == "Lib.antt" and file.parent == crate / "specs":
                continue
            link(file, source / name / "specs" / file.relative_to(crate / "specs"))
        write(source / name / "crate.antt", "pub mod proofs\n")
        plain = [file for file in sorted((crate / "proofs").glob("*.antt"))
                 if file.name not in ("Lib.antt", "Invariants.antt") and "ThisTarget" not in file.read_text()]
        for file in plain:
            link(file, source / name / "crate" / "proofs" / file.name)
        modules = [file.stem for file in plain]
        if name == "rule":
            modules += ["Fuzz", "FuzzHead", "FuzzLetters"]
        if name in ("mask", "limit"):
            modules += ["Fuzz"]
        write(source / name / "crate" / "proofs.antt", "".join(f"pub mod {it}\n" for it in modules))

    write(source / "std.antt", "pub mod specs\n")
    write(source / "std" / "specs.antt", "pub mod System\npub mod Lemmas\n")
    write(source / "std" / "specs" / "System.antt", "pub mod Io\n")
    write(source / "std" / "specs" / "Lemmas.antt", "pub mod Io\n")
    link(std / "Lemmas" / "Io.antt", source / "std" / "specs" / "Lemmas" / "Io.antt")
    text = (std / "System" / "Io.antt").read_text()
    write(source / "std" / "specs" / "System" / "Io.antt",
          "-- A copy of Rattle's library/std/specs/System/Io.antt without its child modules.\n"
          + "".join(line + "\n" for line in text.splitlines() if not line.startswith("pub mod ")))

    for relative, text in kept.items():
        write(source / relative, text)


if __name__ == "__main__":
    main()
