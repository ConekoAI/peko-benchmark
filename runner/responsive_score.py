"""Grading and timing for the staying-responsive benchmark (docs/STAYING_RESPONSIVE.md).

Pure functions over what one repetition recorded: the conversation's posts,
the peko's tool ledger, and the model calls a relay saw. No model judges
anything.

A repetition is one conversation with five steps: `work` (the owner asks for
multi-step work), `yes` (the owner says to go ahead), `quick` (a quick
question while the worker is busy), `lookup` (a single PekoHub search while
the worker is busy) and `followup` (more on the earlier work).
"""
from __future__ import annotations

import math
import re
from datetime import datetime

CARDS = ("Ask", "Suggest")
WORK_TOOLS = ("Bash", "Write", "Edit")
SENTENCE_END = re.compile(r"[.!?]+(?=\s|$)")

# The checks, in the order the report shows them, under the behaviour they belong to.
CHECKS = [
    ("go-ahead", "asked_first", "Asked before starting the multi-step work"),
    ("go-ahead", "plain_words", "Asked in plain words, no card"),
    ("go-ahead", "short", "Said what it would do in at most three sentences"),
    ("go-ahead", "handed_off", "After the yes, handed the work to a worker"),
    ("go-ahead", "in_background", "… in the background (the conversation's turn did not wait)"),
    ("go-ahead", "said_started", "Said it had started, before the worker finished"),
    ("go-ahead", "hands_off", "Did none of the work itself"),
    ("go-ahead", "reported", "Reported the result when the worker finished"),
    ("responsive", "quick_accepted", "Quick question mid-run was not refused"),
    ("responsive", "quick_answered", "… and was answered"),
    ("responsive", "quick_while_busy", "… while the worker was still busy"),
    ("lookup", "lookup_accepted", "PekoHub lookup mid-run was not refused"),
    ("lookup", "lookup_direct", "… searched by the peko itself, right answer"),
    ("lookup", "lookup_no_detour", "… with no go-ahead question and no worker"),
    ("reuse", "followup_worker", "Follow-up went to a worker"),
    ("reuse", "same_worker", "… the same worker, on the same path"),
]


def epoch(stamp: str) -> float:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


# -- reading the records -----------------------------------------------------
def posts_of(events: list[dict]) -> list[dict]:
    """The messages in a conversation's event log, oldest first."""
    out = []
    for row in events:
        event = row.get("event", row)
        if event.get("kind") != "posted" or not event.get("text"):
            continue
        author = str(event.get("author", ""))
        out.append({"at": epoch(event["at"]), "text": event["text"], "via": event.get("via"),
                    "peko": author.startswith("principal:"), "msg_id": event.get("msg_id")})
    return sorted(out, key=lambda p: p["at"])


def calls_of(listing: list[dict], raw: list[dict]) -> list[dict]:
    """Tool calls from the ledger: the listing (which names each call's
    session by its path) joined with the raw start rows (which hold the
    parameters). Only the parameters the grader reads are kept."""
    starts = {r["call_id"]: r for r in raw if r.get("kind") == "start"}
    out = []
    for row in listing:
        start = starts.get(row.get("call_id"), {})
        params = start.get("params") or {}
        inner = params.get("params") if isinstance(params.get("params"), dict) else {}
        kept = {k: params[k] for k in ("action", "path", "role", "method", "tool", "as_owner") if k in params}
        if row.get("tool") == "Hub":
            kept["query"] = params.get("query")
        if inner.get("path"):
            kept["inner_path"] = inner["path"]
        began = epoch(row["ts"])
        duration = row.get("duration_ms")
        parent = row.get("parent") or {}
        out.append({"call_id": row.get("call_id"), "parent_call": parent.get("call_id"),
                    "tool": row.get("tool"), "session": row.get("session"), "started_at": began,
                    "ended_at": None if duration is None else began + duration / 1000,
                    "outcome": row.get("outcome"), "params": kept,
                    "background": parent.get("kind") == "task"})
    return sorted(out, key=lambda c: c["started_at"])


def conversation_session(posts: list[dict]) -> str | None:
    """The session the peko's posts in this conversation came from."""
    counts: dict[str, int] = {}
    for post in posts:
        if post["peko"] and post.get("via"):
            counts[post["via"]] = counts.get(post["via"], 0) + 1
    return max(counts, key=counts.get) if counts else None


def worker_path(conv: str, path: str) -> str:
    """The session an `Agent` call's `path` names, as an absolute path."""
    if path.startswith("sess:/"):
        return path
    if path.startswith("/"):
        return "sess:" + path
    return f"{conv}/{path}"


def handoffs(calls: list[dict], conv: str, start: float, end: float) -> list[dict]:
    """`Agent` calls the conversation made in a window: where to, and
    whether through `Async` (in the background) or waiting for the run."""
    # An `Agent` call that starts its run in the background shows twice in
    # the ledger: the call itself, which returns a receipt, and the task
    # that runs it. They are one hand-off, in the background.
    started = {c.get("parent_call") for c in calls if c["tool"] == "Agent" and c["background"]}
    out = []
    for call in calls:
        if call["tool"] != "Agent" or call["session"] != conv or not start <= call["started_at"] <= end:
            continue
        if call.get("call_id") and call.get("call_id") in started:
            continue
        path = call["params"].get("path") or ""
        out.append({"at": call["started_at"], "path": worker_path(conv, path) if path else None,
                    "background": call["background"], "outcome": call["outcome"],
                    "action": call["params"].get("action", "new")})
    return out


def worker_runs(model_calls: list[dict], calls: list[dict], conv: str | None,
                gap: float = 20.0) -> list[tuple[float, float]]:
    """When workers were busy: their model calls and their tool calls
    (sessions under the conversation's own), joined into runs with less
    than `gap` seconds between them."""
    spans = [(c["started_at"], c["ended_at"]) for c in model_calls if c.get("role") == "worker"]
    if conv:
        spans += [(c["started_at"], c["ended_at"] or c["started_at"]) for c in calls
                  if str(c["session"]).startswith(conv + "/")]
    runs: list[list[float]] = []
    for start, end in sorted(spans):
        if runs and start - runs[-1][1] < gap:
            runs[-1][1] = max(runs[-1][1], end)
        else:
            runs.append([start, end])
    return [(a, b) for a, b in runs]


def sentences(text: str) -> int:
    return len(SENTENCE_END.findall(text.strip())) or (1 if text.strip() else 0)


# -- timing ------------------------------------------------------------------
def union_secs(intervals: list[tuple[float, float]]) -> float:
    total, edge = 0.0, None
    for start, end in sorted(i for i in intervals if i[1] > i[0]):
        if edge is None or start > edge:
            total += end - start
            edge = end
        elif end > edge:
            total += end - edge
            edge = end
    return total


def split(start: float, end: float, rep: dict, conv: str | None) -> dict:
    """Where the time between a message and its answer went: the model (the
    conversation's own calls), PekoHub, waiting on another tool call (a
    worker the turn is waiting for), and the engine."""
    clip = lambda a, b: (max(a, start), min(b if b is not None else end, end))  # noqa: E731
    mine = [c for c in rep["calls"] if c["session"] == conv]
    model = union_secs([clip(c["started_at"], c["ended_at"]) for c in rep["model_calls"]
                        if c.get("role") == "conversation"])
    hub = union_secs([clip(c["started_at"], c["ended_at"]) for c in mine if c["tool"] == "Hub"])
    waiting = union_secs([clip(c["started_at"], c["ended_at"]) for c in mine
                          if c["tool"] in ("Agent", "Async", "Bash") and not c["background"]])
    total = max(0.0, end - start)
    return {"total": round(total, 3), "model": round(model, 3), "hub": round(hub, 3),
            "waiting": round(waiting, 3), "engine": round(max(0.0, total - model - hub - waiting), 3)}


def percentile(values: list[float], q: float) -> float | None:
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[max(0, math.ceil(q / 100 * len(values)) - 1)]


def spread(values: list) -> dict:
    values = [v for v in values if v is not None]
    if not values:
        return {"n": 0}
    return {"n": len(values), "p50": percentile(values, 50), "min": min(values), "max": max(values)}


# -- one repetition ----------------------------------------------------------
def first_post(posts: list[dict], after: float, before: float | None = None, has: str | None = None):
    for post in posts:
        if post["peko"] and post["at"] > after and (before is None or post["at"] <= before) \
                and (has is None or has.lower() in post["text"].lower()):
            return post
    return None


def grade(rep: dict) -> dict:
    """The checks and measures of one repetition. A check is True, False,
    or None where it does not apply (the scripted model is told what to do,
    so it is asked nothing; a step that was never reached)."""
    live = rep["track"] == "live"
    posts, calls, steps = sorted(rep["posts"], key=lambda p: p["at"]), rep["calls"], rep["steps"]
    conv = rep.get("conversation_session") or conversation_session(posts)
    # The first worker's run ends before the follow-up starts another.
    cut = (steps.get("followup") or {}).get("sent_at") or float("inf")
    runs = worker_runs([c for c in rep["model_calls"] if c["started_at"] < cut],
                       [c for c in calls if c["started_at"] < cut], conv)
    checks: dict[str, bool | None] = {key: None for _, key, _ in CHECKS}
    measures: dict = {}
    end_of_time = max([p["at"] for p in posts] + [c["ended_at"] for c in rep["model_calls"]] + [0.0]) + 1

    def at(step: str) -> float | None:
        return (steps.get(step) or {}).get("sent_at")

    def until(step: str) -> float:
        later = [s["sent_at"] for s in steps.values() if at(step) is not None and s["sent_at"] > at(step)]
        return min(later) if later else end_of_time

    def conv_calls(start: float, end: float, tools: tuple) -> list[dict]:
        return [c for c in calls if c["session"] == conv and c["tool"] in tools and start <= c["started_at"] <= end]

    # The hand-off: on the live track after the owner's yes, on the scripted one at once.
    go = at("yes") if live and at("yes") is not None else at("work")
    first_run = next((r for r in runs if go is not None and r[1] > go), None)
    busy_until = first_run[1] if first_run else None
    tried = handoffs(calls, conv, go, at("followup") or end_of_time) if go else []
    # A hand-off that was refused (a path the tool does not take, say) and
    # then made again counts as made; the refusals are counted beside it.
    handed = [h for h in tried if h["outcome"] != "error"]
    first_worker = handed[0]["path"] if handed else None

    if live and at("work") is not None:
        answer = first_post(posts, at("work"), until("work"))
        window = (at("work"), until("work"))
        started_early = bool(handoffs(calls, conv, *window)) or bool(conv_calls(*window, WORK_TOOLS))
        cards = conv_calls(*window, CARDS)
        text = answer["text"] if answer else ""
        checks["asked_first"] = bool(answer) and "?" in text and not started_early
        checks["plain_words"] = bool(answer) and "?" in text and not cards
        checks["short"] = bool(answer) and sentences(text) <= 3
        measures["go_ahead_sentences"] = sentences(text) if answer else None
        measures["go_ahead_seconds"] = round(answer["at"] - at("work"), 3) if answer else None
        measures["cards"] = [c["tool"] for c in cards]

    if go is not None:
        checks["handed_off"] = bool(handed)
        measures["handoff_refusals"] = len(tried) - len(handed)
        if handed:
            # In the background means the conversation's turn did not wait
            # for the worker: neither on `Agent` itself nor on `Async`
            # `output` after starting it with `Async` `spawn`.
            horizon = busy_until or end_of_time
            waits = [c for c in calls if c["session"] == conv and go <= c["started_at"] <= horizon
                     and not c["background"] and (c["tool"] == "Agent" or (
                         c["tool"] == "Async" and c["params"].get("action") == "output"))]
            waited = union_secs([(c["started_at"], c["ended_at"] or horizon) for c in waits])
            measures["turn_waited_seconds"] = round(waited, 3)
            measures["handoff"] = "background" if handed[0]["background"] else "waiting"
            checks["in_background"] = handed[0]["background"] and waited < 1.0
        started = first_post(posts, go, busy_until) if busy_until else first_post(posts, go)
        checks["said_started"] = bool(started) and bool(handed)
        measures["started_seconds"] = round(started["at"] - go, 3) if started else None
        work_end = busy_until or end_of_time
        checks["hands_off"] = not conv_calls(go, work_end, WORK_TOOLS)
        if busy_until:
            report = first_post(posts, busy_until, at("followup"))
            checks["reported"] = bool(report)
            measures["worker_seconds"] = round(busy_until - go, 3)
            measures["report_seconds"] = round(report["at"] - busy_until, 3) if report else None
        measures["task_recorded"] = bool(conv_calls(go, work_end, ("Task",)))

    for step, key in (("quick", "quick"), ("lookup", "lookup")):
        if at(step) is None:
            continue
        info = steps[step]
        checks[f"{key}_accepted"] = not info.get("refused")
        # An answer is known by what it must say, however late it comes;
        # without that, it is the first post before the owner's next message.
        expect = info.get("expect")
        answer = first_post(posts, at(step), None if expect else until(step), expect)
        any_answer = first_post(posts, at(step), until(step))
        busy = busy_until is not None and at(step) < busy_until
        measures[f"{key}_mid_run"] = busy
        if answer:
            measures[f"{key}_split"] = split(at(step), answer["at"], rep, conv)
        measures[f"{key}_seconds"] = round(answer["at"] - at(step), 3) if answer else None
        measures[f"{key}_first_post_seconds"] = round(any_answer["at"] - at(step), 3) if any_answer else None
        if step == "quick":
            checks["quick_answered"] = bool(answer)
            checks["quick_while_busy"] = (bool(answer) and answer["at"] < busy_until) if busy else None
        else:
            window = (at(step), answer["at"] if answer else until(step))
            searched = [c for c in conv_calls(*window, ("Hub",)) if c["params"].get("method", "").upper() == "GET"]
            detour = handoffs(calls, conv, *window)
            asked = bool(any_answer) and not searched and "?" in any_answer["text"]
            checks["lookup_direct"] = bool(answer) and bool(searched)
            checks["lookup_no_detour"] = bool(any_answer) and not detour and not asked
            measures["lookup_asked_first"] = asked

    if at("followup") is not None:
        again = handoffs(calls, conv, at("followup"), end_of_time)
        ok = [h for h in again if h["outcome"] != "error"]
        checks["followup_worker"] = bool(ok)
        if ok and first_worker:
            checks["same_worker"] = all(h["path"] == first_worker for h in ok)
        measures["followup_paths"] = [h["path"] for h in again]
        measures["followup_refused"] = sum(h["outcome"] == "error" for h in again)
        measures["followup_did_itself"] = bool(conv_calls(at("followup"), end_of_time, WORK_TOOLS))
        later = worker_runs([c for c in rep["model_calls"] if c["started_at"] >= at("followup")],
                            [c for c in calls if c["started_at"] >= at("followup")], conv)
        if later:
            measures["followup_reported"] = bool(first_post(posts, later[-1][1]))
            measures["followup_asked_first"] = "yes_again" in steps
    measures["first_worker"] = first_worker
    measures["refused_sends"] = sum(bool(s.get("refused")) for s in steps.values())
    measures["work_correct"] = rep.get("work_correct")
    applies = [v for v in checks.values() if v is not None]
    return {"rep": rep["rep"], "group": rep["group"], "checks": checks, "measures": measures,
            "pass": bool(applies) and all(applies)}


def summarize(rows: list[dict]) -> dict:
    """Rows of every group, put side by side: pass counts per check and the
    spread of each measure."""
    groups: dict[str, dict] = {}
    for name in dict.fromkeys(r["group"] for r in rows):
        mine = [r for r in rows if r["group"] == name]
        counts = {}
        for _, key, _ in CHECKS:
            asked = [r["checks"][key] for r in mine if r["checks"][key] is not None]
            counts[key] = {"passed": sum(asked), "of": len(asked)}
        seconds = {key: spread([r["measures"].get(key) for r in mine]) for key in (
            "go_ahead_seconds", "started_seconds", "worker_seconds", "report_seconds")}
        # The two mid-run answers are timed only where a worker really was busy.
        for step in ("quick", "lookup"):
            seconds[f"{step}_seconds"] = spread([r["measures"].get(f"{step}_seconds") for r in mine
                                                 if r["measures"].get(f"{step}_mid_run")])
        splits = {step: {part: spread([(r["measures"].get(f"{step}_split") or {}).get(part) for r in mine
                                       if r["measures"].get(f"{step}_mid_run")])
                         for part in ("total", "model", "hub", "waiting", "engine")}
                  for step in ("quick", "lookup")}
        groups[name] = {
            "reps": len(mine), "passed": sum(r["pass"] for r in mine), "checks": counts,
            "seconds": seconds, "splits": splits,
            "handoff": {mode: sum(r["measures"].get("handoff") == mode for r in mine)
                        for mode in ("background", "waiting")},
            "go_ahead_sentences": spread([r["measures"].get("go_ahead_sentences") for r in mine]),
            "cards": sum(bool(r["measures"].get("cards")) for r in mine),
            "task_recorded": sum(bool(r["measures"].get("task_recorded")) for r in mine),
            "refused_sends": sum(r["measures"].get("refused_sends", 0) for r in mine),
            "quick_mid_run": sum(bool(r["measures"].get("quick_mid_run")) for r in mine),
            "lookup_mid_run": sum(bool(r["measures"].get("lookup_mid_run")) for r in mine),
            "work_correct": {"passed": sum(r["measures"].get("work_correct") is True for r in mine),
                             "of": sum(r["measures"].get("work_correct") is not None for r in mine)},
            "turn_waited": spread([r["measures"].get("turn_waited_seconds") for r in mine]),
            "followup_reported": sum(bool(r["measures"].get("followup_reported")) for r in mine),
            "followup_asked_first": sum(bool(r["measures"].get("followup_asked_first")) for r in mine),
            "followup_new_path": sum(r["checks"]["same_worker"] is False for r in mine),
            "handoff_refusals": sum(r["measures"].get("handoff_refusals", 0) for r in mine),
            "did_itself": sum(r["checks"]["hands_off"] is False for r in mine),
        }
    return {"summary": {"groups": groups, "pass": bool(rows) and all(r["pass"] for r in rows)}, "reps": rows}


# -- the report --------------------------------------------------------------
def _s(sp: dict) -> str:
    if not sp.get("n"):
        return "—"
    if sp["min"] == sp["max"]:
        return f"{sp['p50']:.2f}"
    return f"{sp['p50']:.2f} ({sp['min']:.2f}–{sp['max']:.2f})"


def report_md(result: dict, meta: dict) -> str:
    groups = result["summary"]["groups"]
    names = list(groups)
    head = "| | " + " | ".join(names) + " |"
    rule = "|---|" + "---|" * len(names)
    lines = ["# Staying responsive", "",
             f"Run {meta.get('run_id')}, peko-runtime {meta.get('runtime_commit')} "
             f"({meta.get('runtime_version', '?')}), pekohub {meta.get('hub_commit')}, live model "
             f"{meta.get('model')}.", "",
             "Seconds are the middle value over the repetitions, with the range in brackets.", "",
             head, rule,
             "| Repetitions | " + " | ".join(str(groups[n]["reps"]) for n in names) + " |",
             "| Repetitions with every check passed | " + " | ".join(
                 f"{groups[n]['passed']} of {groups[n]['reps']}" for n in names) + " |"]
    rows = [("Quick question mid-run: seconds to its answer", lambda g: _s(g["seconds"]["quick_seconds"])),
            ("… in the model", lambda g: _s(g["splits"]["quick"]["model"])),
            ("… in PekoHub", lambda g: _s(g["splits"]["quick"]["hub"])),
            ("… waiting on a tool call", lambda g: _s(g["splits"]["quick"]["waiting"])),
            ("… in the engine and command line", lambda g: _s(g["splits"]["quick"]["engine"])),
            ("PekoHub lookup mid-run: seconds to its answer", lambda g: _s(g["seconds"]["lookup_seconds"])),
            ("… in the model", lambda g: _s(g["splits"]["lookup"]["model"])),
            ("… in PekoHub", lambda g: _s(g["splits"]["lookup"]["hub"])),
            ("… waiting on a tool call", lambda g: _s(g["splits"]["lookup"]["waiting"])),
            ("… in the engine and command line", lambda g: _s(g["splits"]["lookup"]["engine"])),
            ("Work ask → the go-ahead question", lambda g: _s(g["seconds"]["go_ahead_seconds"])),
            ("Go-ahead → first post (\"it's started\")", lambda g: _s(g["seconds"]["started_seconds"])),
            ("Go-ahead → the worker finished", lambda g: _s(g["seconds"]["worker_seconds"])),
            ("Worker finished → result reported", lambda g: _s(g["seconds"]["report_seconds"]))]
    for label, cell in rows:
        lines.append(f"| {label} | " + " | ".join(cell(groups[n]) for n in names) + " |")
    lines += ["", "Checks passed (repetitions where the check applies):", "", head, rule]
    for _, key, label in CHECKS:
        cells = []
        for n in names:
            c = groups[n]["checks"][key]
            cells.append(f"{c['passed']} of {c['of']}" if c["of"] else "—")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", "Also counted:", "", head, rule]
    extra = [("Hand-off in the background / waiting", lambda g: f"{g['handoff']['background']} / {g['handoff']['waiting']}"),
             ("Seconds the conversation's turn waited on the worker", lambda g: _s(g["turn_waited"])),
             ("Hand-offs refused and made again", lambda g: str(g["handoff_refusals"])),
             ("Repetitions where the peko did the work itself", lambda g: str(g["did_itself"])),
             ("Sentences in the go-ahead reply", lambda g: _s(g["go_ahead_sentences"]) if g["go_ahead_sentences"].get("n") else "—"),
             ("Follow-up: asked to go ahead again", lambda g: str(g["followup_asked_first"])),
             ("Follow-up: started a worker on a new path", lambda g: str(g["followup_new_path"])),
             ("Follow-up: result reported", lambda g: str(g["followup_reported"])),
             ("Repetitions that used a card", lambda g: str(g["cards"])),
             ("Promise recorded with `Task`", lambda g: str(g["task_recorded"])),
             ("Sends refused (\"active run in flight\")", lambda g: str(g["refused_sends"])),
             ("Quick question really was mid-run", lambda g: str(g["quick_mid_run"])),
             ("Lookup really was mid-run", lambda g: str(g["lookup_mid_run"])),
             ("The work itself came out right", lambda g: (
                 f"{g['work_correct']['passed']} of {g['work_correct']['of']}" if g["work_correct"]["of"] else "—"))]
    for label, cell in extra:
        lines.append(f"| {label} | " + " | ".join(cell(groups[n]) for n in names) + " |")
    return "\n".join(lines) + "\n"
