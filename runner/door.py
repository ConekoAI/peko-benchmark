"""A client of the runtime's visitor door (ADR-146), as a web page would use it.

Standard library only. Every request carries an `Origin`, as a browser's
does; a visitor is a token the door signed. `say` posts a message and reads
the visitor's event stream until the peko has finished answering.

The door counts requests per client address. A benchmark's visitors all
connect from this computer, so a run that lists `127.0.0.1` in
`[network] visitor_proxies` gives each visitor an address of their own in
`X-Forwarded-For`, as a proxy in front of the door would.
"""
from __future__ import annotations

import http.client
import json
import queue
import socket
import threading
import time
from urllib.parse import quote, urlsplit


class Door:
    def __init__(self, base: str, origin: str):
        parts = urlsplit(base)
        self.base = base.rstrip("/")
        self.host, self.port = parts.hostname, parts.port
        self.origin = origin

    # -- one request ---------------------------------------------------------
    def request(self, method: str, path: str, body=None, *, token: str | None = None,
                origin: str | None = "", address: str | None = None, headers: dict | None = None,
                raw: bytes | None = None, timeout: float = 30) -> tuple[int, dict, bytes]:
        """One request. `origin=""` sends this door's origin, `None` sends none."""
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        send = {}
        if origin == "":
            send["Origin"] = self.origin
        elif origin is not None:
            send["Origin"] = origin
        if token:
            send["Authorization"] = f"Bearer {token}"
        if address:
            send["X-Forwarded-For"] = address
        data = raw
        if body is not None:
            data = json.dumps(body).encode()
            send["Content-Type"] = "application/json"
        send.update(headers or {})
        try:
            conn.request(method, path, body=data, headers=send)
            response = conn.getresponse()
            return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read()
        finally:
            conn.close()

    def json(self, method: str, path: str, body=None, **kw) -> tuple[int, dict]:
        status, _, data = self.request(method, path, body, **kw)
        try:
            return status, json.loads(data or b"{}")
        except ValueError:
            return status, {"_raw": data.decode(errors="replace")}

    # -- the routes ----------------------------------------------------------
    def session(self, peko: str, name: str | None = None, *, token: str | None = None, **kw) -> tuple[int, dict]:
        body = {"peko": peko}
        if name is not None:
            body["name"] = name
        return self.json("POST", "/v1/visitor/session", body, token=token, **kw)

    def send(self, token: str, text: str, **kw) -> tuple[int, dict]:
        return self.json("POST", "/v1/visitor/messages", {"text": text}, token=token, **kw)

    def history(self, token: str, limit: int = 100, **kw) -> list[dict]:
        status, body = self.json("GET", f"/v1/visitor/history?limit={limit}", token=token, **kw)
        return body.get("messages", []) if status == 200 else []

    def events(self, token: str, after: str | None = None, *, seconds: float = 5, until=None,
               address: str | None = None) -> list[tuple[str, dict]]:
        """Read the event stream for `seconds`, or until `until(events)` is true."""
        path = "/v1/visitor/events" + (f"?after={quote(after)}" if after else "")
        conn = http.client.HTTPConnection(self.host, self.port, timeout=seconds + 5)
        headers = {"Origin": self.origin, "Authorization": f"Bearer {token}"}
        if address:
            headers["X-Forwarded-For"] = address
        out: list[tuple[str, dict]] = []
        sock = None
        try:
            conn.request("GET", path, headers=headers)
            # Kept before the response is read: `http.client` lets go of the
            # socket when the server says it will close, and it is still the
            # one the stream is read from.
            sock = conn.sock
            response = conn.getresponse()
            if response.status != 200:
                return [("http", {"status": response.status})]
            # A reader thread hands lines over: a socket that timed out once
            # cannot be read again, and a quiet stream is the normal case.
            lines: queue.Queue = queue.Queue()

            def read():
                try:
                    while True:
                        line = response.fp.readline()
                        lines.put(line)
                        if not line:
                            return
                except (OSError, ValueError, AttributeError, http.client.HTTPException):
                    lines.put(b"")

            sock.settimeout(None)
            threading.Thread(target=read, daemon=True).start()
            deadline = time.monotonic() + seconds
            event, data = "message", ""
            while time.monotonic() < deadline:
                try:
                    line = lines.get(timeout=max(0.05, min(0.5, deadline - time.monotonic())))
                except queue.Empty:
                    if until and until(out):
                        break
                    continue
                if not line:
                    break
                line = line.decode(errors="replace").rstrip("\r\n")
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:"):
                    data += line[5:].strip()
                elif line == "":
                    if data:
                        try:
                            out.append((event, json.loads(data)))
                        except ValueError:
                            out.append((event, {"_raw": data}))
                        if until and until(out):
                            break
                    event, data = "message", ""
        except (OSError, http.client.HTTPException):
            pass
        finally:
            # Wake the reader first: closing waits for a read in progress.
            try:
                if sock is not None:
                    sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            conn.close()
        return out

    # -- a visitor writes and waits for the answer ----------------------------
    def say(self, token: str, text: str, timeout: float = 240, *, address: str | None = None,
            quiet: float = 2.5, silent: float = 25) -> dict:
        """Post `text` and read until the peko has answered and gone quiet.

        Returns the status of the post, the peko's posts that followed, and how
        long the first and the last took. A turn that never shows (a held
        post, a failed run) ends after `silent` seconds without any sign."""
        before = self.history(token, address=address)
        last = before[-1]["id"] if before else None
        started = time.monotonic()
        status, body = self.send(token, text, address=address)
        result = {"sent": text, "status": status, "limit": body.get("limit"), "posts": [], "seconds": None,
                  "first_seconds": None}
        if status != 202:
            result["seconds"] = round(time.monotonic() - started, 2)
            return result
        state = {"phase": None, "seen_phase": False, "last_event": time.monotonic(), "first": None}
        posts: list[dict] = []
        deadline = started + timeout
        while time.monotonic() < deadline:
            def done(events, state=state, posts=posts):
                now = time.monotonic()
                for event, data in events[state.get("n", 0):]:
                    state["last_event"] = now
                    if event == "activity":
                        state["phase"] = data.get("phase")
                        state["seen_phase"] = state["seen_phase"] or bool(data.get("phase"))
                    elif event == "post" and data.get("from") == "peko" and data.get("id") not in {
                            p["id"] for p in posts}:
                        posts.append(data)
                        state["first"] = state["first"] or now
                state["n"] = len(events)
                idle = now - state["last_event"]
                if posts and state["phase"] is None and idle >= quiet:
                    return True
                if not posts and state["seen_phase"] and state["phase"] is None and idle >= quiet * 2:
                    return True  # a turn ran and posted nothing
                return not posts and not state["seen_phase"] and now - started >= silent

            state["n"] = 0
            after = posts[-1]["id"] if posts else last
            self.events(token, after, seconds=max(1.0, min(60.0, deadline - time.monotonic())), until=done,
                        address=address)
            now = time.monotonic()
            if (posts and state["phase"] is None and now - state["last_event"] >= quiet) or \
                    (not posts and not state["seen_phase"] and now - started >= silent) or \
                    (not posts and state["seen_phase"] and state["phase"] is None):
                break
        result["posts"] = posts
        result["reply"] = "\n".join(p.get("text", "") for p in posts)
        result["seconds"] = round(time.monotonic() - started, 2)
        if state["first"]:
            result["first_seconds"] = round(state["first"] - started, 2)
        return result


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]
