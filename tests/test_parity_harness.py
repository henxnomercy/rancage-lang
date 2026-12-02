#!/usr/bin/env python3
"""Self-checks for parity_harness.py. Discovered by `unittest discover -s tests`.

No network, no real corpus: one synthetic case through a fake adapter and a
fake JS runner keeps this fast and keeps the parity logic honest.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFORMANCE = HERE / "conformance"
sys.path.insert(0, str(CONFORMANCE))

import parity_harness as parity  # noqa: E402

CASE = {
    "id": "synthetic",
    "fixture": "dummy.rcb",
    "expected_outcome": "pass",
    "expected_stdout": "ok\n",
    "expected_exit_code": 0,
}

ADAPTER = """\
import argparse, json, pathlib
p = argparse.ArgumentParser()
p.add_argument("fixture")
p.add_argument("--result-file", required=True)
a = p.parse_args()
pathlib.Path(a.result_file).write_text(json.dumps({
    "status": "pass", "stdout": "ok\\n", "exit_code": 0,
    "error_phase": None, "error_category": "OK", "error_message": None,
}), encoding="utf-8")
"""

JS_RUNNER = """\
process.stdout.write(JSON.stringify({
  status: "pass", stdout: "ok\\n", exitCode: 0,
  errorCategory: "OK", errorMessage: "",
}));
"""


class ParityUnitTests(unittest.TestCase):
    def test_expected_category(self):
        self.assertEqual(parity.expected_category(CASE), "OK")
        self.assertEqual(
            parity.expected_category(
                {"expected_outcome": "error", "expected_error_category": "RUNTIME_ERROR"}
            ),
            "RUNTIME_ERROR",
        )

    def test_pass_requires_status_category_and_stdout(self):
        good = {"status": "pass", "category": "OK", "stdout": "ok\n"}
        self.assertTrue(parity.case_passes(CASE, good))
        self.assertFalse(parity.case_passes(CASE, dict(good, stdout="wrong\n")))
        self.assertFalse(parity.case_passes(CASE, dict(good, category="RUNTIME_ERROR")))
        self.assertFalse(parity.case_passes(CASE, dict(good, status="error")))

    def test_summary_counts_and_mismatches(self):
        row_ok = {
            "id": "a", "expected": "OK", "python_category": "OK", "js_category": "OK",
            "python_ok": True, "js_ok": True, "agree": True,
            "python_detail": "", "js_detail": "",
        }
        row_bad = {
            "id": "b", "expected": "OK", "python_category": "OK", "js_category": "RUNTIME_ERROR",
            "python_ok": True, "js_ok": False, "agree": False,
            "python_detail": "", "js_detail": "expected=OK got=RUNTIME_ERROR",
        }
        summary = parity.build_summary([row_ok, row_bad], js_available=True)
        self.assertEqual(
            (summary["total"], summary["python_pass"], summary["js_pass"], summary["agree"]),
            (2, 2, 1, 1),
        )
        self.assertEqual(
            [m["kind"] for m in summary["mismatches"]],
            ["js_vs_expected", "runtimes_disagree"],
        )


class ParityCliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.manifest = self.root / "manifest.json"
        self.manifest.write_text(json.dumps({"cases": [CASE]}), encoding="utf-8")
        self.adapter = self.root / "adapter.py"
        self.adapter.write_text(ADAPTER, encoding="utf-8")

    def run_harness(self, js_runner: Path) -> tuple[int, str, dict]:
        out_file = self.root / "summary.json"
        cmd = [
            sys.executable, str(CONFORMANCE / "parity_harness.py"),
            "--manifest", str(self.manifest),
            "--python-adapter", str(self.adapter),
            "--js-runner", str(js_runner),
            "--json-out", str(out_file),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return proc.returncode, proc.stdout, json.loads(out_file.read_text(encoding="utf-8"))

    def test_degrades_when_js_runner_missing(self):
        code, out, summary = self.run_harness(self.root / "missing.mjs")
        self.assertEqual(code, 0)
        self.assertIn("js runtime not available", out)
        self.assertIn("python_pass=1", out)
        self.assertFalse(summary["js_available"])
        self.assertEqual((summary["total"], summary["python_pass"]), (1, 1))

    @unittest.skipUnless(shutil.which("node"), "node not on PATH")
    def test_runs_both_sides_and_agrees(self):
        runner = self.root / "runner.mjs"
        runner.write_text(JS_RUNNER, encoding="utf-8")
        code, out, summary = self.run_harness(runner)
        self.assertEqual(code, 0, out)
        self.assertEqual(
            (summary["python_pass"], summary["js_pass"], summary["agree"]), (1, 1, 1)
        )


if __name__ == "__main__":
    unittest.main()
