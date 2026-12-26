"""Check ComfyUI custom nodes for updates (read-only).

Run with Python 3.11 or newer (the ComfyUI venv Python is known to work):
    python checker.py

Or by hand:
    python /path/to/node-updates/checker.py

What it does:
- For every git custom node: compares the local HEAD with the remote branch
  head using `git ls-remote`. It never fetches, pulls, or edits a node folder.
- For every git and manual custom node: looks for a matching pack in the
  ComfyUI Manager pack list that ComfyUI-Manager already keeps on disk.
- Writes data/latest.json. The dashboard server reads this file.

Only the Python standard library and git are used.
"""

from __future__ import annotations

import collections
import concurrent.futures
import datetime as dt
import difflib
import fnmatch
import hashlib
import io
import json
import os
import re
import sys
import threading
import subprocess
import time
import tomllib
import zipfile
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

APP_VERSION = "1.8.1"

SAFETY_PATTERNS = [
    ("eval or exec", r"(?<![\w.])(eval|exec)\s*\(|\bbuiltins\.(eval|exec)\s*\("),
    ("subprocess", r"\bsubprocess\.(run|Popen|call|check_output|check_call)\s*\("),
    ("os.system", r"\bos\.system\s*\("),
    ("pickle load", r"\bpickle\.loads?\s*\("),
    ("torch.load", r"\btorch\.load\s*\("),
    ("base64 decode", r"\bbase64\.(b64decode|decodebytes)\s*\("),
    ("raw IP URL", r"https?://\d+\.\d+\.\d+\.\d+"),
]

# DATA is the ComfyUI data folder (custom_nodes, user/__manager, ...).
# The dashboard Settings window saves it to config.json in this folder.
# The environment variable COMFYUI_DATA_DIR, when set, overrides the file.
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
DEFAULT_DATA_DIR = os.path.join(os.path.expanduser("~"), "Documents", "ComfyUI")
DEFAULT_PORT = 8765
DEFAULT_COMFYUI_PORT = 8188
LATEST = os.path.join(HERE, "data", "latest.json")
PREV = os.path.join(HERE, "data", "latest.prev.json")
HISTORY = os.path.join(HERE, "data", "history.json")
HISTORY_MAX_RUNS = 60
LOCAL_NOTE_MAX = 2000
CONFIG_LOCK = threading.Lock()
NOTES_DIR = os.path.join(HERE, "data", "notes")
NOTES = os.path.join(NOTES_DIR, "notes.json")
NOTES_VERSION = 1
NOTES_LOCK = threading.Lock()

DATA = CUSTOM = MANAGER_DIR = MANAGER_HISTORY = MANAGER_CACHE = ""


def _bad_node_name(name):
    return (
        not name or len(name) > 200
        or "/" in name or "\\" in name or ".." in name or "\x00" in name
    )


def clean_notes(raw):
    """Return a clean name -> note map (short local notes)."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for name, text in raw.items():
        key = str(name or "").strip()
        if _bad_node_name(key):
            continue
        note = str(text or "").strip()[:LOCAL_NOTE_MAX]
        if note:
            out[key] = note
        if len(out) >= 2000:
            break
    return out


def clean_ignored(raw):
    """Return a clean list of ignored node folder names."""
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        name = str(item or "").strip()
        if _bad_node_name(name) or name in out:
            continue
        out.append(name)
    return out


def clean_pins(raw):
    """Return a clean name -> pin map. A pin keeps a node at one version."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for name, pin in raw.items():
        key = str(name or "").strip()
        if _bad_node_name(key) or not isinstance(pin, dict):
            continue
        commit = str(pin.get("commit") or "").strip()[:64]
        version = str(pin.get("version") or "").strip()[:64]
        if not commit and not version:
            continue
        out[key] = {"commit": commit, "version": version}
    return out


def _read_config_raw():
    """Return the raw config.json object, or None when it is missing or bad."""
    try:
        with open(CONFIG, encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:  # noqa: BLE001
        return None
    return raw if isinstance(raw, dict) else None


def load_config():
    """Read config.json. Return defaults when the file is missing or bad."""
    out = {
        "data_dir": "", "port": DEFAULT_PORT, "comfyui_port": DEFAULT_COMFYUI_PORT,
        "log_dir": "", "ignored": [], "pins": {},
        "ai": {
            "enabled": False, "base_url": "", "model": "", "api_key": "",
            "endpoint_type": "", "preset": "",
            "temperature": 0.2, "max_tokens": 4096,
        },
    }
    raw = _read_config_raw()
    if raw is None:
        return out
    if isinstance(raw.get("data_dir"), str):
        out["data_dir"] = raw["data_dir"].strip()
    if isinstance(raw.get("log_dir"), str):
        out["log_dir"] = raw["log_dir"].strip()
    out["ignored"] = clean_ignored(raw.get("ignored"))
    out["pins"] = clean_pins(raw.get("pins"))
    for key in ("port", "comfyui_port"):
        try:
            value = int(raw.get(key))
        except (TypeError, ValueError):
            continue
        if 1 <= value <= 65535:
            out[key] = value
    raw_ai = raw.get("ai")
    if isinstance(raw_ai, dict):
        ai = out["ai"]
        if isinstance(raw_ai.get("enabled"), bool):
            ai["enabled"] = raw_ai["enabled"]
        for k in ("base_url", "model", "api_key", "endpoint_type", "preset"):
            if isinstance(raw_ai.get(k), str):
                ai[k] = raw_ai[k].strip() if k != "api_key" else raw_ai[k]
        for k in ("temperature",):
            try:
                v = float(raw_ai.get(k))
            except (TypeError, ValueError):
                continue
            if 0 <= v <= 2:
                ai[k] = v
        try:
            v = int(raw_ai.get("max_tokens"))
        except (TypeError, ValueError):
            v = None
        if v and 64 <= v <= 8192:
            ai["max_tokens"] = v
    return out


def save_config(cfg):
    tmp = f"{CONFIG}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG)
    return CONFIG


def _write_notes(notes):
    """Write notes.json. The caller holds NOTES_LOCK."""
    os.makedirs(NOTES_DIR, exist_ok=True)
    tmp = f"{NOTES}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"version": NOTES_VERSION, "notes": notes}, f, indent=2, ensure_ascii=False)
    os.replace(tmp, NOTES)


def _read_notes_file():
    """Return the notes map, or None when notes.json is missing or bad."""
    try:
        with open(NOTES, encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return None
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(raw, dict):
        return {}
    return clean_notes(raw.get("notes"))


def load_notes():
    """Read local notes from data/notes/notes.json.

    Notes from older versions were kept in config.json. Move them to the
    notes file once, then remove them from config.json.
    """
    with NOTES_LOCK:
        notes = _read_notes_file()
    if notes is not None:
        return notes
    return _migrate_notes()


def _migrate_notes():
    """Move notes from config.json to notes.json. Return the moved notes."""
    with NOTES_LOCK:
        # Check again in case another request moved the notes first.
        notes = _read_notes_file()
        if notes is not None:
            return notes
        raw_cfg = _read_config_raw()
        if raw_cfg is None or "notes" not in raw_cfg:
            return {}
        notes = clean_notes(raw_cfg.pop("notes"))
        _write_notes(notes)
    with CONFIG_LOCK:
        save_config(load_config())
    return notes


def save_notes(raw):
    """Save local notes in data/notes/notes.json. Return the clean notes."""
    notes = clean_notes(raw)
    with NOTES_LOCK:
        _write_notes(notes)
    return notes


def save_local_config(patch):
    """Save local notes in data/notes/notes.json and ignore list/pins in config.json."""
    patch = patch if isinstance(patch, dict) else {}
    if "notes" in patch:
        save_notes(patch.get("notes"))
    with CONFIG_LOCK:
        cfg = load_config()
        if "ignored" in patch:
            cfg["ignored"] = clean_ignored(patch.get("ignored"))
        if "pins" in patch:
            cfg["pins"] = clean_pins(patch.get("pins"))
        if "ignored" in patch or "pins" in patch:
            save_config(cfg)
    return cfg


def set_data_dir(path):
    """Point the checker at a ComfyUI data folder. Empty path uses the default."""
    global DATA, CUSTOM, MANAGER_DIR, MANAGER_HISTORY, MANAGER_CACHE
    DATA = os.environ.get("COMFYUI_DATA_DIR") or path or DEFAULT_DATA_DIR
    CUSTOM = os.path.join(DATA, "custom_nodes")
    MANAGER_DIR = os.path.join(DATA, "user", "__manager")
    MANAGER_HISTORY = os.path.join(MANAGER_DIR, "batch_history")
    MANAGER_CACHE = os.path.join(MANAGER_DIR, "cache")


set_data_dir(load_config()["data_dir"])

GIT_WORKERS = 12
NETWORK_TIMEOUT = 30
LOCAL_TIMEOUT = 20


def now_iso():
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def sanitize_url(url):
    """Hide credentials if a remote URL contains them."""
    return re.sub(r"(https?://)[^/@\s]+@", r"\1", (url or "").strip())


def norm_repo(url):
    """Normalise a repository URL so owner/repo comparisons are stable."""
    u = (url or "").strip()
    if not u:
        return ""
    u = re.sub(r"^git\+", "", u)
    m = re.match(r"^(?:ssh://)?git@([^:/]+)[:/](.+)$", u)
    if m:
        u = f"https://{m.group(1)}/{m.group(2)}"
    try:
        parts = urlsplit(u)
        if parts.netloc:
            host = parts.netloc.lower()
            if host.startswith("www."):
                host = host[4:]
            path = parts.path.rstrip("/")
            if path.lower().endswith(".git"):
                path = path[:-4]
            return f"https://{host}{path}".lower()
    except ValueError:
        pass
    u = u.split("#")[0].split("?")[0].rstrip("/")
    if u.lower().endswith(".git"):
        u = u[:-4]
    return re.sub(r"^http://", "https://", u, flags=re.I).lower()


def clean_err(text):
    text = sanitize_url((text or "").strip())
    if not text:
        return ""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for line in reversed(lines):
        low = line.lower()
        if low.startswith(("fatal:", "error:", "remote:")):
            return line[:260]
    return lines[0][:260]


def folder_size_bytes(path):
    """Sum the size of all files under *path* (read-only)."""
    total = 0
    try:
        for dirpath, _dirnames, filenames in os.walk(path):
            for fname in filenames:
                try:
                    total += os.path.getsize(os.path.join(dirpath, fname))
                except OSError:
                    pass
    except OSError:
        pass
    return total


def run_cmd(cmd, timeout=LOCAL_TIMEOUT, network=False):
    env = os.environ.copy()
    if network:
        env["GIT_TERMINAL_PROMPT"] = "0"
        env["GCM_INTERACTIVE"] = "never"
        env["GIT_SSH_COMMAND"] = "ssh -oBatchMode=yes -oConnectTimeout=10"
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        r = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout,
            encoding="utf-8", errors="replace", env=env, creationflags=flags,
        )
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"Timed out after {timeout}s"
    except FileNotFoundError as exc:
        return 127, "", str(exc)
    except Exception as exc:  # noqa: BLE001
        return 1, "", str(exc)


# --------------------------------------------------------------------------
# scan custom node folders (same markers as troubleshooting/tools/collect.py)
# --------------------------------------------------------------------------

def custom_node_dirs():
    if not os.path.isdir(CUSTOM):
        return []
    return sorted(
        e.name for e in os.scandir(CUSTOM)
        if e.is_dir() and not e.name.startswith(".") and e.name != "__pycache__"
        and not e.name.lower().endswith(".disabled")
    )


def classify(path):
    if os.path.exists(os.path.join(path, ".git")):
        return "git"
    if os.path.isfile(os.path.join(path, ".tracking")):
        return "manager-registry"
    return "manual"


def manager_state():
    """Newest ComfyUI-Manager batch record: name -> install info."""
    nodes = {}
    if not os.path.isdir(MANAGER_HISTORY):
        return nodes
    files = sorted(
        (os.path.join(MANAGER_HISTORY, n) for n in os.listdir(MANAGER_HISTORY)
         if n.startswith("batch_") and n.endswith(".json")),
        key=os.path.getmtime,
    )
    for path in reversed(files):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:  # noqa: BLE001
            continue
        after = ((data.get("state_after") or {}).get("installed_nodes") or {})
        if after:
            nodes = after
            break
    return nodes


# --------------------------------------------------------------------------
# git checks
# --------------------------------------------------------------------------

def parse_ls_remote(stdout):
    remote_head = ""
    default_branch = ""
    heads = {}
    for line in stdout.splitlines():
        if not line.strip():
            continue
        left, _, right = line.partition("\t")
        left = left.strip()
        right = right.strip()
        if left.startswith("ref: "):
            if right == "HEAD":
                default_branch = left[5:].strip()
            continue
        if right == "HEAD":
            remote_head = left
        elif right.startswith("refs/heads/"):
            heads[right[len("refs/heads/"):]] = left
    return remote_head, default_branch, heads


SEMVER_TAG_RE = re.compile(r"^[vV]?(\d+)\.(\d+)(?:\.(\d+))?$")


def semver_key(tag):
    """Version number of a tag like v1.2.3 or 1.2.3, else None.

    Tags with a suffix (for example v1.2.3-beta) are ignored.
    """
    m = SEMVER_TAG_RE.match(str(tag or "").strip())
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def best_semver_tag(tags):
    """Highest stable version tag from tag names, or ''."""
    best_name, best_key = "", None
    for tag in tags:
        key = semver_key(tag)
        if key is not None and (best_key is None or key > best_key):
            best_name, best_key = tag, key
    return best_name


def parse_ls_remote_tags(stdout):
    """Tag names from `git ls-remote` output (peeled ^{} lines are skipped)."""
    tags = []
    for line in str(stdout or "").splitlines():
        _, _, right = line.partition("\t")
        right = right.strip()
        if right.startswith("refs/tags/") and not right.endswith("^{}"):
            tags.append(right[len("refs/tags/"):])
    return tags


def compare_tags(local_tag, remote_tag):
    """'same', 'behind', 'ahead', or '' when a tag is missing."""
    lk = semver_key(local_tag)
    rk = semver_key(remote_tag)
    if lk is None or rk is None:
        return ""
    if lk == rk:
        return "same"
    return "behind" if lk < rk else "ahead"


def parse_status_header(header):
    info = {"branch": "", "detached": False, "upstream": "", "ahead": 0, "behind": 0}
    if not header:
        return info
    if header.startswith("HEAD (no branch)") or header.startswith("HEAD (detached"):
        info["detached"] = True
        return info
    if header.startswith("No commits yet on "):
        info["branch"] = header[len("No commits yet on "):].split("...")[0].strip()
        return info
    extra = ""
    m = re.match(r"^(.*?)(?: \[([^\]]+)\])?$", header)
    if m:
        core, extra = m.group(1), m.group(2) or ""
    else:
        core = header
    if "..." in core:
        branch, upstream = core.split("...", 1)
    else:
        branch, upstream = core, ""
    info["branch"] = branch.strip()
    info["upstream"] = upstream.strip()
    for mm in re.finditer(r"(ahead|behind) (\d+)", extra):
        info[mm.group(1)] = int(mm.group(2))
    if "gone" in extra and info["upstream"]:
        info["upstream"] += " (gone)"
    return info


EDIT_OVERLAP_MAX = 50
OVERLAP_WORKERS = 6


def _overlap_payload(paths):
    """Return the row data for edited files that an update also changes."""
    ordered = sorted(set(paths), key=str.lower)
    return {"files": ordered[:EDIT_OVERLAP_MAX], "total": len(ordered)}


def _git_name_status_paths(out):
    """File paths in `git diff --name-status` output (old and new on rename)."""
    paths = set()
    for line in str(out or "").splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) >= 2 and parts[0]:
            paths.add(parts[-1])
            if len(parts) >= 3:
                paths.add(parts[1])
    return paths


def git_edit_overlap(node_path, local_head, target):
    """Return edited local paths that the remote update also changes."""
    rc, out, _ = run_cmd([
        "git", "-C", node_path, "-c", "core.quotePath=false",
        "diff", "--name-status", "HEAD",
    ])
    edited = _git_name_status_paths(out) if rc == 0 else set()
    rc, out, _ = run_cmd(["git", "-C", node_path, "ls-files", "--others", "--exclude-standard"])
    if rc == 0:
        for p in (x.strip() for x in out.splitlines()):
            if p and not _skip_compare_path(p.replace("\\", "/")):
                edited.add(p)
    if not edited or not local_head or not target:
        return _overlap_payload([])
    rc, out, _ = run_cmd([
        "git", "-C", node_path, "-c", "core.quotePath=false",
        "diff", "--name-status", local_head, target,
    ])
    changed = _git_name_status_paths(out) if rc == 0 else set()
    return _overlap_payload(edited & changed)


GIT_ERROR_KINDS = ("remote-missing", "auth", "network", "local", "unknown")


def classify_git_error(message, rc=0, stage="remote"):
    """Classify a git check error into a small set of user-facing kinds."""
    if stage == "local":
        return "local"
    text = (message or "").lower()
    if not text.strip():
        return ""
    if rc == 124 or "timed out" in text or "timeout" in text:
        return "network"
    missing = (
        "repository not found", "repository does not exist", "could not be found",
        "not a git repository", "does not appear to be a git repository",
        "repository was not found", "project not found", "remote: not found",
        "returned error: 404",
    )
    if any(p in text for p in missing) or ("repository" in text and "not found" in text):
        return "remote-missing"
    auth = (
        "authentication failed", "permission denied", "could not read username",
        "could not read password", "terminal prompts disabled", "invalid username",
        "invalid password", "access denied", "not authorized", "unauthorized",
        "publickey", "host key verification failed", "returned error: 401",
        "returned error: 403",
    )
    if any(p in text for p in auth):
        return "auth"
    network = (
        "could not resolve host", "name or service not known", "temporary failure in name resolution",
        "failed to connect", "could not connect", "connection refused", "connection reset",
        "network is unreachable", "no route to host", "ssl", "tls", "gnutls",
        "schannel", "proxy", "remote end hung up unexpectedly", "early eof",
        "rate limit", "unable to access", "returned error: 429", "returned error: 500",
        "returned error: 502", "returned error: 503", "returned error: 504",
    )
    if any(p in text for p in network):
        return "network"
    return "unknown"


def git_error_item(name, message):
    return {
        "name": name, "path": os.path.join(CUSTOM, name), "checked_at": now_iso(),
        "status": "error", "error": message[:260], "error_kind": classify_git_error(message),
        "note": "", "dirty": False,
        "edit_overlap": _overlap_payload([]), "registry_status": None,
        "branch": "", "detached": False, "remote": "", "local_head": "",
        "local_commit": "", "remote_head": "", "remote_commit": "",
        "remote_commit_date": "", "default_branch": "", "commit_date": "", "tracking_ahead": 0,
        "tracking_behind": 0, "ahead_count": None,
        "local_tag": "", "local_tag_distance": 0, "remote_tag": "", "tag_status": "",
        "size_bytes": folder_size_bytes(os.path.join(CUSTOM, name)),
    }


def check_git_node(name):
    path = os.path.join(CUSTOM, name)
    item = git_error_item(name, "")
    item["checked_at"] = now_iso()

    rc, out, err = run_cmd(
        ["git", "-C", path, "status", "--porcelain=v1", "--untracked-files=no", "-b"]
    )
    if rc != 0:
        item["error"] = clean_err(err) or "git status failed."
        item["error_kind"] = "local"
        return item

    lines = out.splitlines()
    header = lines[0][3:] if lines and lines[0].startswith("## ") else ""
    drc, dnames, _ = run_cmd(["git", "-C", path, "diff", "--name-only", "HEAD"])
    item["dirty"] = drc == 0 and any(x.strip() for x in dnames.splitlines())
    st = parse_status_header(header)
    item["branch"] = st["branch"]
    item["detached"] = st["detached"]
    item["tracking_ahead"] = st["ahead"]
    item["tracking_behind"] = st["behind"]

    rc, out, err = run_cmd(["git", "-C", path, "show", "-s", "--format=%H%n%cI", "HEAD"])
    if rc != 0:
        item["error"] = clean_err(err) or "Cannot read the local commit."
        item["error_kind"] = "local"
        return item
    parts = out.splitlines()
    item["local_head"] = parts[0].strip() if parts else ""
    item["local_commit"] = item["local_head"][:7]
    item["commit_date"] = parts[1].strip() if len(parts) > 1 else ""

    # Local version tag: highest version tag reachable from HEAD, and the commits after it.
    rc, out, _ = run_cmd(["git", "-C", path, "tag", "--merged", "HEAD"])
    local_tag = best_semver_tag(out.splitlines() if rc == 0 else [])
    item["local_tag"] = local_tag
    if local_tag:
        rc, out, _ = run_cmd(["git", "-C", path, "rev-list", "--count", f"{local_tag}..HEAD"])
        if rc == 0 and out.strip().isdigit():
            item["local_tag_distance"] = int(out.strip())

    rc, out, _ = run_cmd(["git", "-C", path, "config", "--get", "remote.origin.url"])
    remote = out.strip() if rc == 0 else ""
    if not remote:
        rc, out, _ = run_cmd(["git", "-C", path, "remote", "get-url", "origin"])
        remote = out.strip() if rc == 0 else ""
    item["remote"] = sanitize_url(remote)
    if not remote:
        item["status"] = "no-remote"
        return item

    branch = item["branch"]
    args = ["git", "-C", path, "ls-remote", "--symref", remote, "HEAD", "refs/tags/*"]
    if branch:
        args.append(f"refs/heads/{branch}")
    rc, out, err = run_cmd(args, timeout=NETWORK_TIMEOUT, network=True)
    if rc != 0:
        err_text = clean_err(err) or f"git ls-remote failed with code {rc}."
        item["status"] = "error"
        item["error"] = err_text
        item["error_kind"] = classify_git_error(f"{err_text}\n{err}", rc)
        return item

    remote_head, default_branch, heads = parse_ls_remote(out)
    item["default_branch"] = default_branch
    target = heads.get(branch) if branch else remote_head
    if branch and branch not in heads:
        short_default = default_branch.split("/")[-1] if default_branch else "unknown"
        item["note"] = (
            f"Branch '{branch}' is not on the remote (remote default: {short_default}). "
            "Compared with the remote HEAD."
        )
        target = remote_head
    if not target:
        item["status"] = "error"
        item["error"] = "The remote returned no branch head."
        item["error_kind"] = "unknown"
        return item

    item["remote_head"] = target
    item["remote_commit"] = target[:7]
    # Newest version tag on the remote, compared with the local version tag.
    item["remote_tag"] = best_semver_tag(parse_ls_remote_tags(out))
    item["tag_status"] = compare_tags(item["local_tag"], item["remote_tag"])
    # Remote commit date (fetch the branch only when the commit is not local).
    if target == item["local_head"]:
        item["remote_commit_date"] = item["commit_date"]
    else:
        rc, out, _ = run_cmd(["git", "-C", path, "show", "-s", "--format=%cI", target])
        if rc == 0 and out.strip():
            item["remote_commit_date"] = out.strip()
        else:
            ref = branch if (branch and branch in heads) else (default_branch.split("/")[-1] if default_branch else None)
            if ref:
                run_cmd(["git", "-C", path, "fetch", "--depth=1", "--no-tags", remote, ref],
                        timeout=NETWORK_TIMEOUT, network=True)
                rc, out, _ = run_cmd(["git", "-C", path, "show", "-s", "--format=%cI", target])
                if rc == 0 and out.strip():
                    item["remote_commit_date"] = out.strip()
    if target == item["local_head"]:
        item["status"] = "up-to-date"
        return item

    if item["detached"] and not item["note"]:
        short_default = default_branch.split("/")[-1] if default_branch else ""
        item["note"] = "Detached HEAD. Compared with the remote default branch" + (
            f" ({short_default})." if short_default else "."
        )

    rc, _, _ = run_cmd(
        ["git", "-C", path, "merge-base", "--is-ancestor", target, item["local_head"]]
    )
    if rc == 0:
        item["status"] = "local-ahead"
        rc2, out2, _ = run_cmd(["git", "-C", path, "rev-list", "--count", f"{target}..HEAD"])
        if rc2 == 0 and out2.strip().isdigit():
            item["ahead_count"] = int(out2.strip())
    else:
        item["status"] = "update-available"
        item["edit_overlap"] = git_edit_overlap(path, item["local_head"], target)
    return item


# --------------------------------------------------------------------------
# review context for the AI assistant (read-only: fetch only, no apply)
# --------------------------------------------------------------------------

REVIEW_DIFF_LIMIT = 8000
REVIEW_STAT_LIMIT = 3000
REVIEW_LOCAL_DIFF_LIMIT = 4000
REVIEW_LIST_LIMIT = 25


def split_diff_files(diff_text):
    """Split a unified diff into (file name, text) pairs, one per file."""
    parts = []
    current = []
    cur_name = ""
    for line in str(diff_text or "").splitlines(keepends=True):
        if line.startswith("diff --git "):
            if current:
                parts.append((cur_name, "".join(current)))
            current = [line]
            m = re.match(r"diff --git a/(.*?) b/(.*)", line.rstrip("\n"))
            cur_name = (m.group(2) if m else "").strip()
        else:
            current.append(line)
    if current:
        parts.append((cur_name, "".join(current)))
    return [(n, t) for n, t in parts if t]


def fit_diff_to_limit(diff_text, limit=REVIEW_DIFF_LIMIT):
    """Keep whole per-file diffs until the limit. Return (text, included, omitted)."""
    files = split_diff_files(diff_text)
    if not files:
        return "", [], []
    included = []
    omitted = []
    out = []
    used = 0
    for name, text in files:
        if len(text) <= limit - used:
            out.append(text)
            used += len(text)
            included.append(name)
        elif not out:
            keep = max(0, limit - 90)
            note = f"\n... (file diff truncated, {len(text) - keep} chars omitted)\n"
            out.append(text[:keep] + note)
            used = limit
            included.append(name)
        else:
            omitted.append(name)
    return "".join(out).strip(), included, omitted


def review_context(name):
    """Collect git diff and local changes for a node. Does not modify files."""
    global CUSTOM
    if not CUSTOM:
        set_data_dir(load_config()["data_dir"])
    custom = CUSTOM
    node_path = os.path.normpath(os.path.abspath(os.path.join(custom, name)))
    if os.path.normcase(os.path.commonpath([custom, node_path])) != os.path.normcase(custom):
        return {"error": "Node path is not under custom_nodes."}
    if not os.path.isdir(os.path.join(node_path, ".git")):
        return {"error": "Not a git node folder."}
    rc, branch, _ = run_cmd(["git", "-C", node_path, "rev-parse", "--abbrev-ref", "HEAD"])
    branch = branch.strip() if rc == 0 else ""
    rc, local_head, _ = run_cmd(["git", "-C", node_path, "rev-parse", "HEAD"])
    local_head = local_head.strip() if rc == 0 else ""
    rc, remote_url, _ = run_cmd(["git", "-C", node_path, "config", "--get", "remote.origin.url"])
    remote_url = remote_url.strip() if rc == 0 else ""
    if not remote_url:
        rc, remote_url, _ = run_cmd(["git", "-C", node_path, "remote", "get-url", "origin"])
        remote_url = remote_url.strip() if rc == 0 else ""
    if not remote_url:
        return {"error": "No remote origin URL found."}
    # Resolve a remote ref that really exists (local branch may be gone on remote).
    ls_args = ["git", "-C", node_path, "ls-remote", "--symref", remote_url, "HEAD"]
    if branch:
        ls_args.append(f"refs/heads/{branch}")
    rc, ls_out, ls_err = run_cmd(ls_args, timeout=NETWORK_TIMEOUT, network=True)
    if rc != 0:
        return {"error": "Could not reach the remote. " + (ls_err or "").strip()}
    remote_head, default_branch, heads = parse_ls_remote(ls_out)
    if branch and branch in heads:
        ref = branch
    elif default_branch:
        ref = default_branch.split("/")[-1]
    elif heads:
        ref = next(iter(heads))
    else:
        ref = "HEAD"
    # Fetch the remote branch (shallow) to get the new commits.
    fetch_err = ""
    fetch_ok = False
    if ref:
        rc_fetch, _, fetch_err = run_cmd(["git", "-C", node_path, "fetch", "--depth=50", "--no-tags", "origin", ref],
                timeout=NETWORK_TIMEOUT, network=True)
        fetch_err = (fetch_err or "").strip()
        if rc_fetch == 0:
            fetch_ok = True
        elif ref != "HEAD":
            rc_fetch2, _, fetch_err2 = run_cmd(["git", "-C", node_path, "fetch", "--depth=50", "--no-tags", "origin", "HEAD"],
                    timeout=NETWORK_TIMEOUT, network=True)
            fetch_err2 = (fetch_err2 or "").strip()
            if rc_fetch2 == 0:
                ref = "HEAD"
                fetch_ok = True
                fetch_err = ""
            else:
                fetch_err = fetch_err or fetch_err2
    if not fetch_ok:
        msg = "Could not fetch the remote branch."
        if fetch_err:
            msg += " " + fetch_err
        return {"error": msg}
    rc, files_out, _ = run_cmd(["git", "-C", node_path, "diff", "--name-only", "HEAD..FETCH_HEAD"])
    all_changed_files = [x.strip() for x in files_out.splitlines() if x.strip()] if rc == 0 else []
    changed_files = all_changed_files
    changed_files_total = len(changed_files)
    changed_files_omitted = 0
    if len(changed_files) > 25:
        changed_files_omitted = len(changed_files) - 25
        changed_files = changed_files[:25]
    rc, log_out, _ = run_cmd(["git", "-C", node_path, "log", "--format=%h %s", "-n", "20", "HEAD..FETCH_HEAD"])
    commits = [x.strip() for x in log_out.splitlines() if x.strip()] if rc == 0 else []
    rc, count_out, _ = run_cmd(["git", "-C", node_path, "rev-list", "--count", "HEAD..FETCH_HEAD"])
    commit_count = int(count_out.strip()) if rc == 0 and count_out.strip().isdigit() else len(commits)
    commits_omitted = max(0, commit_count - len(commits))
    rc, stat_out, _ = run_cmd(["git", "-C", node_path, "diff", "--stat", "HEAD..FETCH_HEAD"])
    stat = stat_out.strip() if rc == 0 else ""
    stat_truncated = len(stat) > REVIEW_STAT_LIMIT
    if stat_truncated:
        stat = stat[:REVIEW_STAT_LIMIT] + "\n... (truncated)"
    rc, diff_out, _ = run_cmd(["git", "-C", node_path, "diff", "HEAD..FETCH_HEAD"])
    diff_full = diff_out if rc == 0 else ""
    diff_text, diff_files_included, diff_files_omitted = fit_diff_to_limit(diff_full)
    diff_truncated = bool(diff_files_omitted) or ("file diff truncated" in diff_text)
    rc, diff_out, _ = run_cmd(["git", "-C", node_path, "diff", "--name-only", "HEAD"])
    if rc == 0:
        dirty_files = [x.strip() for x in diff_out.splitlines() if x.strip()]
    else:
        rc2, status_out, _ = run_cmd(["git", "-C", node_path, "status", "--porcelain", "--untracked-files=no"])
        dirty_files = [x[3:].strip() for x in status_out.splitlines() if len(x) > 3 and x[3:].strip()] if rc2 == 0 else []
    rc, untracked_out, _ = run_cmd(["git", "-C", node_path, "ls-files", "--others", "--exclude-standard"])
    untracked_all = [x.strip() for x in untracked_out.splitlines() if x.strip()] if rc == 0 else []
    untracked_total = len(untracked_all)
    untracked_files = untracked_all[:REVIEW_LIST_LIMIT]
    rc, local_diff_out, _ = run_cmd(["git", "-C", node_path, "diff", "HEAD"])
    local_diff_full = local_diff_out if rc == 0 else ""
    local_diff = local_diff_full
    local_diff_truncated = len(local_diff) > REVIEW_LOCAL_DIFF_LIMIT
    if local_diff_truncated:
        local_diff = local_diff[:REVIEW_LOCAL_DIFF_LIMIT] + "\n... (truncated)"
    rc, remote_head_out, _ = run_cmd(["git", "-C", node_path, "rev-parse", "FETCH_HEAD"])
    remote_head = remote_head_out.strip() if rc == 0 else ""
    if not remote_head:
        msg = "Could not fetch the remote branch."
        if fetch_err:
            msg += " " + fetch_err
        return {"error": msg}
    rc, _, _ = run_cmd(["git", "-C", node_path, "merge-base", "--is-ancestor", local_head, remote_head])
    base_is_ancestor = (rc == 0)
    rc, ahead_out, _ = run_cmd(["git", "-C", node_path, "rev-list", "--count", f"{remote_head}..HEAD"])
    local_commits_ahead = int(ahead_out.strip()) if rc == 0 and ahead_out.strip().isdigit() else 0
    return {
        "name": name,
        "path": node_path,
        "branch": branch,
        "local_head": local_head,
        "remote_head": remote_head,
        "remote_url": remote_url,
        "changed_files": changed_files,
        "changed_files_all": all_changed_files,
        "changed_files_total": changed_files_total,
        "changed_files_omitted": changed_files_omitted,
        "commits": commits,
        "commit_count": commit_count,
        "commits_omitted": commits_omitted,
        "stat": stat,
        "stat_truncated": stat_truncated,
        "diff": diff_text,
        "diff_truncated": diff_truncated,
        "diff_files_included": diff_files_included,
        "diff_files_omitted": diff_files_omitted,
        "dirty_files": dirty_files,
        "untracked_files": untracked_files,
        "untracked_files_total": untracked_total,
        "local_diff": local_diff,
        "local_diff_truncated": local_diff_truncated,
        "base_is_ancestor": base_is_ancestor,
        "fast_forward": base_is_ancestor,
        "local_commits_ahead": local_commits_ahead,
    }


# --------------------------------------------------------------------------
# locally edited files (read-only, for the notes box)
# --------------------------------------------------------------------------

EDITED_FILE_LABEL = {
    "M": "modified", "A": "added", "D": "deleted", "R": "renamed",
    "C": "copied", "T": "type changed", "U": "unmerged", "?": "new file",
}
EDITED_FILES_LIMIT = 100
REGISTRY_API = "https://api.comfy.org"
REGISTRY_MAX_ZIP_BYTES = 40 * 1024 * 1024
REGISTRY_MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
REGISTRY_MAX_ZIP_FILES = 20000
REGISTRY_DIFF_FILE_BYTES = 400000
# Cache, tool and environment folders are generated, not edited by hand.
SKIP_DIRS = {
    ".git", ".github", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    ".ipynb_checkpoints", ".cache", "node_modules", ".tox", ".venv", "venv",
}
SKIP_FILES = {".tracking", ".DS_Store", "Thumbs.db", "desktop.ini"}


class ArchiveTooLarge(ValueError):
    """A download is bigger than the size limit."""


class RegistryPackageError(ValueError):
    """A pack archive is bad or over a limit."""


def _node_folder(name):
    """Return (folder path, error) for a node folder inside custom_nodes."""
    global CUSTOM
    name = str(name or "").strip()
    if _bad_node_name(name):
        return "", "Bad node name."
    if not CUSTOM:
        set_data_dir(load_config()["data_dir"])
    custom = os.path.abspath(CUSTOM)
    node_path = os.path.abspath(os.path.join(custom, name))
    try:
        inside = os.path.normcase(os.path.commonpath([custom, node_path])) == os.path.normcase(custom)
    except ValueError:
        inside = False
    if not inside or os.path.normcase(node_path) == os.path.normcase(custom):
        return "", "Node path is not under custom_nodes."
    if not os.path.isdir(node_path):
        return "", "Folder not found."
    return node_path, ""


def edited_files(name):
    """Return exact git facts about files the user edited locally. Read-only.

    A file counts as edited when it differs from the last commit (staged or
    not) or when it is a new untracked file.
    """
    node_path, err = _node_folder(name)
    if err:
        return {"error": err}
    if not os.path.isdir(os.path.join(node_path, ".git")):
        return {"error": "This folder has no .git folder. Edited files can be listed only for git nodes."}
    rc, branch, _ = run_cmd(["git", "-C", node_path, "rev-parse", "--abbrev-ref", "HEAD"])
    branch = branch.strip() if rc == 0 else ""
    rc, head, _ = run_cmd(["git", "-C", node_path, "rev-parse", "HEAD"])
    head = head.strip() if rc == 0 else ""
    if not head:
        return {"error": "Cannot read the last git commit in this folder."}
    rc, out, err = run_cmd([
        "git", "-C", node_path, "-c", "core.quotePath=false",
        "diff", "--name-status", "HEAD",
    ])
    if rc != 0:
        return {"error": "git diff failed. " + clean_err(err)}
    files = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 2 or not parts[0]:
            continue
        code = parts[0][0].upper()
        if code in ("R", "C") and len(parts) >= 3:
            files.append({"path": parts[2], "status": code, "old_path": parts[1]})
        else:
            files.append({"path": parts[1], "status": code})
    rc, out, _ = run_cmd(["git", "-C", node_path, "ls-files", "--others", "--exclude-standard"])
    if rc == 0:
        for path in (x.strip() for x in out.splitlines()):
            if path and not _skip_compare_path(path.replace("\\", "/")):
                files.append({"path": path, "status": "?"})
    files.sort(key=lambda f: (f["status"] == "?", f["path"].lower()))
    total = len(files)
    files = files[:EDITED_FILES_LIMIT]
    for f in files:
        f["label"] = EDITED_FILE_LABEL.get(f["status"], "modified")
    rc, diff_out, _ = run_cmd(["git", "-C", node_path, "diff", "HEAD"])
    local_diff = diff_out if rc == 0 else ""
    diff_truncated = len(local_diff) > REVIEW_LOCAL_DIFF_LIMIT
    if diff_truncated:
        local_diff = local_diff[:REVIEW_LOCAL_DIFF_LIMIT] + "\n... (truncated)"
    return {
        "name": name, "branch": branch, "local_head": head,
        "files": files, "total": total, "truncated": total > EDITED_FILES_LIMIT,
        "diff": local_diff, "diff_truncated": diff_truncated,
        "header": "Edited files (based on git, not committed):",
    }


def _registry_get(url, max_bytes, timeout=NETWORK_TIMEOUT):
    req = Request(url, headers={"User-Agent": "comfyui-node-update-dashboard"})
    with urlopen(req, timeout=timeout) as res:
        data = res.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ArchiveTooLarge("Response is too large.")
    return data


REGISTRY_STATUS_WORKERS = 6
REGISTRY_STATUS_TTL = 24 * 3600
REGISTRY_STATUS_FAIL_TTL = 3600


def _registry_status_cache_file():
    return os.path.join(os.path.dirname(LATEST), "registry_status_cache.json")


def _status_version_key(version):
    return re.sub(r"^[vV](?=\d)", "", str(version or "").strip())


def _status_cache_key(pack_id, version):
    return f"{str(pack_id or '').strip().lower()}@{_status_version_key(version).lower()}"


def load_registry_status_cache():
    try:
        with open(_registry_status_cache_file(), encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:  # noqa: BLE001
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items() if isinstance(v, dict)}


def save_registry_status_cache(cache):
    path = _registry_status_cache_file()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1, ensure_ascii=False)
        os.replace(tmp, path)
    except OSError:
        pass


def fetch_registry_version_status(pack_id, version):
    """Return {status, deprecated} for one pack version, or None."""
    ver = _status_version_key(version)
    if not pack_id or not ver:
        return None
    url = (f"{REGISTRY_API}/nodes/{quote(str(pack_id), safe='')}"
           f"/versions/{quote(ver, safe='')}")
    try:
        meta = json.loads(_registry_get(url, 1024 * 1024).decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(meta, dict):
        return None
    status = str(meta.get("status") or "")
    deprecated = bool(meta.get("deprecated"))
    if not status and not deprecated:
        return None
    return {"status": status, "deprecated": deprecated}


def fetch_registry_package(pack_id, version):
    """Return (zip_bytes, error) for one exact Comfy Registry pack version."""
    meta_url = (f"{REGISTRY_API}/nodes/{quote(str(pack_id), safe='')}"
                f"/versions/{quote(str(version), safe='')}")
    try:
        meta = json.loads(_registry_get(meta_url, 1024 * 1024).decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "code", None) == 404:
            return None, f"Version {version} of pack {pack_id} is not in the Comfy Registry."
        return None, f"Could not read the Comfy Registry: {exc}"
    url = str((meta or {}).get("downloadUrl") or "")
    if not url:
        return None, f"The Comfy Registry has no download for pack {pack_id} version {version}."
    if urlsplit(url).scheme not in ("http", "https"):
        return None, f"The Comfy Registry has no valid download for pack {pack_id} version {version}."
    try:
        return _registry_get(url, REGISTRY_MAX_ZIP_BYTES, timeout=60), ""
    except ArchiveTooLarge:
        return None, "The pack archive is too large to compare (over 40 MB)."
    except Exception as exc:  # noqa: BLE001
        return None, f"Could not download the pack files: {exc}"


def _skip_compare_path(rel):
    """True for paths that are never hand edits: caches, tools and dotfiles."""
    parts = rel.split("/")
    if not rel or any(p in SKIP_DIRS for p in parts):
        return True
    name = parts[-1]
    return name in SKIP_FILES or name.endswith((".pyc", ".pyo"))


def _comfyignore_rules(raw):
    """Return (pattern, dir_only) pairs from .comfyignore bytes, or [].

    A file with a "!" line returns []: negations are not parsed, so no real
    file is hidden by mistake.
    """
    if not raw:
        return []
    out = []
    for line in raw.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("!"):
            return []
        dir_only = line.endswith("/")
        pat = line.rstrip("/").lstrip("/")
        if pat:
            out.append((pat, dir_only))
    return out


def _comfyignore_ignored(rel, patterns):
    """True when rel matches a .comfyignore pattern (gitignore subset)."""
    parts = rel.split("/")
    for pat, dir_only in patterns:
        if "/" in pat:
            if not dir_only and fnmatch.fnmatchcase(rel, pat):
                return True
            if any(fnmatch.fnmatchcase("/".join(parts[:i]), pat) for i in range(1, len(parts))):
                return True
        else:
            names = parts[:-1] if dir_only else parts
            if any(fnmatch.fnmatchcase(n, pat) for n in names):
                return True
    return False


def _zip_members(blob):
    """Return (sha256 map, small text bytes map) for a pack zip.

    Raise RegistryPackageError when the archive is bad or over a limit.
    Files are read in memory only; nothing is unpacked to disk.
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as exc:
        raise RegistryPackageError("The file is not a zip archive.") from exc
    with zf:
        entries = [i for i in zf.infolist() if not i.is_dir()]
        if len(entries) > REGISTRY_MAX_ZIP_FILES:
            raise RegistryPackageError("The archive has too many files (over 20,000).")
        if sum(i.file_size for i in entries) > REGISTRY_MAX_UNZIPPED_BYTES:
            raise RegistryPackageError("Unpacked size is over 200 MB.")
        names = []
        for info in entries:
            rel = info.filename.replace("\\", "/")
            while rel.startswith("./"):
                rel = rel[2:]
            names.append(rel)
        # Strip one shared top folder, for example "repo-1.0.0/".
        roots = {n.split("/", 1)[0] for n in names if "/" in n}
        if names and all("/" in n for n in names) and len(roots) == 1:
            prefix = roots.pop() + "/"
            names = [n[len(prefix):] for n in names]
        hashes, texts, total = {}, {}, 0
        for info, rel in zip(entries, names):
            parts = rel.split("/")
            if (not rel or rel.startswith("/") or ".." in parts or ":" in parts[0]
                    or rel in hashes or _skip_compare_path(rel)):
                continue
            keep = info.file_size <= REGISTRY_DIFF_FILE_BYTES
            buf = bytearray()
            digest = hashlib.sha256()
            with zf.open(info) as src:
                for chunk in iter(lambda: src.read(65536), b""):
                    total += len(chunk)
                    if total > REGISTRY_MAX_UNZIPPED_BYTES:
                        raise RegistryPackageError("Unpacked size is over 200 MB.")
                    digest.update(chunk)
                    if keep:
                        buf.extend(chunk)
            hashes[rel] = digest.hexdigest()
            if keep:
                texts[rel] = bytes(buf)
        return hashes, texts


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _local_file_hashes(node_path):
    """Return rel path -> sha256 for the non-skipped files in a node folder."""
    local = {}
    for dirpath, dirnames, filenames in os.walk(node_path):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fname in filenames:
            full = os.path.join(dirpath, fname)
            rel = os.path.relpath(full, node_path).replace("\\", "/")
            if _skip_compare_path(rel):
                continue
            try:
                local[rel] = _sha256_file(full)
            except OSError:
                continue
    return local


def registry_edited_files(name, pack_id, version):
    """Compare a non-git folder with the exact Comfy Registry pack version."""
    node_path, err = _node_folder(name)
    if err:
        return {"error": err}
    blob, err = fetch_registry_package(pack_id, version)
    if err:
        return {"error": err}
    try:
        pkg_hash, pkg_texts = _zip_members(blob)
    except RegistryPackageError as exc:
        return {"error": f"Cannot read the pack archive: {exc}"}
    local = _local_file_hashes(node_path)
    modified = sorted(p for p in set(pkg_hash) & set(local) if pkg_hash[p] != local[p])
    deleted = sorted(set(pkg_hash) - set(local))
    # The pack's own .comfyignore lists dev and tool files that are not part
    # of an install, so they are not reported as new files.
    ignore = _comfyignore_rules(pkg_texts.get(".comfyignore"))
    added, ignored_new = [], 0
    for p in sorted(set(local) - set(pkg_hash)):
        if ignore and _comfyignore_ignored(p, ignore):
            ignored_new += 1
        else:
            added.append(p)
    files = [{"path": p, "status": "M", "label": "modified"} for p in modified]
    files += [{"path": p, "status": "D", "label": "deleted"} for p in deleted]
    files += [{"path": p, "status": "?", "label": "new file"} for p in added]
    total = len(files)
    files = files[:EDITED_FILES_LIMIT]
    # Text diff of modified files, for the optional AI descriptions.
    limit = REVIEW_LOCAL_DIFF_LIMIT
    diff_parts = []
    used = 0
    diff_truncated = False
    for p in modified:
        if used >= limit:
            diff_truncated = True
            break
        old = pkg_texts.get(p)
        if old is None or b"\x00" in old[:4096]:
            continue
        try:
            with open(os.path.join(node_path, p), "rb") as f:
                new = f.read(REGISTRY_DIFF_FILE_BYTES)
        except OSError:
            continue
        if b"\x00" in new[:4096]:
            continue
        part = "\n".join(difflib.unified_diff(
            old.decode("utf-8", "replace").splitlines(),
            new.decode("utf-8", "replace").splitlines(),
            fromfile="package/" + p, tofile="local/" + p, lineterm="", n=2,
        ))
        if not part:
            continue
        room = limit - used
        if len(part) > room:
            part = part[:max(0, room - 20)].rstrip() + "\n... (truncated)"
            diff_truncated = True
        diff_parts.append(part)
        used += len(part) + 1
        if diff_truncated:
            break
    return {
        "name": name, "pack_id": pack_id, "version": version,
        "files": files, "total": total, "truncated": total > EDITED_FILES_LIMIT,
        "ignored_new_files": ignored_new,
        "diff": "\n".join(diff_parts), "diff_truncated": diff_truncated,
        "header": f"Edited files (based on Comfy Registry pack {pack_id} version {version}):",
        "empty_text": ("No edited files found. All files match the Comfy Registry pack "
                       f"{pack_id} version {version}."),
    }


def _changed_after_install(node_path):
    """True when a file or folder is newer than the .tracking install time."""
    try:
        limit = os.path.getmtime(os.path.join(node_path, ".tracking")) + 2
        if os.path.getmtime(node_path) > limit:
            return True
    except OSError:
        return True
    for dirpath, dirnames, filenames in os.walk(node_path):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames + dirnames:
            if dirpath == node_path and name == ".tracking":
                continue
            try:
                if os.path.getmtime(os.path.join(dirpath, name)) > limit:
                    return True
            except OSError:
                continue
    return False


def registry_edit_overlap(name, pack_id, installed_version, latest_version):
    """Return edited file paths that the next pack version also changes."""
    node_path, err = _node_folder(name)
    if err or not pack_id or not installed_version or not latest_version:
        return []
    if installed_version == latest_version or not _changed_after_install(node_path):
        return []
    blob, err = fetch_registry_package(pack_id, installed_version)
    if err:
        return []
    try:
        old_hash, old_texts = _zip_members(blob)
    except RegistryPackageError:
        return []
    local = _local_file_hashes(node_path)
    edited = {p for p in set(old_hash) & set(local) if old_hash[p] != local[p]}
    edited |= set(old_hash) - set(local)
    ignore = _comfyignore_rules(old_texts.get(".comfyignore"))
    for p in set(local) - set(old_hash):
        if not (ignore and _comfyignore_ignored(p, ignore)):
            edited.add(p)
    if not edited:
        return []
    blob, err = fetch_registry_package(pack_id, latest_version)
    if err:
        return []
    try:
        new_hash, _ = _zip_members(blob)
    except RegistryPackageError:
        return []
    changed = set(old_hash) ^ set(new_hash)
    changed |= {p for p in set(old_hash) & set(new_hash) if old_hash[p] != new_hash[p]}
    return sorted(edited & changed, key=str.lower)


# --------------------------------------------------------------------------
# registry cache (ComfyUI-Manager keeps this under user/__manager/cache)
# --------------------------------------------------------------------------

def registry_cache_file(data_dir):
    """Newest *_nodes.json file in <data_dir>/user/__manager/cache, or ""."""
    folder = os.path.join(data_dir, "user", "__manager", "cache")
    if not os.path.isdir(folder):
        return ""
    try:
        files = [
            os.path.join(folder, n) for n in os.listdir(folder)
            if n.endswith("_nodes.json")
        ]
        return max(files, key=os.path.getmtime) if files else ""
    except OSError:
        return ""


def build_registry():
    reg = {
        "cache_file": "", "cache_mtime": "", "pack_count": 0,
        "by_id": {}, "by_name": {}, "by_repo": {},
    }
    path = registry_cache_file(DATA)
    if not path:
        return reg
    reg["cache_file"] = path
    reg["cache_mtime"] = dt.datetime.fromtimestamp(os.path.getmtime(path)).astimezone().isoformat(timespec="seconds")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:  # noqa: BLE001
        return reg
    nodes = data.get("nodes") if isinstance(data, dict) else data
    if not isinstance(nodes, list):
        return reg

    def add(bucket, key, pack):
        if key:
            bucket.setdefault(key, []).append(pack)

    for pack in nodes:
        if not isinstance(pack, dict):
            continue
        if str(pack.get("status", "")).lower() == "nodestatusbanned":
            continue
        pid = str(pack.get("id") or "").strip()
        pname = str(pack.get("name") or "").strip()
        if not pid and not pname:
            continue
        add(reg["by_id"], pid.lower(), pack)
        add(reg["by_name"], pname.lower(), pack)
        add(reg["by_repo"], norm_repo(pack.get("repository") or ""), pack)
    reg["pack_count"] = len(nodes)
    return reg


def pack_summary(pack):
    lv = pack.get("latest_version") or {}
    return {
        "id": str(pack.get("id") or ""),
        "name": str(pack.get("name") or ""),
        "version": str(lv.get("version") or ""),
        "repository": sanitize_url(str(pack.get("repository") or "")),
        "github_stars": pack.get("github_stars") or 0,
        "downloads": pack.get("downloads") or 0,
        "created_at": str(lv.get("createdAt") or ""),
        "status": str(pack.get("status") or ""),
        "latest_status": str(lv.get("status") or ""),
        "latest_deprecated": bool(lv.get("deprecated")),
    }


def apply_registry_status(git_items, manual_items, progress=None):
    """Add registry_status to git and manual items. Read-only; caches API results."""
    def report(done, total):
        if progress is None:
            return
        try:
            progress("status", done, total)
        except Exception:  # noqa: BLE001
            pass

    targets = []
    for it in git_items or []:
        it["registry_status"] = None
        pack = (it.get("registry") or {}).get("pack") or {}
        if pack.get("id"):
            targets.append((it, pack, str(it.get("local_tag") or "")))
    for it in manual_items or []:
        it["registry_status"] = None
        pack = it.get("pack") if it.get("matched") else None
        if isinstance(pack, dict) and pack.get("id"):
            targets.append((it, pack, str((it.get("local") or {}).get("version") or "")))

    cache = load_registry_status_cache()
    now = time.time()
    need = {}
    plan = []
    for it, pack, installed in targets:
        pid = str(pack.get("id") or "")
        latest = str(pack.get("version") or "")
        latest_status = str(pack.get("latest_status") or "")
        latest_dep = bool(pack.get("latest_deprecated"))
        key = None
        direct = None
        if installed:
            if _status_version_key(installed).lower() == _status_version_key(latest).lower():
                direct = (latest_status, latest_dep)
            else:
                key = _status_cache_key(pid, installed)
                rec = cache.get(key)
                ttl = REGISTRY_STATUS_FAIL_TTL if (rec or {}).get("failed") else REGISTRY_STATUS_TTL
                if rec and now - float(rec.get("at") or 0) <= ttl:
                    direct = (str(rec.get("status") or ""), bool(rec.get("deprecated")))
                elif key not in need:
                    need[key] = (pid, installed)
        plan.append((it, pack, installed, latest, latest_status, latest_dep, key, direct))

    report(0, len(need))
    if need:
        fetched = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=REGISTRY_STATUS_WORKERS) as ex:
            futures = {ex.submit(fetch_registry_version_status, *pair): key for key, pair in need.items()}
            for fut in concurrent.futures.as_completed(futures):
                key = futures[fut]
                try:
                    res = fut.result()
                except Exception:  # noqa: BLE001
                    res = None
                if res:
                    cache[key] = {"status": res["status"], "deprecated": bool(res["deprecated"]), "at": now}
                else:
                    cache[key] = {"status": "", "deprecated": False, "failed": True, "at": now}
                fetched += 1
                report(fetched, len(need))
        cutoff = now - REGISTRY_STATUS_TTL * 30
        cache = {k: v for k, v in cache.items() if float(v.get("at") or 0) >= cutoff}
        save_registry_status_cache(cache)

    for it, pack, installed, latest, latest_status, latest_dep, key, direct in plan:
        inst_status, inst_dep = "", False
        if installed and direct is not None:
            inst_status, inst_dep = direct[0], direct[1]
        elif installed and key:
            rec = cache.get(key)
            if rec:
                inst_status = str(rec.get("status") or "")
                inst_dep = bool(rec.get("deprecated"))
        it["registry_status"] = {
            "pack_status": str((pack or {}).get("status") or ""),
            "latest_version": latest,
            "latest_status": latest_status,
            "latest_deprecated": latest_dep,
            "installed_version": installed,
            "installed_status": inst_status,
            "installed_deprecated": inst_dep,
        }


# --------------------------------------------------------------------------
# manual node metadata and registry matching
# --------------------------------------------------------------------------

def read_pyproject(path):
    out = {
        "project_name": "", "version": "", "repository": "",
        "urls": {}, "publisher": "", "display_name": "",
    }
    fp = os.path.join(path, "pyproject.toml")
    if not os.path.isfile(fp):
        return out
    try:
        with open(fp, "rb") as f:
            data = tomllib.load(f)
    except Exception:  # noqa: BLE001
        return out
    proj = data.get("project") or {}
    if isinstance(proj, dict):
        out["project_name"] = str(proj.get("name") or "").strip()
        out["version"] = str(proj.get("version") or "").strip()
        urls = proj.get("urls") or {}
        if isinstance(urls, dict):
            out["urls"] = {str(k): str(v) for k, v in urls.items() if isinstance(v, str)}
            for key, val in out["urls"].items():
                if key.lower() in ("repository", "source", "source code", "code", "github") and val.strip():
                    out["repository"] = val.strip()
                    break
            if not out["repository"]:
                for key, val in out["urls"].items():
                    if key.lower() == "homepage" and val.strip():
                        out["repository"] = val.strip()
                        break
    tool = ((data.get("tool") or {}).get("comfy") or {})
    if isinstance(tool, dict):
        out["publisher"] = str(tool.get("PublisherId") or "").strip()
        out["display_name"] = str(tool.get("DisplayName") or "").strip()
    return out


def parse_version(value):
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", str(value or "").strip())
    if not m:
        return None
    return tuple(int(x) for x in m.group(1).split("."))


def version_state(local_version, latest_version):
    if not latest_version:
        return "unknown"
    if not local_version:
        return "local-version-unknown"
    lp = parse_version(local_version)
    rp = parse_version(latest_version)
    if not lp or not rp:
        return "same" if str(local_version).strip().lower() == str(latest_version).strip().lower() else "review"
    n = max(len(lp), len(rp))
    lp = lp + (0,) * (n - len(lp))
    rp = rp + (0,) * (n - len(rp))
    if lp < rp:
        return "older"
    if lp > rp:
        return "newer"
    return "same"


PYPROJECT_REPO_EVIDENCE = "pyproject.toml repository URL equals the ComfyUI Manager pack repository."
GIT_REMOTE_EVIDENCE = "Git remote URL equals the ComfyUI Manager pack repository."


def match_registry(name, registry, meta, extra_repos=()):
    """Find the best registry pack for a folder. Return a dict or None.

    Every match is an exact name match (folder or pyproject.toml project
    name) or an exact repository URL match. extra_repos is a list of extra
    repository URLs to check, such as the git remote of a git node.
    """
    cands = {}

    def add(pack, score, evidence):
        pid = str(pack.get("id") or "") or str(pack.get("name") or "")
        c = cands.setdefault(pid, {"pack": pack, "score": 0, "evidence": []})
        if score > c["score"]:
            c["score"] = score
        if evidence not in c["evidence"]:
            c["evidence"].append(evidence)

    def other_name(pack):
        # Skip the pack name rule when id and name are the same: it would
        # only repeat the pack id evidence line.
        return str(pack.get("name") or "").lower() != str(pack.get("id") or "").lower()

    folder_low = name.lower()
    for pack in registry["by_id"].get(folder_low, []):
        add(pack, 100, "Folder name equals the ComfyUI Manager pack id.")
    for pack in registry["by_name"].get(folder_low, []):
        if other_name(pack):
            add(pack, 96, "Folder name equals the ComfyUI Manager pack name.")

    pname = meta["project_name"]
    if pname:
        for pack in registry["by_id"].get(pname.lower(), []):
            add(pack, 98, "pyproject.toml project name equals the ComfyUI Manager pack id.")
        for pack in registry["by_name"].get(pname.lower(), []):
            if other_name(pack):
                add(pack, 92, "pyproject.toml project name equals the ComfyUI Manager pack name.")

    seen = set()
    repo_urls = []
    for url, evidence in [(u, PYPROJECT_REPO_EVIDENCE) for u in meta["urls"].values()] + [
        (u, GIT_REMOTE_EVIDENCE) for u in extra_repos
    ]:
        key = norm_repo(url)
        if key and key not in seen:
            seen.add(key)
            repo_urls.append((key, evidence))
    for key, evidence in repo_urls:
        for pack in registry["by_repo"].get(key, []):
            add(pack, 97, evidence)

    if not cands:
        return None
    best = max(
        cands.values(),
        key=lambda c: (c["score"], c["pack"].get("downloads") or 0, c["pack"].get("github_stars") or 0),
    )
    return {"pack": best["pack"], "confidence": "high", "evidence": best["evidence"]}


# git nodes: registry info is shown next to the git status but never changes it
def git_registry_info(name, remote, registry):
    if not registry["pack_count"]:
        return None
    meta = read_pyproject(os.path.join(CUSTOM, name))
    best = match_registry(name, registry, meta, [remote] if remote else [])
    if not best:
        return None
    return {
        "pack": pack_summary(best["pack"]),
        "confidence": best["confidence"],
        "evidence": best["evidence"],
    }


def check_manual_node(name, manager_nodes, registry):
    path = os.path.join(CUSTOM, name)
    meta = read_pyproject(path)
    best = match_registry(name, registry, meta)
    mgr = manager_nodes.get(name) or {}
    local = {
        "project_name": meta["project_name"],
        "version": meta["version"],
        "repository": sanitize_url(meta["repository"]),
        "publisher": meta["publisher"],
        "display_name": meta["display_name"],
    }
    item = {
        "name": name,
        "path": path,
        "source": "manager-registry" if os.path.isfile(os.path.join(path, ".tracking")) else "manual",
        "size_bytes": folder_size_bytes(path),
        "matched": best is not None,
        "confidence": best["confidence"] if best else "",
        "evidence": best["evidence"] if best else [],
        "pack": pack_summary(best["pack"]) if best else None,
        "local": local,
        "version_state": version_state(local["version"], pack_summary(best["pack"])["version"]) if best else "",
        "manager_label": {
            "install_method": mgr.get("install_method", ""),
            "version": mgr.get("version", ""),
        } if mgr else {},
        "edit_overlap": _overlap_payload([]),
        "registry_status": None,
    }
    return item


# --------------------------------------------------------------------------
# load failures from the newest ComfyUI log (read-only)
# --------------------------------------------------------------------------

LOAD_FAILURE_LINE_RE = re.compile(r"Cannot import (.+?) module for custom nodes:\s*(.*)$")
IMPORT_FAILED_RE = re.compile(r"\(IMPORT FAILED\):\s*(.+?)\s*$")
LOG_READ_LIMIT = 4 * 1024 * 1024
LOG_REASON_MAX = 300


def _log_folder_name(raw):
    """Folder name after a custom_nodes part of a log path, or ''."""
    p = str(raw or "").strip().strip('"\'')
    parts = [x for x in re.split(r"[\\/]+", p) if x]
    for i, part in enumerate(parts[:-1]):
        if part.lower() == "custom_nodes":
            return parts[i + 1]
    return ""


def parse_load_failure_text(text):
    """Return folder -> reason for load failures in ComfyUI log text."""
    found = {}
    for line in str(text or "").splitlines():
        m = IMPORT_FAILED_RE.search(line)
        if m:
            folder = _log_folder_name(m.group(1))
            if folder:
                found.setdefault(folder, "")
            continue
        m = LOAD_FAILURE_LINE_RE.search(line)
        if m:
            folder = _log_folder_name(m.group(1))
            reason = m.group(2).strip()[:LOG_REASON_MAX]
            if folder and (reason or folder not in found):
                found[folder] = reason
    return found


def comfy_log_candidates():
    """Folders that may hold a ComfyUI log file. Order is not important."""
    cfg = load_config()
    home = os.path.expanduser("~")
    out = [
        os.environ.get("COMFYUI_LOG_DIR", ""),
        str(cfg.get("log_dir") or ""),
        os.path.join(DATA, "logs"),
    ]
    roots = [home, os.path.join(home, "Documents"), os.path.join(home, "Desktop")]
    for root in roots:
        try:
            entries = [e for e in os.scandir(root) if e.is_dir() and "comfyui" in e.name.lower()]
        except OSError:
            continue
        for entry in entries:
            out.append(os.path.join(entry.path, "logs"))
            out.append(os.path.join(entry.path, "ComfyUI", "logs"))
    seen = set()
    result = []
    for p in out:
        p = os.path.expanduser(str(p or "").strip().strip('"'))
        if not p:
            continue
        norm = os.path.normcase(os.path.normpath(p))
        if norm in seen:
            continue
        seen.add(norm)
        result.append(p)
    return result


def find_comfy_log():
    """Newest comfyui.log file from the candidate folders, or ('', 0.0)."""
    best, best_mtime = "", 0.0
    for dir_path in comfy_log_candidates():
        try:
            with os.scandir(dir_path) as entries:
                for entry in entries:
                    if not entry.is_file() or not entry.name.lower().startswith("comfyui.log"):
                        continue
                    try:
                        mtime = entry.stat().st_mtime
                    except OSError:
                        continue
                    if not best or mtime > best_mtime:
                        best, best_mtime = entry.path, mtime
        except OSError:
            continue
    return best, best_mtime


def load_failures(sources):
    """Read active-node load failures from the newest ComfyUI log."""
    log_path, mtime = find_comfy_log()
    out = {
        "log_file": log_path,
        "log_dir": os.path.dirname(log_path) if log_path else "",
        "log_mtime": (
            dt.datetime.fromtimestamp(mtime).astimezone().isoformat(timespec="seconds")
            if log_path and mtime else ""
        ),
        "items": [],
    }
    if not log_path:
        return out
    try:
        with open(log_path, "rb") as f:
            text = f.read(LOG_READ_LIMIT).decode("utf-8", errors="replace")
    except OSError:
        out.update(log_file="", log_dir="", log_mtime="")
        return out
    items = []
    for name, reason in parse_load_failure_text(text).items():
        source = (sources or {}).get(name)
        if source:
            items.append({"name": name, "source": source, "reason": reason})
    items.sort(key=lambda x: x["name"].lower())
    out["items"] = items
    return out


# --------------------------------------------------------------------------
# duplicate installs: same repository URL or same pack id (read-only)
# --------------------------------------------------------------------------

def _duplicate_entries(git_items, manual_items):
    entries = []
    for it in git_items or []:
        pack = (it.get("registry") or {}).get("pack") or {}
        repos = [it.get("remote"), pack.get("repository")]
        entries.append({
            "name": it.get("name") or "",
            "source": "git",
            "pack_id": str(pack.get("id") or ""),
            "pack_name": str(pack.get("name") or ""),
            "repo_keys": sorted({norm_repo(r) for r in repos if norm_repo(r)}),
            "version": it.get("local_tag") or "",
            "commit": it.get("local_commit") or "",
        })
    for it in manual_items or []:
        pack = it.get("pack") or {}
        local = it.get("local") or {}
        repos = [pack.get("repository"), local.get("repository")]
        entries.append({
            "name": it.get("name") or "",
            "source": it.get("source") or "manual",
            "pack_id": str(pack.get("id") or ""),
            "pack_name": str(pack.get("name") or ""),
            "repo_keys": sorted({norm_repo(r) for r in repos if norm_repo(r)}),
            "version": str(local.get("version") or ""),
            "commit": "",
        })
    return entries


def find_duplicates(git_items, manual_items):
    """Find active folders that share a repository URL or a pack id."""
    entries = _duplicate_entries(git_items, manual_items)
    parent = list(range(len(entries)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    key_owner = {}

    def link(key, idx):
        if key in key_owner:
            union(idx, key_owner[key])
        else:
            key_owner[key] = idx

    for idx, entry in enumerate(entries):
        if entry["pack_id"]:
            link(("pack", entry["pack_id"]), idx)
        for rk in entry["repo_keys"]:
            link(("repo", rk), idx)

    grouped = {}
    for idx in range(len(entries)):
        grouped.setdefault(find(idx), []).append(idx)
    groups = []
    for idxs in grouped.values():
        if len(idxs) < 2:
            continue
        idxs.sort(key=lambda i: entries[i]["name"].lower())
        pack_counts = collections.Counter(entries[i]["pack_id"] for i in idxs if entries[i]["pack_id"])
        repo_counts = collections.Counter(rk for i in idxs for rk in entries[i]["repo_keys"])
        pack_names = {entries[i]["pack_id"]: entries[i]["pack_name"] for i in idxs if entries[i]["pack_id"]}
        match_on = []
        for pid in sorted((p for p, c in pack_counts.items() if c > 1), key=str.lower):
            match_on.append({
                "type": "pack", "value": pid,
                "name": pack_names.get(pid, ""),
            })
        for rk in sorted(rk for rk, c in repo_counts.items() if c > 1):
            match_on.append({"type": "repo", "value": rk})
        folders = []
        for i in idxs:
            e = entries[i]
            folders.append({
                "name": e["name"], "source": e["source"],
                "repository": e["repo_keys"][0] if e["repo_keys"] else "",
                "version": e["version"], "commit": e["commit"],
            })
        groups.append({"folders": folders, "match_on": match_on})
    groups.sort(key=lambda g: (-len(g["folders"]), g["folders"][0]["name"].lower()))
    return {"groups": groups}


# --------------------------------------------------------------------------
# full check
# --------------------------------------------------------------------------

def _disabled_folder_entries():
    """Return (folder name, kind, path) for disabled node folders."""
    out = []
    disabled = os.path.join(CUSTOM, ".disabled")
    try:
        names = sorted(os.listdir(disabled), key=str.lower)
    except OSError:
        names = []
    for name in names:
        if name.startswith(".") or name == "__pycache__":
            continue
        path = os.path.join(disabled, name)
        if os.path.isdir(path):
            out.append((name, "disabled-dir", path))
    try:
        names = sorted(os.listdir(CUSTOM), key=str.lower)
    except OSError:
        names = []
    for name in names:
        if name.startswith(".") or not name.lower().endswith(".disabled"):
            continue
        path = os.path.join(CUSTOM, name)
        if os.path.isdir(path):
            out.append((name, "suffix", path))
    return out


def _disabled_base_name(name):
    base = str(name or "").strip()
    if base.lower().endswith(".disabled"):
        base = base[:-len(".disabled")]
    base = re.sub(r"@.*$", "", base).strip()
    return base or str(name or "").strip()


def _folder_git_remote(path):
    if not os.path.exists(os.path.join(path, ".git")):
        return ""
    rc, out, _ = run_cmd(["git", "-C", path, "config", "--get", "remote.origin.url"])
    return out.strip() if rc == 0 else ""


def check_disabled_folders(git_items, manual_items, registry):
    """List disabled folders and mark active copies (read-only)."""
    active = []
    for it in git_items or []:
        pack = (it.get("registry") or {}).get("pack") or {}
        active.append({
            "name": str(it.get("name") or ""),
            "source": "git",
            "pack_id": str(pack.get("id") or "").lower(),
            "repos": {norm_repo(it.get("remote")), norm_repo(pack.get("repository"))} - {""},
        })
    for it in manual_items or []:
        pack = it.get("pack") if it.get("matched") else {}
        pack = pack if isinstance(pack, dict) else {}
        local = it.get("local") if isinstance(it.get("local"), dict) else {}
        active.append({
            "name": str(it.get("name") or ""),
            "source": str(it.get("source") or "manual"),
            "pack_id": str(pack.get("id") or "").lower(),
            "repos": {norm_repo(pack.get("repository")), norm_repo(local.get("repository"))} - {""},
        })
    by_name, by_pack, by_repo = {}, {}, {}
    for a in active:
        key = _disabled_base_name(a["name"]).lower()
        if key:
            by_name.setdefault(key, []).append(a)
        if a["pack_id"]:
            by_pack.setdefault(a["pack_id"], []).append(a)
        for rk in a["repos"]:
            by_repo.setdefault(rk, []).append(a)
    items = []
    for folder, kind, path in _disabled_folder_entries():
        base = _disabled_base_name(folder)
        meta = read_pyproject(path)
        remote = _folder_git_remote(path)
        extra = [remote] if remote else []
        best = match_registry(base, registry, meta, extra) if registry and registry.get("pack_count") else None
        pack = pack_summary(best["pack"]) if best else None
        pack_id = str((pack or {}).get("id") or "").lower()
        repos = {norm_repo(u) for u in list((meta.get("urls") or {}).values()) + extra if norm_repo(u)}
        if pack:
            repos.add(norm_repo(pack.get("repository")))
        repos.discard("")
        found = {}
        for a in by_name.get(base.lower(), []):
            found[(a["name"], a["source"])] = a
        if pack_id:
            for a in by_pack.get(pack_id, []):
                found[(a["name"], a["source"])] = a
        for rk in repos:
            for a in by_repo.get(rk, []):
                found[(a["name"], a["source"])] = a
        matches = sorted(found.values(), key=lambda a: (a["name"].lower(), a["source"]))
        version = str(meta.get("version") or "")
        if not version and os.path.exists(os.path.join(path, ".git")):
            rc, out, _ = run_cmd(["git", "-C", path, "tag", "--merged", "HEAD"])
            version = best_semver_tag(out.splitlines() if rc == 0 else [])
        items.append({
            "name": folder,
            "base_name": base,
            "kind": kind,
            "path": path,
            "version": version,
            "pack": pack,
            "active": [{"name": a["name"], "source": a["source"]} for a in matches],
            "also_active": bool(matches),
        })
    items.sort(key=lambda x: x["name"].lower())
    also = sum(1 for x in items if x["also_active"])
    return {"counts": {"total": len(items), "also_active": also, "only": len(items) - also}, "items": items}


def check_all(progress=None):
    t0 = time.time()

    def report(phase, done, total):
        if progress is None:
            return
        try:
            progress(phase, done, total)
        except Exception:  # noqa: BLE001
            pass

    report("scan", 0, 1)
    names = custom_node_dirs()
    sources = {"git": [], "manager-registry": [], "manual": []}
    for name in names:
        sources[classify(os.path.join(CUSTOM, name))].append(name)

    manager_nodes = manager_state()
    registry = build_registry()

    git_names = sources["git"]
    total = len(git_names)
    report("git", 0, total)
    git_items = []
    if total:
        with concurrent.futures.ThreadPoolExecutor(max_workers=GIT_WORKERS) as ex:
            futures = {ex.submit(check_git_node, name): name for name in git_names}
            done = 0
            for fut in concurrent.futures.as_completed(futures):
                name = futures[fut]
                try:
                    git_items.append(fut.result())
                except Exception as exc:  # noqa: BLE001
                    git_items.append(git_error_item(name, f"{type(exc).__name__}: {exc}"))
                done += 1
                report("git", done, total)
    git_items.sort(key=lambda r: r["name"].lower())

    # Read-only registry lookup for git nodes. It never changes the git status.
    report("manual", 0, 1)
    for item in git_items:
        item["registry"] = git_registry_info(item["name"], item.get("remote") or "", registry)

    git_counts = {k: 0 for k in ("update-available", "up-to-date", "local-ahead", "error", "no-remote")}
    for item in git_items:
        git_counts[item["status"]] = git_counts.get(item["status"], 0) + 1

    # Manager registry installs (cnr, .tracking file, no .git) are checked and
    # listed with manual folders so they stay visible and matched.
    manual_names = sources["manual"] + sources["manager-registry"]
    manual_items = [check_manual_node(name, manager_nodes, registry) for name in manual_names]
    manual_items.sort(key=lambda r: r["name"].lower())

    # Comfy Registry pack and version status (read-only, results cached on disk).
    apply_registry_status(git_items, manual_items, report)

    # ComfyUI Manager folders: compare local edits with the next pack version.
    overlap_items = [
        it for it in manual_items
        if it.get("source") == "manager-registry" and it.get("matched")
        and it.get("version_state") == "older" and it.get("pack")
        and (it.get("local") or {}).get("version")
        and it["pack"].get("version")
    ]
    report("overlap", 0, len(overlap_items))
    if overlap_items:
        with concurrent.futures.ThreadPoolExecutor(max_workers=OVERLAP_WORKERS) as ex:
            futures = {
                ex.submit(
                    registry_edit_overlap, it["name"], it["pack"]["id"],
                    it["local"]["version"], it["pack"]["version"],
                ): it for it in overlap_items
            }
            done = 0
            for fut in concurrent.futures.as_completed(futures):
                it = futures[fut]
                try:
                    files = fut.result()
                except Exception:  # noqa: BLE001
                    files = []
                it["edit_overlap"] = _overlap_payload(files)
                done += 1
                report("overlap", done, len(overlap_items))

    node_sources = {name: src for src, names_ in sources.items() for name in names_}
    load_info = load_failures(node_sources)
    duplicates = find_duplicates(git_items, manual_items)
    disabled = check_disabled_folders(git_items, manual_items, registry)

    manual_counts = {
        "total": len(manual_items),
        "matched": sum(1 for x in manual_items if x["matched"]),
        "high": sum(1 for x in manual_items if x["matched"] and x["confidence"] == "high"),
        "review": sum(1 for x in manual_items if x["matched"] and x["confidence"] == "review"),
        "unmatched": sum(1 for x in manual_items if not x["matched"]),
        "older": sum(1 for x in manual_items if x["version_state"] == "older"),
        "same": sum(1 for x in manual_items if x["version_state"] == "same"),
    }

    generated = now_iso()
    result = {
        "version": APP_VERSION,
        "generated_at": generated,
        "duration_seconds": round(time.time() - t0, 1),
        "paths": {
            "custom_nodes": CUSTOM,
            "manager_history": MANAGER_HISTORY,
            "registry_cache": registry["cache_file"],
        },
        "totals": {
            "active_nodes": len(names),
            "git": len(sources["git"]),
            "manager_registry": len(sources["manager-registry"]),
            "manual": len(sources["manual"]),
            "disabled": len(disabled["items"]),
        },
        "git": {
            "checked_at": generated,
            "counts": git_counts,
            "dirty": sum(1 for x in git_items if x["dirty"]),
            "detached": sum(1 for x in git_items if x["detached"]),
            "registry_matched": sum(1 for x in git_items if x["registry"]),
            "items": git_items,
        },
        "manual": {
            "checked_at": generated,
            "counts": manual_counts,
            "registry": {
                "cache_file": registry["cache_file"],
                "cache_mtime": registry["cache_mtime"],
                "pack_count": registry["pack_count"],
            },
            "items": manual_items,
        },
        "load_failures": load_info,
        "duplicates": duplicates,
        "disabled": disabled,
    }
    # Compute changes against the previous check (if any).
    prev_result = None
    # The previous result may still be at LATEST (before save_result renames it).
    if os.path.exists(LATEST):
        try:
            with open(LATEST, encoding="utf-8") as f:
                prev_result = json.load(f)
        except Exception:  # noqa: BLE001
            prev_result = None
    elif os.path.exists(PREV):
        try:
            with open(PREV, encoding="utf-8") as f:
                prev_result = json.load(f)
        except Exception:  # noqa: BLE001
            prev_result = None
    result["changes"] = compute_changes(result, prev_result)

    report("done", 1, 1)
    return result


def compute_changes(current, previous):
    """Compare two check results and return a summary of what changed."""
    if not previous or not isinstance(previous, dict):
        return None
    changes = {
        "previous_generated_at": previous.get("generated_at", ""),
        "new_nodes": [],
        "removed_nodes": [],
        "disabled_nodes": [],
        "git_status_changes": [],
        "registry_changes": [],
        "version_state_changes": [],
        "dirty_changes": [],
    }

    prev_git = {it["name"]: it for it in (previous.get("git") or {}).get("items", []) if isinstance(it, dict)}
    curr_git = {it["name"]: it for it in (current.get("git") or {}).get("items", []) if isinstance(it, dict)}
    prev_manual = {it["name"]: it for it in (previous.get("manual") or {}).get("items", []) if isinstance(it, dict)}
    curr_manual = {it["name"]: it for it in (current.get("manual") or {}).get("items", []) if isinstance(it, dict)}

    all_names = set(prev_git) | set(curr_git) | set(prev_manual) | set(curr_manual)
    disabled_keys = set()
    for item in (current.get("disabled") or {}).get("items", []):
        if not isinstance(item, dict):
            continue
        for field in ("name", "base_name"):
            key = str(item.get(field) or "").strip().lower()
            if key:
                disabled_keys.add(key)

    for name in sorted(all_names, key=str.lower):
        in_prev_git = name in prev_git
        in_curr_git = name in curr_git
        in_prev_manual = name in prev_manual
        in_curr_manual = name in curr_manual

        # New node
        if (in_curr_git or in_curr_manual) and not (in_prev_git or in_prev_manual):
            changes["new_nodes"].append(name)
            continue
        # Removed node. A folder now on the disabled list is not removed.
        if (in_prev_git or in_prev_manual) and not (in_curr_git or in_curr_manual):
            if name.strip().lower() in disabled_keys:
                changes["disabled_nodes"].append(name)
            else:
                changes["removed_nodes"].append(name)
            continue

        # Git status changes
        if in_prev_git and in_curr_git:
            old_s = prev_git[name].get("status", "")
            new_s = curr_git[name].get("status", "")
            if old_s != new_s:
                changes["git_status_changes"].append({"name": name, "old": old_s, "new": new_s})
            old_d = bool(prev_git[name].get("dirty", False))
            new_d = bool(curr_git[name].get("dirty", False))
            if old_d != new_d:
                changes["dirty_changes"].append({"name": name, "old": old_d, "new": new_d})
            # Registry match changes for git nodes
            old_reg = prev_git[name].get("registry")
            new_reg = curr_git[name].get("registry")
            old_matched = old_reg is not None
            new_matched = new_reg is not None
            if old_matched != new_matched:
                changes["registry_changes"].append({
                    "name": name,
                    "old": "in ComfyUI Manager" if old_matched else "not in ComfyUI Manager",
                    "new": "in ComfyUI Manager" if new_matched else "not in ComfyUI Manager",
                })

        # Registry changes for manual nodes
        if in_prev_manual and in_curr_manual:
            old_m = bool(prev_manual[name].get("matched", False))
            new_m = bool(curr_manual[name].get("matched", False))
            if old_m != new_m:
                changes["registry_changes"].append({
                    "name": name,
                    "old": "matched" if old_m else "unmatched",
                    "new": "matched" if new_m else "unmatched",
                })
            old_vs = prev_manual[name].get("version_state", "")
            new_vs = curr_manual[name].get("version_state", "")
            if old_vs != new_vs:
                changes["version_state_changes"].append({"name": name, "old": old_vs, "new": new_vs})

    return changes


def save_result(result):
    os.makedirs(os.path.dirname(LATEST), exist_ok=True)
    # Keep the previous result for the Changes tab.
    if os.path.exists(LATEST):
        try:
            os.replace(LATEST, PREV)
        except OSError:
            pass
    tmp = LATEST + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    os.replace(tmp, LATEST)
    try:
        append_history(result)
    except Exception:  # noqa: BLE001
        pass
    return LATEST


# --------------------------------------------------------------------------
# short check history (data/history.json, last HISTORY_MAX_RUNS checks)
# --------------------------------------------------------------------------

def load_history():
    """Read data/history.json. Return an empty history when it is missing or bad."""
    try:
        with open(HISTORY, encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:  # noqa: BLE001
        return {"version": 1, "runs": []}
    runs = raw.get("runs") if isinstance(raw, dict) else None
    if not isinstance(runs, list):
        return {"version": 1, "runs": [], "last_check_at": ""}
    return {
        "version": 1,
        "runs": [r for r in runs if isinstance(r, dict)],
        "last_check_at": str(raw.get("last_check_at") or ""),
    }


def history_run(result):
    """Make one small history record from a full check result."""
    result = result if isinstance(result, dict) else {}
    git = {}
    for it in ((result.get("git") or {}).get("items") or []):
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        if not name:
            continue
        git[name] = {
            "status": str(it.get("status") or ""),
            "dirty": bool(it.get("dirty")),
            "local_head": str(it.get("local_head") or ""),
        }
    manual = {}
    for it in ((result.get("manual") or {}).get("items") or []):
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        if not name:
            continue
        pack = it.get("pack") if isinstance(it.get("pack"), dict) else {}
        local = it.get("local") if isinstance(it.get("local"), dict) else {}
        manual[name] = {
            "matched": bool(it.get("matched")),
            "version_state": str(it.get("version_state") or ""),
            "version": str(local.get("version") or ""),
            "latest": str(pack.get("version") or ""),
        }
    counts = (result.get("git") or {}).get("counts") or {}
    return {
        "at": str(result.get("generated_at") or now_iso()),
        "duration_seconds": result.get("duration_seconds", 0),
        "git_counts": {str(k): int(v) for k, v in counts.items()} if isinstance(counts, dict) else {},
        "git": git,
        "manual": manual,
    }


def _history_changed(prev, curr):
    """Return True when a git node status or manual folder version changed."""
    for section, fields in (
        ("git", ("status",)),
        ("manual", ("version_state", "version", "matched")),
    ):
        old_map = _run_section(prev, section)
        new_map = _run_section(curr, section)
        if set(old_map) != set(new_map):
            return True
        for name, info in new_map.items():
            old = old_map.get(name)
            info = info if isinstance(info, dict) else {}
            old = old if isinstance(old, dict) else {}
            for field in fields:
                if old.get(field) != info.get(field):
                    return True
    return False


def append_history(result, history=None):
    """Add a record only when a node status or manual version changed.

    The first check is always saved. The newest HISTORY_MAX_RUNS records
    are kept. last_check_at records the newest check time.
    """
    data = history if isinstance(history, dict) else load_history()
    runs = [r for r in (data.get("runs") or []) if isinstance(r, dict)]
    run = history_run(result)
    if not runs or _history_changed(runs[-1], run):
        runs.append(run)
        if len(runs) > HISTORY_MAX_RUNS:
            runs = runs[-HISTORY_MAX_RUNS:]
    data = {"version": 1, "runs": runs, "last_check_at": str(run.get("at") or "")}
    os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
    tmp = HISTORY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, HISTORY)
    return data


def _parse_time(value):
    try:
        return dt.datetime.fromisoformat(str(value))
    except Exception:  # noqa: BLE001
        return None


def _run_section(run, key):
    """Return one section map ('git' or 'manual') of a history run; {} if absent."""
    value = run.get(key) if isinstance(run, dict) else None
    return value if isinstance(value, dict) else {}


def _waiting_span(runs, name, section, field, value, end_at=None):
    """Return (since, days): how long name kept field == value up to the last check."""
    since = str(runs[-1].get("at") or "")
    for run in reversed(runs):
        item = _run_section(run, section).get(name)
        if isinstance(item, dict) and item.get(field) == value:
            since = str(run.get("at") or since)
        else:
            break
    last_dt = _parse_time(end_at or runs[-1].get("at"))
    since_dt = _parse_time(since)
    days = 0
    if last_dt and since_dt:
        try:
            days = round(max(0.0, (last_dt - since_dt).total_seconds() / 86400), 1)
        except TypeError:
            days = 0
    return since, days


def summarize_history(history):
    """Turn saved runs into waiting times, updates, changes and error counts.

    Includes git nodes and manual install folders. All data comes from
    data/history.json only; nothing here is exported.
    """
    runs = []
    if isinstance(history, dict):
        runs = [r for r in (history.get("runs") or []) if isinstance(r, dict)]
    total = len(runs)
    last_check_at = str(history.get("last_check_at") or "") if isinstance(history, dict) else ""
    nodes = {}
    manual = {}

    def entry(name):
        if name not in nodes:
            nodes[name] = {
                "name": name, "status": "", "waiting_since": "",
                "waiting_days": 0, "error_count": 0, "last_error_at": "",
                "dirty": False, "local_head": "",
            }
        return nodes[name]

    def manual_entry(name):
        if name not in manual:
            manual[name] = {
                "name": name, "matched": False, "version_state": "",
                "version": "", "latest": "", "waiting_since": "",
                "waiting_days": 0,
            }
        return manual[name]

    # Git: error frequency per node, across all saved runs.
    for run in runs:
        at = str(run.get("at") or "")
        for name, info in _run_section(run, "git").items():
            if not isinstance(info, dict):
                continue
            e = entry(str(name))
            if info.get("status") == "error":
                e["error_count"] += 1
                e["last_error_at"] = at

    # Current state and waiting time from the newest run.
    if runs:
        last = runs[-1]
        for name, info in _run_section(last, "git").items():
            if not isinstance(info, dict):
                continue
            e = entry(str(name))
            e["status"] = str(info.get("status") or "")
            e["dirty"] = bool(info.get("dirty"))
            e["local_head"] = str(info.get("local_head") or "")
            if e["status"] == "update-available":
                e["waiting_since"], e["waiting_days"] = _waiting_span(
                    runs, str(name), "git", "status", "update-available", last_check_at
                )
        for name, info in _run_section(last, "manual").items():
            if not isinstance(info, dict):
                continue
            e = manual_entry(str(name))
            e["matched"] = bool(info.get("matched"))
            e["version_state"] = str(info.get("version_state") or "")
            e["version"] = str(info.get("version") or "")
            e["latest"] = str(info.get("latest") or "")
            if e["version_state"] == "older":
                e["waiting_since"], e["waiting_days"] = _waiting_span(
                    runs, str(name), "manual", "version_state", "older", last_check_at
                )

    # Updates and changes between two saved runs.
    updated = []
    manual_changes = []
    for i in range(1, len(runs)):
        at = str(runs[i].get("at") or "")
        prev_git = _run_section(runs[i - 1], "git")
        for name, info in _run_section(runs[i], "git").items():
            if not isinstance(info, dict):
                continue
            old = prev_git.get(name)
            if not isinstance(old, dict):
                continue
            if old.get("status") == "update-available" and info.get("status") in ("up-to-date", "local-ahead"):
                updated.append({
                    "kind": "git", "name": str(name), "at": at,
                    "from": "update-available", "to": str(info.get("status") or ""),
                    "old_head": str(old.get("local_head") or ""),
                    "new_head": str(info.get("local_head") or ""),
                })
        prev_manual = _run_section(runs[i - 1], "manual")
        for name, info in _run_section(runs[i], "manual").items():
            if not isinstance(info, dict):
                continue
            old = prev_manual.get(name)
            if not isinstance(old, dict):
                continue
            name = str(name)
            old_vs = str(old.get("version_state") or "")
            new_vs = str(info.get("version_state") or "")
            old_ver = str(old.get("version") or "")
            new_ver = str(info.get("version") or "")
            if old_vs == "older" and new_vs in ("same", "newer"):
                updated.append({
                    "kind": "manual", "name": name, "at": at,
                    "from": old_vs, "to": new_vs,
                    "old_version": old_ver, "new_version": new_ver,
                    "latest": str(info.get("latest") or old.get("latest") or ""),
                })
            if old_vs != new_vs:
                manual_changes.append({
                    "name": name, "at": at, "field": "version",
                    "from": old_vs, "to": new_vs,
                    "old_version": old_ver, "new_version": new_ver,
                    "old_latest": str(old.get("latest") or ""),
                    "new_latest": str(info.get("latest") or ""),
                })
            old_match = bool(old.get("matched"))
            new_match = bool(info.get("matched"))
            if old_match != new_match:
                manual_changes.append({
                    "name": name, "at": at, "field": "match",
                    "from": "matched" if old_match else "unmatched",
                    "to": "matched" if new_match else "unmatched",
                })
    updated.reverse()
    manual_changes.reverse()

    recent_runs = []
    for run in reversed(runs[-10:]):
        recent_runs.append({
            "at": str(run.get("at") or ""),
            "duration_seconds": run.get("duration_seconds", 0),
            "git_counts": run.get("git_counts") if isinstance(run.get("git_counts"), dict) else {},
            "nodes": len(_run_section(run, "git")),
            "manual_nodes": len(_run_section(run, "manual")),
        })

    return {
        "total_runs": total,
        "nodes": nodes,
        "manual": manual,
        "updated": updated[:50],
        "manual_changes": manual_changes[:50],
        "runs": recent_runs,
    }


def main():
    result = check_all()
    save_result(result)
    gc = result["git"]["counts"]
    mc = result["manual"]["counts"]
    print(f"Wrote {LATEST}")
    print(f"  nodes: {result['totals']['active_nodes']} "
          f"(git {result['totals']['git']}, ComfyUI Manager {result['totals']['manager_registry']}, "
          f"manual {result['totals']['manual']})")
    print(f"  git: update-available={gc['update-available']} up-to-date={gc['up-to-date']} "
          f"local-ahead={gc['local-ahead']} error={gc['error']} no-remote={gc['no-remote']} "
          f"dirty={result['git']['dirty']} detached={result['git']['detached']} "
          f"Manager={result['git']['registry_matched']}")
    print(f"  manual: matched={mc['matched']} (high={mc['high']} review={mc['review']}) "
          f"unmatched={mc['unmatched']} older={mc['older']}")
    print(f"  took {result['duration_seconds']}s")


if __name__ == "__main__":
    main()


def safety_check(name, time_limit=8, job=None):
    """Run a basic safety scan on a node folder. Returns a dict."""
    global CUSTOM
    if not CUSTOM:
        set_data_dir(load_config()["data_dir"])
    custom = CUSTOM
    node_path = os.path.normpath(os.path.abspath(os.path.join(custom, name)))
    if os.path.normcase(os.path.commonpath([custom, node_path])) != os.path.normcase(custom):
        return {"error": "Node path is not under custom_nodes."}
    if not os.path.isdir(node_path):
        return {"error": "Node folder not found."}

    findings = []
    started = time.monotonic()
    files_scanned = 0
    time_limit_hit = False
    findings_truncated = False

    def cancelled():
        return job is not None and job.get("cancel")

    def partial(status):
        return {
            "status": status,
            "static_findings": findings,
            "dependency_vulnerabilities": [],
            "complete": False,
        }

    if job is not None:
        job["progress"] = 5
        job["cancel"] = job.get("cancel", False)
    stop_scan = False
    for root, dirs, files in os.walk(node_path):
        if cancelled():
            return partial("cancelled")
        if time.monotonic() - started > time_limit:
            time_limit_hit = True
            break
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__")]
        for fn in files:
            if time.monotonic() - started > time_limit:
                time_limit_hit = True
                stop_scan = True
                break
            if not fn.endswith(".py"):
                continue
            path = os.path.join(root, fn)
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    files_scanned += 1
                    for i, line in enumerate(f, 1):
                        if time.monotonic() - started > time_limit:
                            time_limit_hit = True
                            stop_scan = True
                            break
                        if len(findings) >= 20:
                            findings_truncated = True
                            stop_scan = True
                            break
                        for label, pattern in SAFETY_PATTERNS:
                            if re.search(pattern, line):
                                rel = os.path.relpath(path, node_path)
                                snippet = line.strip()
                                if len(snippet) > 160:
                                    snippet = snippet[:160] + "..."
                                findings.append({
                                    "file": rel, "line": i, "issue": label,
                                    "snippet": snippet,
                                })
                                if len(findings) >= 20:
                                    findings_truncated = True
                                    stop_scan = True
                                    break
                        if stop_scan:
                            break
            except OSError:
                continue
            if stop_scan:
                break
        if stop_scan:
            break

    if job is not None:
        job["progress"] = 50
    # Dependency check via OSV.dev for requirements.txt
    vulns = []
    req_path = os.path.join(node_path, "requirements.txt")
    packages = []
    if os.path.isfile(req_path):
        try:
            with open(req_path, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line or line.startswith("#") or line.startswith("-"):
                        continue
                    name_part = re.split(r"[<>=!~\[]", line)[0].strip()
                    version = None
                    m = re.search(r"==\s*([^\s;]+)", line)
                    if m:
                        version = m.group(1).strip()
                    if name_part:
                        packages.append((name_part, version))
        except OSError:
            pass
    packages_total = len(packages)
    packages = packages[:10]
    packages_skipped = max(0, packages_total - 10)
    packages_checked = 0
    package_check_errors = 0
    for pkg, version in packages:
        if cancelled():
            return partial("cancelled")
        if time.monotonic() - started > time_limit:
            time_limit_hit = True
            break
        try:
            query = {"package": {"name": pkg, "ecosystem": "PyPI"}}
            if version:
                query["version"] = version
            data = json.dumps(query).encode("utf-8")
            req = Request("https://api.osv.dev/v1/query", data=data, headers={"Content-Type": "application/json"})
            with urlopen(req, timeout=10) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            packages_checked += 1
            for v in result.get("vulns", [])[:3]:
                vulns.append({"package": pkg, "version": version, "id": v.get("id", ""), "summary": (v.get("summary") or "")[:120]})
        except Exception:
            package_check_errors += 1
            continue
        if job is not None:
            job["progress"] = min(80, job.get("progress", 50) + 5)

    complete = not (
        time_limit_hit or findings_truncated
        or packages_skipped or package_check_errors
    )
    if findings or vulns:
        status = "warning"
    elif not complete:
        status = "incomplete"
    else:
        status = "ok"
    return {
        "status": status,
        "static_findings": findings,
        "dependency_vulnerabilities": vulns,
        "static_files_scanned": files_scanned,
        "static_findings_truncated": findings_truncated,
        "time_limit_hit": time_limit_hit,
        "packages_total": packages_total,
        "packages_checked": packages_checked,
        "packages_skipped": packages_skipped,
        "package_check_errors": package_check_errors,
        "complete": complete,
    }


def run_safety_tools(name, job=None):
    global CUSTOM
    if not CUSTOM:
        set_data_dir(load_config()["data_dir"])
    custom = CUSTOM
    node_path = os.path.normpath(os.path.abspath(os.path.join(custom, name)))
    if os.path.normcase(os.path.commonpath([custom, node_path])) != os.path.normcase(custom):
        return {"error": "Node path is not under custom_nodes."}
    if not os.path.isdir(node_path):
        return {"error": "Node folder not found."}

    cmds = []
    req_path = os.path.join(node_path, "requirements.txt")
    if os.path.isfile(req_path):
        cmds.append([sys.executable, "-m", "pip_audit", "-r", req_path])
    cmds.append([sys.executable, "-m", "bandit", "-r", node_path])

    outputs = []
    total = len(cmds)
    for idx, cmd in enumerate(cmds):
        if job is not None and job.get("cancel"):
            outputs.append("Cancelled.")
            break
        if job is not None:
            job["progress"] = int((idx / total) * 90)
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            holder = {}

            def target():
                try:
                    out, _ = proc.communicate(timeout=120)
                    holder["out"] = out
                    holder["rc"] = proc.returncode
                except subprocess.TimeoutExpired:
                    proc.kill()
                    holder["out"] = "Timed out after 120 seconds."
                    holder["rc"] = -1

            t = threading.Thread(target=target, daemon=True)
            t.start()
            cancelled = False
            while t.is_alive():
                if job is not None and job.get("cancel"):
                    proc.kill()
                    cancelled = True
                    break
                t.join(timeout=0.2)
            if cancelled:
                outputs.append("$ " + " ".join(cmd) + "\nCancelled.")
                break
            outputs.append("$ " + " ".join(cmd) + "\n" + (holder.get("out") or ""))
            if holder.get("rc") not in (0, 1, None):
                outputs.append(f"[exit code {holder.get('rc')}]\n")
        except FileNotFoundError:
            outputs.append("$ " + " ".join(cmd) + "\nTool not found. Install it first.")
        except Exception as exc:
            outputs.append("$ " + " ".join(cmd) + f"\nError: {exc}")
    if job is not None:
        job["progress"] = 100
    return {"output": "\n\n".join(outputs)}
