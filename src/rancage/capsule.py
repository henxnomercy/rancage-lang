"""RCGCAGE1 sandboxed executable capsule: pack/unpack with SHA-256 integrity."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Any

from .compiler import compile_program
from .lexer import RancageSyntaxError, SUPPORTED_LANGS
from .manifest import ManifestConfig, load_manifest, _normalize_preset
from .parser import parse_source
from .resolver import resolve_imports
from .typesys import check_types
from .vm import VirtualMachine, RancageRuntimeError
from .rcb import RCBError, decode_ir, encode_ir, is_encrypted_rcb

CAPSULE_MAGIC = b"RCGCAGE1"
CAPSULE_FORMAT = "rcgcage-v1"


class CapsuleError(ValueError):
    """Raised on capsule magic mismatch, truncation, or hash tampering."""


class CapsuleBundle:
    """Unpacked capsule contents."""

    def __init__(
        self,
        ir: dict[str, Any],
        sandbox: dict[str, int],
        project_meta: dict[str, Any],
        assets: dict[str, bytes],
    ):
        self.ir = ir
        self.sandbox = sandbox
        self.project_meta = project_meta
        self.assets = assets


def is_binary_capsule(path: Path) -> bool:
    """Return True iff file starts with the RCGCAGE1 magic header."""
    try:
        with open(path, "rb") as fh:
            return fh.read(len(CAPSULE_MAGIC)) == CAPSULE_MAGIC
    except OSError:
        return False


def _compile_entry(manifest_path: Path, manifest: ManifestConfig) -> dict[str, Any]:
    """Compile the manifest entry .rcg source into validated RANCAGE-IR."""
    project_root = manifest_path.parent
    entry_path = project_root / manifest.project.entry
    lang = _normalize_preset(manifest.project.preset)
    if lang not in SUPPORTED_LANGS:
        raise CapsuleError(f"Unsupported preset: {manifest.project.preset!r}")
    source = entry_path.read_text(encoding="utf-8")
    program = parse_source(source, lang=lang)
    program = resolve_imports(program, entry_path.resolve(), lang=lang)
    check_types(program)
    ir = compile_program(program)
    VirtualMachine(ir)  # static validation
    return ir


def pack_capsule(manifest_path: Path, out_path: Path | None = None) -> Path:
    """Pack a rancage.toml project into a self-contained RCGCAGE1 .cage capsule."""
    manifest_path = Path(manifest_path)
    manifest = load_manifest(manifest_path)
    project_root = manifest_path.parent
    ir = _compile_entry(manifest_path, manifest)
    ir_plain = json.dumps(ir, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ir_bytes = encode_ir(ir)
    ir_sha256 = hashlib.sha256(ir_bytes).hexdigest()
    ir_plain_sha256 = hashlib.sha256(ir_plain).hexdigest()
    ir_length = len(ir_bytes)

    assets_meta: dict[str, dict[str, Any]] = {}
    asset_payload = bytearray()
    for rel in manifest.project.assets:
        asset_path = project_root / rel
        data = asset_path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        assets_meta[rel] = {
            "offset": ir_length + len(asset_payload),
            "length": len(data),
            "sha256": digest,
        }
        asset_payload.extend(data)

    metadata = {
        "format": CAPSULE_FORMAT,
        "ir_encoding": "rcb3",
        "project": {
            "name": manifest.project.name,
            "version": manifest.project.version,
            "entry": manifest.project.entry,
            "preset": manifest.project.preset,
            "assets": manifest.project.assets,
        },
        "sandbox": {
            "max_steps": manifest.sandbox.max_steps,
            "max_depth": manifest.sandbox.max_depth,
            "max_allocated_units": manifest.sandbox.max_allocated_units,
        },
        "ir_sha256": ir_sha256,
        "ir_plain_sha256": ir_plain_sha256,
        "assets": assets_meta,
        "ir_length": ir_length,
    }
    header_bytes = json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    payload = ir_bytes + bytes(asset_payload)
    out_path = Path(out_path) if out_path else project_root / manifest.build.out_dir / f"{manifest.project.name}.cage"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(CAPSULE_MAGIC)
        fh.write(struct.pack(">I", len(header_bytes)))
        fh.write(header_bytes)
        fh.write(payload)
    return out_path


def unpack_capsule(path: Path) -> CapsuleBundle:
    """Unpack and verify an RCGCAGE1 capsule. Raises CapsuleError on tampering."""
    path = Path(path)
    data = path.read_bytes()
    if len(data) < len(CAPSULE_MAGIC) + 4:
        raise CapsuleError("File too small to be a capsule")
    if data[: len(CAPSULE_MAGIC)] != CAPSULE_MAGIC:
        raise CapsuleError("Not an RCGCAGE1 capsule (bad magic header)")

    header_len = struct.unpack(">I", data[len(CAPSULE_MAGIC) : len(CAPSULE_MAGIC) + 4])[0]
    header_start = len(CAPSULE_MAGIC) + 4
    header_end = header_start + header_len
    if header_end > len(data):
        raise CapsuleError("Capsule truncated: header length exceeds file size")

    try:
        metadata = json.loads(data[header_start:header_end].decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CapsuleError(f"Capsule header is not valid JSON: {exc}") from exc

    if metadata.get("format") != CAPSULE_FORMAT:
        raise CapsuleError(f"Unsupported capsule format: {metadata.get('format')!r}")

    payload = data[header_end:]
    ir_length = int(metadata.get("ir_length", 0))
    if ir_length < 0 or ir_length > len(payload):
        raise CapsuleError("Capsule truncated: ir_length exceeds payload size")

    ir_bytes = payload[:ir_length]
    if hashlib.sha256(ir_bytes).hexdigest() != metadata.get("ir_sha256"):
        raise CapsuleError("Capsule integrity check failed: IR SHA-256 mismatch")

    assets_meta = metadata.get("assets", {})
    asset_offset = ir_length
    assets: dict[str, bytes] = {}
    for rel, info in assets_meta.items():
        offset = int(info["offset"])
        length = int(info["length"])
        digest = str(info["sha256"])
        if offset < asset_offset or offset + length > len(payload):
            raise CapsuleError(f"Asset {rel!r} offset/length out of bounds")
        asset_data = payload[offset : offset + length]
        if hashlib.sha256(asset_data).hexdigest() != digest:
            raise CapsuleError(f"Capsule integrity check failed: asset {rel!r} SHA-256 mismatch")
        assets[rel] = asset_data

    ir_encoding = metadata.get("ir_encoding")
    if ir_encoding == "rcb3" or is_encrypted_rcb(ir_bytes):
        try:
            ir = decode_ir(ir_bytes)
        except RCBError as exc:
            raise CapsuleError(f"Capsule IR decrypt failed: {exc}") from exc
    else:
        try:
            ir = json.loads(ir_bytes.decode("utf-8"))
        except Exception as exc:
            raise CapsuleError(f"Capsule IR is not valid JSON: {exc}") from exc
    plain_sha = metadata.get("ir_plain_sha256")
    if plain_sha:
        ir_plain_check = json.dumps(ir, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if hashlib.sha256(ir_plain_check).hexdigest() != plain_sha:
            raise CapsuleError("Capsule integrity check failed: IR plain SHA-256 mismatch")
    sandbox = metadata.get("sandbox", {})
    project_meta = metadata.get("project", {})
    return CapsuleBundle(ir=ir, sandbox=sandbox, project_meta=project_meta, assets=assets)


def run_capsule(path: Path, output=print) -> int:
    """Unpack a capsule and run its IR under embedded sandbox limits. Returns exit code."""
    bundle = unpack_capsule(path)
    vm = VirtualMachine(
        bundle.ir,
        output=output,
        max_steps=int(bundle.sandbox.get("max_steps", 100_000)),
        max_depth=int(bundle.sandbox.get("max_depth", 64)),
        max_allocated_units=int(bundle.sandbox.get("max_allocated_units", 16_384)),
    )
    return vm.run()
