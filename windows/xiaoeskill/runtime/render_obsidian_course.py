#!/usr/bin/env python3
"""Render one Xiaoetong replay into the user's Obsidian course library."""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any


LIBRARY_NAME = "小鹅通课程库"
MISSING = "信息缺失"


def read_text(path: str | None) -> str | None:
    if not path:
        return None
    return Path(path).read_text(encoding="utf-8")


def load_metadata(path: str) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("metadata must be a JSON object")
    return data


def safe_component(value: Any, fallback: str = MISSING) -> str:
    text = str(value or fallback).strip() or fallback
    text = re.sub(r"[\x00-\x1f/\\:*?\"<>|\[\]]+", "_", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:120].rstrip(" .") or fallback


def safe_wikilink_text(value: Any, fallback: str = MISSING) -> str:
    return safe_component(value, fallback).replace("_", " ")


def publish_date(value: Any) -> str | None:
    text = str(value or "").strip()
    match = re.search(r"\d{4}-\d{2}-\d{2}", text)
    if match:
        return match.group(0)
    return None


def sort_key(item: tuple[Path, dict[str, Any]]) -> tuple[int, float, str]:
    folder, metadata = item
    date_text = publish_date(metadata.get("publish_time"))
    if not date_text:
        return (1, 0.0, folder.name)
    try:
        timestamp = datetime.fromisoformat(date_text).timestamp()
    except ValueError:
        timestamp = 0.0
    return (0, -timestamp, folder.name)


def default_overview(metadata: dict[str, Any]) -> str:
    title = metadata.get("replay_title") or MISSING
    course = metadata.get("course_column") or MISSING
    publish = metadata.get("publish_time") or MISSING
    source_url = metadata.get("source_url") or MISSING
    duration = metadata.get("duration") or MISSING
    lecturer = metadata.get("lecturer") or MISSING
    transcript_source = metadata.get("transcript_source") or MISSING
    status = metadata.get("processing_status") or "已生成"

    return f"""# {title}

## 基本信息

- 课程专栏：{course}
- 直播标题：{title}
- 发布时间：{publish}
- 讲师：{lecturer}
- 时长：{duration}
- 原始链接：{source_url}
- 逐字稿来源：{transcript_source}
- 处理状态：{status}

## 文件入口

- [[01_逐字稿|逐字稿]]
- [[02_直播笔记|直播笔记]]
- [[03_内容梳理|内容梳理]]
- [[04_内容索引|内容索引]]
- [[05_课程大纲预览|课程整体大纲预览]]
- [[06_核心价值与个人思考|核心价值与个人思考]]

## 来源边界

逐字稿来自授权直播回放音频的语音识别。未取得的信息标注为 `{MISSING}`，不做编造。
"""


def placeholder(title: str, reason: str) -> str:
    return f"# {title}\n\n{MISSING}：{reason}\n"


def replay_folder_name(metadata: dict[str, Any]) -> str:
    date_part = publish_date(metadata.get("publish_time")) or "发布时间缺失"
    title_part = safe_component(metadata.get("replay_title"), "直播回放标题缺失")
    replay_id = str(metadata.get("replay_id") or "").strip()
    if replay_id:
        return f"{date_part}_{title_part}_{safe_component(replay_id, 'replay')[:12]}"
    return f"{date_part}_{title_part}"


def single_note_filename(metadata: dict[str, Any]) -> str:
    return f"{safe_component(metadata.get('replay_title'), '直播回放标题缺失')}.md"


def consolidated_note(
    metadata: dict[str, Any],
    transcript: str,
    outline_preview: str,
    notes: str,
    personalized_review: str,
    structure: str,
    content_index: str,
) -> str:
    title = metadata.get("replay_title") or MISSING
    frontmatter = {
        "title": title,
        "course": metadata.get("course_column") or MISSING,
        "publish_time": metadata.get("publish_time") or MISSING,
        "duration": metadata.get("duration") or MISSING,
        "lecturer": metadata.get("lecturer") or MISSING,
        "replay_id": metadata.get("replay_id") or MISSING,
        "source_url": metadata.get("source_url") or MISSING,
        "transcript_source": metadata.get("transcript_source") or MISSING,
        "processing_status": metadata.get("processing_status") or MISSING,
    }
    metadata_lines = [
        "---",
        *[
            f"{key}: {json.dumps(value, ensure_ascii=False)}"
            for key, value in frontmatter.items()
        ],
        "---",
        "",
        f"# {title}",
        "",
        "这是一份单文件课程笔记；先预览课程大纲，再进入详细笔记，随后提炼核心价值与个人学习思考，最后保留内容梳理、时间索引和机器逐字稿。",
        "",
    ]
    transcript_body = transcript.rstrip()
    transcript_section = (
        transcript_body
        if transcript_body.lstrip().startswith("#")
        else f"# 机器逐字稿\n\n{transcript_body}"
    )
    sections = [
        outline_preview.rstrip(),
        notes.rstrip(),
        personalized_review.rstrip(),
        structure.rstrip(),
        content_index.rstrip(),
        transcript_section,
    ]
    return "\n".join(metadata_lines) + "\n---\n\n" + "\n\n---\n\n".join(sections) + "\n"


def write_replay(target_vault: Path, args: argparse.Namespace, metadata: dict[str, Any]) -> Path:
    library_name = safe_component(args.library_name, LIBRARY_NAME)
    library = target_vault / library_name
    course_name = safe_component(metadata.get("course_column"), "课程专栏缺失")
    course_dir = library / course_name
    replay_dir = course_dir / replay_folder_name(metadata)
    replay_dir.mkdir(parents=True, exist_ok=True)

    transcript = read_text(args.transcript)
    overview = read_text(args.overview) or default_overview(metadata)
    notes = read_text(args.notes) or placeholder("直播笔记", "尚未提供基于逐字稿整理后的直播笔记。")
    structure = read_text(args.structure) or placeholder("内容梳理", "尚未提供基于逐字稿整理后的内容梳理。")
    content_index = read_text(args.content_index) or placeholder("内容索引", "尚未提供关键词、主题和时间戳索引。")
    outline_preview = read_text(getattr(args, "outline_preview", None)) or placeholder(
        "课程整体大纲预览",
        "尚未提供课程整体大纲预览。",
    )
    personalized_review = read_text(getattr(args, "personalized_review", None)) or placeholder(
        "核心价值与个人学习思考",
        "尚未提供核心价值、个人学习重点和引导思考。",
    )
    transcript_text = transcript or placeholder("逐字稿", "缺少直播回放音频转写结果，无法生成逐字稿。")

    files = {
        "00_总览.md": overview,
        "01_逐字稿.md": transcript_text,
        "02_直播笔记.md": notes,
        "03_内容梳理.md": structure,
        "04_内容索引.md": content_index,
        "05_课程大纲预览.md": outline_preview,
        "06_核心价值与个人思考.md": personalized_review,
    }
    for filename, content in files.items():
        (replay_dir / filename).write_text(content, encoding="utf-8")

    normalized_metadata = dict(metadata)
    normalized_metadata.setdefault("library_name", library_name)
    normalized_metadata.setdefault("course_column", course_name)
    normalized_metadata.setdefault("replay_folder", replay_dir.name)
    (replay_dir / "metadata.json").write_text(
        json.dumps(normalized_metadata, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    single_note = course_dir / single_note_filename(metadata)
    single_note.write_text(
        consolidated_note(
            metadata,
            transcript_text,
            outline_preview,
            notes,
            personalized_review,
            structure,
            content_index,
        ),
        encoding="utf-8",
    )

    render_course_index(course_dir, library_name)
    return replay_dir


def render_course_index(course_dir: Path, library_name: str) -> None:
    entries: list[tuple[Path, dict[str, Any]]] = []
    for metadata_path in course_dir.glob("*/metadata.json"):
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        entries.append((metadata_path.parent, metadata))

    dated = [entry for entry in entries if publish_date(entry[1].get("publish_time"))]
    missing = [entry for entry in entries if not publish_date(entry[1].get("publish_time"))]
    dated.sort(key=sort_key)
    missing.sort(key=lambda item: item[0].name)

    course_title = course_dir.name
    lines = [
        f"# {course_title}",
        "",
        "## 直播回放索引",
        "",
        "| 发布时间 | 单文件课程笔记 | 大纲 | 分段笔记 | 价值与思考 | 逐字稿 | 内容梳理 | 内容索引 | 状态 |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for folder, metadata in dated:
        lines.append(index_row(folder, metadata))

    if missing:
        lines.extend(["", "## 发布时间缺失", ""])
        lines.append("| 发布时间 | 单文件课程笔记 | 大纲 | 分段笔记 | 价值与思考 | 逐字稿 | 内容梳理 | 内容索引 | 状态 |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for folder, metadata in missing:
            lines.append(index_row(folder, metadata))

    manifest = {
        "course_column": course_title,
        "library_name": library_name,
        "entry_count": len(entries),
        "sort": "publish_time_desc",
    }
    (course_dir / "00_专栏总索引.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (course_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def index_row(folder: Path, metadata: dict[str, Any]) -> str:
    folder_name = folder.name
    title = safe_wikilink_text(metadata.get("replay_title"), "直播回放标题缺失")
    note_name = single_note_filename(metadata)[:-3]
    publish = metadata.get("publish_time") or MISSING
    status = metadata.get("processing_status") or "已生成"
    return (
        f"| {publish} | [[{note_name}|{title}]] | "
        f"[[{folder_name}/05_课程大纲预览|大纲]] | "
        f"[[{folder_name}/02_直播笔记|笔记]] | "
        f"[[{folder_name}/06_核心价值与个人思考|价值与思考]] | "
        f"[[{folder_name}/01_逐字稿|逐字稿]] | "
        f"[[{folder_name}/03_内容梳理|梳理]] | "
        f"[[{folder_name}/04_内容索引|索引]] | {status} |"
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault-root", required=True, help="Main Obsidian vault root")
    parser.add_argument("--mirror-root", help="Mirror Obsidian vault root")
    parser.add_argument("--metadata", required=True, help="Replay metadata JSON")
    parser.add_argument("--transcript", help="Transcript Markdown to preserve exactly")
    parser.add_argument("--overview", help="Optional overview Markdown")
    parser.add_argument("--notes", help="Optional live notes Markdown")
    parser.add_argument("--structure", help="Optional structure Markdown")
    parser.add_argument("--content-index", help="Optional content index Markdown")
    parser.add_argument("--outline-preview", help="Optional course outline preview Markdown")
    parser.add_argument(
        "--personalized-review",
        help="Optional core value and personalized learning/reflection Markdown",
    )
    parser.add_argument("--library-name", default=LIBRARY_NAME)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    metadata = load_metadata(args.metadata)
    targets = [Path(args.vault_root)]
    if args.mirror_root:
        targets.append(Path(args.mirror_root))

    written: list[Path] = []
    for target in targets:
        written.append(write_replay(target, args, metadata))

    for path in written:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
