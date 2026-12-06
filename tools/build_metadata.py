"""WP-02 build identity & artifact provenance generator.

Stdlib-only. Reads the current repository + already-built artifacts under
``dist/`` and writes two metadata files next to them:

- ``dist/BUILD-IDENTITY.json``  (build-level metadata)
- ``dist/BUILD-PROVENANCE.json`` (per-artifact metadata, references build_id)

It never builds artifacts, never touches src/rancage or selfhost, and never
performs any Git mutation. Git metadata is read-only. If Git information or a
file is unavailable it is recorded explicitly (null / "unavailable") rather
than invented.

Security note: SHA-256 here proves artifact *integrity* only. It does NOT prove
publisher *authenticity*. See docs/audit/WP-02-BUILD-IDENTITY-PROVENANCE.md.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

# Material build inputs, by repo-relative prefix. Ordered deterministically.
INPUT_PREFIXES = (
    "src/rancage/",
    "selfhost/",
    "examples/",
    "licenses/",
)
INPUT_FILES = (
    "cage_entry.py",
    "build-windows.ps1",
    "build_metadata.py",
    "pyproject.toml",
    "requirements-build.txt",
    "DEPENDENCIES.md",
    "LICENSE",
    "THIRD-PARTY-NOTICES.md",
)
# Artifacts to fingerprint (repo-relative). artifact_type / platform per entry.
ARTIFACTS = (
    ("dist/cage-windows-x64.exe", "exe", "windows-x64"),
    ("dist/cage-windows-x64.zip", "zip", "windows-x64"),
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(*args: str) -> str | None:
    """Run a read-only git command; return trimmed stdout or None."""
    try:
        out = subprocess.check_output(
            ["git", *args], stderr=subprocess.DEVNULL, text=True
        )
        return out.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def collect_source_snapshot(root: Path) -> dict[str, str]:
    """Map repo-relative path -> SHA-256 for every material build input."""
    snapshot: dict[str, str] = {}
    explicit = set(INPUT_FILES)
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        # Skip generated / VCS / cache trees.
        if any(part in rel for part in ("/.git/", "__pycache__/", ".venv/", "dist/", ".pyinstaller-")):
            continue
        if rel.startswith(("dist/", ".git/", ".venv/", ".pyinstaller-", "docs/")):
            continue
        is_material = rel in explicit or any(rel.startswith(p) for p in INPUT_PREFIXES)
        if not is_material:
            continue
        try:
            snapshot[rel] = _sha256_file(path)
        except OSError:
            continue
    return snapshot


def tree_hash(snapshot: dict[str, str]) -> str:
    payload = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def git_state(root: Path) -> dict:
    commit = _git("rev-parse", "HEAD")
    branch = _git("branch", "--show-current") or None
    if commit is None:
        return {
            "source_commit": "unavailable",
            "source_branch": "unavailable",
            "source_dirty": None,
            "source_diff_hash": None,
        }
    # To detect dirty working tree and hash local changes without staging.
    diff = _git("diff", "--binary") or ""
    diff_cached = _git("diff", "--cached", "--binary") or ""
    untracked = _git("ls-files", "--others", "--exclude-standard") or ""
    dirty = bool(diff or diff_cached or untracked)
    diff_hash = None
    if dirty:
        hagg = hashlib.sha256()
        for blob in (diff, diff_cached, untracked):
            hagg.update(blob.encode("utf-8"))
        diff_hash = hagg.hexdigest()
    return {
        "source_commit": commit,
        "source_branch": branch if branch else None,
        "source_dirty": dirty,
        "source_diff_hash": diff_hash,
    }


def build_environment() -> dict:
    py = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    try:
        import PyInstaller  # type: ignore

        pv = PyInstaller.__version__
    except Exception:
        pv = "unavailable"
    return {"os": sys.platform, "python": py, "pyinstaller": pv}


def main(argv: list[str]) -> int:
    root = Path(argv[0]).resolve() if argv else Path.cwd().resolve()
    dist = root / "dist"
    if not dist.is_dir():
        print(f"Error: dist/ not found under {root}", file=sys.stderr)
        return 1

    build_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    snapshot = collect_source_snapshot(root)
    scripts = root / "build-windows.ps1"
    script_hash = _sha256_file(scripts) if scripts.is_file() else "unavailable"

    try:
        sys.path.insert(0, str(root / "src"))
        from rancage import __version__ as rancage_version  # type: ignore
    except Exception:
        rancage_version = "unavailable"

    identity = {
        "build_id": build_id,
        "build_timestamp": timestamp,
        "source_commit": None,
        "source_branch": None,
        "source_dirty": None,
        "source_diff_hash": None,
        "source_tree_hash": tree_hash(snapshot),
        "build_script_hash": script_hash,
        "build_environment": build_environment(),
        "build_command": "powershell -File build-windows.ps1",
        "rancage_version": rancage_version,
        "ir_version": "0.2",
    }
    identity.update(git_state(root))

    artifacts = []
    for rel, atype, platform in ARTIFACTS:
        path = root / rel
        if not path.is_file():
            continue
        artifacts.append({
            "path": rel,
            "artifact_type": atype,
            "platform": platform,
            "size_bytes": path.stat().st_size,
            "sha256": _sha256_file(path),
        })

    provenance = {
        "build_id": build_id,
        "artifacts": artifacts,
        "source_snapshot": snapshot,
        "metadata_note": (
            "SHA-256 proves integrity only, not publisher authenticity. "
            "This metadata is unsigned and co-located, not an independent trust anchor."
        ),
    }

    ident_path = dist / "BUILD-IDENTITY.json"
    prov_path = dist / "BUILD-PROVENANCE.json"
    ident_path.write_text(json.dumps(identity, indent=2) + "\n", encoding="utf-8")
    prov_path.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")

    print(f"Build identity: {build_id}")
    print(f"  wrote {ident_path}")
    print(f"  wrote {prov_path}")
    print(f"  artifacts fingerprinted: {len(artifacts)}")
    print(f"  source files in snapshot: {len(snapshot)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
