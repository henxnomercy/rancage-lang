"""F5 M2 bootstrap: run selfhost/src/codegen.rcg on an IR file and write the EXE.

The language has no file I/O or argv, so the host injects the IR as a string
literal into a generated driver, exactly like selfhost/host/drive.py does for
the gates. Build-time only; the produced .exe needs no Python and no Go.

Usage: py -3 tools/codegen_build.py <ir.json> <out.exe>
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "selfhost" / "src"


def build_driver(ir_text: str) -> str:
    # codegen.rcg must come LAST: its codegen() main is appended after the
    # other sources, so later files cannot be shadowed by it and it can rely
    # on vm.rcg's JSON parser being defined above it.
    parts = []
    for path in sorted(SRC.glob("*.rcg")):
        if path.name == "codegen.rcg":
            continue
        parts.append(path.read_text(encoding="utf-8").rstrip("\n"))
    parts.append((SRC / "codegen.rcg").read_text(encoding="utf-8").rstrip("\n"))
    parts.append(
        "fn main() -> int {\n"
        f"    let img: list[int] = codegen({json.dumps(ir_text)});\n"
        "    let i: int = 0;\n"
        "    while (i < len(img)) {\n"
        "        print(cg_hexb(img[i]));\n"
        "        i = i + 1;\n"
        "    }\n"
        "    return 0;\n"
        "}\n"
    )
    return "\n".join(parts)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    ir_path, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    driver_text = build_driver(ir_path.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="rcg-codegen-") as tmp:
        driver = Path(tmp) / "driver.rcg"
        driver.write_text(driver_text, encoding="utf-8", newline="\n")
        proc = subprocess.run(
            [sys.executable, "-m", "rancage", "run", str(driver), "--target", "vm"],
            cwd=str(ROOT), capture_output=True, timeout=600,
        )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr.decode("utf-8", "replace"))
        return 1
    hex_text = "".join(proc.stdout.decode("ascii", "replace").split())
    if not hex_text:
        print("codegen: no output", file=sys.stderr)
        return 1
    image = bytes.fromhex(hex_text)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(image)
    print(f"wrote {out_path} ({len(image)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
