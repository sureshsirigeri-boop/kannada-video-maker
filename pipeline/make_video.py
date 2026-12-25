"""Build one day's video: voiceover -> backgrounds -> captions -> mp4 + thumbnail + metadata.

python pipeline/make_video.py --day 2 [--tts espeak|indicf5] [--out out/]
python pipeline/make_video.py --date 2026-12-14   (picks the day whose publish_date matches)
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tts  # noqa: E402
import visuals as V  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent

DISCLAIMER = (ROOT / "content/disclaimer.txt")
CHANNEL_TAGS = ["kannada trading", "trading in kannada", "share market kannada", "stock market kannada",
                "learn trading kannada", "100 days of trading", "kannada finance"]


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *map(str, args)], check=True)


def find_day(day=None, date=None):
    for p in sorted((ROOT / "content").glob("day-*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if (day and d["day"] == day) or (date and d.get("publish_date") == date):
            return d
    return None


def tags_for(d):
    tags, total = [], 0
    for t in d["tags"] + CHANNEL_TAGS:
        if t.lower() in (x.lower() for x in tags):
            continue
        cost = len(t) + 2 + (2 if " " in t else 0)  # YouTube counts quotes around multi-word tags
        if total + cost > 480:
            break
        tags.append(t)
        total += cost
    return tags


def segment_clip(i, seg, dur, W, H, short, work, day):
    out = work / f"seg{i:03d}.mp4"
    fps = 30
    clip = V.pexels_clip(seg.get("broll_query", "stock market"), short, ROOT / ".cache/pexels")
    if clip:
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
              f"eq=brightness=-0.12:saturation=0.8,fps={fps}")
        ff("-stream_loop", "-1", "-i", clip, "-t", f"{dur:.3f}", "-vf", vf, "-an",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-pix_fmt", "yuv420p", out)
    else:
        bw, bh = int(W * 1.25), int(H * 1.25)
        img = work / f"bg{i:03d}.png"
        V.candle_chart(bw, bh, seed=day * 1000 + i, trend=0.25 if i % 3 else -0.1).save(img)
        # slow pan across the chart
        vf = (f"crop={W}:{H}:x='({bw}-{W})*t/{dur:.3f}':y='({bh}-{H})*(0.5+0.5*sin(t/3))/1',"
              f"fps={fps},format=yuv420p")
        ff("-loop", "1", "-i", img, "-t", f"{dur:.3f}", "-vf", vf, "-an",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-tune", "stillimage", out)
    return out


def build(d, tts_backend, out_root: Path, parts_dir: Path = None):
    t0 = time.time()
    short = d["format"] == "short"
    W, H = (1080, 1920) if short else (1920, 1080)
    slug = f"day-{d['day']:03d}"
    out = out_root / slug
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)

    print(f"[{slug}] voiceover with {tts_backend}…", flush=True)
    voice, cues, spans = tts.synthesize(d["segments"], work, tts_backend, ROOT / "voice", parts_dir)
    total = spans[-1][1] + 0.6
    print(f"[{slug}] voice done: {total:.1f}s of audio in {time.time() - t0:.0f}s", flush=True)

    headings = [(spans[i][0], min(spans[i][0] + 4.5, spans[i][1]), s["on_screen"])
                for i, s in enumerate(d["segments"]) if s.get("on_screen")]
    if short:  # Shorts: hook text stays up for the first paragraph
        headings.insert(0, (0, spans[0][1], d["thumbnail_text"]))
    caps = V.caption_cues(cues, short)
    V.write_srt(caps, out / "captions.kn.srt")
    V.write_ass(caps, headings, work / "captions.ass", W, H, short, d["day"])

    print(f"[{slug}] backgrounds…", flush=True)
    clips = []
    for i, seg in enumerate(d["segments"]):
        s, e = spans[i]
        if i == len(spans) - 1:
            e = total
        clips.append(segment_clip(i, seg, e - s, W, H, short, work, d["day"]))
    (work / "list.txt").write_text("".join(f"file '{c.name}'\n" for c in clips))
    ff("-f", "concat", "-safe", "0", "-i", work / "list.txt", "-c", "copy", work / "bg.mp4")

    print(f"[{slug}] final render…", flush=True)
    video = out / f"{slug}.mp4"
    ass = str(work / "captions.ass").replace(":", r"\:")
    ff("-i", work / "bg.mp4", "-i", voice,
       "-vf", f"ass='{ass}':fontsdir='{V.FONTS_DIR}':shaping=complex",
       "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-shortest", "-movflags", "+faststart", video)

    V.thumbnail(d["thumbnail_text"], d["day"], out / "thumbnail.jpg", seed=d["day"])
    desc = d["description"].strip() + "\n\n" + DISCLAIMER.read_text(encoding="utf-8").strip()
    meta = {"day": d["day"], "title": d["title"][:100], "description": desc[:5000], "tags": tags_for(d),
            "format": d["format"], "publish_date": d.get("publish_date"), "duration_s": round(total, 1),
            "video": video.name, "thumbnail": "thumbnail.jpg", "captions": "captions.kn.srt"}
    V.save_json(meta, out / "metadata.json")
    print(f"[{slug}] done in {time.time() - t0:.0f}s -> {video} ({video.stat().st_size / 1e6:.1f} MB)")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", type=int)
    ap.add_argument("--date", help="YYYY-MM-DD publish date; default tomorrow (IST)")
    ap.add_argument("--tts", default="indicf5", choices=["indicf5", "espeak"])
    ap.add_argument("--out", default=str(ROOT / "out"))
    ap.add_argument("--parts", help="folder of para-NNN.wav made by the parallel voice jobs")
    a = ap.parse_args()
    if not a.day and not a.date:
        ist_now = dt.datetime.utcnow() + dt.timedelta(hours=5, minutes=30)
        a.date = (ist_now.date() + dt.timedelta(days=1)).isoformat()
    d = find_day(a.day, a.date)
    if not d:
        print(f"No script found for day={a.day} date={a.date}. Add content/day-NNN.json.")
        sys.exit(2)
    build(d, a.tts, Path(a.out), Path(a.parts) if a.parts else None)


if __name__ == "__main__":
    main()
