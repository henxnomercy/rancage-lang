"""Regression tests for the stage-2 security hardening findings."""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import io
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from rancage import capsule
from rancage.capsule import CapsuleError, pack_capsule, unpack_capsule
from rancage.cli import main as cli_main
from rancage.limits import parse_limit_text
from rancage.manifest import ManifestError, load_manifest

ROOT = Path(__file__).resolve().parents[1]

DEEP = """fn recurse(n: int) -> int {
    if (n <= 0) {
        return 0;
    }
    return recurse(n - 1) + 1;
}

fn main() -> int {
    print(recurse(200));
    return 0;
}
"""

DEEP_1000 = DEEP.replace("recurse(200)", "recurse(1000)")

SIMPLE = """fn main() -> int {
    print(0);
    return 0;
}
"""


def run_cli(args: list[str]) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(args)
    return code, out.getvalue(), err.getvalue()


def make_project(root: Path, source: str, sandbox: str = "", limits: str = "") -> Path:
    (root / "src").mkdir(parents=True, exist_ok=True)
    (root / "src" / "main.rcg").write_text(source, encoding="utf-8")
    manifest = (
        "[project]\n"
        'name = "proj"\n'
        'version = "0.1.0"\n'
        'entry = "src/main.rcg"\n'
        'preset = "en"\n'
        "assets = []\n"
        "[sandbox]\n"
        "max_steps = 100000\n"
        "max_depth = 64\n"
        "max_allocated_units = 16384\n"
        f"{sandbox}"
        f"{limits}"
        "[build]\n"
        'target = "vm"\n'
        'out_dir = "dist"\n'
    )
    path = root / "rancage.toml"
    path.write_text(manifest, encoding="utf-8")
    return path


def split_capsule(path: Path) -> tuple[dict, bytes]:
    data = path.read_bytes()
    header_len = struct.unpack(">I", data[len(capsule.CAPSULE_MAGIC) : len(capsule.CAPSULE_MAGIC) + 4])[0]
    start = len(capsule.CAPSULE_MAGIC) + 4
    header = json.loads(data[start : start + header_len].decode("utf-8"))
    payload = data[start + header_len + capsule.HEADER_MAC_LEN :]
    return header, payload


def rewrite_header(path: Path, metadata: dict, sign: bool) -> None:
    data = path.read_bytes()
    start = len(capsule.CAPSULE_MAGIC) + 4
    old_len = struct.unpack(">I", data[len(capsule.CAPSULE_MAGIC) : start])[0]
    payload = data[start + old_len + capsule.HEADER_MAC_LEN :]
    header = json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    mac = (
        hmac.new(capsule._CAPSULE_AUTH_KEY, header, hashlib.sha256).digest()
        if sign
        else b"\x00" * capsule.HEADER_MAC_LEN
    )
    path.write_bytes(
        capsule.CAPSULE_MAGIC + struct.pack(">I", len(header)) + header + mac + payload
    )


class WasmLimitTests(unittest.TestCase):
    def test_wasm_target_rejects_explicit_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "loop.rcg"
            source.write_text(SIMPLE, encoding="utf-8")
            for flag in ("--max-steps", "--max-depth", "--max-allocated-units"):
                with self.subTest(flag=flag):
                    code, out, err = run_cli(["run", str(source), "--target", "wasm", flag, "1"])
                    self.assertEqual(code, 2)
                    self.assertEqual(out, "")
                    self.assertIn("wasm", err)
                    self.assertIn(flag, err)

    def test_wasm_target_rejects_manifest_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            source = root / "src" / "main.rcg"
            source.parent.mkdir(parents=True)
            source.write_text(SIMPLE, encoding="utf-8")
            manifest = root / "rancage.toml"
            manifest.write_text(
                "[project]\nname = \"p\"\nentry = \"src/main.rcg\"\n"
                "[sandbox]\nmax_steps = 100000\n"
                "[limits]\nmax_steps = 1000\n"
                "[build]\ntarget = \"vm\"\nout_dir = \"dist\"\n",
                encoding="utf-8",
            )
            code, out, err = run_cli(["run", str(source), "--target", "wasm"])
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertIn("manifest [limits]", err)

    def test_wasm_target_warns_on_sandbox_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            source = root / "src" / "main.rcg"
            source.parent.mkdir(parents=True)
            source.write_text(SIMPLE, encoding="utf-8")
            manifest = root / "rancage.toml"
            manifest.write_text(
                "[project]\nname = \"p\"\nentry = \"src/main.rcg\"\n"
                "[sandbox]\nmax_steps = 100000\n"
                "[build]\ntarget = \"vm\"\nout_dir = \"dist\"\n",
                encoding="utf-8",
            )
            code, out, err = run_cli(["run", str(source), "--target", "wasm"])
            self.assertEqual(code, 0)
            self.assertIn("0", out)
            self.assertIn("batas [sandbox] TIDAK ditegakkan", err)


class CapsuleHeaderTests(unittest.TestCase):
    def test_header_edit_without_hmac_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            manifest = make_project(root, SIMPLE, limits="[limits]\nmax_steps = 100000\n")
            out = Path(tmp) / "proj.cage"
            pack_capsule(manifest, out)
            data = bytearray(out.read_bytes())
            old = b'"max_steps":100000'
            new = b'"max_steps":900000'
            index = data.find(old)
            self.assertGreater(index, 0)
            data[index : index + len(old)] = new
            out.write_bytes(data)
            with self.assertRaises(CapsuleError) as ctx:
                unpack_capsule(out)
            self.assertIn("HMAC", str(ctx.exception))

    def test_v1_capsule_is_rejected_with_clear_message(self):
        with tempfile.TemporaryDirectory() as tmp:
            v1_capsule = Path(tmp) / "v1.cage"
            # Create a minimal v1 capsule (RCGCAGE1 magic + garbage)
            v1_capsule.write_bytes(b"RCGCAGE1" + b"\x93" * 100)
            code, out, err = run_cli(["run", str(v1_capsule)])
            self.assertEqual(code, 1)
            self.assertEqual(out, "")
            self.assertIn("capsule format lama (v1) tidak didukung; pack ulang", err)
            self.assertNotIn("Traceback", err)
            self.assertNotIn("codec", err)

    def test_bad_sandbox_values_are_clean_capsule_errors(self):
        cases = {
            "null": None,
            "string": "many",
            "zero": 0,
            "negative": -1,
            "float": 1.5,
            "bool": True,
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            manifest = make_project(root, SIMPLE)
            out = Path(tmp) / "proj.cage"
            pack_capsule(manifest, out)
            header, _ = split_capsule(out)
            for name, value in cases.items():
                with self.subTest(name=name):
                    bad = json.loads(json.dumps(header))
                    bad["sandbox"]["max_steps"] = value
                    rewrite_header(out, bad, sign=True)
                    with self.assertRaises(CapsuleError) as ctx:
                        unpack_capsule(out)
                    message = str(ctx.exception)
                    self.assertIn("sandbox.max_steps", message)
                    self.assertNotIn("Traceback", message)

    def test_cli_reports_bad_header_without_traceback_or_host_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            manifest = make_project(root, SIMPLE)
            out = Path(tmp) / "proj.cage"
            pack_capsule(manifest, out)
            header, _ = split_capsule(out)
            header["sandbox"]["max_steps"] = None
            rewrite_header(out, header, sign=True)
            code, captured, err = run_cli(["run", str(out)])
            self.assertEqual(code, 1)
            self.assertEqual(captured, "")
            self.assertIn("sandbox.max_steps", err)
            self.assertNotIn("Traceback", err)
            self.assertNotIn(str(ROOT), err)

    def test_capsule_carries_effective_limits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "proj"
            manifest = make_project(root, DEEP, limits="[limits]\nmax_depth = 300\n")
            out = Path(tmp) / "proj.cage"
            pack_capsule(manifest, out)
            bundle = unpack_capsule(out)
            self.assertEqual(bundle.sandbox["max_depth"], 300)
            self.assertEqual(bundle.sandbox["max_steps"], 100000)
            code, captured, err = run_cli(["run", str(out)])
            self.assertEqual(code, 0, err)
            self.assertIn("200", captured)


class DepthHandlingTests(unittest.TestCase):
    def test_python_rejects_above_runtime_ceiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "deep.rcg"
            source.write_text(DEEP_1000, encoding="utf-8")
            code, out, err = run_cli(["run", str(source), "--max-depth", "2000"])
            self.assertNotEqual(code, 0)
            self.assertEqual(out, "")
            self.assertIn("Batas kedalaman pemanggilan fungsi terlampaui", err)
            self.assertNotIn("recursion depth", err)

    def test_python_honours_the_runtime_ceiling(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "deep.rcg"
            source.write_text(DEEP_1000, encoding="utf-8")
            code, out, err = run_cli(["run", str(source), "--max-depth", "1024"])
            self.assertEqual(code, 0, err)
            self.assertIn("1000", out)

    @unittest.skipUnless(shutil.which("node"), "node not on PATH")
    def test_js_rejects_above_ceiling_like_python(self):
        script = (
            "import {runIR} from './tools/node-wasm/core.mjs';"
            "const p={format:'RANCAGE-IR',version:'0.2',module:'m',entry:'main',"
            "records:{},functions:{main:{params:[],param_types:[],return_type:'int',"
            "code:[['PUSH',0],['RETURN']]}}};"
            "console.log(JSON.stringify(runIR(p,{maxDepth:2000})));"
        )
        proc = subprocess.run(
            ["node", "--input-type=module", "-e", script],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["errorCategory"], "RESOURCE_LIMIT")
        self.assertIn("maksimum 1024", result["errorMessage"])


class ManifestLimitTests(unittest.TestCase):
    def test_sandbox_values_use_the_shared_positive_integer_rule(self):
        cases = {"float": "1.5", "bool": "true", "string": '"lots"', "zero": "0", "negative": "-1"}
        for name, text in cases.items():
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp) / "proj"
                    (root / "src").mkdir(parents=True)
                    (root / "src" / "main.rcg").write_text(SIMPLE, encoding="utf-8")
                    manifest = root / "rancage.toml"
                    manifest.write_text(
                        "[project]\nname = \"p\"\nentry = \"src/main.rcg\"\n"
                        f"[sandbox]\nmax_steps = {text}\n",
                        encoding="utf-8",
                    )
                    with self.assertRaises(ManifestError) as ctx:
                        load_manifest(manifest)
                    self.assertIn("sandbox.max_steps", str(ctx.exception))

    def test_cli_and_manifest_share_upper_bounds(self):
        cases = (
            ("--max-steps", "1000000001", "1000000000"),
            ("--max-depth", "100001", "100000"),
            ("--max-allocated-units", "1000000000001", "1000000000000"),
        )
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "simple.rcg"
            source.write_text(SIMPLE, encoding="utf-8")
            for flag, value, ceiling in cases:
                with self.subTest(flag=flag):
                    code, out, err = run_cli(["run", str(source), flag, value])
                    self.assertEqual(code, 2)
                    self.assertEqual(out, "")
                    self.assertIn(ceiling, err)
            for name, value in (
                ("max_steps", 1_000_000_000),
                ("max_depth", 100_000),
                ("max_allocated_units", 1_000_000_000_000),
            ):
                with self.subTest(name=name):
                    self.assertEqual(parse_limit_text(str(value), name, name), value)

    def test_manifest_limits_reject_above_bounds(self):
        for name, value in (
            ("max_steps", 1_000_000_001),
            ("max_depth", 100_001),
            ("max_allocated_units", 1_000_000_000_001),
        ):
            with self.subTest(name=name):
                with tempfile.TemporaryDirectory() as tmp:
                    root = Path(tmp) / "proj"
                    (root / "src").mkdir(parents=True)
                    (root / "src" / "main.rcg").write_text(SIMPLE, encoding="utf-8")
                    manifest = root / "rancage.toml"
                    manifest.write_text(
                        "[project]\nname = \"p\"\nentry = \"src/main.rcg\"\n"
                        f"[limits]\n{name} = {value}\n",
                        encoding="utf-8",
                    )
                    with self.assertRaises(ManifestError) as ctx:
                        load_manifest(manifest)
                    self.assertIn(f"limits.{name}", str(ctx.exception))


class DumpByteTests(unittest.TestCase):
    def test_dump_ast_uses_lf_not_crlf(self):
        proc = subprocess.run(
            [sys.executable, "-m", "rancage", "dump-ast", "examples/hello.rcg"],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.endswith(b"\n"))
        self.assertNotIn(b"\r\n", proc.stdout)
        self.assertNotIn(b"\xef\xbb\xbf", proc.stdout)


if __name__ == "__main__":
    unittest.main()
