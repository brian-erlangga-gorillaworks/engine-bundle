"""Read explicitly listed raster screenshots for the loopback Studio gallery."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import stat
import struct
import zlib

from engine_studio_snapshot import text, timestamp, utc


ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
ISSUE = re.compile(r"(?:[A-Z][0-9A-Z]{0,15}-[1-9][0-9]{0,8}|#[1-9][0-9]{0,8})")
COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,127}")
RESERVED = re.compile(r"(?:AUX|CON|NUL|PRN|COM[1-9]|LPT[1-9])(?:\..*)?", re.I)
MAX_MANIFEST = 128 * 1024
MAX_IMAGES = 32
MAX_BYTES = 12 * 1024 * 1024
MAX_DIMENSION = 8192
MAX_PIXELS = 24_000_000
PNG = b"\x89PNG\r\n\x1a\n"
FORMATS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
JPEG_FRAMES = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}


def safe_stat(path: Path) -> os.stat_result:
    """Reject links and Windows reparse points anywhere in a local path."""
    if str(path).startswith(("//", "\\\\")) or not path.is_absolute() or ".." in path.parts:
        raise ValueError("gallery must use a local path")
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("gallery links are not allowed")
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("gallery source must be a regular file")
    return info


def fingerprint(info: os.stat_result) -> tuple:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def bounded_file(path: Path, limit: int, expected: tuple | None = None) -> bytes:
    info = safe_stat(path)
    key = fingerprint(info)
    if not 0 < info.st_size <= limit or (expected is not None and key != expected):
        raise ValueError("gallery file changed or exceeds its size limit")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    with os.fdopen(fd, "rb") as stream:
        if fingerprint(os.fstat(fd))[:4] != key[:4]:
            raise ValueError("gallery file changed")
        data = stream.read(info.st_size + 1)
        if len(data) != info.st_size or fingerprint(os.fstat(fd))[:4] != key[:4] or fingerprint(safe_stat(path)) != key:
            raise ValueError("gallery file changed")
    return data


def png_size(data: bytes) -> tuple[int, int] | None:
    if not data.startswith(PNG):
        return None
    cursor, size, pixels = len(PNG), None, False
    while cursor + 12 <= len(data):
        length, kind = struct.unpack_from(">I4s", data, cursor)
        end = cursor + 12 + length
        if end > len(data) or zlib.crc32(memoryview(data)[cursor + 4:end - 4]) != int.from_bytes(data[end - 4:end], "big"):
            return None
        if cursor == len(PNG):
            if kind != b"IHDR" or length != 13:
                return None
            width, height, depth, color, compression, filtering, interlace = struct.unpack_from(">IIBBBBB", data, cursor + 8)
            depths = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}
            if depth not in depths.get(color, ()) or compression or filtering or interlace not in (0, 1):
                return None
            size = width, height
        elif kind == b"IEND":
            return size if length == 0 and pixels and end == len(data) else None
        elif kind == b"IDAT":
            pixels |= length > 0
        elif kind in {b"IHDR", b"acTL"}:
            return None
        cursor = end
    return None


def jpeg_size(data: bytes) -> tuple[int, int] | None:
    if not data.startswith(b"\xff\xd8"):
        return None
    cursor, size, in_scan, pixels = 2, None, False, False
    while cursor < len(data):
        marker = data.find(b"\xff", cursor) if in_scan else cursor
        if marker < 0 or data[marker] != 255:
            return None
        pixels |= in_scan and marker > cursor
        cursor = marker + 1
        while cursor < len(data) and data[cursor] == 255:
            cursor += 1
        if cursor == len(data):
            return None
        code = data[cursor]
        cursor += 1
        if in_scan and (code == 0 or 0xD0 <= code <= 0xD7):
            pixels |= code == 0
            continue
        in_scan = False
        if code == 0xD9:
            return size if pixels and cursor == len(data) else None
        if code in {0, 0xD8} or 0xD0 <= code <= 0xD7 or cursor + 2 > len(data):
            return None
        length = int.from_bytes(data[cursor:cursor + 2], "big")
        end = cursor + length
        if length < 2 or end > len(data):
            return None
        if code in JPEG_FRAMES:
            if size or length < 11 or length != 8 + 3 * data[cursor + 7]:
                return None
            height, width = struct.unpack_from(">HH", data, cursor + 3)
            size = width, height
        elif code == 0xDA:
            if size is None or length < 8:
                return None
            in_scan = True
        cursor = end
    return None


def webp_size(data: bytes) -> tuple[int, int] | None:
    if (len(data) < 20 or data[:4] != b"RIFF" or data[8:12] != b"WEBP"
            or int.from_bytes(data[4:8], "little") != len(data) - 8):
        return None
    cursor, canvas, size = 12, None, None
    while cursor + 8 <= len(data):
        kind, length = struct.unpack_from("<4sI", data, cursor)
        start = cursor + 8
        end = start + length
        cursor = end + length % 2
        if cursor > len(data) or (length % 2 and data[end] != 0):
            return None
        if kind == b"VP8X":
            if start != 20 or length != 10 or data[start] & 2:
                return None
            canvas = tuple(int.from_bytes(data[start + i:start + i + 3], "little") + 1 for i in (4, 7))
        elif kind in {b"VP8 ", b"VP8L"}:
            if size:
                return None
            if kind == b"VP8 " and length > 10 and data[start] & 1 == 0 and data[start + 3:start + 6] == b"\x9d\x01\x2a":
                width, height = struct.unpack_from("<HH", data, start + 6)
                size = width & 0x3FFF, height & 0x3FFF
            elif kind == b"VP8L" and length > 5 and data[start] == 0x2F:
                bits = int.from_bytes(data[start + 1:start + 5], "little")
                if bits >> 29:
                    return None
                size = (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            else:
                return None
        elif kind in {b"ANIM", b"ANMF"}:
            return None
    return size if cursor == len(data) and (canvas is None or canvas == size) else None


def dimensions(data: bytes, mime: str) -> tuple[int, int]:
    parse = {"image/png": png_size, "image/jpeg": jpeg_size, "image/webp": webp_size}[mime]
    size = parse(data)
    if size is None or not all(1 <= value <= MAX_DIMENSION for value in size) or size[0] * size[1] > MAX_PIXELS:
        raise ValueError("unsupported screenshot format or dimensions")
    return size


@lru_cache(maxsize=128)
def cached_dimensions(path: Path, mime: str, key: tuple) -> tuple[int, int]:
    return dimensions(bounded_file(path, MAX_BYTES, key), mime)


def image_path(directory: Path, value: object) -> Path:
    if not isinstance(value, str) or len(value) > 512:
        raise ValueError("invalid screenshot path")
    parts = value.split("/")
    if any(not COMPONENT.fullmatch(part) or part.endswith((".", " ")) or RESERVED.fullmatch(part) for part in parts):
        raise ValueError("invalid screenshot path")
    return directory.joinpath(*parts)


def label(value: object, limit: int) -> str | None:
    result = text(value, limit=limit)
    return result if result and result.isprintable() and not re.search(r"[/\\@]", result) else None


@dataclass(frozen=True)
class Screenshot:
    metadata: dict
    path: Path
    mime: str
    fingerprint: tuple

    def read(self) -> bytes:
        data = bounded_file(self.path, MAX_BYTES, self.fingerprint)
        dimensions(data, self.mime)
        return data


@dataclass(frozen=True)
class Gallery:
    images: dict[str, Screenshot]
    available: bool
    ignored: int = 0


def screenshot(directory: Path, entry: dict) -> Screenshot:
    ident = entry["id"]
    path = image_path(directory, entry["file"])
    mime = FORMATS.get(path.suffix.lower())
    title = label(entry["title"], 100)
    if not mime or not title:
        raise ValueError("invalid screenshot metadata")
    info = safe_stat(path)
    if not 0 < info.st_size <= MAX_BYTES:
        raise ValueError("invalid screenshot file size")
    key = fingerprint(info)
    width, height = cached_dimensions(path, mime, key)
    revision, issue = entry.get("revision"), entry.get("issue")
    captured = timestamp(entry.get("capturedAt"))
    metadata = {
        "id": ident, "title": title, "url": f"/api/screenshots/{ident}", "width": width, "height": height,
        "caption": label(entry.get("caption"), 220), "scope": label(entry.get("scope"), 80),
        "revision": revision if isinstance(revision, str) and re.fullmatch(r"[0-9a-zA-Z][0-9a-zA-Z._-]{0,63}", revision) else None,
        "issue": issue if isinstance(issue, str) and ISSUE.fullmatch(issue) else None,
        "capturedAt": utc(captured) if captured else None,
    }
    return Screenshot(metadata, path, mime, key)


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate gallery field")
    return value


def read_gallery(manifest: Path | None) -> Gallery:
    if manifest is None:
        return Gallery({}, False)
    if str(manifest).startswith(("//", "\\\\")):
        return Gallery({}, False)
    try:
        manifest = manifest.absolute()
        data = json.loads(bounded_file(manifest, MAX_MANIFEST).decode("utf-8-sig"), object_pairs_hook=unique_object)
        if (not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1
                or not isinstance(data.get("images"), list) or len(data["images"]) > MAX_IMAGES):
            return Gallery({}, False)
    except (OSError, ValueError, RecursionError):
        return Gallery({}, False)
    images, ids, ignored = {}, set(), 0
    for entry in data["images"]:
        ident = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(ident, str) or not ID.fullmatch(ident):
            ignored += 1
            continue
        if ident in ids:
            return Gallery({}, False)
        ids.add(ident)
        try:
            images[ident] = screenshot(manifest.parent, entry)
        except (OSError, ValueError, KeyError, OverflowError):
            ignored += 1
    return Gallery(images, True, ignored)
