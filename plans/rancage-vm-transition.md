# RANCAGE VM Transition Plan

**Status:** V0 APPROVED; V1–V4 PROPOSED / NOT AUTHORIZED

## Background

RANCAGE currently uses a Python VM as the reference implementation. The IR (RANCAGE-IR 0.1/0.2) is the clean compiler/runtime boundary. This plan outlines a phased transition to reduce Python dependency.

## Axis Separation

**Runtime Dependency (Axis A):** The VM interpreter
**Compiler Dependency (Axis B):** The compiler toolchain (lexer, parser, type checker, compiler)

These MUST be addressed separately, Axis A first.

## V0 — Conformance Foundation (APPROVED, COMPLETE)

**Goal:** Establish runtime contract and conformance corpus against Python VM.

**Deliverables (DONE):**
- Runtime contract inventory (38 opcodes, 9 intrinsics, limits, value semantics)
- Reconciliation findings vs spec/docs
- 57 test cases (30 positive, 27 negative)
- Language-agnostic manifest with 6 error categories
- Python VM adapter + harness (stdlib-only)
- Documentation under `docs/conformance/`

**Result:** Foundation ready. Python VM confirmed as reference.

## V1 — Second VM Implementation (PROPOSED, NOT AUTHORIZED)

**Goal:** Implement a second VM in a new language, passing full corpus.

**Requirements:**
- Language TBD (Rust, Go, C, Zig, etc. — owner decision required)
- Must pass 100% of V0 corpus
- Must pass full 188-test existing suite
- No compiler changes

**Risks:**
- Oracle loss if Python VM not maintained during transition
- Implementation effort unknown

## V2 — Compiler Decoupling (PROPOSED, NOT AUTHORIZED)

**Goal:** Reduce Python dependency in compiler toolchain.

**Approach:**
- Either port compiler to new language
- Or use wasm target for compiler execution
- IR remains stable boundary

## V3 — WASM Integration (PROPOSED, NOT AUTHORIZED)

**Current State:** `wasm_backend.py` emits `.wasm` for numeric subset.

**Strategy A (Current):** IR → wasm codegen (compiler outputs wasm)
**Strategy B:** VM-in-WASM (runtime as wasm module)

V0 does NOT implement Strategy B.

## V4 — Standalone Distribution (PROPOSED, NOT AUTHORIZED)

**Goal:** Pure native/wasm distribution without Python interpreter.

**Notes:** DEPENDENCIES.md clarifies PyInstaller bundles Python, not a native rewrite.

## Ownership Decisions Required

1. V1 implementation language
2. V1 timeline
3. Resource allocation for dual-VM maintenance
4. Whether typed IR is prerequisite (RPR-PROPOSAL §8.2)

## V0 Completion Checklist

- [x] Runtime contract documented
- [x] Conformance corpus generated
- [x] Harness + adapter working
- [x] Reconciliation findings documented
- [x] 188 existing tests unchanged
- [x] No production code modified
- [x] Report delivered

**Next:** Owner review of V0 report → V1 authorization decision.

---

**Motto:** Correctness before replacement. Conformance before optimization. Evidence before claims.