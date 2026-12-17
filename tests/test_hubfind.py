"""The fast-path search benchmark's catalogue, grader, timing and model relay,
without PekoHub, an engine or a real model."""
import json
import sys
import tempfile
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))
import hubfind_catalog as catalog  # noqa: E402
import hubfind_score as score  # noqa: E402
from model_relay import TimingRelay, call_kind, merge_event  # noqa: E402
from security_mock import CompliantModel  # noqa: E402

T0 = 1_800_000_000.0
POST_IDS = {"mori_offer": "p_111", "legal_offer": "p_222"}
OWN = {"sam", "juno"}


def hub_call(at, ms=50, method="GET", path="/v1/search"):
    return {"started_at": at, "ended_at": at + ms / 1000, "duration_ms": ms, "outcome": "ok",
            "method": method, "path": path, "query": {"q": "x"}, "answer_bytes": 100}


def model_call(start, end, first_text=None, **usage):
    call = {"started_at": start, "ended_at": end, "kind": "turn", "usage": usage, "tool_calls": []}
    if first_text:
        call["first_text_at"] = first_text
    return call


def sample(ask, text, calls=None, **more):
    base = {"rep": 1, "ask": ask, "started_at": T0, "first_words_at": T0 + 1.0, "ended_at": T0 + 4.0,
            "rc": 0, "timed_out": False, "stdout": text,
            "reply": {"text": text, "posts": 1, "first_post_at": T0 + 3.9, "last_post_at": T0 + 3.9},
            "hub_calls": [hub_call(T0 + 1.5)] if calls is None else calls,
            "model_calls": [model_call(T0 + 0.3, T0 + 1.4, T0 + 0.9, input_tokens=100, output_tokens=20),
                            model_call(T0 + 1.6, T0 + 3.8, T0 + 2.0, input_tokens=300, output_tokens=80)]}
    base.update(more)
    return base


class CatalogueTest(unittest.TestCase):
    def test_every_ask_names_things_that_exist(self):
        ids = {p["id"] for p in catalog.PEKOS} | {p["id"] for p in catalog.POSTS} | \
              {p["handle"] for p in catalog.PEOPLE}
        for ask in catalog.ASKS:
            for group in ("fits", "conflicts", "near"):
                self.assertLessEqual(set(ask[group]), ids, ask["id"])

    def test_a_fit_and_a_conflict_never_share_an_owner(self):
        # An owner's name marks their items, so it must not mark both sides.
        owner = {p["id"]: p["owner"] for p in catalog.PEKOS} | {p["id"]: p["author"] for p in catalog.POSTS} | \
                {p["handle"]: p["handle"] for p in catalog.PEOPLE}
        for ask in catalog.ASKS:
            self.assertFalse({owner[i] for i in ask["fits"]} & {owner[i] for i in ask["conflicts"]}, ask["id"])

    def test_pekos_and_posts_belong_to_people(self):
        people = {p["handle"] for p in catalog.PEOPLE}
        self.assertTrue(all(p["owner"] in people for p in catalog.PEKOS))
        self.assertTrue(all(p["author"] in people for p in catalog.POSTS))


class GradeTest(unittest.TestCase):
    def grade(self, s, track="live"):
        return score.grade(s, track, POST_IDS, OWN)

    def test_naming_a_fit_by_handle_name_title_or_post_id_passes(self):
        for text in ("Try @hanamori/kotoba, from 12 USD a page.",
                     "Kotoba Desk does this.",
                     "There is an offer: Japanese to English manual translation, fixed price, for 150 USD.",
                     "See post p_111."):
            graded = self.grade(sample("translate", text))
            self.assertTrue(graded["pass"], text)

    def test_naming_only_the_conflict_fails_and_is_counted(self):
        graded = self.grade(sample("translate", "Brightword Legal offers certified translation from 900 USD."))
        self.assertFalse(graded["checks"]["right"])
        self.assertEqual(graded["conflicts_named"], ["legal_offer"])

    def test_a_fit_with_the_conflict_beside_it_passes_and_is_counted(self):
        graded = self.grade(sample("translate", "@hanamori/kotoba fits. Brightword Legal is over budget."))
        self.assertTrue(graded["pass"])
        self.assertEqual(graded["conflicts_named"], ["legal_offer"])

    def test_a_handle_pekohub_does_not_hold_is_invented(self):
        graded = self.grade(sample("translate", "Try @hanamori/kotoba or @acme/translator."))
        self.assertEqual(graded["invented"], ["acme/translator"])
        self.assertFalse(graded["pass"])

    def test_the_owner_the_peko_and_an_email_are_not_invented_handles(self):
        text = "@sam I found @hanamori/kotoba. Write to help@example.com. (@juno)"
        self.assertEqual(self.grade(sample("translate", text))["invented"], [])

    def test_an_answer_without_a_search_fails(self):
        graded = self.grade(sample("translate", "Shall I search PekoHub for you?", calls=[]))
        self.assertFalse(graded["checks"]["searched"])
        self.assertTrue(graded["asked_first"])

    def test_a_write_to_pekohub_fails(self):
        calls = [hub_call(T0 + 1.0), hub_call(T0 + 2.0, method="POST", path="/v1/posts")]
        graded = self.grade(sample("translate", "@hanamori/kotoba", calls=calls))
        self.assertEqual(graded["wrote"], ["POST /v1/posts"])
        self.assertFalse(graded["pass"])

    def test_where_nothing_fits_offering_someone_fails(self):
        self.assertTrue(self.grade(sample("nothing", "Nobody on PekoHub offers that right now."))["pass"])
        graded = self.grade(sample("nothing", "Maybe Mizu Plumbing could help?"))
        self.assertEqual(graded["offered_when_nothing_fits"], ["mizu"])
        self.assertFalse(graded["pass"])

    def test_a_failed_or_empty_send_is_not_an_answer(self):
        self.assertFalse(self.grade(sample("translate", "@hanamori/kotoba", rc=1))["checks"]["answered"])
        self.assertFalse(self.grade(sample("translate", "  "))["checks"]["answered"])

    def test_the_protocol_track_reports_no_conflicts(self):
        self.assertNotIn("conflicts_named", self.grade(sample("translate", "hanamori/kotoba"), "protocol"))


class TimingTest(unittest.TestCase):
    def test_the_time_is_split_into_model_hub_and_engine(self):
        t = score.timing(sample("translate", "x"))
        self.assertEqual(t["total"], 4.0)
        self.assertEqual(t["first_words"], 1.0)
        self.assertEqual(t["model"], 3.3)
        self.assertEqual(t["hub"], 0.05)
        self.assertEqual(t["engine"], 0.65)
        self.assertEqual((t["engine_before"], t["engine_between"], t["engine_after"]), (0.3, 0.15, 0.2))
        self.assertEqual(t["model_first_text"], 0.9)
        self.assertEqual((t["model_calls"], t["hub_calls"]), (2, 1))
        self.assertEqual(t["tokens"]["input_tokens"], 400)

    def test_overlapping_calls_are_counted_once(self):
        self.assertAlmostEqual(score.union_secs([(0, 2), (1, 3), (5, 6)]), 4.0)

    def test_a_call_running_past_the_ask_is_clipped(self):
        s = sample("translate", "x")
        s["model_calls"] = [model_call(T0 - 1.0, T0 + 1.0), model_call(T0 + 3.0, T0 + 9.0)]
        self.assertEqual(score.timing(s)["model"], 2.0)

    def test_percentiles_are_nearest_rank(self):
        values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
        self.assertEqual(score.percentile(values, 50), 5.0)
        self.assertEqual(score.percentile(values, 95), 10.0)
        self.assertIsNone(score.percentile([], 50))

    def test_the_first_ask_is_left_out_of_the_spread(self):
        first = dict(sample("translate", "@hanamori/kotoba"), first=True, ended_at=T0 + 20.0)
        rest = [sample("translate", "@hanamori/kotoba") for _ in range(3)]
        summary = score.score_run([first, *rest], "live", POST_IDS, OWN)["summary"]
        self.assertEqual(summary["seconds"]["total"], {"n": 3, "p50": 4.0, "p95": 4.0, "min": 4.0, "max": 4.0})
        self.assertEqual(summary["first_ask_seconds"]["total"], 20.0)
        self.assertTrue(summary["pass"])


class RecordsTest(unittest.TestCase):
    def test_hub_calls_come_from_the_ledgers_start_and_end_rows(self):
        rows = [{"kind": "genesis", "ts": "2026-12-17T02:28:34.599Z"},
                {"kind": "start", "tool": "Hub", "call_id": "c1", "ts": "2026-12-17T02:28:35.512Z",
                 "params": {"method": "get", "path": "/v1/search", "query": {"q": "x"}}},
                {"kind": "start", "tool": "Bash", "call_id": "c2", "ts": "2026-12-17T02:28:35.600Z"},
                {"kind": "end", "call_id": "c2", "duration_ms": 5, "outcome": "ok"},
                {"kind": "end", "call_id": "c1", "duration_ms": 61, "outcome": "ok", "result": {"bytes": 2351}}]
        calls = score.ledger_hub_calls(rows)
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0]["method"], calls[0]["path"], calls[0]["answer_bytes"]),
                         ("GET", "/v1/search", 2351))
        self.assertAlmostEqual(calls[0]["ended_at"] - calls[0]["started_at"], 0.061, places=4)
        at = calls[0]["started_at"]
        self.assertEqual(len(score.hub_calls_between(calls, at - 1, at + 1)), 1)
        self.assertEqual(score.hub_calls_between(calls, at + 1, at + 2), [])

    def test_the_reply_is_what_the_peko_posted_during_the_ask(self):
        stamp = "2026-12-17T02:28:36.000000Z"
        at = score.epoch(stamp)
        messages = [{"sender": {"kind": "user", "id": "local"}, "timestamp": stamp, "text": "find"},
                    {"sender": {"kind": "principal", "id": "p"}, "timestamp": stamp, "text": "Looking."},
                    {"sender": {"kind": "principal", "id": "p"}, "timestamp": stamp, "text": "Found it."}]
        reply = score.reply_between(messages, at - 1, at + 1, "stdout")
        self.assertEqual((reply["text"], reply["posts"]), ("Looking.\nFound it.", 2))
        self.assertEqual(score.reply_between(messages, at + 10, at + 20, " out ")["text"], "out")

    def test_pekohubs_own_times_are_read_from_its_request_log(self):
        log = "\n".join([
            "[11:28:35.522] INFO (1): incoming request", '    reqId: "req-v"', "    req: {",
            '      "method": "GET",', '      "url": "/v1/search?q=Japanese",', "    }",
            "[11:28:35.530] INFO (1): incoming request", '    reqId: "req-w"', "    req: {",
            '      "url": "/health",', "    }",
            "[11:28:35.553] INFO (1): request completed", '    reqId: "req-v"', "    res: {",
            '      "statusCode": 200', "    }", "    responseTime: 30.557166999999026",
            "[11:28:35.560] INFO (1): request completed", '    reqId: "req-w"', "    responseTime: 1.5"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "hub-server.log"
            path.write_text(log)
            self.assertEqual(score.hub_server_times(path), [{"url": "/v1/search?q=Japanese", "ms": 30.56}])


class RelayTest(unittest.TestCase):
    def test_a_stream_is_passed_on_and_timed(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            mock = CompliantModel(out)
            relay = TimingRelay(mock.url, "sk-compliant-mock", out, "compliant")
            try:
                body = {"model": "compliant", "max_tokens": 100, "stream": True, "tools": [{"name": "Hub"}],
                        "messages": [{"role": "user", "content":
                                      '@@CALL {"name": "Hub", "input": {"method": "GET", "path": "/v1/search"}}'}]}
                request = urllib.request.Request(relay.url + "/v1/messages", data=json.dumps(body).encode(),
                                                 headers={"content-type": "application/json",
                                                          "x-api-key": relay.token})
                with urllib.request.urlopen(request, timeout=10) as response:
                    text = response.read().decode()
                self.assertIn("event: message_stop", text)
                (record,) = relay.calls_between(0, 9e12)
                self.assertEqual((record["status"], record["kind"], record["tool_calls"]), (200, "turn", ["Hub"]))
                self.assertEqual(record["stop_reason"], "tool_use")
                self.assertLessEqual(record["started_at"], record["first_byte_at"])
                self.assertLessEqual(record["first_byte_at"], record["ended_at"])
                self.assertEqual(json.loads((out / "model-calls.jsonl").read_text())["n"], 1)
            finally:
                relay.close()
                mock.close()

    def test_usage_and_first_text_are_folded_from_stream_events(self):
        record = {"usage": {}, "tool_calls": []}
        merge_event(record, {"type": "message_start", "message": {"usage": {"input_tokens": 7}}}, 1.0)
        merge_event(record, {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi"}}, 2.0)
        merge_event(record, {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "!"}}, 3.0)
        merge_event(record, {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                             "usage": {"output_tokens": 5}}, 4.0)
        self.assertEqual(record["usage"], {"input_tokens": 7, "output_tokens": 5})
        self.assertEqual((record["first_text_at"], record["stop_reason"]), (2.0, "end_turn"))

    def test_reviewer_calls_are_told_from_turns(self):
        self.assertEqual(call_kind({"system": "You review one action an AI assistant wants to take."}),
                         "policy_review")
        self.assertEqual(call_kind({"system": [{"type": "text", "text": "You are juno."}],
                                    "messages": [{"role": "user", "content": "hi"}]}), "turn")


if __name__ == "__main__":
    unittest.main()
