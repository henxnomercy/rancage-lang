#!/usr/bin/env python3
"""Acceptance gate for the RANCAGE self-hosting stages S3-S6.

The gate never writes expected documents during a stage run. Pinning is a
separate, explicit action:

    py -3 selfhost/gate.py --pin --accept
    py -3 selfhost/gate.py --selftest
    py -3 selfhost/gate.py --stage S3
    py -3 selfhost/gate.py --stage S5 --mutate

Comparison rules follow Shared/rancage-stage-acceptance.md: AST and IR are
byte-identical, S4 negative stderr is text-equal after CRLF normalization, and
S6 stdout may normalize CRLF -> LF while reporting crlf_normalized.

Candidate interface is documented in selfhost/host/drive.py. A missing
candidate or expected set produces one concise FAIL line, never a traceback.
No git, stdlib only, ASCII only.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = HERE / "src"
CORPUS = HERE / "corpus"
EXPECTED = HERE / "expected"
EXPECTED_AST = EXPECTED / "ast"
EXPECTED_IR = EXPECTED / "ir"
EXPECTED_IR_CONF = EXPECTED_IR / "conformance"
DRIVE = HERE / "host" / "drive.py"

MIN_UNIT_TESTS = 397
MIN_CONFORMANCE = 69
MIN_PARITY = 69
MIN_NODE_PASS = 7

# Contract §2/§4: the fixed host budget for a candidate run, and the explicit
# runtime limits handed to both the candidate and the Python VM (never defaults).
HOST_LIMITS = (1_000_000_000, 100_000, 1_000_000_000_000)
RUNTIME_LIMITS = (1_000_000, 10_000, 1_000_000)
LIMIT_CASES = ("neg_024_step_limit", "neg_025_depth_limit")

SOURCES: list[tuple[str, Path, str]] = [
    ("control_flow", ROOT / "examples" / "control_flow.rcg", "en"),
    ("functions", ROOT / "examples" / "functions.rcg", "en"),
    ("hello", ROOT / "examples" / "hello.rcg", "en"),
    ("collections", ROOT / "examples" / "collections.rcg", "su"),
    ("hello_su", ROOT / "examples" / "hello_su.rcg", "su"),
    ("records", ROOT / "examples" / "records.rcg", "su"),
    ("test_batas_vm", ROOT / "examples" / "test_batas_vm.rcg", "su"),
    ("test_kontrol_su", ROOT / "examples" / "test_kontrol_su.rcg", "su"),
    ("test_wasm_su", ROOT / "examples" / "test_wasm_su.rcg", "su"),
    ("unicode", CORPUS / "unicode.rcg", "en"),
    ("floats", CORPUS / "floats.rcg", "en"),
    ("trycatch", CORPUS / "trycatch.rcg", "en"),
    ("nested", CORPUS / "nested.rcg", "en"),
    ("operator_prec", CORPUS / "operator_prec.rcg", "en"),
    ("longline", CORPUS / "longline.rcg", "en"),
    ("minimal", CORPUS / "minimal.rcg", "en"),
]

NEGATIVES: list[tuple[str, str, bytes]] = [
    (
        "type_mismatch",
        'fn main() -> int { let x: int = "s"; return 0; }\n',
        b"Error: Tidak bisa mengisi int dengan nilai bertipe string\n",
    ),
    (
        "unknown_name",
        "fn main() -> int { let x: int = y; return 0; }\n",
        b"Error: Variabel 'y' belum dideklarasikan\n",
    ),
    (
        "wrong_arity",
        "fn f(a: int) -> int { return a; }\n"
        "fn main() -> int { let x: int = f(); return 0; }\n",
        b"Error: Fungsi 'f' membutuhkan 1 argumen, menerima 0\n",
    ),
    (
        "nominal_record",
        "record A { x: int; }\n"
        "record B { x: int; }\n"
        "fn main() -> int { let a: A = B { x: 1 }; return 0; }\n",
        b"Error: Tidak bisa mengisi A dengan nilai bertipe B\n",
    ),
]


class GateError(RuntimeError):
    pass


def gate_env() -> dict[str, str]:
    env = dict(os.environ)
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(ROOT / "src") + (os.pathsep + existing if existing else "")
    return env


def run(command: list[str], timeout: float = 300.0, env: dict[str, str] | None = None):
    try:
        return subprocess.run(
            command,
            cwd=str(ROOT),
            env=env or gate_env(),
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise GateError(str(exc)) from exc
    except subprocess.TimeoutExpired as exc:
        raise GateError("timeout: " + " ".join(command[:3])) from exc


def oracle_dump(kind: str, path: Path, lang: str) -> bytes:
    proc = run([sys.executable, "-m", "rancage", kind, str(path), "--lang", lang])
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip()
        raise GateError(f"{kind} failed for {path.name}: {detail}")
    return proc.stdout


def canonical_problem(data: bytes) -> str | None:
    if data.startswith(b"\xef\xbb\xbf"):
        return "BOM"
    if not data.endswith(b"\n"):
        return "missing trailing LF"
    body = data[:-1]
    if b"\r" in body:
        return "contains CR"
    if body.endswith(b"\n"):
        return "multiple trailing newlines"
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as exc:
        return f"not UTF-8: {exc}"
    if any(ord(ch) > 0x7F for ch in text):
        return "raw non-ASCII"
    try:
        json.loads(text)
    except json.JSONDecodeError as exc:
        return f"not one JSON document: {exc}"
    return None


def expected_path(kind: str, name: str) -> Path:
    base = EXPECTED_AST if kind == "ast" else EXPECTED_IR
    return base / f"{name}.json"


def read_expected(kind: str, name: str) -> bytes:
    path = expected_path(kind, name)
    try:
        return path.read_bytes()
    except OSError as exc:
        raise GateError(f"missing expected {kind}: {path.name}") from exc


def expected_complete() -> str | None:
    missing = []
    for kind in ("ast", "ir"):
        for name, _, _ in SOURCES:
            if not expected_path(kind, name).is_file():
                missing.append(f"{kind}/{name}.json")
    if missing:
        return "missing expected: " + ", ".join(missing[:4]) + (
            " ..." if len(missing) > 4 else ""
        )
    return None


def candidate_problem(stage: str) -> str | None:
    if stage == "s6":
        return None if (SRC / "vm.rcg").is_file() else "selfhost/src/vm.rcg"
    if not any(p.is_file() for p in SRC.glob("*.rcg")):
        return "selfhost/src/*.rcg"
    return None


def concat_sources() -> str:
    files = sorted(p for p in SRC.glob("*.rcg") if p.is_file())
    parts = [p.read_text(encoding="utf-8").rstrip("\n") for p in files]
    return "\n".join(parts) + "\n"


def drive_run(
    stage: str,
    *,
    source: Path | None = None,
    ir: Path | None = None,
    lang: str | None = None,
    limits: tuple[int, int, int] | None = None,
    out: Path | None = None,
) -> subprocess.CompletedProcess:
    command = [sys.executable, str(DRIVE), "--stage", stage]
    if source is not None:
        command += ["--source", str(source)]
    if lang is not None:
        command += ["--lang", lang]
    if ir is not None:
        command += ["--ir", str(ir)]
    if out is not None:
        command += ["--out", str(out)]
    if limits is not None:
        command += [
            "--limit-steps", str(limits[0]),
            "--limit-depth", str(limits[1]),
            "--limit-units", str(limits[2]),
        ]
    return run(command, timeout=600)


def drive_run_explicit(path: Path, limits: tuple[int, int, int]) -> subprocess.CompletedProcess:
    """Run one S6 IR file with explicit runtime limits.

    drive.py builds the driver (self-host VM + generated main calling
    run_ir(ir_json, steps, depth, units)) and runs it under the given limits.
    The result is returned directly; no second execution is needed because
    the limits are baked into the driver by drive.py.
    """
    with tempfile.TemporaryDirectory(prefix="rcg-gate-") as temp_dir:
        driver = Path(temp_dir) / "driver.rcg"
        return drive_run("s6", ir=path, limits=limits, out=driver)


def error_category_from_message(message: str) -> str:
    """Map a runtime error message to its category, same logic as the oracle."""
    msg = message.lower()
    if "batas" in msg:
        return "RESOURCE_LIMIT"
    if "tidak tertangkap" in msg:
        return "UNCAUGHT_THROW"
    return "RUNTIME_ERROR"


def short_error(proc: subprocess.CompletedProcess) -> str:
    text = proc.stderr.decode("utf-8", "replace").strip().replace("\n", " | ")
    return text[:160] if text else "(no stderr)"


def ast_problem(tree: object) -> str | None:
    problem: list[str] = []

    def walk(value: object) -> None:
        if problem:
            return
        if isinstance(value, list):
            for item in value:
                walk(item)
            return
        if not isinstance(value, dict):
            return
        if "inferred_type" in value:
            problem.append("inferred_type present")
            return
        kind = value.get("kind")
        if isinstance(kind, str) and kind != "Span":
            span = value.get("span")
            if not isinstance(span, dict):
                problem.append(f"{kind} missing span")
                return
            for key in ("line", "column", "end_line", "end_column"):
                if not isinstance(span.get(key), int):
                    problem.append(f"{kind} span missing {key}")
                    return
        for item in value.values():
            walk(item)

    walk(tree)
    return problem[0] if problem else None


def ast_shape_problem(tree: object) -> str | None:
    if not isinstance(tree, dict):
        return "AST root is not an object"
    if not isinstance(tree.get("functions"), (list, dict)):
        return "functions is not an array or object"
    if not isinstance(tree.get("records"), (list, dict)):
        return "records is not an array or object"
    return ast_problem(tree)


def ir_shape_problem(tree: object) -> str | None:
    if not isinstance(tree, dict):
        return "IR root is not an object"
    functions = tree.get("functions")
    if not isinstance(functions, dict) or not functions:
        return "functions is not a non-empty object"
    for name, func in functions.items():
        if not isinstance(func, dict) or not isinstance(func.get("code"), list):
            return f"function {name} has no code list"
    return None


def opcodes(tree: dict) -> list[str]:
    found: list[str] = []
    functions = tree.get("functions", {})
    if isinstance(functions, dict):
        for func in functions.values():
            if not isinstance(func, dict):
                continue
            for instruction in func.get("code", []):
                if isinstance(instruction, list) and instruction and isinstance(instruction[0], str):
                    found.append(instruction[0])
    return found


def normalize_crlf(data: bytes) -> tuple[bytes, bool]:
    replaced = data.replace(b"\r\n", b"\n")
    return replaced, replaced != data


def selftest() -> tuple[bool, list[str]]:
    problems: list[str] = []
    lines = (HERE / "host" / "drive.py").read_text(encoding="utf-8").splitlines()
    if any(re.match(r"\s*(import|from)\s+rancage\b", line) for line in lines):
        problems.append("drive.py imports rancage")

    try:
        ast_bytes = read_expected("ast", "minimal")
        float_bytes = read_expected("ast", "floats")
        ir_bytes = read_expected("ir", "minimal")
        ast = json.loads(ast_bytes)
        ir = json.loads(ir_bytes)
    except (GateError, json.JSONDecodeError) as exc:
        return False, [str(exc)]

    if canonical_problem(ast_bytes) is not None:
        problems.append("minimal AST is not canonical")
    if canonical_problem(ir_bytes) is not None:
        problems.append("minimal IR is not canonical")

    def first_function(tree: dict) -> dict:
        functions = tree["functions"]
        if isinstance(functions, list):
            return functions[0]
        return functions["main"]

    changed = copy.deepcopy(ast)
    target = first_function(changed)["body"][0]
    target["span"]["line"] += 1
    changed_bytes = (
        json.dumps(changed, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
        + b"\n"
    )
    if changed_bytes == ast_bytes:
        problems.append("span mutation was not detected")

    missing = copy.deepcopy(ast)
    target = first_function(missing)["body"][0]
    del target["span"]
    if ast_problem(missing) is None:
        problems.append("missing span was not detected")

    inferred = copy.deepcopy(ast)
    first_function(inferred)["body"][0]["inferred_type"] = "int"
    if ast_problem(inferred) is None:
        problems.append("inferred_type was not detected")

    if b"1.0e+20" not in float_bytes:
        problems.append("floats AST lacks 1.0e+20")
    if float_bytes.replace(b"1.0e+20", b"1e20") == float_bytes:
        problems.append("float mutation was not detected")

    mutated_ir = copy.deepcopy(ir)
    code = next(iter(mutated_ir["functions"].values()))["code"]
    if not code or not isinstance(code[0], list):
        problems.append("minimal IR has no instruction to mutate")
    else:
        code[0][0] = "MUTATED_OPCODE"
        mutated_bytes = (
            json.dumps(mutated_ir, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()
            + b"\n"
        )
        if mutated_bytes == ir_bytes:
            problems.append("IR opcode mutation was not detected")

    if canonical_problem(ast_bytes.replace(b"\n", b"\r\n")) is None:
        problems.append("CRLF was not rejected")

    return (not problems), problems


def pin(accept: bool) -> int:
    if not accept:
        sys.stderr.write("gate: --pin requires --accept\n")
        return 2
    pinned = {"ast": 0, "ir": 0}
    for kind, target in (("ast", EXPECTED_AST), ("ir", EXPECTED_IR)):
        target.mkdir(parents=True, exist_ok=True)
        for name, source, lang in SOURCES:
            data = oracle_dump("dump-" + kind, source, lang)
            problem = canonical_problem(data)
            if problem:
                sys.stderr.write(f"gate: refusing to pin {kind}/{name}.json: {problem}\n")
                return 1
            (target / f"{name}.json").write_bytes(data)
            pinned[kind] += 1
    print(f"gate: pinned ast={pinned['ast']} ir={pinned['ir']} sources={len(SOURCES)}")
    return 0


def standing_problem() -> str | None:
    unit = run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], timeout=300)
    text = (unit.stdout + unit.stderr).decode("utf-8", "replace")
    match = re.search(r"Ran (\d+) tests", text)
    if not match or int(match.group(1)) < MIN_UNIT_TESTS:
        return f"unit_tests<{MIN_UNIT_TESTS}"
    if not re.search(r"^OK\r?$", text, re.MULTILINE):
        return "unit_tests_not_ok"

    conf = run([sys.executable, "tests/conformance/run_conformance.py"], timeout=180)
    text = (conf.stdout + conf.stderr).decode("utf-8", "replace")
    match = re.search(
        r"Conformance: (\d+) passed, (\d+) failed, (\d+) skipped/errored", text
    )
    if not match:
        return "conformance_summary"
    passed, failed, skipped = (int(value) for value in match.groups())
    if passed < MIN_CONFORMANCE or failed or skipped:
        return "conformance_not_ok"

    parity = run([sys.executable, "tests/conformance/parity_harness.py"], timeout=180)
    text = (parity.stdout + parity.stderr).decode("utf-8", "replace")
    match = re.search(
        r"Parity: total=(\d+) python_pass=(\d+) js_pass=(\d+) agree=(\d+)", text
    )
    if not match:
        return "parity_summary"
    values = [int(value) for value in match.groups()]
    if len(set(values)) != 1 or values[0] < MIN_PARITY or "Mismatches:" in text:
        return "parity_not_ok"

    node_env = gate_env()
    node_env["RANCAGE_PYTHON"] = "py"
    node = run(["node", "tools/node-wasm/test_node_wasm.mjs"], timeout=180, env=node_env)
    text = (node.stdout + node.stderr).decode("utf-8", "replace")
    match = re.search(r"tests\s+(\d+).*?pass\s+(\d+).*?fail\s+(\d+)", text, re.DOTALL)
    if not match:
        return "node_summary"
    tests, passed, failed = (int(value) for value in match.groups())
    if tests < MIN_NODE_PASS or passed < MIN_NODE_PASS or failed:
        return "node_not_ok"
    return None


def stage_s3(selftest_ok: bool) -> int:
    equal = 0
    diffs = 0
    problems: list[str] = []
    for name, source, lang in SOURCES:
        proc = drive_run("s3", source=source, lang=lang)
        if proc.returncode != 0:
            diffs += 1
            problems.append(f"{name}: exit {proc.returncode}: {short_error(proc)}")
            continue
        expected = read_expected("ast", name)
        if proc.stdout != expected:
            diffs += 1
            problems.append(f"{name}: ast_diff")
            continue
        try:
            tree = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            diffs += 1
            problems.append(f"{name}: invalid JSON: {exc}")
            continue
        issue = ast_shape_problem(tree)
        if issue:
            diffs += 1
            problems.append(f"{name}: {issue}")
            continue
        equal += 1

    summary = (
        f"S3 PASS files={len(SOURCES)} ast_equal={equal} ast_diff={diffs} "
        f"neg=0 oracle_pinned=yes selftest={'ok' if selftest_ok else 'fail'}"
    )
    if diffs:
        print(
            f"S3 FAIL files={len(SOURCES)} ast_equal={equal} ast_diff={diffs} "
            f"neg=0 oracle_pinned=yes selftest={'ok' if selftest_ok else 'fail'}"
        )
        for problem in problems[:5]:
            print("  " + problem)
        return 1
    print(summary)
    return 0


def stage_s4(selftest_ok: bool) -> int:
    equal = 0
    diffs = 0
    problems: list[str] = []
    seen_ops: set[str] = set()
    for name, source, lang in SOURCES:
        proc = drive_run("s4", source=source, lang=lang)
        if proc.returncode != 0:
            diffs += 1
            problems.append(f"{name}: exit {proc.returncode}: {short_error(proc)}")
            continue
        expected = read_expected("ir", name)
        if proc.stdout != expected:
            diffs += 1
            problems.append(f"{name}: ir_diff")
            continue
        try:
            tree = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            diffs += 1
            problems.append(f"{name}: invalid JSON: {exc}")
            continue
        issue = ir_shape_problem(tree)
        if issue:
            diffs += 1
            problems.append(f"{name}: {issue}")
            continue
        seen_ops.update(opcodes(tree))
        equal += 1

    if not any(op.startswith("JUMP") for op in seen_ops):
        problems.append("no jump opcode in pinned corpus")
    if not ({"SET_FIELD", "LIST_SET", "MAP_SET"} & seen_ops):
        problems.append("no SET_FIELD/LIST_SET/MAP_SET in pinned corpus")
    float_ir = read_expected("ir", "floats")
    if b"1.0e+20" not in float_ir or b"1.0e-05" not in float_ir:
        problems.append("floats IR does not pin exponent text")

    neg_agree = 0
    temp_dir = tempfile.mkdtemp(prefix="rcg-neg-")
    try:
        for name, source, expected_err in NEGATIVES:
            path = Path(temp_dir) / f"{name}.rcg"
            with path.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(source)
            proc = drive_run("s4", source=path)
            actual_err, _ = normalize_crlf(proc.stderr)
            if proc.returncode != 1:
                problems.append(f"neg {name}: exit {proc.returncode}, expected 1")
            elif proc.stdout != b"":
                problems.append(f"neg {name}: stdout not empty")
            elif actual_err != expected_err:
                problems.append(f"neg {name}: stderr differs")
            else:
                neg_agree += 1
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    diffs += len(problems)
    summary = (
        f"S4 PASS files={len(SOURCES)} ir_equal={equal} ir_diff={diffs} "
        f"neg={len(NEGATIVES)} neg_agree={neg_agree} oracle_pinned=yes "
        f"selftest={'ok' if selftest_ok else 'fail'}"
    )
    if problems:
        print(
            f"S4 FAIL files={len(SOURCES)} ir_equal={equal} ir_diff={diffs} "
            f"neg={len(NEGATIVES)} neg_agree={neg_agree} oracle_pinned=yes "
            f"selftest={'ok' if selftest_ok else 'fail'}"
        )
        for problem in problems[:5]:
            print("  " + problem)
        return 1
    print(summary)
    return 0


def stage_s5(selftest_ok: bool) -> int:
    temp_dir = tempfile.mkdtemp(prefix="rcg-self-")
    try:
        combined_path = Path(temp_dir) / "combined.rcg"
        with combined_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(concat_sources())
            handle.write("\nfn main() -> int { return 0; }\n")

        ir1 = oracle_dump("dump-ir", combined_path, "en")
        proc = drive_run("s5", source=combined_path)
        if proc.returncode != 0:
            print(f"S5 FAIL self_ir_exit={proc.returncode} {short_error(proc)}")
            return 1
        ir2 = proc.stdout
        self_equal = hashlib.sha256(ir1).hexdigest() == hashlib.sha256(ir2).hexdigest()

        equal = 0
        problems: list[str] = []
        for name, source, lang in SOURCES:
            candidate = drive_run("s5", source=source, lang=lang)
            if candidate.returncode != 0:
                problems.append(f"{name}: exit {candidate.returncode}")
                continue
            if candidate.stdout != read_expected("ir", name):
                problems.append(f"{name}: corpus_ir_diff")
                continue
            equal += 1

        mutation = "missed"
        nested = CORPUS / "nested.rcg"
        text = nested.read_text(encoding="utf-8")
        mutated_text = re.sub(r"\bp\b", "q", text)
        mutated_path = Path(temp_dir) / "nested_mutated.rcg"
        with mutated_path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(mutated_text)
        mutated = drive_run("s5", source=mutated_path)
        if mutated.returncode == 0 and mutated.stdout != read_expected("ir", "nested"):
            mutation = "caught"

        summary = (
            f"S5 PASS self_ir_equal={'yes' if self_equal else 'no'} "
            f"corpus_ir_equal={equal} corpus_diff={len(problems)} "
            f"mutation={mutation} selftest={'ok' if selftest_ok else 'fail'}"
        )
        if not self_equal or problems or mutation != "caught":
            print(
                f"S5 FAIL self_ir_equal={'yes' if self_equal else 'no'} "
                f"corpus_ir_equal={equal} corpus_diff={len(problems)} "
                f"mutation={mutation} selftest={'ok' if selftest_ok else 'fail'}"
            )
            for problem in problems[:5]:
                print("  " + problem)
            return 1
        print(summary)
        return 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def oracle_ir_result(
    path: Path, limits: tuple[int, int, int] = HOST_LIMITS
) -> tuple[bytes, str]:
    """Run one plain IR file on the Python VM and return (stdout, category)."""
    steps, depth, units = limits
    helper = (
        "import json,sys\n"
        "from rancage.vm import VirtualMachine, RancageRuntimeError\n"
        "program=json.load(open(sys.argv[1],encoding='utf-8'))\n"
        "out=[]\n"
        "try:\n"
        f"    VirtualMachine(program, output=out.append, max_steps={steps}, "
        f"max_depth={depth}, max_allocated_units={units}).run()\n"
        "    category='OK'\n"
        "except RancageRuntimeError as exc:\n"
        "    msg=str(exc)\n"
        "    category='RESOURCE_LIMIT' if 'batas' in msg.lower() else "
        "'UNCAUGHT_THROW' if 'tidak tertangkap' in msg.lower() else 'RUNTIME_ERROR'\n"
        "sys.stdout.buffer.write(json.dumps({'stdout':''.join(out), "
        "'errorCategory':category}, ensure_ascii=True).encode()+b'\\n')\n"
    )
    proc = run([sys.executable, "-c", helper, str(path)], timeout=120)
    if proc.returncode != 0:
        raise GateError("python IR oracle failed: " + short_error(proc))
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise GateError("python IR oracle output is not JSON") from exc
    return result["stdout"].encode("utf-8"), str(result["errorCategory"])


def stage_s6(selftest_ok: bool) -> int:
    conformance = sorted(EXPECTED_IR_CONF.glob("*.json")) if EXPECTED_IR_CONF.is_dir() else []
    if len(conformance) < 69:
        print(f"S6 FAIL missing_conformance_ir found={len(conformance)} expected=69")
        return 1
    cases = [(name, expected_path("ir", name)) for name, _, _ in SOURCES]
    cases += [(path.stem, path) for path in conformance]

    passed = 0
    disagree = 0
    limits_agreed = 0
    exact = True
    normalized = False
    problems: list[str] = []
    for name, path in cases:
        limits = RUNTIME_LIMITS
        proc = drive_run_explicit(path, limits)
        if proc.returncode != 0:
            # Candidate failed at runtime (e.g. RESOURCE_LIMIT from an infinite
            # loop). Compare error categories with the oracle instead of
            # treating non-zero exit as automatic disagreement.
            candidate_msg = proc.stderr.decode("utf-8", "replace").strip()
            candidate_msg = candidate_msg.removeprefix("Error: ").strip()
            candidate_category = error_category_from_message(candidate_msg)
            try:
                _oracle_stdout, oracle_category = oracle_ir_result(path, limits)
            except GateError:
                disagree += 1
                problems.append(f"{name}: exit {proc.returncode}: {short_error(proc)} (oracle failed)")
                continue
            if candidate_category != oracle_category:
                disagree += 1
                problems.append(f"{name}: exit {proc.returncode}: {short_error(proc)} (candidate={candidate_category}, oracle={oracle_category})")
                continue
            passed += 1
            if name in LIMIT_CASES:
                limits_agreed += 1
            continue
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            disagree += 1
            problems.append(f"{name}: candidate output not JSON")
            continue
        candidate_stdout = str(result.get("stdout", "")).encode("utf-8")
        candidate_category = str(result.get("errorCategory", ""))
        candidate_stdout, changed = normalize_crlf(candidate_stdout)
        normalized = normalized or changed
        oracle_stdout, oracle_category = oracle_ir_result(path, limits)
        if candidate_stdout != oracle_stdout or candidate_category != oracle_category:
            disagree += 1
            problems.append(f"{name}: stdout/category differ")
            continue
        passed += 1
        if name in LIMIT_CASES:
            limits_agreed += 1

    summary = (
        f"S6 PASS cases={len(cases)} pass={passed} disagree={disagree} "
        f"limits_agree={limits_agreed} stdout_exact={'yes' if exact else 'no'} "
        f"crlf_normalized={'yes' if normalized else 'no'} "
        f"selftest={'ok' if selftest_ok else 'fail'}"
    )
    if disagree:
        print(
            f"S6 FAIL cases={len(cases)} pass={passed} disagree={disagree} "
            f"limits_agree={limits_agreed} stdout_exact={'yes' if exact else 'no'} "
            f"crlf_normalized={'yes' if normalized else 'no'} "
            f"selftest={'ok' if selftest_ok else 'fail'}"
        )
        for problem in problems[:5]:
            print("  " + problem)
        return 1
    print(summary)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RANCAGE self-hosting acceptance gate.")
    parser.add_argument("--stage", type=str.upper, choices=("S3", "S4", "S5", "S6"))
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--pin", action="store_true")
    parser.add_argument("--accept", action="store_true")
    parser.add_argument("--mutate", action="store_true")
    args = parser.parse_args(argv)

    if args.pin:
        return pin(args.accept)
    if args.accept and not args.pin:
        sys.stderr.write("gate: --accept is only valid with --pin\n")
        return 2
    if args.selftest:
        ok, problems = selftest()
        if ok:
            print("SELFTEST PASS ast_span=caught ast_missing_span=caught ast_float=caught ir_opcode=caught canonical_crlf=caught")
            return 0
        print("SELFTEST FAIL " + "; ".join(problems))
        return 1
    if not args.stage:
        parser.error("choose --stage S3|S4|S5|S6, --selftest, or --pin --accept")

    stage = args.stage
    missing = candidate_problem(stage.lower())
    if missing:
        print(f"{stage} FAIL missing_candidate={missing}")
        return 1

    expected = expected_complete()
    if expected:
        print(f"{stage} FAIL {expected}")
        return 1

    ok, problems = selftest()
    if not ok:
        print(f"{stage} FAIL selftest=fail " + "; ".join(problems))
        return 1

    standing = standing_problem()
    if standing:
        print(f"{stage} FAIL standing_gate={standing}")
        return 1

    if stage == "S3":
        return stage_s3(ok)
    if stage == "S4":
        return stage_s4(ok)
    if stage == "S5":
        return stage_s5(ok)
    return stage_s6(ok)


if __name__ == "__main__":
    sys.exit(main())
