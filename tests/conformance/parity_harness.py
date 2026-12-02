#!/usr/bin/env python3
"""Parity harness: Python reference VM vs the JS direct-IR runtime.

Runs every case in the conformance manifest through both runtimes and reports,
per case, the expected error category, what each runtime produced, and whether
stdout matched the manifest. The JS side degrades gracefully: if
``tools/node-wasm/ir-runner.mjs`` does not exist yet, it prints one clear line
and still runs the Python side, so this can land before the JS runtime does.

Usage:
    py -3 tests/conformance/parity_harness.py [--json-out report.json]

Exit codes:
    0 - Python side all passed, and the JS side passed too (or is unavailable)
    1 - at least one runtime disagreed with the manifest, or the runtimes disagreed
    2 - harness error (missing manifest / adapter)

Stdlib only, ASCII only.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
DEFAULT_MANIFEST = HERE / "manifest.json"
DEFAULT_PY_ADAPTER = HERE / "adapters" / "python_vm_adapter.py"
DEFAULT_JS_RUNNER = REPO_ROOT / "tools" / "node-wasm" / "ir-runner.mjs"
FIXTURES_DIR = HERE / "fixtures"
DEFAULT_TIMEOUT = 10

RESULTS_HEADER = ("expected", "python", "js", "stdout")


def expected_category(case: dict) -> str:
    if case.get("expected_outcome") == "pass":
        return "OK"
    return case.get("expected_error_category") or "?"


def _norm_stdout(text: str | None) -> list[str]:
    return (text or "").splitlines()


def _blank_result(category: str, message: str) -> dict:
    return {
        "status": "error",
        "category": category,
        "stdout": "",
        "exit_code": None,
        "message": message,
    }


def run_python(adapter: Path, fixture: Path, timeout: int) -> dict:
    """Run the reference adapter; return a normalized result dict."""
    with tempfile.TemporaryDirectory() as tmpdir:
        result_file = Path(tmpdir) / "result.json"
        cmd = [
            sys.executable,
            str(adapter),
            str(fixture),
            "--result-file",
            str(result_file),
        ]
        try:
            subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
            raw = json.loads(result_file.read_text(encoding="utf-8"))
        except subprocess.TimeoutExpired:
            return _blank_result("TIMEOUT", f"timeout after {timeout}s")
        except Exception as exc:  # harness-level failure, never hide it
            return _blank_result("HARNESS_ERROR", f"{type(exc).__name__}: {exc}")
    return {
        "status": raw.get("status"),
        "category": raw.get("error_category") or "?",
        "stdout": raw.get("stdout", ""),
        "exit_code": raw.get("exit_code"),
        "message": raw.get("error_message"),
    }


def js_runtime_available(runner: Path) -> bool:
    return runner.is_file() and shutil.which("node") is not None


def run_js(runner: Path, fixture: Path, timeout: int) -> dict:
    """Run the JS direct-IR runner; return a normalized result dict."""
    try:
        proc = subprocess.run(
            ["node", str(runner), str(fixture)],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _blank_result("TIMEOUT", f"timeout after {timeout}s")
    except Exception as exc:
        return _blank_result("HARNESS_ERROR", f"{type(exc).__name__}: {exc}")

    raw = None
    text = (proc.stdout or "").strip()
    for candidate in [text, *reversed(text.splitlines())]:
        try:
            raw = json.loads(candidate)
            break
        except Exception:
            continue
    if not isinstance(raw, dict):
        detail = (proc.stderr or proc.stdout or "no output").strip().splitlines()
        return _blank_result(
            "HARNESS_ERROR",
            f"unparseable runner output: {detail[-1] if detail else 'empty'}",
        )

    status = raw.get("status")
    category = raw.get("errorCategory")
    if status == "pass":
        category = "OK"
    return {
        "status": status,
        "category": category or "HARNESS_ERROR",
        "stdout": raw.get("stdout", ""),
        "exit_code": raw.get("exitCode"),
        "message": raw.get("errorMessage"),
    }


def case_passes(case: dict, result: dict | None) -> bool:
    """True when a runtime's result matches the manifest for this case."""
    if result is None:
        return False
    if result["category"] != expected_category(case):
        return False
    if case.get("expected_outcome") == "pass" and result["status"] != "pass":
        return False
    return _norm_stdout(result["stdout"]) == _norm_stdout(case.get("expected_stdout", ""))


def runtimes_agree(python: dict, js: dict | None) -> bool:
    if js is None:
        return False
    return (
        python["status"] == js["status"]
        and python["category"] == js["category"]
        and _norm_stdout(python["stdout"]) == _norm_stdout(js["stdout"])
    )


def build_summary(rows: list[dict], js_available: bool) -> dict:
    mismatches = []
    for row in rows:
        if not row["python_ok"]:
            mismatches.append(
                {"id": row["id"], "kind": "python_vs_expected", "detail": row["python_detail"]}
            )
        if js_available and not row["js_ok"]:
            mismatches.append(
                {"id": row["id"], "kind": "js_vs_expected", "detail": row["js_detail"]}
            )
        if js_available and not row["agree"]:
            mismatches.append(
                {
                    "id": row["id"],
                    "kind": "runtimes_disagree",
                    "detail": (
                        f"expected={row['expected']} python={row['python_category']}"
                        f" js={row['js_category']}"
                    ),
                }
            )
    return {
        "total": len(rows),
        "python_pass": sum(1 for r in rows if r["python_ok"]),
        "js_pass": sum(1 for r in rows if r["js_ok"]),
        "agree": sum(1 for r in rows if r["agree"]),
        "js_available": js_available,
        "mismatches": mismatches,
    }


def _detail(case: dict, result: dict) -> str:
    parts = [f"expected={expected_category(case)} got={result['category']}"]
    if result["status"] != ("pass" if case.get("expected_outcome") == "pass" else "error"):
        parts.append(f"status={result['status']}")
    if _norm_stdout(result["stdout"]) != _norm_stdout(case.get("expected_stdout", "")):
        parts.append("stdout mismatch")
    return ", ".join(parts)


def print_table(rows: list[dict], js_available: bool) -> None:
    headers = ("case",) + RESULTS_HEADER
    body = []
    for row in rows:
        body.append(
            (
                row["id"],
                row["expected"],
                row["python_category"],
                row["js_category"] if js_available else "n/a",
                "ok" if row["python_ok"] and (row["js_ok"] or not js_available) else "MISMATCH",
            )
        )
    widths = [len(h) for h in headers]
    for line in body:
        for i, cell in enumerate(line):
            widths[i] = max(widths[i], len(cell))
    fmt = "  ".join("{:<%d}" % w for w in widths)
    print(fmt.format(*headers))
    print("  ".join("-" * w for w in widths))
    for line in body:
        print(fmt.format(*line))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RANCAGE Python-vs-JS parity harness")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--python-adapter", type=Path, default=DEFAULT_PY_ADAPTER)
    parser.add_argument("--js-runner", type=Path, default=DEFAULT_JS_RUNNER)
    parser.add_argument("--json-out", type=Path, default=None)
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    args = parser.parse_args(argv)

    if not args.python_adapter.is_file():
        print(f"ERROR: python adapter not found: {args.python_adapter}", file=sys.stderr)
        return 2
    try:
        manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"ERROR: failed to load manifest {args.manifest}: {exc}", file=sys.stderr)
        return 2

    cases = manifest.get("cases", [])
    js_available = js_runtime_available(args.js_runner)
    if not js_available:
        reason = (
            "ir-runner.mjs missing"
            if not args.js_runner.is_file()
            else "node not on PATH"
        )
        print(f"js runtime not available ({reason}): {args.js_runner}")
        print("running python side only")

    rows = []
    for case in cases:
        case_id = case.get("id", "unknown")
        fixture = FIXTURES_DIR / case.get("fixture", "")
        python = run_python(args.python_adapter, fixture, args.timeout)
        js = run_js(args.js_runner, fixture, args.timeout) if js_available else None
        rows.append(
            {
                "id": case_id,
                "expected": expected_category(case),
                "python_category": python["category"],
                "js_category": js["category"] if js else "n/a",
                "python_ok": case_passes(case, python),
                "js_ok": case_passes(case, js),
                "agree": runtimes_agree(python, js),
                "python_detail": _detail(case, python),
                "js_detail": _detail(case, js) if js else "js runtime unavailable",
            }
        )

    print_table(rows, js_available)
    summary = build_summary(rows, js_available)
    print(
        f"\nParity: total={summary['total']} python_pass={summary['python_pass']}"
        f" js_pass={summary['js_pass']} agree={summary['agree']}"
    )
    if summary["mismatches"]:
        print("Mismatches:")
        for item in summary["mismatches"]:
            print(f"  - {item['id']} [{item['kind']}]: {item['detail']}")
    if args.json_out:
        args.json_out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"Summary written to {args.json_out}")

    python_ok = summary["python_pass"] == summary["total"]
    js_ok = not js_available or (
        summary["js_pass"] == summary["total"] and summary["agree"] == summary["total"]
    )
    return 0 if python_ok and js_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
