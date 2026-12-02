from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import __version__
from .capsule import CapsuleError, is_binary_capsule, pack_capsule, run_capsule
from .compiler import compile_program
from .lexer import RancageSyntaxError, SUPPORTED_LANGS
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
from .typesys import RancageTypeError, check_types
from .rcb import RCBError, write_rcb
from .vm import (
    MAX_ALLOCATED_UNITS,
    MAX_DEPTH,
    MAX_STEPS,
    RancageRuntimeError,
    VirtualMachine,
)
from .wasm_backend import RancageWasmError, compile_ir_to_wasm

WASM_RUNNER = Path(__file__).resolve().parents[2] / "tools" / "node-wasm" / "runner.mjs"


def _normalize_preset(preset: str) -> str:
    return "su" if preset == "sunda" else preset


@dataclass(frozen=True)
class ResolvedTarget:
    manifest_path: Path
    project_root: Path
    entry: Path
    lang: str
    max_steps: int
    max_depth: int
    max_allocated_units: int
    out_dir: Path
    build_target: str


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
        return ResolvedTarget(
            manifest_path=manifest_path,
            project_root=project_root,
            entry=entry,
            lang=resolved_lang,
            max_steps=manifest.sandbox.max_steps,
            max_depth=manifest.sandbox.max_depth,
            max_allocated_units=manifest.sandbox.max_allocated_units,
            out_dir=out_dir,
            build_target=manifest.build.target,
        )

    # Direct file (.rcg / .rcb / .cage / text .cage)
    manifest_path = discover_manifest(target)
    if manifest_path is not None:
        manifest = load_manifest(manifest_path)
        resolved_lang = _normalize_preset(manifest.project.preset)
        if lang is not None:
            resolved_lang = _normalize_preset(lang)
        return ResolvedTarget(
            manifest_path=manifest_path,
            project_root=manifest_path.parent,
            entry=target,
            lang=resolved_lang,
            max_steps=manifest.sandbox.max_steps,
            max_depth=manifest.sandbox.max_depth,
            max_allocated_units=manifest.sandbox.max_allocated_units,
            out_dir=manifest_path.parent / manifest.build.out_dir,
            build_target=manifest.build.target,
        )

    # No manifest: standalone file
    resolved_lang = _normalize_preset(lang) if lang is not None else "en"
    return ResolvedTarget(
        manifest_path=target,
        project_root=target.parent,
        entry=target,
        lang=resolved_lang,
        max_steps=MAX_STEPS,
        max_depth=MAX_DEPTH,
        max_allocated_units=MAX_ALLOCATED_UNITS,
        out_dir=target.parent,
        build_target="rcb",
    )


def compile_source(path: Path, lang: str = "en") -> dict:
    try:
        source = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise OSError(f"Tidak bisa membaca {path}: {exc}") from exc
    program = parse_source(source, lang=lang)
    program = resolve_imports(program, path.resolve(), lang=lang)
    check_types(program)
    return compile_program(program)


def _run_wasm(wasm_path: Path, max_steps: int) -> int:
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


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cage", description="RANCAGE Universal Language — Python reference compiler"
    )
    parser.add_argument("--version", action="version", version=f"RANCAGE {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="Periksa sintaks dan tipe source RANCAGE")
    check.add_argument("target", type=Path, nargs="?", default=Path("."))
    check.add_argument("--lang", choices=SUPPORTED_LANGS, default=None, help="Preset bahasa keyword")
    check.add_argument(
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
    run.add_argument("--max-steps", type=int, default=1_000_000)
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
        choices=("vm", "wasm"),
        default="vm",
        help="Target runtime (default: vm)",
    )

    pack = sub.add_parser("pack", help="Kemas project rancage.toml ke kapsul .cage (RCGCAGE1)")
    pack.add_argument("target", type=Path, nargs="?", help="Direktori project atau berkas rancage.toml")
    pack.add_argument("-o", "--output", type=Path, help="Kapsul output .cage")

    init = sub.add_parser("init", help="Inisialisasi project RANCAGE baru")
    init.add_argument("directory", type=Path, nargs="?", default=Path("."))
    init.add_argument("--preset", choices=("en", "sunda"), default="en", help="Preset bahasa (default: en)")
    init.add_argument("--name", default=None, help="Nama project (default: nama direktori)")
    init.add_argument("--force", action="store_true", help="Timpa berkas yang sudah ada")

    repl = sub.add_parser("repl", help="Mulai RANCAGE Terminal (interactive full-program runner)")
    repl.add_argument("--max-steps", type=int, default=1_000_000)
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
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"OK: {resolved.entry} valid (RANCAGE {__version__})")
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
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    resolved.out_dir.mkdir(parents=True, exist_ok=True)
    stem = resolved.entry.stem

    emitted: list[Path] = []
    if build_target in ("rcb", "all"):
        output = args.output or resolved.out_dir / f"{stem}.rcb"
        try:
            write_rcb(output, ir)
        except RCBError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        emitted.append(output)
    if build_target in ("wasm", "all"):
        try:
            wasm_bytes = compile_ir_to_wasm(ir)
        except RancageWasmError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        output = args.output or resolved.out_dir / f"{stem}.wasm"
        output.write_bytes(wasm_bytes)
        emitted.append(output)

    for output in emitted:
        print(f"Built: {output}")
    return 0


def _handle_run(args) -> int:
    if args.max_steps < 1:
        print("Error: --max-steps harus lebih besar dari nol", file=sys.stderr)
        return 2

    lang = _resolve_lang(args)
    try:
        resolved = resolve_target(args.target, lang)
    except SystemExit:
        return 1

    program_path = resolved.entry

    if is_binary_capsule(program_path):
        try:
            return run_capsule(program_path)
        except CapsuleError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    suffix = program_path.suffix.lower()
    if suffix == ".cage" or suffix == ".rcg":
        try:
            ir = compile_source(program_path, lang=resolved.lang)
        except (RancageSyntaxError, RancageTypeError, RancageImportError, OSError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if getattr(args, "run_target", "vm") == "wasm":
            try:
                wasm_bytes = compile_ir_to_wasm(ir)
            except RancageWasmError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
            wasm_path = program_path.with_suffix(".wasm")
            wasm_path.write_bytes(wasm_bytes)
            return _run_wasm(wasm_path, resolved.max_steps)
        vm = VirtualMachine(
            ir,
            max_steps=resolved.max_steps,
            max_depth=resolved.max_depth,
            max_allocated_units=resolved.max_allocated_units,
        )
        return vm.run()
    if suffix == ".rcb":
        try:
            vm = VirtualMachine.from_file(
                program_path,
                max_steps=resolved.max_steps,
                max_depth=resolved.max_depth,
                max_allocated_units=resolved.max_allocated_units,
            )
        except (OSError, ValueError, RancageRuntimeError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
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
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Packed: {out_path}")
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
    print(f"Initialized: {directory}")
    return 0


def _handle_repl(args) -> int:
    from .repl import run_repl

    if args.max_steps < 1:
        print("Error: --max-steps harus lebih besar dari nol", file=sys.stderr)
        return 2

    return run_repl(max_steps=args.max_steps, lang=_resolve_lang(args))


def _handle_targets() -> int:
    print(f"RANCAGE {__version__} target registry (planned != supported):")
    for target_id, name, status, notes in TARGETS:
        print(f"{target_id:12} {status:25} {name} — {notes}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "repl":
        return _handle_repl(args)
    try:
        if args.command == "check":
            return _handle_check(args)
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
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0
