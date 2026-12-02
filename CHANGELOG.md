# Changelog

## 0.2.0-alpha.1 — Windows standalone packaging preview

- Established RANCAGE as the public language/project name, with `cage` / `cage.exe` as the short command and executable name.
- Changed source files to `.rcg` and compiled bytecode files to `.rcb`; the legacy `.nova`, `.nvm`, and `.cage` source extensions are no longer canonical, though `.cage` source is still readable for backward compatibility. `.cage` now primarily denotes the `RCGCAGE1` executable capsule.
- Added a pinned, build-time-only PyInstaller dependency.
- Added Windows one-file and one-folder build scripts.
- Added bundled executable smoke tests covering CLI, source execution, bytecode build, and bytecode execution.
- Added a Windows GitHub Actions workflow that uploads standalone build artifacts.
- Added standalone build instructions and third-party notices.
- No intentional change to RANCAGE 0.1 language syntax, semantics, or RANCAGE-IR format.

## 0.1.0 — Initial release

- Initial lexer, parser, AST, static type checker, RANCAGE-IR compiler, reference VM, CLI, examples, and test suite.
