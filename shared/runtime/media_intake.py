#!/usr/bin/env python3
"""Register authorized local media or a Browser pageAssets bundle in a job."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any


MEDIA_SUFFIXES = {
    ".mp4",
    ".mov",
    ".mkv",
    ".webm",
    ".ts",
    ".aac",
    ".m4a",
    ".mp3",
    ".wav",
    ".flac",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object: {path}")
    return data


def atomic_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def copy_media(source: Path, job_dir: Path, receipt: dict[str, Any]) -> dict[str, Any]:
    if not source.is_file():
        raise ValueError(f"media source is not a file: {source}")
    if source.is_symlink():
        raise ValueError(f"media source must not be a symlink: {source}")
    suffix = source.suffix.lower()
    if suffix not in MEDIA_SUFFIXES:
        raise ValueError(f"unsupported media suffix: {suffix or '<none>'}")

    media_dir = job_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    destination = media_dir / f"source{suffix}"
    temporary = media_dir / f".source{suffix}.tmp-{os.getpid()}"
    shutil.copyfile(source, temporary)
    temporary.replace(destination)

    normalized = {
        **receipt,
        "file": str(destination.relative_to(job_dir)),
        "original_name": source.name,
        "size_bytes": destination.stat().st_size,
        "sha256": sha256(destination),
    }
    atomic_json(media_dir / "source.json", normalized)

    state_path = job_dir / "state.json"
    state = load_object(state_path) if state_path.exists() else {"schema_version": 1}
    state.update(
        {
            "state": "MEDIA_READY",
            "last_completed_stage": "MEDIA_REGISTERED",
            "next_action": "extract_audio_with_ffmpeg",
            "media": normalized,
        }
    )
    atomic_json(state_path, state)
    return {"state": "MEDIA_READY", "media": normalized, "state_path": str(state_path)}


def local_command(args: argparse.Namespace) -> dict[str, Any]:
    source = Path(args.source).expanduser().resolve()
    return copy_media(source, Path(args.job_dir).expanduser().resolve(), {"source_kind": "local_file"})


def page_assets_command(args: argparse.Namespace) -> dict[str, Any]:
    manifest_path = Path(args.manifest).expanduser().resolve()
    manifest = load_object(manifest_path)
    assets = manifest.get("assets")
    if not isinstance(assets, list):
        raise ValueError("pageAssets manifest must contain an assets array")

    videos = [asset for asset in assets if isinstance(asset, dict) and asset.get("kind") == "video"]
    if args.asset_id:
        videos = [asset for asset in videos if asset.get("id") == args.asset_id]
    if len(videos) != 1:
        raise ValueError(f"expected exactly one selected video asset, found {len(videos)}")

    asset = videos[0]
    raw_path = asset.get("path")
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError("selected pageAssets video has no local path")
    source = Path(raw_path).expanduser()
    if not source.is_absolute():
        source = manifest_path.parent / source
    source = source.resolve()
    bundle_root = manifest_path.parent.resolve()
    if not source.is_relative_to(bundle_root):
        raise ValueError(f"selected media is outside the pageAssets bundle: {source}")

    receipt = {
        "source_kind": "page_assets_bundle",
        "asset_id": str(asset.get("id") or "信息缺失"),
        "asset_name": str(asset.get("name") or source.name),
        "content_type": str(asset.get("contentType") or "信息缺失"),
        "bundle_manifest": str(manifest_path),
    }
    return copy_media(source, Path(args.job_dir).expanduser().resolve(), receipt)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    local = subparsers.add_parser("local", help="Register a user-provided local media file")
    local.add_argument("--source", required=True)
    local.add_argument("--job-dir", required=True)
    local.set_defaults(handler=local_command)

    page_assets = subparsers.add_parser("page-assets", help="Import one bundled video asset")
    page_assets.add_argument("--manifest", required=True)
    page_assets.add_argument("--job-dir", required=True)
    page_assets.add_argument("--asset-id")
    page_assets.set_defaults(handler=page_assets_command)
    return parser.parse_args()


def main() -> int:
    try:
        args = parse_args()
        result = args.handler(args)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"media intake error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
