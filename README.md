# Kannada trading channel: daily video pipeline

Every day at 6:00 PM IST, GitHub Actions builds TOMORROW's video and uploads it to YouTube as **private**.
Suri makes each one public.

1. `content/day-NNN.json`: script, title, description, tags, thumbnail text (written a week ahead by Claude)
2. `pipeline/tts.py`: Kannada voiceover in Suri's cloned voice (AI4Bharat IndicF5, CPU), one paragraph per call, paragraphs split over up to 16 parallel jobs
3. `pipeline/visuals.py`: chart backgrounds or free Pexels clips, Kannada captions, thumbnail
4. `pipeline/make_video.py`: puts it together -> `out/day-NNN/` (mp4, thumbnail.jpg, captions.kn.srt, metadata.json)
5. `pipeline/upload.py`: YouTube API (private) or Google Drive + Zapier

Switches (repo Settings > Secrets and variables > Actions > Variables):
- `PIPELINE_ENABLED` = `true` turns on the daily schedule
- `UPLOAD_VIA` = `drive` (default, Zapier uploads from a Drive folder) or `youtube` (direct API, after Google's audit)

Secrets: `VOICE_KEY` (unlocks the encrypted voice sample), `HF_TOKEN`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `PEXELS_API_KEY` (optional).
Voice: `voice/ref.wav.enc` (8-15 s of Suri speaking Kannada, encrypted; the plain file is never committed) and `voice/ref.txt` (its exact words).

Local test without the voice model: `python pipeline/make_video.py --day 2 --tts espeak`


This repo is public for the free faster machines. Nothing here contains the voice sample or an unpublished video in readable form: voice pieces and test videos are encrypted with `VOICE_KEY` before they are saved as run files.
