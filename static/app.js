'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

let APP_VERSION = '';

function setAppVersion(version) {
  APP_VERSION = String(version || '').trim();
  const el = $('#app-version');
  if (!el) return;
  el.textContent = APP_VERSION ? `v${APP_VERSION}` : '';
  el.title = APP_VERSION ? `Dashboard version ${APP_VERSION}` : 'Dashboard version';
}

const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[ch]));

const safeUrl = (value) => {
  const s = String(value || '').trim();
  return /^https?:\/\//i.test(s) ? s : '';
};

const GIT_STATUS = {
  'update-available': { label: 'Update available', cls: 'amber' },
  'up-to-date': { label: 'Up to date', cls: 'green' },
  'local-ahead': { label: 'Local commits ahead', cls: 'blue' },
  'pinned': { label: 'Pinned', cls: 'blue' },
  'error': { label: 'Check failed', cls: 'red' },
  'no-remote': { label: 'No remote', cls: 'grey' },
};

const GIT_ERROR_LABEL = {
  'remote-missing': 'Remote not found',
  'auth': 'Access denied',
  'network': 'Network error',
  'local': 'Local git error',
  'unknown': 'Check failed',
};

const GIT_ERROR_INFO = {
  'remote-missing': {
    title: 'Remote not found',
    text: 'The repository may be removed, renamed or private.',
    steps: [
      'Open the Repo ↗ link in this row. If the page shows 404, search GitHub for the pack name or author.',
      'If you find the new repository, point the folder at it: git -C "<folder>" remote set-url origin <new-url>. Or remove the old folder and install the new copy.',
      'If the pack is no longer used, click Ignore or move the folder to disabled.',
      'For a private repository, check that your git account has access.',
    ],
  },
  'auth': {
    title: 'Access denied',
    text: 'The remote exists, but git could not sign in or has no access.',
    steps: [
      'Sign in to git on this computer. Check your SSH key, token or stored credentials.',
      'Confirm that your git account can open the repository in a browser.',
      'For a private repository, ask the owner for access.',
      'Then click Refresh checks.',
    ],
  },
  'network': {
    title: 'Network error',
    text: 'The check could not reach the remote.',
    steps: [
      'Check your internet connection, VPN, proxy and DNS.',
      'Click Refresh checks again in a moment. Other nodes may show the same error while the network is down.',
      'If the remote uses SSH or a local path, check that the server or folder is online.',
    ],
  },
  'local': {
    title: 'Local git error',
    text: 'The check could not read the git data in this folder.',
    steps: [
      'Open the folder and check that its .git folder is intact.',
      'If the folder is broken, repair or reinstall it.',
      'Then click Refresh checks.',
    ],
  },
  'unknown': {
    title: 'Remote check failed',
    text: 'The check could not finish.',
    steps: [
      'Read the git error below.',
      'Open the Repo ↗ link in a browser and check the remote URL and branch.',
      'Then click Refresh checks again.',
    ],
  },
};

function classifyGitError(message) {
  const text = String(message || '').toLowerCase();
  if (!text.trim()) return 'unknown';
  if (/timed out|timeout/.test(text)) return 'network';
  if (/repository not found|repository does not exist|could not be found|not a git repository|does not appear to be a git repository|repository was not found|project not found|remote: not found|returned error: 404/.test(text) ||
      (/repository/.test(text) && /not found/.test(text))) return 'remote-missing';
  if (/authentication failed|permission denied|could not read username|could not read password|terminal prompts disabled|invalid username|invalid password|access denied|not authorized|unauthorized|publickey|host key verification failed|returned error: 401|returned error: 403/.test(text)) return 'auth';
  if (/could not resolve host|name or service not known|temporary failure in name resolution|failed to connect|could not connect|connection refused|connection reset|network is unreachable|no route to host|\bssl\b|\btls\b|gnutls|schannel|proxy|remote end hung up unexpectedly|early eof|rate limit|unable to access|returned error: 429|returned error: 500|returned error: 502|returned error: 503|returned error: 504/.test(text)) return 'network';
  return 'unknown';
}

function gitErrorKind(it) {
  if (Object.prototype.hasOwnProperty.call(GIT_ERROR_LABEL, it.error_kind)) return it.error_kind;
  return classifyGitError(it.error);
}

function gitErrorCallout(it) {
  const kind = gitErrorKind(it);
  const info = GIT_ERROR_INFO[kind] || GIT_ERROR_INFO.unknown;
  const cls = kind === 'network' ? 'amber' : 'red';
  const steps = info.steps.map((s) => `<li>${esc(s)}</li>`).join('');
  return `<div class="callout ${cls}"><strong>${esc(info.title)}.</strong> ${esc(info.text)}<ul class="error-steps">${steps}</ul><p class="error-detail"><strong>Git error:</strong> <code>${esc(it.error || 'Unknown error')}</code></p></div>`;
}

const GIT_FILTERS = [
  ['all', 'All'],
  ['update-available', 'Update available'],
  ['up-to-date', 'Up to date'],
  ['local-ahead', 'Local ahead'],
  ['error', 'Check failed'],
  ['no-remote', 'No remote'],
  ['registry', 'ComfyUI Manager'],
  ['dirty', 'Local edits'],
  ['has-note', 'Has note'],
  ['load-failed', 'Load failed'],
  ['tag-behind', 'Tag behind'],
  ['pinned', 'Pinned'],
  ['ignored', 'Ignored'],
];

const GIT_CHIP_HELP = {
  all: 'Show every git-based node.',
  'update-available': 'Remote has a commit your local folder does not have.',
  'up-to-date': 'Local commit equals the remote branch head.',
  'local-ahead': 'Remote head is already in your history; you have extra local commits.',
  error: 'Git nodes where the check failed. Open a row to see the cause and next steps.',
  'no-remote': 'No origin remote is configured.',
  registry: 'The folder also matches a pack in ComfyUI Manager.',
  dirty: 'The folder has uncommitted changes in tracked files, or the update touches files that you edited locally.',
  'has-note': 'Folders that have a note in your local notes file.',
  'load-failed': 'Folders that the newest ComfyUI log says did not load.',
  'tag-behind': 'The newest version tag on the remote is higher than your local version tag. This can happen when your branch is old or detached.',
  pinned: 'Nodes that you pinned to a version. Update alerts are muted while the node stays at that version.',
  ignored: 'Nodes that you hid from the lists. They are still checked. Use this chip to see them and show them again.',
};

const MANUAL_CHIP_HELP = {
  all: 'Show every manual folder.',
  matched: 'The folder matches a pack in ComfyUI Manager.',
  review: 'A possible match, or the local version needs a manual check.',
  unmatched: 'No matching pack found in ComfyUI Manager.',
  older: 'Local version is older than the latest version in ComfyUI Manager.',
  same: 'Local version equals the latest version in ComfyUI Manager.',
  newer: 'Local version is newer than the latest version in ComfyUI Manager.',
  unknown: 'Matched to a pack, but the local version cannot be read.',
  'has-note': 'Folders that have a note in your local notes file.',
  'local-edits': 'Folders whose newer pack version changes files that you edited locally (edit overlap).',
  'load-failed': 'Folders that the newest ComfyUI log says did not load.',
  pinned: 'Manual folders that you pinned to a version. “Update available” alerts are muted while the version stays the same.',
  ignored: 'Manual folders that you hid from the lists. Use this chip to see them and show them again.',
};

const DISABLED_CHIP_HELP = {
  all: 'Show every disabled folder.',
  'also-active': 'Disabled folders that also have an active copy with the same base name, pack id or repository URL.',
  only: 'Disabled folders with no active copy.',
};

const VERSION_STATE = {
  older: ['amber', 'Update available'],
  pinned: ['blue', 'Pinned'],
  same: ['green', 'Same as latest'],
  newer: ['blue', 'Local newer'],
  'local-version-unknown': ['grey', 'Local version unknown'],
  review: ['grey', 'Check versions'],
  unknown: ['grey', 'No version in ComfyUI Manager'],
};

const ICONS = {
  ai: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 3h11A1.5 1.5 0 0 1 15 4.5v6A1.5 1.5 0 0 1 13.5 12H9l-3 2.5V12H2.5A1.5 1.5 0 0 1 1 10.5v-6A1.5 1.5 0 0 1 2.5 3Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>',
  github: '<svg viewBox="0 0 16 16" aria-hidden="true"><path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>',
  comfy: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="1" y="2" width="5" height="4" rx="1.2" fill="currentColor"/><rect x="10" y="2" width="5" height="4" rx="1.2" fill="none" stroke="currentColor" stroke-width="1.4"/><rect x="5.5" y="10" width="5" height="4" rx="1.2" fill="currentColor" opacity="0.6"/><path d="M6 4h4M3.5 6v2.2h4.2M12.5 6v1.2h-4.2" fill="none" stroke="currentColor" stroke-width="1.2"/></svg>',
  copy: '<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="5" y="5" width="9" height="10" rx="1.6" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M11 5V3.6C11 2.7 10.3 2 9.4 2H3.6C2.7 2 2 2.7 2 3.6v6.8C2 11.3 2.7 12 3.6 12H5" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>',
  registry: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.2 14 4.4v7.2L8 14.8 2 11.6V4.4L8 1.2Z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M2 4.4 8 7.6l6-3.2M8 7.6v7.2" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg>',
  check: '<svg viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="6.5" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="m5 8.2 2.1 2.1L11 6.4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  warn: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.8 14.8 13.6H1.2L8 1.8Z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/><path d="M8 6v3.6M8 11.6v.2" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
  shield: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.5 13.5 4v4.5c0 3-2.3 5.5-5.5 6.5-3.2-1-5.5-3.5-5.5-6.5V4L8 1.5Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M5.5 8.2 7.2 9.9 10.8 6.3" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  folder: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1.5 4.2A1.7 1.7 0 0 1 3.2 2.5h3.1l1.5 1.7h5a1.7 1.7 0 0 1 1.7 1.7v6.4a1.7 1.7 0 0 1-1.7 1.7H3.2a1.7 1.7 0 0 1-1.7-1.7V4.2Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>',
  link: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6.5 9.5 4.8 11.2a2.2 2.2 0 0 1-3.1-3.1l1.7-1.7M9.5 6.5l1.7-1.7a2.2 2.2 0 0 1 3.1 3.1l-1.7 1.7M5.4 10.6l5.2-5.2" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  pin: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M6 2h4l-.6 3.3 2.1 2.2v1H8.6v4.3L8 14l-.6-1.2V8.5H2.5v-1l2.1-2.2L6 2Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg>',
  eye: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1.5 8S4 3.8 8 3.8 14.5 8 14.5 8 12 12.2 8 12.2 1.5 8 1.5 8Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><circle cx="8" cy="8" r="2" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>',
  eyeOff: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1.5 8S4 3.8 8 3.8 14.5 8 14.5 8 12 12.2 8 12.2 1.5 8 1.5 8Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M2.5 2.5l11 11" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>',
  note: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 2.2h10v8.2l-3.4 3.4H3V2.2Z" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/><path d="M5.2 5.5h5.6M5.2 8h3.8" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/></svg>',
};

const shortRepo = (url) => String(url)
  .replace(/^https?:\/\/(www\.)?/i, '')
  .replace(/\.git$/i, '')
  .replace(/\/$/, '');

function tile({ icon, title, sub, href, copy, action, tone, hold }) {
  const inner = `<span class="act-ico">${ICONS[icon] || ''}</span><span class="act-text"><span class="act-title">${esc(title)}</span>${sub ? `<span class="act-sub">${esc(sub)}</span>` : ''}</span>`;
  if (href) return `<a class="action-tile ${tone || ''}" href="${esc(href)}" target="_blank" rel="noopener noreferrer" title="${esc(href)}">${inner}</a>`;
  const aiReview = !!(action && action.startsWith('ai-review:'));
  if (hold && copy) return `<button class="action-tile hold-copy holdable ${tone || ''}" type="button" data-copy="${esc(copy)}" data-hold-update="${esc(hold)}" title="Click to copy, hold 1.5s to run">${inner}<span class="hold-gauge"></span></button>`;
  if (copy) return `<button class="action-tile copy-btn ${tone || ''}" type="button" data-copy="${esc(copy)}" title="Click to copy: ${esc(copy)}">${inner}</button>`;
  if (hold) return `<button class="action-tile hold-update holdable ${tone || ''}" type="button" data-hold-update="${esc(hold)}" title="Hold for 1.5 seconds to run">${inner}<span class="hold-gauge"></span></button>`;
  if (action) return `<button class="action-tile action-btn ${aiReview ? 'ai-review' : ''} ${tone || ''}" type="button" data-action="${esc(action)}" title="${esc(title)}">${inner}</button>`;
  return `<div class="action-tile static ${tone || ''}">${inner}</div>`;
}

function quickAction({ icon, label, tip, href, copy, action, cls }) {
  const inner = ICONS[icon] || '';
  const attr = `class="quick-btn ${cls || ''}" title="${esc(tip)}" aria-label="${esc(label)}"`;
  if (href) return `<a ${attr} href="${esc(href)}" target="_blank" rel="noopener noreferrer">${inner}</a>`;
  if (copy) return `<button ${attr} type="button" data-copy="${esc(copy)}">${inner}</button>`;
  return `<button ${attr} type="button" data-action="${esc(action)}">${inner}</button>`;
}

function quickControls({ name, pin, pinOn, ignored, pinnedAt, current, packId, rowUrl, folderWord = 'node' }) {
  const out = [];
  const pinTip = !pin
    ? `Pin at this version. Mute update alerts while the folder stays at ${current}.`
    : pinOn
      ? `Pinned at ${pinnedAt}. Remove pin.`
      : `Old pin: ${pinnedAt}. The folder is now at ${current}. Remove pin, then pin again to update it.`;
  const pinCls = !pin ? '' : (pinOn ? 'pinned' : 'pinned stale');
  out.push(quickAction({ icon: 'pin', label: pin ? 'Remove pin' : 'Pin at this version', tip: pinTip, action: (pin ? 'unpin:' : 'pin:') + name, cls: pinCls }));
  const ignLabel = ignored ? `Show this ${folderWord} again` : `Ignore this ${folderWord}`;
  const ignTip = ignored ? `Ignored. Click to show this ${folderWord} again.` : `Ignore this ${folderWord}. Hide it from the lists. You can undo this.`;
  out.push(quickAction({ icon: ignored ? 'eye' : 'eyeOff', label: ignLabel, tip: ignTip, action: (ignored ? 'unignore:' : 'ignore:') + name, cls: ignored ? 'ignored' : '' }));
  if (packId) out.push(quickAction({ icon: 'copy', label: `Copy pack name ${packId}`, tip: `Copy pack name: ${packId}`, copy: packId, cls: 'copy-pack copy-btn' }));
  else out.push('<span class="quick-spacer" aria-hidden="true"></span>');
  out.push(quickAction({ icon: 'link', label: 'Open this row in a new tab', tip: 'Open this row in a new tab.', href: rowUrl, cls: 'open-row' }));
  return `<div class="quick-actions" role="group" aria-label="Quick actions">${out.join('')}</div>`;
}

function actionBar(tilesHtml, quick) {
  const tiles = tilesHtml.length ? `<div class="action-tiles">${tilesHtml.join('')}</div>` : '';
  return `<div class="actions">${tiles}${quick}</div>`;
}

const hint = (icon, tone, text) => `<p class="hint ${tone || ''}"><span class="hint-ico">${ICONS[icon] || ''}</span><span>${text}</span></p>`;

const SEG_COLOR = {
  'update-available': 'var(--amber)',
  'up-to-date': 'var(--green)',
  'local-ahead': 'var(--blue)',
  'error': '#ef6b6b',
  'no-remote': '#7e8aa0',
  'pinned': '#818cf8',
  'older': 'var(--amber)',
  'same': 'var(--green)',
  'newer': '#38bdf8',
  'review': '#f97316',
  'unknown': '#9aa7ba',
  'unmatched': '#5b6678',
  'git': '#8b7cf6',
  'manager': '#2dd4bf',
  'manual': '#f472b6',
  'updates': 'var(--amber)',
  'ok': 'var(--green)',
};
const helpLegend = (label, color, text) => `<li><span class="help-dot" style="background:${color}"></span><strong>${label}</strong>: ${text}</li>`;

const INFO = {
  'stat-total': {
    title: 'All nodes',
    sub: 'Summary graph',
    body: '<p>The outer ring shows all active nodes by installation method. The inner ring shows how many nodes need an update and how many do not.</p><ul>' +
      helpLegend('Git', SEG_COLOR.git, 'the node folder has a <code>.git</code> folder. The check compares the local commit with the remote commit.') +
      helpLegend('ComfyUI Manager', SEG_COLOR.manager, 'the folder has a <code>.tracking</code> file and no <code>.git</code> folder. ComfyUI Manager can update it.') +
      helpLegend('Manual', SEG_COLOR.manual, 'the folder has no <code>.git</code> folder and no <code>.tracking</code> file. ComfyUI Manager cannot update it.') +
      helpLegend('Need update', SEG_COLOR.updates, 'git nodes with an update, ComfyUI Manager installs with a newer pack version, and manual folders with a newer pack version.') +
      helpLegend('No update', SEG_COLOR.ok, 'all other active nodes.') +
      '</ul><p>The number in the center is the total of active nodes. Ignored nodes are not counted. Click a legend row to open that list.</p>',
  },
  'stat-updates': {
    title: 'Updates needed',
    sub: 'Summary graph',
    body: '<p>Counts every active node whose local version or commit is behind.</p><ul>' +
      helpLegend('Git', SEG_COLOR.git, 'git nodes with an update available.') +
      helpLegend('ComfyUI Manager', SEG_COLOR.manager, 'ComfyUI Manager installs with a newer pack version.') +
      helpLegend('Manual', SEG_COLOR.manual, 'manual folders with a newer pack version.') +
      '</ul><p>Click a legend row to open that list with the filter on.</p>',
  },
  'stat-git': {
    title: 'Git nodes',
    sub: 'Summary graph',
    body: '<p>Shows all git nodes by status. The check runs <code>git ls-remote</code> only, so it never fetches or pulls.</p><ul>' +
      helpLegend('Update available', SEG_COLOR['update-available'], 'the remote has a newer commit.') +
      helpLegend('Up to date', SEG_COLOR['up-to-date'], 'the local commit is the same as the remote commit.') +
      helpLegend('Local ahead', SEG_COLOR['local-ahead'], 'the local branch has commits that the remote does not have.') +
      helpLegend('Check failed', SEG_COLOR.error, 'the remote check did not finish.') +
      helpLegend('No remote', SEG_COLOR['no-remote'], 'the git folder has no remote URL.') +
      helpLegend('Pinned', SEG_COLOR.pinned, 'the node is pinned. It keeps its own part of the ring while the pin is active.') +
      '</ul><p>Click a legend row to open <strong>Git nodes</strong> with that filter on.</p>',
  },
  'stat-manager': {
    title: 'ComfyUI Manager installs',
    sub: 'Summary graph',
    body: '<p>Shows ComfyUI Manager installs (a <code>.tracking</code> file) by version state.</p><ul>' +
      helpLegend('Update available', SEG_COLOR.older, 'ComfyUI Manager has a newer version.') +
      helpLegend('Up to date', SEG_COLOR.same, 'the local version is the same as the latest version in ComfyUI Manager.') +
      helpLegend('Local newer', SEG_COLOR.newer, 'the local version is newer than the latest version in ComfyUI Manager.') +
      helpLegend('Check versions', SEG_COLOR.review, 'the match needs a look by hand.') +
      helpLegend('Unknown version', SEG_COLOR.unknown, 'the folder matches a pack, but the local version cannot be read.') +
      helpLegend('Pinned', SEG_COLOR.pinned, 'the node is pinned. It keeps its own part of the ring while the pin is active.') +
      helpLegend('Not matched', SEG_COLOR.unmatched, 'the folder matches no pack in ComfyUI Manager.') +
      '</ul><p>Click a legend row to open the <strong>ComfyUI Manager</strong> tab with that filter on.</p>',
  },
  'stat-manual': {
    title: 'Manual folders',
    sub: 'Summary graph',
    body: '<p>Shows manual folders (no <code>.git</code>, no <code>.tracking</code>) by version state.</p><ul>' +
      helpLegend('Update available', SEG_COLOR.older, 'ComfyUI Manager has a newer version.') +
      helpLegend('Up to date', SEG_COLOR.same, 'the local version is the same as the latest version in ComfyUI Manager.') +
      helpLegend('Local newer', SEG_COLOR.newer, 'the local version is newer than the latest version in ComfyUI Manager.') +
      helpLegend('Check versions', SEG_COLOR.review, 'the match needs a look by hand.') +
      helpLegend('Unknown version', SEG_COLOR.unknown, 'the folder matches a pack, but the local version cannot be read.') +
      helpLegend('Pinned', SEG_COLOR.pinned, 'the folder is pinned. It keeps its own part of the ring while the pin is active.') +
      helpLegend('Not matched', SEG_COLOR.unmatched, 'the folder matches no pack in ComfyUI Manager.') +
      '</ul><p>Click a legend row to open the <strong>Manual</strong> tab with that filter on.</p>',
  },
  'stat-attention': {
    title: 'Needs attention',
    sub: 'Summary badges',
    body: '<p>Small notes that overlap the rings.</p><ul>' +
      helpLegend('Failed checks', SEG_COLOR.error, 'git nodes whose remote check failed.') +
      helpLegend('Local changes', SEG_COLOR.updates, 'git nodes with uncommitted changes.') +
      helpLegend('Tag behind', SEG_COLOR.updates, 'git nodes whose local version tag is older than the newest version tag on the remote.') +
      helpLegend('Unknown version', SEG_COLOR.unknown, 'ComfyUI Manager installs or manual folders whose local version cannot be read.') +
      helpLegend('Check versions', SEG_COLOR.review, 'matches that need a look by hand.') +
      helpLegend('Pinned', SEG_COLOR.pinned, 'nodes you pinned.') +
      helpLegend('Ignored', '#9aa7ba', 'folders you ignored. They are not counted in the rings.') +
      '</ul><p>Click a badge to open the matching list.</p>',
  },
  'panel-all': {
    title: 'All nodes',
    sub: 'All nodes panel',
    body: '<p>Each row is one custom node folder: a git node, a ComfyUI Manager install, or a manual folder. Use the chips to filter by source, or the search box to find a folder by name, pack or repository. Extra chips can show folders with a note, with local edits, or with a load failure.</p><p>Click a row to open it in its own tab with the search filled in and the row open.</p>',
  },
  'panel-git': {
    title: 'Git-based custom nodes',
    sub: 'Git nodes panel',
    body: '<p>Each row is one git folder. The check runs <code>git ls-remote</code> only, so it never fetches or pulls.</p><ul><li><strong>Status</strong>: update available, up to date, local ahead, check failed, or no remote. This compares commits in your branch with the remote branch head. A failed row shows <strong>Remote not found</strong>, <strong>Access denied</strong>, <strong>Network error</strong>, <strong>Local git error</strong> or <strong>Check failed</strong>. Open the row for the cause and next steps.</li><li><strong>Local / Remote commit</strong>: short commit hashes.</li><li><strong>Version tags</strong>: your local version tag and the newest version tag on the remote (for example <code>v1.2.3</code>). Open a row to see them. Tags with a suffix like <code>-beta</code> are ignored.</li><li><strong>Badges</strong>: <strong>local changes</strong> = uncommitted files; <strong>tag behind</strong> = your local tag is older than the newest remote tag; <strong>ComfyUI Manager</strong> = the folder also matches a pack in ComfyUI Manager. The <strong>edit overlap</strong> badge means the update changes files that you edited locally; the file names are shown below the folder name. <strong>Flagged</strong> or <strong>deprecated</strong> badges come from the Comfy Registry status of your installed version or the newest version.</li><li><strong>Chips</strong>: <strong>Local edits</strong> = uncommitted changes or an edit overlap; <strong>Has note</strong> = a local note exists; <strong>Load failed</strong> = the newest ComfyUI log lists the folder.</li></ul><p>Click a row to open it. The <strong>Repo ↗</strong> link opens the repository. The action tiles show: <strong>AI icon</strong> = Ask AI about this update, <strong>Copy icon</strong> = copy the update command (hold 1.5 s and confirm to run it), <strong>Warning icon</strong> = safety scan, <strong>Shield icon</strong> = safety tools. On the right, the small framed 2×2 grid has icon buttons for pin, ignore, copy pack name and open this row. Hover over a button to see what it does.</p>',
  },
  'panel-manager': {
    title: 'ComfyUI Manager installs',
    sub: 'ComfyUI Manager panel',
    body: '<p>Each row is one folder that ComfyUI Manager installed by ComfyUI Manager (a <code>.tracking</code> file, no <code>.git</code>). It is compared with the pack list that ComfyUI Manager keeps.</p><ul><li><strong>Match</strong>: pack match, possible match, or no match.</li><li><strong>Pack</strong>: name, id and latest version in ComfyUI Manager.</li><li><strong>Version</strong>: how your local version compares with the latest version in ComfyUI Manager.</li><li><strong>Evidence</strong>: the first reason for the match.</li><li><strong>Edit overlap</strong>: the update changes files that you edited locally. The row shows an <strong>edit overlap</strong> badge and the file names. The check compares the folder with the installed pack version and the next pack version.</li><li><strong>Comfy Registry status</strong>: a <strong>flagged</strong>, <strong>banned</strong> or <strong>deprecated</strong> badge shows a status from the Comfy Registry for your installed version or the newest version. The open row explains it. ComfyUI Manager does not install flagged versions.</li><li><strong>Chips</strong>: <strong>Has note</strong>, <strong>Local edits</strong> and <strong>Load failed</strong> filter the list.</li></ul><p>Click a row to open it. The <strong>Repo ↗</strong> link opens the repository. When the folder has a repository link, an <strong>AI icon</strong> tile starts Ask AI about this update. On the right, the small framed 2×2 grid has icon buttons for pin, ignore, copy pack name and open this row. Hover over a button to see what it does.</p>',
  },
  'panel-manual': {
    title: 'Manual folders',
    sub: 'Manual folders panel',
    body: '<p>Each row is one folder with no <code>.git</code> folder and no <code>.tracking</code> file. ComfyUI Manager cannot update these. Each row is compared with the pack list that ComfyUI Manager keeps.</p><ul><li><strong>Match</strong>: pack match, possible match, or no match.</li><li><strong>Pack</strong>: name, id and latest version in ComfyUI Manager.</li><li><strong>Version</strong>: how your local version compares with the latest version in ComfyUI Manager.</li><li><strong>Evidence</strong>: the first reason for the match.</li></ul><p>Click a row to open it. The <strong>Repo ↗</strong> link opens the repository. When the folder has a repository link, an <strong>AI icon</strong> tile starts Ask AI about this update. On the right, the small framed 2×2 grid has icon buttons for pin, ignore, copy pack name and open this row. Hover over a button to see what it does.</p>',
  },
  'panel-disabled': {
    title: 'Disabled folders',
    sub: 'Disabled folders panel',
    body: '<p>Each row is a folder that ComfyUI does not load: a folder inside <code>custom_nodes/.disabled</code>, or a folder with a name that ends in <code>.disabled</code>. Hidden folders such as <code>.trash</code> are skipped. Separate backup folders such as <code>disabled_custom_nodes</code> are not read.</p><ul><li><strong>State</strong>: <strong>Also active</strong> means an active folder has the same base name (a trailing <code>@...</code> part is ignored), the same ComfyUI Manager pack id, or the same repository URL. <strong>Disabled only</strong> means no active copy was found.</li><li><strong>Active copy</strong>: the active folders that match. Click one to open it in its own tab.</li><li><strong>Pack</strong>: the Comfy Registry pack for the folder name or <code>pyproject.toml</code>, if there is a match.</li><li><strong>Local version</strong>: the <code>pyproject.toml</code> version, or the newest version tag when the folder is a git folder.</li></ul><p>Disabled folders are not counted as active nodes. No files change.</p>',
  },
  'panel-load-failures': {
    title: 'Load failures',
    sub: 'Load failures panel',
    body: '<p>Each row is one active node folder that the newest ComfyUI log says did not load.</p><ul><li><strong>Log file</strong>: the newest ComfyUI log that the checker found. It looks in <code>Documents/ComfyUI/logs</code> and in folders with <code>comfyui</code> in the name near your home, Documents or Desktop folder.</li><li><strong>Reason</strong>: the text after <code>Cannot import ... module for custom nodes:</code>. A folder with only an <code>(IMPORT FAILED)</code> line shows no reason.</li><li><strong>Source</strong>: Git, ComfyUI Manager or Manual. Click a folder to open it in its own tab.</li></ul><p>Only the newest log is read. No files change. A missing dependency or a broken import usually appears here after ComfyUI starts.</p>',
  },
  'panel-duplicates': {
    title: 'Duplicate installs',
    sub: 'Duplicate installs panel',
    body: '<p>Each row is a group of two or more active folders that share a repository URL or a ComfyUI Manager pack id.</p><ul><li><strong>Folders</strong>: the active folders in the group, with their source and local version or commit. Click a folder to open it in its own tab.</li><li><strong>Why duplicate</strong>: the shared pack id or repository URL.</li><li><strong>Repository</strong>: the shared repository link.</li></ul><p>Two copies of the same pack can cause conflicts or load errors. This check does not remove or change a folder.</p>',
  },
  'panel-history': {
    title: 'Check history',
    sub: 'History panel',
    body: '<p>The dashboard keeps a short record in <code>data/history.json</code> on this computer. It adds a record only when a git node status or a manual folder version changes. The first check is always saved. It keeps the newest 60 records for git nodes and manual folders.</p><ul><li><strong>Recent checks</strong>: time, duration, updates available, failed checks, and how many git nodes and manual folders were checked, for each saved change.</li><li><strong>Waiting updates</strong>: how long a git update or a newer manual version has been waiting in each check.</li><li><strong>Recently updated</strong>: git nodes that moved from <strong>Update available</strong> to <strong>Up to date</strong>, and manual folders that moved from <strong>Update available</strong> to <strong>Same as latest</strong> or <strong>Local newer</strong>.</li><li><strong>Manual install changes</strong>: ComfyUI Manager match changes and version state changes for manual folders between two checks.</li><li><strong>Nodes with failed checks</strong>: how often each git node failed its remote check.</li></ul><p class="help-note">History is saved only on this computer. It is not included in Export JSON.</p>',
  },
  'panel-changes': {
    title: 'Changes since last check',
    sub: 'Changes panel',
    body: '<p>Compares the two newest saved checks. It lists new nodes, removed nodes, folders moved to disabled, git status changes, ComfyUI Manager match changes, version state changes and dirty state changes.</p><p><strong>Moved to disabled</strong> means the folder left the active lists but still exists in the Disabled tab. It is not removed.</p><p>Open <strong>History</strong> to see more than two checks.</p>',
  },
  'ai-assistant': {
    title: 'AI assistant',
    sub: 'Optional feature',
    body: '<p>Uses your configured OpenAI-compatible endpoint to review a node update or answer questions.</p><p><strong>What is sent to the model:</strong></p><ul><li>For a node review: the node name, folder path, branch, commit hashes, remote URL, commit list, changed file list, the update diff (cut at file boundaries at about 8,000 characters), local uncommitted and untracked files, the local diff, and the system facts. The review result shows the exact system and user messages that were sent to the model.</li><li>For the edited-file list in a note: the node name, the edited files with their status (from git, or from the Comfy Registry pack archive for ComfyUI Manager folders), and the local diff of changed files (cut at 4,000 characters).</li><li>For chat with a node selected: the same update context above.</li><li>For general chat: the ComfyUI folder paths and the dashboard version, plus your messages.</li></ul><p><strong>How the result is checked:</strong> for the edited-file list, the file list always comes from git or from the exact Comfy Registry pack archive. The AI only writes a short description for each file. Descriptions that name other files are removed. The server shows <strong>System facts (from git)</strong> from the git data. It checks the recommendation against the facts: local file overlap, a branch that is not fast-forward, a cut diff, or a false local-change claim moves the recommendation to <strong>review</strong>. Evidence that cites unknown files is removed. System checks are listed under the AI text.</p><p><strong>Important:</strong> The model runs on the endpoint you choose. With an online endpoint, this data leaves your computer. The API key is stored only in config.json on this computer. No files are changed by the review.</p>',
  },
};

const AI_PRESETS = {
  local: [
    { id: 'ollama', name: 'Ollama', url: 'http://127.0.0.1:11434/v1', model: 'llama3.1' },
    { id: 'lmstudio', name: 'LM Studio', url: 'http://127.0.0.1:1234/v1', model: 'local-model' },
    { id: 'jan', name: 'Jan', url: 'http://127.0.0.1:1337/v1', model: 'jan' },
    { id: 'localai', name: 'LocalAI', url: 'http://127.0.0.1:8080/v1', model: 'gpt-4' },
    { id: 'custom', name: 'Custom', url: '', model: '' },
  ],
  online: [
    { id: 'openai', name: 'OpenAI', url: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
    { id: 'openrouter', name: 'OpenRouter', url: 'https://openrouter.ai/api/v1', model: 'openai/gpt-4o-mini' },
    { id: 'groq', name: 'Groq', url: 'https://api.groq.com/openai/v1', model: 'llama-3.1-8b-instant' },
    { id: 'together', name: 'Together', url: 'https://api.together.xyz/v1', model: 'meta-llama/Meta-Llama-3.1-8B-Instruct-Turbo' },
    { id: 'custom', name: 'Custom', url: '', model: '' },
  ],
};

function aiPresetList(mode) { return AI_PRESETS[mode] || AI_PRESETS.local; }
function aiPresetById(mode, id) { return aiPresetList(mode).find((p) => p.id === id) || aiPresetList(mode)[0]; }

const state = {
  data: null,
  tab: 'git',
  allFilter: 'all',
  allQuery: '',
  gitFilter: 'all',
  gitQuery: '',
  gitSort: 'updates-first',
  managerFilter: 'all',
  managerQuery: '',
  managerSort: 'matched-first',
  manualFilter: 'all',
  manualQuery: '',
  manualSort: 'matched-first',
  loadFailuresQuery: '',
  duplicatesQuery: '',
  disabledQuery: '',
  disabledFilter: 'all',
  expanded: new Set(),
  infoTrigger: null,
  settings: null,
  ai: null,
  chatMessages: [],
  chatNode: null,
  polling: false,
  pollTimer: null,
  local: { notes: {}, ignored: [], pins: {} },
  history: null,
};

function fmtTime(value) {
  if (!value) return '–';
  const d = new Date(value);
  if (isNaN(d.getTime())) return String(value);
  return d.toLocaleString(undefined, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function fmtCount(n) {
  if (n === null || n === undefined) return '–';
  n = Number(n) || 0;
  if (n >= 1000000) return (n / 1000000).toFixed(1).replace(/\.0$/, '') + 'M';
  if (n >= 1000) return (n / 1000).toFixed(1).replace(/\.0$/, '') + 'K';
  return String(n);
}

function humanSize(bytes) {
  if (!bytes) return '–';
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  if (bytes < 1024 * 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
  return (bytes / (1024 * 1024 * 1024)).toFixed(1) + ' GB';
}

function fmtDate(value) {
  if (!value) return '–';
  const d = new Date(value);
  if (isNaN(d.getTime())) return String(value);
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

async function api(path, options = {}) {
  const res = await fetch(path, { cache: 'no-store', ...options });
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const err = new Error((data && data.error) || ('HTTP ' + res.status));
    err.status = res.status;
    throw err;
  }
  return data;
}

/* ---------- data / refresh ---------- */

async function boot() {
  bindEvents();
  try {
    const first = await api('/api/status');
    if (first.stopped) { showStoppedScreen(); return; }
  } catch (err) { /* the error path below reports it */ }
  // Parse hash like #git or #manual, optionally with ?q=searchterm
  const hash = (location.hash || '').replace(/^#/, '');
  const [tabPart, queryPart] = hash.split('?');
  const tab = tabPart || 'git';
  setTab(tab);
  const params = new URLSearchParams(queryPart || '');
  const q = params.get('q');
  if (q) {
    if (tab === 'git') { state.gitQuery = q; const el = $('#git-search'); if (el) el.value = q; }
    else if (tab === 'all') { state.allQuery = q; const el = $('#all-search'); if (el) el.value = q; }
    else if (tab === 'manager') { state.managerQuery = q; const el = $('#manager-search'); if (el) el.value = q; }
    else if (tab === 'manual') { state.manualQuery = q; const el = $('#manual-search'); if (el) el.value = q; }
    else if (tab === 'disabled') { state.disabledQuery = q; const el = $('#disabled-search'); if (el) el.value = q; }
  }
  try {
    try { state.settings = await api('/api/settings'); if (state.settings) { state.ai = state.settings.ai || null; updateAiStatus(state.ai); } } catch (err) { state.settings = null; }
    await refreshLocal();
    try { state.history = await api('/api/history'); } catch (err) { /* ignore */ }
    const status = await api('/api/status');
    if (status.has_data) await loadData(); else { renderAll(); setTab('git'); }
    updateProgress(status);
    if (status.running) pollStatus();
    else if (!status.has_data) startRefresh();
  } catch (err) {
    $('#last-checked').textContent = 'Cannot reach the local server.';
    renderAll();
    console.error(err);
  }
}

async function loadData() {
  const d = await api('/api/data');
  if (d && !d.empty) {
    state.data = d;
    renderAll();
  }
}

async function startRefresh() {
  const btn = $('#refresh-btn');
  btn.disabled = true;
  btn.textContent = 'Checking…';
  showServerError('');
  try {
    // Let a pending ignore/pin/note save reach the server first.
    await localSaveChain;
    const s = await api('/api/refresh', { method: 'POST' });
    updateProgress(s);
    pollStatus();
  } catch (err) {
    btn.disabled = false;
    btn.textContent = 'Refresh checks';
    showServerError('Cannot start the check: ' + err.message);
  }
}

async function pollStatus() {
  if (state.polling) return;
  state.polling = true;
  clearTimeout(state.pollTimer);
  try {
    const s = await api('/api/status');
    if (s.stopped) { state.polling = false; showStoppedScreen(); return; }
    updateProgress(s);
    if (s.running) {
      state.polling = false;
      state.pollTimer = setTimeout(pollStatus, 800);
      return;
    }
    state.polling = false;
    showServerError(s.error ? 'The last check failed: ' + s.error : '');
    if (s.has_data) {
      await loadData();
      await refreshLocal();
      try { state.history = await api('/api/history'); } catch (err) { /* ignore */ }
      renderAll();
    }
  } catch (err) {
    state.polling = false;
    state.pollTimer = setTimeout(pollStatus, 2000);
  }
}

function updateProgress(s) {
  if (s && s.version) setAppVersion(s.version);
  const wrap = $('#progress-wrap');
  const bar = $('#progress-bar');
  const track = $('#progress-track');
  const label = $('#progress-label');
  const btn = $('#refresh-btn');
  if (s && s.running) {
    wrap.classList.remove('hidden');
    btn.disabled = true;
    btn.textContent = 'Checking…';
    let text = 'Checking…';
    let pct = null;
    if (s.phase === 'git') {
      text = `Checking git remotes… ${s.done} / ${s.total}`;
      pct = s.total ? Math.round((s.done / s.total) * 100) : 0;
    } else if (s.phase === 'scan') {
      text = 'Scanning custom node folders…';
    } else if (s.phase === 'manual') {
      text = 'Matching folders to ComfyUI Manager…';
    } else if (s.phase === 'status') {
      text = `Checking Comfy Registry status… ${s.done} / ${s.total}`;
      pct = s.total ? Math.round((s.done / s.total) * 100) : 0;
    } else if (s.phase === 'overlap') {
      text = `Checking local edits against updates… ${s.done} / ${s.total}`;
      pct = s.total ? Math.round((s.done / s.total) * 100) : 0;
    } else if (s.phase === 'done') {
      text = 'Finishing…';
    } else if (s.phase === 'starting') {
      text = 'Starting check…';
    }
    label.textContent = text;
    track.classList.toggle('indeterminate', pct === null);
    bar.style.width = pct === null ? '100%' : pct + '%';
  } else {
    wrap.classList.add('hidden');
    btn.disabled = false;
    btn.textContent = 'Refresh checks';
  }
}

function showServerError(message) {
  const el = $('#error-banner');
  if (!el) return;
  if (message) {
    el.textContent = message;
    el.classList.remove('hidden');
  } else {
    el.classList.add('hidden');
  }
}

/* ---------- summary / tabs ---------- */

function renderAll() {
  const d = state.data;
  if (d) {
    $('#last-checked').textContent = `Last check: ${fmtTime(d.generated_at)} · ${d.duration_seconds}s`;
    $('#export-btn').disabled = false;
  } else {
    $('#last-checked').textContent = 'No check data yet';
    $('#export-btn').disabled = true;
  }
  const ageEl = $('#last-age');
  if (state.data && state.data.generated_at) {
    const age = Date.now() - new Date(state.data.generated_at).getTime();
    const sec = Math.floor(age/1000);
    if (sec < 60) ageEl.textContent = sec + 's ago';
    else {
      const min = Math.floor(sec/60);
      if (min < 60) ageEl.textContent = min + ' min ago';
      else {
        const h = Math.floor(min/60);
        const m = min % 60;
        ageEl.textContent = h + ' h ' + m + ' min ago';
      }
      if (age > 3600000) ageEl.textContent += ' — data may be old';
    }
  } else {
    ageEl.textContent = '';
  }
  renderMeta(d);
  renderCards(d);
  renderAllNodes();
  renderGitChips();
  renderGit();
  renderManualChips();
  renderManual();
  renderManualChips('manager');
  renderManual('manager');
  renderChanges();
  renderHistory();
  renderLoadFailures();
  renderDuplicates();
  renderDisabled();
}

function renderMeta(d) {
  const hc = $('#tab-count-history');
  if (hc) hc.textContent = state.history ? state.history.total_runs : '–';
  if (!d) {
    $('#meta-line').textContent = '';
    const acEmpty = $('#tab-count-all');
    if (acEmpty) acEmpty.textContent = '–';
    $('#tab-count-git').textContent = '–';
    const mcEmpty = $('#tab-count-manager');
    if (mcEmpty) mcEmpty.textContent = '–';
    $('#tab-count-manual').textContent = '–';
    $('#tab-count-changes').textContent = '–';
    const lfEmpty = $('#tab-count-load-failures');
    if (lfEmpty) lfEmpty.textContent = '–';
    const dupEmpty = $('#tab-count-duplicates');
    if (dupEmpty) dupEmpty.textContent = '–';
    const disEmpty = $('#tab-count-disabled');
    if (disEmpty) disEmpty.textContent = '–';
    return;
  }
  const t = d.totals;
  const ac = $('#tab-count-all');
  if (ac) ac.textContent = t.git + t.manual + t.manager_registry;
  $('#tab-count-git').textContent = t.git;
  const mc = $('#tab-count-manager');
  if (mc) mc.textContent = t.manager_registry;
  $('#tab-count-manual').textContent = t.manual;
  const ch = d.changes;
  let changeCount = 0;
  if (ch) {
    changeCount = (ch.new_nodes || []).length + (ch.removed_nodes || []).length +
      (ch.disabled_nodes || []).length + (ch.git_status_changes || []).length +
      (ch.registry_changes || []).length + (ch.version_state_changes || []).length +
      (ch.dirty_changes || []).length;
  }
  $('#tab-count-changes').textContent = changeCount;
  const lfCountEl = $('#tab-count-load-failures');
  if (lfCountEl) lfCountEl.textContent = d.load_failures ? (d.load_failures.items || []).length : '–';
  const dupCountEl = $('#tab-count-duplicates');
  if (dupCountEl) dupCountEl.textContent = d.duplicates ? (d.duplicates.groups || []).length : '–';
  const disCountEl = $('#tab-count-disabled');
  if (disCountEl) disCountEl.textContent = d.disabled ? (d.disabled.items || []).length : '–';
  const ignoredTotal = (state.local.ignored || []).length;
  $('#meta-line').textContent = `${t.active_nodes} active nodes · ${t.git} git · ${t.manager_registry} ComfyUI Manager · ${t.manual} manual${ignoredTotal ? ` · ${ignoredTotal} ignored` : ''}`;
}

/* ---------- local state: notes, ignored list, pins ---------- */

async function refreshLocal() {
  try { state.local = (await api('/api/local')) || state.local; } catch (err) { /* ignore */ }
}

function isIgnored(name) { return (state.local.ignored || []).includes(name); }
function noteFor(name) { return (state.local.notes || {})[name] || ''; }
function pinFor(name) { return (state.local.pins || {})[name] || null; }

function pinActive(name, it, kind) {
  const p = pinFor(name);
  if (!p) return false;
  if (kind === 'manual') {
    const v = (it.local && it.local.version) || 'unknown';
    return !p.version || p.version === v;
  }
  return !p.commit || p.commit === (it.local_head || '');
}

function pinLabel(pin) {
  if (!pin) return '';
  if (pin.commit) return String(pin.commit).slice(0, 7);
  if (pin.version) return String(pin.version);
  return '';
}

function pinTitle(name, it, kind) {
  const p = pinFor(name);
  if (!p) return '';
  const label = pinLabel(p);
  if (pinActive(name, it, kind)) return `Pinned at ${label}. Update alerts are muted. Open the row to remove the pin.`;
  return `Pinned at ${label}, but the local version changed. Open the row to pin again or remove the pin.`;
}

function gitEffective(it) {
  if (pinActive(it.name, it, 'git') && it.status === 'update-available') return 'pinned';
  return it.status;
}

function manualEffective(it) {
  if (pinActive(it.name, it, 'manual')) return 'pinned';
  return it.version_state;
}

function gitSummary() {
  const out = { counts: {}, ignored: 0, pinned: 0, dirty: 0, total: 0, registry: 0, tagBehind: 0 };
  for (const key of Object.keys(GIT_STATUS)) out.counts[key] = 0;
  const items = state.data ? state.data.git.items : [];
  for (const it of items) {
    if (isIgnored(it.name)) { out.ignored++; continue; }
    const eff = gitEffective(it);
    out.counts[eff] = (out.counts[eff] || 0) + 1;
    if (pinActive(it.name, it, 'git')) out.pinned++;
    if (it.dirty) out.dirty++;
    if (it.tag_status === 'behind') out.tagBehind++;
    if (it.registry) out.registry++;
    out.total++;
  }
  return out;
}

function nonGitGroup(it) {
  return it && it.source === 'manager-registry' ? 'manager' : 'manual';
}

function ngKey(source) {
  return source === 'manager' ? 'manager' : 'manual';
}

function manualSummary(group) {
  const out = { total: 0, matched: 0, review: 0, unmatched: 0, older: 0, same: 0, newer: 0, unknown: 0, pinned: 0, ignored: 0 };
  const items = state.data ? state.data.manual.items : [];
  for (const it of items) {
    if (group && nonGitGroup(it) !== group) continue;
    if (isIgnored(it.name)) { out.ignored++; continue; }
    out.total++;
    const vs = manualEffective(it);
    if (it.matched) {
      out.matched++;
      if (it.confidence === 'review' || vs === 'review') out.review++;
    } else {
      out.unmatched++;
    }
    if (vs === 'older') out.older++;
    else if (vs === 'same') out.same++;
    else if (vs === 'newer') out.newer++;
    else if (vs === 'local-version-unknown' || vs === 'unknown') out.unknown++;
    if (pinActive(it.name, it, 'manual')) out.pinned++;
  }
  return out;
}
const NOTE_MAX = 2000;

function noteBlock(name) {
  const note = noteFor(name);
  const node = findNode(name);
  const it = node && node.it;
  const canList = !!it && (node.kind === 'git' || (it.matched && it.pack && it.pack.id && it.local && it.local.version));
  const aiBtn = canList
    ? `<button type="button" class="btn small" data-action="edited-files:${esc(name)}" title="List the files you edited locally and put the list in this note box. Uses git for git nodes, or the Comfy Registry pack files for ComfyUI Manager folders. The AI assistant adds short descriptions when the diff shows changes. Check it, then click Save note.">List edited files with AI</button>`
    : '<span class="note-status">The edited-file list needs a git folder or a ComfyUI Manager pack match.</span>';
  return `
    <div class="note-block">
      <label class="note-label">Your note for this folder
        <textarea class="note-input" data-note-for="${esc(name)}" maxlength="${NOTE_MAX}" rows="2" placeholder="For example: custom fix applied">${esc(note)}</textarea>
      </label>
      <div class="note-actions">
        <button type="button" class="btn small" data-action="save-note:${esc(name)}">Save note</button>
        ${aiBtn}
        <span class="note-status" data-note-status="${esc(name)}">${note ? 'Saved in data/notes/notes.json on this computer. Not in Export JSON.' : 'One short note. Saved in data/notes/notes.json, not in Export JSON.'}</span>
      </div>
    </div>`;
}

function historyHints(name, kind) {
  const parts = [];
  const h = state.history;
  if (!h) return parts;
  if (kind === 'manual') {
    const m = (h.manual || {})[name];
    if (m && m.version_state === 'older' && m.waiting_days > 0) {
      const versions = m.latest ? ` (local ${esc(m.version || 'unknown')} → latest ${esc(m.latest)})` : '';
      parts.push(hint('warn', 'amber', `<strong>Waiting for a newer version:</strong> ${m.waiting_days} day${m.waiting_days === 1 ? '' : 's'} (since ${esc(fmtDate(m.waiting_since))})${versions}.`));
    }
    return parts;
  }
  if (!h.nodes) return parts;
  const info = h.nodes[name];
  if (!info) return parts;
  if (info.status === 'update-available' && info.waiting_days > 0) {
    parts.push(hint('warn', 'amber', `<strong>Waiting for this update:</strong> ${info.waiting_days} day${info.waiting_days === 1 ? '' : 's'} (since ${esc(fmtDate(info.waiting_since))}).`));
  }
  if (info.error_count > 0) {
    parts.push(hint('warn', 'grey', `Remote check failed in ${info.error_count} of ${h.total_runs} saved check${h.total_runs === 1 ? '' : 's'}. Last: ${esc(fmtTime(info.last_error_at))}.`));
  }
  return parts;
}

const SEG_LABEL = {
  'update-available': 'Update available',
  'up-to-date': 'Up to date',
  'local-ahead': 'Local ahead',
  'error': 'Check failed',
  'no-remote': 'No remote',
  'pinned': 'Pinned',
  'older': 'Update available',
  'same': 'Up to date',
  'newer': 'Local newer',
  'review': 'Check versions',
  'unknown': 'Unknown version',
  'unmatched': 'Not matched',
};

function ringSegments(segs, total, r, sw, clickable = true) {
  const C = 2 * Math.PI * r;
  let acc = 0;
  return segs.filter((s) => s.count > 0).map((s) => {
    const len = total ? (C * s.count) / total : 0;
    const start = total ? (C * acc) / total : 0;
    acc += s.count;
    const attrs = clickable && s.tab ? ` data-tab="${esc(s.tab)}" data-filter="${esc(s.filter)}"` : '';
    return `<circle class="seg" data-seg="${esc(s.key)}" cx="60" cy="60" r="${r}" fill="none" stroke="currentColor" style="color:${s.color};--sw:${sw}px;--circ:${C.toFixed(2)}px;--len:${len.toFixed(2)}px;--gap:${(C - len).toFixed(2)}px;stroke-dasharray:${len.toFixed(2)} ${(C - len).toFixed(2)};stroke-dashoffset:${(-start).toFixed(2)}"${attrs}><title>${esc(s.label)}: ${s.count}</title></circle>`;
  }).join('');
}

function ringSvg(rings) {
  return `<svg class="stat-ring" viewBox="0 0 120 120" aria-hidden="true">` + rings.map((ring) => {
    const track = `<circle class="seg-track" cx="60" cy="60" r="${ring.r}" fill="none" style="--sw:${ring.sw}px" />`;
    return track + ringSegments(ring.segs, ring.total, ring.r, ring.sw, ring.clickable !== false);
  }).join('') + `</svg>`;
}

function gitRingSegments(items) {
  const counts = {};
  for (const it of items) {
    const k = gitEffective(it);
    counts[k] = (counts[k] || 0) + 1;
  }
  const order = ['update-available', 'up-to-date', 'local-ahead', 'error', 'no-remote', 'pinned'];
  return order.filter((k) => counts[k]).map((k) => ({
    key: k, label: SEG_LABEL[k], color: SEG_COLOR[k], count: counts[k], tab: 'git', filter: k,
  }));
}

function nonGitSegments(items, tab) {
  const counts = {};
  for (const it of items) {
    let k;
    if (!it.matched) k = 'unmatched';
    else {
      const vs = manualEffective(it);
      if (!vs || vs === 'local-version-unknown' || vs === 'unknown') k = 'unknown';
      else k = vs;
    }
    counts[k] = (counts[k] || 0) + 1;
  }
  const order = ['older', 'same', 'newer', 'review', 'unknown', 'pinned', 'unmatched'];
  return order.filter((k) => counts[k]).map((k) => ({
    key: k, label: SEG_LABEL[k] || k, color: SEG_COLOR[k] || '#9aa7ba', count: counts[k], tab, filter: k,
  }));
}

function statLegendRow(s, total, clickable = true) {
  let pct = total ? Math.round((100 * s.count) / total) : 0;
  if (s.count > 0 && pct === 0) pct = '<1';
  const pctText = pct + '%';
  const inner = `<span class="legend-dot" style="background:${s.color}"></span><span class="legend-label">${esc(s.label)}</span><span class="legend-count">${s.count}</span><span class="legend-pct">${pctText}</span>`;
  if (!clickable || !s.tab) return `<div class="legend-row static" data-seg="${esc(s.key)}">${inner}</div>`;
  return `<button type="button" class="legend-row" data-seg="${esc(s.key)}" data-tab="${esc(s.tab)}" data-filter="${esc(s.filter)}"${s.count ? '' : ' disabled'}>${inner}</button>`;
}

function statPanelHtml(o) {
  return `
    <section class="stat-panel ${esc(o.key)}">
      <div class="stat-head">
        <h3>${esc(o.title)}</h3>
        <button class="q-btn" type="button" data-help="${esc(o.help)}" title="About this graph" aria-label="About ${esc(o.title)}">?</button>
      </div>
      <div class="stat-ring-wrap">
        ${ringSvg(o.rings)}
        <div class="stat-center"><strong>${esc(o.centerValue)}</strong><span>${esc(o.centerSub)}</span></div>
      </div>
      <div class="stat-legend">${o.legend || '<div class="legend-row static"><span class="legend-label">No items</span></div>'}</div>
    </section>`;
}

function openFilter(tab, filter) {
  if (tab === 'git') {
    state.gitFilter = filter;
    state.gitQuery = '';
    const el = $('#git-search');
    if (el) el.value = '';
    renderGitChips();
    renderGit();
  } else if (tab === 'all') {
    state.allFilter = filter;
    state.allQuery = '';
    const searchEl = $('#all-search');
    if (searchEl) searchEl.value = '';
    renderAllNodes();
  } else {
    const p = ngKey(tab);
    state[p + 'Filter'] = filter;
    state[p + 'Query'] = '';
    const searchEl = $('#' + p + '-search');
    if (searchEl) searchEl.value = '';
    renderManualChips(p);
    renderManual(p);
  }
  setTab(tab);
}

function renderCards(d) {
  const el = $('#cards');
  if (!el) return;
  if (!d) {
    el.innerHTML = '<div class="stats-empty">No data yet. Click “Refresh checks” to run the first check.</div>';
    return;
  }
  const t = d.totals;
  const gitItems = d.git.items.filter((it) => !isIgnored(it.name));
  const mgrItems = d.manual.items.filter((it) => !isIgnored(it.name) && nonGitGroup(it) === 'manager');
  const manItems = d.manual.items.filter((it) => !isIgnored(it.name) && nonGitGroup(it) === 'manual');
  const gitSegs = gitRingSegments(gitItems);
  const mgrSegs = nonGitSegments(mgrItems, 'manager');
  const manSegs = nonGitSegments(manItems, 'manual');
  const countOf = (segs, key) => (segs.find((s) => s.key === key) || {}).count || 0;
  const gitUpd = countOf(gitSegs, 'update-available');
  const mgrUpd = countOf(mgrSegs, 'older');
  const manUpd = countOf(manSegs, 'older');
  const updTotal = gitUpd + mgrUpd + manUpd;
  const activeTotal = gitItems.length + mgrItems.length + manItems.length;

  const outerSegs = [
    { key: 'git', label: 'Git', color: SEG_COLOR.git, count: gitItems.length, tab: 'git', filter: 'all' },
    { key: 'manager', label: 'ComfyUI Manager', color: SEG_COLOR.manager, count: mgrItems.length, tab: 'manager', filter: 'all' },
    { key: 'manual', label: 'Manual', color: SEG_COLOR.manual, count: manItems.length, tab: 'manual', filter: 'all' },
  ];
  const innerSegs = [
    { key: 'updates', label: 'Need update', color: SEG_COLOR.updates, count: updTotal },
    { key: 'ok', label: 'No update', color: SEG_COLOR.ok, count: activeTotal - updTotal },
  ];
  const totalLegend = '<div class="legend-group-title">Installation method</div>' +
    outerSegs.map((s) => statLegendRow(s, activeTotal)).join('') +
    '<div class="legend-group-title">Updates</div>' +
    innerSegs.map((s) => statLegendRow(s, activeTotal, false)).join('');

  const updSegs = [
    { key: 'git', label: 'Git', color: SEG_COLOR.git, count: gitUpd, tab: 'git', filter: 'update-available' },
    { key: 'manager', label: 'ComfyUI Manager', color: SEG_COLOR.manager, count: mgrUpd, tab: 'manager', filter: 'older' },
    { key: 'manual', label: 'Manual', color: SEG_COLOR.manual, count: manUpd, tab: 'manual', filter: 'older' },
  ].filter((s) => s.count > 0);

  const panels = [
    statPanelHtml({
      key: 'total', title: 'All nodes', help: 'stat-total', centerValue: activeTotal, centerSub: 'nodes',
      rings: [
        { segs: outerSegs, total: activeTotal, r: 52, sw: 9 },
        { segs: innerSegs, total: activeTotal, r: 36, sw: 7, clickable: false },
      ],
      legend: totalLegend,
    }),
    statPanelHtml({
      key: 'updates', title: 'Updates needed', help: 'stat-updates', centerValue: updTotal, centerSub: 'need update',
      rings: [{ segs: updSegs, total: updTotal, r: 46, sw: 10 }],
      legend: updSegs.map((s) => statLegendRow(s, updTotal)).join('') || '<div class="legend-row static"><span class="legend-label">No updates</span></div>',
    }),
    statPanelHtml({
      key: 'git', title: 'Git nodes', help: 'stat-git', centerValue: gitItems.length, centerSub: 'git nodes',
      rings: [{ segs: gitSegs, total: gitItems.length, r: 46, sw: 10 }],
      legend: gitSegs.map((s) => statLegendRow(s, gitItems.length)).join(''),
    }),
    statPanelHtml({
      key: 'manager', title: 'ComfyUI Manager', help: 'stat-manager', centerValue: mgrItems.length, centerSub: 'installs',
      rings: [{ segs: mgrSegs, total: mgrItems.length, r: 46, sw: 10 }],
      legend: mgrSegs.map((s) => statLegendRow(s, mgrItems.length)).join(''),
    }),
    statPanelHtml({
      key: 'manual', title: 'Manual folders', help: 'stat-manual', centerValue: manItems.length, centerSub: 'folders',
      rings: [{ segs: manSegs, total: manItems.length, r: 46, sw: 10 }],
      legend: manSegs.map((s) => statLegendRow(s, manItems.length)).join(''),
    }),
  ];

  const gs = gitSummary();
  const msAll = manualSummary();
  const msMgr = manualSummary('manager');
  const ignoredTotal = (state.local.ignored || []).length;
  const pinnedTotal = gs.pinned + msAll.pinned;
  const attn = [
    { key: 'error', label: 'Failed checks', count: gs.counts.error || 0, color: SEG_COLOR.error, tab: 'git', filter: 'error' },
    { key: 'dirty', label: 'Local changes', count: gs.dirty || 0, color: SEG_COLOR.updates, tab: 'git', filter: 'dirty' },
    { key: 'tag-behind', label: 'Tag behind', count: gs.tagBehind || 0, color: SEG_COLOR.updates, tab: 'git', filter: 'tag-behind' },
    { key: 'unknown', label: 'Unknown version', count: msAll.unknown, color: SEG_COLOR.unknown, tab: msMgr.unknown ? 'manager' : 'manual', filter: 'unknown' },
  ];
  if (msAll.review) attn.push({ key: 'review', label: 'Check versions', count: msAll.review, color: SEG_COLOR.review, tab: msMgr.review ? 'manager' : 'manual', filter: 'review' });
  if (pinnedTotal) attn.push({ key: 'pinned', label: 'Pinned', count: pinnedTotal, color: SEG_COLOR.pinned, tab: gs.pinned ? 'git' : 'manual', filter: 'pinned' });
  if (ignoredTotal) attn.push({ key: 'ignored', label: 'Ignored', count: ignoredTotal, color: '#9aa7ba', tab: 'all', filter: 'ignored' });
  const attnHtml = `<span class="attn-head">Needs attention <button class="q-btn" type="button" data-help="stat-attention" title="About these badges" aria-label="About needs attention">?</button></span>` +
    attn.map((a) => `<button type="button" class="attn-btn${a.count ? '' : ' is-zero'}" data-tab="${esc(a.tab)}" data-filter="${esc(a.filter)}"${a.count ? '' : ' disabled'}><span class="legend-dot" style="background:${a.color}"></span>${esc(a.label)} <span class="attn-count">${a.count}</span></button>`).join('');

  el.innerHTML = `<div class="stats-grid">${panels.join('')}</div><div class="attn-strip">${attnHtml}</div>`;
}
function setTab(tab) {
  if (tab !== 'all' && tab !== 'manager' && tab !== 'manual' && tab !== 'disabled' && tab !== 'load-failures' && tab !== 'duplicates' && tab !== 'changes' && tab !== 'history') tab = 'git';
  state.tab = tab;
  $$('.tab').forEach((b) => {
    const on = b.dataset.tab === state.tab;
    b.classList.toggle('active', on);
    b.setAttribute('aria-selected', on ? 'true' : 'false');
  });
  $('#panel-all').classList.toggle('hidden', state.tab !== 'all');
  $('#panel-git').classList.toggle('hidden', state.tab !== 'git');
  $('#panel-manager').classList.toggle('hidden', state.tab !== 'manager');
  $('#panel-manual').classList.toggle('hidden', state.tab !== 'manual');
  $('#panel-changes').classList.toggle('hidden', state.tab !== 'changes');
  $('#panel-history').classList.toggle('hidden', state.tab !== 'history');
  $('#panel-load-failures').classList.toggle('hidden', state.tab !== 'load-failures');
  $('#panel-duplicates').classList.toggle('hidden', state.tab !== 'duplicates');
  const disPanel = $('#panel-disabled');
  if (disPanel) disPanel.classList.toggle('hidden', state.tab !== 'disabled');
  try {
    const hash = state.tab === 'git' ? '#git' : '#' + state.tab;
    history.replaceState(null, '', hash);
  } catch (err) { /* ignore */ }
  if (state.tab === 'all') renderAllNodes();
  if (state.tab === 'manager') { renderManualChips('manager'); renderManual('manager'); }
  if (state.tab === 'manual') { renderManualChips(); renderManual(); }
  if (state.tab === 'changes') renderChanges();
  if (state.tab === 'history') renderHistory();
  if (state.tab === 'load-failures') renderLoadFailures();
  if (state.tab === 'duplicates') renderDuplicates();
  if (state.tab === 'disabled') renderDisabled();
}

function toggleExpand(key) {
  if (!key) return;
  if (state.expanded.has(key)) state.expanded.delete(key);
  else state.expanded.add(key);
  if (key.startsWith('git:')) renderGit();
  else if (key.startsWith('manager:')) renderManual('manager');
  else renderManual();
}

/* ---------- git table ---------- */

function renderGitChips() {
  const d = state.data;
  const gs = d ? gitSummary() : { counts: {}, ignored: 0, pinned: 0, dirty: 0, total: 0, registry: 0, tagBehind: 0 };
  const gc = gs.counts;
  const total = d ? gs.total : 0;
  const regCount = d ? gs.registry : 0;
  let localEdits = 0, noteCount = 0, loadFailedCount = 0;
  if (d) {
    const failed = loadFailedNames();
    for (const it of d.git.items) {
      if (isIgnored(it.name)) continue;
      if (hasLocalEdits(it, 'git')) localEdits++;
      if (noteFor(it.name)) noteCount++;
      if (failed.has(it.name)) loadFailedCount++;
    }
  }
  const chips = GIT_FILTERS.filter(([key]) => {
    if (key === 'no-remote') return (gc['no-remote'] || 0) > 0;
    if (key === 'registry') return regCount > 0;
    if (key === 'has-note') return noteCount > 0;
    if (key === 'load-failed') return loadFailedCount > 0;
    if (key === 'tag-behind') return gs.tagBehind > 0;
    if (key === 'pinned') return gs.pinned > 0;
    if (key === 'ignored') return gs.ignored > 0;
    return true;
  });
  if (!chips.some(([key]) => key === state.gitFilter)) state.gitFilter = 'all';
  $('#git-chips').innerHTML = chips.map(([key, label]) => {
    const count = key === 'all' ? total : key === 'registry' ? regCount : key === 'dirty' ? localEdits : key === 'has-note' ? noteCount : key === 'load-failed' ? loadFailedCount : key === 'tag-behind' ? gs.tagBehind : key === 'ignored' ? gs.ignored : key === 'pinned' ? gs.pinned : (gc[key] || 0);
    const active = state.gitFilter === key;
    const cls = ['chip'];
    if (active) cls.push('active');
    if (key === 'pinned' && count > 0) cls.push('pinned-chip', 'has-items');
    return `<button type="button" class="${cls.join(' ')}" data-filter="${key}" aria-pressed="${active}" title="${esc(GIT_CHIP_HELP[key] || '')}">${esc(label)} <span class="chip-count">${count}</span></button>`;
  }).join('');
}

function gitFiltered() {
  const d = state.data;
  if (!d) return [];
  const q = state.gitQuery.trim().toLowerCase();
  const rank = { 'update-available': 0, 'pinned': 1, 'error': 2, 'local-ahead': 3, 'up-to-date': 4, 'no-remote': 5 };
  const failed = loadFailedNames();
  const rows = d.git.items.filter((it) => {
    const ignored = isIgnored(it.name);
    if (state.gitFilter === 'ignored') {
      if (!ignored) return false;
    } else {
      if (ignored) return false;
      if (state.gitFilter === 'pinned') {
        if (!pinActive(it.name, it, 'git')) return false;
      } else if (state.gitFilter === 'registry') {
        if (!it.registry) return false;
      } else if (state.gitFilter === 'dirty') {
        if (!hasLocalEdits(it, 'git')) return false;
      } else if (state.gitFilter === 'has-note') {
        if (!noteFor(it.name)) return false;
      } else if (state.gitFilter === 'load-failed') {
        if (!failed.has(it.name)) return false;
      } else if (state.gitFilter === 'tag-behind') {
        if (it.tag_status !== 'behind') return false;
      } else if (state.gitFilter !== 'all' && gitEffective(it) !== state.gitFilter) return false;
    }
    if (!q) return true;
    const st = GIT_STATUS[it.status] || {};
    const reg = it.registry || {};
    const pack = reg.pack || {};
    return [
      it.name, it.remote, it.branch, it.status, st.label || '',
      it.local_tag, it.remote_tag,
      pack.id, pack.name, pack.version, (reg.evidence || []).join(' '),
      registryWarnList(it).map((w) => w.label).join(' '),
      noteFor(it.name),
    ].join(' ').toLowerCase().includes(q);
  });
  if (state.gitSort === 'name') {
    rows.sort((a, b) => a.name.localeCompare(b.name));
  } else if (state.gitSort === 'recent') {
    rows.sort((a, b) => String(b.commit_date || '').localeCompare(String(a.commit_date || '')) || a.name.localeCompare(b.name));
  } else if (state.gitSort === 'size') {
    rows.sort((a, b) => (b.size_bytes || 0) - (a.size_bytes || 0) || a.name.localeCompare(b.name));
  } else if (state.gitSort === 'downloads') {
    rows.sort((a, b) => ((b.registry?.pack?.downloads) || 0) - ((a.registry?.pack?.downloads) || 0) || a.name.localeCompare(b.name));
  } else if (state.gitSort === 'stars') {
    rows.sort((a, b) => ((b.registry?.pack?.github_stars) || 0) - ((a.registry?.pack?.github_stars) || 0) || a.name.localeCompare(b.name));
  } else {
    rows.sort((a, b) => ((rank[gitEffective(a)] ?? 9) - (rank[gitEffective(b)] ?? 9))
      || ((b.dirty ? 1 : 0) - (a.dirty ? 1 : 0))
      || a.name.localeCompare(b.name));
  }
  return rows;
}

function editOverlapLine(it) {
  const o = it && it.edit_overlap;
  const files = (o && o.files) || [];
  if (!files.length) return '';
  const total = o.total || files.length;
  const names = files.slice(0, 3);
  const rest = total - names.length;
  const tip = `The update changes ${total} file${total === 1 ? '' : 's'} that you edited locally:\n` +
    files.join('\n') + (total > files.length ? `\n... and ${total - files.length} more` : '');
  return `<div class="overlap-line" title="${esc(tip)}"><span class="mini-badge warn">edit overlap</span><span class="overlap-files mono">${esc(names.join(', '))}${rest > 0 ? ` +${rest} more` : ''}</span></div>`;
}

function editOverlapDetail(it) {
  const o = it && it.edit_overlap;
  const files = (o && o.files) || [];
  if (!files.length) return '';
  const total = o.total || files.length;
  const more = total > files.length ? ` and ${total - files.length} more` : '';
  return `<div class="callout amber"><strong>Update touches your local edits (${total}).</strong> These files that you edited locally also change in this update: ${files.map((f) => `<code>${esc(f)}</code>`).join(', ')}${more}. Save or merge your edits before you update.</div>`;
}

function overlapTotal(it) {
  const o = it && it.edit_overlap;
  return o ? (Number(o.total) || (o.files || []).length || 0) : 0;
}

function hasLocalEdits(it, source) {
  if (!it) return false;
  if (source === 'git') return !!it.dirty || overlapTotal(it) > 0;
  return overlapTotal(it) > 0;
}

function loadFailedNames() {
  const items = (state.data && state.data.load_failures && state.data.load_failures.items) || [];
  return new Set(items.map((x) => x && x.name).filter(Boolean));
}

const REG_STATUS_LABEL = {
  NodeStatusActive: 'Active',
  NodeStatusBanned: 'Banned',
  NodeStatusDeleted: 'Deleted',
  NodeVersionStatusActive: 'Active',
  NodeVersionStatusFlagged: 'Flagged',
  NodeVersionStatusBanned: 'Banned',
  NodeVersionStatusPending: 'Pending',
  NodeVersionStatusDeleted: 'Deleted',
};
const regStatusLabel = (value) => REG_STATUS_LABEL[value] || String(value || '').replace(/^Node(?:Version)?Status/, '') || 'Unknown';
const regStatusCls = (value) => ['flagged', 'banned', 'deleted'].includes(regStatusLabel(value).toLowerCase()) ? 'danger' : 'warn';
const regVerKey = (value) => String(value || '').trim().replace(/^[vV](?=\d)/, '').toLowerCase();

function registryWarnList(it) {
  const rs = it && it.registry_status;
  if (!rs) return [];
  const out = [];
  const packStatus = String(rs.pack_status || '');
  if (packStatus && packStatus !== 'NodeStatusActive') {
    const label = regStatusLabel(packStatus).toLowerCase();
    out.push({ cls: regStatusCls(packStatus), label: `pack ${label}`, tip: `The Comfy Registry marks this pack as ${label}.` });
  }
  const installed = String(rs.installed_version || '');
  const latest = String(rs.latest_version || '');
  const sameVer = !!installed && !!latest && regVerKey(installed) === regVerKey(latest);
  const instStatus = String(rs.installed_status || '');
  const instBad = !!(installed && instStatus && instStatus !== 'NodeVersionStatusActive');
  if (instBad) {
    const label = regStatusLabel(instStatus).toLowerCase();
    out.push({ cls: regStatusCls(instStatus), label: `${label} version`, tip: `The Comfy Registry marks your installed version ${installed} as ${label}.` });
  }
  if (installed && rs.installed_deprecated && !instBad) {
    out.push({ cls: 'warn', label: 'version deprecated', tip: `The Comfy Registry marks your installed version ${installed} as deprecated.` });
  }
  const latestStatus = String(rs.latest_status || '');
  const latestBad = !!(latestStatus && latestStatus !== 'NodeVersionStatusActive');
  if (!sameVer && latestBad) {
    const label = regStatusLabel(latestStatus).toLowerCase();
    out.push({ cls: regStatusCls(latestStatus), label: `latest ${label}`, tip: `The newest version ${latest || 'in the Comfy Registry'} is ${label}. Do not update to it until it is cleared.` });
  }
  if (!sameVer && rs.latest_deprecated && !latestBad) {
    out.push({ cls: 'warn', label: 'latest deprecated', tip: `The newest version ${latest || 'in the Comfy Registry'} is marked deprecated.` });
  }
  return out;
}

function registryWarnBadges(it) {
  return registryWarnList(it).map((w) => `<span class="mini-badge ${w.cls}" title="${esc(w.tip)}">${esc(w.label)}</span>`).join('');
}

function registryWarnDetail(it) {
  const rs = it && it.registry_status;
  const warns = registryWarnList(it);
  if (!rs || !warns.length) return '';
  const sent = [];
  const packStatus = String(rs.pack_status || '');
  if (packStatus && packStatus !== 'NodeStatusActive') {
    sent.push(`The Comfy Registry marks this pack as <strong>${esc(regStatusLabel(packStatus).toLowerCase())}</strong>.`);
  }
  const installed = String(rs.installed_version || '');
  const latest = String(rs.latest_version || '');
  const sameVer = !!installed && !!latest && regVerKey(installed) === regVerKey(latest);
  const instStatus = String(rs.installed_status || '');
  if (installed && ((instStatus && instStatus !== 'NodeVersionStatusActive') || rs.installed_deprecated)) {
    const bits = [];
    if (instStatus && instStatus !== 'NodeVersionStatusActive') bits.push(`status <strong>${esc(regStatusLabel(instStatus))}</strong>`);
    if (rs.installed_deprecated) bits.push('<strong>deprecated</strong>');
    sent.push(`Your installed version <code>${esc(installed)}</code>: ${bits.join(', ')}.`);
  }
  const latestStatus = String(rs.latest_status || '');
  if (!sameVer && ((latestStatus && latestStatus !== 'NodeVersionStatusActive') || rs.latest_deprecated)) {
    const bits = [];
    if (latestStatus && latestStatus !== 'NodeVersionStatusActive') bits.push(`status <strong>${esc(regStatusLabel(latestStatus))}</strong>`);
    if (rs.latest_deprecated) bits.push('<strong>deprecated</strong>');
    sent.push(`The newest version in the Comfy Registry${latest ? ` (<code>${esc(latest)}</code>)` : ''}: ${bits.join(', ')}.`);
  }
  if (!sent.length) return '';
  const danger = warns.some((w) => w.cls === 'danger');
  const flagged = warns.some((w) => w.label.includes('flagged'));
  return `<div class="callout ${danger ? 'red' : 'amber'}"><strong>Comfy Registry status.</strong> ${sent.join(' ')}${flagged ? ' ComfyUI Manager does not install flagged versions.' : ''} Check the pack before you update or install it.</div>`;
}

function gitRow(it) {
  const ignored = isIgnored(it.name);
  const eff = ignored ? it.status : gitEffective(it);
  const errKind = eff === 'error' ? gitErrorKind(it) : '';
  const st = eff === 'error'
    ? { label: GIT_ERROR_LABEL[errKind] || 'Check failed', cls: errKind === 'network' ? 'amber' : 'red' }
    : (GIT_STATUS[eff] || { label: eff, cls: 'grey' });
  const key = 'git:' + it.name;
  const open = state.expanded.has(key);
  const url = safeUrl(it.remote);
  const branch = it.detached ? '<span class="muted">detached</span>' : esc(it.branch || '–');
  const regPack = it.registry?.pack;
  const pin = pinFor(it.name);
  const note = noteFor(it.name);
  const row = `
    <tr class="row ${open ? 'expanded' : ''} ${ignored ? 'is-ignored' : ''}" data-expand="${esc(key)}">
      <td class="mono num">${regPack ? fmtCount(regPack.downloads) : '–'}</td>
      <td class="mono num">${regPack ? fmtCount(regPack.github_stars) : '–'}</td>
      <td class="col-node">
        <button class="expander" type="button" aria-expanded="${open}" aria-label="Toggle details for ${esc(it.name)}">${open ? '▾' : '▸'}</button><span class="folder">${esc(it.name)}</span>${it.dirty ? '<span class="mini-badge warn" title="Uncommitted changes in tracked files">local changes</span>' : ''}${it.tag_status === 'behind' ? `<span class="mini-badge warn" title="Local tag ${esc(it.local_tag || 'unknown')}, newest remote tag ${esc(it.remote_tag || 'unknown')}. The branch check compares commits only.">tag behind</span>` : ''}${it.registry ? `<span class="mini-badge reg" title="Installed and updatable using ComfyUI Manager.">ComfyUI Manager</span>` : ''}${ignored ? '<span class="mini-badge off" title="Hidden by your ignore list. Use the Ignored chip to see it.">ignored</span>' : ''}${pin ? `<span class="mini-badge pin${pinActive(it.name, it, 'git') ? '' : ' stale'}" title="${esc(pinTitle(it.name, it, 'git'))}">pinned</span>` : ''}${note ? `<span class="mini-badge note" title="${esc(note)}">note</span>` : ''}${registryWarnBadges(it)}
        ${editOverlapLine(it)}
      </td>
      <td><span class="badge ${st.cls}"${eff === 'error' && it.error ? ` title="${esc(it.error)}"` : ''}>${esc(st.label)}</span></td>
      <td>${branch}</td>
      <td class="nowrap">${esc(fmtDate(it.commit_date))}</td>
      <td class="nowrap">${esc(fmtDate(it.remote_commit_date))}</td>
      <td class="col-link">${url ? `<a class="repo-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer" title="${esc(url)}">Repo ↗</a>` : '–'}</td>
    </tr>`;
  return open ? row + `<tr class="detail-row"><td colspan="8">${gitDetail(it)}</td></tr>` : row;
}

function gitDetail(it) {
  const url = safeUrl(it.remote);
  const parts = [];
  const actions = [];
  const cmd = `git -C "${it.path}" pull --ff-only`;
  const ignored = isIgnored(it.name);
  const pin = pinFor(it.name);
  const pinOn = pinActive(it.name, it, 'git');

  if (url) actions.push(tile({ icon: 'ai', title: 'Ask AI about this update', sub: shortRepo(url), action: 'ai-review:' + it.name }));
  if (it.status === 'update-available') {
    if (!it.detached) {
      actions.push(tile({ icon: 'copy', title: 'Copy or run update', sub: 'Click to copy · hold 1.5s to run', copy: cmd, hold: it.name, tone: 'danger' }));
    }
  }
  const reg = it.registry;
  // Safety scan tile
  actions.push(tile({ icon: 'warn', title: 'Safety scan', sub: 'AI security review', action: 'safety-review:' + it.name }));
  // Safety tools tile
  actions.push(tile({ icon: 'shield', title: 'Safety tools', sub: 'run pip-audit and bandit checks', action: 'safety-tools-run:' + it.name }));
  // Compact quick actions: pin, ignore, copy pack name and open row.
  const rowUrl = location.origin + location.pathname + '#git?q=' + encodeURIComponent(it.name);
  const quick = quickControls({
    name: it.name, pin, pinOn, ignored,
    pinnedAt: pin ? pinLabel(pin) : '',
    current: (it.local_head || '').slice(0, 7) || 'this commit',
    packId: reg && reg.pack ? reg.pack.id : '',
    rowUrl, folderWord: 'node',
  });
  if (actions.length || quick) parts.push(actionBar(actions, quick));

  if (it.status === 'error') {
    parts.push(gitErrorCallout(it));
  }
  if (it.dirty) {
    parts.push(hint('warn', 'amber', '<strong>Local changes.</strong> Save or stash uncommitted files before you pull.'));
  }
  const overlapHtml = editOverlapDetail(it);
  if (overlapHtml) parts.push(overlapHtml);
  const regWarnHtml = registryWarnDetail(it);
  if (regWarnHtml) parts.push(regWarnHtml);
  const defaultShort = String(it.default_branch || '').replace(/^refs\/heads\//, '');
  if (it.note && !it.detached) parts.push(hint('warn', 'grey', esc(it.note)));
  if (it.tag_status === 'behind') {
    parts.push(hint('warn', 'amber', `<strong>Version tag behind.</strong> Local tag <code>${esc(it.local_tag)}</code>, newest remote tag <code>${esc(it.remote_tag)}</code>. The status check compares commits in your branch only.`));
  } else if (it.tag_status === 'ahead') {
    parts.push(hint('warn', 'blue', `Your local version tag <code>${esc(it.local_tag)}</code> is newer than the newest tag on the remote (<code>${esc(it.remote_tag)}</code>).`));
  }
  if (it.detached) {
    parts.push(hint('warn', 'blue', `<strong>Detached HEAD.</strong> This folder is on a fixed commit, not a branch. <code>git pull</code> does not update it.${defaultShort ? ` The check compares it with the remote default branch (<code>${esc(defaultShort)}</code>).` : ''}`));
  } else if (it.branch && defaultShort && it.branch !== defaultShort && !it.note) {
    parts.push(hint('warn', 'grey', `You are on branch <code>${esc(it.branch)}</code>. The remote default branch is <code>${esc(defaultShort)}</code>. New releases may be on the default branch.`));
  }
  if (pin && !pinOn) {
    parts.push(hint('warn', 'amber', `The pin is for ${esc(pinLabel(pin))}, but the local commit is now ${esc((it.local_head || '').slice(0, 7) || 'unknown')}. Pin again or remove the pin.`));
  } else if (pinOn && it.status === 'update-available') {
    parts.push(hint('warn', 'blue', `Pinned at ${esc(pinLabel(pin))}. The update alert is muted. Remove the pin to see it as an update again.`));
  }
  if (ignored) {
    parts.push(hint('warn', 'grey', 'This node is on your ignore list. It is hidden from the lists. Use the Show this node again button to undo.'));
  }
  parts.push(...historyHints(it.name, 'git'));

  if (reg && reg.pack) {
    const p = reg.pack;
    const ev = reg.evidence || [];
    parts.push(`
      <div class="detail-block registry-block">
                 <div class="info-line"><span class="mini-badge reg" title="Installed and updatable using ComfyUI Manager.">ComfyUI Manager</span> <code>${esc(p.id)}</code> (${esc(p.name || p.id)}) · latest version <code>${esc(p.version || 'unknown')}</code></div>
        ${ev.length ? `<details class="why"><summary>Why it matches in ComfyUI Manager (${ev.length})</summary><ul class="evidence-list">${ev.map((e) => `<li>${esc(e)}</li>`).join('')}</ul><p class="detail-note">Information only. The status still comes from git.</p></details>` : ''}
      </div>`);
  }

  if (it.status === 'up-to-date') {
    parts.push(hint('check', 'green', 'Up to date with the remote branch. Nothing to do.'));
  } else if (it.status === 'local-ahead') {
    const extra = it.ahead_count ? ` You have ${it.ahead_count} local commit${it.ahead_count === 1 ? '' : 's'} that are not on the remote.` : '';
    parts.push(hint('check', 'blue', `The remote head is already in your history. No pull needed.${extra}`));
  } else if (it.status === 'no-remote') {
    parts.push(hint('warn', 'grey', 'No origin remote. Updates cannot be checked.'));
  }

  parts.push(noteBlock(it.name));

  parts.push(`
    <div class="detail-grid">
      <div><span class="k">Remote</span>${url ? `<a class="link-btn" href="${esc(url)}" target="_blank" rel="noopener noreferrer"><code>${esc(it.remote)}</code></a>` : `<code>${esc(it.remote || '–')}</code>`}</div>
      <div><span class="k">Local commit</span><code>${esc(it.local_head || '–')}</code></div>
      <div><span class="k">Remote commit</span><code>${esc(it.remote_head || '–')}</code></div>
      <div><span class="k">Branch</span>${esc(it.branch || '(detached HEAD)')}${it.detached && defaultShort ? ` · remote default: ${esc(defaultShort)}` : ''}</div>
      <div><span class="k">Local version tag</span>${it.local_tag ? `<code>${esc(it.local_tag)}</code>${it.local_tag_distance ? ` · ${it.local_tag_distance} commit${it.local_tag_distance === 1 ? '' : 's'} after` : ''}` : '–'}</div>
      <div><span class="k">Newest remote tag</span>${it.remote_tag ? `<code>${esc(it.remote_tag)}</code>` : '–'}</div>
      <div><span class="k">Last local commit</span>${esc(fmtTime(it.commit_date))}</div>
      <div><span class="k">Last remote commit</span>${esc(fmtTime(it.remote_commit_date))}</div>
      <div><span class="k">Folder size</span>${esc(humanSize(it.size_bytes || 0))}</div>
            <div><span class="k">Path</span><button class="link-btn" type="button" data-action="open-folder:${esc(it.path)}"><code>${esc(it.path)}</code></button></div>
     </div>`);

  return `<div class="detail-inner">${parts.join('')}</div>`;
}

function renderGit() {
  const body = $('#git-body');
  if (!state.data) {
    body.innerHTML = '<tr class="empty-row"><td colspan="8">No check data yet. Click “Refresh checks” to run the first check.</td></tr>';
    $('#git-count').textContent = '';
    return;
  }
  const rows = gitFiltered();
  $('#git-count').textContent = `Showing ${rows.length} of ${state.data.git.items.length} git nodes.`;
  if (!rows.length) {
    body.innerHTML = '<tr class="empty-row"><td colspan="8">No git nodes match the current filter.</td></tr>';
    return;
  }
  body.innerHTML = rows.map(gitRow).join('');
}

/* ---------- manual table ---------- */

function renderManualChips(source = 'manual') {
  const p = ngKey(source);
  const d = state.data;
  const fallback = { total: 0, matched: 0, review: 0, unmatched: 0, older: 0, same: 0, newer: 0, unknown: 0, pinned: 0, ignored: 0 };
  const ms = d ? manualSummary(p) : fallback;
  const total = ms.total;
  const filterKey = p + 'Filter';
  const chips = [['all', 'All', total], ['matched', 'Matched', ms.matched]];
  if (ms.review) chips.push(['review', 'Check versions', ms.review]);
  chips.push(['unmatched', 'No match', ms.unmatched]);
  if (ms.older) chips.push(['older', 'Update available', ms.older]);
  if (ms.same) chips.push(['same', 'Up to date', ms.same]);
  if (ms.newer) chips.push(['newer', 'Local newer', ms.newer]);
  if (ms.unknown) chips.push(['unknown', 'Unknown version', ms.unknown]);
  let noteCount = 0, editsCount = 0, failedCount = 0;
  if (d) {
    const failed = loadFailedNames();
    for (const it of d.manual.items) {
      if (nonGitGroup(it) !== p || isIgnored(it.name)) continue;
      if (noteFor(it.name)) noteCount++;
      if (hasLocalEdits(it, p)) editsCount++;
      if (failed.has(it.name)) failedCount++;
    }
  }
  if (noteCount) chips.push(['has-note', 'Has note', noteCount]);
  if (editsCount) chips.push(['local-edits', 'Local edits', editsCount]);
  if (failedCount) chips.push(['load-failed', 'Load failed', failedCount]);
  if (ms.pinned) chips.push(['pinned', 'Pinned', ms.pinned]);
  if (ms.ignored) chips.push(['ignored', 'Ignored', ms.ignored]);
  if (!chips.some(([key]) => key === state[filterKey])) state[filterKey] = 'all';
  const el = $('#' + p + '-chips');
  if (!el) return;
  el.innerHTML = chips.map(([key, label, count]) => {
    const active = state[filterKey] === key;
    const cls = ['chip'];
    if (active) cls.push('active');
    if (key === 'pinned' && count > 0) cls.push('pinned-chip', 'has-items');
    return `<button type="button" class="${cls.join(' ')}" data-filter="${key}" aria-pressed="${active}" title="${esc(MANUAL_CHIP_HELP[key] || '')}">${esc(label)} <span class="chip-count">${count}</span></button>`;
  }).join('');
}
function manualFiltered(source = 'manual') {
  const d = state.data;
  if (!d) return [];
  const p = ngKey(source);
  const filterKey = p + 'Filter';
  const sortKey = p + 'Sort';
  const q = state[p + 'Query'].trim().toLowerCase();
  const flt = state[filterKey];
  const failed = loadFailedNames();
  const rows = d.manual.items.filter((it) => {
    if (nonGitGroup(it) !== p) return false;
    const ignored = isIgnored(it.name);
    if (flt === 'ignored') {
      if (!ignored) return false;
    } else {
      if (ignored) return false;
      const vs = manualEffective(it);
      if (flt === 'pinned') {
        if (!pinActive(it.name, it, 'manual')) return false;
      }       else if (flt === 'has-note' && !noteFor(it.name)) return false;
      else if (flt === 'local-edits' && !hasLocalEdits(it, p)) return false;
      else if (flt === 'load-failed' && !failed.has(it.name)) return false;
      else if (flt === 'matched' && !it.matched) return false;
      else if (flt === 'unmatched' && it.matched) return false;
      else if (flt === 'review' && !(it.matched && (it.confidence === 'review' || vs === 'review'))) return false;
      else if (flt === 'unknown' && !(it.matched && (vs === 'local-version-unknown' || vs === 'unknown'))) return false;
      else if ((flt === 'older' || flt === 'same' || flt === 'newer') && vs !== flt) return false;
    }
    if (!q) return true;
    const pack = it.pack || {};
    return [
      it.name, pack.id, pack.name, pack.version,
      (it.evidence || []).join(' '),
      it.local && it.local.project_name,
      registryWarnList(it).map((w) => w.label).join(' '),
      noteFor(it.name),
    ].join(' ').toLowerCase().includes(q);
  });
  const rankMatch = (it) => (it.matched ? (it.confidence === 'high' ? 0 : 1) : 2);
  const rankVer = (it) => ({
    older: 0, review: 1, same: 2, newer: 3, 'local-version-unknown': 4, unknown: 5,
  }[it.version_state] ?? 6);
  const sort = state[sortKey];
  if (sort === 'name') {
    rows.sort((a, b) => a.name.localeCompare(b.name));
  } else if (sort === 'version-first') {
    rows.sort((a, b) => (rankVer(a) - rankVer(b)) || a.name.localeCompare(b.name));
  } else if (sort === 'size') {
    rows.sort((a, b) => (b.size_bytes || 0) - (a.size_bytes || 0) || a.name.localeCompare(b.name));
  } else if (sort === 'downloads') {
    rows.sort((a, b) => ((b.pack?.downloads) || 0) - ((a.pack?.downloads) || 0) || a.name.localeCompare(b.name));
  } else if (sort === 'stars') {
    rows.sort((a, b) => ((b.pack?.github_stars) || 0) - ((a.pack?.github_stars) || 0) || a.name.localeCompare(b.name));
  } else {
    rows.sort((a, b) => (rankMatch(a) - rankMatch(b)) || (rankVer(a) - rankVer(b)) || a.name.localeCompare(b.name));
  }
  return rows;
}

function manualRow(it, source = 'manual') {
  const p = ngKey(source);
  const key = p + ':' + it.name;
  const open = state.expanded.has(key);
  const pack = it.pack;
  const ignored = isIgnored(it.name);
  const pin = pinFor(it.name);
  const note = noteFor(it.name);
  const matchKey = !it.matched ? 'unmatched' : (it.confidence === 'review' ? 'review' : 'matched');
  const badge = matchKey === 'unmatched'
    ? `<span class="badge grey" title="${esc(MANUAL_CHIP_HELP.unmatched)}">No match</span>`
    : matchKey === 'review'
      ? `<span class="badge amber" title="${esc(MANUAL_CHIP_HELP.review)}">Possible match</span>`
      : `<span class="badge green" title="${esc(MANUAL_CHIP_HELP.matched)}">Matched</span>`;

  const repoUrl = pack ? safeUrl(pack.repository) : '';
  const evidence = it.evidence && it.evidence.length
    ? it.evidence[0]
    : (it.matched ? '' : 'No pack in ComfyUI Manager has this name or repository.');
  const stateKey = ignored ? it.version_state : manualEffective(it);
  const v = VERSION_STATE[stateKey];
  const vTip = stateKey === 'local-version-unknown' ? MANUAL_CHIP_HELP.unknown : (MANUAL_CHIP_HELP[stateKey] || '');
  const vTipAttr = vTip ? ` title="${esc(vTip)}"` : '';
  const versionBadge = v ? `<span class="badge ${v[0]}"${vTipAttr}>${esc(v[1])}</span>` : '<span class="muted">–</span>';

  const row = `
    <tr class="row ${open ? 'expanded' : ''} ${ignored ? 'is-ignored' : ''}" data-expand="${esc(key)}">
      <td class="mono num">${pack ? fmtCount(pack.downloads) : '–'}</td>
      <td class="mono num">${pack ? fmtCount(pack.github_stars) : '–'}</td>
      <td class="col-node">
        <button class="expander" type="button" aria-expanded="${open}" aria-label="Toggle details for ${esc(it.name)}">${open ? '▾' : '▸'}</button><span class="folder">${esc(it.name)}</span>${ignored ? '<span class="mini-badge off" title="Hidden by your ignore list. Use the Ignored chip to see it.">ignored</span>' : ''}${pin ? `<span class="mini-badge pin${pinActive(it.name, it, 'manual') ? '' : ' stale'}" title="${esc(pinTitle(it.name, it, 'manual'))}">pinned</span>` : ''}${note ? `<span class="mini-badge note" title="${esc(note)}">note</span>` : ''}${registryWarnBadges(it)}
        ${editOverlapLine(it)}
      </td>
      <td>${badge}</td>
      <td>${pack ? `<div class="pack-name">${esc(pack.name || pack.id)}</div><div class="pack-id mono">${esc(pack.id)}</div>` : '<span class="muted">–</span>'}</td>
      <td class="mono">${pack ? esc(pack.version || '–') : '–'}</td>
      <td class="mono">${it.local && it.local.version ? esc(it.local.version) : '–'}</td>
      <td>${versionBadge}</td>
      <td class="evidence-cell">${esc(evidence)}</td>
      <td class="col-link">${repoUrl ? `<a class="repo-link" href="${esc(repoUrl)}" target="_blank" rel="noopener noreferrer">Repo ↗</a>` : '–'}</td>
    </tr>`;
  return open ? row + `<tr class="detail-row"><td colspan="10">${manualDetail(it, p)}</td></tr>` : row;
}

function manualDetail(it, source = 'manual') {
  const p = ngKey(source);
  const pack = it.pack;
  const local = it.local || {};
  const mgr = it.manager_label || {};
  const ignored = isIgnored(it.name);
  const pin = pinFor(it.name);
  const pinOn = pinActive(it.name, it, 'manual');
  const parts = [];
  const actions = [];
  const repoUrl = pack ? safeUrl(pack.repository) : '';

  if (repoUrl) actions.push(tile({ icon: 'ai', title: 'Ask AI about this update', sub: shortRepo(repoUrl), action: 'ai-review:' + it.name }));
  // Compact quick actions: pin, ignore, copy pack name and open row.
  const rowUrlM = location.origin + location.pathname + '#' + p + '?q=' + encodeURIComponent(it.name);
  const quick = quickControls({
    name: it.name, pin, pinOn, ignored,
    pinnedAt: pin ? pinLabel(pin) : '',
    current: local.version || 'unknown',
    packId: it.matched && pack ? pack.id : '',
    rowUrl: rowUrlM, folderWord: 'folder',
  });
  if (actions.length || quick) parts.push(actionBar(actions, quick));

  const v = VERSION_STATE[ignored ? it.version_state : manualEffective(it)];
  if (pin && !pinOn) {
    parts.push(hint('warn', 'amber', `The pin is for ${esc(pinLabel(pin))}, but the local version is now ${esc((local.version || 'unknown'))}. Pin again or remove the pin.`));
  } else if (pinOn && it.version_state === 'older') {
    parts.push(hint('warn', 'blue', `Pinned at ${esc(pinLabel(pin))}. The “Update available” alert is muted. Remove the pin to see it again.`));
  } else if (pinOn) {
    parts.push(hint('warn', 'blue', `Pinned at ${esc(pinLabel(pin))}. Remove the pin to clear this status.`));
  }
  if (ignored) {
    parts.push(hint('warn', 'grey', 'This folder is on your ignore list. It is hidden from the lists. Use the Show this folder again button to undo.'));
  }
  if (!it.matched) {
    parts.push(`<div class="callout grey"><strong>No matching pack in ComfyUI Manager.</strong> ComfyUI Manager cannot update this folder. Update it by hand from its source.</div>`);
  } else if (it.confidence === 'review') {
    parts.push('<div class="callout amber"><strong>Possible match. Check it first.</strong> Compare the folder’s <code>pyproject.toml</code> project name and repository URL with the ComfyUI Manager pack. If they differ, this is not the same node.</div>');
} else {
    parts.push(p === 'manager'
      ? '<div class="callout blue"><strong>ComfyUI Manager installed this pack.</strong> Use ComfyUI Manager to update it.</div>'
      : '<div class="callout blue"><strong>Manager can update this pack.</strong> Back up the folder, remove it from <code>custom_nodes</code>, then install it in ComfyUI Manager.</div>');
    if (v) parts.push(hint('warn', v[0], `Your folder version <code>${esc(local.version || 'unknown')}</code>: <strong>${esc(v[1])}</strong>.`));
  }

  const ev = it.evidence || [];
  if (ev.length) {
    parts.push(`<details class="why"><summary>Why it matches (${ev.length})</summary><ul class="evidence-list">${ev.map((e) => `<li>${esc(e)}</li>`).join('')}</ul></details>`);
  }

  const mgrText = mgr.install_method
    ? `<code>${esc(mgr.install_method)}</code> / version <code>${esc(mgr.version || 'unknown')}</code>`
    : 'not in the latest Manager snapshot';
  const regWarnHtml = registryWarnDetail(it);
  if (regWarnHtml) parts.push(regWarnHtml);
  const overlapHtml = editOverlapDetail(it);
  if (overlapHtml) parts.push(overlapHtml);
  parts.push(noteBlock(it.name));
  parts.push(...historyHints(it.name, 'manual'));

  parts.push(`
    <div class="detail-grid">
      <div><span class="k">Path</span><button class="link-btn" type="button" data-action="open-folder:${esc(it.path)}"><code>${esc(it.path)}</code></button></div>
      <div><span class="k">Folder size</span>${esc(humanSize(it.size_bytes || 0))}</div>
      <div><span class="k">Manager state now</span>${mgrText}</div>
      ${pack ? `<div><span class="k">Pack</span><code>${esc(pack.id)}</code> · latest <code>${esc(pack.version || 'unknown')}</code></div>` : ''}
      ${pack ? `<div><span class="k">Repository</span>${repoUrl ? `<a href="${esc(repoUrl)}" target="_blank" rel="noopener noreferrer">${esc(pack.repository)}</a>` : esc(pack.repository || '–')}</div>` : ''}
      ${local.project_name ? `<div><span class="k">pyproject.toml</span>name <code>${esc(local.project_name)}</code>${local.version ? ` · version <code>${esc(local.version)}</code>` : ''}</div>` : ''}
    </div>`);

  return `<div class="detail-inner">${parts.join('')}</div>`;
}

function renderManual(source = 'manual') {
  const p = ngKey(source);
  const isMgr = p === 'manager';
  const body = $('#' + p + '-body');
  const note = $('#' + p + '-note');
  const countEl = $('#' + p + '-count');
  if (!state.data) {
    if (body) body.innerHTML = '<tr class="empty-row"><td colspan="10">No check data yet. Click “Refresh checks” to run the first check.</td></tr>';
    if (countEl) countEl.textContent = '';
    if (note) note.textContent = '';
    return;
  }
  if (!body || !note) return;
  const reg = state.data.manual.registry || {};
  if (reg.pack_count) {
    let stale = '';
    if (reg.cache_mtime) {
      const ageDays = (Date.now() - new Date(reg.cache_mtime).getTime()) / 86400000;
      if (ageDays > 7) stale = ` <span class="badge amber">${Math.floor(ageDays)} days old — open ComfyUI Manager to refresh</span>`;
    }
    note.innerHTML = `<strong>ComfyUI Manager cache:</strong> ${Number(reg.pack_count).toLocaleString()} packs · cached ${esc(fmtTime(reg.cache_mtime))}${stale} · <span class="muted">Matches use folder name and <code>pyproject.toml</code> only.</span>`;
  } else {
    note.innerHTML = '<strong>No ComfyUI Manager cache found.</strong> Start ComfyUI Manager once so it downloads the pack list, then refresh this page.';
  }
  const rows = manualFiltered(p);
  const groupTotal = state.data.manual.items.filter((it) => nonGitGroup(it) === p).length;
  if (countEl) countEl.textContent = `Showing ${rows.length} of ${groupTotal} ${isMgr ? 'ComfyUI Manager installs' : 'manual folders'}.`;
  if (!rows.length) {
    body.innerHTML = `<tr class="empty-row"><td colspan="10">No ${isMgr ? 'ComfyUI Manager installs' : 'manual folders'} match the current filter.</td></tr>`;
    return;
  }
  body.innerHTML = rows.map((it) => manualRow(it, p)).join('');
}

/* ---------- all nodes table ---------- */

const ALL_SOURCE_LABEL = { git: 'Git', manager: 'ComfyUI Manager', manual: 'Manual' };

function allItems() {
  const d = state.data;
  if (!d) return [];
  const out = [];
  for (const it of d.git.items) out.push({ it, source: 'git' });
  for (const it of d.manual.items) out.push({ it, source: nonGitGroup(it) });
  out.sort((a, b) => a.it.name.localeCompare(b.it.name));
  return out;
}

function renderAllChips() {
  const items = allItems();
  const counts = { all: 0, git: 0, manager: 0, manual: 0, older: 0, hasNote: 0, localEdits: 0, loadFailed: 0, ignored: 0 };
  const failed = loadFailedNames();
  for (const { it, source } of items) {
    if (isIgnored(it.name)) { counts.ignored++; continue; }
    counts.all++;
    counts[source]++;
    if (source !== 'git' && manualEffective(it) === 'older') counts.older++;
    if (noteFor(it.name)) counts.hasNote++;
    if (hasLocalEdits(it, source)) counts.localEdits++;
    if (failed.has(it.name)) counts.loadFailed++;
  }
  const chips = [['all', 'All', counts.all]];
  for (const key of ['git', 'manager', 'manual']) chips.push([key, ALL_SOURCE_LABEL[key], counts[key]]);
  if (counts.older) chips.push(['older', 'Update available', counts.older]);
  if (counts.hasNote) chips.push(['has-note', 'Has note', counts.hasNote]);
  if (counts.localEdits) chips.push(['local-edits', 'Local edits', counts.localEdits]);
  if (counts.loadFailed) chips.push(['load-failed', 'Load failed', counts.loadFailed]);
  if (counts.ignored) chips.push(['ignored', 'Ignored', counts.ignored]);
  if (!chips.some(([key]) => key === state.allFilter)) state.allFilter = 'all';
  const el = $('#all-chips');
  if (!el) return;
  el.innerHTML = chips.map(([key, label, count]) => {
    const active = state.allFilter === key;
    return `<button type="button" class="chip${active ? ' active' : ''}" data-filter="${key}" aria-pressed="${active}">${esc(label)} <span class="chip-count">${count}</span></button>`;
  }).join('');
}

function allRow(it, source) {
  const sourceBadge = source === 'git'
    ? '<span class="badge blue">Git</span>'
    : source === 'manager'
      ? '<span class="badge green">ComfyUI Manager</span>'
      : '<span class="badge grey">Manual</span>';
  const pinKind = source === 'git' ? 'git' : 'manual';
  let statusBadge = '<span class="muted">–</span>';
  let local = '–';
  let latest = '–';
  let packText = '–';
  let repo = '';
  if (source === 'git') {
    const st = GIT_STATUS[gitEffective(it)];
    if (st) statusBadge = `<span class="badge ${st.cls}">${esc(st.label)}</span>`;
    local = it.local_commit || it.branch || '–';
    const pack = it.registry && it.registry.pack ? it.registry.pack : null;
    if (pack) { latest = pack.version || '–'; packText = esc(pack.name || pack.id || '–'); }
    repo = safeUrl(it.remote || (pack && pack.repository) || '');
  } else {
    const v = VERSION_STATE[manualEffective(it)];
    if (v) statusBadge = `<span class="badge ${v[0]}">${esc(v[1])}</span>`;
    local = (it.local && it.local.version) || '–';
    if (it.pack) { latest = it.pack.version || '–'; packText = esc(it.pack.name || it.pack.id || '–'); }
    repo = safeUrl((it.pack && it.pack.repository) || (it.local && it.local.repository) || '');
  }
  const badges = [];
  if (isIgnored(it.name)) badges.push('<span class="mini-badge off">ignored</span>');
  const pin = pinFor(it.name);
  if (pin) badges.push(`<span class="mini-badge pin${pinActive(it.name, it, pinKind) ? '' : ' stale'}" title="${esc(pinTitle(it.name, it, pinKind))}">pinned</span>`);
  if (noteFor(it.name)) badges.push(`<span class="mini-badge note" title="${esc(noteFor(it.name))}">note</span>`);
  const warnBadges = registryWarnBadges(it);
  if (warnBadges) badges.push(warnBadges);
  return `
    <tr class="row" data-all-source="${source}" data-all-name="${esc(it.name)}" title="Open this folder in its own tab">
      <td class="col-node"><span class="folder">${esc(it.name)}</span>${badges.join('')}${editOverlapLine(it)}</td>
      <td>${sourceBadge}</td>
      <td>${statusBadge}</td>
      <td class="mono">${esc(local)}</td>
      <td class="mono">${esc(latest)}</td>
      <td>${packText}</td>
      <td class="col-link">${repo ? `<a class="repo-link" href="${esc(repo)}" target="_blank" rel="noopener noreferrer">Repo ↗</a>` : '–'}</td>
    </tr>`;
}

function renderAllNodes() {
  renderAllChips();
  const body = $('#all-body');
  const countEl = $('#all-count');
  if (!body) return;
  if (!state.data) {
    body.innerHTML = '<tr class="empty-row"><td colspan="7">No check data yet. Click “Refresh checks” to run the first check.</td></tr>';
    if (countEl) countEl.textContent = '';
    return;
  }
  const q = state.allQuery.trim().toLowerCase();
  const failed = loadFailedNames();
  const rows = allItems().filter(({ it, source }) => {
    const ignored = isIgnored(it.name);
    const filter = state.allFilter;
    if (filter === 'ignored') {
      if (!ignored) return false;
    } else {
      if (ignored) return false;
      if (filter === 'older') {
        if (source === 'git' || manualEffective(it) !== 'older') return false;
      } else if (filter === 'has-note') {
        if (!noteFor(it.name)) return false;
      } else if (filter === 'local-edits') {
        if (!hasLocalEdits(it, source)) return false;
      } else if (filter === 'load-failed') {
        if (!failed.has(it.name)) return false;
      } else if (filter !== 'all' && source !== filter) return false;
    }
    if (!q) return true;
    const pack = (source === 'git' ? (it.registry && it.registry.pack) : it.pack) || {};
    const status = source === 'git'
      ? ((GIT_STATUS[gitEffective(it)] || {}).label || it.status || '')
      : ((VERSION_STATE[manualEffective(it)] || [])[1] || it.version_state || '');
    return [
      it.name, ALL_SOURCE_LABEL[source], status,
      pack.id, pack.name, pack.version,
      it.remote, it.local && it.local.project_name,
      registryWarnList(it).map((w) => w.label).join(' '),
      noteFor(it.name),
    ].join(' ').toLowerCase().includes(q);
  });
  if (countEl) countEl.textContent = `Showing ${rows.length} of ${state.data.git.items.length + state.data.manual.items.length} nodes.`;
  if (!rows.length) {
    body.innerHTML = '<tr class="empty-row"><td colspan="7">No nodes match the current filter.</td></tr>';
    return;
  }
  body.innerHTML = rows.map(({ it, source }) => allRow(it, source)).join('');
}

function openAllRow(source, name) {
  if (!source || !name) return;
  const p = source === 'git' ? 'git' : ngKey(source);
  state.expanded.add(p + ':' + name);
  if (p === 'git') {
    state.gitFilter = 'all';
    state.gitQuery = name;
    const el = $('#git-search');
    if (el) el.value = name;
    renderGitChips();
    renderGit();
    setTab('git');
  } else {
    state[p + 'Filter'] = 'all';
    state[p + 'Query'] = name;
    const el = $('#' + p + '-search');
    if (el) el.value = name;
    renderManualChips(p);
    renderManual(p);
    setTab(p);
  }
}

const NODE_SOURCE_LABEL = { git: 'Git', 'manager-registry': 'ComfyUI Manager', manual: 'Manual' };

function nodeSourceBadge(source) {
  if (source === 'git') return '<span class="badge blue">Git</span>';
  if (source === 'manager-registry') return '<span class="badge green">ComfyUI Manager</span>';
  return '<span class="badge grey">Manual</span>';
}

function nodeOpenAttrs(source, name) {
  const s = source === 'git' ? 'git' : (source === 'manager-registry' ? 'manager' : 'manual');
  return `data-open-source="${s}" data-open-name="${esc(name)}"`;
}

function renderLoadFailures() {
  const body = $('#load-failures-body');
  const note = $('#load-failures-note');
  const countEl = $('#load-failures-count');
  if (!body) return;
  const d = state.data;
  const lf = d && d.load_failures ? d.load_failures : null;
  if (note) {
    if (!d) note.innerHTML = '';
    else if (!lf) note.innerHTML = '<strong>No load-failure data in this saved check.</strong> Click “Refresh checks” to read the newest ComfyUI log.';
    else if (!lf.log_file) note.innerHTML = '<strong>No ComfyUI log file found.</strong> Put the log folder in <code>COMFYUI_LOG_DIR</code> or in <code>log_dir</code> of <code>config.json</code>, then refresh.';
    else note.innerHTML = `<strong>Log file:</strong> <code>${esc(lf.log_file)}</code> · changed ${esc(fmtTime(lf.log_mtime))}`;
  }
  if (!d) {
    body.innerHTML = '<tr class="empty-row"><td colspan="3">No check data yet. Click “Refresh checks” to run the first check.</td></tr>';
    if (countEl) countEl.textContent = '';
    return;
  }
  const items = (lf && lf.items) || [];
  const q = state.loadFailuresQuery.trim().toLowerCase();
  const rows = items.filter((it) => {
    if (!q) return true;
    return [it.name, NODE_SOURCE_LABEL[it.source] || it.source, it.reason].join(' ').toLowerCase().includes(q);
  });
  if (countEl) countEl.textContent = `Showing ${rows.length} of ${items.length} failed ${items.length === 1 ? 'node' : 'nodes'}.`;
  if (!rows.length) {
    let msg = 'No load failures match the search.';
    if (!items.length) msg = (lf && lf.log_file) ? 'No load failures found in the newest ComfyUI log.' : 'No load failures to show.';
    body.innerHTML = `<tr class="empty-row"><td colspan="3">${esc(msg)}</td></tr>`;
    return;
  }
  body.innerHTML = rows.map((it) => `<tr class="row static-row"><td class="col-node"><button class="link-btn" type="button" ${nodeOpenAttrs(it.source, it.name)}>${esc(it.name)}</button></td><td>${nodeSourceBadge(it.source)}</td><td class="wrap-cell">${esc(it.reason || 'No reason in the log.')}</td></tr>`).join('');
}

function renderDuplicates() {
  const body = $('#duplicates-body');
  const countEl = $('#duplicates-count');
  if (!body) return;
  if (!state.data) {
    body.innerHTML = '<tr class="empty-row"><td colspan="3">No check data yet. Click “Refresh checks” to run the first check.</td></tr>';
    if (countEl) countEl.textContent = '';
    return;
  }
  const dup = state.data.duplicates;
  if (!dup) {
    body.innerHTML = '<tr class="empty-row"><td colspan="3">No duplicate data in this saved check. Click “Refresh checks” to run it.</td></tr>';
    if (countEl) countEl.textContent = '';
    return;
  }
  const groups = dup.groups || [];
  const q = state.duplicatesQuery.trim().toLowerCase();
  const whyLines = (g) => (g.match_on || []).map((m) => m.type === 'pack'
    ? `Same pack id: ${m.value}${m.name && m.name !== m.value ? ' (' + m.name + ')' : ''}`
    : 'Same repository');
  const repoOf = (g) => {
    const m = (g.match_on || []).find((x) => x.type === 'repo');
    if (m) return m.value;
    const f = (g.folders || []).find((x) => x.repository);
    return f ? f.repository : '';
  };
  const rows = groups.filter((g) => {
    if (!q) return true;
    const text = [
      ...(g.folders || []).map((f) => [f.name, f.repository, f.version, f.commit].join(' ')),
      ...whyLines(g), repoOf(g),
    ].join(' ').toLowerCase();
    return text.includes(q);
  });
  const folderTotal = groups.reduce((n, g) => n + ((g.folders || []).length), 0);
  if (countEl) countEl.textContent = `Showing ${rows.length} of ${groups.length} duplicate ${groups.length === 1 ? 'group' : 'groups'} (${folderTotal} folders).`;
  if (!rows.length) {
    const msg = groups.length ? 'No duplicate groups match the search.' : 'No duplicate installs found.';
    body.innerHTML = `<tr class="empty-row"><td colspan="3">${esc(msg)}</td></tr>`;
    return;
  }
  body.innerHTML = rows.map((g) => {
    const foldersHtml = (g.folders || []).map((f) => {
      const ver = f.version || f.commit || '';
      return `<div class="dup-item"><button class="link-btn" type="button" ${nodeOpenAttrs(f.source, f.name)}>${esc(f.name)}</button> ${nodeSourceBadge(f.source)}${ver ? ` <span class="mono muted">${esc(ver)}</span>` : ''}</div>`;
    }).join('');
    const whyHtml = whyLines(g).map((line) => `<div>${esc(line)}</div>`).join('');
    const repo = repoOf(g);
    const link = safeUrl(repo);
    const repoHtml = !repo ? '–' : (link ? `<a class="repo-link" href="${esc(link)}" target="_blank" rel="noopener noreferrer">${esc(shortRepo(repo))} ↗</a>` : esc(shortRepo(repo)));
    return `<tr class="row static-row"><td class="col-node"><div class="dup-list">${foldersHtml}</div></td><td class="wrap-cell">${whyHtml}</td><td class="col-link wrap-cell">${repoHtml}</td></tr>`;
  }).join('');
}

const DISABLED_KIND_LABEL = {
  'disabled-dir': 'in the .disabled folder',
  suffix: 'folder name ends with .disabled',
};

function renderDisabled() {
  const body = $('#disabled-body');
  if (!body) return;
  const countEl = $('#disabled-count');
  const d = state.data;
  const sec = d && d.disabled ? d.disabled : null;
  const items = (sec && sec.items) || [];
  const counts = {
    all: items.length,
    active: items.filter((x) => x.also_active).length,
    only: items.filter((x) => !x.also_active).length,
  };
  const chipsEl = $('#disabled-chips');
  if (chipsEl) {
    const chips = [['all', 'All', counts.all], ['also-active', 'Also active', counts.active], ['only', 'Disabled only', counts.only]];
    if (!chips.some(([key]) => key === state.disabledFilter)) state.disabledFilter = 'all';
    chipsEl.innerHTML = chips.map(([key, label, count]) => {
      const active = state.disabledFilter === key;
      return `<button type="button" class="chip${active ? ' active' : ''}" data-filter="${key}" aria-pressed="${active}" title="${esc(DISABLED_CHIP_HELP[key] || '')}">${esc(label)} <span class="chip-count">${count}</span></button>`;
    }).join('');
  }
  if (!d) {
    body.innerHTML = '<tr class="empty-row"><td colspan="5">No check data yet. Click “Refresh checks” to run the first check.</td></tr>';
    if (countEl) countEl.textContent = '';
    return;
  }
  if (!sec) {
    body.innerHTML = '<tr class="empty-row"><td colspan="5">No disabled-folder data in this saved check. Click “Refresh checks” to run it.</td></tr>';
    if (countEl) countEl.textContent = '';
    return;
  }
  const q = state.disabledQuery.trim().toLowerCase();
  const rows = items.filter((it) => {
    if (state.disabledFilter === 'also-active' && !it.also_active) return false;
    if (state.disabledFilter === 'only' && it.also_active) return false;
    if (!q) return true;
    const pack = it.pack || {};
    const activeText = (it.active || []).map((a) => `${a.name} ${NODE_SOURCE_LABEL[a.source] || a.source}`).join(' ');
    return [it.name, it.base_name, it.path, DISABLED_KIND_LABEL[it.kind] || it.kind, it.version || '',
      pack.id, pack.name, pack.version, activeText].join(' ').toLowerCase().includes(q);
  });
  if (countEl) countEl.textContent = `Showing ${rows.length} of ${items.length} disabled folders. ${counts.active} also have an active copy.`;
  if (!rows.length) {
    const msg = items.length ? 'No disabled folders match the current filter.' : 'No disabled folders found.';
    body.innerHTML = `<tr class="empty-row"><td colspan="5">${esc(msg)}</td></tr>`;
    return;
  }
  body.innerHTML = rows.map((it) => {
    const active = it.active || [];
    const activeHtml = active.length
      ? active.map((a) => `<div class="dup-item"><button class="link-btn" type="button" ${nodeOpenAttrs(a.source, a.name)}>${esc(a.name)}</button> ${nodeSourceBadge(a.source)}</div>`).join('')
      : '<span class="muted">No active copy found</span>';
    const stateBadge = it.also_active
      ? '<span class="badge amber" title="An active folder has the same base name, pack id or repository URL.">Also active</span>'
      : '<span class="badge grey" title="No active folder has the same base name, pack id or repository URL.">Disabled only</span>';
    const pack = it.pack || {};
    const packHtml = pack.id ? `<div class="pack-name">${esc(pack.name || pack.id)}</div><div class="pack-id mono">${esc(pack.id)}</div>` : '<span class="muted">–</span>';
    return `<tr class="row static-row"><td class="col-node"><div><span class="folder">${esc(it.name)}</span></div><div class="muted">${esc(DISABLED_KIND_LABEL[it.kind] || it.kind)} · <button class="link-btn" type="button" data-action="open-folder:${esc(it.path)}">Open folder</button></div></td><td>${stateBadge}</td><td class="wrap-cell"><div class="dup-list">${activeHtml}</div></td><td>${packHtml}</td><td class="mono">${esc(it.version || '–')}</td></tr>`;
  }).join('');
}

function renderChanges() {
  const body = $('#changes-body');
  if (!state.data) {
    body.innerHTML = '<p class="muted">No check data yet.</p>';
    return;
  }
  const ch = state.data.changes;
  if (!ch) {
    body.innerHTML = '<p class="muted">No previous check to compare with. Run another refresh to see changes.</p>';
    return;
  }
  const prevAt = ch.previous_generated_at ? fmtTime(ch.previous_generated_at) : 'previous check';
  const parts = [];
  parts.push(`<p class="changes-note">Comparing with check from ${esc(prevAt)}.</p>`);

  function section(title, items, renderFn) {
    if (!items || !items.length) return '';
    return `<div class="changes-section"><h3>${esc(title)} <span class="chip-count">${items.length}</span></h3><ul class="changes-list">${items.map(renderFn).join('')}</ul></div>`;
  }

  // Old saved results may list a folder that still exists under disabled as removed.
  const disabledKeys = new Set();
  for (const it of ((state.data.disabled || {}).items || [])) {
    for (const value of [it.name, it.base_name]) {
      const key = String(value || '').trim().toLowerCase();
      if (key) disabledKeys.add(key);
    }
  }
  const moved = [];
  const movedSeen = new Set();
  for (const name of (ch.disabled_nodes || [])) {
    const key = String(name || '').trim().toLowerCase();
    if (key && !movedSeen.has(key)) { movedSeen.add(key); moved.push(name); }
  }
  const removed = [];
  for (const name of (ch.removed_nodes || [])) {
    const key = String(name || '').trim().toLowerCase();
    if (disabledKeys.has(key)) {
      if (!movedSeen.has(key)) { movedSeen.add(key); moved.push(name); }
    } else {
      removed.push(name);
    }
  }

  parts.push(section('New nodes', ch.new_nodes, (n) => `<li class="change-new">+ ${esc(n)}</li>`));
  parts.push(section('Moved to disabled', moved, (n) => `<li class="change-disabled">→ <strong>${esc(n)}</strong> moved to disabled (still on disk; see the Disabled tab)</li>`));
  parts.push(section('Removed nodes', removed, (n) => `<li class="change-removed">− ${esc(n)}</li>`));
  parts.push(section('Git status changes', ch.git_status_changes, (c) => `<li><strong>${esc(c.name)}</strong>: ${esc(c.old)} → ${esc(c.new)}</li>`));
  parts.push(section('ComfyUI Manager match changes', ch.registry_changes, (c) => `<li><strong>${esc(c.name)}</strong>: ${esc(c.old)} → ${esc(c.new)}</li>`));
  parts.push(section('Version state changes', ch.version_state_changes, (c) => `<li><strong>${esc(c.name)}</strong>: ${esc(historyStateLabel(c.old))} → ${esc(historyStateLabel(c.new))}</li>`));
  parts.push(section('Dirty state changes', ch.dirty_changes, (c) => `<li><strong>${esc(c.name)}</strong>: ${c.old ? 'dirty' : 'clean'} → ${c.new ? 'dirty' : 'clean'}</li>`));

  const hasAny = (ch.new_nodes || []).length || moved.length || removed.length ||
    (ch.git_status_changes || []).length || (ch.registry_changes || []).length ||
    (ch.version_state_changes || []).length || (ch.dirty_changes || []).length;
  if (!hasAny) {
    parts.push('<p class="muted">No changes since the last check.</p>');
  }
  body.innerHTML = parts.join('');
}


/* ---------- check history ---------- */

function historyStateLabel(value) {
  const known = VERSION_STATE[value];
  return known ? known[1] : (value || 'unknown');
}

function historyDays(n) {
  return n.waiting_days ? `${n.waiting_days} day${n.waiting_days === 1 ? '' : 's'}` : 'less than a day';
}

function renderHistory() {
  const body = $('#history-body');
  if (!body) return;
  const h = state.history;
  if (!h || !h.total_runs) {
    body.innerHTML = '<p class="muted">No check history yet. Click “Refresh checks” to save the first record. Later records are added only when a node status or manual version changes.</p>';
    return;
  }
  const parts = [];
  parts.push(`<p class="changes-note">Saved ${h.total_runs} change${h.total_runs === 1 ? '' : 's'} in <code>data/history.json</code> on this computer (a record is added only when a git node status or a manual version changes; last 60 kept). History is not included in Export JSON.</p>`);

  const runs = h.runs || [];
  if (runs.length) {
    parts.push(`<div class="changes-section"><h3>Recent checks <span class="chip-count">${runs.length}</span></h3>
      <div class="table-wrap"><table class="data-table history-table"><thead><tr><th>Check time</th><th class="h-num">Took</th><th class="h-num">Git updates</th><th class="h-num">Failed checks</th><th class="h-num">Git nodes</th><th class="h-num">Manual folders</th></tr></thead><tbody>${runs.map((r) => {
        const gc = r.git_counts || {};
        const took = (r.duration_seconds === null || r.duration_seconds === undefined) ? '–' : `${r.duration_seconds}s`;
        return `<tr><td class="nowrap">${esc(fmtTime(r.at))}</td><td class="mono h-num">${esc(took)}</td><td class="mono h-num">${esc(gc['update-available'] ?? 0)}</td><td class="mono h-num">${esc(gc.error ?? 0)}</td><td class="mono h-num">${esc(r.nodes ?? 0)}</td><td class="mono h-num">${esc(r.manual_nodes ?? 0)}</td></tr>`;
      }).join('')}</tbody></table></div></div>`);
  }

  const gitNodes = Object.values(h.nodes || {});
  const manualNodes = Object.values(h.manual || {});
  const waiting = [];
  for (const n of gitNodes) {
    if (n.status === 'update-available') waiting.push({ name: n.name, kind: 'git', waiting_days: n.waiting_days, waiting_since: n.waiting_since });
  }
  for (const m of manualNodes) {
    if (m.version_state === 'older') {
      waiting.push({
        name: m.name, kind: 'manual', waiting_days: m.waiting_days, waiting_since: m.waiting_since,
        version: m.version, latest: m.latest,
      });
    }
  }
  waiting.sort((a, b) => (b.waiting_days || 0) - (a.waiting_days || 0) || a.name.localeCompare(b.name) || a.kind.localeCompare(b.kind));
  if (waiting.length) {
    parts.push(`<div class="changes-section"><h3>Waiting updates <span class="chip-count">${waiting.length}</span></h3><ul class="changes-list">${waiting.map((n) => {
      const since = n.waiting_since ? ` (since ${esc(fmtDate(n.waiting_since))})` : '';
      if (n.kind === 'manual') {
        return `<li><strong>${esc(n.name)}</strong> (manual folder): newer version, local <code>${esc(n.version || 'unknown')}</code> → ComfyUI Manager <code>${esc(n.latest || 'unknown')}</code> · waiting ${esc(historyDays(n))}${since}</li>`;
      }
      return `<li><strong>${esc(n.name)}</strong> (git node): waiting ${esc(historyDays(n))}${since}</li>`;
    }).join('')}</ul></div>`);
  } else {
    parts.push('<div class="changes-section"><h3>Waiting updates</h3><p class="muted">No git update or newer manual version is waiting in the latest check.</p></div>');
  }

  const updated = h.updated || [];
  if (updated.length) {
    parts.push(`<div class="changes-section"><h3>Recently updated <span class="chip-count">${updated.length}</span></h3><ul class="changes-list">${updated.slice(0, 20).map((u) => {
      if (u.kind === 'manual') {
        const detail = `local <code>${esc(u.old_version || 'unknown')}</code> → <code>${esc(u.new_version || 'unknown')}</code>${u.latest ? `, latest <code>${esc(u.latest)}</code>` : ''}`;
        return `<li><strong>${esc(u.name)}</strong> (manual folder): ${esc(historyStateLabel(u.from))} → ${esc(historyStateLabel(u.to))} at ${esc(fmtTime(u.at))} (${detail})</li>`;
      }
      const heads = (u.old_head && u.new_head && u.old_head !== u.new_head)
        ? ` (<code>${esc(u.old_head.slice(0, 7))}</code> → <code>${esc(u.new_head.slice(0, 7))}</code>)` : '';
      const toLabel = (GIT_STATUS[u.to] || {}).label || u.to;
      return `<li><strong>${esc(u.name)}</strong> (git node): Update available → ${esc(toLabel)} at ${esc(fmtTime(u.at))}${heads}</li>`;
    }).join('')}</ul></div>`);
  } else {
    parts.push('<div class="changes-section"><h3>Recently updated</h3><p class="muted">No git node or manual folder moved to a newer version in the saved checks.</p></div>');
  }

  const mchanges = h.manual_changes || [];
  if (mchanges.length) {
    parts.push(`<div class="changes-section"><h3>Manual install changes <span class="chip-count">${mchanges.length}</span></h3><ul class="changes-list">${mchanges.slice(0, 30).map((c) => {
      if (c.field === 'match') {
        const from = c.from === 'matched' ? 'ComfyUI Manager match' : 'not in ComfyUI Manager';
        const to = c.to === 'matched' ? 'ComfyUI Manager match' : 'not in ComfyUI Manager';
        return `<li><strong>${esc(c.name)}</strong>: ${esc(from)} → ${esc(to)} at ${esc(fmtTime(c.at))}</li>`;
      }
      const versions = `local <code>${esc(c.old_version || 'unknown')}</code> → <code>${esc(c.new_version || 'unknown')}</code>`;
      const reg = (c.old_latest || c.new_latest)
        ? `, latest <code>${esc(c.old_latest || 'unknown')}</code> → <code>${esc(c.new_latest || 'unknown')}</code>` : '';
      return `<li><strong>${esc(c.name)}</strong>: ${esc(historyStateLabel(c.from))} → ${esc(historyStateLabel(c.to))} at ${esc(fmtTime(c.at))} (${versions}${reg})</li>`;
    }).join('')}</ul></div>`);
  } else {
    parts.push('<div class="changes-section"><h3>Manual install changes</h3><p class="muted">No ComfyUI Manager match or version state change for manual folders in the saved checks.</p></div>');
  }

  const failing = gitNodes.filter((n) => n.error_count > 0)
    .sort((a, b) => b.error_count - a.error_count || a.name.localeCompare(b.name));
  if (failing.length) {
    parts.push(`<div class="changes-section"><h3>Nodes with failed checks <span class="chip-count">${failing.length}</span></h3><ul class="changes-list">${failing.map((n) => {
      const last = n.last_error_at ? ` · last ${esc(fmtTime(n.last_error_at))}` : '';
      return `<li><strong>${esc(n.name)}</strong>: failed in ${n.error_count} of ${h.total_runs} saved check${h.total_runs === 1 ? '' : 's'}${last}</li>`;
    }).join('')}</ul></div>`);
  } else {
    parts.push('<div class="changes-section"><h3>Nodes with failed checks</h3><p class="muted">No failed remote check in the saved history.</p></div>');
  }
  body.innerHTML = parts.join('');
}

/* ---------- actions ---------- */

let localSaveChain = Promise.resolve();

function updateLocal(mutate) {
  const run = localSaveChain.then(async () => {
    const draft = {
      notes: { ...(state.local.notes || {}) },
      ignored: [...(state.local.ignored || [])],
      pins: { ...(state.local.pins || {}) },
    };
    const patch = mutate(draft);
    if (!patch) return;
    const r = await api('/api/local', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    });
    state.local = r || state.local;
    renderAll();
  });
  localSaveChain = run.catch(() => {});
  return run;
}

function findNode(name) {
  const d = state.data;
  if (!d) return null;
  const git = d.git.items.find((it) => it.name === name);
  if (git) return { kind: 'git', it: git };
  const manual = d.manual.items.find((it) => it.name === name);
  if (manual) return { kind: 'manual', it: manual };
  return null;
}

function setIgnored(name, on) {
  return updateLocal((draft) => {
    draft.ignored = draft.ignored.filter((n) => n !== name);
    if (on) draft.ignored.push(name);
    return { ignored: draft.ignored };
  }).catch((err) => {
    alert('Could not save the ignore list: ' + (err.message || err));
  });
}

function pinNode(name) {
  const found = findNode(name);
  if (!found) return Promise.resolve();
  let pin;
  if (found.kind === 'git') {
    const commit = found.it.local_head || '';
    if (!commit) {
      alert('This node has no local commit to pin.');
      return Promise.resolve();
    }
    pin = { commit, version: '' };
  } else {
    const version = (found.it.local && found.it.local.version) || 'unknown';
    pin = { commit: '', version };
  }
  return updateLocal((draft) => {
    draft.pins[name] = pin;
    return { pins: draft.pins };
  }).catch((err) => {
    alert('Could not save the pin: ' + (err.message || err));
  });
}

function unpinNode(name) {
  return updateLocal((draft) => {
    delete draft.pins[name];
    return { pins: draft.pins };
  }).catch((err) => {
    alert('Could not remove the pin: ' + (err.message || err));
  });
}

function saveNote(name, btn) {
  const box = btn && btn.closest('.detail-inner');
  const ta = box ? box.querySelector('[data-note-for]') : null;
  const status = box ? box.querySelector('[data-note-status]') : null;
  const text = ta ? ta.value.trim().slice(0, NOTE_MAX) : '';
  return updateLocal((draft) => {
    if (text) draft.notes[name] = text;
    else delete draft.notes[name];
    return { notes: draft.notes };
  }).catch((err) => {
    if (status) status.textContent = 'Could not save: ' + (err.message || err);
  });
}

async function listEditedFiles(name, btn) {
  const box = btn.closest('.detail-inner');
  const ta = box ? box.querySelector('[data-note-for]') : null;
  const status = box ? box.querySelector('[data-note-status]') : null;
  if (!ta) return;
  btn.disabled = true;
  if (status) status.textContent = 'Reading local changes…';
  try {
    const r = await api('/api/ai/edited-files', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    });
    const list = String(r.note || '').trim();
    if (!r.total) {
      if (status) status.textContent = list || 'No edited files found. All tracked files match the last commit and there are no untracked files.';
      return;
    }
    const old = ta.value.trim();
    let text = old || list;
    let replaced = false;
    if (old && !old.includes(list)) {
      const joined = old + '\n\n' + list;
      text = joined.length <= NOTE_MAX ? joined : list;
      replaced = text === list;
    }
    ta.value = text.slice(0, NOTE_MAX);
    if (status) {
      const extra = r.warning ? ' ' + r.warning : '';
      const oldNote = replaced ? ' The old note was full, so the list replaced it.' : '';
      status.textContent = `List added to the note box (${r.total} file${r.total === 1 ? '' : 's'}). Check it, then click Save note.${oldNote}${extra}`;
    }
  } catch (err) {
    if (status) status.textContent = err.message || String(err);
  } finally {
    btn.disabled = false;
  }
}

async function openFolder(path) {
  try {
    await api('/api/open-folder', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }),
    });
  } catch (err) {
    alert('Could not open folder: ' + (err.message || err));
  }
}

async function runSafetyReview(name, btn) {
  if (!btn) return;
  if (btn.dataset.running === '1' || btn.dataset.running === 'cancelling') {
    if (btn.dataset.running === '1') {
      const job = btn.dataset.job;
      if (job) {
        try { await fetch('/api/safety/cancel', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ job }) }); } catch (e) {}
      }
      btn.dataset.running = 'cancelling';
      btn.disabled = true;
      btn.textContent = 'Stopping…';
    }
    return;
  }
  btn.dataset.running = '1';
  btn.classList.remove('safety-ok', 'safety-warn', 'safety-running', 'safety-stopped');
  btn.classList.add('safety-running');
  btn.textContent = 'Stop';
  const container = btn.closest('.detail-inner');
  let progressWrap = null;
  if (container) {
    const old = container.querySelector('.safety-result');
    if (old) old.remove();
    progressWrap = document.createElement('div');
    progressWrap.className = 'detail-block safety-result';
    progressWrap.innerHTML = `<strong>Safety scan running…</strong><br><progress value="0" max="100" style="width:100%"></progress>`;
    container.appendChild(progressWrap);
  }
  try {
    const startRes = await fetch('/api/safety/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
    const startData = await startRes.json();
    if (!startRes.ok) throw new Error(startData.error || startRes.statusText);
        const job = startData.job;
    btn.dataset.job = job;
    let polls = 0;
    let finished = false;
    while (polls < 600) {
      polls++;
      await new Promise((r) => setTimeout(r, 500));
      const stRes = await fetch('/api/safety/status?job=' + encodeURIComponent(job));
      const st = await stRes.json();
      if (!stRes.ok) throw new Error(st.error || stRes.statusText);
      if (progressWrap) {
        const bar = progressWrap.querySelector('progress');
        if (bar) bar.value = st.progress || 0;
      }
      if (st.status === 'done') {
        const r = st.result || {};
        const status = r.status === 'ok' ? 'OK' : (r.status === 'incomplete' ? 'INCOMPLETE' : 'WARNING');
        finished = true;
        btn.classList.remove('safety-ok', 'safety-warn', 'safety-running', 'safety-stopped');
        btn.classList.add(status === 'OK' ? 'safety-ok' : 'safety-warn');
        btn.textContent = status;
        if (progressWrap) {
          let html = `<strong>Safety scan: ${esc(status)}</strong><br>`;
          const facts = st.facts || [];
          if (facts.length) {
            html += '<div class="safety-facts"><strong>System facts (from the scan)</strong><ul>'
              + facts.map((f) => '<li>' + esc(f) + '</li>').join('')
              + '</ul></div>';
          }
          html += '<em>Note: this scan is basic. It is not proof that the node is safe.</em><br>';
          html += renderMarkdown(st.review || 'No AI feedback.');
          progressWrap.innerHTML = html;
        }
        break;
      }
      if (st.status === 'cancelled') {
        finished = true;
        btn.classList.remove('safety-ok', 'safety-warn', 'safety-running', 'safety-stopped');
        btn.classList.add('safety-stopped');
        btn.textContent = 'Security Scan Stopped';
        if (progressWrap) progressWrap.innerHTML = '<strong>Safety scan cancelled.</strong>';
        break;
      }
      if (st.status === 'error') {
        throw new Error(st.error || 'Safety scan failed.');
      }
    }
    if (!finished) throw new Error('Timed out waiting for safety scan result.');
  } catch (err) {
    btn.classList.remove('safety-ok', 'safety-warn', 'safety-running', 'safety-stopped');
    btn.classList.add('safety-error');
    btn.textContent = 'Error';
    btn.title = err.message || String(err);
    if (progressWrap) progressWrap.innerHTML = `<strong>Error:</strong> ${esc(err.message || String(err))}`;
  } finally {
    btn.classList.remove('safety-running');
    btn.dataset.running = '0';
    btn.disabled = false;
  }
}

async function runSafetyTools(name, btn) {
  if (btn && (btn.dataset.running === '1' || btn.dataset.running === 'cancelling')) {
    if (btn.dataset.running === '1') {
      const job = btn.dataset.job;
      if (job) {
        try { await fetch('/api/safety/tools/cancel', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ job }) }); } catch (e) {}
      }
      btn.dataset.running = 'cancelling';
      btn.disabled = true;
      btn.textContent = 'Stopping…';
    }
    return;
  }
  const ok = window.confirm(
    'Run safety tools on "' + name + '"?\n\n' +
    'This runs two tools on the node folder: pip-audit and bandit.\n' +
    'pip-audit checks packages for known issues. Bandit checks Python code for common security problems.\n' +
    'It may take a while. Both tools must be installed in the same Python as the dashboard.\n' +
    'No files will be changed.\n\n' +
    'Continue?'
  );
  if (!ok) return;
  if (!btn) return;
  btn.dataset.running = '1';
  btn.classList.remove('safety-ok', 'safety-warn', 'safety-running', 'safety-stopped');
  btn.classList.add('safety-running');
  btn.textContent = 'Stop';
  const container = btn.closest('.detail-inner');
  let progressWrap = null;
  if (container) {
    const old = container.querySelector('.safety-tools-result');
    if (old) old.remove();
    progressWrap = document.createElement('div');
    progressWrap.className = 'detail-block safety-result safety-tools-result';
    progressWrap.innerHTML = `<strong>Safety tools running…</strong><br><progress value="0" max="100" style="width:100%"></progress>`;
    container.appendChild(progressWrap);
  }
  try {
    const startRes = await fetch('/api/safety/tools/start', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) });
    const startData = await startRes.json();
    if (!startRes.ok) throw new Error(startData.error || startRes.statusText);
    const job = startData.job;
    btn.dataset.job = job;
    let polls = 0;
    let finished = false;
    while (polls < 600) {
      polls++;
      await new Promise((r) => setTimeout(r, 500));
      const stRes = await fetch('/api/safety/tools/status?job=' + encodeURIComponent(job));
      const st = await stRes.json();
      if (!stRes.ok) throw new Error(st.error || stRes.statusText);
      if (progressWrap) {
        const bar = progressWrap.querySelector('progress');
        if (bar) bar.value = st.progress || 0;
      }
      if (st.status === 'cancelled') {
        finished = true;
        btn.classList.remove('safety-ok', 'safety-warn', 'safety-running', 'safety-stopped');
        btn.classList.add('safety-stopped');
        btn.textContent = 'Stopped';
        if (progressWrap) progressWrap.innerHTML = '<strong>Safety tools cancelled.</strong>';
        break;
      }
      if (st.status === 'done') {
        finished = true;
        btn.classList.remove('safety-ok', 'safety-warn', 'safety-running', 'safety-stopped');
        btn.textContent = 'Done';
        if (progressWrap) {
          progressWrap.innerHTML = `<strong>Safety tools output</strong><br><pre style="white-space:pre-wrap;max-height:300px;overflow:auto">${esc(st.output || '')}</pre>`;
        }
        break;
      }
      if (st.status === 'error') {
        throw new Error(st.error || 'Safety tools failed.');
      }
    }
    if (!finished) throw new Error('Timed out waiting for safety tools result.');
  } catch (err) {
    btn.classList.remove('safety-ok', 'safety-warn', 'safety-running', 'safety-stopped');
    btn.classList.add('safety-error');
    btn.textContent = 'Error';
    alert('Safety tools failed: ' + (err.message || err));
    if (progressWrap) progressWrap.innerHTML = `<strong>Error:</strong> ${esc(err.message || String(err))}`;
  } finally {
    if (btn.dataset.running === '1' && btn.dataset.job) {
      // cancel if still running? no
    }
    btn.dataset.running = '0';
    btn.disabled = false;
  }
}

// cancel handler when button clicked while running


async function updateNode(name) {
  const ok = window.confirm(
    'Update "' + name + '" now?\n\n' +
    'This runs git fetch, then a fast-forward pull.\n' +
    'If upstream rewrote history, it resets to the tracked upstream branch when your working tree is clean.\n' +
    'Make sure you have no uncommitted changes first.\n\n' +
    'Continue?'
  );
  if (!ok) return;
  try {
    await api('/api/update', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    });
  } catch (err) {
    alert('Could not start update: ' + (err.message || err));
  }
}

async function copyText(text, btn) {
  if (!text) return;
  let ok = false;
  try {
    await navigator.clipboard.writeText(text);
    ok = true;
  } catch (err) {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
    ta.remove();
  }
  const oldHtml = btn.innerHTML;
  btn.innerHTML = ok ? '<span class="act-text"><span class="act-title">Copied</span></span>' : '<span class="act-text"><span class="act-title">Copy failed</span></span>';
  btn.classList.add('copied');
  setTimeout(() => {
    btn.innerHTML = oldHtml;
    btn.classList.remove('copied');
  }, 1000);
}

function exportJson() {
  if (!state.data) return;
  const blob = new Blob([JSON.stringify(state.data, null, 2)], { type: 'application/json' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = `comfyui-node-check-${(state.data.generated_at || '').slice(0, 10)}.json`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}

/* ---------- settings window ---------- */

function settingsHint(el, text, tone) {
  el.textContent = text;
  el.className = 'field-hint' + (tone ? ' ' + tone : '');
}

function showSettingsMsg(text, tone) {
  const el = $('#settings-msg');
  el.textContent = text;
  el.className = 'settings-msg ' + (tone || 'ok');
}

function hideSettingsMsg() {
  const el = $('#settings-msg');
  el.className = 'settings-msg hidden';
}

const COMFY_PORT_HINT = 'Checked by Auto-detect and Validate port. Standard port: 8188.';

function updateAiStatus(ai) {
  const btn = $('#ai-status-btn');
  const fab = $('#chat-fab');
  if (btn) {
    btn.classList.remove('ai-ok', 'ai-off', 'ai-warn', 'ai-err');
  }
  if (fab) {
    fab.classList.remove('ai-ok', 'ai-off', 'ai-warn', 'ai-err');
  }
  let cls = 'ai-off';
  let text = 'AI: Off';
  if (ai && ai.enabled) {
    if (ai.base_url && ai.model) {
      cls = 'ai-ok';
      text = 'AI: Ready';
    } else {
      cls = 'ai-warn';
      text = 'AI: Not set';
    }
  }
  if (btn) {
    btn.classList.add(cls);
    btn.textContent = text;
  }
  if (fab) {
    fab.classList.add(cls);
  }
}

function setModelOptions(models, selected) {
  const sel = $('#set-ai-model');
  if (!sel) return;
  const list = Array.isArray(models) ? models : [];
  sel.innerHTML = list.map((m) => `<option value="${esc(m)}">${esc(m)}</option>`).join('');
  if (selected && !list.includes(selected)) {
    const opt = document.createElement('option');
    opt.value = selected;
    opt.textContent = selected;
    sel.appendChild(opt);
  }
  if (selected) sel.value = selected;
  else if (list.length) sel.value = list[0];
}

async function loadAiModels() {
  const enabled = $('#set-ai-enabled') ? $('#set-ai-enabled').checked : false;
  const base = $('#set-ai-base') ? $('#set-ai-base').value.trim() : '';
  if (!enabled || !base) return;
  try {
    const payload = { enabled, base_url: base, api_key: $('#set-ai-key').value };
    const m = await api('/api/ai/models', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    if (m.ok && Array.isArray(m.models) && m.models.length) {
      const current = $('#set-ai-model').value;
      setModelOptions(m.models, m.models.includes(current) ? current : m.models[0]);
    }
  } catch (e) { /* ignore */ }
}

function populateAiPresets(mode, selectedId) {
  const sel = $('#set-ai-preset');
  if (!sel) return;
  const list = aiPresetList(mode);
  sel.innerHTML = list.map((p) => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
  let id = selectedId;
  if (!id) {
    // Try to match current base URL to a preset.
    const base = ($('#set-ai-base').value || '').trim();
    const match = list.find((p) => p.url && p.url === base);
    id = match ? match.id : 'custom';
  }
  if (!list.some((p) => p.id === id)) id = 'custom';
  sel.value = id;
}

function fillSettings(s, candidates) {
  if (!s) return;
  $('#set-data-dir').value = s.data_dir || '';
  const pyEl = $('#set-python');
  if (pyEl) pyEl.textContent = s.python || '';
  $('#set-comfy-port').value = s.comfyui_port || '';
  $('#set-port').value = s.port || '';
  const info = s.info || {};
  const notes = [];
  let tone = '';
  if (info.ok) {
    notes.push(`Found ${info.custom_nodes} node folders.`);
    notes.push(info.has_registry_cache ? 'ComfyUI Manager cache found.' : 'No ComfyUI Manager cache in this folder.');
    tone = info.has_registry_cache ? 'ok' : 'warn';
  } else if (s.data_dir) {
    notes.push('custom_nodes was not found in this folder.');
    tone = 'warn';
  } else {
    notes.push('The folder that contains custom_nodes.');
  }
  if (s.env_override) {
    notes.push('COMFYUI_DATA_DIR is set and overrides this value.');
    tone = 'warn';
  }
  if (candidates && candidates.length > 1) {
    notes.push('Also found: ' + candidates.slice(1).map((c) => c.path).join(' · ') + '. Edit the field to use one.');
  }
  settingsHint($('#set-data-dir-hint'), notes.join(' '), tone);
  settingsHint($('#set-comfy-port-hint'), COMFY_PORT_HINT, '');
  const ai = s.ai || {};
  $('#set-ai-enabled').checked = !!ai.enabled;
  const box = $('#ai-options');
  if (box) box.classList.toggle('hidden', !ai.enabled);
  const mode = ai.endpoint_type || (String(ai.base_url || '').match(/127\.0\.0\.1|localhost/i) ? 'local' : 'online');
  $('#set-ai-mode').value = mode;
  $('#set-ai-base').value = ai.base_url || '';
  setModelOptions(ai.model ? [ai.model] : [], ai.model || '');
  populateAiPresets(mode, ai.preset);
  $('#set-ai-key').value = '';
  $('#set-ai-key').placeholder = ai.has_key ? 'Key saved (enter new to replace)' : 'No key saved';
  $('#set-ai-temp').value = ai.temperature ?? 0.2;
  $('#set-ai-tokens').value = ai.max_tokens ?? 4096;
  $('#set-ai-clear').checked = false;
  $$('#ai-mode-toggle .toggle-btn').forEach((b) => b.classList.toggle('active', b.dataset.mode === mode));
  const ct = $('#clear-key-toggle');
  if (ct) {
    ct.querySelectorAll('.yn-btn').forEach((b) => b.classList.toggle('active', b.dataset.val === 'no'));
  }
  state.ai = ai;
  updateAiStatus(ai);
  loadAiModels();
}

async function openSettings() {
  hideSettingsMsg();
  $('#detect-status').textContent = '';
  $('#settings-modal').classList.remove('hidden');
  document.body.style.overflow = 'hidden';
  try {
    state.settings = await api('/api/settings');
    fillSettings(state.settings);
  } catch (err) {
    showSettingsMsg('Cannot load settings: ' + err.message, 'err');
  }
  $('#settings-detect').focus();
}

function closeSettings() {
  const modal = $('#settings-modal');
  if (modal.classList.contains('hidden')) return;
  modal.classList.add('hidden');
  document.body.style.overflow = '';
  $('#settings-btn').focus();
}

async function detectSettings() {
  const btn = $('#settings-detect');
  const status = $('#detect-status');
  hideSettingsMsg();
  btn.disabled = true;
  btn.textContent = 'Searching…';
  status.textContent = '';
  try {
    const d = await api('/api/settings/detect');
    const s = d.settings || {};
    const notes = [];
    const best = (d.candidates || [])[0];
    if (best) {
      s.data_dir = best.path;
      s.info = best;
      notes.push(`Folder found (${best.custom_nodes} node folders).`);
    } else {
      s.info = { ok: false };
      notes.push('No ComfyUI folder found. Enter the path by hand.');
    }
    if (d.comfyui_port) {
      s.comfyui_port = d.comfyui_port;
      notes.push(`ComfyUI answered on port ${d.comfyui_port}.`);
    } else {
      notes.push('No running ComfyUI answered. Check the port by hand.');
    }
    fillSettings(s, d.candidates || []);
    status.textContent = notes.join(' ');
  } catch (err) {
    showSettingsMsg('Auto-detect failed: ' + err.message, 'err');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Auto-detect';
  }
}

async function validateSettings() {
  const btn = $('#set-validate');
  const hint = $('#set-data-dir-hint');
  const v = $('#set-data-dir').value.trim();
  if (!v) {
    settingsHint(hint, 'Enter the ComfyUI folder first.', 'warn');
    return;
  }
  btn.disabled = true;
  btn.textContent = 'Checking…';
  try {
    const info = await api('/api/settings/validate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ data_dir: v }),
    });
    if (info.ok) {
      settingsHint(hint,
        `Found ${info.custom_nodes} node folders. ${info.has_registry_cache ? 'ComfyUI Manager cache found.' : 'No ComfyUI Manager cache in this folder.'}`,
        info.has_registry_cache ? 'ok' : 'warn');
    } else {
      settingsHint(hint, 'custom_nodes was not found in this folder.', 'err');
    }
  } catch (err) {
    settingsHint(hint, err.message, 'err');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Validate this folder';
  }
}

async function validatePort() {
  const btn = $('#set-validate-port');
  const hint = $('#set-comfy-port-hint');
  const v = parseInt($('#set-comfy-port').value, 10);
  if (!v || v < 1 || v > 65535) {
    settingsHint(hint, 'Enter a valid port first.', 'warn');
    return;
  }
  btn.disabled = true;
  btn.textContent = 'Checking…';
  try {
    const info = await api('/api/settings/validate-port', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ port: v }),
    });
    settingsHint(hint,
      info.alive ? `ComfyUI is alive on port ${info.port}.` : `No response from ComfyUI on port ${info.port}.`,
      info.alive ? 'ok' : 'err');
  } catch (err) {
    settingsHint(hint, err.message, 'err');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Validate port';
  }
}

function collectSettings() {
  return {
    data_dir: $('#set-data-dir').value.trim(),
    port: Number($('#set-port').value),
    comfyui_port: Number($('#set-comfy-port').value),
    ai: {
      enabled: $('#set-ai-enabled').checked,
      endpoint_type: $('#set-ai-mode').value,
      preset: $('#set-ai-preset').value,
      base_url: $('#set-ai-base').value.trim(),
      model: $('#set-ai-model').value.trim(),
      api_key: $('#set-ai-key').value,
      clear_key: $('#set-ai-clear').checked,
      temperature: Number($('#set-ai-temp').value),
      max_tokens: Number($('#set-ai-tokens').value),
    },
  };
}

async function testAi() {
  const btn = $('#set-ai-test');
  const status = $('#ai-test-status');
  btn.disabled = true;
  status.textContent = 'Testing…';
  status.classList.remove('ok', 'err');
  try {
    // Save first so backend uses latest values.
    await api('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(collectSettings()),
    });
    // Load model list before testing, so an empty model does not block the test.
    try {
      const m = await api('/api/ai/models', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
      if (m.ok && Array.isArray(m.models)) {
        const current = $('#set-ai-model').value;
        setModelOptions(m.models, (m.models.includes(current) ? current : (m.models.length ? m.models[0] : current)));
        if (m.models.length && ( !current || !m.models.includes(current) )) {
          // Persist the chosen default model.
          await api('/api/settings', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(collectSettings()),
          });
        }
      }
    } catch (e) { /* ignore */ }
    const r = await api('/api/ai/test', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    status.textContent = r.ok ? 'Connected: ' + (r.reply || 'ok') : ('Failed: ' + (r.error || ''));
    status.classList.toggle('ok', !!r.ok);
    status.classList.toggle('err', !r.ok);
  } catch (err) {
    status.textContent = 'Failed: ' + err.message;
    status.classList.remove('ok');
    status.classList.add('err');
  } finally {
    btn.disabled = false;
  }
}

async function saveSettings(e) {
  e.preventDefault();
  const btn = $('#settings-save');
  hideSettingsMsg();
  btn.disabled = true;
  try {
    const r = await api('/api/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        data_dir: $('#set-data-dir').value.trim(),
        port: Number($('#set-port').value),
        comfyui_port: Number($('#set-comfy-port').value),
        ai: {
          enabled: $('#set-ai-enabled').checked,
          endpoint_type: $('#set-ai-mode').value,
          preset: $('#set-ai-preset').value,
          base_url: $('#set-ai-base').value.trim(),
          model: $('#set-ai-model').value.trim(),
          api_key: $('#set-ai-key').value,
          clear_key: $('#set-ai-clear').checked,
          temperature: Number($('#set-ai-temp').value),
          max_tokens: Number($('#set-ai-tokens').value),
        },
      }),
    });
    state.settings = r.settings;
    fillSettings(r.settings, []);
    renderAll();
    if (r.data_changed) {
      closeSettings();
      showServerError('');
      startRefresh();
      return;
    }
    showSettingsMsg(r.restart_required
      ? 'Saved. Restart the server to use the new dashboard port.'
      : 'Saved.', 'ok');
  } catch (err) {
    showSettingsMsg(err.message, 'err');
  } finally {
    btn.disabled = false;
  }
}

/* ---------- help window ---------- */

function openHelp() {
  $('#help-modal').classList.remove('hidden');
  document.body.style.overflow = 'hidden';
  $('#help-close').focus();
}

function closeHelp() {
  const modal = $('#help-modal');
  if (modal.classList.contains('hidden')) return;
  modal.classList.add('hidden');
  document.body.style.overflow = '';
  $('#help-btn').focus();
}

function openInfo(key, trigger) {
  const t = INFO[key];
  if (!t) return;
  state.infoTrigger = trigger || null;
  $('#info-title').textContent = t.title;
  $('#info-sub').textContent = t.sub || '';
  $('#info-body').innerHTML = t.body;
  $('#info-modal').classList.remove('hidden');
  document.body.style.overflow = 'hidden';
  $('#info-close').focus();
}

function closeInfo() {
  const modal = $('#info-modal');
  if (modal.classList.contains('hidden')) return;
  modal.classList.add('hidden');
  document.body.style.overflow = '';
  const trigger = state.infoTrigger;
  state.infoTrigger = null;
  if (trigger && document.contains(trigger)) trigger.focus();
}

/* ---------- AI chat ---------- */

function openChat(nodeName) {
  if (nodeName) state.chatNode = nodeName;
  $('#chat-panel').classList.remove('hidden');
  const fab = $('#chat-fab');
  if (fab) fab.classList.add('hidden');
  renderChat();
  $('#chat-input').focus();
}

function closeChat() {
  $('#chat-panel').classList.add('hidden');
  const fab = $('#chat-fab');
  if (fab) fab.classList.remove('hidden');
}

function renderMarkdown(text) {
  function inline(s) {
    return s
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
      .replace(/\*(.+?)\*/g, '<em>$1</em>');
  }
  const lines = esc(text).split(/\n/);
  const out = [];
  let inList = false;
  for (const line of lines) {
    const trimmed = line.trim();
    if (/^#{1,3}\s+/.test(trimmed)) {
      if (inList) { out.push('</ul>'); inList = false; }
      const m = trimmed.match(/^(#{1,3})\s+(.*)$/);
      const tag = m[1].length === 1 ? 'h3' : m[1].length === 2 ? 'h4' : 'h5';
      out.push(`<${tag}>${inline(m[2])}</${tag}>`);
    } else if (/^[-*]\s+/.test(trimmed)) {
      if (!inList) { out.push('<ul>'); inList = true; }
      out.push(`<li>${inline(trimmed.replace(/^[-*]\s+/, ''))}</li>`);
    } else if (trimmed === '') {
      if (inList) { out.push('</ul>'); inList = false; }
      out.push('<br>');
    } else {
      if (inList) { out.push('</ul>'); inList = false; }
      out.push(`<p>${inline(trimmed)}</p>`);
    }
  }
  if (inList) out.push('</ul>');
  return out.join('');
}

function renderChat() {
  const box = $('#chat-messages');
  box.innerHTML = state.chatMessages.map((m) => {
    const content = m.html ? m.content : renderMarkdown(m.content);
    return `<div class="chat-msg ${m.role}">${content}</div>`;
  }).join('');
  box.scrollTop = box.scrollHeight;
}

function htmlToText(html) {
  const el = document.createElement('div');
  el.innerHTML = html;
  return (el.textContent || '').replace(/\s+/g, ' ').trim();
}

async function sendChat(e) {
  if (e) e.preventDefault();
  const input = $('#chat-input');
  const text = input.value.trim();
  if (!text) return;
  state.chatMessages.push({ role: 'user', content: text });
  input.value = '';
  renderChat();
  const typing = { role: 'assistant', content: '…' };
  state.chatMessages.push(typing);
  renderChat();
  try {
    const history = state.chatMessages.slice(0, -1).slice(-20).map((m) => ({
      role: m.role,
      content: (m.html ? htmlToText(m.content) : m.content).slice(0, 8000),
    }));
    const r = await api('/api/ai/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messages: history, node: state.chatNode }),
    });
    typing.content = r.reply || '(no reply)';
  } catch (err) {
    typing.content = 'Error: ' + err.message;
  }
  renderChat();
}

async function reviewNode(name) {
  openChat(name);
  const reviewBox = $('#chat-review');
  if (reviewBox) reviewBox.classList.add('hidden');
  state.chatMessages.push({ role: 'user', content: `Review update for ${name}` });
  const typing = { role: 'assistant', content: `Your AI model is reviewing your ComfyUI installation and custom node ${name}: local version vs remote version…`, html: false };
  state.chatMessages.push(typing);
  renderChat();
  try {
    const r = await api('/api/ai/review', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    });
    const ok = !!(r && (r.review || r.raw));
    const parsedOk = r && r.parsed_ok !== false;
    const statusText = !ok ? 'Review failed.' : (parsedOk ? 'Review complete: AI processed successfully.' : 'Review complete, but the AI reply was not valid JSON.');
    const statusHtml = `<div class="review-status ${ok && parsedOk ? 'ok' : 'fail'}">${statusText}</div>`;
    const review = r.review;
    let body = statusHtml;
    const facts = (r && Array.isArray(r.facts)) ? r.facts : [];
    if (facts.length) {
      body += '<div class="safety-facts"><strong>System facts (from git)</strong><ul>'
        + facts.map((f) => '<li>' + esc(f) + '</li>').join('')
        + '</ul></div>';
    }
    if (review && typeof review === 'object') {
      const labels = {
        summary: 'Summary',
        changes: 'Changes',
        risk: 'Risk',
        risk_reason: 'Why this risk',
        recommendation: 'Recommendation',
        reason: 'Reason',
        conflicts: 'Conflicts',
        local_changes: 'Local changes',
        overwritten_files: 'Files that may be overwritten',
        evidence: 'Evidence',
        limits: 'Limits: what the AI could not see',
        notes: 'Notes',
      };
      const fields = ['summary', 'changes', 'risk', 'risk_reason', 'recommendation', 'reason', 'conflicts', 'local_changes', 'overwritten_files', 'evidence', 'limits', 'notes'];
      body += fields.map((f) => {
        const v = review[f];
        if (v === undefined || v === null || v === '') return '';
        const label = labels[f] || f;
        if (Array.isArray(v)) {
          if (v.length === 0) {
            if (f === 'overwritten_files') return `<div class="review-field"><strong>${esc(label)}</strong>No files will be overwritten</div>`;
            return '';
          }
          return `<div class="review-field"><strong>${esc(label)}</strong><ul>${v.map((x) => `<li>${esc(String(x))}</li>`).join('')}</ul></div>`;
        }
        if (f === 'recommendation') {
          const extra = review.recommendation_text && review.recommendation_text !== v ? ' — ' + esc(String(review.recommendation_text)) : '';
          return `<div class="review-field"><strong>${esc(label)}</strong><code>${esc(String(v))}</code>${extra}</div>`;
        }
        return `<div class="review-field"><strong>${esc(label)}</strong>${esc(String(v))}</div>`;
      }).join('');
      const checks = Array.isArray(review.validation_notes) ? review.validation_notes : [];
      if (checks.length) {
        body += `<div class="review-field"><strong>System checks</strong><ul>${checks.map((x) => `<li>${esc(String(x))}</li>`).join('')}</ul></div>`;
      }
    }
    if (r && r.parsed_ok === false && r.raw) {
      body += `<details class="review-prompt" open><summary>Raw AI reply</summary><div class="review-field"><pre>${esc(r.raw)}</pre></div></details>`;
    }
    const sent = (r.model_input && Array.isArray(r.model_input.messages)) ? r.model_input.messages : [];
    if (sent.length) {
      body += `<details class="review-prompt"><summary>Message sent to the AI model</summary>`
        + sent.map((m) => `<div class="review-field"><strong>${esc(m.role || 'message')}</strong><pre>${esc(m.content || '')}</pre></div>`).join('')
        + `</details>`;
    }
    typing.html = true;
    typing.content = body;
    renderChat();
  } catch (err) {
    typing.html = true;
    typing.content = `<div class="review-status fail">Review failed.</div><div class="review-field">Error: ${esc(err.message)}</div>`;
    renderChat();
  }
}

function showStoppedScreen() {
  document.body.innerHTML = '<div class="stopped-screen"><div class="stopped-card">'
    + '<h1>Dashboard server stopped</h1>'
    + '<p>Checks and buttons are off until you start the server again.</p>'
    + '<button id="start-server-btn" class="btn primary" type="button">Start server</button>'
    + '<p id="start-server-msg" class="stopped-msg" role="alert"></p>'
    + '</div></div>';
  const btn = $('#start-server-btn');
  if (btn) btn.addEventListener('click', startDashboard);
}

async function startDashboard() {
  const btn = $('#start-server-btn');
  const msg = $('#start-server-msg');
  if (btn) btn.disabled = true;
  if (msg) msg.textContent = '';
  try {
    await api('/api/start', { method: 'POST' });
    location.reload();
  } catch (err) {
    if (btn) btn.disabled = false;
    if (msg) msg.textContent = 'Cannot start the server: ' + err.message;
  }
}

async function exitDashboard() {
  const ok = window.confirm('Stop the dashboard server now?\n\nChecks stop until you click Start server.\n\nContinue?');
  if (!ok) return;
  try {
    await fetch('/api/shutdown', { method: 'POST' });
  } catch (err) {
    // The server may already be down.
  }
  showStoppedScreen();
}

function bindEvents() {
  $('#help-btn').addEventListener('click', openHelp);
  $('#settings-btn').addEventListener('click', openSettings);
  $('#ai-status-btn').addEventListener('click', openSettings);
  const exitBtn = $('#exitBtn');
  if (exitBtn) exitBtn.addEventListener('click', exitDashboard);
  const fab = $('#chat-fab');
  if (fab) fab.addEventListener('click', () => openChat());
  const enableCb = $('#set-ai-enabled');
  function syncAiOptions() {
    const box = $('#ai-options');
    if (!box) return;
    box.classList.toggle('hidden', !(enableCb && enableCb.checked));
  }
  if (enableCb) {
    enableCb.addEventListener('change', () => { syncAiOptions(); loadAiModels(); });
  }
  syncAiOptions();
  const modeSel = $('#set-ai-mode');
  $$('#ai-mode-toggle .toggle-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const m = btn.dataset.mode;
      if (modeSel) { modeSel.value = m; modeSel.dispatchEvent(new Event('change')); }
      $$('#ai-mode-toggle .toggle-btn').forEach((b) => b.classList.toggle('active', b === btn));
    });
  });
  if (modeSel) modeSel.addEventListener('change', () => {
    $$('#ai-mode-toggle .toggle-btn').forEach((b) => b.classList.toggle('active', b.dataset.mode === modeSel.value));
    populateAiPresets(modeSel.value, null);
    const p = aiPresetById(modeSel.value, $('#set-ai-preset').value);
    if (p && p.url) {
      $('#set-ai-base').value = p.url;
      setModelOptions([p.model], p.model);
    }
    loadAiModels();
  });
  const presetSel = $('#set-ai-preset');
  if (presetSel) presetSel.addEventListener('change', () => {
    const p = aiPresetById($('#set-ai-mode').value, presetSel.value);
    if (p && p.id !== 'custom' && p.url) {
      $('#set-ai-base').value = p.url;
      setModelOptions([p.model], p.model);
    }
    loadAiModels();
  });
  const clearToggle = $('#clear-key-toggle');
  if (clearToggle) {
    clearToggle.querySelectorAll('.yn-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const yes = btn.dataset.val === 'yes';
        const cb = $('#set-ai-clear');
        if (cb) cb.checked = yes;
        clearToggle.querySelectorAll('.yn-btn').forEach((b) => {
          b.classList.toggle('active', b === btn);
        });
      });
    });
  }
  const baseInput = $('#set-ai-base');
  if (baseInput) baseInput.addEventListener('blur', loadAiModels);
  const restoreBtn = $('#set-ai-restore');
  if (restoreBtn) restoreBtn.addEventListener('click', () => {
    const p = aiPresetById($('#set-ai-mode').value, $('#set-ai-preset').value);
    if (p && p.url) {
      $('#set-ai-base').value = p.url;
      setModelOptions([p.model], p.model);
      loadAiModels();
    }
  });
  $('#chat-close').addEventListener('click', closeChat);
  $('#chat-form').addEventListener('submit', sendChat);
  $('#settings-close').addEventListener('click', closeSettings);
  $('#settings-cancel').addEventListener('click', closeSettings);
  $('#settings-modal').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closeSettings();
  });
  $('#settings-detect').addEventListener('click', detectSettings);
  $('#set-validate').addEventListener('click', validateSettings);
  $('#set-validate-port').addEventListener('click', validatePort);
  $('#set-ai-test').addEventListener('click', testAi);
  $('#settings-form').addEventListener('submit', saveSettings);
  $('#help-close').addEventListener('click', closeHelp);
  $('#help-modal').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closeHelp();
  });
  $('#info-close').addEventListener('click', closeInfo);
  $('#info-modal').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closeInfo();
  });
  document.addEventListener('click', (e) => {
    const q = e.target.closest('.q-btn');
    if (q) openInfo(q.dataset.help, q);
  });
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    if (!$('#info-modal').classList.contains('hidden')) closeInfo();
    else if (!$('#settings-modal').classList.contains('hidden')) closeSettings();
    else if (!$('#chat-panel').classList.contains('hidden')) closeChat();
    else closeHelp();
  });
  $('#refresh-btn').addEventListener('click', async () => { state.prev = state.data ? JSON.parse(JSON.stringify(state.data)) : null; startRefresh(); });
  $('#export-btn').addEventListener('click', exportJson);
  $$('.tab').forEach((b) => b.addEventListener('click', () => setTab(b.dataset.tab)));

  $('#cards').addEventListener('click', (e) => {
    if (e.target.closest('.q-btn')) return;
    const target = e.target.closest('[data-tab][data-filter]');
    if (!target || target.disabled) return;
    openFilter(target.dataset.tab, target.dataset.filter);
  });
  $('#cards').addEventListener('mouseover', (e) => {
    const row = e.target.closest('.legend-row');
    if (row) {
      const panel = row.closest('.stat-panel');
      if (!panel) return;
      panel.querySelectorAll('.seg').forEach((s) => s.classList.toggle('hot', s.dataset.seg === row.dataset.seg));
      return;
    }
    const seg = e.target.closest('.seg');
    if (seg) {
      const panel = seg.closest('.stat-panel');
      if (!panel) return;
      panel.querySelectorAll('.legend-row').forEach((r) => r.classList.toggle('hot', r.dataset.seg === seg.dataset.seg));
    }
  });
  $('#cards').addEventListener('mouseout', (e) => {
    const item = e.target.closest('.legend-row, .seg');
    if (!item) return;
    const panel = item.closest('.stat-panel');
    if (panel) {
      panel.querySelectorAll('.seg.hot').forEach((s) => s.classList.remove('hot'));
      panel.querySelectorAll('.legend-row.hot').forEach((r) => r.classList.remove('hot'));
    }
  });

  $('#git-search').addEventListener('input', (e) => { state.gitQuery = e.target.value; renderGit(); });
  $('#git-sort').addEventListener('change', (e) => { state.gitSort = e.target.value; renderGit(); });
  $('#git-chips').addEventListener('click', (e) => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    state.gitFilter = chip.dataset.filter;
    renderGitChips();
    renderGit();
  });

  $('#all-search').addEventListener('input', (e) => { state.allQuery = e.target.value; renderAllNodes(); });
  $('#all-chips').addEventListener('click', (e) => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    state.allFilter = chip.dataset.filter;
    renderAllNodes();
  });
  $('#all-body').addEventListener('click', (e) => {
    if (e.target.closest('a')) return;
    const row = e.target.closest('tr.row');
    if (!row) return;
    openAllRow(row.dataset.allSource, row.dataset.allName);
  });
  $('#manager-search').addEventListener('input', (e) => { state.managerQuery = e.target.value; renderManual('manager'); });
  $('#manager-sort').addEventListener('change', (e) => { state.managerSort = e.target.value; renderManual('manager'); });
  $('#manager-chips').addEventListener('click', (e) => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    state.managerFilter = chip.dataset.filter;
    renderManualChips('manager');
    renderManual('manager');
  });
  $('#manual-search').addEventListener('input', (e) => { state.manualQuery = e.target.value; renderManual(); });
  $('#manual-sort').addEventListener('change', (e) => { state.manualSort = e.target.value; renderManual(); });
  $('#manual-chips').addEventListener('click', (e) => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    state.manualFilter = chip.dataset.filter;
    renderManualChips();
    renderManual();
  });

  const lfSearch = $('#load-failures-search');
  if (lfSearch) lfSearch.addEventListener('input', (e) => { state.loadFailuresQuery = e.target.value; renderLoadFailures(); });
  const dupSearch = $('#duplicates-search');
  if (dupSearch) dupSearch.addEventListener('input', (e) => { state.duplicatesQuery = e.target.value; renderDuplicates(); });
  const disSearch = $('#disabled-search');
  if (disSearch) disSearch.addEventListener('input', (e) => { state.disabledQuery = e.target.value; renderDisabled(); });
  const disChips = $('#disabled-chips');
  if (disChips) disChips.addEventListener('click', (e) => {
    const chip = e.target.closest('.chip');
    if (!chip) return;
    state.disabledFilter = chip.dataset.filter;
    renderDisabled();
  });
  for (const id of ['#load-failures-body', '#duplicates-body', '#disabled-body']) {
    const el = $(id);
    if (!el) continue;
    el.addEventListener('click', (e) => {
      const act = e.target.closest('[data-action]');
      if (act && (act.dataset.action || '').startsWith('open-folder:')) {
        openFolder(act.dataset.action.slice('open-folder:'.length));
        return;
      }
      const btn = e.target.closest('[data-open-source]');
      if (!btn) return;
      openAllRow(btn.dataset.openSource, btn.dataset.openName);
    });
  }

  for (const id of ['#git-body', '#manager-body', '#manual-body']) {
    $(id).addEventListener('click', (e) => {
      const copyBtn = e.target.closest('.copy-btn');
      if (copyBtn) {
        e.stopPropagation();
        copyText(copyBtn.dataset.copy || '', copyBtn);
        return;
      }
      const actionBtn = e.target.closest('.action-btn, .link-btn, [data-action]');
      if (actionBtn) {
        e.stopPropagation();
        const action = actionBtn.dataset.action || '';
        if (action.startsWith('open-folder:')) {
          openFolder(action.slice('open-folder:'.length));
        } else if (action.startsWith('update:')) {
          updateNode(action.slice('update:'.length));
        } else if (action.startsWith('ai-review:')) {
          reviewNode(action.slice('ai-review:'.length));
        } else if (action.startsWith('ai-chat:')) {
          openChat(action.slice('ai-chat:'.length));
        } else if (action.startsWith('safety-review:')) {
          runSafetyReview(action.slice('safety-review:'.length), actionBtn);
        } else if (action.startsWith('safety-tools-run:')) {
          runSafetyTools(action.slice('safety-tools-run:'.length), actionBtn);
        } else if (action.startsWith('ignore:')) {
          setIgnored(action.slice('ignore:'.length), true);
        } else if (action.startsWith('unignore:')) {
          setIgnored(action.slice('unignore:'.length), false);
        } else if (action.startsWith('pin:')) {
          pinNode(action.slice('pin:'.length));
        } else if (action.startsWith('unpin:')) {
          unpinNode(action.slice('unpin:'.length));
        } else if (action.startsWith('save-note:')) {
          saveNote(action.slice('save-note:'.length), actionBtn);
        } else if (action.startsWith('edited-files:')) {
          listEditedFiles(action.slice('edited-files:'.length), actionBtn);
        }
        return;
      }
      if (e.target.closest('a')) return;
      const row = e.target.closest('tr.row');
      if (!row) return;
      toggleExpand(row.dataset.expand);
    });
  }
}

const HOLD_MS = 1500;
function resetHoldGauge(btn) {
  if (!btn) return;
  const gauge = btn.querySelector('.hold-gauge');
  if (gauge) { gauge.style.transition = 'none'; gauge.style.width = '0'; void gauge.offsetWidth; gauge.style.transition = ''; }
}
function startHold(btn) {
  if (!btn) return;
  if (btn._holdTimer) { clearTimeout(btn._holdTimer); btn._holdTimer = null; btn.classList.remove('holding'); resetHoldGauge(btn); }
  btn.classList.add('holding');
  const gauge = btn.querySelector('.hold-gauge');
  if (gauge) { gauge.style.transition = `width ${HOLD_MS}ms linear`; gauge.style.width = '100%'; }
  btn._holdTimer = setTimeout(() => {
    btn._holdTimer = null;
    btn.classList.remove('holding');
    resetHoldGauge(btn);
    btn._holdCompleted = true;
    updateNode(btn.dataset.holdUpdate).finally(() => { setTimeout(() => { btn._holdCompleted = false; }, 1000); });
  }, HOLD_MS);
}
function cancelHold(btn) {
  if (!btn || !btn._holdTimer) return;
  clearTimeout(btn._holdTimer);
  btn._holdTimer = null;
  btn.classList.remove('holding');
  resetHoldGauge(btn);
}

document.addEventListener('pointerdown', (e) => {
  const btn = e.target.closest('.holdable');
  if (!btn) return;
  startHold(btn);
});
document.addEventListener('pointerup', (e) => {
  const btn = e.target.closest('.holdable') || document.querySelector('.holdable.holding');
  cancelHold(btn);
});
document.addEventListener('pointercancel', (e) => {
  const btn = document.querySelector('.holdable.holding');
  cancelHold(btn);
});
document.addEventListener('pointerleave', (e) => {
  const btn = e.target.closest ? e.target.closest('.holdable') : null;
  if (btn) cancelHold(btn);
});
window.addEventListener('blur', () => {
  const btn = document.querySelector('.holdable.holding');
  cancelHold(btn);
});

document.addEventListener('click', (e) => {
  const btn = e.target.closest('.holdable');
  if (!btn) return;
  e.preventDefault();
  e.stopPropagation();
  if (btn.classList.contains('hold-copy') && !btn._holdCompleted) {
    copyText(btn.dataset.copy || '', btn);
  }
  if (btn._holdCompleted) btn._holdCompleted = false;
}, true);

document.addEventListener('DOMContentLoaded', boot);
