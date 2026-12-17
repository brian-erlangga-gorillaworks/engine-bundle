"""Make an offline, scrollable gallery from the current sweep's Markdown tables."""
from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile

TEMPLATE = Path(__file__).resolve().parents[1] / "templates/sweep-gallery.html"
LINK = re.compile(r"\[([^\]]*)\]\(([^)]+\.png)\)", re.I)


def render(folder):
    """Embed only explicitly linked local captures. Never crawl or publish the checkout."""
    root = Path(folder).resolve()
    rows, pics = [], {}
    title = "Sweep review"
    states = 0

    def image(path):
        if not re.fullmatch(r"evidence/[a-z0-9A-Z_.-]+\.png", path, re.I):
            raise ValueError("Use local PNG files under evidence/ with simple file names.")
        if path not in pics:
            file = root / path
            if file.resolve() != file or not file.is_file():
                raise ValueError("Missing or linked screenshot in the sweep index.")
            raw = file.read_bytes()
            if len(raw) < 33 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
                raise ValueError("Invalid PNG in the sweep index.")
            width, height = struct.unpack(">II", raw[16:24])
            pics[path] = [width, height, "data:image/png;base64," + base64.b64encode(raw).decode("ascii")]
        return path

    for name in ("report.md", "screens.md"):
        page = root / name
        if not page.is_file():
            continue
        if page.resolve() != page:
            raise ValueError("The sweep index must be local.")
        columns = []
        for line in page.read_text(encoding="utf-8-sig").splitlines():
            if line.startswith("# ") and name == "report.md" and title == "Sweep review":
                title = line[2:].strip()
            if not line.startswith("|"):
                continue
            cells = [part.strip().replace("**", "") for part in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
            if name == "report.md":
                if not re.fullmatch(r"[BP]\d+", cells[0]) or len(cells) < 3:
                    continue
                images = [[label or "Capture", image(path)] for label, path in LINK.findall(line)]
                rows.append([cells[0], cells[1], cells[-2] if len(cells) > 3 else "", images])
            elif cells[0].lower() in ("state", "scenario", "screen"):
                columns = cells
            elif not re.fullmatch(r"[-: ]+", cells[0]):
                images = []
                for i, cell in enumerate(cells[1:], 1):
                    for label, path in LINK.findall(cell):
                        images.append([columns[i] if i < len(columns) else label, image(path)])
                if images:
                    states += 1
                    rows.append([f"S{states:02}", cells[0], "", images])
    if not pics:
        raise ValueError("No indexed screenshots. Use the sweep table format.")
    data = json.dumps(dict(rows=rows, pics=pics, title=title), separators=(",", ":")).replace("<", "\\u003c")
    html = TEMPLATE.read_text(encoding="utf-8").replace("/*SWEEP_DATA*/", data)
    return html, len(pics), states


def generate(repo, run):
    if not re.fullmatch(r"[a-z0-9A-Z][a-z0-9A-Z_-]{0,79}", run):
        raise ValueError("Use a simple run ID.")
    folder = Path(repo).resolve() / ".engine/sweep" / run
    if folder.resolve() != folder:
        raise ValueError("Sweep output must stay in the checkout.")
    html, images, states = render(folder)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False, mode="w", encoding="utf-8") as tmp:
        tmp.write(html)
    target = folder / "gallery.html"
    try:
        os.replace(tmp.name, target)
    finally:
        Path(tmp.name).unlink(missing_ok=True)
    return dict(path=f".engine/sweep/{run}/gallery.html", screenshots=images, scenarios=states)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--run", required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(generate(args.repo, args.run)))
        return 0
    except (OSError, ValueError) as exc:
        print(str(exc) if isinstance(exc, ValueError) else "Cannot read or write the sweep gallery.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
