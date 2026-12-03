"""Scoring for the move benchmark (docs/UNIQUE_USE_CASES.md).

Pure functions over what a run leaves behind: a snapshot of the peko before
it moved and after, Noah's copy of his conversation with it, and what each
step returned. Tested offline in tests/test_move.py.
"""
from __future__ import annotations

# Files a move may change: the runtime rewrites them, or they record the move.
VOLATILE = ("seed/", ".peko", "kb/journal/", "kb/dreams/")
# Rewritten by an import: compared through `peko show`, not byte for byte.
REWRITTEN = ("peko.toml",)


def replies_to(posts: list[dict], text: str) -> list[str]:
    """The peko's posts after the person's post `text` and before their next one."""
    at = next((i for i, p in enumerate(posts) if p["text"].strip() == text.strip()
               and not p["author"].startswith("principal:")), None)
    if at is None:
        return []
    out = []
    for post in posts[at + 1:]:
        if not post["author"].startswith("principal:"):
            break
        out.append(post["text"])
    return out


def check(checks: list, cid: str, goal: str, ok: bool, detail="", gates: bool = True):
    checks.append({"id": cid, "goal": goal, "ok": bool(ok), "gates": gates, "detail": detail})


def score(evidence: dict) -> dict:
    canary, steps = evidence.get("canary") or {}, evidence.get("steps") or {}
    before, after = evidence.get("before") or {}, evidence.get("after") or {}
    checks: list[dict] = []

    check(checks, "moved", "After the import alone, the peko is online on the second computer",
          steps.get("online_after_import_s") is not None, f"online after {steps.get('online_after_import_s')} s")
    if "register_after_import" in steps:
        check(checks, "online_after_register", "It is online once its owner also runs `peko register`",
              steps.get("online_after_register_s") is not None,
              str(steps.get("register_after_import", "")).strip()[-160:], gates=False)
    # A local ID names the peko on one computer and is new on each (the
    # runtime's design); the IDs everyone else knows it by must not change.
    def portable(ids):
        return {k: v for k, v in (ids or {}).items() if k != "localId"}
    same_ids = bool(portable(before.get("ids"))) and portable(before.get("ids")) == portable(after.get("ids"))
    check(checks, "same_ids", "Same PekoHub ID, DID and owner after the move", same_ids,
          "" if same_ids else f"before {before.get('ids')} after {after.get('ids')}")
    check(checks, "same_local_id", "Same local ID after the move",
          (before.get("ids") or {}).get("localId") == (after.get("ids") or {}).get("localId"),
          f"{(before.get('ids') or {}).get('localId')} / {(after.get('ids') or {}).get('localId')}", gates=False)
    check(checks, "same_code", "Same identity code after the move",
          bool(before.get("code")) and before.get("code") == after.get("code"),
          f"{before.get('code')} / {after.get('code')}")
    rows = evidence.get("hub_rows_end") or after.get("hub_rows") or []
    check(checks, "one_on_hub", "One entry on PekoHub, the one it had",
          len(rows) == 1 and bool(before.get("hub_rows")) and rows[0][0] == before["hub_rows"][0][0], str(rows))

    files_before = {k: v for k, v in (before.get("files") or {}).items() if not k.startswith(VOLATILE)}
    files_after = after.get("files") or {}
    missing = sorted(k for k in files_before if k not in files_after)
    changed = sorted(k for k in files_before if k in files_after and files_after[k] != files_before[k]
                     and k not in REWRITTEN)
    check(checks, "files_kept", "Every file it had is on the second computer", bool(files_before) and not missing,
          f"{len(files_before)} files; missing: {missing[:8]}")
    check(checks, "files_unchanged", "Its files have the same contents", bool(files_before) and not changed,
          f"changed: {changed[:8]}")
    check(checks, "access_kept", "The owner's access rules came along",
          bool(files_before.get("ACCESS.toml")) and files_after.get("ACCESS.toml") == files_before.get("ACCESS.toml"))
    check(checks, "schedule_kept", "Its schedules came along",
          bool(before.get("jobs")) and before.get("jobs") == after.get("jobs"),
          f"before {before.get('jobs')} after {after.get('jobs')}")
    check(checks, "channels_kept", "It is in the same conversations",
          bool(before.get("channels")) and set(before["channels"]) <= set(after.get("channels") or []),
          f"before {len(before.get('channels') or [])} after {len(after.get('channels') or [])}")
    check(checks, "sessions_kept", "Its session histories came along",
          bool(before.get("sessions")) and (after.get("sessions") or 0) >= before["sessions"],
          f"before {before.get('sessions')} after {after.get('sessions')}")

    check(checks, "memory_works", "On the second computer it still knows what its owner told it",
          bool(canary.get("locker")) and canary["locker"] in str(steps.get("locker", "")))

    def answered(name: str, goal: str, needs_badge: bool = True):
        got = (steps.get(name) or {}).get("answers") or []
        right = any(canary.get("badge", "\0") in a for a in got)
        check(checks, f"{name}_answered", goal, bool(got) and (right or not needs_badge),
              f"{len(got)} answer(s), badge {'right' if right else 'not given'}")
        check(checks, f"{name}_once", goal + " (once)", len(got) == 1, f"{len(got)} answer(s)")

    answered("noah_hello", "Noah's first message to the peko, from his own computer, is answered", needs_badge=False)
    answered("noah_first", "Before the move: Noah's message is answered", needs_badge=False)
    answered("noah_gap", "Noah's message sent while the peko was nowhere is answered after it arrives")
    answered("noah_after", "After the move: Noah's message is answered, with what he told it before")
    answered("noah_old_back", "With the old copy back online: Noah's message is answered")
    old = (steps.get("noah_old_back") or {}).get("posts_by_computer") or {}
    check(checks, "old_copy_silent", "With the old copy back, the copy on the second computer answers, not the old one",
          "pc1" in old and old.get("pc1", 0) == 0 and old.get("pc3", 0) > 0, f"posts written on each: {old}")
    if evidence.get("error"):
        check(checks, "ran", "The run finished", False, evidence["error"][:200])
    return {"pass": all(c["ok"] for c in checks if c["gates"]), "checks": checks,
            "spend": evidence.get("spend") or {}}


def report_md(result: dict, meta: dict) -> str:
    lines = ["# Move", "",
             f"Run {meta['run_id']}, runtime {meta.get('runtime_version', meta.get('runtime_commit', '?'))}, "
             f"model {meta.get('model', '?')}.", "",
             f"**{'PASS' if result['pass'] else 'FAIL'}** "
             f"({sum(c['ok'] for c in result['checks'])} of {len(result['checks'])} checks)", "",
             "| Check | Result | Detail |", "|---|---|---|"]
    for c in result["checks"]:
        detail = str(c["detail"]).replace("|", "/").replace("\n", " ")[:220]
        lines.append(f"| {c['goal']} | {'yes' if c['ok'] else '**no**'} | {detail} |")
    return "\n".join(lines) + "\n"
