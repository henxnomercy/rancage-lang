# RANCAGE V1 Artifact Architecture

RANCAGE V1 separates source, project policy, bytecode, native-adjacent output, and packaged executables into five artifact types.

| Artifact | Role | Produced by | Consumed by |
|---|---|---|---|
| `.rcg` | Primary RANCAGE source (English or ASCII Sundanese preset) | Editor / `rancage init` | `rancage check`, `run`, `build`, `pack` |
| `rancage.toml` | Project manifest: `[project]` entry/preset, `[sandbox]` limits, `[build]` target/out dir | `rancage init` | `check`, `run`, `build`, `pack` |
| `.rcb` | RANCAGE-IR bytecode in encrypted RCB3 envelope (HMAC-SHA256 + keystream, stdlib only). Legacy plain JSON `.rcb` (IR 0.1/0.2) still readable | `rancage build --target rcb` or `--target all` (default `dist/*.rcb`) | `rancage run`, reference VM, V0 conformance harness |
| `.wasm` | Experimental WebAssembly emitter output | `rancage build --target wasm` or `--target all` (default `dist/*.wasm`) | Node WASM runner |
| `.cage` | V1 sandboxed executable capsule (`RCGCAGE1`, integrity-checked) | `rancage pack` | `rancage run` |

## `.rcb` locations

- Project builds emit `dist/*.rcb` (configurable via `[build].out_dir`).
- V0 conformance fixtures remain plain JSON `.rcb` for harness transparency; the VM accepts both plain JSON and RCB3.
- RCB3 stores random salt, nonce, ciphertext, and an HMAC tag. Editing any byte makes the VM reject the file before execution.
- Master key comes from `RANCAGE_RCB_KEY` (hex, base64, or raw UTF-8); otherwise the reference key is used. A client that runs the VM still holds the key, so RCB3 is tamper-proofing and confidentiality for casual inspection, not a secret vault.

## `.cage` compatibility

In V1, `.cage` is the binary `RCGCAGE1` capsule format produced by `rancage pack`. The CLI still detects and runs legacy UTF-8 `.cage` source files for backward compatibility; new source files should use `.rcg`.

## Typical project layout

```
myapp/
├── rancage.toml
├── src/
│   └── main.rcg
├── assets/
└── dist/
    ├── main.rcb
    ├── main.wasm
    └── myapp.cage
```

## CLI quickstart

```bash
rancage init myapp
cd myapp
rancage check .
rancage run .                 # VM (default) or --target wasm
rancage build . --target all  # dist/main.rcb + dist/main.wasm
rancage pack .                # dist/myapp.cage
```
