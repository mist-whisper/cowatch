"""Is there a newer Co-Watch, and (only when the host asks) install it?

Once, about 30 s after the start, and then once a day, the server asks GitHub for the latest
release of this fork. Versions compare in full, including the fork's -zh.N suffix, so
0.4.1-zh.15 prompts a 0.4.1-zh.14 host. The host (and only the host) sees the notice in the
Share card, the settings page and the tray menu.

Installing is never automatic. When the host clicks update, the installer asset named for
that exact version is downloaded into the data folder (a .part file, resumed with a Range
request when a retry finds one), checked against the size and SHA-256 digest GitHub reports
for the asset, and only then handed to a small detached helper that runs it silently. The
installer closes this app itself and launches the new one, which opens the room; if the
installer exits with an error, the helper relaunches the old app and leaves a failure note
the settings page shows next to the release-page link. A build without a digest, a wrong
asset name or a download from anywhere but this repo's releases is refused: the release
page stays the manual way.

The request carries nothing about the user: a generic User-Agent with the version, no token.
UPDATE_CHECK=0 turns the check off (the tests run with it off); UPDATE_URL points it
elsewhere (the browser test answers from a local server)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import time
import subprocess
import sys
from pathlib import Path
from typing import Optional

import httpx

from .net import tls
from .version import VERSION

log = logging.getLogger("cowatch")

REPO = "mist-whisper/cowatch"  # this fork: its own releases, not upstream's
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASE_PAGE = f"https://github.com/{REPO}/releases/tag/"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
FIRST_DELAY_S = 30
EVERY_S = 24 * 3600
TIMEOUT_S = 10
DOWNLOAD_TIMEOUT_S = 60  # per read; a 98 MB installer on a slow link takes its time
TRANSPORT: Optional[httpx.AsyncBaseTransport] = None  # tests: an httpx transport in place of GitHub

# The fork's -zh.N counts in full. A plain upstream release (no suffix) sorts as zh.0 of its
# base, so 0.4.2 prompts 0.4.1-zh.14 and 0.4.1-zh.1 prompts a plain 0.4.1.
_SEMVER = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:-zh\.(\d+))?")
_DIGEST = re.compile(r"sha256:([0-9a-f]{64})")


def parse(tag: object) -> Optional[tuple[int, int, int, int]]:
    """"v0.4.1-zh.15" -> (0, 4, 1, 15); "v0.10.0" -> (0, 10, 0, 0). Anything else -> None."""
    if not isinstance(tag, str):
        return None
    m = _SEMVER.fullmatch(tag.strip())
    if not m:
        return None
    return (int(m[1]), int(m[2]), int(m[3]), int(m[4] or 0))


def version_text(tag: object) -> Optional[str]:
    """"v0.4.1-zh.15" -> "0.4.1-zh.15"; "v0.10.0" -> "0.10.0"."""
    parsed = parse(tag)
    if parsed is None:
        return None
    base = "%d.%d.%d" % parsed[:3]
    return f"{base}-zh.{parsed[3]}" if parsed[3] else base


def is_newer(tag: object, current: str = VERSION) -> bool:
    latest, mine = parse(tag), parse(current)
    return latest is not None and mine is not None and latest > mine


def installer_asset(data: object, version: str) -> Optional[dict]:
    """The one asset an OTA install may run: this repo's installer for exactly this version,
    with the size and SHA-256 digest GitHub reports. Anything else -> None (manual way)."""
    if not isinstance(data, dict):
        return None
    name = f"CoWatch-Setup-{version}.exe"
    for asset in data.get("assets") or []:
        if not isinstance(asset, dict) or asset.get("name") != name:
            continue
        url = asset.get("browser_download_url")
        size = asset.get("size")
        digest = _DIGEST.fullmatch(str(asset.get("digest") or ""))
        if not (isinstance(url, str) and url.startswith(DOWNLOAD_PREFIX)):
            return None
        if not (isinstance(size, int) and 0 < size < 2_000_000_000) or not digest:
            return None
        return {"name": name, "url": url, "size": size, "sha256": digest[1]}
    return None


class UpdateError(Exception):
    """A short code the page translates (err_update_*)."""


class UpdateCheck:
    def __init__(self, url: str = LATEST_URL, current: str = VERSION) -> None:
        self.url = url
        self.current = current
        # {"version", "url", "asset"} when a newer release is out; asset may be None
        self.latest: Optional[dict] = None
        self.failing = False  # an unreachable GitHub is logged once, not every day

    async def check(self) -> Optional[dict]:
        headers = {"User-Agent": f"Co-Watch/{self.current}", "Accept": "application/vnd.github+json"}
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_S, verify=tls(), transport=TRANSPORT,
                                         headers=headers, follow_redirects=True) as client:
                res = await client.get(self.url)
                res.raise_for_status()
                data = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            if not self.failing:
                log.info("Update check failed: %s", exc or type(exc).__name__)
            self.failing = True
            return self.latest
        self.failing = False
        if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
            return self.latest
        tag = data.get("tag_name")
        if is_newer(tag, self.current):
            version = version_text(tag)
            if not self.latest or self.latest["version"] != version:
                log.info("Co-Watch %s is out (this is %s)", version, self.current)
            self.latest = {"version": version, "url": RELEASE_PAGE + tag.strip(),
                           "asset": installer_asset(data, version)}
        else:
            self.latest = None
        return self.latest

    async def loop(self, first_delay: float = FIRST_DELAY_S) -> None:
        await asyncio.sleep(first_delay)
        while True:
            await self.check()
            await asyncio.sleep(EVERY_S)


def public_latest(latest: Optional[dict]) -> Optional[dict]:
    """What the page sees: the version, the release page, and whether one click can install
    it here. The asset's own address stays server-side."""
    if not latest:
        return None
    return {"version": latest["version"], "url": latest["url"],
            "installable": bool(latest.get("asset")) and can_install()}


def can_install() -> bool:
    """OTA replaces the installed Windows app. From source (or elsewhere) the release page
    is the way, and the button says so instead of pretending."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


# The detached helper: waits for the silent installer, relaunches the old app if it failed.
# It must outlive this process (the installer kills CoWatch.exe with its tree), so it is
# spawned detached and outside the job object; see launch_installer.
HELPER_PS1 = r"""
param([string]$Installer, [string]$AppExe, [string]$StateFile, [string]$LogFile, [string]$ExpectedVersion)
$ErrorActionPreference = 'SilentlyContinue'
function Write-Log([string]$Message) {
  $line = ('{0} {1}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Message)
  Add-Content -LiteralPath $LogFile -Value $line -Encoding utf8
}
function Write-State([string]$State, [string]$ErrorCode) {
  $note = @{ state = $State }
  if ($ErrorCode) { $note.error = $ErrorCode }
  $note | ConvertTo-Json | Set-Content -LiteralPath $StateFile -Encoding utf8
}
function Start-OldApp {
  if (Test-Path -LiteralPath $AppExe) {
    Write-Log "relaunching $AppExe"
    Start-Process -FilePath $AppExe
  }
}
Write-Log "helper start installer=$Installer app=$AppExe expected=$ExpectedVersion"
Start-Sleep -Seconds 1
# Close the running app ourselves and prove the exe is writable before the
# installer runs: a locked exe must fail here, never half-install.
$appName = [IO.Path]::GetFileNameWithoutExtension($AppExe)
Get-Process -Name $appName -ErrorAction SilentlyContinue | Where-Object {
  try { $_.Path -eq $AppExe } catch { $false }
} | ForEach-Object {
  Write-Log "stopping pid=$($_.Id)"
  Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
}
$deadline = (Get-Date).AddSeconds(10)
while ((Get-Date) -lt $deadline) {
  $left = @(Get-Process -Name $appName -ErrorAction SilentlyContinue | Where-Object {
    try { $_.Path -eq $AppExe } catch { $false } })
  if ($left.Count -eq 0) { break }
  Start-Sleep -Milliseconds 250
}
$probe = "$AppExe.ota-check"
$writable = $false
if (Test-Path -LiteralPath $AppExe) {
  try {
    Move-Item -LiteralPath $AppExe -Destination $probe -Force -ErrorAction Stop
    Move-Item -LiteralPath $probe -Destination $AppExe -Force -ErrorAction Stop
    $writable = $true
  } catch {
    Write-Log "exe not writable: $($_.Exception.Message)"
    if ((Test-Path -LiteralPath $probe) -and -not (Test-Path -LiteralPath $AppExe)) {
      Move-Item -LiteralPath $probe -Destination $AppExe -Force -ErrorAction SilentlyContinue
    }
  }
}
if (-not $writable) {
  Write-Log 'aborting before install: exe locked'
  Write-State 'failed' 'update_install_failed'
  Start-OldApp
  exit 1
}
Write-Log 'exe writable; running silent installer'
$p = Start-Process -FilePath $Installer -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait -PassThru
$code = if ($null -eq $p) { 'none' } else { $p.ExitCode }
Write-Log "installer exit=$code"
$installed = ''
if (Test-Path -LiteralPath $AppExe) {
  try { $installed = (Get-Item -LiteralPath $AppExe).VersionInfo.ProductVersion } catch { }
}
Write-Log "installed product version=$installed"
$versionOk = (-not $ExpectedVersion) -or ($installed -like "$ExpectedVersion*") -or
  ($installed -replace '-zh\.(\d+)$', '.$1' -eq ($ExpectedVersion -replace '-zh\.(\d+)$', '.$1'))
if ($null -eq $p -or $p.ExitCode -ne 0 -or -not $versionOk) {
  Write-Log 'install failed; manual download from the release page'
  Write-State 'failed' 'update_install_failed'
  Start-OldApp
  exit 1
}
Write-State 'done' ''
$running = @(Get-Process -Name $appName -ErrorAction SilentlyContinue | Where-Object {
  try { $_.Path -eq $AppExe } catch { $false } })
if ($running.Count -eq 0) { Start-OldApp } else { Write-Log 'new app already running' }
Write-Log 'helper done'
"""


def append_update_log(directory: Path, message: str) -> None:
    """One timestamped line in updates/update.log; never raises."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(directory / "update.log", "a", encoding="utf-8") as fh:
            fh.write(f"{stamp} {message}\n")
    except OSError:
        pass


def write_update_note(state_file: Path, state: str, error: Optional[str] = None) -> None:
    try:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        note = {"state": state}
        if error:
            note["error"] = error
        state_file.write_text(json.dumps(note), encoding="utf-8")
    except OSError:
        pass


def launch_installer(installer: Path, state_file: Path, app_exe: Optional[Path] = None) -> None:
    """Hand the verified installer to the detached helper and let it close us. Raises
    UpdateError when this build cannot install itself."""
    if not can_install():
        raise UpdateError("update_manual")
    app_exe = app_exe or Path(sys.executable)
    state_file.parent.mkdir(parents=True, exist_ok=True)
    helper = state_file.parent / "install-update.ps1"
    helper.write_text(HELPER_PS1, encoding="utf-8")
    log_file = state_file.parent / "update.log"
    expected = ""
    m = re.search(r"CoWatch-Setup-(.+)\.exe$", installer.name)
    if m:
        expected = m[1]
    append_update_log(state_file.parent, f"launch helper installer={installer.name} expected={expected}")
    flags = 0
    if sys.platform == "win32":
        flags = (subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
                 | 0x01000000)  # CREATE_BREAKAWAY_FROM_JOB: survive the installer's kill
    try:
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(helper),
             "-Installer", str(installer), "-AppExe", str(app_exe), "-StateFile", str(state_file),
             "-LogFile", str(log_file), "-ExpectedVersion", expected],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=flags, close_fds=True)
    except OSError as exc:
        append_update_log(state_file.parent, f"helper launch failed: {exc}")
        write_update_note(state_file, "failed", "update_install_failed")
        raise UpdateError("update_install_failed") from exc


class UpdateInstaller:
    """One download at a time, with progress the settings page polls. The .part file stays
    after a failure, so pressing update again resumes instead of starting over."""

    def __init__(self, data_dir: Path, check: UpdateCheck) -> None:
        self.dir = Path(data_dir) / "updates"
        self.check = check
        self.state = "idle"  # idle | downloading | verifying | installing | failed | done
        self.error: Optional[str] = None
        self.got = 0
        self.total = 0
        self.task: Optional[asyncio.Task] = None
        self._read_note()

    @property
    def state_file(self) -> Path:
        return self.dir / "update-state.json"

    def _read_note(self) -> None:
        """The helper's note from the last install attempt, if it left one."""
        try:
            note = json.loads(self.state_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(note, dict) and note.get("state") in ("failed", "done"):
            self.state = note["state"]
            self.error = note.get("error")

    def public(self) -> dict:
        return {"state": self.state, "error": self.error, "got": self.got, "total": self.total,
                "percent": round(100 * self.got / self.total) if self.total else 0,
                "installable": can_install()}

    def start(self) -> dict:
        if self.task is not None and not self.task.done():
            return self.public()
        latest = self.check.latest
        if not latest or not latest.get("asset"):
            raise UpdateError("update_manual")
        if not can_install():
            raise UpdateError("update_manual")
        self.state, self.error = "downloading", None
        self.got, self.total = 0, latest["asset"]["size"]
        self.task = asyncio.get_running_loop().create_task(self._run(latest["asset"]))
        return self.public()

    async def _run(self, asset: dict) -> None:
        try:
            installer = await self._download(asset)
            self.state = "installing"
            self.dir.mkdir(parents=True, exist_ok=True)
            self.state_file.unlink(missing_ok=True)
            launch_installer(installer, self.state_file)
        except UpdateError as exc:
            self.state, self.error = "failed", str(exc)
            log.info("Update install failed: %s", exc)
            append_update_log(self.dir, f"failed: {exc}; manual download from the release page")
            write_update_note(self.state_file, "failed", str(exc))
        except Exception as exc:  # the page still gets the manual way
            self.state, self.error = "failed", "update_download_failed"
            log.info("Update install failed: %s", exc)
            append_update_log(self.dir, f"failed: {exc!r}; manual download from the release page")
            write_update_note(self.state_file, "failed", "update_download_failed")

    async def _download(self, asset: dict) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        final = self.dir / asset["name"]
        part = self.dir / (asset["name"] + ".part")
        if final.is_file() and final.stat().st_size == asset["size"] \
                and await asyncio.to_thread(self._sha256, final) == asset["sha256"]:
            self.got = self.total = asset["size"]
            return final
        have = part.stat().st_size if part.is_file() else 0
        if have > asset["size"]:
            part.unlink()
            have = 0
        self.got, self.total = have, asset["size"]
        headers = {"User-Agent": f"Co-Watch/{VERSION}"}
        if have:
            headers["Range"] = f"bytes={have}-"
        timeout = httpx.Timeout(DOWNLOAD_TIMEOUT_S, connect=TIMEOUT_S)
        try:
            async with httpx.AsyncClient(timeout=timeout, verify=tls(), transport=TRANSPORT,
                                         headers=headers, follow_redirects=True) as client:
                async with client.stream("GET", asset["url"]) as res:
                    if have and res.status_code == 200:
                        have = 0  # the server ignored the Range: start the file over
                    elif have and res.status_code != 206:
                        raise UpdateError("update_download_failed")
                    res.raise_for_status()
                    mode = "ab" if have else "wb"
                    self.got = have
                    with open(part, mode) as fh:
                        async for chunk in res.aiter_bytes(256 * 1024):
                            fh.write(chunk)
                            self.got += len(chunk)
                            if self.got > asset["size"]:
                                raise UpdateError("update_bad_download")
        except UpdateError:
            raise
        except (httpx.HTTPError, OSError) as exc:
            raise UpdateError("update_download_failed") from exc
        self.state = "verifying"
        if part.stat().st_size != asset["size"] \
                or await asyncio.to_thread(self._sha256, part) != asset["sha256"]:
            part.unlink(missing_ok=True)  # corrupt: a retry must not resume from it
            raise UpdateError("update_bad_download")
        os.replace(part, final)
        return final

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
