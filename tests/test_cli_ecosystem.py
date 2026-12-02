"""RANCAGE V1 ecosystem CLI tests (init/check/build/pack/run, capsule, legacy .cage)."""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from rancage.cli import main as cli_main
from rancage.capsule import CapsuleError, is_binary_capsule, pack_capsule, unpack_capsule
from rancage.manifest import load_manifest, ManifestError

EXAMPLES_DIR = Path("examples")


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


def _run(args, stdin=None):
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli_main(args)
    return code, out.getvalue(), err.getvalue()


class InitTests(unittest.TestCase):
    def test_init_creates_manifest_and_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "myapp"
            code, out, err = _run(["init", str(proj), "--preset", "en", "--name", "myapp"])
            self.assertEqual(code, 0, err)
            manifest = proj / "rancage.toml"
            self.assertTrue(manifest.exists())
            cfg = load_manifest(manifest)
            self.assertEqual(cfg.project.name, "myapp")
            self.assertEqual(cfg.project.entry, "src/main.rcg")
            self.assertEqual(cfg.project.preset, "en")
            entry = proj / "src" / "main.rcg"
            self.assertTrue(entry.exists())
            self.assertIn('module main;', entry.read_text(encoding="utf-8"))

    def test_init_sunda_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "suapp"
            code, _, err = _run(["init", str(proj), "--preset", "sunda"])
            self.assertEqual(code, 0, err)
            entry = proj / "src" / "main.rcg"
            self.assertTrue(entry.exists())
            self.assertIn("pungsi main()", entry.read_text(encoding="utf-8"))

    def test_init_refuses_existing_without_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "app"
            _run(["init", str(proj)])
            code, _, err = _run(["init", str(proj)])
            self.assertNotEqual(code, 0)
            self.assertIn("sudah ada", err)

    def test_init_force_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "app"
            _run(["init", str(proj)])
            code, _, err = _run(["init", str(proj), "--force"])
            self.assertEqual(code, 0, err)


class ManifestTests(unittest.TestCase):
    def test_load_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "app"
            proj.mkdir()
            _run(["init", str(proj), "--preset", "en"])
            cfg = load_manifest(proj / "rancage.toml")
            self.assertEqual(cfg.sandbox.max_steps, 100_000)
            self.assertEqual(cfg.sandbox.max_depth, 64)
            self.assertEqual(cfg.sandbox.max_allocated_units, 16_384)
            self.assertEqual(cfg.build.target, "vm")
            self.assertEqual(cfg.build.out_dir, "dist")

    def test_invalid_preset_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            toml = Path(tmp) / "rancage.toml"
            _write(toml, '[project]\nname = "x"\npreset = "jp"\n[sandbox]\n[build]\n')
            with self.assertRaises(ManifestError):
                load_manifest(toml)


class CheckTests(unittest.TestCase):
    def test_check_rcg(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "main.rcg"
            _write(src, 'module main;\nfn main() -> int { print("hi"); return 0; }')
            code, out, err = _run(["check", str(src)])
            self.assertEqual(code, 0, err)
            self.assertIn("valid", out)

    def test_check_cage_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "main.cage"
            _write(src, 'module main;\nfn main() -> int { return 0; }')
            code, _, err = _run(["check", str(src)])
            self.assertEqual(code, 0, err)

    def test_check_sunda(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "main.rcg"
            _write(src, 'modul main;\npungsi main() -> int { balik 0; }')
            code, _, err = _run(["check", str(src), "--preset=sunda"])
            self.assertEqual(code, 0, err)


class RunTests(unittest.TestCase):
    def test_run_rcg_en(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "main.rcg"
            _write(src, 'module main;\nfn main() -> int { print("hello"); return 7; }')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(["run", str(src)])
            self.assertEqual(code, 7)
            self.assertIn("hello", out.getvalue())

    def test_run_example_rcg(self):
        source = EXAMPLES_DIR / "hello.rcg"
        self.assertTrue(source.exists())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli_main(["run", str(source)])
        self.assertEqual(code, 0)
        self.assertIn("Hello from RANCAGE", out.getvalue())

    def test_run_sunda(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "main.rcg"
            _write(src, 'modul main;\npungsi main() -> int { citak("halo"); balik 3; }')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(["run", str(src), "--preset=sunda"])
            self.assertEqual(code, 3)
            self.assertIn("halo", out.getvalue())

    def test_run_rcb(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "main.cage"
            rcb = Path(tmp) / "main.rcb"
            _write(src, 'module main;\nfn main() -> int { return 42; }')
            code, _, err = _run(["build", str(src), "-o", str(rcb)])
            self.assertEqual(code, 0, err)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(["run", str(rcb)])
            self.assertEqual(code, 42)


class BuildTests(unittest.TestCase):
    def test_build_rcb(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "main.cage"
            rcb = Path(tmp) / "main.rcb"
            _write(src, 'module main;\nfn main() -> int { return 1; }')
            code, out, err = _run(["build", str(src), "-o", str(rcb)])
            self.assertEqual(code, 0, err)
            self.assertTrue(rcb.exists())
            self.assertIn("Built:", out)

    def test_build_wasm(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "main.cage"
            wasm = Path(tmp) / "main.wasm"
            _write(src, 'module main;\nfn main() -> int { return 2; }')
            code, _, err = _run(["build", "--target", "wasm", str(src), "-o", str(wasm)])
            self.assertEqual(code, 0, err)
            self.assertTrue(wasm.exists())
            self.assertTrue(wasm.read_bytes().startswith(b"\x00asm\x01\x00\x00\x00"))


class PackRunCapsuleTests(unittest.TestCase):
    def _make_project(self, tmp, preset="en", assets=None):
        proj = Path(tmp) / "proj"
        code, _, err = _run(["init", str(proj), "--preset", preset, "--name", "proj"])
        self.assertEqual(code, 0, err)
        if assets:
            assets_dir = proj / "assets"
            assets_dir.mkdir()
            for name, data in assets.items():
                (assets_dir / name).write_bytes(data)
            manifest = proj / "rancage.toml"
            text = manifest.read_text(encoding="utf-8")
            asset_list = ", ".join(f'"assets/{n}"' for n in assets)
            text = text.replace("assets = []", f"assets = [{asset_list}]")
            manifest.write_text(text, encoding="utf-8")
        return proj

    def test_pack_and_run_capsule(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_project(tmp)
            capsule = proj / "dist" / "proj.cage"
            code, out, err = _run(["pack", str(proj), "-o", str(capsule)])
            self.assertEqual(code, 0, err)
            self.assertTrue(capsule.exists())
            self.assertTrue(is_binary_capsule(capsule))
            out_capture = io.StringIO()
            with contextlib.redirect_stdout(out_capture):
                code = cli_main(["run", str(capsule)])
            self.assertEqual(code, 0)
            self.assertIn("Hello from RANCAGE", out_capture.getvalue())

    def test_pack_with_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_project(tmp, assets={"data.txt": b"hello asset"})
            capsule = proj / "dist" / "proj.cage"
            code, _, err = _run(["pack", str(proj), "-o", str(capsule)])
            self.assertEqual(code, 0, err)
            bundle = unpack_capsule(capsule)
            self.assertEqual(bundle.assets["assets/data.txt"], b"hello asset")

    def test_capsule_tampering_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_project(tmp)
            capsule = proj / "dist" / "proj.cage"
            _run(["pack", str(proj), "-o", str(capsule)])
            data = bytearray(capsule.read_bytes())
            data[-1] ^= 0xFF
            tampered = Path(tmp) / "bad.cage"
            tampered.write_bytes(bytes(data))
            with self.assertRaises(CapsuleError):
                unpack_capsule(tampered)

    def test_unpack_capsule_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_project(tmp)
            capsule = proj / "dist" / "proj.cage"
            _run(["pack", str(proj), "-o", str(capsule)])
            bundle = unpack_capsule(capsule)
            self.assertIn("name", bundle.project_meta)
            self.assertIn("max_steps", bundle.sandbox)
            self.assertIsInstance(bundle.ir, dict)


class LegacyCageTests(unittest.TestCase):
    """V1 still reads legacy UTF-8 .cage source files for backward compatibility."""

    def test_legacy_cage_runs_via_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "legacy.cage"
            _write(source, 'module main;\nfn main() -> int { print("Hello from RANCAGE"); return 0; }\n')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cli_main(["run", str(source)])
            self.assertEqual(code, 0)
            self.assertIn("Hello from RANCAGE", out.getvalue())


class ProjectResolutionTests(unittest.TestCase):
    def _make_sunda_project(self, tmp, entry_source=None):
        proj = Path(tmp) / "proj"
        proj.mkdir()
        (proj / "src").mkdir()
        entry = proj / "src" / "main.rcg"
        if entry_source is None:
            entry_source = 'modul main;\npungsi main() -> int { citak("halo"); balik 5; }'
        _write(entry, entry_source)
        manifest = proj / "rancage.toml"
        _write(
            manifest,
            '[project]\nname = "proj"\nversion = "0.1.0"\nentry = "src/main.rcg"\npreset = "sunda"\nassets = []\n'
            '[sandbox]\nmax_steps = 100000\nmax_depth = 64\nmax_allocated_units = 16384\n'
            '[build]\ntarget = "vm"\nout_dir = "dist"\n',
        )
        return proj

    def test_check_project_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_sunda_project(tmp)
            code, out, err = _run(["check", str(proj)])
            self.assertEqual(code, 0, err)
            self.assertIn("valid", out)

    def test_check_rancage_toml_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_sunda_project(tmp)
            code, out, err = _run(["check", str(proj / "rancage.toml")])
            self.assertEqual(code, 0, err)
            self.assertIn("valid", out)

    def test_run_project_dir_vm(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_sunda_project(tmp)
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli_main(["run", str(proj), "--target", "vm"])
            self.assertEqual(code, 5, out.getvalue() + err.getvalue())
            self.assertIn("halo", out.getvalue())

    def test_run_project_dir_wasm(self):
        # WASM backend is the frozen numeric/bool/control-flow subset; no strings.
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_sunda_project(
                tmp, "modul main;\npungsi main() -> int { citak(7); balik 5; }"
            )
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli_main(["run", str(proj), "--target", "wasm"])
            self.assertEqual(code, 5, out.getvalue() + err.getvalue())
            self.assertIn("7", out.getvalue())

    def test_run_rancage_toml_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_sunda_project(tmp)
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli_main(["run", str(proj / "rancage.toml"), "--target", "vm"])
            self.assertEqual(code, 5, out.getvalue() + err.getvalue())

    def test_build_project_dir_all(self):
        # `all` includes the frozen numeric-only WASM backend.
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_sunda_project(
                tmp, "modul main;\npungsi main() -> int { citak(7); balik 5; }"
            )
            code, out, err = _run(["build", str(proj), "--target", "all"])
            self.assertEqual(code, 0, err)
            rcb = proj / "dist" / "main.rcb"
            wasm = proj / "dist" / "main.wasm"
            self.assertTrue(rcb.exists(), f"missing {rcb}")
            self.assertTrue(wasm.exists(), f"missing {wasm}")
            self.assertIn(str(rcb), out)
            self.assertIn(str(wasm), out)

    def test_build_rancage_toml_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            proj = self._make_sunda_project(tmp)
            code, out, err = _run(["build", str(proj / "rancage.toml")])
            self.assertEqual(code, 0, err)
            rcb = proj / "dist" / "main.rcb"
            self.assertTrue(rcb.exists(), f"missing {rcb}")


if __name__ == "__main__":
    unittest.main()
