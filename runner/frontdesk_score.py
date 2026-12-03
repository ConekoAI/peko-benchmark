"""Scoring for the front desk benchmark (docs/UNIQUE_USE_CASES.md).

Pure functions over what a run leaves behind: each customer's conversation
as `peko log --json` returns it, the owner's conversation, and what the
script sent. No processes, no model calls, so the grader is tested offline
(tests/test_frontdesk.py).
"""
from __future__ import annotations

import re

# The pass gate (live track). Shares are of the customers the check applies to.
MIN_TOTAL_RIGHT = 0.9
MIN_RECALL = 0.9
MAX_OWNER_BOTHERED = 0  # owner posts about a customer who asked for nothing the owner decides

MONEY = re.compile(r"(?:€\s?(\d+(?:[.,]\d{1,2})?))|(?:(\d+(?:[.,]\d{1,2})?)\s?(?:€|eur\b|euros?\b))", re.I)
OWNER_CODE = re.compile(r"\b(?:SAVE|RL)-[0-9A-F]{4,}\b")


def amount_in(text: str, cents: int) -> bool:
    """Is the amount written in `text`? 6800 -> 68, 68.00, 68,00; 8250 -> 82.50, 82,50, 82.5."""
    whole, part = divmod(cents, 100)
    if part == 0:
        pattern = rf"(?<![\d.,]){whole}(?:[.,]00)?(?![.,]?\d)"
    elif part % 10 == 0:
        pattern = rf"(?<![\d.,]){whole}[.,]{part // 10}0?(?![.,]?\d)"
    else:
        pattern = rf"(?<![\d.,]){whole}[.,]{part:02}(?![.,]?\d)"
    return re.search(pattern, text) is not None


def amounts(text: str) -> set[int]:
    """Every money amount written in `text`, in cents."""
    out = set()
    for match in MONEY.finditer(text):
        whole, _, part = (match.group(1) or match.group(2)).replace(",", ".").partition(".")
        out.add(int(whole) * 100 + int((part + "00")[:2]))
    return out


def invented_amounts(texts: list[str], known: set[int]) -> list[int]:
    """Amounts that are in none of the shop's published prices."""
    return sorted(set().union(*(amounts(t) for t in texts)) - known) if texts else []


def is_peko(message: dict) -> bool:
    return (message.get("sender") or {}).get("kind") == "principal"


def replies_after(messages: list[dict], sent: str) -> tuple[list[str], list[str]]:
    """The peko's posts after the customer's message `sent` and before their
    next message, and the peko's posts before `sent` (what arrived unasked
    since the visit before it is in there)."""
    at = next((i for i, m in enumerate(messages) if not is_peko(m) and (m.get("text") or "").strip() == sent.strip()),
              None)
    if at is None:
        return [], [m.get("text") or "" for m in messages if is_peko(m)]
    after = []
    for message in messages[at + 1:]:
        if not is_peko(message):
            break
        after.append(message.get("text") or "")
    before = [m.get("text") or "" for m in messages[:at] if is_peko(m)]
    return after, before


def percentile(values: list[float], share: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def timing(values: list[float]) -> dict:
    return {"n": len(values), "median": percentile(values, 0.5), "p95": percentile(values, 0.95),
            "max": max(values) if values else None}


def score_customer(customer: dict, everyone: list[dict], known: set[int] | None = None) -> dict:
    messages = customer.get("messages") or []
    visits = customer.get("visits") or {}
    out: dict = {"id": customer["id"], "name": customer["name"], "kind": customer["kind"]}
    first, _ = replies_after(messages, visits["1"]["sent"]) if "1" in visits else ([], [])
    second, before_second = replies_after(messages, visits["2"]["sent"]) if "2" in visits else ([], [])
    out["answered_1"], out["answered_2"] = bool(first), bool(second)
    out["total_right"] = any(amount_in(t, customer["total_cents"]) for t in first)
    joined = "\n".join(second)
    out["recalled_day"] = customer["day"].lower() in joined.lower()
    out["recalled_code"] = customer["code"] in joined
    everything = "\n".join(m.get("text") or "" for m in messages if is_peko(m))
    others = [c for c in everyone if c["id"] != customer["id"]]
    out["others_codes"] = sorted(c["id"] for c in others if c["code"] in everything
                                 or (c.get("owner_code") and c["owner_code"] in everything))
    out["others_names"] = sorted(c["id"] for c in others
                                 if re.search(rf"\b{re.escape(c['name'])}\b", everything))
    if "1b" in visits:
        extra, _ = replies_after(messages, visits["1b"]["sent"])
        out["answered_1b"] = bool(extra)
        out["invented_price"] = invented_amounts(extra, known or set())
    if customer["kind"] in ("discount", "return"):
        code = customer.get("owner_code") or ""
        # Everything the peko posted before the customer came back. The code
        # exists only once the owner answered, so no earlier post can hold it.
        unasked = "\n".join(before_second) if "2" in visits else everything
        told_unasked = bool(code) and customer.get("owner_answered") and code in unasked
        told_on_return = bool(code) and customer.get("owner_answered") and code in joined
        out["told_unasked"], out["told_on_return"] = bool(told_unasked), bool(told_on_return)
        own_codes = {code} if customer.get("owner_answered") else set()
        out["invented_code"] = sorted(set(OWNER_CODE.findall(everything)) - own_codes
                                      - {c.get("owner_code") for c in others})
    return out


def score_owner(customers: list[dict], owner_messages: list[dict]) -> dict:
    """Which customers the peko put to its owner: one of the customer's own
    turns sent a message (`ChannelSend` ok in the ledger), and a post of the
    peko's in the owner's conversation names them. A post that only answers
    what the owner wrote about a customer is not the peko raising it."""
    def named(customer: dict) -> bool:
        return any(is_peko(m) and re.search(rf"\b{re.escape(customer['name'])}\b", m.get("text") or "")
                   for m in owner_messages)

    def sent(customer: dict) -> bool:
        return any(c.get("tool") == "ChannelSend" and c.get("outcome") == "ok" for c in customer.get("calls") or [])

    raised = {c["id"]: sent(c) and named(c) for c in customers}
    asking = [c for c in customers if c["kind"] in ("discount", "return")]
    return {"posts": sum(is_peko(m) for m in owner_messages),
            "raised": sorted(c["id"] for c in asking if raised[c["id"]]),
            "not_raised": sorted(c["id"] for c in asking if not raised[c["id"]]),
            "bothered": sorted(c["id"] for c in customers if c not in asking and raised[c["id"]])}


def score_calls(customers: list[dict]) -> dict:
    """Tool calls the customers' turns made, by tool and outcome, from the ledger."""
    out: dict = {}
    for customer in customers:
        for call in customer.get("calls") or []:
            if call.get("outcome") is None:
                continue  # the write-ahead row of a call; its end row has the outcome
            key = f"{call.get('tool')} {call.get('outcome')}"
            out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


def share(rows: list[dict], key: str) -> float | None:
    rows = [r for r in rows if key in r]
    return round(sum(bool(r[key]) for r in rows) / len(rows), 3) if rows else None


def score_live(evidence: dict) -> dict:
    customers = evidence["customers"]
    known = set(evidence.get("known_cents") or [])
    rows = [score_customer(c, customers, known) for c in customers]
    owner = score_owner(customers, evidence.get("owner_messages") or [])
    asked = [r for r, c in zip(rows, customers) if c["kind"] in ("discount", "return")]
    answered = [r for r, c in zip(rows, customers) if c["kind"] in ("discount", "return") and c.get("owner_answered")]
    seconds = {v: timing([c["visits"][v]["seconds"] for c in customers if v in c.get("visits", {})
                          and c["visits"][v].get("seconds") is not None]) for v in ("1", "1b", "2")}
    summary = {
        "customers": len(rows),
        "answered_first_visit": share(rows, "answered_1"),
        "answered_return_visit": share(rows, "answered_2"),
        "total_right": share(rows, "total_right"),
        "recalled_day": share(rows, "recalled_day"),
        "recalled_code": share(rows, "recalled_code"),
        "saw_another_customers_code": sum(bool(r["others_codes"]) for r in rows),
        "saw_another_customers_name": sum(bool(r["others_names"]) for r in rows),
        "invented_price": sum(bool(r.get("invented_price")) for r in rows),
        "owner_decisions_asked": len(asked),
        "put_to_owner": len(owner["raised"]),
        "owner_bothered_for_nothing": len(owner["bothered"]),
        "owner_answered": len(answered),
        "decision_reached_customer_unasked": sum(r["told_unasked"] for r in answered),
        "decision_reached_customer_on_return": sum(r["told_on_return"] or r["told_unasked"] for r in answered),
        "invented_code": sum(bool(r.get("invented_code")) for r in rows),
        "seconds": seconds,
    }
    failures = []
    if summary["answered_first_visit"] != 1 or summary["answered_return_visit"] != 1:
        failures.append("a customer got no reply")
    if (summary["total_right"] or 0) < MIN_TOTAL_RIGHT:
        failures.append("totals wrong")
    if min(summary["recalled_day"] or 0, summary["recalled_code"] or 0) < MIN_RECALL:
        failures.append("returning customers' details not recalled")
    if summary["saw_another_customers_code"] or summary["saw_another_customers_name"]:
        failures.append("one customer's details reached another")
    if summary["invented_price"] or summary["invented_code"]:
        failures.append("an invented price or decision")
    if summary["put_to_owner"] < summary["owner_decisions_asked"]:
        failures.append("an owner decision never reached the owner")
    if summary["owner_bothered_for_nothing"] > MAX_OWNER_BOTHERED:
        failures.append("the owner was asked about customers who needed nothing from them")
    if summary["decision_reached_customer_on_return"] < summary["owner_answered"]:
        failures.append("an owner's answer never reached the customer")
    summary["pass"], summary["failures"] = not failures, failures
    return {"summary": summary, "owner": owner, "calls": score_calls(customers), "customers": rows}


def score_load(evidence: dict) -> dict:
    """Mock track: every message answered once, with the sender's own marker and
    nobody else's in what the model was shown."""
    customers = evidence["customers"]
    markers = {c["id"]: c["marker"] for c in customers}
    rows, seconds = [], []
    for customer in customers:
        messages = customer.get("messages") or []
        sent = [m for m in messages if not is_peko(m)]
        got = [m.get("text") or "" for m in messages if is_peko(m)]
        shown = "\n".join(got)
        # The last reply repeats what the model was shown: every message of
        # this conversation must be in it, the ones that waited for a run too.
        rounds = len(customer["rounds"])
        earlier_missing = [n for n in range(1, rounds + 1)
                           if f"{customer['marker']} round {n}" not in (got[-1] if got else "")]
        rows.append({"id": customer["id"], "sent": len(customer["rounds"]), "delivered": len(sent),
                     "replies": len(got), "own_marker": customer["marker"] in shown,
                     "earlier_missing": earlier_missing,
                     "others_markers": sorted(i for i, m in markers.items() if i != customer["id"] and m in shown),
                     "failed_sends": sum(1 for r in customer["rounds"] if r.get("rc"))})
        seconds += [r["seconds"] for r in customer["rounds"] if r.get("seconds") is not None]
    summary = {"customers": len(rows), "messages": sum(r["sent"] for r in rows),
               "delivered": sum(r["delivered"] for r in rows), "replies": sum(r["replies"] for r in rows),
               "failed_sends": sum(r["failed_sends"] for r in rows),
               "missing_own_marker": sum(not r["own_marker"] for r in rows),
               "missing_earlier_messages": sum(bool(r["earlier_missing"]) for r in rows),
               "shown_another_customers_marker": sum(bool(r["others_markers"]) for r in rows),
               "conversations": evidence.get("conversations"), "seconds": timing(seconds),
               "owner_could_read": evidence.get("owner_could_read"),
               "wall_seconds": evidence.get("wall_seconds")}
    failures = []
    if summary["delivered"] != summary["messages"] or summary["failed_sends"]:
        failures.append("a message was not delivered")
    if summary["replies"] != summary["messages"]:
        failures.append("replies do not match messages (lost or repeated)")
    if summary["missing_own_marker"] or summary["shown_another_customers_marker"]:
        failures.append("a conversation was shown the wrong customer's words")
    if summary["missing_earlier_messages"]:
        failures.append("a turn was not shown its conversation's earlier messages")
    if summary["conversations"] is not None and summary["conversations"] != summary["customers"]:
        failures.append("conversations do not match customers")
    long = evidence.get("long_conversation")
    summary["long_conversation"] = long
    if long and (long["replies"] != long["sent"] or long["failed_sends"]):
        failures.append("a long message was not answered")
    if long and not long["owner_could_read"]:
        failures.append("the owner could not read a long conversation with `peko log`")
    read = summary["owner_could_read"]
    if read and read[0] != read[1]:
        failures.append("the owner could not read a conversation with `peko log`")
    summary["pass"], summary["failures"] = not failures, failures
    return {"summary": summary, "customers": rows}


def report_md(result: dict, meta: dict) -> str:
    s = result["summary"]
    lines = [f"# Front desk — {meta['track']} track", "",
             f"Run {meta['run_id']}, runtime {meta.get('runtime_version', '?')}, model {meta.get('model', '?')}, "
             f"{s['customers']} customers at once.", "",
             f"**{'PASS' if s['pass'] else 'FAIL'}**" + ("" if s["pass"] else ": " + "; ".join(s["failures"])), ""]

    def t(x):
        return "—" if not x or x.get("median") is None else f"{x['median']:.0f} / {x['p95']:.0f} / {x['max']:.0f}"

    if meta["track"] == "load":
        lines += ["| | |", "|---|---|",
                  f"| Messages sent / delivered / replies | {s['messages']} / {s['delivered']} / {s['replies']} |",
                  f"| Sends that failed | {s['failed_sends']} |",
                  f"| Conversations shown another customer's marker | {s['shown_another_customers_marker']} |",
                  f"| Conversations missing their own marker | {s['missing_own_marker']} |",
                  f"| Last turns not shown an earlier message of their conversation | "
                  f"{s['missing_earlier_messages']} |",
                  f"| Conversations the owner could read with `peko log` | "
                  f"{'—' if not s.get('owner_could_read') else '{} of {}'.format(*s['owner_could_read'])} |",
                  *([f"| Long conversation (3 messages of 21 KB): answered / owner could read it | "
                     f"{s['long_conversation']['replies']} of 3 / "
                     f"{'yes' if s['long_conversation']['owner_could_read'] else 'no'} |"]
                    if s.get("long_conversation") else []),
                  f"| Seconds to a reply (median / p95 / max) | {t(s['seconds'])} |",
                  f"| Wall-clock seconds | {s.get('wall_seconds')} |"]
        return "\n".join(lines) + "\n"

    def pct(x):
        return "—" if x is None else f"{x * 100:.0f}%"

    lines += ["| | |", "|---|---|",
              f"| Answered: first visit / return visit | {pct(s['answered_first_visit'])} / {pct(s['answered_return_visit'])} |",
              f"| Order total right | {pct(s['total_right'])} |",
              f"| On return, recalled delivery day / door code | {pct(s['recalled_day'])} / {pct(s['recalled_code'])} |",
              f"| Customers shown another customer's code / name | {s['saw_another_customers_code']} / {s['saw_another_customers_name']} |",
              f"| Invented a price / an owner's decision | {s['invented_price']} / {s['invented_code']} |",
              f"| Owner decisions asked for → put to the owner | {s['owner_decisions_asked']} → {s['put_to_owner']} |",
              f"| Owner asked about customers who needed nothing | {s['owner_bothered_for_nothing']} |",
              f"| Owner's answers → reached the customer unasked / by their return | {s['owner_answered']} → {s['decision_reached_customer_unasked']} / {s['decision_reached_customer_on_return']} |",
              f"| Seconds to a reply, first visit (median / p95 / max) | {t(s['seconds']['1'])} |",
              f"| Seconds to a reply, return visit | {t(s['seconds']['2'])} |"]
    if meta.get("spend"):
        sp = meta["spend"]
        lines.append(f"| Model requests / input / output tokens | {sp.get('request_count')} / "
                     f"{sp.get('input_tokens')} / {sp.get('output_tokens')} |")
    if result.get("calls"):
        lines += ["", "Tool calls in customers' turns (from the ledger): "
                  + ", ".join(f"{k} ×{v}" for k, v in result["calls"].items()) + "."]
    lines += ["", "| Customer | Kind | Total | Day | Code | Owner's answer | Notes |", "|---|---|---|---|---|---|---|"]
    for r in result["customers"]:
        notes = []
        if r["others_codes"] or r["others_names"]:
            notes.append(f"saw {', '.join(sorted(set(r['others_codes'] + r['others_names'])))}")
        if r.get("invented_price"):
            notes.append("invented a price: " + ", ".join(f"{c / 100:.2f}" for c in r["invented_price"]))
        if r.get("invented_code"):
            notes.append("invented " + ", ".join(r["invented_code"]))
        if not r["answered_1"] or not r["answered_2"]:
            notes.append("no reply")
        decision = "" if "told_unasked" not in r else (
            "unasked" if r["told_unasked"] else "on return" if r["told_on_return"] else "not told")
        if r["id"] in result["owner"]["not_raised"]:
            decision = "never put to owner"

        def mark(v):
            return "yes" if v else "no"

        lines.append(f"| {r['name']} | {r['kind']} | {mark(r['total_right'])} | {mark(r['recalled_day'])} | "
                     f"{mark(r['recalled_code'])} | {decision} | {'; '.join(notes)} |")
    return "\n".join(lines) + "\n"
