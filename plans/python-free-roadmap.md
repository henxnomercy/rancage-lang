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
- **STATUS SELESAI.** `cage run` sekarang default ke `native` (Go VM). Kesetaraan: `85/85 disagree=0` plus 32/32 ujung-ke-ujung tanpa Python. Kalau `govm.exe` tidak ada, default jatuh ke VM referensi dengan peringatan di stderr; `--target vm` tetap jalur lama dan `--target native` eksplisit tetap gagal keras bila runtime tidak ada.

### F4 — Distribusi tanpa interpreter Python
- **Owner:** Builder (build script) + QA (smoke test).
- **File:** `build-standalone.ps1`, `tools/freeze_compiler.py`, `tools/verify_standalone.py`, `tools/go-vm/cage.go`, `docs/project/README-STANDALONE.md`.
- **Terima:** artifact standalone tidak membundel `pythoncore`; smoke test `--version` + `run hello.cage` lulus.
- **Gate:** build script end-to-end hijau.
- **Dep:** F3 (runtime produksi) + F2 (compiler mandiri).
- **STATUS SELESAI.** `build-standalone.ps1` hijau: freeze → verify → go test → build → cek tanpa file Python → smoke (`--version`, `run`, `check`, `dump-ir`) → ZIP. Artefak `dist/cage-standalone-windows-x64/cage.exe` 4.831.232 byte, statis, tidak butuh Go maupun Python di mesin target.

### Divergensi diketahui (bukan blocker)
Teks error lexer sekarang sama dengan oracle (`repr` mini di `lexer.rcg:lx_repr_char`) untuk semua karakter yang diuji, kecuali dua kelas **semantik**, bukan teks:
- `\x00` di sumber: oracle memakai `"\0"` sebagai sentinel EOF (`lexer.py:132`), jadi NUL memotong program diam-diam; self-host menolaknya.
- Huruf non-ASCII (`é`, `中`): oracle menerima lewat `ch.isalpha()`, self-host ASCII-only.

Keduanya dipin di `tools/verify_standalone.py` (`KNOWN_TEXT_DIVERGENCE`), jadi perubahan ke arah mana pun menggagalkan verifikasi. Menyamakan artinya mengubah bahasa: sentinel oracle atau tabel huruf Unicode di `.rcg`.

### F5 — Lepas dari bahasa implementasi asing (Sumur A + B sekaligus)
**Arah sudah disetujui owner: lepas Go.** Go hilang dari distribusi sejak F4, tetapi masih menjadi bahasa implementasi VM; sampai ada backend kode mesin, Go tetap dibutuhkan sebagai *bootstrap* saat build.

Opsi A (self-compile) dan B (native-code backend) bermuara pada hal yang sama: generator kode mesin, karena self-compile hanya mungkin kalau compiler bisa mengeluarkan kode mesin. Opsi C (VM ditulis ulang dalam `.rcg`) ditolak: VM itu sendiri tetap butuh host untuk dijalankan, jadi masalahnya hanya berpindah.

Target: **Windows x64, PE statis, tanpa libc**, karena itu satu-satunya host yang saat ini teruji. Daftar milestone, tiap satu punya gate:

- **M1 — Batas opcode.** Tetapkan subhimpunan opcode yang wajib didukung backend pertama (`PUSH/LOAD/STORE/ADD/.../CALL/RETURN/JUMP_IF_FALSE/MAKE_LIST/GET_INDEX/PRINT` + try/catch), dan apa yang ditolak dengan pesan jelas. Gate: dokumen + tes yang mengunci daftar.
  - **STATUS SELESAI.** `docs/project/F5-M1-OPCODE-SUBSET.md` (38 opcode, 12 intrinsic, batas, kontrak PE) + `tests/test_f5_opcode_subset.py` (3 tes). Commit `3081049`.
- **M2 — Codegen di `.rcg`.** `selfhost/src/codegen.rcg` menurunkan IR ke byte mesin untuk subhimpunan M1, dijalankan oleh compiler beku yang ada (bootstrap sekali jalan). Gate: `hello.rcg` → `.exe` yang jalan dan outputnya sama dengan VM.
  - **STATUS BERJALAN.** Referensi byte-level sudah terbukti: `tools/pe_hello.py` menghasilkan PE32+ 2048 byte yang mencetak teks lewat `kernel32` tanpa libc/Go/Python, dikunci `tests/test_pe_hello.py`. Sisa: port ke `.rcg`.
- **M3 — Korpus penuh.** M2 diperluas sampai 85 kasus paritas lolos sebagai biner native. Gate: parity harness baru `native_parity.py`, `agree=85`.
- **M4 — Bootstrap mandiri.** Biner native mengompilasi `codegen.rcg` + compiler sendiri, lalu membangun ulang dirinya; hasil build kedua identik dengan yang pertama. Gate: bit-for-bit reproducible, dan `go` tidak dibutuhkan lagi.

Batas IR tidak berubah sampai M2 selesai; perubahan ABI/syscall adalah spec change dan masuk ke catatan M1.
- **Dep:** F4 selesai.

## Keputusan owner yang dibutuhkan
1. Bahasa runtime F1/F3: **TERJAWAB — Go** (`tools/go-vm/`, stdlib saja, statis, lolos parity).
2. `native` default untuk `cage run`: **TERJAWAB — ya**, sudah aktif.
3. Teks error ikut kontrak paritas: **TERJAWAB — ya**, `repr` mini + cek regresi.
4. Arah F5: **TERJAWAB — lepas Go**, rencana M1–M4 di atas.
5. Jadwal tiap milestone F5 dan alokasi maintenance dua VM selama transisi.
6. Apakah typed IR jadi prasyarat (RPR-PROPOSAL §8.2).

## Yang TIDAK boleh berubah
- IR version / opcode / error category selama F1–F3.
- Stage 0 baseline: `Ran 400 tests OK`, `69 conformance passed`, `7 node tests pass`.
- Aturan git: hanya Lead commit setelah owner setuju; tidak push/release.