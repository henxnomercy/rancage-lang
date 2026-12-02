// RANCAGE Wasm core: no Node imports, no filesystem, no Buffer/path. Entry: runWasmBytes(bytes, options).
// Browser-safe: pass a Uint8Array. Node wrapper (runner.mjs) reads the file.

const UTF8_DECODER = new TextDecoder();
const UTF8_ENCODER = new TextEncoder();

function utf8Length(text) {
  return UTF8_ENCODER.encode(text).length;
}

const OK = 'OK';
const FILE_ERROR = 'FILE_ERROR';
const IR_FORMAT_ERROR = 'IR_FORMAT_ERROR';
const RUNTIME_ERROR = 'RUNTIME_ERROR';
const RESOURCE_LIMIT = 'RESOURCE_LIMIT';
const UNCAUGHT_THROW = 'UNCAUGHT_THROW';

const MAX_STEPS = 1_000_000;
const MAX_DEPTH = 128;
const MAX_COLLECTION_SIZE = 100_000;
const MAX_STRING_LENGTH = 1_000_000;
const MAX_ALLOCATED_UNITS = 2_000_000;
const MAX_FORMAT_DEPTH = 32;
const MIN_INT64 = -(1n << 63n);
const MAX_INT64 = (1n << 63n) - 1n;

const INTRINSIC_ARITY = {
  print: 1, len: 1, push: 2, pop: 1, ord: 1, chr: 1,
  slice: 3, map_has: 2, map_remove: 2,
};

class RancageLimitError extends Error {
  constructor(message) {
    super(message);
    this.name = 'RancageLimitError';
    this.category = RESOURCE_LIMIT;
  }
}

class RancageExecutionError extends Error {
  constructor(message, category = RUNTIME_ERROR) {
    super(message);
    this.name = 'RancageExecutionError';
    this.category = category;
  }
}

class RancageUserThrow extends Error {
  constructor(value) {
    super('Rancage user throw');
    this.name = 'RancageUserThrow';
    this.value = value;
    this.category = UNCAUGHT_THROW;
  }
}

class RancageFloat {
  constructor(value) {
    this.value = value;
  }
}

class RancageRecord {
  constructor(name, fields) {
    this.name = name;
    this.fields = fields;
  }
}

function formatFloat(value) {
  if (!Number.isFinite(value)) return String(value);
  if (Object.is(value, -0)) return '-0.0';
  if (Number.isInteger(value)) return `${value}.0`;
  return String(value);
}

function decodeValue(raw) {
  if (raw === null || typeof raw === 'boolean' || typeof raw === 'string' || typeof raw === 'bigint') return raw;
  if (typeof raw === 'number') return Number.isInteger(raw) ? BigInt(raw) : new RancageFloat(raw);
  if (raw && typeof raw === 'object' && !Array.isArray(raw) && typeof raw.$t === 'string') {
    if (raw.$t === 'null') return null;
    if (raw.$t === 'bool') return raw.v === true;
    if (raw.$t === 'int') return BigInt(raw.v);
    if (raw.$t === 'float') return new RancageFloat(Number(raw.v));
    if (raw.$t === 'str') return raw.v;
  }
  throw new RancageExecutionError('Konstanta PUSH tidak valid');
}

function formatValue(value, seen = new Set(), depth = 0) {
  if (depth > MAX_FORMAT_DEPTH) {
    if (value instanceof RancageRecord) return `${value.name} {...}`;
    if (Array.isArray(value)) return '[...]';
    if (value instanceof Map) return '{...}';
    return '...';
  }
  if (value === true) return 'true';
  if (value === false) return 'false';
  if (value === null) return 'null';
  if (typeof value === 'string') return depth > 0 ? `'${value}'` : value;
  if (typeof value === 'bigint') return value.toString();
  if (value instanceof RancageFloat) return formatFloat(value.value);
  if (typeof value === 'number') return formatFloat(value);

  if (seen.has(value)) return '<cycle>';
  seen.add(value);
  try {
    if (value instanceof RancageRecord) {
      const entries = [];
      for (const [key, item] of value.fields) entries.push(`'${key}': ${formatValue(item, seen, depth + 1)}`);
      return `${value.name} {${entries.join(', ')}}`;
    }
    if (Array.isArray(value)) {
      return `[${value.map((item) => formatValue(item, seen, depth + 1)).join(', ')}]`;
    }
    if (value instanceof Map) {
      const entries = [];
      for (const [key, item] of value) entries.push(`'${key}': ${formatValue(item, seen, depth + 1)}`);
      return `{${entries.join(', ')}}`;
    }
    return String(value);
  } finally {
    seen.delete(value);
  }
}

function isInt(value) {
  return typeof value === 'bigint';
}

function isFloat(value) {
  return value instanceof RancageFloat;
}

function isNumber(value) {
  return isInt(value) || isFloat(value);
}

function numeric(value) {
  return isInt(value) ? Number(value) : value.value;
}

function requireBool(value) {
  if (typeof value !== 'boolean') throw new RancageExecutionError('Operasi membutuhkan boolean');
  return value;
}

function requireNumber(value) {
  if (!isNumber(value)) throw new RancageExecutionError('Operasi membutuhkan angka');
  return value;
}

function checkInt(value) {
  if (value < MIN_INT64 || value > MAX_INT64) throw new RancageExecutionError('Integer overflow');
  return value;
}

function pyMod(a, b) {
  if (isInt(a) && isInt(b)) {
    if (b === 0n) throw new RancageExecutionError('Pembagian dengan nol');
    return checkInt(((a % b) + b) % b);
  }
  const left = numeric(a);
  const right = numeric(b);
  if (right === 0) throw new RancageExecutionError('Pembagian dengan nol');
  let result = left % right;
  if (result !== 0 && (result < 0) !== (right < 0)) result += right;
  return new RancageFloat(result);
}

function sameTypeAndValue(a, b) {
  if (a === null || b === null) return a === b;
  if (isNumber(a) || isNumber(b)) return false;
  if (typeof a !== typeof b) return false;
  if (a instanceof RancageFloat || b instanceof RancageFloat) return false;
  if (Array.isArray(a) || a instanceof Map || a instanceof RancageRecord) return a === b;
  return a === b;
}

function chargeAllocation(state, units) {
  if (units < 0) throw new RancageExecutionError('Unit alokasi tidak valid');
  if (state.allocatedUnits + units > state.limits.maxAllocatedUnits) {
    throw new RancageLimitError('Batas alokasi memori program terlampaui');
  }
  state.allocatedUnits += units;
}

function binary(op, a, b, state) {
  if (op === 'ADD') {
    if (typeof a === 'string' && typeof b === 'string') {
      if (a.length + b.length > MAX_STRING_LENGTH) throw new RancageLimitError('Batas panjang string terlampaui');
      chargeAllocation(state, a.length + b.length);
      return a + b;
    }
    const left = requireNumber(a);
    const right = requireNumber(b);
    if (isInt(left) && isInt(right)) return checkInt(left + right);
    return new RancageFloat(numeric(left) + numeric(right));
  }
  if (op === 'SUB' || op === 'MUL') {
    const left = requireNumber(a);
    const right = requireNumber(b);
    if (isInt(left) && isInt(right)) {
      return checkInt(op === 'SUB' ? left - right : left * right);
    }
    return new RancageFloat(op === 'SUB' ? numeric(left) - numeric(right) : numeric(left) * numeric(right));
  }
  if (op === 'DIV') {
    const left = requireNumber(a);
    const right = requireNumber(b);
    if (numeric(right) === 0) throw new RancageExecutionError('Pembagian dengan nol');
    return new RancageFloat(numeric(left) / numeric(right));
  }
  if (op === 'MOD') return pyMod(a, b);
  if (op === 'EQ') {
    if (isNumber(a) && isNumber(b)) return numeric(a) === numeric(b);
    return sameTypeAndValue(a, b);
  }
  if (op === 'NE') {
    if (isNumber(a) && isNumber(b)) return numeric(a) !== numeric(b);
    return !sameTypeAndValue(a, b);
  }
  if (op === 'LT' || op === 'LE' || op === 'GT' || op === 'GE') {
    const left = numeric(requireNumber(a));
    const right = numeric(requireNumber(b));
    if (op === 'LT') return left < right;
    if (op === 'LE') return left <= right;
    if (op === 'GT') return left > right;
    return left >= right;
  }
  if (op === 'AND') return requireBool(a) && requireBool(b);
  if (op === 'OR') return requireBool(a) || requireBool(b);
  throw new RancageExecutionError(`Opcode tidak didukung: ${op}`);
}

function pop(stack) {
  if (stack.length === 0) throw new RancageExecutionError('Stack underflow');
  return stack.pop();
}

function checkJump(target, length) {
  if (!Number.isInteger(target) || target < 0 || target > length) {
    throw new RancageExecutionError('Target jump bytecode tidak valid');
  }
}

function callIntrinsic(name, args, state, emit) {
  if (name === 'print') {
    emit(formatValue(args[0]));
    return null;
  }
  if (name === 'len') {
    const target = args[0];
    if (target === null) throw new RancageExecutionError('Null reference dereference');
    if (typeof target === 'string') return BigInt(Array.from(target).length);
    if (Array.isArray(target)) return BigInt(target.length);
    if (target instanceof Map) return BigInt(target.size);
    throw new RancageExecutionError(`Fungsi len tidak mendukung tipe: ${typeof target}`);
  }
  if (name === 'push') {
    const target = args[0];
    if (target === null) throw new RancageExecutionError('Null reference dereference');
    if (!Array.isArray(target)) throw new RancageExecutionError('Argumen pertama push harus bertipe list');
    if (target.length >= MAX_COLLECTION_SIZE) throw new RancageLimitError('Batas kapasitas koleksi terlampaui');
    chargeAllocation(state, 1);
    target.push(args[1]);
    return null;
  }
  if (name === 'pop') {
    const target = args[0];
    if (target === null) throw new RancageExecutionError('Null reference dereference');
    if (!Array.isArray(target)) throw new RancageExecutionError('Argumen pop harus bertipe list');
    if (target.length === 0) throw new RancageExecutionError('Operasi pop pada list kosong');
    return target.pop();
  }
  if (name === 'ord') {
    const target = args[0];
    if (target === null) throw new RancageExecutionError('Null reference dereference');
    if (typeof target !== 'string') throw new RancageExecutionError('Argumen ord harus bertipe string');
    const chars = Array.from(target);
    if (chars.length !== 1) throw new RancageExecutionError('Fungsi ord membutuhkan string tepat 1 karakter');
    return BigInt(chars[0].codePointAt(0));
  }
  if (name === 'chr') {
    const cp = args[0];
    if (!isInt(cp)) throw new RancageExecutionError('Argumen chr harus bertipe integer');
    const code = Number(cp);
    if (code < 0 || (code >= 0xD800 && code <= 0xDFFF) || code > 0x10FFFF) {
      throw new RancageExecutionError(`Code point Unicode tidak valid: ${code}`);
    }
    chargeAllocation(state, 1);
    return String.fromCodePoint(code);
  }
  if (name === 'slice') {
    const target = args[0];
    const startValue = args[1];
    const lengthValue = args[2];
    if (target === null) throw new RancageExecutionError('Null reference dereference');
    if (typeof target !== 'string') throw new RancageExecutionError('Argumen 1 slice harus bertipe string');
    if (!isInt(startValue) || !isInt(lengthValue)) {
      throw new RancageExecutionError('Argumen start dan length slice harus bertipe integer');
    }
    const chars = Array.from(target);
    const start = Number(startValue);
    const length = Number(lengthValue);
    if (start < 0 || length < 0 || start > chars.length) {
      throw new RancageExecutionError('Argumen slice di luar batas yang valid');
    }
    const sliceLength = Math.min(chars.length, start + length) - start;
    if (sliceLength > MAX_STRING_LENGTH) throw new RancageLimitError('Batas panjang string terlampaui');
    chargeAllocation(state, sliceLength);
    return chars.slice(start, start + sliceLength).join('');
  }
  if (name === 'map_has' || name === 'map_remove') {
    const target = args[0];
    const key = args[1];
    if (target === null) throw new RancageExecutionError('Null reference dereference');
    if (!(target instanceof Map)) throw new RancageExecutionError(`Argumen 1 ${name} harus bertipe map`);
    if (typeof key !== 'string') throw new RancageExecutionError(`Argumen 2 ${name} harus bertipe string`);
    if (name === 'map_has') return target.has(key);
    if (!target.has(key)) return false;
    target.delete(key);
    return true;
  }
  throw new RancageExecutionError(`Intrinsic tidak dikenal: ${name}`);
}

function callFunction(name, args, depth, state, emit) {
  if (depth >= state.limits.maxDepth) throw new RancageLimitError('Batas kedalaman pemanggilan fungsi terlampaui');
  const fn = state.meta.functions[name];
  if (fn === undefined) throw new RancageExecutionError(`Fungsi bytecode tidak ditemukan: ${name}`);
  const params = fn.params || [];
  const code = fn.code || [];
  if (args.length !== params.length) throw new RancageExecutionError(`Jumlah argumen fungsi '${name}' tidak sesuai`);

  const locals = new Map();
  params.forEach((param, index) => locals.set(param, args[index]));
  const stack = [];
  const handlers = [];
  let ip = 0;

  while (ip < code.length) {
    state.steps += 1;
    if (state.steps > state.limits.maxSteps) throw new RancageLimitError('Batas instruksi program terlampaui');
    const ins = code[ip];
    const op = ins[0];
    try {
      switch (op) {
        case 'SETUP_TRY':
          checkJump(ins[1], code.length);
          handlers.push([ins[1], stack.length]);
          break;
        case 'POP_TRY':
          if (handlers.length) handlers.pop();
          break;
        case 'THROW':
          throw new RancageUserThrow(pop(stack));
        case 'BREAK':
        case 'CONTINUE':
          checkJump(ins[1], code.length);
          ip = ins[1];
          continue;
        case 'PUSH':
          stack.push(decodeValue(ins[1]));
          break;
        case 'LOAD':
          if (!locals.has(ins[1])) throw new RancageExecutionError(`Variabel runtime tidak ditemukan: ${ins[1]}`);
          stack.push(locals.get(ins[1]));
          break;
        case 'STORE':
          locals.set(ins[1], pop(stack));
          break;
        case 'POP':
          pop(stack);
          break;
        case 'JUMP':
          checkJump(ins[1], code.length);
          ip = ins[1];
          continue;
        case 'JUMP_IF_FALSE': {
          const condition = pop(stack);
          if (typeof condition !== 'boolean') throw new RancageExecutionError('Kondisi branch bukan boolean');
          if (!condition) {
            checkJump(ins[1], code.length);
            ip = ins[1];
            continue;
          }
          break;
        }
        case 'CALL': {
          const callee = ins[1];
          const argc = ins[2];
          if (!Number.isInteger(argc) || argc < 0 || stack.length < argc) {
            throw new RancageExecutionError('Instruksi CALL tidak valid');
          }
          const callArgs = argc ? stack.splice(stack.length - argc, argc) : [];
          if (Object.prototype.hasOwnProperty.call(INTRINSIC_ARITY, callee)) {
            stack.push(callIntrinsic(callee, callArgs, state, emit));
          } else {
            stack.push(callFunction(callee, callArgs, depth + 1, state, emit));
          }
          break;
        }
        case 'RETURN':
          return pop(stack);
        case 'NOT':
          stack.push(!requireBool(pop(stack)));
          break;
        case 'NEG': {
          const value = requireNumber(pop(stack));
          stack.push(isInt(value) ? checkInt(-value) : new RancageFloat(-value.value));
          break;
        }
        case 'MAKE_LIST': {
          const count = ins[1];
          if (stack.length < count) throw new RancageExecutionError('Stack underflow pada MAKE_LIST');
          if (count > MAX_COLLECTION_SIZE) throw new RancageLimitError('Batas kapasitas koleksi terlampaui');
          chargeAllocation(state, count + 1);
          stack.push(count ? stack.splice(stack.length - count, count) : []);
          break;
        }
        case 'LIST_GET': {
          const index = pop(stack);
          const target = pop(stack);
          if (target === null) throw new RancageExecutionError('Null reference dereference');
          if (!Array.isArray(target)) throw new RancageExecutionError('Operasi membutuhkan list');
          if (!isInt(index)) throw new RancageExecutionError('Indeks list harus integer');
          const pos = Number(index);
          if (pos < 0 || pos >= target.length) throw new RancageExecutionError(`Indeks list di luar batas: ${pos} (panjang ${target.length})`);
          stack.push(target[pos]);
          break;
        }
        case 'LIST_SET': {
          const value = pop(stack);
          const index = pop(stack);
          const target = pop(stack);
          if (target === null) throw new RancageExecutionError('Null reference dereference');
          if (!Array.isArray(target)) throw new RancageExecutionError('Operasi membutuhkan list');
          if (!isInt(index)) throw new RancageExecutionError('Indeks list harus integer');
          const pos = Number(index);
          if (pos < 0 || pos >= target.length) throw new RancageExecutionError(`Indeks list di luar batas: ${pos} (panjang ${target.length})`);
          target[pos] = value;
          break;
        }
        case 'MAKE_MAP': {
          const count = ins[1];
          const total = 2 * count;
          if (stack.length < total) throw new RancageExecutionError('Stack underflow pada MAKE_MAP');
          if (count > MAX_COLLECTION_SIZE) throw new RancageLimitError('Batas kapasitas koleksi terlampaui');
          chargeAllocation(state, count + 1);
          const raw = total ? stack.splice(stack.length - total, total) : [];
          const map = new Map();
          for (let i = 0; i < total; i += 2) {
            if (typeof raw[i] !== 'string') throw new RancageExecutionError('Key map harus string');
            map.set(raw[i], raw[i + 1]);
          }
          stack.push(map);
          break;
        }
        case 'MAP_GET': {
          const key = pop(stack);
          const target = pop(stack);
          if (target === null) throw new RancageExecutionError('Null reference dereference');
          if (!(target instanceof Map)) throw new RancageExecutionError('Operasi membutuhkan map');
          if (typeof key !== 'string') throw new RancageExecutionError('Key map harus string');
          if (!target.has(key)) throw new RancageExecutionError(`Key map tidak ditemukan: '${key}'`);
          stack.push(target.get(key));
          break;
        }
        case 'MAP_SET': {
          const value = pop(stack);
          const key = pop(stack);
          const target = pop(stack);
          if (target === null) throw new RancageExecutionError('Null reference dereference');
          if (!(target instanceof Map)) throw new RancageExecutionError('Operasi membutuhkan map');
          if (typeof key !== 'string') throw new RancageExecutionError('Key map harus string');
          if (!target.has(key)) {
            if (target.size >= MAX_COLLECTION_SIZE) throw new RancageLimitError('Batas kapasitas koleksi terlampaui');
            chargeAllocation(state, 1);
          }
          target.set(key, value);
          break;
        }
        case 'MAKE_RECORD': {
          const fields = ins[2] || [];
          if (stack.length < fields.length) throw new RancageExecutionError('Stack underflow pada MAKE_RECORD');
          chargeAllocation(state, fields.length + 1);
          const values = fields.length ? stack.splice(stack.length - fields.length, fields.length) : [];
          const recordFields = new Map();
          fields.forEach((field, index) => recordFields.set(field, values[index]));
          stack.push(new RancageRecord(ins[1], recordFields));
          break;
        }
        case 'GET_FIELD': {
          const target = pop(stack);
          if (target === null) throw new RancageExecutionError('Null reference dereference');
          if (!(target instanceof RancageRecord)) throw new RancageExecutionError(`Akses field '${ins[1]}' pada tipe non-record`);
          if (!target.fields.has(ins[1])) throw new RancageExecutionError(`Field '${ins[1]}' tidak ditemukan pada record '${target.name}'`);
          stack.push(target.fields.get(ins[1]));
          break;
        }
        case 'SET_FIELD': {
          const value = pop(stack);
          const target = pop(stack);
          if (target === null) throw new RancageExecutionError('Null reference dereference');
          if (!(target instanceof RancageRecord)) throw new RancageExecutionError(`Mutasi field '${ins[1]}' pada tipe non-record`);
          if (!target.fields.has(ins[1])) throw new RancageExecutionError(`Field '${ins[1]}' tidak ditemukan pada record '${target.name}'`);
          target.fields.set(ins[1], value);
          break;
        }
        case 'STRING_GET': {
          const index = pop(stack);
          const target = pop(stack);
          if (target === null) throw new RancageExecutionError('Null reference dereference');
          if (typeof target !== 'string') throw new RancageExecutionError('Operasi membutuhkan string');
          if (!isInt(index)) throw new RancageExecutionError('Indeks string harus integer');
          const chars = Array.from(target);
          const pos = Number(index);
          if (pos < 0 || pos >= chars.length) throw new RancageExecutionError(`Indeks string di luar batas: ${pos} (panjang ${chars.length})`);
          chargeAllocation(state, 1);
          stack.push(chars[pos]);
          break;
        }
        default: {
          const right = pop(stack);
          const left = pop(stack);
          stack.push(binary(op, left, right, state));
        }
      }
    } catch (error) {
      if (error instanceof RancageUserThrow && handlers.length) {
        const [target, savedStackLength] = handlers.pop();
        stack.length = savedStackLength;
        stack.push(error.value);
        ip = target;
        continue;
      }
      throw error;
    }
    ip += 1;
  }
  return null;
}

function categorizeError(error) {
  if (error instanceof RancageLimitError) return RESOURCE_LIMIT;
  if (error instanceof RancageUserThrow) return UNCAUGHT_THROW;
  if (error instanceof RancageExecutionError) return error.category;
  if (error instanceof WebAssembly.RuntimeError) {
    return /memory|size|limit/i.test(error.message || '') ? RESOURCE_LIMIT : RUNTIME_ERROR;
  }
  return RUNTIME_ERROR;
}

function makeImports(options, state) {
  const emit = (text) => {
    const nextBytes = state.bytes + utf8Length(text);
    const maxBytes = options.maxOutputBytes ?? 1_000_000;
    const maxLines = options.maxOutputLines ?? 100_000;
    if (nextBytes > maxBytes || state.lines.length + 1 > maxLines) {
      throw new RancageLimitError('Batas keluaran program terlampaui');
    }
    state.bytes = nextBytes;
    state.lines.push(text);
  };

  const hostStep = (fnIdx, _pcHint, metaLen) => {
    try {
      if (!state.meta) {
        if (!state.memory) throw new RancageExecutionError('WASM memory unavailable');
        const length = Number(metaLen);
        state.meta = JSON.parse(UTF8_DECODER.decode(new Uint8Array(state.memory.buffer, 0, length)));
      }
      const index = Number(fnIdx);
      if (state.hostResults.has(index)) return 0n;
      const name = Object.keys(state.meta.functions)[index];
      if (name === undefined) throw new RancageExecutionError('Fungsi bytecode tidak ditemukan');
      const result = callFunction(name, [], 0, state, emit);
      if (index === 0) {
        state.hasHostResult = true;
        if (result === null || result === undefined || isInt(result)) state.exitCode = 0;
        else throw new RancageExecutionError('Fungsi main harus mengembalikan int atau void');
      }
      state.hostResults.set(index, result);
      return 0n;
    } catch (error) {
      error.category = categorizeError(error);
      throw error;
    }
  };

  return {
    env: {
      print_i64: (value) => emit(BigInt(value).toString()),
      print_f64: (value) => emit(formatFloat(Number(value))),
      print_bool: (value) => emit(value ? 'true' : 'false'),
      host_step: hostStep,
    },
  };
}

export function runWasmBytes(binary, options = {}) {
  const result = {
    status: 'error',
    stdout: '',
    exitCode: null,
    errorCategory: RUNTIME_ERROR,
    errorMessage: null,
  };
  const state = {
    lines: [],
    bytes: 0,
    memory: null,
    meta: null,
    hostResults: new Map(),
    hasHostResult: false,
    exitCode: 0,
    steps: 0,
    allocatedUnits: 0,
    limits: {
      maxSteps: options.maxSteps ?? MAX_STEPS,
      maxDepth: options.maxDepth ?? MAX_DEPTH,
      maxAllocatedUnits: options.maxAllocatedUnits ?? MAX_ALLOCATED_UNITS,
    },
  };

  try {
    if (!(binary instanceof Uint8Array)) {
      result.errorCategory = IR_FORMAT_ERROR;
      result.errorMessage = 'runWasmBytes expects a Uint8Array';
      return result;
    }

    let module;
    try {
      module = new WebAssembly.Module(binary);
    } catch (error) {
      result.errorCategory = IR_FORMAT_ERROR;
      result.errorMessage = `WebAssembly compile failed: ${error.message}`;
      return result;
    }

    let instance;
    try {
      instance = new WebAssembly.Instance(module, makeImports(options, state));
    } catch (error) {
      result.errorCategory = error instanceof WebAssembly.LinkError ? IR_FORMAT_ERROR : RUNTIME_ERROR;
      result.errorMessage = error.message;
      result.stdout = state.lines.join('\n');
      return result;
    }

    state.memory = instance.exports.memory;
    const maxMemoryBytes = options.maxMemoryBytes;
    if (
      state.memory instanceof WebAssembly.Memory &&
      maxMemoryBytes != null &&
      state.memory.buffer.byteLength > maxMemoryBytes
    ) {
      throw new RancageLimitError('Batas memori WebAssembly terlampaui');
    }

    const main = instance.exports.main;
    if (typeof main === 'function') {
      const returned = main();
      if (state.hasHostResult) {
        result.exitCode = state.exitCode;
      } else if (returned !== undefined) {
        if (typeof returned === 'bigint') result.exitCode = Number(returned);
        else if (typeof returned === 'number' && Number.isInteger(returned)) result.exitCode = returned;
        else throw new RancageExecutionError('Fungsi main harus mengembalikan int atau void');
      } else {
        result.exitCode = 0;
      }
    } else {
      result.exitCode = 0;
    }

    result.stdout = state.lines.join('\n');
    result.status = 'pass';
    result.errorCategory = OK;
    result.errorMessage = null;
    return result;
  } catch (error) {
    result.stdout = state.lines.join('\n');
    result.errorCategory = categorizeError(error);
    result.errorMessage = error instanceof Error ? error.message : String(error);
    if (result.errorMessage == null) result.errorMessage = String(error);
    return result;
  }
}

export {
  FILE_ERROR,
  IR_FORMAT_ERROR,
  OK,
  RESOURCE_LIMIT,
  RUNTIME_ERROR,
  UNCAUGHT_THROW,
};

