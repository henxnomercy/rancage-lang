// Unit checks for the places where a silent divergence from the Python
// reference is cheapest to miss: float repr, numeric semantics, error
// categories, the Python-JSON pre-parse, cycle-safe formatting, and throw
// unwinding across frames.
package main

import (
	"math"
	"strings"
	"testing"
)

func TestPyFloatRepr(t *testing.T) {
	cases := []struct {
		in   float64
		want string
	}{
		{0.0, "0.0"},
		{math.Copysign(0, -1), "-0.0"},
		{1.5, "1.5"},
		{0.1, "0.1"},
		{1.0 / 3.0, "0.3333333333333333"},
		{1234567890.0, "1234567890.0"},
		{1e16, "1e+16"},
		{1e-4, "0.0001"},
		{1e-5, "1e-05"},
		{-1e-5, "-1e-05"},
		{1e20, "1e+20"},
		{math.NaN(), "nan"},
		{math.Inf(1), "inf"},
		{math.Inf(-1), "-inf"},
	}
	for _, c := range cases {
		if got := pyFloatRepr(c.in); got != c.want {
			t.Errorf("pyFloatRepr(%v) = %q, want %q", c.in, got, c.want)
		}
	}
}

func TestBinaryNumericSemantics(t *testing.T) {
	vm := &VM{maxUnits: int64(maxAllocatedUnits)} // string ADD charges allocation
	maxI, _ := parseBigInt("9223372036854775807")
	minI, _ := parseBigInt("-9223372036854775808")
	one := bigInt(1)

	cases := []struct {
		op   string
		a, b Val
		want string // formatted result, or "ERR:<message>"
	}{
		{"ADD", maxI, one, "ERR:Integer overflow pada operasi penjumlahan"},
		{"SUB", minI, one, "ERR:Integer overflow pada operasi pengurangan"},
		{"MUL", maxI, bigInt(2), "ERR:Integer overflow pada operasi perkalian"},
		{"MOD", bigInt(-7), bigInt(3), "2"},
		{"MOD", bigInt(7), bigInt(-3), "-2"},
		{"MOD", -7.0, 3.5, "0.0"},
		{"MOD", 7.0, -2.5, "-0.5"},
		{"DIV", bigInt(1), bigInt(3), "0.3333333333333333"},
		{"DIV", bigInt(10), bigInt(4), "2.5"},
		{"DIV", bigInt(1), bigInt(0), "ERR:Pembagian dengan nol"},
		{"DIV", 1.0, 0.0, "ERR:Pembagian dengan nol"},
		{"ADD", "halo ", "dunia", "halo dunia"},
		{"ADD", "x", 1, "ERR:Operasi membutuhkan angka"},
		{"LT", math.NaN(), 1.0, "false"},
		{"GE", math.NaN(), 1.0, "false"},
		{"LT", "abc", "abd", "true"},
		{"EQ", bigInt(1), true, "false"},
		{"EQ", 1.0, bigInt(1), "true"},
		{"AND", false, "bukan bool", "false"}, // short-circuit: b is never checked
		{"OR", true, "bukan bool", "true"},
		{"AND", true, "bukan bool", "ERR:Operasi membutuhkan boolean"},
	}
	for _, c := range cases {
		got, err := vm.binary(c.op, c.a, c.b)
		if wantMsg, isErr := strings.CutPrefix(c.want, "ERR:"); isErr {
			if err == nil {
				t.Errorf("%s(%v,%v): want error %q, got %v", c.op, c.a, c.b, wantMsg, got)
				continue
			}
			if err.Error() != wantMsg {
				t.Errorf("%s: error %q, want %q", c.op, err.Error(), wantMsg)
			}
			continue
		}
		if err != nil {
			t.Errorf("%s(%v,%v): unexpected error: %v", c.op, c.a, c.b, err)
			continue
		}
		if s := formatValue(got, nil, 0); s != c.want {
			t.Errorf("%s(%v,%v) = %q, want %q", c.op, c.a, c.b, s, c.want)
		}
	}
}

func TestCategoryByMessage(t *testing.T) {
	cases := []struct {
		msg  string
		want string
	}{
		{"Batas instruksi program terlampaui", catLimit},
		{"Batas kedalaman pemanggilan fungsi terlampaui (maksimum 100000)", catLimit},
		{"Batas alokasi memori program terlampaui", catLimit},
		{"Batas kapasitas koleksi terlampaui", catLimit},
		{"Batas panjang string terlampaui", catLimit},
		{"Kesalahan tidak tertangkap (uncaught throw): boom", catThrow},
		// The trap: "di luar batas" is an ordinary runtime error, not a limit.
		{"Indeks string di luar batas: 5 (panjang 3)", catRuntime},
		{"Argumen slice di luar batas yang valid", catRuntime},
	}
	for _, c := range cases {
		if got := categoryOfErr(rtError(c.msg)); got != c.want {
			t.Errorf("categoryOfErr(%q) = %s, want %s", c.msg, got, c.want)
		}
	}
	if got := categoryOfErr(formatError("K")); got != catFormat {
		t.Errorf("validate-phase category = %s, want %s", got, catFormat)
	}
}

func TestRewritePythonNums(t *testing.T) {
	in := `{"a": NaN, "b": Infinity, "c": -Infinity, "d": "NaN literal", "e": "\"Infinity\"", "f": 1.5}`
	want := `{"a": {"$pyfloat":"NaN"}, "b": {"$pyfloat":"+Inf"}, "c": {"$pyfloat":"-Inf"}, ` +
		`"d": "NaN literal", "e": "\"Infinity\"", "f": 1.5}`
	if got := string(rewritePythonNums([]byte(in))); got != want {
		t.Errorf("rewritePythonNums:\n got %s\nwant %s", got, want)
	}
}

func TestConstantsKeepExactIntsAndRejectNonFinite(t *testing.T) {
	doc, err := loadIR([]byte(`{"format":"RANCAGE-IR","version":"0.2","entry":"main",` +
		`"records":{},"functions":{"main":{"params":[],"code":[` +
		`["PUSH",9007199254740993],["PUSH",1e-5],["PUSH",Infinity]]}}}`))
	if err != nil {
		t.Fatalf("loadIR: %v", err)
	}
	_, _, _, verr := validateProgram(doc)
	if verr == nil {
		t.Fatal("expected a validate error for the non-finite constant")
	}
	if categoryOfErr(verr) != catFormat {
		t.Errorf("validate category = %s, want %s", categoryOfErr(verr), catFormat)
	}
	// Drop the Infinity instruction: the int above 2^53 must stay exact and 1e-5
	// must stay a float, because constants keep their literal text.
	fn := doc["functions"].(map[string]any)["main"].(map[string]any)
	fn["code"] = fn["code"].([]any)[:2]
	_, funcs, _, err := validateProgram(doc)
	if err != nil {
		t.Fatalf("validateProgram: %v", err)
	}
	code := funcs["main"].code
	if got := formatValue(code[0].konst, nil, 0); got != "9007199254740993" {
		t.Errorf("int constant = %s, want 9007199254740993", got)
	}
	if got := formatValue(code[1].konst, nil, 0); got != "1e-05" {
		t.Errorf("float constant = %s, want 1e-05", got)
	}
}

func TestFormatValueContainers(t *testing.T) {
	list := newList([]Val{bigInt(1), "dua"})
	if got := formatValue(list, nil, 0); got != "[1, 'dua']" {
		t.Errorf("list = %q", got)
	}
	m := newMap()
	m.set("b", bigInt(2))
	m.set("a", "s")
	if got := formatValue(m, nil, 0); got != "{'b': 2, 'a': 's'}" {
		t.Errorf("map insertion order must be kept: %q", got)
	}
	rec := newRecord("Titik", m)
	if got := formatValue(rec, nil, 0); got != "Titik {'b': 2, 'a': 's'}" {
		t.Errorf("record = %q", got)
	}
	// Self-referencing containers print <cycle> instead of recursing.
	cyc := newList(nil)
	cyc.items = []Val{cyc}
	if got := formatValue(cyc, nil, 0); got != "[<cycle>]" {
		t.Errorf("cycle = %q", got)
	}
	// A nested cycle stops at the repeated object, not at the depth ceiling.
	deep := newList([]Val{newList([]Val{newList(nil)})})
	mid := deep.items[0].(*ListVal)
	inner := mid.items[0].(*ListVal)
	inner.items = []Val{deep}
	if got := formatValue(deep, nil, 0); got != "[[[<cycle>]]]" {
		t.Errorf("nested cycle = %q", got)
	}
	// Depth past MAX_FORMAT_DEPTH collapses without a cycle.
	nest := newList(nil)
	head := nest
	for i := 0; i < 40; i++ {
		child := newList(nil)
		head.items = []Val{child}
		head = child
	}
	wantDeep := strings.Repeat("[", maxFormatDepth+1) + "[...]" + strings.Repeat("]", maxFormatDepth+1)
	if got := formatValue(nest, nil, 0); got != wantDeep {
		t.Errorf("deep collapse = %q, want %q", got, wantDeep)
	}
}

func TestValuesEqualIsStructural(t *testing.T) {
	seen := map[[2]int64]bool{}
	a := newList([]Val{bigInt(1), "x"})
	b := newList([]Val{bigInt(1), "x"})
	if !valuesEqual(a, b, seen) {
		t.Error("distinct lists with equal contents must compare equal")
	}
	if valuesEqual(a, "x", seen) {
		t.Error("list and str must not compare equal")
	}
	// Cyclic structures must terminate: the pair guard answers True.
	c1, c2 := newList(nil), newList(nil)
	c1.items = []Val{c1}
	c2.items = []Val{c2}
	if !valuesEqual(c1, c2, seen) {
		t.Error("cyclic lists with equal shape must compare equal")
	}
}

// runProgram is the whole pipeline for one IR document: load, validate, run.
func runProgram(t *testing.T, doc string) (category, message, stdout, exit string) {
	t.Helper()
	parsed, err := loadIR([]byte(doc))
	if err != nil {
		t.Fatalf("loadIR: %v", err)
	}
	entry, funcs, records, verr := validateProgram(parsed)
	if verr != nil {
		return categoryOfErr(verr), verr.Error(), "", ""
	}
	vm := &VM{entry: entry, funcs: funcs, records: records,
		maxSteps: maxStepsDefault, maxDepth: maxDepthDefault, maxUnits: int64(maxAllocatedUnits)}
	result, rerr := vm.Run()
	if rerr != nil {
		return categoryOfErr(rerr), rerr.Error(), joinStdout(vm.lines), ""
	}
	return "OK", "", joinStdout(vm.lines), result.String()
}

func TestNegOverflowsOnlyAtMinInt64(t *testing.T) {
	minDoc := `{"format":"RANCAGE-IR","version":"0.2","entry":"main","records":{},
		"functions":{"main":{"params":[],"code":[["PUSH",-9223372036854775808],["NEG"],["RETURN"]]}}}`
	cat, msg, _, _ := runProgram(t, minDoc)
	if cat != catRuntime || msg != "Integer overflow pada operasi negasi" {
		t.Errorf("NEG(MIN_INT64) = %s %q", cat, msg)
	}
	maxDoc := `{"format":"RANCAGE-IR","version":"0.2","entry":"main","records":{},
		"functions":{"main":{"params":[],"code":[["PUSH",9223372036854775807],["NEG"],["RETURN"]]}}}`
	if _, _, _, exit := runProgram(t, maxDoc); exit != "-9223372036854775807" {
		t.Errorf("NEG(MAX_INT64) exit = %s", exit)
	}
}

func TestUncaughtThrowMessage(t *testing.T) {
	doc := `{"format":"RANCAGE-IR","version":"0.2","entry":"main","records":{},
		"functions":{"main":{"params":[],"code":[["PUSH","boom"],["THROW"]]}}}`
	cat, msg, _, _ := runProgram(t, doc)
	if cat != catThrow {
		t.Errorf("category = %s, want %s", cat, catThrow)
	}
	if msg != "Kesalahan tidak tertangkap (uncaught throw): boom" {
		t.Errorf("message = %q", msg)
	}
	// A non-string throw value is formatted with format_value.
	valDoc := `{"format":"RANCAGE-IR","version":"0.2","entry":"main","records":{},
		"functions":{"main":{"params":[],"code":[["PUSH",1],["PUSH",2],["MAKE_LIST",2],["THROW"]]}}}`
	_, valMsg, _, _ := runProgram(t, valDoc)
	if valMsg != "Kesalahan tidak tertangkap (uncaught throw): [1, 2]" {
		t.Errorf("list throw message = %q", valMsg)
	}
}

func TestHandlerCatchesThrowAcrossFrames(t *testing.T) {
	// f throws; main wraps the CALL in SETUP_TRY/POP_TRY, so the value lands in
	// `caught` at the handler and the program finishes normally.
	doc := `{"format":"RANCAGE-IR","version":"0.2","entry":"main","records":{},"functions":{
		"main":{"params":[],"code":[
		  ["PUSH",0],["STORE","caught"],
		  ["SETUP_TRY",7],
		  ["CALL","f",0],["POP"],
		  ["POP_TRY"],["JUMP",11],
		  ["STORE","caught"],
		  ["LOAD","caught"],["CALL","print",1],
		  ["PUSH",0],["RETURN"]
		]},
		"f":{"params":[],"code":[["PUSH","ditangkap"],["THROW"]]}}}`
	cat, msg, stdout, exit := runProgram(t, doc)
	if cat != "OK" {
		t.Fatalf("category = %s, message = %q", cat, msg)
	}
	if stdout != "ditangkap\n" {
		t.Errorf("stdout = %q, want ditangkap", stdout)
	}
	if exit != "0" {
		t.Errorf("exit = %s, want 0", exit)
	}
}

func TestPrintAndExitCode(t *testing.T) {
	doc := `{"format":"RANCAGE-IR","version":"0.2","entry":"main","records":{},
		"functions":{"main":{"params":[],"code":[
		["PUSH","satu"],["CALL","print",1],
		["PUSH",2],["PUSH",3],["ADD"],["CALL","print",1],
		["PUSH",7],["RETURN"]]}}}`
	cat, msg, stdout, exit := runProgram(t, doc)
	if cat != "OK" || msg != "" {
		t.Fatalf("category = %s, message = %q", cat, msg)
	}
	if stdout != "satu\n5\n" {
		t.Errorf("stdout = %q", stdout)
	}
	if exit != "7" {
		t.Errorf("exit = %s, want 7", exit)
	}
	// A non-int return from main is a runtime error, like the oracle.
	badDoc := `{"format":"RANCAGE-IR","version":"0.2","entry":"main","records":{},
		"functions":{"main":{"params":[],"code":[["PUSH","x"],["RETURN"]]}}}`
	badCat, badMsg, _, _ := runProgram(t, badDoc)
	if badCat != catRuntime || badMsg != "Fungsi main harus mengembalikan int atau void" {
		t.Errorf("main return = %s %q", badCat, badMsg)
	}
}
