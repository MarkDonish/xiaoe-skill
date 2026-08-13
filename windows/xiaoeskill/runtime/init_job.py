#!/usr/bin/env python3
"""Create a resumable xiaoeskill job without reading browser state or media."""

from __future__ import annotations

import argparse
import json
import os
import stat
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
    lexical = validate_path_components(candidate, f"configured_{label}_root")
    return lexical.resolve()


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


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def safe_job(value: str) -> Path:
    root = jobs_root()
    requested = Path(value).expanduser()
    try:
        lexical = validate_path_components(requested, "job directory")
    except ValueError as exc:
        raise ValueError("job directory is unavailable or unsafe") from exc
    job = lexical.resolve()
    if job == root or not job.is_relative_to(root):
        raise ValueError("job directory must stay below the configured jobs root")
    return job


def create_job(args: argparse.Namespace) -> dict[str, Any]:
    job = safe_job(args.job_dir)
    state_path = job / "state.json"
    if state_path.exists() and state_path.is_symlink():
        raise ValueError("state file is unavailable or unsafe")
    if state_path.exists():
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise ValueError("existing state is not a JSON object")
    else:
        state = {"schema_version": 2, "state": "DISCOVERED", "metadata": {}}
    if args.confirm_offline_backup:
        state["authorization"] = {
            "confirmed": True,
            "scope": "personal_offline_backup",
            "distribution": "prohibited",
        }
        state.setdefault("next_action", "select_authorized_media_route")
    else:
        state.setdefault(
            "authorization",
            {"confirmed": False, "scope": "not_confirmed", "distribution": "prohibited"},
        )
    job.mkdir(parents=True, exist_ok=True)
    atomic_json(state_path, state)
    authorization = state.get("authorization")
    confirmed = isinstance(authorization, dict) and authorization.get("confirmed") is True
    return {
        "state": state.get("state", "DISCOVERED"),
        "authorization_confirmed": confirmed,
        "state_file": str(state_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-dir", required=True)
    parser.add_argument("--confirm-offline-backup", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(create_job(args), ensure_ascii=False, sort_keys=True))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"job initialization error: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
