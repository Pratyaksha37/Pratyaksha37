#!/usr/bin/env python3
"""Add a brand logo for a skill chip.

usage: python scripts/add_icon.py "Kubernetes" kubernetes
       (name must match the skill text in termcard.config.json; slug is the simple-icons slug)
Fetches the icon from simple-icons (https://simpleicons.org) and stores its path in scripts/icons.json.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path

ICONS = Path(__file__).with_name("icons.json")


def extract_path(svg: str) -> str:
    m = re.search(r'<path[^>]*\sd="([^"]+)"', svg)
    if not m:
        raise SystemExit("no <path> found in that icon")
    return m.group(1)


def main():
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    name, slug = sys.argv[1], sys.argv[2].lower()
    url = f"https://cdn.jsdelivr.net/npm/simple-icons/icons/{slug}.svg"
    try:
        svg = urllib.request.urlopen(url, timeout=20).read().decode()
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"could not fetch {url}: {e}\nCheck the slug on https://simpleicons.org")
    icons = json.loads(ICONS.read_text())
    icons[name] = extract_path(svg)
    ICONS.write_text(json.dumps(icons))
    print(f"added logo for {name!r}")


if __name__ == "__main__":
    main()
