#!/usr/bin/env python3
"""Oracle harness for the S3 structural-diff corpus.

For every source file under ``tests/conformance/corpus`` this runs

    cage dump-ast FILE
    cage dump-ir  FILE

twice and requires the two runs of each command to be byte-identical. It also
checks the documented canonical form: UTF-8 without a BOM, exactly one JSON
document, ``sort_keys=True``, ``separators=(",", ":")``, ``ensure_ascii=True``,
and one trailing newline.

Goldens are not invented here. When ``tests/conformance/goldens`` holds a
reference document it is compared byte-for-byte; ``--update-goldens`` writes
the current output there (run it only after Builder's commands exist).

Until ``cage dump-ast`` / ``cage dump-ir`` land, the harness prints
``command not available`` and exits 2. Stdlib only, ASCII only.

Usage:
    py -3 tests\\conformance\\oracle_harness.py
    py -3 tests\\conformance\\oracle_harness.py --update-goldens
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
CORPUS = HERE / "corpus"
GOLDENS = HERE / "goldens"
SRC = REPO_ROOT / "src"
TIMEOUT = 60


def cage_command() -> list[str]:
    """Return the base cage command.

    ``RANCAGE_CAGE`` lets a test or a packaged build point at another entry
    point; by default the installed source tree is used through ``py -3``.
    """
    override = os.environ.get("RANCAGE_CAGE")
    if override:
        parts = shlex.split(override, posix=os.name != "nt")
        return [
            part[1:-1]
            if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'"
            else part
            for part in parts
        ]
    return [sys.executable, "-m", "rancage"]


def command_env() -> dict[str, str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(SRC) + (os.pathsep + existing if existing else "")
    return env


def corpus_files() -> list[Path]:
    return sorted(p for p in CORPUS.rglob("*.rcg") if p.is_file())


def lang_for(path: Path) -> str:
    try:
        parts = path.relative_to(CORPUS).parts
    except ValueError:
        parts = path.parts
    return "su" if "su" in parts else "en"


def run_dump(kind: str, path: Path) -> bytes:
    cmd = cage_command() + [kind, str(path)]
    lang = lang_for(path)
    if lang != "en":
        cmd.append("--lang=" + lang)
    proc = subprocess.run(
        cmd,
        cwd=str(REPO_ROOT),
        env=command_env(),
        capture_output=True,
        timeout=TIMEOUT,
    )
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(
            f"{kind} exited {proc.returncode} for {path.name}: {detail or '(no stderr)'}"
        )
    return proc.stdout


def unavailable(stderr: bytes, returncode: int) -> bool:
    text = stderr.decode("utf-8", "replace").lower()
    return returncode == 2 and (
        "tidak dikenal" in text
        or "invalid choice" in text
        or "unrecognized arguments" in text
        or "no such command" in text
    )


def probe(kind: str) -> bool:
    """True when the subcommand exists, False when the CLI does not know it."""
    proc = subprocess.run(
        cage_command() + [kind, "--help"],
        cwd=str(REPO_ROOT),
        env=command_env(),
        capture_output=True,
        timeout=TIMEOUT,
    )
    if proc.returncode == 0:
        return True
    if unavailable(proc.stderr, proc.returncode):
        return False
    detail = proc.stderr.decode("utf-8", "replace").strip()
    raise RuntimeError(f"cannot probe {kind}: exit {proc.returncode}: {detail}")


def canonical_problem(data: bytes) -> str | None:
    """Return a description when ``data`` is not the documented canonical JSON.

    This does not re-implement Builder's encoder (floats keep a decimal point,
    which plain ``json.dumps`` would drop in exponent form). It checks the
    byte-level properties a structural diff depends on: no BOM, ASCII-only
    (``ensure_ascii=True``), one JSON document, sorted unique keys, and exactly
    one trailing LF rather than a platform newline.
    """
    if data.startswith(b"\xef\xbb\xbf"):
        return "output starts with a UTF-8 BOM"
    if not data:
        return "output is empty"
    if not data.endswith(b"\n"):
        return "output does not end with a newline"
    body = data[:-1]
    if body.endswith(b"\n"):
        return "output ends with more than one newline"
    if body.endswith(b"\r"):
        return "output ends with CRLF, canonical is a single LF"
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        return f"output is not valid UTF-8: {exc}"
    if any(ord(ch) > 0x7F for ch in text):
        return "output contains raw non-ASCII bytes (ensure_ascii=True expected)"

    def sorted_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
        keys = [key for key, _ in pairs]
        if keys != sorted(keys):
            raise ValueError("object keys are not sorted")
        if len(set(keys)) != len(keys):
            raise ValueError("object has duplicate keys")
        return dict(pairs)

    try:
        json.loads(text, object_pairs_hook=sorted_object)
    except (json.JSONDecodeError, ValueError) as exc:
        return f"output is not one canonical JSON document: {exc}"
    return None


def golden_path(path: Path, kind: str) -> Path:
    rel = path.relative_to(CORPUS).with_suffix("")
    suffix = ".ast.json" if kind == "dump-ast" else ".ir.json"
    return GOLDENS / rel.parent / (rel.name + suffix)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the RANCAGE dump-ast/dump-ir determinism oracle."
    )
    parser.add_argument(
        "--update-goldens",
        action="store_true",
        help="write the current canonical output under tests/conformance/goldens",
    )
    args = parser.parse_args(argv)

    files = corpus_files()
    if not files:
        print("oracle_harness: no corpus files under " + str(CORPUS))
        return 2

    try:
        missing = [kind for kind in ("dump-ast", "dump-ir") if not probe(kind)]
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        print("oracle_harness: cannot probe dump commands: " + str(exc))
        return 2
    if missing:
        print(
            "oracle_harness: command not available: "
            + ", ".join("cage " + kind for kind in missing)
        )
        return 2

    passed = 0
    failed = 0
    golden_missing = 0

    for path in files:
        rel = path.relative_to(CORPUS)
        for kind in ("dump-ast", "dump-ir"):
            name = kind + " " + str(rel)
            problems: list[str] = []
            try:
                first = run_dump(kind, path)
                second = run_dump(kind, path)
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                failed += 1
                print("FAIL " + name + ": " + str(exc))
                continue
            if first != second:
                problems.append("two runs are not byte-identical")
            problem = canonical_problem(first)
            if problem:
                problems.append(problem)
            target = golden_path(path, kind)
            if args.update_goldens:
                if not problems:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(first)
            elif target.exists():
                if target.read_bytes() != first:
                    problems.append("differs from golden " + str(target.relative_to(HERE)))
            else:
                golden_missing += 1
            if problems:
                failed += 1
                print("FAIL " + name + ": " + "; ".join(problems))
            else:
                passed += 1

    print(
        "oracle_harness: "
        f"{len(files)} corpus files, {passed} documents passed, {failed} failed"
        + (f", {golden_missing} without golden" if golden_missing else "")
    )
    if args.update_goldens and failed == 0:
        print("oracle_harness: goldens written under " + str(GOLDENS))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
