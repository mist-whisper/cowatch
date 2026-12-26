"""Start Co-Watch: the torrent helper (Node), the web server (FastAPI) and the HTTPS link
(Tailscale Serve or Funnel) together. Saving the settings page restarts them.

    python run.py
"""

from __future__ import annotations

import importlib
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from server import tailscale, winjob  # noqa: E402
from server.config import get_settings  # noqa: E402

LOOPBACK = ("127.0.0.1", "localhost", "::1")

TEXTS = {
    "zh": {
        "node_missing": "! 没找到 Node.js：磁力链接功能关闭（本地文件照常可用）。",
        "helper_deps": "! torrent-helper 依赖还没装：运行 'cd torrent-helper && npm install'。",
        "tailscale_missing": "! 没装 Tailscale：没有 HTTPS 链接。",
        "tailscale_stopped": "! Tailscale 没运行或没登录：没有 HTTPS 链接。",
        "tailscale_failed": "! 'tailscale {connection}' 启动失败（原因见上面）：没有 HTTPS 链接。",
        "ready": "\nCo-Watch 就绪。",
        "this_pc": "  本机打开:      {link}",
        "friends": "  朋友链接:      {link}   <- 把这个发给朋友",
        "funnel_note": "  (Funnel：链接对互联网开放，朋友不用装 Tailscale 就能进。房间只靠链接里的\n"
                       "   密钥保护；链接只发给一起看的人。)",
        "serve_note": "  (Serve：朋友的设备上要有 Tailscale。想让他不装就进，在设置里选 Funnel。)",
        "tailscale_link": "  Tailscale 链接: {link}   <- 把这个发给朋友",
        "tailscale_ip_missing": "  没找到 Tailscale IP；用 'tailscale ip -4' 查到后，把链接里的 localhost 换成它。",
        "lan": "  同一局域网:    {link}",
        "http_note": "  (http 链接里朋友的摄像头和麦克风打不开；要用得走 Tailscale Serve。)",
        "share_card": "  设置和分享链接在页面上的「分享」卡片里。",
        "restarting": "\n设置已更改：正在重启…",
        "ffmpeg_missing": "! 没找到：{missing}。请安装 ffmpeg 并加入 PATH（或在 .env 里给出 FFMPEG/FFPROBE）。",
    },
    "en": {
        "node_missing": "! Node.js not found: torrents are off (local files still work).",
        "helper_deps": "! torrent-helper dependencies are not installed: run 'cd torrent-helper && npm install'.",
        "tailscale_missing": "! Tailscale is not installed: no HTTPS link.",
        "tailscale_stopped": "! Tailscale is not running or not signed in: no HTTPS link.",
        "tailscale_failed": "! 'tailscale {connection}' could not start (its message is above): no HTTPS link.",
        "ready": "\nCo-Watch is ready.",
        "this_pc": "  This computer: {link}",
        "friends": "  For friends:   {link}   <- send this one to your friend",
        "funnel_note": "  (Funnel: the link is open to the internet and your friend enters without installing\n"
                       "   Tailscale. Only the key in the link protects the room; send it only to the people\n"
                       "   you watch with.)",
        "serve_note": "  (Serve: your friend's device needs Tailscale. To let them in without it, pick Funnel\n"
                      "   in Settings.)",
        "tailscale_link": "  Tailscale link: {link}   <- send this one to your friend",
        "tailscale_ip_missing": "  Tailscale IP not found; learn it with 'tailscale ip -4' and put it in the link\n"
                                "  instead of localhost.",
        "lan": "  Same home network: {link}",
        "http_note": "  (On http links your friend's camera and microphone stay closed; that needs\n"
                     "   Tailscale Serve.)",
        "share_card": "  Settings and the share link are on the page's \"Share\" card.",
        "restarting": "\nSettings changed: restarting…",
        "ffmpeg_missing": "! Not found: {missing}. Install ffmpeg and add it to PATH (or give FFMPEG/FFPROBE in .env).",
    },
    "tr": {
        "node_missing": "! Node.js bulunamadı: torrent özelliği kapalı (yerel dosyalar çalışır).",
        "helper_deps": "! torrent-helper bağımlılıkları kurulu değil: 'cd torrent-helper && npm install' çalıştır.",
        "tailscale_missing": "! Tailscale kurulu değil: HTTPS linki yok.",
        "tailscale_stopped": "! Tailscale çalışmıyor ya da oturum açılmamış: HTTPS linki yok.",
        "tailscale_failed": "! 'tailscale {connection}' başlatılamadı (mesajı yukarıda): HTTPS linki yok.",
        "ready": "\nCo-Watch hazır.",
        "this_pc": "  Bu bilgisayardan:  {link}",
        "friends": "  Arkadaşlar için:   {link}   <- arkadaşına bunu gönder",
        "funnel_note": "  (Funnel: link internete açık, arkadaşın Tailscale kurmadan girer. Odayı sadece linkteki\n"
                       "   anahtar korur; linki yalnızca izleyeceğin kişilere gönder.)",
        "serve_note": "  (Serve: arkadaşının cihazında Tailscale olmalı. Kurmadan girsin istersen Ayarlar'dan Funnel'ı seç.)",
        "tailscale_link": "  Tailscale linki:   {link}   <- arkadaşına bunu gönder",
        "tailscale_ip_missing": "  Tailscale IP'si bulunamadı; 'tailscale ip -4' ile öğrenip linkte localhost yerine yaz.",
        "lan": "  Aynı ev ağı:       {link}",
        "http_note": "  (http linklerinde arkadaşın kamerası ve mikrofonu açılmaz; bunun için Tailscale Serve gerekir.)",
        "share_card": "  Ayarlar ve paylaşım linki: sayfadaki \"Paylaş\" kartında.",
        "restarting": "\nAyarlar değişti: yeniden başlatılıyor…",
        "ffmpeg_missing": "! Bulunamadı: {missing}. ffmpeg kurup PATH'e ekle (ya da .env'de FFMPEG/FFPROBE ver).",
    },
}


def ui_lang() -> str:
    """The console's language: the system's, among zh/en/tr; Chinese otherwise
    (this fork's default, as in the interface and the tray menu)."""
    try:
        import ctypes

        primary = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
        return {0x1F: "tr", 0x09: "en", 0x04: "zh"}.get(primary, "zh")
    except (AttributeError, OSError, ImportError):
        pass
    import locale

    lang = (locale.getlocale()[0] or "").lower()
    if lang.startswith(("tr", "turkish")):
        return "tr"
    if lang.startswith(("en", "english")):
        return "en"
    return "zh"


def t(key: str, **params) -> str:
    return TEXTS[ui_lang()][key].format(**params)


def find_tool(name: str) -> str | None:
    return shutil.which(name)


def lan_ip() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            return sock.getsockname()[0]
    except OSError:
        return None


def start_helper(cfg) -> subprocess.Popen | None:
    helper_dir = ROOT / "torrent-helper"
    node = find_tool("node")
    if not node:
        print(t("node_missing"))
        return None
    if not (helper_dir / "node_modules" / "webtorrent").is_dir():
        print(t("helper_deps"))
        return None
    env = dict(os.environ)
    env.update({
        "HELPER_PORT": str(cfg.helper_port),
        "TORRENT_DIR": str(cfg.torrent_dir),
        "TORRENT_UPLOAD_LIMIT": str(cfg.torrent_upload_limit),
        "PARENT_PID": str(os.getpid()),
    })
    if sys.stdout is not None and sys.stdout.isatty():
        # Shares this console, so its log lines show up here and Ctrl+C stops it too.
        return subprocess.Popen([node, "index.mjs"], cwd=helper_dir, env=env)
    # No console (the tray app, CoWatch.exe): no window of its own, its lines go to a log file.
    log = open(cfg.data_dir / "torrent-helper.log", "w", encoding="utf-8")  # noqa: SIM115 (lives with the process)
    return subprocess.Popen([node, "index.mjs"], cwd=helper_dir, env=env, stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, creationflags=tailscale.NO_WINDOW)


def fresh_settings():
    """The settings as saved right now. The server's modules read them once, when imported,
    so they are imported again too."""
    for name in [n for n in sys.modules if n == "server" or n.startswith("server.")]:
        del sys.modules[name]
    return importlib.import_module("server.config").get_settings()


class Launcher:
    """Runs the server and what it needs. The settings page calls restart(): the server stops,
    the settings are read again and the server starts with them. The torrent helper and the
    HTTPS link keep running when their own settings stayed the same."""

    def __init__(self) -> None:
        self.server = None  # uvicorn.Server
        self.restarting = False
        self.helper: subprocess.Popen | None = None
        self.helper_key = None
        self.share: tailscale.Share | None = None
        self.share_key = None
        self.share_note = "off"  # why there is no Share: off (plain http), missing, stopped
        self.friend_link: str | None = None
        self.local_link: str | None = None  # the room on this computer, for the tray to open
        # The helper and Serve/Funnel die with us even when the window is just closed.
        self.job = winjob.Job()

    def restart(self) -> None:
        self.restarting = True
        if self.server is not None:
            self.server.should_exit = True

    def stop(self) -> None:
        """Ends run(): the server stops, then the HTTPS link and the torrent helper."""
        self.restarting = False
        if self.server is not None:
            self.server.should_exit = True

    def share_state(self) -> dict:
        return self.share.public() if self.share is not None else {"state": self.share_note}

    def start_helper(self, cfg) -> None:
        # Its code too: after an update of index.mjs a restart brings the new helper.
        try:
            stamp = (ROOT / "torrent-helper" / "index.mjs").stat().st_mtime
        except OSError:
            stamp = 0.0
        key = (cfg.helper_port, cfg.torrent_upload_limit, str(cfg.torrent_dir), stamp)
        if self.helper is not None and self.helper.poll() is None and key == self.helper_key:
            return
        tailscale.stop(self.helper)
        self.helper, self.helper_key = start_helper(cfg), key
        self.job.bind(self.helper)

    def start_share(self, cfg) -> None:
        """HTTPS for friends through Tailscale: browsers open the camera and microphone only on
        secure pages. Serve opens the link to the tailnet; Funnel to the whole internet, so a
        friend needs only a browser. A failed one is kept for its message and tried again on
        the next restart (the page's "Try again")."""
        key = (cfg.connection, cfg.port)
        if self.share is not None and self.share.running and key == self.share_key:
            return
        if self.share is not None:
            self.share.stop()
        self.share, self.share_key = None, key
        if cfg.connection == "http":
            self.share_note = "off"
            return
        exe = tailscale.exe(cfg.tailscale_exe)
        if not exe:
            self.share_note = "missing"
            print(t("tailscale_missing"))
            return
        name = tailscale.dns_name(exe)
        if not name:
            self.share_note = "stopped"
            print(t("tailscale_stopped"))
            return
        self.share = tailscale.Share(exe, cfg.connection, cfg.port, name)
        if not self.share.start(self.job):
            print(t("tailscale_failed", connection=cfg.connection))

    def links(self, cfg, host: str) -> None:
        key = cfg.access_key
        self.friend_link = None
        self.local_link = f"http://localhost:{cfg.port}/?k={key}"
        print(t("ready"))
        print(t("this_pc", link=self.local_link))
        if self.share is not None and self.share.running:
            self.friend_link = f"{self.share.link}/?k={key}"
            print(t("friends", link=self.friend_link))
            if cfg.tailscale_funnel:
                print(t("funnel_note"))
            else:
                print(t("serve_note"))
        elif host not in LOOPBACK:
            ts = tailscale.ip(tailscale.exe(cfg.tailscale_exe))
            lan = lan_ip()
            if ts:
                self.friend_link = f"http://{ts}:{cfg.port}/?k={key}"
                print(t("tailscale_link", link=self.friend_link))
            else:
                print(t("tailscale_ip_missing"))
            if lan:
                self.friend_link = self.friend_link or f"http://{lan}:{cfg.port}/?k={key}"
                print(t("lan", link=f"http://{lan}:{cfg.port}/?k={key}"))
            print(t("http_note"))
        print(t("share_card"))
        print()

    def run(self) -> None:
        import uvicorn

        try:
            while True:
                self.restarting = False
                cfg = fresh_settings()
                self.start_helper(cfg)
                self.start_share(cfg)
                # Behind Serve, friends must come through HTTPS: a plain http link would work
                # for the film but never for their camera and microphone.
                serving = self.share is not None and self.share.running
                host = cfg.host or ("127.0.0.1" if serving else "0.0.0.0")
                self.links(cfg, host)
                main = importlib.import_module("server.main")
                main.launcher = self
                self.server = uvicorn.Server(uvicorn.Config(
                    main.app, host=host, port=cfg.port, log_level="info",
                    ws_ping_interval=20, ws_ping_timeout=20, timeout_graceful_shutdown=3,
                ))
                self.server.run()
                if not self.restarting:
                    break
                print(t("restarting"))
        finally:
            if self.share is not None:
                self.share.stop()
            tailscale.stop(self.helper)


def main() -> None:
    cfg = get_settings()
    missing = [tool for tool in (cfg.ffmpeg, cfg.ffprobe) if not find_tool(tool)]
    if missing:
        print(t("ffmpeg_missing", missing=", ".join(missing)))
        sys.exit(1)
    try:
        Launcher().run()
    except KeyboardInterrupt:  # Ctrl+C: uvicorn stops first, then hands the signal on
        pass


if __name__ == "__main__":
    main()
