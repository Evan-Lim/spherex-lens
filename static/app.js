// SPHERExLens -- dashboard frontend
//
// Two data modes:
//   server  (default)  -> FastAPI, /api/*
//   static  (<body data-mode="static">) -> pre-rendered api/*.json
//
// With data-api-base="/live-api", the backend is authoritative for registered
// snapshots and the static site remains the UI shell.
//
// The map is a small interactive canvas engine: pan, zoom, three data layers,
// and overlays for the survey grid, catalog stars and detections.

const STATIC_MODE = document.body.dataset.mode === 'static';
const API_BASE = window.location.origin;
let LIVE_API = (document.body.dataset.apiBase || '').replace(/\/+$/, '');
const LIVE_PIPELINE_API = (document.body.dataset.liveApi || '').replace(/\/+$/, '');

function apiUrl(kind, target, extra = {}) {
  const params = [];
  if (target) params.push(`target=${encodeURIComponent(target)}`);
  if (state.live && (kind === 'dashboard' || kind === 'recovery')) params.push('source=live');
  Object.entries(extra).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== '') {
      params.push(`${encodeURIComponent(key)}=${encodeURIComponent(value)}`);
    }
  });
  const query = params.length ? `?${params.join('&')}` : '';
  if (STATIC_MODE && !Object.keys(extra).length) {
    const dir = document.body.dataset.apiDir || 'api';
    const suffix = target ? `-${encodeURIComponent(target)}` : '';
    return `${dir}/${kind}${suffix}.json`;
  }
  return `${API_BASE}/api/${kind}${query}`;
}

// A static build with no declared base may still be sitting behind a proxy
// (the /live-api redirect in netlify.toml). Probe once, quietly.
if (STATIC_MODE && !LIVE_API) {
  fetch('/live-api/targets').then((r) => {
    if (!r.ok) return;
    LIVE_API = '/live-api';
    syncBackendUi();
  }).catch(() => {});
}

// Live mode and "open any field" both need a real Python backend. A static
// deployment usually has none, so say so up front instead of failing silently.
function backendAvailable() {
  return !STATIC_MODE || !!(LIVE_API || LIVE_PIPELINE_API);
}

function syncBackendUi() {
  const isOffline = offline.mode === 'offline';
  const ok = backendAvailable() && !isOffline;
  const toggle = document.getElementById('tog-live');
  const wrap = document.getElementById('toggle-live-wrap');
  const label = document.getElementById('tog-live-label');
  const hint = document.getElementById('live-hint');
  const fieldBtn = document.getElementById('btn-field');
  const fieldHint = document.getElementById('field-hint');

  if (toggle) {
    toggle.disabled = !ok;
    if (!ok) toggle.checked = false;
  }
  if (wrap) wrap.classList.toggle('is-disabled', !ok);
  if (label) {
    label.textContent = ok || isOffline
      ? 'Fresh IRSA'
      : 'Fresh IRSA (no backend)';
  }
  if (hint && isOffline) {
    hint.textContent = 'Unavailable offline: fetching from IRSA needs a connection. '
      + 'It switches back on automatically when the connection returns.';
    hint.classList.add('hint-warn');
  } else if (hint) {
    hint.textContent = ok
      ? (STATIC_MODE
        ? 'Unchecked: latest published Cloud snapshot. Checked: fetches fresh SPHEREx listings and cutouts for this field only; it does not publish a snapshot or refresh catalogs/WISE history.'
        : 'Unchecked: the configured snapshot or local cache. Checked: fetches fresh SPHEREx listings and cutouts for this field only; it does not publish a snapshot or refresh catalogs/WISE history.')
      : 'unavailable: this deployment is pre-rendered and has no Python server behind it. '
        + 'Every field in the dropdown is static JSON. Run app.py locally (or proxy '
        + 'one) to switch these on.';
    hint.classList.toggle('hint-warn', !ok);
  }
  // Offline, coordinates saved in History still open, so the inputs stay on.
  const fieldOk = ok || isOffline;
  if (fieldBtn) {
    fieldBtn.disabled = !fieldOk;
    fieldBtn.classList.toggle('is-disabled', !fieldOk);
  }
  ['field-ra', 'field-dec', 'field-name'].forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.disabled = !fieldOk;
  });
  if (fieldHint && isOffline) {
    fieldHint.textContent = `${offlineWhy()} \u2014 only fields saved in History can be opened`;
    fieldHint.classList.add('hint-warn');
    fieldHint.dataset.offline = 'true';
  } else if (fieldHint && !ok) {
    fieldHint.textContent = 'needs a backend \u2014 not available on this static deployment';
    fieldHint.classList.add('hint-warn');
  } else if (fieldHint && fieldHint.dataset.offline) {
    delete fieldHint.dataset.offline;
    fieldHint.textContent = '';
    fieldHint.classList.remove('hint-warn');
  }
  renderSnapshotControls();
}

// URL of the real pipeline. In a static build this is the proxy prefix.
function remoteUrl(kind, target, extra = {}) {
  const base = (state.live && LIVE_PIPELINE_API)
    || LIVE_API
    || `${API_BASE}/api`;
  const params = [];
  if (target) params.push(`target=${encodeURIComponent(target)}`);
  if (state.live && (kind === 'dashboard' || kind === 'recovery')) params.push('source=live');
  Object.entries(extra).forEach(([key, value]) => {
    if (value !== null && value !== undefined && value !== '') {
      params.push(`${encodeURIComponent(key)}=${encodeURIComponent(value)}`);
    }
  });
  const query = params.length ? `?${params.join('&')}` : '';
  return `${base}/${kind}${query}`;
}

// Dev switch: ?mock=v2 renders static/dev/mock_v2.json (every CONTRACT.md v2
// field filled) and the dev/mock_*.json files for the new endpoints, so the v2
// interface can be built and checked before the backend produces those fields.
const MOCK_MODE = new URLSearchParams(window.location.search).get('mock') || '';
const MOCK_V2 = MOCK_MODE === 'v2';

// When configured, the backend is authoritative for registered-field snapshots.
async function fetchApi(kind, target, extra = {}) {
  if (MOCK_V2 && kind === 'dashboard') return fetch('dev/mock_v2.json', { cache: 'no-store' });
  if (MOCK_V2 && kind === 'status') {
    return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
  }
  const options = state.live ? { cache: 'no-store' } : {};
  if (STATIC_MODE && (LIVE_API || (state.live && LIVE_PIPELINE_API))) {
    return fetch(remoteUrl(kind, target, extra), options);
  }
  return fetch(apiUrl(kind, target, extra), options);
}

function startActionProgress(message) {
  const started = performance.now();
  let current = message;
  const renderTime = () => {
    setText('action-time', `${((performance.now() - started) / 1000).toFixed(1)} s`);
  };
  const timer = window.setInterval(renderTime, 250);
  setText('action-message', current);
  renderTime();
  return {
    update(next) {
      current = next;
      setText('action-message', current);
      renderTime();
    },
    stop() {
      window.clearInterval(timer);
      setText('action-time', '');
    },
  };
}

function formatTimestamp(value) {
  if (!value) return 'unknown time';
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? String(value) : parsed.toLocaleString();
}

let cloudRefreshPollTimer = null;
let cloudRefreshRequestedAt = null;
let cloudRefreshPollStartedAt = null;   // B8: when we began polling for this run
let cloudRefreshSubmitting = false;
let latestCloudRefreshStatus = {};

// B8: stop polling after this many milliseconds even if the job never starts.
const CLOUD_REFRESH_WAIT_TIMEOUT_MS = 5 * 60 * 1000;  // 5 minutes
// Poll quickly while a refresh is running, slowly otherwise so a scheduled
// 12-hour run that starts while the page is open still shows up.
const CLOUD_REFRESH_ACTIVE_POLL_MS = 5000;
const CLOUD_REFRESH_IDLE_POLL_MS = 60 * 1000;
// The scheduler fires every 12 h and a run publishes at its end, so a
// snapshot older than 12 h + 2 h of slack means a scheduled run was missed.
const CLOUD_SNAPSHOT_OVERDUE_MS = 14 * 60 * 60 * 1000;
let cloudSnapshotSeenAt = null;   // published_at first seen by this page

function cloudRefreshUrl(kind) {
  // Status reads and the (fast) trigger go to the snapshot service. The live
  // pipeline service runs one request at a time, so polling it would queue
  // behind any IRSA fetch in progress.
  const base = STATIC_MODE
    ? (LIVE_API || LIVE_PIPELINE_API)
    : `${API_BASE}/api`;
  return base ? `${base}/${kind}` : null;
}

function scheduleCloudRefreshPoll(delay = CLOUD_REFRESH_ACTIVE_POLL_MS) {
  if (cloudRefreshPollTimer) window.clearTimeout(cloudRefreshPollTimer);
  cloudRefreshPollTimer = window.setTimeout(updateCloudRefreshStatus, delay);
}

function formatAge(ms) {
  if (!Number.isFinite(ms) || ms < 0) return '';
  const minutes = Math.round(ms / 60000);
  if (minutes < 1) return 'just now';
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  return rest && hours < 10 ? `${hours} h ${rest} min ago` : `${hours} h ago`;
}

function irsaCheckText(check) {
  const when = formatTimestamp(check.checked_at);
  const images = `${check.irsa_rows} image${check.irsa_rows === 1 ? '' : 's'}`;
  if (check.reused_snapshot) {
    return `IRSA checked ${when}: same ${images} the snapshot processed, ` +
      `so its full result (all epochs and bands, processed ${formatTimestamp(
        check.snapshot_processed_at)}) is shown`;
  }
  if (check.new_since_snapshot) {
    return `IRSA checked ${when}: ${images}, including new ones since the snapshot; processed fresh now`;
  }
  return `IRSA checked ${when}: ${images}; processed fresh now`;
}

function fieldLabel(name) {
  const option = [...($('target-select')?.options || [])]
    .find((o) => o.value === name);
  return (option && option.textContent.trim()) || name.replace(/_/g, ' ');
}

const FIELD_STATE_TEXT = {
  queued: 'queued',
  checking: 'checking IRSA now',
  updated: 'new SPHEREx data, reprocessed',
  unchanged: 'no new SPHEREx data',
  retained: 'new data unusable, previous snapshot kept',
  failed: 'failed, previous snapshot kept',
};

function renderCloudFieldBoard(status, running) {
  const board = $('cloud-field-board');
  const grid = $('cloud-field-grid');
  if (!board || !grid) return;
  const states = status.field_states && typeof status.field_states === 'object'
    ? status.field_states : {};
  const names = Object.keys(states);
  board.hidden = names.length === 0;
  if (!names.length) return;
  setText('cloud-field-caption', running
    ? 'Per-field progress (this run)'
    : 'Per-field result of the latest run');
  grid.replaceChildren(...names.map((name) => {
    const fieldState = states[name];
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'field-cell';
    button.dataset.state = fieldState;
    button.dataset.target = name;
    const label = fieldLabel(name);
    button.textContent = label;
    const description = `${label}: ${FIELD_STATE_TEXT[fieldState] || fieldState}`;
    button.title = description;
    button.setAttribute('aria-label', `${description}. Open this field.`);
    if (name === $('target-select')?.value) button.setAttribute('aria-current', 'true');
    item.append(button);
    return item;
  }));
}

function renderCloudFreshness(status, running) {
  const badge = $('cloud-freshness');
  if (!badge) return;
  const total = Number(status.total_targets) || 18;
  const completed = Number(status.completed_targets) || 0;
  const publishedMs = Date.parse(status.snapshot_published_at || '');
  const age = Date.now() - publishedMs;
  let state = 'unknown';
  let text = 'no snapshot';
  if (status.status === 'offline') {
    state = 'offline';
    text = deviceOffline() ? 'offline' : 'server down';
  } else if (running || status.awaiting_requested_run) {
    state = 'refreshing';
    text = running ? `refreshing ${completed}/${total}` : 'starting refresh';
  } else if (Number.isFinite(publishedMs)) {
    state = age > CLOUD_SNAPSHOT_OVERDUE_MS ? 'overdue' : 'fresh';
    text = state === 'overdue' ? 'overdue' : 'fresh';
  }
  badge.dataset.state = state;
  badge.textContent = text;
  badge.title = state === 'overdue'
    ? 'The published snapshot is older than one 12-hour cycle plus 2 h; a scheduled run was missed or failed.'
    : (state === 'offline'
      ? (deviceOffline()
        ? 'This device is offline: showing the copy saved on this device.'
        : 'The SPHEREx-Lens server is not answering (your internet is fine): showing the copy saved on this device.')
      : '');

  const progress = $('cloud-refresh-progress');
  if (progress) {
    progress.hidden = !running;
    progress.setAttribute('aria-valuemax', String(total));
    progress.setAttribute('aria-valuenow', String(completed));
    const bar = progress.querySelector('.refresh-progress-bar');
    if (bar) bar.style.width = `${Math.min(100, (completed / total) * 100)}%`;
  }

  const next = Date.parse(status.next_scheduled_at || '');
  setText('cloud-next-refresh', Number.isFinite(next)
    ? `Automatic IRSA refresh every 12 h · next ${formatTimestamp(status.next_scheduled_at)}`
    : 'Automatic IRSA refresh every 12 h.');
}

function showCloudRefreshState(status) {
  latestCloudRefreshStatus = status;
  const panel = document.querySelector('.cloud-refresh-panel');
  const form = $('cloud-refresh-form');
  const button = $('btn-cloud-refresh');
  const available = !!status.manual_refresh_available;
  const running = status.status === 'running';
  const connected = status.status !== 'unavailable'
    || available || !!status.snapshot_published_at;
  if (panel) panel.hidden = !connected;
  if (form) form.hidden = !available;
  if (button) button.disabled = !available || running || cloudRefreshSubmitting;
  const statusElement = $('cloud-refresh-status');
  if (statusElement) {
    statusElement.dataset.state = status.awaiting_requested_run
      ? 'waiting'
      : (running ? 'running'
        : (status.status === 'succeeded' || status.status === 'failed'
          ? status.status : 'ready'));
  }

  const publishedMs = Date.parse(status.snapshot_published_at || '');
  setText('cloud-snapshot-time', Number.isFinite(publishedMs)
    ? `Published ${formatTimestamp(status.snapshot_published_at)} · ${formatAge(Date.now() - publishedMs)}`
    : 'No Cloud snapshot has been published yet.');
  renderCloudFreshness(status, running);
  renderCloudFieldBoard(status, running);

  const completed = Number(status.completed_targets) || 0;
  const total = Number(status.total_targets) || 18;
  const updated = Number(status.updated_count) || 0;
  const unchanged = Number(status.unchanged_count) || 0;
  const failed = Number(status.failed_count) || 0;
  if (status.status === 'offline') {
    setText('cloud-refresh-status',
      'Offline \u00b7 showing the snapshot saved on this device. ' +
      'Refresh status and IRSA fetches resume automatically when the connection returns.');
  } else if (running) {
    const field = status.current_target
      ? ` · checking ${fieldLabel(status.current_target)} (${status.current_target_index}/${total})`
      : '';
    setText('cloud-refresh-status',
      `Refresh running: ${completed}/${total} complete${field} · ` +
      `${updated} updated · ${unchanged} unchanged · ${failed} failed.`);
  } else if (status.awaiting_requested_run) {
    setText('cloud-refresh-status',
      'Refresh accepted · waiting for the Cloud Run worker to report progress…');
  } else if (status.status === 'succeeded') {
    setText('cloud-refresh-status',
      `Latest refresh published ${formatTimestamp(
        status.published_at || status.completed_at)} · ` +
      `${updated} updated · ${unchanged} unchanged` +
      (failed ? ` · ${failed} failed (previous data kept).` : '.'));
  } else if (status.status === 'failed') {
    const field = status.failed_target ? ` at ${status.failed_target}` : '';
    const reason = status.error_code ? ` (${status.error_code})` : '';
    setText('cloud-refresh-status',
      `Latest refresh failed${field}${reason}; the published snapshot remains available.`);
  } else if (!available) {
    setText('cloud-refresh-status',
      status.status === 'unavailable'
        ? 'Cloud refresh status is unavailable on this API.'
        : 'Operator refresh is not configured on this API.');
  } else {
    setText('cloud-refresh-status',
      'Ready · refresh all 18 registered fields and publish only after validation.');
  }
}

async function updateCloudRefreshStatus() {
  cloudRefreshPollTimer = null;
  const url = cloudRefreshUrl('refresh-status');
  if (!url) {
    showCloudRefreshState({ status: 'unavailable' });
    return;
  }
  try {
    const response = await fetch(url, { cache: 'no-store' });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const status = await response.json();
    rememberRefreshStatus(status);
    if (offline.mode === 'offline') syncOfflineCopy();   // the connection is back
    const isNewAttempt = cloudRefreshRequestedAt
      && status.started_at
      && Date.parse(status.started_at) >= Date.parse(cloudRefreshRequestedAt);
    showCloudRefreshState({
      ...status,
      awaiting_requested_run: !!cloudRefreshRequestedAt && !isNewAttempt,
    });
    // A newer snapshot than the one this page loaded -- from the operator's
    // request or from the 12-hour schedule -- reloads the published views.
    const published = status.snapshot_published_at || null;
    const newSnapshot = !!published && !!cloudSnapshotSeenAt
      && published !== cloudSnapshotSeenAt;
    if (published) cloudSnapshotSeenAt = published;
    if ((isNewAttempt && status.status === 'succeeded') || newSnapshot) {
      cloudRefreshRequestedAt = null;
      cloudRefreshPollStartedAt = null;
      if (offline.supported) {
        // Views read the saved copy: update it first (only changed files are
        // downloaded); it then refreshes the views that changed.
        await syncOfflineCopy();
      } else {
        await loadMosaic(true);
        draw();
        if (!state.live) await refreshPublishedView();
      }
      scheduleCloudRefreshPoll(CLOUD_REFRESH_IDLE_POLL_MS);
      return;
    }
    if (isNewAttempt && status.status === 'failed') {
      cloudRefreshRequestedAt = null;
      cloudRefreshPollStartedAt = null;
    }
    if (status.status === 'running' || cloudRefreshRequestedAt) {
      // B8: stop polling if we have been waiting too long without a new run.
      if (cloudRefreshRequestedAt && cloudRefreshPollStartedAt) {
        const waited = Date.now() - Date.parse(cloudRefreshPollStartedAt);
        if (waited > CLOUD_REFRESH_WAIT_TIMEOUT_MS) {
          cloudRefreshRequestedAt = null;
          cloudRefreshPollStartedAt = null;
          setText('cloud-refresh-status',
            'The refresh job did not start within 5 minutes. ' +
            'The lock may still be held by a previous run. Try again later.');
          const statusElement = $('cloud-refresh-status');
          if (statusElement) statusElement.dataset.state = 'failed';
          scheduleCloudRefreshPoll(CLOUD_REFRESH_IDLE_POLL_MS);
          return;
        }
      }
      scheduleCloudRefreshPoll();
    } else if (status.status !== 'unavailable') {
      scheduleCloudRefreshPoll(CLOUD_REFRESH_IDLE_POLL_MS);
    }
  } catch (error) {
    if (offline.supported && offline.mode === 'offline') {
      showCloudRefreshState(offlineStatusForPanel());
      scheduleCloudRefreshPoll(CLOUD_REFRESH_IDLE_POLL_MS);
      return;
    }
    // A failure while online may mean the connection just dropped: check.
    if (offline.supported && offline.mode === 'online') syncOfflineCopy();
    setText('cloud-refresh-status',
      `Refresh status unavailable: ${error.message}`);
    const statusElement = $('cloud-refresh-status');
    if (statusElement) statusElement.dataset.state = 'failed';
    scheduleCloudRefreshPoll(cloudRefreshRequestedAt
      ? CLOUD_REFRESH_ACTIVE_POLL_MS : CLOUD_REFRESH_IDLE_POLL_MS);
  }
}

async function requestCloudRefresh(event) {
  event.preventDefault();
  const input = $('cloud-refresh-token');
  const button = $('btn-cloud-refresh');
  const token = input.value;
  if (!token) {
    setText('cloud-refresh-status', 'Enter the operator token to continue.');
    input.focus();
    return;
  }
  const url = cloudRefreshUrl('refresh');
  if (!url) {
    setText('cloud-refresh-status',
      'Refresh requires a connected Cloud API.');
    return;
  }

  cloudRefreshSubmitting = true;
  if (button) button.disabled = true;
  setText('cloud-refresh-status', 'Sending the authorized refresh request…');
  try {
    const response = await fetch(url, {
      method: 'POST',
      cache: 'no-store',
      credentials: 'omit',
      redirect: 'error',
      headers: { 'X-Refresh-Token': token },
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(result.detail || result.error || `HTTP ${response.status}`);
    }
    cloudRefreshRequestedAt = result.accepted_at || new Date().toISOString();
    cloudRefreshPollStartedAt = new Date().toISOString();  // B8: start the timeout clock
    await updateCloudRefreshStatus();
  } catch (error) {
    setText('cloud-refresh-status', `Refresh request failed: ${error.message}`);
    const statusElement = $('cloud-refresh-status');
    if (statusElement) statusElement.dataset.state = 'failed';
  } finally {
    input.value = '';
    cloudRefreshSubmitting = false;
    if (button) {
      button.disabled = !latestCloudRefreshStatus.manual_refresh_available
        || latestCloudRefreshStatus.status === 'running';
    }
  }
}

// Two different situations used to be both called "offline": the visitor's
// own internet being down, and the SPHEREx-Lens server not answering (as in
// the 2026-11-14 outage).  The browser knows which one it is.
function deviceOffline() {
  return typeof navigator !== 'undefined' && navigator.onLine === false;
}

function offlineWhy() {
  return deviceOffline() ? 'This device is offline' : 'The server is not answering';
}

// ------------------------------------------------------------ offline copy
//
// The browser keeps a complete copy of the latest Cloud snapshot so the site
// still works without internet (sw.js serves it). Kept in sync like the cloud
// publishes: /api/snapshot-index names every immutable object; only objects
// this device has not saved are downloaded, each one is checked against the
// X-Snapshot-Object header, and the new copy is switched on in one step only
// after every file has arrived. The previous copy stays in use until then.

const OFFLINE_DATA_CACHE = 'spx-data-v1';            // same names as sw.js
const OFFLINE_META_URL = '/__spx/meta';
const OFFLINE_LAST_STATUS_URL = '/__spx/last-refresh-status';
// Historical dashboard frames are verified immutable objects kept by sw.js;
// a latest-snapshot sync must not evict them.
const OFFLINE_HISTORY_PREFIX = '/__spx/obj/history-dashboard/';
const OFFLINE_INDEX_TIMEOUT_MS = 30000;   // long enough for a Cloud Run cold start
const OFFLINE_SLOW_MS = 4000;             // after this, say "still connecting"
const OFFLINE_RETRY_MS = 30000;           // reconnect probe while offline
const OFFLINE_PARALLEL = 3;
// The snapshot API allows 30 dashboard and 30 recovery reads per minute per
// visitor; background saving stays well under that so clicks never hit it.
const OFFLINE_PACED_MS = { dashboard: 3500, recovery: 3500 };

const offline = {
  supported: false,
  mode: 'checking',        // checking | online | offline
  meta: null,              // the switched-on saved copy
  lastStatus: null,        // last refresh-status seen online
  syncing: null,
  saved: 0,
  total: 0,
  note: '',
  retryTimer: null,
  slowTimer: null,
};

function offlineBase() {
  const base = STATIC_MODE ? LIVE_API : `${API_BASE}/api`;
  if (!base) return null;
  try {
    // Only same-origin APIs: the service worker and header checks need it.
    return new URL(base, window.location.href).origin === window.location.origin
      ? base : null;
  } catch {
    return null;
  }
}

function offlineObjectKey(kind, object) {
  return `/__spx/obj/${kind}/${encodeURIComponent(object)}`;
}

function offlineStatusKey(field, manifest) {
  return `/__spx/obj/status/${encodeURIComponent(field)}/${encodeURIComponent(manifest)}`;
}

async function offlineCache() {
  return caches.open(OFFLINE_DATA_CACHE);
}

async function offlineReadJson(url) {
  try {
    const response = await (await offlineCache()).match(url);
    return response ? await response.json() : null;
  } catch {
    return null;
  }
}

async function offlineWriteJson(url, value) {
  await (await offlineCache()).put(url, new Response(JSON.stringify(value), {
    headers: { 'Content-Type': 'application/json' },
  }));
}

function offlineSleep(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

function offlineSavedText() {
  const meta = offline.meta;
  if (!meta) return '';
  return `${meta.fields} fields, saved ${formatTimestamp(meta.saved_at)}`;
}

function renderOfflineCopy() {
  const line = $('offline-copy-status');
  if (!line) return;
  line.hidden = !offline.supported;
  if (!offline.supported) return;
  let text;
  if (offline.mode === 'offline') {
    text = offline.meta
      ? `${offlineWhy()} · showing the copy saved on this device (${offlineSavedText()}). ` +
        'Retrying automatically.'
      : `${offlineWhy()}, and no copy is saved on this device yet. ` +
        'Open the site once while it works to save one.';
  } else if (offline.syncing && offline.total) {
    text = `Saving offline copy on this device: ${offline.saved}/${offline.total} files…`;
  } else if (offline.note) {
    text = offline.note;
  } else if (offline.mode === 'checking') {
    text = offline.meta
      ? `Showing the copy saved on this device (${offlineSavedText()}) · checking for a newer snapshot…`
      : 'Checking the Cloud snapshot…';
  } else {
    text = offline.meta
      ? `Offline copy on this device: up to date (${offlineSavedText()}).`
      : 'Offline copy not saved yet.';
  }
  line.textContent = text;
  line.dataset.state = offline.mode;
}

function offlineStatusForPanel() {
  const last = offline.lastStatus || {};
  return {
    ...last,
    status: 'offline',
    manual_refresh_available: false,
    snapshot_published_at: offline.meta?.published_at || last.snapshot_published_at || null,
  };
}

function scheduleOfflineRetry() {
  if (offline.retryTimer) window.clearTimeout(offline.retryTimer);
  offline.retryTimer = window.setTimeout(() => {
    offline.retryTimer = null;
    syncOfflineCopy();
  }, OFFLINE_RETRY_MS);
}

function setOfflineMode(mode) {
  const was = offline.mode;
  offline.mode = mode;
  document.body.classList.toggle('is-offline', mode === 'offline');
  if (mode === 'offline') {
    stopSnapshotPlayback();
    if (state.live) {
      // Fresh IRSA fetches cannot work offline: fall back to the saved copy.
      state.live = false;
      const toggle = $('tog-live');
      if (toggle) toggle.checked = false;
      stopLiveSky();
      if (state.viewMode === 'sky') loadMosaic(false).then(draw);
      else if (!state.pipelineRunning) runPipeline();
    }
    showCloudRefreshState(offlineStatusForPanel());
    scheduleOfflineRetry();
  }
  syncBackendUi();
  renderOfflineCopy();
  if (was === 'offline' && mode === 'online') {
    // Back online: refresh the panel now instead of at the next idle poll.
    scheduleCloudRefreshPoll(0);
    if (!state.live) loadSnapshotHistory($('target-select').value,
      { keepSelection: true });
  }
}

async function offlineFetchIndex() {
  const controller = new AbortController();
  const abort = window.setTimeout(() => controller.abort(), OFFLINE_INDEX_TIMEOUT_MS);
  offline.slowTimer = window.setTimeout(() => {
    if (offline.mode !== 'online') {
      offline.note = 'Still connecting to the Cloud snapshot (it may be waking up)…';
      renderOfflineCopy();
    }
  }, OFFLINE_SLOW_MS);
  try {
    return await fetch(`${offlineBase()}/snapshot-index`, {
      cache: 'no-store', signal: controller.signal,
    });
  } finally {
    window.clearTimeout(abort);
    window.clearTimeout(offline.slowTimer);
  }
}

function offlinePlan(index) {
  const base = offlineBase();
  const current = $('target-select')?.value;
  const items = [];
  const query = (target) => (target ? `?target=${encodeURIComponent(target)}` : '');
  const add = (kind, target, object) => {
    if (!object) return;               // the cloud has no such object either
    items.push({
      slot: target ? `${kind}:${target}` : kind, kind, target, object,
      key: offlineObjectKey(kind, object),
      url: `${base}/${kind}${query(target)}`,
    });
  };
  add('targets', null, index.targets_object);
  add('mosaic', null, index.mosaic);
  Object.entries(index.fields || {}).forEach(([field, objects]) => {
    items.push({
      slot: `status:${field}`, kind: 'status', target: field, manifest: index.manifest,
      key: offlineStatusKey(field, index.manifest),
      url: `${base}/status${query(field)}`,
    });
    add('dashboard', field, objects.dashboard);
    add('recovery', field, objects.recovery);
  });
  // The field on screen first, then the small shared files, then the rest.
  const rank = (item) => (item.target === current ? 0 : (item.target ? 2 : 1));
  return items.map((item, i) => [item, i])
    .sort((a, b) => rank(a[0]) - rank(b[0]) || a[1] - b[1])
    .map(([item]) => item);
}

class OfflineSnapshotChanged extends Error {}
class OfflineUnsupported extends Error {}

async function offlineDownload(cache, item, pacer) {
  for (let attempt = 0; ; attempt += 1) {
    await pacer(item.kind);
    let response;
    try {
      response = await fetch(item.url, { cache: 'no-store', headers: { 'X-SPX-Sync': '1' } });
    } catch (error) {
      if (attempt >= 2) throw error;               // connection lost
      await offlineSleep(1500 * (attempt + 1));
      continue;
    }
    if (response.status === 429 && attempt < 6) {  // shared lab address: wait it out
      const wait = Number(response.headers.get('Retry-After')) || 20;
      await offlineSleep(Math.min(60, wait) * 1000);
      continue;
    }
    if (response.status >= 500 && attempt < 2) {
      await offlineSleep(1500 * (attempt + 1));
      continue;
    }
    if (!response.ok) throw new Error(`HTTP ${response.status} for ${item.slot}`);
    const object = response.headers.get('X-Snapshot-Object');
    const manifest = response.headers.get('X-Snapshot-Manifest');
    if (item.object ? !object : !manifest) {
      throw new OfflineUnsupported('this API does not label snapshot objects');
    }
    if (item.object ? object !== item.object : manifest !== item.manifest) {
      throw new OfflineSnapshotChanged('a new snapshot was published during the download');
    }
    const text = await response.text();
    JSON.parse(text);                              // complete JSON only
    await cache.put(item.key, new Response(text, {
      status: 200,
      headers: {
        'Content-Type': 'application/json',
        'X-Snapshot-Object': object || '',
        'X-Snapshot-Manifest': manifest || '',
        'X-SPX-Saved-At': new Date().toISOString(),
      },
    }));
    return;
  }
}

function offlinePacer() {
  const nextStart = {};
  return async (kind) => {
    const spacing = OFFLINE_PACED_MS[kind];
    if (!spacing) return;
    const now = Date.now();
    const start = Math.max(now, nextStart[kind] || 0);
    nextStart[kind] = start + spacing;
    if (start > now) await offlineSleep(start - now);
  };
}

async function offlineSaveAll(index) {
  const cache = await offlineCache();
  const plan = offlinePlan(index);
  const missing = [];
  for (const item of plan) {
    if (!(await cache.match(item.key))) missing.push(item);
  }
  offline.total = plan.length;
  offline.saved = plan.length - missing.length;
  renderOfflineCopy();
  const pacer = offlinePacer();
  let next = 0;
  let failure = null;
  const worker = async () => {
    while (!failure && next < missing.length) {
      const item = missing[next];
      next += 1;
      try {
        await offlineDownload(cache, item, pacer);
        offline.saved += 1;
        renderOfflineCopy();
      } catch (error) {
        failure = failure || error;
      }
    }
  };
  await Promise.all(Array.from({ length: OFFLINE_PARALLEL }, worker));
  if (failure) throw failure;

  // Switch on only a complete copy.
  for (const item of plan) {
    if (!(await cache.match(item.key))) throw new Error(`${item.slot} is missing`);
  }
  const meta = {
    manifest: index.manifest,
    published_at: index.published_at,
    saved_at: new Date().toISOString(),
    fields: Object.keys(index.fields || {}).length,
    keys: Object.fromEntries(plan.map((item) => [item.slot, item.key])),
  };
  await offlineWriteJson(OFFLINE_META_URL, meta);

  // Only now remove objects the new copy no longer uses.
  const keep = new Set(plan.map((item) => new URL(item.key, window.location.origin).href));
  const stored = await cache.keys();
  await Promise.all(stored
    .filter((request) => new URL(request.url).pathname.startsWith('/__spx/obj/')
      && !new URL(request.url).pathname.startsWith(OFFLINE_HISTORY_PREFIX)
      && !keep.has(request.url))
    .map((request) => cache.delete(request)));
  return meta;
}

async function offlineSyncOnce() {
  const previous = offline.meta;
  for (let round = 0; round < 3; round += 1) {
    let response;
    try {
      response = await offlineFetchIndex();
    } catch (error) {
      offline.note = '';
      setOfflineMode('offline');
      return { changed: false };
    }
    if (response.status === 404) {
      // This API predates the offline copy: never serve a copy it cannot update.
      await (await offlineCache()).delete(OFFLINE_META_URL);
      offline.meta = null;
      offline.supported = false;
      setOfflineMode('online');
      return { changed: false };
    }
    if (!response.ok) {
      offline.note = `Cloud snapshot unavailable right now (HTTP ${response.status})` +
        (offline.meta ? '; the copy saved on this device is shown.' : '.');
      setOfflineMode('online');
      scheduleOfflineRetry();
      return { changed: false };
    }
    const index = await response.json();
    offline.note = '';
    setOfflineMode('online');
    if (offline.meta && offline.meta.manifest === index.manifest) {
      renderOfflineCopy();
      return { changed: false };
    }
    try {
      const meta = await offlineSaveAll(index);
      offline.meta = meta;
      offline.total = 0;
      if (navigator.storage && navigator.storage.persist) {
        navigator.storage.persist().catch(() => {});
      }
      const changedSlots = new Set(Object.keys(meta.keys)
        .filter((slot) => !previous || previous.keys[slot] !== meta.keys[slot]));
      offline.note = previous
        ? `Offline copy updated to the snapshot published ${formatTimestamp(meta.published_at)}.`
        : '';
      renderOfflineCopy();
      return { changed: !!previous, changedSlots };
    } catch (error) {
      offline.total = 0;
      if (error instanceof OfflineSnapshotChanged) continue;   // start again
      if (error instanceof OfflineUnsupported) {
        offline.supported = false;
        renderOfflineCopy();
        return { changed: false };
      }
      const quota = error && error.name === 'QuotaExceededError';
      offline.note = quota
        ? 'Not enough browser storage for an offline copy (about 45 MB is needed).'
        : `Saving the offline copy stopped (${error.message}); ` +
          (previous ? 'the previous copy is kept. ' : '') +
          'Files already saved are reused next time.';
      renderOfflineCopy();
      if (error instanceof TypeError) setOfflineMode('offline');   // network gone
      else scheduleOfflineRetry();
      return { changed: false };
    }
  }
  offline.note = 'The Cloud snapshot kept changing during the download; retrying shortly.';
  renderOfflineCopy();
  scheduleOfflineRetry();
  return { changed: false };
}

async function waitForPipeline() {
  while (state.pipelineRunning) await offlineSleep(200);
}

// Show a newly saved snapshot without resetting views that did not change.
function snapshotViewIsHistorical() {
  return !!state.snapshotHistory.selected;
}

async function refreshPublishedView() {
  const target = $('target-select').value;
  if (snapshotViewIsHistorical() && !state.live) {
    return loadSnapshotHistory(target, { keepSelection: true });
  }
  return runPipeline();
}

async function applyOfflineUpdate(result) {
  if (!result || !result.changed || state.live) return;
  const slots = result.changedSlots || new Set();
  const current = $('target-select')?.value;
  if (slots.has('targets')) await loadTargets();
  if (slots.has('mosaic') && state.mosaic) {
    await loadMosaic(true);
    draw();
  }
  if (slots.has(`dashboard:${current}`) || slots.has(`status:${current}`)) {
    await waitForPipeline();
    await refreshPublishedView();
  }
}

function syncOfflineCopy() {
  if (!offline.supported) return Promise.resolve({ changed: false });
  if (offline.syncing) return offline.syncing;
  const run = () => offlineSyncOnce().then(async (result) => {
    await applyOfflineUpdate(result);
    return result;
  });
  offline.syncing = (navigator.locks
    ? navigator.locks.request('spx-offline-sync', run)   // one tab at a time
    : run())
    .catch((error) => {
      console.warn('offline copy sync failed', error);
      return { changed: false };
    })
    .finally(() => {
      offline.syncing = null;
      renderOfflineCopy();
    });
  return offline.syncing;
}

async function startOfflineCopy() {
  offline.supported = !!(window.isSecureContext && 'caches' in window
    && 'serviceWorker' in navigator && offlineBase());
  if (!offline.supported) return;
  navigator.serviceWorker.register('sw.js').catch((error) => {
    console.warn('offline copy unavailable: service worker not registered', error);
  });
  [offline.meta, offline.lastStatus] = await Promise.all([
    offlineReadJson(OFFLINE_META_URL), offlineReadJson(OFFLINE_LAST_STATUS_URL)]);
  window.addEventListener('online', () => syncOfflineCopy());
  window.addEventListener('offline', () => setOfflineMode('offline'));
  if (navigator.onLine === false) setOfflineMode('offline');
  renderOfflineCopy();
}

function rememberRefreshStatus(status) {
  if (!offline.supported) return;
  offline.lastStatus = status;
  offlineWriteJson(OFFLINE_LAST_STATUS_URL, status).catch(() => {});
}

// --------------------------------------------------------- research history
//
// Every result a researcher fetches -- custom fields, fresh IRSA runs of the
// registered fields, live recovery grids -- is saved on this device exactly as
// received (IndexedDB), so it can be found again by name or coordinates and
// reopened without internet. Entries (small) and payloads (MBs) are stored
// separately so listing never loads the payloads.

const HISTORY_DB = 'spx-history';
const HISTORY_LIMIT_BYTES = 200 * 1024 * 1024;
const HISTORY_MATCH_ARCSEC = 1;
const HISTORY_FORMAT = 'spherexlens-history';
const HISTORY_KINDS = { field: 'custom field', fresh: 'fresh IRSA', recovery: 'recovery' };

const researchHistory = {
  db: null,
  entries: [],
  filter: '',
  note: '',
};

function historyOpen() {
  if (researchHistory.db) return Promise.resolve(researchHistory.db);
  if (!('indexedDB' in window)) return Promise.reject(new Error('IndexedDB unavailable'));
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(HISTORY_DB, 1);
    request.onupgradeneeded = () => {
      const db = request.result;
      const entries = db.createObjectStore('entries', { keyPath: 'id' });
      entries.createIndex('key', 'key', { unique: false });
      db.createObjectStore('payloads', { keyPath: 'id' });
    };
    request.onsuccess = () => { researchHistory.db = request.result; resolve(researchHistory.db); };
    request.onerror = () => reject(request.error);
  });
}

function historyTx(stores, mode, work) {
  return historyOpen().then((db) => new Promise((resolve, reject) => {
    const tx = db.transaction(stores, mode);
    let result;
    Promise.resolve(work(tx)).then((value) => { result = value; }, reject);
    tx.oncomplete = () => resolve(result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error('history transaction aborted'));
  }));
}

function idbRequest(request) {
  return new Promise((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function historyKey(kind, target, ra, dec, params) {
  if (kind === 'field') {
    return ['field', Number(ra).toFixed(5), Number(dec).toFixed(5),
      params.slots ?? '', params.size ?? '', params.epochs ?? ''].join('|');
  }
  return `${kind}|${target}`;
}

function historySeparationArcsec(ra1, dec1, ra2, dec2) {
  const rad = Math.PI / 180;
  const dRa = ((ra1 - ra2 + 540) % 360 - 180) * Math.cos(((dec1 + dec2) / 2) * rad);
  return Math.hypot(dRa, dec1 - dec2) * 3600;
}

async function historyRefresh() {
  try {
    researchHistory.entries = await historyTx(['entries'], 'readonly',
      (tx) => idbRequest(tx.objectStore('entries').getAll()));
    researchHistory.entries.sort((a, b) => String(b.saved_at).localeCompare(String(a.saved_at)));
  } catch (error) {
    researchHistory.entries = [];
    researchHistory.note = `History unavailable in this browser (${error.message}).`;
  }
  researchHistory.loaded = true;
  renderResearchHistory();
}

// Save one result. Replaces the previous unpinned result with the same key;
// pinned results are never replaced or removed automatically.
async function historySave({ kind, target, name, ra, dec, params = {}, data,
  irsaCheck = null }) {
  if (!data || typeof data !== 'object') return;
  try {
    const id = `${kind}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    const key = historyKey(kind, target, ra, dec, params);
    const stats = data.stats || {};
    const entry = {
      id, kind, key, target, name: name || data.common || target,
      ra: Number.isFinite(ra) ? ra : null,
      dec: Number.isFinite(dec) ? dec : null,
      params, saved_at: new Date().toISOString(), pinned: false,
      bytes: JSON.stringify(data).length,
      fingerprint: irsaCheck?.source_fingerprint || null,
      irsa_check: irsaCheck,
      summary: kind === 'recovery'
        ? { cells: (data.grid || []).length }
        : { detections: (data.detections || []).length,
          max_snr: stats.max_snr ?? null, exposures: stats.n_exposures ?? null },
    };
    await historyTx(['entries', 'payloads'], 'readwrite', async (tx) => {
      const entries = tx.objectStore('entries');
      const payloads = tx.objectStore('payloads');
      const same = await idbRequest(entries.index('key').getAll(key));
      same.filter((old) => !old.pinned).forEach((old) => {
        entries.delete(old.id);
        payloads.delete(old.id);
      });
      entries.put(entry);
      payloads.put({ id, data });
    });
    const removed = await historyEnforceLimit(id);
    researchHistory.note = removed
      ? `History is full (${fmt.bytes(HISTORY_LIMIT_BYTES)}): removed ${removed} oldest unpinned result(s).`
      : '';
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
    await historyRefresh();
  } catch (error) {
    researchHistory.note = error && error.name === 'QuotaExceededError'
      ? 'Not enough browser storage to save this result in History.'
      : `Could not save to History: ${error.message}`;
    renderResearchHistory();
  }
}

async function historyEnforceLimit(keepId) {
  const entries = await historyTx(['entries'], 'readonly',
    (tx) => idbRequest(tx.objectStore('entries').getAll()));
  let total = entries.reduce((sum, e) => sum + (e.bytes || 0), 0);
  const victims = [];
  entries.filter((e) => !e.pinned && e.id !== keepId)
    .sort((a, b) => String(a.saved_at).localeCompare(String(b.saved_at)))
    .forEach((e) => {
      if (total > HISTORY_LIMIT_BYTES) {
        victims.push(e.id);
        total -= e.bytes || 0;
      }
    });
  if (victims.length) {
    await historyTx(['entries', 'payloads'], 'readwrite', (tx) => {
      victims.forEach((id) => {
        tx.objectStore('entries').delete(id);
        tx.objectStore('payloads').delete(id);
      });
    });
  }
  return victims.length;
}

async function historyPayload(id) {
  const row = await historyTx(['payloads'], 'readonly',
    (tx) => idbRequest(tx.objectStore('payloads').get(id)));
  return row ? row.data : null;
}

async function historyUpdate(id, changes) {
  await historyTx(['entries'], 'readwrite', async (tx) => {
    const store = tx.objectStore('entries');
    const entry = await idbRequest(store.get(id));
    if (entry) store.put({ ...entry, ...changes });
  });
  await historyRefresh();
}

async function historyDelete(id) {
  await historyTx(['entries', 'payloads'], 'readwrite', (tx) => {
    tx.objectStore('entries').delete(id);
    tx.objectStore('payloads').delete(id);
  });
  await historyRefresh();
}

function historyFindField(ra, dec, params) {
  return researchHistory.entries.find((e) => e.kind === 'field'
    && Number.isFinite(e.ra) && Number.isFinite(e.dec)
    && String(e.params?.slots ?? '') === String(params.slots ?? '')
    && historySeparationArcsec(e.ra, e.dec, ra, dec) <= HISTORY_MATCH_ARCSEC) || null;
}

function historyMatches(entry, filter) {
  if (!filter) return true;
  const coords = filter.match(/^\s*(-?\d+(?:\.\d+)?)\s*[, ]\s*(-?\d+(?:\.\d+)?)\s*$/);
  if (coords && Number.isFinite(entry.ra)) {
    // "RA, Dec": anything within 0.1 degree (the cutout radius).
    return historySeparationArcsec(entry.ra, entry.dec,
      Number(coords[1]), Number(coords[2])) <= 360;
  }
  const text = `${entry.name} ${entry.target} ${HISTORY_KINDS[entry.kind]}`.toLowerCase();
  return text.includes(filter.toLowerCase());
}

function renderResearchHistory() {
  const list = $('history-list');
  if (!list) return;
  const badge = $('history-badge');
  if (badge) {
    badge.textContent = researchHistory.entries.length
      ? String(researchHistory.entries.length)
      : '';
  }
  const total = researchHistory.entries.reduce((sum, e) => sum + (e.bytes || 0), 0);
  setText('history-usage', researchHistory.entries.length
    ? `${researchHistory.entries.length} saved · ${fmt.bytes(total)} of ${fmt.bytes(HISTORY_LIMIT_BYTES)}`
    : '');
  const shown = researchHistory.entries.filter((e) => historyMatches(e, researchHistory.filter));
  list.replaceChildren(...shown.map((entry) => {
    const item = document.createElement('li');
    item.className = 'history-item';
    item.dataset.id = entry.id;
    const coords = Number.isFinite(entry.ra)
      ? `${entry.ra.toFixed(4)}, ${entry.dec.toFixed(4)}` : '';
    const summary = entry.kind === 'recovery'
      ? `${entry.summary?.cells ?? '?'} cells`
      : `${entry.summary?.detections ?? '?'} detections`;
    const title = document.createElement('div');
    title.className = 'history-title';
    title.textContent = `${entry.pinned ? '★ ' : ''}${entry.name}`;
    const meta = document.createElement('div');
    meta.className = 'history-meta';
    meta.textContent = [HISTORY_KINDS[entry.kind], coords, summary,
      formatTimestamp(entry.saved_at)].filter(Boolean).join(' · ');
    const actions = document.createElement('div');
    actions.className = 'history-actions-row';
    const button = (action, text, label) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.className = 'history-btn';
      b.dataset.action = action;
      b.textContent = text;
      b.setAttribute('aria-label', `${label}: ${entry.name}`);
      return b;
    };
    actions.append(
      button('open', 'Open', 'Open saved result'),
      button('pin', entry.pinned ? 'Unpin' : 'Pin', entry.pinned ? 'Unpin' : 'Pin'),
      button('delete', 'Delete', 'Delete saved result'));
    item.append(title, meta, actions);
    return item;
  }));
  const empty = $('history-empty');
  if (empty) {
    empty.hidden = shown.length > 0;
    empty.textContent = researchHistory.entries.length
      ? 'No saved result matches this search.'
      : 'Results you fetch from IRSA are saved here automatically, and open without internet.';
  }
  setText('history-note', researchHistory.note);
}

function renderRecoveryHistoryLabel(entry) {
  return `Saved recovery result from ${formatTimestamp(entry.saved_at)}`;
}

async function openHistoryEntry(entry) {
  const data = await historyPayload(entry.id);
  if (!data) {
    researchHistory.note = 'This saved result is missing its data; it was removed.';
    await historyDelete(entry.id);
    return false;
  }
  const sel = $('target-select');
  if (entry.kind === 'field' && ![...sel.options].some((o) => o.value === entry.target)) {
    const option = document.createElement('option');
    option.value = entry.target;
    option.textContent = `${entry.name} (${entry.ra.toFixed(2)}, ${entry.dec.toFixed(2)})`;
    sel.appendChild(option);
  }
  if ([...sel.options].some((o) => o.value === entry.target)) sel.value = entry.target;
  if (entry.kind === 'field') {
    state.fieldCoordinates = { ra: entry.ra, dec: entry.dec, name: entry.name };
    state.customFields[entry.target] = state.fieldCoordinates;
  }
  if (entry.kind === 'recovery') {
    const message = renderRecoveryResult(data, renderRecoveryHistoryLabel(entry));
    setText('action-message', message);
    return true;
  }
  if (state.viewMode === 'sky') switchView('field');
  await waitForPipeline();
  await runPipeline(data, null, entry);
  return true;
}

function historyExport() {
  return Promise.all(researchHistory.entries.map(async (entry) => ({
    ...entry, data: await historyPayload(entry.id),
  }))).then((entries) => {
    const file = {
      format: HISTORY_FORMAT, version: 1,
      exported_at: new Date().toISOString(),
      entries: entries.filter((e) => e.data),
    };
    const blob = new Blob([JSON.stringify(file)], { type: 'application/json' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = `spherexlens-history-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    researchHistory.note = `Exported ${file.entries.length} saved result(s).`;
    renderResearchHistory();
  });
}

function historyValidEntry(e) {
  if (!e || typeof e !== 'object' || !HISTORY_KINDS[e.kind]) return false;
  if (typeof e.id !== 'string' || typeof e.target !== 'string') return false;
  if (!e.data || typeof e.data !== 'object') return false;
  if (e.kind === 'recovery') return Array.isArray(e.data.grid);
  return Array.isArray(e.data.detections) && !!e.data.map
    && Number.isFinite(e.ra ?? e.data.ra ?? 0);
}

async function historyImport(file) {
  let parsed;
  try {
    parsed = JSON.parse(await file.text());
  } catch {
    researchHistory.note = 'Import failed: the file is not valid JSON.';
    renderResearchHistory();
    return;
  }
  if (!parsed || parsed.format !== HISTORY_FORMAT || !Array.isArray(parsed.entries)) {
    researchHistory.note = 'Import failed: this is not a SPHERExLens history file.';
    renderResearchHistory();
    return;
  }
  const valid = parsed.entries.filter(historyValidEntry);
  const known = new Set(researchHistory.entries.map((e) => e.id));
  const fresh = valid.filter((e) => !known.has(e.id));
  try {
    await historyTx(['entries', 'payloads'], 'readwrite', (tx) => {
      fresh.forEach(({ data, ...entry }) => {
        tx.objectStore('entries').put({
          ...entry,
          key: historyKey(entry.kind, entry.target, entry.ra, entry.dec, entry.params || {}),
          bytes: JSON.stringify(data).length,
        });
        tx.objectStore('payloads').put({ id: entry.id, data });
      });
    });
    const removed = await historyEnforceLimit(null);
    researchHistory.note = `Imported ${fresh.length} result(s)` +
      (valid.length - fresh.length ? `; ${valid.length - fresh.length} already saved` : '') +
      (parsed.entries.length - valid.length
        ? `; ${parsed.entries.length - valid.length} skipped (incomplete)` : '') +
      (removed ? `; removed ${removed} oldest unpinned to stay within the limit` : '') + '.';
  } catch (error) {
    researchHistory.note = `Import failed: ${error.message}`;
  }
  await historyRefresh();
}

function attachHistoryEvents() {
  const list = $('history-list');
  if (list) {
    list.addEventListener('click', async (event) => {
      const button = event.target.closest('button[data-action]');
      if (!button) return;
      const id = button.closest('.history-item')?.dataset.id;
      const entry = researchHistory.entries.find((e) => e.id === id);
      if (!entry) return;
      if (button.dataset.action === 'open') await openHistoryEntry(entry);
      if (button.dataset.action === 'pin') await historyUpdate(id, { pinned: !entry.pinned });
      if (button.dataset.action === 'delete') {
        if (entry.pinned && !window.confirm(`Delete the pinned result "${entry.name}"?`)) return;
        await historyDelete(id);
      }
    });
  }
  $('history-search')?.addEventListener('input', (event) => {
    researchHistory.filter = event.target.value.trim();
    renderResearchHistory();
  });
  $('history-export')?.addEventListener('click', () => historyExport());
  $('history-import')?.addEventListener('change', async (event) => {
    const file = event.target.files && event.target.files[0];
    if (file) await historyImport(file);
    event.target.value = '';
  });
}

// ------------------------------------------------- live service wake-up
// The live pipeline service scales to zero. A cheap request when someone
// starts typing coordinates (or reaches for the IRSA toggle) wakes it while
// they type, so the real request does not also wait for a cold start.
let liveWarmedAt = 0;
function warmLivePipeline() {
  if (!LIVE_PIPELINE_API || offline.mode === 'offline') return;
  if (Date.now() - liveWarmedAt < 4 * 60 * 1000) return;
  liveWarmedAt = Date.now();
  fetch(`${LIVE_PIPELINE_API}/targets`, { cache: 'no-store' }).catch(() => {});
}

function catalogSummary(dashboard) {
  const status = dashboard?.catalog_status || {};
  const parts = catalogCountEntries(dashboard).map(([key, count]) => (status[key] === 'unavailable'
    ? `${catalogLabel(key)} unavailable` : `${catalogLabel(key)} ${count ?? 0}`));
  return parts.length ? `catalogues: ${parts.join(' · ')}` : '';
}

function unavailableCatalogs(dashboard) {
  const status = dashboard?.catalog_status || {};
  return catalogCountEntries(dashboard)
    .filter(([key]) => status[key] === 'unavailable')
    .map(([key]) => catalogLabel(key));
}

async function unpackStreamResult(result) {
  if (result.encoding !== 'gzip-base64') return result.data;
  const binary = atob(result.data_packed);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return JSON.parse(await new Response(stream).text());
}

async function fetchProgressApi(kind, target, onProgress, extraParams = {}) {
  const base = STATIC_MODE
    ? (LIVE_PIPELINE_API || LIVE_API)
    : `${API_BASE}/api`;
  const params = new URLSearchParams(extraParams);
  if (target) params.set('target', target);
  // The final result arrives gzip-packed (about 5x smaller) when this
  // browser can unpack it; it unpacks to exactly the same JSON.
  if ('DecompressionStream' in window) params.set('result', 'gzip');
  const response = await fetch(`${base}/${kind}/stream?${params}`, {
    cache: 'no-store',
    headers: { Accept: 'text/event-stream' },
  });
  const contentType = response.headers.get('content-type') || '';
  if (response.status === 404 || !contentType.includes('text/event-stream')) {
    return { unsupported: true };
  }
  if (!response.ok || !response.body) {
    let detail = `HTTP ${response.status}`;
    try {
      const problem = await response.json();
      detail = [problem.error, problem.detail].filter(Boolean).join(' ') || detail;
    } catch (_) { /* non-JSON response */ }
    throw new Error(detail);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let result = null;
  try {
    while (!result) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() || '';
      for (const frame of frames) {
        const eventName = frame.match(/^event:\s*(.+)$/m)?.[1];
        const dataLine = frame.split(/\r?\n/)
          .find((line) => line.startsWith('data:'));
        if (!dataLine) continue;
        const payload = JSON.parse(dataLine.slice(5).trim());
        if (eventName === 'progress') onProgress(payload);
        if (eventName === 'result') result = payload;
      }
    }
  } finally {
    reader.releaseLock();
  }
  if (!result) throw new Error('The live progress stream ended before returning a result.');
  return {
    unsupported: false,
    ok: result.status >= 200 && result.status < 300,
    status: result.status,
    data: await unpackStreamResult(result),
    elapsedSeconds: result.elapsed_seconds,
  };
}

// ---------------------------------------------------------------- utilities

const $ = (id) => document.getElementById(id);
const show = (id) => $(id).classList.remove('hidden');
const hide = (id) => $(id).classList.add('hidden');
const setText = (id, text) => {
  const el = $(id);
  if (!el) return;
  if (id === 'map-hint') { renderMapHint(text); return; }
  el.textContent = text;
};

// The map info strip: same text as before, laid out as chips. " · " splits
// parts; a part with "; " becomes a stack of "label  date" lines. A lime tag
// in front names the active view (and layer) from the buttons themselves.
const DATE_RE = /\d{1,4}[/.\-]\d{1,2}[/.\-]\d{1,4}/;
function renderMapHint(text) {
  const el = $('map-hint');
  if (!el) return;
  const raw = String(text ?? '');
  el.dataset.text = raw;
  const clean = (b) => {
    if (!b) return '';
    // Layer buttons carry an expert and a plain label; use the one on screen.
    const mode = document.body.dataset.uimode === 'expert' ? 'expert' : 'public';
    const lbl = b.querySelector(`.lbl-${mode}`);
    return (lbl || b).textContent.replace(/\s+/g, ' ').trim();
  };
  const viewBtn = document.querySelector('#view-switch .seg.active');
  const isField = !viewBtn || viewBtn.dataset.view === 'field';
  const tagText = isField
    ? [clean(viewBtn), clean(document.querySelector('#layer-switch .seg.active'))].filter(Boolean).join(' · ')
    : clean(viewBtn);
  // P11 s11: chip roles and the current view, as attributes only (text unchanged)
  const layerBtn = document.querySelector('#layer-switch .seg.active');
  const viewKey = !isField ? 'allsky'
    : ({ image: 'coadd', zogy_image: 'difference', zogy_snr: 'significance' }[layerBtn && layerBtn.dataset.layer] || '');
  const viewAttr = viewKey ? ` data-view="${viewKey}"` : '';
  const roleOf = (part, i) => (/^scale\s/.test(part) ? 'scale'
    : /^(click|drag|press|hover|tap)\b/i.test(part) ? 'hint'
      : (i === 0 && isField && part.trim() ? 'target' : 'fact'));
  const tag = tagText ? `<span class="map-info-tag" data-role="view"${viewAttr}>${fmt.escape(tagText)}</span>` : '';
  const parts = raw.split(' · ');
  if (parts.length < 2) {
    const role = /^(click|drag|press|hover|tap)\b/i.test(raw) ? 'hint' : 'fact';
    el.innerHTML = `${tag}<span class="map-chip map-chip-plain" data-role="${role}">${fmt.escape(raw)}</span>`;
    return;
  }
  const chips = parts.map((part, i) => {
    if (part.includes('; ')) {
      const lines = part.split('; ').map((piece) => {
        const m = piece.match(DATE_RE);
        if (!m || m.index === 0) return `<span class="mi-line">${fmt.escape(piece)}</span>`;
        return `<span class="mi-k">${fmt.escape(piece.slice(0, m.index).trim())}</span>` +
          `<span class="mi-v">${fmt.escape(piece.slice(m.index))}</span>`;
      }).join('');
      return `<span class="map-chip map-chip-stack" data-role="fact">${lines}</span>`;
    }
    const strong = i === 0 && isField ? ' map-chip-strong' : '';
    const role = roleOf(part, i);
    return `<span class="map-chip${strong}" data-role="${role}"${role === 'scale' ? viewAttr : ''}>${fmt.escape(part)}</span>`;
  }).join('');
  el.innerHTML = tag + chips;
}

const fmt = {
  num(v, d = 2) { return (v === null || v === undefined || Number.isNaN(v)) ? '--' : Number(v).toFixed(d); },
  int(v) { return (v === null || v === undefined) ? '--' : String(v); },
  bytes(b) {
    if (!b) return '--';
    return b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.round(b / 1024)} KB`;
  },
  ra(deg) {
    if (deg === null || deg === undefined) return '--';
    const hours = deg / 15;
    const h = Math.floor(hours);
    const m = Math.floor((hours - h) * 60);
    const s = ((hours - h) * 60 - m) * 60;
    return `${String(h).padStart(2, '0')}h${String(m).padStart(2, '0')}m${s.toFixed(1)}s`;
  },
  dec(deg) {
    if (deg === null || deg === undefined) return '--';
    const sign = deg < 0 ? '-' : '+';
    const a = Math.abs(deg);
    const d = Math.floor(a);
    const m = Math.floor((a - d) * 60);
    const s = ((a - d) * 60 - m) * 60;
    return `${sign}${String(d).padStart(2, '0')}d${String(m).padStart(2, '0')}m${s.toFixed(0)}s`;
  },
  sexa(deg) { return `${this.ra(deg)} ${this.dec(deg)}`; },
  escape(s) {
    return String(s ?? '').replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  },
};

function ramp(stops) {
  // stops: [[t, [r,g,b]], ...] with t in 0..1
  const lut = new Uint8Array(256 * 3);
  for (let i = 0; i < 256; i++) {
    const t = i / 255;
    let a = stops[0], b = stops[stops.length - 1];
    for (let k = 0; k < stops.length - 1; k++) {
      if (t >= stops[k][0] && t <= stops[k + 1][0]) { a = stops[k]; b = stops[k + 1]; break; }
    }
    const span = (b[0] - a[0]) || 1;
    const f = Math.min(1, Math.max(0, (t - a[0]) / span));
    lut[i * 3] = Math.round(a[1][0] + (b[1][0] - a[1][0]) * f);
    lut[i * 3 + 1] = Math.round(a[1][1] + (b[1][1] - a[1][1]) * f);
    lut[i * 3 + 2] = Math.round(a[1][2] + (b[1][2] - a[1][2]) * f);
  }
  return lut;
}

const RAMPS = {
  coadd: ramp([[0, [8, 12, 30]], [0.35, [40, 60, 130]], [0.65, [90, 170, 190]],
               [0.85, [232, 200, 100]], [1, [255, 250, 235]]]),
  diff: ramp([[0, [24, 62, 140]], [0.5, [248, 248, 246]], [1, [170, 28, 24]]]),
  snr: ramp([[0, [12, 8, 26]], [0.35, [86, 24, 104]], [0.6, [190, 62, 72]],
             [0.8, [244, 140, 60]], [1, [252, 244, 180]]]),
  viridis: ramp([[0, [18, 12, 46]], [0.3, [46, 86, 138]], [0.6, [34, 152, 136]],
                 [0.85, [145, 212, 72]], [1, [252, 232, 46]]]),
  gray: ramp([[0, [10, 12, 16]], [1, [248, 250, 252]]]),
  invgray: ramp([[0, [248, 250, 252]], [1, [10, 12, 16]]]),
};

const state = {
  data: null,
  layer: 'zogy_snr',
  stretch: 'linear',
  lut: 'auto',
  target: null,
  scaling: {},           // per-layer [min, max]
  view: { scale: 1, tx: 0, ty: 0 },
  offscreen: {},
  overlays: { grid: true, catalog: true, detections: true },
  selected: -1,
  demo: null,
  crosshair: null,
  live: false,
  fieldCoordinates: null,
  customFields: {},
  pipelineRunning: false,
  recoveryRunning: false,
  // Snapshot history: the retained published dashboards for the current field.
  // `selected` is a manifest object ('' = latest); frames are kept per target
  // in this session so a replay never downloads the same version twice.
  snapshotHistory: { target: null, snapshots: [], selected: '', playing: false,
                     loading: false, error: '', timer: null, runId: 0 },
  snapshotFrames: new Map(),
  snapshotScaleLock: null,   // frozen layer scales while a playback runs
  snapshotTrail: [],         // focus positions across snapshot frames
  focus: null,               // {ra, dec, label} carried across snapshot frames
};

// ------------------------------------------------------- layer rasterisation

function percentile(arr, p) {
  const flat = [];
  for (let y = 0; y < arr.length; y++) {
    for (let x = 0; x < arr[y].length; x++) {
      const v = arr[y][x];
      if (Number.isFinite(v)) flat.push(v);
    }
  }
  if (!flat.length) return 0;
  flat.sort((a, b) => a - b);
  const i = Math.min(flat.length - 1, Math.max(0, Math.round((p / 100) * (flat.length - 1))));
  return flat[i];
}

function stretchNorm(u, mode, symmetric) {
  const c = Math.min(1, Math.max(0, u));
  if (mode === 'linear') return c;
  if (symmetric) {
    const s = 2 * c - 1;
    const mag = mode === 'log'
      ? Math.log10(1 + 49 * Math.abs(s)) / Math.log10(50)
      : Math.asinh(6 * Math.abs(s)) / Math.asinh(6);
    return 0.5 + 0.5 * Math.sign(s) * mag;
  }
  if (mode === 'log') return Math.log10(1 + 99 * c) / 2;
  return Math.asinh(10 * c) / Math.asinh(10);
}

function buildLayer(name, arr, lutName, symmetric, fixedScale = null) {
  const npix = arr.length;
  const canvas = document.createElement('canvas');
  canvas.width = npix;
  canvas.height = npix;
  const ctx = canvas.getContext('2d');
  const img = ctx.createImageData(npix, npix);
  const effectiveLut = state.lut && state.lut !== 'auto' ? state.lut : lutName;
  const lut = RAMPS[effectiveLut] || RAMPS[lutName];

  let lo, hi;
  const fixed = fixedScale && fixedScale[name];
  const zLo = (m3State.zscale.custom && name === state.layer) ? m3State.zscale.loPct : 0.5;
  const zHi = (m3State.zscale.custom && name === state.layer) ? m3State.zscale.hiPct : 99.5;
  if (Array.isArray(fixed) && fixed.length === 2 && fixed[1] > fixed[0]) {
    [lo, hi] = fixed;                    // playback: keep frames comparable
  } else if (symmetric && !(m3State.zscale.custom && name === state.layer)) {
    const amp = Math.max(Math.abs(percentile(arr, zLo)), Math.abs(percentile(arr, zHi)), 1e-6);
    lo = -amp;
    hi = amp;
  } else {
    lo = percentile(arr, zLo);
    hi = percentile(arr, zHi);
    if (!(hi > lo)) hi = lo + 1e-6;
  }
  state.scaling[name] = [lo, hi];

  for (let y = 0; y < npix; y++) {
    for (let x = 0; x < npix; x++) {
      const v = arr[y][x];
      const t = stretchNorm((v - lo) / (hi - lo), state.stretch, symmetric);
      const i = Math.round(t * 255) * 3;
      const row = npix - 1 - y;                 // image row 0 at the bottom
      const o = 4 * (row * npix + x);
      img.data[o] = lut[i];
      img.data[o + 1] = lut[i + 1];
      img.data[o + 2] = lut[i + 2];
      img.data[o + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
  state.offscreen[name] = canvas;
}

function rebuildLayers(useScaleLock = false) {
  if (!state.data) return;
  const lock = useScaleLock ? state.snapshotScaleLock : null;
  buildLayer('image', state.data.image, 'coadd', false, lock);
  buildLayer('zogy_image', state.data.zogy_image, 'diff', true, lock);
  buildLayer('zogy_snr', state.data.zogy_snr, 'snr', false, lock);
}

// ------------------------------------------------------------- canvas maths

function canvasSize() {
  const c = $('canvas-map');
  return { w: c.clientWidth || c.width, h: c.clientHeight || c.height };
}

function currentNpix() {
  return state.data ? state.data.map.npix : 180;
}

function fitView() {
  const npix = currentNpix();
  const { w, h } = canvasSize();
  const pad = 56;
  const s = Math.max(0.4, Math.min((w - pad) / npix, (h - pad) / npix));
  state.view.scale = s;
  state.view.tx = (w - s * npix) / 2;
  state.view.ty = (h - s * npix) / 2;
}

function toImage(mx, my) {
  const npix = currentNpix();
  const scale = state.view.scale || 1;
  const { tx, ty } = state.view;
  return { x: (mx - tx) / scale, y: npix - (my - ty) / scale };
}

function toCanvas(x, y) {
  const npix = currentNpix();
  const { scale, tx, ty } = state.view;
  return { cx: tx + x * scale, cy: ty + (npix - y) * scale };
}

function pixelToSky(x, y) {
  const m = state.data.map;
  const cosd = Math.cos((m.dec * Math.PI) / 180);
  const ra = m.ra - ((x - m.npix / 2) * m.pixscale_arcsec) / 3600 / cosd;
  const dec = m.dec + ((y - m.npix / 2) * m.pixscale_arcsec) / 3600;
  return { ra, dec };
}

// Inverse of pixelToSky for the small linear field approximation used by the
// map.  Used to carry a selected object across snapshot frames.
function skyToPixel(ra, dec, map = state.data && state.data.map) {
  if (!map) return null;
  const cosd = Math.cos((map.dec * Math.PI) / 180) || 1e-6;
  const dra = ((ra - map.ra + 540) % 360) - 180;
  // RA grows to the left (east), as in pixelToSky above.
  const x = map.npix / 2 - ((dra * 3600 * cosd) / map.pixscale_arcsec);
  const y = map.npix / 2 + (((dec - map.dec) * 3600) / map.pixscale_arcsec);
  return { x, y };
}

function valueAt(x, y) {
  if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
  const arr = state.data && state.data[state.layer];
  if (!arr || !arr.length) return null;
  const ix = Math.round(x), iy = Math.round(y);
  if (iy < 0 || iy >= arr.length) return null;
  const row = arr[iy];
  if (!row || ix < 0 || ix >= row.length) return null;
  const v = row[ix];
  return Number.isFinite(v) ? v : null;
}


// ------------------------------------------------------------------ drawing

const DET_COLORS = { dipole: '#22c55e', monopole: '#f59e0b', monopole_negative: '#38bdf8' };
const CAT_COLORS = {
  gaia: '#4d94ff', wise: '#3fb950', allwise: '#3fb950', vsx: '#d29922',
  neowise: '#f0883e', unwise: '#a371f7', twomass: '#ff7b72', '2mass': '#ff7b72',
  panstarrs: '#79c0ff', ps1: '#79c0ff', skymapper: '#56d364',
  simbad: '#e3b341', ssois: '#8b949e', jpl: '#ffa657', neossat: '#ffa657',
};
const CAT_FALLBACK_COLORS = ['#4d94ff', '#3fb950', '#d29922', '#a371f7',
  '#f0883e', '#ff7b72', '#56d364', '#79c0ff', '#e3b341', '#ffa657'];
const CATALOG_LABELS = {
  gaia: 'Gaia DR3', wise: 'AllWISE', allwise: 'AllWISE', vsx: 'VSX',
  neowise: 'NEOWISE', unwise: 'unWISE', twomass: '2MASS', '2mass': '2MASS',
  panstarrs: 'Pan-STARRS', ps1: 'Pan-STARRS', skymapper: 'SkyMapper',
  simbad: 'SIMBAD', jpl: 'JPL', ssois: 'SSOIS', neossat: 'NEOSSat',
};
// The catalogue swatches that already exist in index.html; any other catalogue
// present in the data gets one appended at render time.
const LEGEND_CATALOGS = new Set(['gaia', 'wise', 'allwise', 'vsx']);

function catalogLabel(key) {
  return CATALOG_LABELS[String(key).toLowerCase()] || String(key);
}

function catalogColor(key) {
  const name = String(key || '');
  if (CAT_COLORS[name.toLowerCase()]) return CAT_COLORS[name.toLowerCase()];
  let hash = 0;
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return CAT_FALLBACK_COLORS[hash % CAT_FALLBACK_COLORS.length];
}

// Catalogues the payload actually carries, without the non-catalogue status
// bookkeeping entries (e.g. catalog_status.gaia_mirror).
function catalogCountEntries(dashboard) {
  const counts = dashboard?.catalog_counts || {};
  const status = dashboard?.catalog_status || {};
  const keys = new Set(Object.keys(counts));
  Object.keys(status).forEach((key) => {
    if (['ok', 'none', 'unavailable'].includes(status[key])) keys.add(key);
  });
  return [...keys].filter((key) => key && key !== 'gaia_mirror').sort()
    .map((key) => [key, counts[key]]);
}

// Asteroid verdicts are drawn as diamonds in their own colour, whatever the kind.
const ASTEROID_COLORS = { KNOWN_ASTEROID: '#2dd4bf', POSSIBLE_UNKNOWN_ASTEROID: '#f472b6' };
const KIND_LABEL = { dipole: 'dipole', monopole: 'monopole', monopole_negative: 'got fainter' };

// Triage categories (step4_triage.py). Priority 1-2 = worth a human look.
const CATEGORY_INFO = {
  CANDIDATE:            { label: 'CANDIDATE',      cls: 'badge-candidate', hint: 'in no catalogue -- follow-up' },
  KNOWN_STATIC_CHANGED: { label: 'STATIC CHANGED', cls: 'badge-static',    hint: 'catalogued as constant, yet it changed' },
  KNOWN_VARIABLE:       { label: 'KNOWN VARIABLE', cls: 'badge-variable',  hint: 'change expected: catalogued variable' },
  KNOWN_MOVER:          { label: 'KNOWN MOVER',    cls: 'badge-mover',     hint: 'change expected: catalogued motion' },
  KNOWN_ASTEROID:       { label: 'KNOWN ASTEROID', cls: 'badge-asteroid',  hint: 'a catalogued asteroid was here at that time' },
  POSSIBLE_UNKNOWN_ASTEROID: { label: 'NEW ASTEROID?', cls: 'badge-newast', hint: 'moves like an asteroid, but no known asteroid is here' },
  BRIGHT_STAR_ARTEFACT: { label: 'BRIGHT-STAR ART.', cls: 'badge-artefact', hint: 'inside a saturating star’s mask' },
  MASK_ARTEFACT:        { label: 'MASK ARTEFACT',  cls: 'badge-artefact',  hint: 'no band is unmasked in every epoch here' },
};

// Public mode: one plain sentence per verdict.
const PLAIN_VERDICT = {
  CANDIDATE: 'Something changed here and no catalogue knows it. Worth a closer look.',
  KNOWN_STATIC_CHANGED: 'A star that catalogues call steady changed. Unusual, worth a look.',
  KNOWN_VARIABLE: 'A star already known to change brightness. Expected.',
  KNOWN_MOVER: 'A known star that moves across the sky. Expected.',
  KNOWN_ASTEROID: 'A known asteroid passing through. Expected, not a discovery.',
  POSSIBLE_UNKNOWN_ASTEROID: 'Moves like an asteroid, but no known asteroid was here. Could be new.',
  BRIGHT_STAR_ARTEFACT: 'Probably glare from a very bright star, not a real change.',
  MASK_ARTEFACT: 'Probably a camera artefact: the pixels here were masked.',
};

function plainVerdict(d) {
  const cat = categoryOf(d);
  if (cat && PLAIN_VERDICT[cat]) return PLAIN_VERDICT[cat];
  return d && d.verdict === 'CANDIDATE'
    ? PLAIN_VERDICT.CANDIDATE : 'Matches a catalogued object.';
}

function kindLabel(kind) {
  return KIND_LABEL[kind] || String(kind || 'detection');
}

function categoryOf(d) {
  if (d && d.category && CATEGORY_INFO[d.category]) return d.category;
  // pre-rendered JSON from before categories existed
  return d && d.verdict === 'CANDIDATE' ? 'CANDIDATE' : null;
}

function categoryBadge(d) {
  const cat = categoryOf(d);
  if (!cat) {
    const v = (d && d.verdict) || 'KNOWN';
    return `<span class="badge ${v === 'KNOWN' ? 'badge-known' : 'badge-candidate'}">${fmt.escape(v)}</span>`;
  }
  const info = CATEGORY_INFO[cat];
  const star = d.priority && d.priority <= 2 ? ' ★' : '';
  return `<span class="badge ${info.cls}" title="${fmt.escape(info.hint)}">${info.label}${star}</span>`;
}

function drawTargetAndMovers(ctx) {
  const tp = state.data.target_position;
  ctx.save();
  (state.data.expected_movers || []).forEach((m) => {
    if (m.is_target) return;
    const a = toCanvas(m.x_a, m.y_a), b = toCanvas(m.x, m.y);
    ctx.strokeStyle = m.detected ? 'rgba(124, 58, 237, .9)' : 'rgba(124, 58, 237, .45)';
    ctx.lineWidth = 1.3;
    ctx.setLineDash(m.detected ? [] : [3, 2]);
    ctx.beginPath(); ctx.moveTo(a.cx, a.cy); ctx.lineTo(b.cx, b.cy); ctx.stroke();
    ctx.beginPath(); ctx.arc(b.cx, b.cy, 3, 0, Math.PI * 2); ctx.stroke();
  });
  ctx.setLineDash([]);
  if (tp && tp.x != null && tp.y != null) {
    const { cx, cy } = toCanvas(tp.x, tp.y);
    ctx.strokeStyle = '#7c3aed';
    ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.arc(cx, cy, 10, 0, Math.PI * 2); ctx.stroke();
    [[-16, -11], [11, 16]].forEach(([a, b]) => {
      ctx.beginPath(); ctx.moveTo(cx + a, cy); ctx.lineTo(cx + b, cy); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(cx, cy + a); ctx.lineTo(cx, cy + b); ctx.stroke();
    });
    if (tp.moving) {
      ctx.fillStyle = '#c4a7ff';
      ctx.font = '9px ui-monospace, Menlo, monospace';
      ctx.fillText('target (now)', cx + 13, cy - 10);
    }
  }
  ctx.restore();
}

function draw() {
  const canvas = $('canvas-map');
  const { w, h } = canvasSize();
  if (canvas.width !== w || canvas.height !== h) {
    canvas.width = w;
    canvas.height = h;
  }
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, w, h);

  if (state.viewMode === 'sky') {
    drawSky(ctx, w, h);
    return;
  }

  if (!state.data) return;

  const npix = state.data.map.npix;
  const { scale, tx, ty } = state.view;
  const side = scale * npix;

  const activeLayerKey = (m3State.compare.mode === 'blink' && m3State.compare.blinkPhase === 1)
    ? m3State.compare.layerB
    : state.layer;
  const layer = state.offscreen[activeLayerKey] || state.offscreen[state.layer];
  if (layer) {
    ctx.imageSmoothingEnabled = scale < 3;
    if (m3State.compare.mode === 'wipe' && state.offscreen[m3State.compare.layerB]) {
      const splitPx = Math.round(w * m3State.compare.wipePos);
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, splitPx, h);
      ctx.clip();
      ctx.drawImage(state.offscreen[state.layer], tx, ty, side, side);
      ctx.restore();

      ctx.save();
      ctx.beginPath();
      ctx.rect(splitPx, 0, w - splitPx, h);
      ctx.clip();
      ctx.drawImage(state.offscreen[m3State.compare.layerB], tx, ty, side, side);
      ctx.restore();
    } else {
      ctx.drawImage(layer, tx, ty, side, side);
    }
  }

  ctx.strokeStyle = '#94a3b8';
  ctx.lineWidth = 1;
  ctx.strokeRect(tx + 0.5, ty + 0.5, side, side);

  if (state.overlays.grid) drawGrid(ctx, tx, ty, side, npix);
  if (state.overlays.catalog) drawCatalogs(ctx);
  if (state.overlays.catalog) drawTargetAndMovers(ctx);
  if (state.overlays.detections) drawDetections(ctx);
  drawSnapshotTrail(ctx);
  if (state.highlight) {
    const { cx, cy } = toCanvas(state.highlight.x, state.highlight.y);
    ctx.save();
    ctx.strokeStyle = '#4d94ff';
    ctx.lineWidth = 1.6;
    ctx.beginPath(); ctx.arc(cx, cy, 13, 0, Math.PI * 2); ctx.stroke();
    ctx.strokeStyle = '#ffffff';
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.arc(cx, cy, 12, 0, Math.PI * 2); ctx.stroke();
    ctx.restore();
  }
  if (m3State.compare.mode === 'wipe') drawWipeCurtain(ctx, w, h);
  if (m3State.ruler.p1 && m3State.ruler.p2) drawRulerOverlay(ctx);
  if (state.crosshair) drawCrosshair(ctx);
}

function drawGrid(ctx, tx, ty, side, npix) {
  const arcsecPerPix = state.data.map.pixscale_arcsec;
  const stepPix = 60 / arcsecPerPix;            // one cell = 1 arcminute
  ctx.save();
  ctx.strokeStyle = 'rgba(148, 163, 184, .38)';
  ctx.lineWidth = 1;
  ctx.setLineDash([2, 3]);
  for (let i = stepPix; i < npix; i += stepPix) {
    const cx = toCanvas(i, 0).cx;
    ctx.beginPath(); ctx.moveTo(cx, ty); ctx.lineTo(cx, ty + side); ctx.stroke();
    const cy = toCanvas(0, i).cy;
    ctx.beginPath(); ctx.moveTo(tx, cy); ctx.lineTo(tx + side, cy); ctx.stroke();
  }
  ctx.restore();

  ctx.save();
  ctx.fillStyle = '#94a3b8';
  ctx.font = '9px ui-monospace, Menlo, monospace';
  const half = ((npix / 2) * arcsecPerPix) / 60;
  for (let a = -Math.floor(half); a <= Math.floor(half); a += 2) {
    if (a === 0) continue;
    const pix = npix / 2 + (a * 60) / arcsecPerPix;
    if (pix < 0 || pix > npix) continue;
    ctx.textAlign = 'center';
    ctx.fillText(`${a > 0 ? '+' : ''}${a}'`, toCanvas(pix, 0).cx, ty + side + 12);
    ctx.textAlign = 'right';
    ctx.fillText(`${a > 0 ? '+' : ''}${a}'`, tx - 5, toCanvas(0, pix).cy + 3);
  }
  ctx.restore();
}

function drawCatalogs(ctx) {
  const pts = state.data.catalog_overlay || [];
  ctx.save();
  ctx.lineWidth = 1;
  for (const p of pts) {
    const { cx, cy } = toCanvas(p.x, p.y);
    ctx.strokeStyle = catalogColor(p.cat);
    ctx.globalAlpha = String(p.cat).toLowerCase() === 'vsx' ? 0.95 : 0.55;
    ctx.beginPath();
    ctx.moveTo(cx - 3.2, cy); ctx.lineTo(cx + 3.2, cy);
    ctx.moveTo(cx, cy - 3.2); ctx.lineTo(cx, cy + 3.2);
    ctx.stroke();
  }
  ctx.restore();
}

function drawDetections(ctx) {
  const dets = state.data.detections || [];
  ctx.save();
  dets.forEach((d, i) => {
    const pos = d.position || [0, 0];
    const { cx, cy } = toCanvas(pos[1], pos[0]);
    const color = DET_COLORS[d.kind] || '#e6edf3';
    const big = i === state.selected;
    const r = big ? 8 : 6;

    const minus = d.pos_minus || d.position_minus;
    if (d.kind === 'dipole' && minus) {
      const m2 = toCanvas(minus[1], minus[0]);
      ctx.strokeStyle = DET_COLORS.dipole;
      ctx.globalAlpha = 0.8;
      ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(m2.cx, m2.cy); ctx.lineTo(cx, cy); ctx.stroke();
      ctx.beginPath(); ctx.arc(m2.cx, m2.cy, 2.4, 0, Math.PI * 2); ctx.stroke();
      ctx.globalAlpha = 1;
    }

    const astColor = ASTEROID_COLORS[d.category];
    ctx.strokeStyle = astColor || color;
    ctx.lineWidth = big ? 2.2 : 1.4;
    if (astColor) {
      const q = r + 2;                       // diamond: asteroid verdicts
      ctx.beginPath();
      ctx.moveTo(cx, cy - q); ctx.lineTo(cx + q, cy);
      ctx.lineTo(cx, cy + q); ctx.lineTo(cx - q, cy);
      ctx.closePath(); ctx.stroke();
    } else if (d.kind === 'dipole') {
      ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
    } else {
      ctx.strokeRect(cx - r, cy - r, 2 * r, 2 * r);
      if (d.kind === 'monopole_negative') {  // minus sign: got fainter
        ctx.beginPath(); ctx.moveTo(cx - r + 2.5, cy); ctx.lineTo(cx + r - 2.5, cy); ctx.stroke();
      }
    }
    if (big) v6DrawSelectedMark(ctx, cx, cy, r);
    if (big) {
      ctx.fillStyle = astColor || color;
      ctx.font = '10px ui-monospace, Menlo, monospace';
      ctx.fillText(`${d.snr.toFixed(1)}σ`, cx + r + 4, cy - r + 2);
    }
  });
  ctx.restore();
}

function drawSnapshotTrail(ctx) {
  const trail = state.snapshotTrail || [];
  if (trail.length < 2) return;
  ctx.save();
  ctx.strokeStyle = 'rgba(163, 113, 247, .9)';   // --purple
  ctx.lineWidth = 1.4;
  ctx.setLineDash([4, 3]);
  ctx.beginPath();
  trail.forEach((point, index) => {
    const { cx, cy } = toCanvas(point.x, point.y);
    if (index === 0) ctx.moveTo(cx, cy);
    else ctx.lineTo(cx, cy);
  });
  ctx.stroke();
  ctx.setLineDash([]);
  trail.forEach((point, index) => {
    const { cx, cy } = toCanvas(point.x, point.y);
    const last = index === trail.length - 1;
    ctx.fillStyle = last ? '#a371f7' : 'rgba(163, 113, 247, .55)';
    ctx.beginPath();
    ctx.arc(cx, cy, last ? 3.2 : 2, 0, Math.PI * 2);
    ctx.fill();
  });
  const last = trail[trail.length - 1];
  const { cx, cy } = toCanvas(last.x, last.y);
  ctx.fillStyle = '#c4a7ff';
  ctx.font = '10px ui-monospace, Menlo, monospace';
  ctx.fillText(`${trail.length} snapshot positions`, cx + 7, cy + 12);
  ctx.restore();
}

function drawCrosshair(ctx) {
  const { cx, cy } = state.crosshair;
  ctx.save();
  ctx.strokeStyle = 'rgba(226, 232, 240, 0.42)';
  ctx.lineWidth = 1;
  ctx.setLineDash([3, 3]);
  ctx.beginPath();
  ctx.moveTo(0, cy); ctx.lineTo(cx - 6, cy);
  ctx.moveTo(cx + 6, cy); ctx.lineTo(ctx.canvas.width, cy);
  ctx.moveTo(cx, 0); ctx.lineTo(cx, cy - 6);
  ctx.moveTo(cx, cy + 6); ctx.lineTo(cx, ctx.canvas.height);
  ctx.stroke();
  ctx.restore();
}


// ------------------------------------------------------------- interaction

let drag = null;

function updateReadout(mx, my) {
  if (state.viewMode === 'sky') {
    const unavailableTile = state.tileRects.find(
      (rect) => rect.tile.target === state.hoverTile && rect.tile.available === false);
    if (unavailableTile) {
      const tile = unavailableTile.tile;
      const checked = tile.irsa_check ? ` (${irsaCheckText(tile.irsa_check)})` : '';
      setText('map-readout',
        `${tile.common || tile.target}: ${tile.reason || 'No comparable detector coverage.'}${checked}`);
      return;
    }
    const freshTile = state.tileRects.find(
      (rect) => rect.tile.target === state.hoverTile && rect.tile.irsa_check);
    if (freshTile) {
      const tile = freshTile.tile;
      setText('map-readout', `${tile.common || tile.target}: ${irsaCheckText(tile.irsa_check)}` +
        (tile.elapsed_seconds != null ? ` \u00b7 ${tile.elapsed_seconds} s` : ''));
      return;
    }
    const { w, h } = canvasSize();
    const pad = 42, plotW = w - 2 * pad, plotH = h - 2 * pad;
    const px = mx - pad, py = my - pad;
    if (plotW <= 0 || plotH <= 0 || px < 0 || py < 0 || px > plotW || py > plotH) {
      setText('map-readout', 'all-sky view · move over a tile');
      return;
    }
    const ra = (360 - (px / plotW) * 360 + 360) % 360;
    const dec = 90 - (py / plotH) * 180;
    setText('map-readout', `${fmt.ra(ra)} ${fmt.dec(dec)}   all-sky`);
    return;
  }
  if (!state.data) return;
  const { x, y } = toImage(mx, my);
  if (!Number.isFinite(x) || !Number.isFinite(y)) return;
  if (x < 0 || y < 0 || x > currentNpix() || y > currentNpix()) {
    setText('map-readout', 'RA --\u00b7---   Dec --\u00b7---');
    return;
  }
  const { ra, dec } = pixelToSky(x, y);
  const v = valueAt(x, y);
  const unit = state.layer === 'zogy_snr' ? '\u03c3' : 'MJy/sr';
  const value = v === null ? '--' : `${v.toFixed(state.layer === 'image' ? 3 : 2)} ${unit}`;
  setText('map-readout',
    `${fmt.ra(ra)} ${fmt.dec(dec)}   px ${x.toFixed(0)},${y.toFixed(0)}   ${value}`);
}

function attachMapEvents() {
  const canvas = $('canvas-map');
  const wrap = canvas.parentElement;

  canvas.addEventListener('mousedown', (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    if (m3State.compare.mode === 'wipe' && state.viewMode === 'field') {
      const splitPx = rect.width * m3State.compare.wipePos;
      if (Math.abs(mx - splitPx) <= 16) {
        drag = { kind: 'wipe', moved: 0 };
        wrap.classList.add('dragging');
        return;
      }
    }
    if (m3State.ruler.active && state.viewMode === 'field' && state.data) {
      const pt = toImage(mx, my);
      m3State.ruler.p1 = pt;
      m3State.ruler.p2 = pt;
      drag = { kind: 'ruler', moved: 0 };
      draw();
      return;
    }
    drag = { kind: 'pan', x: e.clientX, y: e.clientY, tx: state.view.tx, ty: state.view.ty, moved: 0 };
    wrap.classList.add('dragging');
  });

  window.addEventListener('mousemove', (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;

    if (drag) {
      if (drag.kind === 'wipe') {
        m3State.compare.wipePos = Math.min(0.95, Math.max(0.05, mx / Math.max(1, rect.width)));
        drag.moved += 4;
        draw();
        return;
      }
      if (drag.kind === 'ruler') {
        m3State.ruler.p2 = toImage(mx, my);
        drag.moved += 4;
        draw();
        renderPsfProfile();
        return;
      }
      const dx = e.clientX - drag.x;
      const dy = e.clientY - drag.y;
      drag.moved += Math.abs(dx) + Math.abs(dy);
      state.view.tx = drag.tx + dx;
      state.view.ty = drag.ty + dy;
      draw();
      return;
    }
    if (mx < 0 || my < 0 || mx > rect.width || my > rect.height) {
      wrap.classList.remove('wipe-hover');
      return;
    }
    if (m3State.compare.mode === 'wipe' && state.viewMode === 'field') {
      const splitPx = rect.width * m3State.compare.wipePos;
      wrap.classList.toggle('wipe-hover', Math.abs(mx - splitPx) <= 14);
    } else {
      wrap.classList.remove('wipe-hover');
    }
    state.crosshair = { cx: mx, cy: my };
    updateHover(mx, my);
    updateReadout(mx, my);
    draw();
  });

  window.addEventListener('mouseup', (e) => {
    if (drag && drag.kind === 'pan' && drag.moved < 4) {
      const rect = canvas.getBoundingClientRect();
      const mx = e.clientX - rect.left;
      const my = e.clientY - rect.top;
      if (state.viewMode === 'sky') {
        const hit = state.tileRects.find((r) => mx >= r.x && mx <= r.x + r.w
          && my >= r.y && my <= r.y + r.h);
        if (hit) {
          const sel = $('target-select');
          if ([...sel.options].some((o) => o.value === hit.tile.target)) {
            sel.value = hit.tile.target;
            switchView('field');
            runPipeline();
          }
        }
      } else {
        pickDetection(mx, my);
      }
    } else if (drag && drag.kind === 'ruler') {
      renderPsfProfile();
    }
    drag = null;
    wrap.classList.remove('dragging');
  });

  canvas.addEventListener('mouseleave', () => {
    state.crosshair = null;
    state.hoverTile = null;
    hideTooltip();
    draw();
  });

  canvas.addEventListener('wheel', (e) => {
    if (!state.data) return;
    e.preventDefault();
    const rect = canvas.getBoundingClientRect();
    zoomAt(e.clientX - rect.left, e.clientY - rect.top, e.deltaY < 0 ? 1.15 : 1 / 1.15);
  }, { passive: false });

  canvas.addEventListener('dblclick', () => { fitView(); updateZoomLabel(); draw(); });
}

function zoomAt(mx, my, factor) {
  const v = state.view;
  const next = Math.min(12, Math.max(0.35, v.scale * factor));
  const k = next / v.scale;
  v.tx = mx - (mx - v.tx) * k;
  v.ty = my - (my - v.ty) * k;
  v.scale = next;
  updateZoomLabel();
  draw();
}

function updateZoomLabel() {
  setText('zoom-label', `${state.view.scale.toFixed(1)}\u00d7`);
  const m = state.data && state.data.map;
  if (!m) return;
  const px = (60 / m.pixscale_arcsec) * state.view.scale;   // one arcminute in px
  $('scalebar-line').style.width = `${Math.min(120, Math.max(18, px))}px`;
  setText('scalebar-text', "1'");
}

function pickDetection(mx, my) {
  const dets = (state.data && state.data.detections) || [];
  let best = -1, bestD = 12;
  dets.forEach((d, i) => {
    const pos = d.position || [0, 0];
    const { cx, cy } = toCanvas(pos[1], pos[0]);
    const dist = Math.hypot(cx - mx, cy - my);
    if (dist < bestD) { bestD = dist; best = i; }
  });
  if (best < 0) return;
  // A second click on the selected marker opens its vetting card.
  if (best === state.selected) openVetCard(best, document.querySelector(`[data-vet="${best}"]`) || $('canvas-map'));
  else selectDetection(best);
}

function selectDetection(index) {
  state.selected = index;
  const dets = (state.data && state.data.detections) || [];
  const det = dets[index];
  if (det && Number.isFinite(det.ra) && Number.isFinite(det.dec)) {
    state.focus = { ra: det.ra, dec: det.dec, label: det.kind || 'detection' };
  }
  renderVerdict(det || null);
  syncDetStripSelection();
  document.querySelectorAll('#detections-body tr').forEach((tr) => {
    const rowIdx = parseInt(tr.dataset.index, 10);
    tr.classList.toggle('selected', rowIdx === index);
  });
  updateDetPositionLabel();
  draw();
}


// ----------------------------------------------------------- data + panels

async function loadTargets() {
  if (MOCK_V2) {
    const sel = $('target-select');
    sel.innerHTML = '<option value="Barnards_Star">Barnard’s Star (v2 mock)</option>';
    sel.disabled = false;
    return;
  }
  try {
    const url = STATIC_MODE && LIVE_API
      ? remoteUrl('targets') : apiUrl('targets');
    const resp = await fetch(url, STATIC_MODE && LIVE_API
      ? { cache: 'no-store' } : {});
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const data = await resp.json();
    const targets = (data.targets || []).filter((t) => t && t.name);
    if (!targets.length) return;
    const sel = $('target-select');
    const previous = sel.value;
    sel.innerHTML = targets
      .map((t) => `<option value="${fmt.escape(t.name)}">${fmt.escape(t.common || t.name)}</option>`)
      .join('');
    if (targets.some((t) => t.name === previous)) sel.value = previous;
    // Clear any previous error state.
    const wrap = sel && sel.parentElement;
    if (wrap) wrap.classList.remove('is-error');
  } catch (e) {
    console.error('failed to load target list', e);
    // B10 FIX: show an explicit error state instead of silently showing
    // whatever options were already in the dropdown.
    setText('footer-status', `Target list unavailable: ${e.message}`);
    const sel = $('target-select');
    if (sel) {
      sel.innerHTML = `<option disabled value="">— target list unavailable —</option>`;
      sel.value = '';
      sel.disabled = true;
    }
    const wrap = sel && sel.parentElement;
    if (wrap) wrap.classList.add('is-error');
  }
}

function showGuideTab(name) {
  document.querySelectorAll('.guide-tab').forEach((t) => {
    const on = t.dataset.tab === name;
    t.classList.toggle('active', on);
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
  });
  document.querySelectorAll('.guide-body').forEach((b) => {
    const on = b.dataset.panel === name;
    b.classList.toggle('active', on);
    b.hidden = !on;
  });
}

function setStatus(text, kind) {
  const pill = document.querySelector('.status-pill');
  pill.classList.remove('busy', 'error');
  if (kind) pill.classList.add(kind);
  setText('status-text', text);
  // The pill is a button; announce the status through a separate live region.
  setText('sr-status', `Status: ${String(text).replace(/·/g, ',').toLowerCase()}`);
}

function renderTargetMeta(data) {
  setText('kv-ra', `${fmt.ra(data.ra)}  (${fmt.num(data.ra, 4)}\u00b0)`);
  setText('kv-dec', `${fmt.dec(data.dec)}  (${fmt.num(data.dec, 4)}\u00b0)`);
  setText('kv-type', `${data.n_epoch1}+${data.n_epoch2} exposures`);
}

function renderCards(data) {
  const s = data.stats || {};
  for (const id of ['card-total', 'card-unknown', 'card-snr', 'card-baseline']) {
    const el = document.getElementById(id);
    if (el) el.classList.remove('skeleton');
  }
  setText('card-total', fmt.int(s.n_detections));
  setText('card-unknown', fmt.int(s.n_candidate));
  document.getElementById('card-unknown')?.closest('.card')?.classList.toggle('has-hit', s.n_candidate > 0);
  setText('card-snr', s.max_snr ? s.max_snr.toFixed(1) : '--');
  setText('card-baseline', s.baseline_days ? String(Math.round(s.baseline_days)) : '--');
}

function renderStats(data) {
  const s = data.stats || {};
  setText('stat-exp', fmt.int(s.n_exposures));
  setText('stat-epochs', fmt.int(s.n_epochs));
  setText('stat-baseline', s.baseline_days
    ? `${Math.round(s.baseline_days)} d \u00b7 ${s.baseline_months} mo` : '--');
  setText('stat-sigma', s.sigma1 ? `${s.sigma1.toFixed(4)} MJy/sr` : '--');
  setText('stat-depth', s.depth_5sigma ? `${s.depth_5sigma.toFixed(4)} MJy/sr` : '--');
  setText('stat-fov', `${fmt.num(s.fov_arcmin, 1)}' \u00b7 ${fmt.num(s.pixscale_arcsec, 1)}\u2033`);
  setText('stat-cats', `${fmt.int(s.n_gaia)} \u00b7 ${fmt.int(s.n_wise)} \u00b7 ${fmt.int(s.n_vsx)}`);
  setText('stat-priority', s.n_priority != null ? fmt.int(s.n_priority) : '--');
  setText('stat-movers', s.n_expected_movers
    ? `${fmt.int(s.n_movers_detected)} / ${fmt.int(s.n_expected_movers)} seen` : '0');
  const a = s.astrometry;
  setText('stat-astrometry', a && a.scatter_arcsec != null
    ? `\u0394 ${a.median_dra_arcsec}\u2033, ${a.median_ddec_arcsec}\u2033 \u00b7 \u00b1${a.scatter_arcsec}\u2033 (${a.n_stars})`
    : (a && a.note ? 'n/a' : '--'));
  setText('stat-kinds', `${fmt.int(s.n_dipoles)} \u00b7 ${fmt.int(s.n_monopoles)}`);
  setText('stat-detect', fmt.int(s.n_detections));
  setText('stat-unknown', fmt.int(s.n_candidate));
  setText('stat-snr', s.max_snr ? s.max_snr.toFixed(1) : '--');
}

const REASON_TAGS = [
  [/^catalogued as non-variable/i, 'STATIC ANOMALY', 'vf-warn'],
  [/^no catalogue entry/i, 'UNMATCHED', 'vf-alert'],
  [/^VSX\b/i, 'VSX VARIABLE', 'vf-info'],
  [/^Gaia DR3 flags/i, 'GAIA VARIABLE', 'vf-info'],
  [/^catalogued motion/i, 'PROPER MOTION', 'vf-ok'],
  [/^already varied in NEOWISE/i, 'NEOWISE VAR', 'vf-info'],
  [/^stable in NEOWISE/i, 'NEOWISE STABLE', 'vf-warn'],
  [/^saturated in SPHEREx/i, 'SATURATED', 'vf-warn'],
  [/mover saturates SPHEREx/i, 'MOVER SAT.', 'vf-warn'],
  [/^nearby AllWISE entry ignored/i, 'WISE IGNORED', 'vf-mute'],
  [/exceeds|dipole separation/i, 'ASTROMETRY', 'vf-warn'],
  [/chance alignment/i, 'CHANCE ALIGN', 'vf-warn'],
  [/saturating/i, 'BRIGHT STAR', 'vf-mute'],
  [/unmasked|bands dropped/i, 'MASK', 'vf-mute'],
];

// Public mode shows a plain word instead of the expert tag.
const PLAIN_FLAG_TAG = {
  'STATIC ANOMALY': 'Changed', UNMATCHED: 'No match', 'VSX VARIABLE': 'Known variable',
  'GAIA VARIABLE': 'Known variable', 'PROPER MOTION': 'Moves', 'NEOWISE VAR': 'Varied before',
  'NEOWISE STABLE': 'Steady before', SATURATED: 'Too bright', 'MOVER SAT.': 'Too bright',
  'WISE IGNORED': 'Match skipped', ASTROMETRY: 'Position', 'CHANCE ALIGN': 'Chance overlap',
  'BRIGHT STAR': 'Bright star', MASK: 'Masked pixels', NOTE: 'Note',
};

function formatVerdictFlag(reason) {
  const rule = REASON_TAGS.find(([re]) => re.test(reason));
  const [, tag, cls] = rule || [null, 'NOTE', 'vf-mute'];
  const plainTag = PLAIN_FLAG_TAG[tag] || tag;
  const cleaned = String(reason)
    .replace(/\s*--\s*/g, ' \u2014 ')
    .replace(/^catalogued as non-variable, non-moving/i, 'non-variable, non-moving entry');
  return `<div class="verdict-flag"><span class="vf-tag ${cls}"><span class="lbl-expert">${tag}</span>` +
    `<span class="lbl-public">${fmt.escape(plainTag)}</span></span>` +
    `<span class="vf-text">${fmt.escape(cleaned)}</span></div>`;
}

function renderVerdict(det) {
  const box = $('verdict-box');
  if (!det) {
    box.innerHTML = '<div class="verdict-label">No detection in this field</div>';
    return;
  }
  const cat = categoryOf(det);
  const info = cat ? CATEGORY_INFO[cat] : null;
  const hasReasons = Boolean((det.reasons || []).length);
  let html = `<div class="verdict-head">${categoryBadge(det)}` +
    (!hasReasons && info ? `<span class="verdict-hint">${fmt.escape(info.hint)}</span>` : '') +
    '<button type="button" class="btn btn-secondary vet-open" data-vet-open>Open vetting card</button></div>';
  html += `<p class="plain-verdict public-only">${fmt.escape(plainVerdict(det))}</p>`;
  html += verdictScoreStrip(det);
  html += renderInspectorWatchBlock(det);
  let rows = '';
  const line = (label, detail, num = '') => {
    rows += `<tr><th><span class="v-pill">${label}</span></th>` +
      `<td class="v-detail">${detail}</td>` +
      `<td class="v-num mono">${num}</td></tr>`;
  };

  if ((det.reasons || []).length) {
    html += '<div class="verdict-flags">' +
      det.reasons.map(formatVerdictFlag).join('') + '</div>';
  }
  const keys = Object.keys(det.matches || {});
  if (keys.length) {
    const details = [];
    const seps = [];
    keys.forEach((k) => {
      const m = det.matches[k];
      const name = m.source && (m.source.name || m.source.designation);
      const p = m.p_chance != null ? ` p<sub>chance</sub>=${m.p_chance.toFixed(2)}` : '';
      details.push(`${fmt.escape(k)}${name ? ` (${fmt.escape(name)})` : ''}${p}`);
      seps.push(m.sep_arcsec != null ? `${m.sep_arcsec.toFixed(1)}\u2033` : '--');
    });
    line('Matched', details.join('<br>'), seps.join('<br>'));
  } else if (!cat) {
    line('Match', 'No catalog match \u00b7 follow-up recommended', '\u2014');
  }
  const v = det.vsx;
  if (v) {
    const parts = [fmt.escape(v.label || v.type || 'variable')];
    if (v.period_d) parts.push(`P ${fmt.num(v.period_d, 2)} d`);
    if (v.cycles_in_baseline != null) parts.push(`${v.cycles_in_baseline} cyc`);
    if (v.passband) parts.push(fmt.escape(v.passband));
    if (v.url) parts.push(`<a href="${fmt.escape(v.url)}" target="_blank" rel="noopener">AAVSO \u2197</a>`);
    const vNum = v.amplitude_mag != null ? `${v.amplitude_mag} mag`
      : (v.period_d ? `${fmt.num(v.period_d, 2)} d` : '\u2014');
    line('VSX', parts.join(' \u00b7 '), vNum);
  }
  if (det.delta_mag != null) {
    line('SPHEREx \u0394mag', 'Epoch flux change', `${det.delta_mag > 0 ? '+' : ''}${det.delta_mag} mag`);
  }
  const g = det.gaia;
  if (g && (g.distance_pc || g.var_flag === 'VARIABLE' || g.abs_g != null)) {
    const parts = [];
    if (g.nearby) parts.push('nearby');
    if (g.abs_g != null) parts.push(`M<sub>G</sub> ${g.abs_g}`);
    if (g.var_flag === 'VARIABLE') parts.push('Gaia VARIABLE');
    const gNum = g.distance_pc ? `${fmt.num(g.distance_pc, 1)} pc` : (g.var_flag === 'VARIABLE' ? 'VAR' : '--');
    line('Gaia', parts.join(' \u00b7 ') || 'DR3', gNum);
  }
  const w = det.wise;
  if (w && w.w1_w2 != null) {
    line('AllWISE W1\u2212W2', fmt.escape(w.colour_class || 'IR colour'), `${w.w1_w2} mag`);
  }
  const mc = det.motion_check;
  if (mc) {
    line('Motion',
      `${fmt.escape(mc.catalogue)} ${fmt.num(mc.pm_masyr / 1000, 2)}\u2033/yr \u00b7 ` +
      `pred ${fmt.num(mc.predicted_arcsec, 1)}\u2033 \u00b7 ${fmt.escape(mc.status || '')}`,
      `${mc.measured_arcsec != null ? fmt.num(mc.measured_arcsec, 1) : '--'}\u2033`);
  }
  const n = det.neowise;
  if (n && n.n_visits) {
    const w1 = n.w1 || {};
    const pm = n.pm_significant ? ` \u00b7 pm ${fmt.num(n.pm_total_masyr / 1000, 2)}\u2033/yr` : '';
    line('NEOWISE',
      `W1 amp ${w1.amplitude ?? '--'} mag \u00b7 \u03c7\u00b2\u1d63 ${w1.chi2_red ?? '--'} \u00b7 ` +
      `${n.variable ? 'VARIABLE' : 'stable'}${pm}`,
      `${n.n_visits} visits`);
  }
  if (det.mask && det.mask.bands_excluded) {
    line('Mask', 'Unmasked epoch check', `${det.mask.bands_excluded}/${det.mask.n_bands} excl`);
  }
  line('Position', 'ICRS (RA, Dec)', `${fmt.num(det.ra, 5)}, ${fmt.num(det.dec, 5)}`);
  line('Detection', `${fmt.escape(kindLabel(det.kind))} \u00b7 conf ${fmt.escape(det.confidence || '--')}`, `${fmt.num(det.snr, 1)}\u03c3`);
  const measOpen = document.body.dataset.uimode === 'expert' || state.measurementsOpen;
  html += `<details class="measure-details"${measOpen ? ' open' : ''}>` +
    '<summary>Measurements</summary>' +
    `<table class="kv-table verdict-table"><tbody>${rows}</tbody></table></details>`;
  box.innerHTML = html;
  const meas = box.querySelector('.measure-details');
  if (meas) meas.addEventListener('toggle', () => { state.measurementsOpen = meas.open; });
  const openBtn = box.querySelector('[data-vet-open]');
  if (openBtn) {
    openBtn.addEventListener('click', () => {
      const i = state.data ? state.data.detections.indexOf(det) : -1;
      if (i >= 0) openVetCard(i, openBtn);
    });
  }
  wireInspectorWatchBlock(box, det);
}

function renderTable(dets) {
  const tbody = $('detections-body');
  if (tbody) tbody.classList.remove('skeleton');
  const all = Array.isArray(dets) ? dets : [];
  setText('tab-count-det', String(all.length));
  if (!all.length) {
    setText('det-filter-count', '0 detections');
    tbody.innerHTML = '<tr><td colspan="11" class="empty">No detections</td></tr>';
    m3State.filteredIndices = [];
    updateDetPositionLabel();
    return;
  }

  const rows = filterAndSortDetections(all);
  m3State.filteredIndices = rows.map((r) => r.origIdx);
  const filteredActive = rows.length !== all.length || m3State.detFilter.query || m3State.detFilter.cls !== 'all'
    || m3State.detFilter.minSnr > 0 || m3State.detFilter.minMl > 0;
  setText('det-filter-count', filteredActive ? `${rows.length} of ${all.length}` : `${all.length} total`);
  const resetBtn = $('det-filter-reset');
  if (resetBtn) resetBtn.classList.toggle('hidden', !filteredActive);
  const lowChip = document.querySelector('[data-det-filter="lowconf"]');
  if (lowChip) lowChip.hidden = !all.some((d) => d.ml && d.ml.shown_as === 'low_confidence');

  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="11" class="empty">No detections match the current filters</td></tr>';
    updateDetPositionLabel();
    return;
  }

  const fieldName = (state.data && state.data.target) || '';
  tbody.innerHTML = rows.map(({ d, origIdx }) => {
    const vBadge = categoryBadge(d);
    const kBadge = `<span class="badge badge-${fmt.escape(d.kind)}">${fmt.escape(kindLabel(d.kind))}</span>`;
    const match = d.asteroid && d.asteroid.status === 'match' && d.asteroid.match
      ? d.asteroid.match.designation
      : (Object.keys(d.matches || {}).length ? Object.keys(d.matches).join(', ') : '\u2014');
    const mu = d.proper_motion_arcsec_yr ? d.proper_motion_arcsec_yr.toFixed(1) : '\u2014';
    const ml = d.ml && Number.isFinite(d.ml.real_bogus)
      ? `${Math.round(d.ml.real_bogus * 100)}%${d.ml.uncertain ? ` <span class="obj-note" title="${d.ml.tier === 'review' ? 'needs review: please vote' : 'the model is unsure'}">?</span>` : ''}${modelCheckMark(d.ml)}`
      : '\u2014';
    const ev = d.evidence && Number.isFinite(d.evidence.score)
      ? String(Math.round(d.evidence.score * 100)) : '\u2014';
    const starred = isWatchlisted(fieldName, d, origIdx);
    const selectedCls = origIdx === state.selected ? ' class="selected"' : '';
    return `<tr data-index="${origIdx}"${selectedCls}>
      <td class="col-star"><button type="button" class="star-btn${starred ? ' starred' : ''}" data-watch-idx="${origIdx}" aria-pressed="${starred}" title="${starred ? 'Remove from Watchlist' : 'Pin to Watchlist (W)'}">${starred ? '\u2605' : '\u2606'}</button></td>
      <td>${vBadge}</td>
      <td class="num">${fmt.num(d.snr, 1)}</td>
      <td>${kBadge}</td>
      <td>${fmt.escape(match)}</td>
      <td>${mu}</td>
      <td class="expert-only">${ml}</td>
      <td class="expert-only">${ev}</td>
      <td class="num">${fmt.num(d.ra, 4)}</td>
      <td class="num">${fmt.num(d.dec, 4)}</td>
      <td><button type="button" class="row-btn" data-vet="${origIdx}"
        aria-label="Vet detection ${origIdx + 1}: ${fmt.escape(kindLabel(d.kind))} at ${fmt.num(d.snr, 1)} sigma">Vet</button></td>
    </tr>`;
  }).join('');

  tbody.querySelectorAll('tr').forEach((tr) => {
    tr.addEventListener('click', (e) => {
      if (e.target.closest('[data-vet]') || e.target.closest('[data-watch-idx]')) return;
      selectDetection(parseInt(tr.dataset.index, 10));
    });
  });
  tbody.querySelectorAll('[data-watch-idx]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const idx = parseInt(btn.dataset.watchIdx, 10);
      toggleWatchlistAt(idx);
    });
  });
  tbody.querySelectorAll('[data-vet]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const i = parseInt(btn.dataset.vet, 10);
      selectDetection(i);
      openVetCard(i, btn);
    });
  });
  updateDetPositionLabel();
}


// ------------------------------------------------------- catalogue browser

state.objects = [];
state.objectFilter = 'all';
state.objectQuery = '';
state.highlight = null;      // {x, y} of the selected catalogue object

function renderPairs(data) {
  const pairs = data.epoch_pairs || [];
  const out = $('pairs-out');
  if (!pairs.length) {
    out.textContent = 'no epoch pairs available';
    return;
  }
  out.innerHTML = pairs.map((p) =>
    `${p.pair.padEnd(7)} ${String(p.n_exposures_a).padStart(2)}+${String(p.n_exposures_b).padStart(2)} exp` +
    `   sigma ${p.sigma_a.toFixed(4)} / ${p.sigma_b.toFixed(4)}` +
    `   -> ${p.n_detections} detection${p.n_detections === 1 ? '' : 's'}`
  ).map((line) => `<div class="pair-row">${fmt.escape(line)}</div>`).join('');
}

function renderObjects(data) {
  state.objects = data.field_objects || [];
  const known = state.objects.filter((o) => o.verdict === 'KNOWN').length;
  const cand = state.objects.filter((o) => o.verdict === 'CANDIDATE').length;
  const det = state.objects.filter((o) => o.detected).length;

  const offMap = state.objects.filter((o) => o.in_field === false).length;
  const catalogText = catalogCountEntries(data)
    .filter(([, count]) => count)
    .map(([key, count]) => ` - ${catalogLabel(key)} ${count}`).join('');
  setText('objects-hint',
    `${state.objects.length} objects (${state.objects.length - offMap} on the map` +
    (offMap ? `, ${offMap} outside)` : ')') + catalogText);

  syncCatalogLegend(data);

  const label = { all: 'all', known: 'known', candidate: 'candidate', detected: 'detected' };
  document.querySelectorAll('#object-filter .seg').forEach((b) => {
    b.dataset.count = { all: state.objects.length, known, candidate: cand, detected: det }[b.dataset.filter];
    b.textContent = `${b.textContent.split(' (')[0]} (${b.dataset.count})`;
  });
  drawObjectTable();
}

// Add a legend swatch for every catalogue in the payload that is not one of
// the three permanent entries (Gaia DR3 / VSX / AllWISE).  This is what makes
// extra catalogues visible on the map instead of silently drawing grey crosses.
function syncCatalogLegend(data) {
  const legend = $('map-legend');
  if (!legend) return;
  legend.querySelectorAll('[data-cat-legend]').forEach((el) => el.remove());
  const keys = new Set(Object.keys(data?.catalog_counts || {}));
  (data?.catalog_overlay || []).forEach((p) => { if (p && p.cat) keys.add(p.cat); });
  [...keys]
    .filter((key) => key && !LEGEND_CATALOGS.has(String(key).toLowerCase()))
    .sort()
    .forEach((key) => {
      const item = document.createElement('span');
      item.className = 'legend-item';
      item.dataset.catLegend = key;
      item.innerHTML = `<i class="sw" aria-hidden="true" style="background:${catalogColor(key)}"></i> ` +
        fmt.escape(catalogLabel(key));
      legend.appendChild(item);
    });
}

function drawObjectTable() {
  const tbody = $('objects-body');
  const q = state.objectQuery.trim().toLowerCase();
  let rows = state.objects.slice();
  if (state.objectFilter === 'known') rows = rows.filter((o) => o.verdict === 'KNOWN');
  if (state.objectFilter === 'candidate') rows = rows.filter((o) => o.verdict === 'CANDIDATE');
  if (state.objectFilter === 'detected') rows = rows.filter((o) => o.detected);
  if (q) {
    rows = rows.filter((o) =>
      (o.name || '').toLowerCase().includes(q) ||
      (o.type || '').toLowerCase().includes(q) ||
      (o.vsx_label || '').toLowerCase().includes(q) ||
      (o.category || '').toLowerCase().includes(q) ||
      o.catalogs.join(',').toLowerCase().includes(q) ||
      `${o.ra.toFixed(4)}`.includes(q) ||
      `${o.dec.toFixed(4)}`.includes(q));
  }

  setText('objects-count', `${rows.length} shown`);

  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="empty">No objects match this filter</td></tr>';
    return;
  }

  tbody.innerHTML = rows.slice(0, 400).map((o, i) => {
    const badge = o.detected && o.category ? categoryBadge(o)
      : `<span class="badge ${o.verdict === 'KNOWN' ? 'badge-known' : 'badge-candidate'}">${fmt.escape(o.verdict)}</span>`;
    const cats = ((o.catalogs || []).map((c) =>
      `<span class="cat-chip ${fmt.escape(c)}">${fmt.escape(c)}</span>`).join('') || '\u2014') +
      (o.vsx_label ? ` <span class="obj-note">${fmt.escape(o.vsx_label)}</span>` : '') +
      (o.dist_pc ? ` <span class="obj-note">${fmt.num(o.dist_pc, 1)} pc</span>` : '') +
      (o.colour_class && !o.vsx_label ? ` <span class="obj-note">W1\u2212W2 ${o.w1_w2}</span>` : '');
    const mag = (o.mag === null || o.mag === undefined) ? '\u2014' : o.mag.toFixed(2);
    const seen = o.detected ? 'yes' : 'no change';
    const snr = o.snr ? o.snr.toFixed(1) : '\u2014';
    const off = o.in_field === false ? ' off-map' : '';
    return `<tr data-i="${state.objects.indexOf(o)}" class="${off}">
      <td>${badge}</td>
      <td>${fmt.num(o.ra, 4)}</td>
      <td>${fmt.num(o.dec, 4)}</td>
      <td>${mag}</td>
      <td>${cats}</td>
      <td>${seen}</td>
      <td>${snr}</td>
      <td>${fmt.escape(o.pair || '\u2014')}</td>
    </tr>`;
  }).join('');

  tbody.querySelectorAll('tr').forEach((tr) => {
    // Keyboard: rows are focusable and Enter / Space select them like a click.
    tr.tabIndex = 0;
    tr.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); tr.click(); }
    });
    tr.addEventListener('click', () => {
      const obj = state.objects[parseInt(tr.dataset.i, 10)];
      state.highlight = (obj && obj.in_field !== false) ? { x: obj.x, y: obj.y } : null;
      state.focus = (obj && Number.isFinite(obj.ra) && Number.isFinite(obj.dec))
        ? { ra: obj.ra, dec: obj.dec, label: obj.name || obj.verdict } : null;
      draw();
      if (!obj) return;
      setText('footer-status', obj.in_field === false
        ? `${obj.verdict} at ${obj.ra.toFixed(3)}, ${obj.dec.toFixed(3)} -- outside the 9' map`
        : `selected ${obj.verdict} at ${obj.ra.toFixed(4)}, ${obj.dec.toFixed(4)}`);
    });
  });
}


function renderProvenance(data) {
  const rows = data.provenance || [];
  const tbody = $('sources-body');
  const s = data.stats || {};

  const catalogBits = catalogCountEntries(data)
    .map(([key, count]) => `${catalogLabel(key)} ${fmt.int(count)}`);
  const catalogText = catalogBits.length
    ? `${catalogBits.join(' / ')} entries cross-matched`
    : `Gaia DR3 ${fmt.int(s.n_gaia)} / AllWISE ${fmt.int(s.n_wise)} / VSX ${fmt.int(s.n_vsx)} entries cross-matched`;

  const archiveText =
    `IRSA SIA2 \u00b7 collection ${(rows[0] && rows[0].collection) || 'spherex_dr1'} \u00b7 ` +
    `${rows.length} cutout${rows.length === 1 ? '' : 's'} \u00b7 ` +
    `${s.depth_5sigma ? s.depth_5sigma.toFixed(3) : '--'} MJy/sr 5\u03c3 depth \u00b7 ` +
    catalogText;
  // P11 s6: chip colour by what the part is, matched on stable words (class only)
  const chipKind = (part) => (/\bSIA/.test(part) ? 'archive'
    : /^collection\b/.test(part) ? 'collection'
      : /\bcutouts?\b/.test(part) ? 'cutouts'
        : /\bdepth\b/.test(part) ? 'depth'
          : /cross-matched/.test(part) ? 'xmatch' : '');
  $('archive-line').innerHTML = archiveText.split(' \u00b7 ')
    .map((part) => {
      const kind = chipKind(part);
      return `<span class="archive-chip${kind ? ` archive-chip--${kind}` : ''}">${fmt.escape(part)}</span>`;
    }).join('');

  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="8" class="empty">No provenance recorded</td></tr>';
    return;
  }

  tbody.innerHTML = rows.map((r) => {
    const lam = r.wavelength_um ? r.wavelength_um.toFixed(3) : '--';
    const epoch = r.epoch
      ? `<span class="epoch-chip ${r.epoch > 1 ? 'e2' : ''}" data-epoch="${Number(r.epoch) || ''}">E${r.epoch}</span>` : '--';
    const obs = r.obs_id || (r.file || '').replace(/_cut\.fits$/, '');
    const link = r.url
      ? `<a href="${fmt.escape(r.url)}" target="_blank" rel="noopener"
            title="open the parent Level-2 file at IRSA">${fmt.escape(String(obs).slice(0, 20))} \u2197</a>`
      : fmt.escape(String(obs).slice(0, 20));
    const shape = Array.isArray(r.shape) ? `${r.shape[0]}\u00d7${r.shape[1]}` : '--';
    return `<tr>
      <td>${epoch}</td>
      <td>${fmt.escape(r.detector || '--')}</td>
      <td>${lam}</td>
      <td>${link}</td>
      <td>${fmt.escape(r.date || '--')}</td>
      <td>${shape}</td>
      <td>${fmt.bytes(r.bytes)}</td>
      <td title="${fmt.escape(r.url || '')}">IRSA \u00b7 ${fmt.escape(r.file || '')}</td>
    </tr>`;
  }).join('');
}

// --------------------------------------------------------- snapshot history
//
// Every published 12-hour snapshot is an immutable manifest with its own
// content-addressed dashboard objects.  The newest is always what the normal
// pipeline view shows; this control walks the retained previous_manifest chain
// and can replay those versions oldest -> latest.  It uses the same fetch
// helpers, rate limits, labels and browser cache as the latest-snapshot view.

const SNAPSHOT_PLAY_MS = 2500;       // keeps playback under 30 reads/minute
const SNAPSHOT_FRAME_LIMIT = 24;     // in-session frames kept per field

function formatSnapshotTime(value) {
  if (!value) return 'time unknown';
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return String(value);
  return parsed.toLocaleString([], {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

function snapshotFrameKey(target, manifest) {
  return `${target}|${manifest}`;
}

function snapshotHistoryAvailable() {
  // Historical dashboards come from the snapshot service, not the live
  // pipeline service: a direct-only static deployment has no history.
  return !STATIC_MODE || !!LIVE_API;
}

function renderSnapshotControls() {
  const group = $('snapshot-controls');
  const select = $('snapshot-select');
  const play = $('btn-snapshot-play');
  if (!group || !select || !play) return;
  const hist = state.snapshotHistory;
  const available = snapshotHistoryAvailable() && !state.live
    && offline.mode !== 'offline';
  const frames = hist.snapshots || [];

  let html = '<option value="">latest</option>';
  if (hist.loading && !frames.length) {
    html = '<option value="">loading history\u2026</option>';
  } else if (!available) {
    html = `<option value="">${state.live ? 'snapshot mode only'
      : (offline.mode === 'offline' ? 'unavailable offline' : 'no snapshot backend')}</option>`;
  } else if (hist.error && !frames.length) {
    html = '<option value="">history unavailable</option>';
  } else if (frames.length) {
    html = frames.map((snap) => {
      const label = snap.latest
        ? `Latest \u00b7 ${formatSnapshotTime(snap.published_at)}`
        : formatSnapshotTime(snap.published_at);
      return `<option value="${snap.latest ? '' : fmt.escape(snap.manifest)}"`
        + ` title="${fmt.escape(snap.published_at || '')}">${fmt.escape(label)}</option>`;
    }).join('');
  }
  select.innerHTML = html;
  const wanted = frames.some((snap) => (snap.latest ? '' : snap.manifest) === hist.selected)
    ? hist.selected : '';
  select.value = wanted;
  hist.selected = wanted;

  select.disabled = !available || hist.loading || frames.length < 1
    || (state.pipelineRunning && !hist.playing);
  play.disabled = !available || hist.loading || frames.length < 2
    || (state.pipelineRunning && !hist.playing);
  play.classList.toggle('playing', hist.playing);
  setText('snapshot-play-label', hist.playing ? 'Stop' : 'Play');
  const icon = play.querySelector('.snapshot-play-icon');
  if (icon) icon.innerHTML = hist.playing ? '&#9632;' : '&#9654;';

  const hours = hist.retentionHours;
  const retention = hours
    ? (hours >= 48 && hours % 24 === 0
      ? `, ${hours / 24} days retained`
      : `, ${hours} h retained`)
    : '';
  group.title = hist.error
    ? `Snapshot history: ${hist.error}`
    : (hist.playing
      ? 'Replaying retained snapshots oldest to latest; click Stop to keep the current frame'
      : `Previous published snapshots for this field${retention}; Play steps oldest to latest`);
}

async function loadSnapshotHistory(target, { keepSelection = false } = {}) {
  const hist = state.snapshotHistory;
  if (!target) {
    // Never ask the API for "whatever is default": that fallback is WISE 0855.
    hist.loading = false;
    hist.snapshots = [];
    hist.selected = '';
    hist.error = 'choose a field first';
    renderSnapshotControls();
    return;
  }
  if (hist.target !== target) {
    stopSnapshotPlayback({ resetScale: false });
    hist.target = target;
    hist.snapshots = [];
    hist.selected = '';
    hist.error = '';
    state.snapshotFrames.clear();
  }
  hist.error = '';
  if (!snapshotHistoryAvailable()) {
    hist.loading = false;
    hist.error = 'this deployment has no snapshot backend';
    renderSnapshotControls();
    return;
  }
  if (state.live) {
    hist.loading = false;
    hist.error = 'turn off Fresh IRSA to view published snapshot history';
    renderSnapshotControls();
    return;
  }
  if (offline.mode === 'offline') {
    hist.loading = false;
    hist.error = 'reconnect to list the published snapshots';
    renderSnapshotControls();
    return;
  }
  hist.loading = true;
  renderSnapshotControls();
  try {
    const response = await fetchApi('snapshot-history', target);
    if (!response.ok) {
      const problem = await response.json().catch(() => ({}));
      const code = response.status;
      throw new Error([problem.error, problem.detail].filter(Boolean).join(' ')
        || (code === 504
          ? 'the snapshot API timed out (HTTP 504) — redeploy or restart the Cloud Run API'
          : `HTTP ${code}`));
    }
    const data = await response.json();
    if (hist.target !== target) return;
    hist.snapshots = (data.snapshots || [])
      .filter((snap) => snap && snap.manifest && snap.dashboard);
    hist.retentionHours = data.retention_hours;
    if (!keepSelection
        || !hist.snapshots.some((snap) => (snap.latest ? '' : snap.manifest) === hist.selected)) {
      hist.selected = '';
    }
  } catch (error) {
    hist.snapshots = [];
    hist.selected = '';
    hist.error = error.message;
    setText('footer-status', `snapshot history unavailable: ${error.message}`);
  } finally {
    if (hist.target === target) {
      hist.loading = false;
      renderSnapshotControls();
    }
  }
}


// Carry the selected catalogue object or detection from one snapshot to the
// next, so playback shows that object's motion/dipole/monopole rather than an
// unrelated marker.  Matches within 10 arcsec and draws the existing ring.
function focusForSnapshot(data) {
  const focus = state.focus;
  if (!focus || !data || !data.map) return;
  const npix = data.map.npix;
  const inside = (point) => point && Number.isFinite(point.x)
    && Number.isFinite(point.y) && point.x >= 0 && point.x <= npix
    && point.y >= 0 && point.y <= npix;
  const pos = skyToPixel(focus.ra, focus.dec, data.map);
  state.highlight = inside(pos) ? { x: pos.x, y: pos.y } : null;

  let best = -1;
  let bestSep = Infinity;
  (data.detections || []).forEach((det, index) => {
    if (!Number.isFinite(det.ra) || !Number.isFinite(det.dec)) return;
    const sep = historySeparationArcsec(det.ra, det.dec, focus.ra, focus.dec);
    if (sep < bestSep) { bestSep = sep; best = index; }
  });

  let point = null;
  let pointRa = focus.ra;
  let pointDec = focus.dec;
  let label = focus.label || '';
  if (best >= 0 && bestSep <= 10) {
    const det = data.detections[best];
    const detPos = skyToPixel(det.ra, det.dec, data.map);
    if (inside(detPos)) {
      point = detPos;
      pointRa = det.ra;
      pointDec = det.dec;
      label = `${det.kind || 'detection'} ${Number.isFinite(det.snr)
        ? det.snr.toFixed(1) : ''}`.trim();
    }
    state.selected = best;
    renderVerdict(det);
    document.querySelectorAll('#detections-body tr')
      .forEach((tr, index) => tr.classList.toggle('selected', index === best));
  } else {
    state.selected = -1;
    if (inside(pos)) point = pos;
  }

  // Keep one point per published version, so replay draws the object's path
  // across snapshots without duplicating a frame that was rendered twice.
  if (point) {
    const stamp = data.snapshot_meta?.manifest
      || data.snapshot_meta?.published_at
      || data.generated_at || '';
    const trail = state.snapshotTrail;
    const last = trail[trail.length - 1];
    if (!last || last.stamp !== stamp) {
      trail.push({
        x: point.x, y: point.y, ra: pointRa, dec: pointDec, label, stamp,
        time: data.snapshot_meta?.published_at || data.generated_at || '',
      });
      if (trail.length > 24) trail.shift();
    }
  }
}

async function loadSnapshotFrame(snapshot, { preserveView = true, quiet = false } = {}) {
  const hist = state.snapshotHistory;
  if (!snapshot || snapshot.latest) {
    hist.selected = '';
    renderSnapshotControls();
    return runPipeline(null, null, null,
      { preserveView, quiet, suppressHistory: quiet });
  }
  hist.selected = snapshot.manifest;
  renderSnapshotControls();
  return runPipeline(null, null, null,
    { snapshotMeta: snapshot, preserveView, quiet });
}

function stopSnapshotPlayback({ resetScale = true } = {}) {
  const hist = state.snapshotHistory;
  if (hist.timer) {
    window.clearTimeout(hist.timer);
    hist.timer = null;
  }
  const wasPlaying = hist.playing;
  hist.playing = false;
  hist.runId += 1;
  if (resetScale && state.snapshotScaleLock) {
    state.snapshotScaleLock = null;
    if (state.data) {
      rebuildLayers();
      draw();
    }
  }
  if (wasPlaying) renderSnapshotControls();
}

async function startSnapshotPlayback() {
  const hist = state.snapshotHistory;
  if (hist.playing) {
    stopSnapshotPlayback();
    setText('footer-status', 'snapshot replay stopped');
    return;
  }
  const frames = (hist.snapshots || []).slice().reverse();   // oldest -> latest
  if (frames.length < 2 || !snapshotHistoryAvailable() || state.live
      || offline.mode === 'offline' || state.pipelineRunning) return;
  if (state.viewMode === 'sky') switchView('field');
  stopSnapshotPlayback({ resetScale: false });
  hist.playing = true;
  hist.runId += 1;
  const runId = hist.runId;
  state.snapshotScaleLock = null;      // captured after the first frame
  state.snapshotTrail = [];
  hist.selected = frames[0].latest ? '' : frames[0].manifest;
  renderSnapshotControls();
  setText('footer-status',
    `snapshot replay: ${frames.length} versions, oldest to latest`);

  const finish = (message) => {
    if (hist.runId !== runId) return;
    hist.playing = false;
    hist.timer = null;
    // Keep the frozen scale so the last frame stays directly comparable;
    // Stop, Run Pipeline and a field change release it.
    renderSnapshotControls();
    setText('footer-status', message);
  };

  const step = async (index) => {
    if (!hist.playing || hist.runId !== runId) return;
    if ($('target-select').value !== hist.target) {
      finish('snapshot replay stopped: the field changed');
      return;
    }
    const snapshot = frames[index];
    try {
      const rendered = await loadSnapshotFrame(snapshot,
        { preserveView: index > 0, quiet: true });
      if (rendered === false) {
        finish('snapshot replay stopped: that frame could not be loaded');
        return;
      }
    } catch (error) {
      finish(`snapshot replay stopped: ${error.message}`);
      return;
    }
    if (!hist.playing || hist.runId !== runId) return;
    if (index === 0) {
      // Freeze the first frame's stretch so later dipoles/monopoles are
      // compared against the same intensity scale instead of re-normalising.
      state.snapshotScaleLock = JSON.parse(JSON.stringify(state.scaling));
    }
    setText('footer-status',
      `snapshot replay ${index + 1}/${frames.length} \u00b7 ` +
      `${formatTimestamp(snapshot.published_at || snapshot.created_at)}`);
    if (index + 1 >= frames.length) {
      finish(`snapshot replay complete: ${frames.length} versions, oldest to latest`);
      return;
    }
    hist.timer = window.setTimeout(() => step(index + 1), SNAPSHOT_PLAY_MS);
  };
  step(0);
}

// --------------------------------------------------------------- pipeline IO

async function runPipeline(preloadedData = null, preloadedElapsed = null,
                           savedEntry = null, options = {}) {
  let statusPromise = null;   // fetched alongside the dashboard
  let fromSavedCopy = false;  // served by sw.js from this device's offline copy
  if (state.pipelineRunning) return false;
  const snapshotMeta = options.snapshotMeta || null;
  const preserveView = !!options.preserveView;
  const target = $('target-select').value;
  if (!target) {
    // No registered target and no custom field: never guess a field (the old
    // API default made this silently load WISE 0855).
    setStatus('STANDBY \u00b7 NO FIELD SELECTED', 'error');
    setText('map-hint', 'choose a target or load a field from coordinates');
    return false;
  }
  state.pipelineRunning = true;
  $('btn-run').disabled = true;
  const pipelineStarted = performance.now();
  const progress = startActionProgress(snapshotMeta
    ? `Loading snapshot from ${formatSnapshotTime(snapshotMeta.published_at)}`
    : (state.live
      ? 'Starting a fresh IRSA request'
      : 'Loading the selected field data'));
  let streamed = null;
  if (state.target !== target) {
    state.recovery = null;
    state.focus = null;          // a different field: drop the old highlight
    state.snapshotScaleLock = null;
    state.snapshotTrail = [];
    state.snapshotHistory.target = target;
    state.snapshotHistory.snapshots = [];
    state.snapshotHistory.selected = '';
    state.snapshotHistory.error = '';
    state.snapshotFrames.clear();
  }
  state.target = target;
  show('map-loader');
  setStatus(snapshotMeta
    ? `LOADING SNAPSHOT \u00b7 ${target.replace(/_/g, ' ').toUpperCase()}`
    : `LOADING ${target.replace(/_/g, ' ').toUpperCase()} \u00b7 FIELD DATA`,
  'busy');
  setText('map-hint', snapshotMeta
    ? `loading the published snapshot from ${formatTimestamp(
      snapshotMeta.published_at || snapshotMeta.created_at)}\u2026`
    : (state.live
      ? 'fetching archive cutouts and running the pipeline\u2026'
      : (STATIC_MODE && LIVE_API
        ? 'loading the latest published cloud snapshot\u2026'
        : 'loading field data\u2026')));
  setText('footer-status', `pipeline: ${target}`);
  setText('card-total', ' ');
  const detBody = document.getElementById('detections-body');
  if (detBody) {
    detBody.classList.add('skeleton');
    detBody.innerHTML =
      '<tr class="skel-row"><td></td><td colspan="10"><span class="skel-note">loading detections…</span></td></tr>' +
      Array.from({ length: 3 }, () =>
        '<tr class="skel-row"><td><span class="skel-bar"></span></td>' +
        Array.from({ length: 4 }, () => '<td><span class="skel-bar"></span></td>').join('') +
        '<td colspan="6"></td></tr>').join('');
  }
  // Skeleton: flat bars at the value's real size, removed when values land.
  for (const id of ['card-total', 'card-unknown', 'card-snr', 'card-baseline']) {
    const el = document.getElementById(id);
    if (el) { el.classList.add('skeleton'); el.textContent = ' '; }
  }
  document.getElementById('card-unknown')?.closest('.card')?.classList.remove('has-hit');

  try {
    let data = preloadedData;
    if (!data) {
      if (snapshotMeta) {
        const key = snapshotFrameKey(target, snapshotMeta.manifest);
        data = state.snapshotFrames.get(key) || null;
        if (data) {
          progress.update('Using this session\u2019s saved copy of that snapshot');
        } else {
          const resp = await fetchApi('dashboard', target,
            { snapshot: snapshotMeta.manifest });
          if (!resp.ok) {
            const problem = await resp.json().catch(() => ({}));
            throw new Error([problem.error, problem.detail]
              .filter(Boolean).join(' ')
              || `Request failed: HTTP ${resp.status}`);
          }
          data = await resp.json();
          state.snapshotFrames.set(key, data);
          while (state.snapshotFrames.size > SNAPSHOT_FRAME_LIMIT) {
            state.snapshotFrames.delete(state.snapshotFrames.keys().next().value);
          }
        }
      } else if (state.live) {
        streamed = await fetchProgressApi('dashboard', target, (event) => {
          progress.update(event.message || 'Live pipeline is running');
          setText('map-hint', event.message || 'Live pipeline is running');
        });
        if (!streamed.unsupported) {
          if (!streamed.ok) {
            const problem = streamed.data || {};
            throw new Error([problem.error, problem.hint, problem.detail]
              .filter(Boolean).join(' ') || `Request failed: HTTP ${streamed.status}`);
          }
          data = streamed.data;
        } else {
          progress.update('This API has no progress stream; requesting the live endpoint directly');
          const resp = await fetchApi('dashboard', target);
          if (!resp.ok) {
            const problem = await resp.json().catch(() => ({}));
            throw new Error([problem.error, problem.hint, problem.detail]
              .filter(Boolean).join(' ') || `Request failed: HTTP ${resp.status}`);
          }
          data = await resp.json();
        }
      } else {
        // The freshness status is independent of the dashboard: request both
        // at once instead of one after the other.
        statusPromise = fetchApi('status', target).catch((e) => e);
        const resp = await fetchApi('dashboard', target);
        fromSavedCopy = resp.headers.get('X-SPX-Source') === 'offline-copy';
        if (!resp.ok) {
          const problem = await resp.json().catch(() => ({}));
          throw new Error([problem.error, problem.hint, problem.detail]
            .filter(Boolean).join(' ') || `Request failed: HTTP ${resp.status}` +
              (resp.status === 404 ? ' — or tick “Live from IRSA”' : ''));
        }
        data = await resp.json();
      }
    } else {
      progress.update('Rendering the field data');
    }
    if (data.error) {
      progress.update(data.error);
      setText('map-hint', data.error);
      setStatus('ERROR \u00b7 NO DATA', 'error');
      state.data = null;
      state.offscreen = {};
      draw();
      updateMapEmpty();
      hide('map-loader');
      return false;
    }
    if (snapshotMeta) {
      // A historical dashboard is immutable; today's refresh status does not
      // describe it, so do not fetch or attach it.
      data.freshness = { refresh_attempt: { status: 'historical-snapshot' } };
      data.snapshot_meta = snapshotMeta;
    } else if (data.source === 'scheduled') {
      try {
        const statusResponse = await (statusPromise || fetchApi('status', target));
        if (statusResponse instanceof Error) throw statusResponse;
        if (!statusResponse.ok) throw new Error(`HTTP ${statusResponse.status}`);
        data.freshness = await statusResponse.json();
      } catch (error) {
        data.freshness = { refresh_attempt: { status: 'unavailable' } };
        console.warn('Cloud refresh status is unavailable:', error.message);
      }
    }

    const sameField = !!(state.data && data.map && state.data.map
      && state.data.target === data.target
      && state.data.map.npix === data.map.npix);
    if (!snapshotMeta && !preserveView) state.snapshotTrail = [];
    state.data = data;
    state.selected = data.detections.length ? 0 : -1;
    rebuildLayers(preserveView && !!state.snapshotScaleLock);
    if (!(preserveView && sameField)) fitView();
    updateZoomLabel();
    draw();

    // Each panel renders independently: a problem in one must not blank the page.
    const failures = [];
    const safe = (label, fn) => {
      try { fn(); } catch (err) {
        failures.push(label);
        console.error(`render failed: ${label}`, err);
      }
    };
    safe('target-meta', () => renderTargetMeta(data));
    safe('cards', () => renderCards(data));
    safe('stats', () => renderStats(data));
    safe('detections', () => renderTable(data.detections));
    safe('detection-strip', () => renderDetStrip(data));
    updateMapEmpty();
    safe('pairs', () => renderPairs(data));
    safe('catalogue', () => renderObjects(data));
    safe('charts', () => renderCharts(data));
    safe('history', () => renderHistory(data));
    safe('provenance', () => renderProvenance(data));
    safe('mosaic', () => updateMosaicTile(data));
    safe('verdict', () => renderVerdict(data.detections[0] || null));
    safe('focus', () => focusForSnapshot(data));
    safe('coverage', () => renderCoverage(data));
    safe('expert-access', () => renderExpertAccess(data));
    safe('map-summary', () => describeMap(data));
    safe('vet-card', () => refreshOpenVetCard());
    safe('m3-sync', () => syncM3AfterFieldLoad(data));
    if (failures.length) {
      console.error('panels that failed to render:', failures.join(', '));
    }
    if (state.selected >= 0) {
      document.querySelectorAll('#detections-body tr')
        .forEach((tr) => tr.classList.toggle('selected', parseInt(tr.dataset.index, 10) === state.selected));
    }
    if (state.focus) draw();

    let freshness;
    if (snapshotMeta) {
      const when = formatTimestamp(
        snapshotMeta.published_at || snapshotMeta.created_at);
      freshness = snapshotMeta.latest
        ? `latest published snapshot \u00b7 ${when}`
        : `historical snapshot \u00b7 ${when}`;
      setText('cloud-support-freshness',
        'Snapshot history compares the retained published versions of this field.');
    } else if (data.source === 'scheduled') {
      const freshnessParts = ['published Cloud snapshot'];
      const processedAt = data.freshness?.field_last_processed_at
        || data.generated_at;
      freshnessParts.push(processedAt
        ? `field last processed ${formatTimestamp(processedAt)}`
        : 'field processing time unavailable');
      if (data.freshness?.field_last_checked_at) {
        freshnessParts.push(
          `last checked ${formatTimestamp(data.freshness.field_last_checked_at)}`);
      }
      if (data.freshness?.snapshot_published_at) {
        freshnessParts.push(
          `snapshot published ${formatTimestamp(data.freshness.snapshot_published_at)}`);
      }
      freshness = freshnessParts.join('; ');
      const supportTimes = [];
      if (data.freshness?.catalogs_last_checked_at) {
        supportTimes.push(
          `Catalogs checked ${formatTimestamp(data.freshness.catalogs_last_checked_at)}`);
      }
      if (data.freshness?.neowise_last_updated_at) {
        supportTimes.push(
          `NEOWISE/AllWISE updated ${formatTimestamp(
            data.freshness.neowise_last_updated_at)}`);
      }
      setText('cloud-support-freshness', supportTimes.join(' · '));
    } else if (data.source === 'live') {
      freshness = 'fresh SPHEREx cutouts from IRSA';
      setText('cloud-support-freshness', '');
    } else {
      freshness = data.generated_at
        ? `cache \u00b7 ${formatTimestamp(data.generated_at)}`
        : 'local cache';
      setText('cloud-support-freshness', '');
    }
    if (data.irsa_check) freshness = `${irsaCheckText(data.irsa_check)}; ${freshness}`;
    if (savedEntry) {
      freshness = `history snapshot (${formatTimestamp(savedEntry.saved_at)})`;
    }
    const missingCatalogs = unavailableCatalogs(data);
    if (missingCatalogs.length) {
      freshness += `; ${missingCatalogs.join(', ')} catalogue unavailable for this run, ` +
        'so matches against it are missing';
    }
    const offlineView = fromSavedCopy && offline.mode === 'offline';
    if (offlineView) {
      freshness = `offline copy (${formatTimestamp(offline.meta?.saved_at)}); ${freshness}`;
    }
    setText('map-hint',
      `${data.common} \u00b7 ${data.n_epoch1}+${data.n_epoch2} exposures \u00b7 ` +
      `${data.map.fov_arcmin}' field \u00b7 ${freshness}`);
    const processedAt = data.freshness?.field_last_processed_at
      || (data.source === 'scheduled' ? data.generated_at : null);
    progress.update(snapshotMeta
      ? `Snapshot from ${formatTimestamp(
        snapshotMeta.published_at || snapshotMeta.created_at)} loaded`
      : data.irsa_check?.reused_snapshot
        ? `IRSA checked in ${(streamed?.elapsedSeconds
          ?? (performance.now() - pipelineStarted) / 1000).toFixed(1)} s: snapshot up to date`
        : data.source === 'live'
          ? `IRSA pipeline complete in ${(streamed?.elapsedSeconds
            ?? preloadedElapsed
            ?? (performance.now() - pipelineStarted) / 1000).toFixed(1)} s`
          : (data.source === 'scheduled'
            ? (processedAt
              ? `Snapshot loaded (${formatTimestamp(processedAt)})`
              : 'Snapshot loaded')
            : (data.generated_at
              ? `Loaded from cache (${formatTimestamp(data.generated_at)})`
              : 'Loaded from local cache')));
    setStatus(savedEntry ? 'HISTORY \u00b7 SAVED'
      : offlineView ? (deviceOffline() ? 'OFFLINE \u00b7 SAVED COPY' : 'SERVER DOWN \u00b7 SAVED COPY')
        : snapshotMeta ? `SNAPSHOT \u00b7 ${snapshotMeta.latest ? 'READY' : 'HISTORY'}`
          : data.source === 'scheduled' ? 'SNAPSHOT \u00b7 READY'
            : 'CACHE \u00b7 READY', offlineView || savedEntry ? 'busy' : undefined);
    if (savedEntry) progress.update(`Opened the saved result from ${formatTimestamp(savedEntry.saved_at)}`);
    // A fresh IRSA run of a registered field is research work: keep it.
    if (!preloadedData && state.live && data.source === 'live') {
      historySave({ kind: 'fresh', target, name: data.common, ra: data.ra, dec: data.dec,
        data, irsaCheck: data.irsa_check || null });
    }
    setText('footer-status',
      `${target} \u00b7 ${data.detections.length} detections \u00b7 ` +
      (snapshotMeta
        ? `snapshot ${formatTimestamp(snapshotMeta.published_at || snapshotMeta.created_at)}`
        : `${data.source === 'scheduled' ? 'published' : 'computed'} ` +
          `${data.generated_at || 'time unknown'}`));
    document.title = `${data.common} -- SPHERExLens`;
    // Refresh the history list after a normal latest-snapshot load.  Historical
    // frames and saved research results keep the list they already have.
    if (!snapshotMeta && !savedEntry && !state.live && !MOCK_V2
        && !state.customFields[target] && !options.suppressHistory) {
      loadSnapshotHistory(target);
    }
    return true;
  } catch (e) {
    setText('map-hint', 'Request failed: ' + e.message);
    progress.update('Request failed: ' + e.message);
    setStatus('ERROR \u00b7 REQUEST FAILED', 'error');
    state.data = null;
    state.offscreen = {};
    draw();
    updateMapEmpty();
    return false;
  } finally {
    progress.stop();
    hide('map-loader');
    state.pipelineRunning = false;
    $('btn-run').disabled = false;
    renderSnapshotControls();
  }
}

async function openFieldAt(ra, dec, name) {
  if (!Number.isFinite(ra) || !Number.isFinite(dec)
      || ra < 0 || ra > 360 || dec < -90 || dec > 90) {
    setText('field-hint', 'enter RA in [0, 360] and Dec in [-90, 90] degrees');
    return false;
  }
  const params = {
    ra: String(ra),
    dec: String(dec),
    name,
    slots: '4',
  };
  // Coordinates opened before: show the saved result at once.
  if (!researchHistory.loaded) await historyRefresh();
  const saved = historyFindField(ra, dec, params);
  if (saved && await openHistoryEntry(saved)) {
    const when = formatTimestamp(saved.saved_at);
    if (offline.mode === 'offline' || !backendAvailable()) {
      setText('field-hint', `saved result from ${when} (${offlineWhy().toLowerCase()}: opened from History)`);
      return true;
    }
    if (saved.fingerprint) params.known = saved.fingerprint;
    setText('field-hint', `saved result from ${when} shown · checking IRSA for new images…`);
  } else if (offline.mode === 'offline') {
    setText('field-hint',
      `${offlineWhy().toLowerCase()}, and these coordinates are not in History \u2014 new fields need IRSA`);
    return false;
  }
  if (!backendAvailable()) {
    setText('field-hint', 'this needs a backend — set data-api-base to your API URL');
    return false;
  }
  if (!saved) setText('field-hint', 'fetching cutouts from IRSA…');
  const started = performance.now();
  const progress = startActionProgress(saved
    ? 'Checking IRSA for new images at these coordinates'
    : 'Querying IRSA for the custom field');
  if (!saved) show('map-loader');
  try {
    const streamed = await fetchProgressApi('field', null, (event) => {
      progress.update(event.message || 'Custom-field pipeline is running');
      setText('field-hint', event.message || 'Custom-field pipeline is running');
    }, params);
    let data;
    let elapsed = streamed.elapsedSeconds;
    if (!streamed.unsupported) {
      if (!streamed.ok) {
        const problem = streamed.data || {};
        throw new Error(problem.error || problem.detail || `HTTP ${streamed.status}`);
      }
      data = streamed.data;
    } else {
      progress.update('This API has no progress stream; requesting the field endpoint');
      const q = new URLSearchParams(params);
      const resp = await fetch(
        `${LIVE_PIPELINE_API || LIVE_API || `${API_BASE}/api`}/field?${q}`,
        { cache: 'no-store' });
      data = await resp.json();
      if (!resp.ok || data.error) {
        throw new Error(data.error || `HTTP ${resp.status}`);
      }
      elapsed = (performance.now() - started) / 1000;
    }
    if (data.unchanged && saved) {
      const check = data.irsa_check || {};
      const message = `IRSA checked: same ${check.irsa_rows} images as your saved result ` +
        `from ${formatTimestamp(saved.saved_at)}, so nothing was reprocessed`;
      setText('field-hint', message);
      progress.update(message);
      await historyUpdate(saved.id, { irsa_check: check, last_checked_at: check.checked_at });
      return true;
    }
    if (!data.dashboard) throw new Error('Backend response omitted the field dashboard');
    const sel = $('target-select');
    if (![...sel.options].some((option) => option.value === data.target)) {
      const option = document.createElement('option');
      option.value = data.target;
      option.textContent = `${data.common} (${data.ra.toFixed(2)}, ${data.dec.toFixed(2)})`;
      sel.appendChild(option);
    }
    sel.value = data.target;
    state.fieldCoordinates = { ra: data.ra, dec: data.dec, name: data.common };
    state.customFields[data.target] = state.fieldCoordinates;
    progress.update(`${data.common}: IRSA field processing complete`);
    const catalogText = catalogSummary(data.dashboard);
    setText('field-hint',
      `${data.common}: ${data.n_detections} detections, max ${data.max_snr}σ, ` +
      `${data.n_exposures} exposures, ${data.n_epochs} epoch(s)` +
      (catalogText ? ` · ${catalogText}` : '') +
      (saved ? ' · IRSA had new images, so this is a fresh result' : ''));
    historySave({ kind: 'field', target: data.target, name: data.common,
      ra: data.ra, dec: data.dec, params: { slots: params.slots },
      data: data.dashboard, irsaCheck: data.irsa_check || null });
    state.mosaic = null;
    progress.stop();
    await runPipeline(data.dashboard, elapsed);
    return true;
  } catch (e) {
    setText('field-hint', 'failed: ' + e.message);
    progress.update('Custom-field request failed: ' + e.message);
    return false;
  } finally {
    progress.stop();
    hide('map-loader');
  }
}

function refreshSelectedTarget() {
  stopSnapshotPlayback({ resetScale: false });
  const custom = state.customFields[$('target-select').value];
  if (custom) {
    openFieldAt(custom.ra, custom.dec, custom.name);
    return;
  }
  state.fieldCoordinates = null;
  runPipeline();
}

function renderRecoveryResult(data, savedLabel = null) {
  const grid = data.grid || [];
  state.recovery = grid;
  const lines = grid.slice(0, 6).map((g) =>
    `SNR ${String(g.snr).padStart(2)} \u00b7 \u03bc ${String(g.mu).padStart(2)}\u2033/yr \u2192 ${(g.recovery * 100).toFixed(0)}%`);
  const best = grid.reduce((a, b) => (b.recovery > (a ? a.recovery : -1) ? b : a), null);
  if (best) lines.push(`peak ${(best.recovery * 100).toFixed(0)}% at SNR ${best.snr}, \u03bc ${best.mu}\u2033/yr`);
  const saved = data.source === 'scheduled';
  const sourceLabel = saved ? 'Saved scheduled result'
    : (data.source === 'live' ? 'Fresh IRSA run' : 'Cached-cutout run');
  lines.unshift(`${sourceLabel}: ${grid.length}/24 cells` +
    (data.generated_at ? ` \u00b7 ${formatTimestamp(data.generated_at)}` : ''));
  setText('recovery-out', lines.join('\n'));
  $('recovery-out').style.whiteSpace = 'pre-line';
  drawRecoveryChart(grid);
  const complete = grid.length === 24 ? 'complete' : 'incomplete';
  const message = saved
    ? `Saved recovery grid loaded: ${grid.length}/24 cells; generated ${formatTimestamp(data.generated_at)}`
    : `Recovery ${complete}: ${grid.length}/24 cells` +
      (data.generated_at ? `; finished ${formatTimestamp(data.generated_at)}` : '');
  setText('footer-status', `recovery: ${complete} \u00b7 ${grid.length}/24 cells`);
  if (savedLabel) setText('recovery-out', `${savedLabel}\n${$('recovery-out').textContent}`);
  return savedLabel ? `${savedLabel}: ${grid.length}/24 cells` : message;
}

async function runRecovery() {
  if (state.recoveryRunning) return;
  state.recoveryRunning = true;
  $('btn-recovery').disabled = true;
  const target = $('target-select').value;
  const progress = startActionProgress(state.live
    ? 'Starting fresh IRSA retrieval for recovery'
    : (STATIC_MODE && LIVE_API
      ? 'Loading the published recovery result'
      : 'Running recovery from local cached cutouts'));
  setText('recovery-out', state.live
    ? 'fetching fresh IRSA cutouts before recovery\u2026'
    : (STATIC_MODE && LIVE_API
      ? 'loading the saved scheduled recovery result\u2026'
      : 'running injection-recovery from cached cutouts\u2026'));
  setText('footer-status', `recovery: ${target}`);
  try {
    let data;
    if (state.live || (!STATIC_MODE && offline.mode !== 'offline')) {
      const source = state.live ? 'live' : 'cache';
      const streamed = await fetchProgressApi('recovery', target, (event) => {
        progress.update(event.message || 'Recovery is running');
        setText('recovery-out', event.message || 'Recovery is running');
      }, { source });
      if (!streamed.unsupported) {
        if (!streamed.ok) {
          const problem = streamed.data || {};
          throw new Error([problem.error, problem.hint]
            .filter(Boolean).join(' ') || `HTTP ${streamed.status}`);
        }
        data = streamed.data;
      } else {
        progress.update('This API has no progress stream; requesting the live endpoint directly');
        const resp = await fetchApi('recovery', target);
        if (!resp.ok) {
          const problem = await resp.json().catch(() => ({}));
          throw new Error([problem.error, problem.hint]
            .filter(Boolean).join(' ') || `HTTP ${resp.status}`);
        }
        data = await resp.json();
      }
    } else {
      const resp = await fetchApi('recovery', target);
      if (!resp.ok) {
        const problem = await resp.json().catch(() => ({}));
        throw new Error([problem.error, problem.hint]
          .filter(Boolean).join(' ') || `HTTP ${resp.status}`);
      }
      data = await resp.json();
    }
    if (data.error) {
      throw new Error(data.error);
    }
    const message = renderRecoveryResult(data);
    progress.update(message);
    if (state.live && data.source === 'live') {
      historySave({ kind: 'recovery', target, name: `${fieldLabel(target)} recovery`,
        ra: state.data?.ra, dec: state.data?.dec, data });
    }
  } catch (e) {
    setText('recovery-out', 'Recovery failed: ' + e.message);
    progress.update('Recovery failed: ' + e.message);
    setText('footer-status', `recovery failed: ${target}`);
  } finally {
    progress.stop();
    state.recoveryRunning = false;
    $('btn-recovery').disabled = false;
  }
}


// ------------------------------------------------------------- hover tips

function hideTooltip() {
  const tip = $('map-tip');
  if (tip) tip.classList.add('hidden');
}

function showTooltip(lines, mx, my) {
  const tip = $('map-tip');
  if (!tip) return;
  tip.innerHTML = lines.join('<br>');
  tip.style.left = `${mx}px`;
  tip.style.top = `${my}px`;
  tip.classList.remove('hidden');
}

function nearestObject(x, y, maxPx) {
  if (!state.data) return null;
  const objs = state.data.field_objects || [];
  let best = null, bestD = maxPx * maxPx;
  objs.forEach((o) => {
    if (o.in_field === false) return;
    const dx = o.x - x, dy = o.y - y;
    const d = dx * dx + dy * dy;
    if (d < bestD) { bestD = d; best = o; }
  });
  return best;
}

function updateHover(mx, my) {
  if (state.viewMode === 'sky') {
    const hit = state.tileRects.find((r) => mx >= r.x && mx <= r.x + r.w
      && my >= r.y && my <= r.y + r.h);
    state.hoverTile = hit ? hit.tile.target : null;
    if (hit) {
      const t = hit.tile;
      if (t.available === false) {
        showTooltip([
          `<b>${fmt.escape(t.common || t.target)}</b>`,
          `RA ${fmt.ra(t.ra)}  Dec ${fmt.dec(t.dec)}`,
          'comparison unavailable',
          fmt.escape(t.reason || 'no comparable epoch data'),
          'click to view the field status',
        ], mx, my);
        return;
      }
      showTooltip([
        `<b>${fmt.escape(t.common || t.target)}</b>`,
        `RA ${fmt.ra(t.ra)}  Dec ${fmt.dec(t.dec)}`,
        `${t.n_detections} detections · max ${t.max_snr ?? '--'}σ`,
        `known ${t.n_known} · candidate ${t.n_candidate}`,
        `${t.n_exposures} exposures · ${t.n_epochs} epoch(s) · ${t.baseline_days ?? '--'} d`,
        'click to open this field',
      ], mx, my);
    } else {
      hideTooltip();
    }
    return;
  }

  const { x, y } = toImage(mx, my);
  if (!state.data || x < 0 || y < 0 || x > currentNpix() || y > currentNpix()) {
    hideTooltip();
    return;
  }

  const det = nearestDetection(x, y, 7);
  if (det) {
    const cat = categoryOf(det);
    showTooltip([
      `<b>${fmt.escape(det.kind)}</b> · ${cat ? CATEGORY_INFO[cat].label : fmt.escape(det.verdict)}`,
      `SNR ${fmt.num(det.snr, 1)}σ${det.pair ? ' · ' + fmt.escape(det.pair) : ''}`,
      `RA ${fmt.num(det.ra, 5)}  Dec ${fmt.num(det.dec, 5)}`,
      (det.reasons && det.reasons[0]) ? fmt.escape(det.reasons[0])
        : (det.verdict === 'KNOWN'
          ? `matched: ${Object.keys(det.matches || {}).join(', ')}`
          : 'no catalogue match — follow-up'),
    ], mx, my);
    return;
  }

  const obj = nearestObject(x, y, 6);
  if (obj) {
    const extra = [];
    if (obj.vsx_label) extra.push(fmt.escape(obj.vsx_label) + (obj.period_d ? ` · P ${fmt.num(obj.period_d, 1)} d` : ''));
    if (obj.dist_pc) extra.push(`${fmt.num(obj.dist_pc, 1)} pc${obj.nearby ? ' (nearby)' : ''}`);
    if (obj.colour_class) extra.push(`W1−W2 ${obj.w1_w2}: ${fmt.escape(obj.colour_class)}`);
    if (obj.moved_arcsec) extra.push(`moved ${fmt.num(obj.moved_arcsec, 1)}″ since catalogue epoch`);
    if (obj.gaia_variable) extra.push('Gaia flags it VARIABLE');
    showTooltip([
      `<b>${fmt.escape(obj.verdict)}</b>${obj.name ? ' · ' + fmt.escape(obj.name) : ''}`,
      `RA ${fmt.num(obj.ra, 5)}  Dec ${fmt.num(obj.dec, 5)}`,
      obj.mag != null ? `mag ${fmt.num(obj.mag, 2)}` : 'mag —',
      (obj.catalogs || []).length ? `catalogues: ${obj.catalogs.join(', ')}` : 'not in any catalogue',
      ...extra,
      obj.detected ? `SPHEREx sees it change (${fmt.num(obj.snr, 1)}σ)` : 'no change detected',
    ], mx, my);
    return;
  }

  hideTooltip();
}

function nearestDetection(x, y, maxPx) {
  const dets = (state.data && state.data.detections) || [];
  let best = null, bestD = maxPx * maxPx;
  dets.forEach((d) => {
    const pos = d.position || [0, 0];
    const dx = pos[1] - x, dy = pos[0] - y;
    const dd = dx * dx + dy * dy;
    if (dd < bestD) { bestD = dd; best = d; }
  });
  return best;
}

function updateMosaicTile(data) {
  if (!state.mosaic || !state.mosaic.tiles) return;
  if (data.source === 'live' || data.snapshot_meta) return;
  const tile = state.mosaic.tiles.find((t) => t.target === data.target);
  if (!tile) return;
  tile.n_detections = (data.stats || {}).n_detections;
  tile.n_known = (data.stats || {}).n_known;
  tile.n_candidate = (data.stats || {}).n_candidate;
  tile.max_snr = (data.stats || {}).max_snr;
  tile.source = data.source || 'cache';
  if (state.viewMode === 'sky') draw();
}

// ------------------------------------------------------------ all-sky view

state.viewMode = 'field';
state.mosaic = null;
state.tileRects = [];
state.hoverTile = null;
// IRSA-fresh all-sky: tiles fetched one field at a time this session.
state.liveSky = { tiles: {}, runId: 0, active: new Set(), total: 0, lastMessage: '' };
// Fields fetched from IRSA at the same time in the fresh all-sky view. Each
// runs on its own Cloud Run instance; 6 also matches the browser's
// connection limit for one plain-HTTP host (local development).
const LIVE_SKY_PARALLEL = 6;
state.recovery = null;

function skyX(ra, pad, plotW) {
  // sky maps run right-to-left in RA: 0h at the left edge, 12h in the middle
  return pad + ((((360 - ra) % 360) / 360) * plotW);
}

function skyY(dec, pad, plotH) {
  return pad + ((90 - dec) / 180) * plotH;
}

function drawSky(ctx, w, h) {
  const pad = 42;
  const plotW = w - 2 * pad;
  const plotH = h - 2 * pad;
  if (plotW <= 10 || plotH <= 10) return;

  ctx.save();
  ctx.fillStyle = '#0b1220';
  ctx.fillRect(pad, pad, plotW, plotH);
  ctx.font = '11px ui-monospace, Menlo, monospace';
  for (let ra = 0; ra <= 360; ra += 30) {
    const x = skyX(ra, pad, plotW);
    ctx.strokeStyle = 'rgba(148,163,184,.28)';
    ctx.beginPath(); ctx.moveTo(x, pad); ctx.lineTo(x, pad + plotH); ctx.stroke();
    ctx.fillStyle = '#94a3b8';
    ctx.textAlign = 'center';
    ctx.fillText(`${Math.round(ra / 15)}h`, x, pad + plotH + 12);
  }
  for (let dec = -60; dec <= 60; dec += 30) {
    const y = skyY(dec, pad, plotH);
    ctx.strokeStyle = 'rgba(148,163,184,.28)';
    ctx.beginPath(); ctx.moveTo(pad, y); ctx.lineTo(pad + plotW, y); ctx.stroke();
    ctx.fillStyle = '#94a3b8';
    ctx.textAlign = 'right';
    ctx.fillText(`${dec > 0 ? '+' : ''}${dec}\u00b0`, pad - 6, y + 3);
  }
  ctx.strokeStyle = 'rgba(148,163,184,.6)';
  const eq = skyY(0, pad, plotH);
  ctx.beginPath(); ctx.moveTo(pad, eq); ctx.lineTo(pad + plotW, eq); ctx.stroke();
  ctx.restore();

  state.tileRects = [];
  const tiles = ((state.mosaic && state.mosaic.tiles) || []).map((tile) =>
    (state.live && state.liveSky.tiles[tile.target]) || tile);
  ctx.save();
  tiles.forEach((tile) => {
    const cx = skyX(tile.ra, pad, plotW);
    const cy = skyY(tile.dec, pad, plotH);
    const side = 74;
    const x0 = cx - side / 2;
    const y0 = cy - side / 2;
    const thumb = tile.thumb || [];
    const n = thumb.length;

    if (n) {
      const off = document.createElement('canvas');
      off.width = n; off.height = n;
      const octx = off.getContext('2d');
      const img = octx.createImageData(n, n);
      let lo = Infinity, hi = -Infinity;
      thumb.forEach((row) => row.forEach((v) => { if (v < lo) lo = v; if (v > hi) hi = v; }));
      if (!(hi > lo)) hi = lo + 1;
      for (let y = 0; y < n; y++) {
        for (let x = 0; x < n; x++) {
          const v = Math.min(1, Math.max(0, (thumb[y][x] - lo) / (hi - lo)));
          const i = Math.round(v * 255) * 3;
          const o = 4 * ((n - 1 - y) * n + x);
          img.data[o] = RAMPS.snr[i];
          img.data[o + 1] = RAMPS.snr[i + 1];
          img.data[o + 2] = RAMPS.snr[i + 2];
          img.data[o + 3] = 255;
        }
      }
      octx.putImageData(img, 0, 0);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(off, x0, y0, side, side);
    } else {
      ctx.fillStyle = '#172234';
      ctx.fillRect(x0, y0, side, side);
      ctx.save();
      ctx.fillStyle = '#94a3b8';
      ctx.font = '11px ui-monospace, Menlo, monospace';
      ctx.textAlign = 'center';
      ctx.fillText('NO DATA', cx, cy + 3);
      ctx.restore();
    }

    const freshness = !state.live ? null
      : (tile.source === 'live' ? 'fresh'
        : (state.liveSky.active.has(tile.target) ? 'fetching' : 'waiting'));
    if (freshness === 'waiting' || freshness === 'fetching') {
      ctx.fillStyle = 'rgba(11,18,32,.66)';
      ctx.fillRect(x0, y0, side, side);
      ctx.save();
      ctx.fillStyle = freshness === 'fetching' ? '#7dd3fc' : '#94a3b8';
      ctx.font = '10px ui-monospace, Menlo, monospace';
      ctx.textAlign = 'center';
      ctx.fillText(freshness === 'fetching' ? 'FETCHING' : 'WAITING', cx, cy + 3);
      ctx.restore();
    }

    const hovered = state.hoverTile === tile.target;
    ctx.strokeStyle = hovered ? '#ffffff'
      : (freshness === 'fetching' ? '#7dd3fc'
        : (tile.available === false ? '#fbbf24'
          : (freshness === 'fresh' ? '#34d399'
            : (tile.n_detections > 0 ? '#7dd3fc' : '#475569'))));
    ctx.lineWidth = hovered || freshness === 'fetching' ? 2 : 1;
    if (tile.available === false) ctx.setLineDash([3, 3]);
    ctx.strokeRect(x0 + 0.5, y0 + 0.5, side, side);
    ctx.setLineDash([]);

    ctx.textAlign = 'center';
    ctx.fillStyle = hovered ? '#ffffff' : '#cbd5e1';
    ctx.font = '12px ui-monospace, Menlo, monospace';
    ctx.fillText(tile.common || tile.target, cx, y0 + side + 14);
    ctx.fillStyle = '#64748b';
    ctx.font = '11px ui-monospace, Menlo, monospace';
    ctx.fillText(freshness === 'waiting' || freshness === 'fetching'
      ? 'snapshot \u00b7 IRSA pending'
      : (tile.available === false
        ? 'reason on hover'
        : `${tile.n_detections} det \u00b7 max ${tile.max_snr ?? '--'}\u03c3`),
                 cx, y0 + side + 28);

    state.tileRects.push({ x: x0, y: y0, w: side, h: side, tile });
  });
  ctx.restore();

  ctx.save();
  ctx.fillStyle = '#64748b';
  ctx.font = '11px ui-monospace, Menlo, monospace';
  ctx.textAlign = 'left';
  ctx.fillText(
    `${state.live ? liveSkyLabel(tiles) : mosaicCheckedLabel()}` +
    `${tiles.filter((tile) => tile.available !== false).length}/${tiles.length} field(s) comparable \u00b7 ` +
        `${(state.mosaic && state.mosaic.sky_area_deg2) || 0} deg2 mapped \u00b7 ` +
        'tiles magnified (a 9\u2032 field is 0.3 px at true scale)',
    pad, pad - 14);
  ctx.restore();
}

async function loadMosaic(refresh) {
  // The published Cloud snapshot is always loaded first so the sky is never
  // empty. In IRSA-fresh mode each field is then fetched from IRSA one at a
  // time and its tile replaced as it arrives (runLiveSky).
  stopLiveSky();
  if (refresh && state.live) state.liveSky.tiles = {};
  setText('map-hint', STATIC_MODE && LIVE_API
    ? 'loading published all-sky snapshot\u2026'
    : (refresh ? 'refreshing all-sky tiles\u2026' : 'loading all-sky tiles\u2026'));
  show('map-loader');
  try {
    const query = refresh ? '?refresh=1' : '';
    const resp = STATIC_MODE && LIVE_API
      ? await fetch(remoteUrl('mosaic') + query, { cache: 'no-store' })
      : await fetch(apiUrl('mosaic') + query);
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    state.mosaic = await resp.json();
    setText('map-hint', allSkyHint());
    if (state.live && state.viewMode === 'sky') runLiveSky();
  } catch (e) {
    setText('map-hint', 'all-sky tiles unavailable: ' + e.message);
  } finally {
    hide('map-loader');
  }
}

function switchView(view) {
  state.viewMode = view;
  document.body.classList.toggle('sky-mode', view === 'sky');
  document.querySelectorAll('#view-switch .seg').forEach((b) =>
    b.classList.toggle('active', b.dataset.view === view));
  if (view === 'sky') {
    stopSnapshotPlayback();
    if (!state.mosaic) loadMosaic(false).then(draw);
    else if (state.live) runLiveSky();
    setText('map-hint', allSkyHint());
  } else {
    // The live service runs one IRSA request at a time; free it for the field.
    stopLiveSky();
  }
  if (view !== 'sky' && state.data) {
    setText('map-hint',
      `${state.data.common} \u00b7 ${state.data.n_epoch1}+${state.data.n_epoch2} exposures \u00b7 ` +
      `${state.data.map.fov_arcmin}' field`);
  }
  draw();
}

function stopLiveSky() {
  // In-flight requests finish and keep their tiles; no new field is started.
  state.liveSky.runId += 1;
  state.liveSky.active = new Set();
  state.liveSky.lastMessage = '';
}

function liveSkyLabel(tiles) {
  const fresh = tiles.filter((tile) => tile.source === 'live').length;
  return `IRSA fresh ${fresh}/${tiles.length}` +
    (state.liveSky.active.size ? ` \u00b7 ${state.liveSky.active.size} fetching` : '') +
    ' \u00b7 ';
}

async function runLiveSky() {
  if (state.liveSky.active.size) return;       // a run is already active
  const runId = ++state.liveSky.runId;
  const snapshotTiles = (state.mosaic && state.mosaic.tiles) || [];
  const names = snapshotTiles.map((tile) => tile.target);
  const queue = names.filter((name) => !state.liveSky.tiles[name]);
  state.liveSky.total = names.length;
  const cancelled = () => runId !== state.liveSky.runId
    || !state.live || state.viewMode !== 'sky';
  let unsupported = false;

  const fetchOne = async (name) => {
    let tile;
    try {
      const result = await fetchProgressApi('mosaic/tile', name, (event) => {
        if (runId === state.liveSky.runId) {
          state.liveSky.lastMessage = `${fieldLabel(name)}: ${event.message || 'running'}`;
          setText('map-hint', liveSkyProgressText());
        }
      });
      if (result.unsupported) {
        unsupported = true;
        return;
      }
      tile = result.ok ? result.data : null;
      if (!tile) {
        const problem = result.data || {};
        throw new Error(problem.error || problem.detail || `HTTP ${result.status}`);
      }
    } catch (error) {
      const base = snapshotTiles.find((t) => t.target === name) || { target: name };
      tile = { ...base, thumb: [], available: false, source: 'live',
               reason: `IRSA fetch failed: ${error.message}` };
    }
    // A finished fetch is fresh even if the run was cancelled meanwhile.
    state.liveSky.tiles[name] = tile;
  };

  // A small pool of workers: each takes the next field from the queue, so up
  // to LIVE_SKY_PARALLEL fields are being fetched from IRSA at any moment.
  const worker = async () => {
    while (queue.length && !cancelled() && !unsupported) {
      const name = queue.shift();
      state.liveSky.active.add(name);
      setText('map-hint', liveSkyProgressText());
      draw();
      try {
        await fetchOne(name);
      } finally {
        state.liveSky.active.delete(name);
      }
      if (runId === state.liveSky.runId) {
        setText('map-hint', liveSkyProgressText());
        draw();
      }
    }
  };
  await Promise.all(Array.from(
    { length: Math.min(LIVE_SKY_PARALLEL, queue.length) }, worker));

  if (runId !== state.liveSky.runId) return;
  setText('map-hint', unsupported
    ? 'This API cannot fetch all-sky tiles from IRSA; showing the 12-hour Cloud snapshot.'
    : allSkyHint());
  draw();
}

function liveSkyProgressText() {
  const total = state.liveSky.total || 18;
  const done = Object.keys(state.liveSky.tiles).length;
  const active = [...state.liveSky.active].map(fieldLabel);
  const fetching = active.length
    ? ` \u00b7 fetching ${active.slice(0, 3).join(', ')}${active.length > 3 ? ` +${active.length - 3}` : ''}`
    : '';
  const last = state.liveSky.lastMessage ? ` \u00b7 ${state.liveSky.lastMessage}` : '';
  return `IRSA fresh ${done}/${total} done${fetching}${last}`;
}

function mosaicCheckedLabel() {
  const checked = state.mosaic && state.mosaic.generated_at;
  if (!checked) return '';
  const age = formatAge(Date.now() - Date.parse(checked));
  return `IRSA checked ${age || formatTimestamp(checked)} · `;
}

function allSkyHint() {
  if (state.live && state.mosaic) {
    const total = (state.mosaic.tiles || []).length;
    const fresh = Object.keys(state.liveSky.tiles).length;
    return fresh >= total
      ? `All ${total} fields fetched fresh from IRSA this session \u00b7 click a tile to open that field \u00b7 Tiles button fetches them again`
      : `Fetching each field fresh from IRSA (${fresh}/${total} done); dimmed tiles still show the 12-hour Cloud snapshot \u00b7 ${LIVE_SKY_PARALLEL} fields at a time`;
  }
  const counts = state.mosaic
    ? `${state.mosaic.n_available ?? state.mosaic.n_fields} of ${state.mosaic.n_fields} fields comparable`
    : 'loading coverage tiles';
  const source = state.mosaic && state.mosaic.tiles
    && state.mosaic.tiles.some((tile) => tile.source === 'scheduled')
    ? 'scheduled cloud snapshot'
    : 'local cache';
  return `${counts} \u00b7 coverage tiles use ${source} \u00b7 click a tile to open that field`;
}

// ===================================================================== v2 UI
//
// Everything below reads the optional fields of spherexlens/CONTRACT.md. Each
// one may be missing (older snapshots, a subsystem that failed, the static
// build), so every renderer checks before it draws and hides what it lacks.

function prefersReducedMotion() {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch { return false; }
}

// localStorage can throw (private windows, blocked storage): never let it break the page.
function lsGet(key, fallback = null) {
  try {
    const v = window.localStorage.getItem(key);
    return v === null ? fallback : v;
  } catch { return fallback; }
}
function lsSet(key, value) {
  try { window.localStorage.setItem(key, value); } catch { /* storage unavailable */ }
}

function chartLabel(id, text) {
  const c = $(id);
  if (!c) return;
  c.setAttribute('role', 'img');
  c.setAttribute('aria-label', text);
}

function sedSummary(sed) {
  const cat = (sed && sed.points) || [];
  const sph = ((sed && sed.spherex) || []).filter((p) => p.mjy > 0);
  const lam = cat.concat(sph).map((p) => p.lam_um).filter((v) => v > 0);
  return `Spectral energy distribution: ${cat.length} catalogue points (Gaia, AllWISE) and ` +
    `${sph.length} SPHEREx points` +
    (lam.length ? ` between ${Math.min(...lam).toFixed(2)} and ${Math.max(...lam).toFixed(2)} microns.` : '.');
}

const pct = (v, d = 0) => (Number.isFinite(v) ? `${(v * 100).toFixed(d)}%` : '—');

// ------------------------------------------------------------- modal sheets
// The vetting card, Accuracy page and Credits are modal: focus moves in, Tab
// stays inside, Esc / the close button / the backdrop close it, and focus
// returns to whatever opened it.

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), '
  + 'textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function focusables(el) {
  return [...el.querySelectorAll(FOCUSABLE)]
    .filter((n) => n.offsetParent !== null || n === document.activeElement);
}

function trapFocus(el, e) {
  if (e.key !== 'Tab') return;
  const items = focusables(el);
  if (!items.length) { e.preventDefault(); return; }
  const first = items[0], last = items[items.length - 1];
  if (e.shiftKey && (document.activeElement === first || !el.contains(document.activeElement))) {
    e.preventDefault(); last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault(); first.focus();
  }
}

function openSheet(id, opener) {
  const el = $(id);
  if (!el) return;
  if (el.classList.contains('hidden')) {
    el._opener = opener || document.activeElement;
    el.classList.remove('hidden');
  }
  document.body.classList.add('sheet-open');
  const heading = el.querySelector('h2');
  if (heading) {
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
}

function closeSheet(id) {
  const el = $(id);
  if (!el || el.classList.contains('hidden')) return;
  el.classList.add('hidden');
  if (!document.querySelector('.sheet:not(.hidden)')) document.body.classList.remove('sheet-open');
  if (id === 'vet') state.vetIndex = -1;
  const opener = el._opener;
  el._opener = null;
  if (opener && opener.isConnected && opener.focus) opener.focus();
}

function attachSheets() {
  document.querySelectorAll('.sheet').forEach((el) => {
    el.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        closeSheet(el.id);
        return;
      }
      trapFocus(el, e);
    });
    el.addEventListener('click', (e) => { if (e.target === el) closeSheet(el.id); });
    el.querySelectorAll('[data-sheet-close]').forEach((btn) =>
      btn.addEventListener('click', () => closeSheet(el.id)));
  });
}

// ------------------------------------------------------- public / expert mode

const MODE_KEY = 'spx-ui-mode';

function applyMode(mode) {
  const m = mode === 'expert' ? 'expert' : 'public';
  document.body.dataset.uimode = m;
  document.querySelectorAll('#mode-switch .seg').forEach((b) => {
    const on = b.dataset.mode === m;
    b.classList.toggle('active', on);
    b.setAttribute('aria-pressed', String(on));
  });
  lsSet(MODE_KEY, m);
  const cat = $('tog-cat');
  if (cat && !state.catalogToggleTouched) {
    cat.checked = m === 'expert';
    state.overlays.catalog = cat.checked;
    if (state.data) draw();
  }
  if (state.data && state.selected >= 0) renderVerdict(state.data.detections[state.selected] || null);
  const hint = $('map-hint');
  if (hint && hint.dataset.text !== undefined) renderMapHint(hint.dataset.text);
  if (m === 'expert') {
    const win = $('win-classify');
    if (win) closeToolWindow(win);
  }
  if (state.vetIndex >= 0) renderVetCard(state.vetIndex);
}

// ------------------------------------------------------------ API endpoints

// Live-only endpoints (votes, queue, cone, candidate tables): the server, or a
// static build with a live API behind it. null = "needs the live backend".
function liveBackendBase() {
  if (!STATIC_MODE) return `${API_BASE}/api`;
  return LIVE_API || null;
}

const MOCK_FILES = {
  metrics: 'dev/mock_metrics.json',
  model: 'dev/mock_model.json',
  'votes/queue': 'dev/mock_queue.json',
};

// GET a v2 JSON endpoint. Static builds read the exported api/<name>.json
// (after trying a live API when one is configured). Returns {ok, status, data, url}.
async function fetchV2Json(name, query = '') {
  const attempts = [];
  if (MOCK_V2 && MOCK_FILES[name]) attempts.push(MOCK_FILES[name]);
  else if (!STATIC_MODE) attempts.push(`${API_BASE}/api/${name}${query}`);
  else {
    if (LIVE_API) attempts.push(`${LIVE_API}/${name}${query}`);
    attempts.push(`${document.body.dataset.apiDir || 'api'}/${name.replace(/\//g, '-')}.json`);
  }
  let last = { ok: false, status: 0, data: null, url: attempts[0] };
  for (const url of attempts) {
    try {
      // A stuck server must not leave a panel on "Loading..." forever.
      const ctl = typeof AbortController === 'function' ? new AbortController() : null;
      const timer = ctl ? setTimeout(() => ctl.abort(), 20000) : null;
      let resp;
      try {
        resp = await fetch(url, { cache: 'no-store', signal: ctl ? ctl.signal : undefined });
      } finally {
        if (timer) clearTimeout(timer);
      }
      if (!resp.ok) { last = { ok: false, status: resp.status, data: null, url }; continue; }
      return { ok: true, status: resp.status, data: await resp.json(), url };
    } catch (err) {
      const timedOut = err && err.name === 'AbortError';
      last = { ok: false, status: 0, data: null, url,
               error: timedOut ? 'the server did not answer within 20 s' : err.message };
    }
  }
  return last;
}

// --------------------------------------------------------------- coverage

const ARCHIVE_NAMES = {
  spherex: 'SPHEREx', neowise: 'NEOWISE', allwise: 'AllWISE', wise: 'WISE', gaia: 'Gaia',
  neossat: 'NEOSSat', jpl_sb_ident: 'JPL', jpl: 'JPL', ssois: 'SSOIS', vsx: 'VSX',
  simbad: 'SIMBAD', unwise: 'unWISE', twomass: '2MASS', '2mass': '2MASS',
  panstarrs: 'Pan-STARRS', ps1: 'Pan-STARRS', skymapper: 'SkyMapper', ztf: 'ZTF',
};
// Archives that are queried per detection/designation, so a field-level count
// of 0 means "not checked here yet", not "no data".
const COVERAGE_ON_DEMAND = new Set(['jpl', 'jpl_sb_ident', 'ssois', 'simbad']);

function coverageState(c) {
  if (!c) return 'unknown';
  const available = c.available;
  const count = c.count;
  const numeric = Number.isFinite(count);
  if (c.pending) return 'unknown';          // still being checked
  if (available === false && c.error) return 'unknown';   // archive failed, not "empty"
  if (available !== true && available !== false) return 'unknown';
  if (COVERAGE_ON_DEMAND.has(String(c.archive || '')) && (!numeric || count === 0)) {
    return 'unknown';
  }
  // available=true means the archive answered, not that this field has rows.
  return available && (!numeric || count > 0) ? 'yes' : 'no';
}

function coverageReason(c) {
  if (!c) return 'not checked for this field';
  if (c.pending) return 'still checking this archive';
  if (c.available === false && c.error) return 'check unavailable';
  if (COVERAGE_ON_DEMAND.has(String(c.archive || '')) && !(Number.isFinite(c.count) && c.count > 0)) {
    return 'queried per detection/designation';
  }
  const state = coverageState(c);
  if (state === 'yes') return 'has data for this field';
  if (state === 'no' && c.archive === 'neowise') {
    return 'no NEOWISE visits within 10″ of the field centre';
  }
  return state === 'no' ? 'no data for this field' : 'not checked for this field';
}

function renderCoverage(data) {
  const row = $('coverage-row');
  const list = $('coverage-chips');
  if (!row || !list) return;
  const cov = Array.isArray(data && data.coverage) ? data.coverage : [];
  row.hidden = !cov.length;
  if (!cov.length) { list.innerHTML = ''; return; }
  list.innerHTML = cov.map((c) => {
    const name = ARCHIVE_NAMES[c.archive] || String(c.archive || '?').toUpperCase();
    const state = coverageState(c);
    const ok = state === 'yes';
    const unknown = state === 'unknown';
    const detail = c.detail || (Number.isFinite(c.count) && ok ? String(c.count) : '');
    const tip = `${name}: ${coverageReason(c)}` +
      (c.error ? ` — ${c.error}` : '') +
      (c.detail ? ` — ${c.detail}` : '') + (Number.isFinite(c.count) ? ` (${c.count})` : '');
    return `<li class="cov-chip" data-state="${state}" title="${fmt.escape(tip)}">` +
      `<span class="cov-name">${fmt.escape(name)}</span>` +
      `<span class="cov-mark" aria-hidden="true">${unknown ? '?' : ok ? '✓' : '✗'}</span>` +
      `<span class="sr-only">${unknown ? 'not checked' : ok ? 'available' : 'not available'}</span>` +
      (detail && ok ? `<span class="cov-detail">${fmt.escape(detail)}</span>` : '') +
      (c.detail && !ok ? `<span class="sr-only">${fmt.escape(c.detail)}</span>` : '') +
      '</li>';
  }).join('');
}

// ---------------------------------------------------- expert data access

function renderExpertAccess(data) {
  const dl = $('prov-pipeline');
  const list = $('download-list');
  const note = $('cone-note');
  if (!dl || !list) return;
  const p = data.pipeline || {};
  const rows = [];
  const add = (k, v) => { if (v !== null && v !== undefined && v !== '') rows.push([k, v]); };
  add('Pipeline version', p.pipeline_version);
  add('Config hash', p.config_hash);
  add('Model version', p.model_version || (p.pipeline_version ? 'no ML model in this run' : null));
  add('Generated', data.generated_at ? formatTimestamp(data.generated_at) : null);
  const enr = data.enrichment && typeof data.enrichment === 'object' ? Object.entries(data.enrichment) : [];
  if (enr.length) {
    add('Enrichment', enr.map(([name, e]) => `${name} ${e && e.status ? e.status : '?'}` +
      (e && Number.isFinite(e.seconds) ? ` (${e.seconds.toFixed(1)} s)` : '') +
      (e && e.error ? ` — ${e.error}` : '')).join(' · '));
  }
  const eq = Array.isArray(data.exposure_quality) ? data.exposure_quality : [];
  if (eq.length) {
    const dropped = eq.filter((x) => x.kept === false);
    add('Exposure quality', `${eq.length - dropped.length} of ${eq.length} exposures kept` +
      (dropped.length ? `; dropped: ${dropped.map((x) => `${x.obs_id} (${(x.reasons || []).join(', ')})`).join('; ')}` : ''));
  }
  const psfs = (data.epochs || []).filter((e) => e.psf && Number.isFinite(e.psf.fwhm_arcsec));
  if (psfs.length) {
    add('PSF per epoch', psfs.map((e) => `E${e.epoch} ${fmt.num(e.psf.fwhm_arcsec, 2)}″ (${e.psf.source || '?'})`).join(' · '));
  }
  dl.innerHTML = rows.length
    ? rows.map(([k, v]) => `<div><dt>${fmt.escape(k)}</dt><dd class="mono">${fmt.escape(v)}</dd></div>`).join('')
    : '<div><dt>Provenance</dt><dd>This snapshot predates pipeline version stamps.</dd></div>';
  if (eq.length && eq.some((x) => x.epoch != null || x.psf_fwhm_arcsec != null || x.band)) {
    const yes = (v) => (v === true ? 'yes' : v === false ? 'no' : '—');
    dl.insertAdjacentHTML('beforeend', '<div class="eq-wrap"><dt>Exposures</dt><dd><div class="table-wrap">' +
      '<table class="sources-table eq-table"><caption class="sr-only">Exposure quality</caption><thead><tr>' +
      ['Observation', 'Epoch', 'Band', 'Score', 'Kept', 'PSF', 'Zodi sub.', 'Reasons']
        .map((h) => `<th scope="col">${h}</th>`).join('') + '</tr></thead><tbody>' +
      eq.map((x) => `<tr><td>${fmt.escape(x.obs_id || '--')}</td><td>${fmt.escape(x.epoch ?? '--')}</td>` +
        `<td>${fmt.escape(x.band || '--')}</td><td>${Number.isFinite(x.score) ? fmt.num(x.score, 2) : '--'}</td>` +
        `<td>${yes(x.kept)}</td><td>${Number.isFinite(x.psf_fwhm_arcsec) ? `${fmt.num(x.psf_fwhm_arcsec, 2)}″${x.psf_source ? ` (${fmt.escape(x.psf_source)})` : ''}` : '--'}</td>` +
        `<td>${yes(x.zodi_subtracted)}</td><td>${fmt.escape((x.reasons || []).join(', '))}</td></tr>`).join('') +
      '</tbody></table></div></dd></div>');
  }

  const base = liveBackendBase();
  const target = data.target || state.target || '';
  const needs = '<span class="needs-backend">needs the live backend</span>';
  const item = (label, href, desc, live = true) => {
    if (live && !base) return `<li><span class="dl-off">${label}</span> ${needs}<span class="dl-desc">${desc}</span></li>`;
    return `<li><a href="${fmt.escape(href)}" download>${label}</a><span class="dl-desc">${desc}</span></li>`;
  };
  const fieldJson = MOCK_V2 ? 'dev/mock_v2.json' : apiUrl('dashboard', target);
  list.innerHTML = [
    item('All candidates (CSV)', `${base}/candidates.csv`, 'every triaged detection, one row each', true),
    item('All candidates (VOTable)', `${base}/candidates.votable`, 'for TOPCAT / Aladin / astropy', true),
    item(`This field (JSON)`, fieldJson, `the full dashboard payload for ${fmt.escape(data.common || target)}`, false),
  ].join('');
  if (note) {
    const sr = 0.1;
    const cone = base ? `${base}/cone?RA=${fmt.num(data.ra, 4)}&DEC=${fmt.num(data.dec, 4)}&SR=${sr}` : null;
    note.innerHTML = 'IVOA Simple Cone Search: ' + (cone
      ? `<a href="${fmt.escape(cone)}">${fmt.escape(cone)}</a> — give TOPCAT (VO → Cone Search) or Aladin the base URL <code>${fmt.escape(base)}/cone?</code>; RA, DEC and SR are in degrees.`
      : `<code>/api/cone?RA=&amp;DEC=&amp;SR=</code> ${needs}.`);
  }
}

function describeMap(data) {
  const canvas = $('canvas-map');
  if (!canvas || !data) return;
  const dets = data.detections || [];
  const counts = {};
  dets.forEach((d) => {
    const cat = categoryOf(d);
    const label = cat ? CATEGORY_INFO[cat].label.toLowerCase() : String(d.verdict || 'detection').toLowerCase();
    counts[label] = (counts[label] || 0) + 1;
  });
  const parts = Object.entries(counts).map(([k, n]) => `${n} ${k}`);
  canvas.setAttribute('aria-label',
    `Field map of ${data.common || data.target}, ${data.map ? data.map.fov_arcmin : 9} arcminutes across, ` +
    `${dets.length} detection${dets.length === 1 ? '' : 's'}${parts.length ? `: ${parts.join(', ')}` : ''}.`);
}

// The model's opinion next to the catalogue sorting (server: spherexlens/ml/serve.model_check).
// "shadow" mode only adds this opinion; in "filter" mode a rejected candidate is also
// listed under "Low confidence".
const MODEL_CHECK_TEXT = {
  agrees: ['✓', 'model agrees', 'The ML model also thinks this change is real.'],
  disagrees: ['✗', 'model disagrees', 'The ML model thinks this is probably not a real change (an artefact or noise). It stays listed until the model has a proven live record.'],
  may_be_real: ['!', 'model: may be real', 'Sorted as an artefact near a bright star or mask, but the ML model thinks it may be a real change. Worth a look.'],
};

const MODEL_PICK_TEXT = 'Weaker than the strongest detections listed by default, but the ML model scores it as a real change, so it is listed too.';

function modelCheckMark(ml) {
  const t = ml && MODEL_CHECK_TEXT[ml.check];
  const pick = ml && ml.model_pick
    ? ` <span class="obj-note model-check model-check-agrees" title="${fmt.escape(MODEL_PICK_TEXT)}">M<span class="sr-only"> found by the model</span></span>` : '';
  return (t ? ` <span class="obj-note model-check model-check-${fmt.escape(ml.check)}" title="${fmt.escape(t[2])}">${t[0]}<span class="sr-only"> ${fmt.escape(t[1])}</span></span>` : '') + pick;
}

// Two small score chips under the verdict badge (expert) -- ML + evidence.
function verdictScoreStrip(det) {
  const bits = [];
  if (det.ml && Number.isFinite(det.ml.real_bogus)) {
    bits.push(`<span class="score-chip" title="Experimental ML real/bogus score (${fmt.escape(det.ml.model_version || 'model')}): tested on archived SPHEREx data, not yet on live data or by independent reviewers">ML ${pct(det.ml.real_bogus)}${det.ml.uncertain ? (det.ml.tier === 'review' ? ' · needs review' : ' · unsure') : ''}</span>`);
    const t = MODEL_CHECK_TEXT[det.ml.check];
    if (t) bits.push(`<span class="score-chip model-check-${fmt.escape(det.ml.check)}" title="${fmt.escape(t[2])}">${fmt.escape(t[1])}${det.ml.shown_as === 'low_confidence' ? ' · low confidence' : ''}</span>`);
    if (det.ml.model_pick) bits.push(`<span class="score-chip model-check-agrees" title="${fmt.escape(MODEL_PICK_TEXT)}">found by the model</span>`);
  }
  if (det.evidence && Number.isFinite(det.evidence.score)) {
    bits.push(`<span class="score-chip" title="Evidence score: all checks combined">Evidence ${Math.round(det.evidence.score * 100)}</span>`);
  }
  const a = det.asteroid;
  if (a && a.status === 'unavailable') bits.push('<span class="score-chip score-warn">asteroid check unavailable</span>');
  if (a && a.status === 'match' && a.match) bits.push(`<span class="score-chip score-ast">${fmt.escape(a.match.designation)}</span>`);
  return bits.length ? `<div class="score-strip expert-only">${bits.join('')}</div>` : '';
}

// ------------------------------------------------------------ vetting card

state.vetIndex = -1;

function openVetCard(index, opener) {
  if (!state.data || !state.data.detections[index]) return;
  state.vetIndex = index;
  renderVetCard(index);
  openSheet('vet', opener);
}

function refreshOpenVetCard() {
  if (state.vetIndex < 0) return;
  const dets = (state.data && state.data.detections) || [];
  if (!dets.length) { closeSheet('vet'); return; }
  state.vetIndex = Math.min(state.vetIndex, dets.length - 1);
  renderVetCard(state.vetIndex);
}

function cutoutRange(values, symmetric) {
  if (!values.length) return [0, 1];
  if (symmetric) {
    const amp = Math.max(Math.abs(percentile([values], 1)), Math.abs(percentile([values], 99.5)), 1e-9);
    return [-amp, amp];
  }
  const lo = percentile([values], 1), hi = percentile([values], 99.5);
  return [lo, hi > lo ? hi : lo + 1e-9];
}

// Draw a (2*half+1)^2 crop of `arr` centred on image pixel (row, col).
// arrows: [{dx, dy, colour}] in image pixels with y pointing north (up).
function drawCutout(canvas, arr, row, col, half, lutName, symmetric, arrows = []) {
  const n = 2 * half + 1;
  const cell = 6;
  canvas.width = n * cell;
  canvas.height = n * cell;
  const ctx = canvas.getContext('2d');
  const at = (y, x) => {
    const r = arr && arr[y];
    const v = r ? r[x] : null;
    return Number.isFinite(v) ? v : null;
  };
  const values = [];
  for (let y = row - half; y <= row + half; y++) {
    for (let x = col - half; x <= col + half; x++) {
      const v = at(y, x);
      if (v !== null) values.push(v);
    }
  }
  const [lo, hi] = cutoutRange(values, symmetric);
  const lut = RAMPS[lutName] || RAMPS.gray;
  for (let j = 0; j < n; j++) {
    const y = row + half - j;                    // north up, like the map
    for (let i = 0; i < n; i++) {
      const v = at(y, col - half + i);
      if (v === null) {
        ctx.fillStyle = '#2a2f37';
      } else {
        const t = Math.min(1, Math.max(0, (v - lo) / (hi - lo)));
        const k = Math.round(t * 255) * 3;
        ctx.fillStyle = `rgb(${lut[k]},${lut[k + 1]},${lut[k + 2]})`;
      }
      ctx.fillRect(i * cell, j * cell, cell, cell);
    }
  }
  const c = (half + 0.5) * cell;
  ctx.lineWidth = 2;
  [['rgba(0,0,0,.75)', 3], ['#ffffff', 1.4]].forEach(([colour, w]) => {
    ctx.strokeStyle = colour; ctx.lineWidth = w;
    [[0, -1], [0, 1], [-1, 0], [1, 0]].forEach(([ax, ay]) => {
      ctx.beginPath();
      ctx.moveTo(c + ax * 9, c + ay * 9);
      ctx.lineTo(c + ax * 18, c + ay * 18);
      ctx.stroke();
    });
  });
  arrows.forEach((a) => {
    const x0 = c + (a.fromX || 0) * cell, y0 = c - (a.fromY || 0) * cell;
    const x1 = x0 + a.dx * cell, y1 = y0 - a.dy * cell;
    const ang = Math.atan2(y1 - y0, x1 - x0);
    [['rgba(0,0,0,.8)', 4], [a.colour, 2]].forEach(([colour, w]) => {
      ctx.strokeStyle = colour; ctx.fillStyle = colour; ctx.lineWidth = w;
      ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x1 - 9 * Math.cos(ang - 0.45), y1 - 9 * Math.sin(ang - 0.45));
      ctx.lineTo(x1 - 9 * Math.cos(ang + 0.45), y1 - 9 * Math.sin(ang + 0.45));
      ctx.closePath(); ctx.fill();
    });
  });
  ctx.fillStyle = 'rgba(0,0,0,.6)';
  ctx.fillRect(0, canvas.height - 15, 36, 15);
  ctx.fillStyle = '#ffffff';
  ctx.font = '10px ui-monospace, Menlo, monospace';
  ctx.fillText('N↑ E←', 3, canvas.height - 4);
}

function compass(paDeg) {
  const names = ['north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west'];
  return names[Math.round((((paDeg % 360) + 360) % 360) / 45) % 8];
}

// Gaia proper motion of the matched star, if any: {mu (″/yr), dirX, dirY, pa}.
function gaiaMotion(det) {
  const g = det.matches && det.matches.gaia && det.matches.gaia.source;
  if (!g || !Number.isFinite(g.pm_ra) || !Number.isFinite(g.pm_de)) return null;
  const mu = Math.hypot(g.pm_ra, g.pm_de) / 1000;
  if (!(mu > 0)) return null;
  // pm_ra is toward the east (+RA), which is -x on the map; pm_de is +y.
  const norm = Math.hypot(g.pm_ra, g.pm_de);
  return {
    mu, dirX: -g.pm_ra / norm, dirY: g.pm_de / norm,
    pa: (Math.atan2(g.pm_ra, g.pm_de) * 180) / Math.PI,
  };
}

function nearTarget(det) {
  const tp = state.data && state.data.target_position;
  const pos = det.position;
  if (!tp || !Array.isArray(pos) || !Number.isFinite(tp.x)) return false;
  return Math.hypot(tp.x - pos[1], tp.y - pos[0]) <= 4;
}

const NEOSSAT_TEXT = {
  none: ['No NEOSSat pictures of this spot near these dates.', 'muted'],
  frames: ['NEOSSat has pictures of this spot; they have not been checked yet.', 'info'],
  confirmed: ['Seen in NEOSSat too ✓ — an independent telescope confirms it.', 'ok'],
  not_seen: ['NEOSSat looked but did not see it (it may be too faint for NEOSSat).', 'warn'],
  unavailable: ['The NEOSSat archive could not be reached for this run.', 'warn'],
};

const EVIDENCE_NAMES = {
  ml: 'ML score', motion_consistency: 'Motion agrees', asteroid_check: 'Asteroid check',
  neossat: 'NEOSSat', neowise: 'NEOWISE history', catalogue: 'Catalogue match',
};

function vetSection(title, body, extraClass = '') {
  return `<section class="vet-sec ${extraClass}"><h3>${title}</h3>${body}</section>`;
}

function meter(value, label) {
  const v = Math.max(0, Math.min(1, value));
  return `<div class="meter" role="meter" aria-valuemin="0" aria-valuemax="100" ` +
    `aria-valuenow="${Math.round(v * 100)}" aria-label="${fmt.escape(label)}">` +
    `<span class="meter-fill" style="width:${(v * 100).toFixed(1)}%"></span></div>`;
}

function extLink(href, label, cls = 'ext-link') {
  return `<a class="${cls}" href="${fmt.escape(href)}" target="_blank" rel="noopener noreferrer">` +
    `${label}<span class="sr-only"> (opens in a new tab)</span> <span aria-hidden="true">↗</span></a>`;
}

function asteroidBlock(det) {
  const a = det.asteroid;
  if (!a) {
    return '<p class="vet-muted">The asteroid check was not run for this snapshot.</p>';
  }
  if (a.status === 'unavailable') {
    return '<div class="vet-caution" role="note"><b>⚠ Asteroid check unavailable.</b> ' +
      'We could not ask the asteroid services whether a known asteroid was here, so this could ' +
      'still be a known asteroid. Treat it with caution.' +
      (a.error ? `<span class="vet-muted"> (${fmt.escape(a.error)})</span>` : '') + '</div>';
  }
  const checked = (a.checked || []).map((c) => ({ jpl_sb_ident: 'JPL SB Identification', ssois: 'CADC SSOIS' }[c] || c));
  const via = checked.length ? `<p class="vet-muted">Checked with ${fmt.escape(checked.join(' and '))}` +
    (Number.isFinite(a.n_in_field) ? `; ${a.n_in_field} known asteroid${a.n_in_field === 1 ? '' : 's'} in the field at the time.` : '.') + '</p>' : '';
  if (a.status === 'no_match') {
    return '<p><span class="vf-tag vf-ok">NO MATCH</span> No known asteroid was at this spot at that time.</p>' + via;
  }
  const m = a.match || {};
  const neo = m.neo ? ' <span class="badge badge-neo" title="Near-Earth object">NEO</span>' : '';
  const ssois = m.ssois_agrees === true ? '<span class="vf-tag vf-ok">SSOIS agrees</span>'
    : m.ssois_agrees === false ? '<span class="vf-tag vf-warn">SSOIS disagrees</span>'
      : '<span class="vf-tag vf-mute">SSOIS not checked</span>';
  const facts = [];
  if (m.orbit_class) facts.push(`orbit class ${fmt.escape(m.orbit_class)}`);
  if (Number.isFinite(m.sep_arcsec)) facts.push(`${fmt.num(m.sep_arcsec, 1)}″ away`);
  if (m.epoch) facts.push(`in epoch ${fmt.escape(m.epoch)}`);
  if (Number.isFinite(m.v_mag)) facts.push(`V ${fmt.num(m.v_mag, 1)}`);
  if (Number.isFinite(m.h_mag)) facts.push(`H ${fmt.num(m.h_mag, 1)}`);
  if (Number.isFinite(m.pos_unc_arcsec)) facts.push(`position ±${fmt.num(m.pos_unc_arcsec, 1)}″`);
  const links = [];
  if (m.sbdb_url) links.push(extLink(m.sbdb_url, 'JPL Small-Body Database'));
  if (m.ssois_url) links.push(extLink(m.ssois_url, 'CADC SSOIS'));
  return `<p class="ast-match"><span class="vf-tag vf-info">MATCH</span> <b>${fmt.escape(m.designation || 'known asteroid')}</b>${neo} ${ssois}</p>` +
    (facts.length ? `<p class="vet-muted">${facts.join(' · ')}</p>` : '') +
    (links.length ? `<p class="vet-links">${links.join(' ')}</p>` : '') + via;
}

function neossatBlock(det) {
  const n = det.neossat;
  if (!n) return '<p class="vet-muted">No NEOSSat check in this snapshot.</p>';
  const [text, tone] = NEOSSAT_TEXT[n.status] || [`NEOSSat: ${fmt.escape(n.status)}`, 'muted'];
  const frames = (n.frames || []).slice(0, 6).map((f) =>
    `<li>${f.url ? extLink(f.url, fmt.escape(f.obs_id || 'frame')) : fmt.escape(f.obs_id || 'frame')}` +
    `${Number.isFinite(f.mjd) ? ` <span class="vet-muted">MJD ${fmt.num(f.mjd, 2)}</span>` : ''}</li>`).join('');
  return `<p class="tone-${tone}">${text}</p>` +
    (Number.isFinite(n.n_frames) && n.n_frames ? `<p class="vet-muted">${n.n_frames} frame${n.n_frames === 1 ? '' : 's'}</p>` : '') +
    (frames ? `<ul class="vet-frames">${frames}</ul>` : '');
}

function mlBlock(det) {
  const ml = det.ml;
  if (!ml || !Number.isFinite(ml.real_bogus)) {
    return '<p class="vet-muted">No ML score for this snapshot.</p>';
  }
  const reasons = (ml.reasons || []).slice(0, 5).map((r) => {
    const up = (r.effect || 0) >= 0;
    return `<li class="${up ? 'r-up' : 'r-down'}"><span aria-hidden="true">${up ? '▲' : '▼'}</span>` +
      `<span class="sr-only">${up ? 'makes it more likely real:' : 'makes it less likely real:'}</span> ` +
      `${fmt.escape(r.label || r.feature)}` +
      `<span class="expert-only vet-muted"> (${fmt.escape(r.feature)} ${up ? '+' : ''}${fmt.num(r.effect, 2)})</span></li>`;
  }).join('');
  const unsure = ml.uncertain
    ? '<div class="vet-callout"><b>The computer is unsure about this one — help us classify.</b> ' +
      '<a href="#vet-vote" data-jump-vote>Vote below</a>.</div>' : '';
  return `<p class="big-score">${pct(ml.real_bogus)} <span>likely real</span></p>` +
    meter(ml.real_bogus, 'ML score, percent likely real') +
    `<p class="vet-muted"><b>Experimental:</b> the ML score (model v19) was tested on archived SPHEREx data, not yet on live data or by independent reviewers, so treat it as a ranking hint only. It ranks detections so the best are looked at first; it does not decide.` +
    `${ml.model_version ? ` <span class="expert-only">Model ${fmt.escape(ml.model_version)}.</span>` : ''}</p>` +
    (reasons ? `<ul class="ml-reasons" aria-label="Main reasons for the ML score">${reasons}</ul>` : '') + unsure;
}

function evidenceBlock(det) {
  const ev = det.evidence;
  if (!ev || !Number.isFinite(ev.score)) {
    return '<p class="vet-muted">No evidence score for this snapshot.</p>';
  }
  const rows = (ev.parts || []).map((p) => {
    const v = Number.isFinite(p.value) ? Math.round(p.value * 100) : null;
    return `<tr><th scope="row">${fmt.escape(EVIDENCE_NAMES[p.name] || p.name)}</th>` +
      `<td class="mono">${v === null ? '<span class="vet-muted">n/a</span>' : v}</td>` +
      `<td class="mono expert-only">${Number.isFinite(p.weight) ? `×${fmt.num(p.weight, 2)}` : ''}</td>` +
      `<td>${fmt.escape(p.detail || '')}</td></tr>`;
  }).join('');
  return `<p class="big-score">${Math.round(ev.score * 100)} <span>/ 100</span></p>` +
    meter(ev.score, 'Evidence score out of 100') +
    '<p class="vet-muted">Every check combined into one number. n/a = that check could not be made.</p>' +
    (rows ? `<table class="kv-table ev-table"><caption class="sr-only">Evidence score parts</caption>` +
      `<thead class="sr-only"><tr><th scope="col">Part</th><th scope="col">Score</th><th scope="col" class="expert-only">Weight</th><th scope="col">Detail</th></tr></thead>` +
      `<tbody>${rows}</tbody></table>` : '');
}

function linksBlock(det) {
  const L = Object.assign({}, det.links || {});
  let note = '';
  if (!det.links && Number.isFinite(det.ra) && Number.isFinite(det.dec)) {
    // Older snapshots: build the two links that need no archive-specific query.
    L.wiseview = `http://byw.tools/wiseview#ra=${det.ra.toFixed(5)}&dec=${det.dec.toFixed(5)}&size=176&band=3&speed=500&minbright=-50&maxbright=500&window=0.5&diff_by_window=0&linear=1&color=&zoom=9&border=1&gaia=1&invert=1&maxdyr=0&scandir=0&neowise=0&diff=0&outer_epochs=0&unique=1&smooth_scan=0&shift=0&pmra=0&pmdec=0`;
    L.simbad = `https://simbad.cds.unistra.fr/simbad/sim-coo?Coord=${det.ra.toFixed(5)}+${det.dec.toFixed(5)}&Radius=10&Radius.unit=arcsec`;
    note = '<p class="vet-muted">Links built in the browser (this snapshot has none).</p>';
  }
  const out = [];
  if (L.wiseview) out.push(extLink(L.wiseview, 'Open in WiseView', 'btn btn-primary ext-btn'));
  const named = [['irsa_finder', 'IRSA Finder Chart'], ['simbad', 'SIMBAD'], ['gaia_mast', 'Gaia (MAST)']];
  named.forEach(([k, label]) => { if (L[k]) out.push(extLink(L[k], label, 'btn btn-secondary ext-btn')); });
  if (!out.length) return '<p class="vet-muted">No archive links for this detection.</p>';
  return `<div class="vet-linkrow">${out.join('')}</div>${note}` +
    (L.wiseview ? '<p class="vet-muted">WiseView flips through a decade of WISE images of this spot (Backyard Worlds).</p>' : '');
}

function neowiseBlock(det) {
  const n = det.neowise;
  if (!n || !n.n_visits) return '';
  const w1 = n.w1 || {};
  const parts = [`${n.n_visits} visits`, n.variable ? 'brightness VARIED' : 'brightness steady'];
  if (w1.amplitude != null) parts.push(`W1 amplitude ${w1.amplitude} mag`);
  if (n.pm_significant && Number.isFinite(n.pm_total_masyr)) parts.push(`moves ${fmt.num(n.pm_total_masyr / 1000, 2)}″/yr`);
  return vetSection('NEOWISE history (2010–2024)', `<p>${parts.map(fmt.escape).join(' · ')}</p>`);
}

const VOTE_KEY = 'spx-votes';
function myVotes() {
  try { return JSON.parse(lsGet(VOTE_KEY, '{}')) || {}; } catch { return {}; }
}

state.votesUnavailable = false;

function votingAvailable() {
  return MOCK_V2 || (!!liveBackendBase() && !state.votesUnavailable && offline.mode !== 'offline');
}

function voteBlock(det) {
  const id = det.detection_id || '';
  const mine = myVotes()[id];
  const ok = votingAvailable() && !!id;
  const label = { real: 'Real', bogus: 'Bogus', unsure: 'Not sure' };
  const buttons = ['real', 'bogus', 'unsure'].map((v) =>
    `<button type="button" class="btn ${v === 'real' ? 'btn-primary' : 'btn-secondary'} vote-btn" data-vote="${v}"` +
    ` aria-pressed="${mine === v}"${ok ? '' : ' disabled'}>${label[v]}</button>`).join('');
  const why = !id ? 'This detection has no stable id in this snapshot, so it cannot be voted on.'
    : !ok ? 'Voting needs the live backend; this copy of the site is pre-rendered.' : '';
  return `<section class="vet-sec vet-vote" id="vet-vote" aria-labelledby="vet-vote-h">` +
    `<h3 id="vet-vote-h">Is this real?</h3>` +
    '<p class="vet-muted">Look at the pictures and the checks, then tell us what you think.</p>' +
    `<div class="vote-row" role="group" aria-labelledby="vet-vote-h">${buttons}</div>` +
    `<p class="vote-status" role="status" aria-live="polite">${mine ? `Thanks — you voted “${label[mine]}”. You can change it.` : ''}` +
    `${why ? `<span class="needs-backend">${why}</span>` : ''}</p></section>`;
}

async function sendVote(det, vote, root) {
  const status = root.querySelector('.vote-status');
  const id = det.detection_id;
  const target = (state.data && state.data.target) || state.target;
  const label = { real: 'Real', bogus: 'Bogus', unsure: 'Not sure' }[vote];
  root.querySelectorAll('[data-vote]').forEach((b) => { b.disabled = true; });
  if (status) status.textContent = 'Sending your vote…';
  let ok = false, unavailable = false, problem = '';
  if (MOCK_V2) {
    ok = true;                                       // dev mock: nothing is sent
  } else {
    try {
      const resp = await fetch(`${liveBackendBase()}/votes`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ target, detection_id: id, vote }),
      });
      if ([404, 405, 501].includes(resp.status)) unavailable = true;
      else if (!resp.ok) problem = `HTTP ${resp.status}`;
      else ok = true;
    } catch (err) {
      problem = err.message;
    }
  }
  if (ok) {
    const all = myVotes();
    all[id] = vote;
    lsSet(VOTE_KEY, JSON.stringify(all));
    m3State.sessionVotes += 1;
    updateSessionVoteTally();
  }
  if (unavailable) state.votesUnavailable = true;
  root.querySelectorAll('[data-vote]').forEach((b) => {
    b.disabled = !votingAvailable();
    b.setAttribute('aria-pressed', String(ok ? b.dataset.vote === vote : b.getAttribute('aria-pressed') === 'true'));
  });
  if (status) {
    status.textContent = ok
      ? `Thanks — you voted “${label}”.${MOCK_V2 ? ' (mock mode: not sent)' : ''}`
      : unavailable ? 'Voting needs the live backend; this server has no vote endpoint.'
        : `Your vote was not saved (${problem}). Please try again.`;
  }
}

function cutoutsBlock(det) {
  const d = state.data;
  const pos = det.position;
  if (!d || !Array.isArray(pos) || !Array.isArray(d.image)) {
    return '<p class="vet-muted">No image data in this snapshot.</p>';
  }
  const half = 12;
  const size = (2 * half + 1) * ((d.map && d.map.pixscale_arcsec) || 3);
  const fig = (id, title, desc) => `<figure class="cutout"><canvas id="${id}" role="img" aria-label="${fmt.escape(desc)}"></canvas>` +
    `<figcaption>${title}</figcaption></figure>`;
  const gm = gaiaMotion(det);
  const minus = det.pos_minus || det.position_minus;
  const notes = [];
  if (gm) {
    notes.push(`<span class="arrow-key gaia" aria-hidden="true"></span> Gaia says this star moves ${fmt.num(gm.mu, 2)}″/yr toward the ${compass(gm.pa)}.`);
  }
  if (det.kind === 'dipole' && Array.isArray(minus)) {
    notes.push('<span class="arrow-key measured" aria-hidden="true"></span> The difference shows a dark spot (where it was) and a bright spot (where it is now): the purple arrow joins them.');
  } else if (det.kind === 'monopole_negative') {
    notes.push('One dark spot in the difference: the source got fainter.');
  } else if (det.kind === 'monopole') {
    notes.push('One bright spot in the difference: the source got brighter, or appeared.');
  }
  const mc = det.motion_check;
  if (mc && Number.isFinite(mc.predicted_arcsec)) {
    notes.push(`Expected shift over the baseline: ${fmt.num(mc.predicted_arcsec, 1)}″; measured ${mc.measured_arcsec != null ? `${fmt.num(mc.measured_arcsec, 1)}″` : 'n/a'}.`);
  }
  return '<div class="cutouts">' +
    fig('vet-cut-sky', 'Sky (all visits stacked)', `Co-add picture ${size} arcseconds across, centred on the detection` + (gm ? `, with an arrow showing the Gaia motion toward the ${compass(gm.pa)}` : '')) +
    fig('vet-cut-diff', 'Difference (later − earlier)', `Difference picture ${size} arcseconds across: ${det.kind === 'dipole' ? 'a dark and a bright spot side by side, the sign of motion' : det.kind === 'monopole_negative' ? 'one dark spot, the source got fainter' : 'one bright spot, the source got brighter'}`) +
    fig('vet-cut-snr', 'Significance (σ)', `Significance picture: the change is ${fmt.num(det.snr, 1)} sigma`) +
    '</div>' +
    `<p class="vet-muted">Each picture is ${size}″ across, north up, east left. This snapshot keeps the stacked picture and the difference, not a separate before and after picture for each visit.</p>` +
    (notes.length ? `<ul class="cutout-notes">${notes.map((n) => `<li>${n}</li>`).join('')}</ul>` : '');
}

function paintCutouts(det) {
  const d = state.data;
  const pos = det.position;
  if (!d || !Array.isArray(pos) || !Array.isArray(d.image)) return;
  const [row, col] = pos;
  const half = 12;
  const T = chartTheme();
  const sky = [];
  const gm = gaiaMotion(det);
  if (gm) sky.push({ dx: gm.dirX * 8, dy: gm.dirY * 8, colour: T.blue });
  const diff = [];
  const minus = det.pos_minus || det.position_minus;
  if (det.kind === 'dipole' && Array.isArray(minus)) {
    const dx = col - minus[1], dy = row - minus[0];
    if (Math.hypot(dx, dy) > 0.5) diff.push({ fromX: -dx, fromY: -dy, dx, dy, colour: '#c4a7ff' });
  }
  const sk = $('vet-cut-sky'), df = $('vet-cut-diff'), sn = $('vet-cut-snr');
  if (sk) drawCutout(sk, d.image, row, col, half, 'coadd', false, sky);
  if (df) drawCutout(df, d.zogy_image, row, col, half, 'diff', true, diff);
  if (sn) drawCutout(sn, d.zogy_snr, row, col, half, 'snr', false);
}

function renderVetCard(index) {
  const body = $('vet-body');
  const d = state.data;
  const det = d && d.detections[index];
  if (!body || !det) return;
  const n = d.detections.length;
  const cat = categoryOf(det);
  const info = cat ? CATEGORY_INFO[cat] : null;
  setText('vet-kicker', `${d.common || d.target} · detection ${index + 1} of ${n}`);
  setText('vet-title', `${info ? info.label : (det.verdict || 'Detection')} · ${kindLabel(det.kind)} · ${fmt.num(det.snr, 1)}σ`);
  $('vet-prev').disabled = index <= 0;
  $('vet-next').disabled = index >= n - 1;

  const reasons = (det.reasons || []).length
    ? `<div class="verdict-flags">${det.reasons.map(formatVerdictFlag).join('')}</div>`
    : `<p class="vet-muted">${fmt.escape(info ? info.hint : 'No rule notes.')}</p>`;
  const facts = `<dl class="vet-facts">` +
    `<div><dt>Position</dt><dd class="mono">${fmt.num(det.ra, 5)}, ${fmt.num(det.dec, 5)}</dd></div>` +
    `<div><dt>Epochs</dt><dd class="mono">${fmt.escape(det.pair || '--')}${Number.isFinite(det.mjd_a) ? ` (MJD ${fmt.num(det.mjd_a, 1)} → ${fmt.num(det.mjd_b, 1)})` : ''}</dd></div>` +
    (det.delta_mag != null ? `<div><dt>Brightness</dt><dd class="mono">${det.delta_mag > 0 ? '+' : ''}${det.delta_mag} mag</dd></div>` : '') +
    (Number.isFinite(det.sign) && det.kind !== 'dipole' ? `<div><dt>Change</dt><dd>${det.sign < 0 ? 'got fainter' : 'got brighter'}</dd></div>` : '') +
    (Number.isFinite(det.n_pairs_seen) ? `<div><dt>Seen in</dt><dd>${det.n_pairs_seen} epoch pair${det.n_pairs_seen === 1 ? '' : 's'}</dd></div>` : '') +
    `<div class="expert-only"><dt>ID</dt><dd class="mono">${fmt.escape(det.detection_id || '--')}</dd></div>` +
    `<div class="expert-only"><dt>Confidence</dt><dd>${fmt.escape(det.confidence || '--')} · priority ${fmt.escape(det.priority ?? '--')}</dd></div>` +
    '</dl>';

  const showSed = nearTarget(det) && d.sed &&
    ((d.sed.points || []).concat(d.sed.spherex || [])).some((p) => p.mjy > 0 && p.lam_um > 0);

  body.innerHTML =
    `<div class="vet-summary">${categoryBadge(det)}<p class="plain-verdict">${fmt.escape(plainVerdict(det))}</p></div>` +
    '<div class="vet-grid">' +
      '<div class="vet-col">' +
        vetSection('Pictures', cutoutsBlock(det)) +
        vetSection('Why the pipeline says so', reasons + facts) +
        neowiseBlock(det) +
        (showSed ? vetSection('Target spectrum / SED',
          `<figure class="chart vet-sed"><canvas id="vet-sed" role="img" aria-label="${fmt.escape(sedSummary(d.sed))}"></canvas></figure>`) : '') +
      '</div>' +
      '<div class="vet-col">' +
        vetSection('Asteroid check', asteroidBlock(det), det.asteroid && det.asteroid.status === 'unavailable' ? 'is-caution' : '') +
        vetSection('ML score', mlBlock(det)) +
        vetSection('Evidence score', evidenceBlock(det)) +
        vetSection('NEOSSat', neossatBlock(det)) +
        vetSection('Look it up', linksBlock(det)) +
        voteBlock(det) +
      '</div>' +
    '</div>';

  paintCutouts(det);
  if (showSed) drawSed(d.sed, 'vet-sed');
  enhanceVetCardM3(body, det, index);

  body.querySelectorAll('[data-vote]').forEach((btn) => {
    btn.addEventListener('click', () => sendVote(det, btn.dataset.vote, body.querySelector('.vet-vote')));
  });
  const jump = body.querySelector('[data-jump-vote]');
  if (jump) {
    jump.addEventListener('click', (e) => {
      e.preventDefault();
      const first = body.querySelector('[data-vote]:not([disabled])') || body.querySelector('#vet-vote-h');
      if (first) {
        if (first.tagName === 'H3') first.tabIndex = -1;
        first.scrollIntoView({ block: 'center', behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
        first.focus({ preventScroll: true });
      }
    });
  }
}

function stepVetCard(delta) {
  const dets = (state.data && state.data.detections) || [];
  const next = state.vetIndex + delta;
  if (next < 0 || next >= dets.length) return;
  state.vetIndex = next;
  selectDetection(next);
  renderVetCard(next);
  const btn = $(delta < 0 ? 'vet-prev' : 'vet-next');
  if (btn && btn.disabled) $('vet-title').focus();
}

// --------------------------------------------------------- help classify

async function loadClassifyQueue() {
  const list = $('classify-list');
  const note = $('classify-note');
  if (!list) return;
  if (!MOCK_V2 && !liveBackendBase()) {
    list.innerHTML = '';
    if (note) note.innerHTML = '<span class="needs-backend">Help classify needs the live backend; this copy of the site is pre-rendered.</span>';
    return;
  }
  if (note) note.textContent = 'Loading…';
  const res = await fetchV2Json('votes/queue', '?n=10');
  if (!res.ok) {
    list.innerHTML = '';
    if (note) {
      note.innerHTML = res.status === 404
        ? '<span class="needs-backend">Help classify needs the live backend (this server has no vote queue yet).</span>'
        : `Could not load the list (${fmt.escape(res.error || `HTTP ${res.status}`)}).`;
    }
    return;
  }
  const raw = res.data;
  const items = Array.isArray(raw) ? raw : (raw && (raw.items || raw.queue || raw.detections)) || [];
  if (!items.length) {
    list.innerHTML = '';
    if (note) note.textContent = 'Nothing to classify right now — thank you!';
    return;
  }
  const votes = myVotes();
  list.innerHTML = items.slice(0, 10).map((it, i) => {
    const cat = it.category && CATEGORY_INFO[it.category] ? CATEGORY_INFO[it.category].label : (it.verdict || '');
    const score = it.ml && Number.isFinite(it.ml.real_bogus) ? it.ml.real_bogus : it.real_bogus;
    const done = votes[it.detection_id];
    return `<li class="classify-item">` +
      `<div><b>${fmt.escape(it.common || String(it.target || '').replace(/_/g, ' '))}</b> · ${fmt.escape(kindLabel(it.kind))}` +
      `${Number.isFinite(it.snr) ? ` · ${fmt.num(it.snr, 1)}σ` : ''}` +
      `<div class="vet-muted">${fmt.escape(cat)}${Number.isFinite(score) ? ` · ML ${pct(score)}` : ''}` +
      `${Number.isFinite(it.ra) ? ` · ${fmt.num(it.ra, 4)}, ${fmt.num(it.dec, 4)}` : ''}` +
      `${done ? ` · you voted ${fmt.escape(done)}` : ''}</div></div>` +
      `<button type="button" class="btn btn-secondary" data-classify="${i}">Look at it</button></li>`;
  }).join('');
  if (note) note.textContent = `${items.length} detection${items.length === 1 ? '' : 's'} need a human look.`;
  list.querySelectorAll('[data-classify]').forEach((btn) => {
    btn.addEventListener('click', () => openQueuedDetection(items[parseInt(btn.dataset.classify, 10)], btn));
  });
}

async function openQueuedDetection(item, opener) {
  if (!item) return;
  const sel = $('target-select');
  if (item.target && sel && sel.value !== item.target) {
    if (![...sel.options].some((o) => o.value === item.target)) {
      setText('classify-note', `${item.target} is not in this deployment's field list.`);
      return;
    }
    sel.value = item.target;
    await waitForPipeline();
    await runPipeline();
  }
  const dets = (state.data && state.data.detections) || [];
  let index = dets.findIndex((d) => d.detection_id && d.detection_id === item.detection_id);
  if (index < 0 && Number.isFinite(item.ra)) {
    let best = Infinity;
    dets.forEach((d, i) => {
      const sep = historySeparationArcsec(d.ra, d.dec, item.ra, item.dec);
      if (sep < best && sep < 6) { best = sep; index = i; }
    });
  }
  if (index < 0) {
    setText('classify-note', 'That detection is not in the current snapshot of its field.');
    return;
  }
  selectDetection(index);
  openVetCard(index, opener);
}

// ------------------------------------------------------------ accuracy page

function v2Frame(id) {
  const canvas = $(id);
  if (!canvas) return null;
  const T = chartTheme();
  const dpr = window.devicePixelRatio || 1;
  const w = Math.round(canvas.clientWidth) || 360, h = Math.round(canvas.clientHeight) || 220;
  canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = T.bg; ctx.fillRect(0, 0, w, h);
  // left margin leaves room for the rotated axis title (x ~ 12) clear of the tick labels
  const f = { ctx, w, h, left: 62, right: w - 14, top: 14, bottom: h - 36 };
  f.X = scaler(0, 1, f.left, f.right);
  f.Y = scaler(0, 1, f.bottom, f.top);
  ctx.strokeStyle = T.grid; ctx.lineWidth = 1;
  ctx.font = '11px "DM Mono", ui-monospace, Menlo, monospace';
  ctx.fillStyle = T.muted;
  [0, 0.25, 0.5, 0.75, 1].forEach((t) => {
    ctx.beginPath(); ctx.moveTo(f.left, f.Y(t)); ctx.lineTo(f.right, f.Y(t)); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(f.X(t), f.top); ctx.lineTo(f.X(t), f.bottom); ctx.stroke();
    ctx.textAlign = 'right'; ctx.fillText(`${Math.round(t * 100)}%`, f.left - 6, f.Y(t) + 4);
    ctx.textAlign = 'center'; ctx.fillText(`${Math.round(t * 100)}%`, f.X(t), f.bottom + 15);
  });
  return f;
}

function axisTitles(f, x, y) {
  const { ctx } = f;
  ctx.fillStyle = chartTheme().text;
  ctx.font = '11px "DM Mono", ui-monospace, Menlo, monospace';
  ctx.textAlign = 'center';
  ctx.fillText(x, (f.left + f.right) / 2, f.h - 4);
  ctx.save();
  ctx.translate(13, (f.top + f.bottom) / 2);
  ctx.rotate(-Math.PI / 2);
  ctx.fillText(y, 0, 0);
  ctx.restore();
}

function drawPrCurve(id, curve) {
  const f = v2Frame(id);
  if (!f) return;
  const pts = (curve || []).filter((p) => Array.isArray(p) && p.length >= 2).sort((a, b) => a[0] - b[0]);
  const { ctx } = f;
  ctx.strokeStyle = chartTheme().blue; ctx.lineWidth = 2;
  ctx.beginPath();
  pts.forEach(([r, p], i) => { if (i) ctx.lineTo(f.X(r), f.Y(p)); else ctx.moveTo(f.X(r), f.Y(p)); });
  ctx.stroke();
  axisTitles(f, 'recall (share of real ones found)', 'precision');
}

function drawCalibration(id, cal) {
  const f = v2Frame(id);
  if (!f) return;
  const { ctx } = f;
  const T = chartTheme();
  ctx.strokeStyle = T.muted; ctx.setLineDash([4, 4]); ctx.lineWidth = 1;
  ctx.beginPath(); ctx.moveTo(f.X(0), f.Y(0)); ctx.lineTo(f.X(1), f.Y(1)); ctx.stroke();
  ctx.setLineDash([]);
  const pts = (cal || []).filter((p) => Array.isArray(p) && p.length >= 2);
  const maxN = Math.max(1, ...pts.map((p) => p[2] || 1));
  ctx.strokeStyle = T.amber; ctx.lineWidth = 1.5;
  ctx.beginPath();
  pts.forEach(([pr, ob], i) => { if (i) ctx.lineTo(f.X(pr), f.Y(ob)); else ctx.moveTo(f.X(pr), f.Y(ob)); });
  ctx.stroke();
  ctx.fillStyle = T.amber;
  pts.forEach(([pr, ob, n]) => {
    ctx.beginPath(); ctx.arc(f.X(pr), f.Y(ob), 2.5 + 4 * Math.sqrt((n || 1) / maxN), 0, Math.PI * 2); ctx.fill();
  });
  axisTitles(f, 'ML score said (chance real)', 'turned out real');
}

function heatColour(v) {
  const lut = RAMPS.viridis;
  const k = Math.round(Math.max(0, Math.min(1, v)) * 255) * 3;
  const rgb = [lut[k], lut[k + 1], lut[k + 2]];
  const lum = (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255;
  return { bg: `rgb(${rgb.join(',')})`, fg: lum > 0.5 ? '#0b0e12' : '#ffffff' };
}

const HEAT_TITLES = { brightening: 'Brightening sources', fading: 'Fading sources', mover: 'Moving sources' };

function recallHeatmaps(grid) {
  const cats = [...new Set(grid.map((g) => g.category || 'all'))];
  return cats.map((cat) => {
    const cells = grid.filter((g) => (g.category || 'all') === cat);
    const snrs = [...new Set(cells.map((g) => g.snr))].sort((a, b) => a - b);
    const mus = [...new Set(cells.map((g) => g.mu))].sort((a, b) => a - b);
    const head = snrs.map((s) => `<th scope="col">S/N ${fmt.escape(s)}</th>`).join('');
    const body = mus.map((mu) => `<tr><th scope="row">${mu ? `${fmt.escape(mu)}″/yr` : 'not moving'}</th>` + snrs.map((s) => {
      const c = cells.find((g) => g.snr === s && g.mu === mu);
      if (!c || !Number.isFinite(c.recall)) return '<td class="heat-na">—</td>';
      const col = heatColour(c.recall);
      return `<td style="background:${col.bg};color:${col.fg}" title="${c.n ? `${c.n} planted` : ''}">${Math.round(c.recall * 100)}%</td>`;
    }).join('') + '</tr>').join('');
    return `<div class="heat-wrap"><table class="heat-table">` +
      `<caption>${fmt.escape(HEAT_TITLES[cat] || cat)}</caption>` +
      `<thead><tr><th scope="col"><span class="sr-only">speed</span></th>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
  }).join('');
}

function accuracyTile(label, value, ci, line, prev, ciFmt = pct) {
  // ciFmt: how the interval's ends are written -- the same way as the value (percent, or 0.00 for PR-AUC)
  const ciText = Array.isArray(ci) && ci.length === 2
    ? `<span class="tile-ci">95% CI ${ciFmt(ci[0])}–${ciFmt(ci[1])}</span>` : '';
  // prev: the previous model on the same test, e.g. "v18 on the same test: 30%"
  const prevText = prev ? `<p class="tile-prev">${prev}</p>` : '';
  return `<div class="acc-tile"><div class="tile-label">${label}</div>` +
    `<div class="tile-value">${value}</div>${ciText}${prevText}<p class="tile-line">${line}</p></div>`;
}

// The model card as a short readable summary. Big blocks (metrics, curves, the markdown card) are left out:
// the numbers are already in the tiles and the test table above, and the full JSON is one link away.
function modelCard(model, url) {
  if (!model) return '<p class="vet-muted">No ML model specification published yet.</p>';
  const plain = (v) => (v === null || v === undefined ? '' : (typeof v === 'object' ? '' : String(v)));
  const row = (label, value) => (value ? `<div><dt>${fmt.escape(label)}</dt><dd>${fmt.escape(value)}</dd></div>` : '');
  const d = model.data && typeof model.data === 'object' ? model.data : {};
  const tiers = model.tiers && typeof model.tiers === 'object' ? model.tiers : {};
  const files = model.files && typeof model.files === 'object' ? model.files : {};
  const pipe = model.pipeline && typeof model.pipeline === 'object' ? model.pipeline : {};
  const tierText = Number.isFinite(tiers.candidate)
    ? `candidate ≥ ${tiers.candidate}` + (Number.isFinite(tiers.review) ? `, review ≥ ${tiers.review} (sent to the vote queue), low below` : '')
    : plain(tiers.meaning);
  const rows = [
    row('Version', plain(model.version)),
    row('What it is', plain(model.model_family)),
    row('Needs', plain(pipe.needs)),
    row('Tested on', plain(model.split)),
    row('Training data', plain(d.fields)),
    row('Labels', plain(d.labels)),
    row('Label check', plain(d.atlas_rule)),
    row('Shortcut fix', plain(d.shortcut_fix)),
    row('Tiers', tierText),
    row('Score meaning', plain(model.calibration)),
    row('Model file', plain(files.model)),
    row('Report', plain(files.report)),
  ].join('');
  const goals = model.future_work && model.future_work.goals && typeof model.future_work.goals === 'object'
    ? Object.entries(model.future_work.goals).filter(([, v]) => typeof v !== 'object' && !String(v).startsWith('{'))
    : [];
  const goalsHtml = goals.length
    ? '<h4 class="model-card-sub">Future work (goals for the next model)</h4><ul class="model-goals">' +
      goals.map(([k, v]) => `<li>${fmt.escape(k)} <span class="vet-muted">— now ${fmt.escape(String(v))}</span></li>`).join('') + '</ul>'
    : '';
  return `<dl class="prov-list model-card">${rows || row('Version', plain(model.version) || 'unknown')}</dl>${goalsHtml}` +
    (url && !MOCK_V2 ? `<p>${extLink(url, 'Full model card (JSON)')}</p>` : '');
}

async function openAccuracy(opener) {
  const body = $('accuracy-body');
  openSheet('accuracy', opener);
  if (!body) return;
  body.setAttribute('aria-busy', 'true');
  body.innerHTML = '<p class="vet-muted">Loading the accuracy measurements…</p>';
  const [metricsRes, modelRes] = await Promise.all([fetchV2Json('metrics'), fetchV2Json('model')]);
  body.setAttribute('aria-busy', 'false');
  const m = metricsRes.ok ? metricsRes.data : null;
  const model = modelRes.ok && modelRes.data && !modelRes.data.error ? modelRes.data : null;
  if (!m || m.error || (!m.classifier && !m.null_test && !m.injection)) {
    body.innerHTML = '<div class="empty-state"><h3>No accuracy measurements yet</h3>' +
      '<p>They appear here once the evaluation has run: it plants fake sources in real SPHEREx images, ' +
      'runs the pipeline on empty sky to count false alarms, and scores the ML model on fields it never saw.</p>' +
      `<p class="vet-muted">Source: <code>/api/metrics</code> (${metricsRes.status ? `HTTP ${metricsRes.status}` : 'not reachable'}).</p>` +
      (model ? `<h3>ML model specification</h3>${modelCard(model, modelRes.url)}` : '') + '</div>';
    return;
  }
  const c = m.classifier || {};
  const ci = c.ci95 || {};
  const nt = m.null_test || {};
  const inj = m.injection || {};
  const th = m.threshold || {};
  const ak = m.answer_key || {};
  const p = m.pipeline || {};
  const num2 = (v) => (Number.isFinite(v) ? v.toFixed(2) : '—');

  // The previous model scored on the SAME test (metrics.classifier.compare), so the two can be read side by side.
  const cmp = c.compare || null;
  const prevName = cmp && cmp.model_version ? (cmp.model_version.match(/v\d+/) || ['previous model'])[0] : null;
  const prevLine = (v, f) => (cmp && Number.isFinite(cmp[v]) ? `${prevName} on the same test: ${f(cmp[v])}` : '');
  const nSteady = c.n_steady ?? (c.confusion ? (c.confusion.fp + c.confusion.tn) : null);
  const int = (v) => (Number.isFinite(v) ? Math.round(v).toLocaleString('en') : '—');
  // small rates (a few percent) keep one decimal, so 1.2 % is not shown as "1 %"
  const pct1 = (v) => (Number.isFinite(v) ? `${(100 * v).toFixed(v < 0.1 ? 1 : 0)}%` : '—');
  const tiles = [
    accuracyTile('Precision', pct(c.precision), ci.precision,
      Number.isFinite(c.precision)
        ? `Of everything the model flags as a real change, ${pct(c.precision)} is real.` +
          (Number.isFinite(c.n_real) && Number.isFinite(nSteady)
            ? ` Real changes are rare: in ${int(c.n_real + nSteady)} comparisons of a star between two visits, ` +
              `${int(c.n_real)} were real changes, so even a few wrong flags among the steady ones lower this number.`
            : '')
        : 'Not measured yet.', prevLine('precision', pct)),
    accuracyTile('Recall', pct(c.recall), ci.recall,
      Number.isFinite(c.recall)
        ? `Of ${c.n_real ?? 'the'} real brightness changes of catalogued stars, the model catches ${pct(c.recall)}.` +
          (c.by_region && c.by_region.LMC && c.by_region.elsewhere
            ? ` Most of these stars are in the Large Magellanic Cloud, where we catch ${c.by_region.LMC.stars_caught} of ` +
              `${c.by_region.LMC.stars} stars; elsewhere in the sky only ${c.by_region.elsewhere.stars_caught} of ` +
              `${c.by_region.elsewhere.stars}.`
            : '')
        : 'Not measured yet.', prevLine('recall', pct)),
    accuracyTile('Steady stars flagged', pct1(c.steady_flag_rate), ci.steady_flag_rate,
      Number.isFinite(c.steady_flag_rate)
        ? `Of ${int(nSteady)} comparisons where the star did not change, the model wrongly flags ${pct1(c.steady_flag_rate)} ` +
          (c.confusion ? `(${int(c.confusion.fp)}) ` : '') + '— lower is better.'
        : 'Not measured yet.', prevLine('steady_flag_rate', pct1), pct1),
    accuracyTile('PR-AUC', num2(c.pr_auc), ci.pr_auc, 'How well the ML score puts real ones ahead of bogus ones (1.00 is perfect).',
      prevLine('pr_auc', num2), num2),
  ].join('');
  const facts = [];
  if (Number.isFinite(nt.candidate_false_alarms_per_field)) {
    // Headline: what is left after the model's check when it is measured; the pipeline-level count before the check and
    // the raw count (mostly leftovers around bright stars) are context.
    const after = nt.candidate_false_alarms_per_field_after_model;
    const headline = Number.isFinite(after) ? after : nt.candidate_false_alarms_per_field;
    facts.push(accuracyTile(Number.isFinite(after) ? 'False alarms after the ML check' : 'False alarms', num2(headline), null,
      `Fake candidates per field: on ${nt.n_fields ?? 'several'} patches we compared two halves of the same visit` +
      (nt.mode === 'website' ? ', each stacked across all detectors as the site does,' : '') +
      ` so nothing could really change. Before the ML check ${num2(nt.candidate_false_alarms_per_field)} fakes per field came out as ` +
      'new candidates or "steady star changed".' +
      (Number.isFinite(after)
        ? ` The ML model agrees with ${num2(after)} of them per field, which is what remains if its check is used to filter (it is shown next to each candidate for now).`
        : '') +
      (Number.isFinite(nt.false_alarms_per_field)
        ? ` In total there were ${num2(nt.false_alarms_per_field)} fake detections per field; the automatic checks label the rest` +
          (nt.false_alarms_per_field_by_category && Number.isFinite(nt.false_alarms_per_field_by_category.BRIGHT_STAR_ARTEFACT)
            ? ` (${num2(nt.false_alarms_per_field_by_category.BRIGHT_STAR_ARTEFACT)} as bright-star glare, ` +
              `${num2(nt.false_alarms_per_field_by_category.KNOWN_VARIABLE || 0)} as known variable stars, ` +
              `${num2(nt.false_alarms_per_field_by_category.KNOWN_MOVER || 0)} as known moving stars)`
            : '') + ', so they are not shown as new.'
        : '')));
  } else if (Number.isFinite(nt.false_alarms_per_field)) {
    facts.push(accuracyTile('False alarms (raw)', num2(nt.false_alarms_per_field), null,
      `On ${nt.n_fields ?? 'several'} patches of empty sky there were ${num2(nt.false_alarms_per_field)} raw detections per field ` +
      'before the automatic checks (mostly leftovers around bright stars).'));
  }
  if (Number.isFinite(inj.recall_findable)) {
    const bc = inj.by_class || {};
    const slow = bc.below_resolution || {};
    // movers that are clearly visible (signal >= 10) at each planted speed, from the grid below
    const moverAt = (mu) => {
      const cells = (inj.grid || []).filter((g) => g.category === 'mover' && g.mu === mu && g.snr >= 10);
      const n = cells.reduce((a, g) => a + (g.n || 0), 0);
      const k = cells.reduce((a, g) => a + (g.n_recovered || 0), 0);
      return n ? k / n : NaN;
    };
    const fast = moverAt(20), medium = moverAt(10);
    facts.push(accuracyTile('Planted sources found', pct(inj.recall_findable), null,
      `Of the fake sources we planted in real images that SPHEREx can physically see (above the detection cut, ` +
      `and movers that move far enough between the visits), we found ${pct(inj.recall_findable)}.` +
      (Number.isFinite(fast) ? ` Clearly visible moving objects: ${pct(fast)} found at 20″ per year` +
        (Number.isFinite(medium) ? `, ${pct(medium)} at 10″ per year (they move only about half their own blur between visits).` : '.') : '') +
      (Number.isFinite(slow.recall) ? ` Movers too slow for SPHEREx to separate: ${pct(slow.recall)} found.` : '') +
      (Number.isFinite(inj.recall_overall) ? ` Everything planted, including those and sources planted under the cut on purpose: ${pct(inj.recall_overall)}.` : '')));
  } else if (Number.isFinite(inj.recall_overall)) {
    facts.push(accuracyTile('Planted sources found', pct(inj.recall_overall), null,
      `Of the fake sources we planted in real images, we found ${pct(inj.recall_overall)}.`));
  }
  const chg = (ak.vsx_by_change || {}).changed;
  const stdy = (ak.vsx_by_change || {}).steady;
  // A rate from a handful of stars would mislead: the "changed" tile needs >= 10 confirmed changes.
  if (chg && chg.n >= 10 && Number.isFinite(ak.recall_changed)) {
    const st = (ak.vsx_by_change || {}).steady;
    facts.push(accuracyTile('Variables that changed, seen', pct(ak.recall_changed), null,
      `Of ${chg.n} catalogued variable stars that really changed between the two visits ` +
      '(checked with ATLAS light curves taken at the same dates), we detected ' +
      `${chg.n_detected} (${pct(ak.recall_changed)}).` +
      (st ? ` ${st.n} stayed steady, so there was nothing to detect.` : '') +
      (Number.isFinite(ak.recall) ? ` Of all catalogued variables, changed or not: ${pct(ak.recall)}.` : '')));
  } else if (Number.isFinite((ak.by_class || {}).vsx_variable ?? ak.recall)) {
    const vr = (ak.by_class || {}).vsx_variable ?? ak.recall;
    const vn = (ak.by_class_n || {}).vsx_variable ?? ak.n;
    const checked = (chg ? chg.n : 0) + (stdy ? stdy.n : 0);
    facts.push(accuracyTile('Known variables seen', `≥ ${pct(vr)}`, null,
      `A lower bound, not a miss rate: of ${vn ?? 'the'} catalogued variable stars in these fields we detected ${pct(vr)}, ` +
      'but a catalogued variable need not change between the two visits, so there may be nothing to detect.' +
      (checked ? ` Light curves taken on the same dates (ATLAS) could check ${checked} of them: ${stdy ? stdy.n : 0} stayed steady and ` +
        `${chg ? chg.n : 0} changed — too few changed stars yet for a reliable detection rate.` : '')));
  }
  if (Number.isFinite(th.sigma)) {
    facts.push(accuracyTile('Threshold', `${fmt.num(th.sigma, 1)}σ`, null,
      `We only flag changes stronger than ${fmt.num(th.sigma, 1)}σ` +
      (th.method ? `: ${fmt.escape(th.method)}.` : '.')));
  }

  const pr = c.pr_curve || [];
  const cal = c.calibration || [];
  const calGap = cal.length
    ? cal.reduce((best, x) => (Math.abs(x[1] - x[0]) > Math.abs(best[1] - best[0]) ? x : best), cal[0]) : null;
  const prMid = pr.length ? pr.reduce((best, x) => (Math.abs(x[0] - 0.9) < Math.abs(best[0] - 0.9) ? x : best), pr[0]) : null;
  const prText = prMid ? `Precision-recall curve: at ${pct(prMid[0])} recall the precision is ${pct(prMid[1])}. PR-AUC ${num2(c.pr_auc)}.` : '';
  const calText = calGap ? `Calibration: points close to the dashed diagonal mean the ML percentage can be taken at face value. ` +
    `Largest gap: the model said ${pct(calGap[0])} and ${pct(calGap[1])} turned out real` +
    (Number.isFinite(calGap[2]) ? ` (only ${calGap[2]} stars in that group).` : '.') : '';

  const conf = c.confusion;
  let confHtml = '';
  if (conf && Array.isArray(conf.matrix) && Array.isArray(conf.labels)) {
    const L = conf.labels;
    confHtml = '<table class="conf-table"><caption>Confusion matrix (rows: true label, columns: what the model said)</caption>' +
      `<thead><tr><th scope="col"><span class="sr-only">true \\ predicted</span></th>${L.map((l) => `<th scope="col">said ${fmt.escape(l)}</th>`).join('')}</tr></thead><tbody>` +
      conf.matrix.map((row, i) => `<tr><th scope="row">really ${fmt.escape(L[i])}</th>${row.map((v, j) =>
        `<td class="${i === j ? 'conf-ok' : 'conf-bad'}">${fmt.escape(v)}</td>`).join('')}</tr>`).join('') +
      '</tbody></table>';
  }
  const AK_NAMES = { high_pm_star: 'fast-moving stars', vsx_variable: 'catalogued variable stars', asteroid: 'known asteroids' };
  const byClass = ak.by_class && Object.keys(ak.by_class).length
    ? '<table class="kv-table"><caption class="vet-muted">Real objects in these fields that we found</caption><tbody>' +
      Object.entries(ak.by_class).map(([k, v]) => {
        const n = (ak.by_class_n || {})[k];
        const found = Number.isFinite(n) ? Math.round(v * n) : null;
        return `<tr><th scope="row">${fmt.escape(AK_NAMES[k] || k.replace(/_/g, ' '))}</th>` +
          `<td class="mono">${found !== null ? `${found} of ${n}` : pct(v)}</td></tr>`;
      }).join('') +
      '</tbody></table>' : '';

  // Easy -> hard tests, both models (metrics.classifier.test_comparison from the model card).
  const tc = Array.isArray(c.test_comparison) ? c.test_comparison : [];
  const cell = (b, k, f) => (b && Number.isFinite(b[k]) ? f(b[k]) : '—');
  const pctS = (v) => `${(100 * v).toFixed(v < 0.1 ? 1 : 0)}%`;
  // Which of the two models is better on each measure (higher is better, except steady flagged)
  const LOWER_BETTER = { steady_flag_rate: true };
  const better = (t, mk, k) => {
    const a = t[mk], o = t[mk === 'v19' ? 'v18' : 'v19'];
    if (!a || !o || !Number.isFinite(a[k]) || !Number.isFinite(o[k]) || a[k] === o[k]) return false;
    return LOWER_BETTER[k] ? a[k] < o[k] : a[k] > o[k];
  };
  const metricCell = (t, mk, k, f) => {
    const b = t[mk];
    const win = better(t, mk, k);
    return `<td class="mono${win ? ' acc-better' : ''}">${cell(b, k, f)}${win ? '<span class="sr-only"> (better)</span>' : ''}</td>`;
  };
  const testsHtml = tc.length
    ? '<h3>Easy and hard tests: v19 vs v18</h3>' +
      '<p class="acc-note">Both models on the 245 locked sky fields that neither was trained on, split into three tests by how strong ' +
      'the change\'s signal is (S/N): each test holds a third of the real changes, from strong (easy) to faint (hard). ' +
      'Numbers are per change (one star between two visits); each model flags at its own website cut (v19 0.755, v18 0.5). ' +
      'In every column the <span class="acc-better-key">better</span> of the two is highlighted; for "steady flagged" lower is better.</p>' +
      '<div class="acc-compare-wrap"><table class="acc-compare"><caption class="sr-only">Precision, recall, PR-AUC and steady stars flagged for v18 and v19 on three tests</caption>' +
      '<thead><tr><th scope="col">Test</th><th scope="col">Model</th><th scope="col">Precision</th><th scope="col">Recall</th>' +
      '<th scope="col">PR-AUC</th><th scope="col">Steady flagged</th></tr></thead><tbody>' +
      tc.map((t) => ['v18', 'v19'].map((mk, j) => {
        const b = t[mk];
        const head = j === 0
          ? `<th scope="rowgroup" rowspan="2" class="acc-test"><span class="acc-level acc-level-${fmt.escape(t.level || '')}">${fmt.escape(t.level || '')}</span>` +
            `<b>${fmt.escape(t.name)}</b><span class="acc-test-what">${fmt.escape(t.what || '')}</span>` +
            `${t.note ? `<span class="acc-test-note">${fmt.escape(t.note)}</span>` : ''}</th>` : '';
        return `<tr class="acc-row-${mk}">${head}<th scope="row"><span class="model-chip model-chip-${mk}">${mk}</span></th>` +
          (b ? metricCell(t, mk, 'precision', pctS) + metricCell(t, mk, 'recall', pctS) +
               metricCell(t, mk, 'pr_auc', num2) + metricCell(t, mk, 'steady_flag_rate', pctS)
             : '<td colspan="4" class="vet-muted">not measurable on this test</td>') + '</tr>';
      }).join('')).join('') +
      '</tbody></table></div>'
    : '';

  body.innerHTML =
    `<p class="acc-lead">How often SPHERExLens is right, measured on fake sources planted in real images, on empty sky, and on fields the model never trained on.</p>` +
    `<p class="vet-muted mono">pipeline ${fmt.escape(p.pipeline_version || '?')} · config ${fmt.escape(p.config_hash || '?')} · model ${fmt.escape(p.model_version || c.model_version || 'none')}` +
    `${c.measured_utc ? ` · ML numbers: held-out test of ${fmt.escape(formatTimestamp(c.measured_utc))}` : ''}` +
    `${m.generated_utc ? ` · pipeline numbers: measured ${fmt.escape(formatTimestamp(m.generated_utc))}` : ''}${c.split ? ` · split: ${fmt.escape(c.split)}` : ''}</p>` +
    (MOCK_V2 ? '<p class="needs-backend">Mock numbers (?mock=v2) — not a real measurement.</p>' : '') +
    `<h3>The ML model</h3><div class="acc-tiles">${tiles}</div>` +
    testsHtml +
    (facts.length ? `<h3>The whole pipeline</h3><div class="acc-tiles acc-tiles-wide">${facts.join('')}</div>` : '') +
    '<div class="acc-charts">' +
      (pr.length ? `<figure class="chart acc-chart"><figcaption>Precision vs recall</figcaption><canvas id="acc-pr" role="img" aria-label="${fmt.escape(prText)}"></canvas><p class="chart-summary">${fmt.escape(prText)}</p></figure>` : '') +
      (cal.length ? `<figure class="chart acc-chart"><figcaption>Calibration: is “90%” really 90%?</figcaption><canvas id="acc-cal" role="img" aria-label="${fmt.escape(calText)}"></canvas><p class="chart-summary">${fmt.escape(calText)}</p></figure>` : '') +
    '</div>' +
    (confHtml || byClass ? `<div class="acc-tables">${confHtml}${byClass}</div>` : '') +
    ((inj.grid || []).length ? `<h3>Where we find planted sources</h3><p class="acc-note">Each box is the share of planted sources we found. Left to right: fainter to brighter (S/N = signal strength; the detection cut is 6). Top to bottom: slower to faster movement. Darker boxes = fewer found.</p><div class="heat-grid">${recallHeatmaps(inj.grid)}</div>` : '') +
    `<h3>ML model specification</h3>${modelCard(model, modelRes.url)}`;

  state.accCurves = { pr, cal };
  if (pr.length) drawPrCurve('acc-pr', pr);
  if (cal.length) drawCalibration('acc-cal', cal);
}

// ---------------------------------------------------------------- credits

const CREDITS_FALLBACK = [
  { name: 'NASA/IPAC Infrared Science Archive (IRSA)', provides: 'SPHEREx Level-2 images; WISE, AllWISE and NEOWISE photometry',
    licence: 'NASA data, no usage restrictions; acknowledgement requested', url: 'https://irsa.ipac.caltech.edu/',
    text: 'This research has made use of the NASA/IPAC Infrared Science Archive, which is funded by the National Aeronautics and Space Administration and operated by the California Institute of Technology. SPHEREx is a joint project of the Jet Propulsion Laboratory and the California Institute of Technology, funded by NASA. WISE is a joint project of UCLA and JPL/Caltech, funded by NASA; NEOWISE is a project of JPL/Caltech funded by NASA’s Planetary Science Division.' },
  { name: 'ESA Gaia (DPAC)', provides: 'Gaia DR3 positions, proper motions and variability flags',
    licence: 'CC BY-SA 3.0 IGO', url: 'https://www.cosmos.esa.int/gaia',
    text: 'This work has made use of data from the European Space Agency (ESA) mission Gaia, processed by the Gaia Data Processing and Analysis Consortium (DPAC). Funding for the DPAC has been provided by national institutions, in particular the institutions participating in the Gaia Multilateral Agreement.' },
  { name: 'STScI MAST', provides: 'Gaia catalogue links (MAST Portal)',
    licence: 'public archive; acknowledgement requested', url: 'https://archive.stsci.edu/',
    text: 'Links to the Mikulski Archive for Space Telescopes (MAST) at the Space Telescope Science Institute.' },
  { name: 'JPL Solar System Dynamics', provides: 'Small-Body Database (SBDB) and SB Identification asteroid check',
    licence: 'NASA data, no usage restrictions', url: 'https://ssd.jpl.nasa.gov/',
    text: 'Asteroid identifications use the JPL Small-Body Identification service and Small-Body Database (NASA/JPL Solar System Dynamics).' },
  { name: 'Canadian Astronomy Data Centre (CADC)', provides: 'SSOIS asteroid check; NEOSSat archive',
    licence: 'see CADC terms of use', url: 'https://www.cadc-ccda.hia-iha.nrc-cnrc.gc.ca/',
    text: 'This research used the facilities of the Canadian Astronomy Data Centre operated by the National Research Council of Canada with the support of the Canadian Space Agency. SSOIS: Gwyn, Hill & Kavelaars (2012).' },
  { name: 'Canadian Space Agency — NEOSSat', provides: 'NEOSSat images',
    licence: 'Open Government Licence – Canada', url: 'https://open.canada.ca/en/open-government-licence-canada',
    text: 'Contains information licensed under the Open Government Licence – Canada (NEOSSat data, Canadian Space Agency).' },
  { name: 'AAVSO VSX via CDS VizieR', provides: 'variable-star catalogue',
    licence: 'see AAVSO and CDS terms', url: 'https://www.aavso.org/vsx/',
    text: 'This research has made use of the International Variable Star Index (VSX) database, operated at AAVSO, Cambridge, Massachusetts, USA, and of the VizieR catalogue access tool, CDS, Strasbourg, France (DOI: 10.26093/cds/vizier). SIMBAD links: CDS, Strasbourg.' },
  { name: 'WiseView (byw.tools / Backyard Worlds)', provides: 'the “Open in WiseView” image blinker',
    licence: 'external tool, linked only', url: 'http://byw.tools/wiseview',
    text: 'WiseView: Caselden et al. (2018), built for the Backyard Worlds: Planet 9 citizen-science project.' },
];

function normaliseCredits(data) {
  const list = Array.isArray(data) ? data
    : (data && (data.sources || data.credits || data.items)) || null;
  if (!Array.isArray(list) || !list.length) return null;
  return list.map((c) => (typeof c === 'string' ? { name: c } : {
    name: c.name || c.title || c.source || 'Data source',
    provides: c.provides || c.data || c.what || '',
    licence: c.licence || c.license || '',
    url: c.url || c.link || '',
    text: c.text || c.acknowledgement || c.acknowledgment || c.citation || '',
  }));
}

async function openCredits(opener) {
  const body = $('credits-body');
  openSheet('credits', opener);
  if (!body) return;
  const res = await fetchV2Json('credits');
  const list = (res.ok && normaliseCredits(res.data)) || CREDITS_FALLBACK;
  const from = res.ok && normaliseCredits(res.data) ? '' : '<p class="vet-muted">Built-in list (the server did not provide <code>/api/credits</code>).</p>';
  body.innerHTML = '<p>SPHERExLens is an independent project. It is not endorsed by NASA, ESA, the Canadian Space Agency or any data provider, and it uses no agency insignia.</p>' +
    from + '<ul class="credits-list">' + list.map((c) =>
    `<li><h3>${fmt.escape(c.name)}</h3>` +
      (c.provides ? `<p><b>Used for:</b> ${fmt.escape(c.provides)}</p>` : '') +
      (c.licence ? `<p><b>Licence:</b> ${fmt.escape(c.licence)}</p>` : '') +
      (c.text ? `<p class="vet-muted">${fmt.escape(c.text)}</p>` : '') +
      (c.url ? `<p>${extLink(c.url, fmt.escape(c.url.replace(/^https?:\/\//, '').replace(/\/$/, '')))}</p>` : '') +
    '</li>').join('') + '</ul>';
}

// ------------------------------------------------------------- deep fields
// GET /api/deep (list) and /api/deep/{name}: forced-photometry light curves of
// every catalogued star in a SPHEREx deep field (Phase 7).

MOCK_FILES.deep = 'dev/mock_deep.json';
state.deep = { field: null, source: -1 };

function deepFlags(s) {
  const out = [];
  if (s.variable) out.push('<span class="vf-tag vf-warn">VARIABLE</span>');
  else if (s.variable_self) out.push('<span class="vf-tag vf-mute" title="varies against its own median, but not against the field ensemble">SELF-VAR</span>');
  if (s.period && s.period.significant) out.push('<span class="vf-tag vf-info">PERIODIC</span>');
  if (s.motion && s.motion.significance > 5) out.push('<span class="vf-tag vf-ok">MOVING</span>');
  return out.join(' ') || '<span class="vet-muted">steady</span>';
}

function drawDeepCurve(id, lc) {
  const canvas = $(id);
  if (!canvas || !lc || !(lc.mjd || []).length) return;
  const T = chartTheme();
  const dpr = window.devicePixelRatio || 1;
  const w = Math.round(canvas.clientWidth) || 600, h = Math.round(canvas.clientHeight) || 200;
  canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.fillStyle = T.bg; ctx.fillRect(0, 0, w, h);
  const pts = lc.mjd.map((m, i) => [m, (lc.ratio || [])[i], (lc.ratio_err || [])[i] || 0])
    .filter((p) => Number.isFinite(p[0]) && Number.isFinite(p[1]));
  if (!pts.length) return;
  const xs = pts.map((p) => p[0]);
  const lo = Math.min(...pts.map((p) => p[1] - p[2]));
  const hi = Math.max(...pts.map((p) => p[1] + p[2]));
  const pad = (hi - lo) * 0.08 || 0.05;
  const X = scaler(Math.min(...xs), Math.max(...xs), 52, w - 12);
  const Y = scaler(lo - pad, hi + pad, h - 30, 12);
  ctx.strokeStyle = T.grid; ctx.fillStyle = T.muted;
  ctx.font = '11px "DM Mono", ui-monospace, Menlo, monospace';
  [lo - pad, (lo + hi) / 2, hi + pad].forEach((v) => {
    ctx.beginPath(); ctx.moveTo(52, Y(v)); ctx.lineTo(w - 12, Y(v)); ctx.stroke();
    ctx.textAlign = 'right'; ctx.fillText(v.toFixed(2), 47, Y(v) + 4);
  });
  if (1 > lo - pad && 1 < hi + pad) {
    ctx.strokeStyle = T.muted; ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(52, Y(1)); ctx.lineTo(w - 12, Y(1)); ctx.stroke();
    ctx.setLineDash([]);
  }
  ctx.textAlign = 'left'; ctx.fillText(`MJD ${Math.min(...xs).toFixed(0)}`, 52, h - 10);
  ctx.textAlign = 'right'; ctx.fillText(`${Math.max(...xs).toFixed(0)}`, w - 12, h - 10);
  ctx.textAlign = 'center'; ctx.fillText('flux / own median', w / 2, h - 10);
  ctx.strokeStyle = T.blue; ctx.fillStyle = T.blue; ctx.lineWidth = 1;
  pts.forEach(([m, r, e]) => {
    const x = X(m);
    if (e) { ctx.beginPath(); ctx.moveTo(x, Y(r - e)); ctx.lineTo(x, Y(r + e)); ctx.stroke(); }
    ctx.beginPath(); ctx.arc(x, Y(r), 2.2, 0, Math.PI * 2); ctx.fill();
  });
}

function renderDeepSource(i) {
  const f = state.deep.field;
  const s = f && f.sources[i];
  const out = $('deep-source');
  if (!s || !out) return;
  state.deep.source = i;
  const lc = s.lightcurve || {};
  const ratios = (lc.ratio || []).filter(Number.isFinite);
  const rms = ratios.length ? Math.sqrt(ratios.reduce((a, r) => a + (r - 1) ** 2, 0) / ratios.length) : null;
  const per = s.period || {};
  const mo = s.motion || {};
  const summary = `${s.id}: ${ratios.length} measurements; scatter ${rms !== null ? `${(rms * 100).toFixed(1)}%` : 'n/a'} around its median` +
    (per.significant ? `; repeats every ${fmt.num(per.period_days, 2)} days` : '') +
    (mo.significance > 5 ? `; moves (${fmt.num(Math.hypot(mo.pm_ra, mo.pm_dec), 0)} mas/yr)` : '') + '.';
  out.innerHTML = `<h3>${fmt.escape(s.id)}</h3><p>${deepFlags(s)}</p>` +
    `<figure class="chart deep-chart"><canvas id="deep-lc" role="img" aria-label="${fmt.escape(`Light curve. ${summary}`)}"></canvas>` +
    `<p class="chart-summary">${fmt.escape(summary)}</p></figure>` +
    '<dl class="prov-list">' +
    `<div><dt>Position</dt><dd class="mono">${fmt.num(s.ra, 5)}, ${fmt.num(s.dec, 5)}${Number.isFinite(s.gmag) ? ` · G ${fmt.num(s.gmag, 2)}` : ''}</dd></div>` +
    `<div><dt>Period</dt><dd class="mono">${per.period_days ? `${fmt.num(per.period_days, 3)} d · FAP ${Number(per.fap).toExponential(1)}${per.significant ? '' : ' (not significant)'}` : 'none found'}</dd></div>` +
    `<div><dt>Motion</dt><dd class="mono">${Number.isFinite(mo.pm_ra) ? `${fmt.num(mo.pm_ra, 1)}, ${fmt.num(mo.pm_dec, 1)} mas/yr · ${fmt.num(mo.significance, 1)}σ` : 'n/a'}</dd></div>` +
    (Number.isFinite(s.ensemble_chi2_median) ? `<div><dt>Field χ² median</dt><dd class="mono">${fmt.num(s.ensemble_chi2_median, 2)}</dd></div>` : '') +
    '</dl>';
  drawDeepCurve('deep-lc', lc);
}

async function loadDeepField(name) {
  const body = $('deep-fields-out');
  if (!body) return;
  body.innerHTML = '<p class="vet-muted">Loading…</p>';
  let res;
  if (MOCK_V2) {
    const r = await fetch('dev/mock_deep_field.json', { cache: 'no-store' });
    res = { ok: r.ok, status: r.status, data: r.ok ? await r.json() : null };
  } else {
    res = await fetchV2Json(`deep/${encodeURIComponent(name)}`);
  }
  if (!res.ok || !res.data || !Array.isArray(res.data.sources)) {
    body.innerHTML = `<p class="vet-muted">Could not load ${fmt.escape(name)} (${res.status ? `HTTP ${res.status}` : 'not reachable'}).</p>`;
    return;
  }
  const f = res.data;
  const rank = (s) => (s.variable ? 0 : 4) + ((s.period || {}).significant ? 0 : 2) + ((s.motion || {}).significance > 5 ? 0 : 1);
  f.sources.sort((a, b) => rank(a) - rank(b));
  state.deep.field = f;
  const rows = f.sources.slice(0, 200).map((s, i) => `<tr><td>${fmt.escape(s.id)}</td>` +
    `<td>${Number.isFinite(s.gmag) ? fmt.num(s.gmag, 1) : '—'}</td><td>${deepFlags(s)}</td>` +
    `<td>${(s.period || {}).significant ? `${fmt.num(s.period.period_days, 2)} d` : '—'}</td>` +
    `<td><button type="button" class="row-btn" data-deep-src="${i}" aria-label="Show the light curve of ${fmt.escape(s.id)}">Light curve</button></td></tr>`).join('');
  body.innerHTML =
    `<p>${fmt.escape(f.name)}: ${f.n_exposures_used ?? '?'} exposures, ${f.n_analysed ?? f.sources.length} stars measured — ` +
    `<b>${f.n_variable ?? 0}</b> variable, <b>${f.n_periodic ?? 0}</b> periodic, <b>${f.n_moving ?? 0}</b> moving.</p>` +
    (f.method ? `<p class="vet-muted">${fmt.escape(f.method)}</p>` : '') +
    (MOCK_V2 ? '<p class="needs-backend">Mock data (?mock=v2).</p>' : '') +
    '<div class="deep-grid"><div class="table-wrap deep-table-wrap"><table class="objects-table deep-table">' +
    '<caption class="sr-only">Stars in this deep field, the interesting ones first</caption>' +
    '<thead><tr><th scope="col">Star</th><th scope="col">G</th><th scope="col">Flags</th><th scope="col">Period</th><th scope="col"><span class="sr-only">Light curve</span></th></tr></thead>' +
    `<tbody>${rows}</tbody></table></div><div id="deep-source" class="deep-source"></div></div>`;
  body.querySelectorAll('[data-deep-src]').forEach((btn) => {
    btn.addEventListener('click', () => renderDeepSource(parseInt(btn.dataset.deepSrc, 10)));
  });
  if (f.sources.length) renderDeepSource(0);
}

async function openDeep(opener) {
  openSheet('deep', opener);
  const body = $('deep-body');
  if (!body) return;
  body.innerHTML = '<p class="vet-muted">Loading the deep-field list…</p>';
  const res = await fetchV2Json('deep');
  const fields = res.ok && res.data && Array.isArray(res.data.fields) ? res.data.fields : [];
  if (!fields.length) {
    body.innerHTML = '<div class="empty-state"><h3>No deep fields yet</h3><p>SPHEREx looks at its two deep fields near the ecliptic poles hundreds of times. ' +
      'When the deep-field run has been done, every star there gets a light curve, and this page lists the ones that vary, repeat or move.</p>' +
      `<p class="vet-muted">Source: <code>/api/deep</code> (${res.status ? `HTTP ${res.status}` : 'not reachable'}).</p></div>`;
    return;
  }
  body.innerHTML = '<div class="deep-pick"><label for="deep-select">Deep field</label> ' +
    `<select id="deep-select" class="control-select">${fields.map((f) =>
      `<option value="${fmt.escape(f.name)}">${fmt.escape(f.name)} (${f.n_variable ?? 0} variable)</option>`).join('')}</select></div>` +
    '<div id="deep-fields-out"></div>';
  $('deep-select').addEventListener('change', (e) => loadDeepField(e.target.value));
  loadDeepField(fields[0].name);
}

// ------------------------------------------------------------------ wiring

// One-time Expert-mode hint: shown until dismissed or until Expert is used,
// then never again on this browser.
const MODE_HINT_KEY = 'spx-mode-hint-dismissed';

function hideModeHint(remember) {
  const hint = document.getElementById('mode-hint');
  if (hint) hint.hidden = true;
  if (remember) lsSet(MODE_HINT_KEY, '1');
}

function setupModeHint() {
  if (lsGet(MODE_HINT_KEY) || lsGet(MODE_KEY) === 'expert') return;
  const hint = document.getElementById('mode-hint');
  if (!hint) return;
  hint.hidden = false;
  document.getElementById('mode-hint-dismiss')
    ?.addEventListener('click', () => hideModeHint(true));
  // Switching to Expert IS the hint's message: count it as read.
}

function attachV2Ui() {
  applyMode(lsGet(MODE_KEY, 'public'));
  document.querySelectorAll('#mode-switch .seg').forEach((btn) => {
    btn.addEventListener('click', () => {
      applyMode(btn.dataset.mode);
      if (btn.dataset.mode === 'expert') hideModeHint(true);
    });
  });
  setupModeHint();
  attachSheets();
  attachSheets();
  $('btn-accuracy')?.addEventListener('click', (e) => openAccuracy(e.currentTarget));
  $('btn-credits')?.addEventListener('click', (e) => openCredits(e.currentTarget));
  $('btn-deep')?.addEventListener('click', (e) => openDeep(e.currentTarget));
  $('vet-prev')?.addEventListener('click', () => stepVetCard(-1));
  $('vet-next')?.addEventListener('click', () => stepVetCard(1));
  $('btn-win-classify')?.addEventListener('click', () => {
    // runs before the generic window toggle: load once it is visible
    setTimeout(() => {
      if (!$('win-classify').classList.contains('hidden')) loadClassifyQueue();
    }, 0);
  });
  document.querySelectorAll('.chart canvas').forEach((c) => {
    if (!c.getAttribute('role')) c.setAttribute('role', 'img');
    if (!c.getAttribute('aria-label')) c.setAttribute('aria-label', 'Chart: no data loaded yet.');
  });
  if (MOCK_V2) {
    document.body.classList.add('is-mock');
    setText('field-hint', 'mock data (?mock=v2): every v2 field is synthetic');
  }
  // Repaint the accuracy charts at their new size.
  let t = 0;
  window.addEventListener('resize', () => {
    clearTimeout(t);
    t = setTimeout(() => {
      const curves = state.accCurves;
      if (!curves || !$('accuracy') || $('accuracy').classList.contains('hidden')) return;
      if ($('acc-pr')) drawPrCurve('acc-pr', curves.pr);
      if ($('acc-cal')) drawCalibration('acc-cal', curves.cal);
    }, 200);
  });
}

// ------------------------------------------------------- demo / reset / init

function toggleDemo() {
  const btn = $('btn-demo');
  if (state.demo) {
    clearInterval(state.demo);
    state.demo = null;
    btn.classList.remove('active');
    btn.textContent = 'Auto Demo';
    btn.setAttribute('aria-pressed', 'false');
    setText('footer-status', 'auto demo stopped');
    return;
  }
  btn.classList.add('active');
  btn.textContent = 'Stop Demo';
  btn.setAttribute('aria-pressed', 'true');
  const advance = () => {
    const sel = $('target-select');
    const n = sel.options.length;
    if (n > 1) sel.selectedIndex = (sel.selectedIndex + 1) % n;
    refreshSelectedTarget();
  };
  advance();
  // Reduced motion: the page changes less often (WCAG 2.2.2 -- the same
  // button stops it at any time; it never starts on its own).
  const every = prefersReducedMotion() ? 30000 : 12000;
  state.demo = setInterval(advance, every);
  setText('footer-status', `auto demo: cycling targets every ${every / 1000} s — press Stop Demo to stop`);
}

function resetAll() {
  if (state.demo) toggleDemo();
  const wasHistory = !!state.snapshotHistory.selected;
  stopSnapshotPlayback();
  state.snapshotHistory.selected = '';
  state.snapshotScaleLock = null;
  state.snapshotTrail = [];
  state.focus = null;
  state.highlight = null;
  state.objectFilter = 'all';
  state.objectQuery = '';
  const search = $('object-search');
  if (search) search.value = '';
  document.querySelectorAll('#object-filter .seg').forEach((b) =>
    b.classList.toggle('active', b.dataset.filter === 'all'));
  drawObjectTable();
  state.selected = -1;
  state.crosshair = null;
  state.recovery = null;
  state.stretch = 'linear';
  state.lut = 'auto';
  const stretchEl = $('stretch-select');
  if (stretchEl) stretchEl.value = 'linear';
  const lutEl = $('lut-select');
  if (lutEl) lutEl.value = 'auto';
  if (state.data) {
    rebuildLayers();
    fitView();
    updateZoomLabel();
    draw();
    renderVerdict(state.data.detections[0] || null);
    state.selected = 0;
    document.querySelectorAll('#detections-body tr')
      .forEach((tr, i) => tr.classList.toggle('selected', i === 0));
    drawRecoveryChart(null);
  }
  setText('recovery-out', 'injection-recovery not run yet');
  $('recovery-out').style.whiteSpace = 'normal';
  setText('map-hint', 'view reset');
  renderSnapshotControls();
  if (wasHistory && !state.live) runPipeline();
}

async function copyShareLink() {
  const target = $('target-select').value;
  const params = new URLSearchParams({ target });
  if (state.fieldCoordinates) {
    params.set('ra', String(state.fieldCoordinates.ra));
    params.set('dec', String(state.fieldCoordinates.dec));
    if (state.fieldCoordinates.name) params.set('name', state.fieldCoordinates.name);
  } else if (state.live) {
    params.set('source', 'live');
  }
  const url = `${window.location.origin}${window.location.pathname}?${params.toString()}`;
  try {
    await navigator.clipboard.writeText(url);
    setText('action-message', 'Share link copied to the clipboard.');
    setText('footer-status', 'share link copied');
  } catch {
    const manualCopy = window.prompt('Copy this share link:', url);
    if (manualCopy === null) {
      setText('action-message', 'Copy cancelled; no link was copied.');
      setText('footer-status', 'share link copy cancelled');
      return;
    }
    setText('action-message', 'Link shown in the dialog; copy it there.');
    setText('footer-status', 'share link shown for manual copying');
  }
  setText('action-time', '');
  history.replaceState(null, '', `?${params.toString()}`);
}

// ------------------------------------------------ presentation-only motion
// Sliding pill behind the active button of a group. The existing code still
// just toggles `.active`; a MutationObserver moves the pill after it does.
function attachSlider(group, itemSelector, pillClass) {
  if (!group || group.querySelector(`.${pillClass}`)) return;
  const pill = document.createElement('span');
  pill.className = pillClass;
  pill.setAttribute('aria-hidden', 'true');
  group.prepend(pill);
  group.classList.add('has-pill');
  const sync = (instant) => {
    const active = group.querySelector(`${itemSelector}.active`);
    if (!active || !active.offsetWidth) { pill.style.opacity = '0'; return; }
    if (instant) pill.classList.remove('pill-ready');
    pill.style.opacity = '1';
    pill.style.width = `${active.offsetWidth}px`;
    pill.style.transform = `translateX(${active.offsetLeft}px)`;
    if (instant) requestAnimationFrame(() => pill.classList.add('pill-ready'));
  };
  group.syncPill = sync;
  const mo = new MutationObserver(() => sync(false));
  group.querySelectorAll(itemSelector).forEach((b) =>
    mo.observe(b, { attributes: true, attributeFilter: ['class'], childList: true, characterData: true, subtree: true }));
  sync(true);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => sync(true));
}

// P10a: one-line summaries on the closed Target Control cards. They only read
// what renderStats() and the recovery code already wrote into the page.
function syncTcSummaries() {
  const t = (id) => (($(id) && $(id).textContent) || '').trim();
  const stats = $('tc-stats-sum');
  if (stats) {
    const exp = t('stat-exp');
    const snr = t('stat-snr');
    stats.textContent = exp && exp !== '--'
      ? `${exp}\u00b7${snr}`
      : '';
  }
  const rec = $('tc-recovery-sum');
  if (rec) {
    const rawRec = t('recovery-out');
    rec.textContent = !rawRec || /not run yet/i.test(rawRec)
      ? ''
      : rawRec.split('\n')[0].slice(0, 22);
  }
}

function attachTcSummaries() {
  const mo = new MutationObserver(syncTcSummaries);
  ['stat-exp', 'stat-epochs', 'stat-snr', 'recovery-out'].forEach((id) => {
    const el = $(id);
    if (el) mo.observe(el, { childList: true, characterData: true, subtree: true });
  });
  syncTcSummaries();
}

// P10a: the map box is now sized by its column (square, capped at 80vh), so
// re-fit the field whenever that box changes size, not only on window resize.
function attachMapFit() {
  const wrap = document.querySelector('.map-wrap');
  if (!wrap || !('ResizeObserver' in window)) return;
  let last = '';
  let raf = 0;
  new ResizeObserver(() => {
    const size = `${wrap.clientWidth}x${wrap.clientHeight}`;
    if (size === last) return;
    last = size;
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => {
      if (state.data && state.viewMode !== 'sky') { fitView(); updateZoomLabel(); }
      draw();
    });
  }).observe(wrap);
}

function attachMotion() {
  attachTcSummaries();
  attachMapFit();
  ['view-switch', 'layer-switch', 'object-filter'].forEach((id) =>
    attachSlider($(id), '.seg', 'seg-pill'));
  attachSlider($('guide-tabs'), '.guide-tab', 'tab-pill');

  let resizeTimer = 0;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => {
      ['view-switch', 'layer-switch', 'object-filter', 'guide-tabs'].forEach((id) => {
        const g = $(id);
        if (g && g.syncPill) g.syncPill(true);
      });
      // charts are drawn at their on-screen size, so repaint them
      if (state.data) {
        try {
          renderCharts(state.data);
          drawSed(state.data.sed);
          drawLightCurve(state.data.neowise || {}, state.data.epochs);
        } catch (err) { console.error('chart redraw failed', err); }
      }
    }, 150);
  });
}

function closeAllTooltips(except = null) {
  document.querySelectorAll('.tip-wrap.open').forEach((wrap) => {
    if (wrap === except) return;
    wrap.classList.remove('open');
    const btn = wrap.querySelector('[data-tip-toggle]');
    if (btn) btn.setAttribute('aria-expanded', 'false');
  });
}

let winZCounter = 410;

function focusToolWindow(win) {
  document.querySelectorAll('.win-dialog').forEach((d) => d.classList.remove('win-active'));
  if (!win) return;
  winZCounter += 1;
  win.style.zIndex = String(winZCounter);
  win.classList.add('win-active');
}

function closeToolWindow(win) {
  if (!win || win.classList.contains('hidden')) return;
  win.classList.add('hidden');
  win.classList.remove('win-active');
  const btn = document.querySelector(`[data-win="${win.id}"]`);
  if (btn) btn.setAttribute('aria-expanded', 'false');
}

function positionToolWindow(win, trigger) {
  const pad = 12;
  const baseWidth = win.id === 'win-history' ? 430 : 380;
  const width = Math.min(baseWidth, window.innerWidth - pad * 2);
  win.style.width = `${width}px`;
  if (win.dataset.positioned === '1') {
    const curLeft = parseFloat(win.style.left) || pad;
    const curTop = parseFloat(win.style.top) || 88;
    win.style.left = `${Math.max(pad, Math.min(curLeft, window.innerWidth - width - pad))}px`;
    win.style.top = `${Math.max(46, Math.min(curTop, window.innerHeight - 80))}px`;
    return;
  }
  const openCount = [...document.querySelectorAll('.win-dialog:not(.hidden)')]
    .filter((d) => d !== win).length;
  const cascade = openCount * 22;
  const rect = trigger ? trigger.getBoundingClientRect() : null;
  const desiredLeft = rect ? rect.right - width + cascade : window.innerWidth - width - 24 - cascade;
  const desiredTop = rect ? rect.bottom + 8 + cascade : 88 + cascade;
  win.style.left = `${Math.max(pad, Math.min(desiredLeft, window.innerWidth - width - pad))}px`;
  win.style.top = `${Math.max(46, Math.min(desiredTop, window.innerHeight - 180))}px`;
}

function toggleToolWindow(winId, trigger) {
  const win = $(winId);
  if (!win) return;
  if (!win.classList.contains('hidden')) {
    closeToolWindow(win);
    return;
  }
  win.classList.remove('hidden');
  if (trigger) trigger.setAttribute('aria-expanded', 'true');
  positionToolWindow(win, trigger);
  focusToolWindow(win);
}

function attachToolWindowsAndTips() {
  document.querySelectorAll('[data-win]').forEach((btn) => {
    btn.addEventListener('click', () => toggleToolWindow(btn.dataset.win, btn));
  });

  document.querySelectorAll('[data-win-close]').forEach((btn) => {
    btn.addEventListener('click', () => closeToolWindow($(btn.dataset.winClose)));
  });

  document.querySelectorAll('.win-dialog').forEach((win) => {
    win.addEventListener('pointerdown', () => focusToolWindow(win));
    const handle = win.querySelector('[data-drag-handle]');
    if (!handle) return;
    handle.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 || e.target.closest('button')) return;
      e.preventDefault();
      focusToolWindow(win);
      const rect = win.getBoundingClientRect();
      const startX = e.clientX;
      const startY = e.clientY;
      const originLeft = rect.left;
      const originTop = rect.top;
      win.dataset.positioned = '1';
      const onMove = (ev) => {
        const maxLeft = Math.max(8, window.innerWidth - Math.min(rect.width, window.innerWidth - 16) - 8);
        const maxTop = Math.max(44, window.innerHeight - 44);
        win.style.left = `${Math.max(8, Math.min(originLeft + (ev.clientX - startX), maxLeft))}px`;
        win.style.top = `${Math.max(44, Math.min(originTop + (ev.clientY - startY), maxTop))}px`;
      };
      const onUp = () => {
        window.removeEventListener('pointermove', onMove);
        window.removeEventListener('pointerup', onUp);
        window.removeEventListener('pointercancel', onUp);
      };
      window.addEventListener('pointermove', onMove);
      window.addEventListener('pointerup', onUp);
      window.addEventListener('pointercancel', onUp);
    });
  });

  document.querySelectorAll('[data-tip-toggle]').forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const wrap = btn.closest('.tip-wrap');
      if (!wrap) return;
      const opening = !wrap.classList.contains('open');
      closeAllTooltips(opening ? wrap : null);
      wrap.classList.toggle('open', opening);
      btn.setAttribute('aria-expanded', String(opening));
      if (opening) {
        const pop = wrap.querySelector('.tip-popover');
        if (pop) {
          pop.style.left = '0';
          pop.style.right = 'auto';
          const r = pop.getBoundingClientRect();
          if (r.right > window.innerWidth - 12) {
            pop.style.left = 'auto';
            pop.style.right = '0';
          }
        }
      }
    });
  });

  document.addEventListener('click', (e) => {
    if (!e.target.closest('.tip-wrap')) closeAllTooltips();
  });
}

function attachUiEvents() {
  $('btn-run').addEventListener('click', refreshSelectedTarget);
  $('btn-recovery').addEventListener('click', runRecovery);
  $('btn-demo').addEventListener('click', toggleDemo);
  $('btn-reset').addEventListener('click', resetAll);
  $('btn-export').addEventListener('click', copyShareLink);
  $('target-select').addEventListener('change', () => {
    if (state.demo) toggleDemo();
    refreshSelectedTarget();
  });

  document.querySelectorAll('#layer-switch .seg').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#layer-switch .seg').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.layer = btn.dataset.layer;
      const [lo, hi] = state.scaling[state.layer] || [0, 1];
      setText('map-hint',
        `${state.data ? state.data.common : ''} \u00b7 ${btn.textContent.replace(/\s+/g, ' ')} \u00b7 ` +
        `scale ${lo.toPrecision(3)} \u2026 ${hi.toPrecision(3)}`);
      draw();
    });
  });

  const stretchSel = $('stretch-select');
  if (stretchSel) {
    stretchSel.addEventListener('change', (e) => {
      state.stretch = e.target.value;
      if (state.data) { rebuildLayers(); draw(); }
    });
  }
  const lutSel = $('lut-select');
  if (lutSel) {
    lutSel.addEventListener('change', (e) => {
      state.lut = e.target.value;
      if (state.data) { rebuildLayers(); draw(); }
    });
  }

  document.querySelectorAll('#view-switch .seg').forEach((btn) => {
    btn.addEventListener('click', () => switchView(btn.dataset.view));
  });
  const mosaicBtn = $('btn-mosaic');
  if (mosaicBtn) {
    mosaicBtn.addEventListener('click', () => loadMosaic(true).then(draw));
  }
  const cloudRefreshForm = $('cloud-refresh-form');
  if (cloudRefreshForm) {
    cloudRefreshForm.addEventListener('submit', requestCloudRefresh);
  }
  const cloudFieldGrid = $('cloud-field-grid');
  if (cloudFieldGrid) {
    cloudFieldGrid.addEventListener('click', (event) => {
      const cell = event.target.closest('.field-cell');
      const sel = $('target-select');
      if (!cell || !sel) return;
      if (![...sel.options].some((o) => o.value === cell.dataset.target)) return;
      sel.value = cell.dataset.target;
      switchView('field');
      runPipeline();
      renderCloudFieldBoard(latestCloudRefreshStatus,
        latestCloudRefreshStatus.status === 'running');
    });
  }

  document.querySelectorAll('#object-filter .seg').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('#object-filter .seg').forEach((b) => b.classList.remove('active'));
      btn.classList.add('active');
      state.objectFilter = btn.dataset.filter;
      drawObjectTable();
    });
  });
  $('object-search').addEventListener('input', (e) => {
    state.objectQuery = e.target.value;
    drawObjectTable();
  });

  // ------------------------------------------------ snapshot history controls
  const snapshotSelect = $('snapshot-select');
  if (snapshotSelect) {
    snapshotSelect.addEventListener('change', async (event) => {
      // Read the chosen manifest before stopping playback: stopSnapshotPlayback
      // re-renders the control (and therefore rewrites select.value) when a
      // replay is running.
      const manifest = event.target.value;
      stopSnapshotPlayback();
      await waitForPipeline();
      if (!manifest) {
        await runPipeline();
        return;
      }
      const snapshot = state.snapshotHistory.snapshots
        .find((snap) => snap.manifest === manifest);
      if (!snapshot) {
        renderSnapshotControls();
        return;
      }
      try {
        await loadSnapshotFrame(snapshot, { preserveView: !!state.data });
      } catch (error) {
        setText('footer-status', `snapshot unavailable: ${error.message}`);
        renderSnapshotControls();
      }
    });
  }
  const snapshotPlay = $('btn-snapshot-play');
  if (snapshotPlay) snapshotPlay.addEventListener('click', startSnapshotPlayback);

  // ------------------------------------------------------------- the guide
  const guide = $('guide');
  let guideOpener = null;
  const openGuide = (tab) => {
    if (!guide) return;
    guideOpener = document.activeElement;
    guide.classList.remove('hidden');
    if (tab) showGuideTab(tab);
    const tabs = $('guide-tabs');
    if (tabs && tabs.syncPill) tabs.syncPill(true);
    const first = guide.querySelector('.guide-tab');
    if (first) first.focus();
  };
  const closeGuide = () => {
    if (!guide || guide.classList.contains('hidden')) return;
    guide.classList.add('hidden');
    if (guideOpener && guideOpener.focus) guideOpener.focus();
    guideOpener = null;
  };

  // ------------------------------------------- cloud snapshot dialog (4.3)
  const cloudDialog = $('cloud-dialog');
  const cloudOpener = $('btn-cloud-status');
  if (cloudDialog && cloudOpener && cloudDialog.showModal) {
    cloudOpener.addEventListener('click', () => {
      if (!cloudDialog.open) cloudDialog.showModal();
    });
    const cloudClose = $('cloud-dialog-close');
    if (cloudClose) cloudClose.addEventListener('click', () => cloudDialog.close());
    // a click on the backdrop lands on the <dialog> itself, outside its box
    cloudDialog.addEventListener('click', (e) => {
      if (e.target !== cloudDialog) return;
      const r = cloudDialog.getBoundingClientRect();
      const inside = e.clientX >= r.left && e.clientX <= r.right
        && e.clientY >= r.top && e.clientY <= r.bottom;
      if (!inside) cloudDialog.close();
    });
    cloudDialog.addEventListener('close', () => cloudOpener.focus());
  }
  const btnGuide = $('btn-guide');
  if (btnGuide) btnGuide.addEventListener('click', () => openGuide('how'));
  const gc1 = $('guide-close');
  if (gc1) gc1.addEventListener('click', closeGuide);
  const gc2 = $('guide-close-2');
  if (gc2) gc2.addEventListener('click', closeGuide);
  if (guide) {
    guide.addEventListener('click', (e) => { if (e.target === guide) closeGuide(); });
    guide.addEventListener('keydown', (e) => trapFocus(guide, e));
    const tabs = [...document.querySelectorAll('.guide-tab')];
    tabs.forEach((tab, i) => {
      tab.addEventListener('click', () => showGuideTab(tab.dataset.tab));
      // WAI-ARIA tabs: arrow keys move between tabs, Home / End jump.
      tab.addEventListener('keydown', (e) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        let next = null;
        if (step) next = tabs[(i + step + tabs.length) % tabs.length];
        if (e.key === 'Home') next = tabs[0];
        if (e.key === 'End') next = tabs[tabs.length - 1];
        if (!next) return;
        e.preventDefault();
        showGuideTab(next.dataset.tab);
        next.focus();
      });
    });
  }
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (document.querySelector('.tip-wrap.open')) {
      closeAllTooltips();
      return;
    }
    const openWins = [...document.querySelectorAll('.win-dialog:not(.hidden)')];
    if (openWins.length) {
      openWins.sort((a, b) => (parseInt(a.style.zIndex || '400', 10) - parseInt(b.style.zIndex || '400', 10)));
      closeToolWindow(openWins[openWins.length - 1]);
      return;
    }
    closeGuide();
  });

  attachMotion();
  attachToolWindowsAndTips();

  const liveToggle = $('tog-live');
  if (liveToggle) {
    liveToggle.addEventListener('change', (e) => {
      if (!backendAvailable()) {
        e.target.checked = false;
        return;
      }
      state.live = e.target.checked;
      state.mosaic = null;
      if (state.viewMode === 'sky') loadMosaic(false).then(draw);
      setText('footer-status', state.live
        ? 'IRSA fresh mode: archive listing and cutouts fetched for each run'
        : 'snapshot mode: loading the configured field data source');
      refreshSelectedTarget();
    });
  }

  const fieldBtn = $('btn-field');
  if (fieldBtn) {
    fieldBtn.addEventListener('click', async () => {
      const ra = parseFloat($('field-ra').value);
      const dec = parseFloat($('field-dec').value);
      const name = $('field-name').value.trim();
      await openFieldAt(ra, dec, name);
    });
  }

  $('tog-grid').addEventListener('change', (e) => { state.overlays.grid = e.target.checked; draw(); });
  $('tog-cat').addEventListener('change', (e) => {
    state.catalogToggleTouched = true;
    state.overlays.catalog = e.target.checked;
    draw();
  });
  $('tog-det').addEventListener('change', (e) => { state.overlays.detections = e.target.checked; draw(); });

  $('zoom-in').addEventListener('click', () => {
    const { w, h } = canvasSize();
    zoomAt(w / 2, h / 2, 1.25);
  });
  $('zoom-out').addEventListener('click', () => {
    const { w, h } = canvasSize();
    zoomAt(w / 2, h / 2, 1 / 1.25);
  });
  $('zoom-fit').addEventListener('click', () => { fitView(); updateZoomLabel(); draw(); });

  window.addEventListener('resize', () => {
    if (!state.data) return;
    draw();
  });

  document.addEventListener('keydown', (e) => {
    handleM3Keydown(e);
  });
}

// ------------------------------------------- detection strip + empty state

// Needs-a-look categories come first in the strip, then by significance.
const STRIP_RANK = {
  CANDIDATE: 0, POSSIBLE_UNKNOWN_ASTEROID: 1, KNOWN_STATIC_CHANGED: 2,
  KNOWN_VARIABLE: 3, KNOWN_MOVER: 4, KNOWN_ASTEROID: 5,
  BRIGHT_STAR_ARTEFACT: 6, MASK_ARTEFACT: 7,
};
const STRIP_LABEL = {
  CANDIDATE: 'Unmatched', POSSIBLE_UNKNOWN_ASTEROID: 'New asteroid?',
  KNOWN_STATIC_CHANGED: 'Changed star', KNOWN_VARIABLE: 'Variable star',
  KNOWN_MOVER: 'Moving star', KNOWN_ASTEROID: 'Known asteroid',
  BRIGHT_STAR_ARTEFACT: 'Glare', MASK_ARTEFACT: 'Artefact',
};
const NEEDS_LOOK = new Set(['CANDIDATE', 'POSSIBLE_UNKNOWN_ASTEROID', 'KNOWN_STATIC_CHANGED']);

function paintDetStamp(canvas, det) {
  const src = state.offscreen && (state.offscreen.zogy_snr || state.offscreen.image);
  const pos = det && det.position;
  const ctx = canvas.getContext('2d');
  if (!src || !Array.isArray(pos) || !ctx) return;
  const npix = src.width;
  const half = 11;
  // position is [y, x] in pixels; image row 0 is drawn at the bottom
  const sx = Math.round(pos[1]) - half;
  const sy = (npix - 1 - Math.round(pos[0])) - half;
  ctx.imageSmoothingEnabled = false;
  ctx.fillStyle = '#000';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(src, sx, sy, half * 2 + 1, half * 2 + 1, 0, 0, canvas.width, canvas.height);
}

function renderDetStrip(data) {
  const wrap = $('det-strip');
  const list = $('det-strip-list');
  if (!wrap || !list) return;
  const dets = (data && data.detections) || [];
  if (!dets.length) { wrap.hidden = true; list.innerHTML = ''; return; }
  const order = dets.map((d, i) => ({ d, i })).sort((a, b) => {
    const ra = STRIP_RANK[categoryOf(a.d)] ?? 8, rb = STRIP_RANK[categoryOf(b.d)] ?? 8;
    return ra - rb || (b.d.snr || 0) - (a.d.snr || 0);
  });
  const nLook = order.filter(({ d }) => NEEDS_LOOK.has(categoryOf(d))).length;
  setText('det-strip-caption', `${dets.length} detection${dets.length === 1 ? '' : 's'}` +
    (nLook ? ` \u00b7 ${nLook} need${nLook === 1 ? 's' : ''} a look, shown first` : ''));
  list.innerHTML = order.map(({ d, i }) => {
    const cat = categoryOf(d) || 'OTHER';
    const label = STRIP_LABEL[cat] || (d.verdict === 'CANDIDATE' ? 'Unmatched' : 'Known');
    const name = d.asteroid && d.asteroid.status === 'match' && d.asteroid.match
      ? d.asteroid.match.designation : label;
    return `<li><button type="button" class="det-chip" data-strip-idx="${i}" data-cat="${fmt.escape(cat)}"` +
      ` aria-label="${fmt.escape(label)}, ${fmt.num(d.snr, 1)} sigma">` +
      '<canvas class="det-chip-stamp" width="66" height="66" aria-hidden="true"></canvas>' +
      `<span class="det-chip-label">${fmt.escape(name)}</span>` +
      `<span class="det-chip-snr mono">${fmt.num(d.snr, 1)}\u03c3</span></button></li>`;
  }).join('');
  list.querySelectorAll('[data-strip-idx]').forEach((btn) => {
    const idx = parseInt(btn.dataset.stripIdx, 10);
    paintDetStamp(btn.querySelector('canvas'), dets[idx]);
    btn.addEventListener('click', () => {
      selectDetection(idx);
      panToDetection(idx, 2.2);
    });
  });
  wrap.hidden = false;
  syncDetStripSelection();
}

function syncDetStripSelection() {
  document.querySelectorAll('#det-strip-list [data-strip-idx]').forEach((btn) => {
    const on = parseInt(btn.dataset.stripIdx, 10) === state.selected;
    btn.classList.toggle('selected', on);
    btn.setAttribute('aria-pressed', String(on));
  });
}

function updateMapEmpty() {
  const box = $('map-empty');
  if (!box) return;
  const empty = !state.data;
  box.hidden = !empty;
  if (!empty) return;
  const sel = $('target-select');
  const opts = sel ? [...sel.options].filter((o) => o.value) : [];
  const holder = $('map-empty-fields');
  if (!holder) return;
  holder.innerHTML = opts.slice(0, 6).map((o) =>
    `<button type="button" class="map-empty-field" data-empty-target="${fmt.escape(o.value)}">${fmt.escape(o.textContent.trim())}</button>`
  ).join('');
  holder.querySelectorAll('[data-empty-target]').forEach((btn) => {
    btn.addEventListener('click', () => {
      sel.value = btn.dataset.emptyTarget;
      $('btn-run')?.click();
    });
  });
}

function initUiChrome() {
  const coordsBtn = $('btn-coords');
  const coords = $('tb-coords');
  if (coordsBtn && coords) {
    coordsBtn.addEventListener('click', () => {
      const open = !coords.classList.contains('open');
      coords.classList.toggle('open', open);
      coordsBtn.setAttribute('aria-expanded', String(open));
      if (open) $('field-ra')?.focus();
    });
  }
  const toolsBtn = $('btn-display-tools');
  const mapCol = toolsBtn ? toolsBtn.closest('.map-col') : null;
  if (toolsBtn && mapCol) {
    toolsBtn.addEventListener('click', () => {
      const open = !mapCol.classList.contains('tools-open');
      mapCol.classList.toggle('tools-open', open);
      toolsBtn.setAttribute('aria-expanded', String(open));
    });
  }
  const moreBtn = $('btn-rail-more');
  const rail = moreBtn ? moreBtn.closest('.m3-rail') : null;
  if (moreBtn && rail) {
    const setMore = (open) => {
      rail.classList.toggle('more-open', open);
      moreBtn.setAttribute('aria-expanded', String(open));
    };
    moreBtn.addEventListener('click', () => setMore(!rail.classList.contains('more-open')));
    rail.querySelectorAll('.rail-more-sheet .rail-item').forEach((b) =>
      b.addEventListener('click', () => setMore(false)));
  }
  $('btn-guide-m')?.addEventListener('click', () => $('btn-guide')?.click());
  const menu = $('more-menu');
  if (menu) {
    menu.querySelectorAll('.more-menu-item').forEach((b) =>
      b.addEventListener('click', () => { menu.open = false; }));
    document.addEventListener('click', (e) => {
      if (menu.open && !menu.contains(e.target)) menu.open = false;
    });
  }
  $('det-strip-all')?.addEventListener('click', () => {
    $('wbtab-detections')?.click();
    $('wbpanel-detections')?.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start' });
  });
}

async function init() {
  initUiChrome();
  initM3Workbench();
  attachV2Ui();
  attachUiEvents();
  attachMapEvents();
  attachHistoryEvents();
  historyRefresh();
  ['field-ra', 'field-dec', 'field-name', 'tog-live'].forEach((id) => {
    $(id)?.addEventListener('focus', warmLivePipeline);
    $(id)?.addEventListener('pointerenter', warmLivePipeline);
  });
  await startOfflineCopy();          // reads the saved copy's index (a few ms)
  syncBackendUi();
  // The refresh panel does not need the target list: load both at once.
  const refreshStatusLoaded = updateCloudRefreshStatus();
  await loadTargets();
  syncBackendUi();
  // Relabel the per-field grid with display names now that targets exist.
  renderCloudFieldBoard(latestCloudRefreshStatus,
    latestCloudRefreshStatus.status === 'running');
  const params = new URLSearchParams(window.location.search);
  const wanted = params.get('target');
  if (wanted) {
    const sel = $('target-select');
    if ([...sel.options].some((o) => o.value === wanted)) sel.value = wanted;
  }
  state.live = params.get('source') === 'live' && backendAvailable()
    && offline.mode !== 'offline';
  const liveToggle = $('tog-live');
  if (liveToggle) liveToggle.checked = state.live;
  // Check for a newer snapshot while the saved copy is already on screen.
  syncOfflineCopy();
  setStatus('STANDBY \u00b7 LOADING FIELD', 'busy');
  if (params.has('ra') && params.has('dec')) {
    await openFieldAt(Number(params.get('ra')), Number(params.get('dec')),
                      params.get('name') || '');
    await refreshStatusLoaded;
    return;
  }
  await runPipeline();
  updateMapEmpty();
  await refreshStatusLoaded;
}

// ============================================================================
// SPHERExLens Material Design 3 Workbench & 5 Feature Suites
// (Theme Toggle, Tabbed Deck, Detection Filter/Sort/Keyboard Triage,
//  Blink/Wipe/Z-Scale/PSF Ruler, Public Briefing & Glossary & Visual Ref,
//  Candidate Watchlist w/ Notes & CSV/JSON Export, Command Palette)
// ============================================================================

const THEME_KEY = 'spx-theme';
const WATCHLIST_KEY = 'spx-watchlist-v1';
const WATCH_TAGS = ['Follow-up', 'Mover', 'Transient', 'Check Artefact'];

const LAYER_LABELS = {
  image: 'Co-add',
  zogy_image: 'Diff D',
  zogy_snr: 'Sig S',
};

const GLOSSARY = {
  zogy: {
    title: 'ZOGY Optimal Subtraction',
    body: 'An algorithm (Zackay, Ofek & Gal-Yam) that subtracts two sky images taken at different times while mathematically matching their blur (PSF) and noise.',
    why: 'Why it matters: ordinary subtraction leaves rings around steady stars; ZOGY cancels steady stars cleanly so real changes stand out.',
  },
  sig: {
    title: 'Significance S (SNR, \u03c3)',
    body: 'The brightness of a change divided by the local background noise. A 6\u03c3 peak is six times stronger than random sky noise.',
    why: 'Why it matters: higher \u03c3 means much lower chance of a random noise fluke.',
  },
  baseline: {
    title: 'Temporal Baseline (Days)',
    body: 'The time elapsed between the earliest and latest SPHEREx observation visits of this patch of sky.',
    why: 'Why it matters: longer baselines let nearby stars move noticeably across pixels and catch slow variable stars.',
  },
  dipole: {
    title: 'Dipole (Dark + Bright Pair)',
    body: 'A negative (dark) spot right next to a positive (bright) spot in a difference image.',
    why: 'Why it matters: a fast nearby star or asteroid creates a real dipole by moving from one spot to another; a tiny telescope misalignment can also create a balanced artefact dipole.',
  },
  sed: {
    title: 'Spectral Energy Distribution (SED)',
    body: 'Brightness plotted across wavelength from visible light through SPHEREx\u2019s 102 infrared channels (0.75\u20135.0 \u00b5m).',
    why: 'Why it matters: the shape of the curve reveals temperature, cool brown dwarfs, dust, and molecular absorption.',
  },
  allwise: {
    title: 'AllWISE & NEOWISE',
    body: 'NASA\u2019s infrared sky surveys spanning 2010\u20132024 in W1 (3.4 \u00b5m) and W2 (4.6 \u00b5m) wavelengths.',
    why: 'Why it matters: provides a 14-year historical baseline to check whether a SPHEREx source was already moving or varying.',
  },
  pm: {
    title: 'Proper Motion (\u03bc, \u2033/yr)',
    body: 'A star\u2019s apparent angular speed across the sky in arcseconds per year, measured by ESA\u2019s Gaia DR3 mission.',
    why: 'Why it matters: lets SPHERExLens predict which nearby stars should produce motion dipoles between epochs.',
  },
};

const m3State = {
  zscale: { open: false, custom: false, loPct: 0.5, hiPct: 99.5 },
  compare: { mode: 'none', layerB: 'image', blinkMs: 800, blinkPhase: 0, timer: null, wipePos: 0.5 },
  ruler: { active: false, p1: null, p2: null },
  detFilter: { query: '', cls: 'all', minSnr: 0, minMl: 0, sort: 'snr-desc' },
  filteredIndices: [],
  activeTab: 'detections',
  sessionVotes: 0,
  cmdOpen: false,
  cmdItems: [],
  cmdIndex: 0,
};

// ------------------------------------------------------------------ Theme M3
function applyTheme(theme) {
  const next = theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  lsSet(THEME_KEY, next);
  THEME = null; // flush cached canvas chart palette
  if (state.data) {
    renderCharts(state.data);
    renderHistory(state.data);
    if (m3State.zscale.open) drawZScaleHistogram();
    if (m3State.ruler.p1 && m3State.ruler.p2) renderPsfProfile();
    draw();
  }
}

function toggleTheme() {
  const current = document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
  applyTheme(current === 'dark' ? 'light' : 'dark');
}

// ------------------------------------------------------------ Tabbed Workbench
function switchWorkbenchTab(name) {
  m3State.activeTab = name;
  v6OnWorkbenchTab(name);
  document.querySelectorAll('.wb-tab').forEach((btn) => {
    const on = btn.dataset.wbtab === name;
    btn.classList.toggle('active', on);
    btn.setAttribute('aria-selected', String(on));
  });
  document.querySelectorAll('.wb-panel').forEach((panel) => {
    const on = panel.id === `wbpanel-${name}`;
    panel.classList.toggle('active', on);
    panel.hidden = !on;
  });
  if (state.data) {
    requestAnimationFrame(() => {
      if (name === 'diagnostics') renderCharts(state.data);
      if (name === 'history') {
        renderHistory(state.data);
        const sec = $('sec-history');
        const emptyNote = $('history-empty-tab');
        if (emptyNote && sec) emptyNote.classList.toggle('hidden', !sec.classList.contains('hidden'));
      }
    });
  }
}

// ----------------------------------------------------- Detection Filter & Sort
function detectionClassBucket(d, fieldName, origIdx) {
  if (d.ml && d.ml.shown_as === 'low_confidence') return 'lowconf';      // filter mode only
  const cat = categoryOf(d) || '';
  if (cat === 'CANDIDATE' || cat === 'KNOWN_STATIC_CHANGED') return 'candidate';
  if (cat === 'KNOWN_MOVER' || cat === 'KNOWN_ASTEROID' || cat === 'POSSIBLE_UNKNOWN_ASTEROID') return 'mover';
  if (cat === 'KNOWN_VARIABLE') return 'variable';
  if (cat === 'BRIGHT_STAR_ARTEFACT' || cat === 'MASK_ARTEFACT') return 'artefact';
  if (d.verdict === 'CANDIDATE') return 'candidate';
  return 'known';
}

function filterAndSortDetections(all) {
  const f = m3State.detFilter;
  const q = (f.query || '').trim().toLowerCase();
  const fieldName = (state.data && state.data.target) || '';

  const rows = [];
  all.forEach((d, origIdx) => {
    if (f.minSnr > 0 && !(Number(d.snr) >= f.minSnr)) return;
    if (f.minMl > 0) {
      const mlPct = d.ml && Number.isFinite(d.ml.real_bogus) ? d.ml.real_bogus * 100 : -1;
      if (mlPct < f.minMl) return;
    }
    if (f.cls === 'watchlisted') {
      if (!isWatchlisted(fieldName, d, origIdx)) return;
    } else if (f.cls !== 'all') {
      const bucket = detectionClassBucket(d, fieldName, origIdx);
      if (f.cls === 'candidate') {
        const cat = categoryOf(d);
        if (bucket !== 'candidate' && cat !== 'POSSIBLE_UNKNOWN_ASTEROID') return;
      } else if (bucket !== f.cls) {
        return;
      }
    }
    if (q) {
      const cat = categoryOf(d) || d.verdict || '';
      const ast = d.asteroid && d.asteroid.match ? d.asteroid.match.designation : '';
      const matchKeys = Object.keys(d.matches || {}).join(' ');
      const matchNames = Object.values(d.matches || {})
        .map((m) => (m && m.source && (m.source.name || m.source.designation)) || '').join(' ');
      const hay = `${d.detection_id || ''} ${cat} ${d.kind || ''} ${ast} ${matchKeys} ${matchNames} ${fmt.num(d.ra, 4)} ${fmt.num(d.dec, 4)}`.toLowerCase();
      if (!hay.includes(q)) return;
    }
    rows.push({ d, origIdx });
  });

  const numVal = (v, fallback = -Infinity) => (Number.isFinite(v) ? v : fallback);
  rows.sort((a, b) => {
    switch (f.sort) {
      case 'snr-asc': return numVal(a.d.snr, Infinity) - numVal(b.d.snr, Infinity);
      case 'ml-desc': return numVal(b.d.ml && b.d.ml.real_bogus) - numVal(a.d.ml && a.d.ml.real_bogus);
      case 'ml-asc': return numVal(a.d.ml && a.d.ml.real_bogus, Infinity) - numVal(b.d.ml && b.d.ml.real_bogus, Infinity);
      case 'evid-desc': return numVal(b.d.evidence && b.d.evidence.score) - numVal(a.d.evidence && a.d.evidence.score);
      case 'evid-asc': return numVal(a.d.evidence && a.d.evidence.score, Infinity) - numVal(b.d.evidence && b.d.evidence.score, Infinity);
      case 'mu-desc': return numVal(b.d.proper_motion_arcsec_yr) - numVal(a.d.proper_motion_arcsec_yr);
      case 'mu-asc': return numVal(a.d.proper_motion_arcsec_yr, Infinity) - numVal(b.d.proper_motion_arcsec_yr, Infinity);
      case 'ra-asc': return numVal(a.d.ra, Infinity) - numVal(b.d.ra, Infinity);
      case 'ra-desc': return numVal(b.d.ra) - numVal(a.d.ra);
      case 'snr-desc':
      default: return numVal(b.d.snr) - numVal(a.d.snr);
    }
  });
  return rows;
}

function syncSortHeaders() {
  const [col, dir] = m3State.detFilter.sort.split('-');
  document.querySelectorAll('.detections-table th.sortable').forEach((th) => {
    th.classList.toggle('sort-asc', th.dataset.sort === col && dir === 'asc');
    th.classList.toggle('sort-desc', th.dataset.sort === col && dir === 'desc');
  });
  const sel = $('det-sort');
  if (sel && [...sel.options].some((o) => o.value === m3State.detFilter.sort)) {
    sel.value = m3State.detFilter.sort;
  }
}

function updateDetPositionLabel() {
  const lbl = $('det-pos-label');
  if (!lbl) return;
  const list = m3State.filteredIndices;
  if (!list.length) {
    lbl.textContent = '0 / 0';
    return;
  }
  const pos = list.indexOf(state.selected);
  lbl.textContent = pos >= 0 ? `${pos + 1} / ${list.length}` : `– / ${list.length}`;
}

function panToDetection(index, minZoom = 2.0) {
  const det = state.data && state.data.detections && state.data.detections[index];
  if (!det || !Array.isArray(det.position)) return;
  const { w, h } = canvasSize();
  const npix = currentNpix();
  const px = det.position[1];
  const py = det.position[0];
  if (state.view.scale < minZoom) state.view.scale = minZoom;
  state.view.tx = w / 2 - px * state.view.scale;
  state.view.ty = h / 2 - (npix - py) * state.view.scale;
  updateZoomLabel();
  draw();
}

function stepFilteredDetection(delta) {
  const list = m3State.filteredIndices;
  if (!list.length) return;
  const curPos = list.indexOf(state.selected);
  const nextPos = curPos < 0
    ? 0
    : (curPos + delta + list.length) % list.length;
  const nextIdx = list[nextPos];
  selectDetection(nextIdx);
  const row = document.querySelector(`#detections-body tr[data-index="${nextIdx}"]`);
  if (row) row.scrollIntoView({ block: 'nearest' });
}

// --------------------------------------------------- Pro Sky Tools: Blink/Wipe
function defaultCompareLayerB() {
  if (state.layer === 'image') return 'zogy_snr';
  return 'image';
}

function stopCompare() {
  if (m3State.compare.timer) {
    clearInterval(m3State.compare.timer);
    m3State.compare.timer = null;
  }
  m3State.compare.mode = 'none';
  m3State.compare.blinkPhase = 0;
  $('btn-blink')?.setAttribute('aria-pressed', 'false');
  $('btn-wipe')?.setAttribute('aria-pressed', 'false');
  $('compare-bar')?.classList.add('hidden');
  $('map-compare-badge')?.classList.add('hidden');
  $('canvas-map')?.parentElement?.classList.remove('wipe-hover');
  draw();
}

function updateCompareBadge() {
  const badge = $('map-compare-badge');
  if (!badge) return;
  if (m3State.compare.mode === 'blink') {
    const shown = m3State.compare.blinkPhase === 1 ? m3State.compare.layerB : state.layer;
    badge.textContent = `BLINK \u00b7 ${LAYER_LABELS[shown] || shown}`;
    badge.classList.remove('hidden');
  } else if (m3State.compare.mode === 'wipe') {
    const a = LAYER_LABELS[state.layer] || state.layer;
    const b = LAYER_LABELS[m3State.compare.layerB] || m3State.compare.layerB;
    badge.textContent = `WIPE \u00b7 ${a} \u2502 ${b}`;
    badge.classList.remove('hidden');
  } else {
    badge.classList.add('hidden');
  }
}

function setCompareMode(mode) {
  if (m3State.compare.mode === mode) {
    stopCompare();
    return;
  }
  if (m3State.compare.timer) {
    clearInterval(m3State.compare.timer);
    m3State.compare.timer = null;
  }
  m3State.compare.mode = mode;
  m3State.compare.blinkPhase = 0;
  if (m3State.compare.layerB === state.layer) {
    m3State.compare.layerB = defaultCompareLayerB();
  }
  const selB = $('compare-layer-b');
  if (selB) selB.value = m3State.compare.layerB;

  $('btn-blink')?.setAttribute('aria-pressed', String(mode === 'blink'));
  $('btn-wipe')?.setAttribute('aria-pressed', String(mode === 'wipe'));
  $('compare-bar')?.classList.remove('hidden');
  setText('compare-mode-label', mode === 'blink' ? 'Blink' : 'Split-Wipe');
  $('blink-speed-wrap')?.classList.toggle('hidden', mode !== 'blink');
  setText('compare-status', mode === 'blink'
    ? `Alternating ${LAYER_LABELS[state.layer]} \u2194 ${LAYER_LABELS[m3State.compare.layerB]}`
    : 'Drag the vertical curtain on the sky canvas');

  if (mode === 'blink') {
    m3State.compare.timer = setInterval(() => {
      if (state.viewMode !== 'field' || !state.data) return;
      m3State.compare.blinkPhase = m3State.compare.blinkPhase === 0 ? 1 : 0;
      updateCompareBadge();
      draw();
    }, m3State.compare.blinkMs);
  }
  updateCompareBadge();
  draw();
}

function drawWipeCurtain(ctx, w, h) {
  const x = Math.round(w * m3State.compare.wipePos) + 0.5;
  ctx.save();
  ctx.strokeStyle = '#ebb866';
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.moveTo(x, 0);
  ctx.lineTo(x, h);
  ctx.stroke();

  // Handle pill in center
  const cy = Math.round(h / 2);
  ctx.fillStyle = '#181f2b';
  ctx.strokeStyle = '#ebb866';
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.roundRect ? ctx.roundRect(x - 11, cy - 16, 22, 32, 11) : ctx.rect(x - 11, cy - 16, 22, 32);
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = '#ebb866';
  ctx.font = '11px "DM Mono", monospace';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText('\u2194', x, cy);
  ctx.restore();
}

// --------------------------------------------------- Pro Sky Tools: Z-Scale
function drawZScaleHistogram() {
  const canvas = $('zscale-hist');
  if (!canvas || !state.data) return;
  const arr = state.data[state.layer];
  if (!Array.isArray(arr) || !arr.length) return;
  const ctx = canvas.getContext('2d');
  const w = canvas.width, h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const flat = [];
  const step = Math.max(1, Math.floor(arr.length / 64));
  for (let y = 0; y < arr.length; y += step) {
    const row = arr[y];
    if (!row) continue;
    for (let x = 0; x < row.length; x += step) {
      const v = row[x];
      if (Number.isFinite(v)) flat.push(v);
    }
  }
  if (!flat.length) return;
  flat.sort((a, b) => a - b);
  const pMin = flat[Math.floor(flat.length * 0.002)];
  const pMax = flat[Math.floor(flat.length * 0.998)];
  const span = pMax > pMin ? pMax - pMin : 1;
  const nBins = 40;
  const bins = new Array(nBins).fill(0);
  for (let i = 0; i < flat.length; i++) {
    const b = Math.min(nBins - 1, Math.max(0, Math.floor(((flat[i] - pMin) / span) * nBins)));
    bins[b]++;
  }
  const maxB = Math.max(...bins, 1);
  const T = chartTheme();

  ctx.fillStyle = T.bg;
  ctx.fillRect(0, 0, w, h);
  const bw = w / nBins;
  for (let i = 0; i < nBins; i++) {
    const bh = Math.max(1, Math.round((Math.log1p(bins[i]) / Math.log1p(maxB)) * (h - 4)));
    ctx.fillStyle = T.blue;
    ctx.fillRect(i * bw, h - bh, Math.max(1, bw - 0.6), bh);
  }
  // Black/white clip overlays
  const xLo = (m3State.zscale.loPct / 100) * w;
  const xHi = (m3State.zscale.hiPct / 100) * w;
  ctx.fillStyle = 'rgba(0,0,0,0.45)';
  ctx.fillRect(0, 0, xLo, h);
  ctx.fillRect(xHi, 0, w - xHi, h);
  ctx.strokeStyle = T.amber;
  ctx.lineWidth = 1.4;
  ctx.beginPath();
  ctx.moveTo(xLo, 0); ctx.lineTo(xLo, h);
  ctx.moveTo(xHi, 0); ctx.lineTo(xHi, h);
  ctx.stroke();
}

function applyZScale() {
  if (!state.data) return;
  const name = state.layer;
  const lutMap = { image: 'coadd', zogy_image: 'diff', zogy_snr: 'snr' };
  const symMap = { image: false, zogy_image: true, zogy_snr: false };
  buildLayer(name, state.data[name], lutMap[name] || 'snr', symMap[name] || false, null);
  drawZScaleHistogram();
  draw();
}

// ------------------------------------------- Pro Sky Tools: WCS Ruler & 1D PSF
function toggleRulerMode(force) {
  const next = typeof force === 'boolean' ? force : !m3State.ruler.active;
  m3State.ruler.active = next;
  $('btn-ruler')?.setAttribute('aria-pressed', String(next));
  $('canvas-map')?.parentElement?.classList.toggle('ruler-mode', next);
  $('psf-profile-dock')?.classList.toggle('hidden', !next);
  if (next) {
    renderPsfProfile();
  } else {
    m3State.ruler.p1 = null;
    m3State.ruler.p2 = null;
    draw();
  }
}

function drawRulerOverlay(ctx) {
  const { p1, p2 } = m3State.ruler;
  if (!p1 || !p2 || !state.data) return;
  const a = toCanvas(p1.x, p1.y);
  const b = toCanvas(p2.x, p2.y);
  const dx = p2.x - p1.x;
  const dy = p2.y - p1.y;
  const pxDist = Math.hypot(dx, dy);
  const scale = (state.data.map && state.data.map.pixscale_arcsec) || 3;
  const arcsec = pxDist * scale;

  ctx.save();
  ctx.strokeStyle = '#ebb866';
  ctx.lineWidth = 1.8;
  ctx.setLineDash([4, 3]);
  ctx.beginPath();
  ctx.moveTo(a.cx, a.cy);
  ctx.lineTo(b.cx, b.cy);
  ctx.stroke();
  ctx.setLineDash([]);

  [a, b].forEach((pt, idx) => {
    ctx.fillStyle = idx === 0 ? '#8ec5ff' : '#ebb866';
    ctx.beginPath();
    ctx.arc(pt.cx, pt.cy, 4, 0, Math.PI * 2);
    ctx.fill();
  });

  if (pxDist > 0.4) {
    const mx = (a.cx + b.cx) / 2;
    const my = (a.cy + b.cy) / 2 - 12;
    const text = `${arcsec.toFixed(1)}\u2033 (${pxDist.toFixed(1)} px)`;
    ctx.font = '11px "DM Mono", monospace';
    const tw = ctx.measureText(text).width + 12;
    ctx.fillStyle = 'rgba(9, 12, 17, 0.85)';
    ctx.fillRect(mx - tw / 2, my - 9, tw, 18);
    ctx.strokeStyle = 'rgba(235, 184, 102, 0.65)';
    ctx.lineWidth = 1;
    ctx.strokeRect(mx - tw / 2, my - 9, tw, 18);
    ctx.fillStyle = '#ffdfa8';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, mx, my);
  }
  ctx.restore();
}

function renderPsfProfile() {
  const canvas = $('psf-profile-canvas');
  const metrics = $('psf-metrics');
  if (!canvas || !state.data) return;
  const { p1, p2 } = m3State.ruler;
  const cssW = Math.max(240, Math.round(canvas.clientWidth || 500));
  const cssH = 78;
  const dpr = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(cssW * dpr)) canvas.width = Math.round(cssW * dpr);
  if (canvas.height !== Math.round(cssH * dpr)) canvas.height = Math.round(cssH * dpr);
  const ctx = canvas.getContext('2d');
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  const T = chartTheme();
  ctx.fillStyle = T.bg;
  ctx.fillRect(0, 0, cssW, cssH);

  if (!p1 || !p2) {
    if (metrics) metrics.textContent = 'Click and drag across any star or dipole on the sky canvas';
    ctx.fillStyle = T.muted;
    ctx.font = '11px "Inter", sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('Drag on Sky Viewer to inspect 1D PSF / dipole cross-section', cssW / 2, cssH / 2 + 4);
    return;
  }

  const dx = p2.x - p1.x;
  const dy = p2.y - p1.y;
  const pxDist = Math.hypot(dx, dy);
  const pixScale = (state.data.map && state.data.map.pixscale_arcsec) || 3;
  const arcsec = pxDist * pixScale;
  // PA east of north: RA increases left (-x), Dec increases up (+y)
  const pa = ((Math.atan2(-dx, dy) * 180) / Math.PI + 360) % 360;

  const nSamples = 64;
  const vals = [];
  for (let i = 0; i < nSamples; i++) {
    const t = i / (nSamples - 1);
    const v = valueAt(p1.x + dx * t, p1.y + dy * t);
    vals.push(v === null ? 0 : v);
  }
  const minV = Math.min(...vals);
  const maxV = Math.max(...vals);
  const span = maxV > minV ? maxV - minV : 1;
  const unit = state.layer === 'zogy_snr' ? '\u03c3' : 'MJy/sr';

  if (metrics) {
    const dipoleHint = (minV < -1.5 && maxV > 1.5 && state.layer !== 'image') ? ' \u00b7 dipole-like' : '';
    metrics.textContent = `Sep ${arcsec.toFixed(1)}\u2033 (${pxDist.toFixed(1)} px) \u00b7 PA ${pa.toFixed(0)}\u00b0 \u00b7 Peak ${maxV.toFixed(2)} / Min ${minV.toFixed(2)} ${unit}${dipoleHint}`;
  }

  const padL = 36, padR = 12, padT = 10, padB = 16;
  const pw = cssW - padL - padR;
  const ph = cssH - padT - padB;
  const toY = (v) => padT + ph - ((v - minV) / span) * ph;

  // Zero line if bracketed
  if (minV < 0 && maxV > 0) {
    const zy = toY(0);
    ctx.strokeStyle = T.grid;
    ctx.setLineDash([3, 3]);
    ctx.beginPath(); ctx.moveTo(padL, zy); ctx.lineTo(cssW - padR, zy); ctx.stroke();
    ctx.setLineDash([]);
  }

  // Area + Line
  ctx.beginPath();
  vals.forEach((v, i) => {
    const x = padL + (i / (nSamples - 1)) * pw;
    const y = toY(v);
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = T.amber;
  ctx.lineWidth = 1.7;
  ctx.stroke();

  ctx.fillStyle = T.muted;
  ctx.font = '10px "DM Mono", monospace';
  ctx.textAlign = 'right';
  ctx.fillText(maxV.toFixed(1), padL - 4, padT + 7);
  ctx.fillText(minV.toFixed(1), padL - 4, padT + ph);
  ctx.textAlign = 'left';
  ctx.fillText('0\u2033', padL, cssH - 3);
  ctx.textAlign = 'right';
  ctx.fillText(`${arcsec.toFixed(1)}\u2033`, cssW - padR, cssH - 3);
}

// ------------------------------------------ Guided Public Discovery Briefing
function renderPublicBriefing(data) {
  const wrap = $('public-briefing');
  const summaryEl = $('briefing-summary');
  const jumpsEl = $('briefing-jumps');
  if (!wrap || !summaryEl || !jumpsEl) return;
  if (!data) {
    wrap.classList.add('hidden');
    return;
  }
  const dets = data.detections || [];
  const name = data.common || String(data.target || 'this sky patch').replace(/_/g, ' ');
  const baseline = data.stats && data.stats.baseline_days ? Math.round(data.stats.baseline_days) : null;

  let nCand = 0, nStaticChanged = 0, nNewAst = 0, nAst = 0, nVar = 0, nMover = 0;
  let bestCandIdx = -1, bestStaticIdx = -1, bestAstIdx = -1, bestVarIdx = -1, bestMoverIdx = -1;

  dets.forEach((d, idx) => {
    const cat = categoryOf(d);
    if (cat === 'CANDIDATE') {
      nCand++;
      if (bestCandIdx < 0 || d.snr > dets[bestCandIdx].snr) bestCandIdx = idx;
    } else if (cat === 'KNOWN_STATIC_CHANGED') {
      nStaticChanged++;
      if (bestStaticIdx < 0 || d.snr > dets[bestStaticIdx].snr) bestStaticIdx = idx;
    } else if (cat === 'POSSIBLE_UNKNOWN_ASTEROID') {
      nNewAst++;
      if (bestAstIdx < 0 || d.snr > dets[bestAstIdx].snr) bestAstIdx = idx;
    } else if (cat === 'KNOWN_ASTEROID') {
      nAst++;
      if (bestAstIdx < 0) bestAstIdx = idx;
    } else if (cat === 'KNOWN_VARIABLE') {
      nVar++;
      if (bestVarIdx < 0 || d.snr > dets[bestVarIdx].snr) bestVarIdx = idx;
    } else if (cat === 'KNOWN_MOVER') {
      nMover++;
      if (bestMoverIdx < 0 || d.snr > dets[bestMoverIdx].snr) bestMoverIdx = idx;
    }
  });

  const parts = [];
  parts.push(`Across ${name}${baseline ? ` over ${baseline} days` : ''}, SPHEREx detected ${dets.length} infrared change${dets.length === 1 ? '' : 's'}.`);
  const highlights = [];
  if (nNewAst) highlights.push(`${nNewAst} possible new asteroid${nNewAst > 1 ? 's' : ''}`);
  if (nCand) highlights.push(`${nCand} unmatched candidate${nCand > 1 ? 's' : ''}`);
  if (nStaticChanged) highlights.push(`${nStaticChanged} normally steady star${nStaticChanged > 1 ? 's' : ''} that changed`);
  if (nMover) highlights.push(`${nMover} moving nearby star${nMover > 1 ? 's' : ''}`);
  if (nVar) highlights.push(`${nVar} variable star${nVar > 1 ? 's' : ''}`);
  if (nAst) highlights.push(`${nAst} known asteroid${nAst > 1 ? 's' : ''}`);
  if (highlights.length) {
    parts.push(`Highlights include ${highlights.join(', ')}.`);
  } else if (!dets.length) {
    parts.push('This sky patch stayed calm above the detection threshold between visits.');
  }
  v6SetSummary(summaryEl, parts.join(' '));
  const headEl = $('briefing-headline');
  if (headEl) {
    const nLook = nCand + nStaticChanged + nNewAst;
    v6SetHeadline(headEl, !dets.length
      ? 'Nothing changed enough to flag here'
      : nLook
        ? `${nLook} change${nLook === 1 ? '' : 's'} here need${nLook === 1 ? 's' : ''} a human look`
        : `All ${dets.length} change${dets.length === 1 ? ' is' : 's are'} explained by known objects`);
  }

  const jumps = [];
  if (bestCandIdx >= 0) jumps.push({ idx: bestCandIdx, label: `Unmatched candidate (${dets[bestCandIdx].snr.toFixed(1)}\u03c3)`, color: 'var(--v-candidate)' });
  if (bestStaticIdx >= 0) jumps.push({ idx: bestStaticIdx, label: `Changed star (${dets[bestStaticIdx].snr.toFixed(1)}\u03c3)`, color: 'var(--v-static)' });
  if (bestAstIdx >= 0) jumps.push({ idx: bestAstIdx, label: `Asteroid signal (${dets[bestAstIdx].snr.toFixed(1)}\u03c3)`, color: 'var(--v-newast)' });
  if (bestMoverIdx >= 0) jumps.push({ idx: bestMoverIdx, label: `Moving star (${dets[bestMoverIdx].snr.toFixed(1)}\u03c3)`, color: 'var(--v-mover)' });
  if (bestVarIdx >= 0) jumps.push({ idx: bestVarIdx, label: `Variable star (${dets[bestVarIdx].snr.toFixed(1)}\u03c3)`, color: 'var(--v-variable)' });
  if (!jumps.length && dets.length) {
    jumps.push({ idx: 0, label: `Brightest peak (${dets[0].snr.toFixed(1)}\u03c3)`, color: 'var(--v-variable)' });
  }

  jumpsEl.innerHTML = jumps.map((j) =>
    `<button type="button" class="briefing-jump" data-jump-det="${j.idx}">` +
    `<span class="briefing-jump-dot" style="background:${j.color}" aria-hidden="true"></span>${fmt.escape(j.label).replace(/(\([^()]*\))$/, '<b class="jump-snr">$1</b>')}</button>`
  ).join('');
  jumpsEl.querySelectorAll('[data-jump-det]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const idx = parseInt(btn.dataset.jumpDet, 10);
      selectDetection(idx);
      panToDetection(idx, 2.2);
    });
  });
  wrap.classList.remove('hidden');
}

// ------------------------------------------------ Inline Astronomy Glossary
function openGlossary(key, anchor) {
  const entry = GLOSSARY[key];
  const pop = $('glossary-popover');
  if (!entry || !pop) return;
  setText('gloss-title', entry.title);
  setText('gloss-body', entry.body);
  setText('gloss-why', entry.why);
  pop.classList.remove('hidden');
  if (anchor && anchor.getBoundingClientRect) {
    const r = anchor.getBoundingClientRect();
    const left = Math.min(window.innerWidth - 306, Math.max(12, r.left));
    const top = (r.bottom + 140 < window.innerHeight) ? r.bottom + 8 : Math.max(12, r.top - 150);
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;
  }
}

function closeGlossary() {
  $('glossary-popover')?.classList.add('hidden');
}

// --------------------------------------------------- Candidate Watchlist Store
function loadWatchlist() {
  try {
    const parsed = JSON.parse(lsGet(WATCHLIST_KEY, '[]'));
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

function saveWatchlist(items) {
  lsSet(WATCHLIST_KEY, JSON.stringify(items));
  updateWatchlistBadge();
}

function watchItemKey(fieldName, det, origIdx) {
  const id = (det && det.detection_id) || `ra${fmt.num(det && det.ra, 4)}_dec${fmt.num(det && det.dec, 4)}_${origIdx}`;
  return `${fieldName}::${id}`;
}

function isWatchlisted(fieldName, det, origIdx) {
  if (!fieldName || !det) return false;
  const key = watchItemKey(fieldName, det, origIdx);
  return loadWatchlist().some((it) => it.key === key);
}

function getWatchItem(fieldName, det, origIdx) {
  const key = watchItemKey(fieldName, det, origIdx);
  return loadWatchlist().find((it) => it.key === key) || null;
}

function updateWatchlistBadge() {
  const items = loadWatchlist();
  const badge = $('watchlist-badge');
  if (!badge) return;
  badge.textContent = String(items.length);
  badge.classList.toggle('hidden', items.length === 0);
}

function toggleWatchlistAt(origIdx) {
  const d = state.data;
  const det = d && d.detections && d.detections[origIdx];
  if (!d || !det) return;
  const items = loadWatchlist();
  const key = watchItemKey(d.target, det, origIdx);
  const existingIdx = items.findIndex((it) => it.key === key);
  if (existingIdx >= 0) {
    items.splice(existingIdx, 1);
  } else {
    items.unshift({
      key,
      target: d.target,
      common: d.common || d.target,
      detection_id: det.detection_id || '',
      origIdx,
      ra: det.ra,
      dec: det.dec,
      snr: det.snr,
      kind: det.kind || '',
      category: categoryOf(det) || det.verdict || 'CANDIDATE',
      ml: det.ml && Number.isFinite(det.ml.real_bogus) ? det.ml.real_bogus : null,
      evidence: det.evidence && Number.isFinite(det.evidence.score) ? det.evidence.score : null,
      tags: [],
      note: '',
      savedAt: new Date().toISOString(),
    });
  }
  saveWatchlist(items);
  if (state.data) renderTable(state.data.detections);
  if (state.selected === origIdx) renderVerdict(det);
  syncVetStarButton(det, origIdx);
  if (!$('watchlist-drawer')?.classList.contains('hidden')) renderWatchlistDrawer();
}

function updateWatchItemMeta(key, patch) {
  const items = loadWatchlist();
  const item = items.find((it) => it.key === key);
  if (!item) return;
  Object.assign(item, patch);
  saveWatchlist(items);
}

function renderInspectorWatchBlock(det) {
  if (!state.data || !det) return '';
  const origIdx = state.data.detections.indexOf(det);
  const item = getWatchItem(state.data.target, det, origIdx);
  const starred = Boolean(item);
  const tagsHtml = starred
    ? `<div class="watch-tags-row">${WATCH_TAGS.map((t) =>
        `<button type="button" class="watch-tag-pill${item.tags.includes(t) ? ' active' : ''}" data-wtag="${fmt.escape(t)}">${fmt.escape(t)}</button>`
      ).join('')}</div>` +
      `<input type="text" class="watch-note-input" data-wnote placeholder="Add analyst note (saved automatically)\u2026" value="${fmt.escape(item.note || '')}" aria-label="Analyst note">`
    : '';
  return `<div class="inspector-watch-bar" data-watch-key="${fmt.escape(watchItemKey(state.data.target, det, origIdx))}" data-watch-orig="${origIdx}">` +
    `<div class="inspector-watch-top">` +
      `<span class="v-pill">Candidate Watchlist</span>` +
      `<button type="button" class="btn ${starred ? 'btn-tonal' : 'btn-secondary'} btn-xs" data-inspector-watch>${starred ? '\u2605 Watchlisted' : '\u2606 Pin to Watchlist'}</button>` +
    `</div>${tagsHtml}</div>`;
}

function wireInspectorWatchBlock(box, det) {
  const bar = box.querySelector('.inspector-watch-bar');
  if (!bar) return;
  const origIdx = parseInt(bar.dataset.watchOrig, 10);
  const key = bar.dataset.watchKey;
  bar.querySelector('[data-inspector-watch]')?.addEventListener('click', () => {
    toggleWatchlistAt(origIdx);
  });
  bar.querySelectorAll('[data-wtag]').forEach((pill) => {
    pill.addEventListener('click', () => {
      const items = loadWatchlist();
      const it = items.find((x) => x.key === key);
      if (!it) return;
      const tag = pill.dataset.wtag;
      it.tags = it.tags.includes(tag) ? it.tags.filter((x) => x !== tag) : [...it.tags, tag];
      saveWatchlist(items);
      pill.classList.toggle('active', it.tags.includes(tag));
      if (!$('watchlist-drawer')?.classList.contains('hidden')) renderWatchlistDrawer();
    });
  });
  bar.querySelector('[data-wnote]')?.addEventListener('input', (e) => {
    updateWatchItemMeta(key, { note: e.target.value });
  });
}

function openWatchlistDrawer() {
  const drawer = $('watchlist-drawer');
  if (!drawer) return;
  if (drawer.classList.contains('hidden')) drawer._opener = document.activeElement; // V6 10: focus returns on close
  drawer.classList.remove('hidden');
  renderWatchlistDrawer();
  $('watchlist-search')?.focus();
}

function closeWatchlistDrawer() {
  const drawer = $('watchlist-drawer');
  if (!drawer || drawer.classList.contains('hidden')) return;
  drawer.classList.add('hidden');
  v6ReturnFocus(drawer);
}

function renderWatchlistDrawer() {
  const body = $('watchlist-body');
  if (!body) return;
  const q = ($('watchlist-search')?.value || '').trim().toLowerCase();
  const items = loadWatchlist().filter((it) => {
    if (!q) return true;
    const hay = `${it.common} ${it.target} ${it.category} ${it.detection_id} ${it.note} ${(it.tags || []).join(' ')}`.toLowerCase();
    return hay.includes(q);
  });
  if (!items.length) {
    body.innerHTML = '<p class="drawer-empty">No pinned candidates yet. Star any detection in the table, Inspector, or Vetting Card (or press W).</p>';
    return;
  }
  body.innerHTML = items.map((it) => {
    const tags = WATCH_TAGS.map((t) =>
      `<button type="button" class="watch-tag-pill${(it.tags || []).includes(t) ? ' active' : ''}" data-dw-tag="${fmt.escape(t)}" data-dw-key="${fmt.escape(it.key)}">${fmt.escape(t)}</button>`
    ).join('');
    return `<article class="watch-card" data-dw-card="${fmt.escape(it.key)}">` +
      `<div class="watch-card-head">` +
        `<div><div class="watch-card-title">${fmt.escape(it.common)} &middot; ${fmt.escape(kindLabel(it.kind))}</div>` +
        `<div class="watch-card-meta mono">${fmt.num(it.ra, 4)}, ${fmt.num(it.dec, 4)} &middot; ${fmt.num(it.snr, 1)}\u03c3${it.ml != null ? ` &middot; ML ${Math.round(it.ml * 100)}%` : ''}</div></div>` +
        `<span class="badge">${fmt.escape(it.category)}</span>` +
      `</div>` +
      `<div class="watch-tags-row">${tags}</div>` +
      `<input type="text" class="watch-note-input" data-dw-note="${fmt.escape(it.key)}" placeholder="Analyst triage note\u2026" value="${fmt.escape(it.note || '')}" aria-label="Analyst note">` +
      `<div class="watch-card-actions">` +
        `<button type="button" class="btn btn-tonal btn-xs" data-dw-jump="${fmt.escape(it.key)}">Jump to Sky</button>` +
        `<button type="button" class="btn btn-ghost btn-xs" data-dw-del="${fmt.escape(it.key)}">Remove</button>` +
      `</div></article>`;
  }).join('');

  body.querySelectorAll('[data-dw-tag]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.dataset.dwKey;
      const tag = btn.dataset.dwTag;
      const all = loadWatchlist();
      const it = all.find((x) => x.key === key);
      if (!it) return;
      it.tags = (it.tags || []).includes(tag) ? it.tags.filter((x) => x !== tag) : [...(it.tags || []), tag];
      saveWatchlist(all);
      btn.classList.toggle('active', it.tags.includes(tag));
    });
  });
  body.querySelectorAll('[data-dw-note]').forEach((inp) => {
    inp.addEventListener('input', () => updateWatchItemMeta(inp.dataset.dwNote, { note: inp.value }));
  });
  body.querySelectorAll('[data-dw-del]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const next = loadWatchlist().filter((x) => x.key !== btn.dataset.dwDel);
      saveWatchlist(next);
      renderWatchlistDrawer();
      if (state.data) {
        renderTable(state.data.detections);
        if (state.selected >= 0) renderVerdict(state.data.detections[state.selected]);
      }
    });
  });
  body.querySelectorAll('[data-dw-jump]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const it = loadWatchlist().find((x) => x.key === btn.dataset.dwJump);
      if (!it) return;
      closeWatchlistDrawer();
      const sel = $('target-select');
      if (it.target && sel && sel.value !== it.target && [...sel.options].some((o) => o.value === it.target)) {
        sel.value = it.target;
        await runPipeline();
      }
      const dets = (state.data && state.data.detections) || [];
      let idx = dets.findIndex((d) => it.detection_id && d.detection_id === it.detection_id);
      if (idx < 0 && Number.isFinite(it.ra)) {
        let bestDist = Infinity;
        dets.forEach((d, i) => {
          const dist = Math.hypot((d.ra - it.ra) * 3600, (d.dec - it.dec) * 3600);
          if (dist < bestDist) { bestDist = dist; idx = i; }
        });
      }
      if (idx >= 0) {
        selectDetection(idx);
        panToDetection(idx, 2.4);
      }
    });
  });
}

function downloadBlob(filename, content, mime) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function exportWatchlist(format) {
  const items = loadWatchlist();
  if (!items.length) {
    setText('footer-status', 'Watchlist is empty — star candidates first');
    return;
  }
  const stamp = new Date().toISOString().slice(0, 10);
  if (format === 'json') {
    downloadBlob(`spherexlens-watchlist-${stamp}.json`, JSON.stringify(items, null, 2), 'application/json');
    setText('footer-status', `Exported ${items.length} watchlisted candidate(s) as JSON`);
    return;
  }
  const cols = ['target', 'common', 'detection_id', 'ra', 'dec', 'snr', 'kind', 'category', 'ml', 'evidence', 'tags', 'note', 'savedAt'];
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const csv = [cols.join(',')].concat(items.map((it) =>
    cols.map((c) => esc(c === 'tags' ? (it.tags || []).join('; ') : it[c])).join(',')
  )).join('\n');
  downloadBlob(`spherexlens-watchlist-${stamp}.csv`, csv, 'text/csv;charset=utf-8');
  setText('footer-status', `Exported ${items.length} watchlisted candidate(s) as CSV`);
}

// ------------------------------- Vetting Card Visual Ref & Session Vote Tally
function syncVetStarButton(det, idx) {
  const btn = $('vet-star');
  if (!btn || !state.data || !det) return;
  const starred = isWatchlisted(state.data.target, det, idx);
  btn.setAttribute('aria-pressed', String(starred));
  btn.textContent = starred ? '\u2605 Watchlisted' : '\u2606 Watch';
}

function updateSessionVoteTally() {
  const totalSaved = Object.keys(myVotes()).length;
  const txt = m3State.sessionVotes
    ? `${m3State.sessionVotes} this session (${totalSaved} total)`
    : (totalSaved ? `${totalSaved} classified` : '');
  setText('session-vote-tally', txt);
  const vetTally = $('vet-session-tally');
  if (vetTally) vetTally.textContent = txt || 'First classification of session';
}

function paintVisualReferenceStamp(canvas, kind) {
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const w = canvas.width, h = canvas.height;
  const img = ctx.createImageData(w, h);
  const cx = w / 2, cy = h / 2;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      // Deterministic subtle sky noise
      const noise = (Math.sin(x * 12.9898 + y * 78.233) * 43758.5453) % 1;
      let val = 0.5 + (noise - 0.5) * 0.08;
      if (kind === 'monopole') {
        const r2 = (x - cx) ** 2 + (y - cy) ** 2;
        val += 0.48 * Math.exp(-r2 / 36);
      } else if (kind === 'dipole') {
        const rPos = (x - (cx + 6)) ** 2 + (y - (cy - 4)) ** 2;
        const rNeg = (x - (cx - 6)) ** 2 + (y - (cy + 4)) ** 2;
        val += 0.46 * Math.exp(-rPos / 28) - 0.46 * Math.exp(-rNeg / 28);
      } else if (kind === 'cosmic') {
        const r2 = (x - cx) ** 2 + (y - cy) ** 2;
        val += r2 <= 2.2 ? 0.5 : 0;
      }
      const c = Math.max(0, Math.min(255, Math.round(val * 255)));
      const o = 4 * (y * w + x);
      if (kind === 'dipole') {
        img.data[o] = c > 128 ? c : Math.round(c * 0.5);
        img.data[o + 1] = Math.round(c * 0.85);
        img.data[o + 2] = c < 128 ? 220 - c : Math.round(c * 0.9);
      } else {
        img.data[o] = Math.min(255, Math.round(c * 1.05));
        img.data[o + 1] = Math.round(c * 0.88);
        img.data[o + 2] = Math.round(c * 0.62);
      }
      img.data[o + 3] = 255;
    }
  }
  ctx.putImageData(img, 0, 0);
}

function enhanceVetCardM3(body, det, index) {
  syncVetStarButton(det, index);
  const voteSec = body.querySelector('.vet-vote');
  if (!voteSec) return;
  const guide = document.createElement('div');
  guide.className = 'vet-ref-guide';
  guide.innerHTML =
    '<div class="vet-ref-head"><span>Visual reference guide</span><span class="mono" id="vet-session-tally"></span></div>' +
    '<div class="vet-ref-grid">' +
      '<div class="vet-ref-card"><canvas id="ref-stamp-mono" width="54" height="54" aria-hidden="true"></canvas><span class="vet-ref-title">Clean Monopole</span><span class="vet-ref-desc">Round bright/dark PSF = likely real change</span></div>' +
      '<div class="vet-ref-card"><canvas id="ref-stamp-dipole" width="54" height="54" aria-hidden="true"></canvas><span class="vet-ref-title">Balanced Dipole</span><span class="vet-ref-desc">Dark+bright pair = moving star or shift</span></div>' +
      '<div class="vet-ref-card"><canvas id="ref-stamp-cosmic" width="54" height="54" aria-hidden="true"></canvas><span class="vet-ref-title">Sharp 1px Spike</span><span class="vet-ref-desc">Tiny hard pixel = cosmic ray / bogus</span></div>' +
    '</div>';
  voteSec.appendChild(guide);
  paintVisualReferenceStamp($('ref-stamp-mono'), 'monopole');
  paintVisualReferenceStamp($('ref-stamp-dipole'), 'dipole');
  paintVisualReferenceStamp($('ref-stamp-cosmic'), 'cosmic');
  updateSessionVoteTally();
}

// --------------------------------------------------- Command Palette (Cmd+K)
function buildCommandItems(query) {
  const q = (query || '').trim().toLowerCase();
  const items = [];
  const push = (group, title, sub, run) => {
    if (q && !`${group} ${title} ${sub}`.toLowerCase().includes(q)) return;
    items.push({ group, title, sub, run });
  };

  // Actions
  push('Actions', 'Toggle Dark / Light M3 Theme', 'Switch astronomical dark & clinical light', () => toggleTheme());
  push('Actions', 'Switch to Public Mode', 'Plain-language briefing & guided citizen vetting', () => applyMode('public'));
  push('Actions', 'Switch to Expert Mode', 'Full ML, Evidence, Provenance & downloads', () => applyMode('expert'));
  push('Actions', 'Open Candidate Watchlist', `${loadWatchlist().length} pinned candidate(s)`, () => openWatchlistDrawer());
  push('Actions', 'Export Watchlist as CSV', 'Download curated detections & analyst notes', () => exportWatchlist('csv'));
  push('Actions', 'Toggle Blink Comparator', 'Alternate active layer vs Layer B (B)', () => setCompareMode('blink'));
  push('Actions', 'Toggle Split-Wipe Curtain', 'Drag vertical divider between two layers', () => setCompareMode('wipe'));
  push('Actions', 'Toggle Angular Ruler & 1D PSF Cut', 'Measure arcsec & plot cross-section (R)', () => toggleRulerMode());
  push('Actions', 'Show Keyboard Shortcuts', 'View rapid triage hotkeys (?)', () => openShortcutsModal());

  // Workbench Tabs & Dialogs
  push('Workspace', 'Tab: Detections & Epoch Pairs', 'Filterable & sortable detection list', () => switchWorkbenchTab('detections'));
  push('Workspace', 'Tab: Diagnostics Charts', 'Significance histogram, epoch noise & pairs', () => switchWorkbenchTab('diagnostics'));
  push('Workspace', 'Tab: Target History & SED', 'SPHEREx 102-ch SED & NEOWISE light curve', () => switchWorkbenchTab('history'));
  push('Workspace', 'Tab: Movers & Field Catalogue', 'Expected movers & Gaia/AllWISE/VSX browser', () => switchWorkbenchTab('catalogue'));
  push('Workspace', 'Tab: Image Sources & Provenance', 'IRSA Level-2 FITS records & downloads', () => switchWorkbenchTab('provenance'));
  push('Workspace', 'Open Accuracy & Calibration', 'Precision-recall & injection-recovery harness', () => $('btn-accuracy')?.click());
  push('Workspace', 'Open Deep-Field Light Curves', 'Multi-epoch SPHEREx deep field time series', () => $('btn-deep')?.click());

  // Registered Sky Fields
  const sel = $('target-select');
  if (sel) {
    [...sel.options].forEach((opt) => {
      if (!opt.value) return;
      push('SPHEREx DR1 Fields', opt.textContent.trim(), opt.value, () => {
        sel.value = opt.value;
        switchView('field');
        runPipeline();
      });
    });
  }

  // Active Field Detections
  if (state.data && Array.isArray(state.data.detections)) {
    state.data.detections.slice(0, 30).forEach((d, idx) => {
      const cat = categoryOf(d) || d.verdict || 'Detection';
      push('Current Field Detections',
        `#${idx + 1} ${cat} \u00b7 ${kindLabel(d.kind)} (${fmt.num(d.snr, 1)}\u03c3)`,
        `RA ${fmt.num(d.ra, 4)}, Dec ${fmt.num(d.dec, 4)}`,
        () => {
          switchWorkbenchTab('detections');
          selectDetection(idx);
          panToDetection(idx, 2.2);
        });
    });
  }

  // Watchlisted Items
  loadWatchlist().forEach((it) => {
    push('Watchlist', `${it.common} \u00b7 ${it.category} (${fmt.num(it.snr, 1)}\u03c3)`,
      it.note || `${fmt.num(it.ra, 4)}, ${fmt.num(it.dec, 4)}`,
      () => openWatchlistDrawer());
  });

  return items.slice(0, 40);
}

function renderCommandResults() {
  const list = $('cmd-results');
  const input = $('cmd-input');
  if (!list || !input) return;
  const items = buildCommandItems(input.value);
  m3State.cmdItems = items;
  if (m3State.cmdIndex >= items.length) m3State.cmdIndex = 0;
  setText('cmd-count', `${items.length} match${items.length === 1 ? '' : 'es'}`);

  if (!items.length) {
    list.innerHTML = '<li class="drawer-empty">No matching fields, detections, or actions</li>';
    return;
  }
  let lastGroup = '';
  let html = '';
  items.forEach((it, idx) => {
    if (it.group !== lastGroup) {
      lastGroup = it.group;
      html += `<li class="cmd-group-label" role="presentation">${fmt.escape(it.group)}</li>`;
    }
    html += `<li class="cmd-item${idx === m3State.cmdIndex ? ' active' : ''}" role="option" data-cmd-idx="${idx}">` +
      `<span>${fmt.escape(it.title)}</span><span class="cmd-item-sub mono">${fmt.escape(it.sub)}</span></li>`;
  });
  list.innerHTML = html;
  list.querySelectorAll('[data-cmd-idx]').forEach((li) => {
    li.addEventListener('click', () => executeCommandIndex(parseInt(li.dataset.cmdIdx, 10)));
  });
}

function executeCommandIndex(idx) {
  const item = m3State.cmdItems[idx];
  if (!item) return;
  closeCommandPalette();
  item.run();
}

function openCommandPalette() {
  const pal = $('cmd-palette');
  const inp = $('cmd-input');
  if (!pal || !inp) return;
  m3State.cmdOpen = true;
  m3State.cmdIndex = 0;
  if (pal.classList.contains('hidden')) pal._opener = document.activeElement; // V6 10: focus returns on close
  pal.classList.remove('hidden');
  inp.value = '';
  renderCommandResults();
  inp.focus();
}

function closeCommandPalette() {
  m3State.cmdOpen = false;
  const pal = $('cmd-palette');
  if (!pal || pal.classList.contains('hidden')) return;
  pal.classList.add('hidden');
  v6ReturnFocus(pal);
}

function openShortcutsModal() {
  $('shortcuts-modal')?.classList.remove('hidden');
}
function closeShortcutsModal() {
  $('shortcuts-modal')?.classList.add('hidden');
}

// -------------------------------------------------- Sync After Field Load
function syncM3AfterFieldLoad(data) {
  renderPublicBriefing(data);
  setText('tab-count-cat', String((data.field_objects || []).length));
  if (m3State.zscale.open) drawZScaleHistogram();
  if (m3State.ruler.p1 && m3State.ruler.p2) renderPsfProfile();
  const sec = $('sec-history');
  const emptyNote = $('history-empty-tab');
  if (emptyNote && sec) emptyNote.classList.toggle('hidden', !sec.classList.contains('hidden'));
  updateDetPositionLabel();
}

// --------------------------------------------------- Keyboard Triage Engine
function handleM3Keydown(e) {
  // Cmd+K / Ctrl+K opens Command Palette from anywhere
  if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault();
    if (m3State.cmdOpen) closeCommandPalette();
    else openCommandPalette();
    return;
  }

  if (m3State.cmdOpen) {
    if (e.key === 'Escape') { e.preventDefault(); closeCommandPalette(); return; }
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      m3State.cmdIndex = (m3State.cmdIndex + 1) % Math.max(1, m3State.cmdItems.length);
      renderCommandResults();
      return;
    }
    if (e.key === 'ArrowUp') {
      e.preventDefault();
      m3State.cmdIndex = (m3State.cmdIndex - 1 + Math.max(1, m3State.cmdItems.length)) % Math.max(1, m3State.cmdItems.length);
      renderCommandResults();
      return;
    }
    if (e.key === 'Enter') {
      e.preventDefault();
      executeCommandIndex(m3State.cmdIndex);
      return;
    }
    return;
  }

  if (e.key === 'Escape') {
    closeGlossary();
    closeWatchlistDrawer();
    closeShortcutsModal();
    if (m3State.compare.mode !== 'none') stopCompare();
    if (m3State.ruler.active) toggleRulerMode(false);
    return;
  }

  const tag = (e.target && e.target.tagName) || '';
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target.isContentEditable) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;

  // Quick vote 1/2/3 when Vetting Card is open
  const vetOpen = $('vet') && !$('vet').classList.contains('hidden');
  if (vetOpen && ['1', '2', '3'].includes(e.key)) {
    const map = { '1': 'real', '2': 'bogus', '3': 'unsure' };
    const btn = document.querySelector(`#vet [data-vote="${map[e.key]}"]:not([disabled])`);
    if (btn) { e.preventDefault(); btn.click(); }
    return;
  }

  if (e.key === '?') {
    e.preventDefault();
    if ($('shortcuts-modal')?.classList.contains('hidden')) openShortcutsModal();
    else closeShortcutsModal();
    return;
  }
  if (e.key === '/') {
    e.preventDefault();
    switchWorkbenchTab('detections');
    $('det-search')?.focus();
    return;
  }
  if (e.key === '+' || e.key === '=') { $('zoom-in')?.click(); return; }
  if (e.key === '-') { $('zoom-out')?.click(); return; }
  if (e.key === '0') { $('zoom-fit')?.click(); return; }
  if (e.key === 'g') { $('tog-grid')?.click(); return; }
  if (e.key === 'd') { $('tog-det')?.click(); return; }
  if (e.key === 'j' || e.key === 'J') { e.preventDefault(); stepFilteredDetection(1); return; }
  if (e.key === 'k' || e.key === 'K') { e.preventDefault(); stepFilteredDetection(-1); return; }
  if (e.key === 'v' || e.key === 'V') {
    if (state.selected >= 0) { e.preventDefault(); openVetCard(state.selected, $('canvas-map')); }
    return;
  }
  if (e.key === 'w' || e.key === 'W') {
    if (state.selected >= 0) { e.preventDefault(); toggleWatchlistAt(state.selected); }
    return;
  }
  if (e.key === 'b' || e.key === 'B') { e.preventDefault(); setCompareMode('blink'); return; }
  if (e.key === 'r') { e.preventDefault(); toggleRulerMode(); return; }
  if (e.key === 'R') { e.preventDefault(); refreshSelectedTarget(); return; }
}

// --------------------------------------------------- Initialize M3 Workbench
function initM3Workbench() {
  // Theme button
  $('btn-theme')?.addEventListener('click', toggleTheme);

  // Navigation Rail Workbench anchor
  $('rail-workbench')?.addEventListener('click', () => {
    closeWatchlistDrawer();
    window.scrollTo({ top: 0, behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
  });

  // Tabbed lower workbench
  document.querySelectorAll('.wb-tab').forEach((btn) => {
    btn.addEventListener('click', () => switchWorkbenchTab(btn.dataset.wbtab));
  });

  // Detection filter & sort toolbar
  $('det-search')?.addEventListener('input', (e) => {
    m3State.detFilter.query = e.target.value;
    if (state.data) renderTable(state.data.detections);
  });
  document.querySelectorAll('#det-class-chips .m3-chip').forEach((chip) => {
    chip.addEventListener('click', () => {
      m3State.detFilter.cls = chip.dataset.detFilter;
      document.querySelectorAll('#det-class-chips .m3-chip').forEach((c) =>
        c.classList.toggle('active', c === chip));
      if (state.data) renderTable(state.data.detections);
    });
  });
  $('det-min-snr')?.addEventListener('input', (e) => {
    m3State.detFilter.minSnr = Number(e.target.value) || 0;
    setText('det-min-snr-val', String(m3State.detFilter.minSnr));
    if (state.data) renderTable(state.data.detections);
  });
  $('det-min-ml')?.addEventListener('input', (e) => {
    m3State.detFilter.minMl = Number(e.target.value) || 0;
    setText('det-min-ml-val', `${m3State.detFilter.minMl}%`);
    if (state.data) renderTable(state.data.detections);
  });
  $('det-sort')?.addEventListener('change', (e) => {
    m3State.detFilter.sort = e.target.value;
    syncSortHeaders();
    if (state.data) renderTable(state.data.detections);
  });
  document.querySelectorAll('.detections-table th.sortable').forEach((th) => {
    th.addEventListener('click', () => {
      const col = th.dataset.sort;
      const [curCol, curDir] = m3State.detFilter.sort.split('-');
      const nextDir = (curCol === col && curDir === 'desc') ? 'asc' : 'desc';
      m3State.detFilter.sort = `${col}-${nextDir}`;
      syncSortHeaders();
      if (state.data) renderTable(state.data.detections);
    });
  });
  $('det-filter-reset')?.addEventListener('click', () => {
    m3State.detFilter = { query: '', cls: 'all', minSnr: 0, minMl: 0, sort: 'snr-desc' };
    if ($('det-search')) $('det-search').value = '';
    if ($('det-min-snr')) $('det-min-snr').value = '0';
    if ($('det-min-ml')) $('det-min-ml').value = '0';
    setText('det-min-snr-val', '0');
    setText('det-min-ml-val', '0%');
    document.querySelectorAll('#det-class-chips .m3-chip').forEach((c) =>
      c.classList.toggle('active', c.dataset.detFilter === 'all'));
    syncSortHeaders();
    if (state.data) renderTable(state.data.detections);
  });
  syncSortHeaders();

  // Inspector prev/next buttons
  $('btn-det-prev')?.addEventListener('click', () => stepFilteredDetection(-1));
  $('btn-det-next')?.addEventListener('click', () => stepFilteredDetection(1));

  // Pro Sky Tools: Blink, Wipe, Z-Scale, Ruler
  $('btn-blink')?.addEventListener('click', () => setCompareMode('blink'));
  $('btn-wipe')?.addEventListener('click', () => setCompareMode('wipe'));
  $('btn-compare-close')?.addEventListener('click', stopCompare);
  $('compare-layer-b')?.addEventListener('change', (e) => {
    m3State.compare.layerB = e.target.value;
    updateCompareBadge();
    draw();
  });
  $('blink-speed')?.addEventListener('change', (e) => {
    m3State.compare.blinkMs = Number(e.target.value) || 800;
    if (m3State.compare.mode === 'blink') {
      clearInterval(m3State.compare.timer);
      m3State.compare.timer = setInterval(() => {
        if (state.viewMode !== 'field' || !state.data) return;
        m3State.compare.blinkPhase = m3State.compare.blinkPhase === 0 ? 1 : 0;
        updateCompareBadge();
        draw();
      }, m3State.compare.blinkMs);
    }
  });
  // Refresh Z-Scale histogram when user switches primary layer
  document.querySelectorAll('#layer-switch .seg').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (m3State.compare.mode !== 'none') updateCompareBadge();
      if (m3State.zscale.open) setTimeout(drawZScaleHistogram, 0);
      if (m3State.ruler.p1 && m3State.ruler.p2) setTimeout(renderPsfProfile, 0);
    });
  });

  $('btn-zscale')?.addEventListener('click', () => {
    m3State.zscale.open = !m3State.zscale.open;
    $('btn-zscale')?.setAttribute('aria-pressed', String(m3State.zscale.open));
    $('zscale-panel')?.classList.toggle('hidden', !m3State.zscale.open);
    if (m3State.zscale.open) drawZScaleHistogram();
  });
  $('zscale-lo')?.addEventListener('input', (e) => {
    const val = Math.min(Number(e.target.value), m3State.zscale.hiPct - 1);
    m3State.zscale.loPct = val;
    m3State.zscale.custom = true;
    setText('zscale-lo-val', `${val.toFixed(1)}%`);
    applyZScale();
  });
  $('zscale-hi')?.addEventListener('input', (e) => {
    const val = Math.max(Number(e.target.value), m3State.zscale.loPct + 1);
    m3State.zscale.hiPct = val;
    m3State.zscale.custom = true;
    setText('zscale-hi-val', `${val.toFixed(1)}%`);
    applyZScale();
  });
  $('btn-zscale-reset')?.addEventListener('click', () => {
    m3State.zscale.custom = false;
    m3State.zscale.loPct = 0.5;
    m3State.zscale.hiPct = 99.5;
    if ($('zscale-lo')) $('zscale-lo').value = '0.5';
    if ($('zscale-hi')) $('zscale-hi').value = '99.5';
    setText('zscale-lo-val', '0.5%');
    setText('zscale-hi-val', '99.5%');
    rebuildLayers();
    drawZScaleHistogram();
    draw();
  });

  $('btn-ruler')?.addEventListener('click', () => toggleRulerMode());
  $('btn-ruler-clear')?.addEventListener('click', () => {
    m3State.ruler.p1 = null;
    m3State.ruler.p2 = null;
    renderPsfProfile();
    draw();
  });

  // Watchlist Drawer & Vet Card Star
  $('btn-watchlist')?.addEventListener('click', openWatchlistDrawer);
  $('watchlist-close')?.addEventListener('click', closeWatchlistDrawer);
  $('watchlist-drawer')?.addEventListener('click', (e) => {
    if (e.target === $('watchlist-drawer')) closeWatchlistDrawer();
  });
  $('watchlist-search')?.addEventListener('input', renderWatchlistDrawer);
  $('watchlist-export-csv')?.addEventListener('click', () => exportWatchlist('csv'));
  $('watchlist-export-json')?.addEventListener('click', () => exportWatchlist('json'));
  $('vet-star')?.addEventListener('click', () => {
    if (Number.isFinite(state.vetIndex) && state.vetIndex >= 0) toggleWatchlistAt(state.vetIndex);
  });
  updateWatchlistBadge();
  updateSessionVoteTally();

  // Command Palette
  $('btn-cmd-palette')?.addEventListener('click', openCommandPalette);
  $('cmd-input')?.addEventListener('input', () => {
    m3State.cmdIndex = 0;
    renderCommandResults();
  });
  $('cmd-palette')?.addEventListener('click', (e) => {
    if (e.target === $('cmd-palette')) closeCommandPalette();
  });

  // Shortcuts Modal
  $('btn-shortcuts')?.addEventListener('click', openShortcutsModal);
  $('shortcuts-close')?.addEventListener('click', closeShortcutsModal);
  $('shortcuts-modal')?.addEventListener('click', (e) => {
    if (e.target === $('shortcuts-modal')) closeShortcutsModal();
  });

  // Inline Astronomy Glossary delegation
  document.addEventListener('click', (e) => {
    const trigger = e.target.closest('[data-gloss]');
    if (trigger) {
      e.stopPropagation();
      openGlossary(trigger.dataset.gloss, trigger);
      return;
    }
    const pop = $('glossary-popover');
    if (pop && !pop.classList.contains('hidden') && !e.target.closest('#glossary-popover')) {
      closeGlossary();
    }
  });
  $('gloss-close')?.addEventListener('click', closeGlossary);
}

init();


// ------------------------------------------------------------------ charts

// Chart colours come from the CSS tokens, read once on first draw (the
// stylesheet has loaded by then). Only colours change, not what is plotted.
let THEME = null;
function chartTheme() {
  if (THEME) return THEME;
  const css = getComputedStyle(document.documentElement);
  const v = (name, fallback) => (css.getPropertyValue(name).trim() || fallback);
  // P8 s2: chart-specific tokens, falling back to the general ones
  THEME = {
    bg: v('--chart-bg', v('--panel-solid', '#0e1424')),
    grid: v('--chart-grid', v('--line', 'rgba(148,163,184,.16)')),
    text: v('--chart-text', v('--text-soft', '#b4c0d3')),
    muted: v('--chart-text', v('--muted', '#8592a8')),
    blue: v('--chart-blue', v('--blue', '#4c8dff')),
    green: v('--chart-green', v('--green', '#2fd47a')),
    red: v('--chart-red', '#ff5a3c'),
    amber: v('--chart-amber', v('--amber', '#c98a4b')),
    purple: v('--purple', '#a78bfa'),
    font: '12px "IBM Plex Sans", "Segoe UI", system-ui, sans-serif',  /* V6 8.6: chart text 12px */
  };
  return THEME;
}

function chartFrame(id, title) {
  const canvas = $(id);
  if (!canvas) return null;
  const T = chartTheme();
  // Draw at the canvas's on-screen size so 12px text stays 12px when the
  // chart box is wider or narrower than the 380x150 default.
  const cssW = Math.round(canvas.clientWidth), cssH = Math.round(canvas.clientHeight);
  const dpr = window.devicePixelRatio || 1;
  const ctx = canvas.getContext('2d');
  let w = canvas.width, h = canvas.height;
  if (cssW > 0 && cssH > 0) {
    if (canvas.width !== Math.round(cssW * dpr)) canvas.width = Math.round(cssW * dpr);
    if (canvas.height !== Math.round(cssH * dpr)) canvas.height = Math.round(cssH * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    w = cssW; h = cssH;
  } else {
    ctx.setTransform(1, 0, 0, 1, 0, 0);
  }
  ctx.clearRect(0, 0, w, h);
  ctx.fillStyle = T.bg;
  ctx.fillRect(0, 0, w, h);
  ctx.strokeStyle = T.grid;
  ctx.lineWidth = 1;
  for (let i = 1; i < 4; i++) {
    const y = (h - 26) * (i / 4) + 10;
    ctx.beginPath(); ctx.moveTo(30, y); ctx.lineTo(w - 8, y); ctx.stroke();
  }
  // V6 8.6: an x-axis line, so bars visibly stand on it
  ctx.globalAlpha = 0.55;
  ctx.strokeStyle = T.text;
  ctx.beginPath(); ctx.moveTo(30, h - 26 + 0.5); ctx.lineTo(w - 8, h - 26 + 0.5); ctx.stroke();
  ctx.globalAlpha = 1;
  ctx.fillStyle = chartTheme().muted;
  ctx.font = chartTheme().font;
  ctx.textAlign = 'left';
  ctx.fillText(title, 30, 15);
  // plotTop leaves room for a value label above the tallest bar (12px text)
  return { ctx, w, h, plotBottom: h - 26, plotTop: 38, plotLeft: 30, plotRight: w - 8 };
}

function drawHistogram(hist) {
  const f = chartFrame('chart-hist', 'pixels per \u03c3 bin');
  if (!f || !hist || !hist.counts || !hist.counts.length) return;
  const { ctx, plotBottom, plotTop, plotLeft, plotRight } = f;
  const counts = hist.counts;
  const max = Math.max(...counts) || 1;
  const bw = (plotRight - plotLeft) / counts.length;
  counts.forEach((c, i) => {
    const x = plotLeft + i * bw;
    const hgt = (plotBottom - plotTop) * (c / max);
    const centre = hist.edges[i] + (hist.edges[i + 1] - hist.edges[i]) / 2;
    ctx.fillStyle = Math.abs(centre) > (hist.threshold || 6) ? chartTheme().red : chartTheme().blue;
    ctx.globalAlpha = Math.abs(centre) > (hist.threshold || 6) ? 0.9 : 0.6;
    ctx.fillRect(x + 0.5, plotBottom - hgt, Math.max(1, bw - 1), hgt);
  });
  ctx.globalAlpha = 1;
  ctx.fillStyle = chartTheme().muted;
  ctx.font = chartTheme().font;
  ctx.textAlign = 'center';
  const last = counts.length - 1;
  ctx.fillText(`${hist.edges[0]}\u03c3`, plotLeft + bw / 2, plotBottom + 13);
  ctx.fillText('0', plotLeft + (last / 2) * bw + bw / 2, plotBottom + 13);
  ctx.textAlign = 'right';  // keep the end label inside the canvas
  ctx.fillText(`${hist.edges[last]}\u03c3`, plotRight, plotBottom + 13);
}

function drawBars(id, labels, values, colour, unit) {
  const f = chartFrame(id, unit || '');
  if (!f) return;
  if (!values || !values.length) {
    f.ctx.fillStyle = chartTheme().muted;
    f.ctx.font = chartTheme().font;
    f.ctx.textAlign = 'center';
    f.ctx.fillText('no data yet', f.w / 2, f.h / 2);
    return;
  }
  const { ctx, plotBottom, plotTop, plotLeft, plotRight } = f;
  const max = Math.max(...values, 1e-9);
  const slotW = (plotRight - plotLeft) / values.length;
  const barW = Math.min(48, Math.max(8, slotW - 10));
  values.forEach((v, i) => {
    const hgt = (plotBottom - plotTop) * (v / max);
    const cx = plotLeft + i * slotW + slotW / 2;
    const bx = cx - barW / 2;
    ctx.fillStyle = colour;
    ctx.globalAlpha = 0.85;
    ctx.fillRect(bx, plotBottom - hgt, barW, hgt);
    ctx.globalAlpha = 1;
    ctx.fillStyle = chartTheme().text;
    ctx.font = chartTheme().font;
    ctx.textAlign = 'center';
    ctx.fillText(String(labels[i]), cx, plotBottom + 13);
    ctx.fillText(Number(v).toFixed(v < 10 ? 2 : 0), cx, plotBottom - hgt - 4);
  });
}

function drawRecoveryChart(grid) {
  const wrap = $('chart-recovery-wrap');
  const diag = $('diag-charts');
  const hasGrid = Boolean(grid && grid.length);
  if (wrap) wrap.classList.toggle('hidden', !hasGrid);
  if (diag) diag.classList.toggle('has-3', !hasGrid);
  if (!hasGrid) return;
  const mean = grid.reduce((a, g) => a + (g.recovery || 0), 0) / grid.length;
  chartLabel('chart-recovery', `Injection recovery: ${grid.length} cells, mean ${Math.round(mean * 100)}% ` +
    'of planted sources recovered; recovery rises with SNR. Open the Recovery window for the table.');
  const f = chartFrame('chart-recovery', 'recovered % vs SNR');
  if (!f) return;
  const { ctx, plotBottom, plotTop, plotLeft, plotRight } = f;
  const snrs = [...new Set(grid.map((g) => g.snr))].sort((a, b) => a - b);
  const mus = [...new Set(grid.map((g) => g.mu))].sort((a, b) => a - b);
  const colours = [chartTheme().blue, chartTheme().green, chartTheme().amber, chartTheme().red];
  mus.forEach((mu, k) => {
    ctx.strokeStyle = colours[k % colours.length];
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    snrs.forEach((snr, i) => {
      const cell = grid.find((g) => g.snr === snr && g.mu === mu);
      const v = cell ? cell.recovery : 0;
      const x = plotLeft + (plotRight - plotLeft) * (i / Math.max(1, snrs.length - 1));
      const y = plotBottom - (plotBottom - plotTop) * v;
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();
    ctx.fillStyle = colours[k % colours.length];
    ctx.font = chartTheme().font;
    ctx.textAlign = 'left';
    ctx.fillText(`\u03bc${mu}\u2033`, plotLeft + 2 + k * 34, plotTop + 8);
  });
  ctx.fillStyle = chartTheme().muted;
  ctx.font = chartTheme().font;
  ctx.textAlign = 'center';
  snrs.forEach((snr, i) => {
    const x = plotLeft + (plotRight - plotLeft) * (i / Math.max(1, snrs.length - 1));
    ctx.fillText(String(snr), x, plotBottom + 13);
  });
}

function chartMessage(f, text) {
  f.ctx.fillStyle = chartTheme().muted;
  f.ctx.font = chartTheme().font;
  f.ctx.textAlign = 'center';
  f.ctx.fillText(text, f.w / 2, f.h / 2);
}

function scaler(lo, hi, a, b) {
  const span = hi - lo || 1;
  return (v) => a + (b - a) * ((v - lo) / span);
}

// W6: Gaia + AllWISE photometry and the SPHEREx aperture spectrum, log-log.
function drawSed(sed, canvasId = 'chart-sed') {
  const f = chartFrame(canvasId, 'flux density (mJy) vs λ (µm), log-log');
  if (!f) return;
  const cat = (sed && sed.points) || [];
  const sph = ((sed && sed.spherex) || []).filter((p) => p.mjy > 0);
  const all = cat.concat(sph).filter((p) => p.mjy > 0 && p.lam_um > 0);
  if (!all.length) { chartMessage(f, sed && sed.extended ? 'extended target: no single counterpart' : 'no photometry'); return; }
  const lx = all.map((p) => Math.log10(p.lam_um)), ly = all.map((p) => Math.log10(p.mjy));
  const X = scaler(Math.min(...lx) - 0.05, Math.max(...lx) + 0.05, f.plotLeft + 4, f.plotRight - 4);
  const Y = scaler(Math.min(...ly) - 0.2, Math.max(...ly) + 0.2, f.plotBottom, f.plotTop);
  const { ctx } = f;
  sph.forEach((p) => {
    ctx.fillStyle = chartTheme().purple;
    ctx.beginPath(); ctx.arc(X(Math.log10(p.lam_um)), Y(Math.log10(p.mjy)), 2.2, 0, Math.PI * 2); ctx.fill();
  });
  cat.forEach((p) => {
    if (!(p.mjy > 0)) return;
    const x = X(Math.log10(p.lam_um)), y = Y(Math.log10(p.mjy));
    ctx.fillStyle = p.band.startsWith('Gaia') ? chartTheme().blue : chartTheme().green;
    ctx.fillRect(x - 3, y - 3, 6, 6);
    ctx.font = chartTheme().font;
    ctx.textAlign = 'center';
    ctx.fillText(p.band.replace('Gaia ', ''), x, y - 6);
  });
  ctx.fillStyle = chartTheme().muted;
  ctx.font = chartTheme().font;
  ctx.textAlign = 'left';
  ctx.fillText('■ Gaia  ■ AllWISE  ● SPHEREx', f.plotLeft, f.plotBottom + 13);
}

// N1/N4: the target's WISE light curve, 2010-2024, with the SPHEREx epochs.
function drawLightCurve(history, epochs) {
  const f = chartFrame('chart-neowise', 'W1 / W2 visit means (mag), 2010–2024');
  if (!f) return;
  const nw = (history && history.target) || {};
  const visits = (nw && nw.visits) || [];
  if (!visits.length) {
    chartMessage(f, history && history.available
      ? 'NEOWISE query completed; no matching visits'
      : 'NEOWISE history unavailable or not refreshed');
    return;
  }
  const mags = [];
  visits.forEach((v) => { ['w1', 'w2'].forEach((b) => { if (v[b] != null) mags.push(v[b]); }); });
  const years = visits.map((v) => v.year).concat((epochs || []).map((e) => e.year).filter(Boolean));
  const X = scaler(Math.min(...years) - 0.3, Math.max(...years) + 0.3, f.plotLeft + 4, f.plotRight - 4);
  const Y = scaler(Math.max(...mags) + 0.1, Math.min(...mags) - 0.1, f.plotBottom, f.plotTop);  // bright up
  const { ctx } = f;
  (epochs || []).forEach((e) => {
    if (!e.year) return;
    ctx.strokeStyle = chartTheme().purple;
    ctx.globalAlpha = 0.5;
    ctx.setLineDash([2, 2]);
    ctx.beginPath(); ctx.moveTo(X(e.year), f.plotTop); ctx.lineTo(X(e.year), f.plotBottom); ctx.stroke();
  });
  ctx.setLineDash([]);
  ctx.globalAlpha = 1;
  [['w1', chartTheme().blue], ['w2', chartTheme().red]].forEach(([b, colour]) => {
    ctx.strokeStyle = colour; ctx.fillStyle = colour; ctx.lineWidth = 1;
    visits.forEach((v) => {
      if (v[b] == null) return;
      const x = X(v.year), y = Y(v[b]), e = v[b + '_err'] || 0;
      ctx.beginPath(); ctx.moveTo(x, Y(v[b] - e)); ctx.lineTo(x, Y(v[b] + e)); ctx.stroke();
      ctx.beginPath(); ctx.arc(x, y, 2.2, 0, Math.PI * 2); ctx.fill();
    });
  });
  ctx.fillStyle = chartTheme().muted;
  ctx.font = chartTheme().font;
  ctx.textAlign = 'left';
  const x0 = Math.min(...visits.map((v) => v.year)), x1 = Math.max(...visits.map((v) => v.year));
  ctx.fillText(`${x0.toFixed(0)}`, f.plotLeft, f.plotBottom + 13);
  ctx.textAlign = 'right';
  ctx.fillText(`${x1.toFixed(0)} · ● W1 ● W2 · dashed = SPHEREx`, f.plotRight, f.plotBottom + 13);
}

// NEOWISE/SED notes as label | value rows; the text of every note is unchanged.
// A ": " only splits when the part before it is a short label (W1, NEOWISE,
// Stored NEOWISE history), so a sentence that happens to contain ": " stays whole.
function notesTable(notes) {
  const row = (note) => {
    const pre = note.match(/^(W1 trend|WISE motion) (.*)$/s);
    if (pre) return `<tr><th>${fmt.escape(pre[1])}</th><td>${fmt.escape(pre[2])}</td></tr>`;
    const at = note.indexOf(': ');
    if (at > 0 && at <= 32) {
      return `<tr><th>${fmt.escape(note.slice(0, at))}</th><td>${fmt.escape(note.slice(at + 2))}</td></tr>`;
    }
    return `<tr><td colspan="2" class="kv-full">${fmt.escape(note)}</td></tr>`;
  };
  return `<table class="kv-table notes-table"><tbody>${notes.map(row).join('')}</tbody></table>`;
}

function renderHistory(data) {
  const nw = data.neowise || {};
  const sed = data.sed || {};
  const visits = (nw.target && nw.target.visits) || [];
  const hasSed = (sed.points || []).concat(sed.spherex || [])
    .some((p) => p.mjy > 0 && p.lam_um > 0);
  const hasNw = visits.length > 0;
  const hasWiseComp = (sed.wise_comparison || []).length > 0;

  const secHistory = $('sec-history');
  const historyCharts = $('history-charts');
  const sedWrap = $('chart-sed-wrap');
  const nwWrap = $('chart-neowise-wrap');
  if (sedWrap) sedWrap.classList.toggle('hidden', !hasSed);
  if (nwWrap) nwWrap.classList.toggle('hidden', !hasNw);
  if (historyCharts) historyCharts.classList.toggle('hidden', !hasSed && !hasNw);
  if (secHistory) secHistory.classList.toggle('hidden', !hasSed && !hasNw && !hasWiseComp);

  if (hasSed) drawSed(sed);
  if (hasNw) drawLightCurve(nw, data.epochs);
  if (hasSed) chartLabel('chart-sed', sedSummary(sed));
  if (hasNw) {
    const yrs = visits.map((v) => v.year).filter(Number.isFinite);
    chartLabel('chart-neowise', `Infrared light curve: ${visits.length} AllWISE/NEOWISE visits` +
      (yrs.length ? ` from ${Math.min(...yrs).toFixed(0)} to ${Math.max(...yrs).toFixed(0)}` : '') +
      '. Dashed lines mark the SPHEREx visits. The notes below give the numbers.');
  }

  const notes = [];
  const queriedAt = nw.generated_utc
    ? `; last queried ${formatTimestamp(nw.generated_utc)}`
    : '';
  if (hasNw || (nw.available && visits.length === 0)) {
    notes.push(hasNw
      ? `Stored NEOWISE history: ${visits.length} visits${queriedAt}` +
        (data.source === 'live' ? '; this live SPHEREx fetch did not refresh it.' : '.')
      : `NEOWISE query completed; no matching visits were returned${queriedAt}.`);
  }
  (sed.wise_comparison || []).forEach((c) => {
    notes.push(`${c.band}: SPHEREx ${c.spherex_mjy} mJy vs AllWISE ${c.wise_mjy} mJy ` +
      `(ratio ${c.ratio}, Δ ${c.delta_mag > 0 ? '+' : ''}${c.delta_mag} mag over ${c.years_between ?? '?'} yr)`);
  });
  const s = nw.target && nw.target.summary;
  if (s && s.n_visits) {
    const w1 = s.w1 || {}, w2 = s.w2 || {};
    notes.push(`NEOWISE: ${s.n_visits} visits · W1 amp ${w1.amplitude ?? '--'} (χ²ᵣ ${w1.chi2_red ?? '--'}) ` +
      `· W2 amp ${w2.amplitude ?? '--'} (χ²ᵣ ${w2.chi2_red ?? '--'}) · ${s.variable ? 'VARIABLE' : 'stable'}`);
    if (w1.trend_mag_per_yr != null) notes.push(`W1 trend ${w1.trend_mag_per_yr} ± ${w1.trend_err} mag/yr`);
    if (s.pm_total_masyr != null) {
      notes.push(`WISE motion ${fmt.num(s.pm_total_masyr / 1000, 3)} ± ${fmt.num(s.pm_err_masyr / 1000, 3)}″/yr` +
        (s.pm_significant ? ' (significant)' : ''));
    }
  }
  if (sed.note && hasWiseComp) notes.push(sed.note);
  $('history-out').innerHTML = notes.length ? notesTable(notes) : '';

  const movers = data.expected_movers || [];
  const tbody = $('movers-body');
  if (!movers.length) {
    tbody.innerHTML = '<tr><td colspan="6" class="empty">No catalogued star moves ≥ 1 map pixel between the first and last epoch</td></tr>';
    return;
  }
  tbody.innerHTML = movers.map((m) => `<tr>
      <td>${m.is_target ? '<b>target</b>' : fmt.escape(m.cat)}${m.name ? ' · ' + fmt.escape(m.name) : ''}</td>
      <td>${fmt.num(m.pm_masyr / 1000, 2)}</td>
      <td>${fmt.num(m.displacement_arcsec, 1)}${m.resolvable ? '' : ' <span class="obj-note">&lt; PSF</span>'}</td>
      <td>${m.mag != null ? fmt.num(m.mag, 1) : '—'}</td>
      <td>${m.detected ? `yes · ${fmt.escape(m.det_kind)} ${m.det_snr}σ` : 'not seen'}</td>
      <td>${fmt.num(m.ra, 4)}, ${fmt.num(m.dec, 4)}</td>
    </tr>`).join('');
}

function renderCharts(data) {
  drawHistogram(data.histogram);

  const labels = [];
  const sigmas = [];
  (data.epoch_pairs || []).forEach((p) => {
    labels.push(p.pair);
    sigmas.push(p.sigma_a * 1000);
  });
  drawBars('chart-noise', labels, sigmas, chartTheme().blue, '\u03c3 \u00d7 10\u207b\u00b3 MJy/sr');
  drawBars('chart-pairs',
           (data.epoch_pairs || []).map((p) => p.pair),
           (data.epoch_pairs || []).map((p) => p.n_detections),
           chartTheme().green, 'detections per pair');
  drawRecoveryChart(state.recovery);

  // Text alternatives for the canvas charts (WCAG 1.1.1).
  const h = data.histogram;
  if (h && h.counts && h.counts.length) {
    const total = h.counts.reduce((a, b) => a + b, 0);
    const beyond = h.counts.reduce((a, c, i) => {
      const centre = h.edges[i] + (h.edges[i + 1] - h.edges[i]) / 2;
      return a + (Math.abs(centre) > (h.threshold || 6) ? c : 0);
    }, 0);
    chartLabel('chart-hist', `Significance histogram: ${total} pixels from ${h.edges[0]} to ` +
      `${h.edges[h.edges.length - 1]} sigma; ${beyond} pixels lie beyond the ` +
      `${h.threshold || 6} sigma detection threshold (shown in red).`);
  } else {
    chartLabel('chart-hist', 'Significance histogram: no data.');
  }
  const pairs = data.epoch_pairs || [];
  chartLabel('chart-noise', pairs.length
    ? `Noise per epoch pair: ${pairs.map((p) => `${p.pair} ${(p.sigma_a * 1000).toFixed(1)}`).join(', ')} (thousandths of MJy/sr).`
    : 'Noise per epoch: no data.');
  chartLabel('chart-pairs', pairs.length
    ? `Detections per epoch pair: ${pairs.map((p) => `${p.pair} ${p.n_detections}`).join(', ')}.`
    : 'Detections per epoch pair: no data.');
}

// ============================================================================
// V6 presentation layer (SPHEREX-LENS_V6_REDESIGN_SPEC v6.1)
// Presentation only: no data is read, changed, filtered or fetched here.
// ============================================================================
function initV6Presentation() {
  v6KpiSelection();
  v6ChipScroller($('coverage-row'), $('coverage-chips'));
  v6QuickFields();
  v6MapPalette();
  v6Dock();
  v6Logo();
  v6Intro();
}

const V6_REDUCED_MOTION = window.matchMedia
  ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };

// KPI cards: selectable like a radio group. Selection is visual only (spec 8.1).
function v6KpiSelection() {
  const cards = [...document.querySelectorAll('.cards .card')];
  if (!cards.length) return;
  const select = (card) => cards.forEach((c) => c.setAttribute('aria-pressed', String(c === card)));
  cards.forEach((card) => {
    card.tabIndex = 0;
    card.setAttribute('role', 'button');
    card.addEventListener('click', (e) => {
      if (e.target.closest('.gloss-term')) return; // glossary term keeps its own job
      select(card);
    });
    card.addEventListener('keydown', (e) => {
      if (e.target !== card) return;
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(card); }
    });
  });
  select($('card-unknown')?.closest('.card') || cards[0]);
}

// Horizontal chip row: hidden scrollbar, right-edge fade, nudge arrow,
// drag to scroll. Only shows its scroll affordances when the chips overflow.
function v6ChipScroller(row, list) {
  if (!row || !list || row.dataset.v6Scroller) return;
  row.dataset.v6Scroller = 'on';
  row.classList.add('v6-scroller');
  const next = document.createElement('button');
  next.type = 'button';
  next.className = 'chip-scroll-next';
  next.setAttribute('aria-label', 'Show more chips');
  next.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="9 6 15 12 9 18"/></svg>';
  row.appendChild(next);
  let nudged = false;
  const update = () => {
    const over = list.scrollWidth > list.clientWidth + 2;
    const atEnd = list.scrollLeft + list.clientWidth >= list.scrollWidth - 2;
    row.classList.toggle('is-overflow', over);
    row.classList.toggle('at-end', !over || atEnd);
    if (over && !nudged) { nudged = true; row.classList.add('nudge-once'); }
  };
  next.addEventListener('click', () => {
    list.scrollBy({ left: list.clientWidth * 0.6, behavior: V6_REDUCED_MOTION.matches ? 'auto' : 'smooth' });
  });
  list.addEventListener('scroll', update, { passive: true });
  if (window.ResizeObserver) new ResizeObserver(update).observe(list);
  new MutationObserver(update).observe(list, { childList: true, subtree: true });
  let drag = null;
  list.addEventListener('pointerdown', (e) => {
    if (e.pointerType !== 'mouse' || e.button !== 0) return;
    drag = { x: e.clientX, left: list.scrollLeft };
  });
  window.addEventListener('pointermove', (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x;
    if (Math.abs(dx) > 4) list.classList.add('dragging');
    if (list.classList.contains('dragging')) list.scrollLeft = drag.left - dx;
  });
  window.addEventListener('pointerup', () => {
    if (!drag) return;
    drag = null;
    setTimeout(() => list.classList.remove('dragging'), 0);
  });
  // A drag must not also click the chip under the pointer.
  list.addEventListener('click', (e) => {
    if (list.classList.contains('dragging')) { e.preventDefault(); e.stopPropagation(); }
  }, true);
  update();
}

// Quick fields: a chip per #target-select option (same values, same labels).
// A click sets the select and fires its own change event, so no new data path exists.
function v6QuickFields() {
  const sel = $('target-select');
  const panel = document.querySelector('.map-col');
  const bar = panel && panel.querySelector(':scope > .panel-bar');
  if (!sel || !bar) return;
  const wrap = document.createElement('div');
  wrap.className = 'quick-fields';
  wrap.hidden = true;
  wrap.innerHTML = '<span class="quick-fields-title" id="quick-fields-title">Quick fields</span>' +
    '<div class="quick-fields-list" role="group" aria-labelledby="quick-fields-title"></div>';
  bar.after(wrap);
  const list = wrap.querySelector('.quick-fields-list');
  const sync = () => {
    list.querySelectorAll('.quick-field').forEach((b) =>
      b.setAttribute('aria-pressed', String(b.dataset.quickField === sel.value)));
  };
  const build = () => {
    const opts = [...sel.options].filter((o) => o.value && !o.disabled);
    wrap.hidden = opts.length < 2;
    list.innerHTML = opts.map((o) =>
      `<button type="button" class="quick-field" data-quick-field="${fmt.escape(o.value)}" aria-pressed="false">` +
      `${fmt.escape(o.textContent)}</button>`).join('');
    sync();
  };
  list.addEventListener('click', (e) => {
    const b = e.target.closest('.quick-field');
    if (!b || sel.disabled || sel.value === b.dataset.quickField) return;
    sel.value = b.dataset.quickField;
    sel.dispatchEvent(new Event('change', { bubbles: true }));
    sync();
  });
  sel.addEventListener('change', sync);
  new MutationObserver(build).observe(sel, { childList: true });
  // The app also sets the field without a change event (start-up, share links);
  // it retitles the page on every load, so follow the title.
  const title = document.querySelector('title');
  if (title) new MutationObserver(sync).observe(title, { childList: true, characterData: true, subtree: true });
  build();
  v6ChipScroller(wrap, list);
}

// ---- V6 P4: briefing voices (same string, split into styled nodes) ----
function v6SetHeadline(el, text) {
  el.textContent = '';
  const m = /^(\d+)( .* )(human look)$/.exec(text);
  if (!m) { el.textContent = text; return; }
  const num = document.createElement('span');
  num.className = 'bh-num';
  num.textContent = m[1];
  const look = document.createElement('em');
  look.className = 'bh-look';
  look.textContent = m[3];
  el.append(num, document.createTextNode(m[2]), look);
}

// Counts and the baseline in bold; the text itself is not changed.
function v6SetSummary(el, text) {
  el.textContent = '';
  const re = /\d+(?= (?:days|infrared|possible|unmatched|normally|moving|variable|known))/g;
  let last = 0;
  let m;
  while ((m = re.exec(text))) {
    if (m.index > last) el.appendChild(document.createTextNode(text.slice(last, m.index)));
    const b = document.createElement('b');
    b.textContent = m[0];
    el.appendChild(b);
    last = m.index + m[0].length;
  }
  if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
}

// ---- V6 P4: map mark colours from the verdict tokens. The map sits on the dark
// media well in both themes, so the dark values are read (spec 6). ----
const V6_MARK = { ring: '#FFE9A8', gold: '#F7D774' };
function v6MapPalette() {
  const probe = document.createElement('span');
  probe.setAttribute('data-theme', 'dark');
  probe.hidden = true;
  document.body.appendChild(probe);
  const css = getComputedStyle(probe);
  const v = (name, fallback) => css.getPropertyValue(name).trim() || fallback;
  DET_COLORS.dipole = v('--v-mover', DET_COLORS.dipole);
  DET_COLORS.monopole = v('--v-static', DET_COLORS.monopole);
  DET_COLORS.monopole_negative = v('--v-variable', DET_COLORS.monopole_negative);
  ASTEROID_COLORS.KNOWN_ASTEROID = v('--v-knownast', ASTEROID_COLORS.KNOWN_ASTEROID);
  ASTEROID_COLORS.POSSIBLE_UNKNOWN_ASTEROID = v('--v-newast', ASTEROID_COLORS.POSSIBLE_UNKNOWN_ASTEROID);
  V6_MARK.ring = v('--mark-ring', V6_MARK.ring);
  V6_MARK.gold = v('--v-candidate', V6_MARK.gold);
  probe.remove();
}

// Selected mark: gold ring plus two fading echo rings (r+5, r+11).
function v6DrawSelectedMark(ctx, cx, cy, r) {
  ctx.save();
  ctx.strokeStyle = V6_MARK.ring;
  ctx.lineWidth = 1.3;
  ctx.shadowColor = V6_MARK.gold;
  ctx.shadowBlur = 3;
  ctx.beginPath(); ctx.arc(cx, cy, r + 2, 0, Math.PI * 2); ctx.stroke();
  ctx.shadowBlur = 0;
  ctx.strokeStyle = V6_MARK.gold;
  ctx.lineWidth = 1;
  ctx.globalAlpha = 0.4;
  ctx.beginPath(); ctx.arc(cx, cy, r + 5, 0, Math.PI * 2); ctx.stroke();
  ctx.globalAlpha = 0.16;
  ctx.beginPath(); ctx.arc(cx, cy, r + 11, 0, Math.PI * 2); ctx.stroke();
  ctx.restore();
}

// ---- V6 P4: Public bottom dock. Pages reuse the existing panels:
// "sky" = briefing + viewer + strip, "triage" = the inspector, the rest = the
// workbench panels via switchWorkbenchTab. ----
const V6_ICON = (d) => `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;
const V6_PAGES = [
  ['sky', 'Sky Viewer', V6_ICON('<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2"/><line x1="12" y1="2" x2="12" y2="6"/><line x1="12" y1="18" x2="12" y2="22"/><line x1="2" y1="12" x2="6" y2="12"/><line x1="18" y1="12" x2="22" y2="12"/>')],
  ['triage', 'Triage Inspector', V6_ICON('<circle cx="11" cy="11" r="6.5"/><line x1="20" y1="20" x2="15.8" y2="15.8"/>')],
  ['detections', 'Detections & Pairs', V6_ICON('<rect x="4" y="4" width="6" height="6" rx="1"/><rect x="14" y="4" width="6" height="6" rx="1"/><rect x="4" y="14" width="6" height="6" rx="1"/><rect x="14" y="14" width="6" height="6" rx="1"/>')],
  ['diagnostics', 'Diagnostics', V6_ICON('<line x1="5" y1="20" x2="5" y2="12"/><line x1="12" y1="20" x2="12" y2="5"/><line x1="19" y1="20" x2="19" y2="9"/>')],
  ['history', 'History & SED', V6_ICON('<polyline points="3 17 9 11 13 15 21 7"/>')],
  ['catalogue', 'Movers & Catalogue', V6_ICON('<path d="M4 5h16M4 12h16M4 19h10"/>')],
  ['provenance', 'Sources & Provenance', V6_ICON('<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/>')],
];
let v6SwitchingPage = false;

function v6SetPage(page, opts = {}) {
  const known = V6_PAGES.some(([id]) => id === page);
  if (!known) return;
  document.body.dataset.v6page = page;
  document.querySelectorAll('.v6-dock-item').forEach((b) => {
    if (b.dataset.v6Page === page) b.setAttribute('aria-current', 'page');
    else b.removeAttribute('aria-current');
  });
  if (page !== 'sky' && page !== 'triage' && m3State.activeTab !== page) {
    v6SwitchingPage = true;
    try { switchWorkbenchTab(page); } finally { v6SwitchingPage = false; }
  }
  // The map canvas sizes itself on resize; it was hidden while another page showed.
  if (page === 'sky') requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
  if (opts.scroll !== false) window.scrollTo({ top: 0, behavior: 'auto' });
}

// Called from switchWorkbenchTab: in Public mode a workbench tab is a dock page.
function v6OnWorkbenchTab(name) {
  if (!document.body.dataset.v6page) return; // dock not built yet
  if (v6SwitchingPage || document.body.dataset.uimode !== 'public') return;
  v6SetPage(name, { scroll: false });
}

function v6Dock() {
  const host = document.querySelector('.app-main');
  if (!host) return;
  const nav = document.createElement('nav');
  nav.className = 'v6-dock public-only';
  nav.setAttribute('aria-label', 'Pages');
  nav.innerHTML = V6_PAGES.map(([id, label, icon]) =>
    `<button type="button" class="v6-dock-item" data-v6-page="${id}">${icon}<span>${label}</span></button>`).join('');
  host.appendChild(nav);
  nav.addEventListener('click', (e) => {
    const b = e.target.closest('.v6-dock-item');
    if (b) v6SetPage(b.dataset.v6Page);
  });
  // The rail's Sky item returns to the sky page.
  $('rail-workbench')?.addEventListener('click', () => {
    if (document.body.dataset.uimode === 'public') v6SetPage('sky', { scroll: false });
  });
  v6SetPage('sky', { scroll: false });
  // Gold count badges, read from numbers the page already shows (no new data):
  // Triage = the headline's 'need a human look' count, Detections = the Detections card.
  const badge = (page) => {
    const btn = nav.querySelector(`[data-v6-page="${page}"]`);
    let b = btn && btn.querySelector('.v6-dock-badge');
    if (btn && !b) { b = document.createElement('span'); b.className = 'v6-dock-badge'; b.setAttribute('aria-hidden', 'true'); btn.appendChild(b); }
    return b;
  };
  const sync = () => {
    const look = document.querySelector('#briefing-headline .bh-num')?.textContent.trim() || '';
    const total = $('card-total')?.textContent.trim() || '';
    const t = badge('triage'), d = badge('detections');
    if (t) t.textContent = /^\d+$/.test(look) && look !== '0' ? look : '';
    if (d) d.textContent = /^\d+$/.test(total) && total !== '0' ? total : '';
  };
  ['briefing-headline', 'card-total'].forEach((id) => { const el = $(id); if (el) new MutationObserver(sync).observe(el, { childList: true, characterData: true, subtree: true }); });
  sync();
}

// ---- V6 P7: focus goes back to the control that opened a dialog (spec 10) ----
function v6ReturnFocus(el) {
  const opener = el._opener;
  el._opener = null;
  if (opener && opener !== document.body && document.contains(opener) && typeof opener.focus === 'function') {
    opener.focus({ preventScroll: true });
  }
}

// ============================================================================
// V6 P8: intro and sphere logo (purely visual; drop this section to remove it).
// Blue-to-violet-to-lilac sphere with speckle dots, halo, echo rings while the
// intro plays, and a gold dot on the current field. No data is read except the
// loaded field's RA/Dec (to turn the dot) and the field count (caption).
// ============================================================================
const V6_INTRO_KEY = 'spx-intro-seen';
const v6Sphere = (() => {
  // Port of the draft v6.1 globe: spectral dots (blue top to lilac bottom), a white
  // Milky Way band, a lift glow, intro echo rings and the 102-colour scan line.
  const TAU = Math.PI * 2;
  const rad = (d) => d * Math.PI / 180;
  const vec = (ra, dec) => [Math.cos(rad(dec)) * Math.cos(rad(ra)), Math.sin(rad(dec)), Math.cos(rad(dec)) * Math.sin(rad(ra))];
  const P = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < 1700; i++) {
    const y = 1 - (i / 1699) * 2, r = Math.sqrt(1 - y * y), t = golden * i;
    P.push({ v: [Math.cos(t) * r, y, Math.sin(t) * r], s: 0.9, mw: 0 });
  }
  // Milky Way band around the galactic pole (RA 192.86, Dec 27.13)
  const n = vec(192.86, 27.13);
  let u = [n[1], -n[0], 0]; const ul = Math.hypot(...u); u = u.map((a) => a / ul);
  const w = [n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0]];
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const gauss = () => Math.sqrt(-2 * Math.log(rnd() + 1e-9)) * Math.cos(2 * Math.PI * rnd());
  for (let i = 0; i < 1100; i++) {
    const th = rnd() * TAU, off = gauss() * 0.09;
    let v = [0, 1, 2].map((k) => Math.cos(th) * u[k] + Math.sin(th) * w[k] + off * n[k]);
    const l = Math.hypot(...v); v = v.map((a) => a / l);
    P.push({ v, s: 0.6 + rnd() * 0.9, mw: 1 });
  }
  const SPEC = ['#2B3FE0', '#4A3CF0', '#7A4CFF', '#A06BF2', '#C79DFF', '#E8D8FF'].map((h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)));
  const spec = (t) => { t = Math.max(0, Math.min(0.9999, t)) * (SPEC.length - 1); const i = Math.floor(t), f = t - i, a = SPEC[i], b = SPEC[i + 1]; return [0, 1, 2].map((k) => a[k] + (b[k] - a[k]) * f); };
  P.forEach((p) => { p.al = Math.atan2(p.v[0], p.v[2]); p.c = spec((p.v[1] + 1) / 2); });
  const SCAN_AT = 0.32, YAW0 = 1.2;

  // o: { scale, cyFrac, rings, yaw, pitch, scan (0..1, default 1), field ({ra,dec} for the gold dot) }
  function draw(canvas, o) {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const W = canvas.clientWidth, H = canvas.clientHeight;
    if (!W || !H) return;
    if (canvas.width !== Math.round(W * dpr)) canvas.width = Math.round(W * dpr);
    if (canvas.height !== Math.round(H * dpr)) canvas.height = Math.round(H * dpr);
    const g = canvas.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    const light = document.documentElement.dataset.theme === 'light';
    const cx = W / 2, cy = H * (o.cyFrac || 0.5), r = Math.min(W, H) * (o.scale || 0.34);
    const yaw = o.yaw ?? YAW0, pitch = o.pitch ?? 0.3, scan = o.scan ?? 1, R = scan * TAU;
    const sc = Math.min(1, 0.2 + scan * 0.8);
    const cyw = Math.cos(yaw), syw = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const proj = (v) => { const x1 = v[0] * cyw - v[2] * syw, z1 = v[0] * syw + v[2] * cyw; return [x1, v[1] * cp - z1 * sp, v[1] * sp + z1 * cp]; };
    // halo
    const hk = light ? 0.5 : 1;
    const halo = g.createRadialGradient(cx, cy, r * 0.82, cx, cy, r * 1.5);
    halo.addColorStop(0, `rgba(139,92,246,${0.62 * sc * hk})`);
    halo.addColorStop(0.35, `rgba(99,70,230,${0.26 * sc * hk})`);
    halo.addColorStop(1, 'rgba(99,70,230,0)');
    g.fillStyle = halo; g.beginPath(); g.arc(cx, cy, r * 1.5, 0, TAU); g.fill();
    // echo rings (intro only)
    if (o.rings) {
      const ink = light ? '91,43,199' : '209,184,255', fade = o.rings * sc;
      g.lineWidth = 1;
      [[1.45, 0.2, -1.55], [1.2, 0.15, -1.3], [0.92, 0.1, -1.1]].forEach(([ew, eh, off]) => {
        g.strokeStyle = `rgba(${ink},${(light ? 0.32 : 0.2) * fade})`;
        g.beginPath(); g.ellipse(cx, cy + r * off, r * ew, r * eh, 0, 0, TAU); g.stroke();
      });
      [[2.3, 0.42], [1.85, 0.33], [1.5, 0.26]].forEach(([ew, eh]) => {
        g.strokeStyle = `rgba(${ink},${(light ? 0.26 : 0.16) * fade})`;
        g.beginPath(); g.ellipse(cx, cy + r * 1.12, r * ew, r * eh, 0, 0, TAU); g.stroke();
      });
    }
    // body: blue (top) to violet to lilac (bottom), with a lift glow at the bottom
    const body = g.createLinearGradient(cx, cy - r, cx, cy + r);
    body.addColorStop(0, `rgba(24,36,170,${0.95 * sc})`);
    body.addColorStop(0.42, `rgba(52,50,225,${0.92 * sc})`);
    body.addColorStop(0.72, `rgba(122,84,238,${0.9 * sc})`);
    body.addColorStop(1, `rgba(214,196,255,${0.95 * sc})`);
    g.fillStyle = body; g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.fill();
    const lift = g.createRadialGradient(cx, cy + r * 0.95, 0, cx, cy + r * 0.95, r * 0.8);
    lift.addColorStop(0, `rgba(240,230,255,${0.55 * sc})`); lift.addColorStop(1, 'rgba(240,230,255,0)');
    g.save(); g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.clip(); g.fillStyle = lift; g.fillRect(cx - r, cy, r * 2, r); g.restore();
    g.strokeStyle = `rgba(200,170,255,${0.35 * sc})`; g.lineWidth = 1; g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.stroke();
    // dots
    const k = Math.max(r / 260, 0.62);
    for (const p of P) {
      const [x, y, z] = proj(p.v);
      const d = (((p.al - YAW0 - SCAN_AT) % TAU) + TAU) % TAU;
      const painted = scan >= 1 || R >= d, front = z > 0;
      let a = front ? 0.35 + 0.65 * z : 0.07 + 0.06 * (1 + z);
      let col;
      if (painted) {
        const fresh = scan >= 1 ? 0 : Math.max(0, 1 - (R - d) * 0.55);
        const base = p.mw ? [244, 238, 255] : p.c, mix = p.mw ? 0.25 : 0.45;
        col = base.map((c, kk) => (c * mix + 246 * (1 - mix)) * (1 - fresh) + p.c[kk] * fresh);
        a *= p.mw ? 0.8 : 0.7; a = Math.min(1, a + fresh * 0.8);
      } else { col = [170, 160, 220]; a *= 0.3; }
      const s = p.s * (p.mw ? 0.8 : 1.1) * (front ? 1 + z * 0.6 : 0.7) * k;
      g.fillStyle = `rgba(${col[0] | 0},${col[1] | 0},${col[2] | 0},${a})`;
      g.fillRect(cx + x * r - s / 2, cy - y * r - s / 2, s * 1.4 + 0.4, s * 1.4 + 0.4);
    }
    // the scan line: 102 coloured segments, one per SPHEREx band
    if (scan > 0 && scan < 1) {
      const pv = (v) => [v[0], v[1] * cp - v[2] * sp, v[1] * sp + v[2] * cp];
      g.lineWidth = Math.max(3, r / 60); g.lineCap = 'butt'; g.shadowBlur = r / 14;
      for (let i = 0; i < 102; i++) {
        const l0 = -Math.PI / 2 + Math.PI * i / 102, l1 = -Math.PI / 2 + Math.PI * (i + 0.8) / 102;
        const A = pv([Math.cos(l0) * Math.sin(SCAN_AT), Math.sin(l0), Math.cos(l0) * Math.cos(SCAN_AT)]);
        const B = pv([Math.cos(l1) * Math.sin(SCAN_AT), Math.sin(l1), Math.cos(l1) * Math.cos(SCAN_AT)]);
        const c = spec(i / 101), al = A[2] > 0 ? 0.95 : 0.18;
        g.strokeStyle = `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${al})`; g.shadowColor = g.strokeStyle;
        g.beginPath(); g.moveTo(cx + A[0] * r, cy - A[1] * r); g.lineTo(cx + B[0] * r, cy - B[1] * r); g.stroke();
      }
      g.shadowBlur = 0;
    }
    // gold dot on the current field (logo only; the intro passes no field)
    if (o.field) {
      const [x, y, z] = proj(vec(o.field.ra, o.field.dec));
      if (z > 0) {
        const px = cx + x * r, py = cy - y * r;
        g.fillStyle = 'rgba(247,215,116,.3)'; g.beginPath(); g.arc(px, py, Math.max(5, r * 0.2), 0, TAU); g.fill();
        g.fillStyle = '#F7D774'; g.beginPath(); g.arc(px, py, Math.max(2.4, r * 0.09), 0, TAU); g.fill();
      }
    }
  }
  // yaw/pitch that bring a field to the front (same maths as the draft's focus())
  function faceField(f, from) {
    if (!f) return { yaw: YAW0, pitch: 0.3 };
    const v = vec(f.ra, f.dec);
    let yaw = Math.atan2(v[0], v[2]);
    if (Number.isFinite(from)) { while (yaw - from > Math.PI) yaw -= TAU; while (yaw - from < -Math.PI) yaw += TAU; }
    return { yaw, pitch: Math.max(-1.2, Math.min(1.2, Math.atan2(v[1], Math.hypot(v[0], v[2])))) };
  }
  return { draw, faceField, YAW0 };
})();

function v6CurrentField() {
  const d = state && state.data;
  return d && Number.isFinite(d.ra) && Number.isFinite(d.dec) ? { ra: d.ra, dec: d.dec } : null;
}

// Rail logo: a small sphere, redrawn when the field or theme changes.
function v6Logo() {
  const brand = document.querySelector('.rail-brand');
  if (!brand) return;
  const c = document.createElement('canvas');
  c.className = 'v6-logo';
  c.setAttribute('role', 'img');
  c.setAttribute('aria-label', 'SPHERExLens');
  brand.prepend(c);
  // The globe keeps its own yaw/pitch so a new field makes it turn, not jump,
  // until the gold dot of that field faces the viewer (as in the draft).
  const start = v6Sphere.faceField(v6CurrentField());
  let yaw = start.yaw, pitch = start.pitch, anim = 0, fieldKey = '';
  const paint = () => v6Sphere.draw(c, { scale: V6_LOGO_SCALE, field: v6CurrentField(), yaw, pitch });
  const turn = () => {
    const f = v6CurrentField();
    const key = f ? `${f.ra},${f.dec}` : '';
    if (key === fieldKey) { paint(); return; }
    fieldKey = key;
    cancelAnimationFrame(anim);
    const target = v6Sphere.faceField(f, yaw);
    if (!f || V6_REDUCED_MOTION.matches) { yaw = target.yaw; pitch = target.pitch; paint(); return; }
    const step = () => {
      yaw += (target.yaw - yaw) * 0.07;
      pitch += (target.pitch - pitch) * 0.07;
      const done = Math.abs(target.yaw - yaw) < 0.002 && Math.abs(target.pitch - pitch) < 0.002;
      if (done) { yaw = target.yaw; pitch = target.pitch; }
      paint();
      if (!done) anim = requestAnimationFrame(step);
    };
    anim = requestAnimationFrame(step);
  };
  fieldKey = (() => { const f = v6CurrentField(); return f ? `${f.ra},${f.dec}` : ''; })();
  paint();
  // The title changes when a field is chosen; the coordinates arrive a moment later
  // with the new data, so the headline and RA readout are watched too.
  const watch = new MutationObserver(() => requestAnimationFrame(turn));
  [document.querySelector('title'), $('briefing-headline'), $('kv-ra')].forEach((el) => {
    if (el) watch.observe(el, { childList: true, characterData: true, subtree: true });
  });
  new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
}

const V6_LOGO_SCALE = 0.36; // sphere radius / logo canvas size (canvas 88px, sphere 64px)
// Intro look (owner's "SPHEREx Lens" prototype): a see-through celestial sphere whose
// dots take the infrared rainbow by latitude, painted by a 102-band scanner. The rail
// logo keeps v6Sphere's look; only the intro uses this renderer. Same geometry as
// v6Sphere at scale 0.3 / cyFrac 0.43, so the fly-to-logo maths in v6EndIntro holds.
const v6IntroSky = (() => {
  const TAU = Math.PI * 2, SCAN_AT = 0.32, YAW0 = 1.2;
  const rad = (d) => d * Math.PI / 180;
  const vec = (ra, dec) => [Math.cos(rad(dec)) * Math.cos(rad(ra)), Math.sin(rad(dec)), Math.cos(rad(dec)) * Math.sin(rad(ra))];
  const SPEC = ['#6B5BFF', '#3E8BFF', '#33D1E6', '#7CF29A', '#FFE45C', '#FF9F43', '#FF5A5F', '#C2185B']
    .map((h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)));
  const spec = (t) => { t = Math.max(0, Math.min(0.9999, t)) * (SPEC.length - 1); const i = Math.floor(t), f = t - i, a = SPEC[i], b = SPEC[i + 1]; return [0, 1, 2].map((k) => a[k] + (b[k] - a[k]) * f); };
  const P = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < 1700; i++) {
    const y = 1 - (i / 1699) * 2, r = Math.sqrt(1 - y * y), t = golden * i;
    P.push({ v: [Math.cos(t) * r, y, Math.sin(t) * r], s: 0.9, mw: 0 });
  }
  const n = vec(192.86, 27.13);
  let u = [n[1], -n[0], 0]; const ul = Math.hypot(...u); u = u.map((a) => a / ul);
  const w = [n[1] * u[2] - n[2] * u[1], n[2] * u[0] - n[0] * u[2], n[0] * u[1] - n[1] * u[0]];
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const gauss = () => Math.sqrt(-2 * Math.log(rnd() + 1e-9)) * Math.cos(TAU * rnd());
  for (let i = 0; i < 1100; i++) {
    const th = rnd() * TAU, off = gauss() * 0.09;
    let v = [0, 1, 2].map((k) => Math.cos(th) * u[k] + Math.sin(th) * w[k] + off * n[k]);
    const l = Math.hypot(...v); v = v.map((a) => a / l);
    P.push({ v, s: 0.6 + rnd() * 0.9, mw: 1 });
  }
  P.forEach((p) => { p.al = Math.atan2(p.v[0], p.v[2]); p.c = spec((p.v[1] + 1) / 2); });
  return function draw(canvas, o) {
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const W = canvas.clientWidth, H = canvas.clientHeight;
    if (!W || !H) return;
    if (canvas.width !== Math.round(W * dpr)) canvas.width = Math.round(W * dpr);
    if (canvas.height !== Math.round(H * dpr)) canvas.height = Math.round(H * dpr);
    const g = canvas.getContext('2d');
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, W, H);
    const cx = W / 2, cy = H * 0.43, r = Math.min(W, H) * 0.3;
    const yaw = o.yaw ?? YAW0, pitch = o.pitch ?? 0.3, scan = o.scan ?? 1, R = scan * TAU;
    const cyw = Math.cos(yaw), syw = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const proj = (v) => { const x1 = v[0] * cyw - v[2] * syw, z1 = v[0] * syw + v[2] * cyw; return [x1, v[1] * cp - z1 * sp, v[1] * sp + z1 * cp]; };
    // a faint atmosphere and the sphere's edge
    const halo = g.createRadialGradient(cx, cy, r * 0.7, cx, cy, r * 1.35);
    halo.addColorStop(0, 'rgba(107,91,255,0.10)'); halo.addColorStop(1, 'rgba(107,91,255,0)');
    g.fillStyle = halo; g.beginPath(); g.arc(cx, cy, r * 1.35, 0, TAU); g.fill();
    g.strokeStyle = 'rgba(222,229,250,0.10)'; g.lineWidth = 1; g.beginPath(); g.arc(cx, cy, r, 0, TAU); g.stroke();
    // the sky: unscanned dots are grey, scanned ones glow in their band colour, then settle
    for (const p of P) {
      const [x, y, z] = proj(p.v);
      const d = (((p.al - YAW0 - SCAN_AT) % TAU) + TAU) % TAU;
      const painted = scan >= 1 || R >= d, front = z > 0;
      let a = front ? 0.35 + 0.65 * z : 0.07 + 0.06 * (1 + z), col;
      if (painted) {
        const fresh = scan >= 1 ? 0 : Math.max(0, 1 - (R - d) * 0.55);
        const base = p.mw ? [236, 239, 248] : p.c, mix = p.mw ? 0.3 : 0.82;
        col = base.map((c, k) => (c * mix + 236 * (1 - mix)) * (1 - fresh) + p.c[k] * fresh);
        a *= p.mw ? 0.85 : 0.75; a = Math.min(1, a + fresh * 0.8);
      } else { col = [150, 160, 200]; a *= 0.35; }
      const s = p.s * (p.mw ? 0.8 : 1.1) * (front ? 1 + z * 0.6 : 0.7) * (r / 260);
      g.fillStyle = `rgba(${col[0] | 0},${col[1] | 0},${col[2] | 0},${a})`;
      g.fillRect(cx + x * r - s / 2, cy - y * r - s / 2, s * 1.4 + 0.4, s * 1.4 + 0.4);
    }
    // the scanner: 102 coloured segments along the leading meridian, one per SPHEREx band
    if (scan > 0 && scan < 1) {
      const pv = (v) => [v[0], v[1] * cp - v[2] * sp, v[1] * sp + v[2] * cp];
      g.lineWidth = Math.max(3, r / 60); g.lineCap = 'butt'; g.shadowBlur = r / 14;
      for (let i = 0; i < 102; i++) {
        const l0 = -Math.PI / 2 + Math.PI * i / 102, l1 = -Math.PI / 2 + Math.PI * (i + 0.8) / 102;
        const A = pv([Math.cos(l0) * Math.sin(SCAN_AT), Math.sin(l0), Math.cos(l0) * Math.cos(SCAN_AT)]);
        const B = pv([Math.cos(l1) * Math.sin(SCAN_AT), Math.sin(l1), Math.cos(l1) * Math.cos(SCAN_AT)]);
        const c = spec(i / 101);
        g.strokeStyle = `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${A[2] > 0 ? 0.95 : 0.18})`; g.shadowColor = g.strokeStyle;
        g.beginPath(); g.moveTo(cx + A[0] * r, cy - A[1] * r); g.lineTo(cx + B[0] * r, cy - B[1] * r); g.stroke();
      }
      g.shadowBlur = 0;
    }
  };
})();

let v6IntroRun = 0;
function v6PlayIntro() {
  const run = ++v6IntroRun;
  const reduce = V6_REDUCED_MOTION.matches;
  const opener = document.activeElement;
  let ov = $('v6-intro');
  if (!ov) {
    ov = document.createElement('div');
    ov.id = 'v6-intro';
    ov.className = 'v6-intro';
    ov.innerHTML = '<canvas class="v6-intro-sphere" aria-hidden="true"></canvas>' +
      '<button type="button" class="btn btn-ghost v6-intro-skip">Skip intro</button>' +
      '<div class="v6-intro-caps" aria-live="polite">' +
      '<p class="v6-cap">Every six months, SPHEREx photographs the entire sky.</p>' +
      '<p class="v6-cap">In 102 colours of infrared light.</p>' +
      '<p class="v6-cap">SPHERExLens shows you what changed.<small class="v6-cap-count"></small></p></div>';
    document.body.appendChild(ov);
    ov.querySelector('.v6-intro-skip').addEventListener('click', () => v6EndIntro());
  }
  ov.hidden = false;
  ov.classList.remove('leaving');
  ov.querySelector('canvas').style.transform = '';
  document.body.classList.add('v6-intro-on');
  ov._opener = opener;
  const caps = [...ov.querySelectorAll('.v6-cap')];
  const canvas = ov.querySelector('canvas');
  // The field count comes from the loaded target list when the last caption shows.
  const fillCount = () => {
    const n = [...($('target-select')?.options || [])].filter((o) => o.value && !o.disabled).length;
    ov.querySelector('.v6-cap-count').textContent = n > 1 ? `${n} patches of sky, compared photo against photo.` : '';
  };
  ov.querySelector('.v6-intro-skip').focus({ preventScroll: true });
  if (reduce) {
    // No motion: one still frame with the last caption until the visitor continues.
    fillCount();
    caps.forEach((c, i) => c.classList.toggle('show', i === caps.length - 1));
    v6IntroSky(canvas, { ...v6Sphere.faceField(v6CurrentField()) });
    return;
  }
  const t0 = performance.now();
  const T = { c1: 0.4, c2: 2.4, c3: 4.5, end: 7.4 };
  const step = (now) => {
    if (run !== v6IntroRun) return;
    const t = (now - t0) / 1000;
    caps[0].classList.toggle('show', t > T.c1 && t < T.c2 - 0.3);
    caps[1].classList.toggle('show', t > T.c2 && t < T.c3 - 0.3);
    if (t > T.c3 && !caps[2].classList.contains('show')) fillCount();
    caps[2].classList.toggle('show', t > T.c3);
    const scan = Math.max(0, Math.min(1, (t - 0.9) / 4.1));
    const y0 = v6Sphere.YAW0 + Math.PI * 2;
    let yaw = v6Sphere.YAW0 + scan * Math.PI * 2, pitch = 0.3;
    if (scan >= 1) {
      const face = v6Sphere.faceField(v6CurrentField(), y0);
      const e0 = Math.min(1, Math.max(0, (t - 5.0) / 1.6)), e = e0 * e0 * (3 - 2 * e0);
      yaw = y0 + e * (face.yaw - y0); pitch = 0.3 + e * (face.pitch - 0.3);
    }
    v6IntroSky(canvas, { yaw, pitch, scan });
    if (t < T.end) requestAnimationFrame(step); else v6EndIntro();
  };
  requestAnimationFrame(step);
}

// End of the intro: the sphere flies into the rail logo slot, then the page shows (spec P8, draft v6.1).
function v6EndIntro() {
  v6IntroRun++;
  const ov = $('v6-intro');
  if (!ov || ov.hidden || ov.classList.contains('leaving')) return;
  try { localStorage.setItem(V6_INTRO_KEY, '1'); } catch (e) { /* private mode */ }
  const back = ov._opener;
  ov._opener = null;
  const canvas = ov.querySelector('canvas');
  const finish = () => {
    ov.hidden = true;
    ov.classList.remove('leaving');
    canvas.style.transform = '';
    canvas.style.transformOrigin = '';
    document.body.classList.remove('v6-intro-on');
    if (back && back !== document.body && document.contains(back)) back.focus({ preventScroll: true });
  };
  const logo = document.querySelector('.rail-brand .v6-logo');
  const lr = logo ? logo.getBoundingClientRect() : null;
  const W = canvas.clientWidth, H = canvas.clientHeight;
  if (V6_REDUCED_MOTION.matches || !lr || !lr.width || !W || !H) { finish(); return; }
  // Same geometry as the intro draw: centre (W/2, 0.43H), radius 0.3*min(W,H); logo radius V6_LOGO_SCALE*size.
  const cx = W / 2, cy = H * 0.43, r = Math.min(W, H) * 0.3;
  const s = (Math.min(lr.width, lr.height) * V6_LOGO_SCALE) / r;
  const dx = lr.left + lr.width / 2 - cx, dy = lr.top + lr.height / 2 - cy;
  canvas.style.transformOrigin = `${cx}px ${cy}px`;
  ov.classList.add('leaving');
  requestAnimationFrame(() => { canvas.style.transform = `translate(${dx}px, ${dy}px) scale(${s})`; });
  setTimeout(finish, 950);
}

function v6Intro() {
  // "Replay intro" in the more menu
  const list = document.querySelector('#more-menu .more-menu-list');
  if (list) {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'more-menu-item';
    b.textContent = 'Replay intro';
    b.addEventListener('click', () => { $('more-menu')?.removeAttribute('open'); v6PlayIntro(); });
    list.prepend(b);
  }
  document.addEventListener('keydown', (e) => {
    const ov = $('v6-intro');
    if (!ov || ov.hidden) return;
    if (['Escape', 'Enter', ' '].includes(e.key)) { e.preventDefault(); e.stopImmediatePropagation(); v6EndIntro(); }
  }, true);
  // Plays on every page load, as in the draft; never under reduced motion, never in a shared deep link.
  const deepLink = /[?&](target|ra|dec)=/.test(window.location.search);
  if (!V6_REDUCED_MOTION.matches && !deepLink) v6PlayIntro();
}

// Runs after every declaration above; init() resumes only after this script ends.
initV6Presentation();
