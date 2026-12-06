# RANCAGE Windows Standalone

This package runs RANCAGE on Windows with **no Python anywhere**: not on the end user's machine, and not inside the artifact.

## What is inside

One statically linked executable, `cage.exe`. It contains:

- the native Go VM for RANCAGE-IR 0.2, and
- the self-hosting RANCAGE compiler (lexer, parser, type checker, code generator), frozen once at build time into IR and embedded in the binary.

Compiling a program means running the embedded compiler on the embedded VM. The toolchain builds itself; nothing is interpreted by Python.

## Commands

```powershell
.\cage.exe --version
.\cage.exe check .\examples\hello.rcg
.\cage.exe run .\examples\hello.rcg
.\cage.exe dump-ir .\examples\hello.rcg
```

Keyword presets: `--lang en` (default) or `--lang su` (Sundanese). Runtime limits accept `--max-steps`, `--max-depth`, and `--max-allocated-units`.

## Current scope

The standalone toolchain covers `run`, `check`, and `dump-ir`. Commands that need the Python reference implementation are not in this package yet: `build` to `.rcb`/`.wasm`, `pack` capsules, `init` projects, and the interactive REPL. For those, use the full reference build (`build-windows.ps1`), which bundles Python and is honest about it.

## Important distinction

This is a **self-hosting interpreter toolchain**, not a native machine-code compiler. RANCAGE source compiles to RANCAGE-IR, which `cage.exe` executes step by step. Output is byte-for-byte identical to the Python reference on the pinned corpus (verified by `tools/verify_standalone.py`).

## Support status

Windows x64 preview. macOS and Linux binaries must be built on their respective operating systems.
