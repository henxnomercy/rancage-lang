"""Deterministic text dumps of the AST and IR.

The AST dump is driven by reflection over the dataclasses in ``ast.py`` so a
field added there shows up without touching this module. Anything that is not a
dataclass, container or JSON scalar is an error: silently calling ``str()`` on
an unknown value would make the dump non-reproducible.
"""
from __future__ import annotations

import json
import math
from dataclasses import fields, is_dataclass
from typing import Any


class RancageDumpError(ValueError):
    """The tree contains a value the canonical encoder cannot represent."""


def to_plain(value: Any) -> Any:
    """Reflect dataclasses into ``{"kind": <class>, ...fields}`` trees."""
    if is_dataclass(value) and not isinstance(value, type):
        plain = {"kind": type(value).__name__}
        for field_info in fields(value):
            plain[field_info.name] = to_plain(getattr(value, field_info.name))
        return plain
    if isinstance(value, (list, tuple)):
        return [to_plain(item) for item in value]
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise RancageDumpError(
                    f"Kunci dict tidak didukung saat dump: {type(key).__name__}"
                )
            result[key] = to_plain(item)
        return result
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    raise RancageDumpError(
        f"Nilai tidak didukung saat dump: {type(value).__name__}"
    )


def _float_text(value: float) -> str:
    if math.isnan(value) or math.isinf(value):
        raise RancageDumpError("Float NaN/Inf tidak bisa direpresentasikan sebagai JSON")
    text = repr(value)
    if "e" in text or "E" in text:
        mantissa, _, exponent = text.partition("e" if "e" in text else "E")
        if "." not in mantissa:
            mantissa += ".0"
        return f"{mantissa}e{exponent}"
    if "." not in text:
        text += ".0"
    return text


def _encode(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return _float_text(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=True)
    if isinstance(value, list):
        return "[" + ",".join(_encode(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(
            json.dumps(key, ensure_ascii=True) + ":" + _encode(value[key])
            for key in sorted(value)
        ) + "}"
    raise RancageDumpError(
        f"Nilai tidak didukung saat dump: {type(value).__name__}"
    )


def canonical_json(value: Any) -> str:
    """UTF-8 safe, sorted, compact JSON with a trailing newline."""
    return _encode(to_plain(value)) + "\n"


def dump_ast(program: Any) -> str:
    return canonical_json(program)


def dump_ir(ir: dict[str, Any]) -> str:
    return canonical_json(ir)
