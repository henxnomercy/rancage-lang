#!/usr/bin/env python3
"""Hostile-IR battery for the JS direct-IR runtime (workstream A).

Proves that ``node tools/node-wasm/ir-runner.mjs`` fails closed with
``IR_FORMAT_ERROR`` for every validation gap that ``vm.py::_validate`` covers,
that resource limits cannot be disabled with NaN/Infinity/0/-1, and that
numeric stdout matches the Python reference.

The whole class is skipped until ``ir-runner.mjs`` exists, so this file can land
before the runtime. Once it lands, every gap is a loud failure.

Run all tests:
    py -3 -m unittest tests.conformance.test_ir_validation -v

Run once the runner has landed:
    py -3 -m unittest discover -s tests

Case ids in the docstrings map to the Auditor table (SEC-01 .. SEC-14).
Stdlib only, ASCII only.
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
IR_RUNNER = REPO_ROOT / "tools" / "node-wasm" / "ir-runner.mjs"
CORE = REPO_ROOT / "tools" / "node-wasm" / "core.mjs"

INPUT_CAP = 16 * 1024 * 1024
RUN_TIMEOUT = 30


def ir_runner_exists() -> bool:
    return IR_RUNNER.is_file() and shutil.which("node") is not None


def make_program(code, *, entry: str = "main", functions=None, records=None, version="0.2"):
    """Build a minimal IR program with ``main`` holding ``code``."""
    if functions is None:
        functions = {"main": {"params": [], "code": code}}
    program = {
        "format": "RANCAGE-IR",
        "version": version,
        "entry": entry,
        "functions": functions,
    }
    if records is not None:
        program["records"] = records
    return program


def _normalize(raw: dict) -> dict:
    status = raw.get("status")
    category = raw.get("errorCategory")
    if status == "pass":
        category = "OK"
    return {
        "status": status,
        "stdout": raw.get("stdout", ""),
        "exitCode": raw.get("exitCode"),
        "category": category or "?",
        "message": raw.get("errorMessage"),
        "raw": raw,
    }


def _parse_json_output(text: str) -> dict | None:
    text = (text or "").strip()
    for candidate in [text, *reversed(text.splitlines())]:
        try:
            value = json.loads(candidate)
        except Exception:
            continue
        if isinstance(value, dict):
            return value
    return None


def _error(message: str) -> dict:
    return {
        "status": "harness",
        "stdout": "",
        "exitCode": None,
        "category": "HARNESS_ERROR",
        "message": message,
        "raw": {},
    }


def run_ir_text(text: str, timeout: int = RUN_TIMEOUT) -> dict:
    """Run one IR document through the CLI runner."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "program.json"
        path.write_text(text, encoding="utf-8")
        try:
            proc = subprocess.run(
                ["node", str(IR_RUNNER), str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "stdout": "",
                "exitCode": None,
                "category": "TIMEOUT",
                "message": f"runner did not finish in {timeout}s",
                "raw": {},
            }
        except Exception as exc:
            return _error(f"{type(exc).__name__}: {exc}")

        raw = _parse_json_output(proc.stdout)
        if raw is None:
            detail = (proc.stderr or proc.stdout or "no output").strip()
            return _error(f"unparseable runner output: {detail.splitlines()[-1] if detail else 'empty'}")
        result = _normalize(raw)
        if proc.returncode != 0:
            result["message"] = f"exit {proc.returncode}: {result['message']}"
            result["category"] = "USAGE_ERROR"
        return result


def run_ir(program: dict, timeout: int = RUN_TIMEOUT) -> dict:
    return run_ir_text(json.dumps(program, separators=(",", ":")), timeout=timeout)


def run_core(program: dict, options: dict, timeout: int = RUN_TIMEOUT) -> dict:
    """Call ``runIR(program, options)`` directly so bad options can be passed.

    The CLI has no option flags; the contract puts option sanitization in the
    core entry point, so this imports it with an absolute file URL.
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmpdir = Path(tmp)
        program_path = tmpdir / "program.json"
        probe_path = tmpdir / "probe.mjs"
        program_path.write_text(json.dumps(program, separators=(",", ":")), encoding="utf-8")
        probe_path.write_text(
            "import { readFileSync } from 'node:fs';\n"
            f"import {{ runIR }} from {json.dumps(CORE.as_uri())};\n"
            "const program = JSON.parse(readFileSync(process.argv[2], 'utf8'));\n"
            f"const options = {json.dumps(options)};\n"
            "console.log(JSON.stringify(runIR(program, options)));\n",
            encoding="utf-8",
        )
        try:
            proc = subprocess.run(
                ["node", str(probe_path), str(program_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return {
                "status": "timeout",
                "stdout": "",
                "exitCode": None,
                "category": "TIMEOUT",
                "message": f"runIR did not finish in {timeout}s",
                "raw": {},
            }
        except Exception as exc:
            return _error(f"{type(exc).__name__}: {exc}")

        raw = _parse_json_output(proc.stdout)
        if raw is None:
            detail = (proc.stderr or proc.stdout or "no output").strip()
            return _error(f"unparseable runIR output: {detail.splitlines()[-1] if detail else 'empty'}")
        return _normalize(raw)


@unittest.skipUnless(ir_runner_exists(), "tools/node-wasm/ir-runner.mjs not available yet")
class IRValidationTests(unittest.TestCase):
    """Each method carries its Auditor case id (SEC-01 .. SEC-14)."""

    maxDiff = None

    def assert_format_error(self, result: dict, label: str) -> None:
        self.assertNotEqual(
            result["category"], "TIMEOUT", f"{label}: runner hung instead of rejecting: {result['message']}"
        )
        self.assertEqual(result["status"], "error", f"{label}: expected status error, got {result['raw']}")
        self.assertEqual(
            result["category"],
            "IR_FORMAT_ERROR",
            f"{label}: must fail closed as IR_FORMAT_ERROR, got {result['raw']}",
        )

    def assert_stdout(self, result: dict, expected: str, label: str) -> None:
        self.assertEqual(result["status"], "pass", f"{label}: expected pass, got {result['raw']}")
        self.assertEqual(result["category"], "OK", f"{label}: expected OK, got {result['raw']}")
        self.assertEqual(result["stdout"], expected, f"{label}: stdout mismatch")

    # SEC-01: functions.main.code must be a list (not an object / string).
    def test_sec_01_code_must_be_a_list(self) -> None:
        """SEC-01: top-level function shape."""
        cases = {
            "code is object": make_program({}),
            "code is string": make_program("RETURN"),
            "code is null": make_program(None),
        }
        for label, program in cases.items():
            with self.subTest(label):
                self.assert_format_error(run_ir(program), label)

    # SEC-02: opcode allowlist.
    def test_sec_02_unknown_opcode(self) -> None:
        """SEC-02: unknown opcode."""
        for opcode in ("FROB", "toString", "constructor", ""):
            program = make_program([[opcode, 0], ["PUSH", 0], ["RETURN"]])
            with self.subTest(opcode=repr(opcode)):
                self.assert_format_error(run_ir(program), f"opcode {opcode!r}")

    # SEC-03: entry must be an own key, never an inherited prototype name.
    def test_sec_03_entry_must_be_own_key(self) -> None:
        """SEC-03: entry inherited prototype names must not resolve."""
        for entry in ("toString", "constructor", "__proto__", "hasOwnProperty"):
            program = make_program([["PUSH", 0], ["RETURN"]], entry=entry)
            with self.subTest(entry=entry):
                self.assert_format_error(run_ir(program), f"entry {entry!r}")

    # SEC-04: operand arity per opcode.
    def test_sec_04_wrong_arity(self) -> None:
        """SEC-04: opcode arity."""
        cases = {
            "ADD with operand": [["ADD", 1], ["PUSH", 0], ["RETURN"]],
            "PUSH without operand": [["PUSH"], ["RETURN"]],
            "CALL without argc": [["CALL", "print"], ["RETURN"]],
            "MAKE_LIST without count": [["MAKE_LIST"], ["RETURN"]],
            "JUMP extra operand": [["JUMP", 0, 0], ["PUSH", 0], ["RETURN"]],
            "negative SETUP_TRY": [["SETUP_TRY", -1], ["PUSH", 0], ["RETURN"]],
        }
        for label, code in cases.items():
            with self.subTest(label):
                self.assert_format_error(run_ir(make_program(code)), label)

    # SEC-05: operand types.
    def test_sec_05_wrong_operand_types(self) -> None:
        """SEC-05: operand types."""
        cases = {
            "LOAD number": [["LOAD", 5], ["PUSH", 0], ["RETURN"]],
            "STORE bool": [["STORE", True], ["PUSH", 0], ["RETURN"]],
            "JUMP string": [["JUMP", "1"], ["PUSH", 0], ["RETURN"]],
            "MAKE_LIST string": [["MAKE_LIST", "1"], ["PUSH", 0], ["RETURN"]],
            "CALL bool argc": [["CALL", "print", True], ["RETURN"]],
            "PUSH list constant": [["PUSH", [1]], ["PUSH", 0], ["RETURN"]],
            "MAKE_RECORD name not string": [["MAKE_RECORD", 5, []], ["PUSH", 0], ["RETURN"]],
        }
        for label, code in cases.items():
            with self.subTest(label):
                self.assert_format_error(run_ir(make_program(code)), label)

    # SEC-06: jump targets in [0, len(code)] only.
    def test_sec_06_jump_target_out_of_range(self) -> None:
        """SEC-06: jump target range."""
        cases = {
            "JUMP past end": [["JUMP", 4], ["PUSH", 0], ["RETURN"]],
            "JUMP negative": [["JUMP", -1], ["PUSH", 0], ["RETURN"]],
            "JUMP_IF_FALSE past end": [["JUMP_IF_FALSE", 9], ["PUSH", 0], ["RETURN"]],
        }
        for label, code in cases.items():
            with self.subTest(label):
                self.assert_format_error(run_ir(make_program(code)), label)

    # SEC-07: MAKE_RECORD needs declared records metadata.
    def test_sec_07_make_record_undeclared(self) -> None:
        """SEC-07: MAKE_RECORD for an undeclared record."""
        code = [["PUSH", 1], ["MAKE_RECORD", "Q", ["x"]], ["PUSH", 0], ["RETURN"]]
        with self.subTest("records absent"):
            self.assert_format_error(run_ir(make_program(code)), "no records metadata")
        records = {"P": {"fields": [{"name": "x", "type": "int"}]}}
        with self.subTest("other record declared"):
            self.assert_format_error(run_ir(make_program(code, records=records)), "Q not declared")

    # SEC-08: MAKE_RECORD field set must exactly match the declaration.
    def test_sec_08_make_record_field_set(self) -> None:
        """SEC-08: MAKE_RECORD missing/extra/duplicate fields."""
        records = {
            "P": {
                "fields": [
                    {"name": "x", "type": "int"},
                    {"name": "y", "type": "int"},
                ]
            }
        }
        cases = {
            "missing field": ["P", ["x"]],
            "extra field": ["P", ["x", "y", "z"]],
            "duplicate field": ["P", ["x", "x"]],
        }
        for label, (name, fields) in cases.items():
            code = [["PUSH", 1], ["PUSH", 2], ["MAKE_RECORD", name, fields], ["PUSH", 0], ["RETURN"]]
            with self.subTest(label):
                self.assert_format_error(run_ir(make_program(code, records=records)), label)

        good = [["PUSH", 1], ["PUSH", 2], ["MAKE_RECORD", "P", ["x", "y"]], ["PUSH", 0], ["RETURN"]]
        with self.subTest("exact field set passes"):
            self.assert_stdout(run_ir(make_program(good, records=records)), "", "valid MAKE_RECORD")

    # SEC-09: constants are int64 and finite.
    def test_sec_09_constant_range_and_finite(self) -> None:
        """SEC-09: int64 range and non-finite float constants."""
        out_of_range = [2 ** 63, -(2 ** 63) - 2048, 10 ** 30]
        for value in out_of_range:
            with self.subTest(value=value):
                code = [["PUSH", value], ["PUSH", 0], ["RETURN"]]
                self.assert_format_error(run_ir(make_program(code)), f"int {value}")

        # JSON has no NaN/Infinity literals, but 1e999 overflows to Infinity.
        raw = (
            '{"format":"RANCAGE-IR","version":"0.2","entry":"main",'
            '"functions":{"main":{"params":[],"code":[["PUSH",1e999],["PUSH",0],["RETURN"]]}}}'
        )
        with self.subTest("non-finite 1e999"):
            self.assert_format_error(run_ir_text(raw), "non-finite constant")
        self.assertTrue(math.isinf(1e999))

    # SEC-10: integers above 2^53 keep their exact value.
    def test_sec_10_int_precision_above_2_53(self) -> None:
        """SEC-10: 9007199254740993 must not become 9007199254740992."""
        cases = {
            9007199254740993: "9007199254740993\n",
            9223372036854775807: "9223372036854775807\n",
            -9223372036854775808: "-9223372036854775808\n",
        }
        for value, expected in cases.items():
            code = [["PUSH", value], ["CALL", "print", 1], ["PUSH", 0], ["RETURN"]]
            with self.subTest(value=value):
                self.assert_stdout(run_ir(make_program(code)), expected, f"constant {value}")

    # SEC-11: function count and per-function instruction cap at load time.
    def test_sec_11_function_and_instruction_caps(self) -> None:
        """SEC-11: 11 functions pass; >1e6 instructions rejected at load."""
        functions = {"main": {"params": [], "code": [["PUSH", 0], ["RETURN"]]}}
        for index in range(1, 11):
            functions[f"f{index}"] = {"params": [], "code": [["PUSH", index], ["RETURN"]]}
        with self.subTest("11 functions"):
            self.assert_stdout(run_ir(make_program([], functions=functions)), "", "11 functions")

        # 1,000,002 instructions: one JUMP 0 followed by 1,000,001 PUSH.
        # If the cap is missing this runs (RESOURCE_LIMIT) instead of rejecting.
        head = (
            '{"format":"RANCAGE-IR","version":"0.2","entry":"main",'
            '"functions":{"main":{"params":[],"code":[["JUMP",0]'
        )
        body = ',["PUSH",0]' * 1_000_001
        tail = "]}}}"
        text = head + body + tail
        with self.subTest("1,000,002 instructions"):
            self.assert_format_error(run_ir_text(text, timeout=RUN_TIMEOUT), "instruction cap")

    # SEC-12: bad limits must fall back to defaults, never disable a guard.
    def test_sec_12_limit_sanitization(self) -> None:
        """SEC-12: maxSteps/maxDepth/maxAllocatedUnits NaN, Infinity, 0, -1."""
        loop_program = make_program([["JUMP", 0]])
        bad_values = [float("nan"), float("inf"), 0, -1]
        for key in ("maxSteps", "maxDepth", "maxAllocatedUnits"):
            for value in bad_values:
                label = f"{key}={value!r}"
                with self.subTest(label):
                    result = run_core(loop_program, {key: value}, timeout=RUN_TIMEOUT)
                    self.assertNotEqual(result["category"], "TIMEOUT", f"{label}: guard was disabled, program hung")
                    self.assertNotEqual(
                        result["status"], "pass", f"{label}: infinite loop reported pass"
                    )
                    self.assertEqual(
                        result["category"],
                        "RESOURCE_LIMIT",
                        f"{label}: expected RESOURCE_LIMIT, got {result['raw']}",
                    )

    # SEC-13: input size cap before parsing.
    def test_sec_13_input_size_cap(self) -> None:
        """SEC-13: document larger than 16 MiB is rejected before parsing."""
        oversized = b'{"pad":"' + (b"A" * (INPUT_CAP + 1)) + b'"}'
        self.assertGreater(len(oversized), INPUT_CAP)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "oversized.json"
            path.write_bytes(oversized)
            proc = subprocess.run(
                ["node", str(IR_RUNNER), str(path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=RUN_TIMEOUT,
                check=False,
            )
        raw = _parse_json_output(proc.stdout)
        self.assertIsNotNone(raw, f"oversized input produced no JSON: {proc.stdout!r} {proc.stderr!r}")
        self.assert_format_error(_normalize(raw), "oversized input")

    # SEC-14: numeric and collection stdout parity with Python.
    def test_sec_14_stdout_parity_numeric_edges(self) -> None:
        """SEC-14: equality, int64 compare, float and collection formatting."""
        str_1e16 = [["PUSH", 1e16], ["CALL", "str", 1], ["CALL", "print", 1], ["PUSH", 0], ["RETURN"]]
        list_eq = [
            ["PUSH", 1], ["MAKE_LIST", 1],
            ["PUSH", 1], ["MAKE_LIST", 1],
            ["EQ"], ["CALL", "print", 1], ["PUSH", 0], ["RETURN"],
        ]
        big_cmp = [
            ["PUSH", 9007199254740993], ["PUSH", 9007199254740992],
            ["GT"], ["CALL", "print", 1], ["PUSH", 0], ["RETURN"],
        ]
        list_print = [
            ["PUSH", 1], ["PUSH", 2], ["MAKE_LIST", 2],
            ["CALL", "print", 1], ["PUSH", 0], ["RETURN"],
        ]
        list_string = [
            ["PUSH", 1], ["PUSH", "x"], ["MAKE_LIST", 2],
            ["CALL", "print", 1], ["PUSH", 0], ["RETURN"],
        ]
        map_print = [
            ["PUSH", "a"], ["PUSH", 1],
            ["PUSH", "b"], ["PUSH", 2],
            ["MAKE_MAP", 2], ["CALL", "print", 1], ["PUSH", 0], ["RETURN"],
        ]
        cases = {
            "[1] == [1]": (list_eq, "true\n"),
            "9007199254740993 > 9007199254740992": (big_cmp, "true\n"),
            "str(1e16)": (str_1e16, "1e+16\n"),
            "list [1, 2]": (list_print, "[1, 2]\n"),
            "list [1, 'x']": (list_string, "[1, 'x']\n"),
            "map {'a': 1, 'b': 2}": (map_print, "{'a': 1, 'b': 2}\n"),
        }
        for label, (code, expected) in cases.items():
            with self.subTest(label):
                self.assert_stdout(run_ir(make_program(code)), expected, label)


if __name__ == "__main__":
    unittest.main(verbosity=2)
