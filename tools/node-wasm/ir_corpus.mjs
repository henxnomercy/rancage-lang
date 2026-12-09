#!/usr/bin/env node
// Corpus parity: JS direct-IR runtime (ir-runner.mjs) vs the Python reference VM
// over every IR case the S6 gate uses: selfhost/expected/ir/*.json (16) plus
// selfhost/expected/ir/conformance/*.json (69). Compares status, error category
// and stdout lines per case. Exit 0 only when all 85 agree.
import { spawnSync } from 'node:child_process';
import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { resolvePython } from './conformance_adapter.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const REPO = path.resolve(HERE, '..', '..');
const IR_DIR = path.join(REPO, 'selfhost', 'expected', 'ir');
const IR_CONF_DIR = path.join(IR_DIR, 'conformance');
const RUNNER = path.join(HERE, 'ir-runner.mjs');
// The reference adapter already reports phase and category; do not copy it.
const PY_ADAPTER = path.join(REPO, 'tests', 'conformance', 'adapters', 'python_vm_adapter.py');
// Same numbers as selfhost/gate.py RUNTIME_LIMITS (S6 uses them for both sides).
const LIMITS = [1_000_000, 10_000, 1_000_000];

function parseJsonOutput(text) {
  const lines = String(text || '').trim().split(/\r?\n/);
  for (let i = lines.length - 1; i >= 0; i -= 1) {
    try {
      const value = JSON.parse(lines[i]);
      if (value && typeof value === 'object') return value;
    } catch {
      // keep looking: a warning line may precede the JSON result
    }
  }
  return null;
}

function runPython(python, filePath, spawn = spawnSync) {
  const dir = mkdtempSync(path.join(tmpdir(), 'rcg-corpus-'));
  const resultFile = path.join(dir, 'result.json');
  try {
    const proc = spawn(
      python.command,
      [
        ...python.args, PY_ADAPTER, filePath,
        '--result-file', resultFile,
        '--max-steps', String(LIMITS[0]),
        '--max-depth', String(LIMITS[1]),
        '--max-allocated-units', String(LIMITS[2]),
      ],
      { encoding: 'utf8', timeout: 120_000 },
    );
    if (proc.error) return { error: proc.error.message };
    if (proc.status !== 0) {
      return { error: (proc.stderr || proc.stdout || `exit ${proc.status}`).trim().slice(0, 200) };
    }
    const raw = JSON.parse(readFileSync(resultFile, 'utf8'));
    return {
      stdout: String(raw.stdout ?? ''),
      category: String(raw.error_category || (raw.status === 'pass' ? 'OK' : '?')),
    };
  } catch (error) {
    return { error: error instanceof Error ? error.message : String(error) };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

function runJs(filePath, spawn = spawnSync) {
  const proc = spawn(process.execPath, [RUNNER, filePath], {
    encoding: 'utf8',
    timeout: 120_000,
  });
  if (proc.error) return { error: proc.error.message };
  const out = parseJsonOutput(proc.stdout);
  if (!out) {
    const detail = (proc.stderr || proc.stdout || `exit ${proc.status}`).trim().split('\n').pop();
    return { error: `unparseable runner output: ${detail}` };
  }
  return {
    stdout: String(out.stdout ?? ''),
    category: out.status === 'pass' ? 'OK' : String(out.errorCategory ?? 'HARNESS_ERROR'),
  };
}

export function corpusFiles() {
  const top = readdirSync(IR_DIR)
    .filter((name) => name.endsWith('.json'))
    .sort()
    .map((name) => path.join(IR_DIR, name));
  const conformance = readdirSync(IR_CONF_DIR)
    .filter((name) => name.endsWith('.json'))
    .sort()
    .map((name) => path.join(IR_CONF_DIR, name));
  return [...top, ...conformance];
}

function normStdout(text) {
  // Same rule as tests/conformance/parity_harness.py: compare lines, so one
  // trailing newline does not count as a difference.
  const normalized = String(text ?? '').replace(/\r\n/g, '\n');
  return normalized.endsWith('\n') ? normalized.slice(0, -1) : normalized;
}

function describeMismatch(name, python, js) {
  const parts = [];
  if (python.error) parts.push(`python error: ${python.error}`);
  if (js.error) parts.push(`js error: ${js.error}`);
  if (!python.error && !js.error) {
    if (python.category !== js.category) {
      parts.push(`category python=${python.category} js=${js.category}`);
    }
    if (normStdout(python.stdout) !== normStdout(js.stdout)) {
      const limit = 60;
      const p = python.stdout.length > limit ? `${python.stdout.slice(0, limit)}...` : python.stdout;
      const j = js.stdout.length > limit ? `${js.stdout.slice(0, limit)}...` : js.stdout;
      parts.push(`stdout python=${JSON.stringify(p)} js=${JSON.stringify(j)}`);
    }
  }
  return `${name}: ${parts.join('; ')}`;
}

export function main(argv = process.argv.slice(2), spawn = spawnSync) {
  const verbose = argv.includes('--verbose');
  const resolved = resolvePython();
  if (!resolved.ok) {
    console.log('IR corpus: python oracle unavailable');
    return 2;
  }

  const files = corpusFiles();
  let pythonPass = 0;
  let jsPass = 0;
  let agree = 0;
  const problems = [];

  for (const file of files) {
    const name = path.basename(file);
    const python = runPython(resolved.candidate, file, spawn);
    const js = runJs(file, spawn);
    const pythonOk = !python.error;
    const jsOk = !js.error;
    if (pythonOk) pythonPass += 1;
    if (jsOk) jsPass += 1;
    const same =
      pythonOk && jsOk && python.category === js.category &&
      normStdout(python.stdout) === normStdout(js.stdout);
    if (same) agree += 1;
    else problems.push(describeMismatch(name, python, js));
    if (verbose) console.log(`${same ? 'ok  ' : 'DIFF'} ${name}`);
  }

  for (const problem of problems.slice(0, verbose ? problems.length : 10)) {
    console.log(`  ${problem}`);
  }
  const summary =
    `IR corpus: total=${files.length} js_pass=${jsPass} python_pass=${pythonPass} agree=${agree}`;
  console.log(summary);
  return agree === files.length && files.length > 0 ? 0 : 1;
}

const invokedDirectly =
  process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;
if (invokedDirectly) {
  process.exitCode = main();
}
