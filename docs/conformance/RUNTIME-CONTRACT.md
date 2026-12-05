# RANCAGE Runtime Contract (V0 DRAFT)

**Status:** DRAFT for V0 conformance work  
**Version:** 0.1  
**Audience:** VM implementers, harness designers, auditor

## 1. Scope

This document is the authoritative runtime contract under development for the RANCAGE VM transition. It captures the behavior of the Python reference VM as implemented, to be used as the conformance baseline for future VMs.

## 2. Stable Contract Elements

### 2.1 Error Categories

| Category | Phase | Description |
|----------|-------|-------------|
| `OK` | - | Success |
| `FILE_ERROR` | load | File/JSON read failure |
| `IR_FORMAT_ERROR` | validate | Invalid IR structure |
| `RUNTIME_ERROR` | execute | Runtime execution failure |
| `RESOURCE_LIMIT` | execute | Resource budget exceeded |
| `UNCAUGHT_THROW` | execute | User throw not caught |

### 2.2 Adapter Protocol

```
adapter <fixture.rcb> --result-file <out.json> [--max-steps N]
        [--max-depth N] [--max-allocated-units N]
```

Result JSON fields: `status`, `stdout`, `exit_code`, `error_phase`, `error_category`, `error_message`.

## 3. Opcode Contract Summary

### 3.1 Base Opcodes

| Opcode | Operand | Stack Effect | Validation |
|--------|---------|--------------|------------|
| PUSH | value | push | type/bounds checked |
| LOAD | name | push | name must exist |
| STORE | name | - | name must exist |
| POP | - | pop | stack depth checked |
| ADD | - | binary | types must be compatible |
| SUB | - | binary | int ops |
| MUL | - | binary | int ops |
| DIV | - | binary | true division |
| MOD | - | binary | int mod |
| EQ | - | binary | type-checked |
| NE | - | binary | type-checked |
| LT | - | binary | numeric or string comparison |
| LE | - | binary | numeric or string comparison |
| GT | - | binary | numeric or string comparison |
| GE | - | binary | numeric or string comparison |
| AND | - | binary | bool required |
| OR | - | binary | bool required |
| NOT | - | unary | bool required |
| NEG | - | unary | int required |
| JUMP | target | - | target in bounds |
| JUMP_IF_FALSE | target | - | target in bounds |
| CALL | target, argc | - | target must exist, arity match |
| RETURN | - | - | stack has value |

### 3.2 Collection Opcodes (Stage 0)

| Opcode | Behavior |
|--------|----------|
| MAKE_LIST | count, values... |
| LIST_GET | index |
| LIST_SET | index, value |
| MAKE_MAP | count, key-value pairs |
| MAP_GET | key |
| MAP_SET | key, value |
| MAKE_RECORD | type, fields... |
| GET_FIELD | field |
| SET_FIELD | field, value |
| STRING_GET | index |

### 3.3 Control Opcodes (Stage 1)

| Opcode | Behavior |
|--------|----------|
| SETUP_TRY | target (0 <= target <= len(code)) |
| POP_TRY | - |
| THROW | - |
| BREAK | target (0 <= target <= len(code)) |
| CONTINUE | target (0 <= target <= len(code)) |

The `target` of `SETUP_TRY`, `BREAK`, and `CONTINUE` is validated when the IR
is loaded, not only when the instruction executes. A target outside
`[0, len(code)]` is an `IR_FORMAT_ERROR`, so an unreachable instruction with a
bad target is still rejected. This matches the JavaScript runtime, which
applies the same bound at load time.

## 4. Intrinsic Contract

| Name | Arity | Return | Notes |
|------|-------|--------|-------|
| print | 1 | nil | Output with newline |
| len | 1 | int | Length |
| push | 2 | nil | Append |
| pop | 1 | any | Remove last |
| ord | 1 | int | Char → code point |
| chr | 1 | str | Code point → char |
| slice | 3 | str | Substring of a string |
| map_has | 2 | bool | Key exists |
| map_remove | 2 | bool | Remove key; true when it existed |
| str | 1 | str | Text form of a scalar (int/float/bool/string/null); same formatting as `print` |
| keys | 1 | list[str] | Map keys in insertion order; snapshot of the key list |
| int | 1 | int | Integer value of a scalar; float truncates toward zero, bool is 0/1, string is parsed as base-10 |

## 5. Runtime Value Semantics

### 5.1 Integers
- Signed 64-bit range: -2^63 to 2^63-1
- Overflow checked during arithmetic
- DIV returns float (true division)

### 5.2 Floats
- Must be finite (NaN/Inf rejected at validation)
- IEEE 754 representation

### 5.3 Strings
- Unicode, indexed by code point
- Max length 10_000_000

### 5.4 Collections
- Lists: mutable arrays
- Maps: string-keyed dictionaries
- Max size 100,000

### 5.5 Records
- Fixed fields, immutable type
- Mutable instances
- Equality is by value: two records of the same type are equal when their fields
  are equal, compared recursively into lists, maps, and nested records
- Records of different types are never equal; a record is never equal to a map

### 5.6 Formatting
- Nested collections: `[a, b]`
- Records: `Name {'field': value}`
- Cycles: `<cycle>`
- Max depth: 32
- `str(x)` uses this same formatter, so `print(str(x))` and `print(x)` agree
  for `int`, `float`, `bool`, `string`, and `null`

### 5.7 Comparison and equality
- `<`, `<=`, `>`, `>=` accept two numbers or two strings
- Strings compare lexicographically by Unicode code point (Python `str` order),
  not by locale collation
- `==` and `!=` compare lists, maps, and records structurally, by value
- A record compared against a map is a static type error; the VM has no
  representation for that comparison
- `int(x)` truncates floats toward zero, maps bool to 0/1, and parses a string
  as a base-10 integer with an optional sign and surrounding whitespace;
  anything else is a runtime error naming the value

## 6. Resource Limits

| Constant | Value | Error Category |
|----------|-------|----------------|
| MAX_STEPS | 1,000,000 | RESOURCE_LIMIT |
| MAX_DEPTH | 128 | RESOURCE_LIMIT |
| MAX_COLLECTION_SIZE | 100,000 | RESOURCE_LIMIT |
| MAX_STRING_LENGTH | 10,000,000 | RESOURCE_LIMIT |
| MAX_FUNCTIONS | 10,000 | IR_FORMAT_ERROR |
| MAX_INSTRUCTIONS_PER_FN | 1,000,000 | IR_FORMAT_ERROR |
| MAX_ALLOCATED_UNITS | 2,000,000 | RESOURCE_LIMIT |
| MAX_FORMAT_DEPTH | 32 | OK (runtime) |

### 6.1 Tunable limits

`MAX_STEPS`, `MAX_DEPTH`, and `MAX_ALLOCATED_UNITS` are the tunable execution
bounds. The values in the table above are the built-in defaults for a standalone
source file. The Python VM accepts overrides as constructor arguments, and the
CLI exposes them as `--max-steps`, `--max-depth`, and `--max-allocated-units` on
`cage run`; `cage repl` accepts only `--max-steps`.

The resolution order is:

    CLI flag  >  manifest [limits] table  >  manifest [sandbox] table  >  built-in default

A project manifest's `[sandbox]` table is the base for that project; its own
defaults are 100,000 steps, depth 64, and 16,384 allocated units, so a manifest
project is stricter than a standalone file unless it sets those keys. A key
omitted from `[limits]` keeps the `[sandbox]` value.

A CLI flag value must be a positive ASCII base-10 integer. Zero, negative
values, `+5`, floats such as `1.5`, `1_000`, `0x10`, an empty string, and
non-ASCII digits are rejected rather than clamped. A malformed CLI flag exits
with status 2 and does not run the program.

A `[limits]` value is parsed as a TOML integer, so TOML integer syntax applies:
`0x10` (16) and `1_000` (1000) are valid TOML integers and are accepted. A
value that is not a positive integer, or a non-integer TOML type, is a load
error that exits with status 1 and names the offending key; an unknown
`[limits]` key is also a load error.

The limits not listed in the table above are fixed in both runtimes.

One implementation caveat: the Python VM executes on the interpreter stack, so
Python's own recursion limit (about 1,000 frames) can fire before a larger
`MAX_DEPTH` is reached. The JavaScript runtime instead clamps a requested depth
to `MAX_DEPTH_CEILING` (1,024).

### 6.2 JS-only hardening caps

These caps exist only in the JavaScript runtime (`tools/node-wasm/core.mjs`).
The Python VM has no equivalent limit, so a program can run further under the
Python VM than under the JS runtime.

| Constant | Value | Error Category | Present in Python VM |
|----------|-------|----------------|----------------------|
| MAX_TOTAL_INSTRUCTIONS | 2,000,000 | IR_FORMAT_ERROR | No |
| MAX_DEPTH_CEILING | 1,024 | RESOURCE_LIMIT | No |
| MAX_IR_BYTES | 16,777,216 (16 MiB) | IR_FORMAT_ERROR | No |

`MAX_DEPTH_CEILING` caps the depth a caller may request: a request above 1,024
is clamped to 1,024. `MAX_TOTAL_INSTRUCTIONS` bounds the sum of all function
bodies in one IR module. `MAX_IR_BYTES` bounds the size of an IR module that
the JS runtime will load.

## 7. Diagnostic dumps (`dump-ast`, `dump-ir`)

`cage dump-ast FILE` writes one canonical JSON document of the parsed AST to
stdout and exits 0; `cage dump-ir FILE` does the same for the compiled IR. Both
accept the same target and `--lang`/`--preset` options as `cage check`, and on a
lex, parse, type, or import error they print the same stderr text and exit code
(1) as `cage check`.

Their purpose is structural comparison: a future frontend written in RANCAGE can
be diffed against the Python reference node by node and instruction by
instruction. They are not a stable public format, and programs must not depend on
the exact shape; the AST field set may grow. The IR dump is the same RANCAGE-IR
schema the VM loads, which makes it useful for backend and VM debugging, but its
JSON text is not part of the language contract either.

Encoding is UTF-8 without a BOM, with keys sorted, compact separators (`,` and
`:` with no spaces), and a trailing newline. Every AST node carries a `span` with
`line`, `column`, `end_line`, and `end_column`. Integer literals have no decimal
point; float literals always do. Non-ASCII string content is escaped.

## 8. Known Deviations (V0 Findings)

See `RECONCILIATION.md` for full reconciliation against SPEC.md and architecture docs.

---

**Motto:** Evidence before claims.
