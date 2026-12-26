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
    load_failures: {
      log_file: 'C:/ComfyUI/logs/comfyui.log',
      log_mtime: '2026-01-01T09:00:00+00:00',
      items: [
        { name: 'GitNode', source: 'git', reason: "No module named 'foo'" },
        { name: 'ManualOlder', source: 'manager-registry', reason: 'broken import' },
      ],
    },
    duplicates: {
      groups: [{
        folders: [
          { name: 'GitNode', source: 'git', repository: 'https://github.com/example/other', version: 'v1.0.0', commit: 'aaaaaaa' },
          { name: 'ManualOlder', source: 'manager-registry', repository: 'https://github.com/example/gitnode', version: '1.0.0', commit: '' },
        ],
        match_on: [
          { type: 'pack', value: 'gitnode', name: 'Git Node' },
          { type: 'repo', value: 'https://github.com/example/gitnode' },
        ],
      }],
    },
    disabled: { counts: { total: 0, also_active: 0, only: 0 }, items: [] },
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
  let reloads = 0;
  const location = { origin: 'http://127.0.0.1:8765', pathname: '/', hash: '', reload() { reloads += 1; } };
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
    ctx, state, els, alerts, document,
    reloadCount: () => reloads,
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

test('changes tab labels folders moved to disabled as not removed', () => {
  const { state, els, run } = loadApp(async () => jsonRes({}));
  state.data = sampleData();
  state.data.disabled = {
    counts: { total: 3, also_active: 0, only: 3 },
    items: [
      { name: 'OldNode.disabled', base_name: 'OldNode', kind: 'suffix' },
      { name: 'Moved', base_name: 'Moved', kind: 'disabled-dir' },
      { name: 'ExtraMoved', base_name: 'ExtraMoved', kind: 'disabled-dir' },
    ],
  };
  state.data.changes = {
    previous_generated_at: '2026-01-01T09:00:00+00:00',
    new_nodes: [],
    removed_nodes: ['OldNode', 'Moved', 'ReallyGone'],
    disabled_nodes: ['ExtraMoved'],
    git_status_changes: [], registry_changes: [], version_state_changes: [], dirty_changes: [],
  };
  run('renderChanges()');
  const html = els.get('#changes-body').innerHTML;
  assert.match(html, /Moved to disabled/);
  assert.match(html, /→ <strong>Moved<\/strong> moved to disabled \(still on disk; see the Disabled tab\)/);
  assert.match(html, /→ <strong>OldNode<\/strong> moved to disabled/);
  assert.match(html, /→ <strong>ExtraMoved<\/strong> moved to disabled/);
  assert.match(html, /Removed nodes <span class="chip-count">1<\/span>.*ReallyGone/);
  assert.doesNotMatch(html, /change-removed">− (Moved|OldNode|ExtraMoved)/);
});

test('git errors show clear labels and next steps', () => {
  const { state, run } = loadApp(async () => jsonRes({}));
  state.data = sampleData();
  const base = state.data.git.items[0];
  const missing = {
    ...base, name: 'DeadNode', status: 'error',
    error: "fatal: repository 'https://github.com/r-vage/ComfyUI_SmartLLM/' not found",
    error_kind: '',
  };
  state.data.git.items = [missing];
  let row = run('gitRow(state.data.git.items[0])');
  assert.match(row, /badge red"[^>]*>Remote not found</);
  assert.doesNotMatch(row, />Check failed</);
  let detail = run('gitDetail(state.data.git.items[0])');
  assert.match(detail, /<strong>Remote not found\.<\/strong> The repository may be removed, renamed or private\./);
  assert.match(detail, /search GitHub for the pack name or author/);
  assert.match(detail, /remote set-url origin/);
  assert.match(detail, /Git error:<\/strong> <code>fatal: repository/);

  for (const [kind, label, cls, step] of [
    ['auth', 'Access denied', 'red', /Sign in to git on this computer/],
    ['network', 'Network error', 'amber', /Check your internet connection, VPN, proxy and DNS/],
    ['local', 'Local git error', 'red', /check that its \.git folder is intact/],
    ['unknown', 'Check failed', 'red', /Read the git error below/],
  ]) {
    state.data.git.items = [{ ...base, status: 'error', error: 'some error', error_kind: kind }];
    row = run('gitRow(state.data.git.items[0])');
    assert.match(row, new RegExp(`badge ${cls}"[^>]*>${label}<`));
    detail = run('gitDetail(state.data.git.items[0])');
    assert.match(detail, step);
  }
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

test('load failures and duplicates tabs render rows, counts and search', () => {
  const { state, els, run } = loadApp(async () => jsonRes({}));
  state.data = sampleData();
  run('renderMeta(state.data)');
  assert.equal(els.get('#tab-count-load-failures').textContent, 2);
  assert.equal(els.get('#tab-count-duplicates').textContent, 1);

  run('renderLoadFailures()');
  let html = els.get('#load-failures-body').innerHTML;
  assert.match(html, /GitNode/);
  assert.match(html, /No module named/);
  assert.match(html, /data-open-source="manager"/);
  assert.match(html, /ComfyUI Manager/);
  assert.match(els.get('#load-failures-note').innerHTML, /comfyui\.log/);
  assert.equal(els.get('#load-failures-count').textContent, 'Showing 2 of 2 failed nodes.');
  state.loadFailuresQuery = 'zzz';
  run('renderLoadFailures()');
  assert.match(els.get('#load-failures-body').innerHTML, /No load failures match the search/);
  state.loadFailuresQuery = 'broken';
  run('renderLoadFailures()');
  assert.match(els.get('#load-failures-body').innerHTML, /ManualOlder/);
  assert.doesNotMatch(els.get('#load-failures-body').innerHTML, /GitNode/);

  run('renderDuplicates()');
  html = els.get('#duplicates-body').innerHTML;
  assert.match(html, /GitNode/);
  assert.match(html, /ManualOlder/);
  assert.match(html, /Same pack id: gitnode/);
  assert.match(html, /Same repository/);
  // The repository column shows the shared repository, not the first folder's own URL.
  assert.match(html, /github\.com\/example\/gitnode/);
  assert.doesNotMatch(html, /github\.com\/example\/other/);
  assert.equal(els.get('#duplicates-count').textContent, 'Showing 1 of 1 duplicate group (2 folders).');
  state.duplicatesQuery = 'zzz';
  run('renderDuplicates()');
  assert.match(els.get('#duplicates-body').innerHTML, /No duplicate groups match the search/);

  run('setTab("load-failures")');
  assert.equal(state.tab, 'load-failures');
  run('setTab("duplicates")');
  assert.equal(state.tab, 'duplicates');

  // Older saved checks have no load_failures or duplicates data.
  delete state.data.load_failures;
  delete state.data.duplicates;
  run('renderMeta(state.data)');
  run('renderLoadFailures()');
  run('renderDuplicates()');
  assert.equal(els.get('#tab-count-load-failures').textContent, '–');
  assert.equal(els.get('#tab-count-duplicates').textContent, '–');
  assert.match(els.get('#load-failures-note').innerHTML, /No load-failure data/);
  assert.match(els.get('#duplicates-body').innerHTML, /No duplicate data/);
});

test('edit overlap badge and file names show on git and manager rows', () => {
  const { state, run } = loadApp(async () => jsonRes({}));
  state.data = sampleData();
  state.data.git.items[0].edit_overlap = { files: ['nodes.py', 'extra.py'], total: 2 };
  state.data.manual.items[0].edit_overlap = { files: ['nodes.py', 'a.py', 'b.py', 'c.py'], total: 5 };

  let git = run('gitRow(state.data.git.items[0])');
  assert.match(git, /edit overlap/);
  assert.match(git, /nodes\.py, extra\.py/);
  assert.match(git, /The update changes 2 files that you edited locally/);
  assert.match(run('gitDetail(state.data.git.items[0])'), /Update touches your local edits \(2\)/);

  const mgr = run('manualRow(state.data.manual.items[0])');
  assert.match(mgr, /edit overlap/);
  assert.match(mgr, /nodes\.py, a\.py, b\.py \+2 more/);
  assert.match(run('manualDetail(state.data.manual.items[0])'), /Update touches your local edits \(5\)/);

  const all = run('allRow(state.data.git.items[0], "git")');
  assert.match(all, /edit overlap/);
  assert.match(all, /nodes\.py, extra\.py/);

  state.data.git.items[0].edit_overlap = { files: [], total: 0 };
  git = run('gitRow(state.data.git.items[0])');
  assert.doesNotMatch(git, /edit overlap/);
});

test('registry status badges show on git and manual rows and in detail', () => {
  const { state, run } = loadApp(async () => jsonRes({}));
  state.data = sampleData();
  state.data.git.items[0].registry_status = {
    pack_status: 'NodeStatusActive', latest_version: '2.0.0',
    latest_status: 'NodeVersionStatusFlagged', latest_deprecated: false,
    installed_version: '2.0.0', installed_status: 'NodeVersionStatusFlagged', installed_deprecated: false,
  };
  const git = run('gitRow(state.data.git.items[0])');
  assert.match(git, /mini-badge danger"[^>]*>flagged version/);
  assert.match(git, /The Comfy Registry marks your installed version 2\.0\.0 as flagged/);
  const detail = run('gitDetail(state.data.git.items[0])');
  assert.match(detail, /Comfy Registry status/);
  assert.match(detail, /ComfyUI Manager does not install flagged versions/);

  state.data.manual.items[0].registry_status = {
    pack_status: 'NodeStatusActive', latest_version: '1.2.0',
    latest_status: 'NodeVersionStatusFlagged', latest_deprecated: false,
    installed_version: '1.0.0', installed_status: 'NodeVersionStatusActive', installed_deprecated: false,
  };
  const mrow = run('manualRow(state.data.manual.items[0])');
  assert.match(mrow, /latest flagged/);
  assert.doesNotMatch(mrow, /flagged version/);
  assert.match(run('manualDetail(state.data.manual.items[0])'), /newest version in the Comfy Registry/);

  state.data.manual.items[0].registry_status = {
    pack_status: 'NodeStatusActive', latest_version: '1.2.0',
    latest_status: 'NodeVersionStatusFlagged', latest_deprecated: false,
    installed_version: '1.0.0', installed_status: 'NodeVersionStatusDeleted', installed_deprecated: true,
  };
  const deleted = run('manualRow(state.data.manual.items[0])');
  assert.match(deleted, /deleted version/);
  assert.match(deleted, /latest flagged/);
  assert.doesNotMatch(deleted, /version deprecated/);
  assert.match(run('manualDetail(state.data.manual.items[0])'), /status <strong>Deleted<\/strong>, <strong>deprecated<\/strong>/);

  state.data.manual.items[1].registry_status = {
    pack_status: 'NodeStatusActive', latest_version: '1.0.1',
    latest_status: 'NodeVersionStatusActive', latest_deprecated: true,
    installed_version: '1.0.0', installed_status: 'NodeVersionStatusActive', installed_deprecated: false,
  };
  assert.match(run('manualRow(state.data.manual.items[1])'), /latest deprecated/);

  state.data.git.items[0].registry_status = null;
  assert.doesNotMatch(run('gitRow(state.data.git.items[0])'), /flagged version/);
  assert.doesNotMatch(run('gitDetail(state.data.git.items[0])'), /Comfy Registry status/);
});

test('chips filter by note, local edits and load failures', () => {
  const { state, els, run } = loadApp(async () => jsonRes({}));
  state.data = sampleData();
  state.local = { notes: { GitNode: 'fix', ManualOlder: 'check' }, ignored: [], pins: {} };
  state.data.git.items[0].edit_overlap = { files: ['a.py'], total: 1 };
  state.data.manual.items[0].edit_overlap = { files: ['x.py'], total: 1 };
  run('renderGitChips()');
  const gchips = els.get('#git-chips').innerHTML;
  assert.match(gchips, /data-filter="has-note"[^>]*>Has note <span class="chip-count">1/);
  assert.match(gchips, /data-filter="dirty"[^>]*>Local edits <span class="chip-count">1/);
  assert.match(gchips, /data-filter="load-failed"[^>]*>Load failed <span class="chip-count">1/);
  state.gitFilter = 'has-note';
  assert.equal(run('gitFiltered().length'), 1);
  state.gitFilter = 'load-failed';
  assert.equal(run('gitFiltered().length'), 1);
  state.gitFilter = 'dirty';
  assert.equal(run('gitFiltered().length'), 1);
  state.gitFilter = 'all';

  run('renderManualChips()');
  const mchips = els.get('#manual-chips').innerHTML;
  assert.match(mchips, /data-filter="has-note"[^>]*>Has note <span class="chip-count">1/);
  assert.match(mchips, /data-filter="local-edits"[^>]*>Local edits <span class="chip-count">1/);
  assert.match(mchips, /data-filter="load-failed"[^>]*>Load failed <span class="chip-count">1/);
  state.manualFilter = 'local-edits';
  assert.equal(run('manualFiltered().length'), 1);
  state.manualFilter = 'load-failed';
  assert.equal(run('manualFiltered().length'), 1);
  state.manualFilter = 'all';

  run('renderAllChips()');
  const achips = els.get('#all-chips').innerHTML;
  assert.match(achips, /data-filter="has-note"[^>]*>Has note <span class="chip-count">2/);
  assert.match(achips, /data-filter="local-edits"[^>]*>Local edits <span class="chip-count">2/);
  assert.match(achips, /data-filter="load-failed"[^>]*>Load failed <span class="chip-count">2/);
});

test('disabled tab shows active copies and disabled-only folders', () => {
  const { state, els, run } = loadApp(async () => jsonRes({}));
  state.data = sampleData();
  state.data.disabled = {
    counts: { total: 2, also_active: 1, only: 1 },
    items: [
      {
        name: 'Foo@nightly', base_name: 'Foo', kind: 'disabled-dir',
        path: 'C:/nodes/.disabled/Foo@nightly', version: '0.9.0',
        pack: { id: 'foo', name: 'Foo', version: '1.0', repository: '' },
        active: [{ name: 'GitNode', source: 'git' }], also_active: true,
      },
      {
        name: 'Bar.disabled', base_name: 'Bar', kind: 'suffix',
        path: 'C:/nodes/Bar.disabled', version: '', pack: null,
        active: [], also_active: false,
      },
    ],
  };
  run('renderDisabled()');
  const html = els.get('#disabled-body').innerHTML;
  assert.match(html, /Foo@nightly/);
  assert.match(html, /in the \.disabled folder/);
  assert.match(html, /Also active/);
  assert.match(html, /Disabled only/);
  assert.match(html, /data-open-source="git" data-open-name="GitNode"/);
  assert.match(els.get('#disabled-chips').innerHTML, /data-filter="also-active"[^>]*>Also active <span class="chip-count">1/);
  state.disabledFilter = 'only';
  run('renderDisabled()');
  assert.doesNotMatch(els.get('#disabled-body').innerHTML, /Foo@nightly/);
  assert.match(els.get('#disabled-body').innerHTML, /Bar\.disabled/);
  run('renderMeta(state.data)');
  assert.equal(els.get('#tab-count-disabled').textContent, 2);
  run('setTab("disabled")');
  assert.equal(state.tab, 'disabled');
});

test('detail quick actions show state colours and a 2x2 grid', async () => {
  const serverLocal = { notes: {}, ignored: [], pins: {} };
  const fetchImpl = async (path, opts = {}) => {
    if (path === '/api/local' && opts.method === 'POST') {
      Object.assign(serverLocal, JSON.parse(opts.body));
      return jsonRes(serverLocal);
    }
    if (path === '/api/local') return jsonRes(serverLocal);
    throw new Error('Unexpected fetch: ' + path);
  };

  const { state, run } = loadApp(fetchImpl);
  state.data = sampleData();
  let html = run('manualDetail(state.data.manual.items[0])');
  assert.match(html, /class="quick-actions"/);
  assert.match(html, /class="quick-btn " title="Pin at this version\./);
  assert.match(html, /class="quick-btn copy-pack copy-btn" title="Copy pack name: pack-older"/);
  assert.match(html, /class="quick-btn open-row" title="Open this row in a new tab\."/);
  assert.match(html, /title="Ignore this folder\./);
  assert.doesNotMatch(html, /Action tiles.*Pack|copy-btn.*Latest version/);
  // An unmatched folder keeps the 2x2 shape with a spacer.
  const unmatched = run('manualDetail(state.data.manual.items[1])');
  assert.match(unmatched, /class="quick-spacer"/);
  assert.doesNotMatch(unmatched, /Copy pack name/);

  await run('pinNode("ManualOlder")');
  await run('setIgnored("ManualOlder", true)');
  html = run('manualDetail(state.data.manual.items[0])');
  assert.match(html, /class="quick-btn pinned" title="Pinned at 1\.0\.0\. Remove pin\."[^>]*data-action="unpin:ManualOlder"/);
  assert.match(html, /class="quick-btn ignored" title="Ignored\./);
  assert.match(html, /data-action="unignore:ManualOlder"/);

  state.local.pins.ManualOlder = { commit: '', version: '0.9.0' };
  html = run('manualDetail(state.data.manual.items[0])');
  assert.match(html, /class="quick-btn pinned stale" title="Old pin: 0\.9\.0\./);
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

test('Exit shows a stopped page with Start server, and Start posts /api/start', async () => {
  const calls = [];
  const fetchImpl = async (path, opts = {}) => {
    calls.push((opts.method || 'GET') + ' ' + path);
    if (path === '/api/status') return jsonRes({ stopped: true, running: false, has_data: true });
    if (path === '/api/shutdown') return jsonRes({ stopped: true });
    if (path === '/api/start') return jsonRes({ started: true, stopped: false });
    return jsonRes({});
  };
  const app = loadApp(fetchImpl);
  await app.run('boot()');
  assert.match(app.document.body.innerHTML, /Dashboard server stopped/);
  assert.match(app.document.body.innerHTML, /id="start-server-btn"/);
  await app.run('exitDashboard()');
  assert.ok(calls.includes('POST /api/shutdown'), 'Exit stops the server');
  assert.match(app.document.body.innerHTML, /Start server/);
  await app.run('startDashboard()');
  assert.ok(calls.includes('POST /api/start'), 'Start server button starts the server');
  assert.equal(app.reloadCount(), 1);
});
