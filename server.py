"""Local dashboard server for the node update checker.

Start (from this folder):
    python server.py

Or by hand:
    python /path/to/node-updates/server.py

Open http://127.0.0.1:8765 in a browser.
Only the Python standard library is used. The server binds to 127.0.0.1.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import threading
import time
import uuid
import subprocess
import sys
import threading
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SAFETY_JOBS = {}
SAFETY_TOOL_JOBS = {}


def cleanup_jobs(jobs):
    now = time.time()
    for jid in list(jobs.keys()):
        job = jobs.get(jid)
        if not job:
            continue
        finished_at = job.get("finished_at")
        if finished_at is not None and now - finished_at > 60:
            jobs.pop(jid, None)
            continue
        if finished_at is None and now - job.get("created_at", now) > 300:
            job["cancel"] = True
            job["status"] = "cancelled"
            job["finished_at"] = now
            jobs.pop(jid, None)

import checker

HERE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(HERE, "static")
HTTPD = None

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
}

LOCK = threading.Lock()
RUN = {
    "running": False, "phase": "", "done": 0, "total": 0,
    "started_at": "", "finished_at": "", "error": "",
}
# The stopped state keeps the HTTP listener up so the page can offer a Start
# button. All API calls except status/start/shutdown return 503 while stopped.
SERVER_STATE = {"stopped": False}
STOPPED_API_ALLOWED = "/api/status", "/api/start", "/api/shutdown"


def run_snapshot():
    with LOCK:
        return dict(RUN)


def has_data():
    return os.path.isfile(checker.LATEST)


def run_refresh():
    def progress(phase, done, total):
        with LOCK:
            RUN["phase"] = phase
            RUN["done"] = done
            RUN["total"] = total

    try:
        # Use the folder from config.json. Settings can change while we run.
        checker.set_data_dir(checker.load_config()["data_dir"])
        result = checker.check_all(progress=progress)
        checker.save_result(result)
        with LOCK:
            RUN["error"] = ""
    except Exception as exc:  # noqa: BLE001
        with LOCK:
            RUN["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        with LOCK:
            RUN["running"] = False
            RUN["phase"] = "done"
            RUN["finished_at"] = checker.now_iso()


def start_refresh():
    with LOCK:
        if RUN["running"]:
            return False
        RUN.update({
            "running": True, "phase": "starting", "done": 0, "total": 0,
            "started_at": checker.now_iso(), "finished_at": "", "error": "",
        })
    threading.Thread(target=run_refresh, name="node-check", daemon=True).start()
    return True


# --------------------------------------------------------------------------
# settings and auto-detect
# --------------------------------------------------------------------------

def effective_data_dir(cfg):
    return os.environ.get("COMFYUI_DATA_DIR") or cfg["data_dir"] or checker.DEFAULT_DATA_DIR


def folder_info(path):
    """Check if a folder looks like a ComfyUI data folder."""
    path = os.path.expanduser(str(path or "").strip().strip('"'))
    path = os.path.normpath(os.path.abspath(path)) if path else ""
    info = {"path": path, "ok": False, "custom_nodes": 0, "has_registry_cache": False}
    if not path:
        return info
    custom = os.path.join(path, "custom_nodes")
    if not os.path.isdir(custom):
        return info
    info["ok"] = True
    try:
        info["custom_nodes"] = sum(
            1 for e in os.scandir(custom)
            if e.is_dir() and not e.name.startswith(".") and e.name != "__pycache__"
        )
    except OSError:
        pass
    info["has_registry_cache"] = bool(checker.registry_cache_file(path))
    return info


COMFY_PORT_CANDIDATES = (8188, 8189, 8000, 8080, 8888, 7860)


def probe_comfy(port):
    """True when ComfyUI answers on http://127.0.0.1:<port>."""
    try:
        url = f"http://127.0.0.1:{int(port)}/system_stats"
        with urllib.request.urlopen(url, timeout=0.5) as res:
            return res.status == 200 and b"comfyui_version" in res.read(4000)
    except Exception:  # noqa: BLE001
        return False


def probe_dashboard(host, port):
    """True when another dashboard server answers on http://<host>:<port>."""
    try:
        url = f"http://{host}:{int(port)}/api/status"
        with urllib.request.urlopen(url, timeout=1) as res:
            return res.status == 200 and b'"version"' in res.read(4000)
    except Exception:  # noqa: BLE001
        return False


def detect_comfy_port(preferred):
    """Test the ports in parallel. Return the first that answers, or 0."""
    ports = [preferred] + [p for p in COMFY_PORT_CANDIDATES if p != preferred]
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(ports)) as ex:
        results = list(ex.map(probe_comfy, ports))
    for port, ok in zip(ports, results):
        if ok:
            return port
    return 0


def candidate_dirs(current):
    """Likely ComfyUI data folders: known paths and one-level scans."""
    home = os.path.expanduser("~")
    appdata = os.environ.get("APPDATA", "")
    bases = [
        current,
        os.environ.get("COMFYUI_DATA_DIR", ""),
        os.path.join(home, "Documents", "ComfyUI"),
        os.path.join(home, "OneDrive", "Documents", "ComfyUI"),
        os.path.join(home, "ComfyUI"),
        os.path.join(appdata, "ComfyUI") if appdata else "",
    ]
    for root in (home, os.path.join(home, "Documents"), os.path.join(home, "Desktop"), "C:\\", "D:\\"):
        try:
            for e in os.scandir(root):
                if e.is_dir() and "comfyui" in e.name.lower():
                    bases.append(e.path)
        except OSError:
            continue
    return [p for p in bases if p]


def local_payload(cfg):
    """Local-only data: per-node notes, ignored list and pins. Never exported."""
    return {
        "notes": checker.load_notes(),
        "ignored": checker.clean_ignored(cfg.get("ignored")),
        "pins": checker.clean_pins(cfg.get("pins")),
    }


def settings_payload():
    cfg = checker.load_config()
    eff = effective_data_dir(cfg)
    ai = cfg.get("ai") or {}
    return {
        "data_dir": eff,
        "python": sys.executable,
        "port": cfg["port"],
        "comfyui_port": cfg["comfyui_port"],
        "env_override": bool(os.environ.get("COMFYUI_DATA_DIR")),
        "info": folder_info(eff),
        "ai": {
            "enabled": bool(ai.get("enabled")),
            "endpoint_type": ai.get("endpoint_type", ""),
            "preset": ai.get("preset", ""),
            "base_url": ai.get("base_url", ""),
            "model": ai.get("model", ""),
            "has_key": bool(ai.get("api_key")),
            "temperature": ai.get("temperature", 0.2),
            "max_tokens": ai.get("max_tokens", 4096),
        },
    }


def detect_payload():
    cfg = checker.load_config()
    infos = []
    seen = set()
    for path in candidate_dirs(effective_data_dir(cfg)):
        info = folder_info(path)
        key = os.path.normcase(info["path"])
        if not info["ok"] or key in seen:
            continue
        seen.add(key)
        infos.append(info)
    infos.sort(key=lambda i: (i["has_registry_cache"], i["custom_nodes"]), reverse=True)
    return {
        "settings": settings_payload(),
        "data_dir": infos[0]["path"] if infos else "",
        "candidates": infos,
        "comfyui_port": detect_comfy_port(cfg["comfyui_port"]),
    }


def ai_config(cfg):
    return cfg.get("ai") or {}


def call_llm(cfg, messages, json_mode=False, job=None):
    ai = ai_config(cfg)
    base = (ai.get("base_url") or "").strip()
    if not base:
        return None, "AI is not configured."
    url = base
    if not url.endswith("/chat/completions"):
        url = url.rstrip("/") + "/chat/completions"
    body = {
        "model": ai.get("model", ""),
        "messages": messages,
        "temperature": ai.get("temperature", 0.2),
        "max_tokens": ai.get("max_tokens", 4096),
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    key = ai.get("api_key") or ""
    if key:
        req.add_header("Authorization", f"Bearer {key}")

    state = {"done": False, "value": None, "error": None, "response": None}

    def worker():
        try:
            with urllib.request.urlopen(req, timeout=60) as res:
                state["response"] = res
                raw = res.read().decode("utf-8")
            try:
                obj = json.loads(raw)
                content = obj["choices"][0]["message"]["content"]
            except Exception as exc:  # noqa: BLE001
                state["error"] = f"Bad response: {exc}"
                return
            state["value"] = content
        except Exception as exc:  # noqa: BLE001
            if state.get("cancelled"):
                state["error"] = "Cancelled."
            else:
                state["error"] = f"{type(exc).__name__}: {exc}"
        finally:
            state["done"] = True

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    while not state["done"]:
        if job is not None and job.get("cancel"):
            state["cancelled"] = True
            resp = state.get("response")
            if resp is not None:
                try:
                    resp.close()
                except Exception:  # noqa: BLE001
                    pass
            t.join(timeout=2)
            return None, "Cancelled."
        time.sleep(0.1)
    if state["error"]:
        if json_mode and state["error"] != "Cancelled.":
            return call_llm(cfg, messages, json_mode=False, job=job)
        return None, state["error"]
    return state["value"], ""


def list_models(cfg):
    ai = ai_config(cfg)
    base = (ai.get("base_url") or "").strip()
    if not base:
        return [], "AI is not configured."
    url = base
    if url.endswith("/chat/completions"):
        url = url[: -len("/chat/completions")]
    url = url.rstrip("/") + "/models"
    req = urllib.request.Request(url, headers={"Content-Type": "application/json"})
    key = ai.get("api_key") or ""
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            raw = res.read().decode("utf-8")
    except Exception as exc:  # noqa: BLE001
        return [], f"{type(exc).__name__}: {exc}"
    try:
        obj = json.loads(raw)
        items = []
        if isinstance(obj, dict):
            if isinstance(obj.get("data"), list):
                items = obj["data"]
            elif isinstance(obj.get("models"), list):
                items = obj["models"]
        models = []
        for item in items:
            if isinstance(item, dict):
                mid = item.get("id") or item.get("name") or item.get("model")
                if mid:
                    models.append(str(mid))
            elif isinstance(item, str):
                models.append(item)
        return models, ""
    except Exception as exc:  # noqa: BLE001
        return [], f"Bad response: {exc}"

def truncate_review_context(ctx):
    """Trim large fields before JSON serialization so the model gets valid JSON."""
    out = dict(ctx)
    out.pop("changed_files_all", None)
    for key in ("diff", "local_diff", "stat"):
        value = out.get(key)
        if isinstance(value, str) and len(value) > 8000:
            out[key] = value[:8000] + f"\n... (truncated, {len(value) - 8000} chars omitted)"
    for key in ("changed_files", "dirty_files"):
        value = out.get(key)
        if isinstance(value, list) and len(value) > 50:
            out[key] = value[:50]
            out[key + "_omitted"] = len(value) - 50
    return out


UPDATE_RECOMMENDATION = (
    "update (use ComfyUI's built-in update if available, "
    "otherwise the dashboard's Update now button)"
)
LOCAL_CLAIM_RE = re.compile(
    r"\b("
    r"local(?:ly)?\s+(?:change|changes|modification|modifications|edit|edits|"
    r"work|patch|patches|file|files|code|version|copy|repo|repository|commits?)\b"
    r"|uncommitted\b|unstaged\b|dirty\b"
    r"|overwrit(?:e|es|ing|ten)\b|overwrite\b"
    r")",
    re.IGNORECASE,
)
NEGATION_RE = re.compile(
    r"\b(no|not|none|never|nothing|without|zero)\b", re.IGNORECASE
)
ADVICE_START_RE = re.compile(
    r"^\s*(?:(?:so|and|then|also|please|first|always|just|next)\s*,?\s*)*"
    r"(?:to\s+(?:avoid|prevent|keep|protect|stop|make\s+sure)\b"
    r"|before\s+(?:you\s+)?\w+ing\b"
    r"|you\s+(?:should|must|can|may\s+want\s+to|need\s+to)\b"
    r"|it\s+is\s+(?:best|safer|wise|good)\s+to\b"
    r"|(?:back\s+up|save|keep|preserve|commit|stash|review|check|verify|"
    r"inspect|compare|test|replace|avoid|use|run|merge|read|update|pull|"
    r"install|remove|delete|open|double[- ]check|consider|make\s+sure|"
    r"ensure|be\s+sure|remember\s+to)\b"
    r")",
    re.IGNORECASE,
)
ADVICE_MODAL_RE = re.compile(
    r"\b(?:should|must|recommend(?:ed|s)?|consider|make\s+sure|ensure|"
    r"be\s+sure|remember\s+to|avoid|instead\s+of|rather\s+than)\b"
    r"|\bbefore\s+(?:you\s+)?\w+ing\b",
    re.IGNORECASE,
)
# A clause that states local changes exist or that the update overwrites them as a fact.
FALSE_LOCAL_FACT_RE = re.compile(
    r"\b(?:there\s+(?:is|are)\s+(?:a\s+|some\s+)?local\b"
    r"|local\s+(?:changes?|edits?|modifications?|work|files?|code)\s+"
    r"(?:exist|exists|are\s+present|is\s+present|were\s+made|was\s+made|"
    r"have\s+been\s+made|has\s+been\s+modified)\b"
    r"|overwrit\w+\s+(?:the\s+|your\s+|any\s+)?local\b"
    r"|(?:will|would|may|can|could|does|do|did|might)\s+overwrite\b"
    r"|(?:the\s+)?update\s+(?:also\s+)?(?:overwrites?|replaces?|changes?)\s+(?:the\s+|your\s+)?local\b"
    r"|local\s+(?:changes?|edits?|files?|modifications?)\s+(?:that\s+)?(?:match|conflict|overlap)\b"
    r")",
    re.IGNORECASE,
)
# A clause that states a safety issue exists as a fact.
SAFETY_FALSE_FACT_RE = re.compile(
    r"\b(?:there\s+(?:is|are)\s+(?:a\s+|some\s+|an\s+)?(?:issue|problem|risk|vulnerab\w*)"
    r"|(?:is|are|looks?|appears?|seems?)\s+(?:unsafe|risky|dangerous|vulnerable|malicious)"
    r"|(?:found|detected|discovered|identified)\b"
    r"|(?:contains?|has|have|includes?)\s+(?:a\s+|an\s+|some\s+)?(?:vulnerab\w*|risk\w*|issue|problem|malicious|dangerous)"
    r")",
    re.IGNORECASE,
)


def is_advice_clause(clause):
    """True when a clause gives advice or an instruction."""
    text = str(clause or "")
    return bool(ADVICE_START_RE.search(text) or ADVICE_MODAL_RE.search(text))


def unnegated_match(pattern, clause):
    """True when a pattern matches at least once without a negation just before it."""
    for m in pattern.finditer(clause):
        before = clause[max(0, m.start() - 30):m.start()]
        before = re.split(r"\b(?:but|however|yet|while|although)\b", before, flags=re.IGNORECASE)[-1]
        if not NEGATION_RE.search(before):
            return True
    return False


def normalize_recommendation(value):
    """Map the model recommendation to one of the three allowed values."""
    rec = str(value or "").strip().lower()
    if rec == "update" or rec.startswith("update"):
        return "update"
    if rec == "skip" or rec.startswith("skip"):
        return "skip"
    if rec == "review" or rec.startswith("review"):
        return "review"
    return "review"


def recommendation_text(rec):
    if rec == "update":
        return UPDATE_RECOMMENDATION
    return rec


def strip_false_local_claims(text):
    """Remove clauses that claim local changes or overwriting. Return (text, removed)."""
    text = str(text or "")
    if not text.strip():
        return text, False
    parts = re.split(
        r"([.!?;]+(?:\s+|$)|,\s*(?=(?:but|however|yet|so|therefore|thus)\b))",
        text,
        flags=re.IGNORECASE,
    )
    removed = False
    kept = []
    for i in range(0, len(parts), 2):
        clause = parts[i].strip()
        sep = parts[i + 1].strip() if i + 1 < len(parts) else ""
        if not clause:
            continue
        if unnegated_match(LOCAL_CLAIM_RE, clause):
            # Keep advice such as "Back up local files before you update"
            # unless the clause also states a false fact.
            if is_advice_clause(clause) and not FALSE_LOCAL_FACT_RE.search(clause):
                kept.append(clause + sep)
                continue
            removed = True
            continue
        kept.append(clause + sep)
    out = " ".join(kept).strip()
    if removed:
        out = re.sub(r"[,;]\s*$", "", out)
    return out, removed


def append_note(text, note):
    """Append a system note to a field with clean punctuation."""
    base = str(text or "").rstrip(" ,;")
    if base and not base.endswith((".", "!", "?")):
        base += "."
    return (base + " " if base else "") + note


PATH_TOKEN_RE = re.compile(
    r"(?<![\w/\\])((?:[\w.-]+[/\\])*[\w-][\w.-]*\."
    r"(?:py|json|txt|md|toml|ya?ml|bat|ps1|sh|js|mjs|cjs|ts|tsx|jsx|css|html?|"
    r"cfg|ini|lock|csv|xml|png|jpe?g|gif|webp|svg|mp3|wav|mp4|onnx|"
    r"safetensors|pt|pth|bin|ckpt|whl|zip|tar|gz))(?![\w])",
    re.IGNORECASE,
)


def _norm_path(value):
    text = str(value or "").replace("\\", "/").strip()
    while text.startswith("./"):
        text = text[2:]
    return text.lower()


def review_local_facts(ctx):
    """Return (dirty, untracked, overwritten, remote keys) from ctx."""
    remote_files = ctx.get("changed_files_all") or ctx.get("changed_files") or []
    remote_keys = {_norm_path(f) for f in remote_files}
    dirty = [str(x) for x in (ctx.get("dirty_files") or [])]
    untracked = [str(x) for x in (ctx.get("untracked_files") or [])]
    overwritten = []
    seen = set()
    for f in dirty + untracked:
        key = _norm_path(f)
        if key in remote_keys and key not in seen:
            seen.add(key)
            overwritten.append(f)
    return dirty, untracked, overwritten, remote_keys


def review_computed(ctx):
    """Return the system-computed facts that go to the model and the UI."""
    ctx = ctx if isinstance(ctx, dict) else {}
    dirty, untracked, overwritten, _ = review_local_facts(ctx)
    fast_forward = ctx.get("fast_forward", ctx.get("base_is_ancestor", True))
    return {
        "has_local_changes": bool(dirty or untracked),
        "tracked_dirty_files": dirty,
        "untracked_files": untracked,
        "untracked_files_total": int(ctx.get("untracked_files_total") or len(untracked)),
        "overwritten_files": overwritten,
        "fast_forward": bool(fast_forward),
        "local_commits_ahead": int(ctx.get("local_commits_ahead") or 0),
        "diff_truncated": bool(ctx.get("diff_truncated")),
        "diff_files_omitted": [str(x) for x in (ctx.get("diff_files_omitted") or [])],
    }


def review_facts(ctx):
    """Return system-computed facts for a review context (for the model and UI)."""
    if not isinstance(ctx, dict):
        return []
    comp = review_computed(ctx)
    facts = []
    branch = ctx.get("branch") or "(detached HEAD)"
    local_head = str(ctx.get("local_head") or "")
    remote_head = str(ctx.get("remote_head") or "")
    facts.append(
        f"Local HEAD: {local_head[:7] or '?'} on branch {branch}. "
        f"Upstream HEAD: {remote_head[:7] or '?'}."
    )
    commit_count = ctx.get("commit_count")
    commits = [str(x) for x in (ctx.get("commits") or [])]
    if isinstance(commit_count, int):
        facts.append(f"Incoming upstream commits: {commit_count}.")
    for c in commits[:20]:
        facts.append(f"Commit: {c}")
    if ctx.get("commits_omitted"):
        facts.append(f"{int(ctx.get('commits_omitted'))} more commit(s) are not listed.")
    total = ctx.get("changed_files_total")
    if isinstance(total, int):
        facts.append(f"Changed files in the update: {total}.")
    inc = [str(x) for x in (ctx.get("diff_files_included") or [])]
    om = [str(x) for x in (ctx.get("diff_files_omitted") or [])]
    if inc or om:
        line = f"Diff shown for {len(inc)} file(s) within the 8,000 character limit."
        if om:
            shown = ", ".join(om[:10])
            if len(om) > 10:
                shown += f", and {len(om) - 10} more"
            line += f" Diff omitted for {len(om)} file(s): {shown}."
        facts.append(line)
    if ctx.get("stat_truncated"):
        facts.append("The diff stat was cut at 3,000 characters.")
    if comp["fast_forward"]:
        facts.append("Fast-forward: yes. Local HEAD is an ancestor of upstream HEAD.")
    else:
        facts.append(
            f"Fast-forward: no. The local branch has {comp['local_commits_ahead']} "
            "commit(s) that are not in the upstream branch, or the histories diverged."
        )
    if comp["tracked_dirty_files"]:
        shown = ", ".join(comp["tracked_dirty_files"][:10])
        if len(comp["tracked_dirty_files"]) > 10:
            shown += f", and {len(comp['tracked_dirty_files']) - 10} more"
        facts.append(
            f"Tracked uncommitted local files ({len(comp['tracked_dirty_files'])}): {shown}."
        )
    else:
        facts.append("Tracked uncommitted local files: none.")
    if comp["untracked_files"]:
        shown = ", ".join(comp["untracked_files"][:10])
        if comp["untracked_files_total"] > 10:
            shown += f", and {comp['untracked_files_total'] - 10} more"
        facts.append(
            f"Untracked local files ({comp['untracked_files_total']}, not in dirty_files): {shown}."
        )
    else:
        facts.append("Untracked local files: none.")
    if ctx.get("local_diff_truncated"):
        facts.append("The local diff was cut at 4,000 characters.")
    if comp["overwritten_files"]:
        shown = ", ".join(comp["overwritten_files"][:10])
        if len(comp["overwritten_files"]) > 10:
            shown += f", and {len(comp['overwritten_files']) - 10} more"
        facts.append(f"Overlap: the update also changes these local files: {shown}.")
    else:
        facts.append("Overlap between local files and the update: none.")
    return facts


REVIEW_SYSTEM_PROMPT = (
    "You are a code reviewer for a ComfyUI custom node update in a local dashboard. "
    "Your goal: help the owner decide whether to apply the incoming upstream update. "
    "Give a conclusion and a recommendation that are based only on the facts in the user message.\n\n"
    "TWO GROUPS OF DATA\n"
    "- Upstream (incoming): changed_files, changed_files_total, stat, diff, commits, commit_count. "
    "These are commits on the remote that are not in the local folder. They are NOT local changes.\n"
    "- Local: dirty_files (tracked uncommitted files), untracked_files (not tracked by git and never in dirty_files), "
    "local_diff, and computed_facts.\n"
    "computed_facts contains: has_local_changes, tracked_dirty_files, untracked_files, "
    "overwritten_files (local files that the update also changes), fast_forward, local_commits_ahead, "
    "diff_truncated, diff_files_omitted.\n\n"
    "EVIDENCE RULES\n"
    "- Every claim must come from the facts. Name the file or commit when you describe a change.\n"
    "- Base local-change statements only on dirty_files, untracked_files, local_diff and computed_facts. "
    "Do not state local changes, conflicts or overwriting that those facts do not show.\n"
    "- Do not invent files, line numbers, commits or behaviour that the diff does not show.\n"
    "- If diff_truncated is true or the diff shows no code for some files, say so in limits. "
    "Do not guess what the missing part does.\n"
    "- If the facts are not enough to judge something, write that in limits.\n\n"
    "DECISION POLICY\n"
    "- risk: low = small change with no core behaviour or dependency change; "
    "medium = normal feature or fix change, or incomplete information; "
    "high = security-sensitive code, breaking or core behaviour change, or likely to overwrite local work.\n"
    "- recommendation:\n"
    "  * \"review\": overwritten_files is not empty, or fast_forward is false, or diff_truncated is true, "
    "or the change needs a human look (for example security-sensitive or breaking changes).\n"
    "  * \"skip\": the update is clearly harmful or brings nothing useful. "
    "Do not skip only because local files exist.\n"
    "  * \"update\": no overlap with local files, fast_forward is true, and the change looks compatible. "
    "It means: use ComfyUI's built-in update if available, otherwise the dashboard's Update now button.\n"
    "- reason must cite the facts that support the recommendation. conflicts must agree with computed_facts.\n\n"
    "REPLY FORMAT\n"
    "Reply ONLY as a JSON object with these keys:\n"
    "summary: string, 1-2 sentences about the upstream change.\n"
    "changes: array of strings. Each item is one change and its file name.\n"
    "risk: \"low\", \"medium\" or \"high\".\n"
    "risk_reason: string.\n"
    "recommendation: \"update\", \"skip\" or \"review\".\n"
    "reason: string, the facts that support the recommendation.\n"
    "conflicts: string about local changes and overlap, based on the facts.\n"
    "evidence: array of short strings that cite facts (file names, commit hashes, fact names).\n"
    "limits: string about what you could not see (truncation, missing diff, unknown parts).\n"
    "notes: string, optional advice.\n"
    "Do not include local_changed_files, overwritten_files, local_changes, recommendation_text, "
    "facts or validation_notes; the system computes them."
)


def apply_review_facts(parsed, ctx, parsed_ok=True):
    """Make AI review fields agree with the git facts in ctx."""
    if not isinstance(parsed, dict):
        parsed = {}
        parsed_ok = False
    ctx = ctx if isinstance(ctx, dict) else {}
    comp = review_computed(ctx)
    dirty = comp["tracked_dirty_files"]
    untracked = comp["untracked_files"]
    overwritten = comp["overwritten_files"]
    has_local = comp["has_local_changes"]
    known = {_norm_path(f) for f in (ctx.get("changed_files_all") or ctx.get("changed_files") or [])}
    known |= {_norm_path(f) for f in dirty + untracked}
    notes = []

    # These fields are computed by the system, never by the model.
    for key in (
        "local_changed_files", "overwritten_files", "local_changes",
        "facts", "validation_notes", "recommendation_text",
    ):
        parsed.pop(key, None)

    def clean(key):
        # Only remove local-change claims when no local changes exist.
        # When local changes exist, the model must describe them.
        if has_local:
            return str(parsed.get(key) or ""), False
        return strip_false_local_claims(parsed.get(key))

    summary_text, summary_bad = clean("summary")
    reason_text, reason_bad = clean("reason")
    conflicts_text, conflicts_bad = clean("conflicts")
    notes_text, notes_bad = clean("notes")
    risk_reason_text, risk_reason_bad = clean("risk_reason")
    limits_text, limits_bad = clean("limits")
    false_local_claim = (
        summary_bad or reason_bad or conflicts_bad or notes_bad
        or risk_reason_bad or limits_bad
    )

    if not parsed_ok:
        summary_text = summary_text or "AI response could not be parsed as JSON. See the raw reply."
    if not summary_text:
        summary_text = "Not stated by the model."
    parsed["summary"] = summary_text

    risk = str(parsed.get("risk") or "").strip().lower()
    if risk not in ("low", "medium", "high"):
        risk = "medium"
    parsed["risk"] = risk
    parsed["risk_reason"] = risk_reason_text
    parsed["limits"] = limits_text

    # changes: always a list of strings.
    changes = parsed.get("changes")
    if isinstance(changes, str):
        changes = [changes.strip()] if changes.strip() else []
    elif isinstance(changes, list):
        changes = [str(x).strip() for x in changes if str(x).strip()]
    else:
        changes = []
    parsed["changes"] = changes

    # evidence: drop entries that cite files not in the change set or local files.
    evidence_in = parsed.get("evidence")
    if isinstance(evidence_in, str):
        evidence_in = [evidence_in]
    if not isinstance(evidence_in, list):
        evidence_in = []
    evidence = []
    dropped = []
    for item in evidence_in:
        text = str(item or "").strip()
        if not text:
            continue
        bad_paths = [p for p in PATH_TOKEN_RE.findall(text) if _norm_path(p) not in known]
        if bad_paths:
            dropped.append(text + " (" + ", ".join(bad_paths) + ")")
            continue
        evidence.append(text)
    parsed["evidence"] = evidence
    if dropped:
        extra = "" if len(dropped) <= 5 else f"; and {len(dropped) - 5} more"
        notes.append(
            "System check: removed AI evidence that cites files not in the change set "
            "or local files: " + "; ".join(dropped[:5]) + extra + "."
        )

    # Warn about unknown file names in the AI text, but keep the text.
    unknown = []
    seen_unknown = set()
    text_values = [
        summary_text, reason_text, conflicts_text, notes_text, risk_reason_text, limits_text,
    ] + changes
    for value in text_values:
        for tok in PATH_TOKEN_RE.findall(str(value or "")):
            key = _norm_path(tok)
            if key not in known and key not in seen_unknown:
                seen_unknown.add(key)
                unknown.append(tok)
    if unknown:
        extra = "" if len(unknown) <= 8 else ", ..."
        notes.append(
            "System check: the AI text names files that are not in the change set "
            "or local files: " + ", ".join(unknown[:8]) + extra + "."
        )

    # Local-change facts from git.
    all_local = dirty + [f for f in untracked if f not in dirty]
    parsed["local_changed_files"] = all_local
    if all_local:
        tracked_txt = ", ".join(dirty[:10]) if dirty else "none"
        untracked_txt = ", ".join(untracked[:10]) if untracked else "none"
        extra = ""
        if len(dirty) > 10:
            extra += f" (and {len(dirty) - 10} more tracked)"
        if len(untracked) > 10:
            extra += f" (and {len(untracked) - 10} more untracked)"
        parsed["local_changes"] = (
            f"Tracked uncommitted files: {tracked_txt}{extra}. "
            f"Untracked files: {untracked_txt}."
        )
    else:
        parsed["local_changes"] = "No uncommitted local changes and no untracked files detected."

    # Local change true/false applies to both tracked and untracked files.
    if not has_local:
        conflicts_text = "No local changes. No files will be overwritten."
    elif overwritten:
        over_short = ", ".join(overwritten[:10]) + ("..." if len(overwritten) > 10 else "")
        low_conflicts = conflicts_text.lower()
        if not conflicts_text:
            conflicts_text = "Local files that the update also changes: " + over_short
        elif not any(os.path.basename(f).lower() in low_conflicts for f in overwritten):
            conflicts_text = append_note(
                conflicts_text,
                "System check: the update also changes local files: " + over_short + ".",
            )
    elif not conflicts_text:
        conflicts_text = "Local files exist, but the update does not change them."

    # Recommendation rules from the facts.
    rec = normalize_recommendation(parsed.get("recommendation") if parsed_ok else "")
    if not parsed_ok:
        rec = "review"
        notes.append(
            "System check: the AI reply was not valid JSON, so the recommendation is review."
        )
    if overwritten and rec == "update":
        rec = "review"
        over_short = ", ".join(overwritten[:10]) + ("..." if len(overwritten) > 10 else "")
        notes.append(
            "System check: recommendation changed to review because the update also "
            "changes local files: " + over_short + "."
        )
    if not comp["fast_forward"] and rec == "update":
        rec = "review"
        notes.append(
            "System check: recommendation changed to review because the local branch is "
            f"not fast-forward ({comp['local_commits_ahead']} local commit(s) not upstream)."
        )
    if false_local_claim and rec == "skip":
        rec = "review"
        notes.append(
            "System check: recommendation changed to review because the AI reason used a "
            "local-change claim that the git facts do not support."
        )
    if false_local_claim:
        notes.append(
            "System check: removed local-change or overwrite claims that the git facts "
            "do not support. Advice was kept."
        )
    if comp["diff_truncated"]:
        om = comp["diff_files_omitted"]
        msg = "System check: the diff was cut at 8,000 characters."
        if om:
            shown = ", ".join(om[:10]) + ("..." if len(om) > 10 else "")
            msg += " No diff was shown for: " + shown + "."
        notes.append(msg)

    parsed["recommendation"] = rec
    parsed["recommendation_text"] = recommendation_text(rec)
    parsed["reason"] = reason_text or "Not stated by the model."
    parsed["conflicts"] = conflicts_text or "Not stated by the model."
    if "notes" in parsed or notes_text:
        parsed["notes"] = notes_text
    parsed["overwritten_files"] = overwritten
    parsed["validation_notes"] = notes
    parsed["parsed_ok"] = bool(parsed_ok)
    return parsed


EDITED_FILES_SYSTEM_PROMPT = (
    "You write a short note for a ComfyUI custom node in a local dashboard. "
    "The note lists the files that the owner edited locally on this computer. "
    "You receive exact file facts: a list of edited files with a status, and a cut "
    "diff of changed files. These are the only files you may mention.\n\n"
    "RULES\n"
    "- Use only the files in the facts list. Do not add, remove, or rename files.\n"
    "- For each file, write one short plain sentence (15 words or less) about what "
    "changed, based only on the diff.\n"
    "- If the diff shows no change for a file (untracked, deleted, or a cut diff), "
    "write only the status, for example \"new file\" or \"deleted\". Do not guess.\n"
    "- Do not invent line numbers, features, or errors.\n\n"
    "REPLY FORMAT\n"
    "Reply ONLY as a JSON object: "
    "{\"files\": [{\"path\": \"<exact path from the facts>\", \"summary\": \"<short plain text>\"}]}."
)


def parse_json_content(content):
    """Parse a JSON object from a model reply (plain or fenced). Return None on failure."""
    txt = (content or "").strip()
    if txt.startswith("```"):
        txt = txt.strip("`").strip()
        if txt.lower().startswith("json"):
            txt = txt[4:].strip()
    try:
        parsed = json.loads(txt)
    except Exception:  # noqa: BLE001
        return None
    return parsed if isinstance(parsed, dict) else None


def apply_edited_files_ai(parsed, facts):
    """Keep AI summaries only for files in the facts. Return path -> summary."""
    out = {}
    if not isinstance(parsed, dict):
        return out
    items = parsed.get("files")
    if not isinstance(items, list):
        return out
    files = (facts or {}).get("files") or []
    known = {_norm_path(f.get("path")): f.get("path") for f in files}
    new_files = {f.get("path") for f in files if f.get("status") == "?"}
    for item in items:
        if not isinstance(item, dict):
            continue
        path = known.get(_norm_path(item.get("path")))
        if not path or path in out or path in new_files:
            continue
        summary = " ".join(str(item.get("summary") or "").split())
        if not summary:
            continue
        if any(_norm_path(p) not in known for p in PATH_TOKEN_RE.findall(summary)):
            continue
        out[path] = summary[:160]
    return out


NEW_FILE_LINES = 10


def edited_file_line(f, summary=""):
    label = str(f.get("label") or "modified")
    if f.get("old_path"):
        label += f" from {f['old_path']}"
    line = f"- {f['path']} ({label})"
    if summary and summary.lower() != label.lower():
        line += f": {summary}"
    return line


def _new_file_entries(files):
    """Return [(note line, file count)] for new files, grouped by top folder."""
    root, groups = [], {}
    for f in files:
        path = str(f.get("path") or "")
        if not path:
            continue
        if "/" in path:
            groups.setdefault(path.split("/", 1)[0] + "/", []).append(path)
        else:
            root.append(path)
    entries = [(f"- {p} (new file)", 1) for p in sorted(root, key=str.lower)]
    for top in sorted(groups, key=str.lower):
        paths = sorted(groups[top], key=str.lower)
        if len(paths) == 1:
            entries.append((f"- {paths[0]} (new file)", 1))
        else:
            entries.append((f"- {top} ({len(paths)} new files)", len(paths)))
    return entries


def build_edited_files_note(facts, summaries=None):
    """Build the note text from the file facts only. AI summaries are optional."""
    limit = checker.LOCAL_NOTE_MAX
    files = (facts or {}).get("files") or []
    total = int((facts or {}).get("total") or len(files))
    summaries = summaries or {}
    skipped = int((facts or {}).get("ignored_new_files") or 0)
    skip_line = ""
    if skipped:
        skip_line = (f"Skipped {skipped} new file{'' if skipped == 1 else 's'} "
                     "that the pack's .comfyignore lists.")
    if not files:
        text = (facts or {}).get("empty_text") or (
            "No manually edited files found. Tracked files match the last commit "
            "and there are no untracked files."
        )
        return (text + ("\n" + skip_line if skip_line else ""))[:limit]
    header = (facts or {}).get("header") or "Edited files (based on git, not committed):"
    entries = []
    for f in files:
        if f.get("status") != "?":
            entries.append((edited_file_line(f, summaries.get(f.get("path"), "")), 1))
    # New files are low priority: group them by folder and keep the note short.
    entries += _new_file_entries([f for f in files if f.get("status") == "?"])[:NEW_FILE_LINES]
    lines = [header]
    used = len(header)
    shown = 0
    for line, count in entries:
        rest_after = total - shown - count
        tail_len = 0
        if rest_after > 0:
            tail_len = len(f"\n... and {rest_after} more file{'' if rest_after == 1 else 's'}.")
        if skip_line:
            tail_len += 1 + len(skip_line)
        if used + 1 + len(line) + tail_len > limit:
            break
        lines.append(line)
        used += 1 + len(line)
        shown += count
    rest = total - shown
    if rest > 0:
        lines.append(f"... and {rest} more file{'' if rest == 1 else 's'}.")
    if skip_line:
        lines.append(skip_line)
    return "\n".join(lines)[:limit]


def edited_files_facts(name):
    """Get edited-file facts for one node: git, or the exact Comfy Registry pack."""
    if not os.path.isfile(checker.LATEST):
        return {"error": "No check data yet. Run Refresh checks first."}
    try:
        with open(checker.LATEST, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:  # noqa: BLE001
        return {"error": f"Cannot read the check data: {exc}"}
    for it in ((data.get("git") or {}).get("items") or []):
        if it.get("name") == name:
            return checker.edited_files(name)
    for it in ((data.get("manual") or {}).get("items") or []):
        if it.get("name") != name:
            continue
        pack = it.get("pack") or {}
        version = str((it.get("local") or {}).get("version") or "")
        if not (it.get("matched") and pack.get("id") and version):
            return {"error": "This folder has no git folder and no matching pack version in ComfyUI Manager. Edited files cannot be listed."}
        return checker.registry_edited_files(name, pack.get("id"), version)
    return {"error": "Node not found in the latest check."}


SAFETY_ISSUE_KEYWORDS = {
    "eval or exec": r"\b(eval|exec)\b|arbitrary code execution",
    "subprocess": r"\bsubprocess\b",
    "os.system": r"\bos\.system\b",
    "pickle load": r"\bpickle\b",
    "torch.load": r"\btorch\.load\b",
    "base64 decode": r"\bbase64\b",
    "raw IP URL": r"\braw IP\b",
}
SAFETY_UNSUPPORTED_VULN_RE = r"\bvulnerab\w+\b|\bCVE-\d+\b"
SAFETY_CLAIM_RE = re.compile(
    r"\b(found|detected|discovered|identified|contains?|has|have|uses?|using|"
    r"may|could|can|risk|risky|unsafe|malicious|dangerous|exploit\w*|"
    r"arbitrary|issue|issues|problem|problems|vulnerab\w+)\b",
    re.IGNORECASE,
)
SAFE_CLAIM_RE = re.compile(
    r"\b(?:is|are|looks?|appears?|seems?)\s+"
    r"(?:completely\s+|totally\s+|very\s+|perfectly\s+)?safe\b",
    re.IGNORECASE,
)
SAFETY_DISCLAIMER_CHECKS = (
    "not proof", "not a proof", "not guarantee", "does not guarantee",
    "isn't proof", "isn't a proof", "never proof",
)


def safety_facts(result):
    """Return system-computed facts for a safety scan result."""
    if not isinstance(result, dict):
        return []
    findings = [f for f in (result.get("static_findings") or []) if isinstance(f, dict)]
    vulns = [v for v in (result.get("dependency_vulnerabilities") or []) if isinstance(v, dict)]
    facts = []
    scanned = result.get("static_files_scanned")
    scanned_txt = (
        f"{scanned} Python file(s)" if isinstance(scanned, int) else "Python files"
    )
    limit_note = ""
    if result.get("time_limit_hit"):
        limit_note += " Stopped at the 8 second time limit."
    if result.get("static_findings_truncated"):
        limit_note += " Stopped at 20 findings."
    facts.append(
        f"Text-pattern scan: {scanned_txt}, {len(findings)} finding(s).{limit_note}"
    )
    for f in findings[:20]:
        text = (
            f"Finding: {f.get('file', '?')}:{f.get('line', '?')} "
            f"[{f.get('issue', '?')}]"
        )
        snippet = str(f.get("snippet") or "").strip()
        if snippet:
            text += f" code: {snippet}"
        facts.append(text)
    total = result.get("packages_total")
    if isinstance(total, int):
        if total == 0:
            facts.append(
                "Dependency check (OSV.dev): no packages found "
                "(no requirements.txt or it is empty)."
            )
        else:
            checked = result.get("packages_checked")
            facts.append(
                f"Dependency check (OSV.dev): {len(vulns)} known vulnerability(ies) "
                f"for {checked if isinstance(checked, int) else 0} of {total} "
                "package(s) in requirements.txt."
            )
            skipped = result.get("packages_skipped")
            if isinstance(skipped, int) and skipped > 0:
                facts.append(f"{skipped} package(s) were not checked (limit is 10).")
            errors = result.get("package_check_errors")
            if isinstance(errors, int) and errors > 0:
                facts.append(
                    f"{errors} dependency query(ies) failed; the check is incomplete."
                )
    for v in vulns[:10]:
        text = f"Vulnerability: {v.get('package', '?')}"
        if v.get("version"):
            text += f" {v.get('version')}"
        text += f" {v.get('id', '?')}"
        summary = str(v.get("summary") or "").strip()
        if summary:
            text += f" - {summary}"
        facts.append(text)
    if result.get("status") == "ok":
        facts.append("Verdict: no pattern match and no known dependency vulnerability.")
    elif result.get("status") == "incomplete":
        facts.append("Verdict: scan incomplete. Some files or packages were not checked.")
    return facts


def strip_unsupported_safety_claims(text, result):
    """Remove clauses that claim issues not present in the scan result.

    Return (text, removed_issue_claims, removed_safe_claims).
    """
    text = str(text or "")
    if not text.strip():
        return text, False, False
    result = result if isinstance(result, dict) else {}
    findings = [f for f in (result.get("static_findings") or []) if isinstance(f, dict)]
    vulns = result.get("dependency_vulnerabilities") or []
    present = {str(f.get("issue") or "") for f in findings}
    unsupported = [
        pat for label, pat in SAFETY_ISSUE_KEYWORDS.items() if label not in present
    ]
    if not vulns:
        unsupported.append(SAFETY_UNSUPPORTED_VULN_RE)
    parts = re.split(
        r"([.!?;]+(?:\s+|$)|,\s*(?=(?:but|however|yet|so|therefore|thus)\b))",
        text,
        flags=re.IGNORECASE,
    )
    removed_issue = False
    removed_safe = False
    kept = []
    for i in range(0, len(parts), 2):
        clause = parts[i].strip()
        sep = parts[i + 1].strip() if i + 1 < len(parts) else ""
        if not clause:
            continue
        bad_issue = False
        bad_safe = bool(SAFE_CLAIM_RE.search(clause)) and not re.search(
            r"\b(?:do\s+not|don't|never|avoid)\s+(?:say|claim|assume|state|call|treat)\b",
            clause,
            re.IGNORECASE,
        )
        # Keep advice such as "Use subprocess with shell=False" unless the
        # clause also states a false fact such as "subprocess is dangerous".
        if is_advice_clause(clause) and not SAFETY_FALSE_FACT_RE.search(clause):
            bad_issue = False
        else:
            for pat in unsupported:
                for m in re.finditer(pat, clause, re.IGNORECASE):
                    before = clause[max(0, m.start() - 30):m.start()]
                    before = re.split(r"\b(?:but|however|yet|while|although)\b", before, flags=re.IGNORECASE)[-1]
                    if NEGATION_RE.search(before):
                        continue
                    if SAFETY_CLAIM_RE.search(clause):
                        bad_issue = True
                        break
                if bad_issue:
                    break
        if bad_issue or bad_safe:
            removed_issue = removed_issue or bad_issue
            removed_safe = removed_safe or bad_safe
            continue
        kept.append(clause + sep)
    out = " ".join(kept).strip()
    if removed_issue or removed_safe:
        out = re.sub(r"[,;]\s*$", "", out)
    return out, removed_issue, removed_safe


def apply_safety_facts(result, review):
    """Make AI safety feedback agree with the scan facts."""
    result = result if isinstance(result, dict) else {}
    findings = [f for f in (result.get("static_findings") or []) if isinstance(f, dict)]
    vulns = result.get("dependency_vulnerabilities") or []
    text, removed_issue, removed_safe = strip_unsupported_safety_claims(review, result)
    notes = []
    if removed_issue:
        if not findings and not vulns:
            notes.append(
                "System check: the scan found no pattern match and no known "
                "dependency vulnerability."
            )
        else:
            notes.append(
                "System check: the AI text claimed issues that the scan did not "
                "report. Those claims were removed."
            )
    if removed_safe:
        notes.append(
            "System check: a basic pattern scan cannot prove that a node is safe."
        )
    if not result.get("complete", True) and (findings or vulns or result.get("status") == "incomplete"):
        notes.append(
            "System check: the scan did not cover every file or package, "
            "so this result is incomplete."
        )
    low = text.lower()
    if not any(s in low for s in SAFETY_DISCLAIMER_CHECKS):
        notes.append("Note: this scan is basic. It is not proof that the node is safe.")
    for note in notes:
        text = append_note(text, note)
    text = text.strip()
    if not text:
        text = "The AI text made claims that the scan did not support. See the system facts."
    return text


def ai_system_prompt(cfg, node_name=None):
    parts = [
        "You are an assistant for the ComfyUI custom-node update dashboard.",
        f"Dashboard version: {checker.APP_VERSION}.",
        f"ComfyUI data folder: {effective_data_dir(cfg)}.",
        f"Custom nodes folder: {checker.CUSTOM}.",
    ]
    if node_name:
        parts.append(f"Node: {node_name}")
    return "\n".join(parts)


class Handler(BaseHTTPRequestHandler):
    server_version = "NodeCheck/1.0"

    def log_message(self, fmt, *args):  # noqa: A003
        print(f"[{self.log_date_time_string()}] {fmt % args}", flush=True)

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self.send_error(404, "Not found")
            return
        ext = os.path.splitext(path)[1].lower()
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPES.get(ext, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/") and SERVER_STATE["stopped"] and path not in STOPPED_API_ALLOWED:
            self.send_json({"error": "The dashboard server is stopped. Click Start server in the page.", "stopped": True}, status=503)
            return
        if path in ("/", "/index.html"):
            self.send_file(os.path.join(STATIC, "index.html"))
        elif path.startswith("/static/"):
            name = os.path.basename(path[len("/static/"):])
            if not name or name.startswith("."):
                self.send_error(404, "Not found")
                return
            self.send_file(os.path.join(STATIC, name))
        elif path == "/api/data":
            if not has_data():
                self.send_json({"empty": True})
                return
            try:
                with open(checker.LATEST, encoding="utf-8") as f:
                    data = json.load(f)
                self.send_json(data)
            except Exception as exc:  # noqa: BLE001
                self.send_json({"empty": True, "error": str(exc)}, status=500)
        elif path == "/api/status":
            snap = run_snapshot()
            snap["has_data"] = has_data()
            snap["version"] = checker.APP_VERSION
            snap["stopped"] = SERVER_STATE["stopped"]
            self.send_json(snap)
        elif path == "/api/settings":
            self.send_json(settings_payload())
        elif path == "/api/settings/detect":
            self.send_json(detect_payload())
        elif path == "/api/local":
            cfg = checker.load_config()
            self.send_json(local_payload(cfg))
        elif path == "/api/history":
            self.send_json(checker.summarize_history(checker.load_history()))
        elif path == "/api/safety/status":
            cleanup_jobs(SAFETY_JOBS)
            from urllib.parse import parse_qs, urlparse
            qs = parse_qs(urlparse(self.path).query)
            job_id = (qs.get("job") or [""])[0]
            job = SAFETY_JOBS.get(job_id)
            if not job:
                self.send_json({"error": "Job not found."}, status=404)
                return
            status = job.get("status", "running")
            data = {
                "status": status,
                "progress": job.get("progress", 0),
                "review": job.get("review"),
                "facts": safety_facts(job.get("result")),
                "result": job.get("result"),
                "error": job.get("error"),
            }
            if status in ("done", "cancelled", "error", "cancelling") and status != "cancelling":
                SAFETY_JOBS.pop(job_id, None)
            self.send_json(data)
        elif path == "/api/safety/tools/status":
            cleanup_jobs(SAFETY_TOOL_JOBS)
            from urllib.parse import parse_qs, urlparse
            qs = parse_qs(urlparse(self.path).query)
            job_id = (qs.get("job") or [""])[0]
            job = SAFETY_TOOL_JOBS.get(job_id)
            if not job:
                self.send_json({"error": "Job not found."}, status=404)
                return
            status = job.get("status", "running")
            data = {
                "status": status,
                "progress": job.get("progress", 0),
                "output": job.get("output"),
                "error": job.get("error"),
            }
            if status in ("done", "cancelled", "error"):
                SAFETY_TOOL_JOBS.pop(job_id, None)
            self.send_json(data)
        else:
            self.send_error(404, "Not found")

    def read_json_body(self, max_length=10000):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > max_length:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:  # noqa: BLE001
            return None

    def do_POST(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path.startswith("/api/") and SERVER_STATE["stopped"] and path not in STOPPED_API_ALLOWED:
            self.send_json({"error": "The dashboard server is stopped. Click Start server in the page.", "stopped": True}, status=503)
            return
        if path == "/api/refresh":
            started = start_refresh()
            snap = run_snapshot()
            snap["started"] = started
            snap["has_data"] = has_data()
            self.send_json(snap, status=202 if started else 200)
        elif path == "/api/settings":
            self.save_settings()
        elif path == "/api/local":
            self.save_local()
        elif path == "/api/settings/validate":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            info = folder_info(body.get("data_dir"))
            if not info["path"]:
                self.send_json({"error": "Enter the ComfyUI folder."}, status=400)
                return
            self.send_json(info)
        elif path == "/api/settings/validate-port":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            try:
                port = int(body.get("port"))
            except (TypeError, ValueError):
                self.send_json({"error": "Port must be a number."}, status=400)
                return
            if not 1 <= port <= 65535:
                self.send_json({"error": "Port must be between 1 and 65535."}, status=400)
                return
            self.send_json({"port": port, "alive": probe_comfy(port)})
        elif path == "/api/open-folder":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            checker.set_data_dir(checker.load_config()["data_dir"])
            folder = str(body.get("path") or "").strip()
            if not folder:
                self.send_json({"error": "Folder path is required."}, status=400)
                return
            folder = os.path.normpath(os.path.abspath(os.path.expanduser(folder)))
            custom = os.path.normpath(os.path.abspath(checker.CUSTOM))
            # Only allow folders that live under custom_nodes.
            if os.path.normcase(os.path.commonpath([custom, folder])) != os.path.normcase(custom):
                self.send_json({"error": "Folder is not under custom_nodes."}, status=400)
                return
            if not os.path.isdir(folder):
                self.send_json({"error": "Folder not found."}, status=400)
                return
            if sys.platform == "win32":
                os.startfile(folder)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
            self.send_json({"opened": folder})
        elif path == "/api/update":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            name = str(body.get("name") or "").strip()
            if not name or "/" in name or "\\" in name or ".." in name or "\x00" in name:
                self.send_json({"error": "Invalid node name."}, status=400)
                return
            if len(name) > 200:
                self.send_json({"error": "Node name is too long."}, status=400)
                return
            checker.set_data_dir(checker.load_config()["data_dir"])
            custom = os.path.normpath(os.path.abspath(checker.CUSTOM))
            node_path = os.path.normpath(os.path.abspath(os.path.join(custom, name)))
            # Safety: must be a real directory strictly under custom_nodes.
            if os.path.normcase(os.path.commonpath([custom, node_path])) != os.path.normcase(custom):
                self.send_json({"error": "Node path is not under custom_nodes."}, status=400)
                return
            git_dir = os.path.join(node_path, ".git")
            if not os.path.isdir(node_path) or not os.path.isdir(git_dir):
                self.send_json({"error": "Not a git node folder."}, status=400)
                return
            if '"' in node_path:
                self.send_json({"error": "Unsafe path."}, status=400)
                return
            if sys.platform == "win32":
                subprocess.Popen(
                    ["cmd", "/k", "git fetch --verbose && (git merge --ff-only --verbose @{u} || (git status --porcelain | findstr /R \".\" >nul && (echo Working tree has local changes. Update aborted. Commit or stash first.) || (git reset --hard @{u})))"],
                    cwd=node_path,
                    creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
                )
            elif sys.platform == "darwin":
                script = 'tell application "Terminal" to do script "git -C \'' + node_path + '\' pull --ff-only --verbose"'
                subprocess.Popen(["osascript", "-e", script])
            else:
                subprocess.Popen(["x-terminal-emulator", "-e", "git -C '" + node_path + "' pull --ff-only --verbose"])
            self.send_json({"started": name, "path": node_path})
        elif path == "/api/shutdown":
            # Pause the dashboard. The listener stays up so the page can click Start.
            SERVER_STATE["stopped"] = True
            self.send_json({"stopped": True})
        elif path == "/api/start":
            SERVER_STATE["stopped"] = False
            self.send_json({"started": True, "stopped": False})
        elif path == "/api/ai/models":
            body = self.read_json_body()
            cfg = checker.load_config()
            checker.set_data_dir(cfg["data_dir"])
            ai = dict(cfg.get("ai") or {})
            if isinstance(body, dict):
                if "enabled" in body:
                    ai["enabled"] = bool(body.get("enabled"))
                if body.get("base_url"):
                    ai["base_url"] = str(body.get("base_url")).strip()
                if body.get("api_key"):
                    ai["api_key"] = body.get("api_key")
            cfg["ai"] = ai
            if not ai.get("enabled") or not ai.get("base_url"):
                self.send_json({"ok": False, "error": "AI is not configured."}, status=400)
                return
            models, err = list_models(cfg)
            if err:
                self.send_json({"ok": False, "error": err}, status=400)
            else:
                self.send_json({"ok": True, "models": models})
        elif path == "/api/ai/test":
            cfg = checker.load_config()
            checker.set_data_dir(cfg["data_dir"])
            if not (cfg.get("ai") or {}).get("enabled") or not (cfg.get("ai") or {}).get("base_url"):
                self.send_json({"ok": False, "error": "AI is not configured."}, status=400)
                return
            content, err = call_llm(cfg, [{"role": "user", "content": "Reply with the single word: ok"}])
            if err:
                self.send_json({"ok": False, "error": err}, status=400)
            else:
                self.send_json({"ok": True, "reply": (content or "").strip()[:200]})
        elif path == "/api/ai/review":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            name = str(body.get("name") or "").strip()
            if not name:
                self.send_json({"error": "Node name is required."}, status=400)
                return
            cfg = checker.load_config()
            checker.set_data_dir(cfg["data_dir"])
            ai = cfg.get("ai") or {}
            if not ai.get("enabled") or not ai.get("base_url"):
                self.send_json({"error": "AI is not configured."}, status=400)
                return
            try:
                ctx = checker.review_context(name)
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": f"Review failed: {type(exc).__name__}: {exc}"}, status=400)
                return
            if ctx.get("error"):
                self.send_json({"error": ctx["error"]}, status=400)
                return
            system = REVIEW_SYSTEM_PROMPT
            facts = review_facts(ctx)
            ctx_for_model = truncate_review_context(ctx)
            ctx_for_model["computed_facts"] = review_computed(ctx)
            user = (
                f"Node: {name}\n\nSystem facts (from git):\n"
                + "\n".join(f"- {f}" for f in facts)
                + "\n\nNode update context (JSON):\n" + json.dumps(ctx_for_model)
                + "\n\nTask: review the incoming upstream update. Base local-change statements "
                "only on dirty_files, untracked_files, local_diff and computed_facts. "
                "Reply as JSON only."
            )
            content, err = call_llm(cfg, [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ], json_mode=True)
            if err:
                self.send_json({"error": err}, status=400)
                return
            parsed = parse_json_content(content)
            parsed_ok = isinstance(parsed, dict)
            parsed = apply_review_facts(
                parsed if parsed_ok else {}, ctx, parsed_ok=parsed_ok
            )
            self.send_json({
                "review": parsed,
                "raw": content,
                "context": ctx,
                "facts": facts,
                "parsed_ok": parsed_ok,
                "model_input": {"messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ]},
            })
        elif path == "/api/ai/edited-files":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            name = str(body.get("name") or "").strip()
            if not name:
                self.send_json({"error": "Node name is required."}, status=400)
                return
            cfg = checker.load_config()
            checker.set_data_dir(cfg["data_dir"])
            ai = cfg.get("ai") or {}
            try:
                facts = edited_files_facts(name)
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": f"Edited files failed: {type(exc).__name__}: {exc}"}, status=400)
                return
            if facts.get("error"):
                self.send_json({"error": facts["error"]}, status=400)
                return
            warning = ""
            summaries = {}
            ai_used = False
            # Only ask the AI when there is a diff to describe.
            if facts["total"] > 0 and facts.get("diff"):
                if not ai.get("enabled") or not ai.get("base_url"):
                    warning = "AI is not configured, so the list has no AI descriptions."
                else:
                    fact_lines = [f"Total edited files: {facts['total']}."]
                    for f in facts["files"]:
                        label = str(f.get("label") or "modified")
                        if f.get("old_path"):
                            label += f" (old path: {f['old_path']})"
                        fact_lines.append(f"- {f['path']} [{label}]")
                    if facts.get("truncated"):
                        fact_lines.append(f"Only the first {len(facts['files'])} files are listed.")
                    fact_lines.append("Local diff of changed files:")
                    fact_lines.append(facts["diff"])
                    if facts.get("diff_truncated"):
                        fact_lines.append("The local diff was cut at 4,000 characters.")
                    user = (
                        f"Node: {name}\n\nFile facts (edited files):\n" + "\n".join(fact_lines)
                        + "\n\nTask: write one short summary for each edited file. Reply as JSON only."
                    )
                    content, err = call_llm(cfg, [
                        {"role": "system", "content": EDITED_FILES_SYSTEM_PROMPT},
                        {"role": "user", "content": user},
                    ], json_mode=True)
                    if err:
                        warning = "The AI assistant failed: " + err + " The list uses file facts only."
                    else:
                        parsed = parse_json_content(content)
                        if parsed is None:
                            warning = "The AI reply was not valid JSON. The list uses file facts only."
                        else:
                            summaries = apply_edited_files_ai(parsed, facts)
                            ai_used = True
            note = build_edited_files_note(facts, summaries)
            self.send_json({
                "note": note,
                "files": facts["files"],
                "total": facts["total"],
                "truncated": facts["truncated"],
                "ai_used": ai_used,
                "warning": warning,
            })
        elif path == "/api/safety/start":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            name = str(body.get("name") or "").strip()
            if not name:
                self.send_json({"error": "Node name is required."}, status=400)
                return
            cfg = checker.load_config()
            checker.set_data_dir(cfg["data_dir"])
            ai = cfg.get("ai") or {}
            if not ai.get("enabled") or not ai.get("base_url"):
                self.send_json({"error": "AI is not configured."}, status=400)
                return
            cleanup_jobs(SAFETY_JOBS)
            job_id = uuid.uuid4().hex
            job = {"status": "running", "progress": 0, "cancel": False, "review": None, "result": None, "error": None, "created_at": time.time(), "finished_at": None}
            SAFETY_JOBS[job_id] = job

            def worker():
                try:
                    result = checker.safety_check(name, job=job)
                    if result.get("error"):
                        job["status"] = "error"
                        job["error"] = result["error"]
                        job["progress"] = 100
                        return
                    if job.get("cancel"):
                        job["status"] = "cancelled"
                        job["progress"] = 100
                        return
                    job["progress"] = 90
                    system = (
                        "You are a security reviewer for a ComfyUI custom node. "
                        "You receive the result of a basic automated scan, not a full audit. "
                        "The scan does two things only: (1) a text-pattern search over "
                        "Python files for a few risky-looking patterns, and (2) an OSV.dev "
                        "lookup for packages in requirements.txt. "
                        "Use only the facts in the scan result. Do not invent files, line "
                        "numbers, packages, vulnerabilities, or code behaviour. "
                        "Each static finding has a 'snippet' with the real code line. "
                        "The 'issue' label is a rough text match, not proof of a problem. "
                        "Judge whether a finding is a likely false positive only from its "
                        "snippet. Call a finding risky only if the snippet shows why. "
                        "If the scan has no findings, do not say that issues exist. "
                        "If the scan is incomplete, say that some files or packages were "
                        "not checked. Never say the node is safe. "
                        "State clearly that the scan is basic and not proof of safety. "
                        "Keep the reply short: what the scan reported, which findings "
                        "look like false positives and why, and what to do next."
                    )
                    facts = safety_facts(result)
                    user = (
                        f"Node: {name}\nSystem facts:\n" + "\n".join(facts)
                        + "\n\nSafety scan result (JSON):\n" + json.dumps(result)
                    )
                    content, err = call_llm(cfg, [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ], job=job)
                    if job.get("cancel"):
                        job["status"] = "cancelled"
                        job["progress"] = 100
                        return
                    if err:
                        job["review"] = "AI review failed: " + err
                    else:
                        job["review"] = apply_safety_facts(result, content)
                    job["result"] = result
                    job["status"] = "done"
                    job["progress"] = 100
                except Exception as exc:  # noqa: BLE001
                    job["status"] = "error"
                    job["error"] = f"{type(exc).__name__}: {exc}"
                    job["progress"] = 100
                finally:
                    job["finished_at"] = time.time()

            threading.Thread(target=worker, daemon=True).start()
            self.send_json({"job": job_id})
        elif path == "/api/safety/cancel":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            job_id = str(body.get("job") or "").strip()
            job = SAFETY_JOBS.get(job_id)
            if not job:
                self.send_json({"error": "Job not found."}, status=404)
                return
            job["cancel"] = True
            if job.get("status") == "running":
                job["status"] = "cancelling"
            self.send_json({"ok": True})
        elif path == "/api/safety/tools/start":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            name = str(body.get("name") or "").strip()
            if not name:
                self.send_json({"error": "Node name is required."}, status=400)
                return
            cfg = checker.load_config()
            checker.set_data_dir(cfg["data_dir"])
            cleanup_jobs(SAFETY_TOOL_JOBS)
            job_id = uuid.uuid4().hex
            job = {"status": "running", "progress": 0, "cancel": False, "output": None, "error": None, "created_at": time.time(), "finished_at": None}
            SAFETY_TOOL_JOBS[job_id] = job

            def worker():
                try:
                    result = checker.run_safety_tools(name, job=job)
                    if result.get("error"):
                        job["status"] = "error"
                        job["error"] = result["error"]
                    elif job.get("cancel") or "Cancelled." in (result.get("output") or ""):
                        job["status"] = "cancelled"
                        job["output"] = result.get("output")
                    else:
                        job["output"] = result.get("output")
                        job["status"] = "done"
                    job["progress"] = 100
                except Exception as exc:  # noqa: BLE001
                    job["status"] = "error"
                    job["error"] = f"{type(exc).__name__}: {exc}"
                    job["progress"] = 100
                finally:
                    job["finished_at"] = time.time()

            threading.Thread(target=worker, daemon=True).start()
            self.send_json({"job": job_id})
        elif path == "/api/safety/tools/cancel":
            body = self.read_json_body()
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            job_id = str(body.get("job") or "").strip()
            job = SAFETY_TOOL_JOBS.get(job_id)
            if not job:
                self.send_json({"error": "Job not found."}, status=404)
                return
            job["cancel"] = True
            if job.get("status") == "running":
                job["status"] = "cancelling"
            self.send_json({"ok": True})
        elif path == "/api/ai/chat":
            body = self.read_json_body(max_length=2_000_000)
            if not isinstance(body, dict):
                self.send_json({"error": "Bad request body."}, status=400)
                return
            messages = body.get("messages")
            if not isinstance(messages, list):
                self.send_json({"error": "messages must be a list."}, status=400)
                return
            cfg = checker.load_config()
            checker.set_data_dir(cfg["data_dir"])
            if not (cfg.get("ai") or {}).get("enabled") or not (cfg.get("ai") or {}).get("base_url"):
                self.send_json({"error": "AI is not configured."}, status=400)
                return
            system = ai_system_prompt(cfg, body.get("node"))
            full = [{"role": "system", "content": system}] + messages
            content, err = call_llm(cfg, full)
            if err:
                self.send_json({"error": err}, status=400)
                return
            self.send_json({"reply": content})
        else:
            self.send_error(404, "Not found")

    def save_local(self):
        # Notes for many folders can be larger than the default 10 KB limit.
        body = self.read_json_body(max_length=1_000_000)
        if not isinstance(body, dict):
            self.send_json({"error": "Bad request body."}, status=400)
            return
        cfg = checker.save_local_config(body)
        self.send_json(local_payload(cfg))

    def save_settings(self):
        body = self.read_json_body()
        if not isinstance(body, dict):
            self.send_json({"error": "Bad request body."}, status=400)
            return
        errors = []
        info = folder_info(body.get("data_dir"))
        data_dir = info["path"]
        if not data_dir:
            errors.append("Enter the ComfyUI folder.")
        elif not info["ok"]:
            errors.append("custom_nodes was not found in that folder.")
        ports = {}
        for key, label in (("port", "Dashboard port"), ("comfyui_port", "ComfyUI port")):
            try:
                value = int(body.get(key))
            except (TypeError, ValueError):
                errors.append(f"{label} must be a number.")
                continue
            if not 1 <= value <= 65535:
                errors.append(f"{label} must be between 1 and 65535.")
                continue
            ports[key] = value
        if len(ports) == 2 and ports["port"] == ports["comfyui_port"]:
            errors.append("The dashboard port and the ComfyUI port must be different.")
        if errors:
            self.send_json({"error": " ".join(errors)}, status=400)
            return

        with checker.CONFIG_LOCK:
            cfg = checker.load_config()
            before = effective_data_dir(cfg)
            cfg.update(data_dir=data_dir, port=ports["port"], comfyui_port=ports["comfyui_port"])
            # AI settings (optional).
            body_ai = body.get("ai")
            if isinstance(body_ai, dict):
                ai = cfg.setdefault("ai", {})
                if isinstance(body_ai.get("enabled"), bool):
                    ai["enabled"] = body_ai["enabled"]
                for k in ("base_url", "model", "endpoint_type", "preset"):
                    if isinstance(body_ai.get(k), str):
                        ai[k] = body_ai[k].strip()
                if isinstance(body_ai.get("temperature"), (int, float)):
                    v = float(body_ai["temperature"])
                    if 0 <= v <= 2:
                        ai["temperature"] = v
                if isinstance(body_ai.get("max_tokens"), int):
                    v = int(body_ai["max_tokens"])
                    if 64 <= v <= 8192:
                        ai["max_tokens"] = v
                # API key: update only if a new non-empty value is given; clear if requested.
                if body_ai.get("clear_key"):
                    ai["api_key"] = ""
                elif isinstance(body_ai.get("api_key"), str) and body_ai["api_key"].strip():
                    ai["api_key"] = body_ai["api_key"].strip()
            checker.save_config(cfg)
            after = effective_data_dir(cfg)
        data_changed = os.path.normcase(before) != os.path.normcase(after)
        running_port = self.server.server_address[1]
        self.send_json({
            "saved": True,
            "data_changed": data_changed,
            "restart_required": ports["port"] != running_port,
            "settings": settings_payload(),
        })


def main():
    parser = argparse.ArgumentParser(description="ComfyUI node update dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=None,
                        help="Server port. Default: the port in config.json (8765).")
    parser.add_argument("--no-open", action="store_true",
                        help="Do not open the browser on start.")
    args = parser.parse_args()
    port = args.port or checker.load_config()["port"]

    ThreadingHTTPServer.allow_reuse_address = True
    url = f"http://{args.host}:{port}"
    # Windows lets a second socket bind the same port when reuse_address is on.
    # Check first: if this dashboard already runs, only open the page and stop.
    if probe_dashboard(args.host, port):
        print(f"Node update dashboard already runs: {url}", flush=True)
        if not args.no_open:
            webbrowser.open(url)
        return
    try:
        httpd = ThreadingHTTPServer((args.host, port), Handler)
    except OSError:
        # The port is in use by another program.
        raise
    global HTTPD
    HTTPD = httpd
    print(f"Node update dashboard: {url}", flush=True)
    print(f"Serving static files from {STATIC}", flush=True)
    if not args.no_open:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping.", flush=True)
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
