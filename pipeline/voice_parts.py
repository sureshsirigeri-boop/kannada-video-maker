"""One parallel voice job: voices paragraphs shard, shard+of, shard+2*of, ... of one day's script."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import make_video  # noqa: E402
import tts  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--day", type=int, required=True)
ap.add_argument("--shard", type=int, required=True)
ap.add_argument("--of", type=int, required=True)
ap.add_argument("--out", default="parts")
a = ap.parse_args()
d = make_video.find_day(a.day)
idx = list(range(a.shard, len(d["segments"]), a.of))
print(f"day {a.day}: paragraphs {idx} of {len(d['segments'])}", flush=True)
tts.make_parts(d["segments"], idx, Path(a.out), make_video.ROOT / "voice")
