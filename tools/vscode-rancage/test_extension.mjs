import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const pkgPath = join(__dirname, 'package.json');
const cfgPath = join(__dirname, 'language-configuration.json');
const grammarPath = join(__dirname, 'syntaxes/rancage.tmLanguage.json');
const irGrammarPath = join(__dirname, 'syntaxes/rancage-ir.tmLanguage.json');
const snippetsPath = join(__dirname, 'snippets/rancage.code-snippets');
const iconDarkPath = join(__dirname, 'icons/rancage-file-dark.svg');
const iconLightPath = join(__dirname, 'icons/rancage-file-light.svg');
const iconPngPath = join(__dirname, 'icons/rancage-extension.png');

const PNG_MAGIC = Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);

// Keyword sets mirrored from src/rancage/lexer.py. Kept literal so the test
// fails if the grammar stops covering a keyword the compiler recognizes.
const EN_CONTROL = ['if', 'else', 'while', 'for', 'return', 'break', 'continue', 'try', 'catch', 'throw', 'import'];
const EN_STORAGE = ['fn', 'let', 'const', 'record', 'module'];
const EN_LITERALS = ['true', 'false', 'null'];
const SU_CONTROL = ['lamun', 'lain', 'salila', 'pikeun', 'balik', 'eureun', 'tuluy', 'coba', 'tewak', 'balang', 'impor'];
const SU_STORAGE = ['pungsi', 'pasang', 'tetep', 'wangun', 'modul'];
const SU_LITERALS = ['bener', 'salah', 'kosong'];
const TYPES = ['int', 'float', 'bool', 'string', 'void', 'list', 'map'];
const INTRINSICS = ['print', 'citak', 'len', 'push', 'pop', 'ord', 'chr', 'slice', 'map_has', 'map_remove'];

async function readJson(path) {
  return JSON.parse(await readFile(path, 'utf8'));
}

function collectRegexes(node, out = []) {
  if (Array.isArray(node)) {
    for (const item of node) collectRegexes(item, out);
  } else if (node && typeof node === 'object') {
    for (const [key, value] of Object.entries(node)) {
      if ((key === 'match' || key === 'begin' || key === 'end') && typeof value === 'string') {
        out.push(value);
      } else {
        collectRegexes(value, out);
      }
    }
  }
  return out;
}

// Every `match` pattern in the repository, paired with its scope name.
function collectMatchPatterns(grammar) {
  const found = [];
  const walk = (node) => {
    if (Array.isArray(node)) return node.forEach(walk);
    if (node && typeof node === 'object') {
      if (typeof node.match === 'string') found.push({ name: node.name ?? '', match: node.match });
      Object.values(node).forEach(walk);
    }
  };
  walk(grammar);
  return found;
}

test('package.json declares publisher, icon, and source/IR language and grammar contributions', async () => {
  const pkg = await readJson(pkgPath);
  assert.strictEqual(pkg.name, 'rancage-lang');
  assert.strictEqual(pkg.version, '0.2.1');
  assert.strictEqual(pkg.publisher, 'rancage');
  assert.strictEqual(pkg.icon, 'icons/rancage-extension.png');
  assert.ok(pkg.engines && pkg.engines.vscode === '^1.85.0');

  const lang = pkg.contributes.languages.find((l) => l.id === 'rancage');
  assert.ok(lang, 'missing rancage language entry');
  assert.deepEqual(lang.aliases, ['RANCAGE', 'rancage']);
  assert.deepEqual(lang.extensions, ['.rcg', '.cage']);
  assert.strictEqual(lang.configuration, './language-configuration.json');
  assert.deepEqual(lang.icon, {
    light: './icons/rancage-file-light.svg',
    dark: './icons/rancage-file-dark.svg',
  });

  const irLang = pkg.contributes.languages.find((l) => l.id === 'rancage-ir');
  assert.ok(irLang, 'missing rancage-ir language entry');
  assert.deepEqual(irLang.aliases, ['RANCAGE IR', 'rancage-ir']);
  assert.deepEqual(irLang.extensions, ['.rcb']);
  assert.deepEqual(irLang.icon, {
    light: './icons/rancage-file-light.svg',
    dark: './icons/rancage-file-dark.svg',
  });

  assert.deepEqual(pkg.contributes.grammars, [
    { language: 'rancage', scopeName: 'source.rancage', path: './syntaxes/rancage.tmLanguage.json' },
    { language: 'rancage-ir', scopeName: 'source.rancage.ir', path: './syntaxes/rancage-ir.tmLanguage.json' },
  ]);
});

test('language-configuration.json wires comments, brackets, and indentation', async () => {
  const cfg = await readJson(cfgPath);
  assert.strictEqual(cfg.comments.lineComment, '//');
  assert.deepEqual(cfg.comments.blockComment, ['/*', '*/']);
  assert.ok(Array.isArray(cfg.brackets) && cfg.brackets.length > 0);
  assert.ok(Array.isArray(cfg.autoClosingPairs));
  assert.ok(Array.isArray(cfg.surroundingPairs));
});

// The file icons are the real RANCAGE brand vectors (RANCAGE-master.svg),
// which carry an XML declaration and the four-color brand palette.
const BRAND_COLORS = ['#DAA72A', '#088A5E', '#046844', '#40B87B'];
const isSvg = (s) => s.includes('<svg') && s.includes('</svg>');

test('icons referenced by package.json exist and are well formed', async () => {
  const pkg = await readJson(pkgPath);
  const lang = pkg.contributes.languages.find((l) => l.id === 'rancage');

  const dark = await readFile(iconDarkPath, 'utf8');
  assert.ok(isSvg(dark), 'dark file icon must be SVG');
  for (const c of BRAND_COLORS) assert.ok(dark.includes(c), `dark icon missing brand color ${c}`);

  const light = await readFile(iconLightPath, 'utf8');
  assert.ok(isSvg(light), 'light file icon must be SVG');
  for (const c of BRAND_COLORS) assert.ok(light.includes(c), `light icon missing brand color ${c}`);

  // package.json paths must resolve to the files above.
  const resolveFromPkg = (p) => join(__dirname, p.replace(/^\.\//, ''));
  await readFile(resolveFromPkg(pkg.icon));
  await readFile(resolveFromPkg(lang.icon.dark));
  await readFile(resolveFromPkg(lang.icon.light));

  const irLang = pkg.contributes.languages.find((l) => l.id === 'rancage-ir');
  assert.ok(irLang, 'missing rancage-ir language entry');
  await readFile(resolveFromPkg(irLang.icon.dark));
  await readFile(resolveFromPkg(irLang.icon.light));

  // Extension badge: valid PNG signature with a 128x128 IHDR.
  const png = await readFile(iconPngPath);
  assert.ok(png.subarray(0, 8).equals(PNG_MAGIC), 'extension icon must be a PNG');
  assert.strictEqual(png.readUInt32BE(16), 128, 'extension icon width must be 128');
  assert.strictEqual(png.readUInt32BE(20), 128, 'extension icon height must be 128');
});

test('grammar compiles every regex and avoids a generic catch-all identifier pattern', async () => {
  const grammar = await readJson(grammarPath);
  assert.strictEqual(grammar.scopeName, 'source.rancage');

  const regexes = collectRegexes(grammar);
  assert.ok(regexes.length >= 10, 'expected a populated grammar');
  for (const rx of regexes) {
    assert.doesNotThrow(() => new RegExp(rx), `regex failed to compile: ${rx}`);
  }

  // A catch-all identifier pattern (bare \b[A-Za-z_]\w*\b with no lookahead)
  // swallows keywords before they can be scoped. It must be gone.
  const catchAll = collectMatchPatterns(grammar).filter(
    (p) => /^\\b\[A-Za-z_\]\[A-Za-z0-9_\]\*\\b$/.test(p.match) || /^\\b\[a-zA-Z_\]\[a-zA-Z0-9_\]\*\\b$/.test(p.match),
  );
  assert.deepEqual(catchAll, [], 'grammar must not contain a generic catch-all identifier pattern');
});

test('grammar covers every EN + SU keyword, type, and intrinsic', async () => {
  const grammar = await readJson(grammarPath);
  const patterns = collectMatchPatterns(grammar);

  const covered = (word) => patterns.some((p) => new RegExp(`^(?:${p.match})$`).test(word));
  for (const group of [
    EN_CONTROL, EN_STORAGE, EN_LITERALS,
    SU_CONTROL, SU_STORAGE, SU_LITERALS,
    TYPES, INTRINSICS,
  ]) {
    for (const word of group) {
      assert.ok(covered(word), `keyword not covered by grammar: ${word}`);
    }
  }

  // Keywords must be scoped as keywords/constants, not as function calls.
  const scopeOf = (word) => patterns.find((p) => new RegExp(`^(?:${p.match})$`).test(word))?.name ?? '';
  for (const word of EN_CONTROL) assert.ok(scopeOf(word).startsWith('keyword.'), `${word} must be a keyword`);
  for (const word of SU_CONTROL) assert.ok(scopeOf(word).startsWith('keyword.'), `${word} must be a keyword`);
  for (const word of EN_STORAGE) assert.ok(scopeOf(word).startsWith('storage.'), `${word} must be storage.*`);
  for (const word of SU_STORAGE) assert.ok(scopeOf(word).startsWith('storage.'), `${word} must be storage.*`);
  for (const word of [...EN_LITERALS, ...SU_LITERALS]) {
    assert.ok(scopeOf(word).startsWith('constant.language.'), `${word} must be a constant.language.*`);
  }
  for (const word of TYPES) assert.ok(scopeOf(word).startsWith('support.type.'), `${word} must be support.type.*`);
  for (const word of INTRINSICS) {
    assert.ok(scopeOf(word).startsWith('support.function.builtin.'), `${word} must be a builtin function`);
  }
});

test('IR grammar is valid JSON and highlights RANCAGE-IR keys and JSON primitives', async () => {
  const grammar = await readJson(irGrammarPath);
  assert.strictEqual(grammar.scopeName, 'source.rancage.ir');

  const regexes = collectRegexes(grammar);
  assert.ok(regexes.length >= 4, 'expected a populated IR grammar');
  for (const rx of regexes) {
    assert.doesNotThrow(() => new RegExp(rx), `regex failed to compile: ${rx}`);
  }

  const patterns = collectMatchPatterns(grammar);
  const covered = (text) => patterns.some((p) => new RegExp(`^(?:${p.match})$`).test(text));
  for (const key of ['op', 'functions', 'instructions', 'module', 'version']) {
    // key patterns name each key inside the quoted alternation
    assert.ok(
      patterns.some((p) => p.match.includes(key)),
      `IR key not covered by grammar: ${key}`,
    );
  }
  for (const primitive of ['true', 'false', 'null']) {
    assert.ok(covered(primitive), `IR primitive not covered: ${primitive}`);
  }
  const names = [];
  (function walkNames(node) {
    if (Array.isArray(node)) return node.forEach(walkNames);
    if (node && typeof node === 'object') {
      if (typeof node.name === 'string') names.push(node.name);
      Object.values(node).forEach(walkNames);
    }
  })(grammar);
  assert.ok(names.some((n) => n.includes('numeric')), 'IR grammar must highlight numbers');
  assert.ok(names.some((n) => n.includes('string')), 'IR grammar must highlight strings');
});

test('snippets parse and cover EN + SU presets', async () => {
  const snips = await readJson(snippetsPath);
  for (const key of ['module', 'fn', 'main', 'let', 'if', 'try', 'record', 'print', 'sunda_module', 'sunda_fn', 'sunda_print']) {
    assert.ok(snips[key], `missing snippet: ${key}`);
    assert.ok(Array.isArray(snips[key].body), `snippet body invalid: ${key}`);
  }
});