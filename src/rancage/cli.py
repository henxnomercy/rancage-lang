from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__
from .capsule import CapsuleError, is_binary_capsule, pack_capsule, run_capsule
from .compiler import compile_program
from .dump import dump_ast, dump_ir
from .lexer import RancageSyntaxError, SUPPORTED_LANGS
from .limits import (
    DEFAULT_MAX_ALLOCATED_UNITS,
    DEFAULT_MAX_DEPTH,
    DEFAULT_MAX_STEPS,
    LimitError,
    Limits,
    parse_limit_text,
    resolve_limits,
)
from .manifest import (
    ManifestConfig,
    ManifestError,
    discover_manifest,
    load_manifest,
    render_default_manifest,
)
from .parser import parse_source
from .resolver import RancageImportError, resolve_imports
from .targets import TARGETS
from .terminal import colorize
from .typesys import RancageTypeError, check_types
from .rcb import RCBError, write_rcb
from .vm import (
    RancageRuntimeError,
    VirtualMachine,
)
from .wasm_backend import RancageWasmError, compile_ir_to_wasm

WASM_RUNNER = Path(__file__).resolve().parents[2] / "tools" / "node-wasm" / "runner.mjs"
GOVM = Path(__file__).resolve().parents[2] / "tools" / "go-vm" / "govm.exe"

# The subcommands the CLI accepts. Used to tell "unknown command" apart from
# "no command", so the usage block can be printed instead of an argparse error.
_COMMANDS = frozenset(
    ("run", "check", "build", "pack", "init", "repl", "targets", "dump-ast", "dump-ir")
)


def _normalize_preset(preset: str) -> str:
    return "su" if preset == "sunda" else preset


@dataclass(frozen=True)
class ResolvedTarget:
    manifest_path: Path
    project_root: Path
    entry: Path
    lang: str
    limits: Limits
    out_dir: Path
    build_target: str
    has_manifest: bool = True
    has_manifest_limits: bool = False  # NEW: whether manifest has explicit [limits]


def _manifest_limits(manifest: ManifestConfig, base: Limits) -> Limits:
    """Overlay the optional manifest ``[limits]`` table on ``base``.

    ``base`` carries the limits that already applied to this target, so the
    existing ``[sandbox]`` behaviour is preserved. A key present in
    ``[limits]`` wins over ``[sandbox]``; a key absent from both keeps the
    base value.
    """
    values = {
        "max_steps": base.max_steps,
        "max_depth": base.max_depth,
        "max_allocated_units": base.max_allocated_units,
    }
    for name in ("max_steps", "max_depth", "max_allocated_units"):
        override = getattr(manifest.limits, name)
        if override is not None:
            values[name] = override
    return Limits(**values)


def resolve_target(target: Path, lang: str | None) -> ResolvedTarget:
    """Resolve a check/run/build target to a project manifest + entry source.

    Accepts a directory, a rancage.toml file, or a direct source/bytecode file.
    """
    if target.is_dir() or (target.is_file() and target.name == "rancage.toml"):
        manifest_path = target if target.is_file() else target / "rancage.toml"
        if not manifest_path.is_file():
            print(f"Error: rancage.toml tidak ditemukan di {target}", file=sys.stderr)
            sys.exit(1)
        manifest = load_manifest(manifest_path)
        project_root = manifest_path.parent
        entry = project_root / manifest.project.entry
        resolved_lang = _normalize_preset(manifest.project.preset)
        if lang is not None:
            resolved_lang = _normalize_preset(lang)
        out_dir = project_root / manifest.build.out_dir
        sandbox = manifest.sandbox
        base = Limits(
            max_steps=sandbox.max_steps,
            max_depth=sandbox.max_depth,
            max_allocated_units=sandbox.max_allocated_units,
        )
        # Check if manifest has explicit [limits]
        has_manifest_limits = (
            manifest.limits.max_steps is not None or
            manifest.limits.max_depth is not None or
            manifest.limits.max_allocated_units is not None
        )
        return ResolvedTarget(
            manifest_path=manifest_path,
            project_root=project_root,
            entry=entry,
            lang=resolved_lang,
            limits=_manifest_limits(manifest, base),
            out_dir=out_dir,
            build_target=manifest.build.target,
            has_manifest=True,
            has_manifest_limits=has_manifest_limits,
        )

    # Direct file (.rcg / .rcb / .cage / text .cage)
    manifest_path = discover_manifest(target)
    if manifest_path is not None:
        manifest = load_manifest(manifest_path)
        resolved_lang = _normalize_preset(manifest.project.preset)
        if lang is not None:
            resolved_lang = _normalize_preset(lang)
        sandbox = manifest.sandbox
        base = Limits(
            max_steps=sandbox.max_steps,
            max_depth=sandbox.max_depth,
            max_allocated_units=sandbox.max_allocated_units,
        )
        # Check if manifest has explicit [limits]
        has_manifest_limits = (
            manifest.limits.max_steps is not None or
            manifest.limits.max_depth is not None or
            manifest.limits.max_allocated_units is not None
        )
        return ResolvedTarget(
            manifest_path=manifest_path,
            project_root=manifest_path.parent,
            entry=target,
            lang=resolved_lang,
            limits=_manifest_limits(manifest, base),
            out_dir=manifest_path.parent / manifest.build.out_dir,
            build_target=manifest.build.target,
            has_manifest=True,
            has_manifest_limits=has_manifest_limits,
        )

    # No manifest: standalone file
    resolved_lang = _normalize_preset(lang) if lang is not None else "en"
    return ResolvedTarget(
        manifest_path=target,
        project_root=target.parent,
        entry=target,
        lang=resolved_lang,
        limits=Limits(
            max_steps=DEFAULT_MAX_STEPS,
            max_depth=DEFAULT_MAX_DEPTH,
            max_allocated_units=DEFAULT_MAX_ALLOCATED_UNITS,
        ),
        out_dir=target.parent,
        build_target="rcb",
        has_manifest=False,
        has_manifest_limits=False,
    )


def load_program(path: Path, lang: str = "en"):
    """Read, parse, resolve and type-check a source file."""
    try:
        source = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise OSError(f"Tidak bisa membaca {path}: {exc}") from exc
    program = parse_source(source, lang=lang)
    program = resolve_imports(program, path.resolve(), lang=lang)
    check_types(program)
    return program


def compile_source(path: Path, lang: str = "en") -> dict[str, Any]:
    return compile_program(load_program(path, lang=lang))


def _run_wasm(wasm_path: Path) -> int:
    """Run a .wasm module via the Node runner. Returns the VM exit code."""
    try:
        proc = subprocess.run(
            ["node", str(WASM_RUNNER), str(wasm_path)],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        print(f"Error: tidak bisa menjalankan node runner: {exc}", file=sys.stderr)
        return 1

    if proc.returncode != 0:
        print(f"Error: node runner gagal (exit {proc.returncode})", file=sys.stderr)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        return 1

    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        print(f"Error: output runner tidak valid JSON: {exc}", file=sys.stderr)
        return 1

    sys.stdout.write(result.get("stdout", ""))
    if result.get("stdout", ""):
        sys.stdout.write("\n")

    if result.get("status") != "pass" or result.get("errorCategory") != "OK":
        msg = result.get("errorMessage") or result.get("errorCategory") or "error"
        print(f"Error: {msg}", file=sys.stderr)
        return 1

    return int(result.get("exitCode", 0))


def _run_native(ir: dict[str, Any], limits: Limits) -> int:
    """Run RANCAGE-IR via the bundled govm.exe native Go VM.

    Writes the IR to a temp JSON file, invokes govm.exe with the given limits,
    prints the program stdout, and returns the process exit code.
    """
    if not GOVM.is_file():
        print(f"Error: native runtime tidak ditemukan: {GOVM}", file=sys.stderr)
        return 1
    tmp = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    try:
        json.dump(ir, tmp, ensure_ascii=True, separators=(",", ":"))
        tmp.flush()
        tmp_path = tmp.name
    finally:
        tmp.close()
    try:
        proc = subprocess.run(
            [
                str(GOVM), tmp_path,
                "--max-steps", str(limits.max_steps),
                "--max-depth", str(limits.max_depth),
                "--max-allocated-units", str(limits.max_allocated_units),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        print(f"Error: tidak bisa menjalankan native runtime: {exc}", file=sys.stderr)
        return 1
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        print(f"Error: output native runtime tidak valid JSON: {exc}", file=sys.stderr)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        return 1

    text = result.get("stdout", "")
    sys.stdout.write(text)
    # govm joins printed lines with LF and keeps a trailing LF, exactly like the
    # reference VM. Only add one when a line arrived without it, so the native
    # path does not print a blank line after every program.
    if text and not text.endswith("\n"):
        sys.stdout.write("\n")

    if result.get("status") != "pass" or result.get("errorCategory") != "OK":
        msg = result.get("errorMessage") or result.get("errorCategory") or "error"
        print(f"Error: {msg}", file=sys.stderr)
        return 1
    return int(result.get("exitCode", 0))


def usage_text() -> str:
    """Return the top-level usage block.

    The version line is taken from the package so it never drifts from
    ``rancage.__version__``.
    """
    return (
        f"RANCAGE {__version__}\n"
        "\n"
        "Pakai: cage <perintah> [opsi] [berkas]\n"
        "\n"
        "Perintah:\n"
        "  run      jalankan berkas .rcg\n"
        "  check    periksa sintaks dan tipe, tanpa menjalankan\n"
        "  build    kompilasi ke bytecode .rcb\n"
        "  pack     bungkus proyek menjadi kapsul RCG\n"
        "  init     buat proyek RANCAGE baru\n"
        "  repl     terminal interaktif\n"
        "  targets  daftar target backend\n"
        "  dump-ast cetak AST kanonik sebagai JSON\n"
        "  dump-ir  cetak IR kanonik sebagai JSON\n"
        "\n"
        "Opsi:\n"
        "  -h, --help   tampilkan bantuan\n"
        "  --version    tampilkan versi\n"
        "\n"
        "Contoh:\n"
        "  cage run contoh.rcg\n"
        "  cage repl\n"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cage",
        description="RANCAGE Universal Language — Python reference compiler",
        add_help=False,
    )
    parser.add_argument("-h", "--help", action="store_true", dest="show_help",
                        help="tampilkan bantuan")
    parser.add_argument("--version", action="version", version=f"RANCAGE {__version__}")
    sub = parser.add_subparsers(dest="command")

    check = sub.add_parser("check", help="Periksa sintaks dan tipe source RANCAGE")
    check.add_argument("target", type=Path, nargs="?", default=Path("."))
    check.add_argument("--lang", choices=SUPPORTED_LANGS, default=None, help="Preset bahasa keyword")
    check.add_argument(
        "--preset",
        choices=("en", "sunda"),
        default=None,
        help="Alias untuk --lang (terima 'sunda' untuk 'su')",
    )

    for name, help_text in (
        ("dump-ast", "Cetak AST kanonik sebagai JSON"),
        ("dump-ir", "Cetak IR kanonik sebagai JSON"),
    ):
        dump = sub.add_parser(name, help=help_text)
        dump.add_argument("target", type=Path, nargs="?", default=Path("."))
        dump.add_argument("--lang", choices=SUPPORTED_LANGS, default=None, help="Preset bahasa keyword")
        dump.add_argument(
            "--preset",
            choices=("en", "sunda"),
            default=None,
            help="Alias untuk --lang (terima 'sunda' untuk 'su')",
        )

    build = sub.add_parser(
        "build", help="Kompilasi source menjadi RANCAGE-IR bytecode (.rcb) atau WebAssembly (.wasm)"
    )
    build.add_argument("target", type=Path, nargs="?", default=Path("."))
    build.add_argument("-o", "--output", type=Path)
    build.add_argument(
        "--target",
        dest="build_target",
        choices=("rcb", "wasm", "all"),
        default="rcb",
        help="Target output kompilasi (default: rcb)",
    )
    build.add_argument("--lang", choices=SUPPORTED_LANGS, default=None, help="Preset bahasa keyword")
    build.add_argument(
        "--preset",
        choices=("en", "sunda"),
        default=None,
        help="Alias untuk --lang (terima 'sunda' untuk 'su')",
    )

    run = sub.add_parser("run", help="Jalankan source .cage/.rcg, bytecode .rcb, atau kapsul .cage")
    run.add_argument("target", type=Path, nargs="?", default=Path("."))
    run.add_argument(
        "--max-steps",
        default=None,
        metavar="N",
        help="Batas instruksi eksekusi (bilangan bulat positif)",
    )
    run.add_argument(
        "--max-depth",
        default=None,
        metavar="N",
        help="Batas kedalaman pemanggilan fungsi (bilangan bulat positif)",
    )
    run.add_argument(
        "--max-allocated-units",
        default=None,
        metavar="N",
        help="Batas unit alokasi memori program (bilangan bulat positif)",
    )
    run.add_argument("--lang", choices=SUPPORTED_LANGS, default=None, help="Preset bahasa keyword")
    run.add_argument(
        "--preset",
        choices=("en", "sunda"),
        default=None,
        help="Alias untuk --lang (terima 'sunda' untuk 'su')",
    )
    run.add_argument(
        "--target",
        dest="run_target",
        choices=("vm", "wasm", "native"),
        default=None,
        help="Target runtime (default: native)",
    )
    run.add_argument(
        "--version",
        action="version",
        version=f"RANCAGE {__version__}",
        help="tampilkan versi",
    )

    pack = sub.add_parser("pack", help="Kemas project rancage.toml ke kapsul .cage (RCGCAGE2)")
    pack.add_argument("target", type=Path, nargs="?", help="Direktori project atau berkas rancage.toml")
    pack.add_argument("-o", "--output", type=Path, help="Kapsul output .cage")

    init = sub.add_parser("init", help="Inisialisasi project RANCAGE baru")
    init.add_argument("directory", type=Path, nargs="?", default=Path("."))
    init.add_argument("--preset", choices=("en", "sunda"), default="en", help="Preset bahasa (default: en)")
    init.add_argument("--name", default=None, help="Nama project (default: nama direktori)")
    init.add_argument("--force", action="store_true", help="Timpa berkas yang sudah ada")

    repl = sub.add_parser("repl", help="Mulai RANCAGE Terminal (interactive full-program runner)")
    repl.add_argument(
        "--max-steps",
        default=None,
        metavar="N",
        help="Batas instruksi per pengiriman (bilangan bulat positif)",
    )
    repl.add_argument("--lang", choices=SUPPORTED_LANGS, default="en", help="Preset bahasa keyword (default: en)")
    repl.add_argument(
        "--preset",
        choices=("en", "sunda"),
        default=None,
        help="Alias untuk --lang (terima 'sunda' untuk 'su')",
    )

    sub.add_parser("targets", help="Tampilkan target kompilasi dan status implementasinya")
    return parser


def _resolve_lang(args) -> str | None:
    if getattr(args, "preset", None) is not None:
        return _normalize_preset(args.preset)
    return getattr(args, "lang", None)


def _compile_entry_ir(resolved: ResolvedTarget) -> dict[str, Any]:
    """Compile the resolved project entry source into IR."""
    return compile_source(resolved.entry, lang=resolved.lang)


def _handle_check(args) -> int:
    lang = _resolve_lang(args)
    try:
        resolved = resolve_target(args.target, lang)
    except SystemExit:
        return 1
    try:
        compile_source(resolved.entry, lang=resolved.lang)
    except (RancageSyntaxError, RancageTypeError, RancageImportError, OSError, ValueError) as exc:
        print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
        return 1
    print(colorize(f"OK: {resolved.entry} valid (RANCAGE {__version__})", "success"))
    return 0


def _handle_dump(args, want_ir: bool) -> int:
    lang = _resolve_lang(args)
    try:
        resolved = resolve_target(args.target, lang)
    except SystemExit:
        return 1
    try:
        program = load_program(resolved.entry, lang=resolved.lang)
        text = dump_ir(compile_program(program)) if want_ir else dump_ast(program)
    except (RancageSyntaxError, RancageTypeError, RancageImportError, OSError, ValueError) as exc:
        print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
        return 1
    data = text.encode("utf-8")
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is not None:
        buffer.write(data)
        buffer.flush()
    else:
        sys.stdout.write(text)
    return 0


def _handle_build(args) -> int:
    lang = _resolve_lang(args)
    try:
        resolved = resolve_target(args.target, lang)
    except SystemExit:
        return 1

    build_target = getattr(args, "build_target", "rcb")
    if build_target == "rcb":
        build_target = "rcb" if resolved.build_target in ("vm", "rcb") else resolved.build_target

    try:
        ir = _compile_entry_ir(resolved)
    except (RancageSyntaxError, RancageTypeError, RancageImportError, OSError, ValueError) as exc:
        print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
        return 1

    resolved.out_dir.mkdir(parents=True, exist_ok=True)
    stem = resolved.entry.stem

    emitted: list[Path] = []
    if build_target in ("rcb", "all"):
        output = args.output or resolved.out_dir / f"{stem}.rcb"
        try:
            write_rcb(output, ir)
        except RCBError as exc:
            print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
            return 1
        emitted.append(output)

    if build_target in ("wasm", "all"):
        try:
            wasm_bytes = compile_ir_to_wasm(ir)
        except RancageWasmError as exc:
            print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
            return 1
        output = args.output or resolved.out_dir / f"{stem}.wasm"
        output.write_bytes(wasm_bytes)
        emitted.append(output)

    for output in emitted:
        print(colorize(f"Built: {output}", "success"))
    return 0


def _parse_limit_flags(args) -> dict[str, int] | None:
    """Validate the ``--max-*`` flags on a run command.

    Returns the override mapping, or ``None`` when a flag is malformed. The
    caller turns that into a usage error with a nonzero exit.
    """
    overrides: dict[str, int] = {}
    for flag, name in (
        ("--max-steps", "max_steps"),
        ("--max-depth", "max_depth"),
        ("--max-allocated-units", "max_allocated_units"),
    ):
        raw = getattr(args, name, None)
        if raw is None:
            continue
        try:
            overrides[name] = parse_limit_text(raw, flag, name)
        except LimitError as exc:
            print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
            return None
    return overrides


def _resolve_run_target(args) -> str:
    """Return the runtime to use, defaulting to native.

    Native is the default because it needs no Python once the IR exists. A
    source checkout without a built govm.exe still works: say so once on stderr
    and fall back to the reference VM rather than failing every run.
    """
    target = getattr(args, "run_target", None)
    if target is not None:
        # An explicit --target native must fail loudly when the runtime is
        # missing; only the implied default falls back.
        return target
    if GOVM.is_file():
        return "native"
    print(
        colorize(
            f"Peringatan: runtime native tidak ditemukan ({GOVM}); "
            "memakai VM referensi",
            "warning",
        ),
        file=sys.stderr,
    )
    return "vm"


def _handle_run(args) -> int:
    overrides = _parse_limit_flags(args)
    if overrides is None:
        return 2
    run_target = _resolve_run_target(args)
    if run_target == "wasm" and overrides:
        print(
            "Error: --target wasm tidak mendukung opsi batas "
            "(--max-steps/--max-depth/--max-allocated-units); jalankan di VM",
            file=sys.stderr,
        )
        return 2

    lang = _resolve_lang(args)
    try:
        resolved = resolve_target(args.target, lang)
    except SystemExit:
        return 1

    try:
        limits = resolve_limits(resolved.limits, overrides)
    except LimitError as exc:
        print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
        return 2

    # Check for manifest [limits] when --target wasm is used
    if run_target == "wasm":
        if resolved.has_manifest_limits:
            print(
                "Error: --target wasm tidak mendukung batas manifest [limits]; pakai target VM atau hapus [limits]",
                file=sys.stderr,
            )
            return 2
        else:
            # Only sandbox [sandbox] limits exist - warn that sandbox limits
            # are not enforced by the wasm backend; use target VM for limit enforcement.
            print(
                colorize(
                    "Peringatan: batas [sandbox] TIDAK ditegakkan oleh wasm backend; "
                    "gunakan target VM untuk penegakan batas",
                    "warning",
                ),
                file=sys.stderr,
            )

    program_path = resolved.entry

    if is_binary_capsule(program_path):
        try:
            # A capsule carries the policy it was packed with. A manifest for
            # the same project, when there is one, supplies the base limits;
            # the CLI flags still win over both.
            base = resolved.limits if resolved.has_manifest else None
            return run_capsule(program_path, limits=base, overrides=overrides)
        except CapsuleError as exc:
            print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
            return 1

    suffix = program_path.suffix.lower()
    if suffix == ".cage" or suffix == ".rcg":
        try:
            ir = compile_source(program_path, lang=resolved.lang)
        except (RancageSyntaxError, RancageTypeError, RancageImportError, OSError, ValueError) as exc:
            print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
            return 1
        if run_target == "native":
            return _run_native(ir, limits)
        if run_target == "wasm":
            try:
                wasm_bytes = compile_ir_to_wasm(ir)
            except RancageWasmError as exc:
                print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
                return 1
            wasm_path = program_path.with_suffix(".wasm")
            wasm_path.write_bytes(wasm_bytes)
            return _run_wasm(wasm_path)
        vm = VirtualMachine(ir, **limits.as_kwargs())
        return vm.run()
    if suffix == ".rcb":
        try:
            vm = VirtualMachine.from_file(program_path)
        except (OSError, ValueError, RancageRuntimeError, RCBError) as exc:
            print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
            return 1
        ir = vm.program
        if run_target == "native":
            return _run_native(ir, limits)
        vm = VirtualMachine(ir, **limits.as_kwargs())
        return vm.run()
    print("Error: input harus berekstensi .cage, .rcg, .rcb, atau .cage kapsul", file=sys.stderr)
    return 2


def _handle_pack(args) -> int:
    target = args.target
    if target is None:
        target = Path(".")
    target = Path(target)
    manifest_path = target if target.is_file() and target.name == "rancage.toml" else discover_manifest(target)
    if manifest_path is None:
        print("Error: rancage.toml tidak ditemukan", file=sys.stderr)
        return 1
    try:
        out_path = pack_capsule(manifest_path, args.output)
    except (ManifestError, CapsuleError, OSError, ValueError) as exc:
        print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
        return 1
    print(colorize(f"Packed: {out_path}", "success"))
    return 0


def _handle_init(args) -> int:
    directory: Path = args.directory
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / "rancage.toml"
    if manifest_path.exists() and not args.force:
        print(f"Error: {manifest_path} sudah ada (gunakan --force untuk timpa)", file=sys.stderr)
        return 1
    name = args.name or directory.name
    manifest_path.write_text(render_default_manifest(name, preset=args.preset), encoding="utf-8")
    entry = directory / "src" / "main.rcg"
    entry.parent.mkdir(parents=True, exist_ok=True)
    if not entry.exists() or args.force:
        if args.preset == "sunda":
            entry.write_text(
                'modul main;\n\npungsi main() -> int {\n  citak("Halo dari RANCAGE");\n  balik 0;\n}\n',
                encoding="utf-8",
            )
        else:
            entry.write_text(
                'module main;\n\nfn main() -> int {\n  print("Hello from RANCAGE");\n  return 0;\n}\n',
                encoding="utf-8",
            )
    print(colorize(f"Initialized: {directory}", "success"))
    return 0


def _handle_repl(args) -> int:
    from .repl import run_repl

    raw = getattr(args, "max_steps", None)
    if raw is None:
        max_steps = DEFAULT_MAX_STEPS
    else:
        try:
            max_steps = parse_limit_text(raw, "--max-steps")
        except LimitError as exc:
            print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
            return 2

    return run_repl(max_steps=max_steps, lang=_resolve_lang(args))


def _handle_targets() -> int:
    print(f"RANCAGE {__version__} target registry (planned != supported):")
    for target_id, name, status, notes in TARGETS:
        print(f"{target_id:12} {status:25} {name} — {notes}")
    return 0


def _is_interactive() -> bool:
    """Return True when stdout/stderr is a TTY (real console, not piped)."""
    try:
        return sys.stdout.isatty() and sys.stderr.isatty()
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)

    # `cage` with no arguments in interactive mode opens the REPL;
    # with no argv outside interactive mode prints usage to stderr (scripts keep detecting misuse).
    # `cage -h`/`cage --help` prints the same block to stdout and exits 0.
    if not argv:
        if _is_interactive():
            from .repl import run_repl
            return run_repl()
        sys.stderr.write(usage_text())
        return 2
    if argv[0] in ("-h", "--help"):
        sys.stdout.write(usage_text())
        return 0
    if argv[0] == "--version":
        sys.stdout.write(f"RANCAGE {__version__}\n")
        return 0

    parser = build_parser()
    if argv[0] not in _COMMANDS:
        parser.print_usage(sys.stderr)
        print(f"Error: perintah tidak dikenal: {argv[0]}", file=sys.stderr)
        return 2

    args = parser.parse_args(argv)
    if getattr(args, "show_help", False):
        sys.stdout.write(usage_text())
        return 0
    if args.command is None:
        sys.stderr.write(usage_text())
        return 2
    if args.command == "repl":
        return _handle_repl(args)
    try:
        if args.command == "check":
            return _handle_check(args)
        if args.command == "dump-ast":
            return _handle_dump(args, want_ir=False)
        if args.command == "dump-ir":
            return _handle_dump(args, want_ir=True)
        if args.command == "build":
            return _handle_build(args)
        if args.command == "run":
            return _handle_run(args)
        if args.command == "pack":
            return _handle_pack(args)
        if args.command == "init":
            return _handle_init(args)
        if args.command == "targets":
            return _handle_targets()
    except RancageSyntaxError as exc:
        target = getattr(args, "target", None) or getattr(args, "program", None)
        print(f"{target}:{exc.line}:{exc.column}: SyntaxError: {exc.message}", file=sys.stderr)
        return 1
    except RancageTypeError as exc:
        target = getattr(args, "target", None) or getattr(args, "program", None)
        print(f"{target}:{exc.span.line}:{exc.span.column}: TypeError: {exc.message}", file=sys.stderr)
        return 1
    except (RancageRuntimeError, OSError, ValueError, RancageImportError, ManifestError, CapsuleError) as exc:
        print(colorize(f"Error: {exc}", "error", sys.stderr), file=sys.stderr)
        return 1
    return 0