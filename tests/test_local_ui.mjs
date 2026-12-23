// UI logic tests for ignore/pin toggles and manual folder pin status.
// Run with: node --test tests/test_local_ui.mjs

import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

const code = fs.readFileSync(new URL('../static/app.js', import.meta.url), 'utf8');
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const jsonRes = (obj) => ({ ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(obj)) });
const clone = (obj) => JSON.parse(JSON.stringify(obj));

function sampleData() {
  return {
    generated_at: '2026-01-01T10:00:00+00:00',
    duration_seconds: 1.2,
    totals: { active_nodes: 3, manager_registry: 0, git: 1, manual: 2 },
    git: {
      counts: { 'update-available': 1 },
      items: [{
        name: 'GitNode', status: 'update-available', dirty: false, registry: null,
        local_head: 'a'.repeat(40), remote_head: 'b'.repeat(40),
        branch: 'main', remote: 'https://github.com/example/gitnode',
        path: 'C:/nodes/GitNode', size_bytes: 10,
      }],
    },
    manual: {
      registry: { pack_count: 2, cache_mtime: null },
      counts: { total: 2 },
      items: [
        {
          name: 'ManualOlder', matched: true, confidence: 'high', version_state: 'older',
          local: { version: '1.0.0', project_name: '' },
          pack: { id: 'pack-older', name: 'Pack Older', version: '1.2.0', repository: '' },
          evidence: ['Folder name matches'], manager_label: {},
          path: 'C:/nodes/ManualOlder', size_bytes: 10,
        },
        {
          name: 'ManualUnmatched', matched: false, confidence: '', version_state: '',
          local: { version: '', project_name: '' }, pack: null,
          evidence: [], manager_label: {},
          path: 'C:/nodes/ManualUnmatched', size_bytes: 10,
        },
      ],
    },
    changes: null,
  };
}

function fakeElement() {
  return {
    textContent: '', innerHTML: '', value: '', disabled: false,
    style: {}, dataset: {},
    classList: { add() {}, remove() {}, toggle() {}, contains() { return false; } },
    setAttribute() {}, addEventListener() {},
    querySelector() { return fakeElement(); }, querySelectorAll() { return []; },
    closest() { return null; }, remove() {},
  };
}

function loadApp(fetchImpl) {
  const els = new Map();
  const alerts = [];
  const document = {
    querySelector(sel) {
      if (!els.has(sel)) els.set(sel, fakeElement());
      return els.get(sel);
    },
    querySelectorAll() { return []; },
    addEventListener() {},
    createElement() { return fakeElement(); },
    body: fakeElement(),
  };
  const location = { origin: 'http://127.0.0.1:8765', pathname: '/', hash: '' };
  const ctx = vm.createContext({
    document,
    window: { addEventListener() {}, confirm() { return true; } },
    location,
    history: { replaceState() {} },
    fetch: fetchImpl,
    alert(msg) { alerts.push(String(msg)); },
    console,
    setTimeout,
    clearTimeout,
  });
  vm.runInContext(code, ctx, { filename: 'static/app.js' });
  const state = vm.runInContext('state', ctx);
  return {
    ctx, state, els, alerts,
    run: (expr) => vm.runInContext(expr, ctx),
  };
}

test('ignore and pin toggles finish saving before the next refresh and reload after it', async () => {
  const serverLocal = { notes: {}, ignored: [], pins: {} };
  const events = [];
  const fetchImpl = async (path, opts = {}) => {
    events.push((opts.method || 'GET') + ' ' + path);
    if (path === '/api/local' && opts.method === 'POST') {
      const patch = JSON.parse(opts.body);
      events.push('save-start');
      await sleep(20);
      Object.assign(serverLocal, patch);
      events.push('save-end');
      return jsonRes(serverLocal);
    }
    if (path === '/api/local') return jsonRes(serverLocal);
    if (path === '/api/refresh') {
      events.push('refresh-start');
      return jsonRes({ running: true, phase: 'starting', done: 0, total: 0 });
    }
    if (path === '/api/status') return jsonRes({ running: false, phase: 'done', has_data: false });
    throw new Error('Unexpected fetch: ' + path);
  };

  const { ctx, state, alerts, run } = loadApp(fetchImpl);
  state.data = sampleData();

  const ignoreSave = run('setIgnored("GitNode", true)');
  const pinSave = run('pinNode("ManualOlder")');
  const refresh = run('startRefresh()');
  await Promise.all([ignoreSave, pinSave, refresh]);
  await sleep(20);

  assert.deepEqual(alerts, []);
  assert.deepEqual(serverLocal.ignored, ['GitNode']);
  assert.deepEqual(serverLocal.pins, { ManualOlder: { commit: '', version: '1.0.0' } });
  const lastSaveEnd = events.lastIndexOf('save-end');
  assert.ok(lastSaveEnd >= 0, 'both toggles save');
  assert.ok(events.indexOf('refresh-start') > lastSaveEnd, 'refresh waits for pending saves');
  assert.ok(events.filter((e) => e === 'save-end').length === 2);
  assert.deepEqual(clone(state.local), serverLocal);

  // Simulate a stale page, then let the next refresh finish and reload saved state.
  state.local = { notes: {}, ignored: [], pins: {} };
  const refreshEvents = [];
  ctx.fetch = async (path, opts = {}) => {
    refreshEvents.push((opts.method || 'GET') + ' ' + path);
    if (path === '/api/status') return jsonRes({ running: false, phase: 'done', has_data: true });
    if (path === '/api/data') return jsonRes(sampleData());
    if (path === '/api/history') return jsonRes({ total_runs: 0, nodes: {}, manual: {}, runs: [], updated: [], manual_changes: [] });
    if (path === '/api/local') return jsonRes(serverLocal);
    throw new Error('Unexpected fetch: ' + path);
  };
  await run('pollStatus()');

  assert.ok(refreshEvents.includes('GET /api/local'));
  assert.deepEqual(clone(state.local), serverLocal);
  assert.equal(run('isIgnored("GitNode")'), true);
  assert.equal(run('pinActive("ManualOlder", state.data.manual.items[0], "manual")'), true);
});

test('changes tab shows version state labels', () => {
  const { state, els, run } = loadApp(async () => jsonRes({}));
  state.data = sampleData();
  state.data.changes = {
    previous_generated_at: '2026-01-01T09:00:00+00:00',
    new_nodes: [], removed_nodes: [], git_status_changes: [], registry_changes: [], dirty_changes: [],
    version_state_changes: [{ name: 'ManualOlder', old: 'older', new: 'same' }],
  };
  run('renderChanges()');
  const html = els.get('#changes-body').innerHTML;
  assert.match(html, /Update available → Same as latest/);
  assert.doesNotMatch(html, /older → same/);
});

test('manual folders show Pinned while pinned and go back to their version status after unpin', async () => {
  const serverLocal = { notes: {}, ignored: [], pins: {} };
  const fetchImpl = async (path, opts = {}) => {
    if (path === '/api/local' && opts.method === 'POST') {
      Object.assign(serverLocal, JSON.parse(opts.body));
      return jsonRes(serverLocal);
    }
    if (path === '/api/local') return jsonRes(serverLocal);
    throw new Error('Unexpected fetch: ' + path);
  };

  const { state, els, alerts, run } = loadApp(fetchImpl);
  state.data = sampleData();

  let older = run('manualRow(state.data.manual.items[0])');
  let unmatched = run('manualRow(state.data.manual.items[1])');
  assert.match(older, /badge amber"[^>]*>Update available</);
  assert.doesNotMatch(older, /badge blue"[^>]*>Pinned</);
  assert.doesNotMatch(unmatched, /badge blue"[^>]*>Pinned</);

  await run('pinNode("ManualOlder")');
  assert.equal(run('manualEffective(state.data.manual.items[0])'), 'pinned');
  older = run('manualRow(state.data.manual.items[0])');
  assert.match(older, /badge blue"[^>]*>Pinned</);
  assert.doesNotMatch(older, /badge amber"[^>]*>Update available</);
  assert.match(run('manualDetail(state.data.manual.items[0])'), /Remove pin/);
  assert.match(run('manualDetail(state.data.manual.items[0])'), /Pinned at 1\.0\.0/);

  await run('pinNode("ManualUnmatched")');
  assert.equal(run('manualEffective(state.data.manual.items[1])'), 'pinned');
  unmatched = run('manualRow(state.data.manual.items[1])');
  assert.match(unmatched, /badge blue"[^>]*>Pinned</);
  assert.match(run('manualDetail(state.data.manual.items[1])'), /Pinned at unknown/);
  assert.equal(run('manualSummary().pinned'), 2);

  run('renderManualChips()');
  assert.match(els.get('#manual-chips').innerHTML, /class="chip pinned-chip has-items" data-filter="pinned"/);

  await run('pinNode("GitNode")');
  run('renderGitChips()');
  assert.match(els.get('#git-chips').innerHTML, /class="chip pinned-chip has-items" data-filter="pinned"/);

  await run('unpinNode("ManualOlder")');
  assert.equal(run('manualEffective(state.data.manual.items[0])'), 'older');
  older = run('manualRow(state.data.manual.items[0])');
  assert.match(older, /badge amber"[^>]*>Update available</);
  assert.doesNotMatch(older, /badge blue"[^>]*>Pinned</);
  assert.doesNotMatch(run('manualDetail(state.data.manual.items[0])'), /Pinned at 1\.0\.0/);

  await run('unpinNode("ManualUnmatched")');
  assert.equal(run('manualEffective(state.data.manual.items[1])'), '');
  unmatched = run('manualRow(state.data.manual.items[1])');
  assert.doesNotMatch(unmatched, /badge blue"[^>]*>Pinned</);
  assert.match(unmatched, /<span class="muted">–<\/span>/);
  assert.equal(run('manualSummary().pinned'), 0);

  run('renderManualChips()');
  assert.doesNotMatch(els.get('#manual-chips').innerHTML, /pinned-chip has-items/);
  assert.deepEqual(alerts, []);
});

test('quick pin and unpin toggles save one after the other', async () => {
  const serverLocal = { notes: {}, ignored: [], pins: {} };
  const fetchImpl = async (path, opts = {}) => {
    if (path === '/api/local' && opts.method === 'POST') {
      await sleep(10);
      Object.assign(serverLocal, JSON.parse(opts.body));
      return jsonRes(serverLocal);
    }
    if (path === '/api/local') return jsonRes(serverLocal);
    throw new Error('Unexpected fetch: ' + path);
  };

  const { state, alerts, run } = loadApp(fetchImpl);
  state.data = sampleData();
  await run('pinNode("ManualOlder")');
  await run('pinNode("ManualUnmatched")');
  assert.deepEqual(Object.keys(serverLocal.pins).sort(), ['ManualOlder', 'ManualUnmatched']);

  await Promise.all([
    run('unpinNode("ManualOlder")'),
    run('unpinNode("ManualUnmatched")'),
  ]);
  assert.deepEqual(serverLocal.pins, {});
  assert.deepEqual(clone(state.local.pins), {});
  assert.equal(run('manualSummary().pinned'), 0);
  assert.deepEqual(alerts, []);
});
