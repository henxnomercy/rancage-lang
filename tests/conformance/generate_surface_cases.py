#!/usr/bin/env python3
"""Generate conformance cases for the language surface (workstream C).

Unlike the original corpus, these fixtures are emitted by the reference
compiler: each ``.cage`` source below goes through ``parse_source`` ->
``check_types`` -> ``compile_program``. The expected stdout is then produced by
running that IR through the Python VM adapter, never hand-written.

The script rewrites only its own cases (ids in ``CASES``) in manifest.json and
writes only its own fixtures. Cases from generate_fixtures.py are left alone.
Re-run generate_fixtures.py first and this script second to rebuild everything.

Usage:
    py -3 tests/conformance/generate_surface_cases.py

Stdlib only, ASCII source text (the astral case uses chr(128512)).
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
FIXTURES = HERE / "fixtures" / "positive"
MANIFEST = HERE / "manifest.json"
ADAPTER = HERE / "adapters" / "python_vm_adapter.py"

sys.path.insert(0, str(REPO_ROOT / "src"))

from rancage.compiler import compile_program  # noqa: E402
from rancage.parser import parse_source  # noqa: E402
from rancage.typesys import check_types  # noqa: E402

CASES = [
    (
        "pos_031_str_scalars",
        """
        fn main() -> int {
            print(str(42));
            print(str(10000000000000000.0));
            print(str(0.00001));
            print(str(true));
            print(str(false));
            print(str(null));
            return 0;
        }
        """,
    ),
    (
        "pos_032_float_format_edges",
        """
        fn main() -> int {
            print(-0.0);
            print(0.00001);
            print(10000000000000000.0);
            return 0;
        }
        """,
    ),
    (
        "pos_033_keys_insertion_order",
        """
        fn main() -> int {
            let m: map[string, int] = {"zebra": 1, "apple": 2, "mango": 3};
            let ks: list[string] = keys(m);
            print(len(ks));
            print(ks[0]);
            print(ks[1]);
            print(ks[2]);
            return 0;
        }
        """,
    ),
    (
        "pos_034_keys_after_remove_reinsert",
        """
        fn main() -> int {
            let m: map[string, int] = {"a": 1, "b": 2, "c": 3};
            let removed: bool = map_remove(m, "b");
            m["b"] = 9;
            let ks: list[string] = keys(m);
            print(removed);
            print(len(ks));
            print(ks[0]);
            print(ks[1]);
            print(ks[2]);
            print(m["b"]);
            return 0;
        }
        """,
    ),
    (
        "pos_035_int_parses_strings",
        """
        fn main() -> int {
            print(int(" 42 "));
            print(int("+7"));
            print(int("-7"));
            print(int("0042"));
            return 0;
        }
        """,
    ),
    (
        "pos_036_int_numeric_and_bool",
        """
        fn main() -> int {
            print(int(3.9));
            print(int(-3.9));
            print(int(true));
            print(int(false));
            return 0;
        }
        """,
    ),
    (
        "pos_037_record_equality_by_value",
        """
        record Point { x: int; y: int; }
        fn main() -> int {
            let a: Point = Point { x: 1, y: 2 };
            let b: Point = Point { x: 1, y: 2 };
            let c: Point = Point { x: 1, y: 3 };
            print(a == b);
            print(a != b);
            print(a == c);
            return 0;
        }
        """,
    ),
    (
        "pos_038_record_types_are_nominal",
        """
        record Point { x: int; }
        record Other { x: int; }
        fn main() -> int {
            let a: Point = Point { x: 1 };
            let b: Other = Other { x: 1 };
            print(a == b);
            print(a != b);
            return 0;
        }
        """,
    ),
    (
        "pos_039_string_ordering",
        """
        fn main() -> int {
            print("Z" < "a");
            print("apple" < "banana");
            print("a" <= "a");
            print("b" > "a");
            return 0;
        }
        """,
    ),
    (
        "pos_040_astral_len_and_get",
        """
        fn main() -> int {
            let e: string = chr(128512);
            let s: string = "a" + e + "b";
            print(len(e));
            print(len(s));
            print(s[1] == e);
            print(ord(e));
            return 0;
        }
        """,
    ),
    (
        "pos_041_astral_slice_by_codepoint",
        """
        fn main() -> int {
            let e: string = chr(128512);
            let s: string = "a" + e + "b";
            print(slice(s, 1, 1) == e);
            print(slice(s, 0, 2) == "a" + e);
            print(slice(e, 0, 1) == e);
            return 0;
        }
        """,
    ),
]


def compile_fixture(source: str) -> dict:
    program = parse_source(source)
    check_types(program)
    return compile_program(program)


def expected_stdout(fixture: Path) -> str:
    with tempfile.TemporaryDirectory() as tmp:
        result_path = Path(tmp) / "result.json"
        proc = subprocess.run(
            [sys.executable, str(ADAPTER), str(fixture), "--result-file", str(result_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if not result_path.is_file():
            raise SystemExit(f"adapter produced no result for {fixture.name}: {proc.stderr}")
        result = json.loads(result_path.read_text(encoding="utf-8"))
    if result.get("status") != "pass" or result.get("error_category") != "OK":
        raise SystemExit(
            f"reference run failed for {fixture.name}: {result.get('error_category')} "
            f"{result.get('error_message')}"
        )
    stdout = result.get("stdout", "")
    return stdout + "\n" if stdout else ""


def main() -> int:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    new_cases = []
    for case_id, source in CASES:
        program = compile_fixture(source)
        fixture = FIXTURES / f"{case_id}.rcb"
        fixture.write_text(json.dumps(program, indent=2), encoding="utf-8")
        new_cases.append(
            {
                "id": case_id,
                "fixture": f"positive/{case_id}.rcb",
                "expected_outcome": "pass",
                "expected_stdout": expected_stdout(fixture),
                "expected_error_phase": None,
                "expected_error_category": "OK",
            }
        )

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    replaced = {case["id"] for case in new_cases}
    kept = [case for case in manifest["cases"] if case.get("id") not in replaced]
    manifest["cases"] = kept + new_cases
    MANIFEST.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Generated {len(new_cases)} surface cases; manifest now has {len(manifest['cases'])} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
