# ComfyUI Node Update Dashboard

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![No dependencies](https://img.shields.io/badge/dependencies-none-45c463.svg)](#requirements)

A local dashboard for ComfyUI custom nodes. Its checks are read-only. It
shows what needs an update, what ComfyUI Manager can update, and what has
local changes to protect before you pull.

[GitHub](https://github.com/IRocK93) · [Buy me a coffee](https://ko-fi.com/IRocK)

![Dashboard screenshot](docs/screenshot.png)

## Why this tool

- **See updates fast.** It checks every git-based custom node on your machine
  and compares your commit with the remote branch head.
- **Find manual installs that Manager can update.** It matches git and manual
  folders against the ComfyUI Manager pack list with clear evidence.
- **Checks are read-only.** The checker never edits a node folder and never
  changes Manager state. The only action that can change a node folder is the
  **Update** hold action in an open git row, after you confirm. AI review runs
  a shallow `git fetch` to read the incoming diff, but it does not change the
  branch or the working tree.
- **Get a second opinion.** An optional AI review reads the git facts and the
  incoming diff, then gives a summary, a risk level and a clear
  recommendation. The server checks the AI text against the facts.
- **Check a node before you trust it.** A basic safety scan looks for risky
  code patterns and known issues in `requirements.txt`. Optional `pip-audit`
  and `bandit` tools can run on one node folder.
- **Runs on your computer.** Python standard library and `git` only. No
  third-party Python packages. No external scripts, fonts or styles in the
  page. The server listens on `127.0.0.1` only.

What you get:

- **9 tabs:** All nodes, Git nodes, ComfyUI Manager, Manual, Disabled, Load
  failures, Duplicates, Changes and History.
- Summary rings, a **Needs attention** strip, search, filter chips, sorting
  and open rows with action tiles and a 2×2 quick actions grid.
- Comfy Registry status badges, local-edit overlap warnings, read-only
  disabled-folder scan, load-failure report and duplicate finder.
- Local notes, ignore list, pins and edited-file lists.
- Optional AI review, chat, basic safety scan and `pip-audit` / `bandit`
  tools.
- Help and notes built into the page that explain every status and limit.

## Requirements

- Python 3.11 or newer (uses `tomllib` from the standard library).
  The ComfyUI venv Python 3.12 is known to work.
- `git` on `PATH`.
- Network access to the git remotes (GitHub) for git checks. The edited-file
  list for ComfyUI Manager folders also uses `api.comfy.org` and
  `cdn.comfy.org` (only when you click its button).
- A browser to view the dashboard.

No third-party Python packages are needed. The HTML, CSS and JavaScript are
plain files and load no external resources.

## Quick start

Double-click `start-dashboard.bat` in this folder. It starts the server in
the background with `pythonw.exe` (no console window stays open) and opens
http://127.0.0.1:8765 in your browser. If the server already runs on that
port, the launcher only opens the page.

Click **Exit** in the top bar to stop the server. The page then shows
**Start server**; click it to start the server again. While the server is
stopped, the small hidden process stays open so the Start button can work.
To end that process fully, end `pythonw.exe` in Task Manager.

The launcher finds Python in this order:

1. The path in the `NODE_UPDATES_PYTHON` environment variable.
2. `.venv\Scripts\python.exe` in this folder.
3. `%USERPROFILE%\Documents\ComfyUI\.venv\Scripts\python.exe`.
4. `py -3`, then `python`, on `PATH`.

Or run the server by hand from this folder (macOS and Linux use the same
command with `python3`):

```bash
python server.py
```

Open http://127.0.0.1:8765 in a browser. The server opens the browser for you
on start; add `--no-open` to stop that.

- First page load runs a check automatically when no `data/latest.json` exists.
- Click **Refresh checks** to run a new check. Progress is shown at the top.
- The server listens on `127.0.0.1` only. It has no login, so keep it local.

Run a check without the server (writes `data/latest.json` and prints a summary):

```bash
python checker.py
```

A full check takes about 30 to 60 seconds. Most of that time is one
`git ls-remote` call per git node, run 12 at a time, plus Comfy Registry
checks for local edits and pack status. Pack status answers are cached for
24 hours in `data/registry_status_cache.json`.

## Configuration

Open **Settings** in the dashboard to change these values. **Auto-detect**
searches for the ComfyUI folder, tests the ComfyUI port, and fills the fields.
Check or edit the values, then click **Save**. The values are saved to
`config.json` in this folder (`node-updates/config.json`, ignored by git).

| Setting | Default | How to change |
| --- | --- | --- |
| ComfyUI data folder | `Documents/ComfyUI` under your home folder | Dashboard **Settings**, or `data_dir` in `config.json`. The environment variable `COMFYUI_DATA_DIR`, when set, overrides both |
| ComfyUI log folder | found near the ComfyUI data folder (see below) | `COMFYUI_LOG_DIR`, or `log_dir` in `config.json` |
| ComfyUI port | `8188` | Dashboard **Settings**, or `comfyui_port` in `config.json`. Checked by **Auto-detect** and **Validate port** |
| Dashboard (server) port | `8765` | Dashboard **Settings**, or `port` in `config.json`. A new port works after a server restart. `--port` still overrides it for one run |
| Checker output file | `<project>/data/latest.json` | `LATEST` in `checker.py` |
| Server host | `127.0.0.1` | `--host` (not recommended to expose) |
| Git worker count | `12` | `GIT_WORKERS` in `checker.py` |
| Network timeout per remote | `30` seconds | `NETWORK_TIMEOUT` in `checker.py` |

The data folder must contain `custom_nodes/` and
`user/__manager/batch_history/` / `user/__manager/cache/`.
Relative paths are not resolved from the project folder, so use an absolute
path in `COMFYUI_DATA_DIR`.

Example for another install (PowerShell):

```powershell
$env:COMFYUI_DATA_DIR = "D:\ComfyUI"
python server.py --port 8766
```

## Files

```
node-updates/
├─ README.md            This guide: setup, architecture, rules, API, data schema
├─ .gitignore           Runtime output and Python cache
├─ LICENSE              MIT license
├─ checker.py           Scan, git checks, ComfyUI Manager matching, Registry status,
│                       edit overlap, load failures, duplicates, disabled scan,
│                       history and safety scan; writes data/latest.json
├─ server.py            Local HTTP server, background refresh runner, settings API,
│                       AI proxy and safety job runner
├─ config.json          Saved settings, ignore list, pins and AI config (created by the app; optional)
├─ start-dashboard.bat  Windows launcher: starts the server and opens the page
├─ docs/screenshot.png  Dashboard screenshot for this README
├─ static/
│  ├─ index.html        Dashboard page, Help window and Settings window
│  ├─ style.css         Dashboard styles (dark theme, rings, tables, detail rows)
│  └─ app.js            Data loading, filters, search, sort, rings, detail rows,
│                       quick actions, notes, AI chat, safety jobs, export, polling
├─ tests/
│  ├─ test_review_rules.py  Stdlib tests for review and safety rules
│  ├─ test_local_history.py Stdlib tests for notes, ignore/pin lists, history and local API
│  ├─ test_edited_files.py  Stdlib tests for the edited-file list and registry archive limits
│  ├─ test_git_tags.py      Stdlib tests for version tag comparison
│  ├─ test_load_duplicates.py Stdlib tests for log load failures and duplicate installs
│  ├─ test_edit_overlap.py  Stdlib tests for local-edit overlap warnings
│  ├─ test_pack_status.py   Stdlib tests for Comfy Registry pack and version status
│  ├─ test_disabled_folders.py Stdlib tests for the disabled-folder scan
│  ├─ test_local_ui.py      Runs the Node UI logic tests from unittest
│  └─ test_local_ui.mjs     Node tests for local UI logic: ignore/pin saving, pin states,
│                           changes labels, load failures, duplicates, edit overlap,
│                           Registry badges, chips, disabled tab and quick actions
└─ data/
   ├─ latest.json       Latest check result (generated; safe to delete)
   ├─ latest.prev.json  Previous check result for the Changes tab (generated; safe to delete)
   ├─ history.json      Short check history, last 60 checks (generated; safe to delete)
   ├─ registry_status_cache.json  Cached Comfy Registry status answers (generated; safe to delete)
   └─ notes/
      └─ notes.json    Local notes for folders (generated; safe to delete)
```

The project has no build step. Edit a file, then restart the server if you
changed Python code. Static files are re-read on each request, so a browser
reload picks up HTML/CSS/JS edits.

## Architecture

The app has three parts and no build step.

| Part | Files | Job |
| --- | --- | --- |
| Checker | `checker.py` | Scans active and disabled folders. Runs read-only git commands. Matches packs from the ComfyUI Manager cache. Reads Registry status, load failures and local edits. Builds one result object and saves it. Also holds the safety scan and history code. |
| Local server | `server.py` | Serves `static/` and the JSON API on `127.0.0.1`. Runs one background refresh at a time. Runs AI and safety jobs. Keeps the API key on the server side. |
| Browser UI | `static/index.html`, `static/style.css`, `static/app.js` | Plain HTML, CSS and JavaScript. No framework and no external resources. Reads the API and draws the rings, tabs, tables, open rows and dialogs. |

### Data flow

```text
custom_nodes/ -----------+
ComfyUI Manager cache ---+--> checker.py --> data/latest.json --> server.py /api/data --> app.js
Newest ComfyUI log ------+          |
                                   +--> data/latest.prev.json (Changes tab)
                                   +--> data/history.json (History tab)
                                   +--> data/registry_status_cache.json (status cache)

config.json ------------------------> server.py /api/local --> app.js (settings, ignored, pins)
data/notes/notes.json --------------> server.py /api/local --> app.js (notes)
```

### Refresh flow

1. The user clicks **Refresh checks**, or page load starts a check when no
   `data/latest.json` exists. The page sends `POST /api/refresh`.
2. `server.py` starts one daemon thread (`run_refresh`) when no check is
   running. A second request returns the running state and starts nothing.
3. `run_refresh` loads the saved `data_dir`, calls `checker.set_data_dir`,
   then calls `checker.check_all(progress)`.
4. `check_all` runs these steps in order:
   1. `scan`: list active folders and classify them as git, ComfyUI Manager
      or manual.
   2. `git`: check git folders, 12 workers at a time.
   3. `manual`: match git and non-git folders against the ComfyUI Manager
      pack list.
   4. `status`: add Comfy Registry status, 6 workers at a time. Uses the
      24-hour cache.
   5. `overlap`: compare local edits with the next pack version for matched
      ComfyUI Manager folders with a newer version, 6 workers at a time.
   6. Read the newest ComfyUI log for load failures.
   7. Find duplicate installs.
   8. Scan disabled folders.
   9. Compare with the old `data/latest.json` to build `changes`.
5. `checker.save_result` moves the old `latest.json` to `latest.prev.json`,
   writes a temp file, then renames it to `latest.json`. It also adds a record
   to `data/history.json` when needed.
6. The page polls `GET /api/status` for the phase and count. When the check
   ends, it reloads `/api/data`, `/api/local` and `/api/history`.
7. If a check fails, `data/latest.json` stays in place. The error shows at the top
   and in `/api/status`.

### Write boundaries

| Action | Reads | Writes |
| --- | --- | --- |
| Check or Refresh | `custom_nodes` metadata, git remotes and logs, Manager cache, Comfy Registry API, local files for edit overlap | `data/latest.json`, `data/latest.prev.json`, `data/history.json`, `data/registry_status_cache.json` |
| Page load and rows | `data/latest.json`, `data/history.json`, `data/notes/notes.json`, `config.json` | None |
| Pin, ignore, note, save settings | Local config and notes | `config.json`, `data/notes/notes.json` |
| AI review, AI chat | Git facts, review diff, configured AI endpoint | `git fetch` objects and `FETCH_HEAD` for review (no branch or working tree change) |
| Safety scan and tools | Node files, `requirements.txt`, OSV.dev, local `pip-audit` / `bandit` | None in the node folder |
| Update tile (hold 1.5 s + confirm) | Git state in one node folder | Opens a terminal and runs `git fetch`, then fast-forward merge. Resets to upstream only when history was rewritten and the tree is clean |
| Open folder | Folder path | Opens the file manager only |

Local preferences (notes, ignore list, pins) stay out of `latest.json`,
`history.json` and Export JSON. The server accepts paths only under
`custom_nodes` for **Open folder** and **Update**. Static file requests use
flat file names under `static/` only.

### Limits inside the design

- One refresh at a time. Git workers: 12. Registry status workers: 6.
  Edit-overlap workers: 6. Network timeout: 30 seconds per remote.
- Comfy Registry status cache: 24 hours for a good answer, 1 hour for a
  failed lookup.
- Edited-file list: up to 100 files. Pack zip limits: 40 MB zip, 200 MB
  unpacked, 20,000 files.
- ComfyUI log read: newest log only, up to 4 MB.
- History: last 60 saved checks. Notes: up to 2,000 characters each.
- AI review diff: about 8,000 characters, cut at file boundaries. Local diff:
  about 4,000 characters.
- The server has no login. It binds to `127.0.0.1` only.

## How the checks work

### 1. Source classification

For each active folder under `<DATA>/custom_nodes` (same rules as
`troubleshooting/tools/collect.py`):

| Source | Marker in the folder |
| --- | --- |
| `git` | a `.git` folder or file exists |
| `manager-registry` | no `.git`, but a `.tracking` file exists |
| `manual` | neither exists |

Folders that start with `.` and `__pycache__` are skipped. Disabled node
folders are not scanned.

`manual` and `manager-registry` folders are both checked and written to
`manual.items`, so ComfyUI Manager installs stay visible. The UI splits them:
the **ComfyUI Manager** tab shows `manager-registry` folders (a `.tracking`
file) and the **Manual** tab shows `manual` folders. Each `manual.items[]`
entry has `source`: `manual` or `manager-registry`.

### 2. Git checks

For each `git` folder, the checker runs these read-only commands:

1. `git -C <folder> status --porcelain=v1 --untracked-files=no -b`
   gives the branch, upstream, ahead/behind counts against the last fetch,
   and whether tracked files have uncommitted changes (`dirty`).
2. `git -C <folder> show -s --format=%H%n%cI HEAD`
   gives the full local commit hash and the last local commit date.
3. `git -C <folder> tag --merged HEAD` lists the local tags in the history of
   HEAD. The highest version tag is `local_tag`. Then
   `git -C <folder> rev-list --count <tag>..HEAD` gives `local_tag_distance`
   (commits after that tag).
4. `git -C <folder> config --get remote.origin.url` gives the remote URL
   (falls back to `git remote get-url origin`).
5. `git -C <folder> ls-remote --symref <remote> HEAD refs/tags/* refs/heads/<branch>`
   gives the remote HEAD, the remote default branch, the remote tags, and
   the hash of the branch with the local name. This is the only network call.
6. `git -C <folder> merge-base --is-ancestor <remote-hash> <local-head>`
   (and `rev-list --count <remote-hash>..HEAD` for the ahead count) when the
   hashes differ.

Status values:

| Status | Rule |
| --- | --- |
| `update-available` | Remote target hash differs from local HEAD and is not an ancestor of local HEAD (or the remote hash is not in local history). |
| `up-to-date` | Remote target hash equals local HEAD. |
| `local-ahead` | Remote target hash is an ancestor of local HEAD. `ahead_count` shows local-only commits when known. |
| `error` | A git command failed or timed out. `error` has the cleaned message and `error_kind` shows the cause. |
| `no-remote` | The git folder has no origin remote. |

Error kinds for `status: "error"`:

| `error_kind` | Row label | Meaning | Next steps |
| --- | --- | --- | --- |
| `remote-missing` | Remote not found | The repository was removed, renamed, made private, or is not a git repository. | Open the Repo link. If it shows 404, search GitHub for the new name. Update the remote URL or install the new copy. Ignore or disable a dead pack. |
| `auth` | Access denied | Git could not sign in or has no access to the repository. | Check the SSH key, token or stored credentials. Confirm the account can open the repo. Ask for access if it is private. |
| `network` | Network error | The check could not reach the remote (timeout, DNS, proxy, connection or TLS error). | Check the connection, VPN, proxy and DNS. Run Refresh checks again. Check SSH or local servers are online. |
| `local` | Local git error | The checker could not read `git status` or the local commit in the folder. | Open the folder and check that `.git` is intact. Repair or reinstall the folder. |
| `unknown` | Check failed | Any other git error, or the remote returned no branch head. | Read the git error in the open row, check the remote URL and branch, then refresh. |

The checker stores the kind in `error_kind`. The open row shows the label, the git error text and the next steps. The page applies the same classification to old results that have no `error_kind`, so the labels work before the next refresh. Network errors use an amber badge; the other kinds use red.

**Version tags:** a version tag is a tag like `v1.2.3` or `1.2.3` (also
`v1.2`). Tags with a suffix such as `v1.2.3-beta` are ignored. `remote_tag`
is the highest version tag on the remote. `tag_status` is `behind` when the
local tag is lower, `ahead` when it is higher, `same` when equal, and empty
when either tag is missing. A `behind` tag does not change the commit status
(it can show `up-to-date` on an old branch). The UI shows a **tag behind**
badge, a **Tag behind** chip, and hints when the local branch is not the
remote default branch or HEAD is detached.

Edge cases and notes:

- **Branch missing on remote:** if `refs/heads/<branch>` is absent, the
  checker compares with the remote HEAD, sets `note`, and keeps the status
  rule above (so an old local branch name can show `update-available`).
- **Detached HEAD:** the checker compares with the remote HEAD and adds a
  note that `git pull` does not update a detached folder.
- **Dirty folders:** uncommitted changes are reported in `dirty` and shown
  in the UI. They do not hide or change the status.
- **Untracked files are ignored** for `dirty` (same as `collect.py`).
- **Remote check failures** are reported, not retried. Common failures are
  GitHub "repository not found" responses for removed or renamed repos.
- **Credentials** in remote URLs are removed before the URL is stored or
  shown (`https://user:pass@host/...` becomes `https://host/...`).
- `GIT_TERMINAL_PROMPT=0`, `GCM_INTERACTIVE=never` and an SSH batch mode are
  set for network calls so git cannot hang on a login prompt.

### 3. ComfyUI Manager matching (git and manual installs)

The same matching rules run for two groups:

- **Manual folders and ComfyUI Manager installs:** the result decides the **Manual** and **ComfyUI Manager** tabs (`matched`, `unmatched`, version state).
- **Git folders:** the result is extra information only. It is stored in
  `git.items[].registry` and shown as a **ComfyUI Manager** badge, a detail
  block, and the **ComfyUI Manager** chip. It never changes the git status.
  For git folders the checker also adds the git remote URL as a repository
  candidate (score 97, evidence "Git remote URL equals the ComfyUI Manager pack
  repository."). Duplicate URLs are checked once.

Matching uses only the folder name, `pyproject.toml` and (for git) the git
remote URL, compared with the ComfyUI Manager pack list below. README links are not
used.

Manager's own state labels every manual folder as `cnr` with version
`unknown`. That is **not** a match in ComfyUI Manager; it only means the folder
has no `.tracking` file. The checker matches against the real ComfyUI Manager
pack list.

Pack list source: the newest `*_nodes.json` file in
`<DATA>/user/__manager/cache/` (the list ComfyUI-Manager downloads from the
ComfyUI Manager). The checker reads:

- `id`, `name`, `repository`
- `latest_version.version` (shown as the latest version in ComfyUI Manager)
- `downloads`, `github_stars`, `latest_version.createdAt`, `status`

Entries with status `NodeStatusBanned` are skipped.

Metadata read from the node folder (`pyproject.toml`):

- `[project] name` and `version`
- `[project.urls]` values (first match of Repository / Source / Source Code /
  Code / GitHub, or Homepage)
- `[tool.comfy] PublisherId` and `DisplayName`

Matching rules, strongest first:

| Score | Evidence |
| --- | --- |
| 100 | Folder name equals ComfyUI Manager pack id (case-insensitive) |
| 98 | `pyproject.toml` project name equals ComfyUI Manager pack id |
| 97 | A repository URL (`pyproject.toml` URL or, for git nodes, the git remote URL) equals the ComfyUI Manager pack repository |
| 96 | Folder name equals ComfyUI Manager pack name |
| 92 | `pyproject.toml` project name equals ComfyUI Manager pack name |

All rules are exact matches. Loose "remove separators" rules were removed
because they gave 3 wrong matches with a different repository (for example
`ComfyUI-llama-cpp` to the `comfyui-llamacpp` pack). When a pack name equals
its id, only one evidence line is added.

Only the best candidate per folder is kept. If two packs tie, the one with
more downloads wins. If several evidence lines point at the same pack, all of
them are listed in `evidence`.

README links are **not** used. They often point to dependency packs; a trial
matched `ComfyUI_JoyAI_Echo_GGUF_Nodes` to `ComfyUI-GGUF` (a dependency)
through a README link, which was wrong.

Version comparison (`version_state`): leading numeric version segments are
compared (`2.6.5` vs `2.7.2`). Values: `older` (newer version in ComfyUI Manager), `same`,
`newer` (local newer), `local-version-unknown`, `review` (non-numeric
versions differ), `unknown` (no version in ComfyUI Manager).

### 4. Load failures and duplicate installs (read-only)

- **Load failures:** the checker finds the newest ComfyUI log file. It looks in
  `COMFYUI_LOG_DIR`, `log_dir` in `config.json`, `<data_dir>/logs`, and the
  `logs` or `ComfyUI/logs` folder inside folders with `comfyui` in the name
  under your home, Documents and Desktop folders. It looks for `Cannot import
  <path> module for custom nodes: <reason>` and `(IMPORT FAILED): <path>` lines
  and keeps the active folders from `custom_nodes`. A reason comes from the
  `Cannot import` line. The newest log only is read, up to 4 MB.
- **Duplicate installs:** active folders are grouped when they share a ComfyUI
  Manager pack id or a repository URL (the git remote, the git registry pack
  repository, or the `pyproject.toml` / pack repository of a non-git folder).
  URLs are compared after normalisation (case, `www.`, `.git`, `git@` form).
  Each group lists its folders and the shared pack ids or repository URL.
- Both checks only read data. They do not change a folder, install, remove or
  fetch anything.

### 5. Local-edit overlap (read-only)

- **Git nodes:** when an update is available, the checker compares edited local
  paths (tracked files that differ from `HEAD`, renamed paths, and new
  untracked files) with the files that the remote commit changes. It uses the
  remote commit object that the date check already fetched. A fetch failure
  gives no overlap.
- **ComfyUI Manager folders:** when a matched folder has a newer pack version,
  the checker looks for files or folders newer than the `.tracking` file. If
  there are none, it skips the folder. For the other folders it downloads the
  installed and the next pack version from the Comfy Registry. It compares the
  local folder with the installed pack version (edited files) and the
  installed version with the next version (changed files), then keeps the
  edited files that the update also changes. The `.comfyignore` rules of the
  installed pack apply to new local files.
- Manual folders without `.tracking` are not checked for overlap.
- Each result item has `edit_overlap`: `files` (up to 50 paths, sorted) and
  `total`. It is `{"files": [], "total": 0}` for other rows.

### 6. Comfy Registry status (read-only)

- For matched git nodes and matched ComfyUI Manager folders, `registry_status`
  holds the pack status, the newest version and its status, the `deprecated`
  flag from the ComfyUI Manager cache, and the status of the installed version.
- If the installed version equals the newest version, the newest status is
  used. For another installed version (for example an older version, with a
  leading `v` removed), the checker reads
  `GET https://api.comfy.org/nodes/<pack id>/versions/<version>`. Answers are
  cached for 24 hours in `data/registry_status_cache.json`. A failed lookup
  leaves `installed_status` empty and is tried again after 1 hour.
- Values include `NodeVersionStatusFlagged`, `NodeVersionStatusBanned`,
  `NodeVersionStatusPending`, `NodeVersionStatusActive`, `NodeStatusBanned`,
  `NodeStatusDeleted`, and the boolean `deprecated`. The UI shows **flagged
  version**, **latest flagged**, **version deprecated**, **latest deprecated**,
  **pack banned** and similar badges, with a callout in the open row.
- The check reads data only. It does not install or change anything.
  ComfyUI Manager does not install flagged versions.

### 7. Disabled folders (read-only)

- Disabled folders are folders in `custom_nodes/.disabled/*` (hidden entries
  such as `.trash` are skipped) and folders in `custom_nodes` with a name that
  ends in `.disabled`. They are not active nodes: `custom_node_dirs()` leaves
  them out, so they are not counted in `totals`, git, ComfyUI Manager or
  Manual.
- Each item records `name`, `base_name`, `kind` (`disabled-dir` or `suffix`),
  `path`, `version` (from `pyproject.toml`, or the newest git tag when the
  folder has `.git`), `pack` (from the Comfy Registry match for the base name
  and `pyproject.toml`, otherwise null), `active` and `also_active`.
- `active` lists active copies that match by base name (a trailing `@...` part
  is ignored), by ComfyUI Manager pack id, or by repository URL.
  `also_active` is true when that list is not empty. The UI shows **Also
  active** or **Disabled only** and lists the active copies.
- Separate backup folders such as `disabled_custom_nodes` and
  `custom_nodes-disabled` are not read.

## Data output: `data/latest.json`

The checker writes one JSON file with this shape (some fields omitted here):

```json
{
  "version": "1.8.1",
  "generated_at": "2026-12-19T10:27:43+11:00",
  "duration_seconds": 24.1,
  "paths": {
    "custom_nodes": "C:\\ComfyUI\\custom_nodes",
    "manager_history": "...\\user\\__manager\\batch_history",
    "registry_cache": "...\\user\\__manager\\cache\\881334633_nodes.json"
  },
  "totals": {
    "active_nodes": 455, "git": 218, "manager_registry": 219, "manual": 18, "disabled": 33
  },
  "git": {
    "checked_at": "...",
    "counts": {
      "update-available": 61, "up-to-date": 152, "local-ahead": 2,
      "error": 3, "no-remote": 0
    },
    "dirty": 15,
    "detached": 3,
    "registry_matched": 137,
    "items": [
      {
        "name": "ComfyUI_Eclipse",
        "path": "...\\custom_nodes\\ComfyUI_Eclipse",
        "checked_at": "...",
        "status": "update-available",
        "dirty": true,
        "branch": "master",
        "detached": false,
        "remote": "https://github.com/r-vage/ComfyUI_Eclipse",
        "local_head": "1a7abb757ef0de9b1ceb5856e7030f11bbff2746",
        "local_commit": "1a7abb7",
        "remote_head": "acb3673dca6e64a27c46cba5dbe740113f7b1edd",
        "remote_commit": "acb3673",
        "default_branch": "refs/heads/main",
        "commit_date": "2026-10-05T09:21:00+11:00",
        "tracking_ahead": 0,
        "tracking_behind": 0,
        "ahead_count": null,
        "local_tag": "v0.9.0",
        "local_tag_distance": 0,
        "remote_tag": "v1.0.0",
        "tag_status": "behind",
        "note": "Branch 'master' is not on the remote (remote default: main). Compared with the remote HEAD.",
        "error": "",
        "registry": {
          "pack": {
            "id": "no8d-controls",
            "name": "NO8D-controls",
            "version": "1.6.0",
            "repository": "https://github.com/no8d/ComfyUI-NO8D-controls",
            "github_stars": 328, "downloads": 3666,
            "created_at": "2026-12-01T16:08:51.623430Z", "status": "NodeStatusActive"
          },
          "confidence": "high",
          "evidence": [
            "pyproject.toml project name equals the ComfyUI Manager pack id.",
            "pyproject.toml repository URL equals the ComfyUI Manager pack repository."
          ]
        }
      }
    ]
  },
  "manual": {
    "checked_at": "...",
    "counts": {
      "total": 18, "matched": 3, "high": 3, "review": 0,
      "unmatched": 15, "older": 2, "same": 1
    },
    "registry": {
      "cache_file": "...\\cache\\881334633_nodes.json",
      "cache_mtime": "2026-12-19T04:48:00+11:00",
      "pack_count": 6993
    },
    "items": [
      {
        "name": "ComfyUI-H3-Multishot",
        "path": "...\\custom_nodes\\ComfyUI-H3-Multishot",
        "matched": true,
        "confidence": "high",
        "evidence": ["Folder name equals the ComfyUI Manager pack id."],
        "pack": {
          "id": "comfyui-h3-multishot",
          "name": "H3 Multishot",
          "version": "2.7.2",
          "repository": "https://github.com/jlucasmcrell/ComfyUI-H3-Multishot",
          "github_stars": 0, "downloads": 0,
          "created_at": "...", "status": "NodeStatusActive"
        },
        "local": {
          "project_name": "comfyui-h3-multishot",
          "version": "2.6.5",
          "repository": "https://github.com/jlucasmcrell/ComfyUI-H3-Multishot",
          "publisher": "joeygambino",
          "display_name": "H3 Multishot"
        },
        "version_state": "older",
        "manager_label": {"install_method": "cnr", "version": "unknown"}
      }
    ]
  }
}
```

Notes for consumers:

- `version` is the checker's data format version.
- `git.items[].status` is one of the five statuses above. For `error` rows,
  `git.items[].error_kind` is `remote-missing`, `auth`, `network`, `local`,
  `unknown`, or empty for rows without an error.
- `git.items[].registry` is `null` when no pack in ComfyUI Manager matches, or an
  object with `pack` (same shape as `manual.items[].pack`), `confidence`
  and `evidence`. `git.registry_matched` counts the non-null entries.
  This field is extra information; it does not change `status`.
- `manual.items[].pack` is `null` when `matched` is `false`.
- `manual.items[].source` is `manager-registry` when the folder has a
  `.tracking` file and no `.git`, else `manual`. `manual.items` holds both
  groups.
- `totals.manual` counts manual folders (no `.git`, no `.tracking`).
  `totals.manager_registry` counts ComfyUI Manager installs.
- `manager_label` is copied from the newest Manager batch record and may be
  empty for folders added after that snapshot.
- `load_failures` holds `log_file`, `log_dir`, `log_mtime` and `items` (`name`,
  `source`, `reason`). `log_file` is empty when no readable ComfyUI log was
  found. Only active folders are listed.
- `duplicates` holds `groups`. Each group has `folders` (`name`, `source`,
  `repository`, `version`, `commit`) and `match_on` (`type` is `pack` or `repo`,
  `value`, and `name` for a pack id).
- `git.items[].edit_overlap` and `manual.items[].edit_overlap` hold `files`
  (up to 50 edited paths that the update also changes) and `total` (all of
  them). Empty lists mean no known overlap.
- `git.items[].registry_status` and `manual.items[].registry_status` are `null`
  for unmatched items, else an object with `pack_status`, `latest_version`,
  `latest_status`, `latest_deprecated`, `installed_version`,
  `installed_status` and `installed_deprecated`.
- `changes` holds `previous_generated_at`, `new_nodes`, `removed_nodes`,
  `disabled_nodes`, `git_status_changes`, `registry_changes`,
  `version_state_changes` and `dirty_changes`. `disabled_nodes` lists folders
  that left the active lists and now match an item in `disabled.items` by
  name or base name. `removed_nodes` lists only folders with no disabled
  item.
- `totals.disabled` counts the items in `disabled.items` (not active nodes).
  `disabled` holds `counts` (`total`, `also_active`, `only`) and `items` with
  `name`, `base_name`, `kind`, `path`, `version`, `pack` (`id`, `name`,
  `version`, `repository` and the other pack fields, or null), `active`
  (`name`, `source`) and `also_active`.
- Arrays are sorted by folder name (case-insensitive).
- The UI reads this file through `GET /api/data`.

## HTTP API

The server is a standard `ThreadingHTTPServer`. All responses are
`Cache-Control: no-store`.

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/` | Dashboard page (`static/index.html`) |
| `GET` | `/static/<file>` | Static file from `static/` (flat names only) |
| `GET` | `/api/data` | Latest `data/latest.json`, or `{"empty": true}` if no check ran yet |
| `GET` | `/api/status` | Refresh state (see below) |
| `POST` | `/api/refresh` | Start a background check if one is not running. Returns `202` when started, `200` when one is already running |
| `GET` | `/api/settings` | Current settings: `data_dir`, `port`, `comfyui_port`, `env_override`, `info` (node folder count, ComfyUI Manager cache) |
| `GET` | `/api/settings/detect` | Auto-detect (read-only): `settings`, valid ComfyUI folders found (`candidates`), the best `data_dir`, and the first ComfyUI port that answers (0 if none) |
| `POST` | `/api/settings` | Save `{data_dir, port, comfyui_port}` to `config.json`. Validates the folder (`custom_nodes` must exist) and the ports. Returns `400` with `error` on a bad value; else `{saved, data_changed, restart_required, settings}` |
| `POST` | `/api/settings/validate` | Light validation of a folder path: returns whether `custom_nodes` exists and whether the ComfyUI Manager cache is present. Does not start a full check |
| `GET` | `/api/local` | Local-only data: `notes` (folder -> short note) from `data/notes/notes.json`, and `ignored` (folder names) and `pins` (folder -> `{commit, version}`) from `config.json`. Not part of `data/latest.json` or Export JSON |
| `POST` | `/api/local` | Save any of `{notes, ignored, pins}`. Notes go to `data/notes/notes.json`; ignore list and pins go to `config.json`. Returns the saved local data |
| `GET` | `/api/history` | Summary of `data/history.json`: `total_runs`, `nodes` (waiting time and error count per git node), `manual` (waiting time and version state per manual folder), `updated` (git nodes and manual folders that moved to a newer version), `manual_changes` (ComfyUI Manager match and version state changes for manual folders) and `runs` (newest 10 checks). Not part of Export JSON |
| `POST` | `/api/open-folder` | Open a folder under `custom_nodes` in the system file manager. Body: `{"path": "<absolute path>"}`. Paths outside `custom_nodes` are rejected |
| `POST` | `/api/update` | Start the update hold action for one git node. Body: `{"name": "<node>"}`. Checks the path under `custom_nodes`, then opens a terminal window and runs `git fetch`, then a fast-forward merge. This is the only API path that can change a node folder |
| `POST` | `/api/shutdown` | Stop the dashboard server (the **Exit** button in the top bar). Sets `stopped` in `/api/status`. Other API calls return `503` until `/api/start` runs |
| `POST` | `/api/start` | Start the stopped dashboard server again (the **Start server** button on the stopped page) |
| `POST` | `/api/ai/models` | List models from the configured AI endpoint. Body may include `{enabled, base_url, api_key}` to use values from the open Settings window. Returns `{"ok": true, "models": [...]}` |
| `POST` | `/api/ai/test` | Send a small test prompt to the configured AI endpoint. Returns `{"ok": true, "reply": "..."}` or an error |
| `POST` | `/api/ai/review` | Review one node update with the configured AI model. Body: `{"name": "<node>"}`. Returns the checked review, the raw reply, the git context, `facts` (system facts for the UI), `parsed_ok`, and `model_input.messages` (the exact system and user messages sent to the model) |
| `POST` | `/api/ai/chat` | Send chat messages through the backend. Body: `{"messages": [...], "node": "<optional node>"}` |
| `POST` | `/api/ai/edited-files` | List files the user edited locally in one node and build a note text. Body: `{"name": "<node>"}`. Git nodes are compared with git (`git diff --name-status HEAD` and `git ls-files --others --exclude-standard`). Matched non-git folders are compared by SHA-256 with the exact installed pack version from the Comfy Registry. The AI only writes a short description for each changed file, when AI is on. Returns `note`, `files`, `total`, `truncated`, `ai_used` and `warning` |
| `POST` | `/api/safety/start` | Start a basic safety scan for one node. Returns `{"job": "<id>"}` |
| `GET` | `/api/safety/status?job=<id>` | Safety scan progress, result, system `facts`, and AI feedback |
| `POST` | `/api/safety/cancel` | Ask a running safety scan to stop. Body: `{"job": "<id>"}` |
| `POST` | `/api/safety/tools/start` | Start pip-audit and bandit on one node folder. Body: `{"name": "<node>"}`. Tools must be installed in the same Python as the dashboard. No files are changed |
| `GET` | `/api/safety/tools/status?job=<id>` | Safety tools progress and output |
| `POST` | `/api/safety/tools/cancel` | Ask a running safety tools job to stop. Body: `{"job": "<id>"}` |

`GET /api/status` returns:

```json
{
  "running": false,
  "phase": "done",
  "done": 1,
  "total": 1,
  "started_at": "2026-12-19T10:27:19+11:00",
  "finished_at": "2026-12-19T10:27:43+11:00",
  "error": "",
  "has_data": true
}
```

`phase` values: `starting`, `scan`, `git` (`done`/`total` count git nodes),
`manual`, `status` (`done`/`total` count Comfy Registry version status
lookups), `overlap` (`done`/`total` count ComfyUI Manager folders with a
newer version), `done`. Only one refresh can run at a time. A new result replaces
`data/latest.json` atomically (write to `.tmp`, then rename). A failed check
leaves the previous `data/latest.json` in place and reports `error`.

## Dashboard features

- **Launcher, Exit and Start:** `start-dashboard.bat` starts the server in
  the background (no console window) and the server opens the page in your
  browser. The **Exit** button in the top bar stops the local server and
  shows a page with a **Start server** button. The listener stays up while
  stopped, so the Start button works; `/api/status` shows `"stopped": true`
  and other API calls return `503`.
- **Summary graphs** (click a legend row or badge to open the matching list):
  **All nodes** nested ring (outer: Git, ComfyUI Manager, Manual; inner: need
  update, no update), **Updates needed** ring (split by source), **Git
  nodes** ring (update, up to date, local ahead, failed, no remote),
  **ComfyUI Manager** ring and **Manual folders** ring (by version state and
  match), plus a **Needs attention** strip (failed checks, local changes,
  tag behind, unknown version, check versions, pinned, ignored). Ring segments redraw
  and glow on mouse hover. Ignored folders are not counted.
- Each panel heading has a round **?** button that explains the table, the
  columns and the action tiles.
- Open rows show **action tiles** with an icon instead of a long text block:
  copy icon = **Copy or run update** (click copies the git command; hold 1.5 s
  and confirm runs it in a terminal), AI icon = **Ask AI about this update**,
  warning icon = **Safety scan**, shield icon = **Safety tools** (run pip-audit
  and bandit checks). Open the repository with the **Repo ↗** link in the
  row. Evidence is folded under **Why it matches** (`<details>`).
- On the right of each open row there is a small 2×2 grid of icon buttons:
  pin, ignore, copy pack name (when a pack matches) and open this row. Each
  button has a hover text. Button colour shows the state: blue = pinned,
  amber = old pin, grey = ignored, dark = not set. The copy icon is blue when
  a pack name is available. The grid has a thin frame and is about as tall
  as one action tile.
  The action tiles take 90% of the row width, so they are about 10% narrower.
- **All nodes** tab: one table of every folder (git nodes, ComfyUI Manager
  installs and manual folders) with source, status, local version or commit,
  latest version and pack. Search and chips (source, Update available, Has
  note, Local edits, Load failed) filter the list. Click a row to open it in
  its own tab.
- **Git nodes** tab: search, status chips (including **ComfyUI Manager**
  when any git node matches, and **Tag behind** when a local version tag is
  older than the newest remote tag), sort (updates first, name, recent local
  commit), expandable rows with commits, branch note, dirty warning, error
  text, local and remote version tags, and a copy button for
  `git -C "<folder>" pull --ff-only`. A git node that also
  matches a pack in ComfyUI Manager gets a **ComfyUI Manager** badge and a
  detail block with the pack id, latest version and evidence. Extra chips:
  **Local edits**, **Has note** and **Load failed**.
- **ComfyUI Manager** and **Manual** tabs: both list non-git folders with the
  ComfyUI Manager cache note, search, chips, sort, expandable rows with match
  evidence, local metadata, Manager label, Registry status and overlap
  warnings, and steps to move a matched folder under Manager control. The
  quick actions grid has a copy button for the pack name.
- **Load failures** tab: reads the newest ComfyUI log and lists active folders
  that failed to load, with the source and the reason from the log. The note
  line shows the log path and its last change time. Search filters the list.
  Click a folder to open it in its own tab.
- **Duplicates** tab: groups active folders that share a repository URL or a
  ComfyUI Manager pack id. Each group lists the folders (with source and local
  version or commit), the reason for the match and the repository link. Search
  filters the groups. Click a folder to open it in its own tab.
- **Disabled** tab: lists folders in `custom_nodes/.disabled` and folders with
  a `.disabled` name. Each row shows **Also active** when an active copy has
  the same base name (a trailing `@...` part is ignored), pack id or repository
  URL, and lists those active copies. Other rows show **Disabled only**. Search
  and chips (All, Also active, Disabled only) filter the list. An **Open
  folder** link opens the folder in Explorer. Disabled folders are not counted
  as active nodes and are not changed.
- **AI assistant and safety:** the optional AI assistant can review a git
  update, answer chat questions about a node and describe local edits in a
  note. The **Safety scan** tile runs a basic pattern scan and an OSV.dev
  check of `requirements.txt`. The **Safety tools** tile runs `pip-audit` and
  `bandit` when they are installed. Settings holds the AI mode, endpoint,
  model, temperature, max tokens and API key. See **AI assistant** below.
- **Changes** tab: shows what changed since the last check: new nodes,
  removed nodes, folders moved to disabled, git status flips, ComfyUI Manager
  match changes, manual version state changes and local-change flag changes.
  A folder that left the active lists but still exists under `disabled.items`
  is labelled **Moved to disabled**, not removed. It compares `latest.json`
  with `latest.prev.json` (in `changes`) and is not saved as history.
- **Registry status badges:** matched git nodes and ComfyUI Manager folders
  show a **flagged version**, **latest flagged**, **version deprecated**,
  **latest deprecated** or **pack banned** badge from the Comfy Registry. The
  open row explains the status. The status of the newest version comes from
  the ComfyUI Manager cache; another installed version is read from
  `api.comfy.org` and cached for 24 hours. ComfyUI Manager does not install
  flagged versions.
- **Edit overlap warning:** a git node with an update or a ComfyUI Manager
  folder with a newer version shows an **edit overlap** badge when the update
  changes files that you edited locally. The row shows the first file names
  under the folder name, with all names in the hover text. The open row lists
  all of them. The check compares the local edits with the update files. For
  ComfyUI Manager folders it compares the installed and next pack versions
  from the Comfy Registry, only when a file or folder is newer than the
  `.tracking` file.
- **Help** button: opens a window that explains the purpose, the steps to use the page, and every component on the screen. Close it with the ✕ button, the Esc key, or a click outside the window.
- **Settings** button: opens a small window for the ComfyUI folder, the ComfyUI port and the dashboard port. **Auto-detect** fills the values it finds; you can confirm or edit them before **Save**. A folder change starts a new check. A port change needs a server restart. The ComfyUI port is checked by **Auto-detect** and **Validate port**.
- **Refresh checks** with progress bar and button lock while running.
- **Difference-only refresh**: after each refresh, a **Changed** chip appears in
  both Git and Manual tabs when items changed status, ComfyUI Manager match,
  evidence or version since the last check. Click it to see only the changed
  rows. A note shows how many folders were removed since the last refresh.
- **Stale-data signal**: the top bar shows how long ago the last check finished
  (e.g., "23 min ago") and warns "— data may be old" when older than 30 min.
- **Open a row in a new tab**: each detail row has an **Open this row** icon
  button in the 2×2 quick actions grid. It opens a URL like
  `http://127.0.0.1:8765/#git?q=<folder-name>` in a new tab. It lands on the
  right tab with that row searched.
- **Possible match help**: a manual row with a possible match shows how to
  verify it (compare the folder's `pyproject.toml` project name and repository
  URL with the ComfyUI Manager pack).
- **Notes, ignore and pin (local only):** each open row has a short note box,
  and **Pin** and **Ignore** icon buttons in the quick actions grid. On git rows and matched ComfyUI Manager
  folders the note box has **List edited files with AI**. For git rows the
  server reads the exact local git changes (tracked files that differ from
  the last commit, plus untracked new files). For ComfyUI Manager folders (and
  matched manual folders) it downloads the exact installed pack version from
  the Comfy Registry and compares file hashes: modified, deleted and new
  files. The AI assistant adds a short description for each changed file
  based on the diff. The file list and status come from those facts only; AI
  text for other files is dropped. The list goes into the note box, and you
  click **Save note** to keep it. Notes can be up to 2,000 characters.
  Folders with no git folder and no matched pack version show a hint instead
  of the button. A note shows a **note** badge on the row. An
  ignored folder is hidden from the lists; the **Ignored** chip shows ignored
  folders so you can bring them back. A pin mutes the update alert while the
  folder stays at the same local commit (git) or local version (manual); the
  **Pinned** chip lists all pins so you can remove them, and turns amber when
  it has pins. A pinned row shows **Pinned** in the status column, for git
  nodes and manual folders. A pin stops when the folder version changes. All
  of these are local only and are not part of Export JSON. Notes are saved in
  `data/notes/notes.json` (one JSON object, `{"version": 1, "notes": {name: text}}`).
  The ignore list and pins are saved in `config.json`. Notes stay out of
  `config.json` so that file stays small. A pending toggle save finishes
  before **Refresh checks** starts, and the page reloads the saved local data
  when the check finishes.
- **Notes storage:** one JSON file holds all notes. With 450 nodes and 2,000
  characters each, the file is at most about 900 KB; a normal file is much
  smaller. The server reads it on each `/api/local` request, and the page needs
  all notes at once for row badges. A JSON file is fast enough, so there is no
  database and no one-file-per-node folder. When the file is missing, notes
  saved in older `config.json` files move to `data/notes/notes.json` once.
- **History** tab: a check adds a small record to `data/history.json` only
  when a git node status or a manual folder version changes. The first check
  is always saved. The newest 60 records are kept. It covers git nodes and
  manual folders. The History counter counts saved records. The tab shows
  recent checks, how long a git update or a newer manual version has been
  waiting, git nodes that moved from update available to up to date, manual
  folders that moved from newer version to same or local newer, ComfyUI Manager match
  and version state changes for manual folders, and how often each git node
  failed its remote check. History is not part of Export JSON. Open git rows
  also show a waiting hint and an error count; open manual rows show a waiting
  hint for a newer version in ComfyUI Manager.
- **Export JSON** downloads the current result.
- Notes section at the bottom explains every status and the limits.
- Tab is reflected in the URL hash (`#all`, `#git`, `#manager`, `#manual`, `#disabled`, `#load-failures`, `#duplicates`, `#changes`, `#history`).
- No external fonts, scripts, images or network calls from the page.

## Limits and known behaviour

- Git checks show the remote head, not the commit date, changelog or size of
  the update. Use the repo link in a row for details.
- `git ls-remote` cannot tell if a new remote commit conflicts with local
  changes. The UI warns when a folder is dirty.
- The ComfyUI Manager pack list is only as fresh as its cache. A very new or
  unpublished pack can be missing until Manager refreshes the cache.
- Matching is deliberately conservative (folder name, `pyproject.toml`, and
  the git remote URL for git nodes only). A manual folder with an unrelated
  folder name and no `pyproject.toml` match is reported as unmatched.
-   The git match in ComfyUI Manager is information only. It does not prove that
  Manager installed the folder or that Manager can update it safely.
- A match by name only can point to a different repository (for example a
  fork or a copy). Compare the row's repository link with the ComfyUI Manager pack
  repository. In one full check, about 5 of 137 git matches had a different
  repository; most were the same author with a renamed repository.
- The checker runs on Windows paths by default but uses `os.path`, so it
  works with `COMFYUI_DATA_DIR` on other systems too.
- Load failures come from the newest ComfyUI log only. A folder that failed in
  an older run but loads now shows no failure. If the log is in another folder,
  set `COMFYUI_LOG_DIR` or `log_dir` in `config.json`.
- Duplicate installs are found by pack id or repository URL only. Two copies
  with different repository URLs and no shared pack id are not flagged.
- For a git node, the edit overlap needs the remote commit object. If the
  fetch in the check failed, no overlap is shown.
- For a ComfyUI Manager folder, the edit overlap runs only when a file or
  folder is newer than `.tracking`. It skips the folder when the pack versions
  cannot be read or downloaded, or when the archive is over the size limit.
  Manual folders are not checked.
- The edit overlap lists at most 50 paths per row. `total` shows the full
  count.
- Comfy Registry status is only a label from the registry data. A flagged or
  deprecated pack can still work. A failed API lookup for another installed
  version leaves its status unknown. The lookup cache lives in
  `data/registry_status_cache.json` and is not part of Export JSON.
- Disabled folders are found only in `custom_nodes/.disabled` and by a
  `.disabled` suffix on a folder in `custom_nodes`. Hidden entries such as
  `.trash` and separate backup folders such as `disabled_custom_nodes` are not
  read. A disabled folder can share a name with an active copy, or can be
  matched by pack id or repository URL; other copies are not searched.
- The server has no authentication and should stay on `127.0.0.1`.
- History is a short local record only (`data/history.json`, last 60 records,
  git nodes and manual folders). A record is added only when a git node status
  or a manual version changes; the first check is always saved. It is not a
  database and it is not exported.
- Old history records made before manual folders were added have no manual
  data. Manual waiting times and changes start from the first check after the
  update that includes them.
- Ignore, pin and notes are local preferences. Ignored nodes are still checked,
  and the `data/latest.json` content does not change.
- A pin is matched to the local commit (git) or local version (manual). After
  an update, the pin is stale and the row asks you to pin again or remove it.
  Manual folders show **Pinned** while pinned, even when no pack in ComfyUI Manager
  matches them. After unpin, the normal status returns.
- The safety scan is basic. It is a text-pattern search plus an OSV.dev lookup,
  not a security audit. It cannot prove that a node is safe.
- AI review and safety feedback can be wrong. The server removes claims that
  disagree with git facts or with the scan result, but it cannot check every
  sentence.
- AI calls send node context to the endpoint you configure. With an online
  endpoint, that data leaves this computer. The API key stays on this
  computer and is never sent to the browser.
- The review diff is cut at file boundaries at about 8,000 characters. The
  result states which files have no shown diff and the AI is asked to list
  them under limits. Files without a shown diff are not reviewed by the AI.
- `dirty_files` contains tracked files only. Untracked files are reported
  separately in `untracked_files`, and both count for overwrite overlap.
- The review runs `git fetch --depth=50 --no-tags` into `FETCH_HEAD` to read
  the incoming changes. It does not change the working tree or the branch.
- The safety tools need `pip-audit` and `bandit` in the dashboard Python:
  `python -m pip install pip-audit bandit`.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `error while attempting to bind on address` / port in use | Change **Dashboard port** in Settings (restart the server after), or run once with `--port 8766` and open http://127.0.0.1:8766 |
| Page shows "No ComfyUI Manager cache found" | Start ComfyUI Manager once so it downloads the pack list into `user/__manager/cache`, then refresh |
| Many git rows show `Network error` | Check network access to GitHub, DNS, VPN and proxy settings, then run Refresh checks |
| A git row shows `Remote not found` | Open the Repo link. The repository may be removed, renamed or private. Follow the next steps in the open row |
| A git row shows `Access denied` | Check your git credentials, SSH key or token, and access to the repository |
| Check is slow or stuck on a phase | Normal is about 30 seconds. Network timeouts are 30 seconds per repo and run 12 at a time |
| `python` cannot find the file | Run from an absolute path as shown in Quick start, and use the venv Python |
| Server shows old results after editing code | Restart `server.py` (Python modules are loaded once) |
| `data/latest.json` was deleted | It is recreated on the next check; the page starts a check on load when the file is missing |

## AI assistant (optional)

The dashboard can call an AI model through the backend. The API key never
reaches the browser.

- **Ask AI about this update** tile: reviews the update, local changes,
  overwrite risk, and whether the same fix is already upstream.
  How it works:
  - **Fact pack first.** The server computes facts from git before the AI
    call: local and upstream commit hashes, incoming commit list, changed
    file count, which files have a shown diff and which were cut, fast-forward
    state, local commits ahead, tracked uncommitted files, untracked files,
    local diff cut state, and the overlap between local files and the update.
  - **The model gets these facts.** The user message starts with a short
    **System facts (from git)** list, then the context JSON. The system prompt
    gives a data dictionary, an evidence rule, a risk and recommendation
    policy, and the JSON fields. It says: base local-change statements only
    on `dirty_files`, `untracked_files`, `local_diff` and `computed_facts`.
  - **Result fields.** `summary`, `changes` (list), `risk`, `risk_reason`,
    `recommendation` (`update`, `skip` or `review`), `reason`, `conflicts`,
    `evidence` (list), `limits`, and `notes`. The server computes
    `local_changed_files`, `local_changes`, `overwritten_files`,
    `recommendation_text`, `validation_notes` and `parsed_ok`.
  - **Server checks.** The server shows a **System facts** block in the UI.
    It sets the recommendation to `review` when the update overlaps local
    files (tracked or untracked), when the branch is not fast-forward, when
    the AI reply is not valid JSON, or when a `skip` reason relies on a false
    local-change claim. It removes evidence that cites files not in the
    change set or local files, and adds a note when the AI text names unknown
    files or when the diff was cut. When no local changes exist, it removes
    false local-change and overwrite claims but keeps advice clauses such as
    "Back up local files before you update" unless the same clause states a
    false fact. When local changes do exist, true local-change statements are
    kept and the server adds the overlap files to `conflicts` when missing.
  - **Prompt and raw reply.** The result includes **Message sent to the AI
    model**: open it to read the exact system and user text. If the reply is
    not valid JSON, the UI shows the raw reply and the system facts.
  - **Token limit.** The default `max_tokens` is 4096, enough for the longer
    JSON reply with evidence and limits.
- **Edited-file list in a note**: the **List edited files with AI** button in
  the note box sends the edited file list (path and status) and a local diff
  of changed text files (cut at 4,000 characters) to the model. The server
  builds the note text from the facts: `- <path> (<status>)` lines in a fixed
  order. The AI reply may only add one short description per existing file.
  Server checks drop descriptions for paths that are not in the list and
  descriptions that name other files. If the AI call fails or the reply is not
  valid JSON, the note still gets the file list and the UI shows a warning.
  New files get the status "new file" only, with no diff sent. New files are
  low priority: in the note they are grouped by top folder (for example
  `- scripts/ (11 new files)`), root files stay one per line, and at most 10
  new-file lines are shown.
  - **Git nodes:** the facts come from `git diff --name-status HEAD` and
    `git ls-files --others --exclude-standard`.
  - **ComfyUI Manager folders (and matched manual folders):** the server asks
    `https://api.comfy.org/nodes/<pack>/versions/<version>` for the installed
    version, downloads its zip (limit 40 MB zip, 200 MB unpacked, 20,000
    files), and compares SHA-256 hashes of every file with the local folder.
    Files that differ are `modified`, files in the pack but not on disk are
    `deleted`, and files on disk but not in the pack are `new file`. Files
    that the pack's own `.comfyignore` lists (for example `scripts/`, `docs/`
    or `.gitignore`) are not listed as new files. The note adds one short line
    with how many new files were skipped this way. A `.comfyignore` with a `!`
    line is not used, so no file is hidden by mistake. A unified diff of
    modified text files (up to 400 KB each) is built for the AI
    descriptions. The archive is read in memory; nothing is unpacked. Zip
    entries with `..` or an absolute path are ignored. If the version is not
    in the Comfy Registry or the download fails, the UI shows the error and
    no list.
  - **Skipped paths (both routes):** `.git`, `.github`, `__pycache__`,
    `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.ipynb_checkpoints`,
    `.cache`, `node_modules`, `.tox`, `.venv`, `venv`, `*.pyc`, `*.pyo`,
    `.tracking`, `.DS_Store`, `Thumbs.db` and `desktop.ini`. These folders are
    generated by tools, so they are not hand edits. Files that are missing
    from the pack and not listed in `.comfyignore` still show as `new file`.
  - The AI is called only when the diff has changes and AI is on.
- **Safety scan**: a basic text-pattern scan of Python files plus an OSV.dev
  check of `requirements.txt`. The scan reports the matched code line and
  whether the scan was complete (time limit, 20-finding cap, 10-package cap,
  failed OSV queries). The server shows a **System facts** block from the
  scan itself, separate from the AI text. The server removes AI claims about
  issues that the scan did not report, removes claims that a node is safe,
  and adds a note when the scan is incomplete or the AI text lacks the
  basic-scan disclaimer. Advice clauses such as "Use subprocess with
  shell=False" are kept unless the same clause states a false fact.
  PyTorch `.eval()` calls are not reported as `eval/exec`.
- **Safety tools** tile: runs `pip-audit` and `bandit` on one node folder
  and shows their output. It asks for confirmation first. No files are
  changed. Both tools must be installed in the same Python as the dashboard.
- **Chat**: ask follow-up questions about a node.
- **Settings**: enable AI, set base URL, model, temperature, max tokens,
  and save or clear the API key.

The AI text is a helper, not a fact source. The server checks the fields that
can be computed from git or from the scan, but an AI model can still make
mistakes. Always check the system facts and the code before you update or
trust a node.

## Integration contract with `troubleshooting/`

The side project is separate now. To attach it later, use one of these paths:

1. **Read the JSON.** Load `node-updates/data/latest.json` from
   `troubleshooting/tools/collect.py` and use `git.counts`, `git.items`,
   `manual.counts`, `manual.items`.
2. **Import the checker.** Add `node-updates` to `sys.path` and call
   `checker.check_all()`; it returns the same dict as the JSON file and uses
   only the standard library. `checker.classify(path)` and
   `checker.manager_state()` follow the same rules as `collect.py`.

Suggested mapping if the results are added to `troubleshooting/` later:

- `custom-nodes.csv`: add `has_update` / `git_status` from
  `git.items[].status` (key: folder name).
- `install-sources.md`: add a `manual` match column (pack id + latest
  version) from `manual.items`.
- `environment.md`: add a short "updates available" summary from
  `git.counts` and `manual.counts`.

## Sharing this folder

Before you share or publish this project:

- Keep `config.json` local. It can contain an API key and your folder paths.
  It is listed in `.gitignore`.
- Keep `data/latest.json`, `data/latest.prev.json`, `data/history.json`,
  `data/notes/notes.json` and `data/registry_status_cache.json` local. They
  contain your folder paths and node list. All are listed in `.gitignore`.
- Do not publish `__pycache__/` or `*.pyc` files.
- The default data folder is `Documents/ComfyUI` under your home folder. If
  your ComfyUI folder is different, set it in Settings or with
  `COMFYUI_DATA_DIR`.
- The dashboard is a local tool. It has no login and no access control. Do not
  expose it to a network.

## Development notes

- Change code, then run the checks below.
- Keep the checker standard-library-only unless there is a strong reason.
- Keep the page free of external resources.
- Bump `APP_VERSION` in `checker.py` when the JSON shape changes in a way
  that consumers must know about.
- Keep this folder independent of `troubleshooting/` and of any chat history.

Checks:

```bash
python -m py_compile checker.py server.py
node --check static/app.js
python checker.py
```

The review, safety, local data and UI logic tests run from unittest:

```bash
python -m unittest discover -s tests
```

The UI logic tests call `node --test tests/test_local_ui.mjs` and are skipped
when Node.js is not installed. The tests do not need the network or the AI
model. A page load and a live review are the current end-to-end verification.

## License

MIT. See [LICENSE](LICENSE).

## Links

- GitHub: <https://github.com/IRocK93>
- Buy me a coffee: <https://ko-fi.com/IRocK>

## Console control

- Press **Ctrl +C** in the server window to stop the dashboard.
- To start the dashboard in one line, double‑click `start-dashboard.bat` or run:
  ```bash
  python server.py
  ```
