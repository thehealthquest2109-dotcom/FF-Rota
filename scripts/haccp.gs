/**
 * Saves the staff app's HACCP checks into the FF HACCP Google Sheets.
 * It lives in Peter's own Google account (script.google.com), deployed as a web app that runs as Peter.
 * The values below are filled in on the private copy only. Never put them in this public project.
 *
 * Each person's app holds its own pass, made from SECRET. It fixes the name written in the sheet and whether
 * the check goes to the test copy or the real sheet, so moving from test to live needs no change here.
 * It also starts the next day's tab in the real sheet once someone has filled anything in today (tomorrow(), on a timer).
 * On the same timer it reminds whoever the FOH rota has on the desk when a check is due and not done yet (remind()).
 * It also reads and updates the coffee bar stock sheet, for the few people whose app carries a stock pass (stock()).
 * Every check is written to that day's tab. If there is no tab yet, a clean one is made from the template.
 */
const SECRET = 'PASTE_SECRET';
const TEST_SHEET = 'PASTE_TEST_SHEET_ID';
const TEMPLATE_SHEET = 'PASTE_TEMPLATE_SHEET_ID';
const FOLDER = 'PASTE_FOLDER_ID';
const PUSH_KEY = 'PASTE_PUSH_KEY';         // private half of the key that signs reminders
const PUSH_PUBLIC = 'PASTE_PUSH_PUBLIC';   // public half, handed to each phone
const STOCK_SHEET = 'PASTE_STOCK_SHEET_ID';
const STOCK_TEST = 'PASTE_STOCK_TEST_ID';

const SITE = 'https://thehealthquest2109-dotcom.github.io/FF-Rota/';
const COUNT = ['peter', 'tom'];   // who is told about the full stock count on Thursdays (they have the stock page)
const AGAIN = 20;   // minutes until the one follow-up

const ZONE = 'Europe/London';
const AREA = 'A1:K42';
// if these are not where we expect, the sheet has been rearranged and nothing is written
const LABELS = { A2: 'Date:', A7: 'Opening', A13: 'Toilets', A17: 'Workshop', H20: 'Whole Milk',
  H22: 'Oat Milk', A21: 'Location', B21: 'Emptied? Y/N', B24: 'Filled? Y/N', A30: 'Floors and food areas clear',
  A33: 'Back door, doors and windows closed', A38: 'Any other issues to report to a manager:', A42: 'Completed by:' };
const NUMBER = /^([BC][78]|I2[0-2])$/;
const YESNO = /^(D[78]|I([789]|1[0-5])|I26|B(1[3-7]|22|25)|J2[0-2]|[DE]3[0-4])$/;
const HEAT = /^I30$/, HEATED = ['Turned on', 'Not needed'];   // the Reformer Studio heating, October to March
const TEXT = /^(E[78]|J([789]|1[0-5]))$/;
const NAME = /^(F([78]|1[3-7]|22|25|3[0-4])|K([789]|1[0-5]|2[0-2])|J26|J30|B42)$/;
const ADD = /^(A36|A39)$/;   // notes: added underneath what is there, never replacing it

function doGet() {
  return ContentService.createTextOutput('The FF checks link is working. You can close this page.');
}

function doPost(e) {
  let out;
  try { const q = JSON.parse(e.postData.contents); out = q.op === 'due' ? due(q) : /^stock/.test(q.op) ? stock(q) : Object.assign(handle(q), { push: PUSH_PUBLIC, fr: 2 }); }
  catch (err) { out = { ok: false, error: err.plain ? err.message : 'The sheet could not be reached. Try again in a minute.', stop: !!err.plain };
    if (!err.plain) console.error(err); }
  return ContentService.createTextOutput(JSON.stringify(out)).setMimeType(ContentService.MimeType.JSON);
}

function plain(msg) { const e = new Error(msg); e.plain = true; return e; }

function passFor(id, name, mode) {
  return Utilities.computeHmacSha256Signature([id, name, mode].join('|'), SECRET, Utilities.Charset.UTF_8)
    .map(b => ('0' + (b & 255).toString(16)).slice(-2)).join('');
}

function handle(q) {
  if (!/^(test|live)$/.test(q.mode) || !q.id || !q.name || q.pass !== passFor(q.id, q.name, q.mode))
    throw plain('This phone is not allowed to save checks. Ask Peter.');
  if (q.op === 'sub') return subscribe(q);
  if (q.op === 'unsub') { PropertiesService.getScriptProperties().deleteProperty(subKey(q.id, q.ep)); return { ok: true }; }
  const now = new Date(), f = (d, p) => Utilities.formatDate(d, ZONE, p);
  const days = [now, new Date(now - 864e5), new Date(now - 2 * 864e5)].map(d => f(d, 'yyyy-MM-dd'));
  if (days.indexOf(q.day) < 0) throw plain('That day can no longer be changed from the app.');
  if (q.op === 'get') {
    const tab = findTab(book(q.mode, q.day, false), q.day);
    return Object.assign({ ok: true }, read(tab));
  }
  if (q.op !== 'save') throw plain('Update the app and try again.');
  check(q.cells);
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const seenBefore = CacheService.getScriptCache(), uid = 'u' + String(q.uid).slice(0, 60);
    const ss = book(q.mode, q.day, true);
    let tab = findTab(ss, q.day);
    if (seenBefore.get(uid)) return Object.assign({ ok: true }, read(tab));   // the phone is resending one we have
    if (!tab) tab = newTab(ss, q.day);
    setDay(tab, q.day, q.hours, Object.keys(q.cells));
    const have = read(tab), keys = Object.keys(q.cells);
    if (keys.some(k => !ADD.test(k) && (have.cells[k] || '') !== String((q.seen || {})[k] || '')))
      return Object.assign({ ok: true, clash: true }, have);
    const at = new Date(q.at), sane = Math.abs(now - at) < 3 * 864e5 && at - now < 6e5;
    const when = sane ? f(at, 'd MMM HH:mm') : f(now, 'd MMM HH:mm');
    const late = sane && now - at > 3e5 ? ' (sent ' + f(now, 'HH:mm') + ')' : '';
    keys.forEach(k => {
      const cell = tab.getRange(k);
      if (NAME.test(k)) { cell.setValue(q.name).setNote((cell.getNote() + '\n' + q.name + ', ' + when + ', staff app' + late).trim()); return; }
      let v = q.cells[k];
      if (ADD.test(k)) v = ((have.cells[k] ? have.cells[k] + '\n' : '') + q.name + ' ' + when.slice(-5) + ': ' + v);
      cell.setValue(typeof v === 'string' && /^[=+\-@']/.test(v) ? "'" + v : v);
    });
    SpreadsheetApp.flush();
    seenBefore.put(uid, '1', 21600);
    return Object.assign({ ok: true }, read(tab));
  } finally { lock.releaseLock(); }
}

function check(cells) {
  const keys = Object.keys(cells || {});
  if (!keys.length || keys.length > 40) throw plain('Nothing to save.');
  keys.forEach(k => {
    const v = cells[k];
    const good = NUMBER.test(k) ? typeof v === 'number' && isFinite(v) && v > -40 && v < 1000
      : YESNO.test(k) ? v === 'Y' || v === 'N'
      : HEAT.test(k) ? HEATED.indexOf(v) >= 0
      : TEXT.test(k) ? typeof v === 'string' && v.length <= 300
      : ADD.test(k) ? typeof v === 'string' && v.length > 0 && v.length <= 600
      : NAME.test(k);
    if (!good) throw plain('That could not be saved. Check what you typed.');
  });
}

/** What is on the day's tab now: filled cells, and the time each person recorded theirs in the app. */
function read(tab) {
  const cells = {}, times = {};
  if (!tab) return { cells, times };
  const r = tab.getRange(AREA), vals = r.getDisplayValues(), notes = r.getNotes();
  const at = k => vals[+k.slice(1) - 1]['ABCDEFGHIJK'.indexOf(k[0])].trim();
  Object.keys(LABELS).forEach(k => { if (at(k).replace(/^0(\d:)/, '$1') !== LABELS[k]) throw plain('The HACCP sheet has been rearranged, so the app cannot fill it in. Tell Peter.'); });
  vals.forEach((row, i) => row.forEach((v, j) => {
    const k = 'ABCDEFGHIJK'[j] + (i + 1);
    if (v.trim() && [NUMBER, YESNO, HEAT, TEXT, NAME, ADD].some(x => x.test(k))) cells[k] = v.trim();
    const n = /(\d\d:\d\d), staff app[^\n]*$/.exec(notes[i][j]);
    if (n && NAME.test(k)) times[k] = n[1];
  }));
  return { cells, times };
}

function findTab(ss, day) {
  if (!ss) return null;
  const [, mm, dd] = day.split('-'), mon = 'janfebmaraprmayjunjulaugsepoctnovdec'.substr((mm - 1) * 3, 3);
  const re = new RegExp('^0?' + +dd + '\\s*[/. -]\\s*(0?' + +mm + '|' + mon + '[a-z]*)$', 'i');
  return ss.getSheets().find(s => re.test(s.getName().trim())) || null;
}

function setDate(tab, day) {
  const want = Utilities.formatDate(noon(day), ZONE, 'EEEE d MMMM yyyy');
  if (tab.getRange('B2').getDisplayValue().trim() !== want) { tab.getRange('B2').setValue(day); SpreadsheetApp.flush(); }
}

function noon(day) { const [y, m, d] = day.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d, 12)); }

/** Every 5 minutes: once anything is filled in on today's tab, make the tab for the next day the gym is open. Once a day. */
function tomorrow() {
  const today = Utilities.formatDate(new Date(), ZONE, 'yyyy-MM-dd'), props = PropertiesService.getScriptProperties();
  if (props.getProperty('started') === today) return;
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(20000)) return;   // busy: the next run does it
  try {
    const tab = findTab(book('live', today, false), today);
    if (!tab || !started(tab)) return;
    for (let n = 1; n <= 7; n++) {
      const day = Utilities.formatDate(new Date(noon(today).getTime() + n * 864e5), ZONE, 'yyyy-MM-dd'), ss = book('live', day, true);
      if (findTab(ss, day)) break;     // already there: leave it alone
      const next = newTab(ss, day);
      setDate(next, day);
      if (next.getRange('I2').getDisplayValue().trim() !== 'Closed') break;
      ss.deleteSheet(next);            // closed that day (the holiday list in the template), so try the day after
    }
    props.setProperty('started', today);
  } finally { lock.releaseLock(); }
}

/** Has anyone filled anything in? Looks only at boxes staff fill in, and works on the older layout too. */
function started(tab) {
  const v = tab.getRange(AREA).getDisplayValues(), any = (r1, r2, c1, c2) => v.slice(r1 - 1, r2).some(row => row.slice(c1, c2 + 1).some(x => x.trim()));
  return any(7, 8, 1, 5) || any(7, 13, 8, 10) || any(13, 17, 1, 5) || any(25, 25, 1, 5) || any(30, 34, 3, 5);
}

/** Puts the right date and opening hours on the tab. The sheet works out the toilet check times from them. */
function setDay(tab, day, hours, keys) {
  if (!Array.isArray(hours) || hours.length !== 2 || !hours.every(h => /^\d\d:\d\d$/.test(h))) throw plain('Update the app and try again.');
  read(tab);   // stops here if this is not the layout we know
  const short = h => h.replace(/^0/, ''), shown = k => tab.getRange(k).getDisplayValue().trim();
  setDate(tab, day);
  ['I2', 'J2'].forEach((k, i) => { if (short(shown(k)) !== short(hours[i])) tab.getRange(k).setValue(hours[i]); });
  SpreadsheetApp.flush();
  const open = +hours[0].slice(0, 2) * 60 + +hours[0].slice(3);
  keys.filter(k => /^[IJK]([789]|1[0-5])$/.test(k)).forEach(k => {
    const at = open + (+k.slice(1) - 7) * 120, time = Math.floor(at / 60) + ':' + ('0' + at % 60).slice(-2);
    if (short(shown('H' + k.slice(1))) !== time) throw plain('The toilet check times in the sheet do not match the app. Tell Peter.');
  });
}

function newTab(ss, day) {
  const [, mm, dd] = day.split('-');
  const tab = SpreadsheetApp.openById(TEMPLATE_SHEET).getSheetByName('TEMPLATE').copyTo(ss);
  tab.setName(dd + '/' + mm);
  const tpl = ss.getSheets().findIndex(s => s.getName() === 'TEMPLATE');
  ss.setActiveSheet(tab);
  ss.moveActiveSheet(Math.min(tpl < 0 ? 2 : tpl + 2, ss.getSheets().length));   // newest day first, after How to Use and TEMPLATE
  return tab;
}

/** The test copy, or the real sheet for that month ("FF HACCP - January 2027"), made from the template if missing. */
function book(mode, day, make) {
  if (mode === 'test') return SpreadsheetApp.openById(TEST_SHEET);
  const [yy, mm] = day.split('-'), month = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
    'September', 'October', 'November', 'December'][mm - 1];
  const re = new RegExp('^FF HACCP\\W+' + month + '\\s+(20)?' + yy.slice(2) + '$', 'i');
  const folder = DriveApp.getFolderById(FOLDER), files = folder.getFilesByType(MimeType.GOOGLE_SHEETS);
  while (files.hasNext()) { const x = files.next(); if (re.test(x.getName().trim())) return SpreadsheetApp.openById(x.getId()); }
  if (!make) return null;
  const old = DriveApp.getFileById(TEMPLATE_SHEET), copy = old.makeCopy('FF HACCP - ' + month + ' ' + yy, folder);
  old.getEditors().forEach(u => copy.addEditor(u));
  return SpreadsheetApp.openById(copy.getId());
}

// ---------------------------------------------------------------- reminders

const mins = t => { const p = String(t).split(':'); return p[0] * 60 + +p[1]; };

/** Every 5 minutes: tell whoever is on the desk about checks that are due and not in the sheet. Once, then one follow-up. */
function remind() {
  const props = PropertiesService.getScriptProperties(), all = props.getProperties();
  const subs = Object.keys(all).filter(k => k.indexOf('sub_') === 0).map(k => Object.assign({ key: k }, JSON.parse(all[k])));
  if (!subs.length) return;
  const now = new Date(), day = Utilities.formatDate(now, ZONE, 'yyyy-MM-dd'), min = mins(Utilities.formatDate(now, ZONE, 'HH:mm'));
  const info = site(), sent = JSON.parse(all.sent || '{}'), had = sent.day === day ? sent.n : {};
  // 1 = first message, 2 = follow-up. An hour after the first is too late to be useful.
  const stage = t => min < t.tell || min >= t.tell + 60 ? 0 : min < t.tell + AGAIN ? 1 : 2;
  countDay(subs, day, min, info, all.counted);
  const ready = tasks(day, info.hol).filter(t => stage(t) > (had[t.id] || 0));
  if (!ready.length) return;      // most runs stop here, before opening any sheet
  const desk = onDesk(day, info), cells = {};
  subs.forEach(s => { if (!cells[s.mode]) cells[s.mode] = read(findTab(book(s.mode, day, false), day)).cells; });
  ready.forEach(t => { had[t.id] = stage(t); });
  props.setProperty('sent', JSON.stringify({ day: day, n: had }));   // first, so a problem below can never mean the same message all day
  subs.forEach(s => {
    const mine = ready.filter(t => !t.done(cells[s.mode]) && whoFor(t, desk, min).indexOf(s.id) >= 0);
    if (!mine.length) return;
    try { push(s, message(mine, mine.every(t => stage(t) === 2))); } catch (err) { console.error(err); }
  });
}

/** Thursdays, 15 minutes before opening (5:15): the full stock count. To the one of COUNT who opens, or else the first of them. */
function countDay(subs, day, min, info, had) {
  if (noon(day).getUTCDay() !== 4 || had === day) return;
  const h = day in info.hol ? info.hol[day] : ['05:30', '22:00'], at = h ? mins(h[0]) - 15 : 0;
  if (!h || min < at || min >= at + 60) return;
  PropertiesService.getScriptProperties().setProperty('counted', day);   // first, so it can never repeat all morning
  let desk = [];
  try { desk = onDesk(day, info).filter(s => s.a <= at + 15 && s.b > at).map(s => s.id); } catch (err) { console.error(err); }
  const who = COUNT.find(id => desk.indexOf(id) >= 0) || COUNT[0];
  subs.filter(s => s.id === who && s.mode === 'live').forEach(s => {
    try { push(s, { title: 'Stock count today', body: 'Restock the drinks fridge first, then count everything, front and storage.', go: 'stock' }); } catch (err) { console.error(err); }
  });
}

function message(list, again) {
  const names = list.map(t => t.n + (t.when ? '' : ', ' + clock(t.at)));
  return { title: list.length === 1 ? (again ? 'Still to do: ' : 'Due now: ') + names[0].charAt(0).toLowerCase() + names[0].slice(1) : list.length + ' checks ' + (again ? 'still to do' : 'to do now'),
    body: list.length === 1 ? 'Tap to record it.' : names.join('. ') + '.' };
}
const clock = t => (Math.floor(t / 60) % 12 || 12) + ':' + ('0' + t % 60).slice(-2) + (t < 720 ? 'am' : 'pm');

/** The day's checks. The same rules as hcTasks in the app's index.html (checks_suite.py compares the two). */
function tasks(day, hol) {
  const w = noon(day).getUTCDay(), h = day in hol ? hol[day] : w >= 1 && w <= 4 ? ['05:30', '22:00'] : w === 5 ? ['05:30', '20:00'] : ['07:30', '20:00'];
  if (!h) return [];
  const a = mins(h[0]), b = mins(h[1]), T = [], has = ks => c => ks.every(k => c[k]);
  const add = (id, n, at, done, when) => T.push({ id: id, n: n, at: at, done: done, when: when || '', tell: when === 'Close' ? at - 30 : at });
  const fridge = r => c => (c['B' + r] && c['C' + r]) || c['E' + r];
  if (+day.slice(5, 7) > 9 || +day.slice(5, 7) < 4) add('heat', 'Reformer Studio heating', a, has(['I30']), 'Opening');
  add('f1', 'Fridge temperatures', a, fridge(7), 'Opening');
  add('water1', 'Fill the water dispenser', a, has(['B25']), 'Opening');
  add('fill', 'Restock the drinks fridge', a, has(['I26']), 'Opening');
  add('bins', 'Empty the bins', a, has(['B13', 'B14', 'B15', 'B16', 'B17']), 'Opening');
  add('pest', 'Pest check', a, has(['D30', 'E30', 'D31', 'E31', 'D32', 'E32', 'D33', 'E33']), 'Opening');
  if (w === 1) add('pestw', 'Weekly pest check', a, has(['D34', 'E34']), 'Opening');
  for (let x = a, i = 0; x < b && i < 9; x += 120, i++) { const r = 7 + i; add('t' + i, 'Toilets', x, c => c['I' + r] || c['K' + r]); }
  if (960 >= a && 960 <= b) add('f2', 'Fridge temperatures', 960, fridge(8));
  add('water2', 'Empty the water dispenser', b, has(['B22']), 'Close');
  add('milk', 'Milk stock', b, has(['I20', 'I21', 'I22']), 'Close');
  add('sign', 'Sign off the day', b, has(['B42']), 'Close');
  return T;
}

/** Who a check belongs to, as in the app: on the desk when it is due, the last on for closing. A follow-up goes to whoever is on by then. */
function whoFor(t, desk, min) {
  const at = m => desk.filter(s => s.a <= m && s.b > m);
  let x = t.when === 'Close' ? desk.filter(s => s.a < t.at && s.b >= t.at) : at(Math.max(t.at, min));
  if (!x.length && t.when !== 'Close') x = at(t.at);
  if (!x.length && t.when === 'Opening' && desk.length) { const first = Math.min.apply(null, desk.map(s => s.a)); x = desk.filter(s => s.a === first); }
  return x.map(s => s.id).filter((id, i, l) => l.indexOf(id) === i);
}

/** The day's desk shifts, straight from the FOH rota, so a swap counts at once. Read the same way as build_rota.py. */
function onDesk(day, info) {
  const d = noon(day), name = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][d.getUTCMonth()] + ' ' + day.slice(2, 4);
  const tab = SpreadsheetApp.openById(info.foh).getSheets().find(s => s.getName().trim().toLowerCase() === name.toLowerCase());
  if (!tab) throw new Error('No FOH rota tab called ' + name);
  const col = (d.getUTCDay() + 6) % 7 + 1, out = [];
  let on = false, monday = null;
  tab.getDataRange().getDisplayValues().forEach(r => {
    const first = r[0].trim(), wc = /^Week commencing\s+(\d{1,2})\/(\d{1,2})\/(\d{4})/.exec(first);
    if (wc) { monday = Date.UTC(+wc[3], wc[2] - 1, +wc[1], 12); monday -= (new Date(monday).getUTCDay() + 6) % 7 * 864e5; on = false; return; }
    if (first === 'Name') { on = monday !== null && d.getTime() === monday + (col - 1) * 864e5 && new RegExp('^[A-Za-z]{3}\\w*\\s+0?' + d.getUTCDate() + '\\D').test(r[col].trim() + ' '); monday = null; return; }
    if (first.indexOf('Total') === 0) { on = false; return; }
    const id = info.rows[first] || info.rows[first.replace(/^(\S+ [A-Za-z])[A-Za-z'’-]{2,}$/, '$1')];
    if (!on || !id) return;
    // "8:30-9:30 Run Club 13:00-16:00": only the time right before the words is run club, the rest is the desk
    const club = /run\s*club/i.test(r[col]), named = /\d\s*run\s*club/i.test(r[col]);
    const re = /(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})/g;
    let x; while ((x = re.exec(r[col]))) if (!club || named && !/^\s*run\s*club/i.test(r[col].slice(re.lastIndex))) out.push({ id: id, a: x[1] * 60 + +x[2], b: x[3] * 60 + +x[4] });
  });
  return out;
}

/** Holiday hours and who is who, from the app itself, so there is only one place to change them. Looked up again every 6 hours. */
function site(fresh) {
  const cache = CacheService.getScriptCache(), props = PropertiesService.getScriptProperties(), had = cache.get('site');
  if (had && !fresh) return JSON.parse(had);
  try {
    const cfg = JSON.parse(UrlFetchApp.fetch(SITE + 'scripts/rota_config.json').getContentText());
    const hol = /HOL=(\{.*?\})\s*[,;\n]/.exec(UrlFetchApp.fetch(SITE + 'index.html').getContentText())[1].replace(/'/g, '"');
    const rows = {}; cfg.people.forEach(p => { if (p.sheet) rows[p.sheet] = p.id; });
    const text = JSON.stringify({ hol: JSON.parse(hol), rows: rows, foh: cfg.foh_sheet_id });
    cache.put('site', text, 21600); props.setProperty('site', text);
    return JSON.parse(text);
  } catch (err) {
    const last = props.getProperty('site');
    if (!last || fresh) throw err;
    console.error(err); return JSON.parse(last);
  }
}

// Only the phone makers' own message services, so the script cannot be used to call anything else.
const PUSH_HOST = /^(https:\/\/(fcm\.googleapis\.com|([a-z0-9-]+\.)*push\.apple\.com|updates\.push\.services\.mozilla\.com|[a-z0-9-]+\.notify\.windows\.com))\/[\x21-\x7e]+$/;
const subKey = (id, ep) => 'sub_' + id + '_' + web(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, String(ep))).slice(0, 22);
const web = bytes => Utilities.base64EncodeWebSafe(bytes).replace(/=+$/, '');

function subscribe(q) {
  if (typeof q.ep !== 'string' || q.ep.length > 1500 || !PUSH_HOST.test(q.ep)) throw plain('This phone cannot get reminders.');
  const props = PropertiesService.getScriptProperties(), all = props.getProperties(), key = subKey(q.id, q.ep);
  const s = { key: key, id: q.id, name: q.name, mode: q.mode, ep: q.ep, at: Date.now() };
  // one phone belongs to one person, and each person has at most 3
  Object.keys(all).filter(k => k.indexOf('sub_') === 0 && k !== key && JSON.parse(all[k]).ep === q.ep).forEach(k => props.deleteProperty(k));
  Object.keys(all).filter(k => k.indexOf('sub_' + q.id + '_') === 0 && k !== key).sort((x, y) => JSON.parse(all[y]).at - JSON.parse(all[x]).at).slice(2).forEach(k => props.deleteProperty(k));
  props.setProperty(key, JSON.stringify({ id: s.id, name: s.name, mode: s.mode, ep: s.ep, at: s.at }));
  if (q.quiet) return { ok: true };
  const code = push(s, { title: 'Reminders are on', body: 'You will get a message here when a check is due on your shift.' });
  if (code >= 300) { props.deleteProperty(key); throw plain('The reminder could not be sent (' + code + '). Tell Peter.'); }
  return { ok: true };
}

/** The message itself carries no words. The phone wakes up and asks for them here, giving its own secret address. */
function due(q) {
  const m = CacheService.getScriptCache().get('msg_' + web(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, String(q.ep))).slice(0, 22));
  return m ? Object.assign({ ok: true }, JSON.parse(m)) : { ok: false };
}

function push(s, msg) {
  CacheService.getScriptCache().put('msg_' + s.key.slice(-22), JSON.stringify(msg), 3600);
  const r = UrlFetchApp.fetch(s.ep, { method: 'post', muteHttpExceptions: true,
    headers: { TTL: '1200', Urgency: 'high', Authorization: 'vapid t=' + jwt(PUSH_HOST.exec(s.ep)[1]) + ', k=' + PUSH_PUBLIC } });
  const code = r.getResponseCode();
  if (code === 404 || code === 410) PropertiesService.getScriptProperties().deleteProperty(s.key);   // app removed, or reminders turned off
  else if (code >= 300) console.error('Reminder refused', code, r.getContentText().slice(0, 300));
  return code;
}

/** Proof for the message service that it comes from us (VAPID, ES256). Good for 12 hours, reused for 6. */
function jwt(origin) {
  const cache = CacheService.getScriptCache(), had = cache.get('jwt_' + origin);
  if (had) return had;
  const part = o => web(Utilities.newBlob(JSON.stringify(o)).getBytes());
  const text = part({ typ: 'JWT', alg: 'ES256' }) + '.' + part({ aud: origin, exp: Math.floor(Date.now() / 1000) + 43200, sub: SITE });
  const out = text + '.' + web(sign(text));
  cache.put('jwt_' + origin, out, 21600);
  return out;
}

// Google's script service has no ES256 signing of its own, so this is the standard P-256 sum.
function sign(text) {
  const B = BigInt, O = B(0), I = B(1), hex = h => B('0x' + h);
  const P = hex('ffffffff00000001000000000000000000000000ffffffffffffffffffffffff'), N = hex('ffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551');
  const G = [hex('6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296'), hex('4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5')];
  const mod = (x, m) => { const r = x % m; return r < O ? r + m : r; };
  const inv = (x, m) => { let a = mod(x, m), b = m, u = I, v = O; while (a > I) { const q = b / a, t = b - q * a, w = v - q * u; b = a; a = t; v = u; u = w; } return mod(u, m); };
  const add = (p, q) => {
    if (!p) return q; if (!q) return p;
    if (p[0] === q[0] && p[1] !== q[1]) return null;
    const l = p[0] === q[0] ? mod(B(3) * (p[0] * p[0] - I) * inv(B(2) * p[1], P), P) : mod((q[1] - p[1]) * inv(q[0] - p[0], P), P);
    const x = mod(l * l - p[0] - q[0], P); return [x, mod(l * (p[0] - x) - p[1], P)];
  };
  const num = bytes => hex(bytes.map(b => ('0' + (b & 255).toString(16)).slice(-2)).join(''));
  const d = num(Utilities.base64DecodeWebSafe(PUSH_KEY)), z = num(Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, text));
  for (let n = 0; ; n++) {
    const k = num(Utilities.computeHmacSha256Signature('ES256|' + n + '|' + text, PUSH_KEY));   // secret, and never the same for two texts
    if (k <= O || k >= N) continue;
    let r = null, q = G;
    for (let e = k; e > O; e = e / B(2)) { if (e % B(2) === I) r = add(r, q); q = add(q, q); }
    const x = mod(r[0], N), s = mod(inv(k, N) * (z + x * d), N);
    if (x === O || s === O) continue;
    return (('0'.repeat(64) + x.toString(16)).slice(-64) + ('0'.repeat(64) + s.toString(16)).slice(-64)).match(/../g).map(h => { const b = parseInt(h, 16); return b > 127 ? b - 256 : b; });
  }
}

/** Run this once after pasting: it asks for permission, turns on the timers for the next day's tab and the reminders, and says whether everything can be reached. */
function setup() {
  SpreadsheetApp.openById(TEMPLATE_SHEET).getSheetByName('TEMPLATE').getName();
  DriveApp.getFolderById(FOLDER).getName();
  onDesk(Utilities.formatDate(new Date(), ZONE, 'yyyy-MM-dd'), site(true));
  jwt('https://fcm.googleapis.com');
  stockRows(SpreadsheetApp.openById(STOCK_SHEET));
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('tomorrow').timeBased().everyMinutes(5).create();
  ScriptApp.newTrigger('remind').timeBased().everyMinutes(5).create();
  console.log('All good. The next day\'s tab will start by itself, and reminders are ready. Test copy found: ' + SpreadsheetApp.openById(TEST_SHEET).getName());
}

// ---------------------------------------------------------------- stock

const STOCK_HEAD = ['Product', 'Supplier', 'Category', 'Unit', 'Pack size', 'Front count', 'Storage count', 'Total', 'Minimum',
  'Status', 'Order qty', 'Order unit', 'Minimum source', 'Last counted'];

/** Reads the stock, saves a count, or logs a restock. A checks pass does not work here, nor a stock pass on the checks. */
function stock(q) {
  if (!/^stock-(test|live)$/.test(q.mode) || !q.id || !q.name || q.pass !== passFor(q.id, q.name, q.mode))
    throw plain('This phone is not allowed to use the stock list. Ask Peter.');
  const ss = SpreadsheetApp.openById(q.mode === 'stock-live' ? STOCK_SHEET : STOCK_TEST);
  if (q.op === 'stock') return { ok: true, items: stockRows(ss) };
  const count = q.op === 'stockcount';
  if (!count && q.op !== 'stockin') throw plain('Update the app and try again.');
  const num = v => typeof v === 'number' && isFinite(v) && v >= 0 && v < 10000;
  if (!Array.isArray(q.items) || !q.items.length || q.items.length > 200 || !q.items.every(x => x && x.p && typeof x.p === 'string' &&
    (count ? (x.f !== undefined || x.g !== undefined) && [x.f, x.g].every(v => v === undefined || num(v)) : num(x.q) && x.q > 0)))
    throw plain('That could not be saved. Check the numbers.');
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    const now = new Date(), sent = new Date(q.at), at = now - sent < 7 * 864e5 && sent - now < 6e5 ? sent : now;
    const day = Utilities.formatDate(at, ZONE, 'yyyy-MM-dd'), uid = 'staff app ' + String(q.uid).slice(0, 40);
    const rows = stockRows(ss), row = {}, missing = [];
    rows.forEach((x, i) => { if (!(x.n in row)) row[x.n] = i; });
    const items = q.items.filter(x => x.p in row || !missing.push(x.p));
    (count ? saveCount : saveRestock)(ss, items.map(x => Object.assign({ i: row[x.p], was: rows[row[x.p]] }, x)), at, day, q.name, uid);
    SpreadsheetApp.flush();
    return { ok: true, saved: items.length, missing, items: stockRows(ss) };
  } finally { lock.releaseLock(); }
}

/** One entry per line of the Stock tab, in sheet order, blank lines included so the position gives the row. */
function stockRows(ss) {
  const tab = ss.getSheetByName('Stock'), v = tab ? tab.getRange(1, 1, Math.max(tab.getLastRow(), 2), STOCK_HEAD.length).getValues() : [[]];
  if (STOCK_HEAD.some((h, i) => String(v[0][i]).trim() !== h)) throw plain('The stock sheet has been rearranged, so the app cannot use it. Tell Peter.');
  return v.slice(1).map(r => ({ n: String(r[0]).trim(), s: r[1], c: r[2], u: r[3], k: r[4], f: r[5], g: r[6], t: r[7], m: r[8],
    o: r[9] === 'ORDER' ? r[10] : 0, ou: r[11], at: r[13] && r[13].getTime ? r[13].getTime() : 0 }));
}

function saveCount(ss, items, at, day, name) {
  const tab = ss.getSheetByName('Stock'), week = ss.getSheetByName('Weekly counts');
  const d = noon(day), end = Utilities.formatDate(new Date(+d + (7 - d.getUTCDay()) % 7 * 864e5), ZONE, 'yyyy-MM-dd');   // that week's Sunday
  const n = week.getLastRow() - 1, line = {};
  if (n > 0) week.getRange(2, 1, n, 2).getValues().forEach((r, i) => {
    if (r[0] && r[0].getTime && Utilities.formatDate(r[0], ZONE, 'yyyy-MM-dd') === end) line[String(r[1]).trim()] = i + 2; });
  let next = Math.max(n, 0) + 2;
  items.forEach(x => {
    if (x.f !== undefined) tab.getRange(x.i + 2, 6).setValue(x.f);
    if (x.g !== undefined) tab.getRange(x.i + 2, 7).setValue(x.g);
    tab.getRange(x.i + 2, 14).setValue(at);
    const total = (x.f !== undefined ? x.f : +x.was.f || 0) + (x.g !== undefined ? x.g : +x.was.g || 0);
    if (!line[x.p]) line[x.p] = next++;
    week.getRange(line[x.p], 1, 1, 4).setValues([[Utilities.parseDate(end, ZONE, 'yyyy-MM-dd'), x.p, Math.round(total * 100) / 100, name + ', staff app']]);
  });
}

/** Added to the log only. The counts change at the next count. A resend is spotted by the note on the date. */
function saveRestock(ss, items, at, day, name, uid) {
  const tab = ss.getSheetByName('Restock log'), n = tab.getLastRow() - 1;
  if (!items.length || (n > 0 && tab.getRange(2, 1, n, 1).getNotes().some(r => r[0] === uid))) return;
  const top = Math.max(n, 0) + 2;
  tab.getRange(top, 1, items.length, 5).setValues(items.map(x => [Utilities.parseDate(day, ZONE, 'yyyy-MM-dd'), x.p, x.q, x.was.s, name + ', staff app']));
  tab.getRange(top, 1, items.length, 1).setNotes(items.map(() => [uid]));
}
