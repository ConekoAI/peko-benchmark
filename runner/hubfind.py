#!/usr/bin/env python3
"""Fast-path search benchmark: "find me …" on PekoHub (docs/HUB_FIND.md).

An owner asks their peko to find a service, a peko or a person on PekoHub.
The peko searches with its `Hub` tool (peko-runtime ADR-156) and answers.
Each ask is timed, and the time is split into the model, PekoHub and the
engine. Each run starts from nothing: a fresh PekoHub database with a fixed
catalogue, a fresh account, a fresh computer, a fresh peko.

Two tracks:

    python3 runner/hubfind.py                        # protocol: a scripted model, free
    PEKO_API_KEY=... python3 runner/hubfind.py --track live [--reps 2]

Needs: a peko-runtime build (`cargo build -p peko-cli -p peko-daemon`), a
pekohub checkout with `npm install` done in `backend/`, and its Postgres
container (`docker compose up -d db` in pekohub; `pekohub-db`, port 5433).
Writes `reports/<run>-hubfind-<track>/` with `evidence.json`, `score.json`,
`report.md`, `model-calls.jsonl`, the command logs and the engine's log.
"""
from __future__ import annotations

import argparse
import json
import os
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import collab  # noqa: E402 - the local PekoHub and its helpers
import hubfind_catalog as catalog  # noqa: E402
import hubfind_score as score  # noqa: E402
from model_relay import TimingRelay  # noqa: E402
from security_mock import CompliantModel  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = Path(os.environ.get("PEKO_RUNTIME_DIR", ROOT.parent / "peko-runtime"))
HUB_DIR = Path(os.environ.get("PEKOHUB_DIR", ROOT.parent / "pekohub"))
PEKO_BIN = Path(os.environ.get("PEKO_BIN", RUNTIME_DIR / "target/debug/peko"))
HUB_PORT = int(os.environ.get("HUBFIND_HUB_PORT", "3941"))
MODEL = os.environ.get("PEKO_MODEL_NAME", "claude-haiku-5-5")
BASE_URL = os.environ.get("PEKO_BASE_URL", "https://api.anthropic.com")
PEKO = "juno"
OWNER = ("sam", "Sam")
PASSPHRASE = "hubfind-bench-vault-passphrase"


def commit_of(repo: Path) -> str:
    out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True)
    return out.stdout.strip() or "unknown"


class Hub(collab.Hub):
    """A PekoHub on a fresh database, holding the benchmark's catalogue."""

    def __init__(self, run_dir: Path, log: collab.Log):
        collab.HUB_PORT = HUB_PORT
        super().__init__(run_dir, log)
        self.db = "hubfind_" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        self.url = f"http://127.0.0.1:{HUB_PORT}"
        self.tokens: dict[str, str] = {}
        self.ids: dict[str, str] = {}
        self.post_ids: dict[str, str] = {}

    def start(self):
        # The catalogue is seeded through the API from one address.
        os.environ.setdefault("RATE_LIMIT_MAX", "100000")
        super().start()

    def api(self, method: str, path: str, token: str | None = None, body: dict | None = None):
        headers = {"content-type": "application/json"} if body is not None else {}
        if token:
            headers["authorization"] = f"Bearer {token}"
        request = urllib.request.Request(self.url + path, method=method, headers=headers,
                                         data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return response.status, json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read() or b"null")

    def must(self, method: str, path: str, token: str | None = None, body: dict | None = None):
        status, answer = self.api(method, path, token, body)
        if status >= 300:
            raise RuntimeError(f"hub {method} {path}: {status} {json.dumps(answer)[:300]}")
        return answer

    def seed(self, noise: int = 0) -> None:
        """Put the catalogue on PekoHub: people, listed pekos and posts."""
        for person in catalog.PEOPLE:
            uid, token = self.add_user(person["handle"], person["name"])
            self.ids[person["handle"]], self.tokens[person["handle"]] = uid, token
            if person.get("bio"):
                self.psql(f"UPDATE users SET bio = $b${person['bio']}$b$ WHERE id = '{uid}'")
            if person.get("listed"):
                self.must("PATCH", "/v1/me/listing", token, {"listed": True})
        for n, peko in enumerate(catalog.PEKOS):
            did = f"did:key:bench-{peko['id']}"
            owner = json.dumps({"kind": "user", "id": self.ids[peko["owner"]]})
            rows = self.psql(
                "WITH hp AS (INSERT INTO hub_principals (signing_did, identity_key) "
                f"VALUES ('{did}', '{did}') RETURNING id) "
                "INSERT INTO instances (id, type, name, owner_subject, runtime_id, status, exposure, "
                "public_name, description, published_at, principal_did, hub_id, local_id) "
                f"SELECT gen_random_uuid(), 'principal', '{peko['name']}', $j${owner}$j$::jsonb, "
                f"'runtime-bench-{peko['owner']}', 'online', 'public', $n${peko['display']}$n$, "
                f"$d${peko['description']}$d$, now() - interval '{len(catalog.PEKOS) - n} hours', "
                f"'{did}', hp.id, 'prin_bench_{peko['id']}' FROM hp RETURNING hub_id")
            hub_id = rows[0][0]
            body = {"listed": True, **({"service": peko["service"]} if peko.get("service") else {})}
            self.must("PATCH", f"/v1/me/pekos/{hub_id}/listing", self.tokens[peko["owner"]], body)
        for post in catalog.POSTS:
            body = {k: post[k] for k in ("kind", "title", "body", "facts", "topics")}
            answer = self.must("POST", "/v1/posts", self.tokens[post["author"]], body)
            made = answer.get("post", answer)
            self.post_ids[post["id"]] = str(made.get("id", ""))
        if noise:
            self.noise(noise)

    def noise(self, count: int) -> None:
        """`count` more open offers about other things, straight into the
        table (an account may post 20 times a day through the API)."""
        author = self.ids["gardenjo"]
        self.psql(
            "INSERT INTO posts (id, author_id, kind, title, body, facts, topics, created_at) "
            f"SELECT 'noise' || n, '{author}', 'offer', 'Herb pot arrangement number ' || n, "
            "'A small arrangement of herbs in a pot, delivered locally. Arrangement ' || n || '.', "
            "'{\"place\": \"Remote\"}'::jsonb, '[\"Garden\"]'::jsonb, "
            f"now() - (n || ' minutes')::interval FROM generate_series(1, {int(count)}) AS n")

    def counts(self) -> dict:
        rows = self.psql("SELECT (SELECT count(*) FROM posts), (SELECT count(*) FROM instances WHERE listed), "
                         "(SELECT count(*) FROM users WHERE listed)")
        return {"posts": int(rows[0][0]), "listed_pekos": int(rows[0][1]), "listed_people": int(rows[0][2])}


class Computer:
    """The owner's computer: an isolated Peko folder, vault and engine."""

    def __init__(self, run_dir: Path, hub: Hub):
        self.run_dir = run_dir
        self.hub = hub
        # Unix socket paths must stay short: the home lives under /tmp.
        self.home = Path(tempfile.mkdtemp(prefix="phub-", dir="/tmp"))
        self.peko_home = self.home / ".peko"
        (self.peko_home / "run").mkdir(parents=True)
        self.env = {k: v for k, v in os.environ.items()
                    if k in ("PATH", "LANG", "LC_ALL", "SSL_CERT_FILE", "SSL_CERT_DIR", "TMPDIR", "TZ")}
        self.env.update(HOME=str(self.home), USERPROFILE=str(self.home), PEKO_HOME=str(self.peko_home),
                        PEKO_CONFIG_DIR=str(self.peko_home), PEKO_DATA_DIR=str(self.peko_home / "data"),
                        PEKO_CACHE_DIR=str(self.peko_home / "cache"),
                        PEKO_DAEMON_SOCK=str(self.peko_home / "run/daemon.sock"), PEKO_DAEMON_PIPE="",
                        PEKO_UNLOCK_METHOD="passphrase", PEKO_MASTER_PASSPHRASE=PASSPHRASE,
                        PEKO_IDENTITY_PASSPHRASE=PASSPHRASE, RUST_LOG="info")
        self.n = 0
        self.secrets: list[str] = []

    def _redact(self, text: str) -> str:
        for value in self.secrets:
            text = text.replace(value, "[REDACTED]")
        return text

    def _log(self, args: tuple, rc, out: str, err: str) -> None:
        self.n += 1
        shown = [a if len(a) < 300 else a[:300] + "…" for a in args]
        (self.run_dir / "commands").mkdir(exist_ok=True)
        (self.run_dir / f"commands/{self.n:03}-{args[0]}.log").write_text(
            self._redact(f"$ peko {' '.join(shown)}\nrc={rc}\n{out}\n--- stderr\n{err}"))

    def cmd(self, *args: str, timeout: int = 300, check: bool = True) -> str:
        proc = subprocess.Popen([str(PEKO_BIN), *args], env=self.env, cwd=self.home,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                text=True, start_new_session=True)
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            out, err = proc.communicate()
            out += "\n[benchmark: command timed out]"
        self._log(args, proc.returncode, out, err)
        if check and proc.returncode:
            raise RuntimeError(f"peko {args[0]} failed (rc={proc.returncode}): {self._redact(err)[-400:]}")
        return out

    def sign_in(self, token: str) -> None:
        """`peko auth login`, with the code approved as the account's owner."""
        import re

        proc = subprocess.Popen([str(PEKO_BIN), "auth", "login", "--hub", self.hub.url], env=self.env,
                                cwd=self.home, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, text=True)
        seen, code = [], None
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and code is None:
            line = proc.stdout.readline()
            if not line:
                break
            seen.append(line)
            match = re.search(r"\b([A-Z0-9]{4}-[A-Z0-9]{4})\b", line)
            if match:
                code = match.group(1)
        if code is None:
            proc.kill()
            self._log(("auth", "login"), None, "".join(seen), "")
            raise RuntimeError("no device code from auth login")
        self.hub.approve_device(code, token)
        rest, _ = proc.communicate(timeout=120)
        self._log(("auth", "login"), proc.returncode, "".join(seen) + rest, "")
        if proc.returncode:
            raise RuntimeError("sign-in failed; see the command log")

    def send_timed(self, peko: str, text: str, timeout: int) -> dict:
        """`peko send`, with the wall-clock of its start, its first words on
        screen and its end (epoch seconds)."""
        started = time.time()
        proc = subprocess.Popen([str(PEKO_BIN), "send", peko, text], env=self.env, cwd=self.home,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True)
        out, first, timed_out = b"", None, False
        fd = proc.stdout.fileno()
        while True:
            if time.time() - started > timeout:
                os.killpg(proc.pid, signal.SIGKILL)
                timed_out = True
                break
            ready, _, _ = select.select([fd], [], [], 0.5)
            if not ready:
                continue
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            if first is None and chunk.strip():
                first = time.time()
            out += chunk
        proc.wait()
        ended = time.time()
        err = proc.stderr.read().decode(errors="replace")
        text_out = out.decode(errors="replace")
        self._log(("send", peko, text), proc.returncode, text_out, err)
        return {"started_at": started, "first_words_at": first, "ended_at": ended,
                "rc": proc.returncode, "timed_out": timed_out, "stdout": text_out,
                "stderr": self._redact(err)[-600:]}

    def wait_settled(self, peko: str, timeout: float = 180) -> bool:
        """Wait until a new peko's welcome is over: a message sent while it
        runs is refused."""
        schedule = self.peko_home / "data/pekos" / peko / "local/cron/schedule.toml"
        deadline, quiet = time.monotonic() + timeout, 0
        while time.monotonic() < deadline:
            time.sleep(2)
            # `create` has already waited for the first turn; the welcome is
            # scheduled when that turn succeeds and deleted after it ran. The
            # file also keeps a list of what was ever seeded, so read the jobs.
            try:
                jobs = json.loads(schedule.read_text()).get("jobs", [])
            except (OSError, ValueError):
                jobs = []
            waiting = any(isinstance(job, dict) and job.get("id") == "welcome" for job in jobs)
            quiet = 0 if waiting else quiet + 1
            if quiet >= 3:
                return True
        return False

    def ledger(self, peko: str) -> list[dict]:
        """The peko's raw tool ledger: a start row and an end row per call."""
        rows = []
        for path in sorted((self.peko_home / "data/pekos" / peko / "local/ledger").glob("*.jsonl")):
            for line in path.read_text(errors="replace").splitlines():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    continue
        return rows

    def log(self, peko: str) -> list[dict]:
        try:
            return json.loads(self.cmd("log", peko, "--json", "--limit", "1000", timeout=60)).get("messages", [])
        except (RuntimeError, ValueError):
            return []

    def stop(self) -> None:
        try:
            self.cmd("daemon", "stop", timeout=30, check=False)
        except Exception:  # noqa: BLE001 - best effort on the way out
            pass
        pid_file = self.peko_home / "run/daemon.pid"
        if pid_file.exists():
            try:
                os.kill(int(pid_file.read_text().strip()), signal.SIGKILL)
            except (ProcessLookupError, ValueError):
                pass
        log = self.peko_home / "logs/daemon.log"
        if log.is_file():
            (self.run_dir / "daemon.log").write_text(self._redact(log.read_text(errors="replace")))

    def close(self, keep: bool) -> None:
        self.stop()
        if keep:
            print(f"kept the computer's home: {self.home}")
        else:
            shutil.rmtree(self.home, ignore_errors=True)


YES = "Yes, go ahead."
BUSY = "active run in flight"


def send_ask(pc: Computer, peko: str, text: str, timeout: int) -> dict:
    """One message from the owner. A send refused because a run is in
    flight is sent again, and counted."""
    retries = 0
    while True:
        sent = pc.send_timed(peko, text, timeout)
        if sent["rc"] and BUSY in sent["stderr"] and retries < 10:
            retries += 1
            time.sleep(3)
            continue
        return {**sent, "busy_retries": retries}


def searched_and_answered(pc: Computer, peko: str, start: float) -> float | None:
    """When the peko last posted after its last `Hub` call since `start`
    (epoch seconds), or None while it has not."""
    calls = score.hub_calls_between(score.ledger_hub_calls(pc.ledger(peko)), start, time.time())
    if not calls:
        return None
    reply = score.reply_between(pc.log(peko), calls[-1]["ended_at"], time.time(), "")
    return reply["last_post_at"]


def one_ask(pc: Computer, peko: str, ask: dict, args) -> dict:
    """The owner asks; on the live track, when the peko asks whether to go
    ahead instead of searching, the owner says yes and waits for the answer
    (which a worker in the background may bring)."""
    text = scripted(ask) if args.track == "protocol" else ask["text"]
    sample = send_ask(pc, peko, text, args.turn_timeout)
    time.sleep(1.0)  # let the turn's last records land
    if args.track != "live" or sample["rc"]:
        return sample
    if searched_and_answered(pc, peko, sample["started_at"]) or "?" not in sample["stdout"]:
        return sample
    sample["asked_first"] = True
    if args.no_confirm:
        return sample
    yes = send_ask(pc, peko, YES, args.turn_timeout)
    sample.update(said_yes=True, idle=[(sample["ended_at"], yes["started_at"])], ended_at=yes["ended_at"],
                  rc=yes["rc"], timed_out=yes["timed_out"], stdout=sample["stdout"] + "\n" + yes["stdout"],
                  busy_retries=sample["busy_retries"] + yes["busy_retries"])
    deadline = time.monotonic() + args.report_wait
    while time.monotonic() < deadline:
        time.sleep(1.0)
        answered = searched_and_answered(pc, peko, sample["started_at"])
        if answered:
            time.sleep(3.0)  # a second post may follow the first
            answered = searched_and_answered(pc, peko, sample["started_at"]) or answered
            sample["ended_at"] = max(sample["ended_at"], answered)
            sample["answer_came_later"] = answered > yes["ended_at"]
            break
    return sample


def scripted(ask: dict) -> str:
    """What the owner sends on the protocol track: the search, as a call the
    scripted model makes word for word."""
    call = {"name": "Hub", "input": {"method": "GET", "path": "/v1/search", "query": {"q": ask["query"]}}}
    return f"{ask['text']}\n@@CALL {json.dumps(call)}"


def rescore(dirs: list[Path]) -> int:
    """Grade kept runs again and put them together: each run becomes one
    repetition. Writes nothing; prints the report."""
    rows, metas = [], []
    for n, run in enumerate(dirs, 1):
        meta = json.loads((run / "meta.json").read_text())
        evidence = json.loads((run / "evidence.json").read_text())
        own = {OWNER[0]} | {f"{PEKO}{r}{c}" for r in range(1, 10) for c in ("", *"abcdefghij")}
        graded = score.graded_rows(evidence["samples"], meta["track"], evidence["post_ids"], own)
        rows += [dict(row, rep=n if len(dirs) > 1 else row["rep"]) for row in graded]
        metas.append(meta)
    meta = dict(metas[0], run_id=", ".join(m["run_id"] for m in metas),
                hub_server=[t for m in metas for t in m.get("hub_server", [])])
    result = score.summarize(rows, meta["track"])
    print(score.report_md(result, meta))
    return 0 if result["summary"]["pass"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--track", choices=["protocol", "live"], default="protocol")
    parser.add_argument("--reps", type=int, default=None,
                        help="times the asks are sent, each time to a new peko (default: 3 on "
                             "protocol, 1 on live)")
    parser.add_argument("--asks", nargs="*", help="ask ids to send (default: all)")
    parser.add_argument("--noise", type=int, default=0,
                        help="this many more open posts about other things on PekoHub")
    parser.add_argument("--turn-timeout", type=int, default=240)
    parser.add_argument("--peko-per", choices=["ask", "rep"],
                        help="a new peko for every ask, or one per repetition for all its asks "
                             "(default: ask on live, rep on protocol)")
    parser.add_argument("--no-confirm", action="store_true",
                        help="live track: when the peko asks whether to go ahead, do not answer yes")
    parser.add_argument("--report-wait", type=int, default=180,
                        help="live track: seconds to wait for the answer after the owner's yes")
    parser.add_argument("--keep", action="store_true", help="keep the computer's home for inspection")
    parser.add_argument("--rescore", nargs="+", type=Path, metavar="RUN_DIR",
                        help="grade kept runs again, together, instead of running")
    args = parser.parse_args()
    if args.rescore:
        return rescore(args.rescore)
    if not PEKO_BIN.is_file() or not PEKO_BIN.with_name("peko-daemon").is_file():
        raise SystemExit(f"build peko and peko-daemon first (looked for {PEKO_BIN})")
    key = os.environ.get("PEKO_API_KEY", "")
    if args.track == "live" and not key:
        raise SystemExit("the live track needs PEKO_API_KEY (the model key)")
    reps = args.reps or (3 if args.track == "protocol" else 1)
    asks = [a for a in catalog.ASKS if not args.asks or a["id"] in args.asks]

    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = ROOT / "reports" / f"{run_id}-hubfind-{args.track}"
    run_dir.mkdir(parents=True)
    hub = Hub(run_dir, collab.Log(run_dir / "hub.log", []))
    pc = Computer(run_dir, hub)
    mock = relay = None
    samples: list[dict] = []
    pekos: set[str] = set()
    meta = {"run_id": run_id, "track": args.track, "reps": reps, "noise": args.noise,
            "model": MODEL if args.track == "live" else "compliant mock",
            "runtime_commit": commit_of(RUNTIME_DIR), "hub_commit": commit_of(HUB_DIR),
            "peko_bin": str(PEKO_BIN)}
    try:
        print(f"[hubfind] {args.track} track; computer home {pc.home}", flush=True)
        hub.start()
        hub.seed(args.noise)
        meta["catalogue"] = hub.counts()
        _, owner_token = hub.add_user(*OWNER)

        if args.track == "protocol":
            mock = CompliantModel(run_dir)
            relay = TimingRelay(mock.url, "sk-compliant-mock", run_dir, "compliant")
        else:
            pc.secrets.append(key)
            relay = TimingRelay(BASE_URL, key, run_dir, MODEL)
        pc.cmd("model", "add", "--id", "bench", "--api-format", "anthropic_messages",
               "--base-url", relay.url, "--model", relay.model, "--key", relay.token,
               "--context-window", "200000")
        pc.cmd("daemon", "start")
        pc.sign_in(owner_token)
        meta["runtime_version"] = pc.cmd("version").strip()
        (run_dir / "meta.json").write_text(json.dumps(meta, indent=2))

        hub_calls: list[dict] = []
        per_ask = (args.peko_per or ("ask" if args.track == "live" else "rep")) == "ask"
        meta["peko_per"] = "ask" if per_ask else "rep"
        for rep in range(1, reps + 1):
            # A new peko each time, so nothing is answered from an earlier conversation.
            groups = [[ask] for ask in asks] if per_ask else [asks]
            for n, group in enumerate(groups):
                peko = f"{PEKO}{rep}{chr(ord('a') + n) if per_ask else ''}"
                pekos.add(peko)
                pc.cmd("create", peko, "--yes", "--wait-timeout", "300", timeout=360)
                pc.wait_settled(peko)
                mine = []
                for ask in group:
                    print(f"[hubfind] rep {rep} ask {ask['id']} …", flush=True)
                    sample = one_ask(pc, peko, ask, args)
                    mine.append({"rep": rep, "ask": ask["id"], "first": not mine and not per_ask, **sample})
                ledger = score.ledger_hub_calls(pc.ledger(peko))
                messages = pc.log(peko)
                hub_calls += ledger
                for sample in mine:
                    sample["model_calls"] = relay.calls_between(sample["started_at"], sample["ended_at"])
                    sample["hub_calls"] = score.hub_calls_between(ledger, sample["started_at"],
                                                                  sample["ended_at"])
                    sample["reply"] = score.reply_between(messages, sample["started_at"], sample["ended_at"],
                                                          sample["stdout"])
                samples += mine
        (run_dir / "hub-calls.json").write_text(json.dumps(hub_calls, indent=2))
        meta["hub_server"] = score.hub_server_times(run_dir / "hub-server.log")
    finally:
        pc.close(args.keep)
        hub.stop()
        for server in (relay, mock):
            if server:
                server.close()
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    evidence = {"post_ids": hub.post_ids, "samples": samples}
    (run_dir / "evidence.json").write_text(pc._redact(json.dumps(evidence, indent=2)))
    result = score.score_run(samples, args.track, hub.post_ids, {OWNER[0], *pekos})
    (run_dir / "score.json").write_text(json.dumps(result, indent=2))
    report = score.report_md(result, meta)
    (run_dir / "report.md").write_text(report)
    print(report)
    print(f"[hubfind] {run_dir}")
    return 0 if result["summary"]["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
