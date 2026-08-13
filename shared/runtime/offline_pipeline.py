#!/usr/bin/env python3
"""Deterministic offline stages for an authorized xiaoeskill media job.

This controller deliberately starts after an authorized media file is present.
It never acquires media, opens a browser, reads session data, or contacts an API.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any


def data_dir() -> Path:
    """Return the configurable per-user data root without assuming a host layout."""

    configured = os.environ.get("XIAOESKILL_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "xiaoeskill"
    return Path.home() / ".local" / "share" / "xiaoeskill"


def default_model_path() -> Path:
    configured = os.environ.get("XIAOESKILL_WHISPER_MODEL")
    if configured:
        return Path(configured).expanduser()
    return data_dir() / "whisper.cpp" / "models" / "ggml-medium.bin"


def default_chunker_path() -> Path:
    configured = os.environ.get("XIAOESKILL_CHUNKER")
    if configured:
        return Path(configured).expanduser()
    return Path(__file__).with_name("chunk_whisper_json.py")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def load_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object: {path}")
    return data


def job_path(value: str) -> Path:
    job = Path(value).expanduser().resolve()
    if not job.is_dir():
        raise ValueError(f"job directory does not exist: {job}")
    return job


def confined_path(job: Path, value: str) -> Path:
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        candidate = job / candidate
    resolved = candidate.resolve()
    if not resolved.is_relative_to(job):
        raise ValueError(f"job artifact path escapes job directory: {value}")
    return resolved


def load_state(job: Path) -> tuple[Path, dict[str, Any]]:
    path = job / "state.json"
    return path, load_object(path) if path.exists() else {"schema_version": 1}


def save_state(path: Path, state: dict[str, Any]) -> None:
    state.setdefault("schema_version", 1)
    atomic_json(path, state)


def resolve_binary(value: str, label: str) -> str:
    resolved = shutil.which(value) if Path(value).name == value else value
    if not resolved or not Path(resolved).is_file():
        raise ValueError(f"{label} executable not found: {value}")
    return str(Path(resolved).resolve())


def media_receipt(job: Path) -> tuple[Path, dict[str, Any]]:
    receipt_path = job / "media" / "source.json"
    receipt = load_object(receipt_path)
    file_value = receipt.get("file")
    if not isinstance(file_value, str) or not file_value:
        raise ValueError("media receipt has no file")
    media = confined_path(job, file_value)
    if not media.is_file() or media.is_symlink():
        raise ValueError(f"registered media is unavailable or unsafe: {media}")
    actual_hash = sha256(media)
    declared_hash = receipt.get("sha256")
    if isinstance(declared_hash, str) and declared_hash and declared_hash != actual_hash:
        raise ValueError("registered media hash does not match media receipt")
    return media, {**receipt, "sha256": actual_hash}


def probe_media_details(ffprobe: str, source: Path) -> dict[str, Any]:
    completed = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-show_entries",
            "format=duration:stream=codec_type,codec_name",
            "-of",
            "json",
            str(source),
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise ValueError(f"ffprobe failed for {source.name}: {completed.stderr.strip()[:400]}")
    try:
        payload = json.loads(completed.stdout)
        duration = float(payload["format"]["duration"])
        raw_streams = payload.get("streams")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"ffprobe returned no duration for {source.name}") from exc
    if duration <= 0 or not isinstance(raw_streams, list) or not raw_streams:
        raise ValueError(f"invalid media duration or streams for {source.name}")
    streams = [
        {
            "type": str(item.get("codec_type") or "信息缺失"),
            "codec": str(item.get("codec_name") or "信息缺失"),
        }
        for item in raw_streams
        if isinstance(item, dict)
    ]
    return {"duration_seconds": duration, "streams": streams}


def probe_duration(ffprobe: str, source: Path) -> float:
    return float(probe_media_details(ffprobe, source)["duration_seconds"])


def verify_media_receipt(
    job: Path,
    media: Path,
    receipt: dict[str, Any],
    ffprobe: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    details = probe_media_details(ffprobe, media)
    if receipt.get("source_kind") != "authorized_hls_same_session":
        return receipt, details
    expected = receipt.get("playlist_duration_seconds")
    if not isinstance(expected, (int, float)) or expected <= 0:
        raise ValueError("authorized HLS receipt has no valid playlist duration")
    actual = float(details["duration_seconds"])
    delta = abs(float(expected) - actual)
    tolerance = max(15.0, float(expected) * 0.02)
    if delta > tolerance:
        raise ValueError("authorized HLS media duration does not match playlist receipt")
    verified = {
        **receipt,
        "status": "COMPLETE",
        "media_duration_seconds": actual,
        "duration_delta_seconds": delta,
        "streams": details["streams"],
        "media_probe_required": False,
        "secret_material_persisted": False,
    }
    atomic_json(job / "media" / "source.json", verified)
    atomic_json(job / "media" / "acquisition.json", verified)
    return verified, details


def synchronize_media_state(state: dict[str, Any], receipt: dict[str, Any]) -> None:
    state["media"] = receipt
    state["media_acquisition"] = receipt


def extract_audio(args: argparse.Namespace) -> dict[str, Any]:
    job = job_path(args.job_dir)
    state_path, state = load_state(job)
    media, receipt = media_receipt(job)
    ffmpeg = resolve_binary(args.ffmpeg, "ffmpeg")
    ffprobe = resolve_binary(args.ffprobe, "ffprobe")
    audio_dir = job / "audio"
    output = audio_dir / "source.wav"
    metadata_path = audio_dir / "source.json"
    try:
        receipt, source_probe = verify_media_receipt(job, media, receipt, ffprobe)
    except ValueError:
        if receipt.get("source_kind") == "authorized_hls_same_session":
            state.update(
                {
                    "state": "NEEDS_USER_ACTION",
                    "last_completed_stage": "AUTHORIZED_HLS_DOWNLOADED",
                    "next_action": "review_media_duration_mismatch",
                }
            )
            save_state(state_path, state)
        raise

    if output.is_file() and metadata_path.is_file():
        existing = load_object(metadata_path)
        if existing.get("source_media_sha256") == receipt["sha256"] and existing.get("sample_rate_hz") == 16_000:
            synchronize_media_state(state, receipt)
            state.update({"state": "AUDIO_READY", "last_completed_stage": "AUDIO_EXTRACTED", "next_action": "transcribe_locally", "audio": existing})
            save_state(state_path, state)
            return {"state": "AUDIO_READY", "resumed": True, "audio": existing}

    audio_dir.mkdir(parents=True, exist_ok=True)
    logs = job / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    temporary = audio_dir / f".source.tmp-{os.getpid()}.wav"
    log_path = logs / "ffmpeg-extract.log"
    source_duration = float(source_probe["duration_seconds"])
    with log_path.open("w", encoding="utf-8") as log:
        completed = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(media), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(temporary)],
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
    if completed.returncode != 0 or not temporary.is_file():
        temporary.unlink(missing_ok=True)
        raise ValueError(f"ffmpeg extraction failed; see {log_path}")
    temporary.replace(output)
    audio_duration = probe_duration(ffprobe, output)
    metadata = {
        "file": str(output.relative_to(job)),
        "sha256": sha256(output),
        "size_bytes": output.stat().st_size,
        "duration_seconds": audio_duration,
        "source_media_sha256": receipt["sha256"],
        "source_media_duration_seconds": source_duration,
        "duration_delta_seconds": abs(source_duration - audio_duration),
        "sample_rate_hz": 16_000,
        "channels": 1,
        "log": str(log_path.relative_to(job)),
    }
    atomic_json(metadata_path, metadata)
    synchronize_media_state(state, receipt)
    state.update({"state": "AUDIO_READY", "last_completed_stage": "AUDIO_EXTRACTED", "next_action": "transcribe_locally", "audio": metadata})
    save_state(state_path, state)
    return {"state": "AUDIO_READY", "resumed": False, "audio": metadata}


def audio_metadata(job: Path) -> tuple[Path, dict[str, Any]]:
    metadata = load_object(job / "audio" / "source.json")
    file_value = metadata.get("file")
    if not isinstance(file_value, str):
        raise ValueError("audio metadata has no file")
    audio = confined_path(job, file_value)
    if not audio.is_file() or audio.is_symlink():
        raise ValueError("registered audio is unavailable or unsafe")
    actual_hash = sha256(audio)
    if metadata.get("sha256") != actual_hash:
        raise ValueError("audio hash does not match audio metadata")
    return audio, metadata


def transcribe(args: argparse.Namespace) -> dict[str, Any]:
    job = job_path(args.job_dir)
    state_path, state = load_state(job)
    audio, audio_info = audio_metadata(job)
    whisper = resolve_binary(args.whisper_cli, "whisper-cli")
    model = Path(args.model).expanduser().resolve()
    if not model.is_file() or model.is_symlink():
        raise ValueError(f"Whisper model is unavailable or unsafe: {model}")
    transcript = job / "transcript"
    transcript.mkdir(parents=True, exist_ok=True)
    prefix = transcript / "raw"
    raw_json = transcript / "raw.json"
    raw_text = transcript / "raw.txt"
    raw_srt = transcript / "raw.srt"
    manifest_path = transcript / "asr.json"

    if raw_json.is_file() and raw_text.is_file() and manifest_path.is_file():
        manifest = load_object(manifest_path)
        if manifest.get("audio_sha256") == audio_info["sha256"] and manifest.get("model_sha256") == sha256(model):
            state.update({"state": "TRANSCRIBED", "last_completed_stage": "LOCAL_ASR_COMPLETE", "next_action": "run_quality_check", "transcription": manifest})
            save_state(state_path, state)
            return {"state": "TRANSCRIBED", "resumed": True, "transcription": manifest}

    logs = job / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / "whisper.log"
    with log_path.open("w", encoding="utf-8") as log:
        completed = subprocess.run(
            [whisper, "-m", str(model), "-f", str(audio), "-l", args.language, "-oj", "-otxt", "-osrt", "-of", str(prefix)],
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
    if completed.returncode != 0 or not raw_json.is_file() or not raw_text.is_file():
        raise ValueError(f"whisper-cli failed; see {log_path}")
    text = raw_text.read_text(encoding="utf-8")
    atomic_text(transcript / "raw.md", "# 原始逐字稿\n\n" + text.rstrip() + "\n")
    manifest = {
        "audio_file": str(audio.relative_to(job)),
        "audio_sha256": audio_info["sha256"],
        "audio_duration_seconds": audio_info["duration_seconds"],
        "model_file": str(model),
        "model_sha256": sha256(model),
        "language": args.language,
        "whisper_cli": whisper,
        "raw_json": str(raw_json.relative_to(job)),
        "raw_text": str(raw_text.relative_to(job)),
        "raw_srt": str(raw_srt.relative_to(job)) if raw_srt.is_file() else "信息缺失",
        "raw_text_sha256": sha256(raw_text),
        "log": str(log_path.relative_to(job)),
    }
    atomic_json(manifest_path, manifest)
    state.update({"state": "TRANSCRIBED", "last_completed_stage": "LOCAL_ASR_COMPLETE", "next_action": "run_quality_check", "transcription": manifest})
    save_state(state_path, state)
    return {"state": "TRANSCRIBED", "resumed": False, "transcription": manifest}


def quality_segments(path: Path) -> list[dict[str, Any]]:
    payload = load_object(path)
    raw = payload.get("transcription")
    if not isinstance(raw, list) or not raw:
        raise ValueError("whisper JSON must contain a non-empty transcription array")
    result: list[dict[str, Any]] = []
    previous_start = -1
    for index, segment in enumerate(raw):
        if not isinstance(segment, dict) or not isinstance(segment.get("offsets"), dict):
            raise ValueError(f"segment {index} has no offsets")
        offsets = segment["offsets"]
        start = offsets.get("from")
        end = offsets.get("to")
        text = segment.get("text")
        if not isinstance(start, int) or not isinstance(end, int) or not isinstance(text, str):
            raise ValueError(f"segment {index} has invalid offsets or text")
        if start < previous_start:
            raise ValueError(f"non-monotonic segment start at index {index}")
        if start < 0 or end < start:
            raise ValueError(f"invalid segment range at index {index}")
        if not text.strip():
            raise ValueError(f"empty transcript text at index {index}")
        result.append({"start": start, "end": end, "text": text})
        previous_start = start
    return result


def quality_check(args: argparse.Namespace) -> dict[str, Any]:
    job = job_path(args.job_dir)
    state_path, state = load_state(job)
    _, audio_info = audio_metadata(job)
    raw_json = job / "transcript" / "raw.json"
    segments = quality_segments(raw_json)
    duration_ms = round(float(audio_info["duration_seconds"]) * 1000)
    spoken_ms = sum(max(0, item["end"] - item["start"]) for item in segments)
    coverage_ratio = spoken_ms / duration_ms if duration_ms else 0.0
    largest_gap = segments[0]["start"]
    previous_end = 0
    for segment in segments:
        largest_gap = max(largest_gap, max(0, segment["start"] - previous_end))
        previous_end = max(previous_end, segment["end"])
    largest_gap = max(largest_gap, max(0, duration_ms - previous_end))
    passed = coverage_ratio >= args.min_coverage_ratio and largest_gap <= args.max_gap_seconds * 1000
    report = {
        "raw_json": str(raw_json.relative_to(job)),
        "raw_json_sha256": sha256(raw_json),
        "audio_sha256": audio_info["sha256"],
        "audio_duration_seconds": audio_info["duration_seconds"],
        "segment_count": len(segments),
        "spoken_duration_seconds": spoken_ms / 1000,
        "coverage_ratio": coverage_ratio,
        "largest_gap_seconds": largest_gap / 1000,
        "thresholds": {"min_coverage_ratio": args.min_coverage_ratio, "max_gap_seconds": args.max_gap_seconds},
        "automated_passed": passed,
        "manual_audio_review": "信息缺失",
    }
    atomic_json(job / "transcript" / "quality.json", report)
    if not passed:
        state.update({"state": "NEEDS_USER_ACTION", "last_completed_stage": "LOCAL_ASR_COMPLETE", "next_action": "review_audio_or_adjust_quality_thresholds", "quality": report})
        save_state(state_path, state)
        raise ValueError("quality gate did not pass; see transcript/quality.json")
    state.update({"state": "QUALITY_PASSED", "last_completed_stage": "AUTOMATED_QUALITY_PASSED", "next_action": "chunk_transcript_and_prepare_artifacts", "quality": report})
    save_state(state_path, state)
    return {"state": "QUALITY_PASSED", "quality": report}


def chunk_transcript(args: argparse.Namespace) -> dict[str, Any]:
    job = job_path(args.job_dir)
    state_path, state = load_state(job)
    raw_json = job / "transcript" / "raw.json"
    if not raw_json.is_file():
        raise ValueError("raw Whisper JSON is unavailable; run transcribe first")
    chunker = default_chunker_path().resolve()
    if not chunker.is_file():
        raise ValueError(f"chunker is unavailable: {chunker}")
    output = job / "transcript" / "chunks"
    logs = job / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / "chunk-transcript.log"
    with log_path.open("w", encoding="utf-8") as log:
        completed = subprocess.run(
            [sys.executable, str(chunker), "--input", str(raw_json), "--output-dir", str(output), "--window-seconds", str(args.window_seconds)],
            stdout=log,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
    manifest_path = output / "manifest.json"
    if completed.returncode != 0 or not manifest_path.is_file():
        raise ValueError(f"transcript chunking failed; see {log_path}")
    manifest = load_object(manifest_path)
    state.update({"last_completed_stage": "TRANSCRIPT_CHUNKED", "next_action": "generate_bounded_artifacts", "chunks": {"manifest": str(manifest_path.relative_to(job)), "chunk_count": manifest.get("chunk_count"), "log": str(log_path.relative_to(job))}})
    save_state(state_path, state)
    return {"state": state.get("state"), "chunks": state["chunks"]}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    extract = commands.add_parser("extract-audio", help="extract 16 kHz mono WAV from registered local media")
    extract.add_argument("--job-dir", required=True)
    extract.add_argument("--ffmpeg", default=os.environ.get("XIAOESKILL_FFMPEG", "ffmpeg"))
    extract.add_argument("--ffprobe", default=os.environ.get("XIAOESKILL_FFPROBE", "ffprobe"))
    extract.set_defaults(handler=extract_audio)

    transcribe_command = commands.add_parser("transcribe", help="run local whisper.cpp over extracted audio")
    transcribe_command.add_argument("--job-dir", required=True)
    transcribe_command.add_argument("--whisper-cli", default=os.environ.get("XIAOESKILL_WHISPER_CLI", "whisper-cli"))
    transcribe_command.add_argument("--model", default=str(default_model_path()))
    transcribe_command.add_argument("--language", default="zh")
    transcribe_command.set_defaults(handler=transcribe)

    quality = commands.add_parser("quality-check", help="validate whisper JSON coverage and timestamp order")
    quality.add_argument("--job-dir", required=True)
    quality.add_argument("--min-coverage-ratio", type=float, default=0.20)
    quality.add_argument("--max-gap-seconds", type=float, default=120.0)
    quality.set_defaults(handler=quality_check)

    chunk = commands.add_parser("chunk-transcript", help="split verified Whisper JSON into bounded Markdown chunks")
    chunk.add_argument("--job-dir", required=True)
    chunk.add_argument("--window-seconds", type=int, default=600)
    chunk.set_defaults(handler=chunk_transcript)
    return parser.parse_args()


def main() -> int:
    try:
        args = parse_args()
        result = args.handler(args)
    except (OSError, ValueError, json.JSONDecodeError, subprocess.SubprocessError) as exc:
        print(f"offline pipeline error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
