"""Put a day's video into the Drive folder again as a fresh file, so the Zap picks it up (for a run the Zap missed)."""
import json
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from upload import API, drive_folder, token  # noqa: E402

h = {"Authorization": f"Bearer {token()}"}
folder = drive_folder(h)
for day in sys.argv[1:]:
    d = Path("published") / f"day-{int(day):03d}"
    if (d / "youtube.json").exists():
        print(f"day {day}: already on YouTube, skipped"); continue
    meta = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
    old = json.loads((d / "drive.json").read_text())["file_id"]
    r = requests.post(f"{API}/drive/v3/files/{old}/copy", headers=h, timeout=120,
                      json={"name": meta["title"], "parents": [folder], "description": meta["description"]})
    r.raise_for_status()
    new = r.json()["id"]
    requests.delete(f"{API}/drive/v3/files/{old}", headers=h, timeout=60)
    (d / "drive.json").write_text(json.dumps({"file_id": new}))
    print(f"day {day}: fresh copy in Drive for the Zap: {new}")
