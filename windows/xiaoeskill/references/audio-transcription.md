# Windows audio fallback

Use this route only after local-file, official-export, page-asset, authorized
clear-HLS, and documented-API routes are unavailable and the operator accepts
real-time playback duration plus audio-output changes.

Select an explicitly approved local system-audio capture device (for example,
the Windows sound mixer or an installed virtual cable). Confirm the device
name and sample rate before recording. Do not capture microphone input unless
the operator separately approves it. Keep the recording outside the Obsidian
note folder, register the resulting local file with
`runtime/media_intake.py`, and continue through the normal hash, extraction,
ASR, and quality stages.

Never use this fallback to defeat playback restrictions, DRM, account checks,
or a course distribution rule. If the device is missing or playback is not
authorized, record `MEDIA_ACQUISITION_BLOCKED`.
