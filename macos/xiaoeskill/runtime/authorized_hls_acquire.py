#!/usr/bin/env python3
"""Download one authorized clear-HLS replay without persisting session material."""

from __future__ import annotations

import argparse
import concurrent.futures
import functools
import hashlib
import ipaddress
import json
import os
import shutil
import socket
import stat
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class AcquisitionError(ValueError):
    def __init__(self, code: str, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


def validate_path_components(path: Path, label: str) -> Path:
    lexical = Path(os.path.abspath(path))
    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    for component in (lexical, *lexical.parents):
        try:
            metadata = component.lstat()
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise AcquisitionError("UNSAFE_CONFIGURED_PATH", f"{label} path is uninspectable") from exc
        if stat.S_ISLNK(metadata.st_mode) or (
            os.name == "nt"
            and bool(getattr(metadata, "st_file_attributes", 0) & reparse_flag)
        ):
            raise AcquisitionError("UNSAFE_CONFIGURED_PATH", f"{label} path is symlinked or reparse-pointed")
    return lexical


def configured_root(raw_value: str, label: str) -> Path:
    candidate = Path(raw_value).expanduser()
    try:
        lexical = validate_path_components(candidate, f"configured {label} root")
    except AcquisitionError as exc:
        raise AcquisitionError(exc.code, f"configured {label} root is unsafe") from exc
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


MAX_REQUEST_BYTES = 32 * 1024
MAX_PLAYLIST_BYTES = 4 * 1024 * 1024
DEFAULT_MAX_SEGMENT_BYTES = 256 * 1024 * 1024
DEFAULT_MAX_TOTAL_BYTES = 12 * 1024 * 1024 * 1024
BLOCKED_PLAYLIST_TAGS = (
    "#EXT-X-SESSION-KEY",
    "#EXT-X-BYTERANGE",
    "#EXT-X-I-FRAMES-ONLY",
    "#EXT-X-MAP",
)
TUN_FAKE_IP_NETWORKS = (ipaddress.ip_network("198.18.0.0/15"),)


@dataclass(frozen=True)
class Segment:
    sequence: int
    uri: str
    duration_seconds: float
    suffix: str


@dataclass(frozen=True)
class MediaPlaylist:
    segments: tuple[Segment, ...]
    duration_seconds: float
    fingerprint: str


def atomic_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def load_object(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise AcquisitionError("INVALID_STATE", "expected a JSON object")
    return data


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def emit(event: str, **payload: Any) -> None:
    print(json.dumps({"event": event, **payload}, ensure_ascii=False, sort_keys=True), flush=True)


def safe_job_dir(value: str) -> Path:
    root = jobs_root()
    requested = Path(value).expanduser()
    try:
        lexical = validate_path_components(requested, "job directory")
    except AcquisitionError as exc:
        raise AcquisitionError("INVALID_JOB", "job directory is unavailable or unsafe") from exc
    job = lexical.resolve()
    if not job.is_dir():
        raise AcquisitionError("INVALID_JOB", "job directory is unavailable or unsafe")
    if not job.is_relative_to(root) or job == root:
        raise AcquisitionError("INVALID_JOB", "job directory is outside the xiaoeskill jobs root")
    return job


def require_authorization(job: Path) -> dict[str, Any]:
    state_path = job / "state.json"
    if not state_path.is_file() or state_path.is_symlink():
        raise AcquisitionError("AUTHORIZATION_REQUIRED", "job state has no authorization receipt")
    state = load_object(state_path)
    authorization = state.get("authorization")
    valid = (
        isinstance(authorization, dict)
        and authorization.get("confirmed") is True
        and authorization.get("scope") == "personal_offline_backup"
        and authorization.get("distribution") == "prohibited"
    )
    if not valid:
        raise AcquisitionError(
            "AUTHORIZATION_REQUIRED",
            "personal offline-backup authorization is not confirmed",
        )
    return state


def read_request() -> dict[str, str]:
    raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
    if len(raw) > MAX_REQUEST_BYTES:
        raise AcquisitionError("INVALID_REQUEST", "stdin request exceeds the size limit")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AcquisitionError("INVALID_REQUEST", "stdin request is not valid JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("url"), str):
        raise AcquisitionError("INVALID_REQUEST", "stdin request has no URL")
    referer = payload.get("referer")
    if referer is not None and not isinstance(referer, str):
        raise AcquisitionError("INVALID_REQUEST", "referer must be a string")
    return {"url": payload["url"], "referer": referer or ""}


def validate_public_https_url(value: str) -> str:
    parsed = urllib.parse.urlsplit(value)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise AcquisitionError("UNSAFE_URL_SCHEME", "only public HTTPS media URLs are allowed")
    if parsed.username or parsed.password or parsed.fragment:
        raise AcquisitionError("UNSAFE_URL_CREDENTIALS", "embedded credentials and fragments are not allowed")
    try:
        literal = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        literal = None
    if literal is not None and not literal.is_global:
        raise AcquisitionError("UNSAFE_URL_LITERAL", "private or reserved network destinations are blocked")
    return urllib.parse.urlunsplit(parsed)


@functools.lru_cache(maxsize=256)
def validate_resolved_host(value: str) -> None:
    host = urllib.parse.urlsplit(value).hostname
    if not host:
        raise AcquisitionError("UNSAFE_URL_HOST", "media host is unavailable")
    try:
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise AcquisitionError("NETWORK_DNS_FAILED", "media host lookup failed", retryable=True) from exc
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        allowed_fake_ip = any(ip in network for network in TUN_FAKE_IP_NETWORKS)
        if not ip.is_global and not allowed_fake_ip:
            raise AcquisitionError("UNSAFE_URL_RESOLUTION", "media host resolved to a non-public address")


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        validate_public_https_url(newurl)
        validate_resolved_host(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def build_opener() -> urllib.request.OpenerDirector:
    context = ssl.create_default_context()
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        SafeRedirectHandler(),
        urllib.request.HTTPSHandler(context=context),
    )


def request_headers(referer: str, accept: str) -> dict[str, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 xiaoeskill-public/1",
        "Accept": accept,
    }
    if referer:
        validated = validate_public_https_url(referer)
        headers["Referer"] = validated
    return headers


def fetch_bytes(url: str, referer: str, timeout: float, limit: int) -> bytes:
    validated = validate_public_https_url(url)
    validate_resolved_host(validated)
    request = urllib.request.Request(
        validated,
        headers=request_headers(referer, "*/*"),
        method="GET",
    )
    try:
        with build_opener().open(request, timeout=timeout) as response:
            final_url = validate_public_https_url(response.geturl())
            validate_resolved_host(final_url)
            content = response.read(limit + 1)
    except urllib.error.HTTPError as exc:
        raise AcquisitionError(
            "NETWORK_HTTP_FAILED",
            f"media request returned HTTP {exc.code}",
            retryable=500 <= exc.code < 600,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise AcquisitionError("NETWORK_REQUEST_FAILED", "media request failed", retryable=True) from exc
    if len(content) > limit:
        raise AcquisitionError("RESPONSE_TOO_LARGE", "media response exceeds the configured limit")
    return content


def fetch_playlist(url: str, referer: str, timeout: float) -> str:
    content = fetch_bytes(url, referer, timeout, MAX_PLAYLIST_BYTES)
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise AcquisitionError("INVALID_PLAYLIST", "playlist is not UTF-8 text") from exc
    if "#EXTM3U" not in text[:128]:
        raise AcquisitionError("INVALID_PLAYLIST", "response is not an HLS playlist")
    return text


def parse_attribute_list(value: str) -> dict[str, str]:
    result: dict[str, str] = {}
    current: list[str] = []
    quoted = False
    items: list[str] = []
    for char in value:
        if char == '"':
            quoted = not quoted
        if char == "," and not quoted:
            items.append("".join(current))
            current = []
        else:
            current.append(char)
    items.append("".join(current))
    for item in items:
        key, separator, raw = item.partition("=")
        if separator:
            result[key.strip().upper()] = raw.strip().strip('"')
    return result


def select_playlist_uri(text: str, base_url: str) -> tuple[str, dict[str, Any]] | None:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    audio_candidates: list[tuple[str, dict[str, Any]]] = []
    variants: list[tuple[str, dict[str, Any]]] = []
    for line in lines:
        if line.startswith("#EXT-X-MEDIA:"):
            attrs = parse_attribute_list(line.split(":", 1)[1])
            if attrs.get("TYPE") == "AUDIO" and attrs.get("URI"):
                score = int(attrs.get("DEFAULT") == "YES") * 2 + int(attrs.get("AUTOSELECT") == "YES")
                audio_candidates.append(
                    (
                        urllib.parse.urljoin(base_url, attrs["URI"]),
                        {"audio_only": True, "selection_score": score},
                    )
                )
    for index, line in enumerate(lines):
        if not line.startswith("#EXT-X-STREAM-INF:"):
            continue
        attrs = parse_attribute_list(line.split(":", 1)[1])
        next_uri = lines[index + 1] if index + 1 < len(lines) else ""
        if next_uri.startswith("#"):
            next_uri = ""
        if next_uri:
            try:
                bandwidth = int(attrs.get("BANDWIDTH", "0"))
            except ValueError:
                bandwidth = 0
            variants.append(
                (
                    urllib.parse.urljoin(base_url, next_uri),
                    {"audio_only": False, "bandwidth": bandwidth},
                )
            )
    if audio_candidates:
        return max(audio_candidates, key=lambda item: item[1]["selection_score"])
    if variants:
        positive = [item for item in variants if item[1]["bandwidth"] > 0]
        return min(positive or variants, key=lambda item: item[1]["bandwidth"])
    return None


def segment_suffix(uri: str) -> str:
    suffix = Path(urllib.parse.urlsplit(uri).path).suffix.lower()
    return suffix if suffix in {".ts", ".aac", ".mp3", ".m4s", ".mp4"} else ".bin"


def playlist_fingerprint(durations: list[float], suffixes: list[str]) -> str:
    normalized = {
        "durations_ms": [round(value * 1000) for value in durations],
        "suffixes": suffixes,
        "segment_count": len(durations),
    }
    encoded = json.dumps(normalized, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def parse_media_playlist(text: str, base_url: str) -> MediaPlaylist:
    upper = text.upper()
    for tag in BLOCKED_PLAYLIST_TAGS:
        if tag in upper:
            raise AcquisitionError("UNSUPPORTED_OR_ENCRYPTED_HLS", f"playlist contains blocked tag {tag}")
    for line in upper.splitlines():
        if line.startswith("#EXT-X-KEY:") and "METHOD=NONE" not in line:
            raise AcquisitionError("ENCRYPTED_HLS_BLOCKED", "encrypted HLS is not supported")
    if "#EXT-X-ENDLIST" not in upper:
        raise AcquisitionError("PLAYLIST_NOT_VOD", "playlist is not a finite VOD replay")

    segments: list[Segment] = []
    pending_duration: float | None = None
    for line in (raw.strip() for raw in text.splitlines()):
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            raw_duration = line.split(":", 1)[1].split(",", 1)[0]
            try:
                pending_duration = float(raw_duration)
            except ValueError as exc:
                raise AcquisitionError("INVALID_PLAYLIST", "segment duration is invalid") from exc
            continue
        if line.startswith("#"):
            continue
        if pending_duration is None:
            continue
        uri = validate_public_https_url(urllib.parse.urljoin(base_url, line))
        segments.append(
            Segment(
                sequence=len(segments),
                uri=uri,
                duration_seconds=pending_duration,
                suffix=segment_suffix(uri),
            )
        )
        pending_duration = None

    if not segments:
        raise AcquisitionError("INVALID_PLAYLIST", "playlist has no media segments")
    if len(segments) > 50_000:
        raise AcquisitionError("PLAYLIST_TOO_LARGE", "playlist segment count exceeds the safety limit")
    durations = [segment.duration_seconds for segment in segments]
    suffixes = [segment.suffix for segment in segments]
    return MediaPlaylist(
        segments=tuple(segments),
        duration_seconds=sum(durations),
        fingerprint=playlist_fingerprint(durations, suffixes),
    )


def resolve_media_playlist(
    initial_url: str,
    referer: str,
    timeout: float,
) -> tuple[MediaPlaylist, dict[str, Any]]:
    current_url = validate_public_https_url(initial_url)
    selection: dict[str, Any] = {"audio_only": False, "bandwidth": "信息缺失"}
    for _ in range(3):
        text = fetch_playlist(current_url, referer, timeout)
        selected = select_playlist_uri(text, current_url)
        if selected is None:
            return parse_media_playlist(text, current_url), selection
        current_url, selection = selected
    raise AcquisitionError("PLAYLIST_NESTING_EXCEEDED", "playlist nesting exceeds the safety limit")


def part_path(parts_dir: Path, segment: Segment) -> Path:
    return parts_dir / f"segment-{segment.sequence:06d}{segment.suffix}"


def ensure_safe_directory(path: Path) -> None:
    if path.exists():
        if not path.is_dir() or path.is_symlink():
            raise AcquisitionError("UNSAFE_JOB_PATH", "job working directory is unsafe")
        return
    path.mkdir(parents=True, exist_ok=False)


def write_limited_response(response: Any, temporary: Path, limit: int) -> int:
    total = 0
    with temporary.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise AcquisitionError(
                    "RESPONSE_TOO_LARGE",
                    "media response exceeds the configured limit",
                )
            handle.write(chunk)
        handle.flush()
        os.fsync(handle.fileno())
    return total


def fetch_to_path(
    url: str,
    referer: str,
    timeout: float,
    limit: int,
    destination: Path,
) -> int:
    validated = validate_public_https_url(url)
    validate_resolved_host(validated)
    request = urllib.request.Request(
        validated,
        headers=request_headers(referer, "*/*"),
        method="GET",
    )
    temporary = destination.with_name(
        f".{destination.name}.tmp-{os.getpid()}-{threading.get_ident()}"
    )
    try:
        with build_opener().open(request, timeout=timeout) as response:
            final_url = validate_public_https_url(response.geturl())
            validate_resolved_host(final_url)
            total = write_limited_response(response, temporary, limit)
    except urllib.error.HTTPError as exc:
        temporary.unlink(missing_ok=True)
        raise AcquisitionError(
            "NETWORK_HTTP_FAILED",
            f"media request returned HTTP {exc.code}",
            retryable=500 <= exc.code < 600,
        ) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        temporary.unlink(missing_ok=True)
        raise AcquisitionError("NETWORK_REQUEST_FAILED", "media request failed", retryable=True) from exc
    except AcquisitionError:
        temporary.unlink(missing_ok=True)
        raise
    if total <= 0:
        temporary.unlink(missing_ok=True)
        raise AcquisitionError("EMPTY_SEGMENT", "media segment is empty", retryable=True)
    temporary.replace(destination)
    return total


def download_segment(
    segment: Segment,
    parts_dir: Path,
    referer: str,
    timeout: float,
    max_segment_bytes: int,
) -> tuple[int, int, bool]:
    destination = part_path(parts_dir, segment)
    if destination.is_file() and destination.stat().st_size > 0 and not destination.is_symlink():
        return segment.sequence, destination.stat().st_size, True
    last_error: AcquisitionError | None = None
    for attempt in range(3):
        try:
            size = fetch_to_path(
                segment.uri,
                referer,
                timeout,
                max_segment_bytes,
                destination,
            )
            return segment.sequence, size, False
        except AcquisitionError as exc:
            last_error = exc
            if not exc.retryable or attempt == 2:
                break
            time.sleep(0.5 * (attempt + 1))
    assert last_error is not None
    raise last_error


def download_segments(
    playlist: MediaPlaylist,
    work_dir: Path,
    referer: str,
    workers: int,
    timeout: float,
    max_segment_bytes: int,
    max_total_bytes: int,
) -> tuple[list[Path], int, int]:
    parts_dir = work_dir / "parts"
    ensure_safe_directory(parts_dir)
    completed_count = 0
    total_bytes = 0
    resumed_count = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(
                download_segment,
                segment,
                parts_dir,
                referer,
                timeout,
                max_segment_bytes,
            ): segment
            for segment in playlist.segments
        }
        try:
            for future in concurrent.futures.as_completed(futures):
                _, size, resumed = future.result()
                total_bytes += size
                if total_bytes > max_total_bytes:
                    raise AcquisitionError("DOWNLOAD_TOO_LARGE", "download exceeds the total size limit")
                completed_count += 1
                resumed_count += int(resumed)
                if completed_count == 1 or completed_count % 20 == 0 or completed_count == len(futures):
                    emit(
                        "download_progress",
                        completed_segments=completed_count,
                        total_segments=len(futures),
                        downloaded_bytes=total_bytes,
                        resumed_segments=resumed_count,
                    )
        except Exception:
            for pending in futures:
                pending.cancel()
            raise
    paths = [part_path(parts_dir, segment) for segment in playlist.segments]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise AcquisitionError("SEGMENT_SET_INCOMPLETE", "downloaded segment set is incomplete")
    return paths, total_bytes, resumed_count


def output_suffix(playlist: MediaPlaylist) -> str:
    suffixes = {segment.suffix for segment in playlist.segments}
    if len(suffixes) != 1:
        raise AcquisitionError("MIXED_SEGMENT_TYPES", "playlist contains mixed segment types")
    suffix = next(iter(suffixes))
    if suffix not in {".ts", ".aac", ".mp3"}:
        raise AcquisitionError("UNSUPPORTED_SEGMENT_TYPE", "playlist segment type is unsupported")
    return suffix


def concatenate_media(
    job: Path,
    playlist: MediaPlaylist,
    parts: list[Path],
) -> Path:
    media_dir = job / "media"
    ensure_safe_directory(media_dir)
    suffix = output_suffix(playlist)
    output = media_dir / f"source{suffix}"
    temporary = media_dir / f".source{suffix}.tmp-{os.getpid()}"
    with temporary.open("wb") as target:
        for part in parts:
            with part.open("rb") as source:
                shutil.copyfileobj(source, target, length=1024 * 1024)
        target.flush()
        os.fsync(target.fileno())
    if not temporary.is_file() or temporary.stat().st_size == 0:
        temporary.unlink(missing_ok=True)
        raise AcquisitionError("CONCATENATION_FAILED", "local HLS segments could not be combined")
    temporary.replace(output)
    return output


def update_state(job: Path, payload: dict[str, Any], **changes: Any) -> None:
    payload.update(changes)
    payload.setdefault("schema_version", 2)
    atomic_json(job / "state.json", payload)


def prepare_acquisition(
    job: Path,
    state: dict[str, Any],
    playlist: MediaPlaylist,
    selection: dict[str, Any],
) -> Path:
    work_dir = job / "media" / ".hls-work"
    receipt_path = job / "media" / "acquisition.json"
    ensure_safe_directory(job / "media")
    if receipt_path.is_symlink():
        raise AcquisitionError("UNSAFE_JOB_PATH", "acquisition receipt path is unsafe")
    if receipt_path.is_file():
        receipt = load_object(receipt_path)
        previous = receipt.get("playlist_fingerprint")
        if previous and previous != playlist.fingerprint and work_dir.exists():
            raise AcquisitionError("PLAYLIST_CHANGED", "existing resumable parts belong to another playlist")
    ensure_safe_directory(work_dir)
    receipt = {
        "schema_version": 1,
        "status": "DOWNLOADING",
        "source_kind": "authorized_hls_same_session",
        "playlist_fingerprint": playlist.fingerprint,
        "playlist_duration_seconds": playlist.duration_seconds,
        "segment_count": len(playlist.segments),
        "selection": selection,
        "secret_material_persisted": False,
    }
    atomic_json(receipt_path, receipt)
    state.pop("acquisition_error", None)
    update_state(
        job,
        state,
        state="MEDIA_ACQUISITION_RUNNING",
        last_completed_stage="AUTHORIZED_HLS_CLASSIFIED",
        next_action="download_clear_hls_segments",
        media_acquisition=receipt,
    )
    return work_dir


def finalize(
    job: Path,
    state: dict[str, Any],
    playlist: MediaPlaylist,
    selection: dict[str, Any],
    media: Path,
    downloaded_bytes: int,
    resumed_segments: int,
    work_dir: Path,
) -> dict[str, Any]:
    receipt = {
        "schema_version": 1,
        "status": "DOWNLOADED_PENDING_MEDIA_PROBE",
        "source_kind": "authorized_hls_same_session",
        "file": str(media.relative_to(job)),
        "size_bytes": media.stat().st_size,
        "sha256": sha256(media),
        "playlist_fingerprint": playlist.fingerprint,
        "playlist_duration_seconds": playlist.duration_seconds,
        "media_duration_seconds": "信息缺失",
        "duration_delta_seconds": "信息缺失",
        "segment_count": len(playlist.segments),
        "downloaded_bytes": downloaded_bytes,
        "resumed_segments": resumed_segments,
        "streams": "信息缺失",
        "selection": selection,
        "media_probe_required": True,
        "secret_material_persisted": False,
    }
    atomic_json(job / "media" / "source.json", receipt)
    atomic_json(job / "media" / "acquisition.json", receipt)
    update_state(
        job,
        state,
        state="MEDIA_DOWNLOADED",
        last_completed_stage="AUTHORIZED_HLS_DOWNLOADED",
        next_action="extract_audio_and_verify_playlist_duration",
        media=receipt,
        media_acquisition=receipt,
    )
    shutil.rmtree(work_dir)
    return receipt


def acquire(args: argparse.Namespace) -> dict[str, Any]:
    job = safe_job_dir(args.job_dir)
    state = require_authorization(job)
    request = read_request()
    initial_url = validate_public_https_url(request["url"])
    referer = request["referer"]
    emit("playlist_probe_started")
    playlist, selection = resolve_media_playlist(initial_url, referer, args.timeout_seconds)
    output_suffix(playlist)
    emit(
        "playlist_ready",
        segment_count=len(playlist.segments),
        duration_seconds=playlist.duration_seconds,
        audio_only=bool(selection.get("audio_only")),
        bandwidth=selection.get("bandwidth", "信息缺失"),
    )
    work_dir = prepare_acquisition(job, state, playlist, selection)
    parts, downloaded_bytes, resumed_segments = download_segments(
        playlist,
        work_dir,
        referer,
        args.workers,
        args.timeout_seconds,
        args.max_segment_bytes,
        args.max_total_bytes,
    )
    emit("concatenation_started", segment_count=len(parts))
    media = concatenate_media(job, playlist, parts)
    receipt = finalize(
        job,
        state,
        playlist,
        selection,
        media,
        downloaded_bytes,
        resumed_segments,
        work_dir,
    )
    emit(
        "complete",
        state="MEDIA_DOWNLOADED",
        playlist_duration_seconds=receipt["playlist_duration_seconds"],
        size_bytes=receipt["size_bytes"],
        segment_count=receipt["segment_count"],
        secret_material_persisted=False,
    )
    return receipt


def mark_failure(job_value: str | None, error: AcquisitionError) -> None:
    if not job_value:
        return
    try:
        job = safe_job_dir(job_value)
        state = load_object(job / "state.json")
    except (OSError, json.JSONDecodeError, AcquisitionError):
        return
    terminal = error.code.startswith("UNSAFE_URL_") or error.code in {
        "AUTHORIZATION_REQUIRED",
        "ENCRYPTED_HLS_BLOCKED",
        "UNSUPPORTED_OR_ENCRYPTED_HLS",
        "PLAYLIST_NOT_VOD",
    }
    update_state(
        job,
        state,
        state="NEEDS_USER_ACTION" if terminal else "FAILED_RETRYABLE",
        last_completed_stage=state.get("last_completed_stage", "MEDIA_ACQUISITION_PENDING"),
        next_action="review_acquisition_blocker" if terminal else "retry_with_fresh_browser_media_probe",
        acquisition_error={"code": error.code, "retryable": error.retryable},
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-dir", required=True)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    parser.add_argument("--max-segment-bytes", type=int, default=DEFAULT_MAX_SEGMENT_BYTES)
    parser.add_argument("--max-total-bytes", type=int, default=DEFAULT_MAX_TOTAL_BYTES)
    args = parser.parse_args()
    if not 1 <= args.workers <= 16:
        parser.error("--workers must be between 1 and 16")
    if not 5 <= args.timeout_seconds <= 120:
        parser.error("--timeout-seconds must be between 5 and 120")
    return args


def main() -> int:
    args: argparse.Namespace | None = None
    try:
        args = parse_args()
        acquire(args)
    except AcquisitionError as exc:
        mark_failure(getattr(args, "job_dir", None), exc)
        print(
            json.dumps(
                {"event": "error", "code": exc.code, "retryable": exc.retryable},
                sort_keys=True,
            ),
            file=sys.stderr,
        )
        return 2
    except (OSError, json.JSONDecodeError) as exc:
        error = AcquisitionError("LOCAL_RUNTIME_FAILED", "local acquisition runtime failed", retryable=True)
        mark_failure(getattr(args, "job_dir", None), error)
        print(json.dumps({"event": "error", "code": error.code, "retryable": True}), file=sys.stderr)
        return 2
    except Exception as exc:
        error = AcquisitionError(
            f"LOCAL_RUNTIME_{type(exc).__name__.upper()}",
            "unexpected local acquisition runtime failure",
            retryable=False,
        )
        mark_failure(getattr(args, "job_dir", None), error)
        print(
            json.dumps({"event": "error", "code": error.code, "retryable": False}),
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
