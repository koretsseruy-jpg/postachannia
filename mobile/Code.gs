/**
 * «Постачання» для логіста — вебзастосунок Google Apps Script.
 * Читає logist.json і дописує відмітки в marks.json у папці Google Диска «Постачання/Телефон логіста»
 * (туди їх пише програма на ПК). Встановлення — mobile/README.md.
 */
var FOLDER_ID = PropertiesService.getScriptProperties().getProperty('FOLDER_ID');

function doGet() {
  return HtmlService.createHtmlOutputFromFile('index')
    .setTitle('Постачання · логіст')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1, viewport-fit=cover');
}

function folder_() {
  if (!FOLDER_ID) throw new Error('Не задано FOLDER_ID у властивостях скрипта');
  return DriveApp.getFolderById(FOLDER_ID);
}

function file_(name) {
  var it = folder_().getFilesByName(name);
  return it.hasNext() ? it.next() : null;
}

/** Дані для телефону + відмітки, які ПК ще не вніс (щоб на телефоні їх було видно одразу). */
function getData() {
  var f = file_('logist.json');
  if (!f) throw new Error('logist.json ще немає: на ПК у Налаштуваннях задайте папку «Телефон логіста»');
  var data = JSON.parse(f.getBlob().getDataAsString('UTF-8'));
  var m = file_('marks.json');
  data.pending = m ? (JSON.parse(m.getBlob().getDataAsString('UTF-8')).marks || []) : [];
  data.user = Session.getActiveUser().getEmail();
  return data;
}

/** Додати відмітку: {type:'truck'|'pickup', id, done?, ttn?, recipient?, time_from?, time_to?, note?, stage?, issued_to?} */
function addMark(mark) {
  var lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try {
    var f = file_('marks.json');
    var data = f ? JSON.parse(f.getBlob().getDataAsString('UTF-8')) : {marks: []};
    mark.mid = Utilities.getUuid();
    mark.at = new Date().toISOString();
    mark.by = Session.getActiveUser().getEmail();
    data.marks.push(mark);
    // старші за 30 днів — прибрати (ПК їх давно вніс)
    var cutoff = Date.now() - 30 * 864e5;
    data.marks = data.marks.filter(function (x) { return Date.parse(x.at) > cutoff; });
    var text = JSON.stringify(data);
    if (f) f.setContent(text); else folder_().createFile('marks.json', text, 'application/json');
    return mark.mid;
  } finally {
    lock.releaseLock();
  }
}
