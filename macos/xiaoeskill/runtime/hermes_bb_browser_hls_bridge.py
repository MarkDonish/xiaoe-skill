#!/usr/bin/env python3
"""Probe one playable Xiaoetong replay and bridge one observed HLS URL in memory.

This is a Hermes-side replacement for Codex's pageAssets handoff. It uses the
already-running login-state Chrome only after explicit personal-offline-backup
confirmation, observes requests during a short normal playback sample, and
never emits or persists URLs, headers, cookies, tokens, or response bodies.
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

import websocket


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


def emit(payload: dict[str, object], *, error: bool = False) -> None:
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True), file=sys.stderr if error else sys.stdout, flush=True)


def fail(code: str) -> int:
    emit({"event": "error", "code": code}, error=True)
    return 2


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replay-id", required=True)
    p.add_argument("--job-dir", required=True)
    p.add_argument("--referer", required=True)
    p.add_argument("--cdp-url", default=None)
    p.add_argument("--probe-seconds", type=float, default=4.0)
    p.add_argument("--confirm-offline-backup", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    return p.parse_args()


def validate_scope(args: argparse.Namespace) -> None:
    if not args.confirm_offline_backup:
        raise ValueError("offline_backup_confirmation_required")
    cdp_url = args.cdp_url
    if cdp_url is None:
        cdp_url = os.environ.get("XIAOESKILL_BROWSER_CDP_URL")
    if not isinstance(cdp_url, str) or not cdp_url.strip():
        raise ValueError("cdp_endpoint_required")
    parsed_cdp = urlsplit(cdp_url.strip())
    if parsed_cdp.scheme not in {"http", "https"} or not parsed_cdp.netloc:
        raise ValueError("invalid_cdp_endpoint")
    args.cdp_url = cdp_url.strip()
    root = jobs_root()
    try:
        lexical = validate_path_components(Path(args.job_dir).expanduser(), "job directory")
    except ValueError as exc:
        raise ValueError("invalid_job_dir") from exc
    job = lexical.resolve()
    if not job.is_dir() or not job.is_relative_to(root) or job == root:
        raise ValueError("invalid_job_dir")
    referer = urlsplit(args.referer)
    if referer.scheme != "https" or not referer.hostname or "xet.pomoho.com" not in referer.hostname:
        raise ValueError("unsafe_referer")
    if not 1.0 <= args.probe_seconds <= 15.0:
        raise ValueError("probe_duration_out_of_bounds")


def targets(cdp_url: str, replay_id: str) -> dict[str, str]:
    base = cdp_url.rstrip("/")
    with urllib.request.urlopen(base + "/json/list", timeout=5) as response:
        rows = json.load(response)
    matches = [
        row for row in rows
        if row.get("type") == "page"
        and replay_id in str(row.get("url", ""))
        and isinstance(row.get("webSocketDebuggerUrl"), str)
    ]
    if len(matches) != 1:
        raise RuntimeError("replay_target_count_not_one")
    return {"ws": matches[0]["webSocketDebuggerUrl"], "url": matches[0]["url"]}


def cdp_call(ws: websocket.WebSocket, counter: list[int], method: str, params: dict[str, object] | None = None, await_promise: bool = False) -> None:
    counter[0] += 1
    message: dict[str, object] = {"id": counter[0], "method": method}
    if params:
        message["params"] = params
    if await_promise:
        message["method"] = "Runtime.evaluate"
    ws.send(json.dumps(message))


def observe_hls(ws_url: str, probe_seconds: float) -> list[str]:
    ws = websocket.create_connection(ws_url, timeout=1)
    counter = [0]
    observed: set[str] = set()
    try:
        cdp_call(ws, counter, "Network.enable")
        cdp_call(ws, counter, "Runtime.evaluate", {"expression": "JSON.stringify((()=>{const v=document.querySelector('video'); return v ? {found:true, paused:v.paused, time:v.currentTime, duration:v.duration} : {found:false}})())", "returnByValue": True})
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            try:
                json.loads(ws.recv())
            except (TimeoutError, websocket.WebSocketTimeoutException):
                break
        expression = """(async()=>{const v=document.querySelector('video');if(!v||!Number.isFinite(v.duration))return 'video_unavailable';const wasPaused=v.paused;const t=v.currentTime;if(wasPaused)await v.play();await new Promise(r=>setTimeout(r,3500));if(wasPaused){v.pause();try{v.currentTime=t}catch{}}return 'probe_ok'})()"""
        cdp_call(ws, counter, "Runtime.evaluate", {"expression": expression, "awaitPromise": True, "returnByValue": True})
        deadline = time.monotonic() + probe_seconds + 6
        while time.monotonic() < deadline:
            try:
                event = json.loads(ws.recv())
            except (TimeoutError, websocket.WebSocketTimeoutException):
                continue
            params = event.get("params", {})
            request = params.get("request", {}) if isinstance(params, dict) else {}
            url = request.get("url") if isinstance(request, dict) else None
            if isinstance(url, str) and ".m3u8" in url.lower() and url.startswith("https://"):
                observed.add(url)
        return list(observed)
    finally:
        ws.close()


def bridge(url: str, args: argparse.Namespace) -> int:
    request = json.dumps({"url": url, "referer": args.referer}, ensure_ascii=False).encode("utf-8")
    downloader = Path(__file__).with_name("authorized_hls_acquire.py")
    result = subprocess.run([sys.executable, str(downloader), "--job-dir", str(Path(args.job_dir).resolve())], input=request, capture_output=True, timeout=3600, check=False)
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        allowed = {"event", "state", "playlist_duration_seconds", "size_bytes", "segment_count", "secret_material_persisted", "audio_only", "bandwidth", "downloaded_bytes", "resumed_segments"}
        emit({key: value for key, value in event.items() if key in allowed})
    if result.returncode != 0:
        emit({"event": "error", "code": "authorized_hls_acquisition_failed"}, error=True)
        return 2
    return 0


def main() -> int:
    args = parse_args()
    try:
        validate_scope(args)
    except ValueError as exc:
        return fail(str(exc))
    try:
        target = targets(args.cdp_url, args.replay_id)
        urls = list(dict.fromkeys(observe_hls(target["ws"], args.probe_seconds)))
    except (OSError, RuntimeError, TimeoutError, websocket.WebSocketException):
        return fail("browser_media_probe_failed")
    if len(urls) != 1:
        return fail("hls_candidate_count_not_one")
    media = urlsplit(urls[0])
    if media.hostname is None or "xiaoeknow.com" not in media.hostname:
        return fail("unexpected_media_host")
    emit({"event": "candidate_observed", "candidate_count": 1, "host": media.hostname})
    if args.dry_run:
        return 0
    return bridge(urls[0], args)


if __name__ == "__main__":
    raise SystemExit(main())
