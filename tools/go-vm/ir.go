// IR loading for the native Go VM.
//
// The oracle is Python's json.loads + VirtualMachine._validate, which both
// work on plain dynamic values, so this decoder produces the same shape:
// nil / bool / string / json.Number (exact text kept, so int64 constants are
// never rounded through float64) / []any / map[string]any.
//
// One gap against encoding/json: Python's json accepts the bare tokens
// NaN / Infinity / -Infinity, which encoding/json rejects. rewritePythonNums
// turns those tokens, outside string literals only, into marker objects that
// toVal maps back to the matching float64.
package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"math"
	"strconv"
)

// pyNumMarker is the object key rewritePythonNums injects for NaN/Infinity.
const pyNumMarker = "$pyfloat"

func loadIR(raw []byte) (map[string]any, error) {
	fixed := rewritePythonNums(raw)
	dec := json.NewDecoder(bytes.NewReader(fixed))
	dec.UseNumber()
	var doc any
	if err := dec.Decode(&doc); err != nil {
		return nil, err
	}
	// Trailing garbage after one document must fail, like json.loads.
	if dec.More() {
		return nil, errors.New("extra data after JSON document")
	}
	prog, ok := doc.(map[string]any)
	if !ok {
		return nil, nil // caller raises the format error, mirroring Python order
	}
	return prog, nil
}

// rewritePythonNums replaces bare NaN / Infinity / -Infinity tokens that sit
// outside string literals with marker objects. Everything else is copied byte
// for byte.
func rewritePythonNums(raw []byte) []byte {
	var out bytes.Buffer
	inString := false
	for i := 0; i < len(raw); {
		c := raw[i]
		if inString {
			out.WriteByte(c)
			if c == '\\' && i+1 < len(raw) {
				i++
				out.WriteByte(raw[i])
			} else if c == '"' {
				inString = false
			}
			i++
			continue
		}
		switch {
		case c == '"':
			inString = true
			out.WriteByte(c)
			i++
		case bytes.HasPrefix(raw[i:], []byte("NaN")):
			out.WriteString(`{"$pyfloat":"NaN"}`)
			i += 3
		case bytes.HasPrefix(raw[i:], []byte("Infinity")):
			out.WriteString(`{"$pyfloat":"+Inf"}`)
			i += 8
		case c == '-' && bytes.HasPrefix(raw[i+1:], []byte("Infinity")):
			out.WriteString(`{"$pyfloat":"-Inf"}`)
			i += 9
		default:
			out.WriteByte(c)
			i++
		}
	}
	return out.Bytes()
}

// toVal converts one decoded JSON element into a runtime Val. Numbers follow
// Python json.loads: integer literal text becomes int (big.Int), everything
// else becomes float. Containers stay raw ([]any / map[string]any) so the
// validator can reject them as constants the way Python does.
func toVal(v any) (Val, bool) {
	switch x := v.(type) {
	case nil:
		return nil, true
	case bool:
		return x, true
	case string:
		return x, true
	case json.Number:
		text := x.String()
		if isIntLiteral(text) {
			n, ok := parseBigInt(text)
			if !ok {
				return nil, false
			}
			return n, true
		}
		f, err := strconv.ParseFloat(text, 64)
		if err != nil {
			// Python json.loads turns an out-of-range literal into inf, which the
			// PUSH finiteness check then rejects; only a malformed literal is a
			// bad constant.
			if ne, ok := err.(*strconv.NumError); !ok || ne.Err != strconv.ErrRange {
				return nil, false
			}
		}
		return f, true
	case map[string]any:
		if len(x) == 1 {
			if s, ok := x[pyNumMarker].(string); ok {
				switch s {
				case "NaN":
					return math.NaN(), true
				case "+Inf":
					return math.Inf(1), true
				case "-Inf":
					return math.Inf(-1), true
				}
			}
		}
		return nil, false
	}
	return nil, false
}

func isIntLiteral(text string) bool {
	start := 0
	if text != "" && (text[0] == '-' || text[0] == '+') {
		start = 1
	}
	if start >= len(text) {
		return false
	}
	for i := start; i < len(text); i++ {
		if text[i] < '0' || text[i] > '9' {
			return false
		}
	}
	return true
}
