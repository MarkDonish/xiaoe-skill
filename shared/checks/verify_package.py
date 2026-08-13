#!/usr/bin/env python3
"""Focused offline integrity checks for the staged public package."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SHARED_RUNTIME = ROOT / "shared" / "runtime"
PLATFORMS = ("macos", "windows")
RUNTIME_FILES = {
    "assemble_chunk_summaries.py",
    "authorized_hls_acquire.py",
    "browser_hls_bridge.mjs",
    "chunk_whisper_json.py",
    "hermes_bb_browser_hls_bridge.py",
    "init_job.py",
    "media_intake.py",
    "offline_pipeline.py",
    "render_obsidian_course.py",
    "validate_vault_mirror.py",
}
COMMON_REFERENCES = {
    "acquisition-boundary.md",
    "authorized-hls-acquisition.md",
    "browser-acquisition.md",
    "context-budget.md",
    "offline-first-acquisition.md",
    "offline-pipeline.md",
    "output-format.md",
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise AssertionError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_layout() -> None:
    for required in (ROOT / "README.md", ROOT / "CUSTOMIZATION.md", ROOT / "LICENSE"):
        assert_true(required.is_file(), f"missing root file: {required.name}")
    assert_true(set(path.name for path in SHARED_RUNTIME.iterdir() if path.is_file()) == RUNTIME_FILES, "shared runtime file set drifted")
    for platform in PLATFORMS:
        package = ROOT / platform / "xiaoeskill"
        assert_true((package / "SKILL.md").is_file(), f"missing {platform} SKILL.md")
        assert_true((package / "agents" / "openai.yaml").is_file(), f"missing {platform} agent metadata")
        runtime = package / "runtime"
        assert_true({path.name for path in runtime.iterdir() if path.is_file()} == RUNTIME_FILES, f"{platform} runtime file set drifted")
        for name in RUNTIME_FILES:
            assert_true(digest(SHARED_RUNTIME / name) == digest(runtime / name), f"{platform} runtime differs: {name}")
        references = package / "references"
        assert_true(COMMON_REFERENCES.issubset({path.name for path in references.iterdir() if path.is_file()}), f"{platform} references incomplete")


def check_docs_and_private_scan() -> None:
    private_markers = (
        "/" + "Users/markdonish",
        "~/" + ".codex",
        ".codex/" + "skills/" + "xiaoeskill",
    )
    secret_patterns = (
        re.compile(r"sk-[A-Za-z0-9]{16,}"),
        re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
        re.compile(r"-----BEGIN [A-Z ]+ PRIVATE KEY-----"),
    )
    files = [path for path in ROOT.rglob("*") if path.is_file() and ".git" not in path.parts]
    for path in files:
        text = path.read_text(encoding="utf-8", errors="replace")
        for marker in private_markers:
            assert_true(marker not in text, f"private path marker in {path.relative_to(ROOT)}")
        for pattern in secret_patterns:
            assert_true(pattern.search(text) is None, f"secret-like marker in {path.relative_to(ROOT)}")
    windows_docs = [ROOT / "windows" / "xiaoeskill" / "SKILL.md", *((ROOT / "windows" / "xiaoeskill" / "references").glob("*.md"))]
    windows_forbidden = ("macos", "mac os", "blackhole", "darwin", "brew", "osascript", "launchctl", "/users/")
    for path in windows_docs:
        text = path.read_text(encoding="utf-8").lower()
        for marker in windows_forbidden:
            assert_true(marker not in text, f"Windows package contains platform-specific text {marker!r}: {path.relative_to(ROOT)}")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for link in ("CUSTOMIZATION.md", "LICENSE"):
        assert_true(f"]({link})" in readme, f"README missing link to {link}")


def check_configurable_paths() -> None:
    module = load_module(SHARED_RUNTIME / "offline_pipeline.py", "public_offline_pipeline")
    with tempfile.TemporaryDirectory() as directory:
        data = Path(directory) / "data"
        model = Path(directory) / "model.bin"
        model.write_bytes(b"offline-test-model")
        old_data = os.environ.get("XIAOESKILL_DATA_DIR")
        old_model = os.environ.get("XIAOESKILL_WHISPER_MODEL")
        try:
            os.environ["XIAOESKILL_DATA_DIR"] = str(data)
            os.environ["XIAOESKILL_WHISPER_MODEL"] = str(model)
            assert_true(module.data_dir() == data.resolve(), "data dir environment override failed")
            assert_true(module.default_model_path() == model, "model environment override failed")
        finally:
            if old_data is None:
                os.environ.pop("XIAOESKILL_DATA_DIR", None)
            else:
                os.environ["XIAOESKILL_DATA_DIR"] = old_data
            if old_model is None:
                os.environ.pop("XIAOESKILL_WHISPER_MODEL", None)
            else:
                os.environ["XIAOESKILL_WHISPER_MODEL"] = old_model


def check_authorization_receipt() -> None:
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory) / "jobs"
        job = root / "course" / "replay"
        env = os.environ.copy()
        env["XIAOESKILL_JOBS_DIR"] = str(root)
        command = [sys.executable, str(SHARED_RUNTIME / "init_job.py"), "--job-dir", str(job), "--confirm-offline-backup"]
        result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
        assert_true(result.returncode == 0, f"job initializer failed: {result.stderr or result.stdout}")
        state = json.loads((job / "state.json").read_text(encoding="utf-8"))
        authorization = state.get("authorization")
        assert_true(isinstance(authorization, dict), "authorization receipt missing")
        assert_true(authorization == {"confirmed": True, "distribution": "prohibited", "scope": "personal_offline_backup"}, "authorization receipt is too broad or malformed")


def main() -> int:
    checks = (check_layout, check_docs_and_private_scan, check_configurable_paths, check_authorization_receipt)
    try:
        for check in checks:
            check()
            print(f"PASS {check.__name__}")
    except (AssertionError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    print("package verification passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
