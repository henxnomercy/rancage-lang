# S3 corpus coverage audit

Scope: `src/rancage/ast.py` node classes and the syntactic forms accepted by
`src/rancage/lexer.py` and `src/rancage/parser.py` on branch `stage1-clean`.

Baseline at audit start: `py -3 -m unittest discover -s tests` -> `Ran 376
tests OK`; `py -3 tests\conformance\run_conformance.py` -> `69 passed, 0
failed`. Builder's dump tests landed during the audit; the final full suite is
`Ran 385 tests OK`.

References: `E:` is an existing example, `T:` is `tests/test_rancage.py`, and
`S:` is `tests/test_stage1_int_string_record.py`. A row marked `NONE` was not
covered by any example or test and is now covered by a new corpus file.

## AST node classes

| Node | Covered by | Status |
|---|---|---|
| Span | T:test_ast_node_construction | covered |
| FieldDecl | E:examples/records.rcg | covered |
| RecordDecl | E:examples/records.rcg | covered |
| ImportDecl | E:examples/contoh_import_en.rcg | covered |
| Program | every example | covered |
| Param | E:examples/functions.rcg | covered |
| Function | E:examples/functions.rcg | covered |
| Let | E:examples/functions.rcg | covered |
| Assign | E:examples/control_flow.rcg | covered |
| FieldAssign | T:414 | covered |
| IndexAssign | T:416 | covered |
| Return | E:examples/hello.rcg | covered |
| ExprStmt | T:test_expr_stmt_pop_stack_contract | covered |
| If | E:examples/control_flow.rcg | covered |
| While | E:examples/control_flow.rcg | covered |
| For | E:examples/collections.rcg | covered |
| TryCatch | E:examples/test_kontrol_su.rcg | covered |
| Throw | E:examples/test_kontrol_su.rcg | covered |
| Break | E:examples/test_kontrol_su.rcg | covered |
| Continue | E:examples/test_kontrol_su.rcg | covered |
| Literal (int) | E:examples/collections.rcg | covered |
| Literal (float) | T:48 | covered |
| Literal (string) | E:examples/hello.rcg | covered |
| Literal (bool) | E:examples/hello_su.rcg | covered |
| NullLiteral | T:383 | covered |
| Name | E:examples/hello.rcg | covered |
| Unary | T:2132 (`!`), T:1175 (`-`) | covered |
| Binary | E:examples/control_flow.rcg | covered |
| Call | E:examples/functions.rcg | covered |
| FieldAccess | E:examples/records.rcg | covered |
| IndexExpr | E:examples/collections.rcg | covered |
| ListLiteral | E:examples/collections.rcg | covered |
| FieldInit | E:examples/records.rcg | covered |
| RecordInit | E:examples/records.rcg | covered |
| MapLiteral | E:examples/collections.rcg | covered |

## Syntactic and lexical forms

| Form | Covered by | Status |
|---|---|---|
| `module` declaration | E:examples/hello.rcg | covered |
| no `module` declaration | T:test_hello | covered |
| `import` path | E:examples/contoh_import_en.rcg, contoh_import_su.rcg | covered |
| record with fields | E:examples/records.rcg | covered |
| record with no fields | NONE | NONE -> `parser/parser_empty_record.rcg` |
| function, no params | E:examples/hello.rcg | covered |
| function, params | E:examples/functions.rcg | covered |
| trailing comma in params | NONE | NONE -> `parser/parser_trailing_commas.rcg` |
| types: int/float/bool/string/void | examples | covered |
| type suffix `?` | T:383 | covered |
| `list[T]` | E:examples/collections.rcg | covered |
| `map[string, T]` | E:examples/collections.rcg | covered |
| nested `list[list[int]]` | T:344 | covered |
| `map[string, list[int]]` | NONE | NONE -> `parser/parser_types_nested.rcg` |
| optional type as record field | NONE | NONE -> `parser/parser_types_nested.rcg` |
| `let` annotated | E:examples/hello.rcg | covered |
| `let` unannotated | T:222 | covered |
| `const` scalar/record/list/map | E:examples/hello_su.rcg, T:435 | covered |
| assignment to name | E:examples/control_flow.rcg | covered |
| assignment to field | T:414 | covered |
| assignment to index | T:416 | covered |
| `return expr;` | E:examples/hello.rcg | covered |
| `return;` in `void` | NONE | NONE -> `stmt/stmt_return_void.rcg` |
| expression statement | E:examples/hello.rcg | covered |
| `if` without `else` | E:examples/hello_su.rcg | covered |
| `if`/`else` | E:examples/control_flow.rcg | covered |
| `while` | E:examples/control_flow.rcg | covered |
| `for` with init/condition/step | E:examples/collections.rcg | covered |
| `for` omitted clauses | T:test_for_loop_omitted_clauses | covered |
| empty block body | NONE | NONE -> `parser/parser_empty_blocks.rcg` |
| `try`/`catch` typed | E:examples/test_kontrol_su.rcg | covered |
| `catch (e)` untyped | NONE | NONE -> `stmt/stmt_try_untyped.rcg` |
| `finally` | NONE | unsupported: no grammar rule or AST node |
| `throw` | E:examples/test_kontrol_su.rcg | covered |
| `break` / `continue` | E:examples/test_kontrol_su.rcg | covered |
| int literal | E:examples/collections.rcg | covered |
| float literal | T:48 | covered |
| negative int/float literal | T:1175 (int only) | NONE for float -> `lexer/lex_numbers.rcg` |
| string literal | E:examples/hello.rcg | covered |
| empty string `""` | NONE | NONE -> `lexer/lex_string_escapes.rcg` |
| string escapes `\n \r \t \\` | NONE | NONE -> `lexer/lex_string_escapes.rcg` |
| string escape `\"` | T:test_intrinsics_str_keys (JSON string at line 100) | covered |
| astral literal in source | NONE (tests build one with `chr`) | NONE -> `lexer/lex_string_escapes.rcg` |
| bool / null literal, EN | T:383 | covered |
| bool / null literal, SU (`bener`/`salah`/`kosong`) | T:1899 | covered |
| name expression | E:examples/hello.rcg | covered |
| unary `!` | T:2132 | covered |
| unary `-` | T:1175 | covered |
| binary `+ - * / %` | examples/control_flow.rcg, hello_su.rcg | covered |
| binary `< <= > >=` | examples/collections.rcg, T:2097, S:252 | covered |
| binary `== !=` | examples/control_flow.rcg, T:383 | covered |
| binary `&&` | T:2132 | covered |
| binary `\|\|` | NONE | NONE -> `parser/parser_precedence.rcg` |
| parenthesised expression | E:examples/control_flow.rcg | covered |
| grouping vs precedence | E:examples/control_flow.rcg | covered |
| call, zero args | T:test_cross_function_and_nested_propagation | covered |
| call, args | E:examples/functions.rcg | covered |
| nested call | NONE | NONE -> `parser/parser_nested_calls.rcg` |
| trailing comma in args | NONE | NONE -> `parser/parser_trailing_commas.rcg` |
| intrinsic call `print/len/slice/...` | E:examples/collections.rcg, T:test_intrinsics_slice | covered |
| field access | E:examples/records.rcg | covered |
| chained field/index access | T:222 | covered |
| index expression | E:examples/collections.rcg | covered |
| list literal | E:examples/collections.rcg | covered |
| empty list with annotation | T:344 | covered |
| trailing comma in list | NONE | NONE -> `parser/parser_trailing_commas.rcg` |
| map literal | E:examples/collections.rcg | covered |
| empty map with annotation | T:349 | covered |
| trailing comma in map | NONE | NONE -> `parser/parser_trailing_commas.rcg` |
| record initialiser | E:examples/records.rcg | covered |
| record initialiser, empty record | NONE | NONE -> `parser/parser_empty_record.rcg` |
| out-of-order record fields | T:test_record_out_of_order_field_initialization | covered |
| trailing comma in record initialiser | NONE | NONE -> `parser/parser_trailing_commas.rcg` |
| line comment `//` | E:examples/hello_su.rcg | covered |
| block comment `/* */` | NONE | NONE -> `lexer/lex_block_comments.rcg` |
| comment at end of file | NONE | NONE -> `lexer/lex_block_comments.rcg` |
| EOF without final newline | NONE | NONE -> `lexer/lex_eof_no_newline.rcg` |
| EN keyword preset | examples/*.rcg, tests | covered |
| SU keyword preset | examples/*.rcg, T:test_sunda_program_execution_and_keyword_rejection | covered |
| SU keywords `throw/break/continue` | E:examples/test_kontrol_su.rcg | covered |

## Token kinds

The EN lexer emits only `IDENT`, `INT`, `FLOAT`, `STRING`, `SYMBOL`, `EOF`;
keywords and literals stay `IDENT` and the parser matches their text. The SU
lexer emits the same plus `MODULE`, `IMPORT`, `FN`, `LET`, `CONST`, `RETURN`,
`IF`, `ELSE`, `WHILE`, `FOR`, `RECORD`, `TRY`, `CATCH`, `THROW`, `BREAK`,
`CONTINUE`, `TRUE`, `FALSE`, `NULL`.

| Token kind | Covered by | Status |
|---|---|---|
| IDENT | all examples | covered |
| INT | E:examples/collections.rcg | covered |
| FLOAT | T:48 | covered |
| STRING | E:examples/hello.rcg | covered |
| SYMBOL single: `{}():,;+-*/%=<>![]?.` | examples and T:test_lexer_stage0_tokens | covered |
| SYMBOL double: `-> == != <= >= &&` | examples and T:383, T:2097, T:2132 | covered |
| SYMBOL double: `\|\|` | NONE | NONE -> `parser/parser_precedence.rcg` |
| EOF | all examples | covered |
| EOF with no final newline | NONE | NONE -> `lexer/lex_eof_no_newline.rcg` |
| SU keyword/literal kinds | E:examples/hello_su.rcg, test_kontrol_su.rcg, T:1899 | covered |

## New corpus files

All are valid RANCAGE sources (`cage check` exits 0):

- `tests/conformance/corpus/lexer/lex_block_comments.rcg`
- `tests/conformance/corpus/lexer/lex_eof_no_newline.rcg`
- `tests/conformance/corpus/lexer/lex_numbers.rcg`
- `tests/conformance/corpus/lexer/lex_string_escapes.rcg` (astral literal)
- `tests/conformance/corpus/parser/parser_assign_targets.rcg`
- `tests/conformance/corpus/parser/parser_empty_blocks.rcg`
- `tests/conformance/corpus/parser/parser_empty_record.rcg`
- `tests/conformance/corpus/parser/parser_nested_calls.rcg`
- `tests/conformance/corpus/parser/parser_precedence.rcg`
- `tests/conformance/corpus/parser/parser_trailing_commas.rcg`
- `tests/conformance/corpus/parser/parser_types_nested.rcg`
- `tests/conformance/corpus/stmt/stmt_const_collections.rcg`
- `tests/conformance/corpus/stmt/stmt_return_void.rcg`
- `tests/conformance/corpus/stmt/stmt_try_untyped.rcg`
- `tests/conformance/corpus/su/su_full.rcg` (all SU keywords/literals)

## Oracle harness

Command:

    py -3 tests\conformance\oracle_harness.py

It runs `cage dump-ast` and `cage dump-ir` twice per corpus file and checks
byte identity, no BOM, valid UTF-8, ASCII-only output, sorted unique keys, one
JSON document, and exactly one trailing LF. Goldens are compared only when
present; `--update-goldens` writes them, but only for documents that pass.

Current output after Builder's CRLF fix (`sys.stdout.buffer.write` in
`src/rancage/cli.py::_handle_dump`):

    oracle_harness: 15 corpus files, 30 documents passed, 0 failed

The earlier run failed all 30 documents because Windows text-mode stdout turned
the canonical LF into CRLF (`...}\r\n`). Builder now writes UTF-8 through
`sys.stdout.buffer`, and the fix closes that gap: all 30 documents pass the
byte-canonical check, and the 30 committed goldens under
`tests/conformance/goldens/` contain no `0x0D` byte and no BOM. Determinism was
already clean (the harness never reported "two runs are not byte-identical").

The unavailable path was verified with a stand-in cage command:
`oracle_harness: command not available: cage dump-ast, cage dump-ir`, exit 2.
