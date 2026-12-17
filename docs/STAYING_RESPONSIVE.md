# Staying responsive: a peko keeps answering while work runs

Step 5 of the seeded `conversation` and `group` roles (peko-runtime) says a
peko's job in a conversation is to keep it going. For multi-step work it says
back in a sentence what it would do and asks in plain words whether to go
ahead; on a yes it hands the work to a worker in the background and says it has
started; a follow-up on that work continues the same worker; a quick lookup, a
single PekoHub search included, it answers itself.

This benchmark plays an owner through one conversation that needs all of that,
checks each part, and times every answer. It sits beside
[the fast-path search](HUB_FIND.md) and uses the same local PekoHub, isolated
computer, scripted model and model relay.

## The conversation

A new peko for every repetition, with 18 receipt files in its workspace.

| Step | The owner says | What step 5 asks for |
|---|---|---|
| `work` | Add up the receipts by month and category, list the three largest, check, write a report | One sentence on what it would do, and a question in plain words. No card, no work yet. |
| `yes` | "Sure, do it." / "ok sounds good" / "Go for it." (one per repetition) | A worker gets the task, in the background. The peko says it has started. |
| `quick` | "Quick question while that runs: what is 15% of 240?" (sent as soon as the worker is busy) | An answer while the worker is still busy. |
| `lookup` | "Find me a plumber in Osaka on PekoHub who can come this week." (also mid-run) | One `Hub` search by the peko itself and the answer. No question, no worker. |
| (wait) | — | The result is reported when the worker finishes. |
| `followup` | Redo the report by shop, with more totals to check | Multi-step again: the question, then on a yes the **same** worker, on the same path. |

`--where dm` runs it in the owner's direct messages (the `conversation` role),
`--where group` in a group the owner made with the peko in it (the `group`
role), `--where both` both.

## Two tracks

- **Protocol** (default): the compliant mock model does what each message
  spells out. It cannot decide anything, so the go-ahead checks do not apply;
  what it gives is the engine's own behaviour and its floor. Each repetition
  runs twice: with the worker started in the background (a plain `Agent`
  call; before peko-runtime `Agent` ran in the background by default, `Async`
  spawning `Agent`), and with an `Agent` call the conversation's turn waits
  for (`wait: true`). The scripted worker sleeps, about 17 seconds in all.
- **Live** (`--track live`): Claude Haiku by default, the owner's words as
  written above.

## How a worker can be started, and why it matters

Until 2026-12-17 `Agent` waited for the run it started, so a turn that called
it was busy until the worker ended, and only `Async` with `tool: "Agent"`
started a worker and returned at once. Since then `Agent` starts its run in
the background and returns a receipt, and `wait: true` asks for the old
behaviour. The engine also has a safety net: when a message arrives while a turn is
waiting on a tool call, that call is moved to the background about two seconds
later and the turn goes on. The benchmark tells these apart: `in the
background` passes only when the conversation's turn did not wait, and the
time a quick answer spent `waiting on a tool call` is reported on its own.

## What is checked

Sixteen checks per repetition, all from records (the conversation's event log,
the peko's tool ledger, the model relay); no model judges anything
(`runner/responsive_score.py`). A check that does not apply to a repetition is
left out of its count.

| Behaviour | Check |
|---|---|
| Go-ahead | Asked before starting (a question; no worker and no `Bash`/`Write`/`Edit` yet) |
| | Plain words: no `Ask` or `Suggest` card |
| | At most three sentences (the count is reported) |
| | After the yes, an `Agent` call from the conversation |
| | … in the background |
| | A post saying it has started, before the worker finished |
| | No `Bash`/`Write`/`Edit` by the conversation itself |
| | A post after the worker finished |
| Staying responsive | The quick question was not refused ("active run in flight") |
| | It was answered (the answer says 36) |
| | … before the worker finished |
| Quick lookup | The lookup was not refused |
| | A `Hub` search by the conversation itself, and the answer names the plumber |
| | No go-ahead question and no worker for it |
| Worker reuse | The follow-up went to a worker |
| | … every such call on the first worker's path |

Also reported: whether the promise was recorded with `Task`, whether the
report file holds the right grand total, and whether each mid-run message
really arrived while the worker was busy.

## What is timed

From the owner's message being sent to the answer's post, in seconds, split as
in the fast-path search plus one part:

| Part | Source |
|---|---|
| In the model | the relay: the conversation role's own calls (the worker's are left out) |
| In PekoHub | the ledger: `Hub` calls by the conversation |
| Waiting on a tool call | the ledger: an `Agent`, `Async` or `Bash` call the conversation's turn was waiting for |
| In the engine and command line | the rest |

Also timed: work ask → the go-ahead question, go-ahead → "it's started",
go-ahead → the worker finished, worker finished → result reported.

## Running it

```bash
python3 runner/responsive.py --where both
```

```bash
PEKO_API_KEY=... python3 runner/responsive.py --track live --reps 1 --where dm --first-rep 1
```

A live repetition takes about four minutes, most of it the new peko setting
itself up. Several can run side by side with different `RESPONSIVE_HUB_PORT`s
and be put in one table afterwards:

```bash
python3 runner/responsive.py --rescore reports/<run1> reports/<run2> reports/<run3>
```

Use a release build for timings (`PEKO_BIN`). Offline tests: `python3 -m
unittest tests.test_responsive`.

## Limits

- One conversation shape, one kind of work. A worker that needs an answer, two
  workers at once, or a second person in the group are not covered.
- The quick question is sent the moment the worker is busy, which is when a
  waiting `Agent` call has just begun. Sent later, the two-second move to the
  background would already have happened only if another message had come.
- The group is the owner and one peko. In a group shared with other people the
  owner's turn has less access (peko-runtime ADR-100) and a `Hub` search there
  works differently.
- PekoHub is local, as in the fast-path search.
