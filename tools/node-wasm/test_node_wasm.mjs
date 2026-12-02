import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { runWasm } from './runner.mjs';
import { pythonCandidates, resolvePython } from './conformance_adapter.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ADAPTER = path.join(HERE, 'conformance_adapter.mjs');

const VALID_WASM = Uint8Array.from([
  0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00,
  0x01, 0x08, 0x02, 0x60, 0x01, 0x7e, 0x00, 0x60, 0x00, 0x00,
  0x02, 0x11, 0x01, 0x03, 0x65, 0x6e, 0x76,
  0x09, 0x70, 0x72, 0x69, 0x6e, 0x74, 0x5f, 0x69, 0x36, 0x34,
  0x00, 0x00,
  0x03, 0x02, 0x01, 0x01,
  0x07, 0x08, 0x01, 0x04, 0x6d, 0x61, 0x69, 0x6e, 0x00, 0x01,
  0x0a, 0x08, 0x01, 0x06, 0x00, 0x42, 0x2a, 0x10, 0x00, 0x0b,
]);

const TRAP_WASM = Uint8Array.from([
  0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00,
  0x01, 0x04, 0x01, 0x60, 0x00, 0x00,
  0x03, 0x02, 0x01, 0x00,
  0x07, 0x08, 0x01, 0x04, 0x6d, 0x61, 0x69, 0x6e, 0x00, 0x00,
  0x0a, 0x05, 0x01, 0x03, 0x00, 0x00, 0x0b,
]);

async function withTempDir(fn) {
  const dir = await mkdtemp(path.join(tmpdir(), 'rancage-node-wasm-test-'));
  try {
    return await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

test('valid wasm executes and captures stdout', async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, 'ok.wasm');
    await writeFile(file, VALID_WASM);
    const result = await runWasm(file);
    assert.equal(result.status, 'pass');
    assert.equal(result.stdout, '42');
    assert.equal(result.exitCode, 0);
    assert.equal(result.errorCategory, 'OK');
    assert.equal(result.errorMessage, null);
  });
});

test('runtime trap is reported as execute/runtime error', async () => {
  await withTempDir(async (dir) => {
    const file = path.join(dir, 'trap.wasm');
    await writeFile(file, TRAP_WASM);
    const result = await runWasm(file);
    assert.equal(result.status, 'error');
    assert.equal(result.errorCategory, 'RUNTIME_ERROR');
    assert.match(result.errorMessage ?? '', /unreachable|trap/i);
  });
});

test('invalid and missing wasm files are handled', async () => {
  await withTempDir(async (dir) => {
    const invalid = path.join(dir, 'invalid.wasm');
    await writeFile(invalid, Uint8Array.from([0x00, 0x01, 0x02]));
    const invalidResult = await runWasm(invalid);
    assert.equal(invalidResult.status, 'error');
    assert.equal(invalidResult.errorCategory, 'IR_FORMAT_ERROR');

    const missingResult = await runWasm(path.join(dir, 'missing.wasm'));
    assert.equal(missingResult.status, 'error');
    assert.equal(missingResult.errorCategory, 'FILE_ERROR');
  });
});

test('V0 adapter writes schema-compliant JSON', async () => {
  await withTempDir(async (dir) => {
    const fixture = path.join(dir, 'fixture.rcb');
    const resultFile = path.join(dir, 'result.json');
    const ir = {
      format: 'RANCAGE-IR',
      version: '0.2',
      module: 'main',
      entry: 'main',
      records: {},
      functions: {
        main: {
          params: [],
          param_types: [],
          return_type: 'void',
          code: [['PUSH', 7], ['CALL', 'print', 1], ['POP']],
        },
      },
    };
    await writeFile(fixture, `${JSON.stringify(ir)}\n`, 'utf8');

    const proc = spawnSync(
      process.execPath,
      [ADAPTER, fixture, '--result-file', resultFile],
      { encoding: 'utf8' },
    );
    assert.equal(proc.status, 0, proc.stderr);
    const result = JSON.parse(await (await import('node:fs/promises')).readFile(resultFile, 'utf8'));
    assert.deepEqual(Object.keys(result).sort(), [
      'error_category', 'error_message', 'error_phase', 'exit_code', 'status', 'stdout',
    ]);
    assert.equal(result.status, 'pass');
    assert.equal(result.stdout, '7');
    assert.equal(result.exit_code, 0);
    assert.equal(result.error_phase, null);
    assert.equal(result.error_category, 'OK');
    assert.equal(result.error_message, null);
  });
});

test('python resolver picks first working candidate and reports tried failures', () => {
  const candidates = [
    { command: 'py', args: ['-3'], label: 'py -3' },
    { command: 'python3', args: [], label: 'python3' },
    { command: 'python', args: [], label: 'python' },
  ];
  const calls = [];
  const fakeProbe = (candidate) => {
    calls.push(candidate.label);
    if (candidate.label === 'py -3') return { ok: false, reason: 'not found' };
    if (candidate.label === 'python3') return { ok: true, reason: null };
    return { ok: false, reason: 'should not be called' };
  };
  const resolved = resolvePython(candidates, fakeProbe);
  assert.equal(resolved.ok, true);
  assert.equal(resolved.candidate.label, 'python3');
  assert.deepEqual(calls, ['py -3', 'python3']);
  assert.equal(resolved.tried[0].ok, false);
  assert.equal(resolved.tried[1].ok, true);
});

test('python resolver fails with tried list when no candidate works', () => {
  const candidates = [
    { command: 'py', args: ['-3'], label: 'py -3' },
    { command: 'python', args: [], label: 'python' },
  ];
  const resolved = resolvePython(candidates, () => ({ ok: false, reason: 'stub' }));
  assert.equal(resolved.ok, false);
  assert.equal(resolved.candidate, null);
  assert.equal(resolved.tried.length, 2);
  assert.match(resolved.tried.map((t) => t.label + ':' + t.reason).join(';'), /py -3:stub;python:stub/);
});

test('python candidate order is platform-sensitive and honors RANCAGE_PYTHON', () => {
  const win = pythonCandidates('win32', {});
  assert.deepEqual(win.map((c) => c.label), ['py -3', 'python3', 'python']);
  const posix = pythonCandidates('linux', {});
  assert.deepEqual(posix.map((c) => c.label), ['python3', 'python']);
  const forced = pythonCandidates('win32', { RANCAGE_PYTHON: 'py -3.12' });
  assert.deepEqual(forced, [{ command: 'py', args: ['-3.12'], label: 'py -3.12' }]);
});
