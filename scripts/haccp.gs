/**
 * Saves the staff app's HACCP checks into the FF HACCP Google Sheets.
 * It lives in Peter's own Google account (script.google.com), deployed as a web app that runs as Peter.
 * The four values below are filled in on the private copy only. Never put them in this public project.
 *
 * Each person's app holds its own pass, made from SECRET. It fixes the name written in the sheet and whether
 * the check goes to the test copy or the real sheet, so moving from test to live needs no change here.
 * It also starts the next day's tab in the real sheet once someone has filled anything in today (tomorrow(), on a timer).
 * Every check is written to that day's tab. If there is no tab yet, a clean one is made from the template.
 */
const SECRET = 'PASTE_SECRET';
const TEST_SHEET = 'PASTE_TEST_SHEET_ID';
const TEMPLATE_SHEET = 'PASTE_TEMPLATE_SHEET_ID';
const FOLDER = 'PASTE_FOLDER_ID';

const ZONE = 'Europe/London';
const AREA = 'A1:K42';
// if these are not where we expect, the sheet has been rearranged and nothing is written
const LABELS = { A2: 'Date:', A7: 'Opening', A13: 'Toilets', A17: 'Workshop', H20: 'Whole Milk',
  H22: 'Oat Milk', A21: 'Location', B21: 'Emptied? Y/N', B24: 'Filled? Y/N', A30: 'Floors and food areas clear',
  A33: 'Back door, doors and windows closed', A38: 'Any other issues to report to a manager:', A42: 'Completed by:' };
const NUMBER = /^([BC][78]|I2[0-2])$/;
const YESNO = /^(D[78]|I([789]|1[0-5])|B(1[3-7]|22|25)|J2[0-2]|[DE]3[0-4])$/;
const TEXT = /^(E[78]|J([789]|1[0-5]))$/;
const NAME = /^(F([78]|1[3-7]|22|25|3[0-4])|K([789]|1[0-5]|2[0-2])|B42)$/;
const ADD = /^(A36|A39)$/;   // notes: added underneath what is there, never replacing it

function doGet() {
  return ContentService.createTextOutput('The FF checks link is working. You can close this page.');
}

function doPost(e) {
  let out;
  try { out = handle(JSON.parse(e.postData.contents)); }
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
    if (v.trim() && [NUMBER, YESNO, TEXT, NAME, ADD].some(x => x.test(k))) cells[k] = v.trim();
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

/** Run this once after pasting: it asks for permission, turns on the timer for the next day's tab, and says whether everything can be reached. */
function setup() {
  SpreadsheetApp.openById(TEMPLATE_SHEET).getSheetByName('TEMPLATE').getName();
  DriveApp.getFolderById(FOLDER).getName();
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('tomorrow').timeBased().everyMinutes(5).create();
  console.log('All good. The next day\'s tab will start by itself. Test copy found: ' + SpreadsheetApp.openById(TEST_SHEET).getName());
}
