"""Tests for scripts/engine_ticket_shots.py. Run: python3 -m unittest discover -s scripts/tests"""
from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import zlib
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import engine_ticket_shots as ts  # noqa: E402

from test_ready_check import issue, parts, run as run_check  # noqa: E402


def call(*argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ts.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def first_pixel(path: str) -> tuple[int, int, int]:
    """The top-left pixel of a non-interlaced 8-bit RGB or RGBA PNG. Row 0's first pixel is stored
    raw under every PNG filter (its left and upper neighbours are zero)."""
    with open(path, "rb") as fh:
        data = fh.read()
    pos, idat = 8, b""
    while pos < len(data):
        n = int.from_bytes(data[pos:pos + 4], "big")
        kind = data[pos + 4:pos + 8]
        if kind == b"IDAT":
            idat += data[pos + 8:pos + 8 + n]
        pos += 12 + n
    raw = zlib.decompress(idat)
    return raw[1], raw[2], raw[3]


def manifest(folder: str, assets: bool = False) -> str:
    rows = []
    for screen, state, vp, width in (("Combat HUD", "default", "pc", 1440), ("Combat HUD", "default", "phone", 390),
                                      ("Combat HUD", "low health", "phone", 390)):
        name = f"{ts.slug(screen)}-{ts.slug(state)}-{vp}.png"
        with open(os.path.join(folder, name), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + name.encode())
        rows.append({"screen": screen, "state": state, "viewport": vp, "width": width, "height": 900, "scale": 1,
                     "url": "file:///x", "file": name, "bytes": 1,
                     "asset": f"https://uploads.example.test/a/{name}" if assets else None})
    path = os.path.join(folder, "shots.json")
    ts.write_json(path, {"shots": rows})
    return path


class Recorder(BaseHTTPRequestHandler):
    """A stand-in for the signed storage URL and Linear's GraphQL endpoint."""
    seen: list = []
    graphql_asset = 0

    def log_message(self, *a) -> None:  # quiet
        pass

    def do_PUT(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        Recorder.seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        code = 403 if self.path.startswith("/expired") else 200
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Recorder.seen.append(("POST", {k.lower(): v for k, v in self.headers.items()}, body))
        Recorder.graphql_asset += 1
        port = self.server.server_address[1]
        reply = {"data": {"fileUpload": {"success": True, "uploadFile": {
            "uploadUrl": f"http://127.0.0.1:{port}/put/{Recorder.graphql_asset}",
            "assetUrl": f"https://uploads.example.test/g/{Recorder.graphql_asset}",
            "headers": [{"key": "x-goog-content-length-range", "value": "1,999"}]}}}}
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class ServerCase(unittest.TestCase):
    def setUp(self) -> None:
        Recorder.seen = []
        self.server = HTTPServer(("127.0.0.1", 0), Recorder)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.tmp = tempfile.mkdtemp()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)


class UploadTest(ServerCase):
    def signed(self, payload: dict) -> str:
        path = os.path.join(self.tmp, "signed.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        return path

    def test_next_names_the_first_file_without_an_asset(self) -> None:
        man = manifest(self.tmp)
        code, out, _ = call("next", man)
        self.assertEqual(code, 0)
        got = json.loads(out)
        self.assertEqual((got["filename"], got["contentType"], got["remaining"]), ("combat-hud-default-pc.png", "image/png", 3))
        self.assertEqual(got["size"], os.path.getsize(os.path.join(self.tmp, got["filename"])))

    def test_signed_put_sends_headers_verbatim_and_records_the_asset(self) -> None:
        man = manifest(self.tmp)
        signed = self.signed({"assetUrl": "https://uploads.example.test/a/1", "uploadRequest": {
            "url": f"http://127.0.0.1:{self.port}/put/1?sig=abc",
            "headers": {"content-type": "image/png", "x-goog-content-length-range": "1,999",
                        "Content-Disposition": 'attachment; filename="combat-hud-default-pc.png"'}}})
        code, out, err = call("upload", man, "--signed", signed)
        self.assertEqual(code, 0, err)
        path, headers, body = Recorder.seen[0]
        self.assertEqual(path, "/put/1?sig=abc")
        self.assertEqual(headers["x-goog-content-length-range"], "1,999")
        self.assertEqual(headers["content-disposition"], 'attachment; filename="combat-hud-default-pc.png"')
        self.assertTrue(body.startswith(b"\x89PNG"))
        data = ts.load_manifest(man)
        self.assertEqual(data["shots"][0]["asset"], "https://uploads.example.test/a/1")
        self.assertIn("2 left", out)
        self.assertEqual(json.loads(call("next", man)[1])["filename"], "combat-hud-default-phone.png")

    def test_mcp_envelope_and_header_list_are_read(self) -> None:
        man = manifest(self.tmp)
        inner = {"assetUrl": "https://uploads.example.test/a/2",
                 "uploadRequest": {"url": f"http://127.0.0.1:{self.port}/put/2",
                                   "headers": [{"key": "cache-control", "value": "public, max-age=31536000"}]}}
        signed = self.signed({"content": [{"type": "text", "text": json.dumps(inner)}]})
        code, _, err = call("upload", man, "--signed", signed, "--file", "combat-hud-low-health-phone.png")
        self.assertEqual(code, 0, err)
        self.assertEqual(Recorder.seen[0][1]["cache-control"], "public, max-age=31536000")
        self.assertEqual(ts.load_manifest(man)["shots"][2]["asset"], "https://uploads.example.test/a/2")

    def test_expired_url_fails_and_records_nothing(self) -> None:
        man = manifest(self.tmp)
        signed = self.signed({"assetUrl": "https://uploads.example.test/a/3",
                              "uploadRequest": {"url": f"http://127.0.0.1:{self.port}/expired", "headers": {}}})
        code, _, err = call("upload", man, "--signed", signed)
        self.assertEqual(code, 1)
        self.assertIn("prepare this file again", err)
        self.assertIsNone(ts.load_manifest(man)["shots"][0]["asset"])

    def test_api_key_uploads_every_pending_file(self) -> None:
        man = manifest(self.tmp)
        old = ts.LINEAR_API
        ts.LINEAR_API = f"http://127.0.0.1:{self.port}/graphql"
        os.environ["ENGINE_TEST_LINEAR_KEY"] = "lin_api_test"
        try:
            code, out, err = call("upload", man, "--api-key-env", "ENGINE_TEST_LINEAR_KEY")
        finally:
            ts.LINEAR_API = old
            del os.environ["ENGINE_TEST_LINEAR_KEY"]
        self.assertEqual(code, 0, err)
        self.assertNotIn("lin_api_test", out + err)
        posts = [s for s in Recorder.seen if s[0] == "POST"]
        puts = [s for s in Recorder.seen if s[0] != "POST"]
        self.assertEqual((len(posts), len(puts)), (3, 3))
        self.assertEqual(posts[0][1]["authorization"], "lin_api_test")
        self.assertEqual(puts[0][1]["content-type"], "image/png")
        self.assertEqual(puts[0][1]["x-goog-content-length-range"], "1,999")
        self.assertTrue(all(s["asset"] for s in ts.load_manifest(man)["shots"]))

    def test_upload_needs_exactly_one_mode(self) -> None:
        man = manifest(self.tmp)
        self.assertEqual(call("upload", man)[0], 2)
        self.assertEqual(call("upload", man, "--api-key-env", "ENGINE_TEST_UNSET_KEY")[0], 2)


class SectionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_refuses_before_upload(self) -> None:
        code, out, err = call("section", manifest(self.tmp), "--kind", "reference")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("not uploaded yet", err)

    def test_reference_table_has_one_column_per_viewport(self) -> None:
        code, out, _ = call("section", manifest(self.tmp, assets=True), "--kind", "reference", "--from", "mockups v2")
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[:3], ["## Reference screens", "From: mockups v2", "| Screen and state | pc, 1440 | phone, 390 |"])
        self.assertIn("| Combat HUD, low health | n/a | ![Combat HUD low health phone](https://uploads.example.test/a/", out)

    def test_prototype_section_passes_the_ready_check_once_filled(self) -> None:
        man = manifest(self.tmp, assets=True)
        code, out, _ = call("section", man, "--kind", "prototype", "--prototype", "https://example.test/hud.html",
                            "--version", "2", "--source", "PO Dana", "--spec-json", "https://example.test/hud.json")
        self.assertEqual(code, 0)
        self.assertIn("| Combat HUD, default, 1440 | ![Combat HUD default 1440](https://uploads.example.test/a/", out)
        filled = out.replace("1. <the user's first step>", "1. Start a match and take a hit.")
        rcode, rout = run_check(issue("ui", "\n" + filled + "\n"))
        self.assertEqual(rcode, 0, rout)
        rcode, rout = run_check(issue("ui", "\n" + out + "\n"))       # the workflow is still a placeholder
        self.assertEqual(rcode, 1)
        self.assertIn("e2e-workflow", parts(rout))

    def test_prototype_section_without_links_stays_blocked(self) -> None:
        _, out, _ = call("section", manifest(self.tmp, assets=True), "--kind", "prototype")
        _, rout = run_check(issue("ui", "\n" + out + "\n"))
        self.assertTrue({"prototype", "spec-json"} <= parts(rout), rout)


class ReadyCheckScreensTest(unittest.TestCase):
    def test_reference_screens_need_uploaded_images(self) -> None:
        ok = "\n## Reference screens\n| Screen and state | pc, 1440 |\n|---|---|\n| HUD, default | ![HUD](https://uploads.example.test/a/1.png) |\n"
        self.assertEqual(run_check(issue("feature", ok))[0], 0)
        empty = "\n## Reference screens\n<screens>\n"
        code, out = run_check(issue("feature", empty))
        self.assertIn("reference-screens", parts(out))

    def test_local_image_paths_are_refused(self) -> None:
        for link in ("D:/work/shots/hud.png", "file:///tmp/hud.png", "shots/hud.png"):
            body = f"\n## Reference screens\n![HUD]({link}) ![HUD](https://uploads.example.test/a/1.png)\n"
            code, out = run_check(issue("feature", body))
            self.assertEqual(code, 1, link)
            self.assertIn("image-links", parts(out), link)

    def test_image_in_code_is_not_checked(self) -> None:
        body = "\n## Reference screens\n![HUD](https://uploads.example.test/a/1.png)\n`![x](local.png)` is the wrong form.\n"
        self.assertEqual(run_check(issue("feature", body))[0], 0)


class CaptureInputTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp()

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    def screens(self, spec: dict) -> str:
        path = os.path.join(self.tmp, "screens.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(spec, fh)
        return path

    def test_remote_pages_need_allow_remote(self) -> None:
        path = self.screens({"shots": [{"screen": "HUD", "url": "https://app.example.test/hud"}]})
        code, _, err = call("capture", path, "--out", os.path.join(self.tmp, "o"), "--widths", "390")
        self.assertEqual(code, 2)
        self.assertIn("--allow-remote", err)

    def test_duplicate_names_are_refused(self) -> None:
        path = self.screens({"shots": [{"screen": "HUD", "url": "a.html"}, {"screen": "HUD", "url": "b.html"}]})
        code, _, err = call("capture", path, "--out", os.path.join(self.tmp, "o"), "--widths", "390")
        self.assertEqual(code, 2)
        self.assertIn("distinct `state`", err)

    def test_viewport_query_hash_and_placeholders(self) -> None:
        vp = {"name": "phone", "width": 390, "height": 844, "query": "layout=phone", "hash": "phone"}
        url = ts.place(ts.resolve(self.tmp, "hud.html?state=low#old"), vp)
        self.assertTrue(url.startswith("file://"))
        self.assertTrue(url.endswith("/hud.html?state=low&layout=phone#phone"), url)
        self.assertEqual(ts.place("http://localhost:5173/{viewport}/{width}x{height}", vp),
                         "http://localhost:5173/phone/390x844?layout=phone#phone")
        self.assertEqual(ts.resolve("http://localhost:5173/mock", "hud.html"), "http://localhost:5173/mock/hud.html")

    def test_default_viewports_come_from_widths(self) -> None:
        class A:
            widths, config, run = "1440,390", None, None
        vps = ts.read_viewports({}, A())
        self.assertEqual([(v["name"], v["width"], v["height"]) for v in vps], [("pc", 1440, 900), ("phone", 390, 844)])


@unittest.skipUnless(any(shutil.which(n) for n in ts.CHROME_NAMES) or os.environ.get("ENGINE_CHROME"),
                     "no Chrome or Edge on this machine")
class CaptureTest(unittest.TestCase):
    def test_each_viewport_lays_out_at_its_exact_size(self) -> None:
        tmp = tempfile.mkdtemp()
        try:
            with open(os.path.join(tmp, "probe.html"), "w", encoding="utf-8") as fh:
                # Green only when the page itself sees the viewport it was asked for, with the query and hash.
                fh.write("<!doctype html><body style='margin:0'><script>"
                         "const p=new URLSearchParams(location.search),w=+p.get('w'),h=+p.get('h');"
                         "document.body.style.background=(innerWidth===w&&innerHeight===h&&location.hash==='#'+p.get('layout'))"
                         "?'rgb(0,255,0)':'rgb(255,0,0)';</script>")
            with open(os.path.join(tmp, "screens.json"), "w", encoding="utf-8") as fh:
                json.dump({"viewports": [
                    {"name": "pc", "width": 1440, "height": 900, "query": "w=1440&h=900&layout=pc", "hash": "pc"},
                    {"name": "phone", "width": 390, "height": 844, "query": "w=390&h=844&layout=phone", "hash": "phone"}],
                    "shots": [{"screen": "Probe", "url": "probe.html", "wait_ms": 100}]}, fh)
            out = os.path.join(tmp, "out")
            code, stdout, err = call("capture", os.path.join(tmp, "screens.json"), "--out", out, "--scale", "2")
            self.assertEqual(code, 0, err)
            for name, size in (("probe-default-pc.png", (2880, 1800)), ("probe-default-phone.png", (780, 1688))):
                self.assertEqual(ts.png_size(os.path.join(out, name)), size)
                self.assertEqual(first_pixel(os.path.join(out, name)), (0, 255, 0), name)
            rows = ts.load_manifest(os.path.join(out, "shots.json"))["shots"]
            self.assertEqual([r["asset"] for r in rows], [None, None])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_missing_page_is_a_failed_capture(self) -> None:
        tmp = tempfile.mkdtemp()
        try:
            with open(os.path.join(tmp, "screens.json"), "w", encoding="utf-8") as fh:
                json.dump({"shots": [{"screen": "Gone", "url": "http://127.0.0.1:9/nothing", "wait_ms": 0}]}, fh)
            code, _, err = call("capture", os.path.join(tmp, "screens.json"), "--out", os.path.join(tmp, "o"), "--widths", "390")
            self.assertEqual(code, 1)
            self.assertIn("failed gone-default-phone.png", err)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


@unittest.skipUnless(shutil.which("pwsh") or shutil.which("powershell"), "no PowerShell on this machine")
class PowerShellWrapperTest(unittest.TestCase):
    """The .ps1 wrappers pass arguments and exit codes through, as the .sh ones do."""

    def ps(self, script: str, *argv: str) -> tuple[int, str]:
        import subprocess
        shell = shutil.which("pwsh") or shutil.which("powershell")
        run = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                              os.path.join(os.path.dirname(HERE), script), *argv], capture_output=True, text=True, timeout=120)
        return run.returncode, run.stdout + run.stderr

    def test_ready_check_exit_codes(self) -> None:
        root = os.path.dirname(os.path.dirname(HERE))
        cfg = os.path.join(root, "templates", "engine", "config.yaml")
        code, out = self.ps("engine-ready-check.ps1", os.path.join(root, "templates", "linear", "ISSUE.md"), "--config", cfg)
        self.assertEqual(code, 1, out)
        self.assertIn("agent-blocked", out)
        self.assertEqual(self.ps("engine-ready-check.ps1", "--no-such-flag")[0], 2)

    def test_ticket_shots_section(self) -> None:
        tmp = tempfile.mkdtemp()
        try:
            code, out = self.ps("engine-ticket-shots.ps1", "section", manifest(tmp, assets=True), "--kind", "reference")
            self.assertEqual(code, 0, out)
            self.assertIn("## Reference screens", out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
