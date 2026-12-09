# F5 M1 - Subhimpunan Opcode Backend Native

**Status:** rencana. Belum ada kode backend.
**Pemilik:** Architect (dokumen ini), Builder (test), QA (gate).
**Sumber kebenaran:** `src/rancage/vm.py`, `SPEC.md`, `plans/python-free-roadmap.md`.

## 1. Tujuan dan definisi selesai

M1 membekukan kontrak backend native pertama: daftar opcode, intrinsic, model nilai, batas resource, dan perilaku penolakan. M1 selesai bila dokumen ini ada dan `tests/test_f5_opcode_subset.py` lulus. Test itu mengunci daftar di bawah dan gagal bila `rancage.vm.OPS` atau `INTRINSICS` berubah tanpa memperbarui dokumen dan backend.

## 2. Opcode IR 0.2 (38 opcode)

Semua opcode wajib didukung backend native pertama. Seluruh 38 dipakai oleh korpus 85 kasus (37 dipakai langsung, `GE` belum muncul di korpus dan harus ditambah sebagai kasus uji M2).

- Stack: `PUSH`, `LOAD`, `STORE`, `POP`
- Aritmetika: `ADD`, `SUB`, `MUL`, `DIV`, `MOD`, `NEG`
- Perbandingan: `EQ`, `NE`, `LT`, `LE`, `GT`, `GE`
- Logika: `AND`, `OR`, `NOT`
- Kontrol: `JUMP`, `JUMP_IF_FALSE`, `CALL`, `RETURN`, `BREAK`, `CONTINUE`
- Koleksi: `MAKE_LIST`, `LIST_GET`, `LIST_SET`, `MAKE_MAP`, `MAP_GET`, `MAP_SET`, `STRING_GET`
- Record: `MAKE_RECORD`, `GET_FIELD`, `SET_FIELD`
- Eksepsi: `SETUP_TRY`, `POP_TRY`, `THROW`

## 3. Intrinsic (12, dari `vm.INTRINSICS`)

| Intrinsic | Arity | Codegen |
|---|---|---|
| `print` | 1 | `rt_print` |
| `len` | 1 | `rt_len` |
| `push` | 2 | `rt_push` |
| `pop` | 1 | `rt_pop` |
| `ord` | 1 | `rt_ord` |
| `chr` | 1 | `rt_chr` |
| `slice` | 3 | `rt_slice` |
| `map_has` | 2 | `rt_map_has` |
| `map_remove` | 2 | `rt_map_remove` |
| `str` | 1 | `rt_str` |
| `keys` | 1 | `rt_keys` |
| `int` | 1 | `rt_int` |

`print` dan `len` dipakai lewat `CALL`; backend memetakan nama intrinsic ke alamat `rt_*` saat load, bukan saat eksekusi.

## 4. Model nilai

Satu nilai = 16 byte: tag 64-bit + payload 64-bit. Tag: 0 unit, 1 bool, 2 int, 3 float, 4 string, 5 list, 6 map, 7 record. String/list/map/record menunjuk ke objek di bump allocator di atas satu blok `VirtualAlloc`; payload menyimpan panjang atau pointer. Aturan yang harus sama dengan `vm.py`: int 64-bit signed, `int()` overflow menolak; float IEEE-754 64-bit dengan format seperti Python; string UTF-8; map mempertahankan urutan sisip; record immutable per field sesuai `const`.

## 5. Batas resource

| Batas | Nilai (`vm.py`) | Perilaku |
|---|---|---|
| `MAX_STEPS` | 1.000.000 | `RESOURCE_LIMIT`, pesan "Batas instruksi program terlampaui" |
| `MAX_DEPTH` | 128 | `RESOURCE_LIMIT` |
| `MAX_ALLOCATED_UNITS` | 2.000.000 | `RESOURCE_LIMIT`, pesan "Batas alokasi memori program terlampaui" |

## 6. Penolakan sebelum eksekusi

- `format != "RANCAGE-IR"` atau `version` bukan `0.1`/`0.2`: RANCAGE-IR tidak didukung, exit 1.
- Opcode tidak dikenal, arity salah, operand `SETUP_TRY` tidak valid, fungsi/entry tidak valid: RANCAGE-IR tidak valid, exit 1.
- Intrinsic tidak dikenal: RANCAGE-IR tidak valid, exit 1.

Backend native tidak boleh mengeksekusi satu instruksi pun sebelum validasi ini lulus.

## 7. Kontrak M2

Target: Windows x64, PE32+ statis, tanpa libc, tanpa Go. Import kernel32 saja: `GetStdHandle`, `WriteFile`, `ExitProcess`, `VirtualAlloc`, `VirtualFree`. Konvensi Microsoft x64 (RCX, RDX, R8, R9; shadow space 32 byte; 16-byte alignment). Entry point menghasilkan stdout dari buffer `stdout_buf` dan mengembalikan exit code program. Tidak ada CRT, tidak ada runtime lain.

## 8. Gate M1

`tests/test_f5_opcode_subset.py` harus:

1. `from rancage.vm import OPS, INTRINSICS`.
2. Membandingkan `OPS` dengan literal 38 nama di bagian 2.
3. Membandingkan `INTRINSICS` dengan literal 12 nama dan arity di bagian 3.
4. Membandingkan `MAX_STEPS`, `MAX_DEPTH`, `MAX_ALLOCATED_UNITS` dengan tabel bagian 5.
5. Gagal dengan pesan yang menyebut bagian dokumen mana yang harus diperbarui.

## 9. Bootstrap dan I/O

`SPEC.md` menegaskan bahasa tidak punya filesystem, network, process, atau FFI. Karena itu `codegen.rcg` tidak dapat menulis `.exe` sendiri. Bootstrap yang disepakati: `codegen.rcg` mencetak image ke stdout (hex/base64 dengan header pendek), dan wrapper build (Python, hanya saat build) menulis byte ke `build/hello.exe`. Sandbox bahasa tidak berubah dan tidak perlu intrinsic baru.

M4 (rebuild mandiri) menuntut biner native menjalankan logika codegen sendiri. Build bootstrap pertama boleh memakai Python, tetapi tidak ada Go di artefak mana pun dan tidak ada Go di loop rebuild.

Perlu persetujuan owner bila ini berubah: intrinsic tulis-file atau argv, opcode baru, atau kenaikan versi IR.
