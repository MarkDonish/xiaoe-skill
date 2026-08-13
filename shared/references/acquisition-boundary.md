# Acquisition boundary

This skill processes only a replay that the operator can already access. It is
not a login, scraping, paywall, DRM, or credential-recovery tool.

Allowed acquisition routes, in order:

1. A local audio/video file supplied by the operator.
2. A visible official download/export action in the authenticated account.
3. A browser-supported page-asset export that returns an authorized local
   artifact without exposing hidden URLs or bypassing player controls.
4. One clear, finite HLS replay observed in the same browser session, only
   after the operator confirms personal offline backup. The URL stays in
   browser memory and crosses the process boundary only through stdin.
5. A documented official API that the operator controls, using an approved
   local secret mechanism. Never put credentials in chat, files, or logs.
6. Normal playback plus an explicitly selected local audio capture device,
   when routes 1–5 are unavailable. The real-time duration and output-device
   impact must be accepted first.

Stop and record `MEDIA_ACQUISITION_BLOCKED` when none of these routes is
available. Never guess a media URL or ask the operator to export browser
cookies.

## Hard stops

- Do not inspect or export cookies, local storage, session storage, history,
  credentials, hidden tokens, player internals, or DRM material.
- Reject encrypted HLS, key/license requests, non-VOD playlists, private or
  reserved network destinations, missing duration, media mismatch, and a
  candidate count other than one.
- Never print, persist, or send a manifest URL, segment URL, key URL, token,
  cookie, response body, or signed URL to an agent conversation.
- Keep job state and media local. Do not upload media, transcripts, or notes
  without a separate explicit approval.
