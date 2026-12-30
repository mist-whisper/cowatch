"""Permission model: equal up to 2 joined, managed from 3 (auto), with overrides.

Plain viewers pause/seek only in equal mode; opening/closing/changing films is
always the host and co-hosts. The playback lock still wins over everything.
"""

import asyncio
from types import SimpleNamespace

import pytest
KEY = "test-key"
from server.main import app, ctl  # noqa: E402


@pytest.fixture(autouse=True)
def clean_room():
    ctl.room.clients.clear()
    ctl.room.cohosts.clear()
    ctl.gate.cohost_exempt.clear()
    ctl.room.playback_locked = False
    ctl.room.permission_mode = "auto"
    ctl.room.reset()
    ctl.session = SimpleNamespace(
        stream=object(), duration=100.0,
        source=SimpleNamespace(media_key="perm-film", title="Film", kind="local"),
        set_viewers_hevc=lambda hevc: None, can_serve=lambda target: True,
        progress=lambda: None, stop=lambda: None)
    yield
    ctl.room.clients.clear()
    ctl.room.cohosts.clear()
    ctl.room.playback_locked = False
    ctl.room.permission_mode = "auto"
    ctl.session = None


def _client(viewer, host=False):
    client = ctl.room.add(None, viewer, host=host)
    client.joined = True
    client.name = viewer
    return client


def run(client, msg):
    asyncio.run(ctl.handle(client, msg))


def test_two_person_room_viewer_can_pause_and_seek():
    _client("host", host=True)
    viewer = _client("view")
    assert ctl.room.effective_permission_mode() == "equal"
    run(viewer, {"type": "play"})
    assert ctl.room.playing
    run(viewer, {"type": "pause"})
    assert not ctl.room.playing
    run(viewer, {"type": "seek", "position": 40})
    assert ctl.room.current_position() == pytest.approx(40, abs=1)


def test_managed_room_viewer_cannot_pause_or_seek_but_can_request():
    host = _client("host", host=True)
    viewer = _client("view")
    _client("third")
    assert ctl.room.effective_permission_mode() == "managed"
    run(host, {"type": "play"})
    run(viewer, {"type": "pause"})
    assert ctl.room.playing  # refused
    run(viewer, {"type": "seek", "position": 40})
    assert ctl.room.current_position() == pytest.approx(0, abs=1)  # refused
    # Requesting a pause notifies the host and does not pause by itself.
    sent = []
    host.ws = SimpleNamespace(send_json=lambda msg: sent.append(msg))
    async def fake_send(msg, lossy=False):
        sent.append(msg)
    host.send = fake_send
    run(viewer, {"type": "pause_request"})
    assert ctl.room.playing
    assert {"type": "pause_request", "name": "view"} in sent


def test_managed_room_cohost_can_pause_and_seek():
    _client("host", host=True)
    cohost = _client("co")
    ctl.room.cohosts.add("co")
    _client("view")
    assert ctl.room.effective_permission_mode() == "managed"
    run(cohost, {"type": "play"})
    run(cohost, {"type": "seek", "position": 30})
    assert ctl.room.current_position() == pytest.approx(30, abs=1)
    run(cohost, {"type": "pause"})
    assert not ctl.room.playing


def test_permission_mode_overrides():
    _client("host", host=True)
    viewer = _client("view")
    ctl.room.permission_mode = "managed"  # even with 2 people
    run(viewer, {"type": "play"})
    assert not ctl.room.playing
    _client("third")
    _client("fourth")
    ctl.room.permission_mode = "equal"  # even with 4 people
    run(viewer, {"type": "play"})
    assert ctl.room.playing
    run(viewer, {"type": "seek", "position": 20})
    assert ctl.room.current_position() == pytest.approx(20, abs=1)


def test_playback_lock_still_wins_in_equal_room():
    host = _client("host", host=True)
    viewer = _client("view")
    run(host, {"type": "playback_lock", "value": True})
    run(viewer, {"type": "seek", "position": 50})
    assert ctl.room.current_position() == pytest.approx(0, abs=1)


def test_viewer_cannot_close_or_open_film_by_default():
    # Endpoint level without TestClient (the httpx env issue breaks guest
    # requests in this sandbox): the guard every open/close/next route uses.
    from fastapi import HTTPException

    from server.main import api_media_close, can_change_media

    def fake_request(viewer, host="watch.example.com", client="100.64.0.11"):
        return SimpleNamespace(cookies={"cw_viewer": viewer},
                               headers={"host": host},
                               client=SimpleNamespace(host=client))

    guest = fake_request("perm-guest")
    assert can_change_media(guest) is False
    with pytest.raises(HTTPException) as exc:
        asyncio.run(api_media_close(guest))
    assert exc.value.status_code == 403
    ctl.room.cohosts.add("perm-co")
    assert can_change_media(fake_request("perm-co")) is True  # co-host may
    assert can_change_media(fake_request("perm-host", host="localhost:8000",
                                         client="127.0.0.1")) is True  # host may
