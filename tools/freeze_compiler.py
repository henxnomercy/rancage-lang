#!/usr/bin/env python3
"""Freeze the self-host compiler into a standalone RANCAGE-IR artifact.

This is the bootstrap step for the Python-free toolchain. It runs ONCE, on
Python, and produces ``selfhost/compiler-ir.json``: the compiled IR of every
``selfhost/src/*.rcg`` module plus a placeholder ``main``. A non-Python host
later replaces that ``main`` with a driver that calls ``ir_dump`` on user
source, so the compiler runs without Python and without recompiling.

The placeholder ``main`` is required because the compiler rejects a program
with no ``main``; the splicer overwrites it wholesale, so its body is irrelevant.

Usage:
    py -3 tools/freeze_compiler.py            # write the artifact
    py -3 tools/freeze_compiler.py --verify   # write, then prove the splice

Stdlib only, ASCII only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "selfhost" / "src"
ARTIFACT = ROOT / "selfhost" / "compiler-ir.json"
GOVM = ROOT / "tools" / "go-vm" / "govm.exe"

PLACEHOLDER_MAIN = "\nfn main() -> int { return 0; }\n"


def gate_env() -> dict[str, str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + existing if existing else "")
    return env


def concat_sources() -> str:
    parts = [p.read_text(encoding="utf-8").rstrip("\n") for p in sorted(SRC.glob("*.rcg"))]
    return "\n".join(parts) + "\n"


def dump_ir(source_text: str, lang: str = "en") -> dict:
    """Compile RANCAGE source to IR via the Python reference compiler."""
    with tempfile.TemporaryDirectory(prefix="rcg-freeze-") as tmp:
        path = Path(tmp) / "input.rcg"
        path.write_text(source_text, encoding="utf-8", newline="\n")
        proc = subprocess.run(
            [sys.executable, "-m", "rancage", "dump-ir", str(path), "--lang", lang],
            capture_output=True,
            cwd=str(ROOT),
            env=gate_env(),
        )
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise SystemExit(f"freeze: reference compiler failed: {detail}")
    return json.loads(proc.stdout)


def build_artifact() -> dict:
    ir = dump_ir(concat_sources() + PLACEHOLDER_MAIN, "en")
    if "ir_dump" not in ir["functions"]:
        raise SystemExit("freeze: self-host compiler exposes no ir_dump entry")
    return ir


def splice_driver(ir: dict, user_source: str, lang: str) -> dict:
    """Replace the placeholder main with a driver that compiles user_source.

    The user source travels as a JSON string operand, so the VM hands it to
    ir_dump as a runtime value; no .rcg literal escaping is involved.
    """
    program = json.loads(json.dumps(ir))
    program["functions"]["main"] = {
        "code": [
            ["PUSH", user_source],
            ["PUSH", lang],
            ["CALL", "ir_dump", 2],
            ["CALL", "print", 1],
            ["POP"],
            ["PUSH", 0],
            ["RETURN"],
            ["PUSH", None],
            ["RETURN"],
        ],
        "param_types": [],
        "params": [],
        "return_type": "int",
    }
    return program


def run_ir(program: dict) -> tuple[str, str]:
    """Run an IR program on the Python VM. Returns (stdout, errorCategory)."""
    helper = (
        "import json,sys\n"
        "from rancage.vm import VirtualMachine, RancageRuntimeError\n"
        "program=json.load(sys.stdin)\n"
        "out=[]\n"
        "try:\n"
        "    VirtualMachine(program, output=out.append, max_steps=4000000000, "
        "max_depth=100000, max_allocated_units=1000000000000).run()\n"
        "    category='OK'\n"
        "except RancageRuntimeError as exc:\n"
        "    category='ERR:' + str(exc)\n"
        # print emits one line without a terminator; every host joins lines with
        # LF and adds a trailing LF (govm joinStdout, vm.rcg join_empty).
        "text=('\\n'.join(out) + '\\n') if out else ''\n"
        "sys.stdout.buffer.write((text + '\\x00' + category).encode('utf-8'))\n"
    )
    payload = json.dumps(program, ensure_ascii=True, separators=(",", ":"))
    proc = subprocess.run(
        [sys.executable, "-c", helper],
        input=payload.encode("utf-8"),
        capture_output=True,
        cwd=str(ROOT),
        env=gate_env(),
        timeout=3600,
    )
    if proc.returncode != 0:
        raise SystemExit(
            "freeze: IR runner crashed: "
            + proc.stderr.decode("utf-8", "replace").strip()[:400]
        )
    text = proc.stdout.decode("utf-8")
    stdout, _, category = text.rpartition("\x00")
    return stdout, category


def write_artifact(ir: dict) -> None:
    ARTIFACT.write_text(
        json.dumps(ir, ensure_ascii=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def run_native(program: dict) -> tuple[str, str]:
    """Run an IR program on the bundled govm.exe. Returns (stdout, category).

    This is the Python-free path: the frozen compiler runs as data on a native
    runtime, so a spliced driver compiles user source with no Python involved.
    """
    if not GOVM.is_file():
        raise SystemExit(f"freeze: native runtime not found: {GOVM}")
    payload = json.dumps(program, ensure_ascii=True, separators=(",", ":"))
    with tempfile.TemporaryDirectory(prefix="rcg-native-") as tmp:
        path = Path(tmp) / "program.json"
        path.write_text(payload, encoding="utf-8", newline="\n")
        proc = subprocess.run(
            [
                str(GOVM), str(path),
                "--max-steps", "4000000000",
                "--max-depth", "100000",
                "--max-allocated-units", "1000000000000",
            ],
            capture_output=True,
            cwd=str(ROOT),
            timeout=3600,
        )
    try:
        result = json.loads(proc.stdout.decode("utf-8"))
    except json.JSONDecodeError as exc:
        detail = proc.stderr.decode("utf-8", "replace").strip()[:400]
        raise SystemExit(f"freeze: govm output not JSON: {exc} stderr={detail}")
    return str(result.get("stdout", "")), str(result.get("errorCategory", ""))


def verify() -> int:
    """Prove the frozen artifact + splicer reproduce the reference compiler."""
    write_artifact(build_artifact())
    ir = json.loads(ARTIFACT.read_text(encoding="utf-8"))
    print(f"artifact: {ARTIFACT} functions={len(ir['functions'])} "
          f"records={len(ir['records'])} bytes={ARTIFACT.stat().st_size}")

    cases = [
        ('fn main() -> int { print("hi"); return 0; }\n', "en"),
        ("pungsi main() -> int { citak(1 + 2); balik 0; }\n", "su"),
    ]
    hello = ROOT / "examples" / "hello.rcg"
    if hello.is_file():
        cases.append((hello.read_text(encoding="utf-8"), "en"))

    failures = 0
    for source, lang in cases:
        expected = json.dumps(
            dump_ir(source, lang), ensure_ascii=True, separators=(",", ":")
        ) + "\n"
        label = f"lang={lang} bytes={len(expected)}"

        stdout, category = run_ir(splice_driver(ir, source, lang))
        if category != "OK" or stdout != expected:
            print(f"  FAIL python {label} category={category}")
            failures += 1
        else:
            print(f"  OK python  {label}")

        if GOVM.is_file():
            nout, ncat = run_native(splice_driver(ir, source, lang))
            if ncat != "OK" or nout != expected:
                print(f"  FAIL native {label} category={ncat} "
                      f"got={len(nout)} want={len(expected)}")
                failures += 1
            else:
                print(f"  OK native  {label}")

    print("VERIFY PASS" if not failures else f"VERIFY FAIL cases={failures}")
    return 1 if failures else 0


def main(argv: list[str]) -> int:
    if "--verify" in argv:
        return verify()
    ir = build_artifact()
    write_artifact(ir)
    print(f"frozen: functions={len(ir['functions'])} records={len(ir['records'])} "
          f"bytes={ARTIFACT.stat().st_size} -> {ARTIFACT}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
