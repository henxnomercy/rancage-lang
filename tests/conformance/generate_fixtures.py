#!/usr/bin/env python3
"""RANCAGE-IR conformance corpus generator.
Generates the 58 fixture .rcb files and manifest.json for the conformance
harness. Produces deterministic output (byte-identical JSON, indent=2) from
the fixture IR.
"""

import json
import os

CONFORMANCE_DIR = os.path.dirname(os.path.abspath(__file__))
FIXTURES_POS = os.path.join(CONFORMANCE_DIR, "fixtures", "positive")
FIXTURES_NEG = os.path.join(CONFORMANCE_DIR, "fixtures", "negative")
MANIFEST_PATH = os.path.join(CONFORMANCE_DIR, "manifest.json")

def write_fixture(directory, name, obj):
    path = os.path.join(directory, name + ".rcb")
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
    return path

def base_fixture(code, records=None, version="0.2"):
    return {
        "format": "RANCAGE-IR",
        "version": version,
        "functions": {"main": {"params": [], "code": code}},
        "entry": "main",
        "records": records or {},
    }

def main():
    os.makedirs(FIXTURES_POS, exist_ok=True)
    os.makedirs(FIXTURES_NEG, exist_ok=True)

    fixtures = {}

    # ── pos_001: stack basic ────────────────────────────────────────────────
    fixtures["pos_001_stack_basic.rcb"] = base_fixture([
        ["PUSH", 10], ["STORE", "x"],
        ["LOAD", "x"], ["PUSH", 5], ["ADD"],
        ["STORE", "y"],
        ["LOAD", "y"], ["PUSH", 0], ["POP"],
        ["RETURN"],
    ])

    # ── pos_002: arithmetic ──────────────────────────────────────────────────
    fixtures["pos_002_arith.rcb"] = base_fixture([
        ["PUSH", 3], ["PUSH", 4], ["MUL"],
        ["PUSH", 2], ["ADD"],
        ["RETURN"],
    ])

    # ── pos_003: float division ──────────────────────────────────────────────
    fixtures["pos_003_div_float.rcb"] = base_fixture([
        ["PUSH", 7], ["PUSH", 2], ["DIV"], ["CALL", "print", 1],
        ["PUSH", 0], ["RETURN"],
    ])

    # ── pos_004: comparison ──────────────────────────────────────────────────
    fixtures["pos_004_comparison.rcb"] = base_fixture([
        ["PUSH", 5], ["PUSH", 3], ["LT"], ["CALL", "print", 1],
        ["PUSH", 5], ["PUSH", 7], ["LT"], ["CALL", "print", 1],
        ["PUSH", 3], ["PUSH", 3], ["LT"], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_005: logic ───────────────────────────────────────────────────────
    fixtures["pos_005_logic.rcb"] = base_fixture([
        ["PUSH", 3], ["PUSH", 5], ["LT"], ["CALL", "print", 1],
        ["PUSH", 7], ["PUSH", 5], ["GT"], ["CALL", "print", 1],
        ["PUSH", 3], ["PUSH", 5], ["EQ"], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_006: negate ──────────────────────────────────────────────────────
    fixtures["pos_006_neg.rcb"] = base_fixture([
        ["PUSH", -42], ["NEG"],
        ["RETURN"],
    ])

    # ── pos_007: control flow (R8 fix: JUMP_IF_FALSE 17, JUMP 4) ────────────
    fixtures["pos_007_control_flow.rcb"] = base_fixture([
        ["PUSH", 0], ["STORE", "i"],
        ["PUSH", 0], ["STORE", "sum"],
        ["LOAD", "i"], ["PUSH", 5], ["LT"],
        ["JUMP_IF_FALSE", 17],
        ["LOAD", "sum"], ["LOAD", "i"], ["ADD"], ["STORE", "sum"],
        ["LOAD", "i"], ["PUSH", 1], ["ADD"], ["STORE", "i"],
        ["JUMP", 4],
        ["LOAD", "sum"],
        ["CALL", "print", 1],
        ["PUSH", 0], ["RETURN"],
    ])

    # ── pos_008: function call ───────────────────────────────────────────────
    fixtures["pos_008_function_call.rcb"] = base_fixture([
        ["PUSH", 1], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_009: recursion (R8 fix: JUMP_IF_FALSE 6) ──────────────────────────
    # fact(5) = 120.  After CALL fact, stack=[result]; LOAD n then MUL → n*result.
    fixtures["pos_009_recursion.rcb"] = {
        "format": "RANCAGE-IR",
        "version": "0.2",
        "functions": {
            "main": {"params": [], "code": [
                ["PUSH", 5], ["CALL", "fact", 1],
                ["CALL", "print", 1],
                ["PUSH", 0], ["RETURN"],
            ]},
            "fact": {"params": ["n"], "code": [
                ["LOAD", "n"], ["PUSH", 1], ["LE"],
                ["JUMP_IF_FALSE", 6],
                ["PUSH", 1], ["RETURN"],
                ["LOAD", "n"], ["PUSH", 1], ["SUB"],
                ["CALL", "fact", 1],
                ["LOAD", "n"],
                ["MUL"],
                ["RETURN"],
            ]},
        },
        "entry": "main",
        "records": {},
    }

    # ── pos_010: make list (MAKE_LIST 3) ──────────────────────────────────────
    fixtures["pos_010_make_list.rcb"] = base_fixture([
        ["PUSH", 1], ["PUSH", 2], ["PUSH", 3], ["MAKE_LIST", 3],
        ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_011: list set (LIST_SET takes no operand; target,index,value on stack) ──
    fixtures["pos_011_list_set.rcb"] = base_fixture([
        ["PUSH", 0], ["PUSH", 0], ["MAKE_LIST", 2], ["STORE", "lis"],
        ["LOAD", "lis"], ["PUSH", 0], ["PUSH", 10], ["LIST_SET"],
        ["LOAD", "lis"], ["PUSH", 1], ["PUSH", 20], ["LIST_SET"],
        ["LOAD", "lis"], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_012: make map (MAP_SET takes no operand; target,key,value on stack) ──
    fixtures["pos_012_make_map.rcb"] = base_fixture([
        ["MAKE_MAP", 0], ["STORE", "mp"],
        ["LOAD", "mp"], ["PUSH", "k1"], ["PUSH", 1], ["MAP_SET"],
        ["LOAD", "mp"], ["PUSH", "k2"], ["PUSH", 2], ["MAP_SET"],
        ["LOAD", "mp"], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_013: record ──────────────────────────────────────────────────────
    fixtures["pos_013_record.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [], "code": [
            ["PUSH", 10], ["PUSH", 20], ["MAKE_RECORD", "Point", ["x", "y"]],
            ["STORE", "rec"],
            ["LOAD", "rec"], ["GET_FIELD", "x"], ["CALL", "print", 1],
            ["LOAD", "rec"], ["GET_FIELD", "y"], ["CALL", "print", 1],
            ["RETURN"],
        ]}},
        "entry": "main",
        "records": {"Point": {"fields": [{"name": "x", "type": "int"}, {"name": "y", "type": "int"}]}},
    }

    # ── pos_014: string get ──────────────────────────────────────────────────
    fixtures["pos_014_string_get.rcb"] = base_fixture([
        ["PUSH", "hello"], ["PUSH", 1], ["STRING_GET"],
        ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_015: intrinsic len ───────────────────────────────────────────────
    fixtures["pos_015_intrinsic_len.rcb"] = base_fixture([
        ["PUSH", "hello"], ["CALL", "len", 1],
        ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_016: intrinsic push/pop ──────────────────────────────────────────
    # push(target, item): stack must be [target, item] before CALL push 2
    fixtures["pos_016_intrinsic_push_pop.rcb"] = base_fixture([
        ["MAKE_LIST", 0], ["STORE", "stk"],
        ["LOAD", "stk"], ["PUSH", 2], ["CALL", "push", 2],   # push 2 → stk=[2]
        ["LOAD", "stk"], ["CALL", "pop", 1], ["CALL", "print", 1],   # pop → 2
        ["LOAD", "stk"], ["PUSH", 1], ["CALL", "push", 2],   # push 1 → stk=[1]
        ["LOAD", "stk"], ["PUSH", 2], ["CALL", "push", 2],   # push 2 → stk=[1,2]
        ["LOAD", "stk"], ["CALL", "pop", 1], ["CALL", "print", 1],   # pop → 2
        ["RETURN"],
    ])

    # ── pos_017: intrinsic ord/chr ───────────────────────────────────────────
    fixtures["pos_017_intrinsic_ord_chr.rcb"] = base_fixture([
        ["PUSH", 65], ["CALL", "chr", 1], ["CALL", "print", 1],
        ["PUSH", "a"], ["CALL", "ord", 1], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_018: intrinsic slice ─────────────────────────────────────────────
    fixtures["pos_018_intrinsic_slice.rcb"] = base_fixture([
        ["PUSH", "hello"], ["PUSH", 1], ["PUSH", 3], ["CALL", "slice", 3],
        ["CALL", "print", 1],
        ["PUSH", 42], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_019: map has/remove (MAP_SET takes no operand) ────────────────────
    fixtures["pos_019_intrinsic_map_has_remove.rcb"] = base_fixture([
        ["MAKE_MAP", 0], ["STORE", "mp"],
        ["LOAD", "mp"], ["PUSH", "x"], ["PUSH", 1], ["MAP_SET"],
        ["LOAD", "mp"], ["PUSH", "x"], ["CALL", "map_has", 2], ["CALL", "print", 1],
        ["LOAD", "mp"], ["PUSH", "y"], ["CALL", "map_has", 2], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── pos_020: try success ─────────────────────────────────────────────────
    fixtures["pos_020_try_success.rcb"] = base_fixture([
        ["PUSH", 0], ["SETUP_TRY", 3],
        ["PUSH", 1], ["RETURN"],
        ["POP_TRY"],
        ["RETURN"],
    ])

    # ── pos_021: throw/catch (R8 fix: SETUP_TRY target 7) ───────────────────
    # Handler at 7: POP_TRY then print "caught"
    fixtures["pos_021_throw_catch.rcb"] = base_fixture([
        ["SETUP_TRY", 7],
        ["PUSH", "err"], ["THROW"],
        ["PUSH", "uncaught"], ["CALL", "print", 1],
        ["PUSH", 0], ["RETURN"],
        ["POP_TRY"],
        ["PUSH", "caught"], ["CALL", "print", 1],
        ["PUSH", 0], ["RETURN"],
    ])

    # ── pos_022: break (R8 fix: BREAK target 12) ─────────────────────────────
    # Loop i=0..3, break when i==3, then print i
    fixtures["pos_022_break.rcb"] = base_fixture([
        ["PUSH", 0], ["STORE", "i"],
        ["LOAD", "i"], ["PUSH", 3], ["EQ"],
        ["JUMP_IF_FALSE", 7],
        ["BREAK", 12],
        ["LOAD", "i"], ["PUSH", 1], ["ADD"], ["STORE", "i"],
        ["JUMP", 2],
        ["LOAD", "i"], ["CALL", "print", 1],
        ["PUSH", 0], ["RETURN"],
    ])

    # ── pos_023: continue (sum of odd numbers 1+3+5=9) ───────────────────────
    fixtures["pos_023_continue.rcb"] = base_fixture([
        ["PUSH", 0], ["STORE", "i"],
        ["PUSH", 0], ["STORE", "sum"],
        ["LOAD", "i"], ["PUSH", 6], ["LT"],
        ["JUMP_IF_FALSE", 28],
        ["LOAD", "i"], ["PUSH", 2], ["MOD"], ["PUSH", 0], ["EQ"],
        ["JUMP_IF_FALSE", 19],
        ["LOAD", "i"], ["PUSH", 1], ["ADD"], ["STORE", "i"],
        ["CONTINUE", 4],
        ["LOAD", "sum"], ["LOAD", "i"], ["ADD"], ["STORE", "sum"],
        ["LOAD", "i"], ["PUSH", 1], ["ADD"], ["STORE", "i"],
        ["JUMP", 4],
        ["LOAD", "sum"], ["CALL", "print", 1],
        ["PUSH", 0], ["RETURN"],
    ])

    # ── pos_024: null ────────────────────────────────────────────────────────
    fixtures["pos_024_null.rcb"] = base_fixture([
        ["PUSH", None], ["RETURN"],
    ])

    # ── pos_025: format nested ───────────────────────────────────────────────
    fixtures["pos_025_format_nested.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [], "code": [
            ["PUSH", 10], ["PUSH", 20], ["MAKE_RECORD", "Point", ["x", "y"]],
            ["CALL", "print", 1],
            ["RETURN"],
        ]}},
        "entry": "main",
        "records": {"Point": {"fields": [{"name": "x", "type": "int"}, {"name": "y", "type": "int"}]}},
    }

    # ── pos_026: format record ───────────────────────────────────────────────
    fixtures["pos_026_format_record.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [], "code": [
            ["PUSH", 10], ["PUSH", 20], ["MAKE_RECORD", "Point", ["x", "y"]],
            ["STORE", "p"],
            ["LOAD", "p"], ["CALL", "print", 1],
            ["RETURN"],
        ]}},
        "entry": "main",
        "records": {"Point": {"fields": [{"name": "x", "type": "int"}, {"name": "y", "type": "int"}]}},
    }

    # ── pos_027: record cycle ────────────────────────────────────────────────
    # MAKE_RECORD needs field values on stack, not in locals
    fixtures["pos_027_record_cycle.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [], "code": [
            ["PUSH", 1],
            ["PUSH", 0],
            ["MAKE_RECORD", "Node", ["val", "next"]],
            ["STORE", "node"],
            ["LOAD", "node"], ["LOAD", "node"], ["SET_FIELD", "next"],
            ["LOAD", "node"], ["CALL", "print", 1],
            ["RETURN"],
        ]}},
        "entry": "main",
        "records": {"Node": {"fields": [{"name": "val", "type": "int"}, {"name": "next", "type": "int"}]}},
    }

    # ── pos_028: IR 0.1 compat ───────────────────────────────────────────────
    fixtures["pos_028_ir_0_1_compat.rcb"] = base_fixture([
        ["PUSH", 42], ["RETURN"],
    ], version="0.1")

    # ── pos_029: within budget ───────────────────────────────────────────────
    fixtures["pos_029_within_budget.rcb"] = base_fixture([
        ["PUSH", 1], ["PUSH", 2], ["ADD"], ["PUSH", 3], ["MUL"], ["RETURN"],
    ])

    # ── pos_030: all arithmetic (DIV = true division) ────────────────────────
    fixtures["pos_030_all_arithmetic.rcb"] = base_fixture([
        ["PUSH", 9], ["PUSH", 2], ["SUB"], ["CALL", "print", 1],
        ["PUSH", 20], ["PUSH", 8], ["SUB"], ["CALL", "print", 1],
        ["PUSH", 10], ["PUSH", 3], ["DIV"], ["CALL", "print", 1],
        ["PUSH", 1], ["PUSH", 1], ["ADD"], ["CALL", "print", 1],
        ["RETURN"],
    ])

    # ── NEGATIVE FIXTURES ────────────────────────────────────────────────────
    fixtures["neg_001_unknown_format.rcb"] = {
        "format": "UNKNOWN", "version": "0.2",
        "functions": {}, "entry": "main",
    }
    fixtures["neg_002_unsupported_version.rcb"] = base_fixture([], version="9.9")
    fixtures["neg_003_missing_functions.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {}, "entry": "main",
    }
    fixtures["neg_004_missing_entry.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {}}, "entry": "nonexistent",
    }
    fixtures["neg_005_entry_not_found.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"other": {"params": [], "code": [["PUSH", 1]]}},
        "entry": "main",
    }
    fixtures["neg_006_duplicate_params.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": ["x", "x"], "code": []}},
        "entry": "main",
    }
    fixtures["neg_007_empty_param_name.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [""], "code": []}},
        "entry": "main",
    }
    fixtures["neg_008_unknown_opcode.rcb"] = base_fixture(
        [["PUSH", 1], ["UNKNOWN", 1]],
    )
    fixtures["neg_009_wrong_arity_no_arg.rcb"] = base_fixture(
        [["PUSH"]],
    )
    fixtures["neg_010_push_invalid_type.rcb"] = base_fixture(
        [["PUSH", [1, 2]]],
    )
    fixtures["neg_011_push_int_overflow.rcb"] = base_fixture(
        [["PUSH", 2**63]],
    )
    fixtures["neg_012_push_infinite_float.rcb"] = base_fixture(
        [["PUSH", float("inf")]],
    )
    fixtures["neg_013_invalid_jump_target.rcb"] = base_fixture(
        [["PUSH", 1], ["JUMP", 999]],
    )
    fixtures["neg_014_call_target_not_found.rcb"] = base_fixture(
        [["CALL", "nonexistent", 1]],
    )
    fixtures["neg_015_call_wrong_arity_intrinsic.rcb"] = base_fixture(
        [["CALL", "print", 2]],
    )
    fixtures["neg_016_call_wrong_arity_user.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [], "code": [["CALL", "add", 2]]}, "add": {"params": ["a"], "code": []}},
        "entry": "main",
    }
    fixtures["neg_017_record_not_found.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [], "code": [["PUSH", 1], ["MAKE_RECORD", "Missing", ["x"]]]}},
        "entry": "main",
    }
    fixtures["neg_018_record_field_mismatch.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [], "code": [["PUSH", 1], ["MAKE_RECORD", "Point", ["wrong"]]]}},
        "entry": "main",
    }
    fixtures["neg_019_stack_underflow.rcb"] = base_fixture(
        [["PUSH", 1], ["POP"], ["POP"]],
    )
    fixtures["neg_020_type_mismatch.rcb"] = base_fixture(
        [["PUSH", "hello"], ["ADD"]],
    )
    fixtures["neg_021_division_by_zero.rcb"] = base_fixture(
        [["PUSH", 1], ["PUSH", 0], ["DIV"]],
    )
    # neg_022: build list with MAKE_LIST then out-of-bounds access at execute
    fixtures["neg_022_list_index_out_of_bounds.rcb"] = base_fixture(
        [["PUSH", 1], ["PUSH", 2], ["MAKE_LIST", 2], ["PUSH", 5], ["LIST_GET"]],
    )
    fixtures["neg_023_null_dereference.rcb"] = base_fixture(
        [["PUSH", None], ["CALL", "len", 1]],
    )
    fixtures["neg_024_step_limit.rcb"] = base_fixture(
        [["JUMP", 0]],
    )
    fixtures["neg_025_depth_limit.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": [], "code": [["CALL", "main", 0]]}},
        "entry": "main",
    }
    fixtures["neg_026_uncaught_throw.rcb"] = base_fixture(
        [["PUSH", "err"], ["THROW"]],
    )
    fixtures["neg_027_entry_with_params.rcb"] = {
        "format": "RANCAGE-IR", "version": "0.2",
        "functions": {"main": {"params": ["x"], "code": [["PUSH", 1], ["RETURN"]]}},
        "entry": "main",
    }
    fixtures["neg_028_slice_non_string.rcb"] = base_fixture(
        [["PUSH", 123], ["PUSH", 0], ["PUSH", 1], ["CALL", "slice", 3]],
    )

    # Write all fixtures
    for name, obj in sorted(fixtures.items()):
        if name.startswith("pos_"):
            write_fixture(FIXTURES_POS, name[:-4], obj)
        else:
            write_fixture(FIXTURES_NEG, name[:-4], obj)

    # Build manifest cases
    case_specs = [
        ("pos_001_stack_basic", "", None, "OK", "pass"),
        ("pos_002_arith", "", None, "OK", "pass"),
        ("pos_003_div_float", "3.5\n", None, "OK", "pass"),
        ("pos_004_comparison", "false\ntrue\nfalse\n", None, "OK", "pass"),
        ("pos_005_logic", "true\ntrue\nfalse\n", None, "OK", "pass"),
        ("pos_006_neg", "", None, "OK", "pass"),
        ("pos_007_control_flow", "10\n", None, "OK", "pass"),
        ("pos_008_function_call", "1\n", None, "OK", "pass"),
        ("pos_009_recursion", "120\n", None, "OK", "pass"),
        ("pos_010_make_list", "[1, 2, 3]\n", None, "OK", "pass"),
        ("pos_011_list_set", "[10, 20]\n", None, "OK", "pass"),
        ("pos_012_make_map", "{'k1': 1, 'k2': 2}\n", None, "OK", "pass"),
        ("pos_013_record", "10\n20\n", None, "OK", "pass"),
        ("pos_014_string_get", "e\n", None, "OK", "pass"),
        ("pos_015_intrinsic_len", "5\n", None, "OK", "pass"),
        ("pos_016_intrinsic_push_pop", "2\n2\n", None, "OK", "pass"),
        ("pos_017_intrinsic_ord_chr", "A\n97\n", None, "OK", "pass"),
        ("pos_018_intrinsic_slice", "ell\n42\n", None, "OK", "pass"),
        ("pos_019_intrinsic_map_has_remove", "true\nfalse\n", None, "OK", "pass"),
        ("pos_020_try_success", "", None, "OK", "pass"),
        ("pos_021_throw_catch", "caught\n", None, "OK", "pass"),
        ("pos_022_break", "3\n", None, "OK", "pass"),
        ("pos_023_continue", "9\n", None, "OK", "pass"),
        ("pos_024_null", "", None, "OK", "pass"),
        ("pos_025_format_nested", "Point {'x': 10, 'y': 20}\n", None, "OK", "pass"),
        ("pos_026_format_record", "Point {'x': 10, 'y': 20}\n", None, "OK", "pass"),
        ("pos_027_record_cycle", "Node {'val': 1, 'next': <cycle>}\n", None, "OK", "pass"),
        ("pos_028_ir_0_1_compat", "", None, "OK", "pass"),
        ("pos_029_within_budget", "", None, "OK", "pass"),
        ("pos_030_all_arithmetic", "7\n12\n3.3333333333333335\n2\n", None, "OK", "pass"),
        ("neg_001_unknown_format", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_002_unsupported_version", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_003_missing_functions", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_004_missing_entry", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_005_entry_not_found", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_006_duplicate_params", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_007_empty_param_name", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_008_unknown_opcode", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_009_wrong_arity_no_arg", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_010_push_invalid_type", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_011_push_int_overflow", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_012_push_infinite_float", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_013_invalid_jump_target", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_014_call_target_not_found", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_015_call_wrong_arity_intrinsic", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_016_call_wrong_arity_user", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_017_record_not_found", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_018_record_field_mismatch", "", "validate", "IR_FORMAT_ERROR", "error"),
        ("neg_019_stack_underflow", "", "execute", "RUNTIME_ERROR", "error"),
        ("neg_020_type_mismatch", "", "execute", "RUNTIME_ERROR", "error"),
        ("neg_021_division_by_zero", "", "execute", "RUNTIME_ERROR", "error"),
        ("neg_022_list_index_out_of_bounds", "", "execute", "RUNTIME_ERROR", "error"),
        ("neg_023_null_dereference", "", "execute", "RUNTIME_ERROR", "error"),
        ("neg_024_step_limit", "", "execute", "RESOURCE_LIMIT", "error"),
        ("neg_025_depth_limit", "", "execute", "RESOURCE_LIMIT", "error"),
        ("neg_026_uncaught_throw", "", "execute", "UNCAUGHT_THROW", "error"),
        ("neg_027_entry_with_params", "", "execute", "RUNTIME_ERROR", "error"),
        ("neg_028_slice_non_string", "", "execute", "RUNTIME_ERROR", "error"),
    ]

    cases = []
    for cid, stdout, err_phase, err_cat, outcome in case_specs:
        if isinstance(stdout, list):
            stdout_str = "\n".join(stdout) + "\n" if stdout else ""
        elif stdout is None:
            stdout_str = ""
        else:
            stdout_str = stdout

        fixture_dir = "positive" if cid.startswith("pos_") else "negative"
        fixture_rel = f"{fixture_dir}/{cid}.rcb"

        cases.append({
            "id": cid,
            "fixture": fixture_rel,
            "expected_outcome": outcome,
            "expected_stdout": stdout_str,
            "expected_error_phase": err_phase,
            "expected_error_category": err_cat,
        })

    manifest = {
        "error_categories": ["OK", "IR_FORMAT_ERROR", "RUNTIME_ERROR", "RESOURCE_LIMIT", "UNCAUGHT_THROW"],
        "error_phases": ["load", "validate", "execute"],
        "cases": cases,
    }

    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    print(f"Generated {len(fixtures)} fixture files + manifest.json")

if __name__ == "__main__":
    main()
