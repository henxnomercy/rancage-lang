#!/usr/bin/env python3
"""Host I/O boundary for the S3-S6 RANCAGE self-hosting gates.

This script is the only file allowed to touch the filesystem or spawn a
process for a stage. It never imports the Python reference implementation.

Candidate interface (implemented by selfhost/src/*.rcg):

    ast_dump(source: string, lang: string) -> string   # S3 (parser.rcg)
    ir_dump(source: string, lang: string) -> string    # S4 and S5
    run_ir(ir: string, steps: int, depth: int, units: int) -> string  # S6

A candidate reports a rejected input by returning a string that starts with
``ERROR:``. The host then writes ``Error: <message>`` to stderr, writes no
stdout, and exits 1, which is the shape the S4 negatives compare.

Usage:
    py -3 selfhost/host/drive.py --stage s3 --source FILE [--lang su]
    py -3 selfhost/host/drive.py --stage s6 --ir FILE

Exit codes: 0 normal, 1 candidate error, 2 usage, 3 input rejected,
4 candidate sources missing, 124 timeout.
Stdlib only, ASCII only.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SELFHOST = HERE.parent
ROOT = SELFHOST.parent
SRC = Path(os.environ.get("RANCAGE_SELFHOST_SRC", str(SELFHOST / "src")))

MAX_CODE_POINTS = 262144
DEFAULT_STEPS = 1_000_000_000
DEFAULT_DEPTH = 100_000
DEFAULT_UNITS = 1_000_000_000_000

ENTRIES = {
    "s3": ("ast_dump", "dump_ast"),
    "s4": ("ir_dump", "dump_ir", "compile_dump", "compile_ir", "emit_ir"),
    "s5": ("ir_dump", "dump_ir", "compile_dump", "compile_ir", "emit_ir"),
    "s6": ("run_ir", "vm_run", "run_ir_json"),
}


def candidate_files(stage: str) -> list[Path]:
    if stage == "s6":
        vm = SRC / "vm.rcg"
        return [vm] if vm.is_file() else []
    return sorted(p for p in SRC.glob("*.rcg") if p.is_file())


def concat_sources(files: list[Path]) -> str:
    parts = [p.read_text(encoding="utf-8").rstrip("\n") for p in files]
    return "\n".join(parts) + "\n"


def escape_literal(text: str) -> str:
    escaped: list[str] = []
    for ch in text:
        if ch == "\\":
            escaped.append("\\\\")
        elif ch == '"':
            escaped.append('\\"')
        elif ch == "\n":
            escaped.append("\\n")
        elif ch == "\r":
            escaped.append("\\r")
        elif ch == "\t":
            escaped.append("\\t")
        elif ord(ch) < 0x20:
            raise ValueError(f"unsupported control character U+{ord(ch):04X}")
        else:
            escaped.append(ch)
    return "".join(escaped)


def pick_entry(stage: str, source: str) -> str:
    for name in ENTRIES[stage]:
        if re.search(r"\bfn\s+" + re.escape(name) + r"\s*\(", source):
            return name
    return ENTRIES[stage][0]


def generated_main(stage: str, entry: str, payload: str, lang: str, limits: tuple[int, int, int]) -> str:
    literal = escape_literal(payload)
    call = entry
    if stage == "s6":
        steps, depth, units = limits
        expression = f'{call}("{literal}", {steps}, {depth}, {units})'
    else:
        expression = f'{call}("{literal}", "{lang}")'
    return f"\nfn main() -> int {{\n    print({expression});\n    return 0;\n}}\n"


def write_driver(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def run_driver(path: Path, limits: tuple[int, int, int], timeout: float) -> int:
    steps, depth, units = limits
    command = [
        sys.executable,
        "-m",
        "rancage",
        "run",
        # Pin the reference VM. `cage run` now defaults to the native target,
        # which would interpret the frozen compiler inside govm and turn a
        # 4-minute gate into a 20-minute one for no extra coverage: the driver
        # is candidate .rcg code either way.
        "--target",
        "vm",
        str(path),
        "--max-steps",
        str(steps),
        "--max-depth",
        str(depth),
        "--max-allocated-units",
        str(units),
    ]
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + existing if existing else "")
    try:
        proc = subprocess.run(
            command,
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        sys.stderr.write("drive: candidate timed out\n")
        return 124

    out = proc.stdout.replace(b"\r\n", b"\n")
    if out.startswith(b"ERROR:"):
        message = out[len(b"ERROR:"):].strip()
        sys.stderr.buffer.write(b"Error: " + message + b"\n")
        return 1
    sys.stdout.buffer.write(out)
    sys.stdout.buffer.flush()
    if proc.stderr:
        sys.stderr.buffer.write(proc.stderr)
        sys.stderr.buffer.flush()
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Host driver for RANCAGE stages S3-S6.")
    parser.add_argument("--stage", required=True, type=str.lower, choices=("s3", "s4", "s5", "s6"))
    parser.add_argument("--source", type=Path, help="input RANCAGE source for S3-S5")
    parser.add_argument("--ir", type=Path, help="plain JSON IR for S6")
    parser.add_argument("--lang", choices=("en", "su"), default="en")
    parser.add_argument("--out", type=Path, help="keep the generated driver at this path")
    # The S5 self-compile is a compiler written in the language, run by the
    # reference VM. 300s was tight on a loaded desktop; 600 leaves headroom and
    # still fails a real hang.
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--limit-steps", type=int, default=DEFAULT_STEPS)
    parser.add_argument("--limit-depth", type=int, default=DEFAULT_DEPTH)
    parser.add_argument("--limit-units", type=int, default=DEFAULT_UNITS)
    args = parser.parse_args(argv)

    stage = args.stage
    if stage == "s6":
        if args.ir is None:
            parser.error("--stage s6 requires --ir")
        payload_path = args.ir
    else:
        if args.source is None:
            parser.error(f"--stage {stage} requires --source")
        payload_path = args.source

    files = candidate_files(stage)
    if not files:
        wanted = "selfhost/src/vm.rcg" if stage == "s6" else "selfhost/src/*.rcg"
        sys.stderr.write(f"drive: candidate missing: {wanted}\n")
        return 4

    try:
        payload = payload_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        sys.stderr.write(f"drive: cannot read input {payload_path}: {exc}\n")
        return 3
    if len(payload) > MAX_CODE_POINTS:
        sys.stderr.write(
            f"drive: input exceeds {MAX_CODE_POINTS} code points ({len(payload)})\n"
        )
        return 3

    try:
        source = concat_sources(files)
        driver = source + generated_main(
            stage,
            pick_entry(stage, source),
            payload,
            args.lang,
            (args.limit_steps, args.limit_depth, args.limit_units),
        )
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        sys.stderr.write(f"drive: cannot build driver: {exc}\n")
        return 3

    if args.out:
        driver_path = args.out
        write_driver(driver_path, driver)
        return run_driver(driver_path, (args.limit_steps, args.limit_depth, args.limit_units), args.timeout)

    temp_dir = tempfile.mkdtemp(prefix="rcg-drive-")
    try:
        driver_path = Path(temp_dir) / "driver.rcg"
        write_driver(driver_path, driver)
        return run_driver(
            driver_path,
            (args.limit_steps, args.limit_depth, args.limit_units),
            args.timeout,
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
