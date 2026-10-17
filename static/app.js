// Row Shuffler page: takes a file or Google Sheets link, asks /api/sheets what is in it,
// then posts it to /api/shuffle and downloads the result.

const $ = (id) => document.getElementById(id);
const form = $('form');
const fileInput = $('file');
const drop = $('drop');
const dropTitle = $('drop-title');
const dropHint = $('drop-hint');
const urlInput = $('url');
const info = $('info');
const sheetField = $('sheet-field');
const sheetSelect = $('sheet');
const submit = $('submit');
const statusEl = $('status');
const tabs = { file: $('tab-file'), url: $('tab-url') };
const panels = { file: $('panel-file'), url: $('panel-url') };

const GOOGLE_SHEET_RE = /docs\.google\.com\/spreadsheets\/d\//;
const NETWORK_ERROR = "Couldn't reach the server. Check your connection and try again.";

let mode = 'file';
let file = null;
let maxMb = 10;
let ready = false;   // the current file or link was read successfully
let inspectRun = 0;  // lets stale /api/sheets answers be ignored
let urlTimer;

const plural = (n, word) => `${n.toLocaleString()} ${word}${n === 1 ? '' : 's'}`;
const formatSize = (bytes) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

function setStatus(text, kind = '') {
  statusEl.textContent = text;
  statusEl.className = `status ${kind}`;
}

async function errorMessage(response) {
  try {
    const body = await response.json();
    if (body.error) return body.error;
  } catch { /* not JSON */ }
  return `The server returned an error (${response.status}). Try again.`;
}

function resetSource() {
  inspectRun++;
  ready = false;
  submit.disabled = true;
  sheetField.hidden = true;
  sheetSelect.replaceChildren();
  info.hidden = true;
  setStatus('');
}

function sourceData() {
  const data = new FormData();
  if (mode === 'file' && file) data.append('file', file);
  else if (mode === 'url' && GOOGLE_SHEET_RE.test(urlInput.value)) data.append('url', urlInput.value.trim());
  else return null;
  return data;
}

async function inspect() {
  resetSource();
  const data = sourceData();
  if (!data) return;
  const run = inspectRun;
  setStatus(mode === 'url' ? 'Opening the sheet…' : 'Reading the file…');
  try {
    const response = await fetch('/api/sheets', { method: 'POST', body: data });
    const result = response.ok ? await response.json() : await errorMessage(response);
    if (run !== inspectRun) return;
    if (!response.ok) return setStatus(result, 'error');
    showSheets(result);
    ready = true;
    submit.disabled = false;
    setStatus('');
  } catch {
    if (run === inspectRun) setStatus(NETWORK_ERROR, 'error');
  }
}

function showSheets({ is_text: isText, sheets }) {
  const total = sheets.reduce((sum, sheet) => sum + sheet.rows, 0);
  if (!isText && sheets.length > 1) {
    sheetSelect.append(
      new Option('All sheets', ''),
      ...sheets.map((sheet) => new Option(`${sheet.name} (${plural(sheet.rows, 'row')})`, sheet.name)),
    );
    sheetField.hidden = false;
    info.textContent = `${sheets.length} sheets, ${plural(total, 'row')} in total.`;
  } else {
    info.textContent = `${plural(total, 'row')} found, including the header.`;
  }
  info.hidden = false;
}

function setMode(next) {
  mode = next;
  for (const key of Object.keys(tabs)) {
    tabs[key].setAttribute('aria-selected', String(key === mode));
    panels[key].hidden = key !== mode;
  }
  inspect();
}

function showFileLabel(chosen) {
  drop.classList.toggle('has-file', Boolean(chosen));
  if (chosen) {
    dropTitle.textContent = chosen.name;
    dropHint.textContent = `${formatSize(chosen.size)} · click or drop to replace`;
  } else {
    dropTitle.innerHTML = 'Drop a file here or <u>browse</u>';
    dropHint.textContent = `CSV, TSV, XLSX, XLSM, XLS or ODS · up to ${maxMb} MB`;
  }
}

function chooseFile(chosen) {
  if (!chosen) return;
  if (chosen.size > maxMb * 1024 * 1024) {
    file = null;
    fileInput.value = '';
    showFileLabel(null);
    resetSource();
    return setStatus(`${chosen.name} is ${formatSize(chosen.size)}. The limit is ${maxMb} MB.`, 'error');
  }
  file = chosen;
  showFileLabel(chosen);
  inspect();
}

function saveBlob(blob, name) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

tabs.file.addEventListener('click', () => setMode('file'));
tabs.url.addEventListener('click', () => setMode('url'));

fileInput.addEventListener('change', () => chooseFile(fileInput.files[0]));
for (const type of ['dragenter', 'dragover']) {
  drop.addEventListener(type, (event) => {
    event.preventDefault();
    drop.classList.add('dragging');
  });
}
for (const type of ['dragleave', 'drop']) drop.addEventListener(type, () => drop.classList.remove('dragging'));
drop.addEventListener('drop', (event) => {
  event.preventDefault();
  chooseFile(event.dataTransfer.files[0]);
});
// A file dropped next to the drop zone would otherwise make the browser open it.
for (const type of ['dragover', 'drop']) window.addEventListener(type, (event) => event.preventDefault());

urlInput.addEventListener('input', () => {
  clearTimeout(urlTimer);
  resetSource();
  const value = urlInput.value.trim();
  if (!value) return;
  if (!GOOGLE_SHEET_RE.test(value)) return setStatus('Paste a link that starts with https://docs.google.com/spreadsheets/d/');
  urlTimer = setTimeout(inspect, 400);
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const data = sourceData();
  if (!ready || !data) return;
  data.append('sheet', sheetSelect.value);
  data.append('header_rows', $('header-rows').value);
  data.append('format', $('format').value);
  data.append('seed', $('seed').value);

  submit.disabled = true;
  setStatus('Shuffling…');
  try {
    const response = await fetch('/api/shuffle', { method: 'POST', body: data });
    if (!response.ok) return setStatus(await errorMessage(response), 'error');
    const name = decodeURIComponent(response.headers.get('X-Download-Name') || 'shuffled');
    saveBlob(await response.blob(), name);
    const rows = Number(response.headers.get('X-Rows-Shuffled'));
    const seed = response.headers.get('X-Seed');
    setStatus(`Shuffled ${plural(rows, 'row')} and downloaded ${name}. To get this exact order again, use seed ${seed}.`, 'success');
  } catch {
    setStatus(NETWORK_ERROR, 'error');
  } finally {
    submit.disabled = !ready;
  }
});

fetch('/api/config')
  .then((response) => response.json())
  .then((config) => {
    maxMb = config.max_upload_mb;
    if (!file) showFileLabel(null);
  })
  .catch(() => {});
