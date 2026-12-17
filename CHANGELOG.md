# Backend changelog

## Changes and implementation decisions (15 items)

1. Added `speed` validation on both export routes and applied FFmpeg `atempo` to narration and optional BGM, preserving pitch; the adjusted narration duration is the timeline source and still images are never accelerated.
2. Kept `/generate`'s legacy `visual` upload and added optional repeated `visuals`; `visuals` takes precedence, is capped at ten, and is evenly timed with the final scene receiving the exact remainder.
3. Preserved legacy single-video `visual` inputs with their former loop/trim behavior; the new multi-visual path accepts validated images only.
4. Added robust caption parsing for arrays and `{items, global}`, while also accepting the current frontend's flat single-caption object for backward compatibility; global style is shallow-merged and explicitly disabled captions are omitted.
5. Rendered text/background/outline/padding to Pillow RGBA overlays, defaulting box padding to 12×6 px and skipping malformed items instead of failing an otherwise valid export.
6. Chose the bundled Noto Sans Myanmar Bold font for Burmese text; watermark font names are mapped case-insensitively to bundled assets when available, with a warning-once Pillow default-font fallback.
7. Implemented fixed 12 px edge margins and true centered anchoring for logo/watermark overlays, clamped oversized logos to the canvas, and enforced the required base < captions < logo < text-watermark layer order.
8. Kept idea titles UI-only: title-role/type/flag caption entries are filtered, and no title is accepted or painted by the backend export path.
9. Added media verification after encoding for nonempty MP4 plus finite, positive audio/video durations matching the sped-audio timeline within codec/frame tolerance.
10. Added `/generate-ideas` and `/generate-script` with JSON or form scalar parsing, output validation, bounded prompt inputs, and Burmese local fallbacks so AI-provider failure does not break the UI.
11. Made Gemini SDK import optional at service startup and read credentials only from `GEMINI_API_KEY`; missing configuration warns once and no exception/log includes the key.
12. Auto Studio now generates narration audio before selecting visuals, obtains actual sped-audio duration, requests 4–8 script scene beats and descriptive image prompts, and uses fixed style text/seed where supported; any AI image failure uses local placeholders.
13. Added `/order-visuals` accepting multipart images plus duration or audio, with Gemini visual ordering when available and stable upload-order/even-duration fallback; returned indices are zero-based.
14. Added `.env.example`, `.gitignore`, and pinned media/runtime dependencies including `google-genai`; the existing bundled font is retained rather than replacing a valid project asset.
15. Added optional `script` form input to `/generate-auto` so category mode can use the narration script the creator reviewed; if absent, the existing Gemini/local-category script path remains unchanged.

## Manual test checklist

- [ ] `GET /` and existing `/tts`, `/generate`, `/generate-auto` routes still respond; CORS preflight works.
- [ ] `/generate` and `/generate-auto`: speed 0.5 and 2.0 are accepted; values below/above range and non-finite values are rejected with 422.
- [ ] Compare speech at 1.5× and 0.75×: MP4 duration changes in the expected direction while voice pitch is not shifted; optional BGM follows the same atempo and loops/trims to narration length.
- [ ] `/generate` accepts one legacy `visual`; when both fields exist it uses `visuals`; uploads of 1 and 10 images export in order, evenly across actual sped audio; 11 images and invalid image bytes are rejected.
- [ ] Legacy single-video `visual` loops or trims to narration duration; still-image multi-visual timing ends exactly at audio duration.
- [ ] `/order-visuals` accepts multipart images with `audio_duration` or an audio upload, returns a complete zero-based permutation and duration hints, and falls back to upload order without a Gemini key; more than 10 is rejected.
- [ ] `/generate-ideas` accepts both JSON and form data, returns exactly 10 `{id,title,hook}` ideas, and returns the local list when Gemini is absent or fails.
- [ ] `/generate-script` accepts JSON/form, returns `{script}`, and falls back locally when Gemini is absent or fails.
- [ ] Auto Studio category mode uses Gemini script generation where configured; Auto Studio then synthesizes audio, uses actual sped-audio duration for scenes, attempts Gemini beats/prompts/images, and successfully exports with placeholder images when each AI stage fails.
- [ ] Auto Studio uses fixed visual-style guidance and a stable per-scene seed where supported; test provider behavior because image model access may vary by Google account/model availability.
- [ ] Burmese captions render with the bundled Noto font; inspect array and `{items,global}` styles, all requested color/outline/background/radius/padding/position controls, and correct start/end visibility.
- [ ] Entries marked `role: title`, `type: title`, or `is_title: true` never appear in the export; title text remains a frontend-only concern.
- [ ] Logo positions (four corners and center), 20–500 px width and opacity match expectation; watermark font/size/position/opacity/color render above the logo; verify centered overlays remain centered while size changes.
- [ ] Remove/rename a font asset in a disposable test copy and verify warning plus successful Pillow-default fallback; no ImageMagick is installed or invoked.
- [ ] Verify MP4 has video/audio streams and both durations match the speed-adjusted audio; induce malformed input and confirm the temporary `redcat-*` directory is cleaned.
- [ ] Run frontend integration checks separately: mode switching visibility; 60s default and duration options 60s/3m/5m/8m/10m/15m; custom category as content; Generate Ideas renders 10 items; script-generation fills textarea; Save Draft absent; preview ratios centered; caption padding controls update live; localStorage restore for duration/speed/padding/logos; AI image loading/fallback; no Auto Studio 10-image uploader; idea title absent from export; dark mode/mobile sidebar; no console errors or secrets in logs/repository.

## API key discoverability and mixed visual media

16. Added per-request Gemini-key activation support to the Auto Studio banner and shared frontend helper; saved keys continue to be sent automatically without re-entry.
17. Extended `/generate` multi-visual exports to accept images, videos, and GIFs, distributing each item evenly across the audio timeline while looping short videos or trimming longer ones to their slot.
18. Added `/visual-to-gif` using FFmpeg palette generation and palette application; conversion is limited to short clips and returns a cleaned-up GIF response.
19. Prefer looping the original video over GIF conversion because GIFs can be larger and lower quality; GIF conversion is offered only for short clips when explicitly requested.

## Multi-audio Dashboard support

20. Added backward-compatible multi-audio `/generate` support using repeated `audios` fields, ordered concatenation, per-segment `audio_overrides`, bulk volume, and pitch-preserving speed adjustment. Mixed audio formats are normalized to a common MP3 stream before concatenation; Auto Studio remains single-script/edge-TTS based.

## API provider keys and AssemblyAI

- Rebuilt the frontend API Keys page from a shared provider configuration with independent visible key inputs, status, show/hide controls, save/test/clear actions, purpose badges, and official help links for Google Gemini and AssemblyAI.
- Stored both optional provider keys together in `redcat.apiKeys` without overwriting the other provider; saved keys are masked to the final four characters in the UI and automatically attached to matching requests.
- Added AssemblyAI key resolution from request field, `X-AssemblyAI-Key`, or `ASSEMBLYAI_API_KEY`, provider-aware verification, and `/transcribe-audio` with a safe `no_key` skip response.

## Payment receipt submission

- Added `POST /submit-payment-receipt` for KPay/WavePay receipt review submissions.
- Added image type and 10 MB validation, safe timestamped storage under `RECEIPTS_DIR`, pending status responses, and non-sensitive logging.
- Added receipt storage ignore rules and merchant QR asset documentation.


## Gemini key verification hardening

- Bounded request-supplied Gemini API keys to 512 characters and retained request-key-over-environment-key precedence for supported AI endpoints, with local fallbacks when no key is available.
- Replaced billable content-generation verification with a read-only Gemini models-list GET; the key is sent only in `x-goog-api-key`, the request times out after 8 seconds, and redirects are disabled to prevent credential forwarding.
- Emit one informational startup notice when `GEMINI_API_KEY` is not configured; key values are not logged or returned in verification errors.

### Verification regression checklist

- [ ] Request Gemini key overrides the environment key; an absent/empty request key falls back to the environment key, then local behavior.
- [ ] Overlong request keys are rejected/bounded and no key appears in logs, URLs, or response bodies.
- [ ] Mocked Gemini models-list success returns `{ok: true}`; 400/401/403, 429, and network failures return safe, non-secret reasons.
- [ ] Verification uses `x-goog-api-key`, an 8-second timeout, and does not follow redirects or invoke content generation.
- [ ] Provider-aware AssemblyAI verification/transcription and all existing API routes remain available.
