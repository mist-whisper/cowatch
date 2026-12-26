"""The room gate: who may come in, and for how long the invite link lives.

The access key alone used to be the whole door: anyone holding the link was in, for as
long as the key lasted. The gate adds the host's say on top of it:

- room type: a long room keeps its link; a short room's link expires (1 h, 6 h, 24 h,
  or when the session ends) and the key is rotated, so the old link dies.
- join approval (on by default): a guest with a valid link waits until the host or a
  co-host lets them in. Approval issues a pass cookie; every API, the HLS stream, the
  subtitles, the fonts and the websocket check it, not just the page.
- capacity, a ban list (by viewer cookie), and an empty room dissolving itself.

State lives in data/gate.json so it survives restarts. Pass tokens are stored hashed;
the key itself stays in access_key.txt (config._persistent_key) and is rotated here.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
from pathlib import Path
from typing import Optional

TTL_SECONDS = {"1h": 3600, "6h": 6 * 3600, "24h": 24 * 3600, "session": None}
DENIED_COOLDOWN_S = 60.0  # a refused guest cannot ask again at once
EMPTY_DISSOLVE_S = 300.0  # everyone gone: this long before the room dissolves itself
IP_SESSION_LIMIT = 3  # concurrent sessions from one address (when the address is real)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Gate:
    def __init__(self, data_dir: Path, key: str) -> None:
        self.data_dir = data_dir
        self.key = key  # the live access key; rotating writes access_key.txt too
        self.room_type = "long"  # long | short
        self.ttl = "6h"  # a key of TTL_SECONDS, for short rooms
        self.expires_at: Optional[float] = None  # wall time; None = no expiry (long, session)
        self.approval = os.environ.get("JOIN_APPROVAL", "on").lower() != "off"
        self.auto_dissolve = os.environ.get("AUTO_DISSOLVE", "on").lower() != "off"
        self.max_members = 8
        self.bans: dict[str, dict] = {}  # viewer cookie -> {name, at}
        self.cohosts: set[str] = set()  # viewer cookies the host trusted (co-hosts); survives restarts
        # viewer cookie -> exempt from mute-all / playback lock. Only the host's "no"
        # is stored: a co-host is exempt by default, the host may take it away per person.
        self.cohost_exempt: dict[str, bool] = {}
        self.passes: dict[str, str] = {}  # sha256(pass token) -> viewer cookie
        self.waiting: dict[str, dict] = {}  # viewer cookie -> {name, since, reason, ip}
        self.pending: dict[str, bool] = {}  # approved, pass not picked up yet -> over capacity?
        self.denied: dict[str, float] = {}  # viewer cookie -> when they may ask again
        self.empty_since: Optional[float] = None  # monotonic: the room became empty
        self._load()

    # ---- persistence ---------------------------------------------------------
    @property
    def _path(self) -> Path:
        return self.data_dir / "gate.json"

    def _load(self) -> None:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        if raw.get("roomType") in ("long", "short"):
            self.room_type = raw["roomType"]
        if raw.get("ttl") in TTL_SECONDS:
            self.ttl = raw["ttl"]
        if isinstance(raw.get("expiresAt"), (int, float)):
            self.expires_at = float(raw["expiresAt"])
        if isinstance(raw.get("approval"), bool) and "JOIN_APPROVAL" not in os.environ:
            self.approval = raw["approval"]
        if isinstance(raw.get("autoDissolve"), bool) and "AUTO_DISSOLVE" not in os.environ:
            self.auto_dissolve = raw["autoDissolve"]
        if isinstance(raw.get("maxMembers"), int) and 1 <= raw["maxMembers"] <= 100:
            self.max_members = raw["maxMembers"]
        if isinstance(raw.get("bans"), dict):
            self.bans = {str(k): v for k, v in raw["bans"].items() if isinstance(v, dict)}
        if isinstance(raw.get("passes"), dict):
            self.passes = {str(k): str(v) for k, v in raw["passes"].items()}
        if isinstance(raw.get("cohosts"), list):
            self.cohosts = {str(v) for v in raw["cohosts"] if v}
        if isinstance(raw.get("cohostExempt"), dict):
            self.cohost_exempt = {str(k): bool(v) for k, v in raw["cohostExempt"].items()
                                  if k and str(k) in self.cohosts}

    def save(self) -> None:
        data = {
            "roomType": self.room_type, "ttl": self.ttl, "expiresAt": self.expires_at,
            "approval": self.approval, "autoDissolve": self.auto_dissolve,
            "maxMembers": self.max_members, "bans": self.bans, "passes": self.passes,
            "cohosts": sorted(self.cohosts), "cohostExempt": self.cohost_exempt,
        }
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self._path)

    # ---- the key ---------------------------------------------------------------
    @property
    def current_key(self) -> str:
        # An ACCESS_KEY from the environment is the key, whatever the file says:
        # rotating writes a new file key, but the environment still wins.
        return os.environ.get("ACCESS_KEY") or self.key

    def key_ok(self, value: Optional[str]) -> bool:
        return bool(value) and secrets.compare_digest(value.encode(), self.current_key.encode())

    def rotate_key(self) -> str:
        """A new key, effective at once: old links and every pass stop working."""
        from .config import new_access_key

        if "ACCESS_KEY" not in os.environ:
            self.key = new_access_key(self.data_dir)
        self.passes.clear()
        self.waiting.clear()
        self.pending.clear()
        self.denied.clear()
        if self.room_type == "short":
            self._arm_expiry()
        self.save()
        return self.key

    def _arm_expiry(self) -> None:
        seconds = TTL_SECONDS.get(self.ttl)
        self.expires_at = time.time() + seconds if seconds else None

    def configure(self, room_type: str, ttl: str, approval: bool, auto_dissolve: bool,
                  max_members: int) -> None:
        """The settings page's gate section. Switching to a short room (or changing its
        ttl) starts the clock; a long room has no expiry."""
        changed_clock = room_type != self.room_type or ttl != self.ttl
        self.room_type, self.ttl = room_type, ttl
        self.approval, self.auto_dissolve = approval, auto_dissolve
        self.max_members = max(1, min(100, max_members))
        if room_type == "long":
            self.expires_at = None
        elif changed_clock or self.expires_at is None and TTL_SECONDS.get(ttl):
            self._arm_expiry()
        self.save()

    def renew(self) -> None:
        """A short room lives longer: the clock starts again, the link stays."""
        if self.room_type == "short":
            self._arm_expiry()
            self.save()

    def expired(self) -> bool:
        return self.room_type == "short" and self.expires_at is not None and time.time() >= self.expires_at

    def remaining_s(self) -> Optional[int]:
        if self.room_type != "short" or self.expires_at is None:
            return None
        return max(0, int(self.expires_at - time.time()))

    # ---- passes, bans, waiting ---------------------------------------------------
    def pass_ok(self, token: Optional[str], viewer: str) -> bool:
        return bool(token) and bool(viewer) and self.passes.get(_hash(token)) == viewer

    def approve(self, viewer: str, over_capacity: bool = False) -> None:
        self.waiting.pop(viewer, None)
        self.denied.pop(viewer, None)
        self.pending[viewer] = over_capacity

    def issue_pass(self, viewer: str) -> str:
        token = secrets.token_urlsafe(24)
        self.passes[_hash(token)] = viewer
        self.waiting.pop(viewer, None)
        self.pending.pop(viewer, None)
        self.denied.pop(viewer, None)
        self.save()
        return token

    def revoke_passes(self, viewer: str) -> None:
        self.passes = {h: v for h, v in self.passes.items() if v != viewer}
        self.save()

    def set_cohost(self, viewer: str, value: bool) -> None:
        """Trust (or untrust) a browser as co-host. Persisted: a restart must not
        quietly demote the people the host already let in."""
        if not viewer:
            return
        if value:
            self.cohosts.add(viewer)
        else:
            self.cohosts.discard(viewer)
            self.cohost_exempt.pop(viewer, None)  # trusted again later: exempt by default again
        self.save()

    def set_cohost_exempt(self, viewer: str, value: bool) -> None:
        """The host decides whether a co-host is exempt from mute-all and the playback
        lock. Approval rights stay either way. Persisted like the co-host list."""
        if not viewer or viewer not in self.cohosts:
            return
        if value:
            self.cohost_exempt.pop(viewer, None)  # the default needs no record
        else:
            self.cohost_exempt[viewer] = False
        self.save()

    def cohost_is_exempt(self, viewer: str) -> bool:
        return viewer in self.cohosts and self.cohost_exempt.get(viewer, True)

    def is_banned(self, viewer: str) -> bool:
        return bool(viewer) and viewer in self.bans

    def ban(self, viewer: str, name: str) -> None:
        if viewer:
            self.bans[viewer] = {"name": name, "at": int(time.time())}
            self.cohosts.discard(viewer)  # banned is banned, co-host or not
            self.cohost_exempt.pop(viewer, None)
            self.waiting.pop(viewer, None)
            self.pending.pop(viewer, None)
            self.revoke_passes(viewer)
            self.save()

    def unban(self, viewer: str) -> bool:
        if self.bans.pop(viewer, None) is None:
            return False
        self.save()
        return True

    def ask(self, viewer: str, name: str, reason: str, ip: str = "") -> dict:
        entry = self.waiting.get(viewer)
        if entry is None:
            entry = {"name": name, "since": time.time(), "reason": reason, "ip": ip}
            self.waiting[viewer] = entry
        else:
            entry["name"] = name or entry["name"]
            entry["reason"] = reason
        return entry

    def deny(self, viewer: str) -> None:
        self.waiting.pop(viewer, None)
        self.denied[viewer] = time.time() + DENIED_COOLDOWN_S

    def denied_for(self, viewer: str) -> int:
        """Seconds until a refused guest may ask again (0 = may ask)."""
        return max(0, int(self.denied.get(viewer, 0) - time.time()))

    def waiting_list(self) -> list[dict]:
        now = time.time()
        return [{"viewer": viewer, "name": e["name"], "reason": e["reason"],
                 "waitedS": int(now - e["since"])}
                for viewer, e in sorted(self.waiting.items(), key=lambda kv: kv[1]["since"])]

    def reset(self) -> None:
        """Back to first-run: no co-hosts, bans, passes or waiting guests, defaults on.
        The caller rotates the key; the file is rewritten from this state."""
        self.room_type, self.ttl, self.expires_at = "long", "6h", None
        self.approval = os.environ.get("JOIN_APPROVAL", "on").lower() != "off"
        self.auto_dissolve = os.environ.get("AUTO_DISSOLVE", "on").lower() != "off"
        self.max_members = 8
        self.bans.clear(); self.cohosts.clear(); self.cohost_exempt.clear()
        self.passes.clear(); self.waiting.clear(); self.pending.clear(); self.denied.clear()
        self.empty_since = None
        self.save()

    def public(self) -> dict:
        """What the settings page shows (host only; no tokens, no viewer cookies of passes)."""
        return {
            "roomType": self.room_type, "ttl": self.ttl, "remainingS": self.remaining_s(),
            "approval": self.approval, "autoDissolve": self.auto_dissolve,
            "maxMembers": self.max_members,
            "bans": [{"viewer": v, "name": b.get("name", "?"), "at": b.get("at", 0)}
                     for v, b in self.bans.items()],
        }
