"""Golden tests for the CLI usage block, the REPL prompt, and IR validation.

Covers three fixes:
- `cage` with no arguments prints a readable usage block to stderr and exits
  2; `cage -h` / `cage --help` prints the same block to stdout and exits 0.
- The REPL primary prompt is U+276F, with an ASCII fallback on consoles that
  cannot encode it.
- The Python VM rejects out-of-range SETUP_TRY/BREAK/CONTINUE targets at
  validation time, matching the JS runtime.

These live in their own file so they cannot collide with edits to the
existing suite.
"""
import contextlib
import io
import unittest

from rancage import cli
from rancage import __version__
from rancage.repl import PROMPT_CONTINUE, PROMPT_FALLBACK, PROMPT_PRIMARY
from rancage.vm import RancageRuntimeError, VirtualMachine


def _run(args):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(args)
    return code, out.getvalue(), err.getvalue()


class UsageBlockTests(unittest.TestCase):
    def test_no_arguments_prints_the_block_to_stderr_and_exits_2(self):
        code, out, err = _run([])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("Pakai: cage <perintah> [opsi] [berkas]", err)
        self.assertIn("Perintah:", err)
        self.assertIn("Opsi:", err)
        self.assertIn("Contoh:", err)

    def test_usage_block_lists_every_command(self):
        _, _, err = _run([])
        for command in (
            "run",
            "check",
            "build",
            "pack",
            "init",
            "repl",
            "targets",
        ):
            self.assertIn(command, err)

    def test_usage_block_shows_the_real_version(self):
        _, _, err = _run([])
        self.assertIn(f"RANCAGE {__version__}", err)
        self.assertNotIn("RANCAGE 0.0.0", err)

    def test_help_flag_prints_the_block_to_stdout_and_exits_0(self):
        for flag in ("-h", "--help"):
            with self.subTest(flag=flag):
                code, out, err = _run([flag])
                self.assertEqual(code, 0)
                self.assertEqual(err, "")
                self.assertIn("Pakai: cage <perintah> [opsi] [berkas]", out)
                self.assertIn(f"RANCAGE {__version__}", out)

    def test_help_and_no_args_print_the_same_block(self):
        _, _, err = _run([])
        _, out, _ = _run(["--help"])
        self.assertEqual(out, err)

    def test_subcommand_help_still_shows_that_subcommand(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["run", "-h"])
        self.assertEqual(ctx.exception.code, 0)
        text = out.getvalue()
        self.assertIn("usage: cage run", text)
        self.assertIn("--max-steps", text)
        self.assertNotIn("Pakai: cage <perintah>", text)

    def test_unknown_command_exits_2(self):
        code, out, err = _run(["frobnicate"])
        self.assertEqual(code, 2)
        self.assertEqual(out, "")


class ReplPromptTests(unittest.TestCase):
    def test_primary_prompt_is_u276f(self):
        self.assertEqual(PROMPT_PRIMARY, "\u276f ")
        self.assertEqual(len(PROMPT_PRIMARY), 2)
        self.assertEqual(PROMPT_PRIMARY.encode("utf-8"), b"\xe2\x9d\xaf ")

    def test_continuation_prompt_is_unchanged(self):
        self.assertEqual(PROMPT_CONTINUE, "... ")

    def test_fallback_prompt_is_ascii(self):
        self.assertEqual(PROMPT_FALLBACK, "> ")
        PROMPT_FALLBACK.encode("ascii")

    def test_session_prompt_uses_the_new_primary(self):
        from rancage.repl import ReplSession

        out_lines = []
        session = ReplSession(out=out_lines.append, err=out_lines.append)
        self.assertEqual(session.prompt, PROMPT_PRIMARY)
        session.feed("let x: int = 1;")
        self.assertEqual(session.prompt, PROMPT_CONTINUE)


class _AsciiOnlyStream(io.StringIO):
    """A stream that refuses to encode the primary prompt."""

    def write(self, text):
        text.encode("ascii")
        return super().write(text)


class _RejectingStream:
    """A stream whose write() raises UnicodeEncodeError for the U+276F prompt."""

    def __init__(self):
        self.written = []

    def write(self, text):
        if "\u276f" in text:
            raise UnicodeEncodeError("ascii", text, 0, 1, "not encodable")
        self.written.append(text)
        return len(text)

    def flush(self):
        pass


class ReplPromptFallbackTests(unittest.TestCase):
    def test_console_that_cannot_encode_the_prompt_falls_back(self):
        from rancage.repl import run_repl

        stdout = _RejectingStream()
        stderr = io.StringIO()

        class _Stdin:
            def readline(self):
                return ""

        status = run_repl(stdin=_Stdin(), stdout=stdout, stderr=stderr)
        self.assertEqual(status, 0)
        self.assertIn(PROMPT_FALLBACK, stdout.written)
        self.assertFalse(any("\u276f" in chunk for chunk in stdout.written))

    def test_ascii_console_gets_the_primary_prompt(self):
        from rancage.repl import run_repl

        stdout = io.StringIO()
        stderr = io.StringIO()

        class _Stdin:
            def readline(self):
                return ""

        status = run_repl(stdin=_Stdin(), stdout=stdout, stderr=stderr)
        self.assertEqual(status, 0)
        self.assertIn(PROMPT_PRIMARY, stdout.getvalue())


class JumpTargetValidationTests(unittest.TestCase):
    """The Python VM must reject out-of-range jump targets like the JS VM does."""

    def _ir(self, code):
        return {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {"main": {"params": [], "code": code}},
        }

    def test_setup_try_past_end_is_rejected(self):
        ir = self._ir([["SETUP_TRY", 99], ["PUSH", 0], ["RETURN"]])
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Operand SETUP_TRY tidak valid", str(ctx.exception))

    def test_break_past_end_is_rejected(self):
        ir = self._ir([["BREAK", 99], ["PUSH", 0], ["RETURN"]])
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Operand BREAK tidak valid", str(ctx.exception))

    def test_continue_past_end_is_rejected(self):
        ir = self._ir([["CONTINUE", 99], ["PUSH", 0], ["RETURN"]])
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Operand CONTINUE tidak valid", str(ctx.exception))

    def test_bad_target_after_an_early_return_is_still_rejected(self):
        """The target is validated for the whole function, not only when run."""
        ir = self._ir(
            [
                ["PUSH", 0],
                ["RETURN"],
                ["SETUP_TRY", 99],
            ]
        )
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Operand SETUP_TRY tidak valid", str(ctx.exception))

    def test_in_range_targets_are_accepted(self):
        # SETUP_TRY 3 == len(code): a legal target at the end of the function.
        ir = self._ir([["PUSH", 0], ["RETURN"], ["SETUP_TRY", 3]])
        VirtualMachine(ir)  # must not raise

    def test_negative_target_is_rejected(self):
        ir = self._ir([["SETUP_TRY", -1], ["PUSH", 0], ["RETURN"]])
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Operand SETUP_TRY tidak valid", str(ctx.exception))

    def test_bool_target_is_rejected(self):
        ir = self._ir([["SETUP_TRY", True], ["PUSH", 0], ["RETURN"]])
        with self.assertRaises(RancageRuntimeError) as ctx:
            VirtualMachine(ir)
        self.assertIn("Operand SETUP_TRY tidak valid", str(ctx.exception))


class WasmMetadataValidationTests(unittest.TestCase):
    """The wasm backend must not guess a missing parameter or return type."""

    def _ir(self, fn_ir):
        return {
            "format": "RANCAGE-IR",
            "version": "0.2",
            "entry": "main",
            "functions": {"main": fn_ir},
        }

    def test_missing_param_types_is_refused(self):
        from rancage.wasm_backend import RancageWasmError, compile_ir_to_wasm

        ir = self._ir(
            {
                "params": ["x"],
                "return_type": "int",
                "code": [["PUSH", 0], ["RETURN"]],
            }
        )
        with self.assertRaises(RancageWasmError) as ctx:
            compile_ir_to_wasm(ir)
        self.assertIn("tipe parameter", str(ctx.exception))
        self.assertIn("main", str(ctx.exception))

    def test_missing_return_type_is_refused(self):
        from rancage.wasm_backend import RancageWasmError, compile_ir_to_wasm

        ir = self._ir(
            {
                "params": [],
                "param_types": [],
                "code": [["PUSH", 0], ["RETURN"]],
            }
        )
        with self.assertRaises(RancageWasmError) as ctx:
            compile_ir_to_wasm(ir)
        self.assertIn("tipe balik", str(ctx.exception))
        self.assertIn("main", str(ctx.exception))

    def test_param_types_length_mismatch_is_refused(self):
        from rancage.wasm_backend import RancageWasmError, compile_ir_to_wasm

        ir = self._ir(
            {
                "params": ["x", "y"],
                "param_types": ["int"],
                "return_type": "int",
                "code": [["PUSH", 0], ["RETURN"]],
            }
        )
        with self.assertRaises(RancageWasmError) as ctx:
            compile_ir_to_wasm(ir)
        self.assertIn("tipe parameter", str(ctx.exception))

    def test_malformed_param_type_is_refused(self):
        from rancage.wasm_backend import RancageWasmError, compile_ir_to_wasm

        ir = self._ir(
            {
                "params": ["x"],
                "param_types": [5],
                "return_type": "int",
                "code": [["PUSH", 0], ["RETURN"]],
            }
        )
        with self.assertRaises(RancageWasmError) as ctx:
            compile_ir_to_wasm(ir)
        self.assertIn("tipe parameter", str(ctx.exception))

    def test_complete_metadata_still_compiles(self):
        from rancage.wasm_backend import WASM_MAGIC, compile_ir_to_wasm

        ir = self._ir(
            {
                "params": ["x"],
                "param_types": ["int"],
                "return_type": "int",
                "code": [["LOAD", "x"], ["RETURN"]],
            }
        )
        wasm = compile_ir_to_wasm(ir)
        self.assertEqual(wasm[:4], WASM_MAGIC[:4])


if __name__ == "__main__":
    unittest.main()
