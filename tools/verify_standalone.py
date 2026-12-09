"""Prove the Python-free cage.exe matches the Python reference end to end.

For every pinned corpus source this runs two paths and compares bytes:

  reference: py -m rancage run FILE            (Python compiler + Python VM)
  standalone: cage.exe run FILE                 (frozen self-host compiler + Go VM)

and the same pair for dump-ir. No Python is involved in the standalone path;
this script only reads its output to compare.

It also compares the lexer error text for a matrix of characters, because the
reference interpolates repr(ch) and the self-host lexer has to escape alike.

Usage:
    py -3 tools/verify_standalone.py [--only NAME] [--json-out FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAGE = ROOT / "tools" / "go-vm" / "cage.exe"

# Characters whose lexer error text must match byte for byte. The reference
# interpolates repr(ch), so the standalone lexer has to escape the same way
# (selfhost/src/lexer.rcg, lx_repr_char).
REPR_CHARS = (
    [chr(c) for c in range(0x20)]
    + [chr(0x7F), "\xa0", "\xad", "\u200b", "\ufeff", "\u3000"]
    + list("éñü中\U0001F600#@$?~`&^%!")
)

# Known semantic divergences, not error text. The oracle uses "\0" as its EOF
# sentinel (lexer.py:132), so a NUL byte silently truncates the source, and it
# accepts Unicode letters as identifiers (ch.isalpha()). The self-host lexer
# does neither. Pinned so a change in either direction shows up.
KNOWN_TEXT_DIVERGENCE = {"\x00", "\u00e9", "\u00f1", "\u00fc", "\u4e2d"}

# name -> (path, lang), mirroring selfhost/gate.py SOURCES.
CORPUS = [
    ("control_flow", ROOT / "examples" / "control_flow.rcg", "en"),
    ("functions", ROOT / "examples" / "functions.rcg", "en"),
    ("hello", ROOT / "examples" / "hello.rcg", "en"),
    ("collections", ROOT / "examples" / "collections.rcg", "su"),
    ("hello_su", ROOT / "examples" / "hello_su.rcg", "su"),
    ("records", ROOT / "examples" / "records.rcg", "su"),
    ("test_batas_vm", ROOT / "examples" / "test_batas_vm.rcg", "su"),
    ("test_kontrol_su", ROOT / "examples" / "test_kontrol_su.rcg", "su"),
    ("test_wasm_su", ROOT / "examples" / "test_wasm_su.rcg", "su"),
    ("unicode", ROOT / "selfhost" / "corpus" / "unicode.rcg", "en"),
    ("floats", ROOT / "selfhost" / "corpus" / "floats.rcg", "en"),
    ("trycatch", ROOT / "selfhost" / "corpus" / "trycatch.rcg", "en"),
    ("nested", ROOT / "selfhost" / "corpus" / "nested.rcg", "en"),
    ("operator_prec", ROOT / "selfhost" / "corpus" / "operator_prec.rcg", "en"),
    ("longline", ROOT / "selfhost" / "corpus" / "longline.rcg", "en"),
    ("minimal", ROOT / "selfhost" / "corpus" / "minimal.rcg", "en"),
]


def gate_env() -> dict[str, str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + existing if existing else "")
    return env


def ref(command: list[str], path: Path, lang: str) -> subprocess.CompletedProcess:
    # --target vm pins the reference VM: `run` now defaults to native, and this
    # script's whole point is native versus the Python reference. dump-ir has no
    # target flag, so only `run` gets it.
    argv = [sys.executable, "-m", "rancage", *command, str(path), "--lang", lang]
    if command == "run":
        argv += ["--target", "vm"]
    return subprocess.run(
        argv, capture_output=True, cwd=str(ROOT), env=gate_env(), timeout=1800,
    )


def standalone(command: list[str], path: Path, lang: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [str(CAGE), *command, str(path), "--lang", lang],
        capture_output=True, cwd=str(ROOT), timeout=1800,
    )


def run_text(command: list[str], text: str, env: dict[str, str]) -> tuple[int, bytes]:
    """Run one source string and return (exit code, stdout+stderr, CRLF->LF)."""
    with tempfile.TemporaryDirectory(prefix="rcg-text-") as tmp:
        path = Path(tmp) / "case.rcg"
        path.write_text(text, encoding="utf-8", newline="\n")
        proc = subprocess.run(
            [*command, str(path)], capture_output=True, env=env, timeout=1800
        )
    return proc.returncode, (proc.stdout + proc.stderr).replace(b"\r\n", b"\n")


def norm(proc: subprocess.CompletedProcess) -> tuple[int, bytes, bytes]:
    return (
        proc.returncode,
        proc.stdout.replace(b"\r\n", b"\n"),
        proc.stderr.replace(b"\r\n", b"\n"),
    )


def text_of(data: bytes) -> str:
    """Render bytes for the JSON report without losing unprintable detail."""
    return data.decode("utf-8", "replace")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only")
    ap.add_argument("--json-out")
    args = ap.parse_args()

    if not CAGE.is_file():
        print(f"FAIL missing standalone runtime: {CAGE}")
        return 1

    rows = []
    failures = 0
    for name, path, lang in CORPUS:
        if args.only and args.only != name:
            continue
        if not path.is_file():
            print(f"  SKIP {name}: missing {path}")
            continue
        for command in ("dump-ir", "run"):
            a = norm(ref([command], path, lang))
            b = norm(standalone([command], path, lang))
            same = a == b
            if not same:
                failures += 1
            rows.append({"case": name, "command": command, "match": same,
                         "ref": [a[0], text_of(a[1]), text_of(a[2])],
                         "standalone": [b[0], text_of(b[1]), text_of(b[2])]})
            mark = "OK  " if same else "FAIL"
            print(f"  {mark} {name:16} {command:8} rc={b[0]} out={len(b[1])}B err={len(b[2])}B")

    # Lexer error text must equal the oracle's repr(), except the pinned
    # semantic divergences, which must keep diverging.
    text_checked = 0
    env = gate_env()
    py_run = [sys.executable, "-m", "rancage", "run", "--target", "vm"]
    for ch in REPR_CHARS:
        src = "fn main() -> int { return 0; }\n" + ch + "\n"
        a = run_text(py_run, src, env)
        b = run_text([str(CAGE), "run"], src, env)
        same = a == b
        known = ch in KNOWN_TEXT_DIVERGENCE
        text_checked += 1
        if known == same:
            failures += 1
            label = f"U+{ord(ch):04X}"
            reason = "matched but is pinned as divergent" if same else "differed but must match"
            print(f"  FAIL error-text {label}: {reason}")
            print(f"   ref  rc={a[0]} {a[1][:160]!r}")
            print(f"   cage rc={b[0]} {b[1][:160]!r}")

    if args.json_out:
        Path(args.json_out).write_text(json.dumps(rows, indent=1), encoding="utf-8")

    total = len(rows)
    matched = sum(1 for row in rows if row["match"])
    print(f"STANDALONE {'PASS' if not failures else 'FAIL'} "
          f"cases={total} match={matched} disagree={total - matched} "
          f"error_text={text_checked} failures={failures}")
    for row in rows:
        if row["match"]:
            continue
        print(f"  --- {row['case']} {row['command']} ---")
        print(f"   ref  rc={row['ref'][0]} err={row['ref'][2][:200]!r}")
        print(f"   cage rc={row['standalone'][0]} err={row['standalone'][2][:200]!r}")
        print(f"   ref  out={row['ref'][1][:200]!r}")
        print(f"   cage out={row['standalone'][1][:200]!r}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
