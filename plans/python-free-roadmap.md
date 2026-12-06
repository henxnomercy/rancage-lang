# Roadmap: Lepas dari Python

**Status:** F1, F2, F4 SELESAI (bukti di bawah). F3 sebagian (parity hijau, belum jadi default). Sisa: F3-default + F5 lepas dari Go, butuh keputusan owner.
**Prinsip:** Correctness before replacement. Conformance before optimization. Evidence before claims.

## Kondisi sekarang (bukti)

- Compiler + VM referensi: Python (`src/rancage/`). Masih jadi oracle, bukan lagi satu-satunya jalur.
- Self-host toolchain `.rcg`: `selfhost/src/{lexer,parser,ir,vm}.rcg`; gate S3–S6 semua hijau.
- Gate: `S3 PASS ast_equal=16`, `S4 PASS ir_equal=16 neg_agree=4`, `S5 PASS self_ir_equal=yes`, `S6 PASS cases=85 pass=85 disagree=0`.
- **Compiler dibekukan jadi IR**: `selfhost/compiler-ir.json` (200 fungsi, 268.924 byte) lewat `py -3 tools/freeze_compiler.py`. `--verify` PASS: en + su + `examples/hello.rcg` cocok byte-for-byte dengan oracle.
- **Runtime native tanpa Python**: `tools/go-vm/cage.exe` (Go, statis, compiler beku ter-embed). Jalur `run` / `check` / `dump-ir` tanpa Python sama sekali.
- Bukti ujung-ke-ujung: `py -3 tools/verify_standalone.py` → `STANDALONE PASS cases=32 match=32 disagree=0` (16 sumber x {dump-ir, run}, termasuk kode keluar rc=61/rc=1/rc=2).
- Paritas runtime Go: `GO PARITY cases=85 pass=85 disagree=0 manifest_ok=85`.
- Baseline Stage 0 utuh: `Ran 438 tests OK`, `Conformance: 85 passed, 0 failed`, node test `fail 0`.
- Build standalone: `build-standalone.ps1` (freeze + verify + go test + build + smoke + ZIP + cek tanpa file Python).
- JS runtime: `tools/node-wasm/*.mjs` (riset, parity harness ada). WASM backend: subset numerik saja.
- Distribusi lama: `build-windows.ps1` PyInstaller `--onefile` (masih membundel Python; jujur soal itu).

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
- **STATUS SELESAI,** lewat Go bukan JS: `tools/go-vm/` → `GO PARITY cases=85 pass=85 disagree=0 manifest_ok=85`, `go test ./...` ok. JS tetap jalur riset.

### F2 — Bootstrap compiler `.rcg` mandiri (Sumur B)
- **Owner:** Builder.
- **File:** `selfhost/src/{lexer,parser,ir}.rcg` (+ `vm.rcg`).
- **Terima:** `vm.rcg` meng-compile & menjalankan program contoh tanpa Python; `selfhost` bisa meng-compile dirinya (self-hosting penuh).
- **Gate:** `py -3 selfhost/gate.py --stage S6` tetap hijau sebagai oracle selama transisi.
- **Dep:** F1 (runtime non-Python stabil untuk menjalankan `.rcg`).
- **STATUS SELESAI (bagian pertama).** Compiler self-host dibekukan jadi IR dan dijalankan runtime non-Python: `selfhost/compiler-ir.json` + `tools/go-vm/cage.exe`; `freeze_compiler.py --verify` dan `verify_standalone.py` (32/32) membuktikan hasil identik oracle. Yang belum: compiler beku itu **tidak** membangun dirinya sendiri (masih dibekukan oleh Python) → masuk F5.

### F3 — Runtime produksi non-Python (Sumur A lanjut)
- **Owner:** Research (JS runtime) + QA.
- **File:** `tools/node-wasm/**`, `src/rancage/cli.py`.
- **Terima:** runtime JS/lain setara Python VM pada seluruh korpus + limits; jadi default `cage run --target <baru>`.
- **Gate:** parity harness `agree=N`, node test hijau.
- **Dep:** F2.
- **STATUS SEBAGIAN.** Kesetaraan sudah tercapai lewat Go (`85/85 disagree=0`, plus 32/32 ujung-ke-ujung tanpa Python) dan `native` sudah terpasang sebagai `cage run --target native`. **Belum jadi default:** `cage run` masih memakai VM Python. Mengubah default adalah keputusan owner (impact: semua pengguna existing).

### F4 — Distribusi tanpa interpreter Python
- **Owner:** Builder (build script) + QA (smoke test).
- **File:** `build-standalone.ps1`, `tools/freeze_compiler.py`, `tools/verify_standalone.py`, `tools/go-vm/cage.go`, `docs/project/README-STANDALONE.md`.
- **Terima:** artifact standalone tidak membundel `pythoncore`; smoke test `--version` + `run hello.cage` lulus.
- **Gate:** build script end-to-end hijau.
- **Dep:** F3 (runtime produksi) + F2 (compiler mandiri).
- **STATUS SELESAI.** `build-standalone.ps1` hijau: freeze → verify → go test → build → cek tanpa file Python → smoke (`--version`, `run`, `check`, `dump-ir`) → ZIP. Artefak `dist/cage-standalone-windows-x64/cage.exe` 4.831.232 byte, statis, tidak butuh Go maupun Python di mesin target.

### Divergensi diketahui (bukan blocker, belum diperbaiki)
Teks error lexer untuk karakter tak tercetak berbeda: oracle Python memakai `repr` (`Karakter tidak dikenal: '\ufeff'`), self-host `lexer.rcg:307` mencetak karakter mentah (`'﻿'`). Kategori error dan kode keluar **cocok** (sama-sama 1 / sintaks), jadi gate S3–S6 tidak menangkapnya. Sudah ada sejak `172dccd`, bukan akibat pembekuan F4. Diperbaiki kalau owner mau teks error jadi bagian kontrak paritas: butuh `repr` mini di `.rcg`, lalu freeze ulang + pin ulang korpus.

### F5 — Lepas dari bahasa implementasi asing (Sumur A + B sekaligus)
Go sudah tidak lagi menjadi bagian dari distribusi (F4), tetapi Go masih menjadi **bahasa implementasi** VM dan satu-satunya compiler beku dibangun oleh Python. Untuk lepas sepenuhnya:
- **Opsi A — self-compile:** `vm.rcg` + compiler `.rcg` dibekukan dari IR yang dihasilkan oleh dirinya sendiri (bootstrap murni `.rcg`, tanpa Go/Python/C). Butuh compiler yang bisa mengeluarkan kode mesin, bukan hanya IR.
- **Opsi B — native-code backend:** tambah tahap `.rcg` → IR → mesin (x86-64/ARM64). Spec change besar: butuh ABI, panggilan sistem, dan linker story.
- **Opsi C — tetap:** IR + VM kecil yang ditulis ulang di `.rcg` itu sendiri, didistribusikan sebagai IR beku. Paling ringan, tetap butuh satu bootstrapper.
- **Keputusan owner dulu.** Ini mengubah batas IR atau menambah tahap kompilasi baru, jadi di luar wewenang Lead.
- **Dep:** F4 selesai.

## Keputusan owner yang dibutuhkan
1. Bahasa runtime F1/F3: **TERJAWAB — Go** (`tools/go-vm/`, stdlib saja, statis, lolos parity).
2. Jadikan `native` default untuk `cage run`? (F3 sisa; mengubah perilaku semua pengguna existing.)
3. Jadwal tiap fase.
4. Alokasi dual-VM maintenance selama transisi.
5. Apakah typed IR jadi prasyarat (RPR-PROPOSAL §8.2).
6. Arah F5: opsi A (self-compile), B (native-code backend), atau C (VM kecil dalam `.rcg`).

## Yang TIDAK boleh berubah
- IR version / opcode / error category selama F1–F3.
- Stage 0 baseline: `Ran 400 tests OK`, `69 conformance passed`, `7 node tests pass`.
- Aturan git: hanya Lead commit setelah owner setuju; tidak push/release.