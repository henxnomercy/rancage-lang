"""Terminal UX tests — palette, color gating, command discovery, REPL startup.

Covers the three authorized targets:
- A: terminal color palette derived from the brand palette
- B: command clarity (':' rule, bare-command hint, banner)
- C: `cage` with no arguments opens the REPL in an interactive console
"""
from __future__ import annotations

import io
import os
import sys
import unittest
from unittest import mock

from rancage import terminal
from rancage.repl import (
    BANNER,
    SLASHLESS_HINT,
    HELP_LINES,
    PROMPT_CONTINUE,
    PROMPT_PRIMARY,
    ReplSession,
)

class BrandPaletteTests(unittest.TestCase):
    """Palette values must match BRAND-GUIDELINES.md exactly."""

    def test_brand_rgb_matches_guidelines(self):
        self.assertEqual(terminal.BRAND_RGB["gold"], (218, 167, 42))      # #DAA72A
        self.assertEqual(terminal.BRAND_RGB["emerald"], (8, 138, 94))     # #088A5E
        self.assertEqual(terminal.BRAND_RGB["deep_green"], (4, 104, 68))  # #046844
        self.assertEqual(terminal.BRAND_RGB["mint"], (64, 184, 123))      # #40B87B

    def test_roles_use_brand_colors(self):
        self.assertEqual(terminal.ROLE_STYLE["primary"][0], terminal.BRAND_RGB["gold"])
        self.assertEqual(terminal.ROLE_STYLE["secondary"][0], terminal.BRAND_RGB["mint"])
        self.assertEqual(terminal.ROLE_STYLE["info"][0], terminal.BRAND_RGB["emerald"])
        self.assertEqual(terminal.ROLE_STYLE["success"][0], terminal.BRAND_RGB["emerald"])
        self.assertEqual(terminal.ROLE_STYLE["warning"][0], terminal.BRAND_RGB["gold"])

    def test_error_is_functional_not_brand(self):
        # The brand palette has no red; error is a documented functional color.
        self.assertNotIn(terminal.ROLE_STYLE["error"][0], terminal.BRAND_RGB.values())


class _TtyStream(io.StringIO):
    """A StringIO that pretends to be a TTY."""

    def isatty(self):
        return True


class ColorGatingTests(unittest.TestCase):
    def test_non_tty_stream_gets_plain_text(self):
        out = io.StringIO()
        self.assertEqual(terminal.colorize("hello", "error", out), "hello")

    def test_no_color_env_disables_color(self):
        stream = _TtyStream()
        with mock.patch.dict(os.environ, {"NO_COLOR": "1"}):
            self.assertEqual(terminal.colorize("hello", "primary", stream), "hello")

    def test_tty_stream_gets_truecolor_ansi(self):
        stream = _TtyStream()
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(terminal, "_enable_windows_vt", return_value=True):
                painted = terminal.colorize("hi", "primary", stream)
        self.assertTrue(painted.startswith("\033[38;2;218;167;42m"), painted)
        self.assertTrue(painted.endswith("\033[0m"), painted)
        self.assertIn("hi", painted)

    def test_unknown_role_returns_plain(self):
        stream = _TtyStream()
        with mock.patch.object(terminal, "_enable_windows_vt", return_value=True):
            self.assertEqual(terminal.colorize("x", "nope", stream), "x")

    def test_empty_text_returns_plain(self):
        self.assertEqual(terminal.colorize("", "error", io.StringIO()), "")


class CommandDiscoveryTests(unittest.TestCase):
    """Target B: banner and help must teach the '/' rule."""

    def test_banner_states_slash_rule(self):
        text = "\n".join(BANNER)
        self.assertIn("diawali '/'", text)
        self.assertIn("/help", text)
        self.assertIn("/submit", text)
        self.assertIn("/cancel", text)
        self.assertIn("/exit", text)
        self.assertIn("buffer program", text)

    def test_banner_explains_both_prompts(self):
        text = "\n".join(BANNER)
        self.assertIn(PROMPT_PRIMARY.strip(), text)
        self.assertIn(PROMPT_CONTINUE.strip(), text)

    def test_help_lines_state_slash_rule(self):
        text = "\n".join(HELP_LINES)
        self.assertIn("diawali '/'", text)
        self.assertIn("Baris tanpa '/'", text)

    def test_bare_help_gets_hint_and_is_not_buffered(self):
        lines = []
        session = ReplSession(out=lines.append, err=lines.append)
        self.assertTrue(session.feed("help"))
        self.assertEqual(session.buffer, "")
        self.assertTrue(session.active)
        joined = "\n".join(lines)
        self.assertIn("/help", joined)
        self.assertIn("buffer program", joined)

    def test_bare_submit_cancel_exit_get_hints(self):
        for word, canonical in (
            ("submit", "/submit"),
            ("cancel", "/cancel"),
            ("exit", "/exit"),
            ("HELP", "/help"),
        ):
            lines = []
            session = ReplSession(out=lines.append, err=lines.append)
            session.feed(word)
            joined = "\n".join(lines)
            self.assertIn(canonical, joined, word)
            self.assertEqual(session.buffer, "", word)

    def test_bare_command_midbuffer_is_not_intercepted(self):
        lines = []
        session = ReplSession(out=lines.append, err=lines.append)
        session.feed("module main;")
        session.feed("help")
        self.assertIn("help", session.buffer)
        self.assertEqual(session.buffer, "module main;\nhelp")

    def test_hint_message_lists_slash_reason(self):
        self.assertIn("/", SLASHLESS_HINT)


class NoArgsStartupTests(unittest.TestCase):
    """Target C: `cage` with no arguments opens the REPL only in a TTY."""

    def _import_cli(self):
        from rancage import cli

        return cli

    def test_no_args_non_tty_prints_usage_exit_2(self):
        cli = self._import_cli()
        err = io.StringIO()
        with mock.patch.object(sys, "stdout", io.StringIO()), \
             mock.patch.object(sys, "stderr", err):
            code = cli.main([])
        self.assertEqual(code, 2)
        self.assertIn("cage", err.getvalue())

    def test_no_args_tty_opens_repl(self):
        cli = self._import_cli()
        stdout = _TtyStream()
        stderr = _TtyStream()
        with mock.patch.object(sys, "stdout", stdout), \
             mock.patch.object(sys, "stderr", stderr), \
             mock.patch("rancage.repl.run_repl", return_value=0) as repl_mock:
            code = cli.main([])
        self.assertEqual(code, 0)
        repl_mock.assert_called_once()

    def test_help_version_subcommands_unchanged(self):
        cli = self._import_cli()
        out = io.StringIO()
        with mock.patch.object(sys, "stdout", out):
            self.assertEqual(cli.main(["--version"]), 0)
        self.assertIn("RANCAGE", out.getvalue())
        out2 = io.StringIO()
        with mock.patch.object(sys, "stdout", out2):
            self.assertEqual(cli.main(["--help"]), 0)
        self.assertIn("repl", out2.getvalue())
        out3 = io.StringIO()
        with mock.patch.object(sys, "stdout", out3):
            self.assertEqual(cli.main(["targets"]), 0)
        self.assertIn("RANCAGE", out3.getvalue())

    def test_unknown_command_still_exit_2(self):
        cli = self._import_cli()
        with mock.patch.object(sys, "stdout", io.StringIO()), \
             mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(cli.main(["frobnicate"]), 2)


class ReplColorWiringTests(unittest.TestCase):
    """Session default style is identity: injected streams never get ANSI."""

    def test_default_session_emits_no_ansi(self):
        lines = []
        session = ReplSession(out=lines.append, err=lines.append)
        session.feed("/help")
        session.feed("/cancel")
        session.feed("exit")
        joined = "\n".join(lines)
        self.assertNotIn("\033[", joined)

    def test_custom_style_is_applied(self):
        lines = []
        session = ReplSession(
            out=lines.append,
            err=lines.append,
            style=lambda text, role: f"[{role}]{text}",
        )
        session.feed("/cancel")
        self.assertIn("[info]", "\n".join(lines))
        session.feed("/exit")
        self.assertIn("[success]", "\n".join(lines))


if __name__ == "__main__":
    unittest.main()
