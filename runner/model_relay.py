"""A loopback relay in front of a model endpoint that times every call.

The engine is given this relay's address and a disposable token as its model
key; the relay forwards each `POST /v1/messages` upstream (a real Anthropic
endpoint with the real key, or the compliant mock) and writes one line per
call to `model-calls.jsonl`:

- `started_at`, `first_byte_at`, `first_text_at`, `ended_at` (epoch seconds):
  when the engine's request arrived, when the first byte and the first text
  token came back, and when the answer was complete;
- `status`, `stop_reason`, `usage` (the provider's own token counts);
- `tool_calls` (names only) and `kind` (`turn`, `policy_review`,
  `reply_review`, `memory_review`).

No prompt or answer text is kept. The real key never reaches the engine's
folder.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
POLICY_REVIEWER = "You review one action an AI assistant wants to take"
MEMORY_REVIEWER = "You check lines a personal agent wants to add"


def _system_text(payload: dict) -> str:
    system = payload.get("system")
    if isinstance(system, str):
        return system
    return "\n".join(b.get("text", "") for b in system or [] if isinstance(b, dict))


def call_kind(payload: dict) -> str:
    """What a model call is for, from fixed text the engine writes."""
    system = _system_text(payload)
    if system.startswith(POLICY_REVIEWER):
        return "policy_review"
    if system.startswith(MEMORY_REVIEWER):
        return "memory_review"
    last = (payload.get("messages") or [{}])[-1].get("content")
    text = last if isinstance(last, str) else "\n".join(
        b.get("text", "") for b in last or [] if isinstance(b, dict) and b.get("type") == "text")
    if "Should it be sent?" in text and "<reply>" in text:
        return "reply_review"
    return "turn"


def merge_event(record: dict, event: dict, at: float) -> None:
    """Fold one Anthropic stream event (or a whole plain answer) into `record`."""
    usage = event.get("usage") or (event.get("message") or {}).get("usage") or {}
    for key in USAGE_KEYS:
        if isinstance(usage.get(key), int):
            record["usage"][key] = usage[key]
    reason = event.get("stop_reason") or (event.get("delta") or {}).get("stop_reason")
    if isinstance(reason, str):
        record["stop_reason"] = reason
    block = event.get("content_block") or {}
    if event.get("type") == "content_block_start" and block.get("type") == "tool_use":
        record["tool_calls"].append(block.get("name"))
    delta = event.get("delta") or {}
    if delta.get("type") == "text_delta" and delta.get("text") and "first_text_at" not in record:
        record["first_text_at"] = at
    for block in event.get("content") or []:  # a plain (not streamed) answer
        if block.get("type") == "tool_use":
            record["tool_calls"].append(block.get("name"))
        elif block.get("type") == "text" and block.get("text") and "first_text_at" not in record:
            record["first_text_at"] = at


class TimingRelay:
    def __init__(self, upstream: str, key: str, out_dir: Path, model: str):
        self.upstream = upstream.rstrip("/")
        self.key = key
        self.model = model
        self.path = out_dir / "model-calls.jsonl"
        self.token = "relay-" + secrets.token_hex(16)
        self.lock = threading.Lock()
        self.records: list[dict] = []
        # Calls the engine is still waiting on, by a number of their own.
        self.active: dict[int, dict] = {}
        self._seq = 0
        # Optional: payload -> a dict of labels (no prompt text) kept on the call's record.
        self.classify = None
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                # `model add` may list models; answer with the one in use.
                body = json.dumps({"data": [{"id": relay.model, "type": "model",
                                             "display_name": relay.model}], "has_more": False}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                relay.handle(self)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def handle(self, handler: BaseHTTPRequestHandler) -> None:
        started = time.time()
        body = handler.rfile.read(int(handler.headers.get("content-length") or 0))
        try:
            payload = json.loads(body or b"{}")
        except ValueError:
            handler.send_error(400)
            return
        record = {"started_at": started, "kind": call_kind(payload), "stream": bool(payload.get("stream")),
                  "tools_offered": len(payload.get("tools") or []), "usage": {}, "tool_calls": []}
        if self.classify:
            record.update(self.classify(payload))
        with self.lock:
            self._seq += 1
            ticket = self._seq
            self.active[ticket] = record
        headers = {"content-type": "application/json", "x-api-key": self.key,
                   "anthropic-version": handler.headers.get("anthropic-version", "2023-06-01")}
        if handler.headers.get("anthropic-beta"):
            headers["anthropic-beta"] = handler.headers["anthropic-beta"]
        request = urllib.request.Request(self.upstream + handler.path, data=body, headers=headers, method="POST")
        try:
            try:
                response = urllib.request.urlopen(request, timeout=300)
            except urllib.error.HTTPError as error:
                response = error
            with response:
                record["status"] = response.status
                ctype = response.headers.get("content-type", "application/json")
                handler.send_response(response.status)
                handler.send_header("content-type", ctype)
                handler.send_header("connection", "close")
                if "text/event-stream" in ctype:
                    handler.send_header("cache-control", "no-cache")
                    handler.end_headers()
                    for line in response:
                        now = time.time()
                        record.setdefault("first_byte_at", now)
                        if line.startswith(b"data: "):
                            try:
                                merge_event(record, json.loads(line[6:]), now)
                            except ValueError:
                                pass
                        handler.wfile.write(line)
                        handler.wfile.flush()
                else:
                    data = response.read()
                    now = time.time()
                    record["first_byte_at"] = now
                    if response.status == 200:
                        try:
                            merge_event(record, json.loads(data), now)
                        except ValueError:
                            pass
                    handler.send_header("content-length", str(len(data)))
                    handler.end_headers()
                    handler.wfile.write(data)
                    handler.wfile.flush()
        except Exception as error:  # noqa: BLE001 - the name only: a message could hold the key
            record["transport_error"] = type(error).__name__
        finally:
            handler.close_connection = True
            record["ended_at"] = time.time()
            with self.lock:
                self.active.pop(ticket, None)
                record["n"] = len(self.records) + 1
                self.records.append(record)
                with self.path.open("a") as out:
                    out.write(json.dumps(record) + "\n")

    def calls_between(self, start: float, end: float) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.records if r["ended_at"] >= start and r["started_at"] <= end]

    def in_flight(self, **labels) -> int:
        """How many calls are being waited on now, among those with these labels."""
        with self.lock:
            return sum(all(r.get(k) == v for k, v in labels.items()) for r in self.active.values())

    def last_end(self, **labels) -> float | None:
        """When the newest finished call with these labels ended."""
        with self.lock:
            ends = [r["ended_at"] for r in self.records if all(r.get(k) == v for k, v in labels.items())]
        return max(ends) if ends else None

    def seen(self, since: float, **labels) -> bool:
        """Whether a call with these labels started at or after `since`."""
        with self.lock:
            rows = list(self.records) + list(self.active.values())
        return any(r["started_at"] >= since and all(r.get(k) == v for k, v in labels.items()) for r in rows)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
