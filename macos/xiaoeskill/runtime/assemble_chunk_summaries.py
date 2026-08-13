#!/usr/bin/env python3
"""Validate bounded chunk summaries and assemble course-note artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any


def validate_path_components(path: Path, label: str) -> Path:
    lexical = Path(os.path.abspath(path))
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    for component in (lexical, *lexical.parents):
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise ValueError(f"{label}_path_uninspectable") from exc
        if stat.S_ISLNK(metadata.st_mode) or (
            os.name == "nt"
            and bool(getattr(metadata, "st_file_attributes", 0) & reparse_flag)
        ):
            raise ValueError(f"{label}_path_is_symlinked_or_reparse_point")
    return lexical


def configured_root(raw_value: str, label: str) -> Path:
    candidate = Path(raw_value).expanduser()
    validate_path_components(candidate, f"configured_{label}_root")
    return Path(os.path.abspath(candidate)).resolve()


def data_dir() -> Path:
    configured = os.environ.get("XIAOESKILL_DATA_DIR")
    if configured:
        return configured_root(configured, "data")
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "xiaoeskill"
    return Path.home() / ".local" / "share" / "xiaoeskill"


def jobs_root() -> Path:
    data = data_dir()
    configured = os.environ.get("XIAOESKILL_JOBS_DIR")
    if configured:
        return configured_root(configured, "jobs")
    return data / "jobs"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"expected JSON object: {path.name}")
    return data


def atomic_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(content, encoding="utf-8")
    temporary.replace(path)


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    atomic_text(path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n")


def timestamp(milliseconds: int) -> str:
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds = remainder // 1_000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def bounded_string(value: Any, label: str, maximum: int = 4_000) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    text = value.strip()
    if len(text) > maximum:
        raise ValueError(f"{label} exceeds {maximum} characters")
    return text


def string_list(value: Any, label: str, maximum: int = 30) -> list[str]:
    if not isinstance(value, list) or len(value) > maximum:
        raise ValueError(f"{label} must be a list with at most {maximum} entries")
    return [bounded_string(item, f"{label} item", 1_000) for item in value]


def quote_list(value: Any, start_ms: int, end_ms: int) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(value) > 20:
        raise ValueError("quotes must be a list with at most 20 entries")
    result: list[dict[str, Any]] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict):
            raise ValueError(f"quote {index} must be an object")
        quote_time = item.get("timestamp_ms")
        if not isinstance(quote_time, int) or not start_ms <= quote_time <= end_ms:
            raise ValueError(f"quote {index} timestamp is outside the source chunk")
        result.append(
            {
                "timestamp_ms": quote_time,
                "text": bounded_string(item.get("text"), f"quote {index}", 1_000),
            }
        )
    return result


def safe_relative_file(root: Path, value: Any) -> Path:
    if not isinstance(value, str):
        raise ValueError("chunk filename is invalid")
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("chunk filename escapes the chunk directory")
    source = (root / relative).resolve()
    if not source.is_relative_to(root.resolve()) or not source.is_file() or source.is_symlink():
        raise ValueError("source chunk is unavailable or unsafe")
    return source


def validate_summary(
    path: Path,
    chunk: dict[str, Any],
    chunks_dir: Path,
) -> dict[str, Any]:
    payload = load_object(path)
    expected_file = chunk.get("file")
    expected_hash = chunk.get("sha256")
    start_ms = chunk.get("start_ms")
    end_ms = chunk.get("end_ms")
    if payload.get("source_chunk") != expected_file:
        raise ValueError(f"{path.name} source chunk does not match manifest")
    if payload.get("source_chunk_sha256") != expected_hash:
        raise ValueError(f"{path.name} source hash does not match manifest")
    if payload.get("start_ms") != start_ms or payload.get("end_ms") != end_ms:
        raise ValueError(f"{path.name} time range does not match manifest")
    if not isinstance(start_ms, int) or not isinstance(end_ms, int):
        raise ValueError("chunk manifest has invalid timestamps")
    source_chunk = safe_relative_file(chunks_dir, expected_file)
    if sha256(source_chunk) != expected_hash:
        raise ValueError(f"{path.name} source chunk no longer matches its manifest hash")
    quotes = quote_list(payload.get("quotes"), start_ms, end_ms)
    normalized_source = " ".join(source_chunk.read_text(encoding="utf-8").split())
    for quote in quotes:
        if " ".join(quote["text"].split()) not in normalized_source:
            raise ValueError(f"{path.name} quote is not present in the source chunk")
    return {
        "source_chunk": expected_file,
        "source_chunk_sha256": expected_hash,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "title": bounded_string(payload.get("title"), f"{path.name} title", 200),
        "summary": bounded_string(payload.get("summary"), f"{path.name} summary"),
        "key_points": string_list(payload.get("key_points"), f"{path.name} key_points"),
        "actions": string_list(payload.get("actions"), f"{path.name} actions"),
        "keywords": string_list(payload.get("keywords"), f"{path.name} keywords"),
        "uncertainties": string_list(payload.get("uncertainties"), f"{path.name} uncertainties"),
        "quotes": quotes,
    }


def load_summaries(job: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    manifest_path = job / "transcript" / "chunks" / "manifest.json"
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError("chunk manifest is unavailable or unsafe")
    manifest = load_object(manifest_path)
    chunks = manifest.get("chunks")
    if not isinstance(chunks, list) or not chunks:
        raise ValueError("chunk manifest has no chunks")
    summaries_dir = job / "transcript" / "summaries"
    if not summaries_dir.is_dir() or summaries_dir.is_symlink():
        raise ValueError("summary directory is unavailable or unsafe")
    summaries: list[dict[str, Any]] = []
    for sequence, chunk in enumerate(chunks, 1):
        if not isinstance(chunk, dict):
            raise ValueError("chunk manifest entry is invalid")
        path = summaries_dir / f"summary-{sequence:04d}.json"
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"missing safe chunk summary: {path.name}")
        summaries.append(validate_summary(path, chunk, manifest_path.parent))
    return manifest, summaries


def deduplicated(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        normalized = " ".join(item.split())
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(item)
    return result


def render_notes(summaries: list[dict[str, Any]]) -> str:
    lines = ["# 直播笔记", "", "## 分段要点", ""]
    for item in summaries:
        lines.extend(
            [
                f"### {timestamp(item['start_ms'])} {item['title']}",
                "",
                item["summary"],
                "",
            ]
        )
        lines.extend(f"- {point}" for point in item["key_points"])
        lines.append("")
    quotes = [quote for item in summaries for quote in item["quotes"]]
    lines.extend(["## 金句/原话", ""])
    lines.extend(
        f"- [{timestamp(quote['timestamp_ms'])}] {quote['text']}" for quote in quotes
    )
    if not quotes:
        lines.append("- 信息缺失：没有经过时间戳绑定的原话摘录。")
    actions = deduplicated([value for item in summaries for value in item["actions"]])
    lines.extend(["", "## 行动项", ""])
    lines.extend(f"- {value}" for value in actions)
    if not actions:
        lines.append("- 信息缺失：本节没有明确行动项。")
    uncertainties = deduplicated(
        [value for item in summaries for value in item["uncertainties"]]
    )
    lines.extend(["", "## 仍然不清楚的信息", ""])
    lines.extend(f"- {value}" for value in uncertainties)
    if not uncertainties:
        lines.append("- 无。")
    return "\n".join(lines) + "\n"


def render_structure(summaries: list[dict[str, Any]]) -> str:
    lines = ["# 内容梳理", "", "## 主题地图", ""]
    for item in summaries:
        keywords = "、".join(item["keywords"]) or "信息缺失"
        lines.append(f"- {item['title']}：{keywords}")
    lines.extend(["", "## 章节脉络", ""])
    for item in summaries:
        lines.extend(
            [
                f"### {timestamp(item['start_ms'])}–{timestamp(item['end_ms'])} {item['title']}",
                "",
                item["summary"],
                "",
                "#### 关键观点",
                "",
            ]
        )
        lines.extend(f"- {point}" for point in item["key_points"])
        lines.append("")
    return "\n".join(lines) + "\n"


def render_index(summaries: list[dict[str, Any]]) -> str:
    lines = [
        "# 内容索引",
        "",
        "| 时间 | 主题 | 关键词 | 来源分块 |",
        "|---|---|---|---|",
    ]
    for item in summaries:
        keywords = "、".join(item["keywords"]) or "信息缺失"
        title = item["title"].replace("|", "｜")
        keywords = keywords.replace("|", "｜")
        lines.append(
            f"| {timestamp(item['start_ms'])} | {title} | {keywords} | "
            f"`{item['source_chunk']}` |"
        )
    return "\n".join(lines) + "\n"


def save_state(job: Path, artifacts: dict[str, Any]) -> None:
    state_path = job / "state.json"
    if not state_path.is_file() or state_path.is_symlink():
        raise ValueError("job state is unavailable or unsafe")
    state = load_object(state_path)
    state.update(
        {
            "state": "ARTIFACTS_READY",
            "last_completed_stage": "BOUNDED_SUMMARIES_ASSEMBLED",
            "next_action": "publish_and_verify_obsidian_mirror",
            "artifacts": artifacts,
        }
    )
    atomic_json(state_path, state)


def assemble(job: Path) -> dict[str, Any]:
    manifest, summaries = load_summaries(job)
    output = job / "artifacts"
    if output.exists() and (not output.is_dir() or output.is_symlink()):
        raise ValueError("artifact directory is unavailable or unsafe")
    output.mkdir(parents=True, exist_ok=True)
    files = {
        "notes": output / "02_直播笔记.md",
        "structure": output / "03_内容梳理.md",
        "content_index": output / "04_内容索引.md",
    }
    atomic_text(files["notes"], render_notes(summaries))
    atomic_text(files["structure"], render_structure(summaries))
    atomic_text(files["content_index"], render_index(summaries))
    receipt = {
        "schema_version": 1,
        "source_chunk_manifest": str(
            (job / "transcript" / "chunks" / "manifest.json").relative_to(job)
        ),
        "source_chunk_manifest_sha256": sha256(
            job / "transcript" / "chunks" / "manifest.json"
        ),
        "source_chunk_count": manifest.get("chunk_count"),
        "summary_count": len(summaries),
        "files": {
            key: {
                "file": str(path.relative_to(job)),
                "sha256": sha256(path),
            }
            for key, path in files.items()
        },
    }
    atomic_json(output / "manifest.json", receipt)
    save_state(job, receipt)
    return receipt


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-dir", required=True)
    return parser.parse_args()


def safe_job_dir(value: str) -> Path:
    root = jobs_root()
    try:
        requested = validate_path_components(Path(value).expanduser(), "job directory")
    except ValueError as exc:
        raise ValueError("job directory is unavailable or unsafe") from exc
    job = requested.resolve()
    if not job.is_dir() or not job.is_relative_to(root) or job == root:
        raise ValueError("job directory is unavailable or outside the jobs root")
    return job


def main() -> int:
    try:
        args = parse_args()
        job = safe_job_dir(args.job_dir)
        receipt = assemble(job)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"artifact assembly error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
