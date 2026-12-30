"""Cloudflare Tunnel door: hostname/link rules, entrance detection, connector states,
settings round-trip without leaking the token, and Funnel's budget counting only its own."""

import dataclasses
import json
import logging

import pytest
from fastapi.testclient import TestClient

from server import config, main, tunnel
from server.config import load_saved, saved_env
from server.main import app
from server.room import Client

KEY = "test-key"
HOST = {"base_url": "http://localhost:8000", "cookies": {"cw_key": KEY}, "client": ("127.0.0.1", 5)}


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "cfg", dataclasses.replace(main.cfg, data_dir=tmp_path))
    return tmp_path


def form(**changes):
    values = {key: value for key, value in config.DEFAULTS.items() if key not in ("osPassword", "tunnelToken")}
    return {**values, **changes}


def test_hostname_normalization():
    assert tunnel.normalize_hostname("watch.example.com") == "watch.example.com"
    assert tunnel.normalize_hostname("https://Watch.Example.com/") == "watch.example.com"
    assert tunnel.normalize_hostname("watch.example.com/?k=x") == "watch.example.com"
    assert tunnel.normalize_hostname("") == ""
    assert tunnel.normalize_hostname("not a host") == ""
    assert tunnel.normalize_hostname("localhost") == ""
    assert tunnel.tunnel_link("https://watch.example.com", "k1") == "https://watch.example.com/?k=k1"
    assert tunnel.tunnel_link("nope", "k1") is None


def test_entrance_detection():
    assert tunnel.entrance({"cf-connecting-ip": "1.2.3.4"}, "watch.example.com") == "tunnel"
    assert tunnel.entrance({"cf-ray": "abc"}, "watch.example.com") == "tunnel"
    assert tunnel.entrance({}, "watch.example.com:443", "watch.example.com") == "tunnel"
    assert tunnel.entrance({"tailscale-user-login": "a@b"}, "pc.tail1234.ts.net") == "funnel"
    assert tunnel.entrance({}, "pc.tail1234.ts.net") == "funnel"
    assert tunnel.entrance({}, "192.168.1.5:8000") == "other"


def test_connector_states_and_token_not_on_command_line():
    off = tunnel.TunnelConnector(False, "watch.example.com", "secret-token")
    assert off.state == "off"
    link_only = tunnel.TunnelConnector(True, "watch.example.com", "")
    assert link_only.state == "link-only"  # the host's own cloudflared service runs it
    run = tunnel.TunnelConnector(True, "watch.example.com", "secret-token", "http2")
    assert run.state == "connecting"
    cmd = run.command("cloudflared")
    assert cmd == ["cloudflared", "tunnel", "--no-autoupdate", "--protocol", "http2", "run"]
    assert "secret-token" not in " ".join(cmd)
    assert "secret-token" not in json.dumps(run.public())


def test_saved_choices_become_env():
    env = saved_env({**config.DEFAULTS, "tunnel": "on", "tunnelHostname": "watch.example.com",
                     "tunnelToken": "tok", "tunnelProtocol": "quic"})
    assert env["TUNNEL_ENABLED"] == "1" and env["TUNNEL_HOSTNAME"] == "watch.example.com"
    assert env["TUNNEL_TOKEN"] == "tok" and env["TUNNEL_PROTOCOL"] == "quic"
    assert saved_env(config.DEFAULTS)["TUNNEL_ENABLED"] == "0"


def test_settings_round_trip_keeps_token_secret(data):
    with TestClient(app, **HOST) as client:
        res = client.post("/api/settings", json=form(
            tunnel="on", tunnelHostname="https://watch.example.com/", tunnelToken="tok-123",
            tunnelProtocol="http2"))
        assert res.status_code == 200, res.text
        saved = load_saved(data)
        assert saved["tunnelHostname"] == "watch.example.com" and saved["tunnelToken"] == "tok-123"
        got = client.get("/api/settings").json()
        assert got["values"]["hasTunnelToken"] is True
        assert "tunnelToken" not in got["values"] and "tok-123" not in json.dumps(got)
        # Saving again with the token field empty keeps the saved one.
        res = client.post("/api/settings", json=form(tunnel="on", tunnelHostname="watch.example.com"))
        assert res.status_code == 200 and load_saved(data)["tunnelToken"] == "tok-123"
        # Clearing the fields forgets it; a bad hostname is refused with words for the page.
        res = client.post("/api/settings", json=form(tunnel="off", tunnelHostname="", tunnelToken=""))
        assert res.status_code == 200 and load_saved(data)["tunnelToken"] == ""
        res = client.post("/api/settings", json=form(tunnel="on", tunnelHostname="not a host"))
        assert res.status_code == 400 and res.json()["detail"] == "tunnel_hostname_invalid"


def test_share_links_put_tunnel_first(data, monkeypatch):
    monkeypatch.setattr(main, "cfg", dataclasses.replace(
        main.cfg, data_dir=data, tunnel_enabled=True, tunnel_hostname="watch.example.com",
        tailscale_funnel=True))
    monkeypatch.setattr(main, "launcher", type("L", (), {"friend_link": "https://pc.tail1234.ts.net/?k=old"})())
    links = main.share_links()
    assert links["entrance"] == "tunnel"  # the default pick
    assert links["primary"].startswith("https://watch.example.com/?k=")
    # Only the chosen link leaves the server: the page cannot show two live links.
    assert "tail1234" not in json.dumps(links)
    assert {e["id"]: e["available"] for e in links["entrances"]} == {
        "tunnel": True, "funnel": True, "serve": False, "http": False}


def test_entrance_pick_persists_and_never_restarts(data, monkeypatch):
    monkeypatch.setattr(main, "cfg", dataclasses.replace(
        main.cfg, data_dir=data, tunnel_enabled=True, tunnel_hostname="watch.example.com",
        tailscale_funnel=True))
    restarts = []
    launcher = type("L", (), {"friend_link": "https://pc.tail1234.ts.net/?k=old",
                              "share_state": lambda self: {"state": "ok"},
                              "restart": lambda self: restarts.append(1)})()
    monkeypatch.setattr(main, "launcher", launcher)
    with TestClient(app, **HOST) as client:
        res = client.post("/api/share/entrance", json={"entrance": "funnel"})
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["entrance"] == "funnel"
        assert body["friendLink"].startswith("https://pc.tail1234.ts.net/?k=")
        assert "old" not in body["friendLink"]  # the live key, not the launcher's stale one
        assert "watch.example.com" not in json.dumps(body)  # still only one link
        assert load_saved(data)["shareEntrance"] == "funnel"  # remembered across restarts
        assert main.share_links()["entrance"] == "funnel"
        # A door that is not running cannot be picked, and nothing restarts either way.
        res = client.post("/api/share/entrance", json={"entrance": "serve"})
        assert res.status_code == 409 and res.json()["detail"] == "entrance_unavailable"
        assert load_saved(data)["shareEntrance"] == "funnel"
    assert restarts == []  # switching doors never restarts the server


def test_viewer_cannot_pick_the_entrance(data, monkeypatch):
    monkeypatch.setattr(main, "cfg", dataclasses.replace(
        main.cfg, data_dir=data, tunnel_enabled=True, tunnel_hostname="watch.example.com",
        tunnel_token=""))
    with TestClient(app, base_url="https://watch.example.com", cookies={"cw_key": KEY},
                    client=("127.0.0.1", 5),
                    headers={"cf-connecting-ip": "203.0.113.9"}) as client:
        assert client.post("/api/share/entrance", json={"entrance": "tunnel"}).status_code == 403
        assert client.get("/api/share").status_code == 403


def test_tunnel_guest_is_not_local_and_not_in_funnel_budget(monkeypatch):
    monkeypatch.setattr(main, "cfg", dataclasses.replace(
        main.cfg, tailscale_funnel=True, media_delivery="local", tunnel_hostname="watch.example.com"))
    with TestClient(app, base_url="https://watch.example.com", cookies={"cw_key": KEY},
                    client=("127.0.0.1", 5),
                    headers={"cf-connecting-ip": "203.0.113.9"}) as client:
        assert client.get("/api/settings").status_code == 403  # not the host, CF headers or not
    room = main.ctl.room
    before = dict(room.clients)
    try:
        for entrance in ("tunnel", "funnel", "other"):
            c = Client(None, viewer=entrance, host=False, entrance=entrance)
            c.joined = True
            room.clients[c.id] = c
        assert main.ctl.remote_viewers() == 1  # only the Funnel viewer shares the relay
    finally:
        room.clients.clear()
        room.clients.update(before)


def test_static_versioned_assets_are_immutable():
    with TestClient(app, **HOST) as client:
        versioned = client.get("/static/app.js?v=0.4.1-zh.20-preview.2")
        assert versioned.headers["cache-control"] == "public, max-age=31536000, immutable"
        plain = client.get("/static/app.js")
        assert plain.headers["cache-control"] == "no-cache"
        page = client.get("/")
        assert page.headers["cache-control"] == "no-cache"


def test_log_filter_hides_the_room_key():
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1,
                               'GET /?k=sekrit HTTP/1.1', (), None)
    assert main.HideKey().filter(record)
    assert "sekrit" not in record.msg
