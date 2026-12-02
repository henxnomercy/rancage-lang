# Self-Hosting Feasibility Audit — RANCAGE

**Date:** 2026-11-16  
**Requested by:** project owner  
**Scope:** Analyze whether RANCAGE 0.1 can host its own compiler, identify missing
capabilities, define a staged roadmap, and recommend the first implementation task.  
**Status:** proposal only — no implementation files created or modified.

**Update (2026-12-02):** the capability inventory and Stage 3 criteria were
refreshed against 0.2.0a1. The staged roadmap in section 5 still records the
original 0.1 plan; Stages 0 and 1 have since landed.

## 1. Current state

Canonical implementation lives in `../../../src/rancage/` (Python 3.10+):

- [`lexer.py`](../../../src/rancage/lexer.py) — tokenizer with line/column tracking
- [`parser.py`](../../../src/rancage/parser.py) — recursive-descent + precedence-climbing
- [`ast.py`](../../../src/rancage/ast.py) — dataclass AST nodes
- [`typesys.py`](../../../src/rancage/typesys.py) — static type checker
- [`compiler.py`](../../../src/rancage/compiler.py) — AST → RANCAGE-IR bytecode
- [`vm.py`](../../../src/rancage/vm.py) — bounded stack VM, JSON `.rcb` loader
- [`cli.py`](../../../src/rancage/cli.py) — `check` / `build` / `run` / `targets`

Language baseline is RANCAGE 0.1 ([`../../../SPEC.md`](../../../SPEC.md) §3). The published `v0.1.0`
tag is frozen. All existing tests must keep passing.

## 2. RANCAGE 0.1 capability inventory

What the language actually provides, from ../../../SPEC.md §3 and the executable parser:

| Capability | Available? | Notes |
|---|---|---|
| Scalar types | yes | `int`, `float`, `bool`, `string`, `void` |
| Functions | yes | typed params + return, module-level only |
| Variables | yes | `let`, immutable `const`, assignment |
| Control flow | yes | `if/else`, `while`, `for`, `break`/`continue`, `return` |
| Operators | yes | arithmetic, comparison, equality, `&&`, `||`, unary `!`/`-` |
| `print(value)` | yes | only built-in |
| Comments | yes | `//`, `/* ... */` |
| Strings | partial | literals, `+` concat, indexing, `len`, `slice`, `ord`/`chr`; **no split, no format, no regex** |
| Collections | partial | lists and string-keyed maps exist; **no tuples, no sets** |
| Records/structs/classes | yes | user-defined records with named fields |
| Enums/algebraic types | **no** | none |
| Pattern matching | **no** | none |
| Exceptions/errors | partial | `try`/`catch` and `throw` exist; there is no error type or error propagation |
| File I/O | **no** | no `read_file`, `write_file`, no stdlib |
| Command-line args | **no** | none |
| Dynamic dispatch | **no** | no function pointers, no closures, no higher-order functions |
| Recursion | yes | but bounded by the VM call-depth limit (tunable, see SPEC.md 5.2.1) |
| String comparison | yes | `==`, `!=`, and the ordering operators `<`, `<=`, `>`, `>=` |
| Int/float conversion | yes | explicit `int(x)`; `str(x)` formats a scalar; no implicit conversion |
| Modules/imports | yes | `import` across files; no package system |

## 3. What a self-hosted compiler needs vs what 0.1 has

Mapping each compiler component to its language requirements:

| Compiler component | Required capabilities | RANCAGE 0.1 support |
|---|---|---|
| Lexer | char-by-char access, string indexing, mutable buffers, char classification | **present**: string indexing, `len` on strings, `ord`/`chr` for code points; mutable buffers still missing |
| Parser | recursive AST construction, token lists, backtracking | **present**: lists, records, and recursive data structures exist |
| AST | sum types / tagged unions, records with named fields | **partial**: records with named fields exist; there is no tagged-union / sum type |
| Type checker | symbol tables, scopes, sets, maps | **partial**: maps and lists exist; there is no `set` type, and nested scopes are not a data type |
| Compiler (IR emit) | mutable instruction lists, patching jump targets | **partial**: lists and index assignment exist, so an instruction buffer can be built and patched; there is no JSON emit |
| VM | stack, locals map, instruction fetch, arithmetic | **partial**: arithmetic, control flow, lists, maps, records, and strings exist; no JSON parse/emit and no file read |
| CLI driver | file read/write, argv, exit codes | **missing**: no file I/O and no argv; a program can only set its exit status by returning from `main` |
| Bytecode format | JSON serialization/deserialization | **missing**: no JSON parse/emit; a bytecode reader/writer must be built from the collection primitives |

**Verdict:** RANCAGE 0.1 cannot express any non-trivial part of its own compiler.
The gap is not incremental — the language still lacks the fundamental data-model
primitives (a tagged union, JSON, I/O) that a compiler is built from. The
collection and record primitives this audit originally listed as missing have
since landed, so the remaining blockers are narrower but still real.

## 4. Three distinct self-hosting interpretations

The owner's request ("write the RANCAGE compiler in RANCAGE itself, then
bootstrap") conflates three different achievements. They must be separated:

1. **Self-hosted compiler on the Python reference VM.** A RANCAGE-source
   compiler that is compiled to RANCAGE-IR by the Python compiler, then executed
   by the Python reference VM. End users still need the Python-bundled VM
   executable. This is "RANCAGE-written, Python-run."

2. **Self-hosted compiler + self-hosted VM.** Same as (1), plus a VM written in
   RANCAGE, so the whole toolchain is RANCAGE source. Still requires a host VM
   to run the first bootstrap.

3. **Fully independent self-hosted toolchain.** A RANCAGE compiler that emits
   native machine code (or another self-contained target) with no Python in the
   loop at all. Requires a native backend, which is explicitly **not** implemented
   in 0.1 (see the README "Current Implementation" section and
   `src/rancage/targets.py`).

Interpretation (1) is the realistic first milestone. (2) is a stretch goal after
the language matures. (3) is blocked on a native backend and is out of scope for
this audit.

## 5. Smallest staged language-feature roadmap to self-hosting

Each stage is independently testable and gated by the project's release rule:
"a planned target is not supported until it builds and passes tests."

### Stage 0 — Foundation primitives (prerequisite for everything)

Add to the language, behind an explicit version bump (RANCAGE 0.2):

- String indexing (`s[i]`), `len(s)`, char-to-int / int-to-char, substring/slice
- Dynamic arrays (`list[T]`) with push, pop, indexing, length
- Mutable maps (`map[K,V]`) with get/set/contains
- Records / structs with named fields (and enums later)

Acceptance criteria:
- Golden-output tests for each primitive in `tests/`
- No regression in the existing test suite
- ../../../SPEC.md updated to match the executable parser

### Stage 1 — Compiler data model in RANCAGE

Express AST nodes as records, token stream as array, symbol table as map.

Acceptance criteria:
- A `.cage` program can build and traverse a small AST of records
- Unit tests construct an AST node, mutate a field, and print it

### Stage 2 — Lexer + parser in RANCAGE

Implement `tokenize` and `parse` over the Stage 0 primitives.

Acceptance criteria:
- The RANCAGE lexer+parser produces the same token stream / AST as the Python
  reference for `examples/*.cage`
- A conformance test compares RANCAGE-compiler output against Python-compiler
  output byte-for-byte on the three examples

### Stage 3 — Type checker + IR emitter in RANCAGE

Acceptance criteria:
- The RANCAGE type checker and IR emitter produce the same diagnostics and the
  same IR as the Python reference for the test corpus
- All existing tests still pass (Python reference remains canonical)
- New tests: RANCAGE compiler rejects the same error programs the Python one does

Note: `cage check` and `cage build` cannot themselves be driven by a
RANCAGE-written compiler yet. Those commands read a file and write a file, and
the language still has no file I/O, no argv, and no exit code beyond the value
returned from `main` (see the CLI driver row in section 3). The Stage 3 acceptance criteria are therefore
expressed as "same diagnostics, same IR" rather than as the CLI commands
working end to end.

### Stage 4 — VM in RANCAGE (optional, for interpretation 2)

Acceptance criteria:
- The RANCAGE VM runs `.rcb` files produced by Stage 3
- Execution budget and call-depth limits are honored

### Stage 5 — Bootstrap + native backend (interpretation 3, long-term)

Blocked on Stage 0–4 plus a native code generator. Not part of this audit's
near-term plan.

## 6. Architectural dependencies

- Stage 0 is a hard prerequisite for Stages 1–4; none of the compiler can be
  written without collections, string introspection, and records.
- The Python reference compiler must remain canonical during all stages
  (project rule). The RANCAGE compiler is a second implementation that must
  agree with the reference on a shared test corpus.
- The RANCAGE-IR JSON format must not change (project rule), so the RANCAGE
  compiler must emit the same IR schema as `compiler.py`.
- File I/O for the CLI driver needs a capability-gated host API. No
  standard-library capability design has been approved yet. The current
  security policy (SECURITY.md "Implemented defenses") has no language opcode
  for host filesystem access, so a new capability mechanism must be designed
  before Stage 3 can be a real CLI.

## 7. Risks

| Risk | Severity | Mitigation |
|---|---|---|
| Stage 0 changes language semantics / IR | high | Version-bump to 0.2; keep 0.1 frozen; no IR format change |
| Two implementations drift | high | Byte-for-byte conformance tests against Python reference |
| Capability-based stdlib not designed yet | medium | Block CLI stage until a standard-library capability design is approved |
| Scope creep toward native backend | medium | Interpretation (3) explicitly out of scope; separate proposal |
| Breaking the 16-test suite | high | Every stage runs `run-tests.cmd` before merge |
| Owner expectation mismatch | high | This audit must be approved before any code is written |

## 8. Recommended first implementation task

**Do not write any RANCAGE compiler code yet.** The smallest approved next step
is:

> Draft a RANCAGE 0.2 language proposal adding Stage 0 primitives (string
> indexing/length, dynamic arrays, maps, records), with ../../../SPEC.md changes,
> reference tests, and a decision on whether the IR format stays 0.1.

That proposal is a documentation + test task, not a compiler task, and it
respects the constraint that `../../../src/rancage/` stays untouched until the owner
approves.

## 9. Conclusion

RANCAGE 0.1 is not self-hostable. It lacks every data-model primitive a compiler
needs. The honest path is a staged language evolution (Stages 0–4), keeping the
Python reference compiler canonical at every step, with interpretation (1) —
"self-hosted compiler running on the Python reference VM" — as the first
achievable milestone. No code should be written until the owner approves this
audit and the Stage 0 proposal.
