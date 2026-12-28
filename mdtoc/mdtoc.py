#!/usr/bin/env python3
"""mdtoc: minimal Markdown TOC generator and anchor checker. Stdlib only."""
import argparse
import re
import sys

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LINK_RE = re.compile(r"\[[^\]]*\]\(#([^)]*)\)")
FENCE_RE = re.compile(r"^(```|~~~)")


def anchor(heading):
    """GitHub-style anchor: strip markup, lowercase, spaces to dashes."""
    text = re.sub(r"[`*]", "", heading).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def _outside_fences(lines):
    """Yield (line_no, line) for lines outside fenced code blocks."""
    fence = None
    for i, line in enumerate(lines):
        m = FENCE_RE.match(line.strip())
        if m:
            fence = None if fence else m.group(1)
            continue
        if not fence:
            yield i, line


def headings(lines):
    """Yield (level, text) for ATX headings outside code fences."""
    for _, line in _outside_fences(lines):
        m = HEADING_RE.match(line)
        if m:
            yield len(m.group(1)), m.group(2)


def make_toc(lines):
    """Build a Markdown table of contents with anchor links."""
    return "\n".join(
        "{}- [{}]({})".format("  " * (level - 1), text, "#" + anchor(text))
        for level, text in headings(lines)
    )


def broken_anchors(lines):
    """Return [(anchor, line_no)] for in-page links with no heading match."""
    anchors = {anchor(text) for _, text in headings(lines)}
    broken = []
    for i, line in _outside_fences(lines):
        for ref in LINK_RE.findall(line):
            if ref not in anchors:
                broken.append((ref, i + 1))
    return broken


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", metavar="FILE", help="Markdown files")
    parser.add_argument("--check", action="store_true",
                        help="verify in-page links instead of printing a TOC")
    args = parser.parse_args(argv)
    bad = 0
    for path in args.files:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        if args.check:
            for ref, no in broken_anchors(lines):
                print("{}:{}: broken anchor #{}".format(path, no, ref),
                      file=sys.stderr)
                bad += 1
        else:
            toc = make_toc(lines)
            print(toc if toc else "{}: no headings".format(path))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
