"""Temporary HLS segment delivery through the host's own Cloudflare R2 bucket.

The room, playlist and synchronisation stay on the host computer.  FFmpeg keeps
writing the same local EVENT playlist it always has; ``R2Publisher`` mirrors a
rolling window of the finished fMP4 segments to a private bucket and the local
playlist endpoint rewrites those entries to short-lived presigned URLs.

Only immutable objects (``init.mp4`` and ``seg_*.m4s``) live in R2.  The
playlist itself is generated locally, so it can publish exactly the contiguous
prefix that has uploaded successfully and can fall back to local segment URLs
if R2 is unreachable.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
import math
import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .config import Settings

log = logging.getLogger("cowatch.r2")

_ACCOUNT_RE = re.compile(r"^[a-f0-9]{32}$")
# No dots: the bucket becomes a subdomain, where a dotted name breaks TLS.
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
_PREFIX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_.-]*$")
PRESIGN_EXPIRES_S = 6 * 60 * 60


class R2Error(Exception):
    """An R2 request failed; the message is safe to show to the host."""


def validate_r2_values(account_id: str, bucket: str, prefix: str) -> tuple[str, str, str]:
    """Normalise the non-secret R2 settings or raise ``ValueError`` with a UI code."""
    account_id = account_id.strip().lower()
    bucket = bucket.strip().lower()
    prefix = prefix.strip().strip("/")
    if not _ACCOUNT_RE.fullmatch(account_id):
        raise ValueError("r2_account_invalid")
    if not _BUCKET_RE.fullmatch(bucket):
        raise ValueError("r2_bucket_invalid")
    if prefix and (not _PREFIX_RE.fullmatch(prefix) or "//" in prefix or ".." in prefix.split("/")):
        raise ValueError("r2_prefix_invalid")
    return account_id, bucket, prefix


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _hmac(key: bytes, message: str) -> bytes:
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()


def _canonical_query(query: dict[str, str]) -> str:
    return "&".join(
        f"{quote(str(k), safe='-_.~')}={quote(str(v), safe='-_.~')}"
        for k, v in sorted(query.items())
    )


class R2Client:
    """A tiny SigV4 S3 client for the four operations CoWatch needs.

    R2's S3 API is used directly instead of adding boto3 to the installer.
    Credentials never leave this process except as signatures: viewers receive
    presigned GET URLs for individual segment objects.
    """

    def __init__(self, cfg: Settings, opener=None, now=None, sleep=time.sleep):
        if not cfg.r2_configured:
            raise R2Error("R2 is not configured")
        self.account_id, self.bucket, self.prefix = validate_r2_values(
            cfg.r2_account_id, cfg.r2_bucket, cfg.r2_prefix or "cowatch")
        self.access_key_id = cfg.r2_access_key_id.strip()
        self.secret_access_key = cfg.r2_secret_access_key.strip()
        self.host = f"{self.bucket}.{self.account_id}.r2.cloudflarestorage.com"
        self.opener = opener or urlopen
        self.now = now or (lambda: datetime.now(timezone.utc))
        self.sleep = sleep

    def _signing_key(self, date: str) -> bytes:
        key = _hmac(("AWS4" + self.secret_access_key).encode("utf-8"), date)
        key = _hmac(key, "auto")
        key = _hmac(key, "s3")
        return _hmac(key, "aws4_request")

    def _canonical_uri(self, key: str) -> str:
        return "/" + quote(key.lstrip("/"), safe="/-_.~") if key else "/"

    def _url(self, key: str, query: Optional[dict[str, str]] = None) -> str:
        url = f"https://{self.host}{self._canonical_uri(key)}"
        if query:
            url += "?" + _canonical_query(query)
        return url

    def _authorization(self, method: str, key: str, query: dict[str, str],
                       headers: dict[str, str], payload_hash: str, when: datetime) -> str:
        amz_date = when.strftime("%Y%m%dT%H%M%SZ")
        date = when.strftime("%Y%m%d")
        signed = ";".join(sorted(headers))
        canonical_headers = "".join(f"{name}:{headers[name].strip()}\n" for name in sorted(headers))
        canonical = "\n".join([
            method,
            self._canonical_uri(key),
            _canonical_query(query),
            canonical_headers,
            signed,
            payload_hash,
        ])
        scope = f"{date}/auto/s3/aws4_request"
        string_to_sign = "\n".join([
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            _sha256(canonical.encode("utf-8")),
        ])
        signature = hmac.new(self._signing_key(date), string_to_sign.encode("utf-8"),
                             hashlib.sha256).hexdigest()
        return (f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{scope}, "
                f"SignedHeaders={signed}, Signature={signature}")

    def request(self, method: str, key: str, data: bytes = b"", content_type: str = "",
                cache_control: str = "", query: Optional[dict[str, str]] = None,
                extra_headers: Optional[dict[str, str]] = None, attempts: int = 3) -> bytes:
        query = query or {}
        last_error: Optional[Exception] = None
        for attempt in range(max(1, attempts)):
            when = self.now()
            headers = {
                "host": self.host,
                "x-amz-content-sha256": _sha256(data),
                "x-amz-date": when.strftime("%Y%m%dT%H%M%SZ"),
            }
            if content_type:
                headers["content-type"] = content_type
            if cache_control:
                headers["cache-control"] = cache_control
            for name, value in (extra_headers or {}).items():
                headers[name.lower()] = value
            headers["authorization"] = self._authorization(
                method, key, query, headers, headers["x-amz-content-sha256"], when)
            # urllib supplies Host itself; sending it twice can upset strict servers.
            wire_headers = {name: value for name, value in headers.items() if name != "host"}
            request = Request(self._url(key, query), data=data if method != "GET" else None,
                              headers=wire_headers, method=method)
            try:
                with self.opener(request, timeout=60) as response:
                    return response.read()
            except HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")[:500] if exc.fp else ""
                last_error = R2Error(f"R2 {method} failed with HTTP {exc.code}: {body.strip()}")
                if exc.code not in (408, 429) and exc.code < 500:
                    break
            except (URLError, TimeoutError, OSError) as exc:
                last_error = R2Error(f"R2 {method} failed: {exc}")
            if attempt + 1 < attempts:
                self.sleep(min(8.0, 0.5 * (2 ** attempt)))
        raise last_error or R2Error(f"R2 {method} failed")

    def put_bytes(self, key: str, data: bytes, content_type: str) -> None:
        self.request("PUT", key, data, content_type=content_type,
                     cache_control="private, max-age=21600, immutable")

    def put_file(self, key: str, path: Path, content_type: str) -> int:
        data = path.read_bytes()
        if not data:
            raise R2Error(f"segment is empty: {path.name}")
        self.put_bytes(key, data, content_type)
        return len(data)

    def delete(self, key: str) -> None:
        self.request("DELETE", key)

    def presign_get(self, key: str, expires: int = PRESIGN_EXPIRES_S) -> str:
        when = self.now()
        date = when.strftime("%Y%m%d")
        scope = f"{date}/auto/s3/aws4_request"
        query = {
            "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
            "X-Amz-Credential": f"{self.access_key_id}/{scope}",
            "X-Amz-Date": when.strftime("%Y%m%dT%H%M%SZ"),
            "X-Amz-Expires": str(max(1, min(expires, 7 * 24 * 60 * 60))),
            "X-Amz-SignedHeaders": "host",
        }
        canonical = "\n".join([
            "GET",
            self._canonical_uri(key),
            _canonical_query(query),
            f"host:{self.host}\n",
            "host",
            "UNSIGNED-PAYLOAD",
        ])
        string_to_sign = "\n".join([
            "AWS4-HMAC-SHA256",
            query["X-Amz-Date"],
            scope,
            _sha256(canonical.encode("utf-8")),
        ])
        query["X-Amz-Signature"] = hmac.new(
            self._signing_key(date), string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
        return self._url(key, query)

    def put_cors(self) -> None:
        """Allow browsers to read presigned segment URLs from the room origin.

        The presigned URL is the authorisation; CORS only decides whether the
        browser may read the response cross-origin.  A wildcard origin avoids
        baking a changing Funnel hostname into the bucket.
        """
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<CORSConfiguration xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            '<CORSRule><AllowedOrigin>*</AllowedOrigin>'
            '<AllowedMethod>GET</AllowedMethod><AllowedMethod>HEAD</AllowedMethod>'
            '<AllowedHeader>*</AllowedHeader><ExposeHeader>Content-Length</ExposeHeader>'
            '<ExposeHeader>Content-Range</ExposeHeader><MaxAgeSeconds>86400</MaxAgeSeconds>'
            '</CORSRule></CORSConfiguration>'
        ).encode("utf-8")
        md5 = base64.b64encode(hashlib.md5(body).digest()).decode("ascii")
        self.request("PUT", "", body, content_type="application/xml", query={"cors": ""},
                     extra_headers={"content-md5": md5})

    def test(self) -> dict:
        """Upload, presigned-download and delete a 1 MiB probe; try CORS too."""
        key = "/".join(part for part in (self.prefix, ".cowatch-test", uuid.uuid4().hex + ".bin") if part)
        payload = (b"cowatch-r2-test\n" * 65536)[:1024 * 1024]
        cors_ok = True
        cors_error = ""
        try:
            self.put_cors()
        except Exception as exc:  # object tokens often cannot change bucket CORS
            cors_ok = False
            cors_error = str(exc)[:300]
        started = time.monotonic()
        self.put_bytes(key, payload, "application/octet-stream")
        upload_s = max(0.001, time.monotonic() - started)
        try:
            started = time.monotonic()
            with self.opener(Request(self.presign_get(key, 300), method="GET"), timeout=60) as response:
                downloaded = response.read()
            download_s = max(0.001, time.monotonic() - started)
            if downloaded != payload:
                raise R2Error("R2 test download did not match the upload")
        finally:
            self.delete(key)
        return {
            "ok": True,
            "corsOk": cors_ok,
            "corsError": cors_error,
            "uploadMbps": round(len(payload) * 8 / upload_s / 1_000_000, 2),
            "downloadMbps": round(len(payload) * 8 / download_s / 1_000_000, 2),
        }


@dataclass
class _Segment:
    name: str
    duration: float
    start: float
    index: int
    uploaded: bool = False
    deleted: bool = False
    attempts: int = 0
    next_retry: float = 0.0

    @property
    def end(self) -> float:
        return self.start + self.duration


@dataclass
class _Init:
    uploaded: bool = False
    deleted: bool = False
    attempts: int = 0
    next_retry: float = 0.0


class R2Publisher:
    """Mirror one HLS stream's rolling segment window to R2."""

    def __init__(self, cfg: Settings, stream, stream_start: float,
                 position_provider: Optional[Callable[[], float]] = None,
                 room_token: str = "", client: Optional[R2Client] = None):
        self.cfg = cfg
        self.stream = stream
        self.stream_start = float(stream_start)
        self.position_provider = position_provider or (lambda: self.stream_start)
        self.client = client or R2Client(cfg)
        parts = [self.client.prefix, "rooms", room_token or uuid.uuid4().hex, stream.id]
        self.key_prefix = "/".join(part.strip("/") for part in parts if part and part.strip("/"))
        self.segments: dict[str, _Segment] = {}
        self.order: list[str] = []
        self.init = _Init()
        self.ended = False
        self.fallback = False
        self.failed = False  # strict mode: R2 failed and local fallback is refused
        self.last_error = ""
        self.uploaded_bytes = 0
        self.upload_mbps = 0.0
        self._task: Optional[asyncio.Task] = None
        self._cleanup_task: Optional[asyncio.Task] = None
        self._stopped = False
        self._semaphore = asyncio.Semaphore(4)

    # ---- state -------------------------------------------------------------
    def _key(self, name: str) -> str:
        return f"{self.key_prefix}/{name}"

    def _refresh(self) -> None:
        rows, ended = self.stream.read_playlist()
        self.ended = ended
        cursor = self.stream_start
        order: list[str] = []
        for index, (name, duration) in enumerate(rows):
            segment = self.segments.get(name)
            if segment is None:
                segment = _Segment(name=name, duration=float(duration), start=cursor, index=index)
                self.segments[name] = segment
            else:
                segment.duration = float(duration)
                segment.start = cursor
                segment.index = index
            order.append(name)
            cursor += float(duration)
        self.order = order

    def _anchor(self) -> float:
        try:
            position = float(self.position_provider())
        except Exception:
            position = self.stream_start
        if not math.isfinite(position):
            position = self.stream_start
        return max(self.stream_start, position)

    @property
    def generated_end(self) -> float:
        self._refresh()
        if not self.order:
            return self.stream_start
        return self.segments[self.order[-1]].end

    @property
    def retained_start_index(self) -> int:
        self._refresh()
        index = 0
        while index < len(self.order) and self.segments[self.order[index]].deleted:
            index += 1
        return index

    @property
    def retained_start_time(self) -> float:
        index = self.retained_start_index
        if index >= len(self.order):
            return self.generated_end
        return self.segments[self.order[index]].start

    @property
    def uploaded_end(self) -> float:
        """End of the contiguous uploaded prefix that can be published."""
        self._refresh()
        end = self.retained_start_time
        for name in self.order[self.retained_start_index:]:
            segment = self.segments[name]
            if segment.deleted:
                end = segment.end
                continue
            if not segment.uploaded:
                break
            end = segment.end
        return end

    def status(self) -> dict:
        uploaded = self.uploaded_end
        return {
            "delivery": "r2",
            "uploadedEnd": round(uploaded, 2),
            "bufferAheadS": round(max(0.0, uploaded - self._anchor()), 1),
            "uploadMbps": round(self.upload_mbps, 2),
            "fallback": self.fallback,
            "failed": self.failed,
            "strict": bool(getattr(self.cfg, "r2_strict", False)),
            "error": self.last_error or None,
        }

    # ---- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stopped = False
            self._task = asyncio.create_task(self._run())

    async def wait_initial(self, seconds: float, timeout: float = 75.0) -> bool:
        """Wait for a useful uploaded buffer; fall back rather than block the room."""
        wanted = max(0.0, float(seconds))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline and not self._stopped:
            self._refresh()
            if self.init.uploaded and self.uploaded_end - self.stream_start >= wanted:
                return True
            # The host plays local segments, so a locally generated buffer is
            # enough to open the room; uploads keep following the position and
            # viewers buffer (and hold the room) until their prefix arrives.
            if not getattr(self.cfg, "r2_strict", False) and \
                    (self.stream.out_dir / "init.mp4").is_file() and \
                    self.generated_end - self.stream_start >= wanted:
                return True
            if self.ended and self.init.uploaded and self.uploaded_end >= self.generated_end - 0.01:
                return True
            if self.fallback or self.failed:
                return False
            await asyncio.sleep(0.1)
        if getattr(self.cfg, "r2_strict", False):
            self.failed = True
            self.last_error = "R2 strict mode: initial buffer timed out; not falling back to local"
            log.warning("R2 strict mode: initial buffer timed out for stream %s", self.stream.id)
            return False
        self.fallback = True
        if not self.last_error:
            self.last_error = "R2 initial buffer timed out; local segments are being used"
        log.warning("R2 initial buffer timed out for stream %s; using local fallback", self.stream.id)
        return False

    def stop_soon(self, delay: float = 30.0) -> None:
        self._stopped = True
        if getattr(self.stream, "paused", False):
            self.stream.resume_process()
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if self._cleanup_task is None or self._cleanup_task.done():
            self._cleanup_task = loop.create_task(self._stop_and_cleanup(delay))

    async def _stop_and_cleanup(self, delay: float) -> None:
        if delay > 0:
            await asyncio.sleep(delay)
        if self._task is not None and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        await self.cleanup()

    async def cleanup(self) -> None:
        self._refresh()
        keys: list[str] = []
        if self.init.uploaded and not self.init.deleted:
            keys.append(self._key("init.mp4"))
            self.init.deleted = True
        for name in self.order:
            segment = self.segments[name]
            if segment.uploaded and not segment.deleted:
                keys.append(self._key(name))
                segment.deleted = True
        if keys:
            await asyncio.gather(*(asyncio.to_thread(self._delete_quietly, key) for key in keys),
                                 return_exceptions=True)

    def _delete_quietly(self, key: str) -> None:
        try:
            self.client.delete(key)
        except Exception as exc:
            log.warning("could not delete temporary R2 object %s: %s", key, exc)

    # ---- publishing --------------------------------------------------------
    async def _run(self) -> None:
        while not self._stopped:
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # the room must survive a storage outage
                self.last_error = str(exc)[:300]
                log.exception("R2 publisher tick failed")
            await asyncio.sleep(0.25)

    async def _tick(self) -> None:
        self._refresh()
        anchor = self._anchor()
        generated = self.generated_end
        self._backpressure(anchor, generated)

        if not await self._upload_init():
            return

        desired_end = anchor + self.cfg.r2_ahead_s
        now = time.monotonic()
        candidates = [
            self.segments[name] for name in self.order
            if not self.segments[name].uploaded
            and not self.segments[name].deleted
            and self.segments[name].start < desired_end
            and self.segments[name].next_retry <= now
        ][:16]
        if candidates:
            await asyncio.gather(*(self._upload_segment(segment) for segment in candidates))
        if (self.fallback or self.failed) and self.init.uploaded and \
                self.uploaded_end >= min(generated, desired_end) - 0.01:
            self.fallback = False
            self.failed = False
            self.last_error = ""
            log.info("R2 recovered for stream %s; local fallback off", self.stream.id)
        await self._cleanup_behind(anchor)

    def _backpressure(self, anchor: float, generated: float) -> None:
        if not getattr(self.stream, "running", False):
            return
        ahead = generated - anchor
        if ahead > self.cfg.r2_ahead_s + 60 and not getattr(self.stream, "paused", False):
            if self.stream.pause_process():
                log.info("paused ffmpeg for stream %s: %.0fs generated ahead", self.stream.id, ahead)
        elif ahead < self.cfg.r2_ahead_s + 15 and getattr(self.stream, "paused", False):
            if self.stream.resume_process():
                log.info("resumed ffmpeg for stream %s: %.0fs generated ahead", self.stream.id, ahead)

    async def _upload_init(self) -> bool:
        if self.init.uploaded:
            return True
        if self.init.next_retry > time.monotonic():
            return False
        path = self.stream.out_dir / "init.mp4"
        if not path.is_file() or path.stat().st_size <= 0:
            return False
        try:
            async with self._semaphore:
                size = await asyncio.to_thread(
                    self.client.put_file, self._key("init.mp4"), path, "video/mp4")
            self.init.uploaded = True
            self.uploaded_bytes += size
            self.last_error = ""
            return True
        except Exception as exc:
            self._note_failure(self.init, exc)
            return False

    async def _upload_segment(self, segment: _Segment) -> None:
        path = self.stream.out_dir / segment.name
        if not path.is_file() or path.stat().st_size <= 0:
            return
        started = time.monotonic()
        try:
            async with self._semaphore:
                size = await asyncio.to_thread(
                    self.client.put_file, self._key(segment.name), path, "video/iso.segment")
            elapsed = max(0.001, time.monotonic() - started)
            mbps = size * 8 / elapsed / 1_000_000
            self.upload_mbps = mbps if not self.upload_mbps else self.upload_mbps * 0.7 + mbps * 0.3
            segment.uploaded = True
            segment.attempts = 0
            self.uploaded_bytes += size
            self.last_error = ""
        except Exception as exc:
            self._note_failure(segment, exc)

    def _note_failure(self, item, exc: Exception) -> None:
        item.attempts += 1
        item.next_retry = time.monotonic() + min(30.0, 0.5 * (2 ** min(item.attempts, 6)))
        self.last_error = str(exc)[:300]
        if item.attempts >= 5 and not self.fallback and not self.failed:
            if getattr(self.cfg, "r2_strict", False):
                self.failed = True
                log.warning("R2 strict mode: upload failing for stream %s; "
                            "not falling back to local: %s", self.stream.id, self.last_error)
            else:
                self.fallback = True
                log.warning("R2 upload is failing for stream %s; local fallback on: %s",
                            self.stream.id, self.last_error)

    async def _cleanup_behind(self, anchor: float) -> None:
        cutoff = anchor - self.cfg.r2_behind_s
        old = [self.segments[name] for name in self.order
               if self.segments[name].uploaded and not self.segments[name].deleted
               and self.segments[name].end < cutoff][:16]
        if not old:
            return
        await asyncio.gather(*(asyncio.to_thread(self._delete_quietly, self._key(s.name)) for s in old),
                             return_exceptions=True)
        for segment in old:
            segment.deleted = True
            try:
                (self.stream.out_dir / segment.name).unlink(missing_ok=True)
            except OSError:
                pass

    # ---- playlist ----------------------------------------------------------
    def playlist(self, local: bool = False) -> str:
        """The viewers' playlist points at R2; the host's (local=True) points at
        the segments on this computer, uploaded or not. Same stream, same
        segments, two playlists."""
        self._refresh()
        retained = self.retained_start_index
        rows: list[tuple[_Segment, str]] = []
        for name in self.order[retained:]:
            segment = self.segments[name]
            if segment.deleted:
                continue
            if local and (self.stream.out_dir / name).is_file():
                url = name
            elif segment.uploaded and self.init.uploaded:
                url = self.client.presign_get(self._key(name))
            elif self.fallback and (self.stream.out_dir / name).is_file():
                url = name
            else:
                break  # publish only the contiguous prefix
            rows.append((segment, url))

        durations = [segment.duration for segment, _ in rows]
        target = max([self.cfg.hls_time] + [math.ceil(d) for d in durations])
        if self.init.uploaded and not local:
            init_uri = self.client.presign_get(self._key("init.mp4"))
        else:
            init_uri = "init.mp4"
        lines = [
            "#EXTM3U",
            "#EXT-X-VERSION:7",
            f"#EXT-X-TARGETDURATION:{target}",
            f"#EXT-X-MEDIA-SEQUENCE:{retained}",
            "#EXT-X-PLAYLIST-TYPE:EVENT",
            "#EXT-X-INDEPENDENT-SEGMENTS",
            f'#EXT-X-MAP:URI="{init_uri}"',
        ]
        for segment, url in rows:
            lines.append(f"#EXTINF:{segment.duration:.6f},")
            lines.append(url)
        if self.ended and len(rows) == max(0, len(self.order) - retained):
            lines.append("#EXT-X-ENDLIST")
        return "\n".join(lines) + "\n"
