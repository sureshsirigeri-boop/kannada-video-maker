"""Check the Google sign-in without printing any secret: which channel it reaches, and create the Drive folder."""
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(__file__))
import upload  # noqa: E402

for name in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN"):
    print(f"{name}: {'set' if os.environ.get(name) else 'MISSING'}")
if not all(os.environ.get(n) for n in ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET", "GOOGLE_REFRESH_TOKEN")):
    sys.exit("One or more Google secrets are missing")
r = requests.post("https://oauth2.googleapis.com/token", data={
    "client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
    "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"], "grant_type": "refresh_token"}, timeout=30)
if r.status_code != 200:
    sys.exit(f"Google sign-in failed: {r.status_code} {r.json().get('error')} {r.json().get('error_description', '')}")
tok = r.json()
print("Signed in. Scopes granted:", tok.get("scope"))
h = {"Authorization": f"Bearer {tok['access_token']}"}
ch = requests.get(f"{upload.API}/youtube/v3/channels", params={"part": "snippet", "mine": "true"}, headers=h, timeout=30)
items = ch.json().get("items", []) if ch.ok else []
print("YouTube channel:", items[0]["snippet"]["title"] if items else f"NONE ({ch.status_code} {ch.text[:200]})")
if "drive.file" in (tok.get("scope") or ""):
    print("Drive folder id:", upload.drive_folder(h))
else:
    print("Drive scope NOT granted")

# latest uploads and whether YouTube has locked any of them
up = requests.get(f"{upload.API}/youtube/v3/channels", params={"part": "contentDetails", "mine": "true"}, headers=h, timeout=30).json()
pl = up["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
items = requests.get(f"{upload.API}/youtube/v3/playlistItems", params={"part": "contentDetails", "playlistId": pl, "maxResults": 3}, headers=h, timeout=30).json().get("items", [])
ids = ",".join(i["contentDetails"]["videoId"] for i in items)
if ids:
    vids = requests.get(f"{upload.API}/youtube/v3/videos", params={"part": "snippet,status", "id": ids}, headers=h, timeout=30).json().get("items", [])
    for v in vids:
        st = v["status"]
        print("Upload:", v["id"], "|", v["snippet"]["title"][:50], "|", st.get("privacyStatus"), "|", st.get("uploadStatus"), "|", st.get("rejectionReason", st.get("failureReason", "")))
