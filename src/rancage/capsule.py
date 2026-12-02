"""RCGCAGE2 sandboxed executable capsule: HMAC-authenticated header, SHA-256 payload."""
from __future__ import annotations

import hashlib
import hmac
import json
import struct
from pathlib import Path
from typing import Any

from .compiler import compile_program
from .lexer import RancageSyntaxError, SUPPORTED_LANGS
from .limits import LIMIT_NAMES, Limits, LimitError, parse_limit_value, resolve_limits
from .manifest import ManifestConfig, load_manifest, _normalize_preset
from .parser import parse_source
from .resolver import resolve_imports
from .typesys import check_types
from .vm import VirtualMachine, RancageRuntimeError
from .rcb import RCBError, decode_ir, encode_ir, is_encrypted_rcb

CAPSULE_MAGIC = b"RCGCAGE2"
CAPSULE_MAGIC_V1 = b"RCGCAGE1"
CAPSULE_FORMAT = "rcgcage-v2"
HEADER_MAC_LEN = 32
# Embedded reference key, the same trust model as the default RCB3 key. It
# detects corruption and casual edits; it is not a secret against an attacker
# who controls the client code.
_CAPSULE_AUTH_KEY = b"rancage-capsule-v2-reference-key"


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
    """Return True iff file starts with the RCGCAGE2 magic header.

    Raises CapsuleError for legacy RCGCAGE1 (v1) capsules.
    """
    try:
        with open(path, "rb") as fh:
            magic = fh.read(len(CAPSULE_MAGIC_V1))
            if magic == CAPSULE_MAGIC_V1:
                raise CapsuleError("capsule format lama (v1) tidak didukung; pack ulang")
            return magic == CAPSULE_MAGIC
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
    """Pack a rancage.toml project into a self-contained RCGCAGE2 .cage capsule."""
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

    base = Limits(
        max_steps=manifest.sandbox.max_steps,
        max_depth=manifest.sandbox.max_depth,
        max_allocated_units=manifest.sandbox.max_allocated_units,
    )
    effective = resolve_limits(
        base,
        {
            name: getattr(manifest.limits, name)
            for name in LIMIT_NAMES
            if getattr(manifest.limits, name) is not None
        },
    )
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
            "max_steps": effective.max_steps,
            "max_depth": effective.max_depth,
            "max_allocated_units": effective.max_allocated_units,
        },
        "ir_sha256": ir_sha256,
        "ir_plain_sha256": ir_plain_sha256,
        "assets": assets_meta,
        "ir_length": ir_length,
    }
    header_bytes = json.dumps(metadata, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    header_mac = hmac.new(_CAPSULE_AUTH_KEY, header_bytes, hashlib.sha256).digest()

    payload = ir_bytes + bytes(asset_payload)
    out_path = Path(out_path) if out_path else project_root / manifest.build.out_dir / f"{manifest.project.name}.cage"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "wb") as fh:
        fh.write(CAPSULE_MAGIC)
        fh.write(struct.pack(">I", len(header_bytes)))
        fh.write(header_bytes)
        fh.write(header_mac)
        fh.write(payload)
    return out_path


def unpack_capsule(path: Path) -> CapsuleBundle:
    """Unpack and verify an RCGCAGE2 capsule. Raises CapsuleError on tampering."""
    path = Path(path)
    data = path.read_bytes()
    if len(data) < len(CAPSULE_MAGIC) + 4:
        raise CapsuleError("File too small to be a capsule")
    if data[: len(CAPSULE_MAGIC)] != CAPSULE_MAGIC:
        raise CapsuleError("Not an RCGCAGE2 capsule (bad magic header)")

    header_len = struct.unpack(">I", data[len(CAPSULE_MAGIC) : len(CAPSULE_MAGIC) + 4])[0]
    header_start = len(CAPSULE_MAGIC) + 4
    header_end = header_start + header_len
    payload_start = header_end + HEADER_MAC_LEN
    if payload_start > len(data):
        raise CapsuleError("Capsule truncated: header or header MAC exceeds file size")
    header_bytes = data[header_start:header_end]
    expected_mac = hmac.new(_CAPSULE_AUTH_KEY, header_bytes, hashlib.sha256).digest()
    if not hmac.compare_digest(data[header_end:payload_start], expected_mac):
        raise CapsuleError("Capsule header integrity check failed: HMAC mismatch")

    try:
        metadata = json.loads(header_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CapsuleError(f"Capsule header is not valid JSON: {exc}") from exc
    if not isinstance(metadata, dict):
        raise CapsuleError("Capsule header must be a JSON object")

    if metadata.get("format") != CAPSULE_FORMAT:
        raise CapsuleError(f"Unsupported capsule format: {metadata.get('format')!r}")

    payload = data[payload_start:]
    raw_ir_length = metadata.get("ir_length")
    if isinstance(raw_ir_length, bool) or not isinstance(raw_ir_length, int) or raw_ir_length < 0:
        raise CapsuleError("Capsule header ir_length must be a non-negative integer")
    ir_length = raw_ir_length
    if ir_length > len(payload):
        raise CapsuleError("Capsule truncated: ir_length exceeds payload size")

    ir_bytes = payload[:ir_length]
    if hashlib.sha256(ir_bytes).hexdigest() != metadata.get("ir_sha256"):
        raise CapsuleError("Capsule integrity check failed: IR SHA-256 mismatch")

    assets_meta = metadata.get("assets", {})
    if not isinstance(assets_meta, dict):
        raise CapsuleError("Capsule header assets must be a table")
    asset_offset = ir_length
    assets: dict[str, bytes] = {}
    for rel, info in assets_meta.items():
        if not isinstance(rel, str) or not isinstance(info, dict):
            raise CapsuleError("Capsule header asset entry is not valid")
        offset = info.get("offset")
        length = info.get("length")
        digest = info.get("sha256")
        if (
            isinstance(offset, bool)
            or not isinstance(offset, int)
            or isinstance(length, bool)
            or not isinstance(length, int)
            or not isinstance(digest, str)
        ):
            raise CapsuleError(f"Capsule header asset {rel!r} is not valid")
        if offset < asset_offset or offset + length > len(payload):
            raise CapsuleError(f"Asset {rel!r} offset/length out of bounds")
        if length < 0:
            raise CapsuleError(f"Capsule header asset {rel!r} has a negative length")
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
    sandbox = _validated_sandbox(metadata.get("sandbox", {}))
    project_meta = metadata.get("project", {})
    return CapsuleBundle(ir=ir, sandbox=sandbox, project_meta=project_meta, assets=assets)


def _validated_sandbox(raw: Any) -> dict[str, int]:
    """Validate the capsule header's sandbox table with the shared limit rules."""
    if not isinstance(raw, dict):
        raise CapsuleError("Capsule header sandbox must be a table")
    defaults = {"max_steps": 100_000, "max_depth": 64, "max_allocated_units": 16_384}
    result: dict[str, int] = {}
    for name, default in defaults.items():
        try:
            result[name] = parse_limit_value(
                raw.get(name, default), f"sandbox.{name}", name
            )
        except LimitError as exc:
            raise CapsuleError(f"Capsule header invalid: {exc}") from exc
    return result


def run_capsule(path: Path, output=print, limits=None, overrides=None) -> int:
    """Unpack a capsule and run its IR under embedded sandbox limits. Returns exit code.

    The capsule's own embedded sandbox limits are the base. ``limits`` replaces
    that base when the caller resolved a manifest for this project, and
    ``overrides`` (the CLI flags) are applied last. A capsule can therefore be
    given a bigger budget without repacking it, while a standalone capsule
    still runs under the policy it was packed with.
    """
    bundle = unpack_capsule(path)
    embedded = Limits(**bundle.sandbox)
    base = embedded if limits is None else limits
    effective = resolve_limits(base, overrides)
    vm = VirtualMachine(bundle.ir, output=output, **effective.as_kwargs())
    return vm.run()
