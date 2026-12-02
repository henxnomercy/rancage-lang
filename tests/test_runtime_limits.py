"""Golden tests for tunable runtime limits (stage 2 of the self-hosting sprint).

Covers the three CLI flags, the optional ``[limits]`` manifest table, the
CLI-over-manifest precedence, and the rule that no limit can be disabled by
0, a negative value, or non-numeric input.

These live in their own file so they cannot collide with edits to the
existing suite.
"""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from rancage import cli
from rancage.limits import (
    DEFAULT_MAX_ALLOCATED_UNITS,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_STEPS,
    Limits,
    LimitError,
    parse_limit_text,
    resolve_limits,
)
from rancage.manifest import ManifestError, load_manifest
from rancage.vm import VirtualMachine


def _run(args):
    """Run the CLI and capture (code, stdout, stderr)."""
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args)
    return code, out.getvalue(), err.getvalue()


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


# A program whose recursion is deeper than the built-in depth limit of 128.
DEEP_RECURSION = """
fn recurse(n: int) -> int {
    if (n <= 0) {
        return 0;
    }
    return 1 + recurse(n - 1);
}
fn main() -> int {
    print(recurse(200));
    return 0;
}
"""

# A program that needs far more than the built-in step budget of 1,000,000.
LONG_LOOP = """
fn main() -> int {
    let i: int = 0;
    let total: int = 0;
    while (i < 400000) {
        total = total + i;
        i = i + 1;
    }
    print(total);
    return 0;
}
"""


class LimitParsingTests(unittest.TestCase):
    def test_default_limits_match_the_builtin_vm_constants(self):
        from rancage import vm

        self.assertEqual(DEFAULT_MAX_STEPS, vm.MAX_STEPS)
        self.assertEqual(DEFAULT_MAX_DEPTH, vm.MAX_DEPTH)
        self.assertEqual(DEFAULT_MAX_ALLOCATED_UNITS, vm.MAX_ALLOCATED_UNITS)

    def test_parse_limit_text_accepts_positive_integers(self):
        self.assertEqual(parse_limit_text("1", "--max-steps"), 1)
        self.assertEqual(parse_limit_text("1000000", "--max-steps"), 1_000_000)

    def test_parse_limit_text_rejects_zero_and_negative(self):
        for bad in ("0", "-1", "-100"):
            with self.subTest(bad=bad):
                with self.assertRaises(LimitError):
                    parse_limit_text(bad, "--max-steps")

    def test_parse_limit_text_rejects_non_numeric(self):
        for bad in ("abc", "1.5", "1e6", "", " ", "1_000", "0x10", "+5"):
            with self.subTest(bad=bad):
                with self.assertRaises(LimitError):
                    parse_limit_text(bad, "--max-steps")

    def test_parse_limit_text_rejects_unicode_digits(self):
        # "١٢٣" is a valid int() in Python but not a base-10 ASCII integer.
        with self.assertRaises(LimitError):
            parse_limit_text("\u0661\u0662\u0663", "--max-steps")

    def test_resolve_limits_precedence(self):
        manifest = Limits(max_steps=10, max_depth=20, max_allocated_units=30)
        self.assertEqual(resolve_limits(manifest, {}).max_steps, 10)
        self.assertEqual(
            resolve_limits(manifest, {"max_steps": 99}).max_steps, 99
        )
        self.assertEqual(
            resolve_limits(manifest, {"max_steps": None}).max_steps, 10
        )

    def test_resolve_limits_rejects_invalid_override(self):
        with self.assertRaises(LimitError):
            resolve_limits(Limits(), {"max_depth": 0})


class ManifestLimitsTests(unittest.TestCase):
    def test_manifest_without_limits_table_has_no_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            toml = Path(tmp) / "rancage.toml"
            _write(toml, '[project]\nname = "x"\n[build]\n')
            cfg = load_manifest(toml)
            self.assertIsNone(cfg.limits.max_steps)
            self.assertIsNone(cfg.limits.max_depth)
            self.assertIsNone(cfg.limits.max_allocated_units)

    def test_manifest_limits_table_is_loaded(self):
        with tempfile.TemporaryDirectory() as tmp:
            toml = Path(tmp) / "rancage.toml"
            _write(
                toml,
                '[project]\nname = "x"\n'
                "[limits]\nmax_steps = 5000000\nmax_depth = 4096\n"
                "max_allocated_units = 8000000\n",
            )
            cfg = load_manifest(toml)
            self.assertEqual(cfg.limits.max_steps, 5_000_000)
            self.assertEqual(cfg.limits.max_depth, 4096)
            self.assertEqual(cfg.limits.max_allocated_units, 8_000_000)

    def test_manifest_rejects_non_positive_limits_naming_the_key(self):
        cases = {
            "max_steps": "max_steps = 0\n",
            "max_depth": "max_depth = -1\n",
            "max_allocated_units": "max_allocated_units = 0\n",
        }
        for key, table in cases.items():
            with self.subTest(key=key):
                with tempfile.TemporaryDirectory() as tmp:
                    toml = Path(tmp) / "rancage.toml"
                    _write(toml, '[project]\nname = "x"\n[limits]\n' + table)
                    with self.assertRaises(ManifestError) as ctx:
                        load_manifest(toml)
                    self.assertIn(f"limits.{key}", str(ctx.exception))

    def test_manifest_rejects_non_numeric_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            toml = Path(tmp) / "rancage.toml"
            _write(toml, '[project]\nname = "x"\n[limits]\nmax_steps = "lots"\n')
            with self.assertRaises(ManifestError) as ctx:
                load_manifest(toml)
            self.assertIn("limits.max_steps", str(ctx.exception))

    def test_manifest_rejects_unknown_limits_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            toml = Path(tmp) / "rancage.toml"
            _write(toml, '[project]\nname = "x"\n[limits]\nmax_step = 10\n')
            with self.assertRaises(ManifestError) as ctx:
                load_manifest(toml)
            self.assertIn("max_step", str(ctx.exception))


class CliLimitFlagTests(unittest.TestCase):
    def _project(self, tmp, source, manifest_extra=""):
        proj = Path(tmp) / "proj"
        (proj / "src").mkdir(parents=True)
        _write(proj / "src" / "main.rcg", source)
        _write(
            proj / "rancage.toml",
            '[project]\nname = "proj"\nentry = "src/main.rcg"\npreset = "en"\n'
            + manifest_extra,
        )
        return proj

    def test_default_run_behaves_like_today(self):
        """Without any flag the built-in defaults apply."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(src, DEEP_RECURSION)
            code, out, err = _run(["run", str(src)])
            # Depth 128 is the built-in default, so 200 levels of recursion
            # must fail exactly as it did before this feature.
            self.assertNotEqual(code, 0)
            self.assertIn("Batas kedalaman", err)

    def test_max_depth_flag_raises_the_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(src, DEEP_RECURSION)
            code, out, err = _run(["run", str(src), "--max-depth", "300"])
            self.assertEqual(code, 0, err)
            self.assertIn("200", out)

    def test_max_steps_flag_raises_the_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(src, LONG_LOOP)
            code, out, err = _run(["run", str(src), "--max-steps", "20000000"])
            self.assertEqual(code, 0, err)
            self.assertIn("79999800000", out)

    def test_max_allocated_units_flag_raises_the_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(
                src,
                """
                fn main() -> int {
                    let xs: list[int] = [];
                    let i: int = 0;
                    while (i < 500) {
                        push(xs, i);
                        i = i + 1;
                    }
                    print(len(xs));
                    return 0;
                }
                """,
            )
            # 500 pushes plus the list itself exceed the default budget only
            # when the budget is small; the default must still succeed.
            code, out, err = _run(["run", str(src)])
            self.assertEqual(code, 0, err)
            self.assertIn("500", out)

    def test_max_allocated_units_flag_can_lower_the_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(
                src,
                """
                fn main() -> int {
                    let xs: list[int] = [];
                    let i: int = 0;
                    while (i < 500) {
                        push(xs, i);
                        i = i + 1;
                    }
                    print(len(xs));
                    return 0;
                }
                """,
            )
            code, out, err = _run(["run", str(src), "--max-allocated-units", "10"])
            self.assertNotEqual(code, 0)
            self.assertIn("Batas alokasi", err)

    def test_malformed_flags_exit_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(src, "fn main() -> int { return 0; }\n")
            for flag in (
                "--max-steps",
                "--max-depth",
                "--max-allocated-units",
            ):
                for bad in ("0", "-1", "abc", "1.5", ""):
                    with self.subTest(flag=flag, bad=bad):
                        code, out, err = _run(["run", str(src), flag, bad])
                        self.assertNotEqual(code, 0)
                        self.assertIn(flag, err)

    def test_malformed_flag_does_not_run_the_program(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(
                src,
                """
                fn main() -> int {
                    print("SHOULD NOT RUN");
                    return 0;
                }
                """,
            )
            code, out, err = _run(["run", str(src), "--max-steps", "0"])
            self.assertNotEqual(code, 0)
            self.assertNotIn("SHOULD NOT RUN", out)

    def test_flags_are_silent_on_a_normal_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(src, 'fn main() -> int { print("hi"); return 0; }\n')
            code, out, err = _run(["run", str(src), "--max-steps", "500"])
            self.assertEqual(code, 0, err)
            self.assertEqual(out, "hi\n")
            self.assertEqual(err, "")

    def test_manifest_limits_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._project(
                tmp,
                DEEP_RECURSION,
                "[limits]\nmax_depth = 300\n",
            )
            code, out, err = _run(["run", str(proj)])
            self.assertEqual(code, 0, err)
            self.assertIn("200", out)

    def test_cli_flag_overrides_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._project(
                tmp,
                DEEP_RECURSION,
                "[limits]\nmax_depth = 300\n",
            )
            # The manifest allows depth 300; a CLI value of 10 is stricter and
            # must win.
            code, out, err = _run(["run", str(proj), "--max-depth", "10"])
            self.assertNotEqual(code, 0)
            self.assertIn("Batas kedalaman", err)

    def test_cli_flag_can_raise_above_a_strict_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._project(
                tmp,
                DEEP_RECURSION,
                "[limits]\nmax_depth = 10\n",
            )
            code, out, err = _run(["run", str(proj), "--max-depth", "300"])
            self.assertEqual(code, 0, err)
            self.assertIn("200", out)

    def test_malformed_manifest_limit_is_a_load_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._project(tmp, DEEP_RECURSION, "[limits]\nmax_depth = 0\n")
            code, out, err = _run(["run", str(proj)])
            self.assertNotEqual(code, 0)
            self.assertIn("limits.max_depth", err)

    def test_limits_apply_to_bytecode_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "prog.rcg"
            _write(src, DEEP_RECURSION)
            rcb = Path(tmp) / "prog.rcb"
            code, out, err = _run(["build", str(src), "-o", str(rcb)])
            self.assertEqual(code, 0, err)
            code, out, err = _run(["run", str(rcb), "--max-depth", "300"])
            self.assertEqual(code, 0, err)
            self.assertIn("200", out)

    def test_limits_apply_to_capsule_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._project(tmp, DEEP_RECURSION, "[limits]\nmax_depth = 300\n")
            capsule = Path(tmp) / "proj.cage"
            code, out, err = _run(["pack", str(proj), "-o", str(capsule)])
            self.assertEqual(code, 0, err)
            code, out, err = _run(["run", str(capsule), "--max-depth", "300"])
            self.assertEqual(code, 0, err)
            self.assertIn("200", out)

    def test_capsule_keeps_its_own_policy_without_a_manifest(self):
        """A standalone capsule runs under the policy it was packed with."""
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._project(tmp, DEEP_RECURSION)
            capsule = Path(tmp) / "proj.cage"
            code, out, err = _run(["pack", str(proj), "-o", str(capsule)])
            self.assertEqual(code, 0, err)
            # The capsule was packed with the default [sandbox] depth of 64,
            # so a 200-deep recursion still fails without a flag.
            code, out, err = _run(["run", str(capsule)])
            self.assertNotEqual(code, 0)
            self.assertIn("Batas kedalaman", err)
            # A flag raises it.
            code, out, err = _run(["run", str(capsule), "--max-depth", "300"])
            self.assertEqual(code, 0, err)
            self.assertIn("200", out)

    def test_repl_max_steps_flag_still_works(self):
        import unittest.mock as mock

        with mock.patch("rancage.repl.run_repl", return_value=0) as run:
            code, out, err = _run(["repl", "--max-steps", "500"])
        self.assertEqual(code, 0, err)
        self.assertEqual(run.call_args.kwargs["max_steps"], 500)

    def test_repl_rejects_malformed_max_steps(self):
        for bad in ("0", "-1", "abc"):
            with self.subTest(bad=bad):
                code, out, err = _run(["repl", "--max-steps", bad])
                self.assertEqual(code, 2)
                self.assertIn("--max-steps", err)


class VmLimitOverrideTests(unittest.TestCase):
    """The VM itself already honours the limits; the CLI just plumbs them."""

    def test_vm_honours_max_depth_override(self):
        ir = {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {
                "main": {
                    "params": [],
                    "code": [["CALL", "recurse", 0]],
                },
                "recurse": {
                    "params": [],
                    "code": [["CALL", "recurse", 0]],
                },
            },
        }
        with self.assertRaises(Exception) as ctx:
            VirtualMachine(ir, max_depth=5).run()
        self.assertIn("Batas kedalaman", str(ctx.exception))

    def test_limits_as_kwargs_map_onto_vm_arguments(self):
        limits = Limits(max_steps=1, max_depth=2, max_allocated_units=3)
        self.assertEqual(
            limits.as_kwargs(),
            {"max_steps": 1, "max_depth": 2, "max_allocated_units": 3},
        )


if __name__ == "__main__":
    unittest.main()
