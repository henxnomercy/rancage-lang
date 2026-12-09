ioioio# Plan: VSCode Task Runners for cage run/check

Status: ready to implement in Code mode.

## Context gathered

- CLI verbs from [`build_parser()`](src/rancage/cli.py:29): `check`, `build` (`--target rcb|wasm`, `-o`), `run` (`--max-steps`, `--lang`), `repl`, `targets`.
- Source ext `.cage`, bytecode ext `.rcb` — enforced in [`main()`](src/rancage/cli.py:52).
- Test command from README: `python -m unittest discover -s tests -v`, `PYTHONPATH=src` on POSIX; `run-tests.cmd` on Windows.
- `./cage.cmd` is the adjacent Windows launcher; VS Code tasks call `python -m rancage` so PowerShell does not require `cage` on PATH.
- [`.vscode/settings.json`](.vscode/settings.json:1) already exists (associations + tab size). Nothing else needed there.

## Work item

Create `.vscode/tasks.json` — nothing else. Two files total in `.vscode`, both static JSON.

```json
{
  "version": "2.0.0",
  "tasks": [
    {
      "label": "cage: check",
      "type": "shell",
      "command": "python",
      "args": ["-m", "rancage", "check", "${file}"],
      "group": { "kind": "build", "isDefault": true },
      "problemMatcher": [],
      "options": { "env": { "PYTHONPATH": "${workspaceFolder}/src" } }
    },
    {
      "label": "cage: build rcb",
      "type": "shell",
      "command": "python",
      "args": ["-m", "rancage", "build", "${file}", "-o", "${fileDirname}/${fileBasenameNoExtension}.rcb"],
      "group": "build",
      "problemMatcher": [],
      "options": { "env": { "PYTHONPATH": "${workspaceFolder}/src" } }
    },
    {
      "label": "cage: run",
      "type": "shell",
      "command": "python",
      "args": ["-m", "rancage", "run", "${file}"],
      "group": "test",
      "problemMatcher": [],
      "options": { "env": { "PYTHONPATH": "${workspaceFolder}/src" } }
    },
    {
      "label": "cage: test suite",
      "type": "shell",
      "command": "python",
      "args": ["-m", "unittest", "discover", "-s", "tests", "-v"],
      "options": { "cwd": "${workspaceFolder}", "env": { "PYTHONPATH": "${workspaceFolder}/src" } },
      "group": "test",
      "problemMatcher": []
    }
  ]
}
```

Note: forward slash in `-o` path works on Windows; avoids the JSON escaping mess of `\\`.

## Verification

1. `ctrl+shift+b` on [`examples/hello.cage`](examples/hello.cage:1) → prints `OK: ... valid`.
2. `cage: run` task → prints program output.
3. `cage: test suite` → `Ran 188 tests ... OK` (must stay green).

## Deliberately skipped

- `--lang su` variants of each task — add when Sundanese editing becomes a daily loop.
- `.vscode/launch.json` debugger config — VM is not a CPython-debuggable target; skip until a real need appears.
- `.vscode/extensions.json` recommendations — no extension required to run tasks.
