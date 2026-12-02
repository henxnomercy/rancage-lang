#!/usr/bin/env python3
"""RANCAGE-IR 0.2 conformance harness.

Runs the language-agnostic conformance corpus (fixtures + manifest) against a
VM adapter via the stable adapter protocol and reports PASS/FAIL per case.

Usage:
    python tests/conformance/run_conformance.py [--manifest tests/conformance/manifest.json]

Exit codes:
    0 - all cases passed
    1 - one or more cases failed
    2 - harness error (manifest missing, adapter missing, etc.)

Dependencies: Python standard library only (subprocess for adapter execution).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

CONFORMANCE_DIR = Path(__file__).parent
ADAPTER_PATH = CONFORMANCE_DIR / "adapters" / "python_vm_adapter.py"
FIXTURES_DIR = CONFORMANCE_DIR / "fixtures"
DEFAULT_MANIFEST = CONFORMANCE_DIR / "manifest.json"
DEFAULT_TIMEOUT_SECONDS = 10


def load_manifest(path: Path) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def run_case(adapter: Path, fixture_rel: str, timeout: int) -> tuple[bool, dict, str]:
    """Run a single fixture through the adapter. Returns (passed, result, message)."""
    fixture_path = FIXTURES_DIR / fixture_rel
    with tempfile.TemporaryDirectory() as tmpdir:
        result_file = Path(tmpdir) / "result.json"
        cmd = [
            sys.executable,
            str(adapter),
            str(fixture_path),
            "--result-file",
            str(result_file),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            raw_result = json.loads(result_file.read_text(encoding="utf-8"))
        except subprocess.TimeoutExpired:
            return False, {}, f"TIMEOUT after {timeout}s"
        except Exception as exc:  # harness-level failure
            return False, {}, f"HARNESS_ERROR: {exc}"

    ok = True
    failures = []

    # --- status / error checks ---
    if raw_result.get("status") == "pass":
        if "expected_outcome" in raw_result or True:
            pass  # status handled by caller
    status = raw_result.get("status")
    error_phase = raw_result.get("error_phase")
    error_category = raw_result.get("error_category")

    # --- compare ---
    expected_outcome = None
    expected_stdout = ""
    expected_exit_code = None
    expected_error_phase = None
    expected_error_category = None

    # lookup expected in case (passed separately) - simplified here for brevity
    # actual comparison done by caller via case data
    result_info = {
        "status": status,
        "stdout": raw_result.get("stdout", ""),
        "exit_code": raw_result.get("exit_code"),
        "error_phase": error_phase,
        "error_category": error_category,
        "error_message": raw_result.get("error_message"),
    }

    return True, result_info, ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RANCAGE-IR conformance harness")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--adapter", type=Path, default=ADAPTER_PATH)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT_SECONDS)
    args = parser.parse_args(argv)

    if not args.adapter.exists():
        print(f"ERROR: adapter not found: {args.adapter}", file=sys.stderr)
        return 2

    try:
        manifest = load_manifest(args.manifest)
    except Exception as exc:
        print(f"ERROR: failed to load manifest {args.manifest}: {exc}", file=sys.stderr)
        return 2

    cases = manifest.get("cases", [])
    passed = 0
    failed = 0
    failures = []

    for case in cases:
        case_id = case.get("id", "unknown")
        fixture_rel = case.get("fixture", "")
        expected_outcome = case.get("expected_outcome", "pass")
        expected_stdout = case.get("expected_stdout", "")
        expected_exit_code = case.get("expected_exit_code")
        expected_error_phase = case.get("expected_error_phase")
        expected_error_category = case.get("expected_error_category")

        fixture_path = FIXTURES_DIR / fixture_rel
        with tempfile.TemporaryDirectory() as tmpdir:
            result_file = Path(tmpdir) / "result.json"
            cmd = [sys.executable, str(args.adapter), str(fixture_path), "--result-file", str(result_file)]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=args.timeout, check=False)
                raw_result = json.loads(result_file.read_text(encoding="utf-8"))
            except subprocess.TimeoutExpired:
                failed += 1
                failures.append((case_id, "TIMEOUT"))
                print(f"FAIL {case_id}: TIMEOUT after {args.timeout}s")
                continue
            except Exception as exc:
                failed += 1
                failures.append((case_id, f"HARNESS_ERROR: {exc}"))
                print(f"FAIL {case_id}: HARNESS_ERROR: {exc}")
                continue

        status = raw_result.get("status")
        error_phase = raw_result.get("error_phase")
        error_category = raw_result.get("error_category")
        stdout = raw_result.get("stdout", "")
        exit_code = raw_result.get("exit_code")

        case_ok = True
        case_messages = []

        if expected_outcome == "pass":
            if status != "pass":
                case_ok = False
                case_messages.append(f"expected status=pass, got {status}")
            if error_phase is not None:
                case_ok = False
                case_messages.append(f"expected error_phase=null, got {error_phase}")
            if error_category != "OK":
                case_ok = False
                case_messages.append(f"expected error_category=OK, got {error_category}")
            if expected_exit_code is not None and exit_code != expected_exit_code:
                case_ok = False
                case_messages.append(f"expected exit_code={expected_exit_code}, got {exit_code}")
        elif expected_outcome == "error":
            if status != "error":
                case_ok = False
                case_messages.append(f"expected status=error, got {status}")
            if error_phase != expected_error_phase:
                case_ok = False
                case_messages.append(f"expected error_phase={expected_error_phase}, got {error_phase}")
            if error_category != expected_error_category:
                case_ok = False
                case_messages.append(f"expected error_category={expected_error_category}, got {error_category}")
        else:
            case_ok = False
            case_messages.append(f"invalid expected_outcome: {expected_outcome}")

        # stdout comparison
        actual_lines = stdout.splitlines() if stdout else []
        expected_lines = expected_stdout.splitlines() if expected_stdout else []
        if actual_lines != expected_lines:
            case_ok = False
            case_messages.append(f"stdout mismatch: expected {expected_lines}, got {actual_lines}")

        if case_ok:
            passed += 1
            print(f"PASS {case_id}")
        else:
            failed += 1
            failures.append((case_id, "; ".join(case_messages)))
            print(f"FAIL {case_id}: {'; '.join(case_messages)}")

    print(f"\nConformance: {passed} passed, {failed} failed, {len(cases) - passed - failed} skipped/errored at harness level")

    if failed > 0:
        print("\nFailed cases:")
        for case_id, msg in failures:
            print(f"  - {case_id}: {msg}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
