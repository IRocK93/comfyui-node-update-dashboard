# Follow-up Feature Plans

## Current features and status

- Git node update checks with remote commit comparison.
- Registry matching for git and manual nodes, shown as the **ComfyUI Manager** badge.
- Filters, search, sort, row details, copy commands, and export.
- Optional AI review and chat: **Ask AI about this update** tile, chat panel, and model settings.
- Basic safety scan with AI feedback and system facts in package details.
- Safety tools tile: runs pip-audit and bandit on one node folder (read-only).
- AI review fact pack, decision policy, server validation and System facts
  block in the UI. The review shows the exact messages sent to the model.
- Stdlib unit tests for review and safety rules (`tests/`).
- Settings with auto-detect and clear-saved-key control.

Status: working side project. Python files compile, `app.js` passes `node --check`, dashboard loads in browser.

Plans for the two features kept after review. The other five follow-up
features (offline mode, node health check, dependency conflict detection,
multi-ComfyUI support, unused node detection) were scrapped: they added
complexity without enough value. See the review in the chat for details.

## 1. Validate port (check if ComfyUI is alive on a port)

**What:** A "Validate port" button next to the ComfyUI port field that tests if ComfyUI responds on that port, mirroring "Validate this folder."

**Files:** `server.py`, `static/index.html`, `static/app.js`

**Steps:**
1. Add `POST /api/settings/validate-port` in `server.py` `do_POST`. Read `{port}` from body. Reuse the existing `probe_comfy(port)` function. Return `{"port": int, "alive": bool}`.
2. Add a small button under the ComfyUI port field in `index.html`: `<button id="set-validate-port" ...>Validate port</button>`.
3. Add a `validatePort()` function in `app.js` that calls the endpoint and shows a hint ("ComfyUI is alive on port X" / "No response on port X").
4. Wire the button click to `validatePort()`.

**Data changes:** None.
**Risk:** Low. Reuses existing `probe_comfy`.

## 2. Registry cache staleness warning

**What:** Show a warning when the registry cache file is older than a threshold (e.g., 7 days).

**Files:** `static/app.js`, `static/index.html` (minor)

**Steps:**
1. In `renderAll` or `renderManual`, check `state.data.manual.registry.cache_mtime`. If older than 7 days, show a warning in the registry note: "Registry cache is X days old. Open ComfyUI Manager to refresh it."
2. Add a warning badge on the manual tab or summary card.
3. Optionally add a `cache_age_days` field to the result for easier frontend use.

**Data changes:** None (uses existing `cache_mtime`).
**Risk:** Low. Pure frontend change.

## Recommended order

1. Validate port (1) — trivial, builds on existing code
2. Registry cache staleness warning (2) — trivial, frontend only

## Open questions

(none)
