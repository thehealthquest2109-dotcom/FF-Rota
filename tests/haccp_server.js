// Runs scripts/haccp.gs against a pretend Google Sheet, for checks_suite.py. Usage: node tests/haccp_server.js 8766
const fs = require('fs'), path = require('path'), vm = require('vm'), crypto = require('crypto'), http = require('http');
const pair = crypto.generateKeyPairSync('ec', { namedCurve: 'P-256' }), jwk = pair.publicKey.export({ format: 'jwk' });
const pub = Buffer.concat([Buffer.from([4]), Buffer.from(jwk.x, 'base64url'), Buffer.from(jwk.y, 'base64url')]).toString('base64url');
const code = fs.readFileSync(path.join(__dirname, '..', 'scripts', 'haccp.gs'), 'utf8').replace('PASTE_SECRET', 'test-secret')
  .replace('PASTE_TEST_SHEET_ID', 'TEST').replace('PASTE_TEMPLATE_SHEET_ID', 'TPL').replace('PASTE_FOLDER_ID', 'DIR')
  .replace('PASTE_PUSH_KEY', () => pair.privateKey.export({ format: 'jwk' }).d).replace('PASTE_PUSH_PUBLIC', () => pub)
  .replace('PASTE_STOCK_SHEET_ID', 'STOCK').replace('PASTE_STOCK_TEST_ID', 'STOCKTEST');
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
// the stock workbook: rows of real values, with the sheet's own formulas worked out on reading
class Grid { constructor(name, rows) { this.name = name; this.rows = rows; this.notes = {}; }
  getLastRow() { return this.rows.length; } getName() { return this.name; }
  value(r, c) { const x = this.rows[r - 1] || [], n = v => typeof v == 'number' ? v : 0; if (this.name != 'Stock' || r == 1 || !x[0]) return x[c - 1] ?? '';
    const t = n(x[5]) + n(x[6]), low = t < x[8]; return c == 8 ? t : c == 10 ? (low ? 'ORDER' : 'OK') : c == 11 ? (low ? Math.max(1, Math.ceil((x[8] - t) / (x[4] || 1))) : '') : c == 12 ? (low ? (x[4] ? 'pack of ' + x[4] : x[3]) : '') : x[c - 1] ?? ''; }
  getRange(r, c, h = 1, w = 1) { const t = this, cells = f => [...Array(h)].map((_, i) => [...Array(w)].map((_, j) => f(r + i, c + j)));
    const put = (i, j, v) => { while (t.rows.length < i) t.rows.push([]); if (t.name == 'Stock' && [8, 10, 11, 12].includes(j)) throw new Error('wrote over a formula'); t.rows[i - 1][j - 1] = v; };
    return { getValues: () => cells((i, j) => t.value(i, j)), getNotes: () => cells((i, j) => t.notes[i + ',' + j] || ''),
      setValue(v) { put(r, c, v); return this; }, setValues(v) { if (v.length != h || v.some(x => x.length != w)) throw new Error('wrong size'); v.forEach((x, i) => x.forEach((y, j) => put(r + i, c + j, y))); return this; },
      setNotes(v) { v.forEach((x, i) => x.forEach((y, j) => { t.notes[(r + i) + ',' + (c + j)] = y; })); return this; } }; } }
const stockBook = id => new Book(id, id, [new Grid('Stock', [['Product', 'Supplier', 'Category', 'Unit', 'Pack size', 'Front count', 'Storage count', 'Total', 'Minimum', 'Status', 'Order qty', 'Order unit', 'Minimum source', 'Last counted'],
  ['7up', 'Costco', 'Drinks', 'Can', 24, 12, 11, '', 35], ['Pepsi Max', 'Costco', 'Drinks', 'Can', 24, 10, 5, '', 48], ['Coca Cola Zero', 'Costco', 'Drinks', 'Can', 30, 33, 30, '', 60], ['Diet Coke', 'Costco', 'Drinks', 'Can', 30, 12, 24, '', 60],
  ['Lucozade Orange', 'Costco', 'Drinks', 'Bottle', 12, 48, 0, '', 40], ['Lucozade Raspberry', 'Tesco', 'Drinks', 'Bottle', 12, 3, 0, '', 40], ['Trip Wild Strawberry', 'Costco', 'Drinks', 'Can', 12, 5, 8, '', 18], ['Whole Milk', 'Sainsburys', 'Milk', 'Bottle', '', 3, '', '', 2],
  ['Monin Sugar Free Vanilla Syrup', 'Amazon', 'Syrups', 'Bottle', '', 0.5, '', '', 1], ['Pip & Nut Peanut Butter 1kg', 'Costco', 'Shakes and spreads', 'Tub', '', 0.8, '', '', 1], ['Workshop Coffee Beans', '', 'Coffee', 'Bag', '', 2, '', '', 3], [], []]),
  new Grid('Order list', [['Supplier']]), new Grid('Restock log', [['Date bought', 'Product', 'Quantity (single units)', 'Supplier', 'Note']]), new Grid('Weekly counts', [['Week ending', 'Product', 'Total counted', 'Note']])]);
const reset = () => { cache = {}; props = {}; books = { TEST: new Book('TEST', 'test', [new Tab('How to Use', {})]), TPL: new Book('TPL', 'FF HACCP - Template', [new Tab('How to Use', {}), new Tab('TEMPLATE', blank)]), STOCK: stockBook('STOCK'), STOCKTEST: stockBook('STOCKTEST') }; };
let cache = {}, props = {}, sent = [], foh = [], opened = 0, answer = 201, siteDown = false; reset();
const signed = b => [...b].map(x => x > 127 ? x - 256 : x), raw = v => typeof v == 'string' ? Buffer.from(v) : Buffer.from(v.map(x => x & 255));
// the message services: take a reminder only if it is signed properly for that service, as the real ones do
const post = (url, o) => {
  const m = /^vapid t=([^.]+)\.([^.]+)\.([^,]+), k=(.+)$/.exec(o.headers.Authorization), claim = JSON.parse(Buffer.from(m[2], 'base64url'));
  const good = m[4] == pub && crypto.verify('sha256', Buffer.from(m[1] + '.' + m[2]), { key: pair.publicKey, dsaEncoding: 'ieee-p1363' }, Buffer.from(m[3], 'base64url'))
    && claim.aud == new URL(url).origin && claim.exp > now / 1000 && claim.exp <= now / 1000 + 86400 && /^https:/.test(claim.sub) && +o.headers.TTL > 0;
  const c = good ? answer : 403; if (c < 300) sent.push({ url, ...JSON.parse(g.doPost({ postData: { contents: JSON.stringify({ op: 'due', ep: url }) } }).s) });
  return { getResponseCode: () => c, getContentText: () => '' }; };
const file = b => ({ getName: () => b.name, getId: () => b.id, getEditors: () => ['r'], makeCopy(n) { const c = new Book('N' + Object.keys(books).length, n, b.tabs.map(t => new Tab(t.name, t.v))); c.editors = []; books[c.id] = c; return { ...file(c), addEditor: u => c.editors.push(u) }; } });
class Clock extends Date { constructor(...a) { a.length ? super(...a) : super(now); } static now() { return now; } }
const g = { Date: Clock, console: { error: e => console.log('script error', e), log() {} }, ContentService: { MimeType: {}, createTextOutput: s => ({ s, setMimeType() { return this; } }) },
  UrlFetchApp: { fetch(url, o) { if (o && o.method == 'post') return post(url, o); if (siteDown) throw new Error('site down');
    return { getContentText: () => fs.readFileSync(path.join(__dirname, '..', url.split('/FF-Rota/')[1]), 'utf8') }; } },
  Utilities: { Charset: {}, DigestAlgorithm: {}, computeHmacSha256Signature: (t, k) => signed(crypto.createHmac('sha256', k).update(t).digest()),
    computeDigest: (a, t) => signed(crypto.createHash('sha256').update(t).digest()), newBlob: t => ({ getBytes: () => signed(Buffer.from(t)) }),
    base64EncodeWebSafe: b => { const t = raw(b).toString('base64url'); return t + '='.repeat((4 - t.length % 4) % 4); }, base64DecodeWebSafe: t => signed(Buffer.from(t, 'base64url')),
    parseDate: d => new Date(d + 'T00:00:00Z'),
    formatDate(d, z, f) { const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: z, year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(d).map(x => [x.type, x.value]));
      return f.replace('EEEE', new Intl.DateTimeFormat('en-GB', { timeZone: z, weekday: 'long' }).format(d)).replace('MMMM', new Intl.DateTimeFormat('en-GB', { timeZone: z, month: 'long' }).format(d)).replace('yyyy', p.year).replace('MMM', 'JanFebMarAprMayJunJulAugSepOctNovDec'.substr((p.month - 1) * 3, 3)).replace('MM', p.month).replace('dd', p.day).replace(/\bd\b/, +p.day).replace('HH', p.hour).replace('mm', p.minute); } },
  // midnight UTC is midnight in London in winter, which is when these tests are set
  LockService: { getScriptLock: () => ({ waitLock() {}, tryLock: () => true, releaseLock() {} }) }, CacheService: { getScriptCache: () => ({ get: k => cache[k] && cache[k][1] > now ? cache[k][0] : null, put: (k, v, sec) => { cache[k] = [v, now + sec * 1000]; } }) },
  PropertiesService: { getScriptProperties: () => ({ getProperty: k => props[k] || null, setProperty: (k, v) => { props[k] = v; }, deleteProperty: k => { delete props[k]; }, getProperties: () => ({ ...props }) }) },
  ScriptApp: { getProjectTriggers: () => triggers, deleteTrigger: t => { triggers = triggers.filter(x => x != t); }, newTrigger: f => ({ timeBased() { return this; }, everyMinutes(n) { this.n = n; return this; }, create() { triggers.push({ f, n: this.n }); } }) },
  SpreadsheetApp: { openById: id => { opened++; if (id.length > 40) return { getSheets: () => foh.map(t => ({ getName: () => t.name, getDataRange: () => ({ getDisplayValues: () => t.rows }) })) }; if (!books[id]) throw new Error('no book ' + id); return books[id]; }, flush() {} }, MimeType: {},
  DriveApp: { getFolderById: () => ({ getName: () => 'HACCP', getFilesByType: () => { const l = Object.values(books).map(file); return { hasNext: () => l.length > 0, next: () => l.shift() }; } }), getFileById: id => file(books[id]) } };
vm.createContext(g); vm.runInContext(code, g);
http.createServer((q, r) => { let b = ''; q.on('data', c => b += c).on('end', () => {
  r.setHeader('Access-Control-Allow-Origin', '*');
  if (q.url == '/dump') return r.end(JSON.stringify(books));
  if (q.url == '/reset') { reset(); return r.end(); }
  if (q.url == '/now') { now = +b; return r.end(); }
  if (q.url == '/timer') { g.tomorrow(); return r.end(); }
  if (q.url == '/foh') { foh = JSON.parse(b); return r.end(); }
  if (q.url == '/answer') { answer = +b; return r.end(); }
  if (q.url == '/sitedown') { siteDown = b == '1'; if (siteDown) cache = {}; return r.end(); }
  if (q.url == '/props') return r.end(JSON.stringify(props));
  if (q.url == '/remind') { sent = []; opened = 0; g.remind(); return r.end(JSON.stringify({ sent, opened })); }
  if (q.url == '/tasks') return r.end(JSON.stringify(g.tasks(b, g.site().hol).map(t => ({ id: t.id, n: t.n, at: t.at, when: t.when }))));
  if (q.url == '/desk') return r.end(JSON.stringify(g.onDesk(b, g.site())));
  if (q.url == '/setup') { g.setup(); g.setup(); return r.end(JSON.stringify(triggers)); }
  if (q.url == '/month') { books[b] = new Book(b, b, [new Tab('How to Use', {}), new Tab('TEMPLATE', blank)]); return r.end(); }
  if (q.url == '/move') { books.STOCKTEST.tabs[0].rows[0][5] = 'Fridge'; return r.end(); }
  if (q.url == '/set') { const { book, tab, cells } = JSON.parse(b), B = books[book]; let t = B.getSheetByName(tab); if (!t) B.tabs.push(t = new Tab(tab, blank)); Object.assign(t.v, cells); return r.end(); }
  r.end(g.doPost({ postData: { contents: b } }).s); }); }).listen(+process.argv[2] || 8766);
