"""Golden tests for the `str` and `keys` intrinsics.

Added with the self-hosting sprint (workstream B). These live in their own file
so they cannot collide with edits to the existing suite.
"""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from rancage.cli import main as cli_main
from rancage.compiler import compile_program
from rancage.parser import parse_source
from rancage.typesys import RancageTypeError, check_types
from rancage.vm import MAX_INT64, MIN_INT64, RancageRuntimeError, VirtualMachine


def compile_text(source):
    program = parse_source(source)
    check_types(program)
    return compile_program(program)


class IntrinsicStrGoldenTests(unittest.TestCase):
    def run_source(self, source):
        output = []
        ir = compile_text(source)
        code = VirtualMachine(ir, output=output.append).run()
        return output, code, ir

    def test_golden_str_builds_text_from_number(self):
        source = """
        fn main() -> int {
            print("n=" + str(42));
            return 0;
        }
        """
        out, code, _ = self.run_source(source)
        self.assertEqual(out, ["n=42"])
        self.assertEqual(code, 0)

    def test_golden_str_matches_print_formatting_for_scalars(self):
        source = """
        fn main() -> int {
            print(str(42));
            print(str(-7));
            print(str(1.5));
            print(str(0.25));
            print(str(true));
            print(str(false));
            print(str("text"));
            print(str(null));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["42", "-7", "1.5", "0.25", "true", "false", "text", "null"])

    def test_golden_str_agrees_with_print_for_same_value(self):
        source = """
        fn main() -> int {
            print(42);
            print(str(42));
            print(1.5);
            print(str(1.5));
            print(true);
            print(str(true));
            print(null);
            print(str(null));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out[:2], ["42", "42"])
        self.assertEqual(out[2:4], ["1.5", "1.5"])
        self.assertEqual(out[4:6], ["true", "true"])
        self.assertEqual(out[6:8], ["null", "null"])

    def test_golden_str_of_int64_bounds(self):
        # MIN_INT64 itself is not expressible as a literal: the VM rejects the
        # constant 9223372036854775808 before negation, so the bound is probed
        # one step inside the range.
        source = """
        fn main() -> int {
            print(str(9223372036854775807));
            print(str(-9223372036854775807));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, [str(MAX_INT64), str(MIN_INT64 + 1)])

    def test_golden_str_builds_json_ish_text_from_ints(self):
        source = """
        fn main() -> int {
            let name: string = "x";
            let count: int = 3;
            let ratio: float = 0.5;
            let json: string = "{\\"" + name + "\\":" + str(count) + ",\\"ratio\\":" + str(ratio) + "}";
            print(json);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ['{"x":3,"ratio":0.5}'])

    def test_golden_str_of_nullable_int(self):
        source = """
        fn main() -> int {
            let a: int? = 5;
            let b: int? = null;
            print(str(a));
            print(str(b));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["5", "null"])

    def test_str_call_emission(self):
        source = 'fn main() -> int { let s: string = str(42); return 0; }'
        ir = compile_text(source)
        code = ir["functions"]["main"]["code"]
        self.assertIn(["CALL", "str", 1], code)

    def test_str_static_type_errors(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn main() -> int { let s: string = str([1, 2]); return 0; }")
        self.assertIn("Fungsi 'str' tidak mendukung argumen bertipe list[int]", str(ctx.exception))

        with self.assertRaises(RancageTypeError) as ctx:
            compile_text('fn main() -> int { let m: map[string, int] = {"a": 1}; let s: string = str(m); return 0; }')
        self.assertIn("Fungsi 'str' tidak mendukung argumen bertipe map[string, int]", str(ctx.exception))

        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn main() -> int { let s: string = str(1, 2); return 0; }")
        self.assertIn("Fungsi 'str' membutuhkan 1 argumen, menerima 2", str(ctx.exception))

        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn main() -> int { let s: string = str(); return 0; }")
        self.assertIn("Fungsi 'str' membutuhkan 1 argumen, menerima 0", str(ctx.exception))

    def test_str_runtime_type_error_on_collection(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [
                        ["PUSH", 1],
                        ["MAKE_LIST", 1],
                        ["CALL", "str", 1],
                        ["POP"],
                        ["PUSH", 0],
                        ["RETURN"],
                    ],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir, output=lambda _: None).run()
        self.assertIn("Fungsi str tidak mendukung tipe: list", str(ctx.exception))

    def test_str_runtime_rejects_map_and_record(self):
        map_ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [
                        ["PUSH", "a"],
                        ["PUSH", 1],
                        ["MAKE_MAP", 1],
                        ["CALL", "str", 1],
                        ["POP"],
                        ["PUSH", 0],
                        ["RETURN"],
                    ],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(map_ir, output=lambda _: None).run()
        self.assertIn("Fungsi str tidak mendukung tipe: dict", str(ctx.exception))

        record_ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "records": {"R": {"fields": [{"name": "x", "type": "int"}]}},
            "functions": {
                "main": {
                    "params": [],
                    "code": [
                        ["PUSH", 1],
                        ["MAKE_RECORD", "R", ["x"]],
                        ["CALL", "str", 1],
                        ["POP"],
                        ["PUSH", 0],
                        ["RETURN"],
                    ],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(record_ir, output=lambda _: None).run()
        self.assertIn("Fungsi str tidak mendukung tipe: RecordInstance", str(ctx.exception))

    def test_str_runtime_arity_is_validated(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [["PUSH", 1], ["PUSH", 2], ["CALL", "str", 2]],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Arity pemanggilan intrinsic 'str' tidak valid", str(ctx.exception))


class IntrinsicKeysGoldenTests(unittest.TestCase):
    def run_source(self, source):
        output = []
        ir = compile_text(source)
        code = VirtualMachine(ir, output=output.append).run()
        return output, code, ir

    def test_golden_keys_returns_insertion_order(self):
        source = """
        fn main() -> int {
            let m: map[string, int] = {"zebra": 1, "apple": 2, "mango": 3};
            let ks: list[string] = keys(m);
            print(len(ks));
            print(ks[0]);
            print(ks[1]);
            print(ks[2]);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["3", "zebra", "apple", "mango"])

    def test_golden_keys_of_empty_map(self):
        source = """
        fn main() -> int {
            let m: map[string, int] = {};
            let ks: list[string] = keys(m);
            print(len(ks));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["0"])

    def test_golden_keys_follows_insertion_not_sorted_order(self):
        source = """
        fn main() -> int {
            let m: map[string, int] = {"c": 1, "a": 2, "b": 3};
            let ks: list[string] = keys(m);
            let i: int = 0;
            while (i < len(ks)) {
                print(ks[i]);
                i = i + 1;
            }
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["c", "a", "b"])

    def test_golden_keys_reflects_later_insertions(self):
        source = """
        fn main() -> int {
            let m: map[string, int] = {"a": 1};
            m["b"] = 2;
            m["c"] = 3;
            let ks: list[string] = keys(m);
            print(len(ks));
            print(ks[0]);
            print(ks[1]);
            print(ks[2]);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["3", "a", "b", "c"])

    def test_golden_keys_survives_map_remove(self):
        source = """
        fn main() -> int {
            let m: map[string, int] = {"a": 1, "b": 2, "c": 3};
            let removed: bool = map_remove(m, "b");
            let ks: list[string] = keys(m);
            print(removed);
            print(len(ks));
            print(ks[0]);
            print(ks[1]);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "2", "a", "c"])

    def test_golden_keys_result_is_a_snapshot_not_a_live_view(self):
        source = """
        fn main() -> int {
            let m: map[string, int] = {"a": 1};
            let ks: list[string] = keys(m);
            m["b"] = 2;
            print(len(ks));
            print(len(keys(m)));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["1", "2"])

    def test_keys_call_emission(self):
        source = 'fn main() -> int { let m: map[string, int] = {"a": 1}; let ks: list[string] = keys(m); return 0; }'
        ir = compile_text(source)
        code = ir["functions"]["main"]["code"]
        self.assertIn(["CALL", "keys", 1], code)

    def test_keys_static_type_errors(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text('fn main() -> int { let ks: list[string] = keys([1, 2]); return 0; }')
        self.assertIn("Argumen 'keys' harus bertipe map, bukan list[int]", str(ctx.exception))

        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn main() -> int { let ks: list[string] = keys(42); return 0; }")
        self.assertIn("Argumen 'keys' harus bertipe map, bukan int", str(ctx.exception))

        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn main() -> int { let ks: list[string] = keys(); return 0; }")
        self.assertIn("Fungsi 'keys' membutuhkan 1 argumen, menerima 0", str(ctx.exception))

    def test_keys_result_type_is_list_of_string(self):
        ir = compile_text('fn main() -> int { let m: map[string, int] = {"a": 1}; let ks: list[string] = keys(m); return 0; }')
        self.assertIn(["CALL", "keys", 1], ir["functions"]["main"]["code"])

    def test_keys_runtime_type_error_on_non_map(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [
                        ["PUSH", 7],
                        ["CALL", "keys", 1],
                        ["POP"],
                        ["PUSH", 0],
                        ["RETURN"],
                    ],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir, output=lambda _: None).run()
        self.assertIn("Argumen 1 keys harus bertipe map", str(ctx.exception))

    def test_keys_runtime_null_dereference(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [
                        ["PUSH", None],
                        ["CALL", "keys", 1],
                        ["POP"],
                        ["PUSH", 0],
                        ["RETURN"],
                    ],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir, output=lambda _: None).run()
        self.assertIn("Null reference dereference", str(ctx.exception))

    def test_keys_runtime_arity_is_validated(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [["CALL", "keys", 2]],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Arity pemanggilan intrinsic 'keys' tidak valid", str(ctx.exception))

    def test_keys_runtime_rejects_record(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "records": {"R": {"fields": [{"name": "x", "type": "int"}]}},
            "functions": {
                "main": {
                    "params": [],
                    "code": [
                        ["PUSH", 1],
                        ["MAKE_RECORD", "R", ["x"]],
                        ["CALL", "keys", 1],
                        ["POP"],
                        ["PUSH", 0],
                        ["RETURN"],
                    ],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir, output=lambda _: None).run()
        self.assertIn("Argumen 1 keys harus bertipe map", str(ctx.exception))

    def test_keys_works_on_const_map(self):
        source = """
        fn main() -> int {
            const m: map[string, int] = {"a": 1, "b": 2};
            let ks: list[string] = keys(m);
            print(str(len(ks)));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["2"])

    def test_keys_result_is_isolated_from_the_source_map(self):
        source = """
        fn main() -> int {
            let m: map[string, int] = {"a": 1};
            let ks: list[string] = keys(m);
            push(ks, "zzz");
            print(str(len(ks)));
            print(str(len(keys(m))));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["2", "1"])


class IntrinsicNamesReservedTests(unittest.TestCase):
    def test_str_and_keys_cannot_be_used_as_function_names(self):
        for name in ("str", "keys"):
            with self.assertRaises(RancageTypeError) as ctx:
                compile_text(f"fn {name}(x: int) -> int {{ return x; }} fn main() -> int {{ return 0; }}")
            self.assertIn("sudah digunakan", str(ctx.exception))

    def test_str_and_keys_work_in_sundanese_preset(self):
        program = parse_source(
            'fn main() -> int { let m: map[string, int] = {"a": 1}; '
            'citak("n=" + str(42)); citak(str(len(keys(m)))); balik 0; }',
            lang="su",
        )
        check_types(program)
        ir = compile_program(program)
        out = []
        VirtualMachine(ir, output=out.append).run()
        self.assertEqual(out, ["n=42", "1"])

    def test_check_and_build_accept_the_new_intrinsics(self):
        source = """
        fn main() -> int {
            print("n=" + str(42));
            let m: map[string, int] = {"a": 1, "b": 2, "c": 3};
            let ks: list[string] = keys(m);
            print(len(ks));
            return 0;
        }
        """
        with tempfile.TemporaryDirectory() as temp:
            src_path = Path(temp) / "prog.rcg"
            rcb_path = Path(temp) / "prog.rcb"
            src_path.write_text(source, encoding="utf-8")

            check_out = io.StringIO()
            with contextlib.redirect_stdout(check_out):
                code = cli_main(["check", str(src_path)])
            self.assertEqual(code, 0)
            self.assertIn("valid (RANCAGE", check_out.getvalue())

            build_out = io.StringIO()
            with contextlib.redirect_stdout(build_out):
                code = cli_main(["build", str(src_path), "-o", str(rcb_path)])
            self.assertEqual(code, 0)
            self.assertTrue(rcb_path.exists())

            run_out = io.StringIO()
            with contextlib.redirect_stdout(run_out):
                code = cli_main(["run", str(rcb_path)])
            self.assertEqual(code, 0)
            self.assertIn("n=42", run_out.getvalue())
            self.assertIn("3", run_out.getvalue())


class SymbolTableScenarioTests(unittest.TestCase):
    """A symbol table needs str() for names and keys() for enumeration."""

    def run_source(self, source):
        output = []
        ir = compile_text(source)
        code = VirtualMachine(ir, output=output.append).run()
        return output, code, ir

    def test_symbol_table_enumeration_and_lookup(self):
        source = """
        fn main() -> int {
            let symbols: map[string, int] = {};
            symbols["alpha"] = 1;
            symbols["beta"] = 2;
            symbols["gamma"] = 3;

            let names: list[string] = keys(symbols);
            let total: int = 0;
            let i: int = 0;
            while (i < len(names)) {
                total = total + symbols[names[i]];
                i = i + 1;
            }
            print(str(total));
            print(str(len(names)));
            print(names[0] + "/" + names[1] + "/" + names[2]);
            return total;
        }
        """
        out, code, _ = self.run_source(source)
        self.assertEqual(out, ["6", "3", "alpha/beta/gamma"])
        self.assertEqual(code, 6)

    def test_symbol_table_serializes_to_text(self):
        source = """
        fn main() -> int {
            let symbols: map[string, int] = {};
            symbols["x"] = 10;
            symbols["y"] = 20;

            let names: list[string] = keys(symbols);
            let out: string = "{";
            let i: int = 0;
            while (i < len(names)) {
                if (i > 0) { out = out + ","; }
                out = out + "\\"" + names[i] + "\\":" + str(symbols[names[i]]);
                i = i + 1;
            }
            out = out + "}";
            print(out);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ['{"x":10,"y":20}'])


if __name__ == "__main__":
    unittest.main()
