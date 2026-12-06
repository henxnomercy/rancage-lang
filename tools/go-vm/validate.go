// IR validation, a line-for-line port of VirtualMachine._validate in
// src/rancage/vm.py. Every failure here is a RancageRuntimeError raised during
// construction, which the adapter protocol reports as IR_FORMAT_ERROR.
package main

import (
	"encoding/json"
	"fmt"
	"math"
	"math/big"
	"strconv"
)

const (
	maxStepsDefault      = 1_000_000
	maxDepthDefault      = 128
	maxDepthCeiling      = 100_000
	maxCollectionSize    = 100_000
	maxStringLength      = 10_000_000
	maxFunctions         = 10_000
	maxInstructionsPerFn = 1_000_000
	maxAllocatedUnits    = 2_000_000
)

var minInt64 = new(big.Int).Neg(new(big.Int).Lsh(big.NewInt(1), 63))
var maxInt64 = new(big.Int).Sub(new(big.Int).Lsh(big.NewInt(1), 63), big.NewInt(1))

func parseBigInt(text string) (*big.Int, bool) {
	n, ok := new(big.Int).SetString(text, 10)
	return n, ok
}

var opsTable = map[string]bool{
	"PUSH": true, "LOAD": true, "STORE": true, "POP": true, "ADD": true,
	"SUB": true, "MUL": true, "DIV": true, "MOD": true, "EQ": true, "NE": true,
	"LT": true, "LE": true, "GT": true, "GE": true, "AND": true, "OR": true,
	"NOT": true, "NEG": true, "JUMP": true, "JUMP_IF_FALSE": true, "CALL": true,
	"RETURN": true, "MAKE_LIST": true, "LIST_GET": true, "LIST_SET": true,
	"MAKE_MAP": true, "MAP_GET": true, "MAP_SET": true, "MAKE_RECORD": true,
	"GET_FIELD": true, "SET_FIELD": true, "STRING_GET": true, "SETUP_TRY": true,
	"POP_TRY": true, "THROW": true, "BREAK": true, "CONTINUE": true,
}

var operandOps = map[string]bool{
	"PUSH": true, "LOAD": true, "STORE": true, "JUMP": true,
	"JUMP_IF_FALSE": true, "SETUP_TRY": true, "BREAK": true, "CONTINUE": true,
	"CALL": true, "MAKE_LIST": true, "MAKE_MAP": true, "MAKE_RECORD": true,
	"GET_FIELD": true, "SET_FIELD": true,
}

var intrinsicArity = map[string]int{
	"print": 1, "len": 1, "push": 2, "pop": 1, "ord": 1, "chr": 1, "slice": 3,
	"map_has": 2, "map_remove": 2, "str": 1, "keys": 1, "int": 1,
}

// inst is one validated instruction.
type inst struct {
	op     string
	target int64  // jump targets, counts, argc
	name   string // variable, field, callee, record name
	konst  Val    // PUSH constant
	fields []string
}

type fnInfo struct {
	params []string
	code   []inst
}

// validateProgram mirrors _validate and returns the executable form.
func validateProgram(prog map[string]any) (entry string, funcs map[string]*fnInfo, records map[string][]string, err error) {
	if prog == nil {
		return "", nil, nil, formatError("Format atau versi RANCAGE-IR tidak didukung")
	}
	format, _ := prog["format"].(string)
	version, _ := prog["version"].(string)
	if format != "RANCAGE-IR" || (version != "0.1" && version != "0.2") {
		return "", nil, nil, formatError("Format atau versi RANCAGE-IR tidak didukung")
	}
	rawFuncs, _ := prog["functions"].(map[string]any)
	entryVal, hasEntry := prog["entry"]
	entryName, entryIsStr := entryVal.(string)
	if rawFuncs == nil || !hasEntry {
		return "", nil, nil, formatError("Tabel fungsi atau entry point tidak valid")
	}
	if _, ok := rawFuncs[entryName]; !ok || !entryIsStr {
		return "", nil, nil, formatError("Tabel fungsi atau entry point tidak valid")
	}
	if len(rawFuncs) > maxFunctions {
		return "", nil, nil, formatError("Bytecode memiliki terlalu banyak fungsi")
	}
	entry = entryName

	// records: Python reads .get("records"); missing and null behave alike.
	records = map[string][]string{}
	if rawRec, ok := prog["records"]; ok && rawRec != nil {
		recMap, isMap := rawRec.(map[string]any)
		if !isMap {
			return "", nil, nil, formatError("Metadata records tidak valid")
		}
		if len(recMap) > 10_000 {
			return "", nil, nil, formatError("Terlalu banyak tipe record")
		}
		for recName, recMetaAny := range recMap {
			if recName == "" {
				return "", nil, nil, formatError("Deklarasi record tidak valid")
			}
			recMeta, ok := recMetaAny.(map[string]any)
			if !ok {
				return "", nil, nil, formatError("Deklarasi record tidak valid")
			}
			fields, ok := recMeta["fields"].([]any)
			if !ok {
				return "", nil, nil, formatError(fmt.Sprintf("Field record '%s' tidak valid", recName))
			}
			names := make([]string, 0, len(fields))
			seen := map[string]bool{}
			for _, fAny := range fields {
				f, ok := fAny.(map[string]any)
				if !ok {
					return "", nil, nil, formatError(fmt.Sprintf("Field definition record '%s' tidak valid", recName))
				}
				rawName, hasName := f["name"]
				if !hasName {
					return "", nil, nil, formatError(fmt.Sprintf("Field definition record '%s' tidak valid", recName))
				}
				if _, hasType := f["type"]; !hasType {
					return "", nil, nil, formatError(fmt.Sprintf("Field definition record '%s' tidak valid", recName))
				}
				fname, ok := rawName.(string)
				if !ok || fname == "" || seen[fname] {
					return "", nil, nil, formatError(fmt.Sprintf("Nama field '%s' tidak valid atau duplikat pada record '%s'", pyStr(rawName), recName))
				}
				seen[fname] = true
				names = append(names, fname)
			}
			records[recName] = names
		}
	}

	funcs = map[string]*fnInfo{}
	for name, fnAny := range rawFuncs {
		if name == "" {
			return "", nil, nil, formatError("Deklarasi fungsi bytecode tidak valid")
		}
		fn, ok := fnAny.(map[string]any)
		if !ok {
			return "", nil, nil, formatError("Deklarasi fungsi bytecode tidak valid")
		}
		rawParams, _ := fn["params"].([]any)
		rawCode, _ := fn["code"].([]any)
		if rawParams == nil || rawCode == nil {
			return "", nil, nil, formatError(fmt.Sprintf("Metadata fungsi '%s' tidak valid", name))
		}
		params := make([]string, 0, len(rawParams))
		paramSet := map[string]bool{}
		for _, p := range rawParams {
			ps, ok := p.(string)
			if !ok || ps == "" || paramSet[ps] {
				return "", nil, nil, formatError(fmt.Sprintf("Metadata fungsi '%s' tidak valid", name))
			}
			paramSet[ps] = true
			params = append(params, ps)
		}
		if len(rawCode) > maxInstructionsPerFn {
			return "", nil, nil, formatError(fmt.Sprintf("Fungsi '%s' memiliki terlalu banyak instruksi", name))
		}
		code := make([]inst, 0, len(rawCode))
		for _, insAny := range rawCode {
			it, err := validateInstruction(insAny, len(rawCode), records, rawFuncs, name)
			if err != nil {
				return "", nil, nil, err
			}
			code = append(code, it)
		}
		funcs[name] = &fnInfo{params: params, code: code}
	}
	return entry, funcs, records, nil
}

func asIndex(v any) (int64, bool) {
	num, ok := v.(json.Number)
	if !ok {
		return 0, false
	}
	text := num.String()
	if !isIntLiteral(text) {
		return 0, false
	}
	n, err := strconv.ParseInt(text, 10, 64)
	if err != nil {
		return 0, false
	}
	return n, true
}

func validateInstruction(insAny any, codeLen int, records map[string][]string, rawFuncs map[string]any, fnName string) (inst, error) {
	bad := func(msg string) (inst, error) { return inst{}, formatError(msg) }
	list, ok := insAny.([]any)
	if !ok || len(list) == 0 {
		return bad(fmt.Sprintf("Instruksi tidak dikenal dalam fungsi '%s'", fnName))
	}
	op, ok := list[0].(string)
	if !ok || !opsTable[op] {
		return bad(fmt.Sprintf("Instruksi tidak dikenal dalam fungsi '%s'", fnName))
	}
	if !operandOps[op] {
		if len(list) != 1 {
			return bad(fmt.Sprintf("Arity instruksi %s tidak valid", op))
		}
		return inst{op: op}, nil
	}
	switch op {
	case "SETUP_TRY", "BREAK", "CONTINUE":
		t, ok := asIndex(arg1(list))
		if len(list) != 2 || !ok || t < 0 || t > int64(codeLen) {
			return bad(fmt.Sprintf("Operand %s tidak valid", op))
		}
		return inst{op: op, target: t}, nil
	case "JUMP", "JUMP_IF_FALSE":
		t, ok := asIndex(arg1(list))
		if len(list) != 2 || !ok || t < 0 || t > int64(codeLen) {
			return bad(fmt.Sprintf("Target %s tidak valid", op))
		}
		return inst{op: op, target: t}, nil
	case "PUSH":
		if len(list) != 2 {
			return bad("Konstanta PUSH tidak valid")
		}
		v, err := validateConstant(list[1])
		if err != nil {
			return inst{}, err
		}
		return inst{op: op, konst: v}, nil
	case "LOAD", "STORE", "GET_FIELD", "SET_FIELD":
		s, ok := arg1(list).(string)
		if len(list) != 2 || !ok || s == "" {
			return bad(fmt.Sprintf("Operand %s tidak valid", op))
		}
		return inst{op: op, name: s}, nil
	case "MAKE_LIST", "MAKE_MAP":
		n, ok := asIndex(arg1(list))
		if len(list) != 2 || !ok || n < 0 {
			return bad(fmt.Sprintf("Operand %s tidak valid", op))
		}
		return inst{op: op, target: n}, nil
	case "CALL":
		if len(list) != 3 {
			return bad("Operand CALL tidak valid")
		}
		callee, isStr := list[1].(string)
		argc, isInt := asIndex(list[2])
		if !isStr || !isInt || argc < 0 {
			return bad("Operand CALL tidak valid")
		}
		if want, isIntrinsic := intrinsicArity[callee]; isIntrinsic {
			if int(argc) != want {
				return bad(fmt.Sprintf("Arity pemanggilan intrinsic '%s' tidak valid", callee))
			}
			return inst{op: op, name: callee, target: argc}, nil
		}
		targetAny, exists := rawFuncs[callee]
		if !exists {
			return bad(fmt.Sprintf("Fungsi target CALL '%s' tidak ditemukan", callee))
		}
		target, isMap := targetAny.(map[string]any)
		if !isMap {
			return bad(fmt.Sprintf("Metadata fungsi target '%s' tidak valid", callee))
		}
		tp, isList := target["params"].([]any)
		if !isList {
			return bad(fmt.Sprintf("Metadata parameter fungsi '%s' tidak valid", callee))
		}
		if int(argc) != len(tp) {
			return bad(fmt.Sprintf("Arity pemanggilan fungsi '%s' tidak valid: diharapkan %d, menerima %d", callee, len(tp), argc))
		}
		return inst{op: op, name: callee, target: argc}, nil
	case "MAKE_RECORD":
		if len(list) != 3 {
			return bad("Operand MAKE_RECORD tidak valid")
		}
		recName, isStr := list[1].(string)
		fieldList, isList := list[2].([]any)
		if !isStr || !isList {
			return bad("Operand MAKE_RECORD tidak valid")
		}
		expected, declared := records[recName]
		if len(records) == 0 || !declared {
			return bad(fmt.Sprintf("Tipe record '%s' tidak ditemukan pada metadata records", recName))
		}
		names := make([]string, 0, len(fieldList))
		for _, f := range fieldList {
			fs, ok := f.(string)
			if !ok {
				return bad(fmt.Sprintf("Field operand MAKE_RECORD tidak cocok dengan deklarasi record '%s'", recName))
			}
			names = append(names, fs)
		}
		if len(names) != len(expected) || !sameMultiset(names, expected) || !unique(names) {
			return bad(fmt.Sprintf("Field operand MAKE_RECORD tidak cocok dengan deklarasi record '%s'", recName))
		}
		return inst{op: op, name: recName, fields: names}, nil
	}
	return bad(fmt.Sprintf("Instruksi tidak dikenal dalam fungsi '%s'", fnName))
}

// arg1 guards index 1 when the arity check already failed.
func arg1(list []any) any {
	if len(list) > 1 {
		return list[1]
	}
	return nil
}

func sameMultiset(a, b []string) bool {
	count := map[string]int{}
	for _, x := range a {
		count[x]++
	}
	for _, x := range b {
		count[x]--
	}
	for _, n := range count {
		if n != 0 {
			return false
		}
	}
	return true
}

func unique(list []string) bool {
	seen := map[string]bool{}
	for _, s := range list {
		if seen[s] {
			return false
		}
		seen[s] = true
	}
	return true
}

// validateConstant mirrors the PUSH checks in _validate: Python accepts only
// None, bool, int, float and str, ints must fit 64 bits, floats must be finite.
func validateConstant(v any) (Val, error) {
	konst, ok := toVal(v)
	if !ok {
		return nil, formatError("Konstanta PUSH tidak valid")
	}
	if isInt(konst) {
		n := asIntVal(konst)
		if n.Cmp(minInt64) < 0 || n.Cmp(maxInt64) > 0 {
			return nil, formatError(fmt.Sprintf("Konstanta integer di luar batas 64-bit: %s", n.String()))
		}
		return n, nil
	}
	if f, isFloat := konst.(float64); isFloat && (math.IsNaN(f) || math.IsInf(f, 0)) {
		return nil, formatError("Konstanta float harus finite")
	}
	return konst, nil
}
