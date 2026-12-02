// Browser-safe RANCAGE host adapter. No Node APIs: uses fetch + core.mjs only.
// Contract: runRancageWasm(wasmUrl) -> { ok, stdout: string[], value, degraded, error? }
// ponytail: the Wasm side exports only no-arg dispatchers, so the slice runs the
// module entry (main). Add function/arg selection only when the ABI exports params.
import { runWasmBytes } from '../node-wasm/core.mjs';

// Fallback: same shape as the Wasm path for the greeting slice.
export function greetingFallback() {
  return { ok: true, stdout: ['Wilujeng enjing'], value: 0, degraded: true };
}

export async function runRancageWasm(wasmUrl) {
  if (typeof WebAssembly === 'undefined') return greetingFallback();
  let bytes;
  try {
    const response = await fetch(wasmUrl);
    if (!response.ok) return greetingFallback();
    bytes = new Uint8Array(await response.arrayBuffer());
  } catch {
    return greetingFallback();
  }
  let result;
  try {
    result = runWasmBytes(bytes);
  } catch {
    return greetingFallback(); // LinkError-class transport failure
  }
  const ok = result.status === 'pass';
  if (!ok) {
    // The module never ran: ITS rejection (not ours) reaching here means bytes the
    // host refused to compile or instantiate, e.g. a CSP without 'wasm-unsafe-eval'
    // or bytes replaced in transit. That is a transport failure, so degrade like
    // any other; only a genuine RANCAGE runtime failure is a program bug.
    // ponytail: the core only counts 5 user throws and has no trap bytecode, so the
    // own-rejection heuristic cannot misfire today. Give the core a distinct
    // INTERNAL_ERROR category when the IR grows a trap and switch on it instead.
    const hostRejection = /WebAssembly\.(Module|Instance)/.test(result.errorMessage || '');
    if (hostRejection) return greetingFallback();
    // Program failure is a bug: surface it, never silently degrade.
    return {
      ok: false,
      stdout: result.stdout ? result.stdout.split('\n') : [],
      value: null,
      degraded: false,
      error: { phase: 'execute', category: result.errorCategory, message: result.errorMessage },
    };
  }
  return {
    ok: true,
    stdout: result.stdout.split('\n'),
    value: result.exitCode ?? 0,
    degraded: false,
  };
}
