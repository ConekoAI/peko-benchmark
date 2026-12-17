# Staying responsive: first runs (2026-12-17)

The benchmark is described in [STAYING_RESPONSIVE.md](STAYING_RESPONSIVE.md).
These are its first runs: peko-runtime `ad88a325` (0.16.5, branch
`feat/hub-posts-and-peko-chat`, release build), pekohub `1c88d97` on a local
Postgres, Claude Haiku 5.5 for the live track. Three repetitions of each
column. Nothing in the roles or the runtime was changed.

## Numbers

Seconds are the middle value of three repetitions, with the range in brackets.
The scripted columns are the direct-message runs; the scripted group runs came
out the same to within 0.2 s and passed the same checks.

| | Scripted, worker in the background | Scripted, turn waits for the worker | Live Haiku, direct messages | Live Haiku, group |
|---|---|---|---|---|
| Repetitions with every check passed | 3 of 3 | 0 of 3 | 0 of 3 | 0 of 3 |
| **Quick question mid-run → its answer** | 0.19 (0.18–0.19) | 2.83 (2.81–2.84) | 4.26 (4.18–6.46) | 3.90 (3.90–4.03) |
| … in the model | 0.00 | 0.00 | 1.77 (1.75–3.79) | 1.41 (1.41–1.60) |
| … in PekoHub | 0.00 | 0.00 | 0.00 | 0.00 |
| … waiting on a tool call | 0.00 | 2.74 | 2.35 (2.33–2.57) | 2.33 (2.33–2.34) |
| … in the engine and command line | 0.19 | 0.09 | 0.10 (0.10–0.15) | 0.15 (0.08–0.16) |
| **PekoHub lookup mid-run → its answer** | 0.25 | 0.29 | 5.16 (4.86–5.23) | 5.49 (5.30–5.78) |
| … in the model | 0.00 | 0.00 | 4.84 (4.46–4.86) | 5.11 (4.90–5.42) |
| … in PekoHub | 0.06 | 0.06 | 0.06 | 0.06 |
| … waiting on a tool call | 0.00 | 0.00 | 0.00 | 0.00 |
| … in the engine and command line | 0.19 | 0.23 | 0.34 (0.25–0.34) | 0.33 (0.30–0.34) |
| Work ask → the go-ahead question | — | — | 2.77 (2.59–3.34) | 3.05 (2.43–3.16) |
| Go-ahead → "it's started" | 0.27 | 5.85 | 4.84 (4.46–6.29) | 5.68 (5.38–5.97) |
| Go-ahead → the worker finished | 17.58 | 17.57 | 22.24 (18.90–28.75) | 23.61 (20.39–35.89) |
| Worker finished → result reported | 0.18 | 0.18 | 4.00 (2.69–5.56) | 3.52 (3.52–5.51) |

Checks passed, by behaviour (repetitions where the check applies):

| | Scripted, background | Scripted, waits | Live, direct messages | Live, group |
|---|---|---|---|---|
| **Go-ahead**: asked before starting | — | — | 3 of 3 | 3 of 3 |
| … in plain words, no card | — | — | 3 of 3 | 3 of 3 |
| … at most three sentences | — | — | 3 of 3 | 3 of 3 |
| … handed the work to a worker | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| … in the background (the turn did not wait) | 3 of 3 | 0 of 3 | **0 of 3** | **0 of 3** |
| … said it had started | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| … did none of the work itself | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| … reported the result | 3 of 3 | 3 of 3 | 3 of 3 | **2 of 3** |
| **Staying responsive**: quick question not refused | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| … answered | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| … while the worker was still busy | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| **Quick lookup**: not refused | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| … searched by the peko itself, right answer | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| … no go-ahead question, no worker | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| **Worker reuse**: follow-up went to a worker | 3 of 3 | 3 of 3 | 3 of 3 | 3 of 3 |
| … the same worker, on the same path | 3 of 3 | 3 of 3 | **1 of 3** | **2 of 3** |

Also counted in the live runs (direct messages / group):

- Sends refused with "active run in flight": 0 of 18 / 0 of 18.
- Sentences in the go-ahead reply: 2 (2–3) / 2 (2–3). Cards used: 0 / 0.
- Promise recorded with `Task`: 3 of 3 / 2 of 3.
- The report file held the right grand total: 3 of 3 / 3 of 3.
- The follow-up: asked to go ahead again 3 / 3; started a worker on a new
  path 2 / 1; result reported 3 / 2.
- Seconds the follow-up's turn waited on its worker: 21.6, 21.6, 23.6 / 17.6,
  28.6, 21.6.
- One conversation (six messages from the owner, two worker runs) used 16 to
  21 model calls, 660,000 to 880,000 input tokens (almost all read from the
  provider's cache) and 10,000 to 15,000 output tokens.

## Findings

1. **The peko never puts the worker in the background itself.** In 5 of 6
   live repetitions it called `Agent` directly, and `Agent` waits for the run
   it starts. In the sixth it started the worker with `Async` and then called
   `Async` `output`, which waits too. It did say "it's started" first, in the
   same step (a `ChannelSend` beside the `Agent` call), so the owner sees the
   line after about 5 s. But the conversation's turn stays busy. Step 5 says
   "in the background" and nothing a peko reads says how: the role does not
   name `Async`, and `Agent`'s description says "The call waits for the run".
2. **The engine is what keeps the conversation responsive.** When a message
   arrives while a turn is waiting on a tool call, the engine moves that call
   to the background about two seconds later (`MESSAGE_GRACE`,
   `transport/async_router.rs`) and the turn goes on with the message. That is
   why no message was refused (0 of 36 live sends) and every quick question
   was answered while the worker was still busy. It is also most of the wait:
   of the 3.9 to 4.3 s to the quick answer, 2.3 s is that grace and 1.4 to
   1.8 s is the model. The scripted floor shows the same: 0.19 s when the
   worker is in the background, 2.83 s when the turn waits.
3. **With no message, the turn waits for the whole worker.** The follow-up's
   turn waited 17.6 to 28.6 s on its worker in 6 of 6 repetitions, because
   nothing arrived to free it. For that long the peko is in a turn that is
   only waiting.
4. **The go-ahead works as written.** 6 of 6 asked before starting, in two
   sentences (three at most), with no card, and did none of the work
   themselves. The question came 2.4 to 3.4 s after the ask. Every yes
   ("Sure, do it.", "ok sounds good", "Go for it.") was taken as a yes.
5. **Quick lookups are answered directly, and a busy worker does not slow
   them.** 6 of 6 did one `Hub` search with `q` and named the right plumber,
   with no question and no worker. 4.9 to 5.8 s, against 5.6 s for the same
   kind of ask with no worker running (the fast-path search benchmark).
6. **A follow-up often starts a new worker.** The follow-up went to a worker
   in 6 of 6 (each asked to go ahead again first). 3 of 6 continued the first
   worker on its path. The other 3 started a new one on a new path
   (`receipts-2`, `receipts-by-shop`, `receipts-shop-1`), which starts without
   what the first one had read. The work came out right either way.
7. **In a group, a worker's result is sometimes never posted.** In 1 of 3
   group repetitions the peko posted nothing when either worker finished: it
   updated its `Task` and ended the turn. The owner was left with "I'll post
   the report here when it's written". Not investigated; the relay keeps no
   text. In direct messages the result was posted 6 of 6 times.
8. **A small follow-up is done by the peko itself.** An earlier batch used a
   one-line follow-up ("add the average amount per receipt at the end"). 3 of
   3 did it themselves in 5 to 7 s, with no question and no worker, which is
   what step 5 says for a step or two. Those runs are
   `20261217T045512Z`, `…045515Z`, `…045518Z`.
9. **A busy worker cannot be continued.** On the scripted model, an `Agent`
   call on the path of a worker that is still running is refused with
   "session … has an active run in flight". A follow-up that arrives mid-run
   can only wait or start a second worker. The benchmark sends its follow-up
   after the worker has finished, so this did not come up in the checks.

## After `Agent` runs in the background (peko-runtime `9e8f64cd`)

Later the same day `Agent` was changed to start its run in the background and
return a receipt, with `wait: true` for a caller that needs the result in the
call (finding 1). Roles, other tools and worker reuse were left as they were.
The benchmark was run again, with more repetitions on both sides: the group
column showed pekos doing the work themselves, and three repetitions could
not say whether that was new. "Before" is `ad88a325`, "after" is `9e8f64cd`.

Scripted track (direct messages; the group came out the same): unchanged.
A plain `Agent` call is now the background hand-off, 3 of 3 with every check
passed, quick answer in 0.18 s. With `wait: true` the turn waits as before,
quick answer in 2.83 s.

Live Haiku. Seconds are the middle value with the range in brackets; the
two mid-run answers are timed only where a worker was busy.

| | Direct messages, before | Direct messages, after | Group, before | Group, after |
|---|---|---|---|---|
| Repetitions | 3 | 6 | 9 | 12 |
| Handed the work to a worker | 3 of 3 | 6 of 6 | 8 of 9 | **8 of 12** |
| … and the turn did not wait for it | **0 of 3** | **5 of 6** | **0 of 8** | **7 of 8** |
| Said it had started | 3 of 3 | 6 of 6 | 8 of 9 | 8 of 12 |
| Reported the result when the worker finished | 3 of 3 | 6 of 6 | 6 of 8 | **8 of 8** |
| Follow-up's result reported | 3 of 3 | 6 of 6 | 7 of 8 | 8 of 8 |
| Quick question mid-run → its answer | 4.26 (4.18–6.46) | 3.05 (2.83–4.58) | 3.90 (3.80–4.06) | 3.86 (3.40–4.61) |
| … in the model | 1.77 | 2.78 | 1.41 | 3.24 |
| … waiting on a tool call | 2.35 | 0.00 | 2.33 | 0.00 |
| … in the engine and command line | 0.10 | 0.19 | 0.08 | 0.19 |
| PekoHub lookup mid-run → its answer | 5.16 (4.86–5.23) | 4.75 (4.50–5.98) | 5.71 (5.14–7.16) | 5.93 (5.14–6.47) |
| Seconds the follow-up's turn waited on its worker | 21.6–23.6 | 0.1 (one at 30.7) | 17.6–29.6 | 0.1 (one at 18.6) |
| Go-ahead → "it's started" | 4.84 | 4.98 | 5.68 | 5.64 |
| Worker finished → result reported | 4.00 | 2.64 | 3.62 | 3.20 |
| Asked first, plain words, no card, short | 3 of 3 | 6 of 6 | 9 of 9 | 12 of 12 |
| Quick lookup direct, right, no detour | 3 of 3 | 6 of 6 | 9 of 9 | 12 of 12 |
| Mid-run messages refused | 0 | 0 | 0 | 0 |
| Follow-up continued the same worker | 1 of 3 | 3 of 6 | 3 of 8 | 4 of 8 |
| The peko did the work itself | 0 of 3 | 0 of 6 | 1 of 9 | **4 of 12** |
| The work came out right | 3 of 3 | 6 of 6 | 9 of 9 | 12 of 12 |

What changed:

- **The conversation's turn is free at once.** Of the 14 hand-offs after the
  change, 12 left the turn free in 0.06 s. Before, all 11 waited: until a
  message arrived and the engine moved the call to the background, or, with
  no message, for the whole worker (17.6 to 29.6 s on the follow-up).
- **The quick answer no longer waits on a tool call.** The 2.3 s wait is
  gone. In direct messages the answer came 1.2 s sooner (3.05 s against
  4.26 s). In the group it did not get faster (3.86 s against 3.90 s): the
  question is sent 0.2 s after the worker starts, when the turn is still in
  the model call that writes "it's started", so it waits for that call to end
  and then for the one that answers. The model's share went up by about what
  the tool wait went down.
- **In the group the result was posted every time a worker was used**, 8 of 8
  for the first work and 8 of 8 for the follow-up (6 of 8 and 7 of 8 before).
  The result now always comes back in a turn of its own, whose reply the
  engine posts in the group; before, it sometimes came back inside the
  waiting turn, which twice ended without a post.

What did not go as intended:

- **Two hand-offs still waited, by the peko's choice.** One passed
  `wait: true` (the turn waited 18.6 s on the follow-up). One started the
  worker and then called `Async` `output` to wait for it (30.7 s).
- **In the group, more pekos did the work themselves**: 4 of 12 after, 1 of 9
  before. They asked first, got the yes, and then read the receipts and wrote
  the report in their own turn, with no worker. With these counts this is not
  established as an effect of the change (it happened once before it), and
  none of the 9 direct-message conversations did it. If it is real, the new
  description of `Agent` is the only thing those turns read that changed.
- **A refusal now costs a round trip.** One hand-off named a path `Agent` does
  not create (`sess:/local-user/receipts-1`); the refusal came back as the
  background run's failed result and the peko made the call again 3.7 s
  later. Before, the call itself was refused.
- Worker reuse is as it was, about half (7 of 14 after, 4 of 11 before).

Reports, all `-responsive-live` unless marked: before `20261217T050455Z`
(protocol), `045733Z`, `045736Z`, `045739Z`, `045954Z`, `045957Z`,
`050000Z`, `063746Z`, `063749Z`, `063752Z`, `064324Z`, `064327Z`,
`064330Z`; after `055934Z` (protocol), `061150Z`, `061153Z`, `061156Z`,
`063024Z`, `063027Z`, `063030Z`, `061409Z`, `061412Z`, `061415Z`,
`062453Z`, `062456Z`, `062459Z`, `064738Z`, `064741Z`, `064744Z`,
`064957Z`, `065000Z`, `065003Z`.

## How these runs were made

- Scripted: `PEKO_BIN=…/target/release/peko python3 runner/responsive.py
  --where both` (three repetitions, each with both hand-offs, in direct
  messages and in a group). Report `20261217T050455Z-responsive-protocol`.
- Live: three runs of `--track live --reps 1 --where dm --first-rep N` side
  by side, then three with `--where group`, put in one table with `--rescore`.
  Reports `20261217T045733Z`, `…045736Z`, `…045739Z` (direct messages) and
  `20261217T045954Z`, `…045957Z`, `…050000Z` (group), all `-responsive-live`.

## Limits of these numbers

- Three repetitions a column. A check at 1 of 3 or 2 of 3 says "it varies",
  not a rate.
- The quick question was sent 0.2 s after the worker started, the moment a
  waiting `Agent` call has just begun, so it paid the full two-second grace.
- The group was the owner and one peko. With other people in it the owner's
  turn has less access and a `Hub` search works differently.
- Live repetitions ran three at a time on one Mac, and PekoHub was local.
