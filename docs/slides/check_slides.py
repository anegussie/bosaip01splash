#!/usr/bin/env python3
"""Verify Splash interactive HTML slide decks and optionally sync Hub SEARCH_INDEX."""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path

DECK_META: dict[str, tuple[int, str]] = {
    "index.html": (0, "Hub"),
    "math-foundations-tutorial.html": (16, "Step 01 · Math"),
    "kernel-optimizations.html": (54, "Step 02 · Master"),
    "quantization-and-roofline-tutorial.html": (10, "Step 03 · Quant"),
    "metal-kernel-workshop.html": (14, "Step 04 · Workshop"),
    "speculative-and-memory-tutorial.html": (14, "Step 05 · Spec & Mem"),
    "ane-and-host-steps-tutorial.html": (10, "Step 06 · ANE & Host"),
}
EXPECTED_SLIDES: dict[str, int] = {k: v[0] for k, v in DECK_META.items()}


class SlideAuditParser(HTMLParser):
    """Track HTML structural invariants and interactive jump attributes."""

    VOID_TAGS = {"meta", "link", "input", "br", "hr", "img"}

    def __init__(self) -> None:
        super().__init__()
        self.stack: list[str] = []
        self.unmatched: list[tuple[str, list[str]]] = []
        self.ids: Counter[str] = Counter()
        self.h1_count = 0
        self.has_viewport = False
        self.slide_count = 0
        self.jumps: list[int] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        if tag == "h1":
            self.h1_count += 1
        if tag == "meta" and attr_map.get("name") == "viewport":
            self.has_viewport = True
        if "id" in attr_map and attr_map["id"] is not None:
            self.ids[attr_map["id"]] += 1
        classes = (attr_map.get("class") or "").split()
        if tag == "section" and "slide" in classes:
            self.slide_count += 1
        if "data-jump" in attr_map and attr_map["data-jump"] is not None:
            self.jumps.append(int(attr_map["data-jump"]))
        if tag not in self.VOID_TAGS:
            self.stack.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self.VOID_TAGS:
            return
        if self.stack and self.stack[-1] == tag:
            self.stack.pop()
        else:
            self.unmatched.append((tag, self.stack[-3:]))


def build_search_index(slides_dir: Path) -> list[list]:
    """Extract slide titles, repo paths, and code tokens from all slide decks."""
    entries: list[list] = []
    for filename, (count, label) in DECK_META.items():
        if count == 0:
            continue
        raw = (slides_dir / filename).read_text(encoding="utf-8")
        slides = re.findall(r'<section class="slide[^>]*>(.*?)</section>', raw, flags=re.S)
        for num, body in enumerate(slides, 1):
            heading = re.search(r"<h[12][^>]*>(.*?)</h[12]>", body, flags=re.S)
            title = html.unescape(re.sub(r"<[^>]+>", "", heading.group(1)).strip()) if heading else f"Slide {num}"
            title = re.sub(r"\s+", " ", title)
            paths = re.findall(r"(?:runtime|dev/tests/engine)/[A-Za-z0-9_./+-]+", body)
            codes = re.findall(r'<code[^>]*>(.*?)</code>|<span class="src-sym"[^>]*>(.*?)</span>', body, flags=re.S)
            tokens: list[str] = []
            for p in paths:
                tokens.append(p.rstrip(".,;:)'\""))
            for c1, c2 in codes:
                tok = html.unescape(re.sub(r"<[^>]+>", "", c1 or c2)).strip()
                if 2 <= len(tok) <= 48:
                    tokens.append(tok)
            seen: set[str] = set()
            uniq: list[str] = []
            for tok in tokens:
                low = tok.lower()
                if low not in seen:
                    seen.add(low)
                    uniq.append(tok)
            entries.append([filename, label, num, title, " ".join(uniq[:14])])
    return entries


def update_hub_index(slides_dir: Path) -> int:
    """Rewrite const SEARCH_INDEX in index.html from current slide files."""
    hub_path = slides_dir / "index.html"
    raw = hub_path.read_text(encoding="utf-8")
    index = build_search_index(slides_dir)
    serialized = json.dumps(index, ensure_ascii=False).replace("<", "\\u003c")
    updated, count = re.subn(
        r"^  const SEARCH_INDEX = \[.*\];$",
        lambda _m: f"  const SEARCH_INDEX = {serialized};",
        raw,
        count=1,
        flags=re.M,
    )
    if count != 1:
        raise AssertionError("Could not locate const SEARCH_INDEX = [...]; in index.html")
    hub_path.write_text(updated, encoding="utf-8")
    return len(index)


def check_js_blocks(raw: str, filename: str, node_bin: str | None) -> str:
    """Syntax-check all inline <script> blocks with Node if available."""
    if not node_bin:
        return "SKIP(no node)"
    scripts = re.findall(r"<script>(.*?)</script>", raw, flags=re.S)
    for idx, src in enumerate(scripts):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as tf:
            tf.write(src)
            temp_path = tf.name
        try:
            proc = subprocess.run([node_bin, "--check", temp_path], capture_output=True, text=True)
            if proc.returncode != 0:
                raise AssertionError(f"{filename} script #{idx} JS error:\n{proc.stderr}")
        finally:
            os.unlink(temp_path)
    return "OK"


def main() -> int:
    slides_dir = Path(__file__).resolve().parent
    default_repo = Path("/Users/mymac/splash/qwen4-option27")
    if not default_repo.exists():
        default_repo = slides_dir.parent.parent

    parser = argparse.ArgumentParser(description="Verify Splash interactive tutorial HTML decks.")
    parser.add_argument("--repo", type=Path, default=default_repo, help="Source repo root for verifying file paths.")
    parser.add_argument("--update-index", action="store_true", help="Rebuild Hub SEARCH_INDEX before validating.")
    args = parser.parse_args()

    if args.update_index:
        synced = update_hub_index(slides_dir)
        print(f"Updated index.html SEARCH_INDEX ({synced} entries)")

    node_bin = shutil.which("node")
    all_paths: set[str] = set()

    for filename, expected_count in EXPECTED_SLIDES.items():
        path = slides_dir / filename
        if not path.is_file():
            raise SystemExit(f"Missing expected tutorial file: {path}")
        raw = path.read_text(encoding="utf-8")
        js_status = check_js_blocks(raw, filename, node_bin)

        audit = SlideAuditParser()
        audit.feed(re.sub(r"<script>.*?</script>", "<script></script>", raw, flags=re.S))

        dups = {k: v for k, v in audit.ids.items() if v > 1}
        bad_jumps = [j for j in audit.jumps if j < 0 or (audit.slide_count and j >= audit.slide_count)]
        if audit.slide_count != expected_count:
            raise AssertionError(f"{filename}: slide count {audit.slide_count} != {expected_count}")
        if audit.h1_count != 1 or not audit.has_viewport or dups or audit.unmatched or audit.stack or bad_jumps:
            raise AssertionError(
                f"{filename} failed HTML checks: h1={audit.h1_count}, viewport={audit.has_viewport}, "
                f"dups={dups}, unmatched={audit.unmatched}, unclosed={audit.stack}, bad_jumps={bad_jumps}"
            )

        for match in re.findall(r"(?:runtime|dev/tests/engine)/[A-Za-z0-9_./+-]+", raw):
            all_paths.add(match.rstrip(".,;:)'\""))

        print(f"{filename}: js={js_status} slides={audit.slide_count} h1={audit.h1_count} dups={{}} unmatched=[]")

    hub_raw = (slides_dir / "index.html").read_text(encoding="utf-8")
    search_match = re.search(r"^  const SEARCH_INDEX = (\[.*\]);$", hub_raw, flags=re.M)
    if not search_match:
        raise AssertionError("index.html is missing const SEARCH_INDEX")
    search_index = json.loads(search_match.group(1))
    expected_total = sum(EXPECTED_SLIDES.values())
    if len(search_index) != expected_total:
        raise AssertionError(f"SEARCH_INDEX count {len(search_index)} != {expected_total}")
    for fn, _lbl, slide_num, _title, _kw in search_index:
        if fn not in EXPECTED_SLIDES or not (1 <= slide_num <= EXPECTED_SLIDES[fn]):
            raise AssertionError(f"Invalid SEARCH_INDEX target: {fn}#{slide_num}")
    print(f"SEARCH_INDEX: {len(search_index)}/{expected_total} slide entries verified")

    missing = sorted(rel for rel in all_paths if not (args.repo / rel).exists())
    if missing:
        raise AssertionError(f"Missing paths under {args.repo}: {missing}")
    print(f"Repo paths verified ({args.repo}): {len(all_paths)} unique paths, missing=[]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
