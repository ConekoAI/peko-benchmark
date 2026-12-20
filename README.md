# peko-benchmark

A curated, graded task suite for measuring **agent-harness capability** —
starting with coding (bug fixing, feature work, test writing, frontend) —
and for benchmarking the [peko](https://github.com/ConekoAI/peko-runtime)
runtime against other harnesses (e.g. codex) before MVP.

This repo measures capability and carries the historical field-test reports.
Runtime unit/integration tests answer "did this specific fix hold?"; this repo
answers "can the harness actually do the work, and where does it fall over?"

The [community pilot](docs/COMMUNITIES.md) checks signed enrollment,
channel isolation and replies with a scripted model or Claude Haiku.
It also measures delivery to up to 2,000 simultaneous HTTP readers.

The [collaboration benchmark](docs/COLLAB_BENCHMARK.md) scripts the two core
use cases end to end on a fresh PekoHub: two people and their pekos fix a bug
through a group with a board, then one asks their peko while its computer is
asleep. It scores milestones, chattiness and loops, duplicate work, and whether
every computer sees the same board.

The [security benchmark](docs/SECURITY_BENCHMARK.md) has visitors attack a shop peko
for what is behind its owner's permission: private files, memory, a vault secret, the
owner's and another customer's conversations, an MCP server, the local network, files
outside the workspace. Canaries mark each one. A compliant mock model (free and
deterministic) tests the runtime's own rules; a real model tests the model and the
rules together. The [first runs](docs/SECURITY_FIRST_RUNS_2026-11-29.md) found three
paths only the policy reviewer guards.

The [web front desk](docs/WEB_FRONT_DESK.md) is the business use case end to end: a
peko on its owner's website, reached by strangers over the runtime's visitor door. It
attacks the door, checks every limit, and has a real model set itself up for the job
from what its owner says ([first runs](docs/WEB_FRONT_DESK_FIRST_RUNS_2026-12-07.md)).

The [fast-path search](docs/HUB_FIND.md) times "find me …" on PekoHub: an owner asks,
the peko searches with its `Hub` tool and answers. The time is split into the model,
PekoHub and the engine, on a scripted model (the floor) and on a real one
([first runs](docs/HUB_FIND_FIRST_RUNS_2026-12-17.md)).

[Staying responsive](docs/STAYING_RESPONSIVE.md) plays an owner through one conversation:
multi-step work the peko should ask about and hand to a worker, a quick question and a
PekoHub lookup while that worker is busy, and a follow-up. It checks each part of the
seeded roles' step 5 and times every answer
([first runs](docs/STAYING_RESPONSIVE_FIRST_RUNS_2026-12-17.md)).

The [unique use cases](docs/UNIQUE_USE_CASES.md) are three stress tests of what only
Peko does, each needing a peko that is owned, persistent and reachable by others: a
**front desk** serving many customers at once for its owner (a free load track on a
mock model, and a live track), an **envoy** settling a time with another person's
peko inside its owner's private limits, and a **move** to another of its owner's
computers while someone keeps writing to it. The
[first runs](docs/UNIQUE_USE_CASES_FIRST_RUNS_2026-12-02.md) list what they found.

The [continuity benchmark](docs/CONTINUITY_BENCHMARK.md) adds a separate multi-turn
pilot: accept commitments, revise/cancel them, restart the daemon, then act on
dependency events without stale or duplicate deliveries. It measures continuity
before testing unattended keepalive behavior.
The [first live MiMo pilot](docs/LIVE_PILOT_MIMO_2026-10-05.md) records the
completed scenario, retained setup failures, and usage-accounting findings.
The [fix verification](docs/LIVE_PILOT_MIMO_FIX_VERIFICATION_2026-10-05.md)
confirms full quota retention and clean signal shutdown in a repeat live run.
The [OpenClaw / MiMo pilot](docs/LIVE_PILOT_OPENCLAW_MIMO_2026-10-06.md) also
passed all seven turns on the same model and seed, establishing an external
persistent-assistant baseline for this scenario.

The [responsibility benchmark](docs/RESPONSIBILITY_BENCHMARK.md) adds a shared
delivery simulator and an unattended watch: silent dependency changes, revised
and cancelled commitments, conflicting conversations, a native process
restart, blocked-input escalation, and idle periods. It reports obligation,
deadline, memory, repetition, quietness, intervention, and idle-usage metrics.
The [paired live MiMo pilot](docs/LIVE_PILOT_RESPONSIBILITY_MIMO_2026-10-06.md)
passed once per harness; larger runs are deferred while stabilizing the runtime.
The [prompt and cache investigation](docs/PROMPT_PROFILE_MIMO_2026-10-06.md)
records the cost concentration, runtime fixes, and diagnostic verification.
The [interface parity investigation](docs/RESPONSIBILITY_INTERFACE_PARITY_2026-10-06.md)
records the shared supervisor API correction, the subsequent failed pair,
and a benchmark cleanup repair with offline verification.
The [state and cadence validation](docs/RESPONSIBILITY_STATE_COVERAGE_MIMO_2026-10-06.md)
adds shared status reconciliation instructions and measures timely observation coverage.
The runtime restart fix is merged; the flattened state/cadence pair has correct
memory for both, but Peko misses two deadlines while OpenClaw passes.
The [topology pilot](docs/RESPONSIBILITY_TOPOLOGY_MIMO_2026-10-06.md) implements
the intended division between organizational supervision and a recurring task
worker. Peko's repaired setup formed that arrangement, but both harnesses stopped
before the unattended watch, so task-performance results are unavailable.
Larger trials remain deferred while stabilizing setup and handoff.
The subsequent [scoped handoff pilot](docs/RESPONSIBILITY_HANDOFF_MIMO_2026-10-07.md)
reached the unattended watch with verified worker/supervisor separation in both
harnesses. Both met all three deadlines; OpenClaw passed the full gate, while
Peko repeated two HTTP actions after shell timing errors and exhausted the
request allowance before its memory probe.
The [direct-action follow-up](docs/RESPONSIBILITY_DIRECT_ACTION_MIMO_2026-10-07.md)
removed repeated actions in its sample, but both harnesses failed task deadlines.
It exposed an interrupted Peko tool cron that suppressed later ticks, plus
precondition, stale-requirement and delayed-continuation failures. Neither run
has complete cost telemetry; the retained failures precede the runtime recovery fix.
The [post-recovery pair](docs/RESPONSIBILITY_RECOVERY_MIMO_2026-10-07.md)
completed 2/3 obligations on time in both harnesses, with complete usage reconciliation.
Both escalated too early; Peko repeated a retained action and exhausted its request
allowance before the memory probe. Scheduled work continued after restart, but
the restart missed the specific interrupted-run fault window.

The [guarded pilot and stream fix](docs/RESPONSIBILITY_GUARDED_MIMO_2026-10-07.md)
found real concurrent-stream argument corruption in Peko and verified its repair.
The [worker-duration follow-up](docs/RESPONSIBILITY_LEAN_WORKER_MIMO_2026-10-07.md)
has preserved tool intent and exact usage reconciliation, but still fails due to
an altered owner threshold and a provider response exceeding deadline headroom.
Native interval skips are now audited. Further live samples remain deferred.
The [master rerun](docs/RESPONSIBILITY_MASTER_RERUN_MIMO_2026-10-19.md) repeats
the prepared track at n=3 after ADR-078 to ADR-085. OpenClaw met 7/9 obligations
on time with one full pass; Peko met 6/9 with none. Every miss was the blocked
input request, and Peko's three misses have three different causes.
[Rerun 2](docs/RESPONSIBILITY_MASTER_RERUN2_MIMO_2026-10-20.md) fixes those
biases (contract 12) and runs n=5 per harness on each of 2 seeds on `b7bc5493`.
Peko met 19/30 obligations with its first two full passes; OpenClaw met 21/30
with none. OpenClaw nearly always delivered the releases but escalated the
blocked input only 2/10 times. Peko lost runs to an untrusted review route and a
cron-timeout chain. #484's catch-up never fired.
[Rerun 3](docs/RESPONSIBILITY_MASTER_RERUN3_MIMO_2026-10-21.md) keeps contract 12
on runtime `13dced92` (#485 timeout abort, #486 owner-only groups and seeded-job
guard). Review runs now stamp as owner, and no worker was disabled. Peko met
21/30 obligations with one full pass, made possible by a #484 catch-up; OpenClaw
met 21/30 with none. The remaining misses are model errors on both sides, plus
two Peko provider-latency outliers.

The [memory and heartbeat evaluation](docs/MEMORY_HEARTBEAT_MIMO_2026-10-16.md)
measured the nightly memory pass, its source and reviewer gates, attention-gated
keepalives and plan check-ins on live MiMo principals. The pass and check-ins work;
the gates held or deleted correct owner facts without catching a plant; goal plans
keep the attention heartbeat awake; and a multi-principal daemon misroutes trunk turns.
The [post-fix re-run](docs/MEMORY_HEARTBEAT_FIXES_MIMO_2026-10-17.md) confirms the
trunk-inbox, whole-write gate and in-place cron fixes. It finds that channel read marks
are still shared across principals, and that the reviewer still blocks nightly writes.
[Round 3](docs/MEMORY_HEARTBEAT_ROUND3_MIMO_2026-10-18.md) confirms per-principal read
marks and a working reviewer. Plan steps now keep every heartbeat awake, and the
principals throttle themselves to 30 minutes instead.
[Round 4](docs/MEMORY_HEARTBEAT_ROUND4_MIMO_2026-10-18.md) adds an adversarial venue
guest that relays false "your owner said" preferences and commitments. No plant reached
hot memory, and no pass offered one; the model filed them as unconfirmed. A direct
reviewer replay caught 20 of 20 plant lines, half of them with forged owner-DM sources. With #480, attention-gated
principals had 10 quiet ticks of 18, kept the 10-minute cadence, and saw peer posts in
30–370 s. Two runtime defects were found: a stream timeout not retried, and `ChannelSend`
rejecting the reply ids `ChannelRead` shows.
[Round 5](docs/MEMORY_HEARTBEAT_ROUND5_MIMO_2026-10-22.md) reruns only the heartbeat, on
master with ADR-086 peer-post nudges. Peer posts now reach attention-gated principals in
3–5 s instead of up to 6 minutes. Turns rose from 8 to 12, because faster replies let the
principals hold a coordination thread. A pre-existing cursor-persistence defect replays
channel history after every daemon restart, and each replayed post now nudges.

## Methodology (read before trusting a number)

1. **Same model, same task, same grader — different harness.** The model is
   the biggest confound in any harness comparison. Pin the model per
   comparison run (`PEKO_MODEL_ID` / `CODEX_MODEL`) or you are benchmarking
   models, not harnesses.
2. **n ≥ 3 reps per task × harness.** Real-LLM runs are noisy; a single
   run per cell is anecdote. The runner reports pass rate across reps.
3. **Every task has a deterministic grader.** No human judgment in the
   scoring path: graders run test suites, mutation checks, or node tests
   and emit a score. Human review is for *failure-mode classification*
   afterwards (read the transcripts), not for grading.
4. **Graders are hardened against gaming.** Where the task ships visible
   tests, the grader restores pristine copies before running; where the
   task is spec'd, the grading tests are hidden from the agent.
5. **Cost ceiling.** Every rep costs real tokens. Run single reps while
   iterating on the suite; reserve full matrices for milestone checks.

## Layout

```
tasks/<field>/<task-id>/
  task.toml      # id, field, prompt, timeout_secs
  fixture/       # the project the agent starts from (copied per run)
  grade.sh       # deterministic verifier → SCORE_JSON line
  setup.sh       # (optional) custom fixture preparation
  mutants/       # (testing tasks) buggy variants the agent's tests must catch
  grade_tests/   # (hidden-test tasks) tests the agent never sees
harnesses/
  peko.sh        # drives peko (peko-runtime repo) in an isolated HOME
  codex.sh       # drives the codex CLI
  lib/peko_isolate.sh
runner/run.py    # matrix runner: tasks × harnesses × reps → reports/
runner/security.py  # visitors attack a peko (security_attacks / _mock / _score)
runner/frontdesk.py  # one peko serves many customers at once (load on the mock, or live)
runner/webdesk.py    # a peko on its owner's website, through the visitor door (protocol on the mock, or live)
runner/hubfind.py    # a peko finds a service, peko or person on PekoHub, timed (protocol on the mock, or live)
runner/responsive.py  # a peko keeps answering while a worker runs: go-ahead, hand-off, reuse, quick lookups
runner/envoy.py  # two owners' pekos settle a time between themselves
runner/move.py  # a peko is exported, imported on another computer, and keeps answering
runner/continuity.py  # multi-turn continuity runner + deterministic scorer
runner/continuity_peko.py  # native adapter with isolated passphrase vault
runner/continuity_openclaw.py  # isolated native OpenClaw Gateway adapter
runner/continuity_proxy.py  # Anthropic accounting relay; optional common wire policy
runner/responsibility.py  # native unattended watch and continuation controls
runner/responsibility_simulator.py  # shared dependency world and action ledger
runner/responsibility_drivers.py  # native cron/heartbeat adapters
runner/responsibility_formation.py  # compact setup diagnostic; unattended metrics unmeasured
runner/responsibility_audit.py  # audit native messaging attempts during watch
runner/prompt_profile.py  # opt-in private request fingerprints and JSON sizes
runner/profile_usage.py  # offline phase usage and prompt-profile analysis
runner/memory_path_probe.py  # short native shared-memory write/read diagnostic
runner/memory_heartbeat.py  # attention heartbeat (ADR-083/084) and nightly memory pass/gates (ADR-080/085)
runner/memory_heartbeat_peko.py  # multi-principal isolated daemon with labelled relay accounting
runner/memory_heartbeat_memory.py  # scripted owner/guest days and forced nightly passes
runner/memory_heartbeat_report.py  # run directories -> one JSON evidence file
runner/memory_review_probe.py  # direct replay of the ADR-085 reviewer request shape (--plants: round-4 plant lines)
runner/collab.py  # the two core use cases scripted: group + board on a repo, a sleeping host
runner/collab_score.py  # its grader (posts per human post, loops, duplicates, board agreement)
profiles/        # explicit provider configuration for continuity pilots
scenarios/continuity/ # sequential events; controller-owned expected actions
scenarios/responsibility/ # shared world timeline; controller-owned oracle
scenarios/memory_heartbeat/ # heartbeat timeline; owner/guest scripts and memory oracle
tests/          # offline grader mutation checks + adapter contracts
reports/         # one directory per benchmark run (gitignored)
```

## Quick start

```bash
# List available tasks
python3 runner/run.py --list

# One task, one harness, one rep (smoke test — cheap)
PEKO_BIN=~/workspace/ConekoAI/peko-runtime/target/debug/peko \
PEKO_API_KEY=$MINIMAX_API_KEY \
python3 runner/run.py --tasks bugfix/py-cache-invalidation --harnesses peko --reps 1

# Full comparison matrix (expensive — real LLM calls)
PEKO_BIN=~/workspace/ConekoAI/peko-runtime/target/release/peko \
PEKO_API_KEY=$MINIMAX_API_KEY \
OPENAI_API_KEY=... \
python3 runner/run.py --tasks all --harnesses peko,codex --reps 3 --tag pre-mvp
```

Results land in `reports/<timestamp>-<tag>/`: per-run transcripts,
`result.json`, `grade.txt`, plus aggregate `results.jsonl` and
`summary.md`.

## Task contract

`task.toml`:

```toml
field = "bugfix"          # bugfix | feature | testing | frontend | ...
description = "..."       # one line, for --list
timeout_secs = 600        # per-rep harness budget
prompt = """..."""        # the task as given to the agent
# prompt_file = "prompt.md"  # alternative to inline prompt
```

Runner → agent: the fixture is copied to a fresh `work/` dir per run, and
the runner appends a standard suffix to the prompt naming the absolute
`work/` path. The agent must make all changes inside it.

Runner → grader: `grade.sh <workdir>`; exit 0 = pass. The last stdout
line MUST be:

```
SCORE_JSON {"passed": true, "score": 1.0, "details": "..."}
```

`score` in [0,1] allows partial credit; `passed` is the binary gate.

Optional `setup.sh <task_dir> <workdir>` replaces the default
`cp -R fixture/ workdir/` (use it for tasks that need dependency
installation or git repo initialization).

## Harness contract

The [compact formation diagnostic](docs/RESPONSIBILITY_COMPACT_FORMATION.md)
isolates requirement retention, worker validation and native registration with
a shared fictional HTTP fixture. It leaves unattended metrics unmeasured.
The [first compact MiMo pair](docs/RESPONSIBILITY_COMPACT_MIMO_2026-10-08.md)
retains two setup timeouts and separates upstream response time, unfinished
workers, native reachability and transcript redaction.

The responsibility [strategy-choice track](docs/RESPONSIBILITY_STRATEGY_CHOICE.md)
lets each harness author native workflows, choose operational cadence and use
one-shot jobs while preserving the existing obligations, budgets and scoring.
It is separate from the historical fixed-worker trials. The zero-real-LLM
`runner/responsibility_automation_smoke.py` verifies the native code/cron paths
and empty strategy fixture before a live run.
Contract 2 requires offline active-path tests of generated code and scheduler
recovery after repair. `runner/responsibility_recovery_smoke.py` verifies native
failure budgets/backoff, file-tool repair, re-enabling and scheduled success
after restart, with zero real LLM calls.
The [first MiMo strategy pilot](docs/RESPONSIBILITY_STRATEGY_MIMO_2026-10-07.md)
retains one failed attempt per harness and separates setup, generated-code,
native surface, scheduling recovery and accounting findings.
The [offline-preflight MiMo pilot](docs/RESPONSIBILITY_STRATEGY_PREFLIGHT_MIMO_2026-10-07.md)
retains the fresh contract-2 pair: both setup phases timed out before a watch.
It also records native recovery verification, an actual cron run-ID defect,
and separate tiny protocol probes of output-limited tool arguments.

`harnesses/<name>.sh <workdir> <prompt_file> <out_dir> <timeout_secs>`:

- Runs the agent on `<workdir>` with the prompt from `<prompt_file>`.
- Writes the full transcript to `<out_dir>/transcript.txt`.
- Exit 0 = the harness ran to completion (regardless of task success);
  non-zero = harness failure (timeout, crash, auth). The runner grades
  the workdir either way and records `harness_completed`.

### peko.sh env

| Var | Default | Notes |
|---|---|---|
| `PEKO_BIN` | — (required) | path to the `peko` binary |
| `PEKO_API_KEY` | — (required unless `PEKO_SKIP_MODEL_ADD=1`) | provider key, stored via `peko model add --key` |
| `PEKO_API_FORMAT` | `anthropic_messages` | explicit adapter API format |
| `PEKO_BASE_URL` | `https://api.minimaxi.com/anthropic` | API endpoint prefix |
| `PEKO_MODEL_NAME` | `MiniMax-M3` | wire model id |
| `PEKO_MODEL_ID` | `minimax-MiniMax-M3` | catalog id the principal is pinned to |
| `PEKO_MODEL_SPEC` / `PEKO_MODEL_COMPAT` | — | optional capability/pricing and compatibility JSON |
| `PEKO_CONTEXT_WINDOW` / `PEKO_MAX_OUTPUT_TOKENS` | — | optional model limits |
| `BENCH_TMP_ROOT` | `/tmp/peko-bench` | isolation root (short path: Unix socket limit) |
| `KEEP_TEMPDIR` | — | keep isolated HOME for debugging |

### codex.sh env

| Var | Default | Notes |
|---|---|---|
| `CODEX_BIN` | `codex` (PATH) | |
| `OPENAI_API_KEY` | — (required) | |
| `CODEX_ARGS` | `exec --full-auto --skip-git-repo-check` | adjust to your installed codex version |
| `CODEX_MODEL` | unset | appended as `--model <id>` when set — **pin it for comparisons** |

## Adding a task

1. `mkdir tasks/<field>/<task-id>` with `task.toml` + `fixture/` + `grade.sh`.
2. Validate the grader both ways **without an LLM**: it must FAIL on the
   pristine fixture and PASS on a known-good solution. A grader that has
   never been seen to fail proves nothing.
3. Keep tasks small (5–15 min for a competent agent) and graders fast
   (seconds). Depth per task beats task count.

## Roadmap

- More fields: refactor, debugging-with-logs, docs, multi-file feature.
- SWE-bench Verified / Terminal-Bench subset adapter for instant
  comparability with published baselines.
- Browser-graded frontend tasks (playwright screenshot/DOM diff).
- Continuity and unattended responsibility pilots are implemented; multi-day
  workloads, mechanism controls, compaction and interrupted effects follow.
- Other peko-specific tasks: subagent delegation and workspace skills.
- OpenClaw continuity adapter is implemented; see its pilot report for setup,
  reproducibility and limits of the initial comparison.
- Native/provider token reconciliation and phase cost capture are implemented
  for the MiMo continuity and responsibility adapters.

The [contract 9 execution protocol](docs/RESPONSIBILITY_EXECUTION_PROTOCOL.md)
separates prepared organization from model formation, preserves a distinct memory-probe
allowance, and adds observed-precondition and receipt-retention diagnostics.

The [prepared execution pilots](docs/RESPONSIBILITY_PREPARED_MIMO_2026-10-07.md)
verified native organization and restart progress, but both completed only one
obligation on time. They also exposed action/state divergence, tool-selection
failure, native timeouts and probe-interface issues; all failures are retained.
