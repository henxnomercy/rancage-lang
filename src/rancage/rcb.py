"""RCB encrypted bytecode container (RCB3).

Format: magic(4)="RCB3" + version(1)=1 + flags(1) + salt(16) + nonce(16)
        + ciphertext_len(4, big-endian) + ciphertext + hmac_sha256(32)

Encryption: stream cipher via HMAC-SHA256 keystream (stdlib only).
Integrity: HMAC-SHA256 over header+ciphertext with derived auth key.
Key derivation: HKDF-SHA256 from master key + salt.
Master key: RANCAGE_RCB_KEY env var (hex/base64/raw utf8) or built-in project key.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
from typing import Any

MAGIC = b"RCB3"
VERSION = 1
SALT_LEN = 16
NONCE_LEN = 16
HMAC_LEN = 32
HEADER_LEN = len(MAGIC) + 1 + 1 + SALT_LEN + NONCE_LEN + 4
_DEFAULT_KEY = b"rancage-rcb3-reference-key-v1"
ENV_KEY = "RANCAGE_RCB_KEY"


class RCBError(ValueError):
    pass


def _load_master_key() -> bytes:
    raw = os.environ.get(ENV_KEY)
    if raw is None:
        return _DEFAULT_KEY
    raw = raw.strip()
    if not raw:
        raise RCBError("RANCAGE_RCB_KEY kosong")
    # try hex
    try:
        if len(raw) % 2 == 0 and all(c in "0123456789abcdefABCDEF" for c in raw):
            b = bytes.fromhex(raw)
            if b:
                return b
    except Exception:
        pass
    # try base64
    try:
        b = base64.b64decode(raw, validate=True)
        if b:
            return b
    except Exception:
        pass
    return raw.encode("utf-8")


def _hkdf_sha256(ikm: bytes, salt: bytes, info: bytes, length: int) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    t = b""
    okm = b""
    c = 1
    while len(okm) < length:
        t = hmac.new(prk, t + info + bytes([c]), hashlib.sha256).digest()
        okm += t
        c += 1
    return okm[:length]


def _keystream(key: bytes, nonce: bytes, length: int) -> bytes:
    out = bytearray()
    counter = 0
    while len(out) < length:
        block = hmac.new(key, nonce + struct.pack(">Q", counter), hashlib.sha256).digest()
        out.extend(block)
        counter += 1
    return bytes(out[:length])


def _xor_bytes(data: bytes, ks: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(data, ks))


def is_encrypted_rcb(data: bytes) -> bool:
    return len(data) >= 4 and data[:4] == MAGIC


def encode_ir(ir: dict[str, Any], key: bytes | None = None) -> bytes:
    plain = json.dumps(ir, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    master = key if key is not None else _load_master_key()
    salt = os.urandom(SALT_LEN)
    nonce = os.urandom(NONCE_LEN)
    material = _hkdf_sha256(master, salt, b"rancage-rcb3", 64)
    enc_key, auth_key = material[:32], material[32:]
    ks = _keystream(enc_key, nonce, len(plain))
    ct = _xor_bytes(plain, ks)
    header = MAGIC + bytes([VERSION, 0]) + salt + nonce + struct.pack(">I", len(ct))
    mac = hmac.new(auth_key, header + ct, hashlib.sha256).digest()
    return header + ct + mac


def decode_ir(data: bytes, key: bytes | None = None) -> dict[str, Any]:
    if len(data) < HEADER_LEN + HMAC_LEN:
        raise RCBError("Bytecode RCB3 terpotong")
    if data[:4] != MAGIC:
        raise RCBError("Magic RCB3 tidak valid")
    ver = data[4]
    if ver != VERSION:
        raise RCBError(f"Versi RCB3 tidak didukung: {ver}")
    # flags = data[5]
    salt = data[6 : 6 + SALT_LEN]
    nonce = data[6 + SALT_LEN : 6 + SALT_LEN + NONCE_LEN]
    ct_len = struct.unpack(">I", data[6 + SALT_LEN + NONCE_LEN : HEADER_LEN])[0]
    expected_len = HEADER_LEN + ct_len + HMAC_LEN
    if len(data) != expected_len:
        raise RCBError("Panjang bytecode RCB3 tidak valid")
    ct = data[HEADER_LEN : HEADER_LEN + ct_len]
    mac = data[HEADER_LEN + ct_len :]
    master = key if key is not None else _load_master_key()
    material = _hkdf_sha256(master, salt, b"rancage-rcb3", 64)
    enc_key, auth_key = material[:32], material[32:]
    header = data[:HEADER_LEN]
    expected_mac = hmac.new(auth_key, header + ct, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected_mac):
        raise RCBError("Integritas bytecode RCB3 gagal diverifikasi (HMAC tidak cocok)")
    ks = _keystream(enc_key, nonce, len(ct))
    plain = _xor_bytes(ct, ks)
    try:
        ir = json.loads(plain.decode("utf-8"))
    except Exception as exc:
        raise RCBError(f"Payload RCB3 tidak valid: {exc}") from exc
    if not isinstance(ir, dict):
        raise RCBError("Payload RCB3 harus berupa object IR")
    return ir


def write_rcb(path: str | os.PathLike[str], ir: dict[str, Any], key: bytes | None = None) -> None:
    with open(path, "wb") as fh:
        fh.write(encode_ir(ir, key=key))


def load_rcb_file(path: str | os.PathLike[str], key: bytes | None = None) -> dict[str, Any]:
    try:
        data = open(path, "rb").read()
    except OSError as exc:
        raise RCBError(f"Tidak bisa membaca bytecode: {exc}") from exc
    return decode_ir(data, key=key)
