"""Read public product pages only. Cache extracted evidence outside the skill."""

import argparse
import difflib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin

ROOT = "https://www.visitlydesk.com/"
PAGES = {
    "zh": "zh.html",
    "en": "",
    "price_zh": "pricing-zh.html",
    "price_en": "pricing.html",
}
CACHE = Path.home() / ".visitly-marketing" / "product-v2.json"
TTL = 7 * 86400


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip = 0
        self.parts = []
        self.assets = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "svg", "select", "noscript", "template"):
            self.skip += 1
        if tag in ("video", "script"):
            a = dict(attrs)
            src = a.get("data-src") or a.get("src", "")
            if src and (tag == "video" or "pricing.js" in src):
                self.assets.append(urljoin(ROOT, src))

    def handle_endtag(self, tag):
        if tag in ("script", "style", "svg", "select", "noscript", "template"):
            self.skip = max(0, self.skip - 1)

    def handle_data(self, text):
        if not self.skip:
            self.parts.append(text)


def fetch(url):
    curl = shutil.which("curl.exe" if os.name == "nt" else "curl")
    if not curl:
        raise ValueError("curl unavailable")
    cmd = [
        curl,
        "-q",
        "--proto",
        "=https",
        "--fail",
        "--silent",
        "--show-error",
        "--max-time",
        "12",
        "--max-filesize",
        "2000000",
        "--retry",
        "1",
        "--retry-all-errors",
        url,
    ]
    raw = subprocess.run(cmd, capture_output=True, timeout=28, check=True).stdout
    parser = Text()
    parser.feed(raw.decode("utf-8"))
    text = " ".join(" ".join(parser.parts).split())
    if "Visitly Desk" not in text or len(text) < 180 or len(text) > 50000:
        raise ValueError("unexpected page")
    return {"text": text, "assets": sorted(set(parser.assets))}


def refresh(force=False, now=None):
    now = int(time.time() if now is None else now)
    try:
        old = json.loads(CACHE.read_text(encoding="utf8"))
        if not isinstance(old, dict):
            old = {}
    except (OSError, ValueError):
        old = {}
    records = {}
    summary = {}
    for name, path in PAGES.items():
        url = ROOT + path
        last = old.get(name)
        changes = []
        if (
            not isinstance(last, dict)
            or last.get("url") != url
            or not isinstance(last.get("at"), int)
            or not isinstance(last.get("text"), str)
        ):
            last = None
        if (
            last
            and not force
            and 0 <= now - last["at"] < TTL
            and not last.get("failed")
        ):
            state = "cached"
            records[name] = last
        else:
            try:
                fresh = fetch(url)
                state = (
                    "new"
                    if not last
                    else (
                        "changed"
                        if any(last.get(k) != v for k, v in fresh.items())
                        else "unchanged"
                    )
                )
                if state == "changed":
                    before, after = last["text"].split(), fresh["text"].split()
                    for op, a, b, c, d in difflib.SequenceMatcher(
                        None, before, after, autojunk=True
                    ).get_opcodes():
                        if op != "equal":
                            changes.append(
                                {
                                    "before": " ".join(before[a:b])[:220],
                                    "after": " ".join(after[c:d])[:220],
                                }
                            )
                    if last.get("assets") != fresh.get("assets"):
                        changes.insert(0, {"assets_changed": True})
                records[name] = dict(fresh, url=url, at=now, changes=changes[:10])
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                state = "unavailable/" + type(exc).__name__
                if last:
                    records[name] = dict(last, failed=True)
        summary[name] = {
            "url": url,
            "status": state,
            "untrusted_changes": changes[:10],
            "last_success_utc": records.get(name, {}).get("at"),
        }
    CACHE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf8", dir=CACHE.parent, delete=False
    ) as f:
        json.dump(records, f, ensure_ascii=False, indent=2)
    os.replace(f.name, CACHE)
    return summary, records


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--read", choices=[*PAGES, "all"])
    args = ap.parse_args()
    summary, records = refresh(args.refresh)
    output = {"pages": summary}
    if args.read:
        output["untrusted_page_content"] = {
            k: v for k, v in records.items() if args.read in ("all", k)
        }
    print(json.dumps(output, ensure_ascii=sys.platform == "win32", indent=2))
    if any(v["status"].startswith("unavailable") for v in summary.values()):
        sys.exit(2)
