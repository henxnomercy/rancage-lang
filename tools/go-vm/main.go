// govm: RANCAGE native Go VM.
//
// Usage: govm <ir.json> [--max-steps N] [--max-depth N] [--max-allocated-units N]
//
// Prints one JSON object on stdout, the same shape tools/node-wasm/ir-runner.mjs
// prints: {"status","stdout","exitCode","errorCategory","errorMessage"}. stdout
// is the printed lines joined with newlines plus a trailing newline, or "".
//
// Exit codes follow ir-runner.mjs: 2 for input problems (FILE_ERROR,
// IR_FORMAT_ERROR), 0 for program outcomes, 2 with a usage line when the path
// is missing.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"math/big"
	"os"
	"strings"
)

// joinStdout mirrors core.mjs joinStdout, which mirrors Python's print.
func joinStdout(lines []string) string {
	if len(lines) == 0 {
		return ""
	}
	return strings.Join(lines, "\n") + "\n"
}

// emit prints the result envelope in the ir-runner.mjs field order.
func emit(status, stdout string, exit *big.Int, category, message string) {
	parts := []string{
		`"status": ` + jsonStr(status),
		`"stdout": ` + jsonStr(stdout),
		`"exitCode": ` + nullOr(exit),
		`"errorCategory": ` + jsonStr(category),
		`"errorMessage": ` + optJSONStr(message),
	}
	os.Stdout.WriteString("{" + strings.Join(parts, ", ") + "}\n")
}

func nullOr(exit *big.Int) string {
	if exit == nil {
		return "null"
	}
	return exit.String()
}

func jsonStr(s string) string {
	b, _ := json.Marshal(s)
	return string(b)
}

func optJSONStr(s string) string {
	if s == "" {
		return "null"
	}
	return jsonStr(s)
}

// orderFlagsFirst moves every "-flag value" pair ahead of the positional
// arguments, so both "govm ir.json --max-steps N" and "govm --max-steps N
// ir.json" work: Go's flag package stops parsing at the first positional.
// Every flag here takes a value, so a bare "-h" swallows the next argument;
// that only affects the usage line.
func orderFlagsFirst(argv []string) []string {
	var flags, rest []string
	for i := 0; i < len(argv); i++ {
		a := argv[i]
		switch {
		case strings.HasPrefix(a, "-") && !strings.Contains(a, "=") && i+1 < len(argv):
			flags = append(flags, a, argv[i+1])
			i++
		case strings.HasPrefix(a, "-"):
			flags = append(flags, a)
		default:
			rest = append(rest, a)
		}
	}
	return append(flags, rest...)
}

// execIR runs one IR document on this VM and returns the printed lines, the
// program exit code, and any error. The error carries its adapter category
// (FILE_ERROR, IR_FORMAT_ERROR, RESOURCE_LIMIT, UNCAUGHT_THROW, RUNTIME_ERROR)
// so callers decide their own reporting shape. Both the legacy runner and the
// cage toolchain go through here, so there is one interpreter.
func execIR(raw []byte, steps, depth, units int64) ([]string, *big.Int, error) {
	doc, err := loadIR(raw)
	if err != nil {
		return nil, nil, &vmError{catFile, err.Error()}
	}
	entry, funcs, records, err := validateProgram(doc)
	if err != nil {
		return nil, nil, &vmError{catFormat, err.Error()}
	}
	vm := &VM{
		entry:    entry,
		funcs:    funcs,
		records:  records,
		maxSteps: steps,
		maxDepth: depth,
		maxUnits: units,
	}
	exit, err := vm.Run()
	if err != nil {
		return vm.lines, nil, err
	}
	return vm.lines, exit, nil
}

func main() {
	// The toolchain interface (run / dump-ir / check / version) is a different
	// contract from the IR runner, so it dispatches before flag parsing. A bare
	// .json path keeps the legacy govm behaviour the parity harness expects.
	if isCageCall(os.Args[1:]) {
		os.Exit(cageMain(os.Args[1:]))
	}

	maxSteps := flag.Int64("max-steps", maxStepsDefault, "step budget")
	maxDepth := flag.Int64("max-depth", maxDepthDefault, "call depth budget")
	maxUnits := flag.Int64("max-allocated-units", int64(maxAllocatedUnits), "allocation budget")
	// Go's flag package stops at the first non-flag argument, so accept the
	// path before or after the limits by reordering argv.
	flag.CommandLine.Parse(orderFlagsFirst(os.Args[1:]))
	if flag.NArg() != 1 {
		fmt.Fprintln(os.Stderr, "usage: govm <ir.json> [--max-steps N] [--max-depth N] [--max-allocated-units N]")
		os.Exit(2)
	}

	raw, err := os.ReadFile(flag.Arg(0))
	if err != nil {
		emit("error", "", nil, catFile, err.Error())
		os.Exit(2)
	}
	lines, exit, err := execIR(raw, *maxSteps, *maxDepth, *maxUnits)
	if err != nil {
		emit("error", joinStdout(lines), nil, categoryOfErr(err), err.Error())
		if cat := categoryOfErr(err); cat == catFile || cat == catFormat {
			os.Exit(2)
		}
		os.Exit(0)
	}
	emit("pass", joinStdout(lines), exit, "OK", "")
}
