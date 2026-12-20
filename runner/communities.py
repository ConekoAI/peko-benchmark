"""Run the ADR-159 community pilot against a disposable, loopback-only Hub."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

WORKSPACE = Path(__file__).resolve().parents[2]


def build(runtime):
    # Use the workspace test build so other library tests reuse it.
    proc = subprocess.run(
        ["cargo", "test", "--lib", "--no-run", "--message-format=json"],
        cwd=runtime, stdout=subprocess.PIPE, text=True, check=False,
    )
    binary = None
    for row in proc.stdout.splitlines():
        item = json.loads(row)
        if item["reason"] == "compiler-message":
            print(item["message"]["rendered"], file=sys.stderr)
        if item.get("target", {}).get("name") == "peko_core" and item.get("executable"):
            binary = item["executable"]
    if proc.returncode or not binary:
        raise SystemExit("Could not build the runtime test executable")
    return binary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track", choices=["protocol", "live"], default="protocol")
    parser.add_argument("--load", action="store_true", help="also measure public HTTP fan-out")
    parser.add_argument("--runtime", type=Path, default=WORKSPACE / "peko-runtime")
    parser.add_argument("--hub", type=Path, default=WORKSPACE / "pekohub")
    parser.add_argument("--output", type=Path, help="save aggregate results without messages or credentials")
    args = parser.parse_args()
    env = os.environ.copy()
    if args.track == "live":
        if not env.get("LLM_API_KEY"):
            raise SystemExit("Set LLM_API_KEY to run the live track")
        env.setdefault("LLM_BASE_URL", "https://api.anthropic.com")
        env.setdefault("LLM_MODEL", "claude-haiku-5-5")
        env.setdefault("LLM_API_FORMAT", "anthropic_messages")
    env.update(PEKO_PILOT_BIN=build(args.runtime), PEKO_PILOT_TRACK=args.track,
               PEKO_PILOT_LOAD="1" if args.load else "0", NO_COLOR="1")
    env.pop("FORCE_COLOR", None)
    run = subprocess.run(
        ["pnpm", "exec", "vitest", "run", "--reporter=verbose", "--silent=false", "tests/integration/community-pilot.test.ts"],
        cwd=args.hub / "backend", env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    print(run.stdout)
    result = {"track": args.track, "readers": []}
    for line in run.stdout.splitlines():
        if line.startswith("PILOT_RESULT "):
            result["turns"] = json.loads(line.split(" ", 1)[1])
        if line.startswith("PILOT_LOAD "):
            result["readers"].append(json.loads(line.split(" ", 1)[1]))
    if run.returncode or "turns" not in result or (args.load and len(result["readers"]) != 3):
        raise SystemExit("Pilot did not pass all checks")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
