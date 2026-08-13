# Post-install customization checklist

The package is intentionally generic. Before the first real replay, the
recipient must make every choice below on the target machine. Nothing in this
file is a credential request, and no choice should be committed back to the
public repository.

## 1. Install location and package copy

- Choose the controller's skill root and copy exactly one platform folder:
  `macos/xiaoeskill` or `windows/xiaoeskill`.
- Keep `SKILL.md`, `runtime/`, `references/`, and `agents/openai.yaml` together.
- Do not copy a personal skill directory, browser profile, cache, or job tree
  into the repository.

## 2. Data and job paths

- Set `XIAOESKILL_DATA_DIR` to a private local data directory.
- Set `XIAOESKILL_JOBS_DIR` to a child directory used for resumable jobs.
- Ensure the jobs directory is writable, not a symlink, and not a shared/public
  sync folder. The HLS downloader rejects jobs outside this root.
- Keep media, ASR logs, raw transcripts, and state receipts out of Git.

## 3. Local tools and models

- Choose the Python 3.10+ command (`python3` on macOS or `py -3` on Windows)
  and set `XIAOESKILL_PYTHON` only if the browser bridge needs a non-default
  command.
- Install `ffmpeg` and `ffprobe`, then set `XIAOESKILL_FFMPEG` and
  `XIAOESKILL_FFPROBE` if they are not on `PATH`.
- Install a local `whisper.cpp` CLI and a model licensed for your use. Set
  `XIAOESKILL_WHISPER_CLI` and `XIAOESKILL_WHISPER_MODEL`; do not add either
  binary/model to this repository.
- Keep the default bundled `chunk_whisper_json.py` unless a reviewed local
  replacement is intentionally selected with `XIAOESKILL_CHUNKER`.
- Verify tools with version commands before starting a job; record only tool
  names/versions, never credentials or environment dumps.

## 4. Browser choice

- Choose the controller/browser integration that can show the operator's own
  authorized replay tab. Set `XIAOESKILL_BROWSER_CDP_URL` only to the explicit
  endpoint supplied by that integration.
- Select one exact replay tab by visible URL or replay ID. Never guess among
  tabs, reuse a cookie-less profile, export browser storage, or inspect hidden
  player data.
- HLS acquisition requires a new, explicit personal offline-backup
  confirmation for the job. The `distribution` value remains `prohibited`.
- If the bridge reports zero or multiple HLS candidates, encryption/DRM, a
  live playlist, or a duration mismatch, leave the job blocked and choose a
  legitimate route; do not loosen the checks.

## 5. Audio fallback choice

- Prefer a local media file, visible official export, page-asset export, clear
  authorized HLS, or documented owner API.
- Choose system-audio capture only as the final route and explicitly accept
  real-time duration and output-device impact.
- On macOS, choose and verify an approved system-audio device such as BlackHole
  2ch; read `macos/xiaoeskill/references/audio-transcription.md`.
- On Windows, choose and verify an approved Windows mixer or virtual-cable
  capture device; read `windows/xiaoeskill/references/audio-transcription.md`.
- Do not capture microphone input without separate approval. Never use capture
  to defeat DRM, login, purchase, anti-bot, or playback controls.

## 6. Obsidian destinations

- Choose an existing writable main vault and set `XIAOESKILL_OBSIDIAN_VAULT`.
- If a mirror is required, choose a separate writable mirror and set
  `XIAOESKILL_OBSIDIAN_MIRROR`; otherwise leave it unset and do not claim
  `MIRROR_VERIFIED`.
- Choose the course-library name only through the renderer's explicit
  `--library-name` option. Keep the reader-facing single note and detailed
  companion directory additive; do not delete older notes automatically.
- Verify hash parity with `validate_vault_mirror.py` before `COMPLETE`.

## 7. Privacy and retention

- Keep browser state, cookies, tokens, keys, signed URLs, media, transcripts,
  and private vault data on the local machine only.
- Do not paste full transcripts, ASR logs, or URLs into agent context or public
  issues. Return sanitized counts, status, hashes, durations, and artifact paths.
- Review and delete local job/media data according to your own retention
  policy. The package creates no scheduled tasks, daemons, watchdogs, or
  background workers.

## 8. License and third-party choices

- This repository is MIT-licensed. Confirm the licenses/terms for ffmpeg,
  whisper.cpp, model weights, browser integrations, audio devices, Obsidian,
  and the course content before use.
- Do not redistribute course media or derived notes unless the rights holder
  explicitly permits it. The built-in HLS authorization receipt intentionally
  records prohibited distribution.
