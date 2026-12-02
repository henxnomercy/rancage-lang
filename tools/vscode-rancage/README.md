# RANCAGE Language Support

A zero-dependency VS Code extension for RANCAGE source and artifact files (`.rcg` source, `.rcb` RANCAGE-IR bytecode, `.cage` capsule/legacy).

## Features

- **Syntax highlighting**
  - `source.rancage` TextMate grammar for `.rcg`/`.cage` source — English keywords & Sunda preset keywords, strings, numeric literals, identifiers, operators
  - `source.rancage.ir` TextMate grammar for `.rcb` RANCAGE-IR bytecode — JSON keys (`op`, `functions`, `instructions`, `module`, `version`), strings, numbers, booleans, and `null`
- **Language configuration**
  - Line/block comments, bracket pairs, auto-closing pairs, indentation rules
- **Code snippets** for common patterns:
  - `module`, `modul`
  - `fn`, `pungsi`
  - `main`, `let`, `if`, `while`, `try`, `record`, `print`, `citak`
  - `rancage.toml` project manifest (`rcg-manifest`)
- **Test suite** (`test_extension.mjs`) — validates JSON manifests, grammar compilation, keyword coverage, and snippet content using only stdlib Node.js APIs.

## File extensions

| Extension | Language | Meaning |
|---|---|---|
| `.rcg` | rancage | Primary RANCAGE source file (e.g. `src/main.rcg`) |
| `.cage` | rancage | `RCGCAGE1` binary capsule OR legacy UTF-8 text source |
| `.rcb` | rancage-ir | RANCAGE-IR bytecode (JSON-compatible), e.g. `dist/main.rcb` |

## Installation

```bash
# From VS Code extensions page or ~/.vscode/extensions/
rancage-lang
```

Or point VS Code at this workspace:

```
--extensionDevelopmentPath tools/vscode-rancage
```

## Files

| File | Purpose |
|---|---|
| `package.json` | Extension manifest |
| `language-configuration.json` | Comment/bracket/indentation config |
| `syntaxes/rancage.tmLanguage.json` | TextMate grammar for `.rcg`/`.cage` source (English & Sunda) |
| `syntaxes/rancage-ir.tmLanguage.json` | JSON-compatible TextMate grammar for `.rcb` RANCAGE IR |
| `snippets/rancage.code-snippets` | Reusable code snippets |
| `test_extension.mjs` | Zero-dependency test suite (run with `node --test`) |

## Running Tests

```bash
cd tools/vscode-rancage && node --test test_extension.mjs
```

Expected output: all checks pass; exit code 0.

## Limitations

- No npm dependencies; uses only built-in `node:*` APIs.
- Grammar covers English + Sundanese presets; future language additions are additive.
- Syntax is recursive-descent parser + Pratt expression parser in `src/rancage/parser.py`.

## Contributing

Add new keywords/types/intrinsics by editing `src/rancage/lexer.py` and `src/rancage/parser.py`; update corresponding entries in `rancage.tmLanguage.json`.

---

RANCAGE — Lightweight, Safe, Strong.
