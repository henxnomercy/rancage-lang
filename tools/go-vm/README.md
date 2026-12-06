# govm: the RANCAGE native Go VM

Reads RANCAGE-IR 0.2 JSON and executes it opcode by opcode. The oracle is
`src/rancage/vm.py`; where `tools/node-wasm/core.mjs` differs, `vm.py` wins.
Stdlib only, no cgo, no third-party modules.

## Build and test

```
C:/Users/Hendra/dev-tools/go/bin/go.exe test ./...
C:/Users/Hendra/dev-tools/go/bin/go.exe build -o govm.exe .
```

## Run one IR file

```
govm.exe <ir.json> [--max-steps N] [--max-depth N] [--max-allocated-units N]
```

Prints one JSON object on stdout in the `tools/node-wasm/ir-runner.mjs` shape:

```
{"status", "stdout", "exitCode", "errorCategory", "errorMessage"}
```

`errorCategory` is the adapter protocol vocabulary: `OK`, `FILE_ERROR`,
`IR_FORMAT_ERROR`, `RUNTIME_ERROR`, `RESOURCE_LIMIT`, `UNCAUGHT_THROW`.
Exit code 2 signals an input problem, 0 a program outcome.

## Parity

```
py -3 tools/go-vm/parity_go.py [--json-out report.json] [--verbose]
```

Runs every conformance-manifest case (69 conformance IR + 16 source IR = 85)
through `govm.exe` and through the Python reference VM via
`tests/conformance/adapters/python_vm_adapter.py`, both with the S6 gate's
explicit `RUNTIME_LIMITS (1000000, 10000, 1000000)`. The verdict is
Go-vs-Python agreement on status, category, stdout lines and exit code;
`manifest_ok` is the secondary check against the manifest's own expectations.
Current result: `cases=85 pass=85 disagree=0 manifest_ok=85`, with no
`errorMessage` differences either.

## Files

| file | mirrors |
| --- | --- |
| `value.go` | runtime values, `_values_equal`, numeric and string ordering |
| `format.go` | `format_value`, including CPython `repr(float)` |
| `ir.go` | `json.loads` (exact int literals, bare `NaN`/`Infinity` tokens) |
| `validate.go` | `VirtualMachine._validate` |
| `vm.go` | `VirtualMachine._call`, `_run_entry`, allocation charging |
| `ops.go` | `VirtualMachine._binary`, `_call_intrinsic`, `_convert_to_int` |
| `errors.go` | the adapter's category rule |
| `main.go` | `tools/node-wasm/ir-runner.mjs` |

## Deliberate gaps

No output-size cap. `core.mjs` caps printed output at 1 MB / 100k lines; the
Python reference does not, so capping here would make Go disagree with the
oracle on a program the oracle accepts. Add it only if a standalone govm ever
runs untrusted IR without the oracle beside it.

`int()` parse-failure messages use `'%s'` quoting rather than full Python
`repr()`, so a string with embedded quotes or control characters renders
differently. Category and outcome are unaffected.
