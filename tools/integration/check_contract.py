"""Self-check for the generated server-config contract artifacts.

Rung 5: one assert-based guard, no framework. Verifies the artifacts exist,
are version-tagged, and cover both verdicts. Run after emit_contract.py.
"""
from __future__ import annotations

import json
from pathlib import Path

GEN = Path(__file__).resolve().parents[2] / "integration" / "generated"


def main() -> None:
    schema = json.loads((GEN / "server_config.schema.json").read_text(encoding="utf-8"))
    vectors = json.loads((GEN / "server_config.vectors.json").read_text(encoding="utf-8"))

    assert schema["schema_version"] == vectors["schema_version"], "version drift"
    assert schema["record"] == vectors["record"] == "ServerConfig"
    names = [f["name"] for f in schema["fields"]]
    assert names == ["host", "idPort", "relayPort", "key", "autoApply"], names

    cases = vectors["cases"]
    verdicts = {c["expect"] for c in cases}
    assert verdicts == {"accept", "reject"}, f"missing a verdict kind: {verdicts}"
    assert len(cases) >= 10, f"too few vectors: {len(cases)}"

    # The Dart validator (server_config_contract.dart) must stay in lockstep with
    # these thresholds; if a rule changes here, that test flips on RancageDesk CI.
    print(f"OK: schema v{schema['schema_version']}, {len(cases)} vectors, "
          f"{len(names)} fields")


if __name__ == "__main__":
    main()
