// Node CLI / file wrapper around the browser-safe core (core.mjs).
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import {
  runWasmBytes,
  FILE_ERROR,
  IR_FORMAT_ERROR,
  OK,
  RESOURCE_LIMIT,
  RUNTIME_ERROR,
  UNCAUGHT_THROW,
} from './core.mjs';

export async function runWasm(wasmPath, options = {}) {
  let binary;
  try {
    binary = await readFile(wasmPath);
  } catch (error) {
    return {
      status: 'error',
      stdout: '',
      exitCode: null,
      errorCategory: FILE_ERROR,
      errorMessage: error.message,
    };
  }
  return runWasmBytes(binary, options);
}

export {
  runWasmBytes,
  FILE_ERROR,
  IR_FORMAT_ERROR,
  OK,
  RESOURCE_LIMIT,
  RUNTIME_ERROR,
  UNCAUGHT_THROW,
};

const invokedDirectly =
  process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;
if (invokedDirectly) {
  const wasmPath = process.argv[2];
  if (!wasmPath) {
    console.error('usage: node runner.mjs <file.wasm>');
    process.exitCode = 2;
  } else {
    runWasm(wasmPath).then((result) => {
      console.log(JSON.stringify(result));
      process.exitCode = 0;
    });
  }
}
