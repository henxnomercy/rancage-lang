// Node CLI wrapper for the plain-IR path: no wasm, no Python, no network.
// Prints one JSON object with the same field names as runner.mjs.
import { readFileSync, statSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import { parseIRText, runIR, FILE_ERROR, IR_FORMAT_ERROR } from './core.mjs';

const MAX_IR_BYTES = 16 * 1024 * 1024;
const STRICT_UTF8 = new TextDecoder('utf-8', { fatal: true });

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
    const stat = statSync(filePath);
    if (!stat.isFile()) {
      result.errorMessage = `Bukan berkas biasa: ${filePath}`;
      return result;
    }
    if (stat.size > MAX_IR_BYTES) {
      result.errorCategory = IR_FORMAT_ERROR;
      result.errorMessage = `Berkas IR terlalu besar: ${stat.size} byte (maksimum ${MAX_IR_BYTES})`;
      return result;
    }
    bytes = readFileSync(filePath);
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
    const usageError =
      result.errorCategory === FILE_ERROR ||
      (result.errorCategory === IR_FORMAT_ERROR && String(result.errorMessage).startsWith('JSON tidak valid'));
    process.exitCode = usageError ? 2 : 0;
  }
}
