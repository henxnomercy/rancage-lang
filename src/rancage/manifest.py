"""rancage.toml project manifest: parser, validator, and generator (stdlib only)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .limits import LIMIT_NAMES, LimitError, parse_limit_value

try:  # Python 3.11+
    import tomllib  # type: ignore[attr-defined]
    _HAVE_TOMLLIB = True
except ModuleNotFoundError:  # pragma: no cover - fallback for Python 3.10
    _HAVE_TOMLLIB = False


class ManifestError(ValueError):
    """Raised when a rancage.toml is missing, malformed, or invalid."""


@dataclass(frozen=True)
class ProjectConfig:
    name: str = "app"
    version: str = "0.1.0"
    entry: str = "src/main.rcg"
    preset: str = "en"
    assets: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SandboxConfig:
    max_steps: int = 100_000
    max_depth: int = 64
    max_allocated_units: int = 16_384


@dataclass(frozen=True)
class LimitsConfig:
    """Optional runtime limits for ``cage run``.

    Every field is ``None`` when the manifest does not set it, which means
    "use the built-in default" unless a CLI flag overrides it.
    """

    max_steps: int | None = None
    max_depth: int | None = None
    max_allocated_units: int | None = None


@dataclass(frozen=True)
class BuildConfig:
    target: str = "vm"
    out_dir: str = "dist"


@dataclass(frozen=True)
class ManifestConfig:
    project: ProjectConfig
    sandbox: SandboxConfig
    build: BuildConfig
    limits: LimitsConfig = field(default_factory=LimitsConfig)

_PRESETS = {"en", "sunda"}
_TARGETS = {"vm", "wasm"}


def _normalize_preset(preset: str) -> str:
    return "su" if preset == "sunda" else preset


def _parse_toml_fallback(text: str) -> dict[str, Any]:
    """Lightweight TOML subset parser for the rancage.toml schema."""
    result: dict[str, Any] = {}
    section: str | None = None
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip()
            result.setdefault(section, {})
            continue
        if "=" not in line:
            raise ManifestError(f"Invalid TOML line: {raw!r}")
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if value.startswith('"') and value.endswith('"'):
            parsed: Any = value[1:-1]
        elif value.startswith("[") and value.endswith("]"):
            inner = value[1:-1].strip()
            if not inner:
                parsed = []
            else:
                parsed = [v.strip().strip('"') for v in inner.split(",")]
        elif value.lower() in ("true", "false"):
            parsed = value.lower() == "true"
        else:
            try:
                parsed = int(value)
            except ValueError:
                try:
                    parsed = float(value)
                except ValueError:
                    raise ManifestError(f"Cannot parse TOML value: {value!r}")
        if section is None:
            result[key] = parsed
        else:
            result[section][key] = parsed
    return result


def _load_toml(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if _HAVE_TOMLLIB:
        return tomllib.loads(text)
    return _parse_toml_fallback(text)


def _validate_manifest(data: dict[str, Any], path: Path) -> ManifestConfig:
    if not isinstance(data, dict):
        raise ManifestError(f"{path}: top level must be a table")
    project = data.get("project", {})
    sandbox = data.get("sandbox", {})
    build = data.get("build", {})

    if not isinstance(project, dict) or not isinstance(sandbox, dict) or not isinstance(build, dict):
        raise ManifestError(f"{path}: project/sandbox/build must be tables")

    name = str(project.get("name", "app"))
    version = str(project.get("version", "0.1.0"))
    entry = str(project.get("entry", "src/main.rcg"))
    preset = str(project.get("preset", "en"))
    assets = list(project.get("assets", []))
    if preset not in _PRESETS:
        raise ManifestError(f"{path}: project.preset must be one of {sorted(_PRESETS)}, got {preset!r}")
    if not entry or not isinstance(entry, str):
        raise ManifestError(f"{path}: project.entry must be a non-empty string")
    if not isinstance(assets, list) or not all(isinstance(a, str) for a in assets):
        raise ManifestError(f"{path}: project.assets must be an array of strings")

    def sandbox_value(name: str, default: int) -> int:
        try:
            return parse_limit_value(
                sandbox.get(name, default), f"{path}: sandbox.{name}", name
            )
        except LimitError as exc:
            raise ManifestError(str(exc)) from exc

    max_steps = sandbox_value("max_steps", 100_000)
    max_depth = sandbox_value("max_depth", 64)
    max_allocated_units = sandbox_value("max_allocated_units", 16_384)

    target = str(build.get("target", "vm"))
    out_dir = str(build.get("out_dir", "dist"))
    if target not in _TARGETS:
        raise ManifestError(f"{path}: build.target must be one of {sorted(_TARGETS)}, got {target!r}")
    if not out_dir:
        raise ManifestError(f"{path}: build.out_dir must be a non-empty string")

    limits = _validate_limits(data.get("limits"), path)

    return ManifestConfig(
        project=ProjectConfig(name=name, version=version, entry=entry, preset=preset, assets=assets),
        sandbox=SandboxConfig(max_steps=max_steps, max_depth=max_depth, max_allocated_units=max_allocated_units),
        build=BuildConfig(target=target, out_dir=out_dir),
        limits=limits,
    )


def _validate_limits(raw: Any, path: Path) -> LimitsConfig:
    """Validate the optional ``[limits]`` table.

    A malformed value is a load error that names the offending key. An absent
    table means "no manifest limits"; every field stays ``None`` so the CLI
    can tell "not set" apart from "set to the default value".
    """
    if raw is None:
        return LimitsConfig()
    if not isinstance(raw, dict):
        raise ManifestError(f"{path}: limits must be a table")
    unknown = sorted(set(raw) - set(LIMIT_NAMES))
    if unknown:
        raise ManifestError(f"{path}: unknown limits key(s): {', '.join(unknown)}")
    values: dict[str, int | None] = {}
    for name in LIMIT_NAMES:
        if name not in raw:
            values[name] = None
            continue
        try:
            values[name] = parse_limit_value(
                raw[name], f"{path}: limits.{name}", name
            )
        except LimitError as exc:
            raise ManifestError(str(exc)) from exc
    return LimitsConfig(**values)


def load_manifest(path: Path) -> ManifestConfig:
    """Load and validate a rancage.toml manifest."""
    path = Path(path)
    if not path.is_file():
        raise ManifestError(f"Manifest not found: {path}")
    try:
        data = _load_toml(path)
    except ManifestError:
        raise
    except Exception as exc:  # noqa: BLE001 - tomllib/parse errors surface as config errors
        raise ManifestError(f"{path}: failed to parse TOML: {exc}") from exc
    return _validate_manifest(data, path)


def discover_manifest(start_path: Path) -> Path | None:
    """Search upward from a file or directory for the nearest rancage.toml."""
    start = Path(start_path)
    if start.is_file():
        directory = start.parent
    else:
        directory = start
    for candidate in [directory, *directory.parents]:
        manifest = candidate / "rancage.toml"
        if manifest.is_file():
            return manifest
    return None


def render_default_manifest(name: str, preset: str = "en") -> str:
    """Render a clean, commented default rancage.toml."""
    if preset not in _PRESETS:
        raise ManifestError(f"preset must be one of {sorted(_PRESETS)}, got {preset!r}")
    return (
        "# RANCAGE project manifest and sandbox policy\n"
        "\n"
        "[project]\n"
        f'name = "{name}"\n'
        'version = "0.1.0"\n'
        'entry = "src/main.rcg"\n'
        f'preset = "{preset}"\n'
        'assets = []\n'
        "\n"
        "[sandbox]\n"
        "max_steps = 100000\n"
        "max_depth = 64\n"
        "max_allocated_units = 16384\n"
        "\n"
        "# Runtime limits for `cage run`. Omit a key to use the built-in default.\n"
        "# A CLI flag (--max-steps / --max-depth / --max-allocated-units) wins\n"
        "# over these values.\n"
        "[limits]\n"
        "\n"
        "[build]\n"
        'target = "vm"\n'
        'out_dir = "dist"\n'
    )
