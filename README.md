<p align="center">
  <img src="assets/brand/rancage/png/color/RANCAGE-icon-256.png" alt="RANCAGE logo" width="128" height="128">
</p>

<h1 align="center">RANCAGE</h1>

<h3 align="center">A Language Built with Purpose.</h3>

<p align="center">
  <b>Lightweight by Design. Safe by Discipline. Strong by Capability.</b>
</p>

<p align="center">
  <img src="assets/brand/rancage/svg/principles/lightweight.svg" alt="Lightweight" width="48" height="48">
  <img src="assets/brand/rancage/svg/principles/safety.svg" alt="Safety" width="48" height="48">
  <img src="assets/brand/rancage/svg/principles/strong.svg" alt="Strong" width="48" height="48">
</p>

RANCAGE is an independent general-purpose programming language project rooted in Sundanese identity. The name comes from **"rancagé"** — *cakap* (speech/word), *cekatan* (agile/quick), *kreatif*, and *kapabilitas* — and is built on three fundamental principles: **Lightweight**, **Safety**, and **Strong**. It is developed incrementally with attention to efficiency, security, expressive capability, semantic consistency, and implementation reliability.

This repository contains the RANCAGE reference implementation: lexer, parser, AST, static type checker, RANCAGE-IR bytecode compiler, bounded virtual machine, CLI, examples, and tests. RANCAGE source files use the `.rcg` extension and compile to `.rcb` bytecode executed by the reference VM.

> **Current reality:** the implemented target is the Python reference VM. RANCAGE does not yet produce native machine code, Android APK/AAB, iOS apps, or other production targets as shipped features.

**Rancagé dina karya, pageuh dina prinsip.**
*Cakap dalam berkarya, teguh dalam prinsip.*

## Rooted in Sundanese Identity

RANCAGE carries the heritage of the Sundanese language — **"rancagé"** meaning *cakap* (speech/word), *cekatan* (agile/quick), *kreatif*, and *kapabilitas* — into technology. The name reflects a spirit of eloquence, agility, creativity, and capability. RANCAGE is an independent project open to the global community; it is not limited to Sundanese speakers nor does it require Sundanese syntax.

## The Three Principles

### Lightweight

Efficiency without unnecessary complexity.

- Small footprint
- Fast startup
- Low memory consumption
- Minimal dependencies

### Safety

Protection built into the way software is designed and executed.

- Static checks
- Predictable runtime behavior
- Secure defaults
- Resource controls
- Carefully designed execution environment

> These are design goals. Not every item is a shipped production security feature yet.

### Strong

Capability, consistency, and dependable behavior.

- Sufficient expressiveness
- Consistent semantics
- Reliable tooling
- Clear diagnostics
- Performance appropriate to intended workloads

The three principles must stay balanced: Lightweight must not sacrifice Safety, Safety must not needlessly restrict capability, and Strong must not introduce excess complexity.

## Design Philosophy

RANCAGE is developed according to its own design, specification, decisions, and project milestones — not by copying another language's architecture. Priorities are correctness, security, stability, verifiable progress, reproducible tests and benchmarks, and mature features over premature feature expansion.

The spirit of the name — *cakap* (eloquence), *cekatan* (agility), *kreatif*, and *kapabilitas* — maps naturally onto the engineering principles. Lightweight reflects agility without excess; Safety reflects careful, principled craftsmanship; Strong reflects capability and creative problem-solving. These are conceptual resonances, not symbolic claims: RANCAGE remains a technology project open to the global community.

## Current Implementation

- **Version:** `RANCAGE 0.2.0a1` (development preview). `v0.1.0` is the frozen initial release.
- **Implementation language:** Python 3.10+, standard library only.
- **Compiler:** lexer, parser, AST builder, static type checker, RANCAGE-IR 0.2 bytecode compiler.
- **VM:** bounded reference virtual machine executing `.rcb` bytecode (RCB3 encrypted envelope, or legacy plain JSON) with step and allocation budgets.
- **Targets (from `cage targets`):**
  - `rancage-vm` — implemented-experimental (reference bytecode VM)
  - `wasm` — implemented-experimental (.wasm emitter for numeric/bool/control-flow subset)
  - `native`, `dotnet`, `jvm`, `javascript`, `lua`, `kotlin`, `swift`, `c`, `engines`, `embedded` — planned
- **Not claimed:** self-hosting compiler, native binary output, Android backend, production WebAssembly, Roblox Luau, or hardened sandbox.

### Verified language features

- Types: `int`, `float`, `bool`, `string`, `void`
- Functions: `fn` with typed parameters and returns
- Bindings: `let` and immutable `const`
- Assignment, function calls, `print(value)`
- Control flow: `if/else`, `while`, `return`, `break`, `continue`
- Operators: arithmetic, comparison, equality, boolean
- Comments: `//` and `/* ... */`
- Collections: list, map, record instantiation and field access
- Nullable types and indexing (Unicode strings by code point; negative indices are rejected)
- Intrinsics: `print`, `len`, `push`, `pop`, `ord`, `chr`, `slice`, `map_has`, `map_remove`, `str`, `keys`, `int`
- Error handling: `try`/`catch`/`throw` (English and Sundanese preset `coba`/`tewak`/`balang`)
- Modules/imports with depth limit and cyclic-import rejection
- Static type checking before code generation
- Defensive bytecode validation and pre-execution call-arity validation

### Sundanese preset

RANCAGE includes an ASCII Sundanese keyword preset (`su`): `coba`/`tewak`/`balang` for error handling, `eureun`/`tuluy` for loop control, and `impor` for import. Canonical tokens are verified by the lexer tests.

## V1 Artifacts

RANCAGE V1 uses five artifact types:

| Artifact | Role |
|---|---|
| `.rcg` | Primary RANCAGE source file (English or ASCII Sundanese preset). |
| `rancage.toml` | Project manifest and sandbox/build policy (`entry`, `preset`, `[sandbox]`, `[limits]`, `[build]`). |
| `.rcb` | RANCAGE-IR bytecode in encrypted RCB3 envelope (HMAC-SHA256 integrity) emitted by `rancage build --target rcb`/`all` and executed by the reference VM; legacy plain JSON still readable. V0 conformance fixtures live in `tests/conformance/fixtures/**/*.rcb`. |
| `.wasm` | Experimental WebAssembly output emitted by `rancage build --target wasm`/`all`. |
| `.cage` | V1 sandboxed executable capsule (`RCGCAGE1`) produced by `rancage pack`. Legacy UTF-8 `.cage` source files remain readable for backward compatibility. |

## Project Structure

```
src/rancage/     # reference compiler, parser, type checker, VM, CLI, targets
tests/           # unit, integration, and conformance tests (stdlib only)
examples/        # .rcg example programs
demo_sunda/      # sample project with rancage.toml and src/main.rcg
assets/brand/rancage/  # brand assets (PNG, SVG principles, provenance)
docs/            # architecture, audits, research, project docs
licenses/        # CORE-PROPRIETARY, SDK-MIT
```

## Requirements

- Python 3.10+
- Git (for source checkout)
- Runtime uses the Python standard library only

## Getting Started

Windows source checkout:

```powershell
python --version
.\cage.cmd --version
.\run-tests.cmd
.\cage.cmd check examples\hello.rcg
.\cage.cmd run examples\hello.rcg
```

Linux/macOS source checkout:

```bash
python --version
PYTHONPATH=src python -m rancage --version
PYTHONPATH=src python -m unittest discover -s tests -v
PYTHONPATH=src python -m rancage run examples/hello.rcg
```

Project quickstart (any platform, from a `rancage.toml` project directory):

```bash
rancage init myapp          # creates rancage.toml + src/main.rcg
rancage check .             # validate source and types
rancage run .               # run the entry point (--target vm|wasm)
rancage build . --target rcb  # emit dist/*.rcb
rancage pack .              # emit a sandboxed RCGCAGE1 .cage capsule
```

`--target wasm`/`all` only accepts the numeric/bool/control-flow subset; a program
that prints a string is rejected there, so use `rcb` unless you need wasm.

## CLI Usage

Canonical extensions: `.rcg` for source, `.rcb` for compiled bytecode, `.wasm` for the WebAssembly backend, and `.cage` for the `RCGCAGE1` sandboxed capsule. Primary command is `cage` (`cage.exe` on Windows); `rancage` remains an alias where `cage` is taken by another application.

```powershell
.\cage.cmd check examples\hello.rcg
.\cage.cmd build examples\hello.rcg -o build\hello.rcb
.\cage.cmd run examples\hello.rcg
.\cage.cmd run build\hello.rcb
.\cage.cmd targets
```

Running `cage` with no arguments prints a usage block to stderr and exits 2.
`cage -h` (or `cage --help`) prints the same block to stdout and exits 0.

### AST and IR dumps

`cage dump-ast FILE` writes one canonical JSON document of the parsed AST to
stdout and exits 0. `cage dump-ir FILE` does the same for the compiled
RANCAGE-IR. Both take the same `FILE` argument and `--lang`/`--preset` options
as `cage check`; on a lex, parse, type, or import error they print the same
stderr text and exit code as `cage check FILE` (1).

The output is for structural diffing, for example comparing a future
RANCAGE-written frontend against the Python reference; it is not a stable public
format and the AST field set may grow. The text is UTF-8 without a BOM, with
sorted keys, compact separators, and a trailing newline. Every AST node carries
a `span` (`line`, `column`, `end_line`, `end_column`). Integer literals never
carry a decimal point and float literals always do (`42` versus `4.0`).

### Runtime limits

Three execution bounds are tunable: instruction steps, call depth, and allocated
units. A program that needs a bigger budget must ask for it explicitly; no limit
is raised automatically.

```bash
cage run src/main.rcg --max-steps 5000000 --max-depth 4096 --max-allocated-units 8000000
```

The effective value is resolved as **CLI flag > manifest `[limits]` table >
`[sandbox]` table > built-in default**. The `[limits]` table in `rancage.toml`
sets the same keys:

```toml
[limits]
max_steps = 5000000
max_depth = 4096
max_allocated_units = 8000000
```

For a standalone source file the built-in defaults are 1,000,000 steps, depth
128, and 2,000,000 allocated units. For a project with a `rancage.toml`, the
`[sandbox]` table is the base; its own defaults are 100,000 / 64 / 16,384, so a
project can be stricter than a standalone file even before `[limits]` is set. A
key omitted from `[limits]` keeps the `[sandbox]` value (or the built-in default
when no manifest applies).

The flags are accepted by `cage run`. `cage repl` accepts only `--max-steps`.
A CLI flag value must be a positive ASCII base-10 integer: zero, negative
values, `+5`, floats such as `1.5`, `1_000`, `0x10`, an empty string, and
non-ASCII digits are rejected rather than clamped, so a limit can never be
disabled by accident. A malformed flag exits 2 without running the program.

A `[limits]` value is parsed as a TOML integer, so TOML integer syntax applies:
`0x10` (16) and `1_000` (1000) are valid TOML integers and are accepted. A
value that is not a positive integer, or a non-integer TOML type, is a load
error that exits 1 and names the offending key. An unknown `[limits]` key is
also a load error.

The JavaScript runtime clamps a requested depth limit to 1,024. Python's own
recursion limit (about 1,000 frames) can fire before a larger VM depth limit, so
a very deep recursion may fail with a Python recursion error even when the VM
budget is higher. The other runtime caps (collection size 100,000, string length
10_000_000, functions 10,000, instructions per function 1,000,000, format depth
32) are fixed and not tunable. See [SPEC.md](SPEC.md) section 5.2.1.

The REPL prompt is `❯ ` (U+276F followed by a space), with an ASCII `> ` fallback
on consoles that cannot encode it.

### Exit codes

The Python CLI uses 2 for usage and flag errors (including a malformed
`--max-*` value or an unknown command) and 1 for compile, configuration/manifest,
runtime, and resource-limit failures. Otherwise the exit status is the value
returned by `main`, so a normal success is 0 and a program can deliberately
return another code (for example, `return 3` exits 3).

The JavaScript runner (`tools/node-wasm/ir-runner.mjs`) uses its own convention:
it exits 0 for any program outcome, including a program that returns a nonzero
value or hits a runtime error, and 2 only for file or IR-format errors. Its JSON
result carries the program's `exitCode` separately. Do not conflate the two
conventions.

## Examples

- `examples/hello.rcg` — canonical hello program
- `examples/test_wasm_su.rcg` — Sundanese wasm-rejection regression
- `examples/test_kontrol_su.rcg` — Sundanese control-flow regression
- `examples/test_batas_vm.rcg` — VM step-budget regression
- `examples/contoh_import_en.rcg` / `examples/utils.rcg` — multi-file import example (imports the `utils` library)
- `examples/contoh_import_su.rcg` / `examples/pustaka_su.rcg` — multi-file import example (Sunda preset)

## Testing and Verification

Run the source test suite:

```powershell
.\run-tests.cmd
```

or on Linux/macOS:

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

**Actual result (2026-12-02):** `Ran 385 tests in 77.168s`, then `OK`.

The Windows standalone workflow builds one-file and one-folder variants and runs executable smoke tests. `--version`, source validation/execution, bytecode build, and bytecode execution have been manually tested for the example programs on Windows without a separate Python installation.

## Security Notes

RANCAGE `.rcb` bytecode uses the encrypted RCB3 envelope: random salt/nonce, keystream encryption, and an HMAC-SHA256 tag, so editing any byte causes the VM to reject the file. Legacy plain JSON `.rcb` is still accepted for compatibility. A client that runs the VM still holds the decryption key, so this is casual-inspection confidentiality plus tamper detection, not an absolute secret vault. PyInstaller packaging (Windows standalone preview) is a deployment convenience, not obfuscation or tamper protection. Do not put API keys or secrets in RANCAGE client-side programs. The VM is not a hardened sandbox for hostile workloads — review [SECURITY.md](SECURITY.md). Third-party notices are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).

## Licensing

RANCAGE uses a **hybrid licensing model**. The RANCAGE compiler/runtime core and CAGE executable are proprietary under [licenses/CORE-PROPRIETARY.txt](licenses/CORE-PROPRIETARY.txt). The license permits royalty-free use of the official, unmodified CAGE release to create, compile, test, and run your own RANCAGE programs, including commercial applications. You may distribute your own programs and `.rcb` output without royalties, but may not bundle or redistribute the RANCAGE Core itself without separate written permission.

Only SDK materials explicitly designated as MIT-licensed are covered by [licenses/SDK-MIT.txt](licenses/SDK-MIT.txt). Documentation, examples, tests, specifications, build scripts, and other repository contents are not automatically covered by the SDK's MIT license.

Public visibility on GitHub does not make RANCAGE Core open-source. GitHub's Terms of Service permit viewing and forking public repositories through the GitHub service; those limited platform rights do not grant a general license to use, modify, or redistribute RANCAGE Core outside those terms. See [LICENSE](LICENSE) for the licensing map.

## Project Status and Future Direction

`v0.1.0` remains the frozen initial release. `0.2.0-alpha.1` is an unreleased
development preview that began as a Windows standalone packaging preview; later
unreleased work adds tunable runtime limits, string ordering, and the `int`/`str`
conversion intrinsics. See [CHANGELOG.md](CHANGELOG.md).

- **Implemented:** reference Python compiler and VM, `.rcg`/`.rcb`/`.wasm`/`.cage` (RCGCAGE1), `rancage.toml` project manifests, static type checking, collections, nullable types, error handling, imports, CLI, wasm emitter (experimental), Sundanese preset.
- **In development:** Windows standalone packaging pipeline (PyInstaller).
- **Planned / Future goals:** native backend, Android, JVM, .NET, JavaScript, Lua/Luau, Kotlin, Swift, C ABI, embedded, and game-engine adapters — all listed as `planned` in `cage targets`; none are implemented or verified yet.

No native backend, Android backend, self-hosting compiler, hardened sandbox, or production platform support is claimed.
