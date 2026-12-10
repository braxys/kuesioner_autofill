"""Abstraksi engine: launch (profil persisten) vs attach (CDP)."""
from __future__ import annotations

import os
import pathlib
import shutil

from playwright.sync_api import sync_playwright

from . import config
from .errors import SiakadError

CDP_URL = "http://127.0.0.1:9222"

# Playwright hanya punya tiga atribut browser. Engine lain dipetakan ke salah
# satunya, dengan channel/executable_path yang sesuai.
_ATTR = {
    "chromium": "chromium",
    "chrome": "chromium",
    "msedge": "chromium",
    "brave": "chromium",
    "firefox": "firefox",
    "webkit": "webkit",
}

_BRAVE_PATHS = (
    r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
    os.path.expandvars(
        r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
    "/usr/bin/brave-browser",
    "/usr/bin/brave",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
)


class AttachUnsupported(SiakadError):
    """Attach mode hanya tersedia untuk engine Chromium."""


class AttachFailed(SiakadError):
    """Tidak bisa menempel ke browser di port CDP."""


class EngineUnavailable(SiakadError):
    """Browser untuk engine ini tidak bisa dijalankan."""


def playwright_attr(engine: str) -> str:
    """Nama atribut Playwright yang dipakai untuk engine ini."""
    if engine not in _ATTR:
        raise ValueError(
            f"engine tidak dikenal: {engine!r}. "
            f"Pilihan: {', '.join(config.ENGINES)}"
        )
    return _ATTR[engine]


def _find_brave() -> str | None:
    for p in _BRAVE_PATHS:
        if os.path.exists(p):
            return p
    found = shutil.which("brave") or shutil.which("brave-browser")
    return found


def _launch_kwargs(engine: str) -> dict:
    """channel / executable_path sesuai engine."""
    if engine == "chrome":
        return {"channel": "chrome"}
    if engine == "msedge":
        return {"channel": "msedge"}
    if engine == "brave":
        exe = _find_brave()
        if not exe:
            raise EngineUnavailable(
                "Brave tidak ditemukan. Pasang Brave, atau pakai "
                "--engine chromium / chrome / msedge."
            )
        return {"executable_path": exe}
    return {}


class Session:
    """Pembungkus page + pembersihan sumber daya."""

    def __init__(self, page, _closer=None, _playwright=None):
        self.page = page
        self._closer = _closer
        self._playwright = _playwright

    def close(self):
        if self._closer:
            try:
                self._closer()
            except Exception:
                pass
            self._closer = None
        if self._playwright:
            try:
                self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


def open_session(engine: str, attach: bool = False, headless: bool = False) -> Session:
    """Buka sesi browser. Validasi engine & mode sebelum menyentuh Playwright."""
    attr = playwright_attr(engine)  # ValueError kalau tidak dikenal

    if attach and engine not in config.CHROMIUM_ENGINES:
        raise AttachUnsupported(
            f"mode --attach tidak didukung untuk engine {engine!r} "
            f"(hanya Chromium: {', '.join(sorted(config.CHROMIUM_ENGINES))}). "
            f"Coba jalankan tanpa --attach, atau ganti --engine."
        )

    launch_kwargs = {} if attach else _launch_kwargs(engine)

    pw = sync_playwright().start()

    try:
        if attach:
            try:
                browser = pw.chromium.connect_over_cdp(CDP_URL)
            except Exception as e:
                raise AttachFailed(
                    f"tidak bisa menempel ke browser di {CDP_URL}. "
                    f"Jalankan dulu Chromium/Chrome/Edge dengan "
                    f"--remote-debugging-port=9222, lalu ulangi. ({e})"
                ) from e
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            return Session(page, _closer=browser.close, _playwright=pw)

        engine_type = getattr(pw, attr)
        profile = config.profile_dir(engine)
        profile.mkdir(parents=True, exist_ok=True)
        try:
            ctx = engine_type.launch_persistent_context(
                user_data_dir=str(profile), headless=headless, **launch_kwargs
            )
        except Exception as e:
            raise EngineUnavailable(
                f"gagal menjalankan browser untuk engine {engine!r}: {e}\n"
                f"Pastikan browser terpasang, atau coba --engine chromium."
            ) from e
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        return Session(page, _closer=ctx.close, _playwright=pw)
    except BaseException:
        # Jangan bocorkan driver: sync_playwright() berikutnya akan gagal
        # dengan "Sync API inside the asyncio loop".
        try:
            pw.stop()
        except Exception:
            pass
        raise
