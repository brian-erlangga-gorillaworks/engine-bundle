#!/usr/bin/env python3
"""Screenshots for Linear tickets: capture screens, upload them to Linear, write the ticket section.

  engine-ticket-shots.sh capture <screens.json> --out <dir> [--widths 1440,390] [--chrome PATH]
                                 [--scale N] [--allow-remote] [--run <run.yaml> | --config FILE]
  engine-ticket-shots.sh next    <dir>/shots.json
  engine-ticket-shots.sh upload  <dir>/shots.json --signed <prepare_file_upload result.json> [--file NAME]
  engine-ticket-shots.sh upload  <dir>/shots.json --api-key-env LINEAR_API_KEY
  engine-ticket-shots.sh section <dir>/shots.json --kind reference|prototype
                                 [--from TEXT] [--prototype LINK --version N --source TEXT]
                                 [--spec-json LINK] [--states TEXT] [--only SCREEN ...]

Windows: the same commands through scripts/engine-ticket-shots.ps1. Rules: skills/ticket-screens.

capture   One headless Chrome (or Edge), one tab per screen, state and viewport at its exact size. <screens.json>:
            {"base": "<folder or URL that relative urls start from; default: the file's folder>",
             "viewports": [{"name": "pc", "width": 1440, "height": 900, "query": "layout=pc"},
                           {"name": "phone", "width": 390, "height": 844, "hash": "phone"}],
             "shots": [{"screen": "Combat HUD", "state": "default", "url": "hud.html?state=default",
                        "viewports": ["pc", "phone"], "wait_ms": 1500}]}
          `viewports` is optional: without it, one per --widths width, else per ui.viewports in the
          team config (default 1440 and 390). A viewport's `query` is added to the url's query and
          its `hash` replaces the url's fragment; `"mobile": true` emulates a phone browser (a page
          with no viewport meta tag then lays out 980 px wide, as on a real phone); `{viewport}`, `{width}` and `{height}` in a url are
          filled in. A shot's `viewports` limits it to those names (default: all). Only local files
          and localhost pages are captured unless --allow-remote: a ticket screenshot is a mockup or
          a synthetic-data screen, never a page that can show real records.
          Writes <dir>/<screen>-<state>-<viewport>.png and <dir>/shots.json (the list below), and
          checks each PNG's pixel size. Exit 1 when any capture failed.
next      Prints, as JSON, the arguments for the Linear connector's prepare_file_upload for the
          first shot with no asset yet (filename, contentType, size), or `done`. Exit 0 either way.
upload    --signed: PUT one file (the one `next` named, or --file) with the signed request from a
          prepare_file_upload result saved as JSON, then record its assetUrl in shots.json. The
          signed URL lives 60 seconds: prepare, save and upload one file at a time.
          --api-key-env: with a Linear API key in that environment variable, request and PUT every
          file with no asset yet. The key is read from the environment only, never printed.
section   Prints the ticket's markdown section from shots.json: `## Reference screens` (any ticket:
          one row per screen and state, one column per viewport) or `## Prototype vs actual` (UI
          tickets, templates/linear/ISSUE.md: one row per screen, state and width). Refuses while a
          shot has no Linear asset, so a local path never reaches a ticket. Parts not given stay as
          `<...>` placeholders, which the ready check reports as missing.

Exit 0 ok, 1 a capture or upload failed (or section refused), 2 bad input.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import pathlib
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from engine_config import load_merged  # noqa: E402

MANIFEST = "shots.json"
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "[::1]"}
LINEAR_API = "https://api.linear.app/graphql"
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome",
                "msedge", "microsoft-edge", "microsoft-edge-stable")


class BadInput(Exception):
    """Input the script cannot use: exit 2."""


# ---------------------------------------------------------------- capture

def slug(text: str) -> str:
    out = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return out or "screen"


def default_height(width: int) -> int:
    if width < 600:
        return 844          # phone portrait
    if width < 1024:
        return 1024         # tablet portrait
    return 900


def config_widths(args: argparse.Namespace) -> list[int]:
    if args.widths:
        try:
            return [int(w) for w in args.widths.split(",") if w.strip()]
        except ValueError as exc:
            raise BadInput(f"--widths {args.widths!r}: comma-separated pixel widths") from exc
    config = args.config
    if config is None and args.run:
        config = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(args.run)))), "config.yaml")
    if config is None and os.path.isfile(os.path.join(".engine", "config.yaml")):
        config = os.path.join(".engine", "config.yaml")
    cfg = load_merged(config, args.run)
    widths = ((cfg.get("ui") or {}).get("viewports")) or [1440, 390]
    return [int(w) for w in widths]


def viewport_name(width: int) -> str:
    return "phone" if width < 600 else "tablet" if width < 1024 else "pc"


def read_viewports(spec: dict, args: argparse.Namespace) -> list[dict]:
    raw = spec.get("viewports")
    if raw is None:
        widths = config_widths(args)
        names = [viewport_name(w) for w in widths]
        return [{"name": n if names.count(n) == 1 else f"{n}-{w}", "width": w, "height": default_height(w)}
                for n, w in zip(names, widths)]
    if not isinstance(raw, list) or not raw:
        raise BadInput("viewports must be a non-empty list")
    out, seen = [], set()
    for vp in raw:
        if not isinstance(vp, dict) or not isinstance(vp.get("width"), int) or vp["width"] <= 0:
            raise BadInput(f"viewport {vp!r}: needs a positive integer width")
        name = str(vp.get("name") or viewport_name(vp["width"]))
        if name in seen:
            raise BadInput(f"viewport name {name!r} is used twice")
        seen.add(name)
        out.append({"name": name, "width": vp["width"], "height": int(vp.get("height") or default_height(vp["width"])),
                    "query": str(vp.get("query") or ""), "hash": vp.get("hash"), "mobile": bool(vp.get("mobile"))})
    return out


def is_url(text: str) -> bool:
    return bool(re.match(r"^[a-z][a-z0-9+.-]*://", text, re.I))


def to_file_url(path: str) -> str:
    return pathlib.Path(os.path.abspath(path)).as_uri()


def split_tail(url: str) -> tuple[str, str]:
    """('hud.html', '?state=x#phone') from 'hud.html?state=x#phone'."""
    m = re.search(r"[?#]", url)
    return (url[: m.start()], url[m.start():]) if m else (url, "")


def resolve(base: str, url: str) -> str:
    if is_url(url):
        return url
    path, tail = split_tail(url)
    if re.match(r"^[a-zA-Z]:[\\/]", path) or os.path.isabs(path):     # an absolute path, Windows or POSIX
        return to_file_url(path) + tail
    if is_url(base):
        return urllib.parse.urljoin(base if base.endswith("/") else base + "/", url)
    return to_file_url(os.path.join(base, path)) + tail


def place(url: str, vp: dict) -> str:
    url = url.replace("{viewport}", vp["name"]).replace("{width}", str(vp["width"])).replace("{height}", str(vp["height"]))
    parts = urllib.parse.urlsplit(url)
    query = parts.query
    if vp.get("query"):
        query = f"{query}&{vp['query']}" if query else vp["query"]
    frag = parts.fragment if vp.get("hash") is None else str(vp["hash"])
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, query, frag))


def check_host(url: str, allow_remote: bool) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme == "file":
        return
    if parts.scheme in ("http", "https") and (parts.hostname or "") in LOCAL_HOSTS:
        return
    if parts.scheme in ("http", "https") and allow_remote:
        return
    raise BadInput(f"{url}: only local files and localhost pages are captured; a hosted mockup needs --allow-remote "
                   "(never a page that can show real records)")


def find_chrome(explicit: str | None) -> str:
    for cand in (explicit, os.environ.get("ENGINE_CHROME")):
        if cand:
            if os.path.isfile(cand) or shutil.which(cand):
                return shutil.which(cand) or cand
            raise BadInput(f"browser {cand!r} not found")
    for name in CHROME_NAMES:
        hit = shutil.which(name)
        if hit:
            return hit
    roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    tails = [os.path.join("Google", "Chrome", "Application", "chrome.exe"),
             os.path.join("Microsoft", "Edge", "Application", "msedge.exe")]
    for root in filter(None, roots):
        for tail in tails:
            if os.path.isfile(os.path.join(root, tail)):
                return os.path.join(root, tail)
    for mac in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"):
        if os.path.isfile(mac):
            return mac
    raise BadInput("no Chrome or Edge found: pass --chrome PATH or set ENGINE_CHROME")


def png_size(path: str) -> tuple[int, int] | None:
    try:
        with open(path, "rb") as fh:
            head = fh.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])


class Browser:
    """One headless Chrome or Edge, driven over the DevTools protocol with only the standard library.

    The browser's own `--screenshot` flag cannot set the page's viewport (headless windows are at
    least 500 px wide and the window frame takes some height), so a phone mockup would lay out at
    the wrong width. Here each shot gets its own tab with the exact viewport, like Playwright does.
    """

    def __init__(self, chrome: str, timeout: float = 30.0) -> None:
        self.profile = tempfile.mkdtemp(prefix="engine-shots-")
        cmd = [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--mute-audio",
               "--no-first-run", "--no-default-browser-check", "--disable-extensions",
               "--remote-debugging-port=0", "--remote-allow-origins=*",
               f"--user-data-dir={self.profile}",        # never the person's own profile or open browser
               "about:blank"]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            cmd.insert(1, "--no-sandbox")     # Chrome refuses to run as root with its sandbox (containers)
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.sock: socket.socket | None = None
        self.buf, self.next_id, self.events = b"", 0, []
        port_file = os.path.join(self.profile, "DevToolsActivePort")
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.proc.poll() is not None:
                self.close()
                raise RuntimeError(f"browser exited at start (code {self.proc.returncode})")
            try:
                with open(port_file, encoding="utf-8") as fh:
                    lines = fh.read().split()
                if len(lines) >= 2:
                    self._connect(int(lines[0]), lines[1], timeout)
                    return
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        self.close()
        raise RuntimeError("browser did not open its DevTools port in time")

    # A minimal WebSocket client (RFC 6455): text frames out, masked; text frames in.
    def _connect(self, port: int, path: str, timeout: float) -> None:
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        self.sock.sendall((f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\n"
                           f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        while b"\r\n\r\n" not in self.buf:
            self._fill()
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise RuntimeError("browser refused the DevTools connection")

    def _fill(self) -> None:
        assert self.sock is not None
        chunk = self.sock.recv(1 << 20)
        if not chunk:
            raise RuntimeError("browser closed the DevTools connection")
        self.buf += chunk

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            self._fill()
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _send(self, opcode: int, payload: bytes) -> None:
        assert self.sock is not None
        n = len(payload)
        head = bytes([0x80 | opcode])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 1 << 16:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = os.urandom(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(head + mask + body)

    def _message(self) -> dict:
        parts: list[bytes] = []
        while True:
            b0, b1 = self._take(2)
            opcode, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._take(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._take(8))[0]
            mask = self._take(4) if b1 & 0x80 else b""
            data = self._take(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x8:
                raise RuntimeError("browser closed the DevTools connection")
            if opcode == 0x9:
                self._send(0xA, data)
                continue
            if opcode in (0x0, 0x1, 0x2):
                parts.append(data)
                if b0 & 0x80:
                    return json.loads(b"".join(parts).decode("utf-8"))

    def call(self, method: str, params: dict | None = None, session: str | None = None) -> dict:
        self.next_id += 1
        msg: dict[str, Any] = {"id": self.next_id, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self._send(0x1, json.dumps(msg).encode("utf-8"))
        while True:
            got = self._message()
            if got.get("id") == self.next_id:
                if "error" in got:
                    raise RuntimeError(f"{method}: {got['error'].get('message', got['error'])}")
                return got.get("result") or {}
            if "method" in got:
                self.events.append(got)

    def wait_event(self, method: str, session: str, timeout: float) -> bool:
        assert self.sock is not None
        deadline = time.time() + timeout
        while True:
            for i, ev in enumerate(self.events):
                if ev.get("method") == method and ev.get("sessionId") == session:
                    del self.events[i]
                    return True
            left = deadline - time.time()
            if left <= 0:
                return False
            self.sock.settimeout(left)
            try:
                got = self._message()
            except socket.timeout:
                return False
            finally:
                self.sock.settimeout(30)
            if "method" in got:
                self.events.append(got)

    def shoot(self, url: str, path: str, vp: dict, scale: float, wait_ms: int) -> str | None:
        """One shot in a fresh tab at the viewport's exact size. Returns an error, or None."""
        target = self.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        try:
            session = self.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
            self.call("Page.enable", session=session)
            self.call("Emulation.setDeviceMetricsOverride",
                      {"width": vp["width"], "height": vp["height"], "deviceScaleFactor": scale,
                       "mobile": bool(vp.get("mobile"))}, session=session)
            nav = self.call("Page.navigate", {"url": url}, session=session)
            if nav.get("errorText"):
                return f"page did not load: {nav['errorText']}"
            if not self.wait_event("Page.loadEventFired", session, 30):
                return "page did not finish loading in 30 seconds"
            time.sleep(wait_ms / 1000)       # fonts, scripts and entry animations settle
            shot = self.call("Page.captureScreenshot", {"format": "png"}, session=session)
            with open(path, "wb") as fh:
                fh.write(base64.b64decode(shot["data"]))
        finally:
            try:
                self.call("Target.closeTarget", {"targetId": target})
            except (RuntimeError, OSError):
                pass
        size = png_size(path)
        want = (round(vp["width"] * scale), round(vp["height"] * scale))
        if size != want:
            return f"screenshot is {size[0]}x{size[1]}, expected {want[0]}x{want[1]}" if size else "no PNG written"
        return None

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.call("Browser.close")
            except (RuntimeError, OSError, ValueError):
                pass
            self.sock.close()
            self.sock = None
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)
        shutil.rmtree(self.profile, ignore_errors=True)


def cmd_capture(args: argparse.Namespace) -> int:
    spec = load_json(args.screens)
    if not isinstance(spec, dict) or not isinstance(spec.get("shots"), list) or not spec["shots"]:
        raise BadInput(f"{args.screens}: needs a non-empty `shots` list")
    base = str(spec.get("base") or os.path.dirname(os.path.abspath(args.screens)))
    if not is_url(base) and not os.path.isabs(base):
        base = os.path.join(os.path.dirname(os.path.abspath(args.screens)), base)
    viewports = read_viewports(spec, args)
    by_name = {vp["name"]: vp for vp in viewports}
    if args.scale <= 0:
        raise BadInput("--scale must be positive")
    jobs = []
    for shot in spec["shots"]:
        if not isinstance(shot, dict) or not shot.get("screen") or not shot.get("url"):
            raise BadInput(f"shot {shot!r}: needs `screen` and `url`")
        state = str(shot.get("state") or "default")
        names = shot.get("viewports") or [vp["name"] for vp in viewports]
        for name in names:
            if name not in by_name:
                raise BadInput(f"shot {shot['screen']!r}: no viewport named {name!r}")
            vp = by_name[name]
            url = place(resolve(base, str(shot["url"])), vp)
            check_host(url, args.allow_remote)
            jobs.append((shot, state, vp, url))
    files = [f"{slug(s['screen'])}-{slug(st)}-{slug(vp['name'])}.png" for s, st, vp, _ in jobs]
    if len(set(files)) != len(files):
        raise BadInput("two shots share a screen, state and viewport: give each a distinct `state`")
    chrome = find_chrome(args.chrome)
    os.makedirs(args.out, exist_ok=True)
    out_rows, failed = [], 0
    try:
        browser = Browser(chrome)
    except (RuntimeError, OSError) as exc:
        print(f"engine-ticket-shots: {exc}", file=sys.stderr)
        return 1
    try:
        for (shot, state, vp, url), name in zip(jobs, files):
            path = os.path.join(args.out, name)
            if os.path.exists(path):
                os.remove(path)
            try:
                err = browser.shoot(url, path, vp, args.scale, int(shot.get("wait_ms") or args.wait_ms))
            except (RuntimeError, OSError, ValueError, KeyError) as exc:
                err = str(exc)
            if err:
                failed += 1
                print(f"failed {name}: {err}", file=sys.stderr)
                continue
            out_rows.append({"screen": str(shot["screen"]), "state": state, "viewport": vp["name"],
                             "width": vp["width"], "height": vp["height"], "scale": args.scale, "url": url,
                             "file": name, "bytes": os.path.getsize(path), "asset": None})
            print(f"captured {name} ({vp['width']}x{vp['height']} at {args.scale:g}x)")
    finally:
        browser.close()
    write_json(os.path.join(args.out, MANIFEST), {"shots": out_rows})
    print(f"engine-ticket-shots: {len(out_rows)} captured, {failed} failed -> {os.path.join(args.out, MANIFEST)}")
    return 1 if failed else 0


# ---------------------------------------------------------------- upload

def load_manifest(path: str) -> dict:
    data = load_json(path)
    if not isinstance(data, dict) or not isinstance(data.get("shots"), list):
        raise BadInput(f"{path}: not a shots.json written by capture")
    return data


def pending(data: dict) -> list[dict]:
    return [s for s in data["shots"] if not s.get("asset")]


def cmd_next(args: argparse.Namespace) -> int:
    data = load_manifest(args.manifest)
    todo = pending(data)
    if not todo:
        print("done")
        return 0
    shot = todo[0]
    path = os.path.join(os.path.dirname(os.path.abspath(args.manifest)), shot["file"])
    print(json.dumps({"filename": shot["file"], "contentType": "image/png", "size": os.path.getsize(path),
                      "remaining": len(todo)}))
    return 0


def find_key(obj: Any, *names: str) -> Any:
    """First value under any of names, searched depth-first (connector results nest differently)."""
    if isinstance(obj, dict):
        for name in names:
            if name in obj and obj[name] not in (None, ""):
                return obj[name]
        for value in obj.values():
            hit = find_key(value, *names)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for value in obj:
            hit = find_key(value, *names)
            if hit is not None:
                return hit
    return None


def signed_request(raw: Any) -> tuple[str, dict[str, str], str]:
    """(upload url, headers, asset url) from a prepare_file_upload or fileUpload result."""
    if isinstance(raw, dict) and isinstance(raw.get("content"), list):      # an MCP envelope: [{type: text, text: "{...}"}]
        for part in raw["content"]:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                try:
                    raw = json.loads(part["text"])
                    break
                except ValueError:
                    continue
    req = find_key(raw, "uploadRequest", "uploadFile") or raw
    url = find_key(req, "url", "uploadUrl")
    asset = find_key(raw, "assetUrl")
    headers_raw = find_key(req, "headers")
    if not isinstance(url, str) or not isinstance(asset, str):
        raise BadInput("the signed result has no upload url or assetUrl: save prepare_file_upload's whole result")
    headers: dict[str, str] = {}
    if isinstance(headers_raw, dict):
        headers = {str(k): str(v) for k, v in headers_raw.items()}
    elif isinstance(headers_raw, list):
        for item in headers_raw:
            if isinstance(item, dict) and "key" in item:
                headers[str(item["key"])] = str(item.get("value", ""))
    return url, headers, asset


def put(url: str, headers: dict[str, str], body: bytes) -> None:
    req = urllib.request.Request(url, data=body, method="PUT")
    for key, value in headers.items():
        req.add_header(key, value)
    if not any(k.lower() == "content-type" for k in headers):
        req.add_header("Content-Type", "image/png")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            if resp.status >= 300:
                raise RuntimeError(f"upload answered {resp.status}")
    except urllib.error.HTTPError as exc:
        hint = " (the signed URL expired or a header changed: prepare this file again)" if exc.code in (400, 403) else ""
        raise RuntimeError(f"upload answered {exc.code}{hint}") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"upload failed: {exc.reason}") from None


def api_file_upload(key: str, filename: str, size: int) -> tuple[str, dict[str, str], str]:
    query = ("mutation($ct: String!, $fn: String!, $size: Int!) { fileUpload(contentType: $ct, filename: $fn, size: $size)"
             " { success uploadFile { uploadUrl assetUrl headers { key value } } } }")
    body = json.dumps({"query": query, "variables": {"ct": "image/png", "fn": filename, "size": size}}).encode()
    req = urllib.request.Request(LINEAR_API, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": key})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Linear answered {exc.code} to fileUpload (check the API key)") from None
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Linear not reached: {exc.reason}") from None
    if data.get("errors") or not find_key(data, "success"):
        msg = "; ".join(str(e.get("message", e)) for e in data.get("errors") or []) or "no upload returned"
        raise RuntimeError(f"fileUpload failed: {msg}")
    url, headers, asset = signed_request(data)
    headers.setdefault("Content-Type", "image/png")
    headers.setdefault("Cache-Control", "public, max-age=31536000")
    return url, headers, asset


def cmd_upload(args: argparse.Namespace) -> int:
    data = load_manifest(args.manifest)
    folder = os.path.dirname(os.path.abspath(args.manifest))
    if bool(args.signed) == bool(args.api_key_env):
        raise BadInput("upload needs exactly one of --signed or --api-key-env")
    if args.signed:
        todo = pending(data)
        shot = next((s for s in data["shots"] if s["file"] == args.file), None) if args.file else (todo[0] if todo else None)
        if shot is None:
            raise BadInput(f"no shot named {args.file}" if args.file else "every shot already has an asset")
        raw = json.load(sys.stdin) if args.signed == "-" else load_json(args.signed)
        if args.signed != "-" and time.time() - os.path.getmtime(args.signed) > 60:
            print("engine-ticket-shots: the signed result is over 60 seconds old; it has likely expired", file=sys.stderr)
        url, headers, asset = signed_request(raw)
        with open(os.path.join(folder, shot["file"]), "rb") as fh:
            body = fh.read()
        try:
            put(url, headers, body)
        except RuntimeError as exc:
            print(f"failed {shot['file']}: {exc}", file=sys.stderr)
            return 1
        shot["asset"] = asset
        write_json(args.manifest, data)
        print(f"uploaded {shot['file']} -> {asset}")
        left = len(pending(data))
        print(f"engine-ticket-shots: {left} left" + ("" if left else ", run section next"))
        return 0
    key = os.environ.get(args.api_key_env or "")
    if not key:
        raise BadInput(f"environment variable {args.api_key_env} is empty")
    failed = 0
    for shot in pending(data):
        path = os.path.join(folder, shot["file"])
        try:
            with open(path, "rb") as fh:
                body = fh.read()
            url, headers, asset = api_file_upload(key, shot["file"], len(body))
            put(url, headers, body)
        except (RuntimeError, OSError) as exc:
            failed += 1
            print(f"failed {shot['file']}: {exc}", file=sys.stderr)
            continue
        shot["asset"] = asset
        write_json(args.manifest, data)      # after each file, so a rerun only redoes the failures
        print(f"uploaded {shot['file']} -> {asset}")
    print(f"engine-ticket-shots: {len(data['shots']) - len(pending(data))} uploaded, {failed} failed")
    return 1 if failed else 0


# ---------------------------------------------------------------- section

def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def alt(text: str) -> str:
    return re.sub(r"[\[\]]", "", text)


def cmd_section(args: argparse.Namespace) -> int:
    data = load_manifest(args.manifest)
    shots = data["shots"]
    if args.only:
        want = {s.lower() for s in args.only}
        shots = [s for s in shots if s["screen"].lower() in want]
    if not shots:
        raise BadInput("no shots to put in the section")
    missing = [s["file"] for s in shots if not s.get("asset")]
    if missing:
        print(f"engine-ticket-shots: not uploaded yet: {', '.join(missing)}; run upload first", file=sys.stderr)
        return 1
    keys: list[tuple[str, str]] = []
    for s in shots:
        if (s["screen"], s["state"]) not in keys:
            keys.append((s["screen"], s["state"]))
    lines: list[str] = []
    if args.kind == "reference":
        vps: list[tuple[str, int]] = []
        for s in shots:
            if (s["viewport"], s["width"]) not in vps:
                vps.append((s["viewport"], s["width"]))
        lines.append("## Reference screens")
        if args.source_label:
            lines.append(f"From: {args.source_label}")
        lines.append("| Screen and state | " + " | ".join(f"{cell(n)}, {w}" for n, w in vps) + " |")
        lines.append("|---|" + "---|" * len(vps))
        for screen, state in keys:
            row = []
            for name, _ in vps:
                hit = next((s for s in shots if (s["screen"], s["state"], s["viewport"]) == (screen, state, name)), None)
                row.append(f"![{alt(screen)} {alt(state)} {alt(name)}]({hit['asset']})" if hit else "n/a")
            lines.append(f"| {cell(screen)}, {cell(state)} | " + " | ".join(row) + " |")
    else:
        lines.append("## Prototype vs actual")
        version = args.version or "<n>"
        lines.append(f"Prototype: {args.prototype or '<link>'}, version {version}")
        lines.append(f"Source: {args.source or '<PO name | designer | existing screen>'}")
        lines.append("| Screen and state | Prototype | Actual |")
        lines.append("|---|---|---|")
        for screen, state in keys:
            for s in (x for x in shots if (x["screen"], x["state"]) == (screen, state)):
                lines.append(f"| {cell(screen)}, {cell(state)}, {s['width']} | "
                             f"![{alt(screen)} {alt(state)} {s['width']}]({s['asset']}) | (builder adds) |")
        lines.append(f"Spec JSON: {args.spec_json or '<link to the attached file, or below>'}")
        lines.append("E2E workflow:")
        lines.append("1. <the user's first step>")
        lines.append(f"Acceptance states: {args.states or ', '.join(dict.fromkeys(st for _, st in keys))}")
    print("\n".join(lines))
    return 0


# ---------------------------------------------------------------- main

def load_json(path: str) -> Any:
    try:
        with open(path, encoding="utf-8-sig") as fh:      # -sig: PowerShell's Out-File writes a BOM
            return json.load(fh)
    except FileNotFoundError as exc:
        raise BadInput(f"{path}: no such file") from exc
    except ValueError as exc:
        raise BadInput(f"{path}: not JSON ({exc})") from exc


def write_json(path: str, data: Any) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")
    os.replace(tmp, path)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="engine-ticket-shots", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    cap = sub.add_parser("capture")
    cap.add_argument("screens")
    cap.add_argument("--out", required=True)
    cap.add_argument("--widths", default=None)
    cap.add_argument("--chrome", default=None)
    cap.add_argument("--scale", type=float, default=1.0)
    cap.add_argument("--wait-ms", type=int, default=1500)
    cap.add_argument("--allow-remote", action="store_true")
    cap.add_argument("--run", default=None)
    cap.add_argument("--config", default=None)
    nxt = sub.add_parser("next")
    nxt.add_argument("manifest")
    up = sub.add_parser("upload")
    up.add_argument("manifest")
    up.add_argument("--signed", default=None)
    up.add_argument("--file", default=None)
    up.add_argument("--api-key-env", default=None)
    sec = sub.add_parser("section")
    sec.add_argument("manifest")
    sec.add_argument("--kind", choices=("reference", "prototype"), required=True)
    sec.add_argument("--from", dest="source_label", default=None)
    sec.add_argument("--prototype", default=None)
    sec.add_argument("--version", default=None)
    sec.add_argument("--source", default=None)
    sec.add_argument("--spec-json", default=None)
    sec.add_argument("--states", default=None)
    sec.add_argument("--only", nargs="+", default=None)
    try:
        args = ap.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    handler = {"capture": cmd_capture, "next": cmd_next, "upload": cmd_upload, "section": cmd_section}[args.cmd]
    try:
        return handler(args)
    except (BadInput, OSError) as exc:
        print(f"engine-ticket-shots: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
