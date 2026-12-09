// cage: the Python-free RANCAGE command line.
//
// Usage:
//	cage run FILE.rcg [--lang en|su] [--preset en|sunda]
//	                 [--max-steps N] [--max-depth N] [--max-allocated-units N]
//	cage dump-ir FILE.rcg [--lang en|su]
//	cage check FILE.rcg [--lang en|su]
//	cage --version
//
// The compiler is not reimplemented here. The self-host compiler (selfhost/src)
// is frozen once, on Python, into compiler-ir.json by tools/freeze_compiler.py,
// and this binary embeds that IR. Compiling a program therefore means running
// the frozen compiler on this same VM with a spliced driver, then running the
// IR it prints. No Python, no second process, no temp files.
//
// FILE.json (a plain IR file) still goes down the legacy govm path in main.go,
// so the parity harness keeps working unchanged.
package main

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"strings"
)

//go:embed compiler-ir.json
var compilerIRRaw []byte

// cageVersion mirrors src/rancage/__init__.py __version__.
const cageVersion = "0.2.0a1"

// The frozen compiler is a ~269 KB program: it needs far more budget than the
// IR-runner defaults. These are not user-tunable because they bound the
// compiler, not the program being compiled.
const (
	compileMaxSteps int64 = 4_000_000_000
	compileMaxDepth int64 = maxDepthCeiling
	compileMaxUnits int64 = 1_000_000_000_000
)

// cageArgs is one parsed command line.
type cageArgs struct {
	command  string
	target   string
	lang     string
	maxSteps int64
	maxDepth int64
	maxUnits int64
}

// isCageCall reports whether argv asks for the toolchain interface rather than
// the legacy IR-runner interface (whose first argument is a .json path).
func isCageCall(argv []string) bool {
	if len(argv) == 0 {
		return false
	}
	switch argv[0] {
	case "run", "dump-ir", "check", "version", "--version", "-h", "--help":
		return true
	}
	return false
}

func cageUsage() string {
	return "RANCAGE " + cageVersion + "\n" +
		"\n" +
		"Pakai: cage <perintah> [opsi] [berkas]\n" +
		"\n" +
		"Perintah:\n" +
		"  run      jalankan berkas .rcg\n" +
		"  check    periksa sintaks dan tipe, tanpa menjalankan\n" +
		"  dump-ir  cetak IR kanonik sebagai JSON\n" +
		"  version  tampilkan versi\n" +
		"\n" +
		"Opsi:\n" +
		"  --lang en|su          preset keyword (default: en)\n" +
		"  --preset en|sunda     alias untuk --lang\n" +
		"  --max-steps N         batas instruksi program\n" +
		"  --max-depth N         batas kedalaman pemanggilan\n" +
		"  --max-allocated-units N  batas unit alokasi memori\n"
}

// parseCageArgs reads the toolchain command line. It returns an error message
// rather than exiting so callers can print usage the way the Python CLI does.
func parseCageArgs(argv []string) (cageArgs, string) {
	out := cageArgs{
		command:  argv[0],
		lang:     "en",
		maxSteps: maxStepsDefault,
		maxDepth: maxDepthDefault,
		maxUnits: int64(maxAllocatedUnits),
	}
	if out.command == "version" || out.command == "--version" {
		out.command = "version"
		return out, ""
	}
	if out.command == "-h" || out.command == "--help" {
		out.command = "help"
		return out, ""
	}

	i := 1
	for i < len(argv) {
		a := argv[i]
		switch a {
		case "--lang", "--preset":
			if i+1 >= len(argv) {
				return out, "Error: " + a + " membutuhkan nilai\n"
			}
			v := argv[i+1]
			if v == "sunda" {
				v = "su"
			}
			if v != "en" && v != "su" {
				return out, "Error: preset bahasa tidak didukung: " + v + "\n"
			}
			out.lang = v
			i += 2
		case "--max-steps", "--max-depth", "--max-allocated-units":
			if i+1 >= len(argv) {
				return out, "Error: " + a + " membutuhkan nilai\n"
			}
			n, err := strconv.ParseInt(argv[i+1], 10, 64)
			if err != nil || n <= 0 {
				return out, "Error: " + a + " harus bilangan bulat positif\n"
			}
			switch a {
			case "--max-steps":
				out.maxSteps = n
			case "--max-depth":
				out.maxDepth = n
			default:
				out.maxUnits = n
			}
			i += 2
		default:
			if strings.HasPrefix(a, "-") {
				return out, "Error: opsi tidak dikenal: " + a + "\n"
			}
			if out.target != "" {
				return out, "Error: terlalu banyak berkas\n"
			}
			out.target = a
			i++
		}
	}
	if out.target == "" {
		return out, "Error: perintah " + out.command + " membutuhkan berkas .rcg\n"
	}
	return out, ""
}

// spliceCompiler builds one runnable program: the frozen compiler IR with its
// placeholder main replaced by a driver that compiles source. The source
// travels as a JSON string operand, so no .rcg literal escaping is involved.
func spliceCompiler(source, lang string) ([]byte, error) {
	var doc map[string]any
	dec := json.NewDecoder(strings.NewReader(string(compilerIRRaw)))
	dec.UseNumber()
	if err := dec.Decode(&doc); err != nil {
		return nil, fmt.Errorf("compiler IR tidak valid: %w", err)
	}
	funcs, ok := doc["functions"].(map[string]any)
	if !ok {
		return nil, fmt.Errorf("compiler IR tidak punya tabel fungsi")
	}
	if _, ok := funcs["ir_dump"]; !ok {
		return nil, fmt.Errorf("compiler IR tidak mengekspos ir_dump")
	}
	num := func(text string) json.Number { return json.Number(text) }
	funcs["main"] = map[string]any{
		"code": []any{
			[]any{"PUSH", source},
			[]any{"PUSH", lang},
			[]any{"CALL", "ir_dump", num("2")},
			[]any{"CALL", "print", num("1")},
			[]any{"POP"},
			[]any{"PUSH", num("0")},
			[]any{"RETURN"},
			[]any{"PUSH", nil},
			[]any{"RETURN"},
		},
		"param_types": []any{},
		"params":      []any{},
		"return_type": "int",
	}
	return json.Marshal(doc)
}

// compileSource runs the frozen compiler on user source. It returns the IR text
// the compiler printed, or an error message in the compiler's own words.
func compileSource(source, lang string) (string, string) {
	program, err := spliceCompiler(source, lang)
	if err != nil {
		return "", err.Error()
	}
	lines, _, verr := execIR(program, compileMaxSteps, compileMaxDepth, compileMaxUnits)
	if verr != nil {
		return "", verr.Error()
	}
	if len(lines) == 0 {
		return "", "compiler tidak menghasilkan IR"
	}
	text := lines[0]
	if strings.HasPrefix(text, "ERROR:") {
		return "", strings.TrimSpace(text[len("ERROR:"):])
	}
	return text, ""
}

// cageMain runs one toolchain command and returns the process exit code.
func cageMain(argv []string) int {
	args, problem := parseCageArgs(argv)
	if problem != "" {
		os.Stderr.WriteString(problem)
		os.Stderr.WriteString(cageUsage())
		return 2
	}
	switch args.command {
	case "version":
		os.Stdout.WriteString("RANCAGE " + cageVersion + "\n")
		return 0
	case "help":
		os.Stdout.WriteString(cageUsage())
		return 0
	}

	raw, err := os.ReadFile(args.target)
	if err != nil {
		fmt.Fprintf(os.Stderr, "Error: tidak bisa membaca %s\n", args.target)
		return 1
	}
	irText, compileErr := compileSource(string(raw), args.lang)
	if compileErr != "" {
		fmt.Fprintf(os.Stderr, "Error: %s\n", compileErr)
		return 1
	}

	if args.command == "dump-ir" {
		os.Stdout.WriteString(irText + "\n")
		return 0
	}
	if args.command == "check" {
		os.Stdout.WriteString("OK: " + args.target + " valid (RANCAGE " + cageVersion + ")\n")
		return 0
	}

	// run: execute the compiled IR on this same VM under the user's limits.
	lines, exit, verr := execIR([]byte(irText), args.maxSteps, args.maxDepth, args.maxUnits)
	stdout := joinStdout(lines)
	if verr != nil {
		os.Stderr.WriteString(stdout)
		if stdout != "" && !strings.HasSuffix(stdout, "\n") {
			os.Stderr.WriteString("\n")
		}
		fmt.Fprintf(os.Stderr, "Error: %s\n", verr.Error())
		return 1
	}
	os.Stdout.WriteString(stdout)
	if exit == nil {
		return 0
	}
	return int(exit.Int64())
}
