"""Exercise raster validation and the loopback-only gallery endpoints."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener
import zlib


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
from engine_studio_gallery import Gallery, read_gallery


JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEAYABgAAD/2wBDAAMCAgMCAgMDAwMEAwMEBQgFBQQEBQoHBwYIDAoMCwsNDhIQDQ4RDgsLEBYQ"
    "ERMUFRUVDA8XGBYUGBIUFRQUFBT/2wBDAQMEBAUEBQkFBQkUDQsNFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQUFBQU"
    "FBQUFBQUFBQUFBQUFBQUFBQUFBT/wAARCAABAAEDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcI"
    "CQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRol"
    "JicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ip"
    "qrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAA"
    "AAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLR"
    "ChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaX"
    "mJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEA"
    "PwD896KKK/1TPhz/2Q=="
)
WEBP = base64.b64decode("UklGRiIAAABXRUJQVlA4IBYAAAAwAQCdASoBAAEADsD+JaQAA3AAAAAA")


def png(width=1, height=1):
    def chunk(tag, value):
        payload = tag + value
        return struct.pack(">I", len(value)) + payload + struct.pack(">I", zlib.crc32(payload))

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00"))
        + chunk(b"IEND", b"")
    )


def manifest(path, rows):
    path.write_text(json.dumps({"version": 1, "images": rows}), encoding="utf-8")


def entry(ident, file, **metadata):
    return {"id": ident, "title": "Review screen", "file": file, **metadata}


class StudioGalleryTest(unittest.TestCase):
    def test_supported_formats_require_real_raster_headers_and_safe_dimensions(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            selected = directory / "screenshots.json"
            files = {
                "screen.png": png(), "screen.jpg": JPEG, "screen.webp": WEBP,
                "spoof.png": b"<html>not a screenshot</html>",
                "renamed.jpg": png(), "oversize.png": png(width=9999),
                "trailing.webp": WEBP + b"<html>", "broken.png": png()[:-1],
            }
            for filename, raw in files.items():
                (directory / filename).write_bytes(raw)
            rows = [entry(f"shot-{index}", name, issue="DEMO-42", capturedAt="2026-01-02T12:10:00-05:00")
                    for index, name in enumerate(files)]
            manifest(selected, rows)
            outcome = read_gallery(selected)
            self.assertTrue(outcome.available)
            self.assertEqual(outcome.ignored, 5)
            self.assertEqual([item.mime for item in outcome.images.values()], ["image/png", "image/jpeg", "image/webp"])
            for index, image in enumerate(outcome.images.values()):
                self.assertEqual(image.read(), tuple(files.values())[index])
                self.assertEqual(image.metadata["capturedAt"], "2026-01-02T17:10:00Z")
                self.assertEqual((image.metadata["width"], image.metadata["height"]), (1, 1))
                self.assertNotIn("file", image.metadata)

    def test_refuses_escape_links_duplicate_ids_and_stale_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            directory = root / "gallery"
            directory.mkdir()
            selected = directory / "screenshots.json"
            outside = root / "outside.png"
            outside.write_bytes(png())
            (directory / "safe.png").write_bytes(png())
            try:
                (directory / "shortcut.png").symlink_to(outside)
            except OSError:
                pass
            else:
                manifest(selected, [entry("linked", "shortcut.png")])
                self.assertEqual(read_gallery(selected).ignored, 1)
            invalid_paths = ("../outside.png", str(outside), "//example.invalid/data/shape.png",
                             "https://example.invalid/image.png", "folder\\screen.png", "safe.png:stream")
            manifest(selected, [entry(f"bad-{index}", name) for index, name in enumerate(invalid_paths)])
            outcome = read_gallery(selected)
            self.assertEqual(outcome.images, {})
            self.assertEqual(outcome.ignored, len(invalid_paths))
            manifest(selected, [entry("same", "safe.png"), entry("same", "outside.png")])
            self.assertEqual(read_gallery(selected), Gallery({}, False))
            manifest(selected, [entry("safe", "safe.png", caption="contact " + "fixture" + "@" + "example.invalid")])
            image = read_gallery(selected).images["safe"]
            self.assertIsNone(image.metadata["caption"])
            (directory / "safe.png").write_bytes(png(width=2))
            with self.assertRaises(ValueError):
                image.read()
            selected.unlink()
            self.assertEqual(read_gallery(selected), Gallery({}, False))

    def test_live_gallery_discovery_explicit_override_and_asset_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            repo = root / "repo"
            repo.mkdir()
            subprocess.run(["git", "-C", str(repo), "init", "--quiet"], check=True, timeout=15)
            run = repo / ".engine" / "runs" / "studio-demo"
            default = run / "studio"
            default.mkdir(parents=True)
            (run / "run.yaml").write_text(
                "feature:\n  slug: studio-demo\nlinear:\n  project: https://linear."
                "app/demo/project/studio\nrepos:\n  - primary: true\n",
                encoding="utf-8",
            )
            private = root / "private"
            private.mkdir()
            explicit_path = private / "screenshots.json"
            for folder in (default, private):
                (folder / "photo.png").write_bytes(png())
                (folder / "unlisted.png").write_bytes(png())
            manifest(default / "screenshots.json", [entry("default-shot", "photo.png")])
            manifest(explicit_path, [entry("private-shot", "photo.png", caption="Latest review workspace")])
            opener = build_opener(ProxyHandler({}))
            for gallery, ident, hidden in ((None, "default-shot", "private-shot"),
                                           (explicit_path, "private-shot", "default-shot")):
                command = [sys.executable, "-B", str(SCRIPTS / "engine_studio_live.py"),
                           "serve", "--repo", str(repo), "--port", "0"]
                if gallery:
                    command.extend(("--gallery", str(gallery)))
                with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as server:
                    try:
                        origin = server.stdout.readline().strip()
                        self.assertRegex(origin, r"^http://127\.0\.0\.1:\d+$")
                        with opener.open(f"{origin}/api/snapshot", timeout=10) as response:
                            raw = response.read()
                        self.assertNotIn(b"photo.png", raw)
                        self.assertNotIn(b"screenshots.json", raw)
                        snapshot = json.loads(raw)
                        self.assertEqual(snapshot["dashboardMode"], "run")
                        self.assertIn("/demo/project/studio", snapshot["projectUrl"])
                        self.assertIn("brief", snapshot)
                        self.assertEqual([item["id"] for item in snapshot["gallery"]], [ident])
                        with opener.open(origin + snapshot["gallery"][0]["url"], timeout=10) as asset:
                            self.assertEqual(asset.read(), png())
                            self.assertEqual(asset.headers["Content-Type"], "image/png")
                            self.assertEqual(asset.headers["Cross-Origin-Resource-Policy"], "same-origin")
                        for requested in (hidden, "unlisted.png", "%2e%2e%2Fphoto.png", ident + "?f=photo.png"):
                            with self.assertRaises(HTTPError) as missing:
                                opener.open(f"{origin}/api/screenshots/{requested}", timeout=10)
                            with missing.exception as response:
                                self.assertEqual(response.code, 404)
                        if gallery:
                            gallery.unlink()
                            with opener.open(f"{origin}/api/snapshot", timeout=10) as response:
                                self.assertEqual(json.load(response)["gallery"], [])
                    finally:
                        server.terminate()
                        server.wait(timeout=10)
            self.assertFalse((repo / ".git" / "engine-studio").exists())


if __name__ == "__main__":
    unittest.main()
