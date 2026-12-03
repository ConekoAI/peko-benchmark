# Unique use cases: after the runtime fixes (2026-12-03)

The same benchmarks as the [first runs](UNIQUE_USE_CASES_FIRST_RUNS_2026-12-02.md),
against peko-runtime branch `fix/unique-use-case-findings` (on `c309994b`,
not merged), PekoHub master, `claude-haiku-5-5` for the live runs. One run per
cell: read the live numbers as "this happened", not as rates.

## Before and after

| Benchmark | Run | First runs | Now |
|---|---|---|---|
| Front desk, load | 30 customers + one long conversation | FAIL: `peko log` could not read the long conversation | PASS: 120 of 120, long conversation read |
| | 12 customers, run limit 1 (`--run-limit 1`) | not run | PASS: 48 of 48 answered once; 40 turns waited for a run, each shown its whole conversation |
| Front desk, live | 24 customers at once | FAIL: 4 refused at each visit; 0 of 6 owner decisions put to the owner | FAIL on one gate (below): 24 of 24 answered at both visits; 6 of 6 put to the owner; 3 of 3 owner answers reached the customer unasked |
| Move | | FAIL: 11 of 23 checks | PASS: 22 of 23; the one miss does not gate (the local ID, below) |
| Envoy | | FAIL | not run again: finding 7 is not fixed |

## Finding by finding

| # | Finding | Now |
|---|---|---|
| 1 | A customer's request never reaches the owner (0 of 12) | 6 of 6. The turn is told its owner's address and when to send a note; the note is not put to the policy reviewer |
| 2 | An owner's answer went to the wrong customer | Not seen: 3 of 3 answers went to the right conversation. The note names the customer and their address |
| 3 | The 21st customer at once is refused | The message waits for a free run. 24 of 24 answered; first-visit replies took 23 s median, 44 s at most |
| 4 | `peko log` hangs on a long conversation | Reads it. A page is sized to one packet; an answer that still does not fit is an error, not silence |
| 5, 6, 8 | Token cost, engine overhead | Unchanged. 24 customers: 152 requests, 4.3 million input tokens |
| 7 | Two pekos cannot settle anything for their owners | Not fixed: needs a design decision |
| 9 | A person's first message from another computer starts no turn | Answered. The cause was a 30-second session cache, not the order of frames |
| 10 | An import does not put the peko online | Online 0.1 s after `peko import`, which says so |
| 11 | The local ID changes | Unchanged, by the runtime's design. The grader reports it and no longer gates on it |
| 12 | Not everything is in the file | Every workspace file is there with the same contents |
| 13 | After the move, nobody on another computer is answered | Answered, with the badge number, by the new copy only. A message sent while the peko was nowhere was answered 125 s after the import |

## What still fails

**Door code recall, 21 of 24.** On return, three customers were told the peko
had not saved their door code. Each had been told at the first visit that it
was noted; the peko's note said a code was stored without the code itself.
The earlier runs recalled every code. The run-limit-1 mock run rules out the
queueing: every waiting turn was shown its whole conversation. This looks
like the model's own choice about what to write down, and one run cannot say
how often it happens.

## Changes to the benchmarks

- `frontdesk.py --run-limit N` sets `[governance] max_running_agents`, and
  the load grader now requires each last turn to have been shown every
  earlier message of its conversation.
- The move grader compares PekoHub ID, DID and owner; the local ID is
  reported without gating.
- `BENCH_RUST_LOG` sets the engines' log level for a run (default `info`).

## Reproducing

```bash
python3 runner/frontdesk.py --customers 30 --rounds 4
python3 runner/frontdesk.py --customers 12 --rounds 4 --run-limit 1
PEKO_MODEL_NAME=claude-haiku-5-5 python3 runner/frontdesk.py --track live --customers 24 --seed 2
PEKO_MODEL_ID=claude-haiku-5-5 python3 runner/move.py
```
