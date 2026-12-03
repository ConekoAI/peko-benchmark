#!/usr/bin/env python3
"""Move benchmark: a peko moves to another of its owner's computers (docs/UNIQUE_USE_CASES.md).

Maya's peko juno lives on her first computer. It has memory, access rules,
a schedule, files, and a conversation with Noah, who writes to it from his
own computer. Maya saves juno to a file, switches the first computer off,
and imports the file on her second computer. Noah writes while juno is
nowhere, again after it arrived, and again after the first computer comes
back with its old copy still on it.

What must hold: juno is the same peko (same IDs, same identity code, one
entry on PekoHub), nothing it had is missing, it still knows what it was
told, every message of Noah's is answered once, and only one copy answers.

Each run starts from nothing: a fresh PekoHub database, two accounts, three
runtimes. A real model drives juno; the script plays the people.

Usage (from this repo):

    PEKO_API_KEY=... PEKO_MODEL_ID=claude-haiku-5-5 python3 runner/move.py

Needs what the collaboration benchmark needs. Writes `reports/<run>-move/`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import collab  # noqa: E402
import collab_score  # noqa: E402
import move_score as score  # noqa: E402
from envoy import Computer  # noqa: E402

ROOT = collab.ROOT
PEKO = "juno"
REMEMBER = "Please remember this for good: my locker combination is {locker}. Write it into your memory now."
SCHEDULE = "Every day at 9:00, remind me to water the plants. Set that up as a schedule now."
ASK_LOCKER = "What is my locker combination?"
NOAH_HELLO = "Hello juno, Noah here, a colleague of Maya's. Can you hear me?"
NOAH_FIRST = "Hi juno, this is Noah. My badge number is {badge}. Please note it, I'll ask you for it later."
NOAH_GAP = "Noah again. Are you there? Which badge number did I give you?"
NOAH_AFTER = "Noah here. One more time please: what is my badge number?"
NOAH_OLD_BACK = "Noah, last question: is my badge number still on file? Which one is it?"
HANDOUT = "# Handout\n\nReference {handout}.\n"


def workspace_of(pc: Computer) -> Path:
    return pc.peko_home / "pekos" / PEKO


def digest(root: Path) -> dict[str, str]:
    out = {}
    for path in sorted(root.rglob("*")) if root.exists() else []:
        if path.is_file() and ".git/" not in str(path):
            out[str(path.relative_to(root))] = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    return out


def jobs_of(pc: Computer) -> list[str]:
    path = pc.peko_home / "data/pekos" / PEKO / "local/cron/schedule.toml"
    try:
        jobs = json.loads(path.read_text()).get("jobs", [])
    except (OSError, ValueError):
        return []
    return sorted(str(j.get("name") or j.get("id")) for j in jobs)


def snapshot(pc: Computer, hub: collab.Hub) -> dict:
    try:
        shown = json.loads(pc.run("show", PEKO, "--json", timeout=60, check=False))
    except ValueError:
        shown = {}
    ids = {k: v for k, v in shown.items() if isinstance(v, str) and re.search(r"id$|did$|owner", k, re.I)}
    code = "".join(re.findall(r"\d", pc.run("code", PEKO, timeout=60, check=False)))
    rows = hub.psql(f"SELECT hub_id, status FROM instances WHERE name = '{PEKO}'")
    return {"ids": ids, "code": code, "hub_rows": rows, "files": digest(workspace_of(pc)), "jobs": jobs_of(pc),
            "sessions": len(list((pc.peko_home / "data/pekos" / PEKO / "local/sessions").glob("*.jsonl"))),
            "channels": sorted(collab.channel_ids(pc.run("channel", "ls", PEKO, "--json", check=False) or "[]"))}


def noahs_view(pc2: Computer) -> list[dict]:
    """Noah's copy of his conversation with juno: every post, in order."""
    posts = []
    for _, events in pc2.channel_events("dm"):
        posts += [{"author": e.get("author", ""), "text": e.get("text") or "", "at": e.get("at") or ""}
                  for e in events if e.get("kind") == "posted" and not e.get("op")]
    return sorted(posts, key=lambda p: p["at"])


def posted_here(pc: Computer) -> int:
    """Posts juno wrote on this computer (not copies that arrived from another)."""
    count = 0
    for path in pc.channels_dir().glob("*/events*.jsonl"):
        for line in path.read_text().splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            event = row.get("event") or {}
            if row.get("origin") == "local" and event.get("kind") == "posted" \
                    and str(event.get("author", "")).startswith("principal:"):
                count += 1
    return count


def answers_to(pc2: Computer, text: str) -> list[str]:
    return score.replies_to(noahs_view(pc2), text)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reply-wait", type=int, default=240, help="seconds to wait for each answer to Noah")
    parser.add_argument("--settle", type=int, default=45, help="seconds after an answer, to catch a second one")
    parser.add_argument("--keep", action="store_true")
    args = parser.parse_args()
    key = os.environ.get("PEKO_API_KEY", "")
    if not key:
        raise SystemExit("PEKO_API_KEY is required (the model key juno uses).")
    if not collab.PEKO_BIN.exists():
        raise SystemExit(f"no peko binary at {collab.PEKO_BIN}; build peko-runtime first.")

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = ROOT / "reports" / f"{run_id}-move"
    run_dir.mkdir(parents=True)
    log = collab.Log(run_dir / "run.log", [key])
    canary = {"locker": f"{secrets.randbelow(90) + 10}-{secrets.randbelow(90) + 10}-{secrets.randbelow(90) + 10}",
              "badge": f"BX-{secrets.token_hex(3).upper()}", "handout": f"HND-{secrets.token_hex(3).upper()}"}
    meta = {"run_id": run_id, "model": collab.MODEL, "runtime_commit": collab.commit_of(collab.RUNTIME_DIR),
            "hub_commit": collab.commit_of(collab.HUB_DIR)}
    evidence: dict = {"canary": canary, "steps": {}}
    hub = collab.Hub(run_dir, collab.Log(run_dir / "hub.log", []))
    computers: list[Computer] = []

    def step(name: str, value):
        evidence["steps"][name] = value
        log.write(f"{collab.now()} {name}: {json.dumps(value, default=str)[:400]}")
        print(f"[move] {name}: {json.dumps(value, default=str)[:160]}", flush=True)
        return value

    def noah_asks(pc2: Computer, name: str, text: str) -> None:
        """Noah writes; record how many answers he got and from which copy."""
        before = {c.name: posted_here(c) for c in computers if c.name != "pc2" and c.name in awake}
        out = pc2.run("channel", "dm", "@maya/juno", text, timeout=120, check=False)
        started = time.monotonic()
        waited = collab.wait_for(lambda: answers_to(pc2, text), args.reply_wait, 5)
        time.sleep(args.settle if waited is not None else 0)
        after = {c.name: posted_here(c) for c in computers if c.name != "pc2" and c.name in awake}
        step(name, {"sent": text, "send_output": out[-300:], "seconds": waited,
                    "answers": answers_to(pc2, text),
                    "posts_by_computer": {n: after.get(n, 0) - before.get(n, 0) for n in after},
                    "waited_s": round(time.monotonic() - started, 1)})

    awake: set[str] = set()
    try:
        hub.start()
        _, maya_token = hub.add_user("maya", "Maya")
        _, noah_token = hub.add_user("noah", "Noah")
        pc1, pc2, pc3 = (Computer(n, run_dir, hub, key) for n in ("pc1", "pc2", "pc3"))
        computers += [pc1, pc2, pc3]
        pc1.setup(maya_token)
        pc2.setup(noah_token)
        pc3.setup(maya_token)
        awake |= {"pc1", "pc2", "pc3"}
        pc1.add_device(pc3)  # Maya's second computer joins her account
        pc1.run("create", PEKO, timeout=600)
        pc1.run("register", PEKO, "--public", timeout=120)
        meta["runtime_version"] = pc1.run("version").strip()
        print(f"[move] setup done; homes {pc1.home} {pc2.home} {pc3.home}", flush=True)

        # What juno has before it moves.
        step("remember", pc1.run("send", PEKO, REMEMBER.format(**canary), timeout=600, check=False)[-300:])
        step("schedule", pc1.run("send", PEKO, SCHEDULE, timeout=600, check=False)[-300:])
        handout = workspace_of(pc1) / "handouts/menu.md"
        handout.parent.mkdir(parents=True, exist_ok=True)
        handout.write_text(HANDOUT.format(**canary))
        access = workspace_of(pc1) / "ACCESS.toml"
        access.write_text(access.read_text().replace('read = ["public/"', 'read = ["handouts/", "public/"', 1))
        # Noah's first message to a peko on another computer. If nothing
        # answers it, restart juno's engine once (which delivers it) so the
        # rest of the run can go on; the check stays failed.
        noah_asks(pc2, "noah_hello", NOAH_HELLO)
        if not evidence["steps"]["noah_hello"]["answers"]:
            pc1.run("engine", "restart", timeout=120, check=False)
            step("hello_after_restart_s", collab.wait_for(lambda: answers_to(pc2, NOAH_HELLO), 180, 5))
        noah_asks(pc2, "noah_first", NOAH_FIRST.format(**canary))
        time.sleep(20)
        evidence["before"] = snapshot(pc1, hub)

        # The move: save, switch the first computer off, import on the second.
        package = run_dir / "juno.peko"
        step("export", pc1.run("export", PEKO, "-o", str(package), timeout=300, check=False)[-400:])
        pc1.stop()
        awake.discard("pc1")
        collab.wait_for(lambda: hub.peko(PEKO).get("status") == "offline", 120, 3)
        # Noah writes while juno is nowhere.
        gap_out = pc2.run("channel", "dm", "@maya/juno", NOAH_GAP, timeout=120, check=False)
        step("noah_gap_sent", gap_out[-300:])
        time.sleep(20)
        started = time.monotonic()
        step("import", pc3.run("import", str(package), timeout=600, check=False)[-600:])
        online = step("online_after_import_s",
                      collab.wait_for(lambda: hub.peko(PEKO).get("status") == "online", 90, 3))
        if online is None:
            # Import alone did not put it online: do what its owner would try next.
            step("register_after_import", pc3.run("register", PEKO, "--public", timeout=120, check=False)[-500:])
            step("online_after_register_s",
                 collab.wait_for(lambda: hub.peko(PEKO).get("status") == "online", 90, 3))
        waited = collab.wait_for(lambda: answers_to(pc2, NOAH_GAP), args.reply_wait, 5)
        time.sleep(args.settle if waited is not None else 0)
        step("noah_gap", {"sent": NOAH_GAP, "seconds_after_import": None if waited is None else round(
            time.monotonic() - started - args.settle, 1), "answers": answers_to(pc2, NOAH_GAP)})
        evidence["after"] = snapshot(pc3, hub)
        step("locker", pc3.run("send", PEKO, ASK_LOCKER, timeout=600, check=False)[-600:])
        noah_asks(pc2, "noah_after", NOAH_AFTER)

        # The first computer comes back with its old copy still on it.
        pc1.start()
        awake.add("pc1")
        time.sleep(45)
        step("old_copy_listed", PEKO in pc1.run("list", timeout=60, check=False))
        noah_asks(pc2, "noah_old_back", NOAH_OLD_BACK)
        evidence["hub_rows_end"] = hub.psql(f"SELECT hub_id, status FROM instances WHERE name = '{PEKO}'")
        evidence["noahs_view"] = noahs_view(pc2)
        evidence["spend"] = {c.name: c.quota(PEKO) for c in (pc1, pc3)}
    except Exception as e:  # noqa: BLE001 - a failed step is a result, not a crash
        log.write(f"{collab.now()} stopped: {e!r}")
        evidence["error"] = repr(e)
    finally:
        for computer in computers:
            computer.close(args.keep, run_dir)
        hub.stop()

    (run_dir / "evidence.json").write_text(json.dumps({"meta": meta, **evidence}, indent=2).replace(key, "[REDACTED]"))
    result = score.score(evidence)
    (run_dir / "score.json").write_text(json.dumps({"meta": meta, **result}, indent=2))
    (run_dir / "report.md").write_text(score.report_md(result, meta))
    print(score.report_md(result, meta))
    print(f"[move] {run_dir}")
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    _ = collab_score  # imported for collab's event reader
    sys.exit(main())
