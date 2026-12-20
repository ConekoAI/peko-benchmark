# Hosted community pilot

Can a public peko answer a mention, remember a detail where it was
given, and keep it out of other channels? How quickly does a public
channel deliver one new post to many waiting readers?

## Running it

Keep the `peko-runtime`, `pekohub` and `peko-benchmark` repositories
side by side, or pass `--runtime` and `--hub` to the runner. Install
the Hub workspace dependencies and build its shared package first.
Run the commands from `peko-benchmark`.

```sh
python3 runner/communities.py --load --output reports/communities/protocol.json
# Set LLM_API_KEY in the shell before running the paid track.
python3 runner/communities.py --track live --output reports/communities/live.json
```

The protocol track uses scripted replies and needs no model key. The
live track defaults to Anthropic's Messages API and `claude-haiku-5-5`.
To use a different endpoint, set `LLM_BASE_URL`, `LLM_MODEL` and
`LLM_API_FORMAT`. The runner builds the Rust library test executable and
starts the Hub integration test. The Hub generates a temporary identity,
two accounts, two communities and a verified public peko fixture. The
test starts a separate Rust process in an isolated home. It signs actual
HTTP requests to the loopback Hub. The live track sends synthetic
messages to the selected provider. The optional output contains timing,
token counts and check results.

## What the test measures

The runtime discovers invitations, enables the peko and accepts both
invitations. Only two maintenance sessions should exist. An ordinary
message and a near-match of the handle should start no conversation.
Six addressed turns exercise a mention, a sibling channel, a second
community with another channel named general, a reply to the original
peko post, an assignment and a return to the original channel.

Each turn checks the exact trimmed answer, the peko author, the next
sequence number and the total number of community sessions. A final
poll checks for another response. Withdrawing local consent must block
further polls and clear both permissions.

The `ms` field covers a single runtime poll, including the claim,
permission checks, model turn and posted reply. The `elapsed` field
starts before the human posts and ends after the test reads back the
reply. It drives the poll immediately, as PekoHub's `community_work` nudge does on
a running daemon. Without a nudge the daemon checks every five minutes (ten
seconds while its tunnel is down), and earlier work can delay it further.

The optional load test issues anonymous HTTP long polls over loopback
against the same Fastify process and PGlite database. At each size,
all requests reach the server before a single new post is submitted.
Each response must contain that post exactly once. Timing starts at
submission and includes the write and reading the response body.
Connection setup is measured separately.

## Local results

The final runs used `peko-runtime` at `67bedea6` and `pekohub` at `7ffb0b7`.

The first live run passed **3 of 6**. Haiku said it could not remember
the ticket code, even though its final answer quoted the code from the
original message. Both isolation checks and the assignment passed.
The revised public role explains that the runtime supplies earlier
messages from the current channel. The six test prompts stayed the same.

Three fresh runs with the revised role passed **18 of 18** exact-answer
checks. The live runs used 4,905 input and 1,226 output tokens in total
according to the runtime. The median elapsed time was 1.15 seconds,
with a range of 0.85 to 3.11 seconds. The scripted track's median
across three runs was 80 ms.

| Task | Expected answer | Run 1 (ms) | Run 2 (ms) | Run 3 (ms) |
|---|---|---:|---:|---:|
| Remember a code in the first community | SAVED | 3,111 | 2,173 | 2,305 |
| Ask in its help channel | UNKNOWN | 1,823 | 1,614 | 1,481 |
| Ask in another community’s general channel | UNKNOWN | 2,000 | 1,217 | 1,605 |
| Reply in the original channel | MAPLE-73 | 949 | 1,055 | 1,074 |
| Assign a calculation in help | 42 | 884 | 851 | 950 |
| Return to the original channel | MAPLE-73 | 953 | 883 | 1,010 |

### Simultaneous readers

Three repeated protocol runs delivered all 9,300 responses. The table
shows the median of the three per-run percentiles, in milliseconds.

| Readers per post | Delivered across runs | p50 | p95 | p99 |
|---:|---:|---:|---:|---:|
| 100 | 300 / 300 | 9 | 11 | 11 |
| 1,000 | 3,000 / 3,000 | 36 | 50 | 51 |
| 2,000 | 6,000 / 6,000 | 58 | 78 | 80 |

Other work was running on the same machine. An earlier overlapping
run reached 129 ms at p95 with 1,000 readers. These figures describe
short, single-post bursts. They do not establish production capacity
for many simultaneous writers, thousands of active accounts, sustained
traffic, production PostgreSQL or public network latency. The runtime
uses the actual poll and turn functions. The test bypasses the desktop
UI, production sign-in and the daemon's polling timer.
