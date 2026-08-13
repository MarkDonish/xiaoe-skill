# Authorized clear-HLS acquisition

This route is for a single clear, finite VOD replay that is already playable
in the operator's authenticated browser. It is personal offline backup only;
the state receipt must say `confirmed: true`,
`scope: personal_offline_backup`, and `distribution: prohibited`.

The browser bridge may classify the observed inventory and select one `.m3u8`
candidate, but it must not print or persist the URL. It forwards a small JSON
request over stdin to `authorized_hls_acquire.py`; the URL is never an argv or
environment value. The downloader validates HTTPS, DNS results, redirects,
playlist size, VOD termination, segment count, segment size, and total size.

The downloader rejects encrypted playlists and key/license tags, private or
reserved hosts, missing `#EXT-X-ENDLIST`, mixed/unsupported media types, and
playlist changes during resume. It writes only sanitized counts, hashes,
durations, and status fields to job state. It does not store cookies, headers,
tokens, keys, licenses, signed URLs, or response bodies.

After download, `offline_pipeline.py extract-audio` probes the media and checks
the local duration against the playlist receipt. A mismatch moves the job to
`NEEDS_USER_ACTION`; it never silently continues.
