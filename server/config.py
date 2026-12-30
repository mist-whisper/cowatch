"""Settings: the settings page's choices (data/settings.json), overridden by environment
variables and an optional .env file in the project root. The Windows build (CoWatch.exe, see
tray.py) keeps them in %APPDATA%/CoWatch instead, so a new version installs over the old one
without touching them."""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping

ROOT = Path(__file__).resolve().parent.parent
FROZEN = bool(getattr(sys, "frozen", False))  # running as the packaged CoWatch.exe


def default_data_dir() -> Path:
    if FROZEN:
        return Path(os.environ.get("APPDATA") or Path.home()) / "CoWatch"
    return ROOT / "data"


def load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines, # comments. Existing env vars win."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = re.sub(r"\s+#.*$", "", value)  # inline comment
        os.environ.setdefault(key, value)


def _int(values: Mapping[str, str], name: str, default: int) -> int:
    value = values.get(name, "").strip()
    try:
        return int(float(value)) if value else default
    except ValueError:
        return default


def _float(values: Mapping[str, str], name: str, default: float) -> float:
    value = values.get(name, "").strip()
    try:
        return float(value) if value else default
    except ValueError:
        return default


def _str(values: Mapping[str, str], name: str, default: str = "") -> str:
    value = values.get(name)
    return value.strip() if value is not None else default


def _paths(values: Mapping[str, str], name: str) -> tuple[Path, ...]:
    """Folders separated by ";", like PATH on Windows (a "C:" drive rules out ":")."""
    return tuple(Path(p.strip().strip("\"'")).expanduser() for p in _str(values, name).split(";") if p.strip())


# ---- the settings page ------------------------------------------------------------------------
# What it saves in data/settings.json. Each choice stands for one or more of the variables
# below; a variable set in the environment or in .env wins, and the page shows the choice locked.
SETTINGS_FILE = "settings.json"

# Subtitle translation with a language model (server/translate.py). The app speaks two
# protocols; a provider is only a protocol, an address and a suggested model, so a new one is
# a line here, and "custom" takes anything else. Model names are only a first pick: the
# settings page lists what the provider itself offers (GET /models). Checked 3 Nov 2026.
AI_PRESETS: dict[str, dict[str, str]] = {
    "deepseek": {"label": "DeepSeek", "protocol": "openai", "baseUrl": "https://api.deepseek.com", "model": "deepseek-flash"},
    "claude": {"label": "Claude", "protocol": "anthropic", "baseUrl": "", "model": "claude-opus-5-5"},
    "gemini": {"label": "Gemini", "protocol": "openai",
               "baseUrl": "https://generativelanguage.googleapis.com/v1beta/openai/", "model": "gemini-3.8-flash"},
    "kimi": {"label": "Kimi", "protocol": "openai", "baseUrl": "https://api.moonshot.ai/v1", "model": "kimi-k3"},
    "openai": {"label": "OpenAI", "protocol": "openai", "baseUrl": "https://api.openai.com/v1", "model": ""},
    "openrouter": {"label": "OpenRouter", "protocol": "openai", "baseUrl": "https://openrouter.ai/api/v1", "model": ""},
    "ollama": {"label": "Ollama", "protocol": "openai", "baseUrl": "http://localhost:11434/v1", "model": ""},
    "lmstudio": {"label": "LM Studio", "protocol": "openai", "baseUrl": "http://localhost:1234/v1", "model": ""},
    "custom": {"label": "AI", "protocol": "", "baseUrl": "", "model": ""},
    # Machine translation services: faster and mostly free within a monthly allowance, but each
    # line is translated on its own, without the film's context. "model" is unused, except that
    # Microsoft takes the Azure resource's region there.
    "deepl": {"label": "DeepL", "protocol": "deepl", "baseUrl": "", "model": "", "account": "1"},
    "microsoft": {"label": "Microsoft Translator", "protocol": "microsoft",
                  "baseUrl": "https://api.cognitive.microsofttranslator.com", "model": "", "account": "1"},
    "google": {"label": "Google Cloud Translation", "protocol": "google",
               "baseUrl": "https://translation.googleapis.com", "model": "", "account": "1"},
    "libretranslate": {"label": "LibreTranslate", "protocol": "libretranslate", "baseUrl": "http://localhost:5000", "model": ""},
    "mymemory": {"label": "MyMemory", "protocol": "mymemory", "baseUrl": "https://api.mymemory.translated.net", "model": ""},
}
MT_PROTOCOLS = ("deepl", "microsoft", "google", "libretranslate", "mymemory")
for _id in ("deepseek", "claude", "gemini", "kimi", "openai", "openrouter"):
    AI_PRESETS[_id]["account"] = "1"  # the settings page says these need an account

CHOICES = {
    "connection": ("funnel", "serve", "http"),
    "mediaDelivery": ("local", "r2"),
    "r2Strict": ("off", "on"),  # strict: R2 failure stops instead of falling back to local
    "quality": ("auto", "original", "manual"),
    "bufferWait": ("wait", "skip"),
    "dropWait": ("go", "wait"),
    "nextEpisode": ("ask", "auto"),
    "autoSubs": ("off", "find", "translate"),
    "mediaControl": ("everyone", "trusted"),  # legacy: opening/closing is trusted-only now
    "permissionMode": ("auto", "equal", "managed"),
    "aiProvider": tuple(AI_PRESETS),
    "aiProtocol": ("", "openai", "anthropic", *MT_PROTOCOLS),  # "": the provider's own
    "aiTranslate": ("trusted", "everyone"),
    "addons": ("off", "on"),  # plug-ins load only when the host turns them on (settings → advanced)
    "tunnel": ("off", "on"),  # the host's own Cloudflare Tunnel as a second door (server/tunnel.py)
    "tunnelProtocol": ("auto", "quic", "http2"),
    # Which door the share link is written for (the connection button). "" = the default:
    # Tunnel when configured, else the Tailscale/http door. Switching only rewrites the
    # link; it never closes a door and never restarts the server.
    "shareEntrance": ("", "tunnel", "funnel", "serve", "http"),
}
DEFAULTS = {
    # funnel: link open to the internet · serve: friends with Tailscale · http: plain links.
    # The installed app starts with Funnel, so a friend needs nothing but the link.
    "connection": "funnel" if FROZEN else "serve",
    # local: segments come from this computer · r2: the host's own Cloudflare R2 bucket
    # carries the segments, while the room itself still comes through the connection above.
    "mediaDelivery": "local",
    "r2AccountId": "",
    "r2Bucket": "",
    "r2AccessKeyId": "",
    "r2SecretAccessKey": "",
    "r2Prefix": "cowatch",
    "r2MaxMbps": 16,
    "r2Strict": "off",  # R2 + automatic quality: copy up to this, convert heavier files to 80%
    "quality": "auto",  # auto: Funnel converts heavier files, Serve sends the original · original · manual
    "qualityMbps": 8,  # manual: files above this are converted to 80% of it
    "bufferWait": "wait",  # wait: everyone waits · skip: the 60 s rule (stop waiting after 20 s, ignore stalls for 60 s)
    "dropWait": "go",  # a viewer's connection is cut · go: the film goes on · wait: it stops where they were until they are back
    # Subtitles missing in a language of someone in the room · off: they search by hand · find: the
    # sources are tried one after the other · translate: and when none has it, it is translated
    "autoSubs": "off",
    "nextEpisode": "ask",  # the end of an episode · ask: a card offers the next one · auto: it opens after a countdown
    "libraryDirs": [],
    "mediaControl": "trusted",
    "permissionMode": "auto",  # auto: equal up to 2 joined, managed from 3
    "port": 8000,
    "torrentUploadLimit": 64,
    "iceServers": "",
    "osApiKey": "",
    "osUsername": "",
    "osPassword": "",
    "aiProvider": "deepseek",  # cheap; translation stays off until a key is given
    "aiProtocol": "",
    "aiBaseUrl": "",  # "": the provider's address
    "aiApiKey": "",
    "aiModel": "",  # "": the provider's suggested model
    "aiTranslate": "trusted",  # who may start a translation: the host and co-hosts, or everyone
    "tailscaleExe": "",  # "": found by itself (PATH, Program Files); the setup wizard's "Browse…"
    "addons": "off",  # no add-ons by default: no catalog wall until the host opts in
    "tunnel": "off",
    "tunnelHostname": "",  # the public hostname on the host's own Cloudflare tunnel
    "tunnelToken": "",  # empty: Co-Watch only writes the link, their cloudflared service runs it
    "tunnelProtocol": "auto",
    "shareEntrance": "",
}
ENV_NAMES = {
    "connection": ("TAILSCALE_SERVE", "TAILSCALE_FUNNEL"),
    "mediaDelivery": ("MEDIA_DELIVERY",),
    "r2AccountId": ("R2_ACCOUNT_ID",),
    "r2Bucket": ("R2_BUCKET",),
    "r2AccessKeyId": ("R2_ACCESS_KEY_ID",),
    "r2SecretAccessKey": ("R2_SECRET_ACCESS_KEY",),
    "r2Prefix": ("R2_PREFIX",),
    "r2MaxMbps": ("R2_MAX_MBPS",),
    "r2Strict": ("R2_STRICT",),
    "quality": ("MAX_COPY_KBPS", "TRANSCODE_KBPS"),
    "qualityMbps": ("MAX_COPY_KBPS", "TRANSCODE_KBPS"),
    "bufferWait": ("BUFFER_WAIT",),
    "dropWait": ("DROP_WAIT",),
    "nextEpisode": ("NEXT_EPISODE",),
    "autoSubs": ("AUTO_SUBS",),
    "libraryDirs": ("LIBRARY_DIRS",),
    "mediaControl": ("MEDIA_CONTROL",),
    "permissionMode": ("PERMISSION_MODE",),
    "port": ("PORT",),
    "torrentUploadLimit": ("TORRENT_UPLOAD_LIMIT",),
    "iceServers": ("ICE_SERVERS",),
    "osApiKey": ("OPENSUBTITLES_API_KEY",),
    "osUsername": ("OPENSUBTITLES_USERNAME",),
    "osPassword": ("OPENSUBTITLES_PASSWORD",),
    "aiProvider": ("AI_PROVIDER",),
    "aiProtocol": ("AI_PROTOCOL",),
    "aiBaseUrl": ("AI_BASE_URL",),
    "aiApiKey": ("AI_API_KEY",),
    "aiModel": ("AI_MODEL",),
    "aiTranslate": ("AI_TRANSLATE",),
    "tailscaleExe": ("TAILSCALE_EXE",),
    "addons": ("ADDONS_ENABLED",),
    "tunnel": ("TUNNEL_ENABLED",),
    "tunnelHostname": ("TUNNEL_HOSTNAME",),
    "tunnelToken": ("TUNNEL_TOKEN",),
    "tunnelProtocol": ("TUNNEL_PROTOCOL",),
}
# Funnel's relay passed about 7-8 Mbps to a viewer in our measurement: on "auto", heavier
# files are converted so they play without stalling.
FUNNEL_COPY_KBPS = 5500
FUNNEL_TRANSCODE_KBPS = 4500
# All the viewers over Funnel share its relay: on "auto", a converted stream gets this much split
# by their number (media.funnel_share), and a file whose copies would add up to more is converted.
FUNNEL_BUDGET_KBPS = 6000


def load_saved(data_dir: Path) -> dict:
    """The saved choices on top of DEFAULTS; unknown keys and values of the wrong type are dropped."""
    saved = dict(DEFAULTS)
    try:
        raw = json.loads((data_dir / SETTINGS_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return saved
    if not isinstance(raw, dict):
        return saved
    if "addons" not in raw:
        # Upgrading: someone who had already added add-ons by hand keeps them on;
        # everyone else starts with none loaded.
        try:
            manual = json.loads((data_dir / "addons.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            manual = []
        if isinstance(manual, list) and manual:
            saved["addons"] = "on"
    for key, default in DEFAULTS.items():
        value = raw.get(key)
        if key in CHOICES:
            if value in CHOICES[key]:
                saved[key] = value
        elif isinstance(default, list):
            if isinstance(value, list) and all(isinstance(v, str) for v in value):
                saved[key] = value
        elif isinstance(default, int):
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                saved[key] = value
        elif isinstance(value, str):
            saved[key] = value
    return saved


def save_saved(data_dir: Path, values: dict) -> None:
    path = data_dir / SETTINGS_FILE
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def saved_env(saved: dict) -> dict[str, str]:
    """The saved choices as the variables they stand for. "auto" quality sets nothing: what it
    means depends on Funnel, which may come from .env (see get_settings)."""
    conn = saved["connection"]
    env = {
        "TAILSCALE_SERVE": "0" if conn == "http" else "1",
        "TAILSCALE_FUNNEL": "1" if conn == "funnel" else "0",
        "MEDIA_DELIVERY": saved["mediaDelivery"],
        "R2_ACCOUNT_ID": saved["r2AccountId"],
        "R2_BUCKET": saved["r2Bucket"],
        "R2_ACCESS_KEY_ID": saved["r2AccessKeyId"],
        "R2_SECRET_ACCESS_KEY": saved["r2SecretAccessKey"],
        "R2_PREFIX": saved["r2Prefix"],
        "R2_MAX_MBPS": str(float(saved["r2MaxMbps"])),
        "R2_STRICT": "1" if saved["r2Strict"] == "on" else "0",
        "BUFFER_WAIT": saved["bufferWait"],
        "DROP_WAIT": saved["dropWait"],
        "NEXT_EPISODE": saved["nextEpisode"],
        "AUTO_SUBS": saved["autoSubs"],
        "LIBRARY_DIRS": ";".join(saved["libraryDirs"]),
        "MEDIA_CONTROL": saved["mediaControl"],
        "PERMISSION_MODE": saved["permissionMode"],
        "PORT": str(int(saved["port"])),
        "TORRENT_UPLOAD_LIMIT": str(int(saved["torrentUploadLimit"])),
        "ICE_SERVERS": saved["iceServers"],
        "OPENSUBTITLES_API_KEY": saved["osApiKey"],
        "OPENSUBTITLES_USERNAME": saved["osUsername"],
        "OPENSUBTITLES_PASSWORD": saved["osPassword"],
        "AI_PROVIDER": saved["aiProvider"],
        "AI_PROTOCOL": saved["aiProtocol"],
        "AI_BASE_URL": saved["aiBaseUrl"],
        "AI_API_KEY": saved["aiApiKey"],
        "AI_MODEL": saved["aiModel"],
        "AI_TRANSLATE": saved["aiTranslate"],
        "TAILSCALE_EXE": saved["tailscaleExe"],
        "ADDONS_ENABLED": "1" if saved["addons"] == "on" else "0",
        "TUNNEL_ENABLED": "1" if saved["tunnel"] == "on" else "0",
        "TUNNEL_HOSTNAME": saved["tunnelHostname"],
        "TUNNEL_TOKEN": saved["tunnelToken"],
        "TUNNEL_PROTOCOL": saved["tunnelProtocol"],
    }
    if saved["quality"] == "original":
        env["MAX_COPY_KBPS"] = "0"
    elif saved["quality"] == "manual":
        kbps = int(float(saved["qualityMbps"]) * 1000)
        env["MAX_COPY_KBPS"] = str(kbps)
        env["TRANSCODE_KBPS"] = str(kbps * 4 // 5)
    elif saved["mediaDelivery"] == "r2":
        # The relay no longer carries the film, so Funnel's 4.5 Mbps conversion would only
        # throw quality away. The host still uploads each segment once: cap that upload.
        kbps = int(float(saved["r2MaxMbps"]) * 1000)
        env["MAX_COPY_KBPS"] = str(kbps)
        env["TRANSCODE_KBPS"] = str(kbps * 4 // 5)
    return env


def locked_settings() -> list[str]:
    """Choices the settings page cannot change: their variables come from the environment or .env."""
    return [key for key, names in ENV_NAMES.items() if any(name in os.environ for name in names)]


@dataclass(frozen=True)
class Settings:
    host: str  # empty = decided by run.py: 127.0.0.1 behind Tailscale Serve, else 0.0.0.0
    port: int
    tailscale_serve: bool
    tailscale_funnel: bool  # the HTTPS link open to the whole internet, not only the tailnet
    tailscale_exe: str  # "": tailscale.exe() looks for it
    data_dir: Path
    web_dir: Path
    access_key: str
    # torrent helper (Node)
    helper_host: str
    helper_port: int
    torrent_upload_limit: int  # KB/s, 0 = unlimited
    # media
    ffmpeg: str
    ffprobe: str
    video_encoder: str
    hw_decode: str  # auto | off | an ffmpeg -hwaccel name (media.pick_hwaccel)
    hdr_tonemap: str  # auto | libplacebo | zscale | off (media.pick_tonemap)
    transcode_kbps: int
    max_copy_kbps: int  # 0 = always copy H.264
    funnel_budget_kbps: int  # Funnel: the relay's total for all remote viewers, 0 = no split (media.funnel_share)
    max_height: int
    audio_kbps: int
    audio_filter: str
    hls_time: int
    # media delivery: local segments, or temporary segments in the host's own R2 bucket
    media_delivery: str  # local | r2
    r2_account_id: str
    r2_bucket: str
    r2_access_key_id: str
    r2_secret_access_key: str
    r2_prefix: str
    r2_max_mbps: float
    r2_ahead_s: int  # how far past the room position segments are uploaded
    r2_behind_s: int  # how far behind it they are kept before cleanup
    r2_initial_s: int  # uploaded buffer wanted before a stream is handed to the room
    r2_strict: bool  # failure stops playback with an error instead of local fallback
    # the host's film folders: the host and co-hosts open videos from them
    buffer_wait: str  # "wait": wait for stalled viewers; "skip": optional 60 s rule (release at 20 s, ignore 60 s)
    drop_wait: str  # "go": the film goes on without a viewer who was cut off; "wait": it waits for them
    next_episode: str  # "ask": a card offers the next episode; "auto": it opens by itself after a countdown
    auto_subs: str  # "off", "find": the sources are tried in order for the room's languages, "translate": at last translated
    library_dirs: tuple[Path, ...]
    media_control: str  # legacy, kept for old settings; film changes are trusted-only
    permission_mode: str  # auto | equal | managed (play/pause/seek for plain viewers)
    # add-ons
    addons_enabled: bool
    addons_builtin: bool  # Cinemeta and Public Domain Movies; 0 = only the ones added by hand
    addons_stremio: bool  # import the add-ons installed in Stremio when the list is empty
    # voice and camera
    ice_servers: str  # comma-separated stun:/turn: URLs, empty = direct addresses only (FUNNEL_STUN with Funnel)
    # OpenSubtitles
    os_api_key: str
    os_username: str
    os_password: str
    os_user_agent: str
    # subtitle translation with a language model
    ai_provider: str  # a key of AI_PRESETS
    ai_protocol: str  # "openai" (chat completions) or "anthropic" (messages)
    ai_base_url: str
    ai_api_key: str
    ai_model: str
    ai_translate: str  # "trusted": the host and co-hosts may start one; "everyone"
    # the host's own Cloudflare Tunnel (server/tunnel.py): a second door beside Funnel
    tunnel_enabled: bool
    tunnel_hostname: str  # normalized bare hostname, "" when unset or not a hostname
    tunnel_token: str  # "": link only, the host's own cloudflared runs the connector
    tunnel_protocol: str  # auto | quic | http2
    # is there a newer release (server/updates.py)
    update_check: bool  # UPDATE_CHECK=0 turns it off
    update_url: str
    update_delay_s: float  # the first look, after the start

    @property
    def connection(self) -> str:
        """The settings page's name for how friends come in: funnel, serve or http."""
        if self.tailscale_funnel:
            return "funnel"
        return "serve" if self.tailscale_serve else "http"

    @property
    def r2_configured(self) -> bool:
        return bool(self.r2_account_id and self.r2_bucket and self.r2_access_key_id
                    and self.r2_secret_access_key)

    @property
    def r2_enabled(self) -> bool:
        return self.media_delivery == "r2" and self.r2_configured

    @property
    def tunnel_configured(self) -> bool:
        return self.tunnel_enabled and bool(self.tunnel_hostname)

    @property
    def ai_label(self) -> str:
        """The provider's name; for a custom one, the model's."""
        if self.ai_provider == "custom" or self.ai_provider not in AI_PRESETS:
            return self.ai_model or "AI"
        return AI_PRESETS[self.ai_provider]["label"]

    @property
    def ai_local(self) -> bool:
        """A model on this computer (Ollama, LM Studio): no key needed, nothing leaves it."""
        return re.match(r"https?://(localhost|127\.0\.0\.1|\[::1\])[:/]", self.ai_base_url or "") is not None

    @property
    def ai_service(self) -> bool:
        """A machine translation service rather than a language model."""
        return self.ai_protocol in MT_PROTOCOLS

    @property
    def ai_enabled(self) -> bool:
        if self.ai_service:
            if self.ai_protocol == "libretranslate":
                return bool(self.ai_base_url)
            return self.ai_protocol == "mymemory" or bool(self.ai_api_key)  # MyMemory needs no account
        if not self.ai_model or self.ai_protocol not in ("openai", "anthropic"):
            return False
        if self.ai_protocol == "openai" and not self.ai_base_url:
            return False
        return bool(self.ai_api_key) or self.ai_local

    @property
    def helper_url(self) -> str:
        return f"http://{self.helper_host}:{self.helper_port}"

    @property
    def hls_dir(self) -> Path:
        return self.data_dir / "hls"

    @property
    def subs_dir(self) -> Path:
        return self.data_dir / "subs"

    @property
    def torrent_dir(self) -> Path:
        return self.data_dir / "torrents"

    @property
    def thumbs_dir(self) -> Path:
        return self.data_dir / "thumbs"

    @property
    def fonts_dir(self) -> Path:
        # Host-supplied ASS fallback fonts (see server/subtitles.LocalFonts).
        return self.data_dir / "fonts"


def _persistent_key(data_dir: Path) -> str:
    """Keep the access key across restarts so the shared link stays valid."""
    key_file = data_dir / "access_key.txt"
    if key_file.is_file():
        key = key_file.read_text(encoding="utf-8").strip()
        if key:
            return key
    key = secrets.token_urlsafe(18)
    key_file.write_text(key, encoding="utf-8")
    return key


def new_access_key(data_dir: Path) -> str:
    """A new room key, from the next start on: links with the old one stop working."""
    (data_dir / "access_key.txt").unlink(missing_ok=True)
    return _persistent_key(data_dir)


# Friends coming over Funnel are not in the tailnet, so voice and camera cannot use the Tailscale
# addresses; a STUN server tells each browser its public address to get through home routers.
# Cloudflare's is free, with no limit, and sees only addresses, never the sound or picture.
FUNNEL_STUN = "stun:stun.cloudflare.com:3478"


def _tunnel_hostname(values: Mapping[str, str]) -> str:
    from .tunnel import normalize_hostname

    return normalize_hostname(_str(values, "TUNNEL_HOSTNAME"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    # COWATCH_DOTENV: another settings file, or empty for none (the tests use that, so this
    # computer's own .env does not change what they see).
    dotenv = os.environ.get("COWATCH_DOTENV", str(default_data_dir() / ".env" if FROZEN else ROOT / ".env"))
    if dotenv:
        load_dotenv(Path(dotenv))
    data_dir = Path(_str(os.environ, "DATA_DIR") or default_data_dir()).expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "fonts").mkdir(exist_ok=True)  # so the host can find where fonts go
    saved = load_saved(data_dir)
    v = {**saved_env(saved), **os.environ}
    funnel = _int(v, "TAILSCALE_FUNNEL", 0) != 0
    provider = _str(v, "AI_PROVIDER").lower()
    provider = provider if provider in AI_PRESETS else "custom" if provider else "deepseek"
    preset = AI_PRESETS[provider]
    delivery = _str(v, "MEDIA_DELIVERY", "local").lower()
    delivery = delivery if delivery in ("local", "r2") else "local"
    auto = funnel and delivery != "r2" and saved["quality"] == "auto"
    return Settings(
        host=_str(v, "HOST"),
        port=_int(v, "PORT", 8000),
        tailscale_serve=_int(v, "TAILSCALE_SERVE", 1) != 0,
        tailscale_funnel=funnel,
        tailscale_exe=_str(v, "TAILSCALE_EXE"),
        data_dir=data_dir,
        web_dir=ROOT / "web",
        access_key=_str(v, "ACCESS_KEY") or _persistent_key(data_dir),
        helper_host="127.0.0.1",
        helper_port=_int(v, "HELPER_PORT", 8890),
        torrent_upload_limit=_int(v, "TORRENT_UPLOAD_LIMIT", 64),
        ffmpeg=_str(v, "FFMPEG", "ffmpeg"),
        ffprobe=_str(v, "FFPROBE", "ffprobe"),
        video_encoder=_str(v, "VIDEO_ENCODER", "auto"),  # auto: the graphics card's if one works (media.pick_encoder)
        hw_decode=_str(v, "HW_DECODE", "auto").lower(),
        hdr_tonemap=_str(v, "HDR_TONEMAP", "auto").lower(),
        transcode_kbps=_int(v, "TRANSCODE_KBPS", FUNNEL_TRANSCODE_KBPS if auto else 5000),
        max_copy_kbps=_int(v, "MAX_COPY_KBPS", FUNNEL_COPY_KBPS if auto else 0),
        funnel_budget_kbps=(_int(v, "FUNNEL_BUDGET_KBPS", FUNNEL_BUDGET_KBPS if auto else 0)
                            if funnel and delivery != "r2" else 0),
        max_height=_int(v, "MAX_HEIGHT", 1080),
        audio_kbps=_int(v, "AUDIO_KBPS", 192),
        audio_filter=_str(v, "AUDIO_FILTER", "dynaudnorm=f=500:g=15"),
        hls_time=_int(v, "HLS_TIME", 4),
        media_delivery=delivery,
        r2_account_id=_str(v, "R2_ACCOUNT_ID"),
        r2_bucket=_str(v, "R2_BUCKET"),
        r2_access_key_id=_str(v, "R2_ACCESS_KEY_ID"),
        r2_secret_access_key=_str(v, "R2_SECRET_ACCESS_KEY"),
        r2_prefix=_str(v, "R2_PREFIX", "cowatch").strip("/"),
        r2_max_mbps=max(1.0, min(200.0, _float(v, "R2_MAX_MBPS", 16.0))),
        r2_ahead_s=max(30, _int(v, "R2_AHEAD_S", 180)),
        r2_behind_s=max(60, _int(v, "R2_BEHIND_S", 1800)),
        r2_initial_s=max(4, _int(v, "R2_INITIAL_S", 40)),
        r2_strict=_int(v, "R2_STRICT", 0) != 0,
        buffer_wait="skip" if _str(v, "BUFFER_WAIT").lower() == "skip" else "wait",
        drop_wait="wait" if _str(v, "DROP_WAIT").lower() == "wait" else "go",
        next_episode="auto" if _str(v, "NEXT_EPISODE").lower() == "auto" else "ask",
        auto_subs=_str(v, "AUTO_SUBS").lower() if _str(v, "AUTO_SUBS").lower() in CHOICES["autoSubs"] else "off",
        library_dirs=_paths(v, "LIBRARY_DIRS"),
        media_control="trusted",  # MEDIA_CONTROL=everyone no longer opens film changes
        permission_mode=_str(v, "PERMISSION_MODE", "auto").lower()
        if _str(v, "PERMISSION_MODE", "auto").lower() in CHOICES["permissionMode"] else "auto",
        addons_enabled=_int(v, "ADDONS_ENABLED", 0) != 0,
        addons_builtin=_int(v, "ADDONS_BUILTIN", 1) != 0,
        addons_stremio=_int(v, "ADDONS_STREMIO", 0) != 0,
        ice_servers=_str(v, "ICE_SERVERS") or (FUNNEL_STUN if funnel else ""),
        os_api_key=_str(v, "OPENSUBTITLES_API_KEY"),
        os_username=_str(v, "OPENSUBTITLES_USERNAME"),
        os_password=_str(v, "OPENSUBTITLES_PASSWORD"),
        os_user_agent=_str(v, "OPENSUBTITLES_USER_AGENT", "CoWatch v0.1"),
        ai_provider=provider,
        ai_protocol=_str(v, "AI_PROTOCOL") or preset["protocol"],
        ai_base_url=_str(v, "AI_BASE_URL") or preset["baseUrl"],
        ai_api_key=_str(v, "AI_API_KEY"),
        ai_model=_str(v, "AI_MODEL") or preset["model"],
        ai_translate="everyone" if _str(v, "AI_TRANSLATE").lower() == "everyone" else "trusted",
        tunnel_enabled=_int(v, "TUNNEL_ENABLED", 0) != 0,
        tunnel_hostname=_tunnel_hostname(v),
        tunnel_token=_str(v, "TUNNEL_TOKEN"),
        tunnel_protocol=_str(v, "TUNNEL_PROTOCOL", "auto").lower()
        if _str(v, "TUNNEL_PROTOCOL", "auto").lower() in ("auto", "quic", "http2") else "auto",
        update_check=_int(v, "UPDATE_CHECK", 1) != 0,
        update_url=_str(v, "UPDATE_URL") or "https://api.github.com/repos/mist-whisper/cowatch/releases/latest",
        update_delay_s=_int(v, "UPDATE_DELAY_S", 0),
    )
