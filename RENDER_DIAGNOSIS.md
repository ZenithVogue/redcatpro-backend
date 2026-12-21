# Render Free-Tier Crash/Timeout Diagnosis

Render logs confirmed the immediate timeout bottleneck: `write_videofile` took 315.69 seconds, followed by 8.30 seconds of verification, for a 377.30-second request that ended as HTTP 502. The original `/generate` path also retained every source, fitted, and segment MoviePy clip until the final encode and reopened the completed MP4 through `VideoFileClip`. On Render's 512 MB worker, that combination could create memory spikes; the slow final MoviePy encode was the confirmed timeout cause.

The optimized path renders visuals one at a time to disk-backed segments, closes each clip immediately, joins the segments with ffmpeg using one thread, creates small Pillow overlay PNGs, and performs the final video/audio composition in one ffmpeg command. The final encode uses 960×540 for 16:9, 540×960 for 9:16, 540×540 for 1:1, 20 fps, `ultrafast`, CRF 28, AAC 96k, and `+faststart`. It validates the final file with `ffprobe` instead of MoviePy and adds phase timing logs, an 80-second warning, a 180-second safety guard, `/health`, JSON 500 handling, and response-safe temporary-directory cleanup.

## Manual smoke test

- Input: generated 15-second WAV, one PNG image, no captions, logo, or watermark.
- Result: `POST /generate` returned HTTP 200.
- Observed total request time: approximately 7.11 seconds.
- Dominant observed phase: final `write_videofile`, approximately 3.91 seconds.
- MP4 validation: video stream 15.000 seconds, audio stream 15.000 seconds, format duration 15.000 seconds.

The new required 60-second test used one image, one caption, and one logo. It returned HTTP 200 in approximately 8.41 seconds; the ffmpeg final encode took 2.53 seconds. The resulting video and audio streams were both exactly 60.000 seconds. Auto Studio's shared renderer also produced a valid 60.000-second MP4, with an ffmpeg encode time of approximately 2.48 seconds.
