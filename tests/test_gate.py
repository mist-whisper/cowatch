"""The room gate (server/gate.py): approval, expiry, capacity, bans, dissolving,
and the host's powers (playback lock, forced mute, co-host approval)."""

import asyncio
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

KEY = "test-key"
from server.main import app, ctl

HOST = dict(base_url="http://localhost:8000", client=("127.0.0.1", 50000))


def guest(viewer):
    return TestClient(app, cookies={"cw_key": KEY, "cw_viewer": viewer})


@pytest.fixture(autouse=True)
def clean_gate():
    gate = ctl.gate
    saved = (gate.room_type, gate.ttl, gate.expires_at, gate.approval,
             gate.auto_dissolve, gate.max_members)
    gate.room_type, gate.expires_at = "long", None
    gate.approval, gate.auto_dissolve, gate.max_members = True, True, 8
    gate.waiting.clear(); gate.pending.clear(); gate.denied.clear()
    gate.bans.clear(); gate.passes.clear(); gate.empty_since = None
    ctl.room.clients.clear(); ctl.room.cohosts.clear(); ctl.gate.cohost_exempt.clear()
    ctl.room.playback_locked = False; ctl.room.mute_all = False
    yield
    (gate.room_type, gate.ttl, gate.expires_at, gate.approval,
     gate.auto_dissolve, gate.max_members) = saved
    gate.waiting.clear(); gate.pending.clear(); gate.denied.clear()
    gate.bans.clear(); gate.passes.clear(); gate.empty_since = None
    ctl.room.clients.clear(); ctl.room.cohosts.clear(); ctl.gate.cohost_exempt.clear()
    ctl.room.playback_locked = False; ctl.room.mute_all = False
    ctl.session = None


def test_guest_waits_and_every_interface_is_shut_until_approved():
    with guest("guest-1") as g, TestClient(app, cookies={"cw_key": KEY}, **HOST) as host:
        assert g.post("/api/gate/join", json={"name": "Masha"}).json()["state"] == "waiting"
        assert g.get("/api/status").status_code == 401
        assert g.get("/hls/0123456789ab/index.m3u8").status_code == 401
        assert g.get("/api/subtitles").status_code == 401
        assert g.get("/api/fonts").status_code == 401
        with pytest.raises(WebSocketDisconnect):
            with g.websocket_connect("/ws"):
                pass
        with host.websocket_connect("/ws", headers={"host": "localhost:8000"}) as hws:
            hws.receive_json()  # welcome
            gate_msg = hws.receive_json()
            assert gate_msg["type"] == "gate"
            assert [w["name"] for w in gate_msg["waiting"]] == ["Masha"]
            hws.send_json({"type": "gate_answer", "viewer": "guest-1", "allow": True})
            hws.receive_json()  # members or gate update
        state = g.get("/api/gate/state").json()
        assert state["state"] == "approved"
        assert g.cookies.get("cw_pass")
        assert g.get("/api/fonts").status_code == 200
        with g.websocket_connect("/ws") as ws:
            assert ws.receive_json()["type"] == "welcome"


def test_denied_guest_cannot_ask_again_at_once():
    with guest("guest-2") as g:
        assert g.post("/api/gate/join", json={"name": "Nope"}).json()["state"] == "waiting"
        ctl.gate.deny("guest-2")
        state = g.post("/api/gate/join", json={"name": "Nope"}).json()
        assert state["state"] == "denied" and state["retryS"] > 0
        assert g.get("/api/status").status_code == 401


def test_full_room_waits_and_host_can_over_admit():
    ctl.gate.max_members = 1
    ctl.gate.approval = False
    with guest("guest-3") as g1, guest("guest-4") as g2:
        assert g1.post("/api/gate/join", json={"name": "One"}).json()["state"] == "approved"
        with g1.websocket_connect("/ws") as ws:
            ws.receive_json()
            state = g2.post("/api/gate/join", json={"name": "Two"}).json()
            assert state["state"] == "waiting" and state["reason"] == "full"
            assert g2.get("/api/status").status_code == 401
            ctl.gate.approve("guest-4", over_capacity=True)
            assert g2.get("/api/gate/state").json()["state"] == "approved"


def test_expired_short_room_rotates_and_clears_passes():
    gate = ctl.gate
    gate.configure("short", "1h", True, True, 8)
    gate.issue_pass("guest-5")
    gate.expires_at = time.time() - 1
    asyncio.run(ctl.gate_tick())
    assert gate.passes == {} and gate.waiting == {}
    assert gate.expires_at > time.time()  # the new link gets its own clock


def test_empty_room_dissolves_after_the_grace_and_not_before():
    gate = ctl.gate
    gate.issue_pass("guest-6")
    gate.empty_since = time.monotonic()
    asyncio.run(ctl.gate_tick())
    assert gate.passes  # still in the grace period
    gate.empty_since = time.monotonic() - 301
    asyncio.run(ctl.gate_tick())
    assert gate.passes == {}


def test_ban_blocks_the_door_and_unban_opens_it():
    ctl.gate.ban("guest-7", "Troll")
    with guest("guest-7") as g, TestClient(app, cookies={"cw_key": KEY}, **HOST) as host:
        assert g.post("/api/gate/join", json={"name": "Troll"}).json()["state"] == "denied"
        assert "guest-7" not in ctl.gate.waiting
        bans = host.get("/api/gate").json()["bans"]
        assert [b["name"] for b in bans] == ["Troll"]
        assert host.delete("/api/gate/bans/guest-7").status_code == 200
        assert g.post("/api/gate/join", json={"name": "Troll"}).json()["state"] == "waiting"


def test_same_browser_replaces_its_old_session():
    ctl.gate.approval = False
    with guest("guest-8") as g:
        g.post("/api/gate/join", json={"name": "Tabs"})
        with g.websocket_connect("/ws") as first:
            first.receive_json()
            with g.websocket_connect("/ws") as second:
                second.receive_json()
                with pytest.raises(WebSocketDisconnect) as closed:
                    while True:
                        first.receive_json()
                assert closed.value.code == 4004


def _client(viewer, host=False):
    client = ctl.room.add(None, viewer, host)
    client.name = viewer
    client.joined = True
    return client


def test_playback_lock_and_forced_mute_and_cohost_powers():
    host = _client("host", host=True)
    cohost = _client("co")
    ctl.room.cohosts.add("co")
    viewer = _client("view")
    ctl.session = SimpleNamespace(stream=object(), duration=100.0,
                                  set_viewers_hevc=lambda hevc: None,
                                  can_serve=lambda target: True)
    run = lambda client, msg: asyncio.run(ctl.handle(client, msg))  # noqa: E731

    run(host, {"type": "playback_lock", "value": True})
    assert ctl.room.playback_locked
    run(viewer, {"type": "seek", "position": 50})
    assert ctl.room.current_position() == 0  # the guest's seek was refused
    run(cohost, {"type": "seek", "position": 30})
    assert ctl.room.current_position() == 30

    run(host, {"type": "force_av", "to": viewer.id, "mic": True, "cam": True})
    run(viewer, {"type": "av", "mic": True, "cam": True})
    assert viewer.mic is False and viewer.cam is False  # cannot undo it themselves
    members = {m["id"]: m for m in ctl.room.members_msg()["members"]}
    assert members[viewer.id]["forceMicOff"] is True
    run(host, {"type": "force_av", "to": viewer.id, "mic": False})
    run(viewer, {"type": "av", "mic": True, "cam": False})
    assert viewer.mic is True

    # A co-host may answer the gate but may not kick.
    ctl.gate.ask("guest-9", "Late", "approval")
    run(cohost, {"type": "gate_answer", "viewer": "guest-9", "allow": True})
    assert "guest-9" in ctl.gate.pending
    run(cohost, {"type": "kick", "to": viewer.id, "ban": True})
    assert viewer.id in ctl.room.clients and not ctl.gate.is_banned("view")


def test_cohosts_survive_a_restart():
    from server.gate import Gate

    ctl.gate.set_cohost("friend-1", True)
    assert ctl.room.is_cohost("friend-1")  # room and gate share the one set
    reloaded = Gate(ctl.gate.data_dir, ctl.gate.key)  # what a restart reads
    assert "friend-1" in reloaded.cohosts
    ctl.gate.set_cohost("friend-1", False)  # only the host taking it back ends it
    assert "friend-1" not in Gate(ctl.gate.data_dir, ctl.gate.key).cohosts
    # Banning a co-host strips the trust too.
    ctl.gate.set_cohost("friend-2", True)
    ctl.gate.ban("friend-2", "Fallen")
    assert "friend-2" not in Gate(ctl.gate.data_dir, ctl.gate.key).cohosts
    ctl.gate.unban("friend-2")


def test_auto_enter_only_for_known_faces():
    with TestClient(app, cookies={"cw_key": KEY}, **HOST) as host:
        state = host.get("/api/gate/state").json()
        assert state["state"] == "host" and state["autoEnter"] is True
    with guest("new-face") as g:  # first visit: the join screen asks their name
        state = g.get("/api/gate/state").json()
        assert state["state"] == "needs_name" and not state.get("autoEnter")
    token = ctl.gate.issue_pass("old-face")  # approved before: walks straight in
    with TestClient(app, cookies={"cw_key": KEY, "cw_viewer": "old-face",
                                  "cw_pass": token}) as g:
        state = g.get("/api/gate/state").json()
        assert state["state"] == "approved" and state["autoEnter"] is True
    ctl.gate.ban("bad-face", "Bad")
    with guest("bad-face") as g:
        state = g.get("/api/gate/state").json()
        assert state["state"] == "denied" and not state.get("autoEnter")
    ctl.gate.unban("bad-face")


def test_mute_all_is_a_room_switch_and_exemption_is_the_hosts_to_give():
    from server.gate import Gate

    host = _client("host", host=True)
    run = lambda client, msg: asyncio.run(ctl.handle(client, msg))  # noqa: E731
    # The host alone: the switch still turns on (the old per-person state could not).
    run(host, {"type": "force_av", "all": True, "mic": True})
    assert ctl.room.mute_all and ctl.room.state_msg()["muteAll"] is True
    assert ctl.room.effective_force_mic(host) is False  # the host is always exempt

    viewer = _client("view")  # joins into the switch: muted, cannot undo it
    assert ctl.welcome(viewer)["forceMicOff"] is True
    run(viewer, {"type": "av", "mic": True, "cam": False})
    assert viewer.mic is False

    cohost = _client("co")
    ctl.gate.set_cohost("co", True)
    assert ctl.room.effective_force_mic(cohost) is False  # exempt by default
    run(cohost, {"type": "av", "mic": True, "cam": False})
    assert cohost.mic is True

    # The host takes the exemption away: mute-all reaches them, approval stays.
    run(host, {"type": "cohost_exempt", "to": cohost.id, "value": False})
    assert cohost.mic is False
    assert ctl.room.effective_force_mic(cohost) is True
    assert ctl.room.is_trusted(cohost)
    members = {m["id"]: m for m in ctl.room.members_msg()["members"]}
    assert members[cohost.id]["exempt"] is False
    assert members[viewer.id]["forceMicOff"] is True
    # ...and it survives a restart, like the co-host list itself.
    assert Gate(ctl.gate.data_dir, ctl.gate.key).cohost_is_exempt("co") is False

    # The playback lock follows the same exemption.
    ctl.session = SimpleNamespace(stream=object(), duration=100.0,
                                  set_viewers_hevc=lambda hevc: None,
                                  can_serve=lambda target: True)
    run(host, {"type": "seek", "position": 0})
    run(host, {"type": "playback_lock", "value": True})
    run(cohost, {"type": "seek", "position": 40})
    assert ctl.room.current_position() == 0
    run(host, {"type": "cohost_exempt", "to": cohost.id, "value": True})
    run(cohost, {"type": "seek", "position": 40})
    assert ctl.room.current_position() == 40

    # Switching mute-all off frees everyone; a personal ban would have stayed.
    run(host, {"type": "force_av", "all": True, "mic": False})
    assert ctl.room.mute_all is False
    run(viewer, {"type": "av", "mic": True, "cam": False})
    assert viewer.mic is True
    ctl.gate.set_cohost("co", False)


def test_cleanup_clears_caches_and_keeps_fonts(tmp_path):
    from server import cleanup

    for name in ("hls", "thumbs", "torrents", "subs", "fonts"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.bin").write_bytes(b"1234")
    (tmp_path / "settings.json").write_text("{}")
    got = cleanup.clear_caches(tmp_path, playback=True, subtitles=True)
    assert got == {"freed": 16, "failed": 0}
    assert not (tmp_path / "hls" / "x.bin").exists()
    assert (tmp_path / "fonts" / "x.bin").exists()  # the host's fonts stay
    assert cleanup.reset_files(tmp_path) == 0
    assert not (tmp_path / "settings.json").exists()
