# WP-02 — IMPLEMENTATION REPORT

**Build Identity & Artifact Provenance**
Repo: `F:/Project/RANCAGE` | Branch: `stage1-s6` | HEAD: `32391ff`
RANCAGE version: `0.2.0a1` (unchanged) | IR: `0.2` (unchanged)
Status: **IMPLEMENTED — VERIFICATION PASSED**

---

## 1. Implemented Features

| # | Feature | Where |
|---|---|---|
| 1 | UUID v4 `build_id` per invocation | `tools/build_metadata.py` |
| 2 | Build-level identity metadata | `dist/BUILD-IDENTITY.json` |
| 3 | Git source metadata (commit, branch, dirty, diff hash) — read-only | `tools/build_metadata.py::git_state` |
| 4 | Material build-input snapshot (154 files, SHA-256 each) | `dist/BUILD-PROVENANCE.json::source_snapshot` |
| 5 | Separate build-level vs per-artifact metadata | two JSON files |
| 6 | SHA-256 artifact integrity records | `dist/BUILD-PROVENANCE.json::artifacts` |
| 7 | `BUILD-IDENTITY.json` generation | `tools/build_metadata.py` |
| 8 | `BUILD-PROVENANCE.json` generation | `tools/build_metadata.py` |
| 9 | Integration into `build-windows.ps1` | after `SHA256SUMS.txt` |
| 10 | Output under `dist/` | `dist/` |
| 11 | Automated tests | `tests/test_wp02_metadata.py` |

## 2. Changed and Added Files

**Modified (authorized):**
- `build-windows.ps1` (+15 lines: invoke `tools/build_metadata.py` after hashing).

**Added:**
- `tools/build_metadata.py` — stdlib-only metadata generator.
- `tests/test_wp02_metadata.py` — 7 focused tests.
- `docs/audit/WP-02-BUILD-IDENTITY-PROVENANCE.md` — approved spec (restored).
- `docs/audit/WP-02-IMPLEMENTATION-REPORT.md` — this report.
- `dist/BUILD-IDENTITY.json`, `dist/BUILD-PROVENANCE.json` — generated metadata.

**Not touched:** `src/rancage/**`, `selfhost/**`, `pyproject.toml`, `requirements-build.txt`, `DEPENDENCIES.md`, `cage_entry.py`.

## 3. Build Output Inventory (`dist/`)

| File | Size (bytes) | SHA-256 |
|---|---|---|
| `cage-windows-x64.exe` | 7,210,137 | `d60d078de5fd6b9c2dad0a99158ead917905aa55c2562e95e1e20dc35d8f173a` |
| `cage-windows-x64.zip` | 14,124,864 | `c65f6401cf14f9a9cf8acc4b722e315c69c714f853b80c50036337c100a0b882` |
| `SHA256SUMS.txt` | — | (existing, unchanged) |
| `BUILD-IDENTITY.json` | — | build-level metadata |
| `BUILD-PROVENANCE.json` | — | per-artifact metadata |

Artifact hashes match `SHA256SUMS.txt` exactly.

## 4. Metadata Schema Verification

`BUILD-IDENTITY.json` fields: `build_id` (UUID v4), `build_timestamp` (ISO 8601 UTC), `source_commit`, `source_branch`, `source_dirty` (bool), `source_diff_hash` (SHA-256 or null), `source_tree_hash`, `build_script_hash`, `build_environment` {os, python, pyinstaller}, `build_command`, `rancage_version`, `ir_version`. ✓

`BUILD-PROVENANCE.json` fields: `build_id` (matches identity), `artifacts[]` {path, artifact_type∈{exe,zip}, platform, size_bytes, sha256}, `source_snapshot` {path→sha256}, `metadata_note` (integrity≠authenticity). ✓

## 5. SHA-256 Verification Results

- Artifact hashes recomputed and matched recorded values. ✓
- `source_tree_hash` recomputed from `source_snapshot` and matched. ✓
- `build_script_hash` matches `build-windows.ps1`. ✓

## 6. Test Results

```
✓ BUILD-IDENTITY.json schema OK
✓ BUILD-PROVENANCE.json schema OK (2 artifacts, 154 source files)
✓ build_id consistent across identity and provenance
✓ artifact SHA-256 hashes match
✓ source_tree_hash matches source_snapshot
✓ dirty state handling explicit
✓ Git metadata explicit (no silent invention)
ALL WP-02 METADATA TESTS PASSED
```

## 7. Security Limitations

- **Integrity ≠ Authenticity.** SHA-256 proves the artifact matches a reference hash; it does NOT prove who published it.
- **Unsigned, co-located metadata is not an independent trust anchor.** An attacker who replaces both the artifact and the metadata can produce a self-consistent but untrustworthy package.
- **Publisher authenticity is NOT verified** in WP-02. Code signing is deferred to a future phase.
- **Reproducible builds deferred** to Stage 1+; byte-identical output is not guaranteed.
- Smoke tests must run only in an isolated environment, after integrity checks.
- Missing Git metadata and dirty working trees are recorded explicitly (never silently reported as clean/complete).

## 8. Immutable Boundary Confirmation

- RANCAGE version `0.2.0a1` — **unchanged** (verified via `rancage.__version__`).
- IR version `0.2` — **unchanged** (no compiler/VM edits).
- `src/rancage/` — **unchanged** (git diff shows no changes).
- `selfhost/` — **unchanged**.
- Dependencies — **unchanged** (`pyproject.toml`, `requirements-build.txt` untouched).
- Code signing — **not implemented**.
- Reproducible builds — **not implemented** (deferred).
- Git mutations — **none** (no commit/push/tag/reset/rebase).
- Deployment — **none**.

`git status` confirms only `build-windows.ps1` modified; all other changes are new untracked files.

## 9. Known Issues and Remaining Work

- `pyinstaller` reports `unavailable` in `build_environment` because PyInstaller is not installed in this audit environment; on a real build host it will be populated (build-time-only dependency).
- Each metadata run generates a fresh `build_id` (correct: one build = one identity). Regenerating metadata without rebuilding artifacts produces a new identity for the same artifacts — acceptable, but for a real release the metadata should be generated once, immediately after the build, in the same `build-windows.ps1` invocation.
- Future phase: cryptographic code signing for publisher authenticity.
- Future phase (Stage 1+): reproducible-build feasibility experiment.

---

**Final status: IMPLEMENTED — VERIFICATION PASSED.**
All evidence above is reproducible with `py -3 tests/test_wp02_metadata.py` and `py -3 tools/build_metadata.py .`.