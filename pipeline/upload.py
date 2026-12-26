"""Upload a finished day to YouTube (always PRIVATE), or hand it to Zapier through Google Drive.

Needs env: GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN
Optional:  DRIVE_FOLDER_ID (for --via drive; otherwise the folder is found or created by name)

  python pipeline/upload.py out/day-002 --via youtube   # direct API upload, private
  python pipeline/upload.py out/day-002 --via drive     # drop in Drive folder; a Zap uploads it as private
  python pipeline/upload.py out/day-002 --fixup         # find the Zap's upload and add tags, thumbnail, captions
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

API = "https://www.googleapis.com"


def token():
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": os.environ["GOOGLE_CLIENT_ID"],
        "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"],
        "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        sys.exit(f"Google sign-in failed ({r.status_code}): {r.text[:300]}")
    return r.json()["access_token"]


def resumable(url, headers, meta, path: Path, mime):
    h = {**headers, "Content-Type": "application/json; charset=UTF-8",
         "X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(path.stat().st_size)}
    r = requests.post(url, headers=h, data=json.dumps(meta), timeout=60)
    r.raise_for_status()
    loc = r.headers["Location"]
    for attempt in range(5):
        with path.open("rb") as f:
            r = requests.put(loc, headers={**headers, "Content-Type": mime}, data=f, timeout=3600)
        if r.status_code in (200, 201):
            return r.json()
        print(f"  upload attempt {attempt + 1} failed: {r.status_code} {r.text[:200]}")
        time.sleep(10 * (attempt + 1))
    sys.exit("Upload failed after 5 attempts")


def set_extras(h, vid, day_dir: Path, meta):
    # tags, language, category: videos.update
    snippet = {"title": meta["title"], "description": meta["description"], "tags": meta["tags"],
               "categoryId": "27", "defaultLanguage": "kn", "defaultAudioLanguage": "kn"}
    r = requests.put(f"{API}/youtube/v3/videos", params={"part": "snippet"}, headers=h,
                     json={"id": vid, "snippet": snippet}, timeout=60)
    print("  metadata:", r.status_code, "" if r.ok else r.text[:200])
    # keep it private; not made for kids; disclose the AI (cloned) voice as YouTube requires
    status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    r = requests.put(f"{API}/youtube/v3/videos", params={"part": "status"}, headers=h,
                     json={"id": vid, "status": status}, timeout=60)
    print("  status:", r.status_code, "" if r.ok else r.text[:200])
    thumb = day_dir / meta["thumbnail"]
    r = requests.post(f"{API}/upload/youtube/v3/thumbnails/set", params={"videoId": vid},
                      headers={**h, "Content-Type": "image/jpeg"}, data=thumb.read_bytes(), timeout=120)
    print("  thumbnail:", r.status_code, "" if r.ok else r.text[:200])
    srt = day_dir / meta["captions"]
    if not srt.exists():
        print("  captions: none saved for this day, skipped")
        return
    body = {"snippet": {"videoId": vid, "language": "kn", "name": "ಕನ್ನಡ", "isDraft": False}}
    files = {"metadata": ("m.json", json.dumps(body), "application/json; charset=UTF-8"),
             "media": ("c.srt", srt.read_bytes(), "application/octet-stream")}
    r = requests.post(f"{API}/upload/youtube/v3/captions", params={"part": "snippet", "uploadType": "multipart"},
                      headers=h, files=files, timeout=120)
    print("  captions:", r.status_code, "" if r.ok else r.text[:200])


def via_youtube(day_dir: Path, meta, h):
    body = {"snippet": {"title": meta["title"], "description": meta["description"], "tags": meta["tags"],
                        "categoryId": "27", "defaultLanguage": "kn", "defaultAudioLanguage": "kn"},
            "status": {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
                       "containsSyntheticMedia": True}}
    res = resumable(f"{API}/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                    h, body, day_dir / meta["video"], "video/mp4")
    vid = res["id"]
    print(f"  uploaded as PRIVATE: https://youtu.be/{vid}")
    set_extras(h, vid, day_dir, meta)
    return vid


FOLDER_NAME = "Kannada videos for YouTube"


def drive_folder(h):
    """The Zap watches this folder. The app creates it itself (drive.file scope only sees its own files)."""
    if os.environ.get("DRIVE_FOLDER_ID"):
        return os.environ["DRIVE_FOLDER_ID"]
    q = f"name = '{FOLDER_NAME}' and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
    r = requests.get(f"{API}/drive/v3/files", params={"q": q, "fields": "files(id)"}, headers=h, timeout=30)
    r.raise_for_status()
    if r.json()["files"]:
        return r.json()["files"][0]["id"]
    r = requests.post(f"{API}/drive/v3/files", headers=h, timeout=30,
                      json={"name": FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"})
    r.raise_for_status()
    print(f"  created Drive folder '{FOLDER_NAME}'")
    return r.json()["id"]


def via_drive(day_dir: Path, meta, h):
    folder = drive_folder(h)
    body = {"name": meta["title"], "parents": [folder], "description": meta["description"],
            "appProperties": {"day": str(meta["day"])}}
    res = resumable(f"{API}/upload/drive/v3/files?uploadType=resumable", h, body,
                    day_dir / meta["video"], "video/mp4")
    print(f"  in Drive for the Zap: {res['id']}")
    return res["id"]


def fixup(day_dir: Path, meta, h):
    """Find the private upload the Zap made (by title) and add what Zapier can't: tags, thumbnail, captions."""
    ch = requests.get(f"{API}/youtube/v3/channels", params={"part": "contentDetails", "mine": "true"},
                      headers=h, timeout=30).json()
    uploads = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    items = requests.get(f"{API}/youtube/v3/playlistItems",
                         params={"part": "snippet", "playlistId": uploads, "maxResults": 15},
                         headers=h, timeout=30).json().get("items", [])
    for it in items:
        if it["snippet"]["title"].strip() == meta["title"].strip():
            vid = it["snippet"]["resourceId"]["videoId"]
            print(f"  found the Zap's upload: https://youtu.be/{vid}")
            set_extras(h, vid, day_dir, meta)
            return vid
    print("  not on YouTube yet (the Zap may still be running); will retry next run")
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("day_dir")
    ap.add_argument("--via", choices=["youtube", "drive"], default="youtube")
    ap.add_argument("--fixup", action="store_true")
    a = ap.parse_args()
    d = Path(a.day_dir)
    meta = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
    h = {"Authorization": f"Bearer {token()}"}
    if a.fixup:
        vid = fixup(d, meta, h)
    elif a.via == "drive":
        (d / "drive.json").write_text(json.dumps({"file_id": via_drive(d, meta, h)}))
        return
    else:
        vid = via_youtube(d, meta, h)
    if vid:
        (d / "youtube.json").write_text(json.dumps({"video_id": vid, "url": f"https://youtu.be/{vid}",
                                                    "privacy": "private"}))


if __name__ == "__main__":
    main()
