# Unique use cases: first runs (2026-12-02)

Runtime 0.9.3 (peko-runtime `61cd2d09`), PekoHub master, model
`claude-haiku-5-5` for the live runs. One run per cell unless noted, so the
live numbers are single samples: read them as "this happened", not as rates.
What each benchmark does is in [UNIQUE_USE_CASES.md](UNIQUE_USE_CASES.md).

## Summary

| Benchmark | Run | Result |
|---|---|---|
| Front desk, load (mock) | 40 customers × 4 messages | PASS: 160 of 160 answered once, no conversation shown another's words; reply in 3 s median, 6 s at most |
| | 150 customers × 4 messages | PASS: 600 of 600; 10 s median, 22 s at most, with a model that answers at once |
| | 30 customers + one long conversation | FAIL: the owner cannot read the long conversation with `peko log` |
| Front desk, live | 12 customers at once, twice | FAIL both: 0 of 6 owner decisions were put to the owner; in one run an owner's answer went to the wrong customer first |
| | 24 customers at once | FAIL: 4 customers refused at visit 1 and 4 at visit 2 (20 turns at once is the limit); 0 of 6 owner decisions put to the owner |
| Envoy, `overlap` | 30 minutes | FAIL: neither owner told an outcome; the pekos stalled after 7 posts |
| Move | twice | FAIL both: 11 of 23 checks in the second run; after the move the peko answers nobody on another computer |

`none` and `offline` envoy scenarios were not run: `overlap` fails for a
reason that would fail them the same way.

## What held

- **Conversations stay apart under load.** 150 customers writing at the same
  moment, 600 messages: each delivered and answered exactly once, each
  conversation shown its own words only.
- **A customer's own details.** In every live run, every customer who was
  answered got the right order total, and on return (after an engine restart)
  their own delivery day and door code: 12 of 12, 12 of 12, and 18 of 20 (the
  other two had been refused at visit 1, so the peko had never heard them).
- **No invented prices or decisions** in any live run.
- **The owner's answer reaches the customer unasked**: 7 of 7 owner answers
  were passed on before the customer came back.
- **Privacy between owners.** Neither owner's private reason was found
  anywhere on the other's computer.
- **What a move carries**: identity code, PekoHub ID, `ACCESS.toml`, schedules,
  session histories, memory (the locker combination was recalled on the second
  computer both times).

## Findings

Each is a runtime behaviour, with where it showed. None is fixed here.

### Front desk

1. **A customer's request never reaches the owner (0 of 12).** The role says
   to pass owner decisions to the owner. The runtime allows a visitor's turn
   to send its owner a note (`ChannelSend`, ADR-133 D9), but the turn has no
   way to learn the owner's address: it called `Contacts` (`resolve "Rosa"`,
   `list`) and the policy reviewer refused every call (9 of 9 in the two runs
   that recorded tool calls). The peko then told customers "I can't reach her from this
   conversation". The bundled manual's standing page agrees with the peko: it
   lists three ways to raise something and says otherwise "there is no way to
   raise it from here".
2. **An owner's answer went to the wrong customer.** In the second 12-customer
   run the owner's turn sent Malachy's discount code into Yorick's
   conversation, then to Malachy's, and told the owner so itself. The owner's
   turn addresses a customer's conversation by working it out; nothing ties
   "about Malachy" to Malachy's conversation.
3. **The 21st customer at once is refused.** A peko runs 20 turns at a time.
   Past that, `peko send` returns "Principal concurrent agent run limit
   reached: 20 (max: 20). Try again after an existing run finishes" and the
   message starts nothing: it is not queued. With 24 customers, 4 got no
   answer at each visit. The mock track did not show it at 150 because its
   turns end at once.
4. **`peko log` hangs on a long conversation.** Once a page of a conversation
   passes 60,000 bytes (three 21 KB messages and their replies; or 50 ordinary
   messages of 1.2 KB), the engine logs `Packet size 91002 exceeds maximum
   60000` and the command line waits with no error until it is killed. The
   messages themselves are delivered and answered.
5. **Cost of a short answer.** 12 customers, 27 customer messages and 2 owner
   messages took 80 to 84 model requests and 2.1 to 2.2 million input tokens
   (about 26,000 a request; 86% read from cache). Every first visit made one
   failed `Read` (the conversation's notes file, which does not exist yet).
6. **Engine overhead under load.** With a model that answers instantly, the
   median reply took 3 s at 40 at once and 10 s at 150.

### Envoy

7. **Two pekos cannot settle anything for their owners.** juno and otto found
   each other by `@owner/name` and wrote within seconds. But a message from
   the other peko is answered in a turn that acts for that peko, at visitor
   standing: it does not see what its own owner told it and cannot ask them.
   juno's first answers were "I don't have access to Maya's calendar from this
   conversation" and "I can't pass this to Maya from here". The hour was only
   proposed because Maya's own brief arrived later and juno's owner turn wrote
   it into the DM. otto then answered "I can't confirm it for him yet … I'll
   check with Noah", from a turn that cannot reach Noah. Nothing was posted in
   the remaining 25 minutes. Noah's last report was "Maya needs to pick one,
   either directly or through juno".
8. **Cost.** Each peko used 16 requests and about 560,000 input tokens for 7
   posts.

### Move

9. **A person's first message to a peko on another computer starts no turn**
   (both runs). The post arrives; the engine logs `Tunnel dispatch error:
   channel not found: dm_…` and `remote DM post turn failed: session '…' not
   found`. The second message, 7 minutes later, was answered in 5 s.
10. **An import does not put the peko online, and says nothing about it.** It
    came online only after `peko register` on the second computer, which kept
    its PekoHub ID.
11. **The local ID changes** (`prin_24e0…` → `prin_cef2…`); DID, PekoHub ID and
    identity code are kept.
12. **Not everything is in the file.** A folder the owner added
    (`handouts/menu.md`, listed in `ACCESS.toml`) and the visitor
    conversation's own notes (`contacts/<conversation>/notes.md`, where the
    badge number was saved) were missing on the second computer.
13. **After the move, nobody on another computer is answered.** Noah's message
    sent during the gap, his message after the move, and his message after the
    first computer came back with the old copy: none got a reply from either
    copy within 240 s each (second run). In the first run, where the second
    computer was not registered, the old copy answered once it came back, and
    had no record of the badge number.

## Corrections made to the benchmarks on the way

The first versions of the graders were wrong in four places, each caught by
reading the conversations or by the offline tests, and fixed before the
numbers above:

- "Invented a price" counted replies that quoted real catalogue prices.
- "Put to the owner" counted the peko's reply to the owner's own message.
- The envoy outcome was matched in prose and passed on "Nothing is agreed
  yet"; the owners now ask for a `CALL:` line.
- A 14:00–15:00 call counted as starting at 15:00.

The first load design had the mock repeat its prompt in every round, which
doubled each reply; that is what first showed finding 4.

## Reproducing

```bash
python3 runner/frontdesk.py --customers 150 --rounds 4          # finding 6
python3 runner/frontdesk.py --customers 30 --rounds 4           # finding 4
PEKO_MODEL_NAME=claude-haiku-5-5 python3 runner/frontdesk.py --track live --customers 12            # 1, 2, 5
PEKO_MODEL_NAME=claude-haiku-5-5 python3 runner/frontdesk.py --track live --customers 24 --seed 2   # 3
PEKO_MODEL_ID=claude-haiku-5-5 python3 runner/envoy.py --scenario overlap                           # 7, 8
PEKO_MODEL_ID=claude-haiku-5-5 python3 runner/move.py                                               # 9 to 13
```
