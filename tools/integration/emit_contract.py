"""Emit RancageDesk server-config contract artifacts from server_config.cage.

Rung 6: one vector table drives three outputs, and the table is *verified*
against the real .cage validate() through the VM before anything is written.
Run:  python tools/integration/emit_contract.py
Exits non-zero if source and expectation diverge (the guard).
"""
from __future__ import annotations

import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from rancage.parser import parse_source          # noqa: E402
from rancage.typesys import check_types          # noqa: E402
from rancage.compiler import compile_program     # noqa: E402
from rancage.vm import VirtualMachine            # noqa: E402

CAGE = ROOT / "integration" / "server_config.cage"
OUT = ROOT / "integration" / "generated"
SCHEMA_VERSION = 1

# The single source of intended behaviour. `accept` is the documented contract
# the Dart validator must reproduce. Each row is replayed through validate().
CASES = [
    {"name": "valid_bare_host", "cfg": {"host": "remote.henworks.my.id", "idPort": 21116, "relayPort": 21117, "key": "", "autoApply": True}, "accept": True},
    {"name": "valid_ipv4_with_key", "cfg": {"host": "10.0.0.5", "idPort": 21116, "relayPort": 21117, "key": "a1b2c3d4", "autoApply": False}, "accept": True},
    {"name": "valid_uppercase_key", "cfg": {"host": "rd.example.com", "idPort": 21116, "relayPort": 21117, "key": "A1B2", "autoApply": True}, "accept": True},
    {"name": "empty_host", "cfg": {"host": "", "idPort": 21116, "relayPort": 21117, "key": "", "autoApply": True}, "accept": False},
    {"name": "scheme_prefixed_host", "cfg": {"host": "https://remote.henworks.my.id", "idPort": 21116, "relayPort": 21117, "key": "", "autoApply": True}, "accept": False},
    {"name": "host_with_space", "cfg": {"host": "remote henworks", "idPort": 21116, "relayPort": 21117, "key": "", "autoApply": True}, "accept": False},
    {"name": "id_port_zero", "cfg": {"host": "remote.henworks.my.id", "idPort": 0, "relayPort": 21117, "key": "", "autoApply": True}, "accept": False},
    {"name": "id_port_too_high", "cfg": {"host": "remote.henworks.my.id", "idPort": 65536, "relayPort": 21117, "key": "", "autoApply": True}, "accept": False},
    {"name": "relay_port_zero", "cfg": {"host": "remote.henworks.my.id", "idPort": 21116, "relayPort": 0, "key": "", "autoApply": True}, "accept": False},
    {"name": "ports_equal", "cfg": {"host": "remote.henworks.my.id", "idPort": 21116, "relayPort": 21116, "key": "", "autoApply": True}, "accept": False},
    {"name": "odd_length_key", "cfg": {"host": "remote.henworks.my.id", "idPort": 21116, "relayPort": 21117, "key": "abc", "autoApply": True}, "accept": False},
    {"name": "non_hex_key", "cfg": {"host": "remote.henworks.my.id", "idPort": 21116, "relayPort": 21117, "key": "zz", "autoApply": True}, "accept": False},
]


def _cage_str(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _driver_source() -> str:
    """The contract source (minus its inert main) plus one verdict printer per case."""
    contract = CAGE.read_text(encoding="utf-8")
    contract = contract.split("\nfn main() -> int {", 1)[0]
    lines = [contract, ""]
    for i, case in enumerate(CASES):
        c = case["cfg"]
        lines += [
            f"fn check_{i}() -> int {{",
            f"    let cfg: ServerConfig = ServerConfig {{ host: {_cage_str(c['host'])}, "
            f"idPort: {c['idPort']}, relayPort: {c['relayPort']}, key: {_cage_str(c['key'])}, "
            f"autoApply: {'true' if c['autoApply'] else 'false'} }};",
            f"    let errs: list[string] = validate(cfg);",
            f"    if (len(errs) == 0) {{ print(\"v{i}:accept\"); }} else {{ print(\"v{i}:reject\"); }}",
            f"    return 0;",
            f"}}",
            "",
        ]
    lines.append("fn main() -> int {")
    for i in range(len(CASES)):
        lines.append(f"    check_{i}();")
    lines.append("    return 0;")
    lines.append("}")
    return "\n".join(lines) + "\n"


def _replay_through_vm() -> list[str]:
    """Run the generated driver against the real validate(); return verdicts."""
    src = _driver_source()
    program = parse_source(src)
    check_types(program)
    ir = compile_program(program)
    out: list[str] = []
    with redirect_stdout(io.StringIO()):
        code = VirtualMachine(ir, output=out.append, max_steps=1_000_000).run()
    if code != 0:
        raise SystemExit(f"driver exited {code}")
    return out


def _record_schema() -> dict:
    program = parse_source(CAGE.read_text(encoding="utf-8"))
    if not program.records:
        raise SystemExit("server_config.cage declares no record")
    record = program.records[0]
    fields = {f.name: f.type_name for f in record.fields}
    required = ["host", "idPort", "relayPort", "key", "autoApply"]
    missing = [f for f in required if f not in fields]
    if missing:
        raise SystemExit(f"record {record.name} missing fields: {missing}")
    return {
        "schema_version": SCHEMA_VERSION,
        "record": record.name,
        "source": "server_config.cage",
        "fields": [{"name": f.name, "type": f.type_name} for f in record.fields],
        "rules": [
            "host is non-empty",
            "host is a bare host: no '://' substring, no spaces",
            "idPort in 1..65535",
            "relayPort in 1..65535",
            "idPort != relayPort",
            "key is empty, or even-length hex (0-9 a-f A-F)",
        ],
    }


def main() -> int:
    verdicts = _replay_through_vm()
    if len(verdicts) != len(CASES):
        raise SystemExit(f"expected {len(CASES)} verdicts, got {len(verdicts)}")

    mismatches = []
    for case, line in zip(CASES, verdicts):
        actual = line.endswith(":accept")
        if actual != case["accept"]:
            mismatches.append((case["name"], case["accept"], actual))
    if mismatches:
        for name, want, got in mismatches:
            print(f"MISMATCH {name}: expected accept={want} got {got}", file=sys.stderr)
        raise SystemExit("server_config.cage diverges from CASE expectations")

    OUT.mkdir(parents=True, exist_ok=True)
    schema = _record_schema()
    vectors = {
        "schema_version": SCHEMA_VERSION,
        "record": schema["record"],
        "cases": [
            {"name": c["name"], "config": c["cfg"], "expect": "accept" if c["accept"] else "reject"}
            for c in CASES
        ],
    }
    (OUT / "server_config.schema.json").write_text(
        json.dumps(schema, indent=2) + "\n", encoding="utf-8")
    (OUT / "server_config.vectors.json").write_text(
        json.dumps(vectors, indent=2) + "\n", encoding="utf-8")

    print(f"OK: {len(CASES)} vectors verified against server_config.cage")
    print(f"wrote {OUT / 'server_config.schema.json'}")
    print(f"wrote {OUT / 'server_config.vectors.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
