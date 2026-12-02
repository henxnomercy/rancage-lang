"""Python reference-VM conformance adapter.

This is TEST TOOLING, not a production VM. It executes a single ``.rcb``
fixture with the reference ``VirtualMachine`` and reports a normalized,
language-agnostic result the way every future VM adapter must.

Adapter protocol (stable across implementations):

    adapter <fixture.rcb> --result-file <out.json> [--max-steps N]
            [--max-depth N] [--max-allocated-units N]

It writes one JSON object to ``--result-file``:

    {"status": "pass"|"error", "stdout": "...", "exit_code": 0|null,
     "error_phase": "load"|"validate"|"execute"|null,
     "error_category": "OK"|"FILE_ERROR"|"IR_FORMAT_ERROR"|
                       "RUNTIME_ERROR"|"RESOURCE_LIMIT"|"UNCAUGHT_THROW",
     "error_message": "..."}

Program output goes to stdout. Error *messages* are informational only; the
stable comparison key is the normalized ``error_category``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO_ROOT / "src"))

from rancage.vm import RancageRuntimeError, VirtualMachine  # noqa: E402

# Documented resource-limit phrases from the runtime contract. Matching on these
# is deliberate: a new VM must raise semantically equivalent limit errors.
_LIMIT_PHRASES = (
    "Batas instruksi program terlampaui",
    "Batas kedalaman pemanggilan fungsi terlampaui",
    "Batas alokasi memori program terlampaui",
    "Batas kapasitas koleksi terlampaui",
    "Batas panjang string terlampaui",
)


def _categorize(message: str) -> str:
    if message.startswith("Kesalahan tidak tertangkap"):
        return "UNCAUGHT_THROW"
    if any(phrase in message for phrase in _LIMIT_PHRASES):
        return "RESOURCE_LIMIT"
    return "RUNTIME_ERROR"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("fixture")
    parser.add_argument("--result-file", required=True)
    parser.add_argument("--max-steps", type=int, default=None)
    parser.add_argument("--max-depth", type=int, default=None)
    parser.add_argument("--max-allocated-units", type=int, default=None)
    args = parser.parse_args(argv)

    result = {
        "status": "error",
        "stdout": "",
        "exit_code": None,
        "error_phase": None,
        "error_category": None,
        "error_message": None,
    }
    buffer: list[str] = []

    def output(text: str) -> None:
        buffer.append(text)
        sys.stdout.write(text + "\n")
        sys.stdout.flush()

    try:
        raw = Path(args.fixture).read_text(encoding="utf-8")
    except OSError as exc:
        result.update(error_phase="load", error_category="FILE_ERROR", error_message=str(exc))
        Path(args.result_file).write_text(json.dumps(result), encoding="utf-8")
        return 0

    try:
        program = json.loads(raw)
    except json.JSONDecodeError as exc:
        result.update(error_phase="load", error_category="FILE_ERROR", error_message=str(exc))
        Path(args.result_file).write_text(json.dumps(result), encoding="utf-8")
        return 0

    kwargs: dict[str, int] = {}
    if args.max_steps is not None:
        kwargs["max_steps"] = args.max_steps
    if args.max_depth is not None:
        kwargs["max_depth"] = args.max_depth
    if args.max_allocated_units is not None:
        kwargs["max_allocated_units"] = args.max_allocated_units

    try:
        vm = VirtualMachine(program, output=output, **kwargs)
    except RancageRuntimeError as exc:
        result.update(
            status="error",
            error_phase="validate",
            error_category="IR_FORMAT_ERROR",
            error_message=str(exc),
            stdout="\n".join(buffer),
        )
        Path(args.result_file).write_text(json.dumps(result), encoding="utf-8")
        return 0

    try:
        exit_code = vm.run()
    except RancageRuntimeError as exc:
        message = str(exc)
        result.update(
            status="error",
            error_phase="execute",
            error_category=_categorize(message),
            error_message=message,
            stdout="\n".join(buffer),
        )
        Path(args.result_file).write_text(json.dumps(result), encoding="utf-8")
        return 0
    except Exception as exc:  # defensive: never let an adapter crash hide a case
        result.update(
            status="error",
            error_phase="execute",
            error_category="RUNTIME_ERROR",
            error_message=f"{type(exc).__name__}: {exc}",
            stdout="\n".join(buffer),
        )
        Path(args.result_file).write_text(json.dumps(result), encoding="utf-8")
        return 0

    result.update(
        status="pass",
        stdout="\n".join(buffer),
        exit_code=exit_code,
        error_category="OK",
    )
    Path(args.result_file).write_text(json.dumps(result), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
