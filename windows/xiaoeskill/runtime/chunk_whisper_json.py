#!/usr/bin/env python3
"""Split whisper.cpp JSON into bounded, timestamped transcript chunks."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def timestamp(milliseconds: int) -> str:
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, millis = divmod(remainder, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def load_segments(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("transcription"), list):
        raise ValueError("whisper JSON must contain a transcription array")

    segments: list[dict[str, Any]] = []
    previous_start = -1
    for index, raw in enumerate(data["transcription"]):
        if not isinstance(raw, dict) or not isinstance(raw.get("offsets"), dict):
            raise ValueError(f"segment {index} has no offsets object")
        start = raw["offsets"].get("from")
        end = raw["offsets"].get("to")
        text = raw.get("text")
        if not isinstance(start, int) or not isinstance(end, int) or not isinstance(text, str):
            raise ValueError(f"segment {index} has invalid offsets or text")
        if start < previous_start:
            raise ValueError(f"non-monotonic segment start at index {index}")
        if start < 0 or end < start:
            raise ValueError(f"invalid segment range at index {index}")
        segments.append({"start_ms": start, "end_ms": end, "text": text})
        previous_start = start
    return segments


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def atomic_json(path: Path, data: dict[str, Any]) -> None:
    atomic_text(path, json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="whisper.cpp JSON output")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--window-seconds", type=int, default=600)
    return parser.parse_args()


def build_chunks(source: Path, output: Path, window_seconds: int) -> dict[str, Any]:
    segments = load_segments(source)
    window_ms = window_seconds * 1000
    grouped: dict[int, list[dict[str, Any]]] = {}
    for segment in segments:
        grouped.setdefault(segment["start_ms"] // window_ms, []).append(segment)

    chunk_entries: list[dict[str, Any]] = []
    for sequence, bucket in enumerate(sorted(grouped), 1):
        chunk_segments = grouped[bucket]
        start_ms = chunk_segments[0]["start_ms"]
        end_ms = max(segment["end_ms"] for segment in chunk_segments)
        filename = f"chunk-{sequence:04d}.md"
        lines = [
            f"# Transcript chunk {sequence:04d}",
            "",
            f"- source: `{source}`",
            f"- range: `{timestamp(start_ms)} --> {timestamp(end_ms)}`",
            "",
            "# 原始转写",
            "",
        ]
        for segment in chunk_segments:
            lines.append(
                f"[{timestamp(segment['start_ms'])} --> {timestamp(segment['end_ms'])}] {segment['text']}"
            )
        content = "\n".join(lines) + "\n"
        atomic_text(output / filename, content)
        chunk_entries.append(
            {
                "file": filename,
                "start_ms": start_ms,
                "end_ms": end_ms,
                "segment_count": len(chunk_segments),
                "character_count": sum(len(segment["text"]) for segment in chunk_segments),
                "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
            }
        )
    return {
        "source": str(source),
        "source_sha256": sha256(source),
        "window_seconds": window_seconds,
        "segment_count": len(segments),
        "chunk_count": len(chunk_entries),
        "chunks": chunk_entries,
    }


def main() -> int:
    try:
        args = parse_args()
        if args.window_seconds < 60 or args.window_seconds > 3600:
            raise ValueError("--window-seconds must be between 60 and 3600")
        source = Path(args.input).expanduser().resolve()
        output = Path(args.output_dir).expanduser().resolve()
        manifest = build_chunks(source, output, args.window_seconds)
        atomic_json(output / "manifest.json", manifest)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"chunking error: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(manifest, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
