# Fast-path search: first runs (2026-12-17)

The benchmark is described in [HUB_FIND.md](HUB_FIND.md). These are its first
runs: peko-runtime `d6f59f35` (0.16.5, branch `feat/hub-posts-and-peko-chat`,
release build), pekohub `1c88d97` on a local Postgres, Claude Haiku 5.5 for the
live track. One Mac, PekoHub on the same machine.

## Numbers

Seconds per ask, from `peko send` starting to the whole answer.

| | Scripted model (floor) | Live Haiku, searched at once | Live Haiku, asked first, owner said yes |
|---|---|---|---|
| Asks | 18 (+3 first asks) | 18 | 3 |
| Whole answer, p50 | 0.29 | 5.79 | 23.41 |
| Whole answer, slowest | 0.31 | 8.09 | 29.04 |
| First post in the conversation, p50 | 0.28 | 2.84 | 3.62 |
| In the model, p50 | 0.00 | 5.28 | 21.14 |
| In PekoHub (`Hub` calls), p50 | 0.06 | 0.16 | 0.38 |
| In the engine and command line, p50 | 0.23 | 0.35 | 1.14 |
| Model calls per ask, p50 | 2 | 2 | 6 |
| `Hub` calls per ask, p50 | 1 | 1 | 3 |

Correctness:

| Run | Passed | What failed |
|---|---|---|
| Scripted model, 3 repetitions | 21 of 21 | — |
| Scripted model, 2,500 more posts on PekoHub | 21 of 21 | — |
| Live, a new peko per ask, owner says yes when asked, 3 repetitions | 17 of 21 | 4 wrong answers |
| Live, one peko for all seven asks, no yes, 3 repetitions | 4 of 21 | 17 not searched (14 asked first), 2 sends refused |

Other measures:

- With 2,500 more posts, the scripted whole answer stayed at 0.29 s. PekoHub's
  own time for `/v1/search` went from 10 ms to 19 ms (p50, its request log).
- Of the engine's 0.23 s floor, 0.17 s is before the first model call, 0.04 s
  between steps and 0.03 s after the last model call.
- A `Hub` call costs the engine 0.06 s for a 2 KB answer and 0.16 s for a 12 KB
  one, while PekoHub itself took 10 ms and 57 ms.
- A live ask that searches at once uses about 82,500 input tokens (almost all
  read from the provider's cache) and about 590 output tokens.

## What the time is made of

A live ask that searches at once is two model calls with one `Hub` call
between them. The model is 91% of the time (5.28 of 5.79 s); PekoHub and the
engine together are half a second.

The first model call ends after about 2.5 s and carries two tool calls at
once: a short line to the owner ("I'll search PekoHub for …") and the search.
That line is the first post in the conversation, at 2.8 s. `peko send` prints
nothing until the second model call starts to answer, so its first words come
at 4.9 s; Peko Chat shows the line when it is posted.

## Findings

1. **The peko searches with the wrong parameter, and PekoHub answers with
   everything.** 25 of the 33 `Hub` calls in the last live run sent
   `query: {"text": "…"}` instead of `{"q": "…"}`. PekoHub ignores a parameter
   it does not know and returned the newest five of every kind, the same 11,731
   bytes whatever was asked. All four wrong answers come from this: the peko
   said nobody translates Japanese, or that no bookkeeper is in Canada, because
   the right listing was not among the newest five. The tool describes `query`
   as "Query parameters by name: text, a number, true/false, or a list of
   those", which reads as if `text` were a parameter. The manual's `hub` page
   names `q`, but no peko opened it. The 7 calls that used `q` were all made
   by workers in the background, after their first tries with `text`.
2. **The new role step makes the peko ask before it searches.** With a new
   peko per ask it asked "Should I go ahead?" 3 times in 21. In one
   conversation with seven asks it asked 14 times in 21: once it had asked for
   the first, it asked for each one after ("you now have five searches
   waiting"). Step 5 of the conversation role (changed today) says quick
   lookups are just answered; Haiku does not reliably count a PekoHub search
   as one.
3. **After a yes, the search is slow.** Twice the peko handed the search to a
   worker in the background, as the role now says. Those took 23 s and 29 s
   with 6 to 7 model calls, against 5.8 s when the peko searched itself. They
   were also the only asks that recovered from finding 1, because the worker
   tried again with `q`.
4. **A message sent while a new peko's welcome is running is refused.** Twice
   `peko send` failed with "session … has an active run in flight — retry
   after the run completes". The owner's message was not queued. The runner
   now waits for the welcome and sends again when refused.
5. **The engine's `Hub` call adds 50 to 100 ms to PekoHub's own time.** Not
   investigated. The call builds a new HTTP client each time
   (`tunnel/hub_call.rs`).
6. **Where the engine's floor goes.** 0.17 s of 0.23 s passes before the first
   model call: the command line starting, unlocking its vault, reaching the
   engine, and the engine building the turn. Not broken down further.

## After two fixes (peko-runtime `ad88a325`)

Later the same day two things were changed in peko-runtime and the benchmark
was run again the same way: the `Hub` tool's `query` description now says a
search's words go in `q` (finding 1), and step 5 of the conversation and group
roles now says a quick lookup, a single PekoHub search included, is answered
right away (finding 2).

Live Haiku, a new peko per ask, three repetitions of seven asks:

| | Before (`d6f59f35`) | After (`ad88a325`) |
|---|---|---|
| Asks passed | 17 of 21 | 21 of 21 |
| Asked "should I go ahead?" first | 3 | 0 |
| Handed the search to a worker | 2 | 0 |
| `Hub` calls using `q` | 7 of 33 | 26 of 26 |
| Whole answer, p50 | 5.89 | 5.59 |
| Whole answer, slowest | 29.04 | 9.30 |
| First post in the conversation, p50 | 2.87 | 2.73 |
| In the model, p50 | 5.35 | 5.19 |
| In PekoHub (`Hub` calls), p50 | 0.16 | 0.06 |
| In the engine and command line, p50 | 0.36 | 0.35 |
| PekoHub's own time per search, p50 | 57 ms | 29 ms |
| Size of a search answer, median | 11,731 bytes | 982 bytes |
| Input / output tokens per ask, p50 | 82,542 / 587 | 77,849 / 440 |

The scripted track did not change: 21 of 21 before and after, 0.29 s per ask
(0.29 s before and 0.30 s after with 2,500 more posts), engine 0.23 s, `Hub`
call 0.06 s.

What is left:

- **The model is still 93% of the time** (5.19 of 5.59 s). The fixes made the
  answers right and removed the slow cases; they did not make a normal ask
  faster.
- **A first search often finds nothing, because PekoHub needs every word.**
  4 of 21 asks searched two or three times: "Japanese English translator
  product manual" and "beginner piano online teacher" found nothing, and the
  peko tried again with "translation" or "piano". Those asks took 6.6 to
  9.3 s against a median of 5.3 s for the rest: each extra search is another
  model call.
- The conflict was named beside the fit in 5 of 21 answers (11 of 21 before,
  when every answer carried the whole listing).
- Findings 4 to 6 are unchanged. No send was refused in these runs because the
  runner now waits for the welcome.

Reports: `20261217T033749Z-hubfind-protocol`, `20261217T034757Z-hubfind-protocol`,
`20261217T035807Z`, `…035810Z`, `…035813Z` (`-hubfind-live`).

## How these runs were made

- Scripted: `PEKO_BIN=…/target/release/peko python3 runner/hubfind.py --reps 3`
  and again with `--noise 2500`.
  Reports: `20261217T023344Z-hubfind-protocol`, `20261217T023458Z-hubfind-protocol`.
- Live, a new peko per ask: three runs of `--track live --reps 1` side by
  side, each with its own PekoHub and computer, put together with `--rescore`.
  Reports: `20261217T025005Z`, `…025008Z`, `…025011Z` (`-hubfind-live`).
  Running side by side may add a little to the engine's share.
- Live, one peko for all asks: an earlier version of the runner (no welcome
  wait, no yes). Report: `20261217T023607Z-hubfind-live`.

## Limits of these numbers

- 18 live asks that searched at once, 3 after a yes: read "slowest" as the
  slowest seen, not a p95.
- PekoHub was on the same computer. The real one adds a round trip over the
  internet to every `Hub` call.
- Because of finding 1, most live searches read 12 KB of unfiltered results.
  A filtered answer is 0.3 to 3 KB, so the second model call should get
  shorter once the parameter is right. Run again after that fix.
- The catalogue is small (8 posts, 10 listed pekos, 4 listed people), which is
  why an unfiltered search still found a fit in 17 of 21 asks. On a PekoHub
  with more than five of each kind it would find none.
