#!/usr/bin/env python3
"""Compare a main Obsidian vault subtree against its mirror."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def files_under(root: Path) -> dict[Path, str]:
    result: dict[Path, str] = {}
    for path in root.rglob("*"):
        if path.is_file():
            result[path.relative_to(root)] = digest(path)
    return result


def safe_relative(value: str) -> Path:
    rel = Path(value)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("--relative must stay inside the provided vault roots")
    return rel


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", required=True, help="Main vault root")
    parser.add_argument("--mirror", required=True, help="Mirror vault root")
    parser.add_argument("--relative", default="", help="Relative subtree to compare")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    relative = safe_relative(args.relative)
    main_root = Path(args.main) / relative
    mirror_root = Path(args.mirror) / relative

    if not main_root.exists():
        print(f"missing main path: {main_root}")
        return 2
    if not mirror_root.exists():
        print(f"missing mirror path: {mirror_root}")
        return 2

    main_files = files_under(main_root)
    mirror_files = files_under(mirror_root)
    all_paths = sorted(set(main_files) | set(mirror_files))

    failures: list[str] = []
    for rel in all_paths:
        left = main_files.get(rel)
        right = mirror_files.get(rel)
        if left is None:
            failures.append(f"missing in main: {rel}")
        elif right is None:
            failures.append(f"missing in mirror: {rel}")
        elif left != right:
            failures.append(f"different: {rel}")

    if failures:
        for failure in failures:
            print(failure)
        return 1

    print(f"mirror ok: {args.relative or '.'} ({len(all_paths)} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
