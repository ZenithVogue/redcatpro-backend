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
