"""RANCAGE terminal palette — warna konsol yang diturunkan dari palet brand.

Sumber kebenaran palet: ``assets/brand/rancage/BRAND-GUIDELINES.md``
(Gold #DAA72A, Emerald #088A5E, Deep green #046844, Mint #40B87B).
Lihat juga ``docs/audit/RANCAGE-OFFICIAL-PALETTE-INVESTIGATION.md``.

Role terminal:

- primary   = Gold   -> prompt ``>>>`` dan identitas RANCAGE
- secondary = Mint   -> prompt lanjutan ``...``
- info      = Emerald-> informasi umum
- success   = Emerald (bold) -> operasi berhasil
- warning   = Gold   -> peringatan
- error     = merah terang standar (255,85,85) -> kesalahan. Palet brand
  TIDAK punya merah; ini warna fungsional, bukan warna brand.

Stdlib-only, tanpa dependency. Warna hanya dipakai ketika semuanya terpenuhi:

1. stdout target adalah TTY (bukan pipe/file redirect),
2. ``NO_COLOR`` tidak di-set di lingkungan,
3. di Windows, Virtual Terminal Processing berhasil diaktifkan.

Jika salah satu gagal, seluruh helper mengembalikan teks polos tanpa escape
sequence mentah. Deteksi dilakukan per-panggilan (bukan saat import) supaya
stream yang di-inject tes (StringIO, non-TTY) otomatis bebas warna.
"""
from __future__ import annotations

import os
import sys

# RGB exact dari BRAND-GUIDELINES.md.
BRAND_RGB = {
    "gold": (218, 167, 42),      # #DAA72A
    "emerald": (8, 138, 94),     # #088A5E
    "deep_green": (4, 104, 68),  # #046844
    "mint": (64, 184, 123),      # #40B87B
}

# Peta role -> (RGB, bold). error bukan warna brand (lihat docstring).
ROLE_STYLE = {
    "primary": (BRAND_RGB["gold"], False),
    "secondary": (BRAND_RGB["mint"], False),
    "info": (BRAND_RGB["emerald"], False),
    "success": (BRAND_RGB["emerald"], True),
    "warning": (BRAND_RGB["gold"], False),
    "error": ((255, 85, 85), False),
}

_RESET = "\033[0m"

_vt_state: dict[int, bool] = {}


def _enable_windows_vt(handle_kind: int) -> bool:
    """Aktifkan ENABLE_VIRTUAL_TERMINAL_PROCESSING pada console handle."""
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(handle_kind)
        if handle in (0, -1, 0xFFFFFFFF):
            return False
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        ENABLE_VT = 0x0004
        if mode.value & ENABLE_VT:
            return True
        return bool(kernel32.SetConsoleMode(handle, mode.value | ENABLE_VT))
    except Exception:
        return False


def supports_color(stream=None) -> bool:
    """True hanya bila stream adalah TTY, NO_COLOR tidak di-set, dan ANSI
    bisa dirender (termasuk aktivasi VT di Windows)."""
    if os.environ.get("NO_COLOR") is not None:
        return False
    stream = sys.stdout if stream is None else stream
    try:
        if not stream.isatty():
            return False
    except Exception:
        return False
    if sys.platform == "win32":
        fd = None
        try:
            fd = stream.fileno()
        except Exception:
            pass
        handle_kind = -12 if fd == 2 else -11  # STD_ERROR / STD_OUTPUT
        cached = _vt_state.get(handle_kind)
        if cached is None:
            cached = _enable_windows_vt(handle_kind)
            _vt_state[handle_kind] = cached
        if not cached:
            return False
    return True


def colorize(text: str, role: str, stream=None) -> str:
    """Balut ``text`` dengan ANSI truecolor sesuai role.

    Role tak dikenal atau warna non-dua -> teks polos (tanpa escape mentah).
    """
    style = ROLE_STYLE.get(role)
    if style is None or not text:
        return text
    if not supports_color(stream):
        return text
    rgb, bold = style
    fg = f"38;2;{rgb[0]};{rgb[1]};{rgb[2]}"
    prefix = f"\033[1;{fg}m" if bold else f"\033[{fg}m"
    return f"{prefix}{text}{_RESET}"


def paint(text: str, role: str, stream=None) -> str:
    """Alias nyaman untuk colorize dengan role tetap."""
    return colorize(text, role, stream)


__all__ = ["BRAND_RGB", "ROLE_STYLE", "supports_color", "colorize", "paint"]
