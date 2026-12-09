#!/usr/bin/env python3
"""WP-02 Build Identity & Provenance Tests.

Validates:
- BUILD-IDENTITY.json schema and UUID v4
- BUILD-PROVENANCE.json schema and artifact hashes
- build_id consistency between identity and provenance
- source_snapshot coverage
- missing Git metadata / dirty tree handling
"""
from __future__ import annotations

import json
import re
import sys
import uuid
from pathlib import Path


def test_identity_schema():
    p = Path("dist/BUILD-IDENTITY.json")
    assert p.is_file(), "BUILD-IDENTITY.json missing"
    data = json.loads(p.read_text(encoding="utf-8"))

    # Required fields
    required = [
        "build_id",
        "build_timestamp",
        "source_commit",
        "source_branch",
        "source_dirty",
        "source_diff_hash",
        "source_tree_hash",
        "build_script_hash",
        "build_environment",
        "build_command",
        "rancage_version",
        "ir_version",
    ]
    for f in required:
        assert f in data, f"missing field: {f}"

    # UUID v4
    try:
        u = uuid.UUID(data["build_id"])
        assert u.version == 4, "build_id not UUID v4"
    except Exception as e:
        raise AssertionError(f"build_id invalid UUID: {e}")

    # ISO 8601 timestamp
    ts = data["build_timestamp"]
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$", ts), f"bad timestamp: {ts}"

    # Versions
    assert data["rancage_version"] == "0.2.0a1"
    assert data["ir_version"] == "0.2"

    # Build environment
    env = data["build_environment"]
    assert "os" in env and "python" in env and "pyinstaller" in env

    print("✓ BUILD-IDENTITY.json schema OK")
    return data


def test_provenance_schema():
    p = Path("dist/BUILD-PROVENANCE.json")
    assert p.is_file(), "BUILD-PROVENANCE.json missing"
    data = json.loads(p.read_text(encoding="utf-8"))

    # Required fields
    assert "build_id" in data
    assert "artifacts" in data
    assert "source_snapshot" in data

    # Artifacts
    artifacts = data["artifacts"]
    assert len(artifacts) >= 1, "no artifacts recorded"
    for a in artifacts:
        assert "path" in a
        assert "artifact_type" in a and a["artifact_type"] in ("exe", "zip")
        assert "platform" in a
        assert "size_bytes" in a and isinstance(a["size_bytes"], int)
        assert "sha256" in a and re.match(r"^[a-f0-9]{64}$", a["sha256"])

    # Source snapshot non-empty
    snapshot = data["source_snapshot"]
    assert len(snapshot) > 0, "source_snapshot empty"
    for path, h in snapshot.items():
        assert re.match(r"^[a-f0-9]{64}$", h), f"bad hash for {path}: {h}"

    # Security note present
    assert "metadata_note" in data
    assert "publisher authenticity" in data["metadata_note"].lower()

    print(f"✓ BUILD-PROVENANCE.json schema OK ({len(artifacts)} artifacts, {len(snapshot)} source files)")
    return data


def test_build_id_consistency(ident, prov):
    assert ident["build_id"] == prov["build_id"], "build_id mismatch between identity and provenance"
    print("✓ build_id consistent across identity and provenance")


def test_artifact_hashes_match():
    prov = json.loads(Path("dist/BUILD-PROVENANCE.json").read_text(encoding="utf-8"))
    import hashlib

    for a in prov["artifacts"]:
        path = Path(a["path"])
        assert path.is_file(), f"artifact file missing: {path}"
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        assert actual.lower() == a["sha256"].lower(), f"hash mismatch for {path}"
    print("✓ artifact SHA-256 hashes match")


def test_source_tree_hash_matches_snapshot():
    ident = json.loads(Path("dist/BUILD-IDENTITY.json").read_text(encoding="utf-8"))
    prov = json.loads(Path("dist/BUILD-PROVENANCE.json").read_text(encoding="utf-8"))

    import hashlib

    payload = json.dumps(prov["source_snapshot"], sort_keys=True, separators=(",", ":")).encode("utf-8")
    calc = hashlib.sha256(payload).hexdigest()
    assert calc == ident["source_tree_hash"], "source_tree_hash does not match source_snapshot"
    print("✓ source_tree_hash matches source_snapshot")


def test_dirty_state_explicit():
    ident = json.loads(Path("dist/BUILD-IDENTITY.json").read_text(encoding="utf-8"))
    # source_dirty must be boolean, not None
    assert ident["source_dirty"] in (True, False), "source_dirty not boolean"
    if ident["source_dirty"]:
        assert ident["source_diff_hash"] is not None, "dirty but no source_diff_hash"
        assert re.match(r"^[a-f0-9]{64}$", ident["source_diff_hash"]), "bad source_diff_hash"
    else:
        assert ident["source_diff_hash"] is None, "clean but source_diff_hash present"
    print("✓ dirty state handling explicit")


def test_missing_git_metadata():
    # source_commit and source_branch are either valid strings or "unavailable"
    ident = json.loads(Path("dist/BUILD-IDENTITY.json").read_text(encoding="utf-8"))
    for f in ("source_commit", "source_branch"):
        v = ident[f]
        assert v is not None, f"{f} is None"
        # Either a 40-char SHA, a branch name, or "unavailable"
        assert isinstance(v, str) and v, f"{f} empty"
    print("✓ Git metadata explicit (no silent invention)")


def run_all():
    ident = test_identity_schema()
    prov = test_provenance_schema()
    test_build_id_consistency(ident, prov)
    test_artifact_hashes_match()
    test_source_tree_hash_matches_snapshot()
    test_dirty_state_explicit()
    test_missing_git_metadata()
    print("\nALL WP-02 METADATA TESTS PASSED")


if __name__ == "__main__":
    try:
        run_all()
    except AssertionError as e:
        print(f"FAIL: {e}", file=sys.stderr)
        sys.exit(1)