/**
 * OPTIONAL: makes the app update within about a minute of anyone editing either rota sheet,
 * with nobody having to ask. Paste this into BOTH rota sheets (Extensions > Apps Script).
 *
 * One-off setup per sheet:
 *  1. Project Settings > Script properties > add  GH_TOKEN = a fine-grained GitHub token for the
 *     FF-Rota repo with only "Actions: Read and write" permission.
 *  2. Run  setup()  once and accept the permissions prompt.
 *
 * Edits only flag the sheet as changed. A one-minute timer then sends a single update request,
 * so a burst of edits never causes a burst of updates.
 */
const REPO = 'thehealthquest2109-dotcom/FF-Rota';

function setup() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('markChanged').forSpreadsheet(SpreadsheetApp.getActive()).onEdit().create();
  ScriptApp.newTrigger('sendIfChanged').timeBased().everyMinutes(1).create();
}

function markChanged() {
  PropertiesService.getScriptProperties().setProperty('dirty', '1');
}

function sendIfChanged() {
  const props = PropertiesService.getScriptProperties();
  if (props.getProperty('dirty') !== '1') return;
  props.deleteProperty('dirty');
  UrlFetchApp.fetch('https://api.github.com/repos/' + REPO + '/actions/workflows/update-rota.yml/dispatches', {
    method: 'post',
    contentType: 'application/json',
    headers: {
      Authorization: 'Bearer ' + props.getProperty('GH_TOKEN'),
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28'
    },
    payload: JSON.stringify({ ref: 'main' }),
    muteHttpExceptions: true
  });
}
