"""M1 gate for F5 (native backend): pin the contract in
docs/project/F5-M1-OPCODE-SUBSET.md.

If the VM grows or loses an opcode, intrinsic, or limit, this fails until the
doc and the native backend are updated together.
"""
import unittest

from rancage.vm import (
    INTRINSICS,
    MAX_ALLOCATED_UNITS,
    MAX_DEPTH,
    MAX_STEPS,
    OPS,
)

PINNED_OPS = {
    "PUSH", "LOAD", "STORE", "POP",
    "ADD", "SUB", "MUL", "DIV", "MOD", "NEG",
    "EQ", "NE", "LT", "LE", "GT", "GE",
    "AND", "OR", "NOT",
    "JUMP", "JUMP_IF_FALSE", "CALL", "RETURN", "BREAK", "CONTINUE",
    "MAKE_LIST", "LIST_GET", "LIST_SET", "MAKE_MAP", "MAP_GET", "MAP_SET",
    "STRING_GET", "MAKE_RECORD", "GET_FIELD", "SET_FIELD",
    "SETUP_TRY", "POP_TRY", "THROW",
}

PINNED_INTRINSICS = {
    "print": 1, "len": 1, "push": 2, "pop": 1, "ord": 1, "chr": 1,
    "slice": 3, "map_has": 2, "map_remove": 2, "str": 1, "keys": 1, "int": 1,
}

PINNED_LIMITS = (1_000_000, 128, 2_000_000)


class F5M1ContractTest(unittest.TestCase):
    def test_opcode_set(self):
        self.assertEqual(
            OPS, PINNED_OPS,
            "F5-M1 section 2 changed; update the doc and the native backend",
        )

    def test_intrinsics(self):
        self.assertEqual(
            dict(INTRINSICS), PINNED_INTRINSICS,
            "F5-M1 section 3 changed; update the doc and the native backend",
        )

    def test_limits(self):
        self.assertEqual(
            (MAX_STEPS, MAX_DEPTH, MAX_ALLOCATED_UNITS), PINNED_LIMITS,
            "F5-M1 section 5 changed; update the doc and the native backend",
        )


if __name__ == "__main__":
    unittest.main()
