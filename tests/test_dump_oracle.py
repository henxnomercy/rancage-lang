"""Tests for the canonical AST/IR dump oracle."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

from rancage.ast import Span
from rancage.cli import load_program
from rancage.cli import main as cli_main
from rancage.compiler import compile_program
from rancage.dump import RancageDumpError, canonical_json, to_plain

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def run_cli(args: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(args)
    return code, out.getvalue(), err.getvalue()


class DumpOracleTests(unittest.TestCase):
    def _write(self, directory: Path, name: str, text: str) -> Path:
        path = directory / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_dump_ast_is_byte_identical_on_repeated_runs(self):
        source = EXAMPLES / "functions.rcg"
        first = run_cli(["dump-ast", str(source)])
        second = run_cli(["dump-ast", str(source)])
        self.assertEqual(first[0], 0)
        self.assertEqual(first, second)
        self.assertTrue(first[1].endswith("\n"))
        json.loads(first[1])

    def test_dump_ir_is_byte_identical_on_repeated_runs(self):
        source = EXAMPLES / "control_flow.rcg"
        first = run_cli(["dump-ir", str(source)])
        second = run_cli(["dump-ir", str(source)])
        self.assertEqual(first[0], 0)
        self.assertEqual(first, second)
        json.loads(first[1])

    def test_dump_ir_matches_build_payload(self):
        source = EXAMPLES / "hello.rcg"
        expected = canonical_json(compile_program(load_program(source)))
        code, dumped, _ = run_cli(["dump-ir", str(source)])
        self.assertEqual(code, 0)
        self.assertEqual(dumped, expected)

    def test_every_ast_node_carries_a_full_span(self):
        code, dumped, _ = run_cli(["dump-ast", str(EXAMPLES / "collections.rcg"), "--lang", "su"])
        self.assertEqual(code, 0)
        tree = json.loads(dumped)
        seen = []

        def walk(value):
            if isinstance(value, list):
                for item in value:
                    walk(item)
                return
            if not isinstance(value, dict):
                return
            kind = value.get("kind")
            if kind not in (None, "Span"):
                span = value.get("span")
                self.assertIsInstance(span, dict, kind)
                for key in ("line", "column", "end_line", "end_column"):
                    self.assertIsInstance(span.get(key), int, (kind, key))
                self.assertGreaterEqual(span["end_line"], span["line"])
                self.assertGreaterEqual(span["end_column"], 1)
                seen.append(kind)
            for item in value.values():
                walk(item)

        walk(tree)
        self.assertGreater(len(seen), 10)

    def test_reflection_sees_new_dataclass_field(self):
        @dataclass
        class Sample:
            name: str
            span: Span
            added_later: int

        plain = to_plain(Sample("x", Span(1, 2, 1, 3), 7))
        self.assertEqual(plain["kind"], "Sample")
        self.assertEqual(plain["added_later"], 7)
        self.assertEqual(
            plain["span"],
            {"kind": "Span", "line": 1, "column": 2, "end_line": 1, "end_column": 3},
        )

    def test_unknown_value_fails_closed(self):
        @dataclass
        class Bad:
            value: object

        with self.assertRaises(RancageDumpError):
            to_plain(Bad(object()))

    def test_at_least_five_examples_dump(self):
        cases = [
            ("contoh_import_en.rcg", "en"),
            ("control_flow.rcg", "en"),
            ("functions.rcg", "en"),
            ("hello.rcg", "en"),
            ("collections.rcg", "su"),
            ("hello_su.rcg", "su"),
            ("records.rcg", "su"),
        ]
        for name, lang in cases:
            with self.subTest(name=name):
                code, dumped, err = run_cli(["dump-ast", str(EXAMPLES / name), "--lang", lang])
                self.assertEqual(code, 0, err)
                self.assertEqual(json.loads(dumped)["kind"], "Program")

    def test_bad_program_error_matches_check(self):
        cases = {
            "parse.rcg": "fn main( -> int {\n",
            "type.rcg": 'fn main() -> int {\n  let x: int = "a";\n  return 0;\n}\n',
            "lex.rcg": "fn main() -> int {\n  return @;\n}\n",
        }
        with tempfile.TemporaryDirectory() as tmp:
            for name, source in cases.items():
                with self.subTest(name=name):
                    bad = self._write(Path(tmp), name, source)
                    check = run_cli(["check", str(bad)])
                    ast = run_cli(["dump-ast", str(bad)])
                    ir = run_cli(["dump-ir", str(bad)])
                    self.assertEqual(check[0], 1)
                    self.assertEqual(ast[0], check[0])
                    self.assertEqual(ir[0], check[0])
                    self.assertEqual(ast[2], check[2])
                    self.assertEqual(ir[2], check[2])
                    self.assertEqual(ast[1], "")
                    self.assertEqual(ir[1], "")

    def test_canonical_numbers_keep_int_and_float_apart(self):
        text = canonical_json({"i": 1, "a": 1.0, "b": -0.0, "c": 0.1, "d": 1e300})
        self.assertEqual(
            text,
            '{"a":1.0,"b":-0.0,"c":0.1,"d":1.0e+300,"i":1}\n',
        )


if __name__ == "__main__":
    unittest.main()
