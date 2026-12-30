"""Cloudflare Tunnel as a second door into the room (bring your own).

The host makes a tunnel in their own Cloudflare account, points a public hostname at
http://localhost:<port>, and gives Co-Watch the hostname — and, if they want Co-Watch to run
the connector itself, the tunnel token. With no token Co-Watch only writes the link: the
connector is then the host's own cloudflared service, which is how the first user runs it.
Nothing of ours is in the path either way; Funnel stays the zero-setup door and the fallback.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

log = logging.getLogger("cowatch.tunnel")

ROOT = Path(__file__).resolve().parent.parent
# A public hostname, optionally pasted as a whole address: "https://watch.example.com/".
_HOSTNAME = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
PROTOCOLS = ("auto", "quic", "http2")


def normalize_hostname(value: str) -> str:
    """The bare hostname from what the host typed, or "" when it is not one."""
    text = (value or "").strip().lower()
    text = re.sub(r"^https?://", "", text)
    text = text.split("/", 1)[0].split("?", 1)[0].strip().rstrip(".")
    if ":" in text:  # a port makes no sense on the public side; Cloudflare serves 443
        text = text.split(":", 1)[0]
    return text if _HOSTNAME.match(text) else ""


def tunnel_link(hostname: str, key: str) -> Optional[str]:
    host = normalize_hostname(hostname)
    return f"https://{host}/?k={key}" if host else None


def entrance(headers, host_header: str, tunnel_hostname: str = "") -> str:
    """Which door a connection came through: "tunnel", "funnel" or "other".

    Cloudflare stamps its requests (CF-Connecting-IP, CF-Ray); Tailscale Serve/Funnel adds
    Tailscale-User-Login and the link's host ends in .ts.net. The distinction is what keeps
    Tunnel viewers out of Funnel's shared-relay bitrate budget (main.remote_viewers)."""
    names = {str(k).lower() for k in headers}
    host = (host_header or "").strip().lower()
    host = host[1:].split("]", 1)[0] if host.startswith("[") else host.rsplit(":", 1)[0] if host.count(":") == 1 else host
    if "cf-connecting-ip" in names or "cf-ray" in names:
        return "tunnel"
    if tunnel_hostname and host == normalize_hostname(tunnel_hostname):
        return "tunnel"
    if "tailscale-user-login" in names or host.endswith(".ts.net"):
        return "funnel"
    return "other"


def find_cloudflared() -> Optional[str]:
    """The bundled connector first (tools\\cloudflared.exe in the Windows build, next to
    ffmpeg), then one the host installed themselves and put on PATH."""
    exe = "cloudflared.exe" if sys.platform == "win32" else "cloudflared"
    here = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else ROOT
    for folder in (here / "tools", here, ROOT / "tools"):
        candidate = folder / exe
        if candidate.is_file():
            return str(candidate)
    return shutil.which("cloudflared")


class TunnelConnector:
    """Runs cloudflared for the host's tunnel and keeps it up: a crash restarts it with
    backoff, stopping the app stops it. The token travels in the TUNNEL_TOKEN environment
    variable (cloudflared reads it there), never on the command line where the process list
    would show it, and never into a log line."""

    def __init__(self, enabled: bool, hostname: str, token: str, protocol: str = "auto") -> None:
        self.enabled = enabled
        self.hostname = normalize_hostname(hostname)
        self._token = (token or "").strip()
        self.protocol = protocol if protocol in PROTOCOLS else "auto"
        self._proc: Optional[subprocess.Popen] = None
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        # off | link-only | missing | connecting | connected | error
        self.state = self._initial_state()
        self.detail = ""

    def _initial_state(self) -> str:
        if not self.enabled or not self.hostname:
            return "off"
        if not self._token:
            return "link-only"  # the host runs their own cloudflared (a Windows service)
        return "connecting"

    def public(self) -> dict:
        """What the share card and settings page may know: never the token."""
        return {"enabled": self.enabled, "hostname": self.hostname, "state": self.state,
                "protocol": self.protocol, "detail": self.detail}

    def command(self, exe: str) -> list[str]:
        cmd = [exe, "tunnel", "--no-autoupdate"]
        if self.protocol != "auto":
            cmd += ["--protocol", self.protocol]
        return cmd + ["run"]

    def start(self) -> None:
        if self.state != "connecting" or self._thread is not None:
            return
        self._thread = threading.Thread(target=self._supervise, name="cloudflared", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            proc, self._proc = self._proc, None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if self._thread is not None:
            self._thread.join(timeout=6)
            self._thread = None

    def _supervise(self) -> None:
        exe = find_cloudflared()
        if not exe:
            self.state = "missing"
            self.detail = "cloudflared not found"
            log.warning("tunnel: no cloudflared binary (bundled or on PATH); link only")
            return
        env = {**os.environ, "TUNNEL_TOKEN": self._token, "NO_AUTOUPDATE": "true"}
        delay = 2.0
        while not self._stop.is_set():
            self.state = "connecting"
            try:
                proc = subprocess.Popen(
                    self.command(exe), env=env, stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                    encoding="utf-8", errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError as exc:
                self.state, self.detail = "error", str(exc)[:200]
                log.warning("tunnel: cloudflared would not start: %s", exc)
                return
            with self._lock:
                self._proc = proc
            assert proc.stdout is not None
            for line in proc.stdout:  # cloudflared logs to stderr; merged above
                if "Registered tunnel connection" in line:
                    if self.state != "connected":
                        log.info("tunnel: connected (%s)", self.hostname)
                    self.state, self.detail, delay = "connected", "", 2.0
                elif "ERR" in line or "error" in line.lower():
                    # cloudflared's own words, minus anything token-shaped (it does not log
                    # the token, but a pasted one in an error must not reach our log either).
                    self.detail = re.sub(r"[A-Za-z0-9+/=_-]{40,}", "***", line.strip())[:200]
            proc.wait()
            with self._lock:
                if self._proc is proc:
                    self._proc = None
            if self._stop.is_set():
                return
            self.state = "error"
            log.warning("tunnel: cloudflared exited (%s); restarting in %.0f s", proc.returncode, delay)
            self._stop.wait(delay)
            delay = min(delay * 2, 60.0)
