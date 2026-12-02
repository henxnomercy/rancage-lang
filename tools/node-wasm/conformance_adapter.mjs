import { readFile, writeFile, unlink } from 'node:fs/promises';
import { spawnSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  runWasm,
  FILE_ERROR,
  IR_FORMAT_ERROR,
  OK,
  RUNTIME_ERROR,
} from './runner.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SRC_DIR = path.resolve(HERE, '..', '..', 'src');
const COMPILE_CODE = [
  'import sys, json, pathlib',
  'sys.path.insert(0, sys.argv[1])',
  'from rancage.wasm_backend import compile_ir_to_wasm',
  "ir = json.loads(pathlib.Path(sys.argv[2]).read_text(encoding='utf-8'))",
  'pathlib.Path(sys.argv[3]).write_bytes(compile_ir_to_wasm(ir))',
].join('\n');

function lenientJsonParse(text) {
  // Python's json.loads accepts Infinity/-Infinity/NaN; JSON.parse does not.
  // Parsed value is discarded; Python compiles the original file.
  return JSON.parse(
    text.replace(/-?Infinity\b/g, (m) => (m === '-Infinity' ? '-1e999' : '1e999')).replace(/\bNaN\b/g, 'null'),
  );
}

function parseArgs(argv) {
  const parsed = {
    fixture: null,
    resultFile: null,
    maxSteps: null,
    maxDepth: null,
    maxAllocatedUnits: null,
  };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--result-file') parsed.resultFile = argv[++i];
    else if (arg === '--max-steps') parsed.maxSteps = Number(argv[++i]);
    else if (arg === '--max-depth') parsed.maxDepth = Number(argv[++i]);
    else if (arg === '--max-allocated-units') parsed.maxAllocatedUnits = Number(argv[++i]);
    else if (arg.startsWith('--')) throw new Error(`unknown option: ${arg}`);
    else if (parsed.fixture === null) parsed.fixture = arg;
    else throw new Error(`unexpected argument: ${arg}`);
  }
  if (!parsed.fixture || !parsed.resultFile) {
    throw new Error('usage: conformance_adapter.mjs <fixture.rcb> --result-file <out.json> [--max-steps N] [--max-depth N] [--max-allocated-units N]');
  }
  return parsed;
}

function emptyResult() {
  return {
    status: 'error',
    stdout: '',
    exit_code: null,
    error_phase: null,
    error_category: null,
    error_message: null,
  };
}

function fail(result, phase, category, message) {
  result.status = 'error';
  result.error_phase = phase;
  result.error_category = category;
  result.error_message = message == null ? null : String(message);
  return result;
}

async function writeResult(pathName, result) {
  await writeFile(pathName, `${JSON.stringify(result)}\n`, 'utf8');
}

async function main(argv = process.argv.slice(2)) {
  let args;
  try {
    args = parseArgs(argv);
  } catch (error) {
    console.error(error.message);
    return 2;
  }

  const result = emptyResult();

  try {
    const raw = await readFile(args.fixture, 'utf8');
    lenientJsonParse(raw);
  } catch (error) {
    fail(result, 'load', FILE_ERROR, error.message);
    await writeResult(args.resultFile, result);
    return 0;
  }

  const wasmPath = path.join(
    tmpdir(),
    `rancage-${process.pid}-${Date.now()}-${Math.random().toString(16).slice(2)}.wasm`,
  );

  try {
    const python = process.env.RANCAGE_PYTHON || 'python';
    const proc = spawnSync(
      python,
      ['-c', COMPILE_CODE, SRC_DIR, path.resolve(args.fixture), wasmPath],
      { encoding: 'utf8' },
    );
    if (proc.error) {
      fail(result, 'load', FILE_ERROR, `compiler launch failed: ${proc.error.message}`);
      await writeResult(args.resultFile, result);
      return 0;
    }
    if (proc.status !== 0) {
      const detail = (proc.stderr || proc.stdout || 'WASM compilation failed').trim();
      fail(result, 'validate', IR_FORMAT_ERROR, detail);
      await writeResult(args.resultFile, result);
      return 0;
    }

    const run = await runWasm(wasmPath, {
      maxSteps: args.maxSteps,
      maxDepth: args.maxDepth,
      maxAllocatedUnits: args.maxAllocatedUnits,
    });
    if (run.status === 'pass') {
      result.status = 'pass';
      result.stdout = run.stdout;
      result.exit_code = run.exitCode;
      result.error_category = OK;
    } else {
      result.stdout = run.stdout;
      result.error_category = run.errorCategory;
      result.error_phase =
        run.errorCategory === FILE_ERROR ? 'load' :
        run.errorCategory === IR_FORMAT_ERROR ? 'validate' : 'execute';
      result.error_message = run.errorMessage;
    }
  } catch (error) {
    fail(result, 'execute', RUNTIME_ERROR, error instanceof Error ? error.message : String(error));
  } finally {
    try {
      await unlink(wasmPath);
    } catch {
      // ponytail: cleanup is best-effort; temp file is uniquely named and harmless if already gone.
    }
  }

  await writeResult(args.resultFile, result);
  return 0;
}

main().then(
  (code) => {
    process.exitCode = code;
  },
  (error) => {
    console.error(error instanceof Error ? error.message : String(error));
    process.exitCode = 1;
  },
);
