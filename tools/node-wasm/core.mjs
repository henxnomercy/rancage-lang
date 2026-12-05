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
const MAX_STRING_LENGTH = 10_000_000;
const MAX_ALLOCATED_UNITS = 2_000_000;
const MAX_FORMAT_DEPTH = 32;
const MIN_INT64 = -(1n << 63n);
const MAX_INT64 = (1n << 63n) - 1n;

const INTRINSIC_ARITY = {
  print: 1, len: 1, push: 2, pop: 1, ord: 1, chr: 1,
  slice: 3, map_has: 2, map_remove: 2,
  str: 1, keys: 1, int: 1,
};

const MAX_FUNCTIONS = 10_000;
const MAX_INSTRUCTIONS_PER_FN = 1_000_000;
const MAX_TOTAL_INSTRUCTIONS = 2_000_000;
const MAX_DEPTH_CEILING = 100_000;
const MAX_IR_BYTES = 16 * 1024 * 1024;

const OPS_WITHOUT_OPERANDS = new Set([
  'POP', 'ADD', 'SUB', 'MUL', 'DIV', 'MOD', 'EQ', 'NE', 'LT', 'LE', 'GT',
  'GE', 'AND', 'OR', 'NOT', 'NEG', 'RETURN', 'THROW', 'POP_TRY', 'STRING_GET',
  'LIST_GET', 'LIST_SET', 'MAP_GET', 'MAP_SET',
]);

const OPS = new Set([
  ...OPS_WITHOUT_OPERANDS,
  'PUSH', 'LOAD', 'STORE', 'JUMP', 'JUMP_IF_FALSE', 'SETUP_TRY', 'BREAK',
  'CONTINUE', 'CALL', 'MAKE_LIST', 'MAKE_MAP', 'MAKE_RECORD', 'GET_FIELD',
  'SET_FIELD',
]);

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

class RancageFormatError extends Error {
  constructor(message) {
    super(message);
    this.name = 'RancageFormatError';
    this.category = IR_FORMAT_ERROR;
  }
}

function formatFloat(value) {
  if (Number.isNaN(value)) return 'nan';
  if (value === Infinity) return 'inf';
  if (value === -Infinity) return '-inf';
  if (Object.is(value, -0)) return '-0.0';
  const abs = Math.abs(value);
  if (abs !== 0 && (abs >= 1e16 || abs < 1e-4)) {
    const [mantissa, exponent] = value.toExponential().split('e');
    const exp = Number(exponent);
    const sign = exp < 0 ? '-' : '+';
    return `${mantissa}e${sign}${String(Math.abs(exp)).padStart(2, '0')}`;
  }
  const text = String(value);
  return text.includes('.') ? text : `${text}.0`;
}

// Python counts code points, not UTF-16 units.
function strLength(text) {
  return /[\uD800-\uDFFF]/.test(text) ? Array.from(text).length : text.length;
}

function compareStrings(a, b) {
  const left = Array.from(a);
  const right = Array.from(b);
  const limit = Math.min(left.length, right.length);
  for (let i = 0; i < limit; i += 1) {
    const x = left[i].codePointAt(0);
    const y = right[i].codePointAt(0);
    if (x !== y) return x < y ? -1 : 1;
  }
  if (left.length === right.length) return 0;
  return left.length < right.length ? -1 : 1;
}

// Exact ordering; NaN yields null (unordered, every comparison is false).
function compareNumbers(a, b) {
  if (isInt(a) && isInt(b)) return a < b ? -1 : a > b ? 1 : 0;
  if (isFloat(a) && isFloat(b)) {
    if (Number.isNaN(a.value) || Number.isNaN(b.value)) return null;
    return a.value < b.value ? -1 : a.value > b.value ? 1 : 0;
  }
  const int = isInt(a) ? a : b;
  const float = isFloat(a) ? a.value : b.value;
  const flipped = isInt(a) ? 1 : -1;
  if (Number.isNaN(float)) return null;
  if (float === Infinity) return -flipped;
  if (float === -Infinity) return flipped;
  if (Number.isInteger(float)) {
    const exact = BigInt(float);
    const cmp = int < exact ? -1 : int > exact ? 1 : 0;
    return flipped * cmp;
  }
  const whole = Math.trunc(float);
  const bound = BigInt(whole);
  let cmp = int < bound ? -1 : int > bound ? 1 : 0;
  if (cmp === 0) {
    const fraction = float - whole;
    cmp = fraction > 0 ? -1 : fraction < 0 ? 1 : 0;
  }
  return flipped * cmp;
}

function valuesEqual(a, b, active = null) {
  if (a === b) return true;
  if (isNumber(a) || isNumber(b)) {
    return isNumber(a) && isNumber(b) && compareNumbers(a, b) === 0;
  }
  if (a === null || b === null) return false;
  if (typeof a !== typeof b) return false;
  if (typeof a !== 'object') return false;

  const pending = active || new Map();
  const partners = pending.get(a);
  if (partners && partners.has(b)) return true; // matches the Python reference result
  if (partners) partners.add(b);
  else pending.set(a, new Set([b]));

  try {
    if (Array.isArray(a)) {
      return Array.isArray(b)
        && a.length === b.length
        && a.every((item, index) => valuesEqual(item, b[index], pending));
    }
    if (a instanceof Map && b instanceof Map) {
      return a.size === b.size
        && [...a].every(([key, value]) => b.has(key) && valuesEqual(value, b.get(key), pending));
    }
    if (a instanceof RancageRecord && b instanceof RancageRecord) {
      return a.name === b.name
        && a.fields.size === b.fields.size
        && [...a.fields].every(([key, value]) => b.fields.has(key) && valuesEqual(value, b.fields.get(key), pending));
    }
    return false;
  } finally {
    pending.get(a).delete(b);
  }
}

function decodeTyped(raw) {
  const keys = Object.keys(raw);
  if (raw.$t === 'null') {
    if (keys.length !== 1) throw new RancageFormatError('Konstanta PUSH tidak valid');
    return null;
  }
  if (raw.$t === 'bool') {
    if (keys.length !== 2 || typeof raw.v !== 'boolean') throw new RancageFormatError('Konstanta PUSH tidak valid');
    return raw.v;
  }
  if (raw.$t === 'int') {
    if (keys.length !== 2) throw new RancageFormatError('Konstanta PUSH tidak valid');
    if (typeof raw.v === 'bigint') return formatIntRange(raw.v);
    if (typeof raw.v === 'number') {
      if (!Number.isSafeInteger(raw.v)) throw new RancageFormatError('Konstanta integer di luar batas 64-bit');
      return formatIntRange(BigInt(raw.v));
    }
    if (typeof raw.v === 'string' && /^-?\d+$/.test(raw.v)) return formatIntRange(exactBigInt(raw.v));
    if (raw.v && typeof raw.v === 'object' && typeof raw.v.$exactInt === 'string'
        && Object.keys(raw.v).length === 1) {
      if (!/^-?\d+$/.test(raw.v.$exactInt)) throw new RancageFormatError('Konstanta PUSH tidak valid');
      return formatIntRange(exactBigInt(raw.v.$exactInt));
    }
    throw new RancageFormatError('Konstanta PUSH tidak valid');
  }
  if (raw.$t === 'float') {
    if (keys.length !== 2) throw new RancageFormatError('Konstanta PUSH tidak valid');
    if (typeof raw.v === 'number') return floatConstant(raw.v);
    if (raw.v && typeof raw.v === 'object' && typeof raw.v.$float === 'number'
        && Object.keys(raw.v).length === 1) {
      return floatConstant(raw.v.$float);
    }
    throw new RancageFormatError('Konstanta PUSH tidak valid');
  }
  if (raw.$t === 'str') {
    if (keys.length !== 2 || typeof raw.v !== 'string') throw new RancageFormatError('Konstanta PUSH tidak valid');
    return raw.v;
  }
  throw new RancageFormatError('Konstanta PUSH tidak valid');
}

function floatConstant(value) {
  if (!Number.isFinite(value)) throw new RancageFormatError('Konstanta float harus finite');
  return new RancageFloat(value);
}

function decodeValue(raw) {
  if (raw === null || typeof raw === 'boolean' || typeof raw === 'string') return raw;
  if (typeof raw === 'bigint') return checkInt(raw);
  if (typeof raw === 'number') {
    return Number.isInteger(raw) ? checkInt(BigInt(raw)) : floatConstant(raw);
  }
  if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
    if (typeof raw.$t === 'string') return decodeTyped(raw);
    if (typeof raw.$exactInt === 'string' && Object.keys(raw).length === 1) {
      if (!/^-?\d+$/.test(raw.$exactInt)) throw new RancageFormatError('Konstanta PUSH tidak valid');
      return checkInt(BigInt(raw.$exactInt));
    }
    if (typeof raw.$float === 'number' && Object.keys(raw).length === 1) {
      return floatConstant(raw.$float);
    }
  }
  throw new RancageFormatError('Konstanta PUSH tidak valid');
}

function spend(budget, units) {
  if (!budget) return;
  budget.left -= units;
  if (budget.left < 0) throw new RancageLimitError('Batas keluaran program terlampaui');
}

function formatValue(value, seen = new Set(), depth = 0, budget = null) {
  if (depth > MAX_FORMAT_DEPTH) {
    if (value instanceof RancageRecord) return `${value.name} {...}`;
    if (Array.isArray(value)) return '[...]';
    if (value instanceof Map) return '{...}';
    return '...';
  }
  if (value === true) return 'true';
  if (value === false) return 'false';
  if (value === null) return 'null';
  if (typeof value === 'string') {
    const text = depth > 0 ? `'${value}'` : value;
    spend(budget, text.length);
    return text;
  }
  if (typeof value === 'bigint') {
    const text = value.toString();
    spend(budget, text.length);
    return text;
  }
  if (value instanceof RancageFloat) {
    const text = formatFloat(value.value);
    spend(budget, text.length);
    return text;
  }
  if (typeof value === 'number') return formatFloat(value);

  if (seen.has(value)) return '<cycle>';
  seen.add(value);
  try {
    if (value instanceof RancageRecord) {
      const entries = [];
      for (const [key, item] of value.fields) {
        spend(budget, key.length + 4);
        entries.push(`'${key}': ${formatValue(item, seen, depth + 1, budget)}`);
      }
      spend(budget, value.name.length + 4);
      return `${value.name} {${entries.join(', ')}}`;
    }
    if (Array.isArray(value)) {
      const parts = [];
      for (let i = 0; i < value.length; i += 1) {
        parts.push(formatValue(value[i], seen, depth + 1, budget));
        spend(budget, 2);
      }
      return `[${parts.join(', ')}]`;
    }
    if (value instanceof Map) {
      const entries = [];
      for (const [key, item] of value) {
        spend(budget, key.length + 4);
        entries.push(`'${key}': ${formatValue(item, seen, depth + 1, budget)}`);
      }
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
  if (result === 0) result = 0; // Python normalises -0.0 % x to 0.0
  return new RancageFloat(result);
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
      const total = strLength(a) + strLength(b);
      if (total > MAX_STRING_LENGTH) throw new RancageLimitError('Batas panjang string terlampaui');
      chargeAllocation(state, total);
      return a + b;
    }
    if (typeof a === 'string' || typeof b === 'string') {
      throw new RancageExecutionError('Operator + hanya mendukung dua string atau dua angka');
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
  if (op === 'EQ') return valuesEqual(a, b);
  if (op === 'NE') return !valuesEqual(a, b);
  if (op === 'LT' || op === 'LE' || op === 'GT' || op === 'GE') {
    if (typeof a === 'string' && typeof b === 'string') {
      const cmp = compareStrings(a, b);
      if (op === 'LT') return cmp < 0;
      if (op === 'LE') return cmp <= 0;
      if (op === 'GT') return cmp > 0;
      return cmp >= 0;
    }
    const cmp = compareNumbers(requireNumber(a), requireNumber(b));
    if (cmp === null) return false;
    if (op === 'LT') return cmp < 0;
    if (op === 'LE') return cmp <= 0;
    if (op === 'GT') return cmp > 0;
    return cmp >= 0;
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

function describeType(value) {
  if (value === null) return 'null';
  if (Array.isArray(value)) return 'list';
  if (value instanceof Map) return 'map';
  if (value instanceof RancageRecord) return `record '${value.name}'`;
  if (isInt(value)) return 'int';
  if (isFloat(value)) return 'float';
  return typeof value;
}

function callIntrinsic(name, args, state, emit) {
  if (name === 'print') {
    const budget = { left: state.limits.maxOutputBytes - state.bytes };
    emit(formatValue(args[0], new Set(), 0, budget));
    return null;
  }
  if (name === 'int') {
    const value = args[0];
    if (value === null) throw new RancageExecutionError('Null reference dereference');
    if (isInt(value)) return value;
    if (isFloat(value)) {
      const truncated = Math.trunc(value.value);
      if (!Number.isFinite(truncated)) throw new RancageExecutionError('Integer overflow on int() conversion');
      const exact = BigInt(truncated);
      if (exact < MIN_INT64 || exact > MAX_INT64) throw new RancageExecutionError('Integer overflow on int() conversion');
      return exact;
    }
    if (typeof value === 'boolean') return value ? 1n : 0n;
    if (typeof value === 'string') {
      const text = value.trim();
      if (!/^[+-]?\d+$/.test(text)) {
        throw new RancageExecutionError(`Function int cannot parse '${value}' as a base-10 integer`);
      }
      const exact = exactBigInt(text);
      if (exact < MIN_INT64 || exact > MAX_INT64) throw new RancageExecutionError('Integer overflow on int() conversion');
      return exact;
    }
    throw new RancageExecutionError(`Fungsi int tidak mendukung tipe: ${describeType(value)}`);
  }
  if (name === 'str') {
    const value = args[0];
    if (typeof value === 'string') return value;
    if (value !== null && !(typeof value === 'boolean' || isInt(value) || isFloat(value))) {
      throw new RancageExecutionError(`Fungsi str tidak mendukung tipe: ${describeType(value)}`);
    }
    const text = formatValue(value);
    if (strLength(text) > MAX_STRING_LENGTH) throw new RancageLimitError('Batas panjang string terlampaui');
    chargeAllocation(state, strLength(text));
    return text;
  }
  if (name === 'keys') {
    const target = args[0];
    if (target === null) throw new RancageExecutionError('Null reference dereference');
    if (!(target instanceof Map) || target instanceof RancageRecord) {
      throw new RancageExecutionError('Argumen 1 keys harus bertipe map');
    }
    if (target.size > MAX_COLLECTION_SIZE) throw new RancageLimitError('Batas kapasitas koleksi terlampaui');
    chargeAllocation(state, target.size + 1);
    return [...target.keys()];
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
  const fn = state.meta.functions.get(name);
  if (fn === undefined) throw new RancageExecutionError(`Fungsi bytecode tidak ditemukan: ${name}`);
  const params = fn.params;
  const code = fn.code;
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
  if (error instanceof RancageFormatError) return IR_FORMAT_ERROR;
  if (error instanceof RancageUserThrow) return UNCAUGHT_THROW;
  if (error instanceof RancageExecutionError) return error.category;
  if (error instanceof RangeError && /invalid string length|string too long/i.test(error.message || '')) {
    return RESOURCE_LIMIT;
  }
  if (error instanceof WebAssembly.RuntimeError) {
    return /memory|size|limit/i.test(error.message || '') ? RESOURCE_LIMIT : RUNTIME_ERROR;
  }
  return RUNTIME_ERROR;
}

function safeLimit(value, fallback, ceiling) {
  if (typeof value === 'number' && Number.isSafeInteger(value) && value > 0) {
    if (ceiling !== undefined && value > ceiling) {
      throw new RancageLimitError(
        `Batas kedalaman pemanggilan fungsi terlampaui (maksimum ${ceiling})`,
      );
    }
    return value;
  }
  return fallback;
}

function makeLimits(options) {
  options = options || {};
  return {
    maxSteps: safeLimit(options.maxSteps, MAX_STEPS),
    maxDepth: safeLimit(options.maxDepth, MAX_DEPTH, MAX_DEPTH_CEILING),
    maxAllocatedUnits: safeLimit(options.maxAllocatedUnits, MAX_ALLOCATED_UNITS),
    maxOutputBytes: safeLimit(options.maxOutputBytes, 1_000_000),
    maxOutputLines: safeLimit(options.maxOutputLines, 100_000),
  };
}

// Python's print appends a newline; the plain-IR result mirrors it.
function joinStdout(state) {
  return state.lines.length ? `${state.lines.join('\n')}\n` : '';
}

function makeEmit(state) {  return (text) => {
    const nextBytes = state.bytes + utf8Length(text);
    if (nextBytes > state.limits.maxOutputBytes || state.lines.length + 1 > state.limits.maxOutputLines) {
      throw new RancageLimitError('Batas keluaran program terlampaui');
    }
    state.bytes = nextBytes;
    state.lines.push(text);
  };
}

function makeImports(options, state) {
  const emit = makeEmit(state);

  const hostStep = (fnIdx, _pcHint, metaLen) => {
    try {
      if (!state.meta) {
        if (!state.memory) throw new RancageExecutionError('WASM memory unavailable');
        const length = Number(metaLen);
        const parsed = JSON.parse(UTF8_DECODER.decode(new Uint8Array(state.memory.buffer, 0, length)));
        state.meta = {
          functions: new Map(Object.entries(parsed.functions || {})),
          entry: parsed.entry,
          order: Object.keys(parsed.functions || {}),
        };
      }
      const index = Number(fnIdx);
      if (state.hostResults.has(index)) return 0n;
      const name = state.meta.order[index];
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

function own(object, key) {
  return Object.prototype.hasOwnProperty.call(object, key);
}

function failFormat(message) {
  throw new RancageFormatError(message);
}

function validateConstant(raw) {
  if (raw === null || typeof raw === 'boolean' || typeof raw === 'string') return;
  if (typeof raw === 'bigint') {
    if (raw < MIN_INT64 || raw > MAX_INT64) failFormat(`Konstanta integer di luar batas 64-bit: ${raw}`);
    return;
  }
  if (typeof raw === 'number') {
    if (Number.isInteger(raw)) {
      if (!Number.isSafeInteger(raw)) failFormat(`Konstanta integer di luar batas 64-bit: ${raw}`);
      return;
    }
    if (!Number.isFinite(raw)) failFormat('Konstanta float harus finite');
    return;
  }
  if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
    if (typeof raw.$t === 'string') {
      decodeTyped(raw);
      return;
    }
    const keys = Object.keys(raw);
    if (keys.length === 1 && typeof raw.$exactInt === 'string') {
      if (!/^-?\d+$/.test(raw.$exactInt)) failFormat('Konstanta PUSH tidak valid');
      const exact = exactBigInt(raw.$exactInt);
      if (exact < MIN_INT64 || exact > MAX_INT64) failFormat(`Konstanta integer di luar batas 64-bit: ${exact}`);
      return;
    }
    if (keys.length === 1 && typeof raw.$float === 'number') {
      if (!Number.isFinite(raw.$float)) failFormat('Konstanta float harus finite');
      return;
    }
  }
  failFormat('Konstanta PUSH tidak valid');
}

function exactBigInt(text) {
  try {
    return BigInt(text);
  } catch (error) {
    failFormat('Konstanta PUSH tidak valid');
  }
}

function formatIntRange(value) {
  if (value < MIN_INT64 || value > MAX_INT64) {
    throw new RancageFormatError(`Konstanta integer di luar batas 64-bit: ${value}`);
  }
  return value;
}

function validateRecords(rawRecords) {
  const records = new Map();
  if (rawRecords === undefined || rawRecords === null) return records;
  if (typeof rawRecords !== 'object' || Array.isArray(rawRecords)) failFormat('Metadata records tidak valid');
  const names = Object.keys(rawRecords);
  if (names.length > 10_000) failFormat('Terlalu banyak tipe record');
  for (const name of names) {
    const meta = rawRecords[name];
    if (!name || !meta || typeof meta !== 'object' || Array.isArray(meta)) failFormat('Deklarasi record tidak valid');
    if (!Array.isArray(meta.fields)) failFormat(`Field record '${name}' tidak valid`);
    const seen = new Set();
    const fieldNames = [];
    for (const field of meta.fields) {
      if (!field || typeof field !== 'object' || typeof field.name !== 'string' || !field.name || !own(field, 'type')) {
        failFormat(`Field definition record '${name}' tidak valid`);
      }
      if (seen.has(field.name)) failFormat(`Nama field '${field.name}' tidak valid atau duplikat pada record '${name}'`);
      seen.add(field.name);
      fieldNames.push(field.name);
    }
    records.set(name, { names: fieldNames, set: seen });
  }
  return records;
}

function validateInstruction(instruction, codeLength, records, rawFunctions) {
  if (!Array.isArray(instruction) || instruction.length === 0) failFormat('Instruksi tidak valid');
  const op = instruction[0];
  if (typeof op !== 'string' || !OPS.has(op)) failFormat(`Instruksi tidak dikenal: ${op}`);
  if (OPS_WITHOUT_OPERANDS.has(op)) {
    if (instruction.length !== 1) failFormat(`Arity instruksi ${op} tidak valid`);
    return;
  }
  if (op === 'SETUP_TRY' || op === 'BREAK' || op === 'CONTINUE') {
    if (instruction.length !== 2 || !Number.isInteger(instruction[1])
        || instruction[1] < 0 || instruction[1] > codeLength) {
      failFormat(`Operand ${op} tidak valid`);
    }
    return;
  }
  if (op === 'PUSH') {
    if (instruction.length !== 2) failFormat('Konstanta PUSH tidak valid');
    validateConstant(instruction[1]);
    return;
  }
  if (op === 'LOAD' || op === 'STORE' || op === 'GET_FIELD' || op === 'SET_FIELD') {
    if (instruction.length !== 2 || typeof instruction[1] !== 'string' || !instruction[1]) {
      failFormat(`Operand ${op} tidak valid`);
    }
    return;
  }
  if (op === 'JUMP' || op === 'JUMP_IF_FALSE') {
    if (instruction.length !== 2 || !Number.isInteger(instruction[1])
        || instruction[1] < 0 || instruction[1] > codeLength) {
      failFormat(`Target ${op} tidak valid`);
    }
    return;
  }
  if (op === 'CALL') {
    if (instruction.length !== 3 || typeof instruction[1] !== 'string'
        || !Number.isInteger(instruction[2]) || instruction[2] < 0) {
      failFormat('Operand CALL tidak valid');
    }
    const callee = instruction[1];
    const argc = instruction[2];
    if (own(INTRINSIC_ARITY, callee)) {
      if (argc !== INTRINSIC_ARITY[callee]) failFormat(`Arity pemanggilan intrinsic '${callee}' tidak valid`);
      return;
    }
    if (!own(rawFunctions, callee)) failFormat(`Fungsi target CALL '${callee}' tidak ditemukan`);
    const target = rawFunctions[callee];
    if (!target || typeof target !== 'object' || !Array.isArray(target.params)) {
      failFormat(`Metadata parameter fungsi '${callee}' tidak valid`);
    }
    if (argc !== target.params.length) failFormat(`Arity pemanggilan fungsi '${callee}' tidak valid`);
    return;
  }
  if (op === 'MAKE_LIST' || op === 'MAKE_MAP') {
    if (instruction.length !== 2 || !Number.isInteger(instruction[1]) || instruction[1] < 0) {
      failFormat(`Operand ${op} tidak valid`);
    }
    return;
  }
  if (op === 'MAKE_RECORD') {
    if (instruction.length !== 3 || typeof instruction[1] !== 'string' || !Array.isArray(instruction[2])) {
      failFormat('Operand MAKE_RECORD tidak valid');
    }
    const declared = records.get(instruction[1]);
    if (!declared) failFormat(`Tipe record '${instruction[1]}' tidak ditemukan pada metadata records`);
    const fields = instruction[2];
    if (fields.some((field) => typeof field !== 'string')
        || fields.length !== declared.names.length
        || new Set(fields).size !== fields.length
        || !fields.every((name) => declared.set.has(name))) {
      failFormat(`Field operand MAKE_RECORD tidak cocok dengan deklarasi record '${instruction[1]}'`);
    }
  }
}

function validateIR(program) {
  if (!program || typeof program !== 'object' || Array.isArray(program)) {
    failFormat('Format atau versi RANCAGE-IR tidak didukung');
  }
  if (program.format !== 'RANCAGE-IR' || (program.version !== '0.1' && program.version !== '0.2')) {
    failFormat('Format atau versi RANCAGE-IR tidak didukung');
  }
  const rawFunctions = program.functions;
  if (!rawFunctions || typeof rawFunctions !== 'object' || Array.isArray(rawFunctions)) {
    failFormat('Tabel fungsi atau entry point tidak valid');
  }
  if (typeof program.entry !== 'string' || !own(rawFunctions, program.entry)) {
    failFormat('Tabel fungsi atau entry point tidak valid');
  }
  const names = Object.keys(rawFunctions);
  if (names.length > MAX_FUNCTIONS) failFormat('Bytecode memiliki terlalu banyak fungsi');

  const records = validateRecords(program.records);
  const functions = new Map();
  let totalInstructions = 0;
  for (const name of names) {
    const fn = rawFunctions[name];
    if (!name || !fn || typeof fn !== 'object' || Array.isArray(fn)) failFormat('Deklarasi fungsi bytecode tidak valid');
    const { params, code } = fn;
    if (!Array.isArray(params) || !params.every((param) => typeof param === 'string' && param)
        || new Set(params).size !== params.length || !Array.isArray(code)) {
      failFormat(`Metadata fungsi '${name}' tidak valid`);
    }
    if (code.length > MAX_INSTRUCTIONS_PER_FN) failFormat(`Fungsi '${name}' memiliki terlalu banyak instruksi`);
    if (own(fn, 'param_types')) {
      const types = fn.param_types;
      if (!Array.isArray(types) || types.length !== params.length
          || types.some((type) => typeof type !== 'string' || !type)) {
        failFormat(`Metadata tipe parameter fungsi '${name}' tidak valid`);
      }
    }
    if (own(fn, 'return_type') && (typeof fn.return_type !== 'string' || !fn.return_type)) {
      failFormat(`Metadata tipe kembalian fungsi '${name}' tidak valid`);
    }
    totalInstructions += code.length;
    if (totalInstructions > MAX_TOTAL_INSTRUCTIONS) failFormat('Bytecode memiliki terlalu banyak instruksi');
    for (const instruction of code) validateInstruction(instruction, code.length, records, rawFunctions);
    functions.set(name, { params, code });
  }

  return { functions, records, entry: program.entry };
}

// Exact-number parse: keeps int64 digits above 2^53 and float identity (3.0 is not 3).
// Fail closed on runtimes whose JSON.parse reviver has no source text (before ES2025).
let EXACT_PARSE_SUPPORTED;
function exactParseSupported() {
  if (EXACT_PARSE_SUPPORTED === undefined) {
    let sawSource = false;
    JSON.parse('[1.0]', (key, value, context) => {
      if (context && typeof context.source === 'string') sawSource = true;
      return value;
    });
    EXACT_PARSE_SUPPORTED = sawSource;
  }
  return EXACT_PARSE_SUPPORTED;
}

export function parseIRText(text) {
  if (!exactParseSupported()) {
    throw new RancageFormatError('Runtime ini tidak memberi sumber angka pada JSON.parse; butuh Node 22+ atau ES2025');
  }
  return JSON.parse(text, (key, value, context) => {
    if (typeof value === 'number' && context && typeof context.source === 'string') {
      const source = context.source;
      if (/^-?\d+$/.test(source)) {
        return Number.isSafeInteger(value) ? value : { $exactInt: source };
      }
      return { $float: value };
    }
    return value;
  });
}

export function runIR(program, options = {}) {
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
    steps: 0,
    allocatedUnits: 0,
    limits: null,
    meta: null,
  };
  const emit = makeEmit(state);

  try {
    state.limits = makeLimits(options);
    state.meta = validateIR(program);
    const returned = callFunction(state.meta.entry, [], 0, state, emit);
    if (returned === null || returned === undefined) {
      result.exitCode = 0;
    } else if (isInt(returned)) {
      const code = Number(returned);
      if (!Number.isSafeInteger(code)) {
        throw new RancageExecutionError('Fungsi main harus mengembalikan int atau void');
      }
      result.exitCode = code;
    } else {
      throw new RancageExecutionError('Fungsi main harus mengembalikan int atau void');
    }
    result.stdout = joinStdout(state);
    result.status = 'pass';
    result.errorCategory = OK;
    result.errorMessage = null;
    return result;
  } catch (error) {
    result.stdout = joinStdout(state);
    result.errorCategory = categorizeError(error);
    result.errorMessage = error instanceof Error ? error.message : String(error);
    return result;
  }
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
    limits: null,
  };

  try {
    state.limits = makeLimits(options);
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

