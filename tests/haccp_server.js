// Runs scripts/haccp.gs against a pretend Google Sheet, for checks_suite.py. Usage: node tests/haccp_server.js 8766
const fs = require('fs'), path = require('path'), vm = require('vm'), crypto = require('crypto'), http = require('http');
const code = fs.readFileSync(path.join(__dirname, '..', 'scripts', 'haccp.gs'), 'utf8').replace('PASTE_SECRET', 'test-secret')
  .replace('PASTE_TEST_SHEET_ID', 'TEST').replace('PASTE_TEMPLATE_SHEET_ID', 'TPL').replace('PASTE_FOLDER_ID', 'DIR');
const blank = { A1: 'FF HACCP Daily Sheet', A2: 'Date:', A7: 'Opening', A8: '16:00', A13: 'Toilets', A14: 'Coffee Bar', A15: 'Cardio Area', A16: 'Studio', A17: 'Workshop', H20: 'Whole Milk',
  H21: 'Semi-Skimmed Milk', H22: 'Oat Milk', A21: 'Location', B21: 'Emptied? Y/N', A22: 'Black unit', B24: 'Filled? Y/N', A25: 'Black unit',
  A30: 'Floors and food areas clear', A31: 'Food sealed and off the floor', A32: 'Bins lidded and emptied', A33: 'Back door, doors and windows closed',
  A38: 'Any other issues to report to a manager:', A42: 'Completed by:' };
let triggers = [], books, now = Date.now();
class Tab {
  constructor(name, v) { this.name = name; this.v = { ...v }; this.n = {}; }
  calc(k) { const v = this.v, M = t => t.split(':')[0] * 60 + +t.split(':')[1], T = x => Math.floor(x / 60) + ':' + String(x % 60).padStart(2, '0');   // the sheet's own formulas
    if (k == 'B2') { const d = new Date(v.B2 + 'T12:00Z'), w = d.getUTCDay(); v.I2 = w % 6 ? '5:30' : '7:30'; v.J2 = w >= 1 && w <= 4 ? '22:00' : '20:00'; if (v.B2 == '2026-12-25') v.I2 = v.J2 = 'Closed';
      v.B2 = d.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' }).replace(',', ''); }
    if (/^(B2|I2|J2)$/.test(k)) for (let i = 0, x = M(v.I2); i < 9; i++, x += 120) v['H' + (7 + i)] = x < M(v.J2) ? T(x) : ''; }
  getName() { return this.name; } setName(n) { this.name = n; return this; }
  copyTo(b) { const t = new Tab('Copy of ' + this.name, this.v); b.tabs.push(t); return t; }
  getRange(a) { const t = this;
    if (a.includes(':')) { const grid = o => [...Array(42)].map((_, i) => [...'ABCDEFGHIJK'].map(c => String(o[c + (i + 1)] ?? '')));
      return { getDisplayValues: () => grid(t.v), getNotes: () => grid(t.n) }; }
    return { setValue(x) { t.v[a] = typeof x == 'string' && x[0] == "'" ? x.slice(1) : x; if (typeof x == 'string' && x[0] == '=') t.v[a] = 'FORMULA RAN'; t.calc(a); return this; }, getDisplayValue: () => String(t.v[a] ?? ''), getNote: () => t.n[a] || '', setNote(x) { t.n[a] = x; return this; } }; }
}
class Book { constructor(id, name, tabs) { Object.assign(this, { id, name, tabs }); } getId() { return this.id; } getName() { return this.name; } getSheets() { return this.tabs; }
  deleteSheet(t) { this.tabs = this.tabs.filter(x => x != t); }
  getSheetByName(n) { return this.tabs.find(t => t.name == n) || null; } setActiveSheet(t) { this.a = t; } moveActiveSheet(p) { this.tabs = this.tabs.filter(t => t != this.a); this.tabs.splice(p - 1, 0, this.a); } }
const reset = () => { cache = {}; props = {}; books = { TEST: new Book('TEST', 'test', [new Tab('How to Use', {})]), TPL: new Book('TPL', 'FF HACCP - Template', [new Tab('How to Use', {}), new Tab('TEMPLATE', blank)]) }; };
let cache = {}, props = {}; reset();
const file = b => ({ getName: () => b.name, getId: () => b.id, getEditors: () => ['r'], makeCopy(n) { const c = new Book('N' + Object.keys(books).length, n, b.tabs.map(t => new Tab(t.name, t.v))); c.editors = []; books[c.id] = c; return { ...file(c), addEditor: u => c.editors.push(u) }; } });
class Clock extends Date { constructor(...a) { a.length ? super(...a) : super(now); } }
const g = { Date: Clock, console: { error: e => console.log('script error', e), log() {} }, ContentService: { MimeType: {}, createTextOutput: s => ({ s, setMimeType() { return this; } }) },
  Utilities: { Charset: {}, computeHmacSha256Signature: (t, k) => [...crypto.createHmac('sha256', k).update(t).digest()].map(b => b > 127 ? b - 256 : b),
    formatDate(d, z, f) { const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: z, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(d).map(x => [x.type, x.value]));
      return f.replace('EEEE', new Intl.DateTimeFormat('en-GB', { timeZone: z, weekday: 'long' }).format(d)).replace('MMMM', new Intl.DateTimeFormat('en-GB', { timeZone: z, month: 'long' }).format(d)).replace('yyyy', p.year).replace('MMM', 'JanFebMarAprMayJunJulAugSepOctNovDec'.substr((p.month - 1) * 3, 3)).replace('MM', p.month).replace('dd', p.day).replace(/\bd\b/, +p.day).replace('HH', p.hour).replace('mm', p.minute); } },
  LockService: { getScriptLock: () => ({ waitLock() {}, tryLock: () => true, releaseLock() {} }) }, CacheService: { getScriptCache: () => ({ get: k => cache[k] || null, put: (k, v) => { cache[k] = v; } }) },
  PropertiesService: { getScriptProperties: () => ({ getProperty: k => props[k] || null, setProperty: (k, v) => { props[k] = v; } }) },
  ScriptApp: { getProjectTriggers: () => triggers, deleteTrigger: t => { triggers = triggers.filter(x => x != t); }, newTrigger: f => ({ timeBased() { return this; }, everyMinutes(n) { this.n = n; return this; }, create() { triggers.push({ f, n: this.n }); } }) },
  SpreadsheetApp: { openById: id => { if (!books[id]) throw new Error('no book ' + id); return books[id]; }, flush() {} }, MimeType: {},
  DriveApp: { getFolderById: () => ({ getName: () => 'HACCP', getFilesByType: () => { const l = Object.values(books).map(file); return { hasNext: () => l.length > 0, next: () => l.shift() }; } }), getFileById: id => file(books[id]) } };
vm.createContext(g); vm.runInContext(code, g);
http.createServer((q, r) => { let b = ''; q.on('data', c => b += c).on('end', () => {
  r.setHeader('Access-Control-Allow-Origin', '*');
  if (q.url == '/dump') return r.end(JSON.stringify(books));
  if (q.url == '/reset') { reset(); return r.end(); }
  if (q.url == '/now') { now = +b; return r.end(); }
  if (q.url == '/timer') { g.tomorrow(); return r.end(); }
  if (q.url == '/setup') { g.setup(); g.setup(); return r.end(JSON.stringify(triggers)); }
  if (q.url == '/month') { books[b] = new Book(b, b, [new Tab('How to Use', {}), new Tab('TEMPLATE', blank)]); return r.end(); }
  if (q.url == '/set') { const { book, tab, cells } = JSON.parse(b), B = books[book]; let t = B.getSheetByName(tab); if (!t) B.tabs.push(t = new Tab(tab, blank)); Object.assign(t.v, cells); return r.end(); }
  r.end(g.doPost({ postData: { contents: b } }).s); }); }).listen(+process.argv[2] || 8766);
