"""
HTTP API for the dashboard.

The React dashboard is a thin front-end; this module is the bridge that lets it
drive the *real* engine. It wraps :class:`ProfileStore`, the fingerprint
generator/validator and the launcher behind a small JSON API, and it manages the
lifecycle of launched browsers.

Design notes
------------
* The dashboard has a richer profile shape than the engine (folders, per-signal
  spoof modes, media counts, …). To keep the UI lossless we store the dashboard
  profile JSON as-is in ``<data-dir>/dashboard`` and only convert to an engine
  :class:`Fingerprint`/:class:`Profile` at launch time.
* Launching runs ``persona launch <id>`` as a subprocess. That sidesteps the
  hazards of driving Playwright's sync API from inside an async web server, and
  makes "stop" a clean process terminate. A profile is "running" as long as its
  subprocess is alive.

Run it with:  ``persona serve``  (see ``cli.py``).
"""

from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from . import cookies as cookies_mod
from . import devices
from . import locks
from . import __version__
from .runtime import bundled_dashboard, persona_cmd
from .fingerprint import build_user_agent, generate, validate
from .history import normalize_storage
from .models import Fingerprint, Profile, Proxy
from .store import ProfileStore


def _require_fastapi():
    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
    except ImportError as e:  # pragma: no cover - environment dependent
        raise RuntimeError(
            "The API server needs FastAPI and Uvicorn.\n"
            'Install them with:  pip install -e ".[api]"'
        ) from e


# --------------------------------------------------------------------------
# OS name mapping between the dashboard ("Windows") and engine ("windows").
# --------------------------------------------------------------------------
OS_TO_ENGINE = {"Windows": "windows", "macOS": "macos", "Linux": "linux", "Android": "android"}
OS_TO_DASH = {v: k for k, v in OS_TO_ENGINE.items()}


class DashboardStore:
    """Persists dashboard-shaped profile dicts, one JSON file per profile."""

    def __init__(self, root: Path):
        self.dir = root / "dashboard"
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, pid: str) -> Path:
        return self.dir / f"{pid}.json"

    def list(self) -> list[dict]:
        out = []
        for f in sorted(self.dir.glob("*.json")):
            try:
                out.append(json.loads(f.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                continue
        return sorted(out, key=lambda p: p.get("_created", 0))

    def get(self, pid: str) -> Optional[dict]:
        f = self._path(pid)
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None

    def save(self, prof: dict) -> dict:
        if not prof.get("id"):
            prof["id"] = uuid.uuid4().hex[:12]
        prof.setdefault("_created", time.time())
        # The seed drives canvas/audio noise and the pinned engine identities,
        # so it's what makes a profile the same device on every launch. One
        # left unset would get a new random seed each time it's converted.
        if not prof.get("seed"):
            prof["seed"] = secrets.randbelow(2**31 - 1) + 1
        self._path(prof["id"]).write_text(json.dumps(prof, indent=2), encoding="utf-8")
        return prof

    def delete(self, pid: str) -> bool:
        f = self._path(pid)
        if not f.exists():
            return False
        f.unlink()
        return True

    # Dashboard-only settings (folder list, etc.) live in a sibling file rather
    # than inside the dashboard/ dir, so list()'s "*.json" glob never mistakes
    # them for a profile.
    def _meta_path(self) -> Path:
        return self.dir.parent / "dashboard-config.json"

    def get_meta(self) -> dict:
        f = self._meta_path()
        if not f.exists():
            return {}
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    def set_meta(self, meta: dict) -> dict:
        self._meta_path().write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return meta


class ProxyPool:
    """A managed list of proxies the dashboard can import, test and assign."""

    def __init__(self, root: Path):
        self.path = root / "proxies.json"

    def list(self) -> list[dict]:
        if not self.path.exists():
            return []
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []

    def _save(self, items: list[dict]):
        self.path.write_text(json.dumps(items, indent=2), encoding="utf-8")

    def add_many(self, proxies: list[dict]) -> list[dict]:
        items = self.list()
        seen = {(p["host"], str(p["port"])) for p in items}
        added = []
        for pr in proxies:
            key = (pr["host"], str(pr["port"]))
            if key in seen:
                continue
            entry = {**pr, "id": uuid.uuid4().hex[:12], "status": "untested"}
            items.append(entry)
            seen.add(key)
            added.append(entry)
        self._save(items)
        return added

    def get(self, pid: str) -> Optional[dict]:
        return next((p for p in self.list() if p.get("id") == pid), None)

    def update(self, pid: str, patch: dict) -> Optional[dict]:
        items = self.list()
        out = None
        for p in items:
            if p.get("id") == pid:
                p.update(patch)
                out = p
        if out:
            self._save(items)
        return out

    def delete(self, pid: str) -> bool:
        items = self.list()
        kept = [p for p in items if p.get("id") != pid]
        if len(kept) == len(items):
            return False
        self._save(kept)
        return True


def _vendor_for(renderer: str) -> str:
    """Guess a WebGL vendor string from a renderer string's GPU family."""
    r = (renderer or "").lower()
    for token, name in (("nvidia", "NVIDIA"), ("radeon", "AMD"), ("amd", "AMD"),
                        ("intel", "Intel"), ("apple", "Apple"),
                        ("adreno", "Qualcomm"), ("qualcomm", "Qualcomm"),
                        ("mali", "ARM"), ("arm", "ARM")):
        if token in r:
            return f"Google Inc. ({name})"
    return "Google Inc."


def _engine_webgl(os_key: str, dash_renderer: str, dash_vendor: str = "") -> tuple[str, str]:
    """Resolve a dashboard profile's GPU into an engine WebGL vendor/renderer.

    The dashboard string is passed through as-is (not remapped to the curated
    pool), so a real GPU written by `persona align` survives the round-trip and
    the profile keeps matching its browser. Only a blank renderer falls back to
    a curated default."""
    renderer = (dash_renderer or "").strip()
    vendor = (dash_vendor or "").strip()
    if not renderer:
        return (devices.WEBGL.get(os_key) or devices.WEBGL["windows"])[0]
    if renderer in devices.LEGACY_RENDERERS:
        # A label no current Chrome reports: send the real string instead.
        return devices.LEGACY_RENDERERS[renderer]
    return (vendor or _vendor_for(renderer)), renderer


def _parse_lines(raw) -> list[str]:
    """Accept a newline-separated string (or a list) and return clean entries."""
    if not raw:
        return []
    parts = raw if isinstance(raw, list) else raw.splitlines()
    return [p.strip() for p in parts if p.strip()]


def _parse_startup_urls(raw) -> list[str]:
    """Accept a newline/comma/space-separated string (or list) of URLs and
    return a clean list, adding a scheme where one is missing."""
    if isinstance(raw, str):
        raw = raw.replace(",", "\n")
    urls = []
    for u in _parse_lines(raw):
        if "://" not in u and not u.startswith("about:"):
            u = "https://" + u
        urls.append(u)
    return urls


def _require_known_mac_hardware(profile: dict, previous: Optional[dict] = None) -> None:
    fields = ("os", "webglRenderer", "cores", "memory")
    if previous is not None and all(profile.get(key) == previous.get(key) for key in fields):
        return
    if OS_TO_ENGINE.get(profile.get("os")) != "macos":
        return
    _, renderer = _engine_webgl("macos", profile.get("webglRenderer", ""))
    hardware = devices.mac_hardware(renderer)
    if not hardware:
        return
    cores, memory = hardware
    try:
        supplied_cores = profile.get("cores", 8)
        supplied_memory = profile.get("memory", 16)
        if (int(supplied_cores) == float(supplied_cores) == cores
                and int(supplied_memory) == float(supplied_memory) in memory):
            return
    except (TypeError, ValueError, OverflowError):
        pass
    from fastapi import HTTPException

    raise HTTPException(400, f"Selected Mac chip requires {cores} CPU cores and "
                             f"one of {', '.join(map(str, memory))} GB RAM")


def to_engine_profile(d: dict) -> Profile:
    """Convert a stored dashboard profile dict into an engine :class:`Profile`."""
    os_key = OS_TO_ENGINE.get(d.get("os", "Windows"), "windows")
    is_mobile = os_key == "android"

    try:
        sw, sh = (int(x) for x in str(d.get("screen", "1920x1080")).lower().split("x"))
    except ValueError:
        sw, sh = 1920, 1080
    if is_mobile:
        vw, vh = sw, max(1, sh - 80)
    else:
        vw, vh = sw, max(1, sh - 88)

    locale = d.get("locale", "en-US")
    tz, langs = devices.LOCALES.get(locale, devices.LOCALES["en-US"])
    vendor, renderer = _engine_webgl(os_key, d.get("webglRenderer", ""), d.get("webglVendor", ""))

    fp = Fingerprint(
        os=os_key,
        user_agent=d.get("userAgent") or build_user_agent(
            os_key, d.get("browserVersion") or devices.CHROME_VERSIONS[-1]),
        platform=devices.NAV_PLATFORM[os_key],
        ch_platform=devices.CH_PLATFORM[os_key],
        chrome_version=d.get("browserVersion") or devices.CHROME_VERSIONS[-1],
        screen_width=sw,
        screen_height=sh,
        viewport_width=vw,
        viewport_height=vh,
        hardware_concurrency=int(d.get("cores", 8)),
        device_memory=int(d.get("memory", 16)),
        fonts=devices.default_browser_fonts(os_key),
        cameras=int(d.get("mediaVideo", 1)),
        microphones=int(d.get("mediaAudio", 1)),
        webgl_vendor=vendor,
        webgl_renderer=renderer,
        locale=locale,
        timezone=d.get("timezone") or tz,
        languages=langs,
        is_mobile=is_mobile,
        seed=int(d.get("seed") or 0) or generate(os=os_key).seed,
        # Only an explicit "dpr" pins it; otherwise it follows the OS/screen
        # (so editing the screen in the dashboard keeps the ratio coherent).
        device_scale_factor=float(d.get("dpr") or 0),
        webgl=d.get("webglTable") or {},
    )

    proxy = None
    px = d.get("proxy")
    if px and str(px.get("host") or "").strip():
        scheme = {"HTTP": "http", "HTTPS": "http", "SOCKS5": "socks5",
                  "SOCKS4": "socks4"}.get(px.get("type", "HTTP"), "http")
        # Pasted values often carry stray spaces (" 42737"): "http://h: 42737"
        # works for urllib but is an invalid --proxy-server for the browser.
        host, port = str(px["host"]).strip(), str(px.get("port") or "").strip()
        proxy = Proxy(
            server=f"{scheme}://{host}:{port}".rstrip(":"),
            username=(px.get("user") or "").strip() or None,
            password=px.get("pass") or None,
            country=px.get("country") or None,
            change_ip_url=(px.get("changeIpUrl") or "").strip() or None,
        )

    return Profile(
        id=d.get("id") or "unsaved",
        name=d.get("name", "profile"),
        fingerprint=fp,
        proxy=proxy,
        notes=d.get("notes", ""),
        tags=d.get("tags", []),
        engine=d.get("engine", "playwright"),
        startup_urls=_parse_startup_urls(d.get("startupUrls")),
        extensions=_parse_lines(d.get("extensions")),
        launch_args=_parse_lines(d.get("launchArgs")),
        storage=_storage_off(d.get("storage")),
        auto_lang=bool(d.get("autoLang", False)),
        block_images=bool(d.get("blockImages", False)),
        block_video=bool(d.get("blockVideo", False)),
    )


def _storage_off(raw) -> dict:
    """Only the kinds switched off are stored; everything else is kept."""
    return {k: False for k, keep in normalize_storage(raw).items() if not keep}


def _proxy_to_dash(proxy) -> Optional[dict]:
    """Turn an engine Proxy into the dashboard's proxy dict."""
    if not proxy or not proxy.server:
        return None
    server = proxy.server
    scheme = "http"
    if "://" in server:
        scheme, server = server.split("://", 1)
    host, _, port = server.partition(":")
    kind = {"http": "HTTP", "https": "HTTPS", "socks5": "SOCKS5", "socks4": "SOCKS4"}.get(scheme.lower(), "HTTP")
    return {"type": kind, "host": host, "port": port,
            "user": proxy.username or "", "pass": proxy.password or "",
            "country": proxy.country or "", "changeIpUrl": proxy.change_ip_url or ""}


def to_dashboard_profile(prof: Profile) -> dict:
    """Convert an engine :class:`Profile` into a dashboard-shaped dict.

    The reverse of :func:`to_engine_profile` — used when the engine produces a
    profile (an import) that the dashboard then owns and displays."""
    fp = prof.fingerprint
    return {
        "name": prof.name,
        "folder": "Unfiled",
        "status": "stopped",
        "os": OS_TO_DASH.get(fp.os, "Windows"),
        "engine": prof.engine or "playwright",
        "browser": "Chrome",
        "browserVersion": fp.chrome_version,
        "userAgent": fp.user_agent,
        "screen": f"{fp.screen_width}x{fp.screen_height}",
        "cores": fp.hardware_concurrency,
        "memory": fp.device_memory,
        "webglVendor": fp.webgl_vendor,
        "webglRenderer": fp.webgl_renderer,
        "webglTable": fp.webgl or {},
        "canvas": "Noise", "webrtc": "Altered", "audio": "Noise", "fonts": "Masked",
        "locale": fp.locale, "timezone": fp.timezone, "geo": "Prompt",
        "mediaVideo": fp.cameras, "mediaAudio": fp.microphones, "dnt": False,
        "proxy": _proxy_to_dash(prof.proxy),
        "notes": prof.notes or "",
        "tags": list(prof.tags),
        "startupUrls": "\n".join(prof.startup_urls or []),
        "extensions": "\n".join(prof.extensions or []),
        "launchArgs": "\n".join(prof.launch_args or []),
        "storage": normalize_storage(prof.storage),
        "autoLang": prof.auto_lang,
        "blockImages": prof.block_images,
        "blockVideo": prof.block_video,
        "lastActive": "never",
    }


def _rel_time(ts: Optional[float]) -> str:
    """Human 'last active' label from a unix timestamp."""
    if not ts:
        return "never"
    secs = max(0.0, time.time() - ts)
    if secs < 60:
        return "just now"
    mins = secs / 60
    if mins < 60:
        return f"{int(mins)}m ago"
    hours = mins / 60
    if hours < 24:
        return f"{int(hours)}h ago"
    return f"{int(hours / 24)}d ago"


def dashboard_coherence(d: dict) -> list[str]:
    """Run the real engine validator against a dashboard profile."""
    try:
        return validate(to_engine_profile(d).fingerprint)
    except Exception as e:  # pragma: no cover - defensive
        return [f"could not validate: {e}"]


# --------------------------------------------------------------------------
# Local-API access control.
# --------------------------------------------------------------------------
TOKEN_HEADER = "X-Persona-Token"
TOKEN_FILE = "api-token"
# Reachable without the token: liveness only (the dashboard probes it to pick
# LIVE vs DEMO mode). It reveals nothing and changes nothing.
OPEN_PATHS = {"/api/health"}
DEFAULT_ORIGINS = [f"http://{h}:{p}" for p in (5173, 4173) for h in ("localhost", "127.0.0.1")]
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]"}


def _split_env(name: str) -> list[str]:
    return [v.strip() for v in os.environ.get(name, "").split(",") if v.strip()]


def allowed_origins(extra: Optional[list[str]] = None) -> list[str]:
    """Dashboard origins allowed through CORS (add more via PERSONA_ALLOWED_ORIGINS)."""
    out = list(DEFAULT_ORIGINS)
    for o in [*(extra or []), *_split_env("PERSONA_ALLOWED_ORIGINS")]:
        o = o.rstrip("/")
        if o not in out:
            out.append(o)
    return out


def allowed_hosts(extra: Optional[list[str]] = None) -> set[str]:
    """Host-header names accepted (add more via PERSONA_ALLOWED_HOSTS)."""
    return LOOPBACK_HOSTS | {h.lower() for h in [*(extra or []), *_split_env("PERSONA_ALLOWED_HOSTS")]}


def _host_name(header: str) -> str:
    """'localhost:8787' -> 'localhost', '[::1]:8787' -> '[::1]'."""
    header = header.strip().lower()
    if header.startswith("["):
        return header.split("]", 1)[0] + "]"
    return header.split(":", 1)[0]


def _write_token_file(root: Path, token: str) -> None:
    """Drop the token in the data dir so local scripts can call the API too."""
    path = Path(root) / TOKEN_FILE
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(token, encoding="utf-8")
        os.chmod(path, 0o600)   # best effort; a no-op beyond read-only on Windows
    except OSError:
        pass


def create_app(data_dir: Optional[str] = None, start_scheduler: bool = True, *,
               api_token: Optional[str] = None,
               extra_origins: Optional[list[str]] = None,
               extra_hosts: Optional[list[str]] = None,
               dashboard_dir: Optional[str] = None):
    _require_fastapi()
    from fastapi import FastAPI, HTTPException
    from fastapi.middleware.cors import CORSMiddleware

    from .scheduler import ScheduleStore, due_schedules, next_run_at

    engine_store = ProfileStore(data_dir)
    dash = DashboardStore(engine_store.root)
    pool = ProxyPool(engine_store.root)
    sched = ScheduleStore(engine_store.root)
    running: dict[str, subprocess.Popen] = {}
    attached: dict[str, dict] = {}   # pid -> CDP connection info while attached

    app = FastAPI(title="Persona API", version=__version__)

    # Local-API hardening. Anything that can reach localhost — including any web
    # page open in the user's everyday browser — could otherwise launch profiles
    # or read their cookies. So: (1) only the dashboard's origins pass CORS,
    # (2) the Host header must be a loopback name (defeats DNS rebinding), and
    # (3) every call carries a per-start token the dashboard fetches first.
    token = api_token or os.environ.get("PERSONA_API_TOKEN") or secrets.token_urlsafe(32)
    app.state.api_token = token
    _write_token_file(engine_store.root, token)
    origins = allowed_origins(extra_origins)
    hosts = allowed_hosts(extra_hosts)
    dash_dir = Path(dashboard_dir) if dashboard_dir and (Path(dashboard_dir) / "index.html").is_file() else None

    @app.middleware("http")
    async def local_api_guard(request, call_next):
        from fastapi.responses import JSONResponse
        if _host_name(request.headers.get("host", "")) not in hosts:
            return JSONResponse({"detail": "host not allowed"}, status_code=403)
        path = request.url.path
        if request.method == "OPTIONS" or path in OPEN_PATHS:
            return await call_next(request)
        if dash_dir is not None and not path.startswith("/api/"):
            return await call_next(request)    # the dashboard's own static files
        if path == "/api/token":
            # A browser always sends Origin on a cross-origin fetch; no Origin
            # means curl/scripts on this machine, which could read the file anyway.
            origin = request.headers.get("origin")
            if origin and origin not in origins:
                return JSONResponse({"detail": "origin not allowed"}, status_code=403)
            return await call_next(request)
        sent = request.headers.get(TOKEN_HEADER, "")
        if not secrets.compare_digest(sent, token):
            return JSONResponse({"detail": "missing or invalid API token"}, status_code=401)
        return await call_next(request)

    # Added last so it's the outermost layer: preflights and 401s get CORS headers.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["*"],
        allow_headers=["Content-Type", TOKEN_HEADER],
    )

    def held_elsewhere(pid: str) -> Optional[dict]:
        """The session lock of a profile opened outside this server (a terminal
        ``persona launch``, another dashboard, the scheduler), if it's live."""
        if pid in running:
            return None
        return locks.holder(engine_store.userdata_dir / pid)

    def is_running(pid: str) -> bool:
        proc = running.get(pid)
        if proc is None:
            return held_elsewhere(pid) is not None
        if proc.poll() is not None:      # exited (browser was closed)
            running.pop(pid, None)
            # Session just ended — record when it was last active.
            stored = dash.get(pid)
            if stored is not None:
                stored["_last_active"] = time.time()
                if proc.returncode not in (0, None):
                    stored["_launchError"] = _launch_error_summary(pid, proc.returncode)
                log = stored.get("_activity") or []
                log.append({"at": time.time(), "kind": "session-end", "detail": ""})
                stored["_activity"] = log[-60:]
                dash.save(stored)
            return False
        return True

    def decorate(d: dict) -> dict:
        # Attach live run state. Coherence is computed by the dashboard itself
        # (its meter mirrors the validator), so we don't duplicate it here.
        d = dict(d)
        # Profiles saved by older versions or other tools may miss list fields.
        d["tags"] = d.get("tags") or []
        d.setdefault("folder", "Unfiled")
        d.setdefault("notes", "")
        running_now = is_running(d["id"])
        d["status"] = "running" if running_now else "stopped"
        d["lastActive"] = "now" if running_now else _rel_time(d.get("_last_active"))
        d["launchError"] = None if running_now else d.get("_launchError")
        other = held_elsewhere(d["id"]) if running_now else None
        d["openElsewhere"] = other.get("pid") if other else None
        lock = locks.read(engine_store.userdata_dir / d["id"]) if running_now else None
        d["ready"] = bool(lock and lock.get("ready")) if running_now else None
        # While a launch isn't up yet, report any first-run engine download it's doing.
        d["launchProgress"] = None
        if running_now and not d["ready"] and not other:
            from .engines import read_progress
            d["launchProgress"] = read_progress(_launch_log(d["id"]))
        return d

    def _launch_log(pid: str) -> Path:
        logs = engine_store.root / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        return logs / f"{pid}.log"

    def _launch_error_summary(pid: str, code: int) -> str:
        """The last meaningful lines of a failed launch's log (the actual error)."""
        try:
            lines = [l.strip() for l in _launch_log(pid).read_text(
                encoding="utf-8", errors="replace").splitlines() if l.strip()]
        except OSError:
            lines = []
        tail = [l for l in lines
                if not l.startswith(("File ", "^", "~", "PERSONA_PROGRESS"))][-3:]
        return (" · ".join(tail) or f"the browser process exited with code {code}")[:500]

    ACTIVITY_CAP = 60          # keep the last N events per profile

    def _log_activity(pid: str, kind: str, detail: str = "") -> None:
        """Append one event to a profile's activity log (newest last), capped.

        The log is a plain list on the stored profile, so it travels with the
        profile through backup/restore and needs no separate store."""
        d = dash.get(pid)
        if d is None:
            return
        log = d.get("_activity") or []
        log.append({"at": time.time(), "kind": kind, "detail": detail})
        d["_activity"] = log[-ACTIVITY_CAP:]
        dash.save(d)

    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__}

    @app.get("/api/token")
    def api_token_route():
        return {"token": token, "header": TOKEN_HEADER}

    @app.get("/api/engines")
    def engines():
        from . import drivers
        return drivers.available()

    # ---- engine setup: one-time browser downloads, run in the background ----
    installs: dict[str, subprocess.Popen] = {}

    def _install_log(name: str) -> Path:
        return _launch_log(f"_engine-{name}")

    def _install_state(name: str) -> dict:
        from . import engines as eng
        proc = installs.get(name)
        running_now = proc is not None and proc.poll() is None
        progress = eng.read_progress(_install_log(name)) if proc is not None else None
        return {"installing": running_now, "progress": progress,
                "failed": bool(proc is not None and not running_now and proc.returncode != 0)}

    @app.get("/api/engines/status")
    def engines_status():
        """Per engine: installed, ready (browser downloaded), download size, and
        any download running now with its progress."""
        from . import engines as eng
        return {name: {**st, **_install_state(name)} for name, st in eng.status().items()}

    @app.post("/api/engines/{name}/install")
    def install_engine(name: str):
        from . import drivers
        from . import engines as eng
        if name not in drivers.names():
            raise HTTPException(404, f"unknown engine '{name}'")
        if not drivers.is_installed(name):
            raise HTTPException(400, f"the '{name}' engine isn't part of this install")
        state = eng.status()[name]
        proc = installs.get(name)
        if not state["ready"] and not (proc is not None and proc.poll() is None):
            log = open(_install_log(name), "w", encoding="utf-8", errors="replace")
            installs[name] = subprocess.Popen(
                [*persona_cmd(unbuffered=True), "--data-dir", str(engine_store.root),
                 "engine", "install", name], stdout=log, stderr=subprocess.STDOUT)
            log.close()
        return {**eng.status()[name], **_install_state(name)}

    def _folder_list() -> list[str]:
        """Every folder that exists: the ones the user created (persisted in
        meta) plus any a profile currently lives in, de-duplicated, order kept."""
        meta = dash.get_meta()
        used = sorted({p.get("folder") for p in dash.list() if p.get("folder")})
        return list(dict.fromkeys([*meta.get("folders", []), *used]))

    def _persist_folders(names: list[str]) -> list[str]:
        meta = dash.get_meta()
        meta["folders"] = list(dict.fromkeys(n for n in names if n))
        dash.set_meta(meta)
        return _folder_list()

    @app.get("/api/config")
    def get_config():
        return {
            "default_engine": engine_store.get_default_engine(),
            "folders": _folder_list(),
            "root": str(engine_store.root),
            "version": __version__,
            "history_keep": engine_store.get_history_keep(),
        }

    @app.put("/api/config")
    def set_config(cfg: dict):
        from . import drivers
        name = cfg.get("default_engine")
        if name is not None:
            if name not in drivers.names():
                raise HTTPException(400, f"unknown engine '{name}'")
            engine_store.set_default_engine(name)
        keep = cfg.get("history_keep")
        if keep is not None:
            try:
                keep = int(keep)
            except (TypeError, ValueError):
                raise HTTPException(400, "history_keep must be a whole number")
            if not 0 <= keep <= 50:
                raise HTTPException(400, "history_keep must be between 0 and 50")
            conf = engine_store.get_config()
            conf["history_keep"] = keep
            engine_store.save_config(conf)
        return get_config()

    @app.post("/api/folders")
    def create_folder(body: dict):
        name = (body.get("name") or "").strip()
        if not name:
            raise HTTPException(400, "folder name required")
        return {"folders": _persist_folders([*_folder_list(), name])}

    @app.post("/api/folders/rename")
    def rename_folder(body: dict):
        src = (body.get("from") or "").strip()
        dst = (body.get("to") or "").strip()
        if not src or not dst:
            raise HTTPException(400, "both 'from' and 'to' are required")
        for p in dash.list():                       # move every profile over
            if p.get("folder") == src:
                p["folder"] = dst
                dash.save(p)
        return {"folders": _persist_folders([dst if f == src else f for f in _folder_list()])}

    @app.post("/api/folders/delete")
    def delete_folder(body: dict):
        name = (body.get("name") or "").strip()
        reassign = (body.get("reassignTo") or "Unfiled").strip() or "Unfiled"
        if not name:
            raise HTTPException(400, "folder name required")
        for p in dash.list():                       # its profiles aren't deleted
            if p.get("folder") == name:
                p["folder"] = reassign
                dash.save(p)
        return {"folders": _persist_folders([f for f in _folder_list() if f != name])}

    def _remember_engine(profile: dict):
        # "Last engine wins": the engine picked for a profile becomes the
        # default for the next new profile.
        eng = profile.get("engine")
        if eng:
            engine_store.set_default_engine(eng)

    @app.get("/api/profiles")
    def list_profiles():
        return [decorate(p) for p in dash.list()]

    @app.post("/api/profiles")
    def create_profile(profile: dict):
        profile.pop("_new", None)
        _require_known_mac_hardware(profile)
        if not profile.get("engine"):
            profile["engine"] = engine_store.get_default_engine()
        # A profile posted by a script or an importer may carry only a few
        # fields; fill the rest from a coherent device so the dashboard (which
        # reads every field) can always render it.
        full = to_dashboard_profile(to_engine_profile({**profile, "id": profile.get("id") or "new"}))
        full["folder"] = "Unfiled"
        profile = {**full, **{k: v for k, v in profile.items() if v is not None}}
        _remember_engine(profile)
        saved = dash.save(profile)
        return decorate(saved)

    @app.put("/api/profiles/{pid}")
    def update_profile(pid: str, profile: dict):
        stored = dash.get(pid)
        if not stored:
            raise HTTPException(404, "profile not found")
        profile["id"] = pid
        # A client holding a copy from before the profile had a seed must not
        # swap its device for a new one.
        if not profile.get("seed") and stored.get("seed"):
            profile["seed"] = stored["seed"]
        profile.pop("_new", None)
        _require_known_mac_hardware(profile, stored)
        _remember_engine(profile)
        return decorate(dash.save(profile))

    @app.delete("/api/profiles/{pid}")
    def delete_profile(pid: str):
        if is_running(pid):
            _stop(pid)
        engine_store.delete(pid)
        if not dash.delete(pid):
            raise HTTPException(404, "profile not found")
        return {"ok": True}

    @app.post("/api/profiles/{pid}/launch")
    def launch_profile(pid: str):
        d = dash.get(pid)
        if not d:
            raise HTTPException(404, "profile not found")
        if is_running(pid):
            return decorate(d)
        engine = d.get("engine") or engine_store.get_default_engine()
        busy = installs.get(engine)
        if busy is not None and busy.poll() is None:
            raise HTTPException(409, f"The {engine} engine is still downloading. "
                                     "The profile can launch as soon as it's done.")
        # Materialise a real engine profile, then open it in its own process.
        # Its output goes to a per-profile log, so a launch that dies (missing
        # binary, bad proxy flag, …) can be reported back instead of the profile
        # just flipping to "stopped" with no reason.
        _materialise(d)
        log_path = _launch_log(pid)
        log = open(log_path, "w", encoding="utf-8", errors="replace")
        proc = subprocess.Popen(
            [*persona_cmd(unbuffered=True), "--data-dir", str(engine_store.root),
             "launch", pid],
            stdout=log, stderr=subprocess.STDOUT,
        )
        log.close()                       # the child holds its own handle
        running[pid] = proc
        threading.Thread(target=_watch_start, args=(pid, proc), daemon=True,
                         name=f"persona-watch-{pid}").start()
        stored = dash.get(pid)
        if stored is not None and stored.pop("_launchError", None) is not None:
            dash.save(stored)
        _log_activity(pid, "launch", d.get("engine") or "")
        return decorate(d)

    START_SLOW, START_LIMIT = 60, 300     # seconds: warn, then give up

    def _watch_start(pid: str, proc: subprocess.Popen) -> None:
        """Watchdog for one launch. The launcher marks the session lock ready
        once its window exists; a launch still not up after START_SLOW gets a
        warning in the activity log, and one that has made no progress for
        START_LIMIT is stopped with an error, instead of the profile spinning as
        "running" forever. Progress is the launch log growing: a first-run
        engine download (CloakBrowser's is ~560 MB) keeps writing to it."""
        ud = engine_store.userdata_dir / pid
        log_path = _launch_log(pid)
        started, warned = time.time(), False
        last_size, last_change = -1, started
        while proc.poll() is None and running.get(pid) is proc:
            info = locks.read(ud) or {}
            if info.get("pid") == proc.pid and info.get("ready"):
                return
            try:
                size = log_path.stat().st_size
            except OSError:
                size = 0
            if size != last_size:
                last_size, last_change = size, time.time()
            waited = time.time() - last_change
            if waited > START_LIMIT:
                _stop(pid)
                stored = dash.get(pid)
                if stored is not None:
                    stored["_launchError"] = (f"The browser made no progress for "
                                              f"{START_LIMIT // 60} minutes, so the launch was stopped.")
                    dash.save(stored)
                _log_activity(pid, "start-timeout", f"{START_LIMIT}s")
                return
            if time.time() - started > START_SLOW and not warned:
                warned = True
                _log_activity(pid, "slow-start", f"not up after {START_SLOW}s")
            time.sleep(1)

    def _stop(pid: str):
        proc = running.pop(pid, None)
        attached.pop(pid, None)          # forget any CDP session it was serving
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        # Ending the launcher doesn't end its browser on Windows: close any
        # browser still running on this profile so its session dir is free.
        if proc is not None:
            from . import procs
            procs.end_browsers(engine_store.userdata_dir / pid)

    @app.post("/api/profiles/{pid}/stop")
    def stop_profile(pid: str):
        d = dash.get(pid)
        if not d:
            raise HTTPException(404, "profile not found")
        other = held_elsewhere(pid)
        if other:
            raise HTTPException(409, f"This profile was opened outside the dashboard "
                                     f"(process {other.get('pid')}). Close its window there.")
        _stop(pid)
        return decorate(d)

    def _run_cli(*cli_args: str, allow_fail: bool = False) -> str:
        """Run a persona subcommand in its own process (same reasoning as launch:
        keeps sync Playwright out of the web server) and return its output.

        ``allow_fail`` is for commands whose non-zero exit means "the thing you
        asked about is unhealthy", not "the command broke" — a failing proxy test
        still has a result worth showing.
        """
        proc = subprocess.run(
            [*persona_cmd(), "--data-dir", str(engine_store.root), *cli_args],
            capture_output=True, text=True,
        )
        if proc.returncode != 0 and not (allow_fail and proc.stdout.strip()):
            raise HTTPException(500, (proc.stdout + proc.stderr).strip() or "command failed")
        return proc.stdout

    def _materialise(d: dict) -> Profile:
        """Write the engine-side profile a subcommand will open. Its Chrome
        version is first moved to the engine's real one, and the dashboard copy
        follows, so the UI shows the UA the site will actually see."""
        if not d.get("seed"):
            dash.save(d)          # a profile saved before seeds were kept gets one now
        prof = to_engine_profile(d)
        from .drivers import sync_engine_version
        engine = d.get("engine") or engine_store.get_default_engine()
        if sync_engine_version(prof, engine):
            d["browserVersion"] = prof.fingerprint.chrome_version
            d["userAgent"] = prof.fingerprint.user_agent
            dash.save(d)
        engine_store.save(prof)
        return prof

    def _prepare(pid: str) -> dict:
        """Fetch a dashboard profile, refuse if its session is busy, and make sure
        the engine-side profile exists so a subcommand can open it."""
        d = dash.get(pid)
        if not d:
            raise HTTPException(404, "profile not found")
        if is_running(pid):
            raise HTTPException(409, "stop the profile first — its session is in use")
        _materialise(d)
        return d

    @app.get("/api/profiles/{pid}/cookies")
    def export_cookies(pid: str):
        _prepare(pid)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cookies.json"
            _run_cli("cookies", "export", pid, str(out))
            data = json.loads(out.read_text(encoding="utf-8"))
        return {"cookies": data.get("cookies", [])}

    @app.post("/api/profiles/{pid}/cookies")
    def import_cookies(pid: str, body: dict):
        _prepare(pid)
        # Accept either parsed cookies or the raw text of a file the user picked,
        # so the browser doesn't have to know which format it is holding.
        raw = body.get("text")
        if raw is None:
            raw = json.dumps({"cookies": body.get("cookies") or []})
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "cookies.json"
            src.write_text(raw, encoding="utf-8")
            args = ["cookies", "import", pid, str(src)]
            if body.get("clear"):
                args.append("--clear")
            _run_cli(*args)
        n = len(cookies_mod.parse(raw))
        _log_activity(pid, "cookies", f"imported {n}")
        return {"ok": True, "imported": n}

    @app.post("/api/profiles/{pid}/proxy-test")
    def proxy_test(pid: str):
        _prepare(pid)
        # --json makes the CLI the single implementation for both front doors.
        return json.loads(_run_cli("proxy", "test", pid, "--json", allow_fail=True))

    @app.post("/api/profiles/{pid}/trust")
    def trust(pid: str):
        d = _prepare(pid)
        rep = json.loads(_run_cli("trust", pid, "--json"))
        # Remember the last grade so the Health page can show it without
        # re-launching every profile (a trust run opens a real browser).
        d["_trust"] = {"grade": rep.get("grade"), "score": rep.get("score"),
                       "at": time.time()}
        if rep.get("webgl") and not d.get("webglTable"):
            d["webglTable"] = rep["webgl"]      # the baseline later checks compare to
        dash.save(d)
        _log_activity(pid, "trust", f"grade {rep.get('grade', '?')}")
        return rep

    @app.post("/api/profiles/{pid}/proxy/change-ip")
    def change_profile_ip(pid: str):
        """Rotate a profile's proxy to a new exit IP via its change-IP URL."""
        d = dash.get(pid)
        if not d:
            raise HTTPException(404, "profile not found")
        url = ((d.get("proxy") or {}).get("changeIpUrl") or "").strip()
        if not url:
            raise HTTPException(400, "this profile's proxy has no change-IP URL")
        from .proxypool import change_ip
        res = change_ip(url)
        _log_activity(pid, "change-ip", f"HTTP {res['status']}" if res["status"] else "failed")
        return res

    @app.post("/api/profiles/{pid}/tls")
    def tls(pid: str):
        _prepare(pid)
        return json.loads(_run_cli("tls", pid, "--json", allow_fail=True))

    @app.post("/api/profiles/{pid}/dns")
    def dns(pid: str):
        _prepare(pid)
        return json.loads(_run_cli("dns", pid, "--json", allow_fail=True))

    def _free_port() -> int:
        """A currently-unused local TCP port for a DevTools endpoint."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    @app.post("/api/profiles/{pid}/attach")
    def attach_profile(pid: str, body: Optional[dict] = None):
        """Open the profile with a Chrome DevTools endpoint your own automation
        can drive, and return the connection details.

        The browser stays open — attached and 'running' — until it's stopped
        (POST /stop), exactly like a launch. The attach itself runs as a
        subprocess that owns the window; we read the DevTools endpoint's own
        /json/version over HTTP to hand back the WebSocket URL. Pass
        ``{"headless": true}`` to attach without a visible window."""
        from .automation import CHROMIUM_ENGINES, cdp_info, snippets
        d = dash.get(pid)
        if not d:
            raise HTTPException(404, "profile not found")
        if is_running(pid):
            info = attached.get(pid)
            if info:
                return info                  # already attached — idempotent
            raise HTTPException(409, "stop the profile first — its session is in use")
        engine = d.get("engine") or engine_store.get_default_engine()
        if engine not in CHROMIUM_ENGINES:
            raise HTTPException(400, f"the '{engine}' engine has no DevTools to attach "
                                     f"to — use one of: {', '.join(CHROMIUM_ENGINES)}")
        _materialise(d)
        port = _free_port()
        cli = [*persona_cmd(), "--data-dir", str(engine_store.root),
               "attach", pid, "--port", str(port)]
        if (body or {}).get("headless"):
            cli.append("--headless")
        running[pid] = subprocess.Popen(cli)
        try:
            info = cdp_info(port)            # waits for DevTools to answer
        except RuntimeError as e:
            _stop(pid)
            raise HTTPException(500, str(e))
        ws = info.get("webSocketDebuggerUrl", "")
        result = {"pid": pid, "port": port, "wsUrl": ws,
                  "headless": bool((body or {}).get("headless")),
                  "browser": info.get("Browser", ""), "snippets": snippets(port, ws)}
        attached[pid] = result
        return result

    @app.post("/api/profiles/{pid}/warmup")
    def warmup(pid: str, body: Optional[dict] = None):
        d = _prepare(pid)
        body = body or {}
        minutes = float(body.get("minutes", 5))
        cli = [*persona_cmd(), "--data-dir", str(engine_store.root),
               "warmup", pid, "--minutes", str(minutes), "--headless"]
        if body.get("preset"):
            cli += ["--preset", str(body["preset"])]
        # Warm-up runs for minutes, so it goes in the background exactly like a
        # launch — the profile shows as running and "stop" ends it.
        running[pid] = subprocess.Popen(cli)
        _log_activity(pid, "warmup", f"{minutes:g}m" + (f" · {body['preset']}" if body.get("preset") else ""))
        return decorate(d)

    @app.post("/api/profiles/{pid}/align")
    def align(pid: str):
        """Auto-adjust: rewrite the profile to match what its browser presents,
        then write the aligned values back so the dashboard profile stays put."""
        d = _prepare(pid)
        res = json.loads(_run_cli("align", pid, "--json"))
        fp = res.get("fingerprint") or {}
        if fp.get("os"):
            d["os"] = OS_TO_DASH.get(fp["os"], d.get("os"))
        for src, dst in (("userAgent", "userAgent"), ("browserVersion", "browserVersion"),
                        ("cores", "cores"), ("memory", "memory"), ("screen", "screen"),
                        ("webglVendor", "webglVendor"), ("webglRenderer", "webglRenderer"),
                        ("cameras", "mediaVideo"), ("microphones", "mediaAudio"),
                        ("locale", "locale"), ("timezone", "timezone"),
                        ("webgl", "webglTable")):
            if fp.get(src) is not None:
                d[dst] = fp[src]
        after = res.get("after") or {}
        if after.get("grade"):
            d["_trust"] = {"grade": after["grade"], "score": after.get("score"),
                           "at": time.time()}
        res["profile"] = decorate(dash.save(d))
        _log_activity(pid, "align", f"grade {after.get('grade', '?')}" if after.get("grade") else "")
        return res

    @app.post("/api/profiles/{pid}/session")
    def session_check(pid: str):
        """Read the profile's cookie jar and report session health — how many
        cookies are expired or expiring soon, and which logins are still live.
        Cached as ``_session`` so the Health page can show a badge without
        re-opening every profile."""
        d = _prepare(pid)
        rep = json.loads(_run_cli("session", pid, "--json"))
        d["_session"] = {"status": rep.get("status"), "logins": rep.get("logins", []),
                         "expired": rep.get("expired", 0),
                         "expiringSoon": rep.get("expiringSoon", 0),
                         "total": rep.get("total", 0), "at": time.time()}
        dash.save(d)
        _log_activity(pid, "session", rep.get("status", ""))
        return rep

    # ---- session history (snapshots taken when a session ends) ----------
    @app.get("/api/profiles/{pid}/history")
    def get_history(pid: str):
        if not dash.get(pid):
            raise HTTPException(404, "profile not found")
        from . import history
        return {"snapshots": history.list_snapshots(engine_store.history_dir, pid),
                "keep": engine_store.get_history_keep()}

    @app.post("/api/profiles/{pid}/history")
    def save_snapshot(pid: str):
        d = _prepare(pid)
        from . import history
        snap = history.snapshot(engine_store.user_data_path(pid), engine_store.history_dir,
                                pid, keep=max(1, engine_store.get_history_keep()),
                                reason="manual", force=True)
        if not snap:
            raise HTTPException(400, "nothing to save: this profile has no session yet")
        _log_activity(d["id"], "snapshot", snap["id"])
        return snap

    @app.post("/api/profiles/{pid}/history/{sid}/restore")
    def restore_snapshot(pid: str, sid: str):
        d = _prepare(pid)                    # 409 if the profile is open
        from . import history
        try:
            history.restore(engine_store.user_data_path(pid), engine_store.history_dir,
                            pid, sid, keep=engine_store.get_history_keep())
        except FileNotFoundError:
            raise HTTPException(404, "snapshot not found")
        _log_activity(d["id"], "restore", sid)
        return {"ok": True, "restored": sid,
                "snapshots": history.list_snapshots(engine_store.history_dir, pid)}

    @app.get("/api/profiles/{pid}/activity")
    def get_activity(pid: str):
        """The profile's activity log, newest first."""
        d = dash.get(pid)
        if not d:
            raise HTTPException(404, "profile not found")
        return {"activity": list(reversed(d.get("_activity") or []))}

    @app.post("/api/profiles/{pid}/duplicate")
    def duplicate_profile(pid: str):
        """Clone a profile as a template: keep the human settings (proxy, folder,
        tags, notes, engine, startup URLs, OS + locale) but give it a *fresh
        coherent fingerprint* so the copy is a genuinely different device — not a
        fingerprint twin that a site could link back to the original. Runtime
        history (trust, session, activity, run state) is dropped."""
        src = dash.get(pid)
        if not src:
            raise HTTPException(404, "profile not found")
        clone = {k: v for k, v in src.items()
                 if not k.startswith("_") and k not in ("id", "status")}
        clone["name"] = f"{src.get('name', 'Profile')} copy"
        clone["status"] = "stopped"

        # Re-roll the device identity so the copy doesn't collide with the source.
        os_key = OS_TO_ENGINE.get(src.get("os", "Windows"), "windows")
        fp = generate(os=os_key, locale=src.get("locale") or "en-US")
        clone.update({
            "userAgent": fp.user_agent,
            "browserVersion": fp.chrome_version,
            "screen": f"{fp.screen_width}x{fp.screen_height}",
            "cores": fp.hardware_concurrency,
            "memory": fp.device_memory,
            "webglVendor": fp.webgl_vendor,
            "webglRenderer": fp.webgl_renderer,
            "mediaVideo": fp.cameras,
            "mediaAudio": fp.microphones,
            "seed": fp.seed,
        })
        saved = dash.save(clone)
        _log_activity(saved["id"], "created", f"duplicated from {src.get('name', pid)}")
        return decorate(saved)

    @app.post("/api/profiles/batch")
    def batch_create(body: dict):
        """Save many dashboard profiles in one request (bulk create at scale).

        The dashboard generates coherent profiles client-side and posts them in
        chunks; this just persists them, assigning each a fresh unique id."""
        incoming = body.get("profiles") or []
        for p in incoming:
            _require_known_mac_hardware(p)
        ids = []
        last_engine = None
        for p in incoming:
            p.pop("_new", None)
            p.pop("id", None)           # always mint a server-side id
            if not p.get("engine"):
                p["engine"] = engine_store.get_default_engine()
            last_engine = p.get("engine")
            ids.append(dash.save(p)["id"])
        if last_engine:
            engine_store.set_default_engine(last_engine)
        return {"created": len(ids), "ids": ids}

    @app.post("/api/profiles/bulk")
    def bulk_update(body: dict):
        """Apply one patch to many profiles — the dashboard's multi-select edit."""
        ids = body.get("ids") or []
        patch = body.get("patch") or {}
        pending = []
        for pid in ids:
            d = dash.get(pid)
            if not d:
                continue
            previous = d.copy()
            for key, value in patch.items():
                if key == "addTags":
                    d["tags"] = sorted({*d.get("tags", []), *value})
                elif key == "removeTags":
                    d["tags"] = [t for t in d.get("tags", []) if t not in value]
                elif key == "locale":
                    # Locale drives timezone, so move both or the profile stops
                    # being coherent.
                    d["locale"] = value
                    d["timezone"] = devices.LOCALES.get(value, (d.get("timezone"), None))[0]
                else:
                    d[key] = value
            _require_known_mac_hardware(d, previous)
            pending.append(d)
        updated = []
        for d in pending:
            _remember_engine(d)
            updated.append(decorate(dash.save(d)))
        return updated

    @app.post("/api/fingerprint/validate")
    def validate_fingerprint(profile: dict):
        return {"issues": dashboard_coherence(profile), "warnings": _warnings(profile)}

    def _warnings(d: dict) -> list[str]:
        from .drivers import launch_warnings
        try:
            return launch_warnings(to_engine_profile(d),
                                   d.get("engine") or engine_store.get_default_engine())
        except Exception:  # noqa: BLE001 - advisory only
            return []

    @app.post("/api/profiles/import")
    def import_profiles(body: dict):
        """Import profiles exported from GoLogin / AdsPower / Multilogin.

        Runs the engine's tolerant importer, converts each result to the
        dashboard shape and saves it, flagging any coherence issues for review."""
        from . import importers
        text = body.get("text") or ""
        try:
            raw = json.loads(text)
        except json.JSONDecodeError:
            raise HTTPException(400, "that file isn't valid JSON")
        exports = importers._unwrap(raw)
        if not exports:
            raise HTTPException(400, "no profiles found in that file")
        results = []
        for exp in exports:
            prof, issues = importers.profile_from_export(exp)
            d = to_dashboard_profile(prof)
            d["_new"] = True
            _remember_engine(d)
            dash.save(d)
            results.append({"name": prof.name, "issues": issues})
        return {"imported": len(results), "results": results}

    # ---- Spreadsheet round-trip (see csvio.py) ----------------------------
    @app.get("/api/profiles/export.csv")
    def export_profiles_csv(ids: Optional[str] = None, passwords: bool = False):
        """Every profile (or the comma-separated ``ids``) as CSV for a
        spreadsheet. Proxy passwords only with ``passwords=true``."""
        from fastapi.responses import Response
        from . import csvio
        wanted = {i for i in (ids or "").split(",") if i}
        rows = [d for d in dash.list() if not wanted or d.get("id") in wanted]
        return Response(csvio.export_csv(rows, passwords=passwords), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="persona-profiles.csv"'})

    @app.post("/api/profiles/import-csv")
    def import_profiles_csv(body: dict):
        """Apply an edited sheet: rows with a known id update that profile,
        the rest create profiles. ``dryRun`` reports without saving."""
        from . import csvio
        try:
            rows, ignored = csvio.read_rows(body.get("text") or "")
        except ValueError as e:
            raise HTTPException(400, str(e))
        if not rows:
            raise HTTPException(400, "no profile rows found in that file")
        results = csvio.import_rows(rows, dash.list(), engine_store.get_default_engine(),
                                    save=None if body.get("dryRun") else dash.save)
        return {"summary": csvio.summary(results), "results": results, "ignoredColumns": ignored}

    # ---- Proxy pool ------------------------------------------------------
    @app.get("/api/proxies")
    def list_proxies():
        return pool.list()

    @app.post("/api/proxies")
    def add_proxies(body: dict):
        from . import proxypool as pp
        incoming = body.get("proxies")
        parsed = incoming if incoming else pp.parse_many(body.get("text") or "")
        if not parsed:
            raise HTTPException(400, "no proxies could be parsed from that input")
        added = pool.add_many(parsed)
        return {"added": len(added), "total": len(pool.list()), "proxies": added}

    @app.delete("/api/proxies/{pid}")
    def delete_proxy(pid: str):
        if not pool.delete(pid):
            raise HTTPException(404, "proxy not found")
        return {"ok": True}

    @app.post("/api/proxies/{pid}/test")
    def test_proxy(pid: str):
        from . import proxypool as pp
        proxy = pool.get(pid)
        if not proxy:
            raise HTTPException(404, "proxy not found")
        res = pp.check(proxy)
        status = "ok" if res.get("ok") else ("skipped" if res.get("ok") is None else "failed")
        pool.update(pid, {"status": status, "lastCheck": res, "checkedAt": time.time()})
        return {**res, "status": status}

    @app.put("/api/proxies/{pid}")
    def update_proxy(pid: str, body: dict):
        """Edit a pool proxy's name / country / change-IP URL."""
        patch = {k: body[k] for k in ("name", "country", "changeIpUrl") if k in body}
        item = pool.update(pid, patch)
        if not item:
            raise HTTPException(404, "proxy not found")
        return item

    @app.post("/api/proxies/{pid}/change-ip")
    def change_pool_ip(pid: str):
        from .proxypool import change_ip
        proxy = pool.get(pid)
        if not proxy:
            raise HTTPException(404, "proxy not found")
        if not (proxy.get("changeIpUrl") or "").strip():
            raise HTTPException(400, "this proxy has no change-IP URL")
        return change_ip(proxy["changeIpUrl"])

    @app.post("/api/proxy/check")
    def check_proxy(body: dict):
        """Test a proxy straight from the editor form — no saved profile needed.
        A real request goes out through it (SOCKS5 via the local bridge) and the
        exit IP, location and latency come back, plus whether the exit country
        matches the one the form declares. The full browser-level test (WebRTC,
        DNS, TLS) still runs from a saved profile."""
        from . import proxypool as pp
        px = body.get("proxy") or body
        if not px.get("host") or not str(px.get("port") or "").strip():
            raise HTTPException(400, "fill in the proxy host and port first")
        proxy = {"type": px.get("type") or "HTTP", "host": str(px["host"]).strip(),
                 "port": str(px["port"]).strip(), "user": px.get("user") or None,
                 "pass": px.get("pass") or None}
        res = pp.check(proxy)
        if res.get("ok") is None:
            return {**res, "checks": [{"name": "Proxy reachable", "ok": False,
                                       "detail": res.get("error", "")}]}
        if not res.get("ok"):
            return {**res, "checks": [{"name": "Proxy reachable", "ok": False,
                                       "detail": res.get("error", "no answer")}]}
        checks = [{"name": "Traffic goes out through the proxy", "ok": True,
                   "detail": f"exit IP {res['ip']}"}]
        want = (px.get("country") or "").upper()
        got = (res.get("country") or "").upper()
        if want:
            checks.append({"name": "Exit country matches the proxy setting", "ok": got == want,
                           "detail": f"expected {want}, got {got or 'unknown'}"})
        return {**res, "checks": checks}

    @app.post("/api/proxies/assign")
    def assign_proxies(body: dict):
        """Assign pool proxies across profiles, round-robin, aligning each
        profile's locale/timezone to its proxy country."""
        proxies = [pool.get(i) for i in body.get("proxyIds", [])] if body.get("proxyIds") else pool.list()
        proxies = [p for p in proxies if p]
        if not proxies:
            raise HTTPException(400, "the proxy pool is empty")
        ids = body.get("profileIds")
        targets = [dash.get(i) for i in ids] if ids else dash.list()
        targets = [t for t in targets if t]
        assigned = 0
        for i, prof in enumerate(targets):
            pr = proxies[i % len(proxies)]
            prof["proxy"] = {"type": pr.get("type", "HTTP"), "host": pr["host"], "port": str(pr["port"]),
                             "user": pr.get("user") or "", "pass": pr.get("pass") or "",
                             "country": pr.get("country") or "",
                             "changeIpUrl": pr.get("changeIpUrl") or ""}
            cc = (pr.get("country") or "").upper()
            loc = devices.COUNTRY_TO_LOCALE.get(cc)
            if loc:
                prof["locale"] = loc
                prof["timezone"] = devices.LOCALES[loc][0]
            dash.save(prof)
            assigned += 1
        return {"assigned": assigned, "pool": len(proxies)}

    # ---- Scheduled warm-up ----------------------------------------------
    def _spawn_warmup(pid: str, minutes: float, preset: Optional[str]) -> None:
        """Launch a headless warm-up in the background (shared by the endpoint
        and the scheduler). The profile shows as running until it finishes."""
        cli = [*persona_cmd(), "--data-dir", str(engine_store.root),
               "warmup", pid, "--minutes", str(minutes), "--headless"]
        if preset:
            cli += ["--preset", str(preset)]
        running[pid] = subprocess.Popen(cli)

    def _decorate_schedule(s: dict) -> dict:
        d = dash.get(s["profileId"])
        nxt = next_run_at(s)
        return {**s, "profileName": (d or {}).get("name", s["profileId"]),
                "nextRun": nxt, "due": nxt <= time.time()}

    @app.get("/api/schedules")
    def list_schedules():
        return [_decorate_schedule(s) for s in sched.list()]

    @app.post("/api/schedules")
    def add_schedule(body: dict):
        pid = body.get("profileId")
        if not pid or not dash.get(pid):
            raise HTTPException(404, "profile not found")
        entry = sched.add(profile_id=pid, every_hours=float(body.get("everyHours", 12)),
                          minutes=float(body.get("minutes", 5)),
                          preset=body.get("preset", "general"),
                          enabled=bool(body.get("enabled", True)), now=time.time())
        return _decorate_schedule(entry)

    @app.put("/api/schedules/{sid}")
    def update_schedule(sid: str, body: dict):
        patch = {k: body[k] for k in ("everyHours", "minutes", "preset", "enabled")
                 if k in body}
        out = sched.update(sid, patch)
        if not out:
            raise HTTPException(404, "schedule not found")
        return _decorate_schedule(out)

    @app.delete("/api/schedules/{sid}")
    def delete_schedule(sid: str):
        if not sched.delete(sid):
            raise HTTPException(404, "schedule not found")
        return {"ok": True}

    # ---- Fingerprint collisions -----------------------------------------
    @app.get("/api/profiles/collisions")
    def profiles_collisions():
        """Profiles that share a fingerprint — a cross-account linkage risk.

        Converts each stored dashboard profile to its engine fingerprint and
        groups the ones that look like the same device."""
        from .collision import find_collisions
        profs = [to_engine_profile(d) for d in dash.list()]
        return {"total": len(profs), "groups": find_collisions(profs)}

    # ---- Health overview -------------------------------------------------
    @app.get("/api/profiles/health")
    def profiles_health():
        """One row per profile with everything the Health page needs, computed
        cheaply. Coherence and proxy are read straight from the stored profile;
        the trust grade is the *cached* one from the last trust/align run (a live
        trust check opens a real browser, too heavy to do for the whole grid)."""
        by_profile: dict[str, dict] = {}
        for s in sched.list():
            # A profile keeps its most-frequent (smallest-interval) schedule row.
            cur = by_profile.get(s["profileId"])
            if cur is None or s.get("everyHours", 1e9) < cur.get("everyHours", 1e9):
                by_profile[s["profileId"]] = s

        profiles = dash.list()
        # Which profiles share a fingerprint with another? (a linkage risk)
        from .collision import find_collisions
        colliding: set[str] = set()
        for g in find_collisions([to_engine_profile(d) for d in profiles]):
            colliding.update(m["id"] for m in g["members"])

        rows = []
        summary = {"total": 0, "running": 0, "coherent": 0, "withProxy": 0,
                   "scheduled": 0, "graded": 0, "colliding": 0, "needsAttention": 0}
        for d in profiles:
            pid = d["id"]
            issues = dashboard_coherence(d)
            warnings = _warnings(d)
            px = d.get("proxy") or {}
            has_proxy = bool(px.get("host"))
            trust = d.get("_trust")
            sc = by_profile.get(pid)
            run_now = is_running(pid)
            grade = (trust or {}).get("grade")
            collides = pid in colliding
            # "Needs attention" = something a user would want to fix: incoherent,
            # a known-poor trust grade, a fingerprint shared with another profile,
            # or a session that has expired / is about to.
            sess_status = (d.get("_session") or {}).get("status")
            attention = (bool(issues) or bool(warnings) or (grade in ("C", "D")) or collides
                         or sess_status in ("stale", "expiring"))

            rows.append({
                "id": pid,
                "name": d.get("name", pid),
                "engine": d.get("engine", "playwright"),
                "os": d.get("os", "Windows"),
                "status": "running" if run_now else "stopped",
                "lastActive": "now" if run_now else _rel_time(d.get("_last_active")),
                "coherent": not issues,
                "issues": issues,
                "warnings": warnings,      # engine/machine risks (e.g. fonts)
                "collides": collides,
                "proxy": {"set": has_proxy, "country": px.get("country") or None,
                          "type": px.get("type") if has_proxy else None},
                "trust": trust,
                "session": d.get("_session"),
                "schedule": ({"enabled": sc.get("enabled", True),
                              "everyHours": sc.get("everyHours"),
                              "preset": sc.get("preset")} if sc else None),
                "needsAttention": attention,
            })
            summary["total"] += 1
            summary["running"] += run_now
            summary["coherent"] += not issues
            summary["withProxy"] += has_proxy
            summary["scheduled"] += sc is not None
            summary["graded"] += trust is not None
            summary["colliding"] += collides
            summary["needsAttention"] += attention

        return {"summary": summary, "profiles": rows}

    def _scheduler_tick() -> None:
        """Fire any warm-up that's due and whose profile is free right now."""
        try:
            for s in due_schedules(sched.list(), time.time()):
                pid = s["profileId"]
                d = dash.get(pid)
                if not d or is_running(pid):
                    continue        # gone, or busy — try again next tick
                _materialise(d)
                _spawn_warmup(pid, s.get("minutes", 5), s.get("preset"))
                sched.mark_run(s["id"], time.time())
        except Exception:           # pragma: no cover - a bad tick must not kill the loop
            pass

    if start_scheduler:
        stop = threading.Event()

        def _loop():
            while not stop.wait(60):     # check once a minute
                _scheduler_tick()

        threading.Thread(target=_loop, daemon=True, name="persona-scheduler").start()

        @app.on_event("shutdown")
        def _stop_scheduler():
            stop.set()


    if dash_dir is not None:
        # Last, so every /api route above wins over the static files.
        from fastapi.staticfiles import StaticFiles
        app.mount("/", StaticFiles(directory=str(dash_dir), html=True), name="dashboard")
    return app


def serve(host: str = "127.0.0.1", port: int = 8787, data_dir: Optional[str] = None,
          dashboard_dir: Optional[str] = None):
    """Start the API server (blocking). With a built dashboard (``dashboard_dir``,
    or the one bundled in the packaged app) it's served on the same port."""
    _require_fastapi()
    import uvicorn
    # Binding a specific non-loopback address means clients will send it as Host.
    extra = [host] if host not in ("0.0.0.0", "::", "") else []
    dashboard_dir = dashboard_dir or bundled_dashboard()
    own = [f"http://{h}:{port}" for h in ("localhost", "127.0.0.1")] if dashboard_dir else []
    app = create_app(data_dir, extra_hosts=extra, extra_origins=own,
                     dashboard_dir=str(dashboard_dir) if dashboard_dir else None)
    root = ProfileStore(data_dir).root
    print(f"Persona API on http://{host}:{port}  (data dir: {root})")
    if dashboard_dir:
        print(f"Dashboard on http://localhost:{port}/")
    print(f"API token (send as {TOKEN_HEADER}) written to {root / TOKEN_FILE}")
    uvicorn.run(app, host=host, port=port, log_level="info")
