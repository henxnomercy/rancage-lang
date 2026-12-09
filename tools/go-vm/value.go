// Runtime values for the RANCAGE native Go VM.
//
// The dynamic type of a Val is one of:
//
//	nil        null
//	bool       bool
//	string     str (UTF-8; length is counted in code points)
//	*big.Int   int (always inside the int64 range once validation or an op accepts it)
//	float64    float
//	*ListVal   list
//	*MapVal    map (insertion ordered, like the Python reference dict)
//	*RecordVal record
//
// Every rule below mirrors src/rancage/vm.py exactly; that file is the oracle.
package main

import (
	"math"
	"math/big"
)

type Val any

type ListVal struct {
	id    int64
	items []Val
}

type MapVal struct {
	id   int64
	keys []string
	vals map[string]Val
}

type RecordVal struct {
	id     int64
	name   string
	fields *MapVal
}

var idSeq int64

func newID() int64 {
	idSeq++
	return idSeq
}

func newList(items []Val) *ListVal {
	if items == nil {
		items = []Val{}
	}
	return &ListVal{id: newID(), items: items}
}

func newMap() *MapVal {
	return &MapVal{id: newID(), vals: map[string]Val{}}
}

func newRecord(name string, fields *MapVal) *RecordVal {
	return &RecordVal{id: newID(), name: name, fields: fields}
}

func (m *MapVal) len() int { return len(m.keys) }

func (m *MapVal) has(k string) bool {
	_, ok := m.vals[k]
	return ok
}

func (m *MapVal) get(k string) (Val, bool) {
	v, ok := m.vals[k]
	return v, ok
}

func (m *MapVal) set(k string, v Val) {
	if _, ok := m.vals[k]; !ok {
		m.keys = append(m.keys, k)
	}
	m.vals[k] = v
}

func (m *MapVal) del(k string) bool {
	if _, ok := m.vals[k]; !ok {
		return false
	}
	delete(m.vals, k)
	for i, name := range m.keys {
		if name == k {
			m.keys = append(m.keys[:i], m.keys[i+1:]...)
			break
		}
	}
	return true
}

// typeName matches Python's type(value).__name__ for the reference VM's values.
func typeName(v Val) string {
	switch v.(type) {
	case nil:
		return "NoneType"
	case bool:
		return "bool"
	case string:
		return "str"
	case *big.Int:
		return "int"
	case float64:
		return "float"
	case *ListVal:
		return "list"
	case *MapVal:
		return "dict"
	case *RecordVal:
		return "RecordInstance"
	}
	return "object"
}

func isInt(v Val) bool    { _, ok := v.(*big.Int); return ok }
func isFloat(v Val) bool  { _, ok := v.(float64); return ok }
func isBool(v Val) bool   { _, ok := v.(bool); return ok }
func isString(v Val) bool { _, ok := v.(string); return ok }
func isList(v Val) bool   { _, ok := v.(*ListVal); return ok }
func isMap(v Val) bool    { _, ok := v.(*MapVal); return ok }
func isRecord(v Val) bool { _, ok := v.(*RecordVal); return ok }
func isNumber(v Val) bool { return isInt(v) || isFloat(v) }

// identical is Python's “a is b“ for the value kinds the VM can hold. Scalars
// are never reported identical: the reference VM only relies on “is“ for
// containers and None, and scalar equality is settled by the later branches.
func identical(a, b Val) bool {
	if a == nil || b == nil {
		return a == nil && b == nil
	}
	switch x := a.(type) {
	case *ListVal:
		y, ok := b.(*ListVal)
		return ok && x == y
	case *MapVal:
		y, ok := b.(*MapVal)
		return ok && x == y
	case *RecordVal:
		y, ok := b.(*RecordVal)
		return ok && x == y
	}
	return false
}

func asIntVal(v Val) *big.Int      { return v.(*big.Int) }
func asFloatVal(v Val) float64     { return v.(float64) }
func asStrVal(v Val) string        { return v.(string) }
func asListVal(v Val) *ListVal     { return v.(*ListVal) }
func asMapVal(v Val) *MapVal       { return v.(*MapVal) }
func asRecordVal(v Val) *RecordVal { return v.(*RecordVal) }

func bigInt(i int64) *big.Int { return big.NewInt(i) }

// compareNumbers returns the ordering of two numeric values, or ok=false when
// either side is NaN (unordered: every comparison is False, like Python).
func compareNumbers(a, b Val) (int, bool) {
	if isInt(a) && isInt(b) {
		return asIntVal(a).Cmp(asIntVal(b)), true
	}
	if isFloat(a) && isFloat(b) {
		x, y := asFloatVal(a), asFloatVal(b)
		if math.IsNaN(x) || math.IsNaN(y) {
			return 0, false
		}
		return cmpFloat(x, y), true
	}
	// Mixed int/float: the float side is exact in float64, and the int side is
	// compared without rounding by lifting it into big.Float.
	intVal, fltVal, flipped := a, b, 1
	if !isInt(a) {
		intVal, fltVal, flipped = b, a, -1
	}
	f := asFloatVal(fltVal)
	if math.IsNaN(f) {
		return 0, false
	}
	if math.IsInf(f, 1) {
		return -flipped, true
	}
	if math.IsInf(f, -1) {
		return flipped, true
	}
	bf := new(big.Float).SetInt(asIntVal(intVal))
	ff := big.NewFloat(f)
	switch bf.Cmp(ff) {
	case 0:
		return 0, true
	case -1:
		return -flipped, true
	default:
		return flipped, true
	}
}

func cmpFloat(x, y float64) int {
	switch {
	case x < y:
		return -1
	case x > y:
		return 1
	default:
		return 0
	}
}

func numericEqual(a, b Val) bool {
	cmp, ok := compareNumbers(a, b)
	return ok && cmp == 0
}

// valuesEqual mirrors VirtualMachine._values_equal.
func valuesEqual(a, b Val, seen map[[2]int64]bool) bool {
	if identical(a, b) {
		return true
	}
	if isBool(a) || isBool(b) {
		return isBool(a) && isBool(b) && a.(bool) == b.(bool)
	}
	if isNumber(a) && isNumber(b) {
		return numericEqual(a, b)
	}
	if a == nil || b == nil {
		return a == nil && b == nil
	}
	if isString(a) || isString(b) {
		return isString(a) && isString(b) && asStrVal(a) == asStrVal(b)
	}
	aRec, bRec := isRecord(a), isRecord(b)
	if aRec != bRec {
		return false
	}
	if aRec {
		x, y := asRecordVal(a), asRecordVal(b)
		if x.name != y.name {
			return false
		}
		if !sameKeySet(x.fields, y.fields) {
			return false
		}
		if guardCycle(x.id, y.id, seen) {
			return true
		}
		for _, k := range x.fields.keys {
			xv, _ := x.fields.get(k)
			yv, _ := y.fields.get(k)
			if !valuesEqual(xv, yv, seen) {
				clearCycle(x.id, y.id, seen)
				return false
			}
		}
		clearCycle(x.id, y.id, seen)
		return true
	}
	aList, bList := isList(a), isList(b)
	if aList != bList {
		return false
	}
	if aList {
		x, y := asListVal(a), asListVal(b)
		if len(x.items) != len(y.items) {
			return false
		}
		if guardCycle(x.id, y.id, seen) {
			return true
		}
		for i := range x.items {
			if !valuesEqual(x.items[i], y.items[i], seen) {
				clearCycle(x.id, y.id, seen)
				return false
			}
		}
		clearCycle(x.id, y.id, seen)
		return true
	}
	aMap, bMap := isMap(a), isMap(b)
	if aMap != bMap {
		return false
	}
	if aMap {
		x, y := asMapVal(a), asMapVal(b)
		if x.len() != y.len() {
			return false
		}
		if guardCycle(x.id, y.id, seen) {
			return true
		}
		for _, k := range x.keys {
			xv, _ := x.get(k)
			yv, ok := y.get(k)
			if !ok || !valuesEqual(xv, yv, seen) {
				clearCycle(x.id, y.id, seen)
				return false
			}
		}
		clearCycle(x.id, y.id, seen)
		return true
	}
	return false
}

// sameKeySet compares dict key views as sets, which is what Python's
// “a.fields.keys() != b.fields.keys()“ does (order insensitive).
func sameKeySet(a, b *MapVal) bool {
	if a.len() != b.len() {
		return false
	}
	for _, k := range a.keys {
		if !b.has(k) {
			return false
		}
	}
	return true
}

func guardCycle(a, b int64, seen map[[2]int64]bool) bool {
	pair := [2]int64{a, b}
	if seen[pair] {
		return true
	}
	seen[pair] = true
	return false
}

func clearCycle(a, b int64, seen map[[2]int64]bool) {
	delete(seen, [2]int64{a, b})
}

// runeAt returns the code point at index i of s (i is a code point index).
func runesOf(s string) []rune {
	if isASCII(s) {
		out := make([]rune, len(s))
		for i := 0; i < len(s); i++ {
			out[i] = rune(s[i])
		}
		return out
	}
	return []rune(s)
}

func isASCII(s string) bool {
	for i := 0; i < len(s); i++ {
		if s[i] >= 0x80 {
			return false
		}
	}
	return true
}

func strLen(s string) int {
	if isASCII(s) {
		return len(s)
	}
	return len([]rune(s))
}

// compareStrings mirrors Python's str ordering, which is by code point. UTF-8
// byte order preserves that, so bytes.Compare would do; runes keep it obvious.
func compareStrings(a, b string) int {
	x, y := runesOf(a), runesOf(b)
	n := len(x)
	if len(y) < n {
		n = len(y)
	}
	for i := 0; i < n; i++ {
		if x[i] != y[i] {
			if x[i] < y[i] {
				return -1
			}
			return 1
		}
	}
	switch {
	case len(x) == len(y):
		return 0
	case len(x) < len(y):
		return -1
	default:
		return 1
	}
}
