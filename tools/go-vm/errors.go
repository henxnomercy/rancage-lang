// Error values and their categories.
//
// The categories are the documented adapter protocol from
// tests/conformance/adapters/python_vm_adapter.py, which is also what
// tools/node-wasm/core.mjs produces:
//
//	FILE_ERROR        the IR file could not be read or decoded
//	IR_FORMAT_ERROR   the IR loaded but failed VirtualMachine._validate
//	RUNTIME_ERROR     a validated program hit a semantic error
//	RESOURCE_LIMIT    one of the five documented limit phrases
//	UNCAUGHT_THROW    a throw escaped every SETUP_TRY
//
// The oracle decides the last three from the message text, so this file uses
// the same phrase list rather than a parallel Go type hierarchy.
package main

import "strings"

const (
	catFile    = "FILE_ERROR"
	catFormat  = "IR_FORMAT_ERROR"
	catRuntime = "RUNTIME_ERROR"
	catLimit   = "RESOURCE_LIMIT"
	catThrow   = "UNCAUGHT_THROW"
)

// limitPhrases are the five documented resource-limit messages, verbatim.
var limitPhrases = []string{
	"Batas instruksi program terlampaui",
	"Batas kedalaman pemanggilan fungsi terlampaui",
	"Batas alokasi memori program terlampaui",
	"Batas kapasitas koleksi terlampaui",
	"Batas panjang string terlampaui",
}

type vmError struct {
	category string
	message  string
}

func (e *vmError) Error() string { return e.message }

// categoryOf applies the adapter's _categorize rule.
func categoryOf(msg string) string {
	if strings.HasPrefix(msg, "Kesalahan tidak tertangkap") {
		return catThrow
	}
	for _, phrase := range limitPhrases {
		if strings.Contains(msg, phrase) {
			return catLimit
		}
	}
	return catRuntime
}

// rtError is a runtime-phase error; its category follows the message.
func rtError(msg string) error { return &vmError{categoryOf(msg), msg} }

// formatError is a validate-phase error, always IR_FORMAT_ERROR.
func formatError(msg string) error { return &vmError{catFormat, msg} }

// categoryOfErr reports an error's category, defaulting to RUNTIME_ERROR for
// anything that did not come through rtError or formatError (a Go-level bug).
func categoryOfErr(err error) string {
	if ve, ok := err.(*vmError); ok {
		return ve.category
	}
	return catRuntime
}
