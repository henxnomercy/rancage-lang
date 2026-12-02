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
| LT | - | binary | numeric comparison |
| LE | - | binary | numeric comparison |
| GT | - | binary | numeric comparison |
| GE | - | binary | numeric comparison |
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
| SETUP_TRY | target |
| POP_TRY | - |
| THROW | - |
| BREAK | target |
| CONTINUE | target |

## 4. Intrinsic Contract

| Name | Arity | Return | Notes |
|------|-------|--------|-------|
| print | 1 | nil | Output with newline |
| len | 1 | int | Length |
| push | 2 | nil | Append |
| pop | 1 | any | Remove last |
| ord | 1 | int | Char → code point |
| chr | 1 | str | Code point → char |
| slice | 3 | any | Substring/sublist |
| map_has | 2 | bool | Key exists |
| map_remove | 2 | any | Remove key |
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
- Max length 1,000,000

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
| MAX_STRING_LENGTH | 1,000,000 | RESOURCE_LIMIT |
| MAX_FUNCTIONS | 10,000 | IR_FORMAT_ERROR |
| MAX_INSTRUCTIONS_PER_FN | 1,000,000 | IR_FORMAT_ERROR |
| MAX_ALLOCATED_UNITS | 2,000,000 | RESOURCE_LIMIT |
| MAX_FORMAT_DEPTH | 32 | OK (runtime) |

## 7. Known Deviations (V0 Findings)

See `RECONCILIATION.md` for full reconciliation against SPEC.md and architecture docs.

---

**Motto:** Evidence before claims.
