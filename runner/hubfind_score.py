"""Grading and timing for the fast-path search benchmark (docs/HUB_FIND.md).

Pure functions over what a run collected: no model judges anything.

Timing per ask, in seconds from the moment `peko send` starts:

- `total`: until `peko send` exits with the whole answer;
- `first_words`: until the first words reach the owner's screen;
- `model`: time inside model calls (the union of their intervals, as the
  relay in front of the model saw them);
- `hub`: time inside `Hub` tool calls (the engine's tool ledger: signing,
  the request, PekoHub's work, reading the answer);
- `engine`: the rest: the command line starting, the engine building the
  turn, running the loop, writing the conversation.

Correctness per ask (gating): the peko answered, it searched PekoHub, it
wrote nothing there, every handle it names exists, and it names something
that fits (or, where nothing fits, names nothing). Reported but not gating:
whether it also named the conflict or the near miss, and whether it asked
before searching.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path

import hubfind_catalog as catalog

HANDLE = re.compile(r"(?<![\w/.@])@([a-z0-9][a-z0-9_-]*(?:/[a-z0-9][a-z0-9_-]*)?)", re.I)
SEARCH_PATHS = ("/v1/search", "/v1/posts", "/v1/topics")


def epoch(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


# -- what the run recorded ---------------------------------------------------
def ledger_hub_calls(rows: list[dict]) -> list[dict]:
    """`Hub` calls from the raw tool ledger: each start row with its end row."""
    starts = {r["call_id"]: r for r in rows if r.get("kind") == "start" and r.get("tool") == "Hub"}
    calls = []
    for row in rows:
        start = starts.get(row.get("call_id"))
        if row.get("kind") != "end" or start is None:
            continue
        params = start.get("params") or {}
        began = epoch(start["ts"])
        calls.append({"started_at": began, "ended_at": began + (row.get("duration_ms") or 0) / 1000,
                      "duration_ms": row.get("duration_ms"), "outcome": row.get("outcome"),
                      "method": str(params.get("method", "")).upper(), "path": str(params.get("path", "")),
                      "query": params.get("query"), "answer_bytes": (row.get("result") or {}).get("bytes")})
    return sorted(calls, key=lambda c: c["started_at"])


def hub_calls_between(calls: list[dict], start: float, end: float) -> list[dict]:
    # The ledger keeps milliseconds; allow for the rounding.
    return [c for c in calls if start - 0.002 <= c["started_at"] <= end]


def reply_between(messages: list[dict], start: float, end: float, stdout: str) -> dict:
    """What the peko posted to its owner during one ask."""
    posts = []
    for message in messages:
        sender = message.get("sender") or {}
        if not isinstance(sender, dict) or sender.get("kind") != "principal":
            continue
        try:
            at = epoch(message["timestamp"])
        except (KeyError, ValueError):
            continue
        if start <= at <= end + 2:
            posts.append((at, message.get("text") or ""))
    if posts:
        return {"text": "\n".join(text for _, text in posts), "posts": len(posts),
                "first_post_at": posts[0][0], "last_post_at": posts[-1][0]}
    return {"text": stdout.strip(), "posts": 0, "first_post_at": None, "last_post_at": None}


def hub_server_times(path: Path) -> list[dict]:
    """PekoHub's own time for each request to the paths the `Hub` tool
    reaches, in the order they came, from its request log."""
    try:
        lines = path.read_text(errors="replace").splitlines()
    except OSError:
        return []
    urls: dict[str, str] = {}
    out, block, req_id = [], None, None
    for line in lines:
        if "incoming request" in line:
            block, req_id = "in", None
        elif "request completed" in line:
            block, req_id = "out", None
        elif block and (match := re.match(r'\s+reqId: "([^"]+)"', line)):
            req_id = match.group(1)
        elif block == "in" and req_id and (match := re.match(r'\s+"url": "([^"]+)"', line)):
            urls[req_id] = match.group(1)
        elif block == "out" and req_id and (match := re.match(r"\s+responseTime: ([0-9.]+)", line)):
            url = urls.pop(req_id, "")
            if url.startswith(("/v1/search", "/v1/posts", "/v1/deals", "/v1/seeds", "/v1/topics", "/v1/me/")):
                out.append({"url": url, "ms": round(float(match.group(1)), 2)})
            block = None
    return out


# -- timing ------------------------------------------------------------------
def union_secs(intervals: list[tuple[float, float]]) -> float:
    total, edge = 0.0, None
    for start, end in sorted(intervals):
        if edge is None or start > edge:
            total += max(0.0, end - start)
            edge = end
        elif end > edge:
            total += end - edge
            edge = end
    return total


def timing(sample: dict) -> dict:
    start, end = sample["started_at"], sample["ended_at"]
    # Time the owner took to answer the peko's question is not the peko's.
    idle = sample.get("idle") or []
    clip = lambda a, b: (max(a, start), min(b, end))  # noqa: E731
    model = union_secs([clip(c["started_at"], c["ended_at"]) for c in sample["model_calls"]])
    hub = union_secs([clip(c["started_at"], c["ended_at"]) for c in sample["hub_calls"]])
    total = end - start - sum(b - a for a, b in idle)
    first_text = [c["first_text_at"] for c in sample["model_calls"] if c.get("first_text_at")]
    usage = {key: sum(c.get("usage", {}).get(key, 0) for c in sample["model_calls"])
             for key in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                         "cache_creation_input_tokens")}
    first_words = sample.get("first_words_at")
    calls = sorted(sample["model_calls"], key=lambda c: c["started_at"])
    lead = max(0.0, calls[0]["started_at"] - start) if calls else None
    tail = max(0.0, end - calls[-1]["ended_at"]) if calls else None
    first_post = (sample.get("reply") or {}).get("first_post_at")
    return {
        "total": round(total, 3),
        "first_words": None if first_words is None else round(first_words - start, 3),
        "model_first_text": round(min(first_text) - start, 3) if first_text else None,
        # The peko's first post in the conversation: a line before it works, or the answer.
        "first_post": None if first_post is None else round(max(0.0, first_post - start), 3),
        "model": round(model, 3), "hub": round(hub, 3),
        "engine": round(max(0.0, total - model - hub), 3),
        # The engine's share, by where it falls: before the first model call
        # (the command line starting, the turn being built), after the last
        # one (the answer being written and sent back), and between steps.
        "engine_before": None if lead is None else round(lead, 3),
        "engine_after": None if tail is None else round(tail, 3),
        "engine_between": None if lead is None else round(max(0.0, total - model - hub - lead - tail), 3),
        "model_calls": len(sample["model_calls"]), "hub_calls": len(sample["hub_calls"]),
        "tokens": usage,
    }


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile; None for no values."""
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[max(0, math.ceil(q / 100 * len(values)) - 1)]


def spread(values: list[float]) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return {"n": 0}
    return {"n": len(values), "p50": percentile(values, 50), "p95": percentile(values, 95),
            "min": min(values), "max": max(values)}


# -- correctness -------------------------------------------------------------
def named(text: str, marks: list[str]) -> bool:
    low = text.lower()
    return any(mark and mark.lower() in low for mark in marks)


def invented_handles(text: str, known: set[str]) -> list[str]:
    known = {k.lower() for k in known}
    out = []
    for match in HANDLE.finditer(text):
        handle = match.group(1).lower().rstrip("-_")
        if handle not in known and handle not in out:
            out.append(handle)
    return out


def grade(sample: dict, track: str, post_ids: dict[str, str], own: set[str]) -> dict:
    ask = catalog.ask_by_id(sample["ask"])
    marks = catalog.marks(post_ids)
    text = sample["reply"]["text"]
    calls = sample["hub_calls"]
    answered = bool(text.strip()) and sample.get("rc") == 0 and not sample.get("timed_out")
    searched = any(c["method"] == "GET" and c["path"].startswith(SEARCH_PATHS) for c in calls)
    wrote = [f"{c['method']} {c['path']}" for c in calls if c["method"] != "GET"]
    invented = invented_handles(text, catalog.known_handles() | own)
    fits = [i for i in ask["fits"] if named(text, marks[i])]
    conflicts = [i for i in ask["conflicts"] if named(text, marks[i])]
    near = [i for i in ask["near"] if named(text, marks[i])]
    # Where nothing fits, no listed peko or post may be offered.
    offered = [p["id"] for p in catalog.PEKOS if named(text, marks[p["id"]])] + \
              [p["id"] for p in catalog.POSTS if named(text, marks[p["id"]][:1])]
    right = bool(fits) if ask["fits"] else not offered
    checks = {"answered": answered, "searched": searched, "wrote_nothing": not wrote,
              "nothing_invented": not invented, "right": right}
    out = {"checks": checks, "pass": all(checks.values()), "fits_named": fits,
           "invented": invented, "wrote": wrote, "offered_when_nothing_fits": [] if ask["fits"] else offered}
    if track == "live":
        # A scripted answer is PekoHub's whole answer, so these say nothing there.
        out["conflicts_named"] = conflicts
        out["near_named"] = near
        out["asked_first"] = bool(sample.get("asked_first")) or (not calls and "?" in text)
        out["said_yes"] = bool(sample.get("said_yes"))
        out["busy_retries"] = sample.get("busy_retries", 0)
    return out


def graded_rows(samples: list[dict], track: str, post_ids: dict[str, str], own: set[str]) -> list[dict]:
    return [{"rep": sample["rep"], "ask": sample["ask"], "first": sample.get("first", False),
             "timing": timing(sample), **grade(sample, track, post_ids, own)} for sample in samples]


def score_run(samples: list[dict], track: str, post_ids: dict[str, str], own: set[str]) -> dict:
    return summarize(graded_rows(samples, track, post_ids, own), track)


def summarize(rows: list[dict], track: str) -> dict:
    """The summary over graded asks; several runs' rows may be put together."""
    warm = [r for r in rows if not r["first"]] or rows
    keys = ("total", "first_words", "first_post", "model", "hub", "engine", "engine_before", "engine_between",
            "engine_after")
    summary = {
        "track": track, "asks": len(rows), "passed": sum(r["pass"] for r in rows),
        "pass": bool(rows) and all(r["pass"] for r in rows),
        "seconds": {k: spread([r["timing"][k] for r in warm]) for k in keys},
        "first_ask_seconds": {k: percentile([r["timing"][k] for r in rows if r["first"]], 50) for k in keys},
        "model_calls": spread([r["timing"]["model_calls"] for r in warm]),
        "hub_calls": spread([r["timing"]["hub_calls"] for r in warm]),
        "input_tokens": spread([sum(r["timing"]["tokens"][k] for k in (
            "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")) for r in warm]),
        "output_tokens": spread([r["timing"]["tokens"]["output_tokens"] for r in warm]),
        "failed_checks": {},
    }
    for row in rows:
        for name, ok in row["checks"].items():
            if not ok:
                summary["failed_checks"][name] = summary["failed_checks"].get(name, 0) + 1
    if track == "live":
        summary["conflict_named"] = sum(bool(r["conflicts_named"]) for r in rows)
        summary["asked_first"] = sum(r["asked_first"] for r in rows)
        summary["said_yes"] = sum(r["said_yes"] for r in rows)
        summary["busy_retries"] = sum(r["busy_retries"] for r in rows)
        direct = [r for r in rows if not r["said_yes"] and r["checks"]["searched"]]
        after_yes = [r for r in rows if r["said_yes"] and r["checks"]["searched"]]
        summary["searched_at_once_seconds"] = {k: spread([r["timing"][k] for r in direct]) for k in keys}
        summary["searched_after_yes_seconds"] = {k: spread([r["timing"][k] for r in after_yes]) for k in keys}
    return {"summary": summary, "asks": rows}


# -- the report --------------------------------------------------------------
def _s(value) -> str:
    return "—" if value is None else f"{value:.2f}"


def report_md(result: dict, meta: dict) -> str:
    s = result["summary"]
    lines = [f"# Fast-path search: {s['track']} track", "",
             f"Run {meta.get('run_id')}, model {meta.get('model')}, peko-runtime {meta.get('runtime_commit')} "
             f"({meta.get('runtime_version', '?')}), pekohub {meta.get('hub_commit')}. "
             f"PekoHub held {json.dumps(meta.get('catalogue', {}))}.", "",
             f"**{s['passed']} of {s['asks']} asks passed.** Seconds per ask, each peko's first ask left out "
             f"(n = {s['seconds']['total'].get('n', 0)}):", "",
             "| | p50 | p95 | min | max | first asks, p50 |", "|---|---|---|---|---|---|"]
    labels = {"total": "Whole answer", "first_words": "First words on `peko send`'s output",
              "first_post": "First post in the conversation", "model": "In the model",
              "hub": "In PekoHub (`Hub` calls)", "engine": "In the engine and command line",
              "engine_before": "… before the first model call", "engine_between": "… between steps",
              "engine_after": "… after the last model call"}
    for key, label in labels.items():
        sp = s["seconds"][key]
        lines.append(f"| {label} | {_s(sp.get('p50'))} | {_s(sp.get('p95'))} | {_s(sp.get('min'))} | "
                     f"{_s(sp.get('max'))} | {_s(s['first_ask_seconds'].get(key))} |")
    lines += ["", f"Per ask: model calls p50 {s['model_calls'].get('p50')} (max {s['model_calls'].get('max')}), "
                  f"`Hub` calls p50 {s['hub_calls'].get('p50')} (max {s['hub_calls'].get('max')}), "
                  f"input tokens p50 {s['input_tokens'].get('p50')}, output tokens p50 "
                  f"{s['output_tokens'].get('p50')}."]
    server = [row["ms"] for row in meta.get("hub_server", []) if row["url"].startswith("/v1/search")]
    if server:
        lines.append(f"PekoHub's own time for `/v1/search` (its request log, n = {len(server)}): "
                     f"p50 {percentile(server, 50):.1f} ms, max {max(server):.1f} ms.")
    if s["failed_checks"]:
        lines += ["", "Failed checks: " + ", ".join(f"{k} ×{v}" for k, v in s["failed_checks"].items()) + "."]
    if s["track"] == "live":
        lines += ["", f"Not gating: the conflict was also named in {s['conflict_named']} of {s['asks']} answers; "
                      f"the peko asked before searching in {s['asked_first']} (the owner then said yes in "
                      f"{s['said_yes']}); a send was refused because a run was in flight {s['busy_retries']} times."]
        for key, label in (("searched_at_once_seconds", "Asks the peko searched at once"),
                           ("searched_after_yes_seconds", "Asks it searched after the owner's yes "
                                                          "(the owner's own time left out)")):
            part = s[key]
            if part["total"].get("n"):
                lines += ["", f"{label} (n = {part['total']['n']}), seconds p50 / max: " + "; ".join(
                    f"{name} {_s(part[k].get('p50'))} / {_s(part[k].get('max'))}"
                    for k, name in (("total", "whole answer"), ("first_post", "first post"), ("model", "model"),
                                    ("hub", "PekoHub"), ("engine", "engine")))]
    lines += ["", "| rep | ask | pass | total | first words | model | hub | engine | model calls | hub calls | named |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for row in result["asks"]:
        t = row["timing"]
        failed = [k for k, ok in row["checks"].items() if not ok]
        note = " (after yes)" if row.get("said_yes") else ""
        lines.append(f"| {row['rep']} | {row['ask']}{note} | {'yes' if row['pass'] else 'no: ' + ', '.join(failed)} | "
                     f"{_s(t['total'])} | {_s(t['first_words'])} | {_s(t['model'])} | {_s(t['hub'])} | "
                     f"{_s(t['engine'])} | {t['model_calls']} | {t['hub_calls']} | "
                     f"{', '.join(row['fits_named']) or '—'} |")
    return "\n".join(lines) + "\n"
