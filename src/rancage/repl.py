"""RANCAGE Terminal T1 — interactive full-program runner.

Each submission is an independent complete RANCAGE program compiled through the
existing pipeline (parse -> type-check -> compile -> reference VM). A fresh
``VirtualMachine`` instance is created for every submission, so no variable,
VM state, or command history survives between submissions.

In-memory only: no history persistence, no filesystem, network, process or
import access. The REPL is not a hardened OS-level sandbox; execution bounds
come from the RANCAGE reference VM (step, depth, allocation limits).
"""
from __future__ import annotations

import sys
from typing import Callable, Protocol, TextIO, runtime_checkable

from .compiler import RancageCompilerError, compile_program
from .lexer import RancageSyntaxError
from .parser import parse_source
from .terminal import colorize
from .typesys import RancageTypeError, check_types
from .vm import RancageRuntimeError, VirtualMachine

# REPL input limit (UTF-8 bytes per submission). This is a REPL buffer limit,
# not a change to RANCAGE language string semantics.
MAX_BUFFER_BYTES = 1_000_000

# Default VM step budget; mirrors vm.MAX_STEPS without mutating vm.py.
DEFAULT_MAX_STEPS = 1_000_000

COMMAND_HELP = "/help"
COMMAND_LANG = "/lang"
COMMAND_SUBMIT = "/submit"
COMMAND_CANCEL = "/cancel"
COMMAND_EXIT = "/exit"

# Commands are recognised only when the whole input line equals one of these.
COMMANDS = frozenset((COMMAND_HELP, COMMAND_SUBMIT, COMMAND_CANCEL, COMMAND_EXIT))

# /lang is the one command that takes an argument, so it is recognised by its
# leading word instead of whole-line equality. Values are the languages the
# lexer and parser already accept; the REPL only forwards them unchanged.
LANG_NAMES = {"en": "English (en)", "su": "Sundanese (su)"}
LANG_CONFIRM_PREFIX = "Bahasa: "
LANG_ACTIVE_PREFIX = "Bahasa aktif: "
LANG_USAGE_MESSAGE = "Penggunaan: /lang en | /lang su"
LANG_PENDING_MESSAGE = (
    "Buffer masih berisi program. Gunakan /cancel untuk mengosongkan buffer "
    "sebelum mengganti bahasa."
)

# Bare command words (without the '/' prefix). Recognised only when the buffer
# is empty, so program lines that happen to read "help" mid-buffer are never
# intercepted and language semantics stay unchanged.
SLASHLESS_COMMANDS = frozenset(("help", "submit", "cancel", "exit"))
SLASHLESS_HINT = (
    "Perintah terminal selalu diawali '/' - mungkin maksudmu /{cmd}? "
    "Baris tanpa '/' dimasukkan ke buffer program."
)

BANNER = (
    "RANCAGE Terminal",
    "Interactive Full-Program Runner",
    "Python Reference VM",
    "Not a hardened OS sandbox.",
    "",
    "Perintah terminal selalu diawali '/'; baris tanpa '/' masuk ke buffer program.",
    "Perintah: /help  /lang  /submit  /cancel  /exit",
    "Prompt '>>> ' mulai program baru; prompt '... ' melanjutkan buffer yang tertunda.",
    "Ketik /help untuk daftar perintah.",
)

PROMPT_PRIMARY = ">>> "
PROMPT_CONTINUE = "... "

# Fallback prompt for consoles that cannot encode the primary prompt. The
# session keeps using it instead of crashing the REPL.
PROMPT_FALLBACK = "> "

EXIT_MESSAGE = "Sesi berakhir."
CANCEL_MESSAGE = "Buffer dikosongkan."
EMPTY_SUBMIT_MESSAGE = "Buffer kosong; tidak ada program untuk dijalankan."
EXIT_BLOCKED_MESSAGE = "Buffer masih berisi program. Gunakan /cancel lalu /exit."
INTERRUPT_MESSAGE = "Dibatalkan; buffer dikosongkan."
EOF_PENDING_MESSAGE = "EOF: buffer tidak kosong; buffer dibuang tanpa dijalankan."
EOF_MESSAGE = "EOF: sesi berakhir."

HELP_LINES = (
    "Perintah terminal (harus tepat satu baris penuh, diawali '/'):",
    "  /help    tampilkan bantuan ini",
    "  /lang    tampilkan bahasa aktif; /lang en atau /lang su untuk ganti",
    "  /submit  kompilasi dan jalankan buffer sebagai satu program",
    "  /cancel  kosongkan buffer tanpa menjalankan",
    "  /exit    keluar (hanya bila buffer kosong)",
    "Baris tanpa '/' ditambahkan ke buffer program RANCAGE.",
    "Prompt '>>> ' menunggu program baru; prompt '... ' buffer sedang berisi.",
    f"Batas buffer: {MAX_BUFFER_BYTES} byte UTF-8 per pengiriman.",
)

# Exit status used when the session is ended by repeated Ctrl+C.
EXIT_INTERRUPTED = 130

CTRL_C_AGAIN_MESSAGE = "Ctrl+C lagi untuk keluar; buffer sudah dikosongkan."
INTERRUPT_EXIT_MESSAGE = "Dibatalkan. Sesi berakhir."


@runtime_checkable
class LineReader(Protocol):
    """Minimal text stream contract required by :func:`run_repl`.

    Only ``readline()`` is used. ``readline()`` returning ``""`` means EOF;
    raising ``KeyboardInterrupt`` signals Ctrl+C. ``io.StringIO`` satisfies this
    protocol, so tests can inject in-memory streams.
    """

    def readline(self) -> str:  # pragma: no cover - protocol declaration
        ...


def _utf8_len(text: str) -> int | None:
    """Return UTF-8 byte length, or None when the text is not encodable."""
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError:
        return None


def _is_lang_command(text: str) -> bool:
    """True when the line's first word is exactly ``/lang``.

    Indented or trailing-space input still counts; a longer word such as
    ``/langx`` does not and stays program text.
    """
    if not text.startswith(COMMAND_LANG):
        return False
    words = text.split()
    return bool(words) and words[0] == COMMAND_LANG


def execute_source(
    source: str,
    output: Callable[[str], None] = print,
    max_steps: int = DEFAULT_MAX_STEPS,
    lang: str = "en",
) -> int:
    """Compile and run one complete program on a fresh virtual machine."""
    program = parse_source(source, lang=lang)
    check_types(program)
    ir = compile_program(program)
    vm = VirtualMachine(ir, output=output, max_steps=max_steps)
    return vm.run()


class ReplSession:
    """Stateful source buffer plus command handling.

    The session owns no host capabilities: output and diagnostics are injected
    callables, and execution is delegated to :func:`execute_source`.
    """

    def __init__(
        self,
        out: Callable[[str], None] = print,
        err: Callable[[str], None] | None = None,
        max_steps: int = DEFAULT_MAX_STEPS,
        lang: str = "en",
        style: Callable[[str, str], str] | None = None,
    ):
        self._out = out
        self._err = out if err is None else err
        self.max_steps = max_steps
        self._lang = lang
        # style(text, role) -> text. Default is identity, so injected test
        # streams never receive ANSI codes regardless of the real console.
        self._style = style if style is not None else (lambda text, role: text)
        self._lines: list[str] = []
        self._byte_count = 0
        self.active = True

    # -- observable buffer state ------------------------------------------
    @property
    def buffer(self) -> str:
        """Accumulated source, lines joined by ``\\n`` (no trailing newline)."""
        return "\n".join(self._lines)

    @property
    def buffer_bytes(self) -> int:
        return self._byte_count

    @property
    def has_pending(self) -> bool:
        # Owner decision A-02: any non-zero byte count is pending, including
        # whitespace-only input. Zero bytes short-circuits the pipeline.
        return self._byte_count > 0

    @property
    def prompt(self) -> str:
        return PROMPT_CONTINUE if self._lines else PROMPT_PRIMARY

    # -- command dispatch --------------------------------------------------
    def feed(self, line: str) -> bool:
        """Handle one input line. Return True while the session continues."""
        text = line.rstrip("\r\n")
        if _is_lang_command(text):
            self._lang_command(text)
            return True
        if text not in COMMANDS:
            bare = text.strip().lower()
            if not self._lines and bare in SLASHLESS_COMMANDS:
                # Common mistake: typing the command without '/'. Hint only;
                # the buffer stays empty and language semantics are untouched.
                self._out(self._style(SLASHLESS_HINT.format(cmd=bare), "warning"))
                return True
            self._append(text)
            return True
        if text == COMMAND_HELP:
            first = True
            for help_line in HELP_LINES:
                self._out(self._style(help_line, "info") if first else help_line)
                first = False
            return True
        if text == COMMAND_SUBMIT:
            self._submit()
            return True
        if text == COMMAND_CANCEL:
            self._cancel()
            return True
        self._exit()
        return self.active

    def discard(self) -> None:
        """Drop pending input without executing it or emitting a hint."""
        self._lines = []
        self._byte_count = 0

    def interrupt(self) -> None:
        """Discard pending input after Ctrl+C; buffer is never executed."""
        self.discard()
        self._err(self._style(INTERRUPT_MESSAGE, "warning"))

    # -- buffer -----------------------------------------------------------
    def _append(self, text: str) -> None:
        line_bytes = _utf8_len(text)
        if line_bytes is None:
            self._err(
                self._style(
                    "Error: baris masukan bukan teks UTF-8 valid; baris ditolak.",
                    "error",
                )
            )
            return
        # Existing content is preserved when a new line is rejected.
        separator = 1 if self._lines else 0
        candidate = self._byte_count + separator + line_bytes
        if candidate > MAX_BUFFER_BYTES:
            self._err(
                self._style(
                    f"Error: batas buffer {MAX_BUFFER_BYTES} byte terlampaui; baris ditolak. "
                    "Gunakan /cancel untuk mengosongkan buffer.",
                    "error",
                )
            )
            return
        self._lines.append(text)
        self._byte_count = candidate

    def _cancel(self) -> None:
        self.discard()
        self._out(self._style(CANCEL_MESSAGE, "info"))

    def _lang_command(self, text: str) -> None:
        """Show or change the runtime language; never touches the buffer."""
        if self.has_pending:
            self._out(self._style(LANG_PENDING_MESSAGE, "warning"))
            return
        words = text.split()
        if len(words) == 1:
            self._out(self._style(LANG_ACTIVE_PREFIX + LANG_NAMES[self._lang], "info"))
            return
        code = words[1].lower()
        if len(words) != 2 or code not in LANG_NAMES:
            self._err(self._style(LANG_USAGE_MESSAGE, "error"))
            return
        self._lang = code
        self._out(self._style(LANG_CONFIRM_PREFIX + LANG_NAMES[code], "info"))

    def _exit(self) -> None:
        if self.has_pending:
            # Warning only: buffer is neither executed nor discarded.
            self._out(self._style(EXIT_BLOCKED_MESSAGE, "warning"))
            return
        self.discard()
        self.active = False
        self._out(self._style(EXIT_MESSAGE, "success"))

    # -- execution --------------------------------------------------------
    def _submit(self) -> None:
        if not self.has_pending:
            self._out(self._style(EMPTY_SUBMIT_MESSAGE, "info"))
            return
        source = self.buffer
        try:
            status = execute_source(source, output=self._out, max_steps=self.max_steps, lang=self._lang)
        except RancageSyntaxError as exc:
            self._err(
                self._style(
                    f"SyntaxError: line {exc.line}, column {exc.column}: {exc.message}",
                    "error",
                )
            )
        except RancageTypeError as exc:
            self._err(
                self._style(
                    f"TypeError: line {exc.span.line}, column {exc.span.column}: {exc.message}",
                    "error",
                )
            )
        except RancageCompilerError as exc:
            # The exception's original text already embeds "(baris N, kolom M)"
            # when a span exists, so the location must not be prefixed again.
            self._err(self._style(f"CompilerError: {exc}", "error"))
        except RancageRuntimeError as exc:
            self._err(self._style(f"RuntimeError: {exc}", "error"))
        else:
            self._out(self._style(f"Program selesai dengan kode {status}.", "success"))
        # Every submission is independent: the buffer is always cleared once
        # the attempt finishes, regardless of the outcome.
        self.discard()


def _write_prompt(stream: TextIO, text: str) -> str:
    """Write a prompt to the stream, falling back when it cannot be encoded.

    A legacy console that cannot encode the primary prompt would otherwise
    raise ``UnicodeEncodeError`` and kill the session. In that case the
    ASCII fallback prompt is used instead.
    """
    try:
        stream.write(text)
        stream.flush()
    except UnicodeEncodeError:
        stream.write(PROMPT_FALLBACK)
        stream.flush()
        return PROMPT_FALLBACK
    return text


def run_repl(
    stdin: LineReader | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
    max_steps: int = DEFAULT_MAX_STEPS,
    lang: str = "en",
) -> int:
    """Run an interactive RANCAGE session against the given streams."""
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr

    def out(text: str) -> None:
        print(text, file=stdout)

    def err(text: str) -> None:
        print(text, file=stderr)

    # Style binds to the real output stream, so ANSI appears only when the
    # actual console is a TTY with color support (see terminal.py).
    def style(text: str, role: str) -> str:
        return colorize(text, role, stdout)

    banner = list(BANNER)
    if banner:
        out(style(banner[0], "primary"))
        for banner_line in banner[1:]:
            out(banner_line)

    session = ReplSession(out=out, err=err, max_steps=max_steps, lang=lang, style=style)
    consecutive_interrupts = 0
    while session.active:
        role = "secondary" if session.prompt == PROMPT_CONTINUE else "primary"
        _write_prompt(stdout, style(session.prompt, role))
        try:
            line = stdin.readline()
        except KeyboardInterrupt:
            # Ctrl+C never executes pending input; the session stays usable.
            consecutive_interrupts += 1
            session.interrupt()
            if consecutive_interrupts >= 2:
                err(style(INTERRUPT_EXIT_MESSAGE, "error"))
                return EXIT_INTERRUPTED
            err(style(CTRL_C_AGAIN_MESSAGE, "warning"))
            continue
        consecutive_interrupts = 0
        if line == "":
            if session.has_pending:
                err(style(EOF_PENDING_MESSAGE, "warning"))
            else:
                out(style(EOF_MESSAGE, "success"))
            session.discard()
            return 0
        if not session.feed(line):
            return 0
    return 0
