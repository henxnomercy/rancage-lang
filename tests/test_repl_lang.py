"""REPL /lang command tests — runtime language switch (en/su).

Only the REPL command surface is exercised here; lexer, parser, compiler, VM and
language semantics are untouched by /lang, so no fixture outside repl.py is
needed.
"""
import unittest

from rancage.repl import (
    BANNER,
    HELP_LINES,
    LANG_ACTIVE_PREFIX,
    LANG_CONFIRM_PREFIX,
    LANG_PENDING_MESSAGE,
    LANG_USAGE_MESSAGE,
    ReplSession,
    _is_lang_command,
)

HELLO_EN = 'fn main() -> int { print("hello"); return 0; }'
HELLO_SU = 'pungsi main() -> int { citak("halo"); balik 0; }'


class _Harness:
    def __init__(self, **kwargs):
        self.out_lines = []
        self.err_lines = []
        self.session = ReplSession(
            out=self.out_lines.append, err=self.err_lines.append, **kwargs
        )

    def feed(self, *lines):
        return [self.session.feed(line) for line in lines]

    @property
    def out_text(self):
        return "\n".join(self.out_lines)

    @property
    def err_text(self):
        return "\n".join(self.err_lines)


class LangRecognitionTests(unittest.TestCase):
    def test_only_the_exact_leading_word_is_a_command(self):
        self.assertTrue(_is_lang_command("/lang"))
        self.assertTrue(_is_lang_command("/lang su"))
        self.assertTrue(_is_lang_command("  /lang en".lstrip()))
        self.assertFalse(_is_lang_command("/langx"))
        self.assertFalse(_is_lang_command("lang su"))
        self.assertFalse(_is_lang_command("print(/lang)"))


class LangCommandTests(unittest.TestCase):
    def test_default_language_is_english(self):
        h = _Harness()
        h.feed("/lang")
        self.assertEqual(h.out_text, LANG_ACTIVE_PREFIX + "English (en)")

    def test_lang_su_switches_and_sundanese_program_runs(self):
        h = _Harness()
        h.feed("/lang su")
        self.assertEqual(h.out_text, LANG_CONFIRM_PREFIX + "Sundanese (su)")
        h.feed(HELLO_SU)
        h.feed("/submit")
        self.assertIn("halo", h.out_text)
        self.assertEqual(h.err_text, "")

    def test_lang_en_switches_back(self):
        h = _Harness()
        h.feed("/lang su")
        h.feed("/lang en")
        self.assertIn(LANG_CONFIRM_PREFIX + "English (en)", h.out_text)
        h.feed(HELLO_EN)
        h.feed("/submit")
        self.assertIn("hello", h.out_text)
        self.assertEqual(h.err_text, "")

    def test_bare_lang_reports_active_language_without_changing_it(self):
        h = _Harness()
        h.feed("/lang su")
        h.out_lines.clear()
        h.feed("/lang")
        self.assertEqual(h.out_text, LANG_ACTIVE_PREFIX + "Sundanese (su)")
        h.feed(HELLO_SU)
        h.feed("/submit")
        self.assertIn("halo", h.out_text)

    def test_unknown_language_is_a_usage_error_and_keeps_the_language(self):
        h = _Harness()
        h.feed("/lang de")
        self.assertEqual(h.err_text, LANG_USAGE_MESSAGE)
        self.assertEqual(h.out_text, "")
        h.feed("/lang")
        self.assertEqual(h.out_text, LANG_ACTIVE_PREFIX + "English (en)")

    def test_extra_argument_is_a_usage_error(self):
        h = _Harness()
        h.feed("/lang su en")
        self.assertEqual(h.err_text, LANG_USAGE_MESSAGE)

    def test_language_code_is_case_insensitive(self):
        h = _Harness()
        h.feed("/lang SU")
        self.assertEqual(h.out_text, LANG_CONFIRM_PREFIX + "Sundanese (su)")

    def test_lang_with_pending_buffer_is_refused_and_buffer_survives(self):
        h = _Harness()
        h.feed(HELLO_EN)
        self.assertTrue(h.session.has_pending)
        h.feed("/lang su")
        self.assertEqual(h.out_text, LANG_PENDING_MESSAGE)
        self.assertEqual(h.err_text, "")
        self.assertTrue(h.session.has_pending)
        h.feed("/cancel")
        h.feed("/lang")
        self.assertEqual(h.out_text.split("\n")[-1], LANG_ACTIVE_PREFIX + "English (en)")

    def test_pending_buffer_does_not_swallow_program_text(self):
        h = _Harness()
        h.feed("/langx")
        self.assertTrue(h.session.has_pending)
        self.assertEqual(h.session.buffer, "/langx")

    def test_sundanese_program_is_rejected_before_any_switch(self):
        h = _Harness()
        h.feed(HELLO_SU)
        h.feed("/submit")
        self.assertNotEqual(h.err_text, "")
        self.assertNotIn("Program selesai", h.out_text)
        h.feed("/lang su")
        h.feed(HELLO_SU)
        h.feed("/submit")
        self.assertIn("halo", h.out_text)
        self.assertIn("Program selesai", h.out_text)


class LangHelpAndBannerTests(unittest.TestCase):
    def test_help_lists_lang(self):
        self.assertTrue(
            any(line.strip().startswith("/lang") for line in HELP_LINES),
            HELP_LINES,
        )

    def test_banner_lists_lang(self):
        self.assertTrue(any("/lang" in line for line in BANNER), BANNER)


if __name__ == "__main__":
    unittest.main()
