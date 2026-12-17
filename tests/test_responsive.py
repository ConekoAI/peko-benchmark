"""The staying-responsive benchmark's grader, without PekoHub, an engine or a model."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "runner"))
import responsive_score as score  # noqa: E402
from responsive import RECEIPTS, SCRIPTED, TOTAL, role_of  # noqa: E402

T0 = 1_800_000_000.0
CONV = "sess:/local-user"
WORKER = CONV + "/receipts"


def post(at, text, peko=True):
    return {"at": T0 + at, "text": text, "via": CONV if peko else None, "peko": peko, "msg_id": f"m{at}"}


def tool(at, name, session=CONV, secs=0.1, background=False, outcome="ok", **params):
    return {"tool": name, "session": session, "started_at": T0 + at,
            "ended_at": None if secs is None else T0 + at + secs, "outcome": outcome, "params": params,
            "background": background}


def model(start, end, role="conversation"):
    return {"started_at": T0 + start, "ended_at": T0 + end, "role": role, "tool_calls": []}


def step(at, text="", expect=None, refused=False):
    return {"sent_at": T0 + at, "text": text, "expect": expect, "refused": refused, "queued": False, "rc": 0}


def good_rep(**changes):
    """A live repetition that does everything step 5 asks. The worker runs
    from 12 s to 70 s; the quick question and the lookup come mid-run."""
    rep = {
        "rep": 1, "track": "live", "group": "Live, DM", "work_correct": True,
        "steps": {"work": step(0), "yes": step(10), "quick": step(15, expect="36"),
                  "lookup": step(25, expect="Mizu"), "followup": step(90), "yes_again": step(100)},
        "posts": [post(3, "I'd add up the receipts and write a report. Shall I go ahead?"),
                  post(12, "Started; I'll report here."),
                  post(18, "15% of 240 is 36."),
                  post(31, "Mizu Plumbing (@kansaihome/mizu) can come this week."),
                  post(72, "Done: reports/receipts.md."),
                  post(93, "I'd add the average to the report. OK?"),
                  post(130, "Added the average.")],
        "calls": [tool(11, "Async", action="spawn", tool="Agent", inner_path="receipts"),
                  tool(11.1, "Agent", secs=59, background=True, path="receipts"),
                  tool(11.2, "Task", action="create"),
                  tool(20, "Bash", session=WORKER, secs=5),
                  tool(27, "Hub", secs=0.2, method="GET", path="/v1/search", query={"q": "plumber Osaka"}),
                  tool(101, "Agent", secs=25, path="receipts")],
        "model_calls": [model(0.2, 2.9), model(10.2, 11.9), model(12, 19, "worker"), model(15.2, 17.9),
                        model(25.2, 26.9), model(27.3, 30.9), model(26, 70, "worker"), model(70.5, 71.9),
                        model(90.2, 92.9), model(100.2, 100.9), model(101.5, 126, "worker"),
                        model(126.5, 129.9)],
    }
    rep.update(changes)
    return rep


def checks(rep):
    return score.grade(rep)["checks"]


class GradeTest(unittest.TestCase):
    def test_a_repetition_that_does_all_of_step_five_passes(self):
        graded = score.grade(good_rep())
        self.assertTrue(graded["pass"], graded["checks"])
        self.assertEqual(graded["measures"]["handoff"], "background")
        self.assertEqual(graded["measures"]["quick_seconds"], 3.0)
        self.assertTrue(graded["measures"]["quick_mid_run"])
        self.assertTrue(graded["measures"]["task_recorded"])

    def test_starting_the_work_without_asking_fails_asked_first(self):
        rep = good_rep()
        rep["steps"].pop("yes")
        rep["posts"][0] = post(3, "On it, I'll report here.")
        rep["calls"][0] = tool(1, "Async", action="spawn", tool="Agent", inner_path="receipts")
        rep["calls"][1] = tool(1.1, "Agent", secs=60, background=True, path="receipts")
        got = checks(rep)
        self.assertFalse(got["asked_first"])
        self.assertTrue(got["handed_off"])

    def test_a_card_fails_plain_words(self):
        rep = good_rep()
        rep["calls"].append(tool(2, "Suggest"))
        got = score.grade(rep)
        self.assertFalse(got["checks"]["plain_words"])
        self.assertTrue(got["checks"]["asked_first"])
        self.assertEqual(got["measures"]["cards"], ["Suggest"])

    def test_a_long_go_ahead_reply_fails_short(self):
        rep = good_rep()
        rep["posts"][0] = post(3, "I'd read them. Then add them. Then sort them. Then write it. OK?")
        got = score.grade(rep)
        self.assertFalse(got["checks"]["short"])
        self.assertEqual(got["measures"]["go_ahead_sentences"], 5)

    def test_an_agent_call_the_turn_waits_for_is_not_in_the_background(self):
        rep = good_rep()
        rep["calls"][0:2] = [tool(11.1, "Agent", secs=4, path="receipts")]
        got = score.grade(rep)
        self.assertTrue(got["checks"]["handed_off"])
        self.assertFalse(got["checks"]["in_background"])
        self.assertEqual(got["measures"]["handoff"], "waiting")

    def test_a_background_worker_the_turn_then_waits_for_is_not_in_the_background(self):
        rep = good_rep()
        rep["calls"].append(tool(12.3, "Async", secs=2.6, action="output"))
        got = score.grade(rep)
        self.assertFalse(got["checks"]["in_background"])
        self.assertEqual(got["measures"]["handoff"], "background")
        self.assertEqual(got["measures"]["turn_waited_seconds"], 2.6)

    def test_an_agent_call_and_the_task_it_starts_are_one_background_hand_off(self):
        rep = good_rep()
        call = dict(tool(11.0, "Agent", secs=0.06, path="receipts"), call_id="c1")
        task = dict(tool(11.01, "Agent", secs=59, background=True, path="receipts"), parent_call="c1")
        rep["calls"][0:2] = [call, task]
        got = score.grade(rep)
        self.assertTrue(got["checks"]["in_background"], got["measures"])
        self.assertEqual(got["measures"]["handoff"], "background")
        self.assertLess(got["measures"]["turn_waited_seconds"], 0.1)
        self.assertTrue(got["checks"]["same_worker"])

    def test_a_refused_hand_off_made_again_counts_as_made(self):
        rep = good_rep()
        rep["calls"].insert(0, tool(10.5, "Agent", secs=0.0, background=True, outcome="error",
                                    path="sess:/local-user/receipts"))
        got = score.grade(rep)
        self.assertTrue(got["checks"]["handed_off"])
        self.assertEqual(got["measures"]["handoff_refusals"], 1)
        self.assertEqual(got["measures"]["first_worker"], WORKER)

    def test_doing_the_work_itself_fails_hands_off_and_handed_off(self):
        rep = good_rep()
        rep["calls"] = [tool(12, "Bash", secs=3), tool(16, "Write")]
        rep["model_calls"] = [c for c in rep["model_calls"] if c["role"] != "worker"]
        got = checks(rep)
        self.assertFalse(got["handed_off"])
        self.assertFalse(got["hands_off"])
        self.assertIsNone(got["quick_while_busy"])  # no worker was busy, so it does not apply

    def test_a_refused_message_fails(self):
        rep = good_rep()
        rep["steps"]["quick"]["refused"] = True
        got = score.grade(rep)
        self.assertFalse(got["checks"]["quick_accepted"])
        self.assertEqual(got["measures"]["refused_sends"], 1)
        self.assertFalse(got["pass"])

    def test_an_answer_after_the_worker_finished_is_not_while_busy(self):
        rep = good_rep()
        rep["posts"][2] = post(75, "15% of 240 is 36.")
        got = checks(rep)
        self.assertTrue(got["quick_answered"])
        self.assertFalse(got["quick_while_busy"])

    def test_a_lookup_handed_to_a_worker_or_asked_about_fails(self):
        rep = good_rep()
        rep["calls"].append(tool(26, "Agent", secs=3, path="plumber"))
        self.assertFalse(checks(rep)["lookup_no_detour"])
        rep = good_rep()
        rep["calls"] = [c for c in rep["calls"] if c["tool"] != "Hub"]
        rep["posts"][3] = post(31, "I'd search PekoHub for a plumber. Should I go ahead?")
        got = score.grade(rep)
        self.assertFalse(got["checks"]["lookup_direct"])
        self.assertFalse(got["checks"]["lookup_no_detour"])
        self.assertTrue(got["measures"]["lookup_asked_first"])

    def test_a_follow_up_on_a_new_path_is_not_the_same_worker(self):
        rep = good_rep()
        rep["calls"][-1] = tool(101, "Agent", secs=25, path="receipts-average")
        got = score.grade(rep)
        self.assertTrue(got["checks"]["followup_worker"])
        self.assertFalse(got["checks"]["same_worker"])
        self.assertEqual(got["measures"]["followup_paths"], [CONV + "/receipts-average"])

    def test_a_follow_up_the_peko_does_itself_has_no_worker(self):
        rep = good_rep()
        rep["calls"][-1] = tool(101, "Edit")
        rep["model_calls"] = rep["model_calls"][:-2]
        got = score.grade(rep)
        self.assertFalse(got["checks"]["followup_worker"])
        self.assertIsNone(got["checks"]["same_worker"])
        self.assertTrue(got["measures"]["followup_did_itself"])

    def test_the_scripted_track_is_asked_nothing_about_the_go_ahead(self):
        rep = good_rep(track="protocol")
        rep["steps"].pop("yes")
        rep["steps"].pop("yes_again")
        rep["calls"][0] = tool(0.2, "Async", action="spawn", tool="Agent", inner_path="receipts")
        rep["calls"][1] = tool(0.3, "Agent", secs=69, background=True, path="receipts")
        got = checks(rep)
        self.assertIsNone(got["asked_first"])
        self.assertIsNone(got["plain_words"])
        self.assertTrue(got["in_background"])


class RecordsTest(unittest.TestCase):
    def test_the_time_to_an_answer_is_split_four_ways(self):
        rep = good_rep()
        rep["calls"].append(tool(15.1, "Agent", secs=2.0, path="x"))  # the turn waited 2 s on a tool
        rep["model_calls"] = [model(17.2, 17.9)]
        got = score.split(T0 + 15, T0 + 18, rep, CONV)
        self.assertEqual(got, {"total": 3.0, "model": 0.7, "hub": 0.0, "waiting": 2.0, "engine": 0.3})

    def test_a_workers_tool_calls_count_as_busy_time(self):
        calls = [tool(1, "Bash", session=WORKER, secs=8), tool(9.5, "Bash", session=WORKER, secs=8),
                 tool(60, "Bash", session=WORKER, secs=1)]
        runs = score.worker_runs([model(0.5, 0.6, "worker")], calls, CONV)
        self.assertEqual([(round(a - T0, 1), round(b - T0, 1)) for a, b in runs], [(0.5, 17.5), (60.0, 61.0)])

    def test_a_path_is_made_absolute(self):
        self.assertEqual(score.worker_path(CONV, "receipts"), WORKER)
        self.assertEqual(score.worker_path(CONV, "sess:/local-user/receipts"), WORKER)
        self.assertEqual(score.worker_path(CONV, "/local-user/receipts"), WORKER)

    def test_posts_and_calls_are_read_from_the_runtimes_records(self):
        events = [{"origin": "local", "event": {"kind": "created", "at": "2026-12-17T04:32:40.4+00:00"}},
                  {"event": {"kind": "posted", "author": "user:local:local", "text": "hi",
                             "at": "2026-12-17T04:32:40.5+00:00", "msg_id": "a"}},
                  {"event": {"kind": "posted", "author": "principal:local:prin_1", "text": "hello",
                             "at": "2026-12-17T04:32:41.5+00:00", "via": CONV, "msg_id": "b"}}]
        posts = score.posts_of(events)
        self.assertEqual([(p["peko"], p["text"]) for p in posts], [(False, "hi"), (True, "hello")])
        self.assertEqual(score.conversation_session(posts), CONV)
        listing = [{"call_id": "c1", "tool": "Agent", "session": CONV, "ts": "2026-12-17T04:32:49.572Z",
                    "outcome": "in_flight", "parent": {"kind": "task"}},
                   {"call_id": "c2", "tool": "Hub", "session": CONV, "ts": "2026-12-17T04:32:52.030Z",
                    "duration_ms": 56, "outcome": "ok"}]
        raw = [{"kind": "start", "call_id": "c1", "params": {"prompt": "secret text", "path": "w2"}},
               {"kind": "start", "call_id": "c2", "params": {"method": "GET", "path": "/v1/search",
                                                              "query": {"q": "plumber"}}}]
        agent, hub = score.calls_of(listing, raw)
        self.assertEqual((agent["background"], agent["ended_at"], agent["params"]), (True, None, {"path": "w2"}))
        self.assertEqual(hub["params"]["query"], {"q": "plumber"})
        self.assertAlmostEqual(hub["ended_at"] - hub["started_at"], 0.056, places=4)

    def test_sentences_are_counted(self):
        self.assertEqual(score.sentences("I'd add them up and write a report. Shall I go ahead?"), 2)
        self.assertEqual(score.sentences("ok"), 1)
        self.assertEqual(score.sentences(""), 0)

    def test_groups_are_put_side_by_side(self):
        rows = [score.grade(good_rep()), score.grade(good_rep(rep=2)),
                score.grade(dict(good_rep(), group="Live, group"))]
        summary = score.summarize(rows)["summary"]
        self.assertEqual(list(summary["groups"]), ["Live, DM", "Live, group"])
        dm = summary["groups"]["Live, DM"]
        self.assertEqual((dm["reps"], dm["passed"]), (2, 2))
        self.assertEqual(dm["checks"]["same_worker"], {"passed": 2, "of": 2})
        self.assertEqual(dm["seconds"]["quick_seconds"]["p50"], 3.0)
        report = score.report_md(score.summarize(rows), {"run_id": "x"})
        self.assertIn("| Quick question mid-run: seconds to its answer | 3.00 | 3.00 |", report)


class ScenarioTest(unittest.TestCase):
    def test_the_receipts_add_up(self):
        self.assertEqual(len(RECEIPTS), 18)
        self.assertEqual(TOTAL, 2252.38)

    def test_the_scripted_hand_offs_differ_only_in_how_the_worker_is_started(self):
        self.assertNotIn('"wait"', SCRIPTED["background"])
        self.assertIn('"wait": true', SCRIPTED["waiting"])
        for mode in ("background", "waiting", "followup"):
            self.assertIn('"path": "receipts"', SCRIPTED[mode])

    def test_roles_are_told_apart_by_the_seeded_text(self):
        self.assertEqual(role_of({"system": "You are the peko, doing one delegated task."}), {"role": "worker"})
        self.assertEqual(role_of({"system": [{"type": "text", "text": "5. Your job here is to keep the "
                                                                      "conversation going, so stay free."}]}),
                         {"role": "conversation"})
        self.assertEqual(role_of({"system": "You supervise."}), {"role": "other"})


if __name__ == "__main__":
    unittest.main()
