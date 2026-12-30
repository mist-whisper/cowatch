import asyncio
import pathlib
import hashlib
import logging
import re
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from server import main, updates
from server.config import get_settings
from server.main import app
from server.version import VERSION

KEY = "test-key"
HOST = dict(base_url="http://localhost:8000", cookies={"cw_key": KEY}, client=("127.0.0.1", 5))
ROOT = Path(__file__).resolve().parent.parent


class FakeGitHub(httpx.AsyncBaseTransport):
    def __init__(self, answer=None, error: Exception | None = None):
        self.answer = answer
        self.error = error
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request):
        self.requests.append(request)
        if self.error is not None:
            raise self.error
        return httpx.Response(200, json=self.answer)


def release(tag, **extra):
    return {"tag_name": tag, "draft": False, "prerelease": False, "html_url": "https://example.com/x", **extra}


def test_versions_compare_as_numbers():
    assert updates.parse("v0.10.0") == (0, 10, 0, 0, 1, 0)
    assert updates.is_newer("v0.10.0", "0.9.1")
    assert updates.is_newer("0.2.1", "0.2.0")
    assert updates.is_newer("v1.0.0", "0.99.99")
    assert not updates.is_newer("v0.9.1", "0.10.0")
    assert not updates.is_newer("v0.2.0", "0.2.0")
    for bad in ("v0.3.0-beta.1", "0.3", "latest", None, 3, "v0.3."):
        assert not updates.is_newer(bad, "0.2.0"), bad
    # this fork's -zh.N suffix counts in full: a fork-only build prompts too
    assert updates.parse("v0.4.1-zh.1") == (0, 4, 1, 1, 1, 0)
    assert updates.version_text("v0.4.1-zh.15") == "0.4.1-zh.15"
    assert updates.parse("v0.4.1-zh.20-preview.1") == (0, 4, 1, 20, 0, 1)
    assert updates.version_text("v0.4.1-zh.20-preview.1") == "0.4.1-zh.20-preview.1"
    assert updates.is_newer("v0.4.1-zh.20-preview.2", "0.4.1-zh.20-preview.1")
    assert updates.is_newer("v0.4.1-zh.20", "0.4.1-zh.20-preview.9")
    assert not updates.is_newer("v0.4.1-zh.20-preview.1", "0.4.1-zh.20")
    assert updates.is_newer("v0.4.2-zh.1", "0.4.1-zh.1")
    assert updates.is_newer("v0.4.1-zh.15", "0.4.1-zh.14")
    assert not updates.is_newer("v0.4.1-zh.14", "0.4.1-zh.15")
    assert updates.is_newer("v0.4.2", "0.4.1-zh.14")
    assert updates.is_newer("v0.4.1-zh.1", "0.4.1")


def test_the_version_has_one_source():
    assert re.fullmatch(r"\d+\.\d+\.\d+(?:-zh\.\d+(?:-preview\.\d+)?)?", VERSION)
    script = (ROOT / "tools" / "build_windows.ps1").read_text(encoding="utf-8")
    assert "server\\version.py" in script
    assert not re.search(r'\$Version = "\d', script)
    assert not re.search(r'#define AppVersion "\d', (ROOT / "tools" / "cowatch.iss").read_text(encoding="utf-8"))


def test_a_newer_release_is_for_the_host_only(monkeypatch):
    fake = FakeGitHub(release("v99.1.0"))
    monkeypatch.setattr(updates, "TRANSPORT", fake)
    monkeypatch.setattr(main, "update_check", updates.UpdateCheck())
    latest = asyncio.run(main.update_check.check())
    assert latest == {"version": "99.1.0", "url": "https://github.com/mist-whisper/cowatch/releases/tag/v99.1.0",
                      "asset": None}
    request = fake.requests[0]
    assert str(request.url) == "https://api.github.com/repos/mist-whisper/cowatch/releases/latest"
    assert request.headers["user-agent"] == f"Co-Watch/{VERSION}"
    assert "authorization" not in request.headers
    with TestClient(app, **HOST) as host:
        shown = {"version": "99.1.0", "url": latest["url"], "installable": False}
        assert host.get("/api/status").json()["update"] == shown
        settings = host.get("/api/settings").json()
        assert settings["version"] == VERSION and settings["update"] == shown
    with TestClient(app, cookies={"cw_key": KEY}) as guest:
        assert guest.get("/api/status").json()["update"] is None
        assert guest.get("/api/settings").status_code == 403


def test_the_same_or_a_pre_release_or_a_draft_says_nothing(monkeypatch):
    check = updates.UpdateCheck()
    for answer in (release(f"v{VERSION}"), release("v99.0.0", prerelease=True), release("v99.0.0", draft=True),
                   release("v99.0.0-rc.1"), release("v0.0.1"), ["not", "a", "release"]):
        monkeypatch.setattr(updates, "TRANSPORT", FakeGitHub(answer))
        assert asyncio.run(check.check()) is None, answer


def test_offline_keeps_quiet_and_logs_once(monkeypatch, caplog):
    check = updates.UpdateCheck()
    monkeypatch.setattr(updates, "TRANSPORT", FakeGitHub(error=httpx.ConnectTimeout("timed out")))
    with caplog.at_level(logging.INFO, logger="cowatch"):
        for _ in range(3):
            assert asyncio.run(check.check()) is None
    assert sum("Update check failed" in r.message for r in caplog.records) == 1
    # back online: a newer release shows; a later outage keeps what was known
    monkeypatch.setattr(updates, "TRANSPORT", FakeGitHub(release("v99.0.0")))
    assert asyncio.run(check.check())["version"] == "99.0.0"
    monkeypatch.setattr(updates, "TRANSPORT", FakeGitHub(error=httpx.ConnectError("down")))
    assert asyncio.run(check.check())["version"] == "99.0.0"


def test_update_check_off_sends_nothing(monkeypatch):
    assert get_settings().update_check is False  # conftest: UPDATE_CHECK=0
    fake = FakeGitHub(release("v99.0.0"))
    monkeypatch.setattr(updates, "TRANSPORT", fake)
    monkeypatch.setattr(updates, "FIRST_DELAY_S", 0)
    with TestClient(app, **HOST) as host:
        assert all(getattr(t.get_coro(), "__name__", "") != "loop" for t in main.ctl.tasks)
        assert host.get("/api/status").json()["update"] is None
    assert fake.requests == []


def _asset(payload: bytes, version="99.1.0-zh.2", **over):
    asset = {"name": f"CoWatch-Setup-{version}.exe",
             "browser_download_url": f"https://github.com/mist-whisper/cowatch/releases/download/v{version}/CoWatch-Setup-{version}.exe",
             "size": len(payload), "digest": "sha256:" + hashlib.sha256(payload).hexdigest()}
    asset.update(over)
    return asset


def test_only_this_repos_exact_installer_with_a_digest_is_installable():
    payload = b"installer-bytes"
    data = release("v99.1.0-zh.2", assets=[_asset(payload)])
    assert updates.installer_asset(data, "99.1.0-zh.2")["sha256"] == hashlib.sha256(payload).hexdigest()
    for bad in (_asset(payload, name="CoWatch-Setup-99.1.0.exe"),
                _asset(payload, browser_download_url="https://example.com/CoWatch-Setup-99.1.0-zh.2.exe"),
                _asset(payload, digest=None), _asset(payload, digest="sha256:xyz"),
                _asset(payload, size=0)):
        assert updates.installer_asset(release("v99.1.0-zh.2", assets=[bad]), "99.1.0-zh.2") is None, bad


class FakeDownload(httpx.AsyncBaseTransport):
    """Serves the installer bytes, honouring Range; can cut the first try short."""

    def __init__(self, payload: bytes, cut_first: bool = False):
        self.payload = payload
        self.cut_first = cut_first
        self.ranges: list[str | None] = []

    async def handle_async_request(self, request):
        if "api.github.com" in str(request.url):
            return httpx.Response(200, json=release("v99.1.0-zh.2", assets=[_asset(self.payload)]))
        self.ranges.append(request.headers.get("range"))
        if self.cut_first and len(self.ranges) == 1:
            return httpx.Response(200, content=self.payload[:5])
        start = 0
        if request.headers.get("range"):
            start = int(request.headers["range"].removeprefix("bytes=").rstrip("-"))
            return httpx.Response(206, content=self.payload[start:])
        return httpx.Response(200, content=self.payload)


def _installer(tmp_path, monkeypatch, payload=b"installer-bytes", cut_first=False):
    fake = FakeDownload(payload, cut_first)
    monkeypatch.setattr(updates, "TRANSPORT", fake)
    monkeypatch.setattr(updates, "can_install", lambda: True)
    check = updates.UpdateCheck()
    asyncio.run(check.check())
    assert check.latest["version"] == "99.1.0-zh.2" and check.latest["asset"]
    return updates.UpdateInstaller(tmp_path, check), fake


def test_ota_downloads_verifies_and_hands_over(tmp_path, monkeypatch):
    installer, _fake = _installer(tmp_path, monkeypatch)
    handed = {}
    monkeypatch.setattr(updates, "launch_installer",
                        lambda path, state: handed.update(path=path, state=state))
    async def run():
        installer.start()
        await installer.task
    asyncio.run(run())
    assert installer.state == "installing" and installer.public()["percent"] == 100
    assert handed["path"].read_bytes() == b"installer-bytes"


def test_ota_resumes_a_cut_download_and_rejects_a_corrupt_one(tmp_path, monkeypatch):
    installer, fake = _installer(tmp_path, monkeypatch, cut_first=True)
    monkeypatch.setattr(updates, "launch_installer", lambda path, state: None)
    async def run():
        installer.start(); await installer.task
        assert installer.state == "failed" and installer.error == "update_bad_download"
    asyncio.run(run())
    # the corrupt .part was deleted, so the retry starts clean and succeeds
    async def retry():
        installer.start(); await installer.task
    asyncio.run(retry())
    assert installer.state == "installing"
    assert fake.ranges[0] is None
    # a .part left by a network cut resumes with a Range request
    part = tmp_path / "updates" / "CoWatch-Setup-99.1.0-zh.2.exe.part"
    (tmp_path / "updates" / "CoWatch-Setup-99.1.0-zh.2.exe").unlink()
    part.write_bytes(b"installer")
    async def resume():
        installer.start(); await installer.task
    asyncio.run(resume())
    assert installer.state == "installing" and fake.ranges[-1] == "bytes=9-"


def test_ota_endpoints_are_host_only(monkeypatch):
    with TestClient(app, cookies={"cw_key": KEY}) as guest:
        assert guest.get("/api/update/state").status_code == 403
        assert guest.post("/api/update/install").status_code == 403
        assert guest.post("/api/update/check").status_code == 403
    with TestClient(app, **HOST) as host:
        state = host.get("/api/update/state").json()
        assert "install" in state and state["install"]["state"] in (
            "idle", "downloading", "verifying", "installing", "failed", "done")


def test_ota_opens_the_setup_wizard_not_a_silent_helper():
    assert not hasattr(updates, "HELPER_PS1")
    src = pathlib.Path(updates.__file__).read_text(encoding="utf-8")
    assert "VERYSILENT" not in src and "powershell" not in src.lower()
    assert updates.FIRST_DELAY_S == 0  # checked at startup, not half a minute in


def test_ota_failure_leaves_a_log_and_a_note(tmp_path, monkeypatch):
    installer, _fake = _installer(tmp_path, monkeypatch)
    def boom(path, state):
        raise updates.UpdateError("update_install_failed")
    monkeypatch.setattr(updates, "launch_installer", boom)
    async def run():
        installer.start(); await installer.task
    asyncio.run(run())
    assert installer.state == "failed" and installer.error == "update_install_failed"
    log_text = (tmp_path / "updates" / "update.log").read_text(encoding="utf-8")
    assert "update_install_failed" in log_text and "manual download" in log_text
    note = (tmp_path / "updates" / "update-state.json").read_text(encoding="utf-8")
    assert '"failed"' in note
    # a fresh installer object reads the failure back for the settings page
    again = updates.UpdateInstaller(tmp_path, installer.check)
    assert again.state == "failed" and again.error == "update_install_failed"
