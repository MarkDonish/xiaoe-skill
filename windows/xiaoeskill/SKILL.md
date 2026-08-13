---
name: xiaoeskill
description: Process one authorized Xiaoetong replay into local transcript, bounded notes, and an operator-selected Obsidian vault on Windows.
permissions:
  - browser
  - file_read
  - file_write
  - network
  - shell
  - env
---

# xiaoeskill for Windows

Use this skill when the operator asks to process a Xiaoetong course/replay that
they can already access. The agent is a thin controller; browser discovery,
media state, local ASR, and publishing remain in bounded local files and
commands.

Read `references/offline-first-acquisition.md` before acquiring media and
`references/acquisition-boundary.md` before any browser or API action. The
route order is mandatory:

1. operator-provided local media;
2. visible official download/export;
3. authorized browser page-asset export;
4. one observed clear-HLS VOD after explicit personal offline-backup
   confirmation;
5. documented official API using an approved local secret mechanism;
6. normal playback plus an explicitly selected local audio device.

If routes 1–5 are unavailable, stop with `MEDIA_ACQUISITION_BLOCKED` and state
the missing capability. Do not jump to recording for convenience.

## Job and browser boundaries

Create a job with the bundled helper, after replacing the example IDs with the
visible course/replay IDs:

```powershell
py -3 runtime/init_job.py --job-dir "$env:XIAOESKILL_JOBS_DIR\<course>\<replay>"
```

Add `--confirm-offline-backup` only after the operator explicitly confirms
personal offline backup and prohibited redistribution. This writes a minimal
authorization receipt; it does not acquire media.

Use one exact visible replay tab. Read only visible metadata and a small video
state. Never inspect cookies, localStorage, sessionStorage, history, hidden
tokens, credentials, player internals, or DRM. Keep a raw page-asset inventory
and any observed manifest in browser memory. Return only counts and sanitized
status to the controller.

For the HLS route, read `references/authorized-hls-acquisition.md` and invoke
`runtime/browser_hls_bridge.mjs` or the local browser adapter. The bridge sends
exactly one observed manifest to `runtime/authorized_hls_acquire.py` over stdin;
the URL must never be an argument, environment value, log, state field, or
conversation output. The downloader rejects encryption, DRM, live playlists,
unsafe redirects, private destinations, and media mismatches.

## Local pipeline

Register an authorized local media file with:

```powershell
py -3 runtime/media_intake.py local --source <local-media> `
  --job-dir "$env:XIAOESKILL_JOBS_DIR\<course>\<replay>"
```

Then run the stages in order. Set `XIAOESKILL_FFMPEG`,
`XIAOESKILL_FFPROBE`, `XIAOESKILL_WHISPER_CLI`, and
`XIAOESKILL_WHISPER_MODEL` when executable/model locations are not on `PATH`.

```powershell
py -3 runtime/offline_pipeline.py extract-audio --job-dir <job>
py -3 runtime/offline_pipeline.py transcribe --job-dir <job> `
  --model "$env:XIAOESKILL_WHISPER_MODEL"
py -3 runtime/offline_pipeline.py quality-check --job-dir <job>
py -3 runtime/offline_pipeline.py chunk-transcript --job-dir <job>
py -3 runtime/assemble_chunk_summaries.py --job-dir <job>
```

The quality gate must pass before summaries or model work. Keep raw ASR
immutable and machine-generated until reviewed. Do not paste full transcripts
or verbose logs into the agent context.

## Obsidian publishing

Prepare metadata and bounded artifacts, then render only to paths explicitly
selected by the operator:

```powershell
py -3 runtime/render_obsidian_course.py `
  --vault-root "$env:XIAOESKILL_OBSIDIAN_VAULT" `
  --mirror-root "$env:XIAOESKILL_OBSIDIAN_MIRROR" `
  --metadata <job>\metadata.json `
  --transcript <job>\transcript\raw.md `
  --notes <job>\artifacts\02_直播笔记.md `
  --structure <job>\artifacts\03_内容梳理.md `
  --content-index <job>\artifacts\04_内容索引.md `
  --outline-preview <job>\artifacts\05_课程大纲预览.md `
  --personalized-review <job>\artifacts\06_核心价值与个人思考.md
py -3 runtime/validate_vault_mirror.py `
  --main "$env:XIAOESKILL_OBSIDIAN_VAULT" `
  --mirror "$env:XIAOESKILL_OBSIDIAN_MIRROR" `
  --relative "小鹅通课程库"
```

Only `MIRROR_VERIFIED` may advance to `COMPLETE`. If an Obsidian path or
personal context was not supplied, use `information missing`; do not invent
folders or personal claims.

## Safety and status

Use the explicit states in the references (`DISCOVERED`, `MEDIA_READY`,
`AUDIO_READY`, `TRANSCRIBED`, `QUALITY_PASSED`, `ARTIFACTS_READY`,
`MIRROR_VERIFIED`, `COMPLETE`, and the blocked/retry states). Never bypass
login, payment, anti-bot checks, DRM, or playback restrictions; never upload
media or transcripts without separate approval; never create scheduled tasks,
services, startup hooks, or background workers.

For the final real-time fallback, read `references/audio-transcription.md` and
obtain explicit approval for the selected system-audio device and recording
duration.
