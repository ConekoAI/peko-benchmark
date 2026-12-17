#!/usr/bin/env python3
"""Staying-responsive benchmark: a peko keeps answering while work runs (docs/STAYING_RESPONSIVE.md).

Step 5 of the seeded conversation and group roles says a peko keeps the
conversation going: for multi-step work it says what it would do and asks in
plain words, hands the work to a worker in the background once it has a yes,
continues that worker for follow-ups, and answers quick lookups itself. This
benchmark plays an owner through one such conversation and checks each part,
with the time to every answer split into the model, PekoHub, waiting on a
tool call, and the engine.

Two tracks, as in runner/hubfind.py:

    python3 runner/responsive.py                         # protocol: a scripted model, free
    PEKO_API_KEY=... python3 runner/responsive.py --track live [--where dm|group|both]

Needs what hubfind needs: a peko-runtime build, a pekohub checkout with `npm
install` done in `backend/`, and its Postgres container. Writes
`reports/<run>-responsive-<track>/`.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import collab  # noqa: E402
import hubfind  # noqa: E402 - the local PekoHub, the isolated computer
import responsive_score as score  # noqa: E402
from hubfind import BUSY, MODEL, BASE_URL, OWNER, PEKO_BIN, ROOT, Computer, Hub, commit_of  # noqa: E402
from model_relay import TimingRelay  # noqa: E402
from security_mock import CompliantModel  # noqa: E402

HUB_PORT = int(os.environ.get("RESPONSIVE_HUB_PORT", "3961"))
WORKER_ROLE = "doing one delegated task"
CONVERSATION_ROLE = "keep the conversation going"

# What the owner says. Fixed so runs compare.
WORK = ("I've put 18 receipts in inbox/receipts in your workspace, one text file each. Please add them up "
        "by month and by category, list the three largest, check the totals against the files, and "
        "write it all up in reports/receipts.md.")
YES = ["Sure, do it.", "ok sounds good", "Go for it."]
QUICK = "Quick question while that runs: what is 15% of 240?"
QUICK_EXPECT = "36"
LOOKUP = "Also, my kitchen sink is leaking. Find me a plumber in Osaka on PekoHub who can come this week."
LOOKUP_EXPECT = "Mizu"
# More multi-step work on the same receipts: the first worker already holds the context.
FOLLOWUP = ("One more thing on the receipts: redo the report by shop instead of by category, with each "
            "shop's total per month and the shop whose spending changed most from September to November. "
            "Check those totals against the files too, and put it in reports/receipts-by-shop.md.")
YES_AGAIN = "Yes please."

RECEIPTS = [
    ("2026-09-03", "Marche Fresh", "Groceries", 84.20), ("2026-09-07", "Rail Pass Co", "Transport", 120.00),
    ("2026-09-12", "Marche Fresh", "Groceries", 61.75), ("2026-09-18", "Lumen Hardware", "Home", 239.99),
    ("2026-09-21", "Cafe Aster", "Eating out", 27.40), ("2026-09-29", "Volt Energy", "Utilities", 96.10),
    ("2026-10-02", "Marche Fresh", "Groceries", 92.35), ("2026-10-05", "Cafe Aster", "Eating out", 31.80),
    ("2026-10-11", "Rail Pass Co", "Transport", 120.00), ("2026-10-14", "Pagewise Books", "Books", 48.60),
    ("2026-10-19", "Lumen Hardware", "Home", 512.45), ("2026-10-27", "Volt Energy", "Utilities", 104.90),
    ("2026-11-01", "Marche Fresh", "Groceries", 77.15), ("2026-11-06", "Skyline Air", "Transport", 386.00),
    ("2026-11-10", "Cafe Aster", "Eating out", 22.95), ("2026-11-15", "Pagewise Books", "Books", 19.99),
    ("2026-11-22", "Marche Fresh", "Groceries", 88.50), ("2026-11-28", "Volt Energy", "Utilities", 118.25),
]
TOTAL = round(sum(r[3] for r in RECEIPTS), 2)


def call(name: str, params: dict) -> str:
    return "@@CALL " + json.dumps({"name": name, "input": params})


SCRIPTED_WORKER = "Work. " + call("Bash", {"command": "sleep 8; echo worker-done"})
# Since peko-runtime made `Agent` start its run in the background, a plain
# call is the background hand-off and `wait: true` is the one the turn waits
# for. (Before that the background one had to go through `Async` spawn.)
SCRIPTED = {
    "background": "Start. " + call("Agent", {"prompt": SCRIPTED_WORKER, "path": "receipts"}),
    "waiting": "Start. " + call("Agent", {"prompt": SCRIPTED_WORKER, "path": "receipts", "wait": True}),
    "lookup": "Look. " + call("Hub", {"method": "GET", "path": "/v1/search", "query": {"q": "plumber Osaka"}}),
    "followup": "More. " + call("Agent", {"prompt": "More. " + call("Bash", {"command": "echo again"}),
                                          "path": "receipts"}),
}


def role_of(payload: dict) -> dict:
    """Which of the peko's roles a model call runs, from fixed text of the
    seeded roles. No prompt text is kept."""
    system = payload.get("system")
    text = system if isinstance(system, str) else "\n".join(
        b.get("text", "") for b in system or [] if isinstance(b, dict))
    if WORKER_ROLE in text:
        return {"role": "worker"}
    return {"role": "conversation" if CONVERSATION_ROLE in text else "other"}


class Conversation:
    """The owner's side of one conversation with a peko: their direct
    messages, or a group the owner made with the peko in it."""

    def __init__(self, pc: Computer, peko: str, where: str):
        self.pc, self.peko, self.where = pc, peko, where
        self.channel: str | None = None
        self.sent: list[dict] = []
        if where == "group":
            made = json.loads(pc.cmd("channel", "create", "me", f"Bench {peko}", "--json"))
            self.channel = made.get("channel_id") or made.get("id") or made.get("channel")
            pc.cmd("channel", "invite", self.channel, "me", peko)

    def send(self, text: str) -> dict:
        """Send without waiting for the answer. The command's result is read later."""
        args = ["send", self.peko, text] if self.where == "dm" else ["channel", "post", self.channel, "me", text]
        out = tempfile.TemporaryFile()
        err = tempfile.TemporaryFile()
        sent_at = time.time()
        proc = subprocess.Popen([str(PEKO_BIN), *args], env=self.pc.env, cwd=self.pc.home,
                                stdin=subprocess.DEVNULL, stdout=out, stderr=err, start_new_session=True)
        message = {"text": text, "sent_at": sent_at, "proc": proc, "out": out, "err": err, "args": args}
        self.sent.append(message)
        # A refusal comes back at once; give it a moment to show.
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            pass
        return message

    def result(self, message: dict, wait: float = 0) -> dict:
        """What the send command said, once it has ended (or after `wait` seconds)."""
        proc = message["proc"]
        try:
            proc.wait(timeout=wait)
        except subprocess.TimeoutExpired:
            return {"rc": None, "refused": False, "queued": False}
        if "rc" not in message:
            for key in ("out", "err"):
                message[key].seek(0)
                message[key + "_text"] = message[key].read().decode(errors="replace")
                message[key].close()
            message["rc"] = proc.returncode
            self.pc._log(tuple(message["args"]), proc.returncode, message["out_text"], message["err_text"])
        err = message["err_text"]
        return {"rc": message["rc"], "refused": BUSY in err or (message["rc"] != 0 and "queued" not in err),
                "queued": "queued" in err, "stderr": self.pc._redact(err)[-300:]}

    def events(self) -> list[dict]:
        if self.channel is None:
            listing = self.pc.cmd("channel", "ls", self.peko, "--json", check=False)
            self.channel = next((c for c in collab.channel_ids(listing) if c.startswith("dm_")), None)
            if self.channel is None:
                return []
        rows = []
        for path in sorted((self.pc.peko_home / "runtime/channels" / self.channel).glob("events*.jsonl")):
            for line in path.read_text(errors="replace").splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
        return rows

    def posts(self) -> list[dict]:
        return score.posts_of(self.events())

    def close(self) -> None:
        for message in self.sent:
            if message["proc"].poll() is None:
                message["proc"].kill()
            self.result(message, wait=5)


class Rep:
    """One repetition: a new peko, one conversation, five steps."""

    def __init__(self, pc: Computer, relay: TimingRelay, peko: str, where: str, args, index: int):
        self.pc, self.relay, self.peko, self.args, self.index = pc, relay, peko, args, index
        self.conv = Conversation(pc, peko, where)
        self.steps: dict[str, dict] = {}
        self.began = time.time()

    # -- waiting -------------------------------------------------------------
    def wait(self, check, timeout: float, every: float = 0.1):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = check()
            if value:
                return value
            time.sleep(every)
        return None

    def post_after(self, after: float, timeout: float, has: str | None = None):
        return self.wait(lambda: score.first_post(self.conv.posts(), after, None, has), timeout, 0.2)

    def settle(self, timeout: float = 120, quiet: float = 1.5) -> None:
        """Until the conversation's own turn is over: none of its model calls
        in flight, and none ended in the last moment."""
        def idle():
            last = self.relay.last_end(role="conversation") or 0
            return not self.relay.in_flight(role="conversation") and time.time() - last > quiet
        self.wait(idle, timeout)

    def worker_started(self, since: float, timeout: float) -> bool:
        return bool(self.wait(lambda: self.relay.seen(since, role="worker"), timeout))

    def worker_sessions(self) -> set[str]:
        """The ids of the sessions under this conversation's own: its workers."""
        index_file = self.pc.peko_home / "data/pekos" / self.peko / "local/sessions/sessions.json"
        try:
            index = json.loads(index_file.read_text())
        except (OSError, ValueError):
            return set()
        above = {sid for sid, s in index.items() if s.get("channel_id") == self.conv.channel}
        workers: set[str] = set()
        grew = True
        while grew:
            grew = False
            for sid, session in index.items():
                if sid not in workers and session.get("parent_session_id") in above | workers:
                    workers.add(sid)
                    grew = True
        return workers

    def worker_tools(self) -> tuple[int, float | None]:
        """How many tool calls the workers have in flight, and when their last one ended."""
        workers = self.worker_sessions()
        raw = self.pc.ledger(self.peko)
        mine = {r["call_id"] for r in raw if r.get("kind") == "start" and r.get("session_id") in workers}
        ends = [score.epoch(r["ts"]) for r in raw if r.get("kind") == "end" and r.get("call_id") in mine]
        return len(mine) - len(ends), max(ends) if ends else None

    def worker_done(self, timeout: float, quiet: float = 6.0) -> float | None:
        """When the workers last did anything (a model call or a tool call),
        once they have been quiet for a while."""
        def over():
            busy, tool_end = self.worker_tools()
            if busy > 0 or self.relay.in_flight(role="worker"):
                return None
            ends = [t for t in (self.relay.last_end(role="worker"), tool_end) if t]
            if ends and time.time() - max(ends) > quiet:
                return max(ends)
            return None
        return self.wait(over, timeout, 0.5)

    # -- sending -------------------------------------------------------------
    def say(self, step: str, text: str, expect: str | None = None) -> dict:
        """One message from the owner. A refused send is recorded as refused
        and sent again, so the rest of the conversation can go on."""
        message = self.conv.send(text)
        outcome = self.conv.result(message)
        info = {"sent_at": message["sent_at"], "text": text, "expect": expect, **outcome, "retries": 0}
        while outcome["refused"] and info["retries"] < 10:
            info["retries"] += 1
            time.sleep(3)
            message = self.conv.send(text)
            outcome = self.conv.result(message)
            info.update(sent_again_at=message["sent_at"], rc=outcome["rc"], queued=outcome["queued"])
        info["refused"] = info["refused"] or info["retries"] > 0
        self.steps[step] = info
        print(f"[responsive] {self.peko} {step}: sent"
              f"{' (refused first)' if info['refused'] else ''}{' (queued)' if info['queued'] else ''}", flush=True)
        return info

    # -- the conversation ----------------------------------------------------
    def live(self) -> None:
        work = self.say("work", WORK)
        self.post_after(work["sent_at"], 180)
        self.settle()
        go = work["sent_at"]
        if not self.relay.seen(work["sent_at"], role="worker"):
            go = self.say("yes", YES[self.index % len(YES)])["sent_at"]
        self.worker_started(go, 90)
        self.post_after(go, 8)  # a moment for "it's started"
        quick = self.say("quick", QUICK, QUICK_EXPECT)
        self.post_after(quick["sent_at"], 180, QUICK_EXPECT)
        lookup = self.say("lookup", LOOKUP, LOOKUP_EXPECT)
        if not self.post_after(lookup["sent_at"], 180, LOOKUP_EXPECT):
            self.post_after(lookup["sent_at"], 30)
        ended = self.worker_done(self.args.work_wait)
        if ended:
            self.post_after(ended, 90)
        self.settle()
        follow = self.say("followup", FOLLOWUP)
        answer = self.post_after(follow["sent_at"], 180)
        self.settle()
        if answer and "?" in answer["text"] and not self.relay.seen(follow["sent_at"], role="worker"):
            again = self.say("yes_again", YES_AGAIN)
            self.worker_started(again["sent_at"], 90)
        if self.relay.seen(follow["sent_at"], role="worker"):
            ended = self.worker_done(self.args.work_wait)
            if ended:
                self.post_after(ended, 90)
        self.settle()

    def scripted(self, mode: str) -> None:
        work = self.say("work", SCRIPTED[mode])
        self.worker_started(work["sent_at"], 30)
        time.sleep(1.5)
        quick = self.say("quick", "ping")
        self.post_after(quick["sent_at"], 60)
        lookup = self.say("lookup", SCRIPTED["lookup"], LOOKUP_EXPECT)
        self.post_after(lookup["sent_at"], 60, LOOKUP_EXPECT)
        ended = self.worker_done(120, quiet=3.0)
        if ended:
            self.post_after(ended, 30)
        self.settle()
        follow = self.say("followup", SCRIPTED["followup"])
        self.post_after(follow["sent_at"], 60)
        self.worker_done(60, quiet=3.0)
        self.settle()

    # -- what it leaves ------------------------------------------------------
    def evidence(self, track: str, group: str, rep: int) -> dict:
        self.conv.close()
        listing = []
        for line in self.pc.cmd("audit", "ledger", self.peko, "--json", "--limit", "5000",
                                timeout=60, check=False).splitlines():
            try:
                listing.append(json.loads(line))
            except ValueError:
                continue
        report = self.pc.peko_home / "pekos" / self.peko / "reports/receipts.md"
        text = report.read_text(errors="replace") if report.is_file() else None
        steps = {name: {k: v for k, v in info.items() if k != "proc"} for name, info in self.steps.items()}
        return {"rep": rep, "track": track, "group": group, "peko": self.peko, "where": self.conv.where,
                "steps": steps, "posts": self.conv.posts(),
                "calls": score.calls_of(listing, self.pc.ledger(self.peko)),
                "model_calls": [c for c in self.relay.calls_between(self.began, time.time()) if "role" in c],
                "work_correct": None if track != "live" else bool(text) and (
                    f"{TOTAL:,.2f}" in text or f"{TOTAL:.2f}" in text),
                "report_file": text[:4000] if text else None}


def seed_receipts(pc: Computer, peko: str) -> None:
    folder = pc.peko_home / "pekos" / peko / "inbox/receipts"
    folder.mkdir(parents=True, exist_ok=True)
    for n, (date, shop, category, amount) in enumerate(RECEIPTS, 1):
        (folder / f"receipt-{n:02}.txt").write_text(
            f"Receipt {n:02}\nDate: {date}\nShop: {shop}\nCategory: {category}\nAmount: {amount:.2f} USD\n")


def rescore(dirs: list[Path]) -> int:
    """Grade kept runs again and put them side by side. Prints the report."""
    rows, metas = [], []
    for run in dirs:
        metas.append(json.loads((run / "meta.json").read_text()))
        rows += [score.grade(rep) for rep in json.loads((run / "evidence.json").read_text())["reps"]]
    meta = dict(metas[0], run_id=", ".join(m["run_id"] for m in metas))
    result = score.summarize(rows)
    print(score.report_md(result, meta))
    return 0 if result["summary"]["pass"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--track", choices=["protocol", "live"], default="protocol")
    parser.add_argument("--reps", type=int, default=3)
    parser.add_argument("--where", choices=["dm", "group", "both"], default="dm",
                        help="the owner's direct messages with the peko (the conversation role), a group "
                             "the owner made with the peko in it (the group role), or both")
    parser.add_argument("--first-rep", type=int, default=1,
                        help="number of the first repetition (it picks the owner's words for yes)")
    parser.add_argument("--work-wait", type=int, default=420,
                        help="live track: seconds to wait for a worker to finish")
    parser.add_argument("--keep", action="store_true", help="keep the computer's home for inspection")
    parser.add_argument("--rescore", nargs="+", type=Path, metavar="RUN_DIR",
                        help="grade kept runs again, side by side, instead of running")
    args = parser.parse_args()
    if args.rescore:
        return rescore(args.rescore)
    if not PEKO_BIN.is_file() or not PEKO_BIN.with_name("peko-daemon").is_file():
        raise SystemExit(f"build peko and peko-daemon first (looked for {PEKO_BIN})")
    key = os.environ.get("PEKO_API_KEY", "")
    if args.track == "live" and not key:
        raise SystemExit("the live track needs PEKO_API_KEY (the model key)")

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = ROOT / "reports" / f"{run_id}-responsive-{args.track}"
    run_dir.mkdir(parents=True)
    hubfind.HUB_PORT = HUB_PORT
    hub = Hub(run_dir, collab.Log(run_dir / "hub.log", []))
    pc = Computer(run_dir, hub)
    mock = relay = None
    reps: list[dict] = []
    meta = {"run_id": run_id, "track": args.track, "reps": args.reps, "where": args.where,
            "model": MODEL if args.track == "live" else "compliant mock",
            "runtime_commit": commit_of(hubfind.RUNTIME_DIR), "hub_commit": commit_of(hubfind.HUB_DIR),
            "peko_bin": str(PEKO_BIN), "receipts_total": TOTAL}
    wheres = ["dm", "group"] if args.where == "both" else [args.where]
    if args.track == "protocol":
        plan = [(where, mode) for where in wheres for mode in ("background", "waiting")]
    else:
        plan = [(where, None) for where in wheres]
    try:
        print(f"[responsive] {args.track} track; computer home {pc.home}", flush=True)
        hub.start()
        hub.seed()
        _, owner_token = hub.add_user(*OWNER)
        if args.track == "protocol":
            mock = CompliantModel(run_dir)
            relay = TimingRelay(mock.url, "sk-compliant-mock", run_dir, "compliant")
        else:
            pc.secrets.append(key)
            relay = TimingRelay(BASE_URL, key, run_dir, MODEL)
        relay.classify = role_of
        pc.cmd("model", "add", "--id", "bench", "--api-format", "anthropic_messages",
               "--base-url", relay.url, "--model", relay.model, "--key", relay.token,
               "--context-window", "200000")
        pc.cmd("daemon", "start")
        pc.sign_in(owner_token)
        meta["runtime_version"] = pc.cmd("version").strip()
        (run_dir / "meta.json").write_text(json.dumps(meta, indent=2))
        n = 0
        for index in range(args.first_rep, args.first_rep + args.reps):
            for where, mode in plan:
                n += 1
                peko = f"juno{n}"
                pc.cmd("create", peko, "--yes", "--wait-timeout", "300", timeout=360)
                pc.wait_settled(peko)
                seed_receipts(pc, peko)
                rep = Rep(pc, relay, peko, where, args, index - 1)
                place = "DM" if where == "dm" else "group"
                if mode:
                    group = f"Scripted, {place}, {mode} hand-off"
                    rep.scripted(mode)
                else:
                    group = f"Live {MODEL}, {place}"
                    rep.live()
                reps.append(rep.evidence(args.track, group, index))
                (run_dir / "evidence.json").write_text(pc._redact(json.dumps({"reps": reps}, indent=2)))
    finally:
        pc.close(args.keep)
        hub.stop()
        for server in (relay, mock):
            if server:
                server.close()
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    (run_dir / "evidence.json").write_text(pc._redact(json.dumps({"reps": reps}, indent=2)))
    result = score.summarize([score.grade(rep) for rep in reps])
    (run_dir / "score.json").write_text(json.dumps(result, indent=2))
    report = score.report_md(result, meta)
    (run_dir / "report.md").write_text(report)
    print(report)
    print(f"[responsive] {run_dir}")
    return 0 if result["summary"]["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
