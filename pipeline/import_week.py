"""Turn a week's script doc (exported as plain text) into content/day-NNN.json files.

Usage: python pipeline/import_week.py week1.md --first-day 1 --start-date 2026-12-13
The doc format is the one used in the Week 1 doc: "## Day N · ..." sections with
Title:, Thumbnail text:, Description:, Tags:, then "Voiceover:" lines, optionally
preceded by "[m:ss Section] Visual: ... Caption: "..."" cue lines.
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")


def english_keywords(visual: str) -> str:
    """A short stock-footage search query from an English visual cue."""
    v = re.sub(r"Caption:.*", "", visual)
    v = re.sub(r"vertical 9:16\.?", "", v, flags=re.I)
    v = re.sub(r"[^A-Za-z ,]", " ", v)
    words = [w for w in re.split(r"[ ,]+", v.lower()) if len(w) > 3 and w not in {
        "then", "with", "each", "into", "from", "them", "they", "that", "this", "slow",
        "simple", "appear", "appears", "line", "lines", "caption", "visual", "big", "centred"}]
    return " ".join(words[:4]) or "stock market chart"


def parse(text: str):
    days = re.split(r"\n(?=## Day \d+)", text)
    out = []
    for block in days:
        m = re.match(r"## Day (\d+) · (.+)", block)
        if not m:
            continue
        num = int(m.group(1))
        header = m.group(2)
        fmt = "short" if "(Short)" in header else "long"
        title = re.search(r"^Title: (.+)$", block, re.M).group(1).strip()
        thumb = re.search(r"^Thumbnail(?: / first-frame)? text: (.+)$", block, re.M).group(1)
        thumb = EMOJI.sub("", thumb).strip()
        desc = re.search(r"^Description:\n(.*?)\n\(Add", block, re.S | re.M).group(1).strip()
        tags = [t.strip() for t in re.search(r"^Tags: (.+)$", block, re.M).group(1).split(",")]
        segments = []
        section, caption, visual = "", "", ""
        for line in block.split("\n"):
            line = line.strip()
            cue = re.match(r"^\[(\d+:\d+) ([^\]]+)\]\s*Visual:\s*(.*)$", line)
            if cue:
                section = cue.group(2)
                visual = cue.group(3)
                cm = re.search(r"Caption: \"([^\"]+)\"", visual)
                caption = EMOJI.sub("", cm.group(1)).strip() if cm else ""
                continue
            if line.startswith("Visual:"):
                visual = line[len("Visual:"):].strip()
                continue
            if line.startswith("Voiceover:") and "[" not in line:
                segments.append({
                    "text": line[len("Voiceover:"):].strip(),
                    "section": section,
                    "on_screen": caption,
                    "broll_query": english_keywords(visual),
                })
                caption = ""  # show the section caption on its first paragraph only
        out.append({"day": num, "format": fmt, "title": title, "thumbnail_text": thumb,
                    "description": desc, "tags": tags, "segments": segments})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("doc")
    ap.add_argument("--start-date", default="2026-12-13", help="date of Day 1")
    ap.add_argument("--out", default="content")
    a = ap.parse_args()
    start = dt.date.fromisoformat(a.start_date)
    for d in parse(Path(a.doc).read_text(encoding="utf-8")):
        d["publish_date"] = (start + dt.timedelta(days=d["day"] - 1)).isoformat()
        p = Path(a.out) / f"day-{d['day']:03d}.json"
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        print(p, d["format"], len(d["segments"]), "paragraphs")


if __name__ == "__main__":
    main()
