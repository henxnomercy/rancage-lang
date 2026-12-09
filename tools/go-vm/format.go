// Value formatting for the native Go VM. Byte-for-byte equal to
// src/rancage/vm.py format_value, including Python's float repr.
package main

import (
	"encoding/json"
	"fmt"
	"math"
	"math/big"
	"strconv"
	"strings"
)

const maxFormatDepth = 32

// pyStr renders a decoded JSON value the way Python's str() would. It is only
// used for error message text, where bool and None spellings differ from Go's.
func pyStr(v any) string {
	switch x := v.(type) {
	case nil:
		return "None"
	case bool:
		if x {
			return "True"
		}
		return "False"
	case json.Number:
		return x.String()
	case string:
		return x
	}
	return fmt.Sprintf("%v", v)
}

// pyFloatRepr reproduces CPython's repr(float): shortest round-tripping digits,
// fixed notation while -4 < decpt <= 16, otherwise exponential with a signed
// exponent of at least two digits, and always at least one digit after the dot.
func pyFloatRepr(f float64) string {
	switch {
	case math.IsNaN(f):
		return "nan"
	case math.IsInf(f, 1):
		return "inf"
	case math.IsInf(f, -1):
		return "-inf"
	}
	sign := ""
	if math.Signbit(f) {
		sign = "-"
		f = -f
	}
	digits, decpt := shortestDigits(f)
	if decpt <= -4 || decpt > 16 {
		mant := digits[:1]
		if len(digits) > 1 {
			mant += "." + digits[1:]
		}
		exp := decpt - 1
		esign := "+"
		if exp < 0 {
			esign = "-"
			exp = -exp
		}
		return sign + mant + "e" + esign + padInt(exp, 2)
	}
	switch {
	case decpt <= 0:
		return sign + "0." + strings.Repeat("0", -decpt) + digits
	case decpt >= len(digits):
		return sign + digits + strings.Repeat("0", decpt-len(digits)) + ".0"
	default:
		return sign + digits[:decpt] + "." + digits[decpt:]
	}
}

// shortestDigits returns the shortest decimal digit string that round-trips to
// f, plus decpt: the number of digits before the decimal point.
func shortestDigits(f float64) (string, int) {
	if f == 0 {
		return "0", 1
	}
	text := strconv.FormatFloat(f, 'e', -1, 64) // d.ddddde+XX, shortest round trip
	mantissa, expText := text, "0"
	if i := strings.IndexAny(text, "eE"); i >= 0 {
		mantissa, expText = text[:i], text[i+1:]
	}
	exp, err := strconv.Atoi(expText)
	if err != nil {
		panic("govm: float repr gagal: " + text) // unreachable: 'e' format always has an exponent
	}
	digits := strings.Replace(mantissa, ".", "", 1)
	for len(digits) > 1 && digits[len(digits)-1] == '0' {
		digits = digits[:len(digits)-1]
	}
	return digits, exp + 1
}

func padInt(v, width int) string {
	s := strconv.Itoa(v)
	for len(s) < width {
		s = "0" + s
	}
	return s
}

// formatValue mirrors format_value(value, seen, depth). seen holds the ids of
// the containers currently being rendered, for cycle detection.
func formatValue(v Val, seen map[int64]bool, depth int) string {
	if depth > maxFormatDepth {
		switch x := v.(type) {
		case *RecordVal:
			return x.name + " {...}"
		case *ListVal:
			return "[...]"
		case *MapVal:
			return "{...}"
		}
		return "..."
	}
	switch x := v.(type) {
	case nil:
		return "null"
	case bool:
		if x {
			return "true"
		}
		return "false"
	case string:
		if depth > 0 {
			return "'" + x + "'"
		}
		return x
	case *big.Int:
		return x.String()
	case float64:
		return pyFloatRepr(x)
	case *ListVal:
		seen = ensureSeen(seen) // Python creates the set lazily at the top call
		if seen[x.id] {
			return "<cycle>"
		}
		seen[x.id] = true
		parts := make([]string, 0, len(x.items))
		for _, item := range x.items {
			parts = append(parts, formatValue(item, seen, depth+1))
		}
		delete(seen, x.id)
		return "[" + strings.Join(parts, ", ") + "]"
	case *MapVal:
		seen = ensureSeen(seen)
		if seen[x.id] {
			return "<cycle>"
		}
		seen[x.id] = true
		parts := renderEntries(x, seen, depth)
		delete(seen, x.id)
		return "{" + strings.Join(parts, ", ") + "}"
	case *RecordVal:
		seen = ensureSeen(seen)
		if seen[x.id] {
			return "<cycle>"
		}
		seen[x.id] = true
		parts := renderEntries(x.fields, seen, depth)
		delete(seen, x.id)
		return x.name + " {" + strings.Join(parts, ", ") + "}"
	}
	return "?"
}

func ensureSeen(seen map[int64]bool) map[int64]bool {
	if seen == nil {
		return map[int64]bool{}
	}
	return seen
}

func renderEntries(m *MapVal, seen map[int64]bool, depth int) []string {
	parts := make([]string, 0, m.len())
	for _, k := range m.keys {
		v, _ := m.get(k)
		parts = append(parts, "'"+k+"': "+formatValue(v, seen, depth+1))
	}
	return parts
}
