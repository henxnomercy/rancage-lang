"""F5 M3 gate: parity of codegen-emitted native binaries vs the Python VM.

For every IR case the S6 gate uses (16 self-host goldens + 69 conformance),
this builds one .exe via selfhost/src/codegen.rcg (through tools/codegen_build
style driver) and compares (exit code, stdout bytes) with the Python reference
VM. Error text and error categories are out of scope until the native runtime
has validation/limits (M3e); agreement here is (rc, stdout).

Usage:
    py -3 tools/native_parity.py                 # full sweep, build + run
    py -3 tools/native_parity.py --only hello    # one case, fast iteration
    py -3 tools/native_parity.py --list          # show oracle outcome per case
Exit 0 only when every case agrees.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from codegen_build import SRC  # noqa: E402

BUILD_DIR = ROOT / "build" / "native-parity"
RUN_TIMEOUT = 10
DRIVER_TIMEOUT = 1200
LIMITS = ["--max-steps", "1000000000", "--max-depth", "100000",
          "--max-allocated-units", "1000000000000"]


def ir_cases() -> list[tuple[str, Path]]:
    base = ROOT / "selfhost" / "expected" / "ir"
    cases = [(p.stem, p) for p in sorted(base.glob("*.json"))]
    conf = base / "conformance"
    if conf.is_dir():
        cases += [(p.stem, p) for p in sorted(conf.glob("*.json"))]
    return cases


def oracle(path: Path) -> tuple[int, bytes, str]:
    """(exit code, stdout bytes, category) from the Python reference VM.

    print() emits values without newlines; the runtime contract (govm
    joinStdout, cli.py) joins lines with LF and appends one trailing LF, so
    the oracle's raw output stream gets the same treatment here.
    """
    from rancage.vm import RancageRuntimeError, VirtualMachine

    prog = json.loads(path.read_text(encoding="utf-8"))
    pieces: list[str] = []
    lines: list[str] = []

    def emit(value: str) -> None:
        # print() is called once per emitted value; each value is one line.
        lines.append(value)

    try:
        rc = VirtualMachine(
            prog, output=emit, max_steps=1_000_000,
            max_depth=10_000, max_allocated_units=1_000_000,
        ).run()
        stdout = "\n".join(lines) + "\n" if lines else ""
        return rc, stdout.encode("utf-8"), "OK"
    except RancageRuntimeError as exc:
        msg = str(exc).lower()
        cat = ("RESOURCE_LIMIT" if "batas" in msg
               else "UNCAUGHT_THROW" if "tidak tertangkap" in msg
               else "RUNTIME_ERROR")
        stdout = "\n".join(lines) + "\n" if lines else ""
        return 1, stdout.encode("utf-8"), cat


def build_driver_text(case_names: list[str], case_paths: dict[str, Path]) -> str:
    parts = []
    for path in sorted(SRC.glob("*.rcg")):
        if path.name == "codegen.rcg":
            continue
        parts.append(path.read_text(encoding="utf-8").rstrip("\n"))
    parts.append((SRC / "codegen.rcg").read_text(encoding="utf-8").rstrip("\n"))

    blocks = []
    for i, name in enumerate(case_names):
        literal = json.dumps(case_paths[name].read_text(encoding="utf-8"))
        if i == 0:
            first = "img = codegen(%s);" % literal
        else:
            first = "img = codegen(%s);" % literal
        blocks.append(
            "    try {\n"
            f"        {first}\n"
            "        hx = \"\";\n"
            "        i = 0;\n"
            "        while (i < len(img)) {\n"
            "            hx = hx + cg_hexb(img[i]);\n"
            "            i = i + 1;\n"
            "        }\n"
            f"        print(\"OK:{name}:\" + hx);\n"
            "    } catch (err: string) {\n"
            f"        print(\"ERR:{name}:\" + err);\n"
            "    }"
        )
    main_fn = (
        "fn main() -> int {\n"
        "    let img: list[int] = [];\n"
        "    let hx: string = \"\";\n"
        "    let i: int = 0;\n" + "\n".join(blocks) + "\n    return 0;\n}\n"
    )
    if not case_names:
        main_fn = "fn main() -> int { return 0; }\n"
    return "\n".join(parts) + "\n" + main_fn


def run_driver(case_names: list[str], case_paths: dict[str, Path]) -> dict[str, str]:
    """Return {name: hex-or-'ERR: message'} from one compiled driver run."""
    with tempfile.TemporaryDirectory(prefix="rcg-nparity-") as tmp:
        driver = Path(tmp) / "driver.rcg"
        driver.write_text(
            build_driver_text(case_names, case_paths),
            encoding="utf-8", newline="\n",
        )
        proc = subprocess.run(
            [sys.executable, "-m", "rancage", "run", str(driver), *LIMITS],
            cwd=str(ROOT), capture_output=True, timeout=DRIVER_TIMEOUT,
        )
    if proc.returncode != 0:
        raise RuntimeError(
            "driver failed rc=%d: %s" % (
                proc.returncode, proc.stderr.decode("utf-8", "replace")[:400]))
    results: dict[str, str] = {}
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith("OK:"):
            _, name, hexpart = line.split(":", 2)
            results[name] = hexpart.strip()
        elif line.startswith("ERR:"):
            _, name, msg = line.split(":", 2)
            results[name] = "ERR:" + msg
    return results


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="build and check a single case")
    ap.add_argument("--list", action="store_true", help="oracle outcome only")
    args = ap.parse_args()

    cases = ir_cases()
    paths = dict(cases)
    names = [args.only] if args.only else [n for n, _ in cases]
    missing = [n for n in names if n not in paths]
    if missing:
        print("unknown case(s): " + ", ".join(missing), file=sys.stderr)
        return 2

    oracles = {n: oracle(paths[n]) for n in names}
    if args.list:
        for n in names:
            rc, out, cat = oracles[n]
            print(f"{n:24} rc={rc} cat={cat} out={len(out)}B")
        return 0

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    built = run_driver(names, paths)

    agree, fails = 0, []
    for n in names:
        rc_want, out_want, _ = oracles[n]
        res = built.get(n)
        if res is None:
            fails.append(f"{n}: no result from driver")
            continue
        if res.startswith("ERR:"):
            fails.append(f"{n}: build_error {res[4:]}")
            continue
        exe = BUILD_DIR / f"{n}.exe"
        exe.write_bytes(bytes.fromhex(res))
        try:
            run = subprocess.run([str(exe)], capture_output=True, timeout=RUN_TIMEOUT)
            rc_got, out_got = run.returncode, run.stdout
        except subprocess.TimeoutExpired:
            fails.append(f"{n}: timeout (no native limits yet?)")
            continue
        # Windows WriteFile is byte-exact, but the console device may still be
        # involved in some hosts; S6 also normalizes CRLF -> LF, so mirror it.
        out_got = out_got.replace(b"\r\n", b"\n")
        if rc_got != rc_want:
            fails.append(f"{n}: rc {rc_got} != {rc_want}")
        elif out_got != out_want:
            fails.append(f"{n}: stdout {len(out_got)}B != {len(out_want)}B")
        else:
            agree += 1

    total = len(names)
    print(f"NATIVE PARITY total={total} agree={agree} "
          f"disagree={total - agree}")
    for f in fails:
        print("  " + f)
    return 0 if agree == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
