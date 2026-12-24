"""Model calls: cached, resumable and paced.

A model id that starts with `claude:` is asked through the Claude Code command line (`claude -p`) without
tools, settings or memory, in an empty folder. Every other id goes to the OpenAI-compatible endpoint in
STUDY_BASE_URL with the key in STUDY_API_KEY.

A finished call is one JSON line, keyed by the hash of model, messages, parameters and repetition, so a
rerun only fills gaps. All processes of the study share one pace and one small set of slots through locked
files, because the endpoint also serves other work.
"""

from __future__ import annotations

import concurrent.futures as cf
import contextlib
import fcntl
import hashlib
import http.client
import json
import os
import random
import shutil
import subprocess
import tempfile
import threading
import time
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(os.environ.get("STUDY_DATA", Path(__file__).resolve().parent / ".data"))
SLOTS = {"endpoint": int(os.environ.get("STUDY_SLOTS", 3)), "claude": int(os.environ.get("STUDY_CLAUDE_SLOTS", 12))}
PER_MINUTE = {"endpoint": 42, "claude": 200}
SYSTEM = "You are a careful software engineer."
FATAL = (400, 401, 403, 404, 422)


def pool_of(model: str) -> str:
    return "claude" if model.startswith("claude:") else "endpoint"


# ---- pace and slots, shared between processes ----------------------------------------------------------


def _update(pool: str, change) -> float:
    """Change the time of the next allowed call under a lock. Returns the time this caller may start."""
    folder = DATA / "pace"
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / f"{pool}.json", "a+") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        text = f.read()
        start, following = change(json.loads(text)["next"] if text else 0.0)
        f.seek(0)
        f.truncate()
        f.write(json.dumps({"next": following}))
        f.flush()
    return start


def wait_turn(pool: str) -> None:
    gap = 60.0 / PER_MINUTE[pool]

    def change(following: float) -> tuple[float, float]:
        start = max(time.time(), following)
        return start, start + gap

    time.sleep(max(0.0, _update(pool, change) - time.time()))


def back_off(pool: str, seconds: float) -> None:
    _update(pool, lambda following: (0.0, max(following, time.time() + seconds)))


@contextlib.contextmanager
def slot(pool: str):
    """Hold one slot while a call is open. The lock dies with the process, so a kill cannot leak a slot."""
    folder = DATA / "pace"
    folder.mkdir(parents=True, exist_ok=True)
    while True:
        for i in random.sample(range(SLOTS[pool]), SLOTS[pool]):
            f = open(folder / f"{pool}{i}.lock", "a+")
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                f.close()
                continue
            try:
                yield
            finally:
                f.close()
            return
        time.sleep(0.15 + random.random() * 0.35)


# ---- the two ways to ask -------------------------------------------------------------------------------

_idle: list[tuple[http.client.HTTPConnection, float]] = []
_idle_lock = threading.Lock()


def _post(path: str, body: bytes, timeout: float) -> tuple[int, dict, bytes]:
    """POST over a kept-alive connection. One that the server closed while it was idle is replaced."""
    base = os.environ["STUDY_BASE_URL"].rstrip("/")
    scheme, host = base.split("://")
    head = {
        "Authorization": "Bearer " + os.environ["STUDY_API_KEY"],
        "Content-Type": "application/json",
        "User-Agent": "research-client/1",
    }
    while True:
        with _idle_lock:
            conn, at = _idle.pop() if _idle else (None, 0.0)
        if conn and time.time() - at > 45:
            conn.close()
            continue
        reused = conn is not None
        if conn is None:
            conn = (http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection)(host, timeout=timeout)
        try:
            if reused:
                conn.sock.settimeout(timeout)
            conn.request("POST", path, body=body, headers=head)
            reply = conn.getresponse()
            data = reply.read()
        except (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError):
            conn.close()
            if reused:
                continue
            raise
        except BaseException:
            conn.close()
            raise
        if reply.will_close:
            conn.close()
        else:
            with _idle_lock:
                _idle.append((conn, time.time()))
        return reply.status, {k.lower(): v for k, v in reply.headers.items()}, data


def ask_endpoint(model: str, messages: list[dict], timeout: float, params: dict) -> dict:
    body = json.dumps({"model": model, "messages": messages, **{k: v for k, v in params.items() if k != "effort"}}).encode()
    status, head, data = _post("/v1/chat/completions", body, timeout)
    if status != 200:
        return {"error": data[:400].decode("utf8", "replace"), "status": status}
    reply = json.loads(data)
    choice = (reply.get("choices") or [{}])[0]
    usage = reply.get("usage") or {}
    return {
        "text": (choice.get("message") or {}).get("content") or "",
        "finish": choice.get("finish_reason"),
        "served": head.get("x-multillm-model") or reply.get("model"),
        "usage": {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens")},
        "cost": None,
    }


def as_prompt(messages: list[dict]) -> tuple[str, str]:
    """The system prompt and the one text that the command line takes. A single message stays as it is, and a longer
    conversation keeps its order and its roles."""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system") or SYSTEM
    turns = [m for m in messages if m["role"] != "system"]
    if len(turns) == 1:
        return system, turns[0]["content"]
    names = {"user": "User", "assistant": "You"}
    return system, "This is the conversation so far. Write your next reply.\n\n" + "\n\n".join(f"{names[m['role']]}:\n{m['content']}" for m in turns)


def ask_claude(model: str, messages: list[dict], timeout: float, params: dict) -> dict:
    keep = ("HOME", "PATH", "LANG", "USER", "TMPDIR", "CLAUDE_CONFIG_DIR", "ANTHROPIC_BASE_URL", "ANTHROPIC_AUTH_TOKEN")
    system, prompt = as_prompt(messages)
    command = [
        "claude", "-p", "--model", model.split(":", 1)[1], "--effort", params.get("effort", "medium"),
        "--setting-sources", "", "--strict-mcp-config", "--tools", "", "--system-prompt", system,
        "--output-format", "json", "--no-session-persistence",
    ]  # fmt: skip
    folder = tempfile.mkdtemp(prefix="ask-")
    try:
        done = subprocess.run(
            command,
            input=prompt.encode(),
            capture_output=True,
            timeout=timeout,
            cwd=folder,
            env={k: os.environ[k] for k in keep if k in os.environ},
        )
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    try:
        reply = json.loads(done.stdout)
    except json.JSONDecodeError:
        return {"error": (done.stderr or done.stdout).decode("utf8", "replace")[-300:], "status": None}
    if reply.get("is_error") or not reply.get("result"):
        return {"error": str(reply.get("result"))[:300], "status": reply.get("api_error_status")}
    usage = reply["usage"]
    cached = (usage.get("cache_read_input_tokens") or 0) + (usage.get("cache_creation_input_tokens") or 0)
    return {
        "text": reply["result"],
        "finish": reply.get("stop_reason"),
        "served": next(iter(reply.get("modelUsage") or {}), None),
        "usage": {"prompt_tokens": usage["input_tokens"] + cached, "completion_tokens": usage["output_tokens"]},
        "cost": reply.get("total_cost_usd"),
    }


def ask(model: str, messages: list[dict], timeout: float, params: dict) -> dict:
    """One call. The record has `text`, or `error` with an HTTP `status` when there is one."""
    started = time.time()
    try:
        record = (ask_claude if pool_of(model) == "claude" else ask_endpoint)(model, messages, timeout, params)
    except subprocess.TimeoutExpired:
        record = {"error": "timeout", "status": None}
    except Exception as e:  # a dropped connection or a broken reply is tried again
        record = {"error": repr(e)[:300], "status": None}
    return {**record, "s": round(time.time() - started, 1)}


# ---- the cache and the batch runner --------------------------------------------------------------------


def key_of(model: str, messages: list[dict], params: dict, rep: int) -> str:
    text = json.dumps([model, messages, params, rep], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()[:24]


class Store:
    """Finished calls, one JSON line each."""

    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.Lock()
        self.records: dict[str, dict] = {}
        self.before = ""  # a line break when a kill tore the last line, so that the next record does not join it
        if path.exists():
            for line in path.open(errors="replace"):  # a kill can also cut a letter in half
                self.before = "" if line.endswith("\n") else "\n"
                with contextlib.suppress(json.JSONDecodeError):
                    record = json.loads(line)
                    self.records[record["key"]] = record
        self.file = path.open("a")

    def put(self, record: dict) -> None:
        with self.lock:
            self.records[record["key"]] = record
            self.file.write(self.before + json.dumps(record, ensure_ascii=False) + "\n")
            self.file.flush()
            self.before = ""


def job(model: str, prompt: str | list[dict], params: dict, rep: int, **meta) -> dict:
    messages = [{"role": "user", "content": prompt}] if isinstance(prompt, str) else prompt
    return {"key": key_of(model, messages, params, rep), "model": model, "messages": messages, "params": params, "rep": rep, "meta": meta}


def run(jobs: list[dict], store: Store, per_model: int = 12, timeout: float = 150, tries: int = 7, quiet: bool = False) -> None:
    """Ask every job that the store does not hold yet. A call that never answers stays out of the store."""
    todo = list({j["key"]: j for j in jobs if j["key"] not in store.records}.values())
    limit = defaultdict(lambda: threading.Semaphore(per_model))
    failures: Counter = Counter()
    started = last = time.time()
    finished = 0

    def one(j: dict) -> None:
        nonlocal finished, last
        pool = pool_of(j["model"])
        for attempt in range(tries):
            with limit[j["model"]], slot(pool):
                wait_turn(pool)
                r = ask(j["model"], j["messages"], timeout, j["params"])
            if (r.get("text") or "").strip():
                store.put({**{k: j[k] for k in ("key", "model", "rep", "meta")}, **r, "try": attempt})
                finished += 1
                break
            status = r.get("status")
            failures[j["model"], str(status), str(r.get("error") or f"empty reply, {r.get('finish')}")[:90]] += 1
            if status == 429:
                back_off(pool, 15)
            if status in FATAL:
                break
            time.sleep(min(30, 2 * 2**attempt) * (0.5 + random.random()))
        if not quiet and time.time() - last > 20:
            last = time.time()
            print(f"  {finished}/{len(todo)} done, {last - started:.0f}s", flush=True)

    with cf.ThreadPoolExecutor(max(1, per_model * len({j["model"] for j in todo}))) as pool:
        list(pool.map(one, todo))
    if not quiet:
        print(f"{len(jobs)} calls, {len(todo)} new, {finished} finished, {time.time() - started:.0f}s", flush=True)
        for what, n in failures.most_common(12):
            print("  tried again or failed", n, what)
