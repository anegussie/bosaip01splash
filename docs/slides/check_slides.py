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
    "all.html": (0, "All-in-One Reader"),
    "math-foundations-tutorial.html": (16, "Step 01 · Math"),
    "kernel-optimizations.html": (54, "Step 02 · Master"),
    "quantization-and-roofline-tutorial.html": (10, "Step 03 · Quant"),
    "metal-kernel-workshop.html": (14, "Step 04 · Workshop"),
    "speculative-and-memory-tutorial.html": (14, "Step 05 · Spec & Mem"),
    "ane-and-host-steps-tutorial.html": (10, "Step 06 · ANE & Host"),
    "serving-and-constraints-tutorial.html": (10, "Step 07 · Serving"),
    "vision-looped-and-hybrid-models-tutorial.html": (10, "Step 08 · Models"),
    "swe-implementation-playbook.html": (10, "Step 09 · SWE Playbook"),
    "model-math-architecture-tutorial.html": (12, "Step 10 · Model Math"),
    "kernel-optimization-techniques-tutorial.html": (13, "Step 11 · Kernel Tech"),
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
        self.hrefs: list[str] = []
        self.hub_cards: list[tuple[str, int]] = []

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
        if tag == "article" and "card" in classes and "data-deck" in attr_map and "data-total" in attr_map:
            deck = attr_map["data-deck"] or ""
            try:
                total = int(attr_map["data-total"] or "-1")
            except ValueError:
                total = -1
            self.hub_cards.append((deck, total))
        if tag == "a" and "href" in attr_map and attr_map["href"]:
            self.hrefs.append(attr_map["href"])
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
            paths = re.findall(r"(?<![A-Za-z0-9_-])(?:runtime|server|dev/tests/(?:engine|server))/[A-Za-z0-9_./+-]+", body)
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
    """Rewrite const SEARCH_INDEX in index.html and all.html from current slide files."""
    index = build_search_index(slides_dir)
    serialized = json.dumps(index, ensure_ascii=False).replace("<", "\\u003c")
    for target_name in ("index.html", "all.html"):
        target_path = slides_dir / target_name
        raw = target_path.read_text(encoding="utf-8")
        updated, count = re.subn(
            r"^  const SEARCH_INDEX = \[.*\];$",
            lambda _m: f"  const SEARCH_INDEX = {serialized};",
            raw,
            count=1,
            flags=re.M,
        )
        if count != 1:
            raise AssertionError(f"Could not locate const SEARCH_INDEX = [...]; in {target_name}")
        target_path.write_text(updated, encoding="utf-8")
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


def check_cross_deck_links(slides_dir: Path, raw_by_file: dict[str, str], hrefs_by_file: dict[str, list[str]]) -> int:
    """Validate all local HTML/Markdown links and #N / #slide-N fragments across decks."""
    checked = 0
    broken: list[str] = []
    for filename, raw in raw_by_file.items():
        targets = list(hrefs_by_file[filename])
        if filename in ("index.html", "all.html"):
            for m in re.findall(r"""['"]([A-Za-z0-9_-]+\.html(?:#(?:slide-)?\d+)?)['"]""", raw):
                targets.append(m)
            for m in re.findall(r"""['"](\.\./[A-Za-z0-9_./-]+\.md)['"]""", raw):
                targets.append(m)
        for href in targets:
            if href.startswith(("http://", "https://", "mailto:", "javascript:", "#")):
                continue
            target_file, _, frag = href.partition("#")
            if target_file.endswith(".md"):
                checked += 1
                if not (slides_dir / target_file).resolve().is_file():
                    broken.append(f"{filename} -> {href} (missing markdown file)")
                continue
            if not target_file.endswith(".html"):
                continue
            checked += 1
            if target_file not in EXPECTED_SLIDES:
                broken.append(f"{filename} -> {href} (unknown deck)")
                continue
            if frag:
                if target_file == "all.html":
                    am = re.fullmatch(r"([A-Za-z0-9_-]+\.html):(\d+)", frag)
                    if not am or am.group(1) not in EXPECTED_SLIDES:
                        broken.append(f"{filename} -> {href} (bad all.html target)")
                        continue
                    slide_num = int(am.group(2))
                    max_slides = EXPECTED_SLIDES[am.group(1)]
                    if max_slides == 0 or not (1 <= slide_num <= max_slides):
                        broken.append(f"{filename} -> {href} (out of range 1..{max_slides})")
                    continue
                m = re.fullmatch(r"(?:slide-)?(\d+)", frag)
                if not m:
                    broken.append(f"{filename} -> {href} (bad fragment)")
                    continue
                slide_num = int(m.group(1))
                max_slides = EXPECTED_SLIDES[target_file]
                if max_slides == 0 or not (1 <= slide_num <= max_slides):
                    broken.append(f"{filename} -> {href} (out of range 1..{max_slides})")
    if broken:
        raise AssertionError(f"Broken cross-deck links: {broken}")
    return checked


def check_keydown_guards(raw_by_file: dict[str, str]) -> int:
    """Ensure every global keydown shortcut handler ignores Meta/Ctrl/Alt browser combos."""
    checked = 0
    missing: list[str] = []
    for filename, raw in raw_by_file.items():
        m = re.search(r"(?:window\.)?addEventListener\('keydown',[\s\S]{0,600}", raw)
        if not m:
            continue
        checked += 1
        snippet = m.group(0)
        if not ("metaKey" in snippet and "ctrlKey" in snippet and "altKey" in snippet):
            missing.append(filename)
    if missing:
        raise AssertionError(f"Keydown handlers missing meta/ctrl/alt modifier guard: {missing}")
    return checked


def check_render_chrome(slides_dir: Path) -> None:
    """Optional headless Chrome render & horizontal-overflow smoke check."""
    chrome = shutil.which("google-chrome") or shutil.which("chromium")
    mac_chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not chrome and mac_chrome.exists():
        chrome = str(mac_chrome)
    if not chrome:
        print("Render check: SKIP (Chrome not found)")
        return
    targets = [
        "index.html",
        "all.html",
        "math-foundations-tutorial.html#15",
        "kernel-optimizations.html#4",
        "quantization-and-roofline-tutorial.html#9",
        "metal-kernel-workshop.html#11",
        "speculative-and-memory-tutorial.html#12",
        "ane-and-host-steps-tutorial.html#5",
        "serving-and-constraints-tutorial.html#2",
        "serving-and-constraints-tutorial.html#9",
        "vision-looped-and-hybrid-models-tutorial.html#2",
        "vision-looped-and-hybrid-models-tutorial.html#9",
        "swe-implementation-playbook.html#3",
        "swe-implementation-playbook.html#9",
        "model-math-architecture-tutorial.html#3",
        "model-math-architecture-tutorial.html#11",
        "kernel-optimization-techniques-tutorial.html#6",
        "kernel-optimization-techniques-tutorial.html#11",
        "kernel-optimization-techniques-tutorial.html#13",
    ]
    mobile_targets = [
        "index.html",
        "all.html",
        "math-foundations-tutorial.html#3",
        "kernel-optimizations.html#30",
        "ane-and-host-steps-tutorial.html#2",
        "metal-kernel-workshop.html#11",
        "model-math-architecture-tutorial.html#3",
    ]
    with tempfile.TemporaryDirectory() as td:
        for t in targets:
            url = f"file://{slides_dir / t.split('#')[0]}" + (f"#{t.split('#')[1]}" if "#" in t else "")
            png = Path(td) / (t.replace("/", "_").replace("#", "_") + ".png")
            proc = subprocess.run(
                [chrome, "--headless=new", "--disable-gpu", "--window-size=1280,800", f"--screenshot={png}", url],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if proc.returncode != 0 or not png.is_file() or png.stat().st_size < 4096:
                raise AssertionError(f"Render check failed for {t}: rc={proc.returncode} err={proc.stderr}")
            if t in ("index.html", "kernel-optimizations.html#4"):
                dom_proc = subprocess.run(
                    [chrome, "--headless=new", "--disable-gpu", "--window-size=1280,800", "--dump-dom", url],
                    capture_output=True,
                    text=True,
                    timeout=20,
                )
                if dom_proc.returncode != 0 or "<html" not in dom_proc.stdout.lower():
                    raise AssertionError(f"DOM check failed for {t}: rc={dom_proc.returncode}")
        for t in mobile_targets:
            url = f"file://{slides_dir / t.split('#')[0]}" + (f"#{t.split('#')[1]}" if "#" in t else "")
            png = Path(td) / ("mobile_" + t.replace("/", "_").replace("#", "_") + ".png")
            proc = subprocess.run(
                [chrome, "--headless=new", "--disable-gpu", "--window-size=390,844", f"--screenshot={png}", url],
                capture_output=True,
                text=True,
                timeout=20,
            )
            if proc.returncode != 0 or not png.is_file() or png.stat().st_size < 4096:
                raise AssertionError(f"Mobile render check failed for {t}: rc={proc.returncode} err={proc.stderr}")
    print(f"Render check (Chrome 1280x800): {len(targets)}/{len(targets)} views rendered OK")
    print(f"Render check (Chrome 390x844 mobile): {len(mobile_targets)}/{len(mobile_targets)} views rendered OK")


def main() -> int:
    slides_dir = Path(__file__).resolve().parent
    default_repo = slides_dir.parent.parent

    parser = argparse.ArgumentParser(description="Verify Splash interactive tutorial HTML decks.")
    parser.add_argument("--repo", type=Path, default=default_repo, help="Source repo root for verifying file paths.")
    parser.add_argument("--update-index", action="store_true", help="Rebuild Hub SEARCH_INDEX before validating.")
    parser.add_argument("--check-render", action="store_true", help="Smoke-render key pages with headless Chrome.")
    args = parser.parse_args()

    if args.update_index:
        synced = update_hub_index(slides_dir)
        print(f"Updated index.html SEARCH_INDEX ({synced} entries)")

    node_bin = shutil.which("node")
    all_paths: set[str] = set()
    raw_by_file: dict[str, str] = {}
    hrefs_by_file: dict[str, list[str]] = {}
    hub_cards: list[tuple[str, int]] = []

    for filename, expected_count in EXPECTED_SLIDES.items():
        path = slides_dir / filename
        if not path.is_file():
            raise SystemExit(f"Missing expected tutorial file: {path}")
        raw = path.read_text(encoding="utf-8")
        raw_by_file[filename] = raw
        js_status = check_js_blocks(raw, filename, node_bin)

        audit = SlideAuditParser()
        audit.feed(re.sub(r"<script>.*?</script>", "<script></script>", raw, flags=re.S))
        hrefs_by_file[filename] = audit.hrefs
        if filename == "index.html":
            hub_cards = audit.hub_cards

        dups = {k: v for k, v in audit.ids.items() if v > 1}
        bad_jumps = [j for j in audit.jumps if j < 0 or (audit.slide_count and j >= audit.slide_count)]
        if audit.slide_count != expected_count:
            raise AssertionError(f"{filename}: slide count {audit.slide_count} != {expected_count}")
        if audit.h1_count != 1 or not audit.has_viewport or dups or audit.unmatched or audit.stack or bad_jumps:
            raise AssertionError(
                f"{filename} failed HTML checks: h1={audit.h1_count}, viewport={audit.has_viewport}, "
                f"dups={dups}, unmatched={audit.unmatched}, unclosed={audit.stack}, bad_jumps={bad_jumps}"
            )

        for match in re.findall(r"(?<![A-Za-z0-9_-])(?:runtime|server|dev/tests/(?:engine|server))/[A-Za-z0-9_./+-]+", raw):
            all_paths.add(match.rstrip(".,;:)'\""))

        print(f"{filename}: js={js_status} slides={audit.slide_count} h1={audit.h1_count} dups={{}} unmatched=[]")

    expected_decks = {k: v for k, v in EXPECTED_SLIDES.items() if v > 0}
    actual_cards = dict(hub_cards)
    if actual_cards != expected_decks:
        raise AssertionError(f"Hub data-total mismatch: {actual_cards} != {expected_decks}")
    print(f"Hub data-total: {len(actual_cards)}/{len(expected_decks)} verified")

    checked_links = check_cross_deck_links(slides_dir, raw_by_file, hrefs_by_file)
    print(f"Cross-deck links: {checked_links} links verified, broken=[]")
    guarded = check_keydown_guards(raw_by_file)
    print(f"Keydown modifier guards: {guarded}/{len(raw_by_file)} verified")

    expected_total = sum(EXPECTED_SLIDES.values())
    for idx_file in ("index.html", "all.html"):
        raw_idx = raw_by_file[idx_file]
        search_match = re.search(r"^  const SEARCH_INDEX = (\[.*\]);$", raw_idx, flags=re.M)
        if not search_match:
            raise AssertionError(f"{idx_file} is missing const SEARCH_INDEX")
        search_index = json.loads(search_match.group(1))
        if len(search_index) != expected_total:
            raise AssertionError(f"{idx_file} SEARCH_INDEX count {len(search_index)} != {expected_total}")
        for fn, _lbl, slide_num, _title, _kw in search_index:
            if fn not in EXPECTED_SLIDES or not (1 <= slide_num <= EXPECTED_SLIDES[fn]):
                raise AssertionError(f"Invalid {idx_file} SEARCH_INDEX target: {fn}#{slide_num}")
    print(f"SEARCH_INDEX: {expected_total}/{expected_total} slide entries verified (index.html + all.html)")

    missing = sorted(rel for rel in all_paths if not (args.repo / rel).exists())
    if missing:
        raise AssertionError(f"Missing paths under {args.repo}: {missing}")
    print(f"Repo paths verified ({args.repo}): {len(all_paths)} unique paths, missing=[]")
    if args.check_render:
        check_render_chrome(slides_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
