"""Reference PE32+ writer for F5 M2 (build-time oracle only).

Emits a static Windows x64 console executable that writes one line to stdout
via kernel32 and exits 0. No libc, no Go, no CRT. The bytes this produces are
the acceptance target for selfhost/src/codegen.rcg: when codegen prints the
same image for hello.rcg, M2 is done.

Usage: py -3 tools/pe_hello.py [out.exe] [message]
"""
import struct
import sys
from pathlib import Path

IMAGE_BASE = 0x140000000
FILE_ALIGN = 0x200
SECT_ALIGN = 0x1000
TEXT_RVA, RDATA_RVA, IDATA_RVA = 0x1000, 0x2000, 0x3000


def align(n, a):
    return (n + a - 1) // a * a


def build(message: bytes) -> bytes:
    # --- .text: call GetStdHandle, WriteFile, ExitProcess -------------------
    imports = [b"GetStdHandle", b"WriteFile", b"ExitProcess"]
    # Hint/name table lives in .idata; compute its RVAs first.
    hint_off = 0x40
    hints, hint_rvas = [], []
    for name in imports:
        hint_rvas.append(IDATA_RVA + hint_off)
        entry = struct.pack("<H", 0) + name + b"\0"
        if len(entry) % 2:
            entry += b"\0"
        hints.append(entry)
        hint_off += len(entry)
    hint_blob = b"".join(hints)
    dll_name = b"kernel32.dll\0"
    dll_rva = IDATA_RVA + hint_off
    desc_off = align(hint_off + len(dll_name), 4)
    iat_rva = IDATA_RVA + 0x20

    # Instruction stream. disp32 values are filled after layout is known.
    code = bytearray()
    fixups = []  # (offset_of_disp, target_rva)

    def emit(*b):
        code.extend(b)

    def call_iat(slot):
        emit(0xFF, 0x15)
        fixups.append((len(code), iat_rva + slot * 8))
        emit(0, 0, 0, 0)

    def lea_rdx(target):
        emit(0x48, 0x8D, 0x15)
        at = len(code)
        fixups.append((at, target))
        emit(0, 0, 0, 0)
        return at

    emit(0x48, 0x83, 0xEC, 0x28)              # sub rsp, 0x28
    emit(0x48, 0xC7, 0xC1, 0xF5, 0xFF, 0xFF, 0xFF)  # mov rcx, -11
    call_iat(0)                                # GetStdHandle
    emit(0x48, 0x89, 0xC1)                     # mov rcx, rax
    message_disp_at = lea_rdx(0)                # lea rdx, [message]
    emit(0x41, 0xB8)                           # mov r8d, len
    code.extend(struct.pack("<I", len(message)))
    emit(0x45, 0x31, 0xC9)                     # xor r9d, r9d (lpWritten = NULL)
    emit(0x48, 0xC7, 0x44, 0x24, 0x20, 0, 0, 0, 0)  # mov qword [rsp+0x20], 0
    call_iat(1)                                # WriteFile
    emit(0x31, 0xC9)                           # xor ecx, ecx
    call_iat(2)                                # ExitProcess
    text = bytes(code)

    # --- .rdata: message ---------------------------------------------------
    rdata = message
    message_rva = RDATA_RVA

    # --- .idata: ILT, IAT, hint/name, dll name, descriptors -----------------
    ilt = b"".join(struct.pack("<Q", r) for r in hint_rvas) + struct.pack("<Q", 0)
    iat = b"".join(struct.pack("<Q", r) for r in hint_rvas) + struct.pack("<Q", 0)
    idata = bytearray(desc_off)
    idata[0:len(ilt)] = ilt
    idata[0x20:0x20 + len(iat)] = iat
    idata[0x40:0x40 + len(hint_blob)] = hint_blob
    idata[hint_off:hint_off + len(dll_name)] = dll_name
    desc = struct.pack("<IIIII", IDATA_RVA, 0, 0, dll_rva, iat_rva)
    idata[desc_off:desc_off + 20] = desc
    idata[desc_off + 20:desc_off + 40] = b"\0" * 20
    idata = bytes(idata)

    # --- resolve code fixups ------------------------------------------------
    for at, target in fixups:
        disp = target - (TEXT_RVA + at + 4)
        text = text[:at] + struct.pack("<i", disp) + text[at + 4:]
    # lea rdx message: fixup recorded with target 0; recompute by position.
    at = message_disp_at
    disp = message_rva - (TEXT_RVA + at + 4)
    text = text[:at] + struct.pack("<i", disp) + text[at + 4:]

    # --- section table ------------------------------------------------------
    def section(name, rva, data, chars):
        raw_size = align(len(data), FILE_ALIGN)
        return name.ljust(8, b"\0") + struct.pack(
            "<IIIIIIHHI", len(data), rva, raw_size,
            (rva - SECT_ALIGN) // SECT_ALIGN * FILE_ALIGN + FILE_ALIGN,
            0, 0, 0, 0, chars,
        )

    text_sec = section(b".text", TEXT_RVA, text, 0x60000020)
    rdata_sec = section(b".rdata", RDATA_RVA, rdata, 0x40000040)
    idata_sec = section(b".idata", IDATA_RVA, idata, 0xC0000040)
    headers = 0x80 + 4 + 20 + 0xF0 + 3 * 40
    headers = align(headers, FILE_ALIGN)
    size_of_image = align(IDATA_RVA + len(idata), SECT_ALIGN)

    dos = bytearray(0x80)
    dos[0:2] = b"MZ"
    dos[0x3C:0x40] = struct.pack("<I", 0x80)
    coff = struct.pack("<HHIIIHH", 0x8664, 3, 0, 0, 0, 0xF0, 0x0022)
    opt = bytearray(0xF0)
    opt[0:2] = struct.pack("<H", 0x20B)
    opt[2] = 0  # linker major
    opt[16:20] = struct.pack("<I", TEXT_RVA)       # entry
    opt[20:24] = struct.pack("<I", TEXT_RVA)       # base of code
    opt[24:32] = struct.pack("<Q", IMAGE_BASE)
    opt[32:36] = struct.pack("<I", SECT_ALIGN)
    opt[36:40] = struct.pack("<I", FILE_ALIGN)
    opt[40:42] = struct.pack("<H", 6)
    opt[48:50] = struct.pack("<H", 6)
    opt[56:60] = struct.pack("<I", size_of_image)
    opt[60:64] = struct.pack("<I", headers)
    opt[68:70] = struct.pack("<H", 3)              # subsystem: console
    opt[70:72] = struct.pack("<H", 0x8160)         # dll characteristics
    opt[72:80] = struct.pack("<Q", 0x100000)
    opt[80:88] = struct.pack("<Q", 0x1000)
    opt[88:96] = struct.pack("<Q", 0x100000)
    opt[96:104] = struct.pack("<Q", 0x1000)
    opt[108:112] = struct.pack("<I", 16)           # number of directories
    opt[120:128] = struct.pack("<II", IDATA_RVA + desc_off, 40)  # import dir

    out = bytearray(headers)
    out[0:0x80] = dos
    out[0x80:0x84] = b"PE\0\0"
    out[0x84:0x84 + 20] = coff
    out[0x98:0x98 + 0xF0] = opt
    sec_at = 0x98 + 0xF0
    out[sec_at:sec_at + 40] = text_sec
    out[sec_at + 40:sec_at + 80] = rdata_sec
    out[sec_at + 80:sec_at + 120] = idata_sec

    def append_section(data):
        out.extend(data)
        out.extend(b"\0" * (align(len(out), FILE_ALIGN) - len(out)))

    append_section(text)
    append_section(rdata)
    append_section(idata)
    return bytes(out)


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "build/hello-pe.exe")
    message = (sys.argv[2] if len(sys.argv) > 2 else "Hello from RANCAGE").encode()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(build(message + b"\r\n"))
    print(f"wrote {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
