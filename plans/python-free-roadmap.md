# Roadmap: Lepas dari Python

**Status:** usulan Lead, butuh keputusan owner. Melengkapi `rancage-vm-transition.md` (V0 selesai).
**Prinsip:** Correctness before replacement. Conformance before optimization. Evidence before claims.

## Kondisi sekarang (bukti)

- Compiler + VM referensi: Python (`src/rancage/`).
- Self-hosted toolchain dalam `.rcg`: `selfhost/src/{lexer,parser,ir,vm}.rcg`; dijalankan lewat `gate.py` (butuh Python).
- Gate S6: `S6 PASS cases=85 pass=85 disagree=0` (branch `stage1-s6`).
- JS runtime: `tools/node-wasm/*.mjs` (research, parity harness ada).
- WASM backend: `src/rancage/wasm_backend.py` (subset numerik).
- Distribusi Windows: PyInstaller `--onefile` (masih membundel Python).

## Dua sumur (harus dipisah)

- **Sumur A — Runtime (VM):** yang mengeksekusi IR.
- **Sumur B — Compiler:** lexer/parser/typecheck/codegen.

Sumur A dulu. IR (RANCAGE-IR 0.2) adalah batas stabil; jangan diubah selama transisi.

## Fase

### F1 — Runtime kedua yang lolos konformans (Sumur A)
- **Owner:** Builder (VM) + QA (parity). Bahasa: keputusan owner.
- **Kandidat:** JS (`tools/node-wasm/core.mjs`) sudah ada → jadikan runtime pertama yang diuji penuh.
- **File:** `tools/node-wasm/*.mjs` (Research), `tests/conformance/**` (QA).
- **Terima:** 69/69 konformans + 85/85 S6 + 7/7 node test, `disagree=0`.
- **Gate:** `py -3 tests/conformance/run_conformance.py`, `node tools/node-wasm/test_node_wasm.mjs`.
- **Dep:** F0 (S6) selesai. Tidak ada perubahan IR.

### F2 — Bootstrap compiler `.rcg` mandiri (Sumur B)
- **Owner:** Builder.
- **File:** `selfhost/src/{lexer,parser,ir}.rcg` (+ `vm.rcg`).
- **Terima:** `vm.rcg` meng-compile & menjalankan program contoh tanpa Python; `selfhost` bisa meng-compile dirinya (self-hosting penuh).
- **Gate:** `py -3 selfhost/gate.py --stage S6` tetap hijau sebagai oracle selama transisi.
- **Dep:** F1 (runtime non-Python stabil untuk menjalankan `.rcg`).

### F3 — Runtime produksi non-Python (Sumur A lanjut)
- **Owner:** Research (JS runtime) + QA.
- **File:** `tools/node-wasm/**`.
- **Terima:** runtime JS/lain setara Python VM pada seluruh korpus + limits; jadi default `cage run --target <baru>`.
- **Gate:** parity harness `agree=N`, node test hijau.
- **Dep:** F2.

### F4 — Distribusi tanpa interpreter Python
- **Owner:** Builder (build script) + QA (smoke test).
- **File:** `build-windows.ps1`, `cage_entry.py`, `docs/project/README-STANDALONE.md`.
- **Terima:** artifact standalone tidak membundel `pythoncore`; smoke test `--version` + `run hello.cage` lulus.
- **Gate:** build script end-to-end hijau.
- **Dep:** F3 (runtime produksi) + F2 (compiler mandiri).

## Keputusan owner yang dibutuhkan
1. Bahasa runtime F1/F3 (JS reuse vs native baru).
2. Jadwal tiap fase.
3. Alokasi dual-VM maintenance selama transisi.
4. Apakah typed IR jadi prasyarat (RPR-PROPOSAL §8.2).

## Yang TIDAK boleh berubah
- IR version / opcode / error category selama F1–F3.
- Stage 0 baseline: `Ran 400 tests OK`, `69 conformance passed`, `7 node tests pass`.
- Aturan git: hanya Lead commit setelah owner setuju; tidak push/release.