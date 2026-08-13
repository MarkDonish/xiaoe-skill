#!/usr/bin/env python3
"""Focused offline integrity checks for the staged public package."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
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
PUBLIC_DOCS = {
    "AGENT_COMPATIBILITY.md",
    "INSTALLATION.md",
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
    docs = ROOT / "docs"
    assert_true(docs.is_dir(), "missing docs directory")
    assert_true({path.name for path in docs.iterdir() if path.is_file()} >= PUBLIC_DOCS, "public compatibility/install docs incomplete")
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
    assert_true(any(term in readme for term in ("多 Agent", "多智能体", "multi-agent")), "README missing Chinese multi-agent positioning")
    for term in ("Codex Browser", "Windows", "浏览器", "降级"):
        assert_true(term in readme, f"README missing required concept: {term}")

    compatibility = (ROOT / "docs" / "AGENT_COMPATIBILITY.md").read_text(encoding="utf-8")
    for term in ("Codex（优先）", "宿主原生 skill agent", "通用 agent", "能力契约", "CDP", "MEDIA_ACQUISITION_BLOCKED", "降级政策"):
        assert_true(term in compatibility, f"compatibility doc missing required concept: {term}")
    assert_true("onboarding prompt" in compatibility and "不要猜路径" in compatibility, "compatibility doc missing copyable onboarding guidance")

    installation = (ROOT / "docs" / "INSTALLATION.md").read_text(encoding="utf-8")
    for term in ("Windows 优先", "PowerShell", "py -3", "不猜", "发现", "验证", "XIAOESKILL_BROWSER_CDP_URL", "BROWSER_HLS_UNAVAILABLE"):
        assert_true(term in installation, f"installation doc missing required concept: {term}")

    customization = (ROOT / "CUSTOMIZATION.md").read_text(encoding="utf-8")
    for variable in (
        "XIAOESKILL_DATA_DIR",
        "XIAOESKILL_JOBS_DIR",
        "XIAOESKILL_WHISPER_MODEL",
        "XIAOESKILL_WHISPER_CLI",
        "XIAOESKILL_FFMPEG",
        "XIAOESKILL_FFPROBE",
        "XIAOESKILL_CHUNKER",
        "XIAOESKILL_PYTHON",
        "XIAOESKILL_BROWSER_CDP_URL",
        "XIAOESKILL_OBSIDIAN_VAULT",
        "XIAOESKILL_OBSIDIAN_MIRROR",
    ):
        assert_true(variable in customization, f"customization checklist missing {variable}")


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
        root = (Path(directory) / "jobs").resolve()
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


def check_cdp_endpoint_fails_closed() -> None:
    runtime = SHARED_RUNTIME / "hermes_bb_browser_hls_bridge.py"
    source = runtime.read_text(encoding="utf-8")
    assert_true("cdp_endpoint_required" in source, "Hermes bridge missing fail-closed CDP error")
    assert_true('p.add_argument("--cdp-url", default=None)' in source, "Hermes bridge has an implicit CDP default")
    with tempfile.TemporaryDirectory() as directory:
        root = (Path(directory) / "jobs").resolve()
        job = root / "course" / "replay"
        job.mkdir(parents=True)
        env = os.environ.copy()
        env.pop("XIAOESKILL_BROWSER_CDP_URL", None)
        env.pop("XIAOESKILL_DATA_DIR", None)
        env["XIAOESKILL_JOBS_DIR"] = str(root)
        command = [
            sys.executable,
            str(runtime),
            "--replay-id",
            "replay",
            "--job-dir",
            str(job),
            "--referer",
            "https://xet.pomoho.com/replay",
            "--confirm-offline-backup",
            "--dry-run",
        ]
        result = subprocess.run(command, env=env, capture_output=True, text=True, check=False)
        assert_true(result.returncode == 2, "Hermes bridge did not fail closed when CDP was unset")
        assert_true("cdp_endpoint_required" in result.stderr, "Hermes bridge returned the wrong unset-CDP error")


def check_symlinked_configured_roots_rejected() -> None:
    init_runtime = SHARED_RUNTIME / "init_job.py"
    hls_runtime = SHARED_RUNTIME / "authorized_hls_acquire.py"
    hermes_runtime = SHARED_RUNTIME / "hermes_bb_browser_hls_bridge.py"
    assemble_runtime = SHARED_RUNTIME / "assemble_chunk_summaries.py"
    for runtime in (init_runtime, hls_runtime, hermes_runtime, assemble_runtime):
        source = runtime.read_text(encoding="utf-8")
        assert_true("lstat()" in source and "S_ISLNK" in source, f"{runtime.name} does not inspect configured path components")
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory).resolve()
        data_real = base / "data-real"
        jobs_real = base / "jobs-real"
        data_link = base / "data-link"
        jobs_link = base / "jobs-link"
        parent_real = base / "parent-real"
        parent_link = base / "parent-link"
        data_real.mkdir()
        jobs_real.mkdir()
        parent_real.mkdir()
        (parent_real / "data").mkdir()
        (parent_real / "jobs").mkdir()
        try:
            os.symlink(data_real, data_link, target_is_directory=True)
            os.symlink(jobs_real, jobs_link, target_is_directory=True)
            os.symlink(parent_real, parent_link, target_is_directory=True)
        except (NotImplementedError, OSError):
            print("INFO symlink regression skipped: host cannot create directory symlinks")
            return

        cases = (
            (init_runtime, {"XIAOESKILL_DATA_DIR": str(data_link)}, data_link / "jobs" / "course" / "replay", "configured_data_root_path_is_symlinked_or_reparse_point"),
            (init_runtime, {"XIAOESKILL_DATA_DIR": str(data_real), "XIAOESKILL_JOBS_DIR": str(jobs_link)}, jobs_link / "course" / "replay", "configured_jobs_root_path_is_symlinked_or_reparse_point"),
            (init_runtime, {"XIAOESKILL_DATA_DIR": str(parent_link / "data")}, parent_link / "data" / "jobs" / "course" / "replay", "configured_data_root_path_is_symlinked_or_reparse_point"),
            (init_runtime, {"XIAOESKILL_DATA_DIR": str(data_real), "XIAOESKILL_JOBS_DIR": str(parent_link / "jobs")}, parent_link / "jobs" / "course" / "replay", "configured_jobs_root_path_is_symlinked_or_reparse_point"),
            (hls_runtime, {"XIAOESKILL_DATA_DIR": str(data_link)}, data_link / "jobs" / "course" / "replay", "UNSAFE_CONFIGURED_PATH"),
            (hls_runtime, {"XIAOESKILL_DATA_DIR": str(data_real), "XIAOESKILL_JOBS_DIR": str(jobs_link)}, jobs_link / "course" / "replay", "UNSAFE_CONFIGURED_PATH"),
            (hls_runtime, {"XIAOESKILL_DATA_DIR": str(parent_link / "data")}, parent_link / "data" / "jobs" / "course" / "replay", "UNSAFE_CONFIGURED_PATH"),
            (hls_runtime, {"XIAOESKILL_DATA_DIR": str(data_real), "XIAOESKILL_JOBS_DIR": str(parent_link / "jobs")}, parent_link / "jobs" / "course" / "replay", "UNSAFE_CONFIGURED_PATH"),
            (assemble_runtime, {"XIAOESKILL_DATA_DIR": str(data_link)}, data_link / "jobs" / "course" / "replay", "configured_data_root_path_is_symlinked_or_reparse_point"),
            (assemble_runtime, {"XIAOESKILL_DATA_DIR": str(data_real), "XIAOESKILL_JOBS_DIR": str(jobs_link)}, jobs_link / "course" / "replay", "configured_jobs_root_path_is_symlinked_or_reparse_point"),
            (assemble_runtime, {"XIAOESKILL_DATA_DIR": str(parent_link / "data")}, parent_link / "data" / "jobs" / "course" / "replay", "configured_data_root_path_is_symlinked_or_reparse_point"),
            (assemble_runtime, {"XIAOESKILL_DATA_DIR": str(data_real), "XIAOESKILL_JOBS_DIR": str(parent_link / "jobs")}, parent_link / "jobs" / "course" / "replay", "configured_jobs_root_path_is_symlinked_or_reparse_point"),
            (hermes_runtime, {"XIAOESKILL_DATA_DIR": str(data_link), "XIAOESKILL_BROWSER_CDP_URL": "http://127.0.0.1:1"}, data_link / "jobs" / "course" / "replay", "configured_data_root_path_is_symlinked_or_reparse_point"),
            (hermes_runtime, {"XIAOESKILL_DATA_DIR": str(data_real), "XIAOESKILL_JOBS_DIR": str(jobs_link), "XIAOESKILL_BROWSER_CDP_URL": "http://127.0.0.1:1"}, jobs_link / "course" / "replay", "configured_jobs_root_path_is_symlinked_or_reparse_point"),
            (hermes_runtime, {"XIAOESKILL_DATA_DIR": str(parent_link / "data"), "XIAOESKILL_BROWSER_CDP_URL": "http://127.0.0.1:1"}, parent_link / "data" / "jobs" / "course" / "replay", "configured_data_root_path_is_symlinked_or_reparse_point"),
            (hermes_runtime, {"XIAOESKILL_DATA_DIR": str(data_real), "XIAOESKILL_JOBS_DIR": str(parent_link / "jobs"), "XIAOESKILL_BROWSER_CDP_URL": "http://127.0.0.1:1"}, parent_link / "jobs" / "course" / "replay", "configured_jobs_root_path_is_symlinked_or_reparse_point"),
        )
        for runtime, configured, job, marker in cases:
            env = os.environ.copy()
            env.pop("XIAOESKILL_DATA_DIR", None)
            env.pop("XIAOESKILL_JOBS_DIR", None)
            env.update(configured)
            command = [sys.executable, str(runtime), "--job-dir", str(job)]
            if runtime == hermes_runtime:
                command.extend([
                    "--replay-id",
                    "replay",
                    "--referer",
                    "https://xet.pomoho.com/replay",
                    "--confirm-offline-backup",
                    "--dry-run",
                ])
            result = subprocess.run(command, env=env, input="{}\n", capture_output=True, text=True, check=False)
            combined = result.stdout + result.stderr
            assert_true(result.returncode == 2, f"{runtime.name} accepted a symlinked configured root")
            assert_true(marker in combined, f"{runtime.name} returned no symlink-root rejection marker")

        node = shutil.which("node")
        if node is not None:
            bridge = SHARED_RUNTIME / "browser_hls_bridge.mjs"
            module_url = json.dumps(bridge.resolve().as_uri())
            jobs_roots = (jobs_link, parent_link / "jobs")
            for jobs_path in jobs_roots:
                jobs_root = json.dumps(str(jobs_path))
                job_dir = json.dumps(str(jobs_path / "course" / "replay"))
                script = f"""
import {{ startAuthorizedHlsAcquire }} from {module_url};
process.env.XIAOESKILL_DATA_DIR = {json.dumps(str(data_real))};
process.env.XIAOESKILL_JOBS_DIR = {jobs_root};
try {{
  startAuthorizedHlsAcquire({{ inventory: {{ assets: [{{ url: "https://xiaoeknow.com/replay.m3u8" }}] }}, jobDir: {job_dir}, referer: "https://xet.pomoho.com/replay" }});
  process.exit(20);
}} catch (error) {{
if (!String(error).includes("configured jobs root path is symlinked or unsafe")) process.exit(21);
}}
"""
                result = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, check=False)
                assert_true(result.returncode == 0, f"browser bridge accepted a symlinked jobs root: {result.stderr or result.stdout}")


def check_windows_python_launch_contract() -> None:
    runtime = SHARED_RUNTIME / "browser_hls_bridge.mjs"
    source = runtime.read_text(encoding="utf-8")
    assert_true("isReparsePoint" in source, "browser bridge has no Windows reparse-point check")
    assert_true('return { executable: "py", args: ["-3"] };' in source, "Windows Python launcher is not py plus -3")
    assert_true("launch.executable" in source and "...launch.args" in source, "Python launcher arguments are not passed separately")
    node = shutil.which("node")
    if node is None:
        print("INFO Node.js not found: Windows Python launch covered by static contract checks")
        return
    module_url = json.dumps(runtime.resolve().as_uri())
    configured_path = json.dumps(r"C:\Program Files\Python311\python.exe")
    script = f"""
import {{ resolvePythonLaunch }} from {module_url};
const win = resolvePythonLaunch({{ platform: "win32" }});
if (win.executable !== "py" || win.args.length !== 1 || win.args[0] !== "-3") process.exit(10);
const configured = resolvePythonLaunch({{ platform: "win32", configured: {configured_path} }});
if (configured.executable !== {configured_path} || configured.args.length !== 0) process.exit(11);
"""
    result = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, check=False)
    assert_true(result.returncode == 0, f"Node Python launch regression failed: {result.stderr or result.stdout}")


def check_missing_python_launcher_is_sanitized() -> None:
    node = shutil.which("node")
    if node is None:
        print("INFO Node.js not found: missing-launcher regression skipped")
        return
    runtime = SHARED_RUNTIME / "browser_hls_bridge.mjs"
    with tempfile.TemporaryDirectory() as directory:
        base = Path(directory).resolve()
        jobs = base / "jobs"
        job = jobs / "course" / "replay"
        job.mkdir(parents=True)
        missing = str(base / "missing launcher" / "python.exe")
        module_url = json.dumps(runtime.resolve().as_uri())
        jobs_path = json.dumps(str(jobs))
        job_path = json.dumps(str(job))
        missing_path = json.dumps(missing)
        script = f"""
import {{ startAuthorizedHlsAcquire }} from {module_url};
process.env.XIAOESKILL_JOBS_DIR = {jobs_path};
const controller = startAuthorizedHlsAcquire({{
  inventory: {{ assets: [{{ url: "https://xiaoeknow.com/replay.m3u8" }}] }},
  jobDir: {job_path},
  referer: "https://xet.pomoho.com/replay",
  python: {missing_path},
}});
const result = await controller.wait();
const poll = controller.poll();
const events = poll.events;
if (result.success || result.errorCode !== "python_launcher_unavailable") process.exit(30);
if (!events.some((event) => event.code === "python_launcher_unavailable")) process.exit(31);
if (poll.running || poll.exitCode !== null) process.exit(32);
"""
        result = subprocess.run([node, "--input-type=module", "-e", script], capture_output=True, text=True, check=False)
        output = result.stdout + result.stderr
        assert_true(result.returncode == 0, f"missing Python launcher regression failed: {output}")
        assert_true(missing not in output, "missing Python launcher path leaked to output")


def main() -> int:
    checks = (
        check_layout,
        check_docs_and_private_scan,
        check_configurable_paths,
        check_authorization_receipt,
        check_cdp_endpoint_fails_closed,
        check_symlinked_configured_roots_rejected,
        check_windows_python_launch_contract,
        check_missing_python_launcher_is_sanitized,
    )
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
