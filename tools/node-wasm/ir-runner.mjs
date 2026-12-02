// Node CLI wrapper for the plain-IR path: no wasm, no Python, no network.
// Prints one JSON object with the same field names as runner.mjs.
import { closeSync, fstatSync, openSync, readSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import { parseIRText, runIR, FILE_ERROR, IR_FORMAT_ERROR } from './core.mjs';

const MAX_IR_BYTES = 16 * 1024 * 1024;
// ignoreBOM keeps a leading U+FEFF in the text, so JSON.parse rejects it like Python does.
const STRICT_UTF8 = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true });

// One open handle, fstat on it, bounded read: closes the stat-then-read race.
function readCapped(filePath) {
  const fd = openSync(filePath, 'r');
  try {
    const stat = fstatSync(fd);
    if (!stat.isFile()) {
      const error = new Error(`Bukan berkas biasa: ${filePath}`);
      error.code = 'ENOTFILE';
      throw error;
    }
    const buffer = Buffer.allocUnsafe(MAX_IR_BYTES + 1);
    const read = readSync(fd, buffer, 0, MAX_IR_BYTES + 1, 0);
    return { bytes: buffer.subarray(0, read), tooLarge: read > MAX_IR_BYTES };
  } finally {
    closeSync(fd);
  }
}

export function runIRFile(filePath, options = {}) {
  const result = {
    status: 'error',
    stdout: '',
    exitCode: null,
    errorCategory: FILE_ERROR,
    errorMessage: null,
  };

  let bytes;
  try {
    const read = readCapped(filePath);
    if (read.tooLarge) {
      result.errorCategory = IR_FORMAT_ERROR;
      result.errorMessage = `Berkas IR melebihi batas ${MAX_IR_BYTES} byte`;
      return result;
    }
    bytes = read.bytes;
  } catch (error) {
    result.errorMessage = error.message;
    return result;
  }

  let text;
  try {
    text = STRICT_UTF8.decode(bytes);
  } catch (error) {
    result.errorCategory = IR_FORMAT_ERROR;
    result.errorMessage = `Berkas IR bukan UTF-8 yang valid: ${error.message}`;
    return result;
  }

  let program;
  try {
    program = parseIRText(text);
  } catch (error) {
    result.errorCategory = IR_FORMAT_ERROR;
    result.errorMessage = `JSON tidak valid: ${error.message}`;
    return result;
  }

  return runIR(program, options);
}

const invokedDirectly =
  process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;

if (invokedDirectly) {
  const irPath = process.argv[2];
  if (!irPath) {
    console.error('usage: node ir-runner.mjs <path-to-ir.json>');
    process.exitCode = 2;
  } else {
    const result = runIRFile(irPath);
    console.log(JSON.stringify(result));
    // Input problems are usage errors (2); program outcomes are not (0).
    const usageError =
      result.errorCategory === FILE_ERROR || result.errorCategory === IR_FORMAT_ERROR;
    process.exitCode = usageError ? 2 : 0;
  }
}
