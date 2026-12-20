# Handover: ComfyUI Node Update Dashboard

Status: working side project, version 1.3.0 (`APP_VERSION` in `checker.py`).
Update 2026-12-20: review redesign. The fact pack now includes commits,
diff coverage, fast-forward state, untracked files and local commits ahead.
The review prompt gives a data dictionary, evidence rule and decision policy.
The server checks the AI result against git facts and shows a System facts
block. `max_tokens` is 4096. Added stdlib tests under `tests/`. Also:
clause-stripping keeps advice, the review shows the message sent to the model
(`model_input`), and the safety tools tile names pip-audit and bandit. No data
format change.
UI update 2026-12-19: `.bat` launcher, action tiles in detail rows, round `?`
buttons on cards and panels (no JSON change, version stays 1.1.0).
Folder: this folder (the node-updates project root).
First built: 2026-12-19
This project is independent from the chat and from `troubleshooting/`.
Everything needed to run, understand and continue it is in this folder.

## What it does

- Checks git-based custom nodes for remote updates (read-only).
- Matches git folders against the ComfyUI Registry cache as extra
  information (shown as a **ComfyUI Manager** badge; the git status does not
  change).
- Checks manual installs for a matching ComfyUI Registry pack that
  ComfyUI-Manager can update.
- Shows both in a local web dashboard with filters, search, details and
  refresh control.
- Optional AI review and chat about a node update, plus a basic safety scan
  with AI feedback.

Read `README.md` for setup, rules, API and the JSON schema.

## Current state (last verified run)

- Python files compile, `app.js` passes `node --check`, the dashboard loads
  in the browser with no console errors.
- Tested in the browser: tabs, summary cards, status filter, search, sort,
  row expand, copy buttons, Export JSON, and a full Refresh checks run with
  progress bar and updated results.
- Last snapshot (2026-12-19): 455 active nodes = 219 Manager registry +
  218 git + 18 manual.
  - Git (after the matching cleanup): 61 update-available, 152 up-to-date,
    2 local-ahead, 3 error, 0 no-remote; 15 dirty, 3 detached; 137 also
    match a registry pack (was 140 before the loose-name rules were removed).
  - Git registry example: `ComfyUI-NO8D-controls` → `no8d-controls` 1.6.0
    (git status stays `update-available`).
  - Manual: 3 matched (all high confidence), 15 unmatched.

## Findings worth keeping

Manual folders that match a registry pack:

| Folder | Registry pack id | Local | Registry latest |
| --- | --- | --- | --- |
| `ComfyUI-H3-Multishot` | `comfyui-h3-multishot` | 2.6.5 | 2.7.2 |
| `KreaSeedVarianceEnhancer` | `krea-seed-variance-enhancer` | 1.1.1 | 1.2.0 |
| `ComfyUI-SenseNova-U1` | `ComfyUI-SenseNova-U1` | 0.3.0 | 0.3.0 |

Git failures on the last run (GitHub says repository not found):

- `ComfyUI-Flux2Klein-Enhancer` — remote `https://github.com/capitan01R/ComfyUI-Flux2Klein-Enhancer.git/`
- `image-resize-comfyui` — remote `https://github.com/palant/image-resize-comfyui/`
- `joyai_image` — remote `https://github.com/smthemex/ComfyUI_JoyAI_Image/`

These may be renamed, removed or private upstream. The checker reports them
as `error` and does not retry.

## Design decisions

1. **Read-only by design.** The tool uses `git ls-remote` and local read-only
   git commands. It never fetches or pulls, and it never installs, removes or
   edits nodes. The dashboard gives instructions and copyable commands only.
2. **Standard library only.** No pip packages, no build step, no external
   web assets. This matches the `troubleshooting/tools/collect.py` style and
   keeps handover simple.
3. **Separate folder.** The side project lives in `node-updates/` and shares
   no files with `troubleshooting/`. Integration is planned through
   `data/latest.json` or `checker.check_all()`.
4. **Registry cache, not the online API.** The checker reads Manager's local
   registry cache (`user/__manager/cache/*_nodes.json`). Manager refreshes it,
   so there is no extra login, rate limit or network dependency for manual
   matching.
5. **Conservative manual matching.** Folder name and `pyproject.toml` only.
   README-link matching was tested and removed because it matched a
   dependency pack (`ComfyUI-GGUF`) to `ComfyUI_JoyAI_Echo_GGUF_Nodes`.
6. **Manager's `cnr` label is not trusted.** Manager labels every manual
   folder `cnr` / version `unknown`. The checker compares with real registry
   entries instead and shows the Manager label only as context.
7. **Only one refresh at a time.** A lock prevents two checks from running
   together. Results replace `data/latest.json` atomically; a failed check
   keeps the old file.
8. **Loopback only.** The server binds to `127.0.0.1` and has no login.
9. **Tomllib / Python 3.11+.** Used to read `pyproject.toml` without a
   dependency.
10. **Git nodes also match the registry (v1.1.0).** The same rules as manual
    matching run for git folders, plus the git remote URL as repository
    evidence. The result is stored in `git.items[].registry` and shown as
    a **ComfyUI Manager** badge, a detail block and the **ComfyUI Manager** chip.
    It is information only and never changes the git status. Example:
    `ComfyUI-NO8D-controls` → pack `no8d-controls`, registry latest `1.6.0`
    (local git HEAD `b463f0e`, 2026-10-08).
    Matching is exact only: folder name, `pyproject.toml` project name, or
    repository URL. The loose "remove separators" rules and the
    `norm_key` / `by_key_*` indexes were removed after the match review
    (they gave 3 wrong git matches). Pack-name evidence is skipped when the
    pack name equals its id, so no line repeats. `confidence` is always
    `high` for now.

11. **Icons instead of text walls (UI only).** Detail rows start with action
    tiles: GitHub icon = open the repository, ComfyUI icon = step in ComfyUI
    Manager, copy icon = copy the command, box icon = copy the pack id.
    Long evidence lists are folded in `<details>`; short hints replace long
    callouts. JSON shape does not change.
12. **Round `?` per component.** Each summary card and each panel heading has
    a round `?` button. It opens `#info-modal` with text from the `INFO` map
    in `app.js`. Close with ✕, Esc or a click outside; focus returns to the
    button.
13. **Easy start.** `start-dashboard.bat` runs `server.py` with the ComfyUI
    venv Python. `server.py` opens the browser on start; `--no-open` turns
    this off.
14. **Settings window with auto-detect (UI only for the JSON shape).**
    `config.json` in this folder stores `data_dir`, `port` (dashboard) and
    `comfyui_port`. The **Settings** button opens a small form: **Auto-detect**
    searches known ComfyUI paths and one-level scans (home, Documents,
    Desktop, `C:\`, `D:\`), checks that `custom_nodes` exists, and probes
    common ports in parallel on `127.0.0.1:<port>/system_stats` for a running
    ComfyUI (on 2026-12-19 it found ComfyUI on port 8000). `/api/settings`
    does not probe, so page load stays fast. The user confirms or edits the fields, then
    clicks Save. The server validates and writes `config.json` atomically.
    A folder change starts a new check; `run_refresh` re-reads the folder
    from `config.json` at the start of each run. A port change needs a server
    restart (`server.py` reads the port from `config.json` when it starts).
    `COMFYUI_DATA_DIR` still overrides `data_dir`, and `--port` still
    overrides the port for one run. The dashboard port is fixed at start, so
    the UI only reports `restart_required`. The ComfyUI action tiles now open
    `http://127.0.0.1:<comfyui_port>` when the port is set.     `APP_VERSION`
    stays `1.1.0` (no JSON change).

15. **Difference-only refresh view.** After each refresh the page shows the
    full table again. A small view that lists only nodes whose status,
    registry match, evidence or version changed, plus new/removed folders,
    uses the same data and costs nothing. It needs no history database, only
    a "last refresh" snapshot in memory (`state.prev`). A **Changed** chip
    appears in both Git and Manual tabs when any item changed. A note under
    the table shows how many folders were removed since the last refresh.
    The Refresh button saves the previous check data before starting a new
    run.

16. **Stale-data signal in the top bar.** The page already shows
    "Last check: …", but it did not say how old is too old. A short line
    shows how long ago the check finished (e.g., "23 min ago") and appends
    "— data may be old" when older than 30 min. It uses the stored
    `generated_at` timestamp and one plain threshold. The `<span id="last-age">`
    element was added below the last-checked line.

17. **Landing on a panel by default when data is empty or old.** The page
    shows summary cards first. When data is missing, most users go straight
    to Git nodes. In `boot()` the Git tab now opens first when no data is
    present (`setTab('git')`).

18. **Detect-only re-run for the data folder only.** The full check takes
    25–30 s. If a user suspects the wrong folder, they do not want to
    re-run git checks. A light `POST /api/settings/validate` step (just
    scan `custom_nodes` and read `pyproject.toml` for a sample) confirms the
    folder and the registry cache match without the network cost. It reuses
    `folder_info` from `server.py`.

19. **One-way share link for a single row.** When someone asks "is this
    folder an update?", a link that opens the dashboard on the right tab with
    that row expanded and searched makes the read-only answer easier. It
    must stay local, so the link only works if the server is already running.
    A **Copy row link** tile appears in both Git and Manual detail rows. It
    copies a URL like `http://127.0.0.1:8765/#git?q=<folder-name>` (or
    `#manual?q=…`). On page load the hash `?q=` is parsed and the search box
    is filled automatically, opening the correct tab and row.

20. **Visual cleanliness for the grid and action tiles.** The tiles and
    detail grid are good, but some long path text can wrap sharply. A small
    style pass: `.last-age` uses muted color and 12.5 px font; long folder
    paths already wrap with `overflow-wrap: anywhere`. No new dependencies.

21. **README / known-pack help for "possible match" rows.** Some manual rows
    show "Possible match (review)" by name only. The callout text now tells
    the user how to verify: compare the folder's `pyproject.toml` project
    name and repository URL with the registry pack. If they differ, this is
    not the same node. README-link matches were already removed as wrong.
    This keeps it read-only and simple.

22. **Clean Ctrl+C and one-line start in the console.** The background
    server stops cleanly on Ctrl+C, but the desktop workflow still leans on
    the `.bat` file. A short note in README.md and HANDOVER.md about pressing
    Ctrl+C and the exact run command removes friction when the bat file is
    wrong or the venv Python moves. It is a small doc edit; the project
    stays self-contained.

23. **Clause stripping keeps advice (2026-12-20).** The server removes AI
    clauses that claim local changes, overwriting, or safety issues that git
    or the scan did not report. A clause that gives advice or an instruction
    is kept unless the same clause also states a false fact. Examples kept:
    "Back up local files before you update", "Review local changes first",
    "Use subprocess with shell=False", "Verify that torch.load uses
    weights_only=True". Negation now applies per matched phrase, not to the
    whole clause.
24. **Show the prompt sent to the model (2026-12-20).** `POST /api/ai/review`
    returns `model_input.messages` (system and user text). The review result
    shows a folded **Message sent to the AI model** block. The API key is
    still never sent to the browser.
25. **Safety tools tile text (2026-12-20).** The tile subtitle now says
    "run pip-audit and bandit checks". Behaviour does not change.
26. **Docs for publication (2026-12-20).** README lists the AI and safety
    API endpoints, the safety tools, the prompt view, clause-stripping
    rules, AI/safety limits and how to install pip-audit and bandit. The
    Help window and the AI `?` note match this text. README also has a
    "Sharing this folder" list: `config.json` (may hold an API key),
    `data/latest.json` and `__pycache__/` stay local. `.gitignore` already
    covers them.

27. **Review redesign: facts first (2026-12-20).**
    - `checker.review_context` adds: `commits`, `commit_count`,
      `commits_omitted`, `stat_truncated`, `diff_truncated`,
      `diff_files_included`, `diff_files_omitted`, `untracked_files`,
      `untracked_files_total`, `local_diff_truncated`, `base_is_ancestor`,
      `fast_forward`, `local_commits_ahead`. The diff is cut at file
      boundaries (`fit_diff_to_limit`), not mid-hunk.
    - `server.review_facts` / `review_computed` produce one fact source for
      the model, the UI and the validator. Overlap includes tracked dirty
      files and untracked files.
    - `server.REVIEW_SYSTEM_PROMPT` replaces the old prompt: data dictionary,
      evidence rule (base local-change statements only on `dirty_files`,
      `untracked_files`, `local_diff`, `computed_facts`), risk and
      recommendation policy, and a JSON schema with `risk_reason`,
      `evidence` and `limits`. The user message starts with the system facts.
    - `apply_review_facts` now validates the result: unknown-file evidence is
      removed; unknown file names in the text add a note; the recommendation
      becomes `review` on overlap, not fast-forward, invalid JSON, or a `skip`
      based on a false local claim. The old silent `skip/review -> update`
      flip is removed. `recommendation` is the code; `recommendation_text` is
      separate. `validation_notes` lists the system checks.
    - Local-change claim removal runs only when no local changes exist. When
      local changes exist, true statements in `reason`/`conflicts`/`limits`
      are kept; the overlap files are added to `conflicts` if missing.
    - UI shows **System facts (from git)**, **System checks**, the new fields,
      and the **Raw AI reply** when JSON parsing fails.
    - `max_tokens` in `config.json` is 4096.
28. **Stdlib tests (2026-12-20).** `tests/test_review_rules.py` covers clause
    stripping, diff cutting, review facts, "apply review facts" rules, parse
    fallback and safety grounding. Run with
    `python -m unittest discover -s tests`. No network and no model needed.

## Intentionally not done

- No update, pull, install or remove actions from the UI.
- No `git fetch` (so the UI cannot show commit dates, sizes or changelogs of
  remote changes; it shows hashes and links to the repo).
- No history or trend storage; each refresh overwrites `data/latest.json`.
- No online registry refresh; cache freshness depends on Manager.
- No authentication, HTTPS, or remote access.
- No full end-to-end test suite; unit tests cover the rule functions, and
  live checks are compile checks, a checker run, a live AI review and a
  browser check.
- No claim that the safety scan or the AI text proves a node is safe.
- No packaging (no installer, service, or scheduled task).
- No automatic server restart after a port change; the UI asks for a manual
  restart.
- No scheduled auto-refresh; the user clicks Refresh checks.
- No integration edits in `troubleshooting/` yet.

## Suggested next steps

1. **Integrate with tracking.** In `troubleshooting/tools/collect.py`, read
   `node-updates/data/latest.json` (or import `checker`) and add git update
   status to `custom-nodes.csv` / `install-sources.md`, and a manual-match
   column to `install-sources.md`. See README, "Integration contract".
2. **Optional actions with confirmation.** Add buttons for copying the
   `git pull` command (already there) or running an update only after an
   explicit, per-node confirmation. Keep the default read-only.
3. **History.** Save timestamped results (for example
   `data/history/YYYY-MM-DD.json`) to show what changed since the last check.
4. **Registry freshness.** Add an optional forced refresh of the registry
   list through Manager's cache or the public registry API if the cache is
   old.
5. **CSV/Markdown export** for the troubleshooting notes.
6. **Tests.** Add unit tests for `parse_ls_remote`, `parse_status_header`,
       `norm_repo`, `match_registry`, `version_state` and `check_manual_node` with fake
   folders and a small fake registry dict.
7. **Configurable paths.** Done: Settings window + `config.json` (decision 14).

## How to resume in a new chat / developer session

1. Read `README.md` (rules, API, schema) and this file.
2. Run `checker.py` with the ComfyUI venv Python to refresh data.
3. Start `server.py`, open http://127.0.0.1:8765, and test changes there.
4. Run the compile checks listed in README, "Development notes".
5. Do not edit files outside `node-updates/` unless the task is the planned
   integration with `troubleshooting/`.

## Handover checklist

- [x] Runs from this folder with the ComfyUI venv Python and `git`.
- [x] No imports or files outside this folder at runtime (folder and ports
      set in Settings / `config.json`; env vars still work).
- [x] No third-party packages; no external web resources.
- [x] README covers setup, config, rules, data schema, API, limits,
      troubleshooting and integration.
- [x] HANDOVER covers state, decisions, findings and next steps.
- [x] Runtime output excluded from version control (`.gitignore`).
- [ ] Optional: add a git repository for this folder, or move it into its
      own repository, when development starts separately.

- [x] Press **Ctrl +C** to stop the server.
- The dashboard can be started with one line: double‑click `start-dashboard.bat` or run `server.py` with the ComfyUI venv Python.
