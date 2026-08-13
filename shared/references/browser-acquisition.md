# Browser acquisition

Use one already-open replay tab in a browser where the operator has signed in.
Read only the visible title, date, body text, replay ID, and a small video
state (`readyState`, `duration`, `paused`, `currentTime`). Exclude comments,
chat, unrelated lessons, page chrome, and full DOM snapshots.

If the page needs sign-in, pause and ask the operator to sign in in the
browser. Never request credentials in chat and never inspect browser storage.

`pageAssets` proves only that the browser returned an asset inventory; it does
not prove that media export is authorized. A video count of zero or a segmented,
encrypted, DRM-protected, or inaccessible asset is a route blocker.

For a same-session HLS bridge, select exactly one observed clear manifest after
explicit offline-backup confirmation. Keep the raw inventory in browser memory
and return only sanitized counts/status to the controller. Do not use browser
automation to bypass purchase checks, anti-bot checks, login, DRM, or playback
restrictions.
