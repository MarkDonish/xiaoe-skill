# Offline-first acquisition

Register exactly one replay before processing a column. Save only visible
metadata (title, publish time, duration, lecturer, source URL, course ID, and
replay ID) in the configured job directory. Use `information missing` when a
field was not visible; do not infer it.

Apply the routes in `acquisition-boundary.md` in order. Do not start a
real-time capture merely because it is convenient. A column is not batch-ready
until one replay reaches `COMPLETE`.

For page-asset export, pass a local bundle containing the selected video to
`runtime/media_intake.py page-assets`. The helper accepts exactly one video,
keeps it inside the bundle, records a hash, and never logs the asset URL.

For authorized same-session HLS, keep the raw browser inventory in the browser
runtime. Use `runtime/browser_hls_bridge.mjs` or the bounded browser adapter to
pass the one observed manifest to `runtime/authorized_hls_acquire.py` over
stdin. The downloader requires the job's authorization receipt and fails
closed for encryption, DRM, live/non-VOD playlists, unsafe redirects, or a
duration mismatch.

If acquisition cannot proceed, leave metadata and a `MEDIA_ACQUISITION_BLOCKED`
or `NEEDS_USER_ACTION` state. Never fabricate media or transcript content.
