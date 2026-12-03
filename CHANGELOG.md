# Changelog

## Unreleased

### CLI

- `cage` with no arguments prints the usage block to stderr and exits 2;
  `cage -h` / `cage --help` prints the same block to stdout and exits 0.
  `cage run -h` still shows the run subcommand help.
- `cage run` accepts `--max-steps`, `--max-depth`, and `--max-allocated-units`.
  A value must be a positive ASCII base-10 integer; `0`, negative values, `+5`,
  `1.5`, `1_000`, `0x10`, an empty string, and non-ASCII digits exit 2 without
  running the program. `cage repl` applies the same validation to
  `--max-steps`.
- Fixed `cage run --max-steps`: the flag was accepted but silently ignored, so
  the manifest or built-in step budget always applied.
- Added `cage dump-ast FILE` and `cage dump-ir FILE`, which print canonical JSON
  of the AST and IR for structural diffing; the AST shape is not a stable public
  format.
- The REPL primary prompt is `❯ ` (U+276F plus a space), with an ASCII `> `
  fallback on consoles that cannot encode it.

### Manifest

- Added the optional `[limits]` table to `rancage.toml` for `max_steps`,
  `max_depth`, and `max_allocated_units`. The effective value is CLI flag >
  `[limits]` > `[sandbox]` > built-in default. `[limits]` values follow TOML
  integer syntax (`0x10` and `1_000` are accepted); CLI flag values must be
  plain base-10 text. A bad value is a load error that names the key; an
  unknown key is also a load error.

### Runtime

- `MAX_STRING_LENGTH` is now 10,000,000 (was 1,000,000); the error message
  `"Batas panjang string terlampaui"` is unchanged.
- `<`, `<=`, `>`, and `>=` accept two strings as well as two numbers; strings
  compare lexicographically by Unicode code point.
- `slice` accepts a string only and returns a string; a list argument is a type
  error.
- `int(x)` converts an int, bool, float (truncating toward zero), or base-10
  string; other values are runtime errors.
- The Python VM validates `SETUP_TRY`, `BREAK`, and `CONTINUE` targets when the
  IR is loaded, matching the JavaScript runtime; a target outside
  `[0, len(code)]` is an `IR_FORMAT_ERROR`.

## 0.2.0-alpha.1 — Windows standalone packaging preview

- Established RANCAGE as the public language/project name, with `cage` / `cage.exe` as the short command and executable name.
- Changed source files to `.rcg` and compiled bytecode files to `.rcb`; the legacy `.nova`, `.nvm`, and `.cage` source extensions are no longer canonical, though `.cage` source is still readable for backward compatibility. `.cage` now primarily denotes the `RCGCAGE1` executable capsule.
- Added a pinned, build-time-only PyInstaller dependency.
- Added Windows one-file and one-folder build scripts.
- Added bundled executable smoke tests covering CLI, source execution, bytecode build, and bytecode execution.
- Added a Windows GitHub Actions workflow that uploads standalone build artifacts.
- Added standalone build instructions and third-party notices.
- No intentional change to RANCAGE 0.1 language syntax, semantics, or RANCAGE-IR format in this packaging release.

## 0.1.0 — Initial release

- Initial lexer, parser, AST, static type checker, RANCAGE-IR compiler, reference VM, CLI, examples, and test suite.
