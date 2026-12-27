"""Co-Watch in the tray: the Windows build's CoWatch.exe (see tools/build_windows.ps1).

A double click puts an icon in the tray (next to the clock) and opens the room in the browser.
The server runs as with run.py, in a thread of this process; its menu: open the room, copy
the friends' link, settings, quit. Quitting stops the server, the HTTPS link and the torrent
helper too. Works from the source as well:

    python tray.py
"""

from __future__ import annotations

import ctypes
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

FROZEN = bool(getattr(sys, "frozen", False))
LOG_LIMIT = 5 * 1024 * 1024

TEXTS = {
    "tr": {"open": "Odayı aç", "copy": "Arkadaş linkini kopyala", "settings": "Ayarlar", "quit": "Çıkış",
           "copied": "Link kopyalandı; arkadaşına gönder.", "no_link": "Arkadaş linki henüz yok; Paylaş kartına bak.",
           "failed": "Co-Watch durdu. Ayrıntı: {log}", "update": "Güncelleme var: {version}",
           "update_found": "Co-Watch {version} çıktı. Ayarlardan güncelleyebilirsin."},
    "en": {"open": "Open the room", "copy": "Copy the friends' link", "settings": "Settings", "quit": "Quit",
           "copied": "Link copied; send it to your friend.", "no_link": "No friends' link yet; see the Share card.",
           "failed": "Co-Watch stopped. Details: {log}", "update": "Update available: {version}",
           "update_found": "Co-Watch {version} is out. Update it from Settings."},
    "ru": {"open": "Открыть комнату", "copy": "Скопировать ссылку для друзей", "settings": "Настройки",
           "quit": "Выход", "copied": "Ссылка скопирована; отправьте её другу.",
           "no_link": "Ссылки для друзей пока нет; см. карточку «Поделиться».",
           "failed": "Co-Watch остановился. Подробности: {log}", "update": "Есть обновление: {version}",
           "update_found": "Вышла Co-Watch {version}. Обновите в настройках."},
    "zh": {"open": "打开房间", "copy": "复制朋友链接", "settings": "设置", "quit": "退出",
           "copied": "链接已复制，发给朋友吧。", "no_link": "朋友链接还没有；看「分享」卡片。",
           "failed": "同映已停止。详情：{log}", "update": "有新版本：{version}",
           "update_found": "同映 {version} 已发布，可在设置里更新。"},
}


def ui_lang() -> str:
    """Windows' display language, among the app's four; Chinese otherwise."""
    try:
        primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
    except (AttributeError, OSError):
        return "zh"
    return {0x1F: "tr", 0x19: "ru", 0x04: "zh"}.get(primary, "zh")


def prepare() -> Path:
    """The installed app brings its own ffmpeg and Node (tools\\ next to CoWatch.exe) and has no
    console: what the server prints goes to a log file in the data folder."""
    from server.config import default_data_dir

    if FROZEN:
        tools = Path(sys.executable).parent / "tools"
        os.environ["PATH"] = str(tools) + os.pathsep + os.environ.get("PATH", "")
    data_dir = Path(os.environ.get("DATA_DIR") or default_data_dir())
    data_dir.mkdir(parents=True, exist_ok=True)
    log = data_dir / "cowatch.log"
    if sys.stdout is None or not sys.stdout.isatty():
        if log.is_file() and log.stat().st_size > LOG_LIMIT:
            try:
                log.replace(log.with_suffix(".old.log"))
            except OSError:  # Windows: open in the Co-Watch that runs already, which this start only shows
                pass
        stream = open(log, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 (lives as long as the app)
        sys.stdout = sys.stderr = stream
    return log


def already_running() -> bool:
    """One Co-Watch per user: a second start only opens the room of the first."""
    if os.name != "nt":
        return False
    # `use_last_error`: ctypes keeps the error of this very call; GetLastError() asked afterwards may
    # already be another's.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    ctypes.set_last_error(0)
    kernel32.CreateMutexW(None, False, "Local\\CoWatchTray")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def room_link() -> str:
    from server.config import get_settings

    cfg = get_settings()
    return f"http://localhost:{cfg.port}/?k={cfg.access_key}"


def wait_for_port(port: int, timeout: float = 60) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=1):
                return True
        except OSError:
            time.sleep(0.3)
    return False


def copy_text(text: str) -> None:
    subprocess.run(["clip"], input=text.encode("utf-16-le"), check=False,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def draw_icon(size: int = 64):
    """The app's mark (银幕双人): a screen with a play sign, two viewers below.
    Drawn with PIL at build time into the .ico (installer, shortcuts, tray), so no
    binary icon needs to live in git; assets/logo.svg is the same mark for the web."""
    from PIL import Image, ImageDraw

    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = s / 100
    d.rounded_rectangle((3*u, 3*u, 97*u, 97*u), radius=22*u, fill="#0e1726")
    d.rounded_rectangle((15*u, 15*u, 85*u, 58*u), radius=7*u, fill="#16263d",
                        outline="#4C9AFF", width=max(1, round(5*u)))
    d.polygon([(44*u, 27*u), (44*u, 46*u), (60*u, 36.5*u)], fill="#f2ead8")
    for cx, color in ((36, "#f2ead8"), (64, "#4C9AFF")):
        d.ellipse(((cx-9)*u, 61*u, (cx+9)*u, 79*u), fill=color)
        d.pieslice(((cx-15)*u, 78*u, (cx+15)*u, 102*u), 180, 360, fill=color)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    log = prepare()
    if already_running():
        webbrowser.open(room_link())
        return

    import pystray

    import run
    from server.version import VERSION

    lang = ui_lang()
    text = TEXTS[lang]
    brand = "同映" if lang == "zh" else "Co-Watch"
    launcher = run.Launcher()
    state = {"opened": False, "failed": False}

    def serve() -> None:
        try:
            launcher.run()
        except Exception:  # keep the tray, so the user can read why and quit
            traceback.print_exc()
            state["failed"] = True
            icon.notify(text["failed"].format(log=log), brand)

    def open_when_up() -> None:
        while launcher.local_link is None and not state["failed"]:
            time.sleep(0.2)
        from server.config import get_settings

        if not state["failed"] and wait_for_port(get_settings().port):
            webbrowser.open(launcher.local_link)

    def open_room(_icon=None, _item=None) -> None:
        if launcher.local_link:
            webbrowser.open(launcher.local_link)

    def open_settings(_icon=None, _item=None) -> None:
        if launcher.local_link:
            webbrowser.open(launcher.local_link + "#settings")

    def copy_link(_icon=None, _item=None) -> None:
        if launcher.friend_link:
            copy_text(launcher.friend_link)
            icon.notify(text["copied"], brand)
        else:
            icon.notify(text["no_link"], brand)

    def quit_app(_icon=None, _item=None) -> None:
        launcher.stop()
        worker.join(timeout=15)
        icon.stop()

    update_version = {"version": None}

    def build_menu():
        items = [
            pystray.MenuItem(text["open"], open_room, default=True),  # also a click on the icon
            pystray.MenuItem(text["copy"], copy_link),
            pystray.MenuItem(text["settings"], open_settings),
        ]
        if update_version["version"]:
            items.append(pystray.MenuItem(
                text["update"].format(version=update_version["version"]), open_settings))
        items += [
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(f"{brand} {VERSION}", lambda _icon, _item: None, enabled=False),
            pystray.MenuItem(text["quit"], quit_app),
        ]
        return pystray.Menu(*items)

    def watch_update() -> None:
        """The tray says when a newer release is out; installing stays one click in
        Settings, never automatic."""
        import asyncio

        from server import updates
        from server.config import get_settings

        cfg = get_settings()
        if not cfg.update_check:
            return
        check = updates.UpdateCheck(cfg.update_url)
        time.sleep(30)
        while True:
            latest = asyncio.run(check.check())
            if latest and latest["version"] != update_version["version"]:
                update_version["version"] = latest["version"]
                icon.menu = build_menu()
                icon.notify(text["update_found"].format(version=latest["version"]), brand)
            time.sleep(24 * 3600)

    icon = pystray.Icon("CoWatch", draw_icon(64), brand, menu=build_menu())
    worker = threading.Thread(target=serve, name="server", daemon=True)
    worker.start()
    threading.Thread(target=open_when_up, daemon=True).start()
    threading.Thread(target=watch_update, daemon=True).start()
    icon.run()


if __name__ == "__main__":
    main()
