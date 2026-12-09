# TERMINAL UX IMPLEMENTATION REPORT — RANCAGE 0.2.0a1

Status: **IMPLEMENTED — VERIFIED**
Cabang: `stage1-s6`, HEAD `32391ff` (tidak ada commit Git; hanya Lead setelah persetujuan owner)
WP-02: **TIDAK DIUBAH** (sudah CLOSED; report terpisah `WP-02-IMPLEMENTATION-REPORT.md`)

## 1. Ringkasan

Tiga target Terminal UX diselesaikan sesuai spesifikasi (lihat `pasted-text.txt` / `docs/audit/RANCAGE-OFFICIAL-PALETTE-INVESTIGATION.md`):

| Target | Status |
|---|---|
| A. Palet warna terminal terpusat | Done — `src/rancage/terminal.py` |
| B. Kejelasan perintah (`/` vs bare) | Done — `src/rancage/repl.py` |
| C. `cage` tanpa argumen buka REPL (interaktif) | Done — `src/rancage/cli.py` + EXE |

Tanpa perubahan compiler/parser/grammar/VM, tanpa `selfhost/`, tanpa dependency baru, tanpa Git mutation, tanpa deployment.

## 2. Target A — Palet warna

File baru: `src/rancage/terminal.py` (stdlib-only, tidak ada dependency).

Sumber kebenaran: `assets/brand/rancage/BRAND-GUIDELINES.md`.

```
BRAND_RGB:
  gold        = #DAA72A  (218,167,42)
  emerald     = #088A5E  (8,138,94)
  deep_green  = #046844  (4,104,68)
  mint        = #40B87B  (64,184,123)
```

Peta role terminal:

| Role | Warna | Bold | Keterangan |
|---|---|---|---|
| primary | Gold | — | Prompt `>>> `, identitas RANCAGE |
| secondary | Mint | — | Prompt lanjutan `... ` |
| info | Emerald | — | Informasi umum, hint perintah |
| success | Emerald | ya | Operasi berhasil |
| warning | Gold | — | Peringatan |
| error | (255,85,85) | — | **Fungsional, bukan brand** — palet brand tidak punya merah |

Perilaku `colorize(text, role, stream)`:
- Role tidak diketahui atau teks kosong → teks polos, tanpa escape mentah.
- Warna hanya jika: target stream adalah TTY, `NO_COLOR` tidak di-set, dan (Windows) Virtual Terminal Processing berhasil diaktifkan.
- Deteksi per-panggilan (bukan saat import), sehingga stream tes (StringIO) selalu bebas ANSI.
- `_enable_windows_vt()` via ctypes (handle -11 stdout, -12 stderr), dik-cache per handle.

`cli.py`: pesan `OK:`/`Built:`/`Packed:`/`Initialized:` diwarnai `success`; peringatan sandbox diwarnai `warning`; error diwarnai `error`; error parser via `colorize(..., "error", sys.stderr)`. Tidak ada flag `--no-color` baru — `NO_COLOR` standar sudah dihormati.

## 3. Target B — Kejelasan perintah

`repl.py`:
- `PROMPT_PRIMARY` diubah `"\u276f "` → `">>> "` (ASCII, aman untuk konsola lama).
- `BANNER` diperpanjang: menjelaskan aturan `/` (perintah terminal), `... ` (buffer program multi-baris), daftar `/help/:submit/:cancel/:exit`.
- `HELP_LINES` menjelaskan aturan `/` dan "baris tanpa `/` dimasukkan ke buffer program".
- `SLASHLESS_COMMANDS` + `SLASHLESS_HINT`: bare `help`/`submit`/`cancel`/`exit` (case-insensitive) ketika buffer kosong → hint yang arahkan ke versi dengan garis miring, buffer **tidak** tersedot, sesi tetap aktif. Tidak pernah dikaitkan di tengah buffer (bahasa tetap utuh).
- `/help` tetap kanonikal.

## 4. Target C — REPL saat `cage` tanpa argumen

`cli.py` `main()`:
- Tanpa argv + interaktif (`stdout` dan `stderr` isatty) → `run_repl()`.
- Tanpa argv + non-interaktif (pipe/redirect) → usage ke stderr, exit 2 (tidak ada REPL, tidak ada ReadKey, tidak ada jeda buatan).
- `cage repl`, `cage --help`, `cage --version`, subcommand (`targets`, dll.) tidak berubah.

Verifikasi binary `dist/cage-windows-x64.exe` (build via `build-windows.ps1`, PyInstaller 6.22.3; build tool saja, bukan dependency repo):
- `--version` → `RANCAGE 0.2.0a1`, exit 0.
- `--help` → usage, exit 0.
- Tanpa argumen (non-TTY/pipa) → usage ke stderr, exit 2.
- `echo :exit | cage repl` → exit 0, tanpa ANSI.
- Double-click (konsola interaktif) → REPL hidup, prompt `>>> `, keluar dengan `:exit`.

## 5. Pengujian

File baru: `tests/test_terminal_ux.py` (21 tes): palet brand, peta role, error non-brand, gating non-TTY/NO_COLOR, ANSI truecolor TTY, aturan `:` di banner/help, bare-command hint, mid-buffer tidak dicoret, sesi default tanpa ANSI, custom style diterapkan, no-arg startup interaktif vs non-interaktif, help/version/subcommand tidak berubah.

Golden tests disesuaikan untuk prompt `">>> "` (`test_cli_usage_and_validation.py`, `test_repl.py`).

Hasil full suite (`py -3 tests/test_*.py`, satu per satu karena `tests` bukan paket importable):

```
test_cli_ecosystem.py        27 OK
test_cli_usage_and_validation.py 25 OK
test_dump_oracle.py          9 OK
test_intrinsics_str_keys.py  31 OK
test_parity_harness.py       5 OK
test_rancage.py              132 OK
test_repl.py                 60 OK
test_runtime_limits.py       31 OK
test_security_hardening.py   15 OK
test_stage1_int_string_record.py 49 OK
test_terminal_ux.py          21 OK
test_wp02_metadata.py        7 OK (WP-02 metadata, tidak regresi)
```

Total: ~376 tes, semua OK. Tidak ada regresi Stage 0.

## 6. Build artifacts

`build-windows.ps1` berhasil menyeluruh (WP-02 metadata hook di baris 228-241 tidak disentuh):
- `dist/cage-windows-x64.exe` (one-file)
- `dist/cage-windows-x64.zip` (portable, dengan `portable/cage.exe`)
- `dist/SHA256SUMS.txt`
- `dist/BUILD-IDENTITY.json` / `dist/BUILD-PROVENANCE.json` (build_id `d4a1b8a1-4865-48ca-b27b-19080524a1ef`, 155 berkas sumber, 2 artefak)
- Smoke test build: `--version` dan `run contoh.rcc` lolos untuk kedua varian.

Perintah terminal (analog `git`) diabaikan karena shim palsu; verifikasi pakai `git ls-files` / `git diff --name-status HEAD` bila perlu — tidak ada commit dilakukan.

## 7. Yang disengajakan (ponytail)

- Flag `--no-color` eksplisit: **tidak ditambahkan**. `NO_COLOR` standar sudah memadai; tambahkan flag hanya jika owner meminta.
- Warna pada output `usage_text()` / daftar perintah: belum diwarnai (teks bantu statis); bisa ditambahkan nanti melalui `colorize` di `cli.py`.
- EXE verification di host build non-audit: build lokal sudah lolos; verifikasi akhir (double-click, pipe) bisa diulang oleh owner di mesin target.
