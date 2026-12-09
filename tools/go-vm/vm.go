// The interpreter: a line-for-line port of VirtualMachine._call, _binary and
// _call_intrinsic from src/rancage/vm.py. The Python reference is the oracle;
// where the JS core.mjs differs, vm.py wins.
package main

import (
	"fmt"
	"math/big"
)

type userThrow struct{ value Val }

func (u *userThrow) Error() string { return "uncaught throw" }

type handler struct {
	pc       int64
	stackLen int
}

type VM struct {
	entry   string
	funcs   map[string]*fnInfo
	records map[string][]string

	lines    []string
	steps    int64
	alloc    int64
	maxSteps int64
	maxDepth int64
	maxUnits int64
}

func (vm *VM) charge(units int64) error {
	if units < 0 {
		return rtError("Unit alokasi tidak valid")
	}
	if vm.alloc+units > vm.maxUnits {
		return rtError("Batas alokasi memori program terlampaui")
	}
	vm.alloc += units
	return nil
}

// Run executes the entry function, mirroring vm.run() plus _run_entry.
func (vm *VM) Run() (*big.Int, error) {
	if vm.maxDepth > maxDepthCeiling {
		return nil, rtError(fmt.Sprintf(
			"Batas kedalaman pemanggilan fungsi terlampaui (maksimum %d)", maxDepthCeiling))
	}
	result, err := vm.call(vm.entry, nil, 0)
	if ut, ok := err.(*userThrow); ok {
		msg := formatValue(ut.value, nil, 0)
		if s, isStr := ut.value.(string); isStr {
			msg = s
		}
		return nil, rtError(fmt.Sprintf("Kesalahan tidak tertangkap (uncaught throw): %s", msg))
	}
	if err != nil {
		return nil, err
	}
	if result == nil {
		return big.NewInt(0), nil
	}
	n, isInt := result.(*big.Int)
	if !isInt {
		return nil, rtError("Fungsi main harus mengembalikan int atau void")
	}
	return n, nil
}

// flow is the per-instruction outcome.
type flow struct {
	jump     int64
	jumped   bool
	returned bool
	retVal   Val
}

func (vm *VM) call(name string, args []Val, depth int64) (result Val, err error) {
	if depth >= vm.maxDepth {
		return nil, rtError("Batas kedalaman pemanggilan fungsi terlampaui")
	}
	fn, ok := vm.funcs[name]
	if !ok {
		return nil, rtError(fmt.Sprintf("Fungsi bytecode tidak ditemukan: %s", name))
	}
	if len(args) != len(fn.params) {
		return nil, rtError(fmt.Sprintf("Jumlah argumen fungsi '%s' tidak sesuai", name))
	}
	locals := make(map[string]Val, len(fn.params))
	for i, p := range fn.params {
		locals[p] = args[i]
	}
	stack := []Val{}
	handlers := []handler{}
	ip := 0

	// A user throw is just another error value here: the frame catches it when
	// it has a SETUP_TRY handler, and otherwise returns it so the caller frame
	// gets the same chance, exactly like Python's _RancageUserThrow.
	for ip < len(fn.code) {
		vm.steps++
		if vm.steps > vm.maxSteps {
			return nil, rtError("Batas instruksi program terlampaui")
		}
		fl, err2 := vm.execOne(name, fn, &stack, &handlers, locals, fn.code[ip], depth)
		if ut, isThrow := err2.(*userThrow); isThrow {
			if len(handlers) > 0 {
				h := handlers[len(handlers)-1]
				handlers = handlers[:len(handlers)-1]
				stack = stack[:h.stackLen]
				stack = append(stack, ut.value)
				ip = int(h.pc)
				continue
			}
			return nil, ut
		}
		if err2 != nil {
			return nil, err2
		}
		if fl.returned {
			return fl.retVal, nil
		}
		if fl.jumped {
			ip = int(fl.jump)
			continue
		}
		ip++
	}
	return nil, nil
}

func (vm *VM) execOne(fnName string, fn *fnInfo, stack *[]Val, handlers *[]handler, locals map[string]Val, ins inst, depth int64) (flow, error) {
	switch ins.op {
	case "SETUP_TRY":
		if err := checkJump(ins.target, len(fn.code)); err != nil {
			return flow{}, err
		}
		*handlers = append(*handlers, handler{pc: ins.target, stackLen: len(*stack)})
	case "POP_TRY":
		if len(*handlers) > 0 {
			*handlers = (*handlers)[:len(*handlers)-1]
		}
	case "THROW":
		v, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		return flow{}, &userThrow{value: v}
	case "BREAK", "CONTINUE", "JUMP":
		if err := checkJump(ins.target, len(fn.code)); err != nil {
			return flow{}, err
		}
		return flow{jump: ins.target, jumped: true}, nil
	case "PUSH":
		pushTo(stack, ins.konst)
	case "LOAD":
		v, ok := locals[ins.name]
		if !ok {
			return flow{}, rtError(fmt.Sprintf("Variabel runtime tidak ditemukan: %s", ins.name))
		}
		pushTo(stack, v)
	case "STORE":
		v, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		locals[ins.name] = v
	case "POP":
		if _, err := popFrom(stack); err != nil {
			return flow{}, err
		}
	case "JUMP_IF_FALSE":
		cond, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		b, ok := cond.(bool)
		if !ok {
			return flow{}, rtError("Kondisi branch bukan boolean")
		}
		if !b {
			if err := checkJump(ins.target, len(fn.code)); err != nil {
				return flow{}, err
			}
			return flow{jump: ins.target, jumped: true}, nil
		}
	case "CALL":
		argc := int(ins.target)
		if len(*stack) < argc {
			return flow{}, rtError("Instruksi CALL tidak valid")
		}
		args := take(stack, argc)
		if _, isIntrinsic := intrinsicArity[ins.name]; isIntrinsic {
			v, err := vm.intrinsic(ins.name, args)
			if err != nil {
				return flow{}, err
			}
			pushTo(stack, v)
		} else {
			v, err := vm.call(ins.name, args, depth+1)
			if err != nil {
				return flow{}, err
			}
			pushTo(stack, v)
		}
	case "RETURN":
		v, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		return flow{returned: true, retVal: v}, nil
	case "NOT":
		v, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		b, err := requireBool(v)
		if err != nil {
			return flow{}, err
		}
		pushTo(stack, !b)
	case "NEG":
		v, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		n, err := requireNumber(v)
		if err != nil {
			return flow{}, err
		}
		if isInt(n) {
			res := new(big.Int).Neg(asIntVal(n))
			if res.Cmp(minInt64) < 0 || res.Cmp(maxInt64) > 0 {
				return flow{}, rtError("Integer overflow pada operasi negasi")
			}
			pushTo(stack, res)
		} else {
			pushTo(stack, -asFloatVal(n))
		}
	case "MAKE_LIST":
		count := int(ins.target)
		if len(*stack) < count {
			return flow{}, rtError(fmt.Sprintf("Stack underflow pada MAKE_LIST di fungsi '%s'", fnName))
		}
		if ins.target > maxCollectionSize {
			return flow{}, rtError("Batas kapasitas koleksi terlampaui")
		}
		if err := vm.charge(ins.target + 1); err != nil {
			return flow{}, err
		}
		pushTo(stack, newList(take(stack, count)))
	case "MAKE_MAP":
		total := int(ins.target) * 2
		if len(*stack) < total {
			return flow{}, rtError(fmt.Sprintf("Stack underflow pada MAKE_MAP di fungsi '%s'", fnName))
		}
		if ins.target > maxCollectionSize {
			return flow{}, rtError("Batas kapasitas koleksi terlampaui")
		}
		if err := vm.charge(ins.target + 1); err != nil {
			return flow{}, err
		}
		raw := take(stack, total)
		m := newMap()
		for i := 0; i < total; i += 2 {
			k, ok := raw[i].(string)
			if !ok {
				return flow{}, rtError("Key map harus string")
			}
			m.set(k, raw[i+1])
		}
		pushTo(stack, m)
	case "LIST_GET":
		index, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		target, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		v, err := listGet(target, index)
		if err != nil {
			return flow{}, err
		}
		pushTo(stack, v)
	case "LIST_SET":
		value, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		index, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		target, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		l, err := requireList(target)
		if err != nil {
			return flow{}, err
		}
		pos, err := listIndex(index, len(l.items))
		if err != nil {
			return flow{}, err
		}
		l.items[pos] = value
	case "MAP_GET":
		key, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		target, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		m, err := requirePlainMap(target, "Operasi membutuhkan map")
		if err != nil {
			return flow{}, err
		}
		ks, ok := key.(string)
		if !ok {
			return flow{}, rtError("Key map harus string")
		}
		v, has := m.get(ks)
		if !has {
			return flow{}, rtError(fmt.Sprintf("Key map tidak ditemukan: '%s'", ks))
		}
		pushTo(stack, v)
	case "MAP_SET":
		value, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		key, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		target, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		m, err := requirePlainMap(target, "Operasi membutuhkan map")
		if err != nil {
			return flow{}, err
		}
		ks, ok := key.(string)
		if !ok {
			return flow{}, rtError("Key map harus string")
		}
		if !m.has(ks) {
			if m.len() >= maxCollectionSize {
				return flow{}, rtError("Batas kapasitas koleksi terlampaui")
			}
			if err := vm.charge(1); err != nil {
				return flow{}, err
			}
		}
		m.set(ks, value)
	case "MAKE_RECORD":
		n := len(ins.fields)
		if len(*stack) < n {
			return flow{}, rtError(fmt.Sprintf("Stack underflow pada MAKE_RECORD di fungsi '%s'", fnName))
		}
		if err := vm.charge(int64(n) + 1); err != nil {
			return flow{}, err
		}
		vals := take(stack, n)
		fields := newMap()
		for i, f := range ins.fields {
			fields.set(f, vals[i])
		}
		pushTo(stack, newRecord(ins.name, fields))
	case "GET_FIELD":
		target, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		r, err := requireRecord(target, ins.name, "Akses field '%s' pada tipe non-record")
		if err != nil {
			return flow{}, err
		}
		v, has := r.fields.get(ins.name)
		if !has {
			return flow{}, rtError(fmt.Sprintf("Field '%s' tidak ditemukan pada record '%s'", ins.name, r.name))
		}
		pushTo(stack, v)
	case "SET_FIELD":
		value, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		target, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		r, err := requireRecord(target, ins.name, "Mutasi field '%s' pada tipe non-record")
		if err != nil {
			return flow{}, err
		}
		if !r.fields.has(ins.name) {
			return flow{}, rtError(fmt.Sprintf("Field '%s' tidak ditemukan pada record '%s'", ins.name, r.name))
		}
		r.fields.set(ins.name, value)
	case "STRING_GET":
		index, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		target, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		if target == nil {
			return flow{}, rtError("Null reference dereference")
		}
		s, ok := target.(string)
		if !ok {
			return flow{}, rtError("Operasi membutuhkan string")
		}
		if !isInt(index) {
			return flow{}, rtError("Indeks string harus integer")
		}
		rs := runesOf(s)
		pos := asIntVal(index)
		if !pos.IsInt64() || pos.Int64() < 0 || pos.Int64() >= int64(len(rs)) {
			return flow{}, rtError(fmt.Sprintf("Indeks string di luar batas: %s (panjang %d)", pos.String(), len(rs)))
		}
		if err := vm.charge(1); err != nil {
			return flow{}, err
		}
		pushTo(stack, string(rs[pos.Int64()]))
	default:
		right, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		left, err := popFrom(stack)
		if err != nil {
			return flow{}, err
		}
		res, err := vm.binary(ins.op, left, right)
		if err != nil {
			return flow{}, err
		}
		pushTo(stack, res)
	}
	return flow{}, nil
}

func popFrom(stack *[]Val) (Val, error) {
	if len(*stack) == 0 {
		return nil, rtError("Stack underflow")
	}
	v := (*stack)[len(*stack)-1]
	*stack = (*stack)[:len(*stack)-1]
	return v, nil
}

func pushTo(stack *[]Val, v Val) { *stack = append(*stack, v) }

func take(stack *[]Val, n int) []Val {
	if n == 0 {
		return []Val{}
	}
	start := len(*stack) - n
	items := append([]Val{}, (*stack)[start:]...)
	*stack = (*stack)[:start]
	return items
}

func checkJump(target int64, length int) error {
	if target < 0 || target > int64(length) {
		return rtError("Target jump bytecode tidak valid")
	}
	return nil
}

func requireBool(v Val) (bool, error) {
	b, ok := v.(bool)
	if !ok {
		return false, rtError("Operasi membutuhkan boolean")
	}
	return b, nil
}

func requireNumber(v Val) (Val, error) {
	if isBool(v) || !isNumber(v) {
		return nil, rtError("Operasi membutuhkan angka")
	}
	return v, nil
}

func requireList(target Val) (*ListVal, error) {
	if target == nil {
		return nil, rtError("Null reference dereference")
	}
	l, ok := target.(*ListVal)
	if !ok {
		return nil, rtError("Operasi membutuhkan list")
	}
	return l, nil
}

func listIndex(index Val, length int) (int, error) {
	if !isInt(index) {
		return 0, rtError("Indeks list harus integer")
	}
	n := asIntVal(index)
	if !n.IsInt64() || n.Int64() < 0 || n.Int64() >= int64(length) {
		return 0, rtError(fmt.Sprintf("Indeks list di luar batas: %s (panjang %d)", n.String(), length))
	}
	return int(n.Int64()), nil
}

func listGet(target, index Val) (Val, error) {
	l, err := requireList(target)
	if err != nil {
		return nil, err
	}
	pos, err := listIndex(index, len(l.items))
	if err != nil {
		return nil, err
	}
	return l.items[pos], nil
}

func requirePlainMap(target Val, msg string) (*MapVal, error) {
	if target == nil {
		return nil, rtError("Null reference dereference")
	}
	m, ok := target.(*MapVal)
	if !ok {
		return nil, rtError(msg)
	}
	return m, nil
}

func requireRecord(target Val, field, msgFormat string) (*RecordVal, error) {
	if target == nil {
		return nil, rtError("Null reference dereference")
	}
	r, ok := target.(*RecordVal)
	if !ok {
		return nil, rtError(fmt.Sprintf(msgFormat, field))
	}
	return r, nil
}
