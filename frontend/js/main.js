import { demoApi, getKey, liveApi, setKey } from './api.js';
import { renderReport } from './report.js';

const $ = (id) => document.getElementById(id);
const demo = new URLSearchParams(location.search).has('demo');
const api = demo ? demoApi() : liveApi;
$('demo-note').hidden = !demo;

// The 3D view is an extra: if WebGL is unavailable the form and report still work.
let scene = { setStage() {}, reset() {} };
import('./scene.js')
  .then(({ createScene }) => { scene = createScene($('scene'), $('labels'), $('node-info')); })
  .catch((e) => { console.warn('3D view unavailable', e); $('reset-view').hidden = true; });

const STAGES = {
  queued: 'Waiting for a worker', recall: 'Checking memory', search: 'Researching', summarize: 'Summarizing',
  write: 'Writing', verify: 'Verifying', guard: 'Running the safety check',
};
let job = null;       // { id, topic, result }
let sessionId = '';
let run = 0;          // bumps on every new job, so stale polls stop

function status(text, kind) {
  $('job-status').textContent = text;
  $('job-status').dataset.kind = kind;
}

function rail(stage) {
  const items = [...$('rail').children];
  const at = items.findIndex((li) => li.dataset.stage === stage);
  items.forEach((li, i) => {
    li.classList.toggle('done', stage === 'done' || i < at);
    li.classList.toggle('active', i === at);
  });
}

function show(stage, draft) {
  scene.setStage(stage, draft);
  rail(stage);
}

async function poll(mine) {
  const deadline = Date.now() + 15 * 60 * 1000;
  let failures = 0;
  while (mine === run) {
    await new Promise((r) => setTimeout(r, 1300));
    let data;
    try {
      data = await api.result(job.id);
      failures = 0;
    } catch (e) {
      if (e.status === 401 || ++failures > 8) return finish({ status: 'error', error: e.message });
      continue;
    }
    if (mine !== run) return;
    if (data.status !== 'pending') return finish(data);
    if (Date.now() > deadline) return finish({ status: 'error', error: 'Timed out waiting for the report' });
    const stage = data.stage || 'queued';
    show(stage, data.draft);
    status(data.draft > 1 && stage === 'write' ? 'The critic asked for changes. Rewriting…' : `${STAGES[stage] || 'Working'}…`, 'busy');
  }
}

function finish(data) {
  $('submit-btn').disabled = false;
  scene.setStage(null);
  if (data.status !== 'done') {
    rail(null);
    status(data.status === 'blocked' ? data.error : `Could not finish: ${data.error}`, 'error');
    return;
  }
  job.result = data;
  rail('done');
  status('Report ready.', 'done');
  renderReport($('report-box'), data.report);
  $('diff-box').hidden = true;
  $('reader').hidden = false;
  $('open-report').hidden = false;
  loadSession();
}

$('ask').addEventListener('submit', async (event) => {
  event.preventDefault();
  const topic = $('topic').value.trim();
  if (!topic) return status('Enter a research topic first.', 'error');
  const mine = ++run;
  $('submit-btn').disabled = true;
  $('reader').hidden = true;
  $('open-report').hidden = true;
  status('Checking your topic…', 'busy');
  show('queued');
  try {
    const data = await api.submit({ topic, output_format: $('format').value, session_id: $('session-id').value.trim() });
    job = { id: data.job_id, topic };
    sessionId = data.session_id;
    $('session-id').value = sessionId;
    $('job-id-label').textContent = `Job ${job.id}`;
    poll(mine);
  } catch (e) {
    finish({ status: 'error', error: e.message });
  }
});

async function loadSession() {
  if (!sessionId) return;
  try {
    const { messages = [] } = await api.session(sessionId);
    $('session-box').replaceChildren(...messages.map((m) => {
      const div = document.createElement('div');
      div.className = `msg ${m.role === 'user' ? 'user' : ''}`;
      div.textContent = m.content;
      return div;
    }));
  } catch (e) {
    console.warn(e);
  }
}

$('save-key').addEventListener('click', () => {
  const key = $('api-key').value.trim();
  setKey(key);
  $('api-key').value = '';
  $('key-status').textContent = key ? 'Key saved.' : 'Key cleared.';
});
if (getKey()) $('key-status').textContent = 'A saved key is loaded.';

$('new-session').addEventListener('click', () => {
  sessionId = '';
  $('session-id').value = '';
  $('session-box').textContent = 'No session yet.';
});
$('reset-view').addEventListener('click', () => scene.reset());
$('close-report').addEventListener('click', () => { $('reader').hidden = true; });
$('open-report').addEventListener('click', () => { $('reader').hidden = false; });

$('pdf-btn').addEventListener('click', async () => {
  try {
    const url = URL.createObjectURL(await api.pdf(job.id));
    const a = Object.assign(document.createElement('a'), { href: url, download: `report-${job.id}.pdf` });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (e) {
    status(`PDF download failed: ${e.message}`, 'error');
  }
});

$('json-btn').addEventListener('click', async () => {
  const text = JSON.stringify({ report_id: job.id, topic: job.topic, report: job.result.report, structured: job.result.structured || null }, null, 2);
  let ok = true;
  if (navigator.clipboard) {
    ok = await navigator.clipboard.writeText(text).then(() => true, () => false);
  } else { // plain HTTP has no Clipboard API
    const area = document.createElement('textarea');
    area.value = text;
    document.body.append(area);
    area.select();
    ok = document.execCommand('copy');
    area.remove();
  }
  $('json-btn').textContent = ok ? 'JSON copied' : 'Copy failed';
  setTimeout(() => { $('json-btn').textContent = 'Copy JSON'; }, 2000);
});

$('diff-btn').addEventListener('click', async () => {
  const box = $('diff-box');
  box.hidden = false;
  try {
    const { diff } = await api.diff(job.topic);
    box.replaceChildren(...diff.split('\n').map((line) => {
      const span = document.createElement('span');
      span.className = line.startsWith('+') ? 'add' : line.startsWith('-') ? 'del' : '';
      span.textContent = `${line}\n`;
      return span;
    }));
  } catch (e) {
    box.textContent = e.message;
  }
});
