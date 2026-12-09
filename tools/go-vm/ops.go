// Binary operators and intrinsics, ported from VirtualMachine._binary and
// _call_intrinsic in src/rancage/vm.py.
package main

import (
	"fmt"
	"math"
	"math/big"
	"strings"
	"unicode/utf8"
)

func (vm *VM) binary(op string, a, b Val) (Val, error) {
	switch op {
	case "ADD":
		if sa, ok := a.(string); ok {
			sb, ok := b.(string)
			if !ok {
				return nil, numRequired(sa, b)
			}
			newLen := strLen(sa) + strLen(sb)
			if newLen > maxStringLength {
				return nil, rtError("Batas panjang string terlampaui")
			}
			if err := vm.charge(int64(newLen)); err != nil {
				return nil, err
			}
			return sa + sb, nil
		}
		va, err := requireNumber(a)
		if err != nil {
			return nil, err
		}
		vb, err := requireNumber(b)
		if err != nil {
			return nil, err
		}
		return addNum(vm, va, vb)
	case "SUB", "MUL":
		va, err := requireNumber(a)
		if err != nil {
			return nil, err
		}
		vb, err := requireNumber(b)
		if err != nil {
			return nil, err
		}
		if op == "SUB" {
			return subNum(va, vb)
		}
		return mulNum(va, vb)
	case "DIV":
		va, err := requireNumber(a)
		if err != nil {
			return nil, err
		}
		vb, err := requireNumber(b)
		if err != nil {
			return nil, err
		}
		return divNum(vm, va, vb)
	case "MOD":
		va, err := requireNumber(a)
		if err != nil {
			return nil, err
		}
		vb, err := requireNumber(b)
		if err != nil {
			return nil, err
		}
		return modNum(va, vb)
	case "EQ":
		if isNumber(a) && !isBool(a) && isNumber(b) && !isBool(b) {
			return numericEqual(a, b), nil
		}
		return valuesEqual(a, b, map[[2]int64]bool{}), nil
	case "NE":
		if isNumber(a) && !isBool(a) && isNumber(b) && !isBool(b) {
			return !numericEqual(a, b), nil
		}
		return !valuesEqual(a, b, map[[2]int64]bool{}), nil
	case "LT", "LE", "GT", "GE":
		if sa, ok := a.(string); ok {
			sb, ok := b.(string)
			if !ok {
				return nil, numRequired(sa, b)
			}
			cmp := compareStrings(sa, sb)
			return orderResult(op, cmp), nil
		}
		va, err := requireNumber(a)
		if err != nil {
			return nil, err
		}
		vb, err := requireNumber(b)
		if err != nil {
			return nil, err
		}
		cmp, ok := compareNumbers(va, vb)
		if !ok {
			return false, nil // NaN: every ordering is False, like Python
		}
		return orderResult(op, cmp), nil
	case "AND":
		// Python short-circuits: _require_bool(a) and _require_bool(b).
		ba, err := requireBool(a)
		if err != nil {
			return nil, err
		}
		if !ba {
			return false, nil
		}
		return requireBool(b)
	case "OR":
		ba, err := requireBool(a)
		if err != nil {
			return nil, err
		}
		if ba {
			return true, nil
		}
		return requireBool(b)
	}
	return nil, rtError(fmt.Sprintf("Opcode tidak didukung: %s", op))
}

func numRequired(a Val, b Val) error {
	// The first operand was a string, so _require_number rejects it with its
	// standard message before b is looked at (vm.py order).
	_ = b
	return rtError("Operasi membutuhkan angka")
}

func orderResult(op string, cmp int) bool {
	switch op {
	case "LT":
		return cmp < 0
	case "LE":
		return cmp <= 0
	case "GT":
		return cmp > 0
	default:
		return cmp >= 0
	}
}

func fitsInt64(n *big.Int) bool {
	return n.Cmp(minInt64) >= 0 && n.Cmp(maxInt64) <= 0
}

func addNum(vm *VM, a, b Val) (Val, error) {
	if isInt(a) && isInt(b) {
		res := new(big.Int).Add(asIntVal(a), asIntVal(b))
		if !fitsInt64(res) {
			return nil, rtError("Integer overflow pada operasi penjumlahan")
		}
		return res, nil
	}
	fa, ea := toFloatExact(a)
	fb, eb := toFloatExact(b)
	if !ea || !eb {
		return nil, rtError("Integer overflow")
	}
	return fa + fb, nil
}

func subNum(a, b Val) (Val, error) {
	if isInt(a) && isInt(b) {
		res := new(big.Int).Sub(asIntVal(a), asIntVal(b))
		if !fitsInt64(res) {
			return nil, rtError("Integer overflow pada operasi pengurangan")
		}
		return res, nil
	}
	fa, ea := toFloatExact(a)
	fb, eb := toFloatExact(b)
	if !ea || !eb {
		return nil, rtError("Integer overflow")
	}
	return fa - fb, nil
}

func mulNum(a, b Val) (Val, error) {
	if isInt(a) && isInt(b) {
		res := new(big.Int).Mul(asIntVal(a), asIntVal(b))
		if !fitsInt64(res) {
			return nil, rtError("Integer overflow pada operasi perkalian")
		}
		return res, nil
	}
	fa, ea := toFloatExact(a)
	fb, eb := toFloatExact(b)
	if !ea || !eb {
		return nil, rtError("Integer overflow")
	}
	return fa * fb, nil
}

// toFloatExact converts a VM number to float64. All runtime ints fit int64,
// so the conversion is always exact and never overflows.
func toFloatExact(v Val) (float64, bool) {
	if isFloat(v) {
		return asFloatVal(v), true
	}
	f, _ := asIntVal(v).Float64()
	return f, !math.IsInf(f, 0)
}

// divNum mirrors Python true division: int/int produces a float, correctly
// rounded from the exact quotient (CPython's _PyLong_TrueDivide), so the
// operands are divided at 53-bit precision instead of double-rounded.
func divNum(vm *VM, a, b Val) (Val, error) {
	if isInt(a) && isInt(b) {
		if asIntVal(b).Sign() == 0 {
			return nil, rtError("Pembagian dengan nol")
		}
		// CPython's long_true_divide rounds the exact quotient once to 53 bits;
		// rounding the operands first would double-round. Operands are int64,
		// so the quotient is always finite.
		af := new(big.Float).SetInt(asIntVal(a))
		bf := new(big.Float).SetInt(asIntVal(b))
		f, _ := new(big.Float).SetPrec(53).Quo(af, bf).Float64()
		return f, nil
	}
	fa, ea := toFloatExact(a)
	fb, eb := toFloatExact(b)
	if !ea || !eb {
		return nil, rtError("Integer overflow")
	}
	if fb == 0 {
		return nil, rtError("Pembagian dengan nol")
	}
	return fa / fb, nil
}

// modNum mirrors Python remainder: sign follows the divisor; zero results
// take the divisor's sign; int%int stays int.
func modNum(a, b Val) (Val, error) {
	if isInt(a) && isInt(b) {
		x, y := asIntVal(a), asIntVal(b)
		if y.Sign() == 0 {
			return nil, rtError("Pembagian dengan nol")
		}
		r := new(big.Int).Rem(x, y) // truncating, sign of dividend
		if r.Sign() != 0 && (r.Sign() < 0) != (y.Sign() < 0) {
			r.Add(r, y)
		}
		if !fitsInt64(r) {
			return nil, rtError("Integer overflow pada operasi modulo")
		}
		return r, nil
	}
	fa, ea := toFloatExact(a)
	fb, eb := toFloatExact(b)
	if !ea || !eb {
		return nil, rtError("Integer overflow")
	}
	if fb == 0 {
		return nil, rtError("Pembagian dengan nol")
	}
	r := math.Mod(fa, fb)
	if r == 0 {
		return math.Copysign(0, fb), nil
	}
	if (r < 0) != (fb < 0) {
		r += fb
	}
	return r, nil
}

// ---------------------------------------------------------------------------
// intrinsics
// ---------------------------------------------------------------------------

func (vm *VM) intrinsic(name string, args []Val) (Val, error) {
	switch name {
	case "print":
		if len(args) != 1 {
			return nil, rtError("print membutuhkan tepat satu argumen")
		}
		vm.lines = append(vm.lines, formatValue(args[0], nil, 0))
		return nil, nil
	case "len":
		target := args[0]
		if target == nil {
			return nil, rtError("Null reference dereference")
		}
		switch x := target.(type) {
		case string:
			return bigInt(int64(strLen(x))), nil
		case *ListVal:
			return bigInt(int64(len(x.items))), nil
		case *MapVal:
			return bigInt(int64(x.len())), nil
		}
		return nil, rtError(fmt.Sprintf("Fungsi len tidak mendukung tipe: %s", typeName(target)))
	case "push":
		target, item := args[0], args[1]
		if target == nil {
			return nil, rtError("Null reference dereference")
		}
		l, ok := target.(*ListVal)
		if !ok {
			return nil, rtError("Argumen pertama push harus bertipe list")
		}
		if len(l.items) >= maxCollectionSize {
			return nil, rtError("Batas kapasitas koleksi terlampaui")
		}
		if err := vm.charge(1); err != nil {
			return nil, err
		}
		l.items = append(l.items, item)
		return nil, nil
	case "pop":
		target := args[0]
		if target == nil {
			return nil, rtError("Null reference dereference")
		}
		l, ok := target.(*ListVal)
		if !ok {
			return nil, rtError("Argumen pop harus bertipe list")
		}
		if len(l.items) == 0 {
			return nil, rtError("Operasi pop pada list kosong")
		}
		v := l.items[len(l.items)-1]
		l.items = l.items[:len(l.items)-1]
		return v, nil
	case "ord":
		target := args[0]
		if target == nil {
			return nil, rtError("Null reference dereference")
		}
		s, ok := target.(string)
		if !ok {
			return nil, rtError("Argumen ord harus bertipe string")
		}
		if strLen(s) != 1 {
			return nil, rtError("Fungsi ord membutuhkan string tepat 1 karakter")
		}
		r, _ := utf8.DecodeRuneInString(s)
		return bigInt(int64(r)), nil
	case "chr":
		cp := args[0]
		if !isInt(cp) {
			return nil, rtError("Argumen chr harus bertipe integer")
		}
		n := asIntVal(cp)
		if !n.IsInt64() {
			return nil, rtError(fmt.Sprintf("Code point Unicode tidak valid: %s", n.String()))
		}
		c := n.Int64()
		if c < 0 || (c >= 0xD800 && c <= 0xDFFF) || c > 0x10FFFF {
			return nil, rtError(fmt.Sprintf("Code point Unicode tidak valid: %d", c))
		}
		if err := vm.charge(1); err != nil {
			return nil, err
		}
		return string(rune(c)), nil
	case "slice":
		target, startV, lenV := args[0], args[1], args[2]
		if target == nil {
			return nil, rtError("Null reference dereference")
		}
		s, ok := target.(string)
		if !ok {
			return nil, rtError("Argumen 1 slice harus bertipe string")
		}
		if !isInt(startV) || !isInt(lenV) {
			return nil, rtError("Argumen start dan length slice harus bertipe integer")
		}
		start := asIntVal(startV)
		length := asIntVal(lenV)
		if !start.IsInt64() || !length.IsInt64() {
			return nil, rtError("Argumen slice di luar batas yang valid")
		}
		rs := runesOf(s)
		st, ln := start.Int64(), length.Int64()
		if st < 0 || ln < 0 || st > int64(len(rs)) {
			return nil, rtError("Argumen slice di luar batas yang valid")
		}
		end := int64(len(rs))
		if st+ln < end {
			end = st + ln
		}
		sliceLen := end - st
		if sliceLen > maxStringLength {
			return nil, rtError("Batas panjang string terlampaui")
		}
		if err := vm.charge(sliceLen); err != nil {
			return nil, err
		}
		return string(rs[st:end]), nil
	case "map_has":
		target, key := args[0], args[1]
		m, err := requirePlainMap(target, "Argumen 1 map_has harus bertipe map")
		if err != nil {
			return nil, err
		}
		ks, ok := key.(string)
		if !ok {
			return nil, rtError("Argumen 2 map_has harus bertipe string")
		}
		return m.has(ks), nil
	case "map_remove":
		target, key := args[0], args[1]
		m, err := requirePlainMap(target, "Argumen 1 map_remove harus bertipe map")
		if err != nil {
			return nil, err
		}
		ks, ok := key.(string)
		if !ok {
			return nil, rtError("Argumen 2 map_remove harus bertipe string")
		}
		return m.del(ks), nil
	case "str":
		value := args[0]
		if s, ok := value.(string); ok {
			return s, nil
		}
		if value != nil && !isBool(value) && !isNumber(value) {
			return nil, rtError(fmt.Sprintf("Fungsi str tidak mendukung tipe: %s", typeName(value)))
		}
		text := formatValue(value, nil, 0)
		if strLen(text) > maxStringLength {
			return nil, rtError("Batas panjang string terlampaui")
		}
		if err := vm.charge(int64(strLen(text))); err != nil {
			return nil, err
		}
		return text, nil
	case "keys":
		target := args[0]
		m, err := requirePlainMap(target, "Argumen 1 keys harus bertipe map")
		if err != nil {
			return nil, err
		}
		count := int64(m.len())
		if count > maxCollectionSize {
			return nil, rtError("Batas kapasitas koleksi terlampaui")
		}
		if err := vm.charge(count + 1); err != nil {
			return nil, err
		}
		items := make([]Val, 0, len(m.keys))
		for _, k := range m.keys {
			items = append(items, k)
		}
		return newList(items), nil
	case "int":
		return toIntIntrinsic(args[0])
	}
	return nil, rtError(fmt.Sprintf("Intrinsic tidak dikenal: %s", name))
}

// toIntIntrinsic mirrors _convert_to_int and _parse_int_text.
func toIntIntrinsic(value Val) (Val, error) {
	if value == nil {
		return nil, rtError("Null reference dereference")
	}
	switch x := value.(type) {
	case bool:
		if x {
			return bigInt(1), nil
		}
		return bigInt(0), nil
	case *big.Int:
		return x, nil
	case float64:
		if math.IsNaN(x) || math.IsInf(x, 0) {
			return nil, rtError(fmt.Sprintf("Function int cannot convert the non-finite float %s", pyFloatRepr(x)))
		}
		trunc := math.Trunc(x)
		n, _ := new(big.Float).SetFloat64(trunc).Int(nil)
		if !fitsInt64(n) {
			return nil, rtError("Integer overflow on int() conversion")
		}
		return n, nil
	case string:
		return parseIntText(x)
	}
	return nil, rtError(fmt.Sprintf("Function int does not support type: %s", typeName(value)))
}

func parseIntText(text string) (Val, error) {
	body := strings.TrimSpace(text)
	negative := false
	if len(body) > 0 && (body[0] == '+' || body[0] == '-') {
		negative = body[0] == '-'
		body = body[1:]
	}
	if body == "" {
		return nil, intParseError(text)
	}
	for i := 0; i < len(body); i++ {
		if body[i] < '0' || body[i] > '9' {
			return nil, intParseError(text)
		}
	}
	parsed, ok := parseBigInt(body)
	if !ok {
		return nil, intParseError(text)
	}
	if negative {
		parsed.Neg(parsed)
	}
	if !fitsInt64(parsed) {
		return nil, rtError("Integer overflow on int() conversion")
	}
	return parsed, nil
}

func intParseError(text string) error {
	return rtError(fmt.Sprintf("Function int cannot parse '%s' as a base-10 integer", text))
}
