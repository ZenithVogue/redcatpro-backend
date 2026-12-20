# Render Free-Tier Crash/Timeout Diagnosis

The original `/generate` path retained every source, fitted, and segment MoviePy clip until the final encode. It also created full-canvas RGBA caption and watermark overlays and reopened the completed MP4 through `VideoFileClip` for verification. On Render's 512 MB worker, that combination can create memory spikes; the retained clip graph and final MoviePy verification were the most likely causes of worker restarts/502 responses. The request also had no duration guard, so longer exports could exceed the approximately 100-second request window.

The optimized path renders visuals one at a time to disk-backed 24 fps MP4 segments, closes each clip immediately, joins the segments with ffmpeg using one thread, frees Pillow objects after saving, and validates the final file with `ffprobe` instead of MoviePy. It adds phase timing logs, a 180-second safety guard, `/health`, JSON 500 handling, and response-safe temporary-directory cleanup.

## Manual smoke test

- Input: generated 15-second WAV, one PNG image, no captions, logo, or watermark.
- Result: `POST /generate` returned HTTP 200.
- Observed total request time: approximately 7.11 seconds.
- Dominant observed phase: final `write_videofile`, approximately 3.91 seconds.
- MP4 validation: video stream 15.000 seconds, audio stream 15.000 seconds, format duration 15.000 seconds.
