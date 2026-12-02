"""Runtime limit resolution: built-in defaults, manifest, and CLI overrides.

The three tunable execution bounds are the instruction-step budget, the call
depth, and the allocation budget. Each can be set from three places, resolved
with the precedence:

    CLI flag  >  manifest [limits] table  >  built-in default

CLI text must be a positive base-10 integer. TOML values must already be a
positive integer (hex and underscore forms are the TOML parser's business).
Zero, a negative value, a non-integer value, or a float is rejected rather
than clamped, so a limit can never be disabled by accident. Each knob also has
a documented ceiling from ``LIMIT_CEILINGS``.

This module is stdlib only and ASCII only.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# The built-in defaults. These are deliberately NOT raised: a program that needs
# a deeper stack must ask for it explicitly via a flag or a manifest.
DEFAULT_MAX_STEPS = 1_000_000
DEFAULT_MAX_DEPTH = 128
DEFAULT_MAX_ALLOCATED_UNITS = 2_000_000

# The knob names, in the order they are shown in CLI help and docs.
LIMIT_NAMES = ("max_steps", "max_depth", "max_allocated_units")

# Upper bounds for the tunable knobs. A value above its bound is rejected, not
# clamped. The reference VM applies a much smaller runtime ceiling for call
# depth because Python itself has a finite recursion limit.
LIMIT_CEILINGS = {
    "max_steps": 1_000_000_000,
    "max_depth": 100_000,
    "max_allocated_units": 1_000_000_000_000,
}

# CLI flag name -> knob name.
FLAG_TO_LIMIT = {
    "--max-steps": "max_steps",
    "--max-depth": "max_depth",
    "--max-allocated-units": "max_allocated_units",
}


class LimitError(ValueError):
    """Raised when a limit value is not a positive base-10 integer."""


@dataclass(frozen=True)
class Limits:
    """A resolved set of execution limits."""

    max_steps: int = DEFAULT_MAX_STEPS
    max_depth: int = DEFAULT_MAX_DEPTH
    max_allocated_units: int = DEFAULT_MAX_ALLOCATED_UNITS

    def as_kwargs(self) -> dict[str, int]:
        """Return the limits as keyword arguments for :class:`VirtualMachine`."""
        return {
            "max_steps": self.max_steps,
            "max_depth": self.max_depth,
            "max_allocated_units": self.max_allocated_units,
        }


def default_limits() -> Limits:
    """Return the built-in default limits."""
    return Limits(
        max_steps=DEFAULT_MAX_STEPS,
        max_depth=DEFAULT_MAX_DEPTH,
        max_allocated_units=DEFAULT_MAX_ALLOCATED_UNITS,
    )


def parse_limit_value(value: Any, label: str, name: str | None = None) -> int:
    """Validate one limit value and return it as an int.

    Only a positive base-10 integer is accepted. ``bool`` is rejected even
    though it is an ``int`` subclass, and a float is rejected even when it is
    integral, because both would be ambiguous on the command line. When the
    knob name is known, its documented ceiling is enforced too.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise LimitError(f"{label} must be a positive integer, got {value!r}")
    if value < 1:
        raise LimitError(f"{label} must be a positive integer, got {value!r}")
    ceiling = LIMIT_CEILINGS.get(name) if name is not None else None
    if ceiling is not None and value > ceiling:
        raise LimitError(f"{label} must be at most {ceiling}, got {value!r}")
    return value


def parse_limit_text(text: str, label: str, name: str | None = None) -> int:
    """Validate one limit given as CLI text and return it as an int.

    The text must be a plain base-10 integer. Signs, underscores, surrounding
    whitespace, and any other formatting are rejected so that the accepted
    syntax is exactly what the help text advertises.
    """
    if not isinstance(text, str) or not text.isdigit() or not text.isascii():
        raise LimitError(f"{label} must be a positive integer, got {text!r}")
    return parse_limit_value(int(text), label, name)


def limits_from_table(table: dict[str, Any], label: str = "limits") -> Limits:
    """Build :class:`Limits` from a manifest ``[limits]`` table.

    Only the three known keys are read. An unknown key is a load error rather
    than being silently ignored, so a typo cannot quietly leave a limit at its
    default.
    """
    if not isinstance(table, dict):
        raise LimitError(f"{label} must be a table")
    unknown = sorted(set(table) - set(LIMIT_NAMES))
    if unknown:
        raise LimitError(f"unknown {label} key(s): {', '.join(unknown)}")
    defaults = default_limits()
    values = {}
    for name in LIMIT_NAMES:
        if name in table:
            values[name] = parse_limit_value(table[name], f"{label}.{name}", name)
        else:
            values[name] = getattr(defaults, name)
    return Limits(**values)


def resolve_limits(
    manifest: Limits | None = None,
    overrides: dict[str, Any] | None = None,
) -> Limits:
    """Resolve the effective limits.

    ``overrides`` holds CLI-supplied values keyed by knob name. Only the keys
    present in ``overrides`` take effect, so the caller can pass ``None`` for
    "flag not given" and still override a manifest value.
    """
    base = manifest if manifest is not None else default_limits()
    values = {
        "max_steps": base.max_steps,
        "max_depth": base.max_depth,
        "max_allocated_units": base.max_allocated_units,
    }
    for name, value in (overrides or {}).items():
        if value is None:
            continue
        if name not in LIMIT_NAMES:
            raise LimitError(f"unknown limit name: {name}")
        values[name] = parse_limit_value(value, name, name)
    return Limits(**values)
