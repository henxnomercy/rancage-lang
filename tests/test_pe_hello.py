"""F5 M2: the reference PE emitter must produce a runnable Windows exe."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import pe_hello  # noqa: E402


@unittest.skipUnless(os.name == "nt", "PE32+ execution is Windows-only")
class PeHelloTest(unittest.TestCase):
    def test_emitted_exe_prints_and_exits_zero(self):
        exe = Path(tempfile.mkdtemp(prefix="pe-hello-")) / "hello.exe"
        exe.write_bytes(pe_hello.build(b"Hello\r\n"))
        proc = subprocess.run([str(exe)], capture_output=True, timeout=30)
        self.assertEqual(proc.stdout, b"Hello\r\n")
        self.assertEqual(proc.returncode, 0)


if __name__ == "__main__":
    unittest.main()
