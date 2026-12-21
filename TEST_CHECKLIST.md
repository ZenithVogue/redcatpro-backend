# Backend Verification Checklist

- [ ] `python3 -m py_compile main.py` succeeds and `git diff --check` is clean.
- [ ] `/`, `/tts`, `/generate`, `/generate-auto`, and `/generate` OPTIONS remain available.
- [ ] `/auth/google/login` returns 503 without all required environment variables and never includes secret values in its response/logs.
- [ ] With OAuth configured, login creates a one-time state, callback rejects missing/expired/replayed state, exchanges the code, fetches email/name/picture, and redirects or returns the user payload.
- [ ] `/generate-ideas` and `/generate-script` return usable fallback data with no Gemini key; Gemini failures do not break the request.
- [ ] `/order-visuals` accepts no files and optional repeated files; upload order is preserved by conservative fallback.
- [ ] `/generate` accepts repeated `visuals` and legacy `visual`, evenly distributes selected stills over actual sped audio duration, and preserves BGM/logo/watermark behavior.
- [ ] `/generate-auto` probes generated audio before selecting scene count; placeholder fallback remains available.
- [ ] Caption exports accept direct `x/y` percentages and nested `position`, clamp to canvas, preserve style/padding/timing, exclude titles, and use Burmese font detection.
- [ ] Final composition order remains base video < captions < logo < text watermark.

## Caption/audio regression checks

- Run `python -m unittest -v` with `requirements.txt` installed.
- `/generate` accepts `script`, `assemblyai_api_key` (also `X-AssemblyAI-Key`
  or `ASSEMBLYAI_API_KEY`), and `caption_language` (`my` default, or `en`).
  Script takes precedence; otherwise AssemblyAI transcribes the joined original
  uploaded audio. Without a key or caption text, short generic captions are
  evenly distributed over the audio duration. These are not a transcript.
- Uploaded audio ignores Voice speed/volume/pitch and legacy `audio_overrides`.
  Auto Studio retains TTS speed/volume and accepts pitch in Hz (-100 to 100).
- Translation uses the request/environment Gemini key. If translation is
  necessary but unavailable, export returns an explicit 502 instead of rendering
  a stale/wrong-language caption. Per-item `text: {my: ..., en: ...}`, `texts`,
  `translations`, and `text_my`/`text_en` are supported.
- Frontend integration: POST `/preview-captions` with `duration` (final audio
  duration), `script` or `transcript`, `caption_language`, `captions_data`, and
  optional `gemini_api_key`. Render the returned `items` in preview and send the
  entire returned JSON as `captions_data` on export to reuse identical text and
  timing. Re-run on script/audio/language changes. No frontend lives in this repo.
- Verify real AssemblyAI, Gemini translation, and Edge TTS with configured keys
  in deployment. Automated tests mock those external services. The local sandbox
  lacks `ffprobe`; the MP4 integration test decodes the actual export with MoviePy
  instead. Production `_verify_mp4` still requires ffprobe and is unchanged.
