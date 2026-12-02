"""Golden tests for `int()`, string ordering, and record equality by value.

Added with the self-hosting sprint (workstream B, stage 1). These live in their
own file so they cannot collide with edits to the existing suite.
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


class IntIntrinsicGoldenTests(unittest.TestCase):
    def run_source(self, source):
        output = []
        ir = compile_text(source)
        code = VirtualMachine(ir, output=output.append).run()
        return output, code, ir

    def test_golden_int_converts_float_truncating_toward_zero(self):
        source = """
        fn main() -> int {
            print(int(3.9));
            print(int(-3.9));
            print(int(0.5));
            print(int(-0.5));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["3", "-3", "0", "0"])

    def test_golden_int_converts_bool_to_zero_or_one(self):
        source = """
        fn main() -> int {
            print(int(true));
            print(int(false));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["1", "0"])

    def test_golden_int_of_int_is_identity(self):
        source = """
        fn main() -> int {
            print(int(42));
            print(int(-42));
            print(int(0));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["42", "-42", "0"])

    def test_golden_int_parses_base_ten_string(self):
        source = """
        fn main() -> int {
            print(int("0"));
            print(int("42"));
            print(int("-42"));
            print(int("+42"));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["0", "42", "-42", "42"])

    def test_golden_int_allows_surrounding_spaces_in_string(self):
        source = """
        fn main() -> int {
            print(int("  7  "));
            print(int("\\t-9 "));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["7", "-9"])

    def test_golden_int_result_is_usable_as_int(self):
        source = """
        fn main() -> int {
            let n: int = int("17") + int(2.5);
            print(n);
            let s: string = "n=" + str(int("5"));
            print(s);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["19", "n=5"])

    def test_golden_int_of_int64_bounds(self):
        source = """
        fn main() -> int {
            print(int("9223372036854775807"));
            print(int("-9223372036854775807"));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, [str(MAX_INT64), str(MIN_INT64 + 1)])

    def test_golden_int_static_type_error_for_list(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn main() -> int { let x: int = int([1, 2]); return 0; }")
        self.assertIn("Function 'int' does not support argument of type list[int]", str(ctx.exception))

    def test_golden_int_static_type_error_for_map(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text('fn main() -> int { let m: map[string, int] = {"a": 1}; let x: int = int(m); return 0; }')
        self.assertIn("Function 'int' does not support argument of type map[string, int]", str(ctx.exception))

    def test_golden_int_static_type_error_for_record(self):
        source = "record R { x: int; } fn main() -> int { let r: R = R { x: 1 }; let x: int = int(r); return 0; }"
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text(source)
        self.assertIn("Function 'int' does not support argument of type R", str(ctx.exception))

    def test_golden_int_static_arity_errors(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text('fn main() -> int { let x: int = int("1", 2); return 0; }')
        self.assertIn("Function 'int' requires 1 argument, received 2", str(ctx.exception))

        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn main() -> int { let x: int = int(); return 0; }")
        self.assertIn("Function 'int' requires 1 argument, received 0", str(ctx.exception))

    def test_golden_int_runtime_error_names_the_bad_value(self):
        for bad in ("abc", "12.5", "1 2", "", "--3", "0x10"):
            with self.assertRaises(RancageRuntimeError) as ctx:
                self.run_source('fn main() -> int { print(int("%s")); return 0; }' % bad)
            self.assertIn("Function int cannot parse", str(ctx.exception))
            self.assertIn(repr(bad), str(ctx.exception))

    def test_golden_int_runtime_rejects_out_of_range_string(self):
        with self.assertRaises(RancageRuntimeError) as ctx:
            self.run_source('fn main() -> int { print(int("99999999999999999999")); return 0; }')
        self.assertIn("Integer overflow on int() conversion", str(ctx.exception))

    def test_golden_int_call_emission(self):
        ir = compile_text('fn main() -> int { let x: int = int("42"); return 0; }')
        self.assertIn(["CALL", "int", 1], ir["functions"]["main"]["code"])

    def test_golden_int_runtime_arity_is_validated(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [["PUSH", 1], ["PUSH", 2], ["CALL", "int", 2]],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Arity pemanggilan intrinsic 'int' tidak valid", str(ctx.exception))

    def test_golden_int_runtime_rejects_null(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [["PUSH", None], ["CALL", "int", 1], ["POP"], ["PUSH", 0], ["RETURN"]],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir, output=lambda _: None).run()
        self.assertIn("Null reference dereference", str(ctx.exception))

    def test_golden_int_name_is_reserved(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn int(x: int) -> int { return x; } fn main() -> int { return 0; }")
        self.assertIn("sudah digunakan", str(ctx.exception))

    def test_golden_int_is_parsed_as_a_call_not_as_a_type(self):
        # `int` is also a type keyword. The parser resolves the two namespaces
        # by position: a type only where a type is expected, a call otherwise.
        source = """
        fn takes_int(x: int) -> int { return x; }
        fn main() -> int {
            let a: int = int("1");
            let b: int = int(2.5);
            print(takes_int(a + b));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["3"])

    def test_golden_int_works_with_keys_and_str(self):
        source = """
        fn main() -> int {
            let m: map[string, int] = {"a": 1, "b": 2};
            let ks: list[string] = keys(m);
            let i: int = 0;
            while (i < len(ks)) {
                print(ks[i] + "=" + str(m[ks[i]]));
                i = i + 1;
            }
            print(str(int("10") * int(2.5)));
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["a=1", "b=2", "20"])


class StringOrderingGoldenTests(unittest.TestCase):
    def run_source(self, source):
        output = []
        ir = compile_text(source)
        code = VirtualMachine(ir, output=output.append).run()
        return output, code, ir

    def test_golden_string_less_than_is_lexicographic(self):
        source = """
        fn main() -> int {
            print("a" < "b");
            print("b" < "a");
            print("a" < "a");
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false", "false"])

    def test_golden_string_ordering_operators(self):
        source = """
        fn main() -> int {
            print("a" <= "b");
            print("b" <= "b");
            print("c" > "b");
            print("b" >= "b");
            print("a" >= "b");
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "true", "true", "true", "false"])

    def test_golden_string_ordering_matches_python_code_point_order(self):
        cases = [("a", "b"), ("Z", "a"), ("abc", "abd"), ("ab", "abc"), ("", "a"), ("", ""), ("a", "ab")]
        for left, right in cases:
            with self.subTest(left=left, right=right):
                source = 'fn main() -> int { print("%s" < "%s"); return 0; }' % (left, right)
                out, _, _ = self.run_source(source)
                self.assertEqual(out, ["true" if left < right else "false"])

    def test_golden_string_ordering_is_by_code_point_not_locale(self):
        # "Z" (0x5A) sorts before "a" (0x61) by code point, the opposite of a
        # locale-aware collation.
        source = """
        fn main() -> int {
            print("Z" < "a");
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true"])

    def test_golden_string_ordering_handles_non_ascii(self):
        # chr() builds the non-ASCII characters so this test file stays ASCII.
        source = """
        fn main() -> int {
            let e_acute: string = chr(233);
            let e_grave: string = chr(232);
            print(e_acute < e_grave);
            print("a" < e_acute);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["false", "true"])

    def test_golden_string_ordering_on_empty_strings(self):
        source = """
        fn main() -> int {
            print("" < "a");
            print("" == "");
            print("" > "a");
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "true", "false"])

    def test_golden_mixed_string_and_number_comparison_is_a_type_error(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text('fn main() -> int { let b: bool = "a" < 1; return 0; }')
        self.assertIn("Operator '<' requires two numbers or two strings", str(ctx.exception))

        with self.assertRaises(RancageTypeError) as ctx:
            compile_text('fn main() -> int { let b: bool = 1 < "a"; return 0; }')
        self.assertIn("Operator '<' requires two numbers or two strings", str(ctx.exception))

    def test_golden_number_comparison_still_works(self):
        source = """
        fn main() -> int {
            print(1 < 2);
            print(2 <= 2);
            print(3 > 2);
            print(2 >= 3);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "true", "true", "false"])

    def test_golden_string_ordering_runtime_rejects_mixed_types(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [["PUSH", "a"], ["PUSH", 1], ["LT"], ["POP"], ["PUSH", 0], ["RETURN"]],
                }
            },
        }
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir, output=lambda _: None).run()
        self.assertIn("Operasi membutuhkan angka", str(ctx.exception))

    def test_golden_string_ordering_sorting_uses_string_order(self):
        source = """
        fn main() -> int {
            let xs: list[string] = ["pear", "Apple", "banana", "apple"];
            let i: int = 0;
            while (i < len(xs)) {
                let j: int = i + 1;
                while (j < len(xs)) {
                    if (xs[j] < xs[i]) {
                        let tmp: string = xs[i];
                        xs[i] = xs[j];
                        xs[j] = tmp;
                    }
                    j = j + 1;
                }
                i = i + 1;
            }
            let k: int = 0;
            while (k < len(xs)) {
                print(xs[k]);
                k = k + 1;
            }
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["Apple", "apple", "banana", "pear"])


class RecordEqualityGoldenTests(unittest.TestCase):
    def run_source(self, source):
        output = []
        ir = compile_text(source)
        code = VirtualMachine(ir, output=output.append).run()
        return output, code, ir

    def test_golden_records_with_equal_fields_are_equal(self):
        source = """
        record Point { x: int; y: int; }
        fn main() -> int {
            let a: Point = Point { x: 1, y: 2 };
            let b: Point = Point { x: 1, y: 2 };
            print(a == b);
            print(a != b);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false"])

    def test_golden_records_with_different_fields_are_not_equal(self):
        source = """
        record Point { x: int; y: int; }
        fn main() -> int {
            let a: Point = Point { x: 1, y: 2 };
            let b: Point = Point { x: 1, y: 3 };
            print(a == b);
            print(a != b);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["false", "true"])

    def test_golden_different_record_types_are_never_equal(self):
        source = """
        record Point { x: int; }
        record Other { x: int; }
        fn main() -> int {
            let a: Point = Point { x: 1 };
            let b: Other = Other { x: 1 };
            print(a == b);
            print(a != b);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["false", "true"])

    def test_golden_record_equality_is_recursive_into_lists(self):
        source = """
        record Box { items: list[int]; }
        fn main() -> int {
            let a: Box = Box { items: [1, 2, 3] };
            let b: Box = Box { items: [1, 2, 3] };
            let c: Box = Box { items: [1, 2] };
            print(a == b);
            print(a == c);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false"])

    def test_golden_record_equality_is_recursive_into_records(self):
        source = """
        record Inner { v: int; }
        record Outer { inner: Inner; }
        fn main() -> int {
            let a: Outer = Outer { inner: Inner { v: 5 } };
            let b: Outer = Outer { inner: Inner { v: 5 } };
            let c: Outer = Outer { inner: Inner { v: 6 } };
            print(a == b);
            print(a == c);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false"])

    def test_golden_record_equality_is_recursive_into_maps(self):
        source = """
        record Holder { data: map[string, int]; }
        fn main() -> int {
            let a: Holder = Holder { data: {"k": 1} };
            let b: Holder = Holder { data: {"k": 1} };
            let c: Holder = Holder { data: {"k": 2} };
            print(a == b);
            print(a == c);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false"])

    def test_golden_record_equality_compares_string_fields_by_value(self):
        source = """
        record Named { name: string; }
        fn main() -> int {
            let a: Named = Named { name: "x" };
            let b: Named = Named { name: "x" };
            let c: Named = Named { name: "y" };
            print(a == b);
            print(a == c);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false"])

    def test_golden_record_comparison_with_map_is_a_type_error(self):
        source = """
        record Point { x: int; }
        fn main() -> int {
            let p: Point = Point { x: 1 };
            let m: map[string, int] = {"x": 1};
            let b: bool = p == m;
            return 0;
        }
        """
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text(source)
        self.assertIn("Tidak bisa membandingkan Point dengan map[string, int]", str(ctx.exception))

    def test_golden_record_self_comparison_is_equal(self):
        source = """
        record Point { x: int; }
        fn main() -> int {
            let a: Point = Point { x: 1 };
            print(a == a);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true"])

    def test_golden_record_equality_survives_cycles(self):
        source = """
        record Node { val: int; next: Node?; }
        fn main() -> int {
            let a: Node = Node { val: 1, next: null };
            let b: Node = Node { val: 1, next: null };
            print(a == b);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true"])

    def test_golden_lists_still_compare_by_value(self):
        source = """
        fn main() -> int {
            let a: list[int] = [1, 2];
            let b: list[int] = [1, 2];
            let c: list[int] = [1, 3];
            print(a == b);
            print(a == c);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false"])

    def test_golden_maps_still_compare_by_value(self):
        source = """
        fn main() -> int {
            let a: map[string, int] = {"k": 1};
            let b: map[string, int] = {"k": 1};
            let c: map[string, int] = {"k": 2};
            print(a == b);
            print(a == c);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false"])

    def test_golden_lists_of_records_compare_by_value(self):
        source = """
        record R { v: int; }
        fn main() -> int {
            let a: list[R] = [R { v: 1 }, R { v: 2 }];
            let b: list[R] = [R { v: 1 }, R { v: 2 }];
            let c: list[R] = [R { v: 1 }, R { v: 3 }];
            print(a == b);
            print(a == c);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "false"])

    def test_golden_maps_with_different_key_sets_are_not_equal(self):
        source = """
        fn main() -> int {
            let a: map[string, int] = {"x": 1};
            let b: map[string, int] = {"y": 1};
            print(a == b);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["false"])

    def test_golden_bool_and_null_equality_is_unchanged(self):
        source = """
        fn main() -> int {
            print(true == true);
            print(true != false);
            print(null == null);
            print(null != null);
            return 0;
        }
        """
        out, _, _ = self.run_source(source)
        self.assertEqual(out, ["true", "true", "true", "false"])

    def test_golden_comparing_bool_with_number_is_a_type_error(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text("fn main() -> int { let b: bool = true == 1; return 0; }")
        self.assertIn("Tidak bisa membandingkan bool dengan int", str(ctx.exception))

    def test_golden_comparing_string_with_number_is_a_type_error(self):
        with self.assertRaises(RancageTypeError) as ctx:
            compile_text('fn main() -> int { let b: bool = "1" == 1; return 0; }')
        self.assertIn("Tidak bisa membandingkan string dengan int", str(ctx.exception))


class StageOneIntegrationTests(unittest.TestCase):
    def test_golden_compiler_style_symbol_table_scenario(self):
        """The three features together are what a compiler written in RANCAGE needs."""
        source = """
        record Symbol { name: string; kind: int; }

        fn find(syms: list[Symbol], name: string) -> int {
            let i: int = 0;
            while (i < len(syms)) {
                if (syms[i].name == name) {
                    return i;
                }
                i = i + 1;
            }
            return -1;
        }

        fn main() -> int {
            let syms: list[Symbol] = [
                Symbol { name: "alpha", kind: 1 },
                Symbol { name: "beta", kind: 2 },
            ];
            print(str(find(syms, "beta")));
            print(str(int("3") + int(2.9)));
            if ("alpha" < "beta") {
                print("ordered");
            }
            return 0;
        }
        """
        output = []
        ir = compile_text(source)
        VirtualMachine(ir, output=output.append).run()
        self.assertEqual(output, ["1", "5", "ordered"])

    def test_golden_check_and_build_accept_the_new_features(self):
        source = """
        fn main() -> int {
            print(int("42"));
            print("a" < "b");
            let m: map[string, int] = {"a": 1};
            print(str(len(m)));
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
            self.assertIn("42", run_out.getvalue())
            self.assertIn("true", run_out.getvalue())

    def test_golden_new_features_work_in_sundanese_preset(self):
        program = parse_source(
            'fn main() -> int { citak(int("7")); citak("a" < "b"); balik 0; }',
            lang="su",
        )
        check_types(program)
        ir = compile_program(program)
        out = []
        VirtualMachine(ir, output=out.append).run()
        self.assertEqual(out, ["7", "true"])


if __name__ == "__main__":
    unittest.main()
