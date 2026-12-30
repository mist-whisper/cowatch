import asyncio
import dataclasses
import io
import json
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from server import config, main
from server.config import get_settings, saved_env
from server.main import app
from server.media import MediaSession, MediaSource, ProbeInfo
from server.r2 import R2Client, R2Error, R2Publisher, validate_r2_values

ACCOUNT = "0123456789abcdef0123456789abcdef"
HOST = {"base_url": "http://localhost:8000", "cookies": {"cw_key": "test-key"},
        "client": ("127.0.0.1", 5)}


def r2_cfg(**changes):
    base = dataclasses.replace(
        get_settings(), media_delivery="r2", r2_account_id=ACCOUNT, r2_bucket="cowatch-test",
        r2_access_key_id="access", r2_secret_access_key="secret", r2_prefix="cowatch",
        r2_ahead_s=12, r2_behind_s=8, r2_initial_s=8)
    return dataclasses.replace(base, **changes)


def test_r2_auto_quality_caps_upload_not_funnel_relay():
    env = saved_env({**config.DEFAULTS, "connection": "funnel", "mediaDelivery": "r2",
                     "r2MaxMbps": 16})
    assert env["MEDIA_DELIVERY"] == "r2"
    assert env["MAX_COPY_KBPS"] == "16000"
    assert env["TRANSCODE_KBPS"] == "12800"


def test_r2_settings_disable_funnel_budget(tmp_path, monkeypatch):
    for name in ("TAILSCALE_FUNNEL", "TAILSCALE_SERVE", "MAX_COPY_KBPS", "TRANSCODE_KBPS",
                 "FUNNEL_BUDGET_KBPS", "MEDIA_DELIVERY", "R2_ACCOUNT_ID", "R2_BUCKET",
                 "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_MAX_MBPS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    config.save_saved(tmp_path, {**config.DEFAULTS, "connection": "funnel",
                                 "mediaDelivery": "r2", "r2AccountId": ACCOUNT,
                                 "r2Bucket": "cowatch-test", "r2AccessKeyId": "access",
                                 "r2SecretAccessKey": "secret", "r2MaxMbps": 20})
    get_settings.cache_clear()
    try:
        cfg = get_settings()
        assert cfg.r2_enabled
        assert cfg.funnel_budget_kbps == 0
        assert (cfg.max_copy_kbps, cfg.transcode_kbps) == (20000, 16000)
    finally:
        get_settings.cache_clear()


def test_validate_r2_values():
    assert validate_r2_values(ACCOUNT.upper(), "Cowatch-Test", "/rooms/") == (
        ACCOUNT, "cowatch-test", "rooms")
    with pytest.raises(ValueError, match="r2_account_invalid"):
        validate_r2_values("nope", "cowatch-test", "cowatch")
    with pytest.raises(ValueError, match="r2_bucket_invalid"):
        validate_r2_values(ACCOUNT, "-bad", "cowatch")
    with pytest.raises(ValueError, match="r2_prefix_invalid"):
        validate_r2_values(ACCOUNT, "cowatch-test", "../escape")


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_r2_client_signs_requests_and_presigns_get():
    seen = []

    def opener(request, timeout=60):
        seen.append(request)
        return FakeResponse(b"ok")

    client = R2Client(r2_cfg(), opener=opener,
                      now=lambda: datetime(2026, 12, 30, tzinfo=timezone.utc), sleep=lambda _: None)
    assert client.request("PUT", "cowatch/rooms/a/seg_00000.m4s", b"data",
                          content_type="video/iso.segment") == b"ok"
    request = seen[0]
    assert request.full_url == (
        f"https://cowatch-test.{ACCOUNT}.r2.cloudflarestorage.com/"
        "cowatch/rooms/a/seg_00000.m4s")
    assert request.headers["Authorization"].startswith(
        "AWS4-HMAC-SHA256 Credential=access/20261230/auto/s3/aws4_request")
    assert "SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date" in \
        request.headers["Authorization"]

    url = client.presign_get("cowatch/rooms/a/seg_00000.m4s", expires=3600)
    query = parse_qs(urlparse(url).query)
    assert query["X-Amz-Expires"] == ["3600"]
    assert query["X-Amz-SignedHeaders"] == ["host"]
    assert len(query["X-Amz-Signature"][0]) == 64
    assert "secret" not in url


def test_r2_client_test_uploads_downloads_cors_and_deletes():
    objects = {}
    methods = []

    def opener(request, timeout=60):
        methods.append((request.get_method(), request.full_url))
        if request.get_method() == "PUT" and "cors=" in request.full_url:
            assert b"<AllowedOrigin>*</AllowedOrigin>" in request.data
            return FakeResponse(b"")
        key = urlparse(request.full_url).path.lstrip("/")
        if request.get_method() == "PUT":
            objects[key] = request.data
            return FakeResponse(b"")
        if request.get_method() == "GET":
            return FakeResponse(objects[key])
        if request.get_method() == "DELETE":
            objects.pop(key, None)
            return FakeResponse(b"")
        raise AssertionError(request.get_method())

    result = R2Client(r2_cfg(), opener=opener, sleep=lambda _: None).test()
    assert result["ok"] and result["corsOk"]
    assert result["uploadMbps"] > 0 and result["downloadMbps"] > 0
    assert objects == {}
    assert [method for method, _ in methods] == ["PUT", "PUT", "GET", "DELETE"]


class FakeClient:
    prefix = "cowatch"

    def __init__(self, fail=()):
        self.fail = set(fail)
        self.puts = []
        self.deletes = []

    def put_file(self, key, path, content_type):
        if path.name in self.fail:
            raise R2Error("boom")
        self.puts.append(key)
        return path.stat().st_size

    def delete(self, key):
        self.deletes.append(key)

    def presign_get(self, key, expires=21600):
        return f"https://r2.example/{key}?sig=test"


class FakeStream:
    id = "abcdef123456"
    audio = None
    mode = "copy"
    kbps = None

    def __init__(self, out_dir, count=8, ended=False):
        self.out_dir = out_dir
        self.count = count
        self.is_ended = ended
        self.running = True
        self.paused = False
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "init.mp4").write_bytes(b"init")
        for i in range(count):
            (out_dir / f"seg_{i:05d}.m4s").write_bytes(b"x" * 100)

    def read_playlist(self):
        return [(f"seg_{i:05d}.m4s", 4.0) for i in range(self.count)], self.is_ended

    def pause_process(self):
        self.paused = True
        return True

    def resume_process(self):
        self.paused = False
        return True

    def stop(self):
        self.running = False


def test_publisher_uploads_window_and_publishes_contiguous_prefix(tmp_path):
    async def run():
        stream = FakeStream(tmp_path / "stream", count=8)
        client = FakeClient(fail={"seg_00002.m4s"})
        publisher = R2Publisher(r2_cfg(), stream, 100.0, position_provider=lambda: 100.0,
                                room_token="room", client=client)
        await publisher._tick()
        # Ahead window is 12 s: segments starting at 100, 104 and 108 only.
        assert [key.rsplit("/", 1)[-1] for key in client.puts] == [
            "init.mp4", "seg_00000.m4s", "seg_00001.m4s"]
        assert publisher.uploaded_end == 108.0
        playlist = publisher.playlist()
        assert "https://r2.example/cowatch/rooms/room/abcdef123456/init.mp4" in playlist
        assert playlist.count("seg_") == 2
        assert "seg_00002" not in playlist

        publisher.fallback = True
        playlist = publisher.playlist()
        assert "\nseg_00002.m4s\n" in playlist  # local fallback fills the gap
        assert playlist.count("seg_") == 8

    asyncio.run(run())


def test_publisher_cleans_behind_and_backpressures_ffmpeg(tmp_path):
    async def run():
        position = [100.0]
        stream = FakeStream(tmp_path / "stream", count=20)
        client = FakeClient()
        publisher = R2Publisher(r2_cfg(r2_ahead_s=12, r2_behind_s=8), stream, 100.0,
                                position_provider=lambda: position[0],
                                room_token="room", client=client)
        await publisher._tick()
        assert stream.paused  # 80 s generated, far beyond the 12 s upload window

        position[0] = 160.0
        await publisher._tick()
        assert not stream.paused
        assert publisher.retained_start_time == 148.0
        assert "#EXT-X-MEDIA-SEQUENCE:12" in publisher.playlist()
        assert len(client.deletes) == 12
        assert not (stream.out_dir / "seg_00000.m4s").exists()

    asyncio.run(run())


def test_can_serve_uses_uploaded_prefix_not_produced_end(tmp_path):
    info = ProbeInfo(duration=300.0, size=1, start_time=0.0, format_name="matroska",
                     bitrate_kbps=8000, video={"codec_name": "h264", "pix_fmt": "yuv420p"},
                     audio=[])
    session = MediaSession(r2_cfg(), MediaSource(kind="file", url="x.mkv", title="X", size=1,
                                                 media_key="k"), info)
    stream = FakeStream(tmp_path / "stream", count=20)
    publisher = R2Publisher(r2_cfg(), stream, 0.0, position_provider=lambda: 0.0,
                            room_token="room", client=FakeClient())
    session.stream = stream
    session.stream_start = 0.0
    session.publisher = publisher
    publisher._refresh()
    publisher.init.uploaded = True
    for name in publisher.order[:3]:
        publisher.segments[name].uploaded = True
    assert session.can_serve(11)
    assert not session.can_serve(40)  # produced, but not uploaded: restart at the target
    publisher.fallback = True
    assert session.can_serve(40)


def test_settings_r2_secret_is_masked_kept_and_validated(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "cfg", dataclasses.replace(main.cfg, data_dir=tmp_path))
    values = {key: value for key, value in config.DEFAULTS.items() if key != "osPassword"}
    values.update(mediaDelivery="r2", r2AccountId=ACCOUNT, r2Bucket="cowatch-test",
                  r2AccessKeyId="access", r2SecretAccessKey="secret")
    with TestClient(app, **HOST) as host:
        assert host.post("/api/settings", json=values).status_code == 200
        page = host.get("/api/settings").json()
        assert page["values"]["hasR2Secret"] is True
        assert "r2SecretAccessKey" not in page["values"]

        values.pop("r2SecretAccessKey")  # empty in the page keeps the saved secret
        assert host.post("/api/settings", json=values).status_code == 200
        stored = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
        assert stored["r2SecretAccessKey"] == "secret"

        bad = {**values, "r2AccountId": "nope"}
        response = host.post("/api/settings", json=bad)
        assert response.status_code == 400
        assert response.json()["detail"] == "r2_account_invalid"

        missing = {**values, "r2AccessKeyId": ""}
        response = host.post("/api/settings", json=missing)
        assert response.status_code == 400
        assert response.json()["detail"] == "r2_credentials_missing"


def test_host_playlist_is_local_viewer_playlist_is_r2(tmp_path):
    async def run():
        stream = FakeStream(tmp_path / "stream", count=8)
        client = FakeClient(fail={"seg_00002.m4s"})
        publisher = R2Publisher(r2_cfg(), stream, 100.0, position_provider=lambda: 100.0,
                                room_token="room", client=client)
        await publisher._tick()
        viewer = publisher.playlist()
        host = publisher.playlist(local=True)
        # Uploads stalled at seg 2: viewers see the uploaded prefix only,
        # the host already sees every locally generated segment.
        assert viewer.count("seg_") == 2
        assert "https://r2.example/" in viewer
        assert host.count("seg_") == 8
        assert "https://r2.example/" not in host
        assert '#EXT-X-MAP:URI="init.mp4"' in host
        assert "\nseg_00007.m4s\n" in host
        # Local initial buffer opens the room without waiting for uploads.
        assert await publisher.wait_initial(8, timeout=1)
        assert not publisher.fallback

    asyncio.run(run())


def test_hls_playlist_local_only_for_host_at_this_computer(tmp_path, monkeypatch):
    stream = FakeStream(tmp_path / "stream", count=4)
    client = FakeClient()
    publisher = R2Publisher(r2_cfg(), stream, 0.0, position_provider=lambda: 0.0,
                            room_token="room", client=client)
    publisher._refresh()
    publisher.init.uploaded = True
    for name in publisher.order:
        publisher.segments[name].uploaded = True
    info = ProbeInfo(duration=300.0, size=1, start_time=0.0, format_name="matroska",
                     bitrate_kbps=8000, video={"codec_name": "h264", "pix_fmt": "yuv420p"},
                     audio=[])
    session = MediaSession(r2_cfg(), MediaSource(kind="file", url="x.mkv", title="X", size=1,
                                                 media_key="k"), info)
    session.stream = stream
    session.publishers = {stream.id: publisher}
    monkeypatch.setattr(main.ctl, "session", session)
    url = f"/hls/{stream.id}/index.m3u8"
    with TestClient(app, **HOST) as host:
        local = host.get(url)
        assert local.status_code == 200
        assert "https://r2.example/" not in local.text
        assert "\nseg_00000.m4s\n" in local.text
        # Same loopback connection, but proxy headers: a Tunnel/Funnel viewer
        # (or the host on that link) gets the R2 playlist, never the local one.
        proxied = host.get(url, headers={"cf-connecting-ip": "203.0.113.9",
                                         "host": "watch.example.com"})
        assert "https://r2.example/" in proxied.text
        forwarded = host.get(url, headers={"x-forwarded-for": "203.0.113.9"})
        assert "https://r2.example/" in forwarded.text


def test_r2_strict_mode_refuses_local_fallback(tmp_path):
    async def run():
        stream = FakeStream(tmp_path / "stream", count=8)
        client = FakeClient(fail={"seg_00000.m4s"})
        publisher = R2Publisher(r2_cfg(r2_strict=True), stream, 100.0,
                                position_provider=lambda: 100.0, room_token="room", client=client)
        for _ in range(5):
            await publisher._tick()
            for seg in publisher.segments.values():
                seg.next_retry = 0
        assert publisher.failed
        assert not publisher.fallback
        status = publisher.status()
        assert status["failed"] and status["strict"] and not status["fallback"]
        # Viewer playlist does not fill the gap with local segments.
        assert "\nseg_00000.m4s\n" not in publisher.playlist()

    asyncio.run(run())


def test_r2_fallback_visible_and_recovers(tmp_path):
    async def run():
        stream = FakeStream(tmp_path / "stream", count=8)
        client = FakeClient(fail={"seg_00002.m4s"})
        publisher = R2Publisher(r2_cfg(), stream, 100.0, position_provider=lambda: 100.0,
                                room_token="room", client=client)
        await publisher._tick()
        publisher.fallback = True
        assert publisher.status()["fallback"]  # visible to the host UI
        client.fail = set()
        for seg in publisher.segments.values():
            seg.next_retry = 0
        await publisher._tick()
        assert not publisher.fallback  # recovered: warning clears

    asyncio.run(run())
