# V0 Reconciliation: Python VM vs Specification

**Status:** DRAFT  
**Purpose:** Document differences between actual VM implementation and documented behavior

## 1. Opcode Count

| Source | Claim | Actual | Classification |
|--------|-------|--------|----------------|
| M0.5 §6 | "33-opcode set" | 38 opcodes | SPECIFICATION CONFLICT |

**Detail:** M0.5 states 33 opcodes. Actual: 23 base + 10 Stage 0 + 5 Stage 1 = 38.

## 2. Entry Point Parameter Validation

| Source | Claim | Actual | Classification |
|--------|-------|--------|----------------|
| M0.5 §6 | Entry takes zero arguments (checked at validation) | Runtime error (not validation) | UNDOCUMENTED / CONFLICT |

**Detail:** `_validate()` does NOT check that entry takes zero params. `run()` calls `_call(entry, [], 0)` which raises at runtime. Fixture `neg_027_entry_with_params` confirms this.

## 3. Division Semantics

| Source | Claim | Actual | Classification |
|--------|-------|--------|----------------|
| Spec implicit | DIV semantics unstated | True division (always float) | UNDOCUMENTED |

**Detail:** `7/2` → `3.5`, not `3`. Python VM uses true division. Future VMs must match this behavior.

## 4. Error Message Strings

| Source | Claim | Actual | Classification |
|--------|-------|--------|----------------|
| M0.5 §4.2 | "Ukuran koleksi melebihi batas maksimum (100000)" | "Batas kapasitas koleksi terlampaui" | UNDOCUMENTED |
| M0.5 §4.2 | "Panjang string melebihi batas maksimum (1000000)" | "Batas panjang string terlampaui" | UNDOCUMENTED |

**Detail:** M0.5 error messages do not match actual VM messages. This affects any VM relying on string matching rather than error categories.

## 5. AND/OR Short-Circuit

| Source | Claim | Actual | Classification |
|--------|-------|--------|----------------|
| Undocumented | Full operand evaluation | Bool-check short-circuit | UNDOCUMENTED |

**Detail:** `AND`/`OR` evaluate `_require_bool(a) and _require_bool(b)`. If `a` is falsy/non-bool type, `b` may not be bool-checked. Non-bool second operand not rejected when first determines result.

## 6. BREAK/CONTINUE Handler Management

| Source | Claim | Actual | Classification |
|--------|-------|--------|----------------|
| Undocumented | Auto-pop handlers | No auto-pop | UNDOCUMENTED |

**Detail:** BREAK/CONTINUE set `ip` but do NOT pop try handlers. Compiler must emit POP_TRY before BREAK/CONTINUE. RETURN does NOT auto-pop either.

## 7. MAX_ALLOCATED_UNITS Clarification

| Source | Claim | Actual | Classification |
|--------|-------|--------|----------------|
| Undocumented | Physical RAM/RSS | Deterministic logical accounting | DOCUMENTED |

**Detail:** Confirmed as deterministic logical allocation accounting, not physical memory measurement.

## 8. IR Format Support

| Source | Claim | Actual | Classification |
|--------|-------|--------|----------------|
| Spec §4.1 | IR 0.1 accepted | Confirmed working | CONFIRMED |
| Spec §4.1 | IR 0.2 current | Confirmed working | CONFIRMED |
| Spec §4.1 | Versions > 0.2 rejected | Confirmed | CONFIRMED |

## 9. Recommendations

1. Update M0.5 opcode count from 33 to 38
2. Document DIV true division semantics
3. Clarify entry params validation (runtime vs validation)
4. Standardize error message strings
5. Document AND/OR short-circuit behavior
6. Document BREAK/CONTINUE handler management

---

**Motto:** Evidence before claims.
