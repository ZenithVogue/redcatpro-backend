# Red Cat Pro Backend Changelog

- Added `/generate-ideas`, `/generate-script`, and `/order-visuals` with Gemini-backed behavior and deterministic local fallbacks.
- Added optional Gemini scene-beat/image generation while retaining placeholder images when the SDK/key/service is unavailable.
- Auto Studio probes generated audio first and derives scene count/distribution from actual audio duration.
- Extended `/generate` to accept repeated optional `visuals` while preserving legacy `visual` payloads.
- Added caption percentage `x/y` and legacy nested `position` support, including Myanmar-aware font selection, padding, timing, and title exclusion.
- Added Google OAuth login/callback endpoints with environment-only credentials, short-lived one-time CSRF state, profile fetch, configured redirect URI, and safe 503 behavior.
- Added pinned `httpx`, OAuth environment examples, and backend ignore rules.
- Judgment call: OAuth state is process-memory based for this single-instance/simple integration; production multi-instance deployment should move state to a shared store.
- Judgment call: Google callback returns a frontend redirect only when `FRONTEND_AUTH_SUCCESS_URL` is configured; otherwise it returns a safe JSON user payload for integration testing.

## 2026-12-19 — Studio overlay compatibility
- Added optional `logo_corner_radius` form support to `/generate` and `/generate-auto`, defaulting to zero for backward compatibility.
- Applied rounded alpha masks during logo composition when requested; existing watermark, caption, routing, and API contracts remain unchanged.
