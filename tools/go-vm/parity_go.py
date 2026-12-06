#!/usr/bin/env python3
"""Parity runner: the native Go VM against the Python reference VM.

The corpus is the conformance manifest, which is the S6 expected-IR set: 69
cases under selfhost/expected/ir/conformance plus the 16 source cases under
selfhost/expected/ir. Both runtimes get the same explicit RUNTIME_LIMITS from
selfhost/gate.py, never defaults.

The verdict compares the two runtimes on the adapter protocol fields, exactly
as tests/conformance/parity_harness.py compares the JS side: status,
error_category, the stdout lines, and exit_code. The manifest's own expected
category and stdout are reported as manifest_ok so a drifted manifest shows up
without ever hiding a runtime disagreement.

Usage:
    py -3 tools/go-vm/parity_go.py [--govm PATH] [--json-out FILE] [--verbose]

Exit codes: 0 disagree == 0, 1 at least one disagreement, 2 harness error.
Stdlib only, ASCII only.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
IR_TOP = REPO_ROOT / "selfhost" / "expected" / "ir"
IR_CONF = IR_TOP / "conformance"
ADAPTER = REPO_ROOT / "tests" / "conformance" / "adapters" / "python_vm_adapter.py"
MANIFEST = REPO_ROOT / "tests" / "conformance" / "manifest.json"
DEFAULT_GOVM = HERE / "govm.exe"

# The explicit runtime limits the S6 gate hands to both sides.
RUNTIME_LIMITS = (1_000_000, 10_000, 1_000_000)
TIMEOUT = 120


def ir_cases() -> list[tuple[str, Path, str, str]]:
    """Every manifest case, resolved to the plain-IR file both runtimes execute.

    Conformance cases name a .rcb fixture; its IR twin lives in
    selfhost/expected/ir/conformance under the same stem, which is what the S6
    gate compares. The 16 source cases already point at their IR file.
    """
    if not MANIFEST.is_file():
        raise SystemExit(f"harness error: missing manifest {MANIFEST}")
    fixtures_dir = REPO_ROOT / "tests" / "conformance" / "fixtures"
    cases = json.loads(MANIFEST.read_text(encoding="utf-8")).get("cases", [])
    resolved = []
    for case in cases:
        cid = case.get("id", "unknown")
        fixture = Path(str(case.get("fixture", "")))
        if fixture.suffix.lower() == ".json":
            ir = (fixtures_dir / fixture).resolve()
        else:
            ir = (IR_CONF / (fixture.stem + ".json")).resolve()
        if not ir.is_file():
            raise SystemExit(f"harness error: no IR file for case {cid} ({ir})")
        expected = "OK" if case.get("expected_outcome") == "pass" else (
            case.get("expected_error_category") or "?")
        resolved.append((cid, ir, expected, case.get("expected_stdout") or ""))
    return resolved


def _norm(text: str | None) -> list[str]:
    return (text or "").splitlines()


def run_oracle(ir: Path, result_file: Path) -> dict:
    cmd = [
        sys.executable, str(ADAPTER), str(ir),
        "--result-file", str(result_file),
        "--max-steps", str(RUNTIME_LIMITS[0]),
        "--max-depth", str(RUNTIME_LIMITS[1]),
        "--max-allocated-units", str(RUNTIME_LIMITS[2]),
    ]
    try:
        subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT, check=False)
        raw = json.loads(result_file.read_text(encoding="utf-8"))
    except subprocess.TimeoutExpired:
        return {"status": "error", "category": "TIMEOUT", "stdout": "", "exit": None, "message": ""}
    except Exception as exc:  # a harness fault must not hide as a disagreement
        return {"status": "error", "category": "HARNESS_ERROR", "stdout": "", "exit": None,
                "message": f"{type(exc).__name__}: {exc}"}
    return {
        "status": raw.get("status"),
        "category": raw.get("error_category") or "?",
        "stdout": raw.get("stdout") or "",
        "exit": raw.get("exit_code"),
        "message": raw.get("error_message") or "",
    }


def run_govm(govm: Path, ir: Path) -> dict:
    cmd = [
        str(govm),
        "--max-steps", str(RUNTIME_LIMITS[0]),
        "--max-depth", str(RUNTIME_LIMITS[1]),
        "--max-allocated-units", str(RUNTIME_LIMITS[2]),
        str(ir),
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return {"status": "error", "category": "TIMEOUT", "stdout": "", "exit": None, "message": ""}
    text = (proc.stdout or "").strip()
    raw = None
    for candidate in [text, *reversed(text.splitlines())]:
        try:
            parsed = json.loads(candidate)
        except Exception:
            continue
        if isinstance(parsed, dict):
            raw = parsed
            break
    if raw is None:
        detail = (proc.stderr or proc.stdout or "no output").strip().splitlines()
        return {"status": "error", "category": "HARNESS_ERROR", "stdout": "", "exit": None,
                "message": detail[-1] if detail else "empty"}
    return {
        "status": raw.get("status"),
        "category": raw.get("errorCategory") or "?",
        "stdout": raw.get("stdout") or "",
        "exit": raw.get("exitCode"),
        "message": raw.get("errorMessage") or "",
    }


def compare(go: dict, oracle: dict) -> tuple[bool, list[str]]:
    """The verdict: does the Go VM agree with the Python reference VM?"""
    problems = []
    if go["status"] != oracle["status"]:
        problems.append(f"status go={go['status']} py={oracle['status']}")
    if go["category"] != oracle["category"]:
        problems.append(f"category go={go['category']} py={oracle['category']}")
    if _norm(go["stdout"]) != _norm(oracle["stdout"]):
        problems.append(
            f"stdout go={_norm(go['stdout'])!r} py={_norm(oracle['stdout'])!r}")
    if go["exit"] != oracle["exit"]:
        problems.append(f"exit go={go['exit']} py={oracle['exit']}")
    return (not problems, problems)


def against_manifest(side: dict, expected_category: str, expected_stdout: str) -> list[str]:
    """Secondary check: does one runtime match the manifest, as the conformance
    harness measures it? Reported separately so a drifted manifest cannot hide
    a runtime disagreement."""
    problems = []
    want = _norm(expected_stdout)
    if side["category"] != expected_category:
        problems.append(f"category got={side['category']} expected={expected_category}")
    if _norm(side["stdout"]) != want:
        problems.append(f"stdout got={_norm(side['stdout'])!r} expected={want!r}")
    if expected_category == "OK" and side["status"] != "pass":
        problems.append(f"status={side['status']}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RANCAGE Go-vs-Python IR parity")
    parser.add_argument("--govm", type=Path, default=DEFAULT_GOVM)
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--verbose", action="store_true",
                        help="also list message-only differences")
    args = parser.parse_args(argv)

    if not args.govm.is_file():
        print(f"harness error: govm not found at {args.govm}; build it with "
              f"'go build -o govm.exe .' in {HERE}", file=sys.stderr)
        return 2
    if not ADAPTER.is_file():
        print(f"harness error: python adapter not found: {ADAPTER}", file=sys.stderr)
        return 2

    cases = ir_cases()
    rows = []
    with tempfile.TemporaryDirectory() as tmpdir:
        result_file = Path(tmpdir) / "result.json"
        for name, ir, expected_category, expected_stdout in cases:
            oracle = run_oracle(ir, result_file)
            go = run_govm(args.govm, ir)
            ok, problems = compare(go, oracle)
            rows.append({
                "id": name,
                "expected": expected_category,
                "python": oracle["category"],
                "go": go["category"],
                "ok": ok,
                "problems": problems,
                "manifest_problems": against_manifest(go, expected_category, expected_stdout),
                "message_diff": bool(oracle["message"]) and go["message"] != oracle["message"],
                "go_message": go["message"],
                "py_message": oracle["message"],
            })

    passed = sum(1 for r in rows if r["ok"])
    disagree = len(rows) - passed
    manifest_ok = sum(1 for r in rows if not r["manifest_problems"])
    print(f"GO PARITY cases={len(rows)} pass={passed} disagree={disagree} "
          f"manifest_ok={manifest_ok}")
    for row in rows:
        if not row["ok"]:
            print(f"  - {row['id']}: " + " | ".join(row["problems"]))
    for row in rows:
        if row["manifest_problems"]:
            print(f"  ! {row['id']} vs manifest: " + " | ".join(row["manifest_problems"]))
    if args.verbose:
        for row in rows:
            if row["ok"] and row["message_diff"]:
                print(f"  ~ {row['id']}: message only go={row['go_message']!r} "
                      f"py={row['py_message']!r}")
    if args.json_out:
        args.json_out.write_text(json.dumps(
            {"total": len(rows), "pass": passed, "disagree": disagree,
             "manifest_ok": manifest_ok, "rows": rows}, indent=2),
            encoding="utf-8")
        print(f"Summary written to {args.json_out}")
    return 0 if disagree == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
