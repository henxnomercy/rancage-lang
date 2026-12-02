#!/usr/bin/env python3
"""Conformance harness self-tests (12 scenarios). Not part of unittest discovery.

Run: python tests/conformance/harness_selftest.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
HARNESS = HERE / "run_conformance.py"

PASS_RESULT = {
    "status": "pass", "stdout": "ok\n", "exit_code": 0,
    "error_phase": None, "error_category": "OK", "error_message": None,
}
ERROR_RESULT = {
    "status": "error", "stdout": "", "exit_code": None,
    "error_phase": "execute", "error_category": "RUNTIME_ERROR",
    "error_message": "boom",
}


def adapter_source(payload: dict | str | None, *, sleep: float = 0.0) -> str:
    if isinstance(payload, dict):
        literal = repr(json.dumps(payload))
        body = f'Path(a.result_file).write_text({literal}, encoding="utf-8")'
    elif isinstance(payload, str):
        body = f'Path(a.result_file).write_text({payload!r}, encoding="utf-8")'
    else:
        body = "pass"
    return (
        "import argparse, time\n"
        "from pathlib import Path\n"
        "p=argparse.ArgumentParser()\n"
        "p.add_argument('fixture')\n"
        "p.add_argument('--result-file', required=True)\n"
        "a=p.parse_args()\n"
        f"time.sleep({sleep!r})\n"
        f"{body}\n"
    )


class HarnessSelfTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)

    def run_harness(self, payload: dict | str | None, case: dict | None = None, *,
                    sleep: float = 0.0, timeout: int = 5,
                    missing_adapter: bool = False) -> tuple[int, str, str]:
        adapter = self.root / "adapter.py"
        adapter.write_text(adapter_source(payload, sleep=sleep), encoding="utf-8")
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"cases": [case or {
            "id": "selftest", "fixture": "dummy.rcb", "expected_outcome": "pass",
            "expected_stdout": "ok\n", "expected_exit_code": 0,
        }]}), encoding="utf-8")
        cmd = [sys.executable, str(HARNESS), "--manifest", str(manifest),
               "--adapter", str(self.root / "missing.py" if missing_adapter else adapter),
               "--timeout", str(timeout)]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return proc.returncode, proc.stdout, proc.stderr

    def test_01_all_pass(self):
        code, out, _ = self.run_harness(PASS_RESULT)
        self.assertEqual(code, 0)
        self.assertIn("PASS selftest", out)
        self.assertIn("1 passed, 0 failed", out)

    def test_02_stdout_mismatch(self):
        bad = dict(PASS_RESULT, stdout="wrong\n")
        code, out, _ = self.run_harness(bad)
        self.assertEqual(code, 1)
        self.assertIn("stdout mismatch", out)

    def test_03_wrong_status(self):
        bad = dict(PASS_RESULT, status="error")
        code, out, _ = self.run_harness(bad)
        self.assertEqual(code, 1)
        self.assertIn("expected status=pass", out)

    def test_04_pass_with_error_phase(self):
        bad = dict(PASS_RESULT, error_phase="execute")
        code, out, _ = self.run_harness(bad)
        self.assertEqual(code, 1)
        self.assertIn("expected error_phase=null", out)

    def test_05_pass_with_wrong_category(self):
        bad = dict(PASS_RESULT, error_category="RUNTIME_ERROR")
        code, out, _ = self.run_harness(bad)
        self.assertEqual(code, 1)
        self.assertIn("expected error_category=OK", out)

    def test_06_error_case_correct(self):
        case = {"id": "selftest", "fixture": "dummy.rcb", "expected_outcome": "error",
                "expected_error_phase": "execute", "expected_error_category": "RUNTIME_ERROR"}
        code, out, _ = self.run_harness(ERROR_RESULT, case)
        self.assertEqual(code, 0)
        self.assertIn("PASS selftest", out)

    def test_07_error_case_wrong_phase(self):
        case = {"id": "selftest", "fixture": "dummy.rcb", "expected_outcome": "error",
                "expected_error_phase": "validate", "expected_error_category": "RUNTIME_ERROR"}
        code, out, _ = self.run_harness(ERROR_RESULT, case)
        self.assertEqual(code, 1)
        self.assertIn("expected error_phase=validate", out)

    def test_08_error_case_wrong_category(self):
        case = {"id": "selftest", "fixture": "dummy.rcb", "expected_outcome": "error",
                "expected_error_phase": "execute", "expected_error_category": "RESOURCE_LIMIT"}
        code, out, _ = self.run_harness(ERROR_RESULT, case)
        self.assertEqual(code, 1)
        self.assertIn("expected error_category=RESOURCE_LIMIT", out)

    def test_09_timeout(self):
        code, out, _ = self.run_harness(PASS_RESULT, sleep=2.0, timeout=1)
        self.assertEqual(code, 1)
        self.assertIn("TIMEOUT after 1s", out)

    def test_10_missing_result_file(self):
        code, out, _ = self.run_harness(None)
        self.assertEqual(code, 1)
        self.assertIn("HARNESS_ERROR", out)

    def test_11_malformed_result_json(self):
        code, out, _ = self.run_harness("{broken")
        self.assertEqual(code, 1)
        self.assertIn("HARNESS_ERROR", out)

    def test_12_missing_adapter(self):
        code, _, err = self.run_harness(PASS_RESULT, missing_adapter=True)
        self.assertEqual(code, 2)
        self.assertIn("adapter not found", err)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(HarnessSelfTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
