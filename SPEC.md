# RANCAGE Specification

**Document status:** normative baseline for the current implementation  
**Implementation version:** 0.2.0a1 (development preview); `v0.1.0` remains the frozen initial release  
**Specification revision:** 2026-12-02  
**Reference IR version:** 0.2 (0.1 remains readable by the reference VM)  
**Working name:** RANCAGE (provisional; not trademark-cleared)

This document describes what the repository actually implements. The executable pipeline in `src/rancage/` is authoritative when this text and the code disagree; such a disagreement is a documentation defect. Unimplemented goals are labelled as such and are not normative behavior.

## 1. Mission and design principles

RANCAGE is a general-purpose programming language with one source language and a hybrid compilation architecture: a platform-neutral intermediate representation (IR) with interchangeable backends. The intended reach includes desktop, mobile, web, server, game engines, embedded devices, and future environments, delivered incrementally through separate backends and host integrations.

"Universal" is a design goal, not a claim that one artifact runs unchanged everywhere. Platform APIs, permissions, packaging, and CPU architectures still apply.

The project is guided by three principles: **Lightweight** (small footprint, minimal dependencies), **Safety** (static checks, predictable behavior, resource limits), and **Strong** (expressiveness, consistent semantics, reliable tooling). None may be traded away to satisfy the others.

## 2. Founding decisions

| Decision | Adopted value | Consequence |
|---|---|---|
| Compiler architecture | Hybrid | Neutral IR plus VM, WebAssembly, and planned native/transpiler backends |
| Security ambition | Maximum | Defense in depth; review and threat modelling per release |
| Development priority | Universal by design | Stable language core, extensible target interface, incremental delivery |
| Ownership | Hybrid | Proprietary compiler/runtime core with an open SDK and extension interface |

The ownership model is a project policy proposal. Final copyright ownership, commercial terms, contributor agreements, and exact licensing require owner confirmation before public distribution.

## 3. Language definition

### 3.1 Source files

- Extension: `.rcg` (UTF-8); legacy `.cage` source is still accepted. Compiled bytecode: `.rcb`.
- Case-sensitive identifiers; line comments `// ...`; block comments `/* ... */`.
- Statements end with `;`; blocks use `{ ... }`.
- Top-level declarations are limited to `module`, `import`, `record`, and `fn`.
- A library file (imports/records/functions) is valid on its own; `main` is required only of the entry program.

### 3.2 Types

| Type | Meaning |
|---|---|
| `int` | Signed 64-bit integer |
| `float` | Finite IEEE 754 double |
| `bool` | `true` / `false` |
| `string` | Immutable Unicode scalar sequence |
| `void` | No value |
| `T?` | Nullable `T` (`null` allowed; `void?` invalid) |
| `list[T]` | Homogeneous sequence |
| `map[string, V]` | String-keyed map |
| Record name | Nominal product type declared with `record` |

`int`/`float` do not implicitly convert. Boolean values are not integers. `+` concatenates two strings. Map keys are restricted to `string`. Type nesting is bounded (parser depth limit 64). Explicit conversions are available through the `int` and `str` intrinsics (§3.5).

### 3.3 Grammar (implemented subset)

```ebnf
program     = ["module" IDENT ";"] , { import | record_decl | function } ;
import      = "import" STRING ";" ;
record_decl = "record" IDENT "{" , { IDENT ":" type ";" } , "}" ;
function    = "fn" IDENT "(" [ parameters ] ")" "->" type block ;
parameters  = parameter , { "," , parameter } ;
parameter   = IDENT ":" type ;
type        = "int" | "float" | "bool" | "string" | "void"
            | type "?" | "list[" type "]" | "map[string, " type "]" | IDENT ;
block       = "{" , { statement } , "}" ;
statement   = let | const | assignment | return | if | while | for
            | break | continue | try_catch | throw | expression , ";" ;
let         = "let" IDENT [ ":" type ] "=" expression ";" ;
const       = "const" IDENT [ ":" type ] "=" expression ";" ;
assignment  = lvalue "=" expression ";" ;
lvalue      = IDENT | lvalue "." IDENT | lvalue "[" expression "]" ;
return      = "return" [ expression ] ";" ;
if          = "if" "(" expression ")" block [ "else" block ] ;
while       = "while" "(" expression ")" block ;
for         = "for" "(" [ init ] ";" [ expression ] ";" [ step ] ")" block ;
break       = "break" ";" ;
continue    = "continue" ";" ;
try_catch   = "try" block "catch" "(" IDENT [ ":" type ] ")" block ;
throw       = "throw" expression ";" ;
expression  = literal | IDENT | call | record_init | list | map
            | expression "." IDENT | expression "[" expression "]"
            | unary expression | expression binary expression ;
```

This sketch is explanatory; the recursive-descent parser with Pratt expression parsing in [`src/rancage/parser.py`](src/rancage/parser.py) is authoritative. Expressions support literals, names, calls, list/map/record literals, field access, indexing, unary `!`/`-`, and postfix chains.

Operator precedence, high to low: unary `! -`; `* / %`; `+ -`; `< <= > >=`; `== !=`; `&&`; `||`. Boolean operators evaluate both operands; no short-circuit evaluation is guaranteed. Loops honor `break` and `continue`, including from inside `try` blocks.

### 3.4 Functions, entry point, and names

- Functions are module-level only. `main()` must take no parameters and return `int` or `void`.
- Non-void functions must return on every recognized path (explicit `return`/`throw`, or both branches of a final `if/else`, or both halves of a final `try/catch`). Loops are not assumed to run.
- Function names may not collide with intrinsics; record names may not collide with primitives; duplicate fields, parameters, and local declarations are rejected.
- `const` bindings, their fields, and their indexed elements are immutable; the type checker rejects mutating intrinsics on them.
- Imports are resolved at compile time by merging declarations, with a depth limit of 16 and cyclic-import rejection.

### 3.5 Built-in operations

Signatures are checked statically; arity mismatches are errors.

| Intrinsic | Signature | Behavior |
|---|---|---|
| `print(x)` | any -> void | Emits a formatted value to the host output callback |
| `len(x)` | string/list/map -> int | Length/count |
| `push(list, value)` | list, T -> void | Appends; enforces collection size limit |
| `pop(list)` | list -> T | Removes and returns the last element |
| `ord(s)` | string -> int | Code point of a one-character string |
| `chr(n)` | int -> string | Character for a valid Unicode code point |
| `slice(s, start, length)` | string, int, int -> string | Bounded substring copy |
| `map_has(map, key)` | map, string -> bool | Key membership |
| `map_remove(map, key)` | map, string -> bool | Removes a key, reports whether it existed |
| `str(x)` | int/float/bool/string/null -> string | Text form of a scalar, using the same formatting as `print` |
| `keys(map)` | map -> list[string] | Map keys in insertion order |
| `int(x)` | int/float/bool/string -> int | Integer value of a scalar |

Indexing works on strings, lists, and maps. Integer indices are bounds-checked (negative indices are rejected), and map lookup of a missing key is a runtime error distinct from a stored `null`.

`str` returns the text form of a scalar value and uses exactly the formatting that `print` applies to the same value, so `print(str(x))` and `print(x)` agree. It accepts `int`, `float`, `bool`, `string`, and `null`; `null` becomes `"null"`, `true`/`false` become `"true"`/`"false"`, and a `string` is returned unchanged. Other types (lists, maps, records) are rejected by the type checker. `str` never performs host-locale or environment-dependent formatting.

`keys` returns the map's keys as a `list[string]` in insertion order (the same order the map stores them). The returned list is a snapshot: later insertions or removals on the source map do not change it. A non-map argument is rejected by the type checker and by the VM.

`int` converts a scalar to an `int`. A `float` is truncated toward zero, so `int(3.9)` is `3` and `int(-3.9)` is `-3`. A `bool` becomes `0` or `1`. An `int` is returned unchanged. A `string` is parsed as a base-10 integer: an optional leading `-` or `+`, then one or more decimal digits, with surrounding whitespace allowed. Anything else raises a runtime error naming the offending value. Lists, maps, and records are rejected by the type checker. The result is bounded by the signed 64-bit range, so an out-of-range value raises a runtime error rather than wrapping.

`int` shares its name with the `int` type keyword. The parser resolves this unambiguously: `int` is a type name only where a type is expected (after `:` in a declaration or parameter list, or in a return type), and a call expression `int(...)` is always the intrinsic. The two namespaces are separate, so `let x: int = int("42");` is valid and the intrinsic name is reserved, exactly like `str` and `keys`.

### 3.5.1 Comparison and equality

The relational operators `<`, `<=`, `>`, and `>=` accept two numbers or two strings. Two strings are compared lexicographically by Unicode code point, which is the same ordering Python uses for `str`. The comparison is not locale-aware: `"Z"` sorts before `"a"`. Comparing a string with a number is a static type error.

The equality operators `==` and `!=` compare values structurally:

- Two lists are equal when they have the same length and equal elements.
- Two maps are equal when they have the same keys and equal values.
- Two records are equal when they have the same record type and equal field values, compared recursively into lists, maps, and nested records.
- Two records of different record types are never equal.
- A record and a map are never equal; comparing them is a static type error.

Equality is by value, so a record compares equal to a separate but identical record instance. A record that contains itself is equal to itself and does not hang the comparison.

### 3.6 Keyword presets

The canonical keyword set is English. An ASCII Sundanese preset (`--lang su`) maps `modul`, `impor`, `pungsi`, `pasang`, `tetep`, `balik`, `lamun`, `lain`, `salila`, `pikeun`, `wangun`, `coba`, `tewak`, `balang`, `eureun`, `tuluy`, plus `bener`, `salah`, `kosong`, and `citak` (print) onto canonical tokens. Both presets compile to the same IR.

## 4. Compiler architecture

```
.rcg source
  -> Lexer -> Parser / AST -> Imports resolved -> Static type checker
  -> RANCAGE-IR 0.2 -> selected backend -> artifact + metadata
```

The IR is the semantic boundary between the frontend and backends. Backends must document unsupported features and must not silently change language semantics.

### 4.1 RANCAGE-IR 0.2

IR is serialized as JSON in-memory. File container `.rcb` uses encrypted RCB3 envelope (HMAC-SHA256 integrity + keystream encryption, stdlib-only); legacy plain JSON `.rcb` (IR 0.1/0.2) remains readable for backward compatibility. Header:

```json
{
  "format": "RANCAGE-IR",
  "version": "0.2",
  "module": "main",
  "entry": "main",
  "records": {},
  "functions": {}
}
```

Each function declares `params`, `param_types`, `return_type`, and a flat list of stack instructions. `records` maps names to ordered `fields` with names and types. Instructions are arrays whose first element is an opcode. The VM validates header, opcode allowlist, operand arity, jump targets, call arities, record schemas, field permutations, and constant bounds before executing any instruction.

IR 0.1 is accepted for backward compatibility; 0.2 adds records, collections, nullable types, and error handling. `version` is independent of the package version. `.rcb` RCB3 is an integrity-protected, encrypted development container; tampered bytes are rejected before execution. It is not a stable cross-version ABI or a hardened secret vault (a client with runtime access can still inspect the executing process).

### 4.2 Backend status

Statuses below match `cage targets`. A planned target is not supported.

| Backend | Intended targets | Status |
|---|---|---|
| `rancage-vm` | Development, tests, portable bytecode | Implemented, experimental |
| `wasm` | Browser / WASI-style server | Implemented, experimental; numeric/bool/control-flow subset only |
| `native` | x86-64, ARM64, RISC-V | Planned |
| `dotnet`, `jvm` | Managed environments | Planned |
| `javascript`, `lua`, `kotlin`, `swift`, `c` | Transpiler / interop targets | Planned |
| `engines`, `embedded` | Game engines, microcontrollers | Planned |

The WebAssembly emitter supports `int` (i64), `float` (f64), `bool` (i32), functions, `if/else`, `while`, `for`, `return`, arithmetic, comparisons, boolean operators, and `print` through host imports. Collections, records, strings, indexing, `try/catch`, and loop-control opcodes are explicitly rejected. Its existence does not establish mature cross-platform support.

## 5. Reference runtime

### 5.1 Value model

Host values are used under strict validation: Python `int` bounded to signed 64-bit, finite Python `float`, Python `bool`, Unicode `str`, `None` for null, `list` for `list[T]`, `dict` for `map[string, V]`, and a dedicated `RecordInstance` for nominal records (preventing confusion with maps and host-object injection).

### 5.2 Bounded execution

| Limit | Value |
|---|---|
| Instruction steps | 1,000,000 (overridable, see below) |
| Call depth | 128 (overridable, see below) |
| Collection size | 100,000 elements/entries |
| String length | 10_000_000 |
| Allocated units | 2,000,000 (overridable, see below) |
| Functions / record types | 10,000 each |
| Instructions per function | 1,000,000 |
| Value formatting depth | 32 (cycle-safe formatting) |

Limits are enforced by the VM, including allocation accounting for collection and string creation. Exceeding a limit raises a runtime error rather than continuing execution.

The three tunable values in the table are the built-in defaults for a standalone
source file. A project with a `rancage.toml` starts from its `[sandbox]` table
instead; see 5.2.1.

#### 5.2.1 Tunable limits

Three execution bounds are tunable: the instruction-step budget, the call depth, and the allocation budget. The built-in defaults above are never raised automatically; a program that needs a deeper stack must ask for it explicitly.

The effective value is resolved with this precedence:

    CLI flag  >  manifest [limits] table  >  manifest [sandbox] table  >  built-in default

The CLI flags are `--max-steps N`, `--max-depth N`, and `--max-allocated-units N`, accepted by `cage run` (and by `cage repl` for `--max-steps` only). They are silent knobs: a normal run prints nothing extra.

The optional `[limits]` table in `rancage.toml` sets the same three keys:

```toml
[limits]
max_steps = 5000000
max_depth = 4096
max_allocated_units = 8000000
```

A key omitted from `[limits]` keeps the value from the project's `[sandbox]` table. A key omitted from both keeps the built-in default. The `[sandbox]` table's own defaults are 100,000 steps, depth 64, and 16,384 allocated units, so a manifest project is stricter than a standalone file unless it sets these keys. A key set in `[limits]` overrides the same key in `[sandbox]`.

A CLI flag value must be a positive ASCII base-10 integer. Zero, a negative value, `+5`, a float such as `1.5`, `1_000`, `0x10`, an empty string, and non-ASCII digits are all rejected rather than clamped, so a limit can never be disabled by accident. A malformed CLI flag is a usage error that exits with status 2 and does not run the program.

A `[limits]` value is parsed as a TOML integer, so TOML integer syntax applies: `0x10` (16) and `1_000` (1000) are valid TOML integers and are accepted. A value that is not a positive integer, or a non-integer TOML type, is a load error that exits with status 1 and names the offending key. An unknown `[limits]` key is also a load error. Otherwise the CLI exit status is the value returned by `main` (0 for a normal success); compile, configuration/manifest, runtime, and resource-limit failures exit with status 1.

Implementation note for the reference runtimes: the JavaScript runtime clamps a requested depth limit to 1,024. The Python VM runs on the interpreter stack, so Python's own recursion limit (about 1,000 frames) can fire before a larger VM depth limit is reached.

The limits that are *not* listed above remain fixed: collection size, string length, function count, instructions per function, and formatting depth are not tunable.

### 5.3 Standard library policy

The current standard library is the intrinsic set in §3.5 only. There is no filesystem, network, process, reflection, dynamic library, or native FFI operation. Future capabilities will be capability-oriented: programs receive only the host APIs and permissions they need, with documented failure modes.

## 6. Security model

RANCAGE aims to reduce unauthorized modification, casual source recovery, and tampering. It does not promise that client-side software cannot be reverse engineered by an analyst controlling the device.

Implemented controls:

- No `eval`, `exec`, `pickle`, or dynamic imports in the VM.
- Pre-execution validation of IR structure, opcodes, arities, targets, schemas, and constants.
- Static type checking before code generation.
- Instruction, call-depth, allocation, collection, and string budgets.
- No host filesystem, network, process, or native-call opcodes.
- Dedicated record objects to avoid host attribute injection.

These controls suit a learning/reference implementation, not a security certification. `.rcb` files use the encrypted RCB3 envelope (keystream encryption plus an HMAC-SHA256 tag), so a byte edit is rejected at load time. Legacy plain JSON `.rcb` is still accepted and remains readable and editable. Because a client that runs the VM holds the key, RCB3 provides casual-inspection confidentiality and tamper detection, not an absolute secret vault. There is no obfuscation, sandbox certification, or anti-tamper system beyond that envelope.

Planned controls (not implemented): reproducible-build checks, optional separately versioned obfuscation, integrity and anti-tamper signals, SBOM, signed artifacts, and vulnerability reporting.

Secret management guidance: do not embed private keys or authoritative business logic in distributed client programs; keep confidential logic server-side.

## 7. Compatibility and conformance

- `v0.1.0` is frozen. Changes to its semantics or to the IR schema require a separately reviewed, versioned proposal and owner approval.
- The reference VM accepts IR versions 0.1 and 0.2; other versions are rejected.
- Each release must include lexer/parser tests, positive and negative type tests, VM/backend conformance tests, example output tests, per-backend feature declarations, and a backward-compatibility statement.
- Current verification: 385 unit and integration tests under `tests/`, run with `PYTHONPATH=src python -m unittest discover -s tests -v` (or `run-tests.cmd` on Windows). The 69-case conformance corpus runs with `python tests/conformance/run_conformance.py`.

## 8. Versioning

- `0.x`: pre-stable; syntax and IR may change between releases.
- `1.0`: requires a published specification, stable core semantics, a conformance suite, a backend support policy, and documented compatibility commitments.
- Implementation version, language version, and IR version are numbered independently.

## 9. Current implementation boundary

The repository implements a Python 3.10+ standard-library reference compiler, IR, bounded VM, CLI, REPL, experimental WebAssembly emitter, and Windows standalone packaging scripts. Python remains the canonical implementation language; the compiler and reference runtime depend on it.

Not claimed: self-hosting, native machine-code output, Android APK/AAB, iOS applications, production-grade WebAssembly, Roblox Luau, engine projects, or a hardened sandbox. Planned backends are roadmap items until their own conformance tests pass.
