# WP-02 — BUILD IDENTITY & ARTIFACT PROVENANCE
# Design & Specification — APPROVED FOR IMPLEMENTATION
# Repo: F:/Project/RANCAGE | Branch: stage1-s6 | HEAD: 32391ff
# Version: RANCAGE 0.2.0a1 (MUST remain unchanged) | IR: RANCAGE-IR 0.2 (MUST remain unchanged)

## 1. Tujuan dan Ruang Lingkup

**Tujuan:** Membuat spesifikasi desain untuk build identity dan artifact provenance agar setiap distribusi RANCAGE dapat:
- diidentifikasi secara unik (UUID v4 build ID, timestamp, source commit),
- dicek integritasnya (SHA-256 hash),
- ditelusuri dari artifact kembali ke source (traceability),
- diverifikasi sebelum dieksekusi oleh pengguna.

**Ruang lingkup (WP-02):**
- Arsitektur build identity
- Model provenance artifact
- Spesifikasi metadata compiler & toolchain
- Desain traceability source → artifact
- Strategi verifikasi artifact
- Evaluasi feasibilitas reproducible build (ditunda ke Stage 1+)
- Model ancaman keamanan
- Kriteria terima & strategi tes

**Batasan kaku (dipatuhi):**
- Tidak ada perubahan versi (0.2.0a1 tetap, IR 0.2 tetap).
- Tidak ada perubahan source compiler/VM (`src/rancage/`, `selfhost/`).
- Tidak ada penambahan dependency.
- Tidak ada operasi Git (commit, push, tag, checkout, reset, merge, rebase).
- Tidak ada deployment.
- Tidak ada reproducible build (ditunda Stage 1+).
- Tidak ada code signing (future phase).

**Artifact referensi yang sudah ada:**
- `build-windows.ps1`: PyInstaller `--onedir` dan `--onefile`, entry point `cage_entry.py` → `rancage.cli.main`, output `dist/cage-windows-x64.exe` + `dist/cage-windows-x64.zip` + `dist/SHA256SUMS.txt`, smoke-test `--version` dan `run hello.cage`, lisensi pihak ketiga dicopy ke paket.
- `cage-windows-x64.exe` (7.2 MB, SHA256 `D60D078DE5FD6B9C2DAD0A99158EAD917905AA55C2562E95E1E20DC35D8F173A`).
- `cage_entry.py` (PyInstaller entry point).
- `pyproject.toml`, `requirements-build.txt`, `DEPENDENCIES.md`.

---

## 2. Asumsi Dasar

- Build artifacts dihasilkan melalui `build-windows.ps1` (PyInstaller).
- Semua artifact adalah **non-native**: PyInstaller bundel interpreter Python (lihat `DEPENDENCIES.md`).
- RANCAGE IR (`RANCAGE-IR` versi `0.2`) adalah batas stabil antar compiler dan VM.
- Build dilakukan di mesin pengembang lokal; belum ada CI/CD remote build.

---

## 3. Arsitektur Build Identity

### 3.1 Komponen Build Identity (Build-Level)

| Field | Sumber | Contoh | Catatan |
|---|---|---|---|
| `build_id` | **UUID v4** (primary, unik per build) | `550e8400-e29b-41d4-a716-446655440000` | Setiap build invocation mendapat UUID v4 baru |
| `build_timestamp` | Waktu build UTC | `2026-12-05T19:20:00Z` | ISO 8601, terpisah dari build_id |
| `source_commit` | Git commit SHA penuh | `32391ff9a41ed99dbf9d5555bc80f9d2c839309d` | Read-only dari Git; null jika tidak tersedia |
| `source_branch` | Nama branch saat build | `stage1-s6` | Read-only dari Git; null jika tidak tersedia |
| `source_dirty` | Boolean: working tree ada perubahan uncommitted | `false` | Wajib; jika dirty, artifact **tidak boleh** diklaim dari clean commit |
| `source_diff_hash` | SHA-256 atas diff lokal | `sha256:...` atau `null` | Hanya jika `source_dirty=true`; null jika clean |
| `source_tree_hash` | SHA-256 atas daftar file source + hash | `sha256:...` | Snapshot lengkap (bagian 6) |
| `build_script_hash` | SHA-256 atas `build-windows.ps1` | `sha256:...` | Tangkap perubahan skrip build |
| `build_environment` | OS, Python, PyInstaller | `{os, python, pyinstaller}` | Lingkungan build |
| `build_command` | Perintah build | `powershell -File build-windows.ps1` | Traceability |
| `rancage_version` | `rancage.__version__` | `0.2.0a1` | Versi paket |
| `ir_version` | IR version | `0.2` | Batas compiler↔VM |

### 3.2 Aturan Source Commit Identity

1. Git read-only.
2. Dirty working tree: `source_dirty=true`, `source_diff_hash` diisi.
3. Jangan klaim clean commit jika dirty.
4. Staged + unstaged + untracked semua diwakili.
5. Commit tidak tersedia: `null` / `"unavailable"`.

### 3.3 Aturan UUID v4

1. `build_id` = UUID v4 unik per build.
2. `build_timestamp` terpisah.
3. Jangan derive dari timestamp.
4. Semua artifact share `build_id` yang sama.

---

## 4. Model Provenance Artifact

### 4.1 Build-Level vs Artifact-Level Metadata (Terpisah)

**Build-level (`BUILD-IDENTITY.json`):**
```json
{
  "build_id": "uuid-v4",
  "build_timestamp": "ISO-8601",
  "source_commit": "sha-or-null",
  "source_branch": "name-or-null",
  "source_dirty": false,
  "source_diff_hash": "sha256-or-null",
  "source_tree_hash": "sha256",
  "build_script_hash": "sha256",
  "build_environment": { "os": "...", "python": "...", "pyinstaller": "..." },
  "build_command": "...",
  "rancage_version": "0.2.0a1",
  "ir_version": "0.2"
}
```

**Artifact-level (`BUILD-PROVENANCE.json`):**
```json
{
  "build_id": "same-uuid",
  "artifacts": [
    { "path": "dist/cage-windows-x64.exe", "artifact_type": "exe", "platform": "windows-x64", "size_bytes": 7210137, "sha256": "..." },
    { "path": "dist/cage-windows-x64.zip", "artifact_type": "zip", "platform": "windows-x64", "size_bytes": "...", "sha256": "..." }
  ]
}
```

**Aturan:**
- Satu build → multiple artifacts.
- Setiap artifact refer ke `build_id` yang sama.
- `artifact_type` dan `platform` per-artifact, bukan global.

### 4.2 Penyimpanan
File di `dist/`, bukan di dalam `.exe` atau `.zip`.

---

## 5. Spesifikasi Metadata Compiler dan Toolchain

### 5.1 Metadata yang Sudah Ada (tidak diubah)
- `rancage/__init__.__version__` = `0.2.0a1`
- IR: `"format": "RANCAGE-IR"`, `"version": "0.2"`
- `cage_entry.py` → `rancage.cli.main`

### 5.2 Metadata Baru (dalam dokumen build, tidak di source)
- Build identity fields (bagian 3)
- Source snapshot (bagian 6)
- Lisensi pihak ketiga
- Konstanta batas VM efektif

---

## 6. Desain Traceability Source → Artifact

### 6.1 Cakupan Source Snapshot (Lengkap)

| Kategori | File/Path |
|---|---|
| Compiler & VM source | `src/rancage/` (semua `.py`) |
| Self-hosted toolchain | `selfhost/` (semua `.rcg`, `.py`) |
| Entry point | `cage_entry.py` |
| Build script | `build-windows.ps1` |
| Project config | `pyproject.toml` |
| Build dependencies | `requirements-build.txt` |
| Documentation | `DEPENDENCIES.md` |
| PyInstaller spec | `.spec` files jika ada |
| Custom hooks | PyInstaller hooks jika ada |
| License files | `LICENSE`, `THIRD-PARTY-NOTICES.md`, `licenses/` |
| Examples | `examples/` |

**Aturan:**
1. Relative paths + SHA-256.
2. Deterministic ordering (alphabetical).
3. Excluded files didokumentasikan.
4. Build inputs vs documentation-only dibedakan.
5. Traceability limitation: file-level, bukan byte-level dalam `.exe`.

---

## 7. Strategi Verifikasi Artifact

### 7.1 Lima Kategori Verifikasi

| Kategori | Status WP-02 |
|---|---|
| 1. Artifact integrity | Verified via SHA-256 |
| 2. Build identity consistency | Verified |
| 3. Source snapshot consistency | Verified |
| 4. License completeness | Verified |
| 5. Publisher authenticity | **NOT CRYPTOGRAPHICALLY VERIFIED** |

### 7.2 Urutan Verifikasi
1. Integrity check (SHA-256).
2. Build identity check.
3. Source snapshot check.
4. License check.
5. Smoke test (isolated environment, after integrity checks).

### 7.3 Limitasi
- SHA-256 = integrity, **bukan** authenticity.
- Unsigned metadata bukan independent trust anchor.
- No code signing in WP-02.

---

## 8. Evaluasi Feasibilitas Reproducible Build

**Keputusan Owner: DITUNDA ke Stage 1+.**

- Byte-identical build tidak dijamin (PyInstaller timestamp, ZIP ordering, path).
- Provenance consistency tercapai, byte-identical tidak.
- Complete provenance ≠ reproducibility.

---

## 9. Model Ancaman Keamanan

### 9.1 Integrity vs Authenticity vs Provenance

| Konsep | Definisi | WP-02 |
|---|---|---|
| Integrity | Isi cocok trusted hash | SHA-256 |
| Authenticity | Berasal dari authorized publisher | **NOT VERIFIED** |
| Provenance | Origin, inputs, process | JSON document |

### 9.2 Ancaman

| Ancaman | Severity | Mitigasi |
|---|---|---|
| Artifact ditampal | Tinggi | SHA-256 + trusted channel |
| Provenance palsu | Tinggi | External metadata + future signing |
| Build di mesin kompromi | Tinggi | Trusted build machine |
| Salah anggap native | Sedang | Explicit documentation |
| Hash lemah | Rendah | SHA-256 only |
| Lisensi hilang | Sedang | License manifest |

---

## 10. Kriteria Terima & Strategi Tes

### 10.1 Delapan Deliverables
1. Build identity architecture ✓
2. Artifact provenance model ✓
3. Compiler/toolchain metadata ✓
4. Source-to-artifact traceability ✓
5. Artifact verification strategy ✓
6. Reproducible build feasibility (deferred) ✓
7. Security threat model ✓
8. Acceptance criteria & test strategy ✓

### 10.2 Acceptance Criteria
- [x] All six corrections incorporated
- [x] UUID v4 build ID
- [x] Source commit + dirty-state metadata
- [x] Comprehensive source snapshot
- [x] Integrity/authenticity/provenance distinguished
- [x] Reproducible build deferred
- [x] Build-level/artifact-level separated
- [x] Output location `dist/`
- [x] Future code signing documented
- [x] Verification limitations explicit
- [x] Version `0.2.0a1` unchanged
- [x] IR `0.2` unchanged

---

## 11. Code Signing — Future Phase

- Purpose: publisher authenticity
- Targets: exe, provenance, manifest
- Key management, rotation, revocation
- **NOT** in WP-02

---

## 12. Output Structure

```
dist/
├── cage-windows-x64.exe
├── cage-windows-x64.zip
├── SHA256SUMS.txt
├── BUILD-IDENTITY.json
└── BUILD-PROVENANCE.json
```

**Metadata generation order:**
1. Build artifacts (.exe, .zip)
2. Calculate artifact hashes
3. Generate BUILD-IDENTITY.json
4. Generate BUILD-PROVENANCE.json

---

## 13. Keputusan Owner (Final)

| Decision | Choice |
|---|---|
| Specification | Approved |
| Reproducible build | Defer to Stage 1+ |
| Provenance storage | `dist/` |
| Code signing | Future phase |

---

## 14. Status

**WP-02: APPROVED — SPECIFICATION COMPLETE, IMPLEMENTATION IN PROGRESS.**

---
*Dokumen ini adalah spesifikasi yang disetujui owner untuk implementasi WP-02.*