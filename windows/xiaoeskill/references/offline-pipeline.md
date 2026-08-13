# Offline pipeline

The runtime starts only after an authorized local media file exists. It never
opens a browser, reads session data, or contacts an inference API.

From a job directory below `XIAOESKILL_JOBS_DIR` (or the default data root),
run these stages in order:

```text
python runtime/offline_pipeline.py extract-audio --job-dir <job>
python runtime/offline_pipeline.py transcribe --job-dir <job> --model <model>
python runtime/offline_pipeline.py quality-check --job-dir <job>
python runtime/offline_pipeline.py chunk-transcript --job-dir <job>
```

Use local `ffmpeg`/`ffprobe` and a local `whisper.cpp` CLI/model. The model
path, executable paths, data root, jobs root, and chunker are all configurable
with command-line flags or environment variables; no host-specific path is
required.

The pipeline writes immutable hashes/receipts and a bounded log under the job.
It refuses missing or symlinked media, hash mismatches, invalid timestamps,
empty segments, low coverage, and excessive gaps. Keep raw ASR separate from
reviewed summaries and label automated quality as machine-generated until a
human review is complete.
