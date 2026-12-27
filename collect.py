"""Reads local Claude Code, Codex and OpenCode logs and keeps daily totals in data/history.json.

Only daily numbers per model leave this machine: no prompts, paths or project names.
The tools delete old logs, so each day keeps the highest total ever seen.
"""
import collections, datetime as dt, glob, json, os, sqlite3, subprocess
from concurrent.futures import ProcessPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser("~")
HISTORY = os.path.join(HERE, "data", "history.json")
KINDS = ("input", "output", "cache_read", "cache_write", "cache_write_1h")


def day_of(ts):
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().date().isoformat()


def read_claude(path):
    out = {}
    with open(path, encoding="utf8", errors="ignore") as f:
        for line in f:
            if '"usage"' not in line or '"assistant"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            m = o.get("message")
            if o.get("type") != "assistant" or not isinstance(m, dict) or not m.get("usage"):
                continue
            if m.get("model") == "<synthetic>":
                continue
            u = m["usage"]
            hour = (u.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
            write = u.get("cache_creation_input_tokens") or 0
            # One reply is logged several times while it streams: the last line wins.
            out[(m.get("id"), o.get("requestId"))] = (day_of(o["timestamp"]), m["model"], (
                u.get("input_tokens") or 0, u.get("output_tokens") or 0,
                u.get("cache_read_input_tokens") or 0, write - hour, hour))
    return out


def read_codex(path):
    out, model, prev = {}, None, None
    pending = []
    with open(path, encoding="utf8", errors="ignore") as f:
        for line in f:
            if '"turn_context"' not in line and '"token_count"' not in line:
                continue
            try:
                o = json.loads(line)
            except ValueError:
                continue
            p = o.get("payload") or {}
            if o.get("type") == "turn_context":
                model = p.get("model") or model
            info = p.get("info") if p.get("type") == "token_count" else None
            if not info:
                continue
            total, u = info["total_token_usage"], info["last_token_usage"]
            if total["total_tokens"] == prev:  # repeated event, nothing new was used
                continue
            prev = total["total_tokens"]
            cached = u.get("cached_input_tokens") or 0
            write = u.get("cache_write_input_tokens") or 0
            # The key has no timestamp, so history copied into a forked session counts once.
            key = (total["total_tokens"], total["input_tokens"], total["output_tokens"], u["total_tokens"])
            pending.append((key, day_of(o["timestamp"]), model, (
                u["input_tokens"] - cached - write, u["output_tokens"], cached, write, 0)))
    for key, day, m, t in pending:
        out[key] = (day, m or model or "unknown", t)
    return out


def read_opencode():
    path = os.path.join(HOME, ".local", "share", "opencode", "opencode.db").replace("\\", "/")
    if not os.path.exists(path):
        return
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    for data, ms in db.execute("select data, time_created from session_message where type='assistant'"):
        o = json.loads(data)
        t = o.get("tokens")
        if t:
            c = t.get("cache") or {}
            yield (dt.datetime.fromtimestamp(ms / 1000).date().isoformat(), o["model"]["id"], (
                t.get("input") or 0, (t.get("output") or 0) + (t.get("reasoning") or 0),
                c.get("read") or 0, c.get("write") or 0, 0), o.get("cost") or 0)


def cost_of(price, t):
    return sum(n * price.get(k, 0) for k, n in zip(KINDS, t)) / 1e6


def commits(cfg):
    seen = {}
    for repo in cfg["repos"]:
        # Branches only: refs/t3 holds automatic checkpoints, which are not real commits.
        r = subprocess.run(["git", "-C", os.path.expanduser(repo), "log", "--branches", "--remotes", "--no-merges",
                            "--format=%H|%an|%ad", "--date=short-local"], capture_output=True, text=True, encoding="utf8",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode:
            print("skipped a repo:", r.stderr.strip())
        for line in r.stdout.splitlines():
            sha, rest = line.split("|", 1)
            who, day = rest.rsplit("|", 1)
            if who.lower() in cfg["authors"]:
                seen[sha] = day
    return collections.Counter(seen.values())


def main():
    load = lambda p: json.load(open(os.path.join(HERE, p), encoding="utf8"))
    prices, cfg = load("prices.json"), load("config.local.json")
    claude = glob.glob(HOME + "/.claude/projects/**/*.jsonl", recursive=True)
    codex = glob.glob(HOME + "/.codex/sessions/**/*.jsonl", recursive=True) + \
        glob.glob(HOME + "/.codex/archived_sessions/*.jsonl")
    biggest = lambda files: sorted(files, key=os.path.getsize, reverse=True)
    rows, missing = [], set()
    with ProcessPoolExecutor(4) as pool:
        for source, fn, files in (("claude", read_claude, claude), ("codex", read_codex, codex)):
            merged = {}
            for part in pool.map(fn, biggest(files)):
                merged.update(part)
            for day, model, t in merged.values():
                if sum(t) and model not in prices:
                    missing.add(model)
                rows.append((day, source, model, t, cost_of(prices.get(model, {}), t)))
    rows += [(d, "opencode", m, t, c) for d, m, t, c in read_opencode() or ()]

    fresh = collections.defaultdict(lambda: [0, 0.0])
    for day, source, model, t, cost in rows:
        if not sum(t):
            continue
        cell = fresh[(day, f"{source}/{model}")]
        cell[0] += sum(t)
        cell[1] += cost
    hist = json.load(open(HISTORY, encoding="utf8")) if os.path.exists(HISTORY) else {"usage": {}, "commits": {}}
    for (day, key), (tokens, cost) in fresh.items():
        old = hist["usage"].setdefault(day, {}).get(key, [0, 0])
        if tokens >= old[0]:
            hist["usage"][day][key] = [tokens, round(cost, 4)]
    for day, n in commits(cfg).items():
        hist["commits"][day] = max(n, hist["commits"].get(day, 0))
    hist = {"updated": dt.date.today().isoformat(),
            "usage": dict(sorted(hist["usage"].items())), "commits": dict(sorted(hist["commits"].items()))}
    with open(HISTORY, "w", encoding="utf8", newline="\n") as f:
        json.dump(hist, f, indent=1)
    if missing:
        print("no price for:", ", ".join(sorted(missing)))


if __name__ == "__main__":
    main()
