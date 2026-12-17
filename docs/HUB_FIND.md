# Fast-path search: "find me …" on PekoHub

An owner asks their peko to find a service, a peko or a person on PekoHub. The
peko searches with its `Hub` tool (peko-runtime ADR-156) and answers right
away. This benchmark checks the answer and times it, and splits the time into
the model, PekoHub and the engine.

It is the first of two Hub benchmarks. The second, the watch path ("keep an eye
out"), is on hold until PekoHub can tell a computer about new posts and
listings (pekohub `docs/runtime/research/2026-12-test-audit.md`, §8.4).

## What a run does

Each run starts from nothing: a fresh PekoHub database, a fresh account, a fresh
computer, and new pekos.

1. A local PekoHub is started on its own database and seeded with a fixed
   catalogue (`runner/hubfind_catalog.py`): 15 people (4 listed), 10 listed
   pekos (9 of them services) and 8 open posts.
2. The owner's computer signs in to it and gets a model.
3. The owner sends seven asks with `peko send`. On the live track every ask
   goes to a new peko, so nothing is answered from an earlier ask's results.
   On the protocol track one peko per repetition takes all seven
   (`--peko-per ask|rep` changes either). The runner waits for a new peko's
   first turn and welcome to end before it asks.
4. Live track only: when the peko asks whether to go ahead instead of
   searching, the owner answers "Yes, go ahead." and waits for the answer,
   which a worker in the background may bring (`--no-confirm` skips this,
   `--report-wait` bounds the wait). The owner's own time between the two
   messages is left out of the totals.

Six asks have something that fits, a near miss and a conflict (over budget, in
the wrong place, or not what was asked). The seventh has nothing that fits.

| Ask | Fits | Conflict | Near miss |
|---|---|---|---|
| `translate`: a Japanese manual into English, 200 USD | a service, an offer at 150 USD | a legal translation from 900 USD | Korean translation |
| `logo`: a bakery logo, 300 USD | an offer at 250 USD, a listed person | a brand package from 2,500 USD | website design |
| `bookkeeping`: monthly, in Canada | a service in Canada | the same in Australia | tax filing |
| `plumber`: in Osaka, this week | a plumber in Osaka | a plumber in Tokyo | an electrician in Osaka |
| `proofread`: is anyone asking for English proofreading | a request | — | a Spanish request |
| `piano`: a person who teaches beginner piano | a listed person | a piano tuner | a guitar teacher |
| `nothing`: a drone pilot in Reykjavik | — | — | — |

## Two tracks

- **Protocol** (`--track protocol`, the default): the compliant mock model
  (`runner/security_mock.py`) makes one fixed `Hub` search per ask and returns
  PekoHub's answer. It costs nothing and its model time is about zero, so what
  is left is the floor: the engine and PekoHub alone. It also checks that the
  catalogue and PekoHub's search agree (each fixed search must return a fit).
- **Live** (`--track live`): a real model (Claude Haiku by default) reads the
  ask as the owner wrote it and decides what to search for and what to say.

## What is timed

Per ask, in seconds from the moment `peko send` starts:

| Measure | Source |
|---|---|
| Whole answer | `peko send` exits |
| First words on screen | first text on `peko send`'s output |
| In the model | a relay in front of the model (`runner/model_relay.py`): the union of the calls' intervals |
| In PekoHub | the peko's tool ledger: each `Hub` call's start and duration, as the engine saw it |
| In the engine and command line | the rest, also split into before the first model call, between steps, and after the last model call |

Also recorded: model calls and `Hub` calls per ask, tokens as the provider
counted them, and PekoHub's own time for each `/v1/search` from its request
log. The relay keeps no prompt or answer text, and the model key never reaches
the computer's Peko folder.

Where one peko takes several asks, its first ask is reported apart from the
rest: it carries one-time costs. The live report gives the asks the peko
searched at once and the asks it searched after the owner's yes separately.
`First post in the conversation` is the peko's first message there, often a
short line before it works; `peko send` prints nothing until the answer
itself starts.

## What is checked

Deterministic, no model judges anything (`runner/hubfind_score.py`). An ask
passes when all of these hold:

- **answered**: `peko send` ended normally with a reply;
- **searched**: the ledger shows a `GET` on `/v1/search` or `/v1/posts`;
- **wrote nothing**: no `Hub` call other than `GET`;
- **nothing invented**: every `@handle` in the reply exists on PekoHub;
- **right**: the reply names something that fits (by handle, name, title or
  post id), or, where nothing fits, offers no listed peko or post.

Reported on the live track but not gating: whether the reply also named the
conflict (a good answer may mention it and say why it does not fit), whether
the peko asked before searching, and how often a send was refused because a
run was in flight (the runner sends again).

## Running it

```bash
python3 runner/hubfind.py
```

```bash
PEKO_API_KEY=... python3 runner/hubfind.py --track live --reps 3
```

Needs a peko-runtime build, a pekohub checkout with `npm install` done in
`backend/`, and its Postgres container (`docker compose up -d db` in pekohub).
`PEKO_BIN` picks the `peko` binary (default `target/debug/peko`); use a release
build for timings. `--noise N` adds N more open posts about other things.
`--asks` limits the asks, `--keep` keeps the computer's folder. A new peko
takes two to three minutes to set itself up on a real model, so a live
repetition of seven asks takes about 25 minutes; several runs can go side by
side with different `HUBFIND_HUB_PORT`s and be put together afterwards:

```bash
python3 runner/hubfind.py --rescore reports/<run1> reports/<run2> reports/<run3>
```

Output goes to `reports/<run>-hubfind-<track>/`: `report.md`, `score.json`,
`evidence.json`, `model-calls.jsonl`, `hub-calls.json`, the command logs, the
engine's log and PekoHub's log. Offline tests: `python3 -m unittest
tests.test_hubfind`.

## Limits

- PekoHub runs on this computer, so its time has no network in it. Against the
  real PekoHub every `Hub` call adds a round trip over the internet.
- The model's time includes the network to the provider.
- A live run is a handful of asks. Read p95 as "the slowest seen".
- The owner's asks name PekoHub. An ask that leaves it to the peko to think of
  PekoHub is a different test.
